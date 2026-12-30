"""Local GUI API. Paths and CLI arguments are owned by the Python session."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path, PureWindowsPath
import secrets
import shutil
import sys
from tempfile import TemporaryDirectory

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

MAX_FILES = 2048
MAX_BODY = 512 * 1024 * 1024


class Conversion(BaseModel):
    """References to the current project and destination selected by the user."""

    model_config = ConfigDict(extra="forbid")
    project: str
    destination: str


def conversion_args(project: Path, destination: Path) -> list[str]:
    """Construct a shell-free conversion command for the active Python environment."""
    return [sys.executable, "-m", "band2score.cli", "convert", str(project.absolute()),
            "--output", str(destination.absolute())]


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
    staged = project = destination = selection = job = worker = None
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
                limit = MAX_BODY if request.url.path == "/api/drop" else 4096
                length = headers.get("content-length", "")
                if not length.isdecimal() or len(length) > 12 or int(length) > limit:
                    return JSONResponse({"detail": "Request too large. Use Browse for large projects."}, 413)
                if lock.locked() or (worker and not worker.done()):
                    return JSONResponse({"detail": "Another operation is running."}, 409)
                async with lock:
                    return await call_next(request)
        return await call_next(request)

    def select(path, temporary=None):
        nonlocal project, destination, selection, staged
        if not ((path.is_dir() and path.name.lower().endswith(".band"))
                or (path.is_file() and path.name.lower().endswith(".band.zip"))):
            raise HTTPException(400, "Choose a .band project or .band.zip archive.")
        if staged:
            staged.cleanup()
        staged, project = temporary, path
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
        nonlocal destination
        if not selection:
            raise HTTPException(400, "Select a project first.")
        path = await _choose(destination)
        if not path:
            return None
        if not path.suffix:
            path = path.with_suffix(".musicxml")
        if path.suffix.lower() != ".musicxml":
            raise HTTPException(400, "Choose a filename ending in .musicxml.")
        destination = path
        selection.update(destination=secrets.token_hex(), output=str(path))
        return selection

    async def convert(result, command):
        try:
            work.mkdir(parents=True, exist_ok=True)
            process = await asyncio.create_subprocess_exec(
                *command, cwd=work, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            stdout, stderr = await process.communicate()
            result.update(state="failed" if process.returncode else "complete", exitCode=process.returncode,
                          stdout=stdout.decode(errors="replace"), stderr=stderr.decode(errors="replace"))
        except OSError as error:
            result.update(state="failed", exitCode=None, stdout="", stderr=str(error))

    @app.post("/api/jobs", status_code=202)
    async def start(body: Conversion):
        """Start a conversion only for the current selection."""
        nonlocal job, worker
        if not selection or any(selection[key] != value for key, value in body.model_dump().items()):
            raise HTTPException(400, "Select the project and destination again.")
        if project.is_dir() and any(p.resolve().is_relative_to(project.resolve()) for p in (destination, work)):
            raise HTTPException(400, "Keep output and logs outside the project.")
        if destination.exists():
            raise HTTPException(409, "This file already exists. Choose a new filename.")
        job = dict(id=secrets.token_hex(), state="running")
        worker = asyncio.create_task(convert(job, conversion_args(project, destination)))
        return job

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

    app.mount("/", StaticFiles(directory=assets, html=True))
    return app
