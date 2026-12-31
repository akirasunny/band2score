"""Validate a Phase 4 artifact and optionally promote its exact files to GitHub Releases."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVES = ("band2score-macOS-x86_64.zip", "band2score-macOS-arm64.zip")
FILES = (*ARCHIVES, *(f"{name}.sha256" for name in ARCHIVES))


def _gh(*args):
    return subprocess.check_output(["gh", *args])


def _api(path, *args):
    return json.loads(_gh("api", f"repos/{os.environ['GH_REPO']}/{path}", *args))


def _candidate(artifact_id, sha, version):
    if not re.fullmatch(r"[1-9][0-9]*", artifact_id):
        raise ValueError("Enter the numeric artifact ID from the paired candidate download link.")
    path = f"actions/artifacts/{artifact_id}"
    artifact = _api(path)
    run = _api(f"actions/runs/{artifact['workflow_run']['id']}")
    if (artifact["expired"] or run["path"] != ".github/workflows/release-macos.yml"
            or run["event"] != "workflow_dispatch" or run["conclusion"] != "success"
            or run["head_sha"] != sha or run["head_branch"] not in ("dev", "main")
            or artifact["name"] != f"macOS-candidates-{sha}-{run['run_attempt']}"):
        raise ValueError("Expected the unexpired pair from a successful candidate run at this commit.")

    data = _gh("api", f"repos/{os.environ['GH_REPO']}/{path}/zip")
    if artifact["digest"] != "sha256:" + sha256(data).hexdigest():
        raise ValueError("GitHub artifact digest mismatch")
    assets = {}
    with ZipFile(BytesIO(data)) as bundle:
        if sorted(bundle.namelist()) != sorted((*FILES, "build.txt")):
            raise ValueError("Expected exactly two ZIPs, their checksums and build.txt")
        if bundle.read("build.txt") != f"commit={sha}\nversion={version}\n".encode():
            raise ValueError("Candidate commit or version mismatch")
        for name in ARCHIVES:
            assets[name] = bundle.read(name)
            checksum = f"{name}.sha256"
            assets[checksum] = bundle.read(checksum)
            digest = sha256(assets[name]).hexdigest()
            if not assets[name] or assets[checksum] != f"{digest}  {name}\n".encode():
                raise ValueError(f"Invalid checksum for {name}")
            print(f"{digest}  {name}")
    return assets


def _check_release(tag, version):
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", tag) or tag.removeprefix("v") != version:
        raise ValueError("Tag must match the package version, optionally prefixed with v")
    for spelling in (version, "v" + version):
        if any(ref["ref"] == f"refs/tags/{spelling}" for ref in _api(f"git/matching-refs/tags/{spelling}")):
            raise ValueError(f"Version already tagged as {spelling}")
    releases = json.loads(_gh("release", "list", "--limit", "100", "--json", "tagName,isLatest"))
    if any(r["tagName"] in (version, "v" + version) for r in releases):
        raise ValueError("A release or draft already exists for this version")
    previous = next((r["tagName"] for r in releases if r["isLatest"]), None)
    if previous:
        latest = _api("releases/latest")
        available = {a["name"] for a in latest["assets"] if a["state"] == "uploaded" and a["size"] > 0}
        if latest["tag_name"] == previous and available.issuperset(FILES):
            print(f"Previous latest release for rollback: {previous}")
            return
    # Older releases can predate the paired downloads. Preserve the original Intel fallback.
    fallback = ROOT / "dist/macos" / ARCHIVES[0]
    with ZipFile(fallback) as archive:
        if "band2score.app/Contents/Info.plist" not in archive.namelist() or archive.testzip():
            raise ValueError("Invalid tracked fallback archive")
    print(f"Rollback download: {fallback.name} from the reviewed commit (Intel only)")


def _publish(tag, sha, assets):
    with TemporaryDirectory() as folder:
        paths = []
        for name, data in assets.items():
            path = Path(folder) / name
            path.write_bytes(data)
            paths.append(str(path))
        _gh("release", "create", tag, "--draft", "--target", sha, "--generate-notes",
            "--notes", "Choose arm64 for Apple Silicon or x86_64 for Intel. "
            "Both apps are ad-hoc signed and have not been notarized by Apple.", *paths)

    # Keep the release private until GitHub confirms every uploaded byte.
    draft = json.loads(_gh("release", "view", tag, "--json", "databaseId"))
    path = f"releases/{draft['databaseId']}"
    release = _api(path)
    expected = {name: "sha256:" + sha256(data).hexdigest() for name, data in assets.items()}
    actual = {a["name"]: a["digest"] for a in release["assets"] if a["state"] == "uploaded"}
    if (not release["draft"] or release["tag_name"] != tag or release["target_commitish"] != sha
            or len(release["assets"]) != len(expected) or actual != expected):
        raise ValueError("Draft verification failed. Inspect the draft before retrying.")
    # Creating a ref fails on collision and never moves an existing tag.
    _api("git/refs", "-X", "POST", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={sha}")
    result = _api(path, "-X", "PATCH", "-F", "draft=false", "-f", "make_latest=true")
    print(result["html_url"])


def main():
    """Default to a read-only rehearsal using the same checks as publication."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    tag = os.environ["RELEASE_TAG"]
    sha = os.environ["GITHUB_SHA"]
    _check_release(tag, version)
    assets = _candidate(os.environ["ARTIFACT_ID"], sha, version)
    print(f"Verified {tag} at {sha}")
    if args.publish:
        _publish(tag, sha, assets)
    else:
        print("Dry run complete. No tag or release created.")


if __name__ == "__main__":
    main()
