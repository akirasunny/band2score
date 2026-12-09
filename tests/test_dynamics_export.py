from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
import plistlib
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.musicxml.writer import serialize
from band2score.normalization.arrangement import arrange
from test_arranged_dynamics import curve
from test_notation import model
from test_inspect import sample
from band2score.parser.decoder import SEQUENCE


def score_with_wedges():
    timeline = model([(0, 6720), (0, 6720), (0, 1920)], 6720)
    for event, pitch in zip(timeline["events"], [48, 72, 72]):
        event.update(track_id=1, pitch=pitch)
    timeline["metadata"].extend([dict(kind="meter", tick=3840, beats=3, beat_type=4),
                                 dict(kind="key", tick=1440, tonic="F", mode="major"),
                                 dict(kind="tempo", tick=1920, bpm=80)])
    timeline["automation"] = dict(curves=[curve(1, [(0, 35), (1920, 75), (4800, 15), (6720, 95)])])
    return arrange(timeline, {"Line": "grand"})


def read_directions(root, quarter):
    """Read absolute positions from the file's divisions, meter and voice movement."""
    result = {}
    for definition, part in zip(root.findall("part-list/score-part"), root.findall("part"), strict=True):
        marks = []
        base = 0
        for bar in part.findall("measure"):
            cursor = 0
            for node in bar:
                if node.tag == "attributes":
                    if node.find("divisions") is not None:
                        unit = Fraction(quarter, int(node.findtext("divisions")))
                    if node.find("time") is not None:
                        width = Fraction(4 * quarter * int(node.findtext("time/beats")),
                                         int(node.findtext("time/beat-type")))
                elif node.tag in ("note", "forward", "backup") and node.find("chord") is None:
                    cursor += int(node.findtext("duration")) * unit * (-1 if node.tag == "backup" else 1)
                elif node.tag == "direction":
                    level = node.find("direction-type/dynamics")
                    wedge = node.find("direction-type/wedge")
                    if level is None and wedge is None:
                        continue
                    value = level[0].tag if level is not None else wedge.get("type")
                    marks.append((base + cursor + unit * int(node.findtext("offset", "0")),
                                  value, int(node.findtext("staff")), node.get("placement"),
                                  None if wedge is None else wedge.get("number")))
            base += width
        result[definition.findtext("part-name")] = marks
    return result


def expected_directions(score):
    result = {}
    for name, part in score["parts"].items():
        result[part.get("name", name)] = [
            (e["tick"], e.get("level") or e.get("direction") or "stop", e["staff"], e["placement"],
             None if e["kind"] == "dynamic" else "1") for e in part["dynamics_directions"]]
    return result


