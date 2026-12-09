import json
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from band2score.cli import main
from band2score.normalization.dynamics import DynamicsSettings, interpret_dynamics
from band2score.timeline.placement import build_timeline
from test_volume_timeline import lane, report


def interpreted(samples, spans=((0, 3840),), *, settings=DynamicsSettings(), beats=4, unit=4, quarter=960):
    timeline = dict(automation=dict(curves=[dict(track_id=1, track_name="Piano", points=[
        dict(tick=t, value=v, source_offsets=[i]) for i, (t, v) in enumerate(samples)])]),
        events=[dict(track_id=1, onset_tick=start, end_tick=end) for start, end in spans],
        ticks_per_quarter_candidate=quarter, metadata=[dict(kind="meter", tick=0, beats=beats, beat_type=unit)],
        percussion=dict(events=[]))
    return interpret_dynamics(timeline, settings)["tracks"][0]


def marks(track):
    return [(e["tick"], e["level"]) for e in track["events"] if e["kind"] == "dynamic"]


def wedges(track):
    return [(e["tick"], e["end_tick"], e["direction"]) for e in track["events"] if e["kind"] == "hairpin"]


class DynamicsTests(unittest.TestCase):
    def test_constant_thresholds_and_duplicate_levels(self):
        for value, level in zip((0, 15, 35, 55, 75, 95, 115), ("ppp", "pp", "p", "mp", "mf", "f", "ff")):
            with self.subTest(value=value):
                tr = interpreted([(0, value)], spans=[(0, 2000), (4000, 5000)])
                self.assertEqual(marks(tr), [(0, level)])
                self.assertFalse(wedges(tr))
        jitter = interpreted([(0, 74), (800, 76), (900, 73), (1600, 76)])
        self.assertEqual(marks(jitter), [(0, "mp")])
        self.assertFalse(wedges(jitter))

    def test_ramp_sustain_peak_and_cross_bar(self):
        tr = interpreted([(0, 35), (960, 55), (1920, 75), (4800, 15)],
                         spans=[(0, 1920), (960, 3000), (3000, 5000)])
        self.assertEqual(wedges(tr), [(0, 1920, "crescendo"), (1920, 4800, "diminuendo")])
        self.assertEqual(marks(tr), [(0, "p"), (1920, "mf"), (4800, "pp")])
        self.assertEqual(tr["sounding_intervals"], [(0, 5000)])
        self.assertTrue(all(e["source_offsets"] for e in tr["events"]))

    def test_abrupt_up_down_and_short_ramps(self):
        tr = interpreted([(0, 30), (959, 30), (960, 90), (1919, 90), (1920, 30)])
        self.assertEqual(marks(tr), [(0, "pp"), (960, "mf"), (1920, "pp")])
        self.assertFalse(wedges(tr))
        for duration, change, count in [(479, 10, 0), (480, 10, 1), (480, 9, 0)]:
            tr = interpreted([(0, 70), (duration, 70 + change)], spans=[(0, duration)])
            self.assertEqual(len(wedges(tr)), count)

    def test_compound_beat_and_project_resolution(self):
        for duration, count in [(719, 0), (720, 1)]:
            tr = interpreted([(0, 60), (duration, 100)], spans=[(0, duration)], beats=6, unit=8)
            self.assertEqual(len(wedges(tr)), count)
        self.assertEqual(wedges(interpreted([(0, 40), (240, 100)], quarter=480)),
                         [(0, 240, "crescendo")])

    def test_articulated_ramp_preserves_short_gates_and_breaks_at_real_rests(self):
        spans = [(0, 445), (480, 920), (960, 1440)]
        tr = interpreted([(0, 35), (1440, 95)], spans=spans)
        self.assertEqual(wedges(tr), [(0, 1440, "crescendo")])
        self.assertEqual(tr["sounding_intervals"], spans)
        tr = interpreted([(0, 35), (1440, 95)], spans=[(0, 480), (600, 1440)])
        self.assertFalse(any(a < 480 and b > 600 for a, b, _ in wedges(tr)))
        tr = interpreted([(0, 35), (445, 35), (480, 95), (960, 95)], spans=spans)
        self.assertFalse(wedges(tr))
        self.assertEqual(marks(tr), [(0, "p"), (480, "f")])

    def test_reentry_uses_effective_state_and_conflicts_break_interpolation(self):
        tr = interpreted([(0, 40), (960, 40), (1920, 100), (2400, 100)],
                         spans=[(0, 600), (2400, 3000)])
        self.assertEqual(marks(tr), [(0, "p"), (2400, "f")])
        self.assertFalse(wedges(tr))
        self.assertIn("silence", {d["reason"] for d in tr["decisions"]})
        tr = interpreted([(0, 30), (480, None), (960, 100), (1920, 30)])
        self.assertEqual(wedges(tr), [(960, 1920, "diminuendo")])
        self.assertEqual(marks(tr), [(0, "pp"), (960, "f"), (1920, "pp")])

    def test_release_step_waits_for_reentry_and_late_fractional_anchor_is_audible(self):
        tr = interpreted([(0, 30), (959, 30), (960, 90)], spans=[(0, 960), (2400, 3840)])
        self.assertEqual(marks(tr), [(0, "pp"), (2400, "mf")])
        tr = interpreted([(15.5, 75)], spans=[(0, 100)])
        self.assertEqual(marks(tr), [(16, "mf")])

    def test_collapsed_grid_and_conflicting_discrete_marks(self):
        tr = interpreted([(10, 35), (500, 95), (990, 35)],
                         settings=DynamicsSettings(grid_quarters=4))
        self.assertEqual(wedges(tr), [(10, 500, "crescendo"), (500, 990, "diminuendo")])
        tr = interpreted([(0, 30), (20, 90), (40, 50)])
        self.assertEqual(marks(tr), [(0, "p")])
        self.assertIn("superseded_at_tick", {d["reason"] for d in tr["decisions"]})

    def test_crop_inside_ramp_and_independent_tracks(self):
        def note(owner):
            return dict(kind="pitched", track_id=owner, name="Piano", offset=owner+5, sequence_offset=owner+10,
                        sequence_id=1, region_id=2, playback_flag_candidate=4,
                        timing_candidates=dict(start_ticks=0, source_offset_ticks=0, length_ticks=7680),
                        notes=[dict(source_tick=38400, duration_ticks=7680, pitch=60,
                                    velocity_candidate=80, offset=owner+15)])
        raw = report([note(1), note(2), lane(1, [(0, 35), (7680, 115)]), lane(2, [(0, 15)])])
        tr, other = interpret_dynamics(build_timeline(raw, start_measure=2))["tracks"]
        self.assertEqual(marks(tr), [(0, "mf"), (3840, "ff")])
        self.assertEqual(marks(other), [(0, "pp")])
        wedge, = [e for e in tr["events"] if e["kind"] == "hairpin"]
        self.assertEqual((wedge["original_tick"], wedge["original_end_tick"]), (3840, 7680))
        self.assertEqual(interpret_dynamics(build_timeline(report([note(1)])))["tracks"], [])


