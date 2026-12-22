import asyncio
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import home_relay
from app.config import settings
from app.main import app
from app.services import ytdlp_service as service
from app.services.relay_service import relay

client = TestClient(app)
VIDEO = "https://www.youtube.com/watch?v=sgTNYNxMK5c"


@pytest.fixture
def connected(monkeypatch):
    monkeypatch.setattr(relay, "control", object())
    monkeypatch.setattr(relay, "port", 9999)


@pytest.mark.parametrize("configured,supplied", [(None, "None"), (None, ""), ("right", "wrong")])
@pytest.mark.parametrize("path", ["control", "data/abc"])
def test_relay_requires_token(monkeypatch, configured, supplied, path):
    monkeypatch.setattr(settings, "RELAY_TOKEN", configured)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/relay/{path}", headers={"Authorization": f"Bearer {supplied}"}):
            pass


def test_direct_connection_when_relay_offline():
    assert service.get_proxy_opts(VIDEO) == {}


@pytest.mark.parametrize("url,used", [
    ("https://youtu.be/sgTNYNxMK5c", True),
    (VIDEO, True),
    ("https://vimeo.com/76979871", False),
    ("https://youtube.com.evil.example/x", False),
])
def test_relay_carries_only_youtube(connected, url, used):
    assert service.get_proxy_opts(url) == ({"proxy": "http://127.0.0.1:9999"} if used else {})


@pytest.mark.parametrize("call", [
    lambda d: service.fetch_video_info_sync(VIDEO),
    lambda d: service.fetch_playlist_info_sync(VIDEO),
    lambda d: service.download_media_sync(VIDEO, "video", "mp4", "best", "mp3", d),
])
def test_every_operation_uses_relay(connected, tmp_path, call):
    with patch.object(service, "get_effective_extractor_args", return_value={}), \
            patch.object(service.yt_dlp, "YoutubeDL", side_effect=RuntimeError("stop")) as ydl:
        with pytest.raises(RuntimeError):
            call(str(tmp_path))
    assert ydl.call_args.args[0]["proxy"] == "http://127.0.0.1:9999"


def test_light_client_used_through_relay(connected):
    with patch("app.services.pot_service.get_po_token") as get_po_token:
        args = service.get_effective_extractor_args(VIDEO)
    assert args["youtube"] == {"player_client": ["visionos"]}
    get_po_token.assert_not_called()


def test_offline_relay_is_explained(monkeypatch):
    monkeypatch.setattr(settings, "RELAY_TOKEN", "x")
    message = service.classify_ytdlp_error("Sign in to confirm you\u2019re not a bot")
    assert "home connection" in message


@pytest.mark.parametrize("host,port,ok", [
    ("www.youtube.com", 443, True),
    ("rr1---sn-abc.googlevideo.com", 443, True),
    ("www.youtube.com", 80, False),
    ("192.168.1.1", 443, False),
    ("localhost", 443, False),
    ("youtube.com.evil.example", 443, False),
])
def test_pc_allows_only_youtube(host, port, ok):
    assert home_relay.is_allowed(host, port) is ok


def test_only_one_copy_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(home_relay, "STATE_DIR", tmp_path)
    first = home_relay.acquire_single_instance()
    assert first is not None
    assert home_relay.acquire_single_instance() is None
    first.close()
    second = home_relay.acquire_single_instance()
    assert second is not None
    second.close()


def test_pc_refuses_private_address_behind_allowed_name():
    async def attempt():
        loop = asyncio.get_running_loop()

        async def resolve(*args, **kwargs):
            return [(2, 1, 6, "", ("192.168.1.1", 443))]

        with patch.object(loop, "getaddrinfo", resolve):
            await home_relay.dial("www.youtube.com", 443)

    with pytest.raises(ConnectionError, match="no public address"):
        asyncio.run(attempt())
