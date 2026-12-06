from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.normalization.notation import notation


def model(intervals, end, beats=4, unit=4):
    events = [dict(onset_tick=a, end_tick=b, track_name_candidate="Line", pitch=60, iteration=0,
                   region_offset=12, sequence_offset=34, note_offset=i, tuplet=None, grid_ticks=240)
              for i, (a, b) in enumerate(intervals)]
    return dict(events=events, regions=[dict(start_ticks=0, length_ticks=end, track_name_candidate="Line")],
                ticks_per_quarter_candidate=960, sha256="synthetic", metadata=[
                    dict(kind="meter", tick=0, beats=beats, beat_type=unit)],
                rhythm_diagnostics=[], diagnostics=[], inspection_warnings=[], metadata_diagnostics=[])


def check_measures(test, bars):
    reconstructed = defaultdict(list)
    for bar in bars:
        cursor = bar["start_tick"]
        for s in bar["symbols"]:
            test.assertEqual(s["start_tick"], cursor)
            cursor = s["end_tick"]
            test.assertGreater(cursor, s["start_tick"])
            if s["kind"] == "unresolved":
                continue
            if s.get("full_measure"):
                test.assertEqual(len(bar["symbols"]), 1)
                continue
            base = {"whole": 3840, "half": 1920, "quarter": 960, "eighth": 480, "16th": 240,
                    "32nd": 120, "64th": 60}[s["type"]]
            duration = base * sum(Fraction(1, 2**i) for i in range(s["dots"] + 1))
            if "tuplet" in s:
                duration *= Fraction(s["tuplet"]["normal"], s["tuplet"]["actual"])
            test.assertEqual(duration, cursor - s["start_tick"])
            if s["kind"] == "note":
                reconstructed[tuple(s["occurrence"].values())].append(s)
        test.assertEqual(cursor, bar["end_tick"])
    result = {}
    for occurrence, pieces in reconstructed.items():
        test.assertFalse(pieces[0]["tie_stop"])
        test.assertFalse(pieces[-1]["tie_start"])
        for left, right in zip(pieces, pieces[1:]):
            test.assertTrue(left["tie_start"] and right["tie_stop"])
            test.assertEqual(left["end_tick"], right["start_tick"])
            test.assertEqual(left["pitch"], right["pitch"])
        result[occurrence] = (pieces[0]["start_tick"], pieces[-1]["end_tick"], pieces[0]["pitch"])
    return result


class NotationTests(unittest.TestCase):
    def test_sustain_reattack_rests_and_meter_change(self):
        source = model([(0, 1920), (1920, 4800), (4800, 5280)], 9600)
        source["metadata"].append(dict(kind="meter", tick=3840, beats=6, beat_type=8))
        bars = notation(source)["tracks"]["Line"]
        self.assertEqual([(b["start_tick"], b["end_tick"]) for b in bars], [(0,3840),(3840,6720),(6720,9600)])
        self.assertEqual(bars[0]["symbols"][0]["type"], "half")
        self.assertFalse(bars[0]["symbols"][0]["tie_start"])
        self.assertTrue(bars[0]["symbols"][1]["tie_start"])
        self.assertTrue(bars[-1]["symbols"][0]["full_measure"])
        self.assertEqual(len(check_measures(self, bars)), 3)

    def test_compound_and_secondary_beams(self):
        bars = notation(model([(i*480,(i+1)*480) for i in range(6)], 2880, 6, 8))["tracks"]["Line"]
        self.assertEqual([s["beams"] for s in bars[0]["symbols"]], [["begin"], ["continue"], ["end"]]*2)
        check_measures(self, bars)
        symbols = notation(model([(0,240),(240,480),(480,960)], 3840))["tracks"]["Line"][0]["symbols"]
        self.assertEqual([s["beams"] for s in symbols[:3]], [["begin","begin"],["continue","end"],["end"]])

    def test_unresolved_overlap_and_unspellable_tie_chain(self):
        result = notation(model([(0,960),(480,1440),(1920,3841)], 7680))
        self.assertEqual({d["reason"] for d in result["notation_diagnostics"]},
                         {"requires_voice_assignment","unspellable_interval"})
        self.assertEqual(check_measures(self, result["tracks"]["Line"]), {})
        overlap = result["notation_diagnostics"][0]
        self.assertEqual([e["note_offset"] for e in overlap["events"]], [0,1])

    def test_polyphonic_tuplet_is_explicitly_deferred(self):
        source = model([(0,160), (160,320), (180,300), (320,480)], 3840)
        for event, slot in zip(source["events"], (0,1,None,2)):
            if slot is not None:
                event.update(tuplet=dict(actual=3, normal=2, group_start_tick=0, slot=slot), grid_ticks=160)
        result = notation(source)
        self.assertIn("incomplete_tuplet", [d["reason"] for d in result["notation_diagnostics"]])
        self.assertEqual(check_measures(self, result["tracks"]["Line"]), {})
        self.assertFalse(any("tuplet" in s for s in result["tracks"]["Line"][0]["symbols"]))

    def test_meter_and_measure_errors(self):
        source = model([], 3840)
        with self.assertRaisesRegex(ValueError, "outside"):
            notation(source, [2])
        source["metadata"].append(dict(kind="meter", tick=960, beats=3, beat_type=4))
        with self.assertRaisesRegex(ValueError, "Off-bar"):
            notation(source)
        source["metadata"] = []
        with self.assertRaisesRegex(ValueError, "opening meter"):
            notation(source)


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"
REFERENCE = ROOT / "fixtures/無可奈何 v3_drums.musicxml"


