from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from band2score.cli import main
from band2score.timeline.placement import Region, build_timeline, place_region

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"
LEGACY = ROOT / "phase_0_scripts"


def note(offset, tick, duration):
    return dict(offset=offset, source_tick=tick, duration_ticks=duration, pitch=61, velocity_candidate=88)


class PlacementTests(unittest.TestCase):
    region = Region(offset=10, region_id=1, track_name_candidate="Piano", sequence_offset=20,
                    sequence_id=2, start_ticks=200, length_ticks=20, source_offset_ticks=5)

    def test_trim_and_half_open_boundaries(self):
        # Origin 100 plus source offset 5 gives a source window of [105, 125).
        notes = [note(1, 100, 5), note(2, 101, 8), note(3, 105, 20),
                 note(4, 122, 8), note(5, 125, 1), note(6, 99, 40)]
        events, changes = place_region(self.region, {20: notes}, 100)
        self.assertEqual([(e["note_offset"], e["onset_tick"], e["end_tick"]) for e in events],
                         [(2, 200, 204), (3, 200, 220), (4, 217, 220), (6, 200, 220)])
        self.assertEqual([(c["note_offset"], c["reason"]) for c in changes],
                         [(1, "outside_playback_window"), (2, "clipped"), (4, "clipped"),
                          (5, "outside_playback_window"), (6, "clipped")])
        self.assertEqual((changes[-1]["removed_start_ticks"], changes[-1]["removed_end_ticks"]), (6, 14))
        self.assertEqual((events[-1]["source_tick"], events[-1]["source_duration_ticks"]), (99, 40))

    def test_source_reuse_overlapping_attacks_and_partial_loop(self):
        sources = {20: [note(50, 105, 3), note(60, 110, 7)]}
        loop = replace(self.region, length_ticks=22, loop_period_ticks=8)
        events, _ = place_region(loop, sources, 100)
        self.assertEqual([(e["iteration"], e["onset_tick"], e["end_tick"]) for e in events],
                         [(0, 200, 203), (0, 205, 208), (1, 208, 211), (1, 213, 216),
                          (2, 216, 219), (2, 221, 222)])
        other = replace(self.region, offset=11, start_ticks=208)
        overlapping, _ = place_region(other, sources, 100)
        same_attack = [e for e in events + overlapping if e["onset_tick"] == 208]
        self.assertEqual([(e["region_offset"], e["note_offset"]) for e in same_attack], [(10, 50), (11, 50)])

    def test_empty_region_and_unresolved_source(self):
        events, changes = place_region(replace(self.region, length_ticks=0), {20: [note(1, 105, 1)]}, 100)
        self.assertEqual(events, [])
        self.assertEqual(changes[0]["reason"], "outside_playback_window")
        self.assertEqual(place_region(self.region, {}, 100)[1][0]["reason"], "unresolved_source")

    def test_unresolved_region_diagnostics(self):
        record = dict(offset=1, sequence_offset=20, kind="pitched", notes=[note(30, 100, 10)])
        timing = dict(start_ticks=0, length_ticks=24, source_offset_ticks=0)
        report = dict(records=[record, dict(record, offset=2, timing_candidates=timing, playback_flag_candidate=22),
                               dict(record, offset=3, timing_candidates=timing, playback_flag_candidate=7)],
                      metadata_candidates=dict(ticks_per_quarter=960, source_origin_ticks=100),
                      selected="ProjectData", sha256="example", warnings=[])
        timeline = build_timeline(report)
        self.assertEqual(timeline["events"], [])
        self.assertEqual([d["reason"] for d in timeline["diagnostics"]],
                         ["missing_region_timing", "unresolved_loop_period", "unsupported_playback_flag"])
        self.assertTrue(all(d["unplaced_note_offsets"] == [30] for d in timeline["diagnostics"]))


