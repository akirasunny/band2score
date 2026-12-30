"""Build an ad-hoc signed local macOS release from the installed GUI environment."""

import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def _icon(build):
    iconset = build / "band2score.iconset"
    iconset.mkdir()
    # Render the same vector artwork as the browser tab at all Finder scale factors.
    subprocess.run(["node", "--input-type=module", "-e", """
        import sharp from 'sharp';
        for (const size of [16, 32, 128, 256, 512]) {
          for (const scale of [1, 2]) {
            const pixels = size * scale;
            const name = 'icon_' + size + 'x' + size + (scale === 2 ? '@2x' : '');
            await sharp('app/icon.svg', {density: 2304}).resize(pixels, pixels)
              .png().toFile(process.argv[1] + '/' + name + '.png');
          }
        }
    """, str(iconset)], cwd=FRONTEND, check=True)
    subprocess.run(["iconutil", "-c", "icns", str(iconset)], check=True)
    return iconset.with_suffix(".icns")


def main():
    """Bundle only the runtime and static assets, then verify and archive the app."""
    if sys.platform != "darwin":
        sys.exit("Build this application on macOS.")
    subprocess.run(["npm", "run", "build"], cwd=FRONTEND, check=True,
                   env=dict(os.environ, NEXT_TELEMETRY_DISABLED="1"))
    dist = ROOT / "dist" / "macos"
    dist.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dist) as folder:
        build = Path(folder)
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--windowed", "--onedir",
            "--name", "band2score", "--osx-bundle-identifier", "org.band2score.gui",
            "--icon", str(_icon(build)), "--specpath", folder, "--workpath", str(build / "work"),
            "--distpath", folder, "--paths", str(ROOT / "src"),
            "--add-data", f"{FRONTEND / 'out'}:frontend", "--add-data", f"{ROOT / 'LICENSE'}:.",
            "--exclude-module", "PySide6", "--exclude-module", "PyQt6",
            str(ROOT / "scripts/macos_entry.py"),
        ], cwd=ROOT, check=True, env=dict(os.environ, PYINSTALLER_CONFIG_DIR=folder))
        app = build / "band2score.app"
        # Set Finder's version before signing, since Info.plist is part of the signature.
        version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
        plist = app / "Contents/Info.plist"
        info = plistlib.loads(plist.read_bytes())
        info.update(CFBundleShortVersionString=version, CFBundleVersion=version)
        plist.write_bytes(plistlib.dumps(info))
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        archive = build / f"band2score-macOS-{platform.machine()}.zip"
        subprocess.run(["ditto", "-c", "-k", "--keepParent", app, archive], check=True)
        archive.replace(dist / archive.name)
        print(dist / archive.name)


if __name__ == "__main__":
    main()
