from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.normalization.rhythm import normalize


def timeline(intervals):
    return dict(ticks_per_quarter_candidate=960, regions=[dict(offset=1, start_ticks=0, length_ticks=7680)],
                events=[dict(region_offset=1, iteration=0, note_offset=i, pitch=64, sequence_offset=9,
                             velocity_candidate=80, track_name_candidate="Strings", source_tick=start+38400,
                             source_duration_ticks=end-start, onset_tick=start, end_tick=end)
                        for i, (start, end) in enumerate(intervals)], diagnostics=[])


class RhythmTests(unittest.TestCase):
    def test_sustain_and_reattacks(self):
        source = timeline([(0, 1440), (1442, 1670), (1681, 1922)])
        original = deepcopy(source)
        result = normalize(source)
        self.assertEqual(source, original)
        self.assertEqual([(e["onset_tick"], e["end_tick"]) for e in result["events"]],
                         [(0, 1440), (1440, 1680), (1680, 1920)])
        self.assertEqual(result["events"][1]["end_delta_ticks"], 10)
        self.assertTrue(all(e["tuplet"] is None for e in result["events"]))

    def test_binary_then_ternary_then_binary(self):
        starts = [0, 240, 480, 720, 960, 1120, 1280, 1440, 1600, 1760, 1920, 2160, 2400]
        events = normalize(timeline([(t, t + (160 if 960 <= t < 1920 else 240)) for t in starts]))["events"]
        groups = [e["tuplet"] for e in events]
        self.assertEqual([bool(g) for g in groups], [False]*4 + [True]*6 + [False]*3)
        self.assertEqual([g["slot"] for g in groups if g], [0, 1, 2]*2)
        # Two uneven attacks and a chord cannot establish a full triplet group.
        sparse = normalize(timeline([(0, 150), (162, 310), (162, 312)]))
        self.assertTrue(all(e["tuplet"] is None for e in sparse["events"]))

    def test_fine_grid_short_articulations_and_collision(self):
        result = normalize(timeline([(0, 120), (122, 132), (240, 400), (470, 500), (480, 512)]), "1/32")
        self.assertEqual(result["events"][0]["grid_ticks"], 120)
        short = result["events"][1]
        self.assertEqual(short["end_tick"] - short["onset_tick"], 10)
        self.assertLess(result["events"][2]["end_tick"], 470)
        self.assertEqual([e["onset_tick"] for e in result["events"][-2:]], [470, 480])
        self.assertIn("same_pitch_grid_collision", [d["reason"] for d in result["rhythm_diagnostics"]])

    def test_short_region_edge_note_survives_without_clipping_evidence(self):
        source = timeline([(954, 960), (960, 1120)])
        source["regions"][0]["length_ticks"] = 960
        source["regions"].append(dict(offset=2, start_ticks=960, length_ticks=1920))
        source["events"][1]["region_offset"] = 2
        normalized = normalize(source)["events"]
        self.assertEqual(len(normalized), 2)
        self.assertEqual((normalized[0]["onset_tick"], normalized[0]["end_tick"]), (954, 960))


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"
REFERENCE = ROOT / "fixtures/無可奈何 v3_drums.musicxml"


@unittest.skipUnless(PROJECT.exists() and REFERENCE.exists(), "local rhythm baseline unavailable")
class RhythmBaseline(unittest.TestCase):
    def test_cli_matches_accepted_triplets_and_accounts_for_every_event(self):
        with TemporaryDirectory() as temp:
            outputs = []
            for i, view in enumerate(("--timeline", "--normalized", "--normalized")):
                path = Path(temp) / f"{i}.json"
                main(["inspect", str(PROJECT), view, "-o", str(path)])
                outputs.append(path.read_bytes())
        self.assertEqual(outputs[1], outputs[2])
        raw, result = map(json.loads, outputs[:2])
        def occurrence(event):
            return event["region_offset"], event["note_offset"], event["iteration"]
        suppressed = [d["event"] for d in result["rhythm_diagnostics"] if "event" in d]
        self.assertEqual([(e["note_offset"], e["end_tick"] - e["onset_tick"]) for e in suppressed], [(808582, 6)])
        self.assertEqual(Counter(map(occurrence, raw["events"])), Counter(map(occurrence, result["events"] + suppressed)))
        root = ET.parse(REFERENCE)
        part_id = next(p.get("id") for p in root.findall("part-list/score-part") if p.findtext("part-name") == "Arpeggios")
        part = root.find(f"part[@id='{part_id}']")
        for number in [*range(67, 76), 85]:
            measure = part.find(f"measure[@number='{number}']")
            start = (number - 1) * 3840
            expected = []
            pos = start
            for note in measure.findall("note"):
                duration = int(note.findtext("duration"))
                if note.find("pitch") is not None:
                    step = note.findtext("pitch/step")
                    pitch = (int(note.findtext("pitch/octave"))+1)*12 + dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)[step]
                    pitch += int(note.findtext("pitch/alter", "0"))
                    expected.append((pos, pos+duration, pitch))
                    self.assertEqual(note.findtext("time-modification/actual-notes"), "3")
                pos += duration
            actual = [e for e in result["events"] if start <= e["onset_tick"] < start+3840
                      and e["track_name_candidate"] == "Arpeggios"]
            self.assertEqual([(e["onset_tick"], e["end_tick"], e["pitch"]) for e in actual], expected)
            for i, e in enumerate(actual):
                self.assertEqual(e["tuplet"], dict(actual=3, normal=2, group_start_tick=start+i//3*480, slot=i%3))