@unittest.skipUnless(PROJECT.exists() and REFERENCE.exists(), "local notation evidence unavailable")
class BaselineTests(unittest.TestCase):
    def test_reconstruction_tuplets_and_reference_passages(self):
        with TemporaryDirectory() as temp:
            reports = []
            for index, args in enumerate((["--normalized"], ["--notation"], ["--notation","--measure","75"])):
                output = Path(temp) / f"{index}.json"
                main(["inspect", str(PROJECT), *args, "-o", str(output)])
                reports.append(json.loads(output.read_text()))
        rhythm, score, filtered = reports
        supported = {}
        for bars in score["tracks"].values():
            supported.update(check_measures(self, bars))
        deferred = set()
        for d in score["notation_diagnostics"]:
            for e in d.get("events", []):
                deferred.add(tuple(e[k] for k in ("region_offset","sequence_offset","note_offset","iteration")))
        expected = {tuple(e[k] for k in ("region_offset","sequence_offset","note_offset","iteration")):
                    (e["onset_tick"],e["end_tick"],e["pitch"]) for e in rhythm["events"]}
        self.assertEqual(supported.keys() | deferred, expected.keys())
        self.assertFalse(supported.keys() & deferred)
        for key, value in supported.items():
            self.assertEqual(value, expected[key])
        for number in [*range(67,76),85]:
            tokens = score["tracks"]["Arpeggios"][number-1]["symbols"]
            notes = [s for s in tokens if s["kind"]=="note"]
            self.assertEqual(len(notes), 3 if number==75 else 24)
            for i,s in enumerate(notes):
                self.assertEqual((s["type"],s["tuplet"]["start"],s["tuplet"]["stop"]), ("16th",i%3==0,i%3==2))
                self.assertEqual(s["beams"], [["begin"]*2,["continue"]*2,["end"]*2][i%3])
        self.assertEqual(filtered["tracks"]["Arpeggios"], [score["tracks"]["Arpeggios"][74]])
        ref = ET.parse(REFERENCE)
        for name, number, old, new in [("Flute",19,6,1),("Melody",18,3,1)]:
            part = next(p for s,p in zip(ref.findall("part-list/score-part"),ref.findall("part")) if s.findtext("part-name")==name)
            self.assertEqual(len(part.findall("measure")[number-1].findall("note/tie[@type='start']")),old)
            self.assertEqual(sum(s.get("tie_start",False) for s in score["tracks"][name][number-1]["symbols"]),new)
