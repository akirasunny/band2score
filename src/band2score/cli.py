import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

from .parser.decoder import decode
from .parser.project import load_project
from .timeline import build_timeline


def inspect_project(project):
    selected, candidates, data = load_project(project)
    return {"format": "band2score.inspect.v1", "selected": selected,
            "candidate_signatures": candidates, "sha256": hashlib.sha256(data).hexdigest(),
            **decode(data)}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="band2score")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="inspect candidate raw project records")
    inspect.add_argument("project", type=Path)
    inspect.add_argument("-o", "--output", type=Path, help="write JSON to a new file (default: stdout)")
    inspect.add_argument("--timeline", action="store_true", help="emit reconstructed pitched-note timeline JSON")
    args = parser.parse_args(argv)
    try:
        if args.output and args.project.is_dir() and args.output.resolve().is_relative_to(args.project.resolve()):
            raise ValueError("Inspection output must be outside the source package")
        report = inspect_project(args.project)
        if args.timeline:
            report = build_timeline(report)
        result = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                print(result, file=stream)
        else:
            print(result)
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError, EOFError) as error:
        parser.exit(1, f"band2score: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
