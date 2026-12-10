from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from band2score.cli import main
from band2score.timeline.metadata import apply_metadata, override_events
from test_metadata import example, meter, report
from test_musicxml import read_score

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "examples/m12-key-signatures.json"
PROJECT = ROOT / "input/M12 名二子說_score.band"


class MeasureKeys(unittest.TestCase):
    def test_meter_override_order_and_fractional_measure(self):
        key = dict(kind="key", measure="2.5", tonic="F", mode="major")
        events = override_events([key,meter(3840,3)], [meter(0,4)], 960)
        self.assertEqual(events[0]["tick"],3840+1440)
        for bad in ["0.5","1.55","-2.0"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                override_events([dict(key,measure=bad)], [meter(0,4)],960)
        with self.assertRaisesRegex(ValueError,"opening meter"):
            override_events([key],[],960)
        with self.assertRaisesRegex(ValueError,"integer ticks"):
            override_events([dict(key,measure="1.1")],[meter(0,3)],1)
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            override_events([key,dict(kind="key",tick=5760,tonic="D",mode="minor")],[meter(0,4)],960)
        with self.assertRaisesRegex(ValueError,"fields"):
            override_events([dict(key,tick=0)],[meter(0,4)],960)

    def test_m12_crop(self):
        result = apply_metadata(example(),report([meter(0,4)]),json.loads(CONFIG.read_text()),88,False)
        keys = [(e["tick"],e["tonic"]) for e in result["metadata"] if e["kind"]=="key"]
        self.assertEqual(keys,[(0,"G"),(1920,"A")])

    @unittest.skipUnless(PROJECT.exists(),"local M12 project unavailable")
    def test_cli_matches_ticks_and_emits_all_five_keys_in_every_part(self):
        ticks = [0,161280,318720,332160,336000]
        with TemporaryDirectory() as tmp, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            tmp = Path(tmp)
            events = json.loads(CONFIG.read_text())
            for e,tick in zip(events,ticks,strict=True):
                del e["measure"]
                e["tick"] = tick
            tick_config = tmp/"ticks.json"
            tick_config.write_text(json.dumps(events))
            outputs = []
            for config in (CONFIG,tick_config,None):
                path = tmp/f"{len(outputs)}.musicxml"
                args = ["--metadata-overrides",str(config)] if config else []
                main(["convert",str(PROJECT),"-o",str(path),*args])
                outputs.append(path.read_bytes())
            cropped = tmp/"measure-88.musicxml"
            main(["convert", str(PROJECT), "--metadata-overrides", str(CONFIG), "--start-measure", "88",
                  "-o", str(cropped)])
            cropped_data = cropped.read_bytes()
        crop_root = ET.fromstring(cropped_data)
        self.assertEqual(crop_root.findtext(".//miscellaneous-field[@name='band2score-start-tick']"), "334080")
        _, crop_marks = read_score(self, cropped_data)
        for part in crop_root.findall("part-list/score-part/part-name"):
            self.assertEqual([(t, v) for n, t, k, v in crop_marks if n == part.text and k == "key"],
                             [(0, 1), (1920, 3)])
        self.assertEqual(outputs[0],outputs[1])
        notes,marks = read_score(self,outputs[0])
        original,old_marks = read_score(self,outputs[2])
        self.assertEqual(notes,original)
        self.assertEqual([m for m in marks if m[2]=="tempo"],[m for m in old_marks if m[2]=="tempo"])
        for name in ET.fromstring(outputs[0]).findall("part-list/score-part/part-name"):
            self.assertEqual([(t,v) for n,t,k,v in marks if n==name.text and k=="key"],
                             list(zip(ticks,[0,-3,-1,1,3])))
