from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.normalization.percussion import percussion_parts
from test_notation import model
from test_percussion import PROJECT, REFERENCE


def attacks(root):
    result = Counter()
    for sp in root.findall("part-list/score-part"):
        instruments = {e.get("id"):int(e.findtext("midi-unpitched"))-1
                       for e in sp.findall("midi-instrument[midi-unpitched]")}
        if not instruments:
            continue
        pid = sp.get("id")
        part = root.find(f"part[@id='{pid}']")
        base = 0
        for m in part.findall("measure"):
            cursor = last = 0
            for n in m:
                if n.tag in ("forward","backup"):
                    cursor += int(n.findtext("duration"))*(1 if n.tag=="forward" else -1)
                if n.tag != "note":
                    continue
                if n.find("chord") is None:
                    last = cursor
                    cursor += int(n.findtext("duration"))
                if n.find("unpitched") is not None:
                    pitch = instruments[n.find("instrument").get("id")]
                    result[sp.findtext("part-name"),base+last,pitch] += 1
            base += cursor
    return result


class PercussionExportTests(unittest.TestCase):
    def test_convert_project_without_drummer(self):
        project = PROJECT.parent / "M01 不繫舟_score.band"
        if not project.exists():
            self.skipTest("local pitched project unavailable")
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            default, pitched = Path(tmp)/"default.xml", Path(tmp)/"pitched.xml"
            main(["convert", str(project), "-o", str(default)])
            main(["convert", str(project), "--pitched-only", "-o", str(pitched)])
            self.assertEqual(default.read_bytes(), pitched.read_bytes())
            root = ET.parse(default)
            self.assertTrue(root.findall(".//note/pitch"))
            self.assertFalse(root.findall(".//unpitched"))

    def test_mapping_triplets_extent_and_absent_cache(self):
        t = model([],3840)
        name = "Kit"
        region = dict(track_name_candidate=name,timing_candidates=dict(start_ticks=3840,length_ticks=960))
        t["percussion"] = dict(regions=[region],events=[
            dict(onset_tick=3840+160*i,midi_note=33,note_offset=i,track_name_candidate=name) for i in range(3)
        ],diagnostics=[])
        parts,end,log = percussion_parts(t,{name:{"33":{"name":"Custom","step":"A","octave":5,"notehead":"x"}}})
        self.assertEqual(end,4800)
        self.assertEqual(log,[])
        notes = parts[name]["staves"][0]["voices"][0]["measures"][1]["symbols"][:3]
        self.assertTrue(notes[0]["tuplet"]["start"] and notes[-1]["tuplet"]["stop"])
        self.assertEqual(notes[0]["notes"][0]["midi_note"],33)
        self.assertEqual(notes[0]["notes"][0]["name"],"Custom")
        t["percussion"]["diagnostics"].append(dict(unplaced_offsets=[],track_name_candidate=name,
                                                   region_offset=20,reason="missing_cached_hits"))
        with self.assertRaisesRegex(ValueError,"missing_cached_hits"):
            percussion_parts(t,{})
        parts,_,log = percussion_parts(t,{},omit_unavailable=True)
        self.assertEqual(parts,{})
        self.assertEqual(log[0]["track"],name)

    @unittest.skipUnless(PROJECT.exists() and REFERENCE.exists(),"local Drummer fixtures absent")
    def test_convert_append_and_alignment(self):
        expected = attacks(ET.parse(REFERENCE).getroot())
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), redirect_stderr(StringIO()) as log:
            base,full,appended = (Path(tmp)/f"{name}.xml" for name in ("base","full","appended"))
            main(["convert",str(PROJECT),"--pitched-only","-o",str(base)])
            main(["convert",str(PROJECT),"-o",str(full)])
            self.assertEqual(log.getvalue().count("shared_written_hit"),10)
            self.assertIn("unmapped_instrument",log.getvalue())
            explicit = Path(tmp)/"explicit.xml"
            main(["convert",str(PROJECT),"--include-drums","-o",str(explicit)])
            self.assertEqual(full.read_bytes(), explicit.read_bytes())
            main(["append-drums",str(PROJECT),str(base),"-o",str(appended)])
            orig = ET.parse(base).getroot()
            for path in (full,appended):
                root = ET.parse(path).getroot()
                self.assertEqual(attacks(root),expected)
                self.assertEqual(len(root.findall("part")),9)
                names = [p.findtext("part-name") for p in root.findall("part-list/score-part")]
                self.assertIn("Guzheng1", names)
                self.assertIn("Guzheng2", names)
                for tag in ("part","part-list/score-part"):
                    self.assertEqual([ET.tostring(x).rstrip() for x in orig.findall(tag)],
                                     [ET.tostring(x).rstrip() for x in root.findall(tag)[:len(orig.findall(tag))]])
                self.assertEqual(len(root.findall(".//clef[sign='percussion']")),2)
                self.assertGreater(len(root.findall(".//note[notehead='x']")),0)
            altered = Path(tmp)/"bad.xml"
            orig.find("part/measure/attributes/time/beats").text = "3"
            ET.ElementTree(orig).write(altered)
            out = Path(tmp)/"rejected.xml"
            for source in (altered,appended):
                with self.assertRaises(SystemExit):
                    main(["append-drums",str(PROJECT),str(source),"-o",str(out)])
                self.assertFalse(out.exists())
