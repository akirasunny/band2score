from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.parser.metadata import project_metadata
from band2score.timeline.metadata import apply_metadata, override_events

ROOT = Path(__file__).resolve().parents[1]


def meter(tick, beats, unit=4):
    return dict(kind="meter", tick=tick, beats=beats, beat_type=unit)


def example(onsets=()):
    return dict(regions=[dict(start_ticks=500)], events=[
        dict(onset_tick=start, end_tick=end, note_offset=i, sequence_offset=20,
             region_offset=i, iteration=0, track_name_candidate=str(i))
        for i, (start, end) in enumerate(onsets)
    ], ticks_per_quarter_candidate=960, diagnostics=[])


def report(events=()):
    return dict(records=[], warnings=[], metadata=dict(events=list(events)))


class MetadataTests(unittest.TestCase):
    def test_six_measures_with_meter_change_and_boundary_event(self):
        cut = 2 * 3840 + 4 * 2880
        timeline = example([(0, cut), (cut - 1, cut + 1), (cut + 100, cut + 200)])
        initial = dict(kind="tempo", tick=0, bpm="75", source="project_data", offset=50)
        changes = [meter(0, 4), meter(7680, 3), initial,
                   dict(kind="tempo", tick=cut, bpm="75.625", source="project_data", offset=80)]
        overrides = [dict(kind="tempo", tick=cut, bpm="74.987654321"),
                     dict(kind="key", tick=cut - 100, tonic="D", mode="minor"),
                     dict(kind="key", tick=cut + 1440, tonic="G", mode="major")]
        result = apply_metadata(timeline, report(changes), overrides, 7, False)
        self.assertEqual(result["crop"]["original_start_tick"], cut)
        self.assertEqual([(n["onset_tick"], n["end_tick"]) for n in result["events"]], [(0, 1), (100, 200)])
        self.assertEqual(result["regions"][0]["start_ticks"], 500-cut)
        self.assertEqual([d["reason"] for d in result["diagnostics"]], ["cropped_out", "clipped_at_crop"])
        self.assertEqual([(e["kind"], e["tick"]) for e in result["metadata"]],
                         [("key", 0), ("meter", 0), ("tempo", 0), ("key", 1440)])
        self.assertEqual(result["metadata"][2]["bpm"], 75)
        self.assertEqual(result["metadata"][0]["original_tick"], cut-100)
        self.assertEqual(result["metadata_diagnostics"][0]["original"]["offset"], 80)

    def test_auto_crop_preserves_partial_occupied_bar(self):
        result = apply_metadata(example([(8000, 9000)]), report([meter(0, 4)]), [], None, True)
        self.assertEqual(result["crop"]["original_start_measure"], 3)
        self.assertEqual(result["events"][0]["onset_tick"], 320)
        for onsets in ([], [(2800, 3800)]):
            result = apply_metadata(example(onsets), report([meter(0, 4)]), [], None, True)
            self.assertEqual(result["crop"]["original_start_tick"], 0)

    def test_auto_crop_with_unresolved_tracks_and_missing_meter(self):
        r = report([meter(0, 4)])
        r["records"].append(dict(offset=150, kind="drummer_candidate"))
        result = apply_metadata(example([(2880, 3000)]), r, [], None, True)
        self.assertEqual(result["crop"]["original_start_tick"], 0)
        with self.assertRaisesRegex(ValueError, "150"):
            apply_metadata(example([(4000, 4100)]), r, [], None, True)
        with self.assertRaisesRegex(ValueError, "meter override"):
            apply_metadata(example(), report(), [], 2, False)
        with self.assertRaisesRegex(ValueError, "off-bar"):
            apply_metadata(example(), report([meter(0, 4), meter(1800, 3)]), [], 2, False)

    def test_override_rounding(self):
        for value, expected in (("67.1649", 67), ("68.5", 69), (74, 74)):
            event, = override_events([dict(kind="tempo", tick=0, bpm=value)])
            self.assertIs(type(event["bpm"]), int)
            self.assertEqual(event["bpm"], expected)

    def test_invalid_override_and_lane_diagnostics(self):
        for values in ([meter(0, 4, 3)], [meter(0, 4), meter(0, 3)],
                       [dict(kind="tempo", tick=0, bpm="NaN")], None):
            with self.subTest(values=values), self.assertRaises(ValueError):
                override_events(values)
        # A lone flag-1 opening is insufficient to choose between competing lanes.
        lane = bytearray(68)
        lane[28] = 32
        lane[36] = 0x60
        lane[51] = 1
        lane[52:56] = (600000).to_bytes(4, "little")
        clock = dict(tempo_sequence_offsets=[0, 68], source_origin_ticks=0)
        r = project_metadata(lane + lane, clock, "MetaData.plist", None)
        self.assertEqual(r["events"], [])
        self.assertEqual(r["diagnostics"][0]["reason"], "unresolved_tempo_lane")
        r = project_metadata(lane + lane[:30], clock, "MetaData.plist", None)
        self.assertEqual(r["events"], [])
        self.assertEqual(r["diagnostics"][0]["reason"], "invalid_tempo_sequence")


