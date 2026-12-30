"""Local GUI contract tests, optional for CLI-only installations."""

from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

GUI = all(find_spec(name) for name in ("fastapi", "httpx", "python_multipart"))
if GUI:
    from fastapi.testclient import TestClient
    from band2score.gui.server import create_app, conversion_args

ORIGIN = "http://127.0.0.1:8765"
INPUT = Path(__file__).resolve().parents[1] / "input"


@unittest.skipUnless(GUI, "install .[gui,gui-test] to exercise the local API")
class SessionTests(unittest.TestCase):
    """Exercise one local session in an isolated output directory."""

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        app = create_app(self.root, ORIGIN, "test", self.root / "work")
        self.client = self.enterContext(TestClient(app, base_url=ORIGIN))
        self.client.headers.update({"Origin": ORIGIN, "Authorization": "Bearer test"})

    def _run(self, selection):
        ids = {key: selection[key] for key in ("project", "destination")}
        response = self.client.post("/api/jobs", json=ids)
        self.assertEqual(response.status_code, 202, response.text)
        url = "/api/jobs/" + response.json()["id"]
        for _ in range(500):
            job = self.client.get(url).json()
            if job["state"] != "running":
                return job
            time.sleep(.025)
        self.fail("Conversion did not finish")

    def test_session_and_selection_checks(self):
        """Reject foreign requests, stale IDs and client-provided CLI arguments."""
        for key in ("Host", "Origin", "Authorization"):
            with self.subTest(key=key):
                self.assertEqual(self.client.post("/api/browse", headers={key: "foreign"}).status_code, 403)
        ids = dict(project="unknown", destination="unknown")
        self.assertEqual(self.client.post("/api/jobs", json=ids).status_code, 400)
        self.assertEqual(self.client.post("/api/jobs", json=dict(ids, args=[])).status_code, 422)
        self.assertEqual(self.client.get("/api/jobs/missing").status_code, 404)

    def test_unsafe_drops(self):
        """Reject paths outside one package and duplicate file entries."""
        for names in (["/a.band/file"], ["a.band/../file"], ["a.band/file", "b.band/file"],
                      ["a.band/file"] * 2, ["a.band/x\\y"], ["a.zip"], ["a.band//file"]):
            with self.subTest(names=names):
                files = [(name, ("ignored", b"x")) for name in names]
                self.assertEqual(self.client.post("/api/drop", files=files).status_code, 400)

    def test_failed_worker_and_staging(self):
        """Keep failed jobs retryable and discard staged projects on replacement."""
        with patch("band2score.gui.server.conversion_args", wraps=conversion_args) as args:
            selection = self.client.post("/api/drop", files={"曲 1.band.zip": ("x", b"bad")}).json()
            result = self._run(selection)
            project, destination = args.call_args.args
        self.assertEqual(conversion_args(project, destination), [
            sys.executable, "-m", "band2score.cli", "convert", str(project), "--output", str(destination)])
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["exitCode"], 1)
        self.assertIn("Error report:", result["stderr"])
        self.assertTrue(project.exists())
        self.assertFalse(destination.exists())
        self.client.post("/api/drop", files={"other.band.zip": ("x", b"bad")})
        self.assertFalse(project.exists())

    def test_shutdown_cleans_staged_files(self):
        """Remove the last staged project even when conversion never starts."""
        staging = TemporaryDirectory(dir=self.root)
        staged = Path(staging.name)
        with patch("band2score.gui.server.TemporaryDirectory", return_value=staging):
            with TestClient(create_app(self.root, ORIGIN, "test", self.root), base_url=ORIGIN) as client:
                response = client.post("/api/drop", files={"last.band.zip": ("x", b"sample")},
                                       headers={"Origin": ORIGIN, "Authorization": "Bearer test"})
                self.assertEqual(response.status_code, 200)
                self.assertTrue((staged / "last.band.zip").exists())
                # The API intentionally exposes only a display name for staged projects.
                self.assertEqual(response.json()["source"], "last.band.zip")
        self.assertFalse(staged.exists())

    @unittest.skipUnless(all((INPUT / name).exists() for name in ("M01_ANOR.band", "M01_ANOR.band.zip")),
                         "local package and archive unavailable")
    def test_browse_and_drop_parity(self):
        """Compare native picker results and staged uploads against direct CLI exports."""
        for index, name in enumerate(("M01_ANOR.band", "M01_ANOR.band.zip")):
            source = INPUT / name
            baseline = self.root / f"baseline{index}.musicxml"
            subprocess.run([sys.executable, "-m", "band2score.cli", "convert", str(source),
                            "--output", str(baseline)], check=True, cwd=self.root, capture_output=True)
            files = ({f"曲 1.band/{p.relative_to(source)}": (p.name, p.read_bytes())
                      for p in source.rglob("*") if p.is_file()} if source.is_dir()
                     else {"曲 1.band.zip": (source.name, source.read_bytes())})
            for mode in ("browse", "drop"):
                with self.subTest(source=name, mode=mode):
                    output = self.root / f"楽譜 {index} {mode}.musicxml"
                    with patch("band2score.gui.server._choose", return_value=source):
                        response = self.client.post("/api/" + mode, files=files if mode == "drop" else None)
                    self.assertEqual(response.status_code, 200, response.text)
                    with patch("band2score.gui.server._choose", return_value=output):
                        selection = self.client.post("/api/destination").json()
                    job = self._run(selection)
                    self.assertEqual(job["state"], "complete", job["stderr"])
                    self.assertEqual(output.read_bytes(), baseline.read_bytes())
