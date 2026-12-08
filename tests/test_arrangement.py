from collections import defaultdict
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import inspect_project
from band2score.timeline import build_timeline
from band2score.normalization.rhythm import normalize
from band2score.normalization.arrangement import arrange, NATURALS
from test_notation import model

ROOT = Path(__file__).resolve().parents[1]


def symbols(part):
    for staff in part["staves"]:
        for voice in staff["voices"]:
            for bar in voice["measures"]:
                yield from bar["symbols"]


class ArrangementTests(unittest.TestCase):
    def test_chords_unisons_independent_release_and_key_change(self):
        rhythm = model([(0,960),(0,960),(0,960),(0,1920),(1920,2880)],3840)
        for e,p in zip(rhythm["events"], [61,65,61,48,61]):
            e["pitch"] = p
        rhythm["metadata"].extend([dict(kind="key",tick=0,tonic="D",mode="major"),
                                   dict(kind="key",tick=1920,tonic="Db",mode="major")])
        rhythm["metadata"].extend(dict(kind="tempo",tick=i*480,bpm=80-i) for i in range(3))
        result = arrange(rhythm, {"Line":"treble"})
        part = result["parts"]["Line"]
        self.assertEqual(len(part["staves"][0]["voices"]),3)
        self.assertTrue(any(len(s.get("notes",[]))==2 for s in symbols(part)))
        self.assertEqual([n["written"]["step"] for s in symbols(part) for n in s.get("notes",[])
                          if n["pitch"]==61 and s["start_tick"]==0],["C","C"])
        self.assertEqual(next(s["notes"][0]["written"]["step"] for s in symbols(part)
                              if s["kind"]=="note" and s["start_tick"]==1920),"D")
        self.assertEqual([d["visible"] for d in result["tempo_directions"]],[True,False,True])
        self.assertEqual([d["tick"] for d in result["tempo_directions"]],[0,480,960])

    def test_monophonic_passage_returns_to_primary_voice_after_overlap(self):
        rhythm = model([(0, 480), (0, 960), (3840, 4320), (4320, 7680)], 7680)
        for event, pitch in zip(rhythm["events"], (72, 48, 48, 50)):
            event["pitch"] = pitch
        staff = arrange(rhythm, {"Line": "treble"})["parts"]["Line"]["staves"][0]
        primary, auxiliary = staff["voices"]
        self.assertEqual([s["kind"] for s in primary["measures"][1]["symbols"]].count("rest"), 0)
        self.assertTrue(all(s["kind"] == "rest" and not s["visible"]
                            for s in auxiliary["measures"][1]["symbols"]))

    def test_staff_overrides_and_phrase_crossing_middle_c(self):
        rhythm = model([(0,480),(480,960),(960,1440),(1440,1920)],3840)
        for e,p in zip(rhythm["events"], [64,62,60,59]):
            e["pitch"] = p
        part = arrange(rhythm, {"Line":"grand"})["parts"]["Line"]
        self.assertEqual(sum(s["kind"]=="note" for s in part["staves"][0]["voices"][0]["measures"][0]["symbols"]),4)
        for choice in ("bass","treble"):
            self.assertEqual(arrange(rhythm,{"Line":choice})["parts"]["Line"]["staves"][0]["clef"],choice)

    @unittest.skipUnless((ROOT/"fixtures/名二子說 v5.musicxml").exists(), "local reference absent")
    def test_piano2_reference_rest(self):
        score = ET.parse(ROOT/"fixtures/名二子說 v5.musicxml")
        pid = next(p.get("id") for p in score.findall("part-list/score-part") if p.findtext("part-name")=="Piano2")
        measure = score.find(f"part[@id='{pid}']/measure[@number='92']")
        notes = measure.findall("note[pitch]")
        rhythm = model([(0,int(n.findtext("duration"))) for n in notes],3840)
        for e,n in zip(rhythm["events"], notes):
            e["pitch"] = 12*(1+int(n.findtext("pitch/octave"))) + NATURALS[n.findtext("pitch/step")]
        part = arrange(rhythm, {"Line":"grand"})["parts"]["Line"]
        rests = [s for s in symbols(part) if s["kind"]=="rest" and s["visible"]]
        self.assertEqual(len(rests),len(measure.findall("note/rest")))
        self.assertTrue(rests[0]["full_measure"])

    @unittest.skipUnless((ROOT/"input/M01 無可奈何_score.band").exists(), "local source absent")
    def test_every_source_occurrence_and_voice_clock(self):
        rhythm = normalize(build_timeline(inspect_project(ROOT/"input/M01 無可奈何_score.band")))
        result = arrange(rhythm)
        spans = defaultdict(list)
        for part in result["parts"].values():
            for staff in part["staves"]:
                for voice in staff["voices"]:
                    for bar in voice["measures"]:
                        cursor = bar["start_tick"]
                        for s in bar["symbols"]:
                            self.assertEqual(s["start_tick"],cursor)
                            cursor = s["end_tick"]
                            for n in s.get("notes",[]):
                                w = n["written"]
                                self.assertEqual(n["pitch"],12*(w["octave"]+1)+NATURALS[w["step"]]+w["alter"])
                                spans[tuple(n["occurrence"].values())].append((s["start_tick"],cursor,n["pitch"],s.get("release", 0)))
                        self.assertEqual(cursor,bar["end_tick"])
        self.assertEqual(len(spans),len(rhythm["events"]))
        for e in rhythm["events"]:
            pieces = spans[tuple(e[k] for k in ("region_offset","sequence_offset","note_offset","iteration"))]
            self.assertEqual((pieces[0][0],pieces[-1][1] + pieces[-1][3]),(e["onset_tick"],e["end_tick"]))
            self.assertTrue(all(p[2]==e["pitch"] for p in pieces))
            self.assertTrue(all(a[1]==b[0] for a,b in zip(pieces,pieces[1:])))
        arp = result["parts"]["Piano2"]["staves"][0]["voices"][0]["measures"][74]
        self.assertEqual(sum("tuplet" in s for s in arp["symbols"]),3)
