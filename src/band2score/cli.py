import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import zipfile

from .parser.decoder import decode
from .parser.metadata import project_metadata
from .parser.project import load_project
from .timeline import build_timeline


def inspect_project(project):
    selected, candidates, data, plist_name, plist_data = load_project(project, with_metadata=True)
    decoded = decode(data)
    metadata = project_metadata(data, decoded["metadata_candidates"], plist_name, plist_data)
    return {"format": "band2score.inspect.v1", "selected": selected,
            "candidate_signatures": candidates, "sha256": hashlib.sha256(data).hexdigest(),
            "metadata": metadata, **decoded}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="band2score")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="inspect candidate raw project records")
    inspect.add_argument("project", type=Path)
    inspect.add_argument("-o", "--output", type=Path, help="write JSON to a new file (default: stdout)")
    inspect.add_argument("--timeline", action="store_true", help="emit reconstructed pitched-note timeline JSON")
    crop = inspect.add_mutually_exclusive_group()
    crop.add_argument("--start-measure", type=int, help="one-based original measure at which to start")
    crop.add_argument("--trim-empty-leading", action="store_true", help="crop complete empty leading measures")
    inspect.add_argument("--metadata-overrides", type=Path, help="JSON array of tick-positioned tempo, key or meter events")
    args = parser.parse_args(argv)
    if not args.timeline and (args.start_measure is not None or args.trim_empty_leading or args.metadata_overrides):
        parser.error("Metadata overrides and cropping require --timeline")
    try:
        if args.output and args.project.is_dir() and args.output.resolve().is_relative_to(args.project.resolve()):
            raise ValueError("Inspection output must be outside the source package")
        report = inspect_project(args.project)
        if args.timeline:
            overrides = []
            if args.metadata_overrides:
                overrides = json.loads(args.metadata_overrides.read_text(encoding="utf-8"), parse_float=Decimal)
            report = build_timeline(report, overrides=overrides, start_measure=args.start_measure,
                                    auto_crop=args.trim_empty_leading)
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
