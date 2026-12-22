"""
Run this on your PC while you want YouTube downloads to work on the public site:

    python backend/home_relay.py

It connects out to the site's server and carries only that server's YouTube traffic over
this PC's internet connection. It opens no ports and refuses every other destination.
"""
import argparse
import asyncio
import ipaddress
import json
import os
import secrets
import socket
import sys
import tempfile
from pathlib import Path

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

DEFAULT_SERVER = "https://frame-crunchbox.onrender.com"
ENV_FILE = Path(__file__).resolve().parent / ".env"
ALLOWED_DOMAINS = (
    "youtube.com", "youtu.be", "youtube-nocookie.com", "googlevideo.com", "ytimg.com",
    "youtubei.googleapis.com", "jnn-pa.googleapis.com",
)
CHUNK = 65536
STATE_DIR = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "FrameCrunchbox"


def load_token() -> str:
    """Reads RELAY_TOKEN from backend/.env, creating it on first use."""
    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "RELAY_TOKEN" and value.strip():
            return value.strip()
    token = secrets.token_urlsafe(32)
    if text and not text.endswith("\n"):
        text += "\n"
    ENV_FILE.write_text(f"{text}RELAY_TOKEN={token}\n", encoding="utf-8")
    print("First run. In Render > Environment, add this secret, then save and deploy:\n")
    print(f"    RELAY_TOKEN = {token}\n")
    print("Keep it private. It is saved in backend/.env, which git ignores.\n")
    return token


def acquire_single_instance():
    """Returns an open lock file, or None if another copy is already running."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock = open(STATE_DIR / "relay.lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def is_allowed(host: str, port: int) -> bool:
    host = host.lower()
    return port == 443 and any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)


async def dial(host: str, port: int):
    if not is_allowed(host, port):
        raise ConnectionError("destination not allowed")
    # IPv4 only: YouTube ties video links to one address, so every request must use the same one.
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, port, family=socket.AF_INET, type=socket.SOCK_STREAM)
    error = ConnectionError("no public address found")
    for info in infos:
        address = info[4][0]
        if not ipaddress.ip_address(address).is_global:
            continue
        try:
            return await asyncio.wait_for(asyncio.open_connection(address, port), 10)
        except (OSError, asyncio.TimeoutError) as e:
            error = e
    raise error


async def pipe(ws, reader, writer) -> None:
    async def upload():
        async for data in ws:
            writer.write(data)
            await writer.drain()

    async def download():
        while data := await reader.read(CHUNK):
            await ws.send(data)

    tasks = [asyncio.create_task(upload()), asyncio.create_task(download())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def serve_connection(base: str, headers: dict, control, request: dict) -> None:
    host = str(request["host"])
    writer = None
    try:
        reader, writer = await dial(host, int(request["port"]))
        async with connect(f"{base}/data/{request['id']}", additional_headers=headers,
                           compression=None) as ws:
            print(f"  -> {host}", flush=True)
            await pipe(ws, reader, writer)
    except Exception as e:
        print(f"  x  {host}: {e or type(e).__name__}", flush=True)
        try:
            await control.send(json.dumps({"id": request["id"], "error": str(e) or type(e).__name__}))
        except ConnectionClosed:
            pass
    finally:
        if writer:
            writer.close()


async def run(server: str, token: str) -> None:
    base = server.rstrip("/").replace("http", "ws", 1) + "/api/relay"
    headers = {"Authorization": f"Bearer {token}"}
    delay = 2
    tasks = set()
    while True:
        try:
            print(f"Connecting to {server} ...", flush=True)
            # A sleeping free Render server can take about a minute to wake up.
            async with connect(f"{base}/control", additional_headers=headers,
                               open_timeout=90) as control:
                print("Connected. Keep this window open. Press Ctrl+C to stop.", flush=True)
                delay = 2
                async for message in control:
                    task = asyncio.create_task(
                        serve_connection(base, headers, control, json.loads(message)))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
            print("Connection closed.", flush=True)
        except InvalidStatus as e:
            code = e.response.status_code
            if code == 403:
                print("Refused: RELAY_TOKEN in Render must match backend/.env.", flush=True)
            elif code == 404:
                print("The server does not have the relay yet. Deploy the new code.", flush=True)
            else:
                print(f"Server answered HTTP {code}.", flush=True)
        except Exception as e:  # runs unattended, so always retry
            print(f"Connection lost: {e or type(e).__name__}", flush=True)
        print(f"Trying again in {delay}s.", flush=True)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=DEFAULT_SERVER)
    args = parser.parse_args()
    if not args.server.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        sys.exit("--server must use https:// so that the token stays private.")
    lock = acquire_single_instance()
    if lock is None:
        sys.exit("Already running in the background. Nothing to do.")
    if sys.stdout is None:  # started hidden with pythonw, so there is no console
        sys.stdout = sys.stderr = open(STATE_DIR / "relay.log", "w", encoding="utf-8")
    try:
        asyncio.run(run(args.server, load_token()))
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
