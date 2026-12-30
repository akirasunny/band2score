"""Exercise configuration files through every CLI command that accepts them."""

from contextlib import chdir, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from band2score.cli import main


class ConfigurationTests(unittest.TestCase):
    """Check the CLI boundary without requiring a local GarageBand project."""

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(directory))
        self.enterContext(redirect_stderr(StringIO()))
        self.enterContext(redirect_stdout(StringIO()))
        timing = dict(start_ticks=0, length_ticks=3840, source_offset_ticks=0)
        region = dict(region_id=1, sequence_id=1, offset=10, sequence_offset=20,
                      playback_flag_candidate=4, timing_candidates=timing)
        note = dict(offset=30, source_tick=38400, duration_ticks=960, pitch=60, velocity_candidate=80)
        records = [
            dict(region, kind="pitched", name="Piano", notes=[note]),
            dict(region, kind="drummer_candidate", name="Kit", offset=40, sequence_offset=50,
                 cached_hits=[dict(note, offset=60, pitch=36)]),
        ]
        report = dict(selected="ProjectData", sha256="a" * 64, counts={}, warnings=[], records=records,
                      metadata_candidates=dict(ticks_per_quarter=960, source_origin_ticks=38400),
                      metadata=dict(events=[dict(kind="meter", tick=0, beats=4, beat_type=4)]))
        self.enterContext(patch("band2score.cli.inspect_project", return_value=report))
        main(["convert", "song.band", "--pitched-only", "-o", "base.musicxml"])

    def test_configuration_files(self):
        """Compare each empty container to omission and reject invalid file contents."""
        metadata = "--metadata-overrides"
        staff = "--staff-overrides"
        kit = "--kit-map"
        cases = [
            (["convert", "song.band"], [metadata, staff, kit]),
            (["inspect", "song.band", "--arranged"], [metadata, staff]),
            (["append-drums", "song.band", "base.musicxml"], [metadata, kit]),
        ]
        config = Path("config.json")
        for command, options in cases:
            output = Path(command[0] + ".out")
            args = [*command, "-o", str(output)]
            main(args)
            baseline = output.read_bytes()
            if command[0] != "inspect":
                self.assertIn(b"<unpitched>", baseline)
            for option in options:
                output = Path(command[0] + option + ".out")
                args = [*command, "-o", str(output)]
                empty, wrong, expected = ("[]", "{}", "array") if option == metadata else ("{}", "[]", "object")
                with self.subTest(command=command[0], option=option, contents=empty):
                    config.write_text(empty)
                    main([*args, option, str(config)])
                    self.assertEqual(output.read_bytes(), baseline)
                    output.unlink()
                for contents in ("", "  ", "None", wrong, "null"):
                    with self.subTest(command=command[0], option=option, contents=contents):
                        config.write_text(contents)
                        with redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit) as failure:
                            main([*args, option, str(config)])
                        self.assertEqual(failure.exception.code, 1)
                        self.assertFalse(output.exists())
                        if contents == "null":
                            self.assertIn(option, errors.getvalue())
                            self.assertIn(expected, errors.getvalue())
