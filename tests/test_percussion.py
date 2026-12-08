from collections import Counter, defaultdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.timeline.percussion import percussion_timeline

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"
REFERENCE = ROOT / "fixtures/無可奈何 v3_drums.musicxml"


class CachedPercussionTests(unittest.TestCase):
    def test_attack_window_and_missing_cache(self):
        base = dict(kind="drummer_candidate", name="Kit", offset=100, sequence_offset=200, region_id=1,
                    sequence_id=2, playback_flag_candidate=4,
                    timing_candidates=dict(start_ticks=800, source_offset_ticks=300, length_ticks=80))
        clock = dict(ticks_per_quarter=960, source_origin_ticks=38400)
        hits = [dict(offset=i, pitch=33, velocity_candidate=87, duration_ticks=1000, source_tick=38700+t)
                for i,t in enumerate((-121,-120,0,79,80))]
        result = percussion_timeline([dict(base,cached_hits=hits),dict(base,offset=300,cached_hits=[])],clock)
        self.assertEqual([e["onset_tick"] for e in result["events"]],[800,800,879])
        self.assertEqual([d["reason"] for d in result["diagnostics"]],
                         ["outside_playback_window","early_attack_at_region_start","outside_playback_window","missing_cached_hits"])
        for event in result["events"]:
            self.assertEqual((event["midi_note"],event["velocity_candidate"],event["source_duration_ticks"]),(33,87,1000))

    @unittest.skipUnless(PROJECT.exists() and REFERENCE.exists(), "local Drummer reference unavailable")
    def test_cli_preserves_candidates_and_matches_reference_attack_groups(self):
        with TemporaryDirectory() as tmp:
            def inspect(name, *options):
                output = Path(tmp)/name
                main(["inspect",str(PROJECT),*options,"-o",str(output)])
                return json.loads(output.read_text())
            raw = inspect("raw")
            percussion = inspect("timeline","--timeline")["percussion"]
            cropped = inspect("crop","--timeline","--start-measure","76")["percussion"]
        records = [r for r in raw["records"] if r["kind"]=="drummer_candidate"]
        self.assertEqual([len(r["cached_hits"]) for r in records],[137,43,54,65,34,9])
        hits = percussion["events"]
        self.assertEqual(Counter(e["track_name_candidate"] for e in hits),{"Drummer":178,"Drummer - Pop Songwriter":162})
        excluded = [d for d in percussion["diagnostics"] if d["reason"]=="outside_playback_window"]
        self.assertEqual([(e["note_offset"],e["relative_tick"]) for e in excluded],[(942179,30239),(942227,30478)])
        raw_fields = {h["offset"]:(h["pitch"],h["velocity_candidate"],h["source_tick"],h["duration_ticks"])
                      for r in records for h in r["cached_hits"]}
        self.assertEqual(raw_fields,{e["note_offset"]:(e["midi_note"],e["velocity_candidate"],e["source_tick"],e["source_duration_ticks"])
                                     for e in hits+excluded})
        self.assertEqual([(e["note_offset"],e["onset_tick"]) for e in cropped["events"]],
                         [(e["note_offset"],e["onset_tick"]-288000) for e in hits if e["onset_tick"]>=288000])
        groups = defaultdict(list)
        for e in hits:
            groups[e["track_name_candidate"],round(e["onset_tick"]/240)*240,e["midi_note"]].append(e["note_offset"])
        self.assertEqual(Counter(map(len,groups.values())),{1:320,2:10})
        expected = set()
        root = ET.parse(REFERENCE)
        for sp in root.findall("part-list/score-part"):
            mapping = {x.get("id"):int(x.findtext("midi-unpitched"))-1 for x in sp.findall("midi-instrument[midi-unpitched]")}
            if not mapping:
                continue
            cursor = 0
            for measure in root.find(f"part[@id='{sp.get('id')}']").findall("measure"):
                for n in measure.findall("note"):
                    if n.find("chord") is None:
                        start = cursor
                        cursor += int(n.findtext("duration"))
                    if n.find("unpitched") is not None:
                        expected.add((sp.findtext("part-name"),start,mapping[n.find("instrument").get("id")]))
        self.assertEqual(set(groups),expected)
