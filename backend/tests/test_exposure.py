from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.utils.security import validate_and_sanitize_url

client = TestClient(app)
VIDEO = "https://www.youtube.com/watch?v=sgTNYNxMK5c"


@pytest.mark.parametrize("job_id", ["x/../../victim", "..\\victim", "a/b", "", "a" * 65])
def test_unsafe_job_id_rejected(job_id):
    with patch("app.routes.download.download_media_sync") as download:
        response = client.post("/api/download", json={"url": VIDEO, "job_id": job_id})
    assert response.status_code == 422
    download.assert_not_called()


def test_temp_directory_name_is_not_client_controlled(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "TEMP_DIR", str(tmp_path))
    with patch("app.routes.download.download_media_sync", side_effect=ValueError("stop")) as download:
        client.post("/api/download", json={"url": "https://example.com/v", "job_id": "job_abc123"})
    assert "job_abc123" not in download.call_args.kwargs["target_dir"]
    assert list(tmp_path.iterdir()) == []


def test_debug_endpoint_off_by_default():
    assert client.get("/api/debug").status_code == 404


def test_shared_address_range_blocked():
    with pytest.raises(ValueError, match="forbidden"):
        validate_and_sanitize_url("http://100.64.0.1/")
