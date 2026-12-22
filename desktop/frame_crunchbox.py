"""
Frame Crunchbox desktop app.

Opens the normal web page in its own Microsoft Edge window and runs the backend inside this
process, so YouTube sees the user's own internet connection. There is no terminal, and closing
the window stops everything. build.py packs it into a single .exe with FFmpeg and the page inside.
"""
import ctypes
import msvcrt
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)  # running from the packed .exe
HERE = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent
WEB = HERE / "dist"
STATE = Path(os.environ["LOCALAPPDATA"]) / "FrameCrunchbox"
TITLE = "Frame Crunchbox"


def show_error(message: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)


def find_edge() -> str:
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        path = Path(os.environ.get(variable, "")) / "Microsoft/Edge/Application/msedge.exe"
        if path.is_file():
            return str(path)
    raise RuntimeError("Microsoft Edge was not found on this PC.")


def open_window(port: int) -> subprocess.Popen:
    # A separate profile keeps this window apart from normal browsing, and keeps the process
    # alive until the window is closed.
    return subprocess.Popen([
        find_edge(), f"--app=http://127.0.0.1:{port}/", f"--user-data-dir={STATE / 'window'}",
        "--window-size=1280,900", "--no-first-run", "--no-default-browser-check",
        "--disable-background-mode", "--disable-features=msEdgeStartupBoost",
    ])


def window_is_open() -> bool:
    """Edge holds this file for as long as any window of our profile is open."""
    try:
        (STATE / "window" / "lockfile").unlink()
    except FileNotFoundError:
        return False
    except PermissionError:
        return True
    return False


def wait_until_closed(launcher: subprocess.Popen) -> None:
    # The launched process can hand over to another Edge process and end early, so its exit
    # alone does not mean that the window was closed.
    code = launcher.wait()
    print(f"Edge launcher ended with code {code}; window open: {window_is_open()}")
    closed_checks = 0
    while closed_checks < 3:
        closed_checks = 0 if window_is_open() else closed_checks + 1
        time.sleep(1)
    print("Window closed, stopping.")


def start_server():
    os.environ.update(
        ENVIRONMENT="desktop",
        TEMP_DIR=str(Path(tempfile.gettempdir()) / "frame-crunchbox-desktop"),
        MAX_CONCURRENT_DOWNLOADS="3",
    )
    os.chdir(STATE)  # a neutral folder, so that no .env file is picked up
    if not FROZEN:
        sys.path.insert(0, str(HERE.parent / "backend"))

    import uvicorn
    from fastapi.staticfiles import StaticFiles

    from app.main import app
    from app.services import ytdlp_service

    # Enough on a home connection: every quality, without slow JavaScript solving.
    ytdlp_service.DEFAULT_EXTRACTOR_ARGS["youtube"]["player_client"] = ["visionos"]
    app.mount("/", StaticFiles(directory=WEB, html=True))

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))  # reachable from this PC only
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True).start()
    deadline = time.time() + 60
    while not server.started:
        if time.time() > deadline:
            raise RuntimeError("The app did not start in time.")
        time.sleep(0.05)
    return server, listener.getsockname()[1]


def main() -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    port_file = STATE / "port"
    lock = open(STATE / "app.lock", "a+")
    try:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:  # already running, so just show another window
        if port_file.exists():
            open_window(int(port_file.read_text()))
        return

    port_file.unlink(missing_ok=True)
    sys.stdout = sys.stderr = open(STATE / "app.log", "w", encoding="utf-8", buffering=1)
    if FROZEN:
        os.environ["PATH"] = str(HERE / "bin") + os.pathsep + os.environ["PATH"]
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool} was not found on this PC.")
    if not (WEB / "index.html").is_file():
        raise RuntimeError("The page has not been built (desktop/dist is missing).")

    server, port = start_server()
    port_file.write_text(str(port))
    wait_until_closed(open_window(port))

    port_file.unlink(missing_ok=True)
    server.should_exit = True
    time.sleep(1)
    shutil.rmtree(os.environ["TEMP_DIR"], ignore_errors=True)
    os._exit(0)  # do not wait for a download that was still running


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if sys.stderr:
            traceback.print_exc()
        show_error(f"Frame Crunchbox could not start.\n\n{error}\n\nDetails: {STATE / 'app.log'}")
        os._exit(1)
