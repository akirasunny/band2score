"""Launcher for the local, single-session band2score interface."""

import argparse
import asyncio
from pathlib import Path
import secrets
import socket
import sys
import webbrowser


def main():
    """Serve a built frontend on a private loopback port until Quit or Ctrl-C."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="print the session URL without opening it")
    args = parser.parse_args()
    try:
        import uvicorn
        from .server import create_app
    except ModuleNotFoundError as error:
        parser.error(f"Missing {error.name}. Install the GUI with pip install -e '.[gui]'")

    if getattr(sys, "frozen", False):
        assets = Path(sys._MEIPASS) / "frontend"
    else:
        assets = Path(__file__).resolve().parents[3] / "frontend" / "out"
    if not (assets / "index.html").is_file():
        parser.error("Build the frontend first with npm ci and npm run build in frontend/")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        token = secrets.token_urlsafe(32)
        app = create_app(assets, origin, token, Path.home() / "Library/Application Support/band2score")
        server = uvicorn.Server(uvicorn.Config(app, access_log=True, proxy_headers=False))
        app.state.quit = lambda: setattr(server, "should_exit", True)

        async def serve():
            task = asyncio.create_task(server.serve(sockets=[listener]))
            while not server.started and not task.done():
                await asyncio.sleep(0.02)
            if server.started:
                # Fragments never appear in HTTP request paths or server logs.
                url = f"{origin}/#{token}"
                if args.no_browser or not webbrowser.open(url):
                    print(url, flush=True)
            await task

        asyncio.run(serve())
