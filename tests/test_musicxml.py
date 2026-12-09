from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from band2score.cli import inspect_project, main
from band2score.timeline import build_timeline
from band2score.normalization.rhythm import normalize
from band2score.normalization.arrangement import arrange
from band2score.normalization.export import prepare_export
from band2score.musicxml.writer import serialize
from test_notation import model

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"


def read_score(test, data):
    """Walk MusicXML cursors and rejoin contiguous ties using only serialized fields."""
    root = ET.fromstring(data)
    events = Counter()
    marks = []
    for sp,part in zip(root.findall("part-list/score-part"),root.findall("part"), strict=True):
        test.assertEqual(sp.get("id"),part.get("id"))
        name = sp.findtext("part-name")
        active = {}
        base = 0
        for measure in part.findall("measure"):
            cursor = last = base
            for x in measure:
                if x.tag == "attributes":
                    if x.find("divisions") is not None:
                        divisions = int(x.findtext("divisions"))
                    if x.find("time") is not None:
                        width = divisions*4*int(x.findtext("time/beats"))//int(x.findtext("time/beat-type"))
                    if x.find("key") is not None:
                        marks.append((name, cursor, "key", int(x.findtext("key/fifths"))))
                elif x.tag in ("direction","sound"):
                    sound = x.find("sound") if x.tag == "direction" else x
                    if sound is not None and sound.get("tempo") is not None:
                        marks.append((name,cursor,"tempo",int(sound.get("tempo"))))
                elif x.tag in ("forward","backup"):
                    cursor += int(x.findtext("duration"))*(1 if x.tag=="forward" else -1)
                elif x.tag == "note":
                    start = last if x.find("chord") is not None else cursor
                    end = start+int(x.findtext("duration"))
                    last = start
                    if x.find("chord") is None:
                        cursor = end
                    if x.find("pitch") is not None:
                        pitch = (int(x.findtext("pitch/octave"))+1)*12 + dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)[x.findtext("pitch/step")]
                        pitch += int(x.findtext("pitch/alter","0"))
                        key = x.findtext("voice"),x.findtext("staff"),pitch
                        ties = [t.get("type") for t in x.findall("tie")]
                        test.assertEqual(ties,[t.get("type") for t in x.findall("notations/tied")])
                        onset = start+int(x.get("attack","0"))
                        if "stop" in ties:
                            onset, expected = active.pop(key)
                            test.assertEqual(expected,start)
                        if "start" in ties:
                            test.assertNotIn(key,active)
                            active[key] = onset,end
                        else:
                            events[name,onset,end+int(x.get("release","0")),pitch] += 1
                test.assertLessEqual(base,cursor)
                test.assertLessEqual(cursor,base+width)
            base += width
            test.assertEqual(cursor,base)
        test.assertFalse(active)
    return events, marks