class DynamicsExportTests(unittest.TestCase):
    def test_timing_staff_order_and_final_barline(self):
        score = score_with_wedges()
        root = ET.fromstring(serialize(score))
        self.assertEqual(read_directions(root, 960), expected_directions(score))
        marks = read_directions(root, 960)["Line"]
        self.assertEqual([m[1] for m in marks if m[0] == 1920], ["stop", "mf", "diminuendo"])
        self.assertEqual(marks[-2][:2], (6720, "stop"))
        self.assertEqual(marks[-1][:2], (6720, "f"))
        # Removing just the new directions restores the complete legacy score tree.
        for bar in root.findall("part/measure"):
            for node in bar.findall("direction"):
                if node.find("direction-type/wedge") is not None or node.find("direction-type/dynamics") is not None:
                    bar.remove(node)
        disabled = serialize(score, include_dynamics=False)
        del score["parts"]["Line"]["dynamics_directions"]
        self.assertEqual(disabled, serialize(score))
        ET.indent(root)
        self.assertEqual(ET.tostring(root), ET.tostring(ET.fromstring(serialize(score))))

    def test_offsets_follow_metadata_cursor_at_480_divisions(self):
        timeline = model([(0, 3840)], 3840)
        timeline["ticks_per_quarter_candidate"] = 480
        timeline["events"][0]["track_id"] = 1
        timeline["metadata"].append(dict(kind="key", tick=960, tonic="F", mode="major"))
        timeline["automation"] = dict(curves=[curve(1, [(0, 35), (1440, 95), (1920, 15)])])
        score = arrange(timeline)
        root = ET.fromstring(serialize(score))
        self.assertEqual(read_directions(root, 480), expected_directions(score))
        first, second = root.findall("part/measure")
        self.assertEqual(first.findtext("attributes/divisions"), "480")
        stop = next(d for d in first.findall("direction") if d.find("direction-type/wedge[@type='stop']") is not None)
        self.assertEqual(stop.findtext("offset"), "480")
        self.assertIsNotNone(second.find("direction/direction-type/wedge[@type='stop']"))

    def test_project_without_automation_exports_identically(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            folder = Path(tmp)
            project = folder / "no-automation.band"
            project.mkdir()
            # Extend the existing one-note binary fixture with a playable region window.
            data = sample()
            seq = data.index(SEQUENCE)
            fields = bytearray(312)
            fields[-188] = 4
            fields[-255:-251] = (3840).to_bytes(4, "little")
            (project / "ProjectData").write_bytes(data[:seq] + fields + data[seq:])
            (project / "MetaData.plist").write_bytes(plistlib.dumps(
                dict(SongSignatureNumerator=4, SongSignatureDenominator=4)))
            scores = []
            for i, flags in enumerate(([], ["--dynamics=True"], ["--dynamics=False"])):
                dest = folder / f"{i}.musicxml"
                main(["convert", str(project), *flags, "-o", str(dest)])
                scores.append(dest.read_bytes())
            self.assertEqual(scores, [scores[0]] * 3)
            root = ET.fromstring(scores[0])
            self.assertTrue(root.findall(".//note/pitch"))
            self.assertFalse(root.findall(".//dynamics"))
            self.assertFalse(root.findall(".//wedge"))

    def test_invalid_pairs(self):
        score = score_with_wedges()
        events = score["parts"]["Line"]["dynamics_directions"]
        first = next(i for i, e in enumerate(events) if e["kind"] == "start")
        stop = next(i for i, e in enumerate(events) if e["kind"] == "stop")
        for kind in ("missing_start", "missing_stop", "overlap", "zero_length", "wrong_pair"):
            with self.subTest(kind=kind):
                modified = deepcopy(score)
                marks = modified["parts"]["Line"]["dynamics_directions"]
                if kind == "missing_start":
                    del marks[first]
                elif kind == "missing_stop":
                    del marks[-2]
                elif kind == "overlap":
                    marks.insert(first, marks[first])
                elif kind == "zero_length":
                    marks[stop].update(tick=marks[first]["tick"], offset_ticks=marks[first]["offset_ticks"])
                else:
                    marks[stop]["pair_id"] = "different"
                with self.assertRaisesRegex(ValueError, "hairpin"):
                    serialize(modified)


M01 = Path(__file__).resolve().parents[1] / "input/M01 無可奈何_score.band"


@unittest.skipUnless(M01.exists(), "local M01 project unavailable")
class LocalDynamicsExportTests(unittest.TestCase):
    def test_export_flag_on_convert_and_append(self):
        with TemporaryDirectory() as tmp, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            base = Path(tmp) / "base.xml"
            off = Path(tmp) / "off.xml"
            appended = Path(tmp) / "appended.xml"
            main(["convert", str(M01), "--pitched-only", "--dynamics=True", "-o", str(base)])
            main(["convert", str(M01), "--dynamics=False", "-o", str(off)])
            main(["append-drums", str(M01), str(base), "--dynamics=false", "-o", str(appended)])
            quiet = ET.parse(off)
            self.assertFalse(quiet.findall(".//dynamics"))
            self.assertFalse(quiet.findall(".//wedge"))
            self.assertTrue(quiet.findall(".//sound[@tempo]"))
            self.assertTrue(quiet.findall(".//unpitched"))
            base_parts = ET.parse(base).findall("part")
            self.assertTrue(any(part.find(".//wedge") is not None for part in base_parts))
            parts = ET.parse(appended).findall("part")
            self.assertEqual([ET.tostring(p).strip() for p in parts[:len(base_parts)]],
                             [ET.tostring(p).strip() for p in base_parts])
            for part in parts[len(base_parts):]:
                self.assertTrue(part.findall(".//unpitched"))
                self.assertFalse(part.findall(".//dynamics"))
                self.assertFalse(part.findall(".//wedge"))

    def test_cropped_full_pitched_and_append_agree(self):
        with TemporaryDirectory() as tmp, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            folder = Path(tmp)
            base, full, appended = (folder/f"{n}.musicxml" for n in ("base", "full", "appended"))
            path = folder / "arranged.json"
            args = ["--start-measure", "2"]
            main(["inspect", str(M01), "--arranged", "--include-drums", *args, "-o", str(path)])
            main(["convert", str(M01), "--pitched-only", *args, "-o", str(base)])
            main(["convert", str(M01), *args, "-o", str(full)])
            main(["append-drums", str(M01), str(base), *args, "-o", str(appended)])
            arranged = json.loads(path.read_text())
            self.assertEqual(arranged["crop"]["original_start_tick"], 3840)
            expected = expected_directions(arranged)
            for file in (full, appended):
                marks = read_directions(ET.parse(file), 960)
                self.assertEqual(marks, expected)
                for directions in marks.values():
                    active = set()
                    for _, typ, _, _, number in directions:
                        if number is None:
                            continue
                        if typ == "stop":
                            active.remove(number)
                        else:
                            self.assertNotIn(number, active)
                            active.add(number)
                    self.assertFalse(active)
            self.assertEqual(read_directions(ET.parse(base), 960),
                             {k:v for k,v in expected.items() if "instruments" not in arranged["parts"][k]})
