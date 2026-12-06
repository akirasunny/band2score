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
        r = report()
        r["records"].append(dict(offset=150, kind="drummer_candidate"))
        with self.assertRaisesRegex(ValueError, "150"):
            apply_metadata(example(), r, [], None, True)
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
