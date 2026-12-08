import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from band2score.cli import inspect_project, main
from band2score.timeline.automation import volume_timeline
from band2score.timeline.placement import build_timeline


def lane(owner, positions):
    offset = owner * 100
    return dict(kind="automation", track_id=owner, track_name="Piano", offset=offset,
                region_id=owner + 1, sequence_id=owner + 2, sequence_offset=offset + 10,
                automation=dict(diagnostics=[], cells=[
                    dict(kind="volume", project_tick_candidate=t, value=v, offset=offset + 46 + 16*i)
                    for i, (t, v) in enumerate(positions)]))


def report(records):
    return dict(selected="ProjectData", sha256="test", warnings=[], records=records,
                metadata_candidates=dict(ticks_per_quarter=960, source_origin_ticks=38400),
                metadata=dict(events=[dict(kind="meter", tick=0, beats=4, beat_type=4),
                                      dict(kind="meter", tick=3840, beats=3, beat_type=4)]))


class VolumeTimelineTests(unittest.TestCase):
    def test_shared_cut_in_changed_meter_clips_sustain_and_carries_ramp(self):
        pitched = dict(kind="pitched", track_id=1, name="Piano", offset=10, sequence_id=3,
                       region_id=2, sequence_offset=20, playback_flag_candidate=4,
                       timing_candidates=dict(start_ticks=6000, length_ticks=2000, source_offset_ticks=200),
                       notes=[dict(offset=30, source_tick=38600, duration_ticks=1800,
                                   pitch=60, velocity_candidate=90)])
        # Original measure 3 starts at 3840 + 2880 ticks after the meter change.
        raw = report([pitched, lane(1, [(6000.5, 40), (7439.5, 100)]), lane(2, [(0, 30)])])
        timeline = build_timeline(raw, start_measure=3)
        self.assertEqual(timeline["crop"], dict(original_start_measure=3, original_start_tick=6720,
                                               automatic=False))
        note, = timeline["events"]
        self.assertEqual((note["onset_tick"], note["end_tick"]), (0, 1080))
        first, second = timeline["automation"]["curves"]
        self.assertEqual(first["points"], [
            dict(tick=0, original_tick=6720, boundary_state="interpolated", value=70, source_offsets=[146,162]),
            dict(tick=719.5, original_tick=7439.5, value=100, source_offsets=[162])])
        self.assertEqual(second["points"][0], dict(tick=0, original_tick=6720, boundary_state="held",
                                                  value=30, source_offsets=[246]))
        auto = build_timeline(raw, auto_crop=True)
        self.assertEqual(auto["crop"], dict(original_start_measure=2, original_start_tick=3840, automatic=True))
        self.assertEqual(auto["automation"]["curves"][0]["points"][0]["tick"], 2160.5)
        self.assertEqual(build_timeline(raw, start_measure=1)["crop"]["original_start_tick"], 0)

    def test_exact_boundary_and_unresolved_same_tick_values(self):
        record = lane(1, [(6, 70), (3, 10), (3, 10), (5, 50), (5, 55)])
        for cut, expected in [(3, 10), (4, None), (5, None), (6, 70), (7, 70)]:
            with self.subTest(cut=cut):
                result = volume_timeline([record], cut)
                first = result["curves"][0]["points"][0]
                self.assertEqual((first["tick"], first["original_tick"], first["value"]), (0, cut, expected))
                self.assertEqual(result["diagnostics"][0]["source_offsets"], [194, 210])
                if cut == 3:
                    self.assertEqual(first["source_offsets"], [162, 178])
                    self.assertNotIn("boundary_state", first)

    def test_ambiguous_or_malformed_lanes_are_diagnosed(self):
        bad = lane(2, [(0, 50)])
        bad["automation"]["diagnostics"].append(dict(reason="missing_terminator", offset=262))
        records = [lane(1, [(0, 45)]), dict(lane(1, [(0, 88)]), offset=400), bad]
        result = volume_timeline(records, 0)
        self.assertFalse(result["curves"])
        self.assertEqual({d["reason"] for d in result["diagnostics"]},
                         {"ambiguous_volume_blocks", "missing_terminator"})
        self.assertEqual(volume_timeline([], 0), dict(curves=[], diagnostics=[]))