ROOT = Path(__file__).resolve().parents[1]
M01 = ROOT / "input/M01 無可奈何_score.band"
REFERENCE = ROOT / "fixtures/M01_dynamics_experiment.json"


@unittest.skipUnless(M01.exists() and REFERENCE.exists(), "local M01 sources unavailable")
class DynamicsBaseline(unittest.TestCase):
    def test_cli_matches_every_flute_and_strings_direction(self):
        with TemporaryDirectory() as temp:
            out = Path(temp) / "dynamics.json"
            main(["inspect", str(M01), "--dynamics", "-o", str(out)])
            tracks = json.loads(out.read_text())["dynamics"]["tracks"]
        ref = json.loads(REFERENCE.read_text())["parts"]
        by_name = {t["track_name"]: t for t in tracks}
        for name in ("Flute", "Strings"):
            actual = []
            for event in by_name[name]["events"]:
                if event["kind"] == "hairpin":
                    actual.extend([(event["tick"], "start", event["direction"]), (event["end_tick"], "stop", "stop")])
                else:
                    actual.append((event["tick"], "dynamic", event["level"]))
            for (tick, kind, value), (old, typ, val, _) in zip(sorted(actual), sorted(ref[name]["events"]), strict=True):
                self.assertEqual((kind, value), (typ, val))
                self.assertLessEqual(abs(tick-old), 1)
        # The two wedges in the reference Arpeggios part span separately gated Piano2 triplets.
        old_arps = ref["Arpeggios"]["events"]
        self.assertEqual(wedges(by_name["Piano2"]),
                         [(a[0], b[0], a[2]) for a, b in pairwise(old_arps) if a[1] == "start" and b[1] == "stop"])
        self.assertTrue(marks(by_name["Drummer1"]))
        self.assertTrue(marks(by_name["Drummer2"]))
