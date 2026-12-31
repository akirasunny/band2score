"""Compare the archived macOS worker to the local CLI using the input directory."""

import argparse
from hashlib import sha256
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

ROOT = Path(__file__).resolve().parents[1]


def _snapshot(folder):
    files = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            files[path] = path.readlink()
        elif path.is_file():
            digest = sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
            files[path] = digest.digest()
    return files


def _check_project(project, executable, folder):
    # Keep the installed Python environment for the baseline only.
    output = folder / "baseline.musicxml"
    baseline = subprocess.run([sys.executable, "-m", "band2score.cli", "convert", project, "-o", output],
                              cwd=folder, capture_output=True, timeout=180)
    empty = project.name in {"empty.band", "empty_w_vocal.band"}
    if baseline.returncode != int(empty) or (empty and b"No pitched parts to export" not in baseline.stderr):
        raise RuntimeError(f"Unexpected CLI result for {project.name}: {baseline.stderr[:400]!r}")
    for run in (1, 2):
        target = folder / f"export {run}.musicxml"
        result = subprocess.run([executable, "--worker", "convert", project, "-o", target],
                                cwd=folder, capture_output=True, timeout=180,
                                env={"HOME": str(folder), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"})
        if result.returncode != baseline.returncode:
            raise RuntimeError(f"{project.name} worker failed: {result.stderr[:400]!r}")
        if empty:
            if target.exists() or b"No pitched parts to export" not in result.stderr:
                raise RuntimeError(f"Unexpected empty project result for {project.name}")
        elif output.read_bytes() != target.read_bytes():
            raise RuntimeError(f"MusicXML mismatch for {project.name} on run {run}")
    print(project.name, "expected rejection" if empty else "two identical exports")


def main():
    """Verify the archive, compare every local project and check for source changes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Verify a downloaded ZIP without replacing the tracked app")
    parser.add_argument("--input-dir", type=Path, default=ROOT / "input",
                        help="Directory of .band packages and .band.zip archives (default: repository input/)")
    args = parser.parse_args()
    folder = args.input_dir.resolve()
    if not folder.is_dir():
        parser.error(f"Input directory does not exist: {folder}")
    arch = platform.machine()
    archive = args.archive or ROOT / "dist" / "macos" / f"band2score-macOS-{arch}.zip"
    projects = sorted(p for p in folder.iterdir() if p.name.lower().endswith((".band", ".band.zip")))
    if not projects:
        sys.exit(f"No local projects found in {folder}")
    before = _snapshot(folder)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run(["ditto", "-x", "-k", archive, root], check=True)
        app = root / "band2score.app"
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        # Rosetta could otherwise let an Intel build pass the Apple Silicon smoke test.
        executable = app / "Contents/MacOS/band2score"
        actual = subprocess.check_output(["lipo", "-archs", executable], text=True).strip()
        if actual != arch:
            sys.exit(f"Expected a native {arch} executable, found {actual}")
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        if info["CFBundleShortVersionString"] != version:
            sys.exit("Rebuild the app to match pyproject.toml")
        for project in projects:
            with TemporaryDirectory(dir=root) as work:
                _check_project(project, executable, Path(work))
    if before != _snapshot(folder):
        sys.exit(f"Files in {folder} changed during verification")
    print(f"Verified {len(projects)} inputs. Source hashes and symlink targets are unchanged.")


if __name__ == "__main__":
    main()