PROJECT = ROOT / "input/M01 無可奈何_score.band"
REFERENCE = ROOT / "fixtures/無可奈何 v3_drums.musicxml"


@unittest.skipUnless(PROJECT.exists() and REFERENCE.exists(), "local Phase 3 evidence unavailable")
class MetadataBaseline(unittest.TestCase):
    def test_cli_tempos_match_all_reference_positions_and_values(self):
        part = ET.parse(REFERENCE).find("part")
        expected = []
        for measure in part.findall("measure"):
            for direction in measure.findall("direction"):
                sound = direction.find("sound[@tempo]")
                if sound is not None:
                    tick = (int(measure.get("number")) - 1) * 3840 + int(direction.findtext("offset", "0"))
                    expected.append((tick, Decimal(sound.get("tempo"))))
        with TemporaryDirectory() as temp:
            path = Path(temp) / "timeline.json"
            main(["inspect", str(PROJECT), "--timeline", "-o", str(path)])
            result = json.loads(path.read_text())
            tempos = [e for e in result["metadata"] if e["kind"] == "tempo"]
            self.assertEqual(len(tempos), 9)
            self.assertEqual([(e["tick"], e["raw_bpm_ten_thousandths"]) for e in tempos],
                             [(tick, int(bpm * 10000)) for tick, bpm in expected])
            self.assertEqual([(e["tick"], e["bpm"]) for e in tempos],
                             [(tick, int(bpm.to_integral_value(rounding=ROUND_HALF_UP))) for tick, bpm in expected])
            self.assertTrue(all(type(e["bpm"]) is int for e in tempos))
            self.assertEqual({e["sequence_offset"] for e in tempos}, {20703})
            self.assertEqual({e["kind"] for e in result["metadata"]}, {"tempo", "key", "meter"})
            overrides = Path(temp) / "override.json"
            overrides.write_text('[{"kind":"key","tick":0,"tonic":"D","mode":"minor"}]')
            cropped = Path(temp) / "cropped.json"
            main(["inspect", str(PROJECT), "--timeline", "--metadata-overrides", str(overrides),
                  "--start-measure", "7", "-o", str(cropped)])
            result = json.loads(cropped.read_text())
            self.assertEqual(result["crop"]["original_start_tick"], 23040)
            key = next(e for e in result["metadata"] if e["kind"] == "key")
            self.assertEqual((key["tick"], key["mode"], key["source"]), (0, "minor", "override"))


class SingleTempoLaneTests(unittest.TestCase):
    def test_discrete_and_ramp_records_are_retained(self):
        from struct import pack_into
        data = bytearray(36 + 3*32)
        pack_into("<I", data, 28, 3*32)
        for i, (flag, value) in enumerate([(0, 670000), (0x40, 637563), (0, 530000)]):
            at = 36 + i*32
            data[at] = 0x60
            data[at+15] = flag
            pack_into("<I", data, at+4, 38400+i*480)
            pack_into("<I", data, at+16, value)
        clock = dict(tempo_sequence_offsets=[0], source_origin_ticks=38400)
        def tempos():
            return [(e["tick"], e["raw_bpm_ten_thousandths"]) for e in
                    project_metadata(data, clock, "MetaData.plist", None)["events"]]
        self.assertEqual(tempos(), [(0,670000), (480,637563), (960,530000)])
        data[36+32+15] = 0x81
        self.assertEqual(tempos(), [])


    @unittest.skipUnless((ROOT/"input/M12 名二子說_score.band").exists() and
                         (ROOT/"fixtures/名二子說 v5.musicxml").exists(), "local M12 evidence unavailable")
    def test_m12_reference_through_arrangement_and_export(self):
        project = ROOT/"input/M12 名二子說_score.band"
        def marks(path):
            part = ET.parse(path).find("part")
            result = []
            for m in part.findall("measure"):
                base = (int(m.get("number"))-1)*3840
                cursor = 0
                for node in m:
                    if node.tag in ("backup","forward","note") and node.find("chord") is None:
                        cursor += int(node.findtext("duration"))*(-1 if node.tag=="backup" else 1)
                    sound = node if node.tag=="sound" else node.find("sound")
                    if sound is not None and sound.get("tempo"):
                        result.append((base+cursor+int(node.findtext("offset","0")),Decimal(sound.get("tempo"))))
            return result
        expected = marks(ROOT/"fixtures/名二子說 v5.musicxml")
        self.assertEqual(len(expected),18)
        with TemporaryDirectory() as temp:
            output = Path(temp)/"score.musicxml"
            arranged = Path(temp)/"arranged.json"
            main(["inspect", str(project), "--arranged", "-o", str(arranged)])
            events = json.loads(arranged.read_text())["tempo_directions"]
            self.assertEqual([(e["tick"], Decimal(e["raw_bpm_ten_thousandths"])/10000) for e in events], expected)
            from contextlib import redirect_stderr, redirect_stdout
            from io import StringIO
            with redirect_stderr(StringIO()), redirect_stdout(StringIO()):
                main(["convert", str(project), "-o", str(output)])
            self.assertEqual(marks(output), [(t, bpm.to_integral_value(rounding=ROUND_HALF_UP)) for t,bpm in expected])
