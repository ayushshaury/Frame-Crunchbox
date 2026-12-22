from pathlib import Path
from unittest.mock import patch

import pytest
from yt_dlp.utils import DownloadError

from app.services import ytdlp_service as service

VIDEO = "https://www.youtube.com/watch?v=sgTNYNxMK5c"
FORBIDDEN = "ERROR: unable to download video data: HTTP Error 403: Forbidden"


def run(tmp_path, errors, url=VIDEO):
    """Runs a download whose sessions fail with each error in turn, then succeed."""
    sessions = []

    class FakeYDL:
        def __init__(self, opts):
            sessions.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def download(self, urls):
            if len(sessions) <= len(errors):
                raise DownloadError(errors[len(sessions) - 1])
            (Path(tmp_path) / "video.mp4").write_bytes(b"ok")

    with patch.object(service.yt_dlp, "YoutubeDL", FakeYDL), \
            patch.object(service, "get_effective_extractor_args", return_value={}):
        try:
            return service.download_media_sync(url, "video", "mp4", "360p", "mp3", str(tmp_path)), len(sessions)
        except ValueError as e:
            return e, len(sessions)


def test_retries_refused_session(tmp_path):
    (path, _), sessions = run(tmp_path, [FORBIDDEN, FORBIDDEN])
    assert path.name == "video.mp4"
    assert sessions == 3


def test_gives_up_after_limit(tmp_path):
    result, sessions = run(tmp_path, [FORBIDDEN] * 10)
    assert isinstance(result, ValueError)
    assert sessions == service.MAX_DOWNLOAD_ATTEMPTS


@pytest.mark.parametrize("error,url", [("ERROR: Private video", VIDEO), (FORBIDDEN, "https://vimeo.com/1")])
def test_other_failures_are_not_retried(tmp_path, error, url):
    result, sessions = run(tmp_path, [error], url)
    assert isinstance(result, ValueError)
    assert sessions == 1
