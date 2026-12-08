from contextlib import chdir, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from band2score.cli import main


class ErrorReportTests(unittest.TestCase):
    def test_argument_and_processing_failures_have_separate_reports(self):
        with TemporaryDirectory() as tmp, chdir(tmp):
            for args, code, stage in ((["convert"], 2, "arguments"),
                                      (["inspect", "missing.band"], 1, "inspect_project")):
                stderr = StringIO()
                with redirect_stderr(stderr), self.assertRaises(SystemExit) as failure:
                    main(args)
                self.assertEqual(failure.exception.code, code)
                path = Path(stderr.getvalue().split("Error report: ")[1].strip())
                report = json.loads(path.read_text())
                self.assertEqual((report["argv"], report["stage"]), (args, stage))
            self.assertEqual(len(list(Path("logs").glob("*.json"))), 2)

    def test_logging_failure_preserves_original_error(self):
        with TemporaryDirectory() as tmp, chdir(tmp):
            Path("logs").write_text("occupied")
            with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit):
                main(["inspect", "missing.band"])
            self.assertIn("missing.band", stderr.getvalue())
            self.assertIn("Could not write error report", stderr.getvalue())
