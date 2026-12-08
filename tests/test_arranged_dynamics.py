import json
from collections import Counter
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from band2score.cli import main
from band2score.normalization.arrangement import arrange
from band2score.normalization.directions import arrange_percussion_directions
from test_notation import model


def curve(owner, samples):
    return dict(track_id=owner, track_name="Piano",
                points=[dict(tick=t, value=v, source_offsets=[owner*100+i])
                        for i, (t, v) in enumerate(samples)])


class ArrangedDynamicsTests(unittest.TestCase):
    def test_owners_layouts_order_pairs_and_measure_filter(self):
        score = model([(0, 7680), (0, 7680), (0, 3840), (0, 7680)], 7680)
        score["regions"][0].update(track_id=1, track_name="Piano")
        score["regions"].append(dict(score["regions"][0], track_name_candidate="Line 2", track_id=2))
        for i, (e, pitch) in enumerate(zip(score["events"], [48, 72, 72, 60])):
            other = i == 3
            e.update(track_id=2 if other else 1, track_name_candidate="Line 2" if other else "Line", pitch=pitch)
        layouts = {"Line": "grand", "Line 2": "bass"}
        baseline = arrange(score, layouts)
        score["crop"] = dict(original_start_tick=3840, original_start_measure=2, automatic=False)
        score["automation"] = dict(curves=[curve(1, [(0, 35), (3840, 115), (7680, 15)]),
                                           curve(2, [(0, 95)])])
        full = arrange(score, layouts)
        for name, part in full["parts"].items():
            self.assertEqual(part["staves"], baseline["parts"][name]["staves"])
            self.assertEqual(part["name"], "Piano")
        part = full["parts"]["Line"]
        self.assertTrue(any(len(staff["voices"]) == 2 for staff in part["staves"]))
        events = part["dynamics_directions"]
        self.assertEqual([(d["kind"], d["measure"], d["offset_ticks"]) for d in events],
                         [("dynamic",1,0), ("start",1,0), ("stop",2,0), ("dynamic",2,0),
                          ("start",2,0), ("stop",2,3840), ("dynamic",2,3840)])
        self.assertTrue(all(d["track_id"] == 1 and d["staff"] == 1 and d["placement"] == "below" for d in events))
        self.assertTrue(all(d["original_tick"] == d["tick"] + 3840 for d in events))
        self.assertEqual(events[1]["pair_id"],events[2]["pair_id"])
        self.assertEqual(events[4]["pair_id"],events[5]["pair_id"])
        self.assertNotEqual(events[1]["pair_id"],events[4]["pair_id"])
        self.assertEqual(arrange(score, layouts, [2])["parts"]["Line"]["dynamics_directions"], events[2:])
        one, = full["parts"]["Line 2"]["dynamics_directions"]
        self.assertEqual((one["track_id"], one["level"], one["staff"]), (2, "f", 1))
        treble = arrange(score, {"Line":"treble"})
        self.assertEqual(treble["parts"]["Line"]["dynamics_directions"], events)

    def test_percussion_reused_owners_and_overlaps(self):
        timeline = model([], 3840)
        timeline["automation"] = dict(curves=[curve(1, [(0, 35)]), curve(2, [(0, 100)])])
        timeline["percussion"] = dict(events=[dict(note_offset=i,track_id=owner)
                                              for i,owner in enumerate((1,1,2,1,2),1)])
        def part(notes):
            symbols = [dict(start_tick=t, end_tick=t+480, notes=[dict(source_offsets=offsets)])
                       for t, offsets in notes]
            return dict(staves=[dict(voices=[dict(measures=[dict(start_tick=0, end_tick=3840, number=1,
                                                                 symbols=symbols)])])])
        parts = {"A":part([(0,[1]),(480,[2,3]),(960,[4]),(1440,[5])]), "B":part([(2400,[2])])}
        issues = arrange_percussion_directions(timeline, parts)
        self.assertEqual(issues, [dict(reason="ambiguous_part_owner", tick=480, end_tick=960, track_ids=[1,2], part="A")])
        self.assertEqual([(d["tick"],d["track_id"],d["level"]) for d in parts["A"]["dynamics_directions"]],
                         [(0,1,"p"),(1440,2,"f")])
        self.assertEqual([d["tick"] for d in parts["B"]["dynamics_directions"]], [2400])


PROJECT = Path(__file__).resolve().parents[1] / "input/M01 無可奈何_score.band"


@unittest.skipUnless(PROJECT.exists(), "local M01 project unavailable")
class LocalArrangedDynamicsTests(unittest.TestCase):
    def test_selected_drum_and_pitched_directions_match_full_arrangement(self):
        with TemporaryDirectory() as tmp, redirect_stderr(StringIO()):
            def inspect(name, *args):
                path = Path(tmp) / name
                main(["inspect", str(PROJECT), "--arranged", "--include-drums", "--start-measure", "2",
                      *args, "-o", str(path)])
                return json.loads(path.read_text())
            full = inspect("all.json")
            selected = inspect("selected.json", "--measure", "75")
        self.assertEqual(full["crop"]["original_start_tick"],3840)
        self.assertEqual(len(full["parts"]), 9)
        for name, p in full["parts"].items():
            directions = p["dynamics_directions"]
            self.assertEqual(selected["parts"][name]["dynamics_directions"],[d for d in directions if d["measure"] == 75])
            self.assertTrue(all([b["number"] for b in v["measures"]] == [75]
                                for s in selected["parts"][name]["staves"] for v in s["voices"]))
            self.assertEqual(Counter(d["pair_id"] for d in directions if d["kind"]=="start"),
                             Counter(d["pair_id"] for d in directions if d["kind"]=="stop"))
        for name in ("Drummer", "Drummer - Pop Songwriter"):
            self.assertTrue(full["parts"][name]["dynamics_directions"])
        self.assertTrue(any(d["reason"]=="ambiguous_part_owner" for d in full["arrangement_diagnostics"]))
