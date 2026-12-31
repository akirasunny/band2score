"""Rehearse release promotion without a GitHub token or network access."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch
from zipfile import ZipFile

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    import publish_macos as release


class PublicationTests(unittest.TestCase):
    """Run the real validation and publication logic with a simulated GitHub CLI."""

    def setUp(self):
        """Build a paired artifact with the same file layout as the candidate job."""
        self.sha = "a" * 40
        self.version = tomllib.loads((release.ROOT / "pyproject.toml").read_text())["project"]["version"]
        self.tag = "v" + self.version
        self.enterContext(patch.dict(os.environ, GH_REPO="owner/repo", GITHUB_SHA=self.sha,
                                     RELEASE_TAG=self.tag, ARTIFACT_ID="42"))
        self.enterContext(patch.object(release, "_gh", self._github))
        self.log = self.enterContext(redirect_stdout(StringIO()))
        self.assets = {}
        for name in release.ARCHIVES:
            data = name.encode()
            self.assets[name] = data
            self.assets[name + ".sha256"] = f"{sha256(data).hexdigest()}  {name}\n".encode()
        self.files = {**self.assets, "build.txt": f"commit={self.sha}\nversion={self.version}\n".encode()}
        self.run = dict(path=".github/workflows/release-macos.yml", event="workflow_dispatch",
                        head_sha=self.sha, head_branch="dev", conclusion="success", run_attempt=2)
        self.artifact = dict(name=f"macOS-candidates-{self.sha}-2", expired=False, workflow_run={"id": 12})
        self.releases = [{"tagName": "previous", "isLatest": True}]
        self.refs = []
        self.writes = []
        self.uploaded = {}

    def _github(self, *args):
        if args[:2] == ("release", "list"):
            return json.dumps(self.releases)
        if args[:2] == ("release", "create"):
            self.assertIn("--draft", args)
            self.assertIn("--generate-notes", args)
            self.assertEqual(args[args.index("--target") + 1], self.sha)
            self.writes.append("draft")
            for file in args[-4:]:
                self.uploaded[Path(file).name] = Path(file).read_bytes()
            return b""
        if args[:2] == ("release", "view"):
            return b'{"databaseId": 9}'
        self.assertEqual(args[0], "api")
        route = args[1].removeprefix("repos/owner/repo/")
        if route.startswith("git/matching-refs/"):
            return json.dumps(self.refs)
        if route == "releases/latest":
            return json.dumps(dict(tag_name="previous", assets=[
                dict(name=name, size=len(data), state="uploaded") for name, data in self.assets.items()
            ]))
        if route == "actions/artifacts/42":
            buffer = BytesIO()
            with ZipFile(buffer, "w") as bundle:
                for name, content in self.files.items():
                    bundle.writestr(name, content)
            self.bundle = buffer.getvalue()
            digest = "sha256:" + sha256(self.bundle).hexdigest()
            return json.dumps({"digest": digest, **self.artifact})
        if route == "actions/artifacts/42/zip":
            return self.bundle
        if route == "actions/runs/12":
            return json.dumps(self.run)
        if route == "releases/9" and len(args) == 2:
            assets = [dict(name=k, state="uploaded", digest="sha256:" + sha256(v).hexdigest())
                      for k, v in self.uploaded.items()]
            if self.corrupt_upload:
                assets[0]["digest"] = "invalid"
            return json.dumps(dict(draft=True, target_commitish=self.sha, tag_name=self.tag, assets=assets))
        if route == "git/refs":
            self.assertIn(f"ref=refs/tags/{self.tag}", args)
            self.assertIn(f"sha={self.sha}", args)
            self.writes.append("tag")
            return b"{}"
        if route == "releases/9" and "PATCH" in args:
            self.assertIn("draft=false", args)
            self.assertIn("make_latest=true", args)
            self.writes.append("publish")
            return b'{"html_url":"example"}'
        self.fail(f"Unexpected GitHub command: {args}")

    def _run(self, *flags, corrupt_upload=False):
        self.corrupt_upload = corrupt_upload
        with patch.object(sys, "argv", ["publish_macos.py", *flags]):
            release.main()

    def test_dry_run_and_rollback(self):
        """Dry runs identify a rollback source and never issue a write."""
        self._run()
        self.assertIn("previous", self.log.getvalue())
        self.releases.clear()
        with TemporaryDirectory() as tmp, patch.object(release, "ROOT", Path(tmp)):
            with self.assertRaises(FileNotFoundError):
                release._check_release(self.tag, self.version)
            folder = Path(tmp) / "dist/macos"
            folder.mkdir(parents=True)
            with ZipFile(folder / release.ARCHIVES[0], "w") as fallback:
                fallback.writestr("band2score.app/Contents/Info.plist", b"sample")
            release._check_release(self.tag, self.version)
            self.assertIn("Rollback download", self.log.getvalue())
        self.assertEqual(self.writes, [])

    def test_publish_exact_files(self):
        """Publish only the original ZIPs and checksums after checking the draft."""
        self._run("--publish")
        self.assertEqual(self.uploaded, self.assets)
        self.assertEqual(self.writes, ["draft", "tag", "publish"])

    def test_reject_wrong_or_duplicate_version(self):
        """Protect existing releases and either spelling of a version tag."""
        with patch.dict(os.environ, RELEASE_TAG="v999.0.0"), self.assertRaises(ValueError):
            self._run("--publish")
        self.refs.append({"ref": f"refs/tags/{self.version}"})
        with self.assertRaises(ValueError):
            self._run("--publish")
        self.refs.clear()
        self.releases.append({"tagName": self.tag, "isLatest": False})
        with self.assertRaises(ValueError):
            self._run("--publish")
        self.assertEqual(self.writes, [])

    def test_reject_wrong_candidate(self):
        """Reject failed builds, other commits, staging artifacts and expired pairs."""
        for target, changes in [
            (self.run, dict(conclusion="failure")), (self.run, dict(head_sha="other")),
            (self.run, dict(path="ci.yml")), (self.run, dict(run_attempt=3)),
            (self.artifact, dict(expired=True)), (self.artifact, dict(name="staging-arm64")),
            (self.artifact, dict(digest="invalid")),
        ]:
            with self.subTest(changes=changes), patch.dict(target, changes), self.assertRaises(ValueError):
                self._run("--publish")
        self.assertEqual(self.writes, [])

    def test_reject_modified_contents(self):
        """Reject tampered data even when the outer artifact digest is correct."""
        for name in [*self.files, "unexpected"]:
            with self.subTest(name=name), patch.dict(self.files, {name: b"bad"}), self.assertRaises(ValueError):
                self._run("--publish")
        self.assertEqual(self.writes, [])

    def test_bad_upload_stays_draft(self):
        """An upload mismatch must stop before tag creation or publication."""
        with self.assertRaisesRegex(ValueError, "Draft verification"):
            self._run("--publish", corrupt_upload=True)
        self.assertEqual(self.writes, ["draft"])