@unittest.skipUnless(PROJECT.is_dir() and (LEGACY / "band_score_v02.py").exists(), "local baseline unavailable")
class ProjectTimelineTests(unittest.TestCase):
    def test_public_cli_parity_and_pre_quantization_baseline(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            archive = directory / "project.zip"
            with ZipFile(archive, "w") as z:
                for path in PROJECT.rglob("*"):
                    if path.is_file():
                        z.write(path, path.relative_to(PROJECT.parent))
            outputs = []
            for index, project in enumerate([PROJECT, archive, PROJECT]):
                output = directory / f"{index}.json"
                main(["inspect", str(project), "--timeline", "--output", str(output)])
                outputs.append(output.read_bytes())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[0], outputs[2])
        timeline = json.loads(outputs[0])
        with patch.object(sys, "path", [str(LEGACY), *sys.path]):
            from band_score_v02 import extract, load
            tracks, _, _, _ = extract(load(PROJECT))
        expected = Counter((name, *entry) for name, entries in tracks.items() for entry in entries)
        events = timeline["events"]
        # The legacy extractor labels events by region rather than by track.
        from band2score.parser.decoder import decode
        records = decode((PROJECT / "Alternatives/000/ProjectData").read_bytes())["records"]
        labels = {r["offset"]: r["name"] for r in records}
        actual = Counter((labels[e["region_offset"]], e["onset_tick"], e["end_tick"], e["pitch"]) for e in events)
        self.assertEqual(expected, actual)
        self.assertEqual(len(timeline["regions"]), 27)
        self.assertEqual(len(events), 1596)
        self.assertEqual(Counter(d["reason"] for d in timeline["diagnostics"]),
                         {"clipped": 1, "outside_playback_window": 2})
        identities = {(e["region_offset"], e["iteration"], e["note_offset"]) for e in events}
        self.assertEqual(len(identities), len(events))
        omitted = {(d["region_offset"], d["iteration"], d["note_offset"]) for d in timeline["diagnostics"]
                   if d["reason"] == "outside_playback_window"}
        self.assertEqual(len(identities | omitted), 1598)


class EmbeddedLoopTests(unittest.TestCase):
    def test_project_loop_windows_and_partial_last_cycle(self):
        from band2score.parser.decoder import decode

        project = next((ROOT / "input").glob("M09*/Alternatives/000/ProjectData"), None)
        if project is None:
            self.skipTest("local loop project unavailable")
        report = decode(project.read_bytes())
        timeline = build_timeline(dict(report, selected="ProjectData", sha256="local"))
        loops = [r for r in timeline["regions"] if r["loop_period_ticks"]]
        self.assertEqual(len(loops), 19)
        self.assertFalse(any("unplaced_note_offsets" in d for d in timeline["diagnostics"]))
        for r in loops:
            events = [e for e in timeline["events"] if e["region_offset"] == r["offset"]]
            period, length = r["loop_period_ticks"], r["length_ticks"]
            if r["track_name_candidate"] == "Guzheng":
                self.assertIn(period, (960, 1920))
                self.assertEqual(length, 4 * period)
            elif r["track_name_candidate"] == "Taiko Drums":
                self.assertEqual(period, 3840)
                self.assertIn(length, (96000, 23040))
            else:
                self.assertEqual((period, length, len(events)), (3840, 228960, 239))
            self.assertEqual(max(e["end_tick"] for e in events), r["start_ticks"] + length)

    def test_flag_23_arrangement_entry_for_flag_22_region(self):
        from struct import pack_into
        from band2score.parser.decoder import SEQUENCE, attach_loop_spans

        header = bytearray(36)
        header[:14] = SEQUENCE + bytes.fromhex("1700000004000000")
        pack_into("<I", header, 28, 48)
        entry = bytearray(48)
        pack_into("<III", entry, 0, 32, 122880 + 34560, 84)
        entry[13], entry[23], entry[39] = 23, 0x89, 0x88
        pack_into("<II", entry, 28, 26880, 84)
        timing = dict(start_ticks=122880, length_ticks=7680, source_offset_ticks=0)
        region = dict(region_id=84, kind="pitched", playback_flag_candidate=22,
                      timing_candidates=timing, offset=1, sequence_offset=2, sequence_id=3,
                      name="Piano", notes=[note(4, 38400, 7680)])
        attach_loop_spans(header + entry, [region])
        report = dict(records=[region], selected="ProjectData", sha256="example", warnings=[],
                      metadata_candidates=dict(ticks_per_quarter=960, source_origin_ticks=38400))
        events = build_timeline(report)["events"]
        self.assertEqual([(e["onset_tick"], e["end_tick"]) for e in events],
                         [(122880, 130560), (130560, 138240), (138240, 145920), (145920, 149760)])

    def test_trimmed_loop_within_one_cycle(self):
        record = dict(region_id=1, kind="pitched", playback_flag_candidate=22,
                      timing_candidates=dict(start_ticks=100, length_ticks=30, source_offset_ticks=20),
                      loop_playback_length_ticks=30, offset=1, sequence_offset=2, sequence_id=3,
                      name="Piano", notes=[note(4, 100, 20), note(5, 120, 30), note(6, 150, 5)])
        report = dict(records=[record], selected="ProjectData", sha256="example", warnings=[],
                      metadata_candidates=dict(ticks_per_quarter=960, source_origin_ticks=100))
        for length in (30, 25):
            record["loop_playback_length_ticks"] = length
            events = build_timeline(report)["events"]
            self.assertEqual([(e["note_offset"], e["onset_tick"], e["end_tick"]) for e in events],
                             [(5, 100, 100 + length)])
        record["loop_playback_length_ticks"] = 31
        self.assertEqual(build_timeline(report)["diagnostics"][0]["reason"], "unresolved_trimmed_loop_restart")
