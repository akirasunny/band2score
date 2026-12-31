"""Exercise the installed converter with generated packages and ZIPs."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from synthetic_projects import archive, project


class SyntheticConversionTests(unittest.TestCase):
    """Check the complete CLI path independently of local project files."""

    def setUp(self):
        """Keep all sources, outputs and error reports in a disposable directory."""
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.package = project(self.root)
        self.zipped = archive(self.package)

    def _sources(self):
        return {p: p.read_bytes() for p in [self.zipped, *self.package.rglob("*")] if p.is_file()}

    def _convert(self, source, output, *flags):
        return subprocess.run([sys.executable, "-m", "band2score.cli", "convert", source, "-o", output, *flags],
                              cwd=self.root, capture_output=True, text=True, timeout=30)

    def test_repeat_and_archive_parity(self):
        """Verify score content, byte stability, diagnostics and source preservation."""
        before = self._sources()
        scores = []
        for index, source in enumerate((self.package, self.package, self.zipped)):
            output = self.root / f"{index}.musicxml"
            result = self._convert(source, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("unmapped_instrument", result.stderr)
            scores.append(output.read_bytes())
        self.assertEqual(self._sources(), before)
        self.assertEqual(scores, [scores[0]] * 3)
        root = ET.fromstring(scores[0])
        self.assertEqual((root.tag, root.get("version")), ("score-partwise", "4.0"))
        self.assertEqual([p.text for p in root.findall("part-list/score-part/part-name")], ["Piano", "Drummer"])
        piano, drums = root.findall("part")
        self.assertIsNotNone(piano.find("measure[1]/note/rest"))
        self.assertEqual(piano.findtext("measure[2]/note/pitch/step"), "C")
        self.assertIsNotNone(drums.find("measure[2]/note/unpitched"))
        self.assertEqual([d[0].tag for d in piano.findall(".//dynamics")], ["p", "f"])
        self.assertEqual([w.get("type") for w in piano.findall(".//wedge")], ["crescendo", "stop"])

    def test_crop_and_switches(self):
        """Trim the empty bar and suppress both percussion and volume directions."""
        for index, flags in enumerate((("--trim-empty-leading",), ("--start-measure", "2"))):
            output = self.root / f"{index}.musicxml"
            result = self._convert(self.zipped, output, *flags, "--pitched-only", "--dynamics=False")
            self.assertEqual(result.returncode, 0, result.stderr)
            root = ET.parse(output)
            self.assertEqual(len(root.findall("part/measure")), 1)
            self.assertEqual(root.findtext("part/measure/note/pitch/step"), "C")
            self.assertFalse(root.findall(".//unpitched"))
            self.assertFalse(root.findall(".//dynamics"))
            self.assertFalse(root.findall(".//wedge"))

    def test_malformed_archive_then_retry(self):
        """Reject a truncated ZIP without writing a score or blocking a valid retry."""
        broken = self.root / "broken.band.zip"
        broken.write_bytes(self.zipped.read_bytes()[:20])
        output = self.root / "retry.musicxml"
        failed = self._convert(broken, output)
        self.assertEqual(failed.returncode, 1)
        self.assertFalse(output.exists())
        report, = (self.root / "logs").glob("*.json")
        self.assertEqual(json.loads(report.read_text())["stage"], "inspect_project")
        retry = self._convert(self.zipped, output)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertIsNotNone(ET.parse(output).find("part/measure/note"))
