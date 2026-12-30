"""Local GUI API. Paths and CLI arguments are owned by the Python session."""

import asyncio
from contextlib import asynccontextmanager, nullcontext
from itertools import count
import json
from pathlib import Path, PureWindowsPath
import re
import secrets
import shutil
import sys
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

MAX_FILES = 2048
MAX_BODY = 512 * 1024 * 1024
MAX_JOB = 1024 * 1024
CONFIG_FLAGS = {"metadata": "--metadata-overrides", "staff": "--staff-overrides", "kit": "--kit-map"}


class Options(BaseModel):
    """Expose supported conversion controls and raw JSON editor text."""

    model_config = ConfigDict(extra="forbid", strict=True)
    start: Literal["beginning", "auto"] | PositiveInt = "beginning"
    drums: bool = True
    dynamics: bool = True
    grid: Literal["1/8", "1/16", "1/32"] = "1/16"
    skipUnavailable: bool = False
    configs: dict[Literal["metadata", "staff", "kit"], str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_drums(self):
        """Keep percussion-only flags out of pitched-only conversions."""
        if not self.drums and self.skipUnavailable:
            raise ValueError("Cannot skip unavailable tracks in pitched-only mode.")
        return self


class Conversion(BaseModel):
    """References to the current project and destination selected by the user."""

    model_config = ConfigDict(extra="forbid")
    project: str
    destination: str
    options: Options = Options()


def conversion_args(project: Path, destination: Path, options: Options | None = None) -> list[str]:
    """Use the bundled worker in the app and the Python module in a checkout."""
    options = options or Options()
    entry = ["--worker"] if getattr(sys, "frozen", False) else ["-m", "band2score.cli"]
    args = [sys.executable, *entry, "convert", str(project.absolute()),
            "--output", str(destination.absolute())]
    if options.start == "auto":
        args.append("--trim-empty-leading")
    elif isinstance(options.start, int):
        args.extend(["--start-measure", str(options.start)])
    if not options.drums:
        args.append("--pitched-only")
    if not options.dynamics:
        args.append("--dynamics=False")
    if options.grid != "1/16":
        args.extend(["--quantize", options.grid])
    if options.skipUnavailable:
        args.append("--omit-unavailable-drums")
    return args


def _invalid_constant(value):
    # Python's decoder otherwise accepts NaN and Infinity outside the JSON grammar.
    raise ValueError(value)


def _validated_configs(options):
    active = {}
    for key, text in options.configs.items():
        if (key == "kit" and not options.drums) or not text.strip():
            continue
        flag = CONFIG_FLAGS[key]
        try:
            value = json.loads(text, parse_constant=_invalid_constant)
        except json.JSONDecodeError as error:
            raise HTTPException(422, f"{flag} has invalid JSON at line {error.lineno}, column {error.colno}.") from error
        except (ValueError, RecursionError) as error:
            raise HTTPException(422, f"{flag} has invalid or excessively nested JSON.") from error
        if not isinstance(value, list if key == "metadata" else dict):
            expected = "array" if key == "metadata" else "object"
            raise HTTPException(422, f"{flag} requires a JSON {expected}.")
        if value:
            # The CLI parses fractional metadata as Decimal. Preserve the original digits.
            active[flag] = text
    return active


def _report(work, stderr, command):
    # Only trust the final CLI trailer and a report belonging to this invocation.
    match = re.search(r"Error report: (logs/[0-9TZ]+-[0-9a-f]{32}\.json)\s*\Z", stderr)
    if not match:
        return None
    path = work / match[1]
    try:
        if path.resolve().parent != work.resolve() / "logs" or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("argv") == command[command.index("convert"):]:
            return data
    except (OSError, ValueError):
        return None


def _numbered(path):
    # Continue the sequence when exporting the same project more than twice.
    suffix = re.search(r" \(([0-9]{1,9})\)$", path.stem)
    stem = path.stem[:suffix.start()] if suffix else path.stem
    for number in count(int(suffix[1]) + 1 if suffix else 2):
        candidate = path.with_stem(f"{stem} ({number})")
        if not candidate.exists() and not candidate.is_symlink():
            return candidate


def _inside_package(path, project):
    # Browser drops hide the original absolute path. Protect .band ancestors
    # even when the converter only knows the staged copy.
    resolved = path.resolve()
    return (resolved.is_relative_to(project.resolve()) or
            any(parent.suffix.lower() == ".band" for parent in resolved.parents))


async def _choose(destination=None):
    if sys.platform != "darwin":
        raise HTTPException(400, "Native dialogs require macOS.")
    # Pass the proposed filename as data, never as AppleScript source.
    script = '''
    on run argv
        try
            if (count argv) is 0 then
                set picked to choose file with prompt "Select a .band project or .band.zip archive"
            else
                set picked to choose file name with prompt "Save MusicXML as" default name (item 1 of argv)
            end if
            return POSIX path of picked
        on error number -128
            return ""
        end try
    end run
    '''
    process = await asyncio.create_subprocess_exec(
        "/usr/bin/osascript", "-e", script, *([destination.name] if destination else []),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    stdout, stderr = await process.communicate()
    if process.returncode:
        raise HTTPException(400, stderr.decode(errors="replace"))
    path = stdout.decode().removesuffix("\n")
    return Path(path) if path else None


def _stage(form, folder):
    root = None
    for name, upload in form.multi_items():
        # The multipart field name is the relative path. Ignore the supplied filename.
        parts = name.split("/")
        if (not hasattr(upload, "file") or "\\" in name or PureWindowsPath(name).drive
                or any(p in ("", ".", "..") or "\x00" in p for p in parts)):
            raise HTTPException(400, "Invalid project path.")
        if root and root != parts[0]:
            raise HTTPException(400, "Drop one project at a time.")
        root = parts[0]
        if not (root.lower().endswith(".band.zip") if len(parts) == 1 else root.lower().endswith(".band")):
            raise HTTPException(400, "Drop a .band folder or .band.zip file, or use Browse.")
        path = folder.joinpath(*parts)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                shutil.copyfileobj(upload.file, stream)
        except (FileExistsError, NotADirectoryError, IsADirectoryError) as error:
            raise HTTPException(400, "Duplicate or conflicting project paths.") from error
    if not root:
        raise HTTPException(400, "No project files received. Use Browse.")
    return folder / root


def create_app(assets: Path, origin: str, token: str, work: Path) -> FastAPI:
    """Create one isolated GUI session with at most one active conversion."""
    staged = project = destination = selection = job = worker = proposal = None
    lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        yield
        if worker:
            await worker
        if staged:
            staged.cleanup()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def authorize(request: Request, call_next):
        headers = request.headers
        if headers.get("host") != origin.removeprefix("http://"):
            return JSONResponse({"detail": "Invalid host."}, 403)
        if request.url.path.startswith("/api/"):
            if (headers.get("origin", origin if request.method == "GET" else "") != origin
                    or not secrets.compare_digest(headers.get("authorization", "").encode(), f"Bearer {token}".encode())):
                return JSONResponse({"detail": "Invalid session. Reopen the local app."}, 403)
            if request.method == "POST":
                limit = {"/api/drop": MAX_BODY, "/api/jobs": MAX_JOB}.get(request.url.path, 4096)
                length = headers.get("content-length", "")
                if not length.isdecimal() or len(length) > 12 or int(length) > limit:
                    if request.url.path == "/api/jobs":
                        return JSONResponse({"detail": "Conversion settings exceed 1 MiB. Reduce the JSON size."}, 413)
                    return JSONResponse({"detail": "Request too large. Use Browse for large projects."}, 413)
                if lock.locked() or (worker and not worker.done()):
                    return JSONResponse({"detail": "Another operation is running."}, 409)
                async with lock:
                    return await call_next(request)
        return await call_next(request)

    def select(path, temporary=None):
        nonlocal project, destination, selection, staged, proposal, job
        if not ((path.is_dir() and path.name.lower().endswith(".band"))
                or (path.is_file() and path.name.lower().endswith(".band.zip"))):
            raise HTTPException(400, "Choose a .band project or .band.zip archive.")
        if staged:
            staged.cleanup()
        staged, project = temporary, path
        proposal = job = None
        stem = path.name[:-9] if path.name.lower().endswith(".band.zip") else path.name[:-5]
        destination = Path.home() / "Music/band2score" / f"{stem}.musicxml"
        selection = dict(project=secrets.token_hex(), source=path.name if staged else str(path),
                         destination=secrets.token_hex(), output=str(destination))
        return selection

    @app.post("/api/browse")
    async def browse():
        """Select a package or archive through Finder."""
        path = await _choose()
        return select(path) if path else None

    @app.post("/api/drop")
    async def drop(request: Request):
        """Stage one bounded multipart project without trusting browser paths."""
        temporary = TemporaryDirectory(prefix="band2score-")
        try:
            async with request.form(max_files=MAX_FILES, max_fields=0) as form:
                path = await asyncio.to_thread(_stage, form, Path(temporary.name))
            return select(path, temporary)
        finally:
            if staged is not temporary:
                temporary.cleanup()

    @app.post("/api/destination")
    async def change_destination():
        """Issue a new destination ID after a native save dialog."""
        nonlocal destination, proposal, job
        if not selection:
            raise HTTPException(400, "Select a project first.")
        path = await _choose(destination)
        if not path:
            return None
        if not path.suffix:
            path = path.with_suffix(".musicxml")
        if path.suffix.lower() != ".musicxml":
            raise HTTPException(400, "Choose a filename ending in .musicxml.")
        if _inside_package(path, project):
            raise HTTPException(400, "Choose a destination outside GarageBand packages.")
        destination = path
        proposal = job = None
        selection.update(destination=secrets.token_hex(), output=str(path))
        return selection

    def suggest():
        nonlocal proposal
        proposal = dict(selection, destination=secrets.token_hex(), output=str(_numbered(destination)))
        return proposal

    async def convert(result, command, configs):
        try:
            work.mkdir(parents=True, exist_ok=True)
            # The worker opens these files at different stages, so retain them until exit.
            with TemporaryDirectory(prefix="band2score-config-") if configs else nullcontext() as folder:
                for flag, text in configs.items():
                    path = Path(folder).absolute() / f"{flag[2:]}.json"
                    path.write_bytes(text.encode("utf-8"))
                    command.extend([flag, str(path)])
                process = await asyncio.create_subprocess_exec(
                    *command, cwd=work, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                stdout, stderr = await process.communicate()
            result.update(state="failed" if process.returncode else "complete", exitCode=process.returncode,
                          stdout=stdout.decode(errors="replace"), stderr=stderr.decode(errors="replace"))
            if process.returncode:
                report = _report(work, result["stderr"], command)
                result["report"] = report
                if report and report.get("stage") == "write_output" and report.get("error_type") == "FileExistsError":
                    result["suggestion"] = suggest()
        except OSError as error:
            result.update(state="failed", exitCode=None, stdout="", stderr=str(error))

    @app.post("/api/jobs", status_code=202)
    async def start(body: Conversion):
        """Start a conversion only for the current selection."""
        nonlocal job, worker, selection, destination, proposal
        if not selection or body.project != selection["project"]:
            raise HTTPException(400, "Select the project and destination again.")
        configs = _validated_configs(body.options)
        # A numbered filename is used only after the client sends its new ID.
        if proposal and body.destination == proposal["destination"]:
            selection, destination = proposal, Path(proposal["output"])
        elif body.destination != selection["destination"]:
            raise HTTPException(400, "Select the project and destination again.")
        proposal = None
        if any(_inside_package(path, project) for path in (destination, work)):
            raise HTTPException(400, "Keep output and logs outside GarageBand packages.")
        if destination.exists() or destination.is_symlink():
            return JSONResponse({"detail": "This file already exists.", "suggestion": suggest()}, 409)
        job = dict(id=secrets.token_hex(), state="running")
        worker = asyncio.create_task(convert(job, conversion_args(project, destination, body.options), configs))
        return job

    @app.post("/api/jobs/{job_id}/reveal")
    async def reveal(job_id: str):
        """Reveal only the current successful export in Finder."""
        if not job or job["id"] != job_id or job["state"] != "complete" or not destination.is_file():
            raise HTTPException(404, "Export unavailable.")
        if sys.platform != "darwin":
            raise HTTPException(400, "Finder requires macOS.")
        process = await asyncio.create_subprocess_exec("/usr/bin/open", "-R", str(destination))
        if await process.wait():
            raise HTTPException(400, "Could not reveal the score in Finder.")
        return {"state": "revealed"}

    @app.get("/api/jobs/{job_id}")
    async def status(job_id: str):
        """Return the active or most recent job's status and CLI diagnostics."""
        if not job or job_id != job["id"]:
            raise HTTPException(404, "Unknown conversion.")
        return job

    @app.post("/api/quit")
    async def quit_session():
        """Stop accepting connections and clean up staged files on shutdown."""
        app.state.quit()
        return {"state": "closing"}

    @app.get("/favicon.ico")
    async def favicon():
        """Serve the Next.js icon to browsers that request the conventional ICO path."""
        return FileResponse(assets / "icon.svg", media_type="image/svg+xml")

    app.mount("/", StaticFiles(directory=assets, html=True))
    return app
