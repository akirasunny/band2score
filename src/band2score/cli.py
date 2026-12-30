import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import os
import tempfile
import sys
import zipfile

from .error_report import error_message
from .musicxml.append import append_parts
from .normalization.directions import arrange_percussion_directions
from .normalization.dynamics import interpret_dynamics
from .normalization.percussion import percussion_parts
from .musicxml.writer import serialize
from .normalization.export import prepare_export
from .normalization.arrangement import arrange
from .normalization.notation import notation
from .normalization.rhythm import normalize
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


def boolean_value(value):
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    raise argparse.ArgumentTypeError("expected True or False")


def _load_config(path, option, expected, *, parse_float=float):
    """Reject explicit JSON null before it can become an internal None default."""
    value = json.loads(path.read_text(encoding="utf-8"), parse_float=parse_float)
    if value is None:
        raise ValueError(f"{option} requires a JSON {expected}, got null")
    return value


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    class CommandParser(argparse.ArgumentParser):
        def error(self, message):
            super().error(error_message(ValueError(message), argv, "arguments"))

    parser = CommandParser(prog="band2score")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="inspect candidate raw project records")
    inspect.add_argument("project", type=Path)
    inspect.add_argument("-o", "--output", type=Path, help="write JSON to a new file (default: stdout)")
    views = inspect.add_mutually_exclusive_group()
    views.add_argument("--arranged", action="store_true", help="emit pitched arrangement JSON")
    inspect.add_argument("--include-drums", action="store_true", help="include percussion parts in --arranged")
    inspect.add_argument("--staff-overrides", type=Path, help="JSON object mapping tracks to treble, bass or grand")
    views.add_argument("--notation", action="store_true", help="emit single-voice notation JSON")
    inspect.add_argument("--measure", type=int, action="append", help="show a notation measure (repeatable)")
    views.add_argument("--normalized", action="store_true", help="emit normalized pitched rhythms")
    inspect.add_argument("--quantize", choices=("1/8", "1/16", "1/32"), help="preferred binary grid for --normalized")
    views.add_argument("--dynamics", action="store_true", help="include interpreted dynamics in timeline JSON")
    views.add_argument("--timeline", action="store_true", help="emit reconstructed pitched-note timeline JSON")
    crop = inspect.add_mutually_exclusive_group()
    crop.add_argument("--start-measure", type=int, help="start at this original measure (defaults to timeline output)")
    crop.add_argument("--trim-empty-leading", action="store_true", help="crop complete empty leading measures (defaults to timeline output)")
    inspect.add_argument("--metadata-overrides", type=Path, help="JSON metadata overrides by tick, or by measure for keys")
    convert = commands.add_parser("convert", help="write a MusicXML score including available Drummer performances")
    convert.add_argument("project", type=Path)
    convert.add_argument("-o", "--output", type=Path)
    selection = convert.add_mutually_exclusive_group()
    selection.add_argument("--include-drums", action="store_true", help="include cached Drummer percussion (default)")
    convert.add_argument("--omit-unavailable-drums", action="store_true", help="skip whole Drummer tracks with unusable regions")
    convert.add_argument("--kit-map", type=Path, help="per-track JSON percussion display overrides")
    selection.add_argument("--pitched-only", dest="include_drums", action="store_false", help="explicitly exclude Drummer tracks")
    convert.add_argument("--staff-overrides", type=Path)
    convert.add_argument("--metadata-overrides", type=Path, help="JSON metadata overrides by tick, or by measure for keys")
    convert.add_argument("--quantize", choices=("1/8", "1/16", "1/32"))
    crop = convert.add_mutually_exclusive_group()
    crop.add_argument("--start-measure", type=int)
    crop.add_argument("--trim-empty-leading", action="store_true")
    convert.set_defaults(include_drums=True, arranged=True, notation=False, timeline=False, normalized=False, measure=None)
    append = commands.add_parser("append-drums", help="append percussion to an existing MusicXML score")
    append.add_argument("project", type=Path)
    append.add_argument("score", type=Path)
    append.add_argument("-o","--output",type=Path,required=True)
    append.add_argument("--omit-unavailable-drums",action="store_true")
    append.add_argument("--kit-map",type=Path)
    append.add_argument("--metadata-overrides",type=Path)
    crop = append.add_mutually_exclusive_group()
    crop.add_argument("--start-measure",type=int)
    crop.add_argument("--trim-empty-leading",action="store_true")
    append.set_defaults(arranged=False, notation=False, timeline=True, normalized=False, measure=None,
                        staff_overrides=None, quantize=None, include_drums=True)
    for command in (convert, append):
        command.add_argument("--dynamics", dest="export_dynamics", type=boolean_value, default=True,
                             metavar="{True,False}", help="write dynamics and hairpins in exported parts (default: True)")
    args = parser.parse_args(argv)
    converting = args.command == "convert"
    appending = args.command == "append-drums"
    include_drums = getattr(args,"include_drums",False)
    if args.command == "inspect" and include_drums and not args.arranged:
        parser.error("--include-drums requires --arranged")
    if (getattr(args,"kit_map",None) or getattr(args,"omit_unavailable_drums",False)) and not include_drums:
        parser.error("Percussion options cannot be used with --pitched-only")
    if converting and args.output is None:
        stem = args.project.name.removesuffix(".zip").removesuffix(".band")
        args.output = Path("output") / (stem + ".musicxml")
    if args.staff_overrides and not args.arranged:
        parser.error("--staff-overrides requires --arranged")
    if args.measure and not (args.notation or args.arranged):
        parser.error("--measure requires --notation or --arranged")
    rhythmic_view = args.normalized or args.notation or args.arranged
    if args.quantize and not rhythmic_view:
        parser.error("--quantize requires --normalized, --notation or --arranged")
    dynamics_view = getattr(args, "dynamics", False)
    needs_timeline = dynamics_view or args.timeline or rhythmic_view or args.start_measure is not None or args.trim_empty_leading
    if args.metadata_overrides and not needs_timeline:
        parser.error("Metadata overrides require a timeline or notation view")
    stage = "inspect_project"
    details = dict(project=str(args.project), output=str(args.output) if args.output else None)
    try:
        if args.output and args.project.is_dir() and args.output.resolve().is_relative_to(args.project.resolve()):
            raise ValueError("Inspection output must be outside the source package")
        report = inspect_project(args.project)
        details.update(selected=report["selected"], sha256=report["sha256"], counts=report["counts"])
        if converting and not include_drums:
            drums = sorted({r["name"] for r in report["records"] if r["kind"] == "drummer_candidate"})
            if drums:
                print("Excluded Drummer tracks:", ", ".join(drums), file=sys.stderr)
        if needs_timeline:
            stage = "build_timeline"
            overrides = []
            if args.metadata_overrides:
                overrides = _load_config(args.metadata_overrides, "--metadata-overrides", "array", parse_float=Decimal)
            report = build_timeline(report, overrides=overrides, start_measure=args.start_measure,
                                    auto_crop=args.trim_empty_leading)
        if dynamics_view:
            stage = "interpret_dynamics"
            report["dynamics"] = interpret_dynamics(report)
        if converting:
            unresolved = [d for d in report["diagnostics"] if "unplaced_note_offsets" in d]
            if unresolved:
                total = sum(len(d["unplaced_note_offsets"]) for d in unresolved)
                details.update(unresolved_regions=unresolved, unplaced_note_count=total, crop=report.get("crop"))
                raise ValueError(f"Unresolved placement in {len(unresolved)} pitched regions ({total} source notes)")
        if converting or appending:
            provenance = {"band2score-source-sha256":report["sha256"],
                          "band2score-start-tick":(report.get("crop") or {}).get("original_start_tick",0)}
        if include_drums:
            stage = "percussion"
            mapping = _load_config(args.kit_map, "--kit-map", "object") if getattr(args, "kit_map", None) else {}
            drum_parts, extent, diagnostics = percussion_parts(report, mapping, getattr(args, "omit_unavailable_drums", False))
            drum_direction_issues = arrange_percussion_directions(report, drum_parts, args.measure)
            report["minimum_extent"] = extent
            for issue in diagnostics:
                print("Percussion:",json.dumps(issue,ensure_ascii=False),file=sys.stderr)
            if appending:
                if not drum_parts:
                    raise ValueError("No Drummer tracks to append")
                data = append_parts(args.score,dict(parts=drum_parts,metadata=report["metadata"],tempo_directions=[],
                                    ticks_per_quarter_candidate=report["ticks_per_quarter_candidate"],provenance=provenance),
                                    include_dynamics=args.export_dynamics)
        if rhythmic_view:
            stage = "normalize"
            report = normalize(report, args.quantize or "1/16")
        if args.arranged:
            stage = "arrange"
            layouts = _load_config(args.staff_overrides, "--staff-overrides", "object") if args.staff_overrides else {}
            report = arrange(report, layouts, args.measure)
            if converting:
                for issue in prepare_export(report):
                    print("Export spelling:", json.dumps(issue), file=sys.stderr)
            if include_drums:
                if report["parts"].keys() & drum_parts.keys():
                    raise ValueError("Ambiguous pitched and percussion part names")
                report["parts"].update(drum_parts)
                report["arrangement_diagnostics"].extend(drum_direction_issues)
        if args.notation:
            stage = "notation"
            report = notation(report, args.measure)
        if converting:
            stage = "export_musicxml"
            report["provenance"] = provenance
            data = serialize(report, include_dynamics=args.export_dynamics)
        if converting or appending:
            stage = "write_output"
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=args.output.parent) as tmp:
                tmp.write(data)
                tmp.flush()
                os.link(tmp.name, args.output)
            print(args.output)
            return 0
        result = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            stage = "write_output"
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                print(result, file=stream)
        else:
            print(result)
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError, EOFError) as error:
        parser.exit(1, "band2score: " + error_message(error, argv, stage, details) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