ROOT = Path(__file__).resolve().parents[1]
M01 = ROOT / "input/M01 無可奈何_score.band"
M11 = ROOT / "input/M11.5 三夢記_score.band"


class LocalVolumeTimelineTests(unittest.TestCase):
    @unittest.skipUnless(M01.exists(), "local M01 project absent")
    def test_cli_records_cut_and_reconciles_every_surviving_sample(self):
        with TemporaryDirectory() as temp:
            def inspect(name, *args):
                path = Path(temp)/name
                main(["inspect", str(M01), *args, "-o", str(path)])
                return json.loads(path.read_text())
            full = inspect("full.json", "--timeline")
            cropped = inspect("cropped.json", "--start-measure", "17")
        cut = cropped["crop"]["original_start_tick"]
        self.assertEqual(cut, 61440)
        curves = full["automation"]["curves"]
        self.assertEqual(sum(len(c["points"]) for c in curves), 15075)
        for original, shifted in zip(curves, cropped["automation"]["curves"], strict=True):
            self.assertEqual(original["track_id"], shifted["track_id"])
            self.assertEqual([dict(p, tick=p["tick"] - cut) for p in original["points"] if p["tick"] >= cut],
                             [p for p in shifted["points"] if "boundary_state" not in p])
            if original["track_name"] == "Flute":
                left = max((p for p in original["points"] if p["tick"] < cut), key=lambda p: p["tick"])
                right = next(p for p in original["points"] if p["tick"] > cut)
                self.assertAlmostEqual(shifted["points"][0]["value"], left["value"] +
                                       (right["value"] - left["value"]) * (cut-left["tick"])/(right["tick"]-left["tick"]))

    @unittest.skipUnless(M11.exists(), "local repeated and trimmed regions absent")
    def test_project_automation_through_trimmed_and_looped_regions(self):
        raw = inspect_project(M11)
        timeline = build_timeline(raw)
        curve = next(c for c in timeline["automation"]["curves"] if c["track_name"] == "Guzheng")
        source = next(r for r in raw["records"] if r["offset"] == curve["region_offset"])
        self.assertEqual([(p["tick"], p["source_offsets"]) for p in curve["points"]],
                         [(c["project_tick_candidate"], [c["offset"]]) for c in source["automation"]["cells"]
                          if c["kind"] == "volume"])
        trim, loop = (next(r for r in timeline["regions"] if r["region_id"] == rid) for rid in (72, 80))
        self.assertEqual((trim["source_offset_ticks"], loop["loop_period_ticks"]), (1920, 240))
        self.assertTrue(any(trim["start_ticks"] <= p["tick"] < loop["start_ticks"] for p in curve["points"]))
        self.assertTrue(any(loop["start_ticks"] + 240 <= p["tick"] < loop["start_ticks"] + 480
                            for p in curve["points"]))
        partial = next(r for r in timeline["regions"] if r["region_id"] == 84)
        period = partial["loop_period_ticks"]
        cycles, remainder = divmod(partial["length_ticks"], period)
        self.assertEqual((cycles, remainder), (3, period // 2))
        tail_start = partial["start_ticks"] + cycles * period
        piano = next(c for c in timeline["automation"]["curves"] if c["track_id"] == partial["track_id"])
        tail = [p for p in piano["points"] if tail_start <= p["tick"] < tail_start + remainder]
        self.assertTrue(tail)
        block = next(r for r in raw["records"] if r["offset"] == piano["region_offset"])
        self.assertEqual([p["source_offsets"] for p in tail],
                         [[c["offset"]] for c in block["automation"]["cells"] if c["kind"] == "volume"
                          and tail_start <= c["project_tick_candidate"] < tail_start + remainder])
