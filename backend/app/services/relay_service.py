"""
Sends YouTube traffic out through the owner's home connection.

home_relay.py runs on the owner's PC and keeps a control WebSocket open to this server.
yt-dlp uses a proxy that listens on localhost here. For every connection yt-dlp makes, the
PC is asked to dial the target and to attach a data WebSocket, which carries the raw
(still TLS-encrypted) bytes. The PC only makes outgoing connections.
"""
import asyncio
import hmac
import logging
import secrets
from typing import Dict, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings

logger = logging.getLogger("relay")
router = APIRouter()

CONNECT_TIMEOUT = 25
CHUNK = 65536


class Relay:
    def __init__(self) -> None:
        self.control: Optional[WebSocket] = None
        self.port: Optional[int] = None
        self._server: Optional[asyncio.AbstractServer] = None
        self._pending: Dict[str, asyncio.Future] = {}

    @property
    def enabled(self) -> bool:
        return bool(settings.RELAY_TOKEN)

    @property
    def connected(self) -> bool:
        return self.control is not None and self.port is not None

    @property
    def proxy_url(self) -> Optional[str]:
        return f"http://127.0.0.1:{self.port}" if self.connected else None

    async def start(self) -> None:
        if self.enabled:
            self._server = await asyncio.start_server(self._handle_client, "127.0.0.1", 0)
            self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._server:
            self._server.close()
        self._server = self.port = None

    def authorized(self, ws: WebSocket) -> bool:
        expected = f"Bearer {settings.RELAY_TOKEN}".encode()
        supplied = ws.headers.get("authorization", "").encode()
        return self.enabled and hmac.compare_digest(supplied, expected)

    def fail(self, conn_id: str, reason: str) -> None:
        future = self._pending.get(conn_id)
        if future and not future.done():
            future.set_exception(ConnectionError(reason))

    def attach(self, conn_id: str, ws: WebSocket) -> Optional[asyncio.Event]:
        future = self._pending.get(conn_id)
        if not future or future.done():
            return None
        finished = asyncio.Event()
        future.set_result((ws, finished))
        return finished

    async def _open(self, host: str, port: int):
        control = self.control
        if control is None:
            raise ConnectionError("home connection is offline")
        conn_id = secrets.token_hex(8)
        future = asyncio.get_running_loop().create_future()
        self._pending[conn_id] = future
        try:
            await control.send_json({"id": conn_id, "host": host, "port": port})
            return await asyncio.wait_for(future, CONNECT_TIMEOUT)
        finally:
            self._pending.pop(conn_id, None)

    async def _handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        finished = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            method, target, _ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
            if method != "CONNECT":
                writer.write(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
                await writer.drain()
                return
            host, port = target.rsplit(":", 1)
            try:
                ws, finished = await self._open(host, int(port))
            except Exception as e:
                logger.warning("Home relay could not reach %s: %s", host, e or type(e).__name__)
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                await writer.drain()
                return
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            await self._pipe(reader, writer, ws)
        except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            pass
        finally:
            if finished:
                finished.set()
            writer.close()

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, ws: WebSocket) -> None:
        async def upload():
            while data := await reader.read(CHUNK):
                await ws.send_bytes(data)

        async def download():
            while True:
                writer.write(await ws.receive_bytes())
                await writer.drain()

        tasks = [asyncio.create_task(upload()), asyncio.create_task(download())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


relay = Relay()


@router.websocket("/relay/control")
async def relay_control(ws: WebSocket):
    if not relay.authorized(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    previous, relay.control = relay.control, ws
    if previous:
        try:
            await previous.close()
        except RuntimeError:
            pass
    logger.info("Home relay connected")
    try:
        while True:
            message = await ws.receive_json()
            relay.fail(str(message.get("id")), str(message.get("error")))
    except WebSocketDisconnect:
        pass
    finally:
        if relay.control is ws:
            relay.control = None
            logger.info("Home relay disconnected")


@router.websocket("/relay/data/{conn_id}")
async def relay_data(ws: WebSocket, conn_id: str):
    if not relay.authorized(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    finished = relay.attach(conn_id, ws)
    if finished:
        await finished.wait()
    try:
        await ws.close()
    except RuntimeError:
        pass  # already closed by the PC