class MusicXMLTests(unittest.TestCase):
    def test_legato_eighths_keep_playback_overlap_in_one_voice(self):
        rhythm = model([(0,520), (480,1000), (960,1920)],3840)
        score = arrange(rhythm)
        prepare_export(score)
        data = serialize(score)
        notes = ET.fromstring(data).findall("part/measure/note[pitch]")
        self.assertEqual([n.findtext("type") for n in notes], ["eighth", "eighth", "quarter"])
        self.assertEqual({n.findtext("voice") for n in notes}, {"1"})
        self.assertEqual([n.get("release") for n in notes], ["40", "40", None])
        self.assertEqual(read_score(self,data)[0], Counter(
            ("Line",e["onset_tick"],e["end_tick"],e["pitch"]) for e in rhythm["events"]))

    def test_shifted_eighths_and_mixed_triplets_keep_sounding_times(self):
        spans = [(560,1040), (1040,1520), (1520,2000), (2000,2960), (2960,3920),
                 (4800,5440), (5440,6360), (6360,6720)]
        rhythm = model(spans, 7680)
        score = arrange(rhythm)
        prepare_export(score)
        data = serialize(score)
        root = ET.fromstring(data)
        notes = root.findall("part/measure/note[pitch]")
        self.assertEqual([n.findtext("type") for n in notes],
                         ["eighth"] * 3 + ["quarter"] * 4 + ["eighth"])
        self.assertEqual([n.findtext("time-modification/actual-notes") for n in notes[-3:]], ["3"] * 3)
        self.assertEqual(len(root.findall(".//tie")), 0)
        self.assertEqual(read_score(self, data)[0], Counter(("Line", a, b, 60) for a,b in spans))

    def test_metadata_cursor_and_hidden_tempo(self):
        timeline = model([(0,3840)],3840)
        timeline["metadata"].extend([dict(kind="tempo",bpm=90-i,tick=i*480) for i in range(3)])
        timeline["metadata"].append(dict(kind="key",tonic="D",mode="major",tick=1920))
        score = arrange(timeline)
        self.assertEqual(prepare_export(score),[])
        data = serialize(score)
        events, marks = read_score(self,data)
        self.assertEqual(events,Counter({("Line",0,3840,60):1}))
        self.assertEqual(marks,[("Line",0,"tempo",90),("Line",480,"tempo",89),("Line",960,"tempo",88),("Line",1920,"key",2)])
        self.assertEqual(len(ET.fromstring(data).findall(".//metronome")),2)

    @unittest.skipUnless(PROJECT.exists(),"local Phase 7 fixture unavailable")
    def test_convert_package_zip_and_full_round_trip(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            dest = Path(tmp)/"score.musicxml"
            main(["convert",str(PROJECT),"--pitched-only","-o",str(dest)])
            data = dest.read_bytes()
            with self.assertRaises(SystemExit):
                main(["convert",str(PROJECT),"--pitched-only","-o",str(dest)])
            self.assertEqual(data,dest.read_bytes())
            archive = Path(tmp)/"project.band.zip"
            with ZipFile(archive,"w") as z:
                for f in PROJECT.rglob("*"):
                    if f.is_file():
                        z.write(f,f.relative_to(PROJECT.parent))
            other = Path(tmp)/"zip.musicxml"
            main(["convert",str(archive),"--pitched-only","-o",str(other)])
            self.assertEqual(data,other.read_bytes())
        rhythm = normalize(build_timeline(inspect_project(PROJECT)))
        expected = Counter((e["track_name_candidate"],e["onset_tick"],e["end_tick"],e["pitch"]) for e in rhythm["events"])
        root = ET.fromstring(data)
        self.assertEqual(root.findall(".//note[@print-object='no']/rest"), [])
        melody_id = next(p.get("id") for p in root.findall("part-list/score-part") if p.findtext("part-name") == "Melody")
        opening = root.find(f"part[@id='{melody_id}']/measure")
        self.assertEqual(len(opening.findall("note/rest[@measure='yes']")), 1)
        self.assertIsNone(opening.find("backup"))
        self.assertTrue(root.findall(".//forward/voice"))
        actual,marks = read_score(self,data)
        self.assertEqual(expected,actual)
        self.assertEqual([(tick,value) for _,tick,kind,value in marks if kind=="tempo"],
                         [(e["tick"],e["bpm"]) for e in rhythm["metadata"] if e["kind"]=="tempo"])
        root = ET.fromstring(data)
        pid = next(p.get("id") for p in root.findall("part-list/score-part") if p.findtext("part-name")=="Piano2")
        for i in [*range(67,76),85]:
            bar = root.find(f"part[@id='{pid}']/measure[@number='{i}']")
            count = 3 if i==75 else 24
            self.assertEqual(len(bar.findall("note/time-modification")),count)
            for endpoint in ("start","stop"):
                self.assertEqual(len(bar.findall(f"note/notations/tuplet[@type='{endpoint}']")),count//3)


class OffGridExportTests(unittest.TestCase):
    def test_straight_note_between_unresolved_edges_preserves_playback(self):
        from band2score.normalization.export import resolve_bar

        notes = [dict(occurrence={"note_offset": 1})]
        bar = dict(number=1, start_tick=0, end_tick=3840, beat_ticks=960, beats=4, symbols=[
            dict(kind="unresolved", reason="unspellable_interval", start_tick=0, end_tick=1040),
            dict(kind="note", type="eighth", notes=notes, start_tick=1040, end_tick=1520),
            dict(kind="unresolved", reason="unspellable_interval", start_tick=1520, end_tick=3840),
        ])
        resolve_bar(bar, 960, "Melody", [])
        pieces = [s for s in bar["symbols"] if s["kind"] == "note"]
        self.assertEqual(pieces[0]["start_tick"] + pieces[0]["attack"], 1040)
        self.assertEqual(pieces[-1]["end_tick"] + pieces[-1]["release"], 1520)
        self.assertTrue(all(a["end_tick"] == b["start_tick"] for a,b in zip(bar["symbols"], bar["symbols"][1:])))

    def test_short_note_uses_following_rest_and_retains_release(self):
        from band2score.normalization.export import resolve_bar

        span = dict(kind="unresolved", reason="unspellable_interval")
        bar = dict(number=1, start_tick=0, end_tick=3840, beat_ticks=960, beats=4, symbols=[
            dict(span, start_tick=0, end_tick=26, notes=[dict(occurrence={"note_offset": 1})]),
            dict(span, start_tick=26, end_tick=3840),
        ])
        resolve_bar(bar, 960, "Guzheng", [])
        note, rest = bar["symbols"][:2]
        self.assertEqual((note["type"], note["start_tick"], note["end_tick"]), ("64th", 0, 60))
        self.assertEqual(note["end_tick"] + note["release"], 26)
        self.assertEqual(rest["start_tick"], 60)
        self.assertEqual(bar["symbols"][-1]["end_tick"], 3840)
