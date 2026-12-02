import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


LOCAL_ORIGIN = "http://localhost:5173"
CLIP = b"private captured clip"


class FakeUpstreamClient:
    response = httpx.Response(
        200,
        json={
            "api_version": 1,
            "sign_language": "asl",
            "accepted": True,
            "label": "Hello",
            "confidence": 0.82,
            "reason": None,
        },
    )
    error = None
    calls = []

    def __init__(self, **kwargs):
        self.timeout = kwargs["timeout"]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, url, headers):
        self.calls.append(("GET", url, headers, None))
        if self.error:
            raise self.error
        return self.response

    async def post(self, url, content, headers):
        self.calls.append(("POST", url, headers, content))
        if self.error:
            raise self.error
        return self.response


@pytest.fixture
def client(monkeypatch, tmp_path):
    FakeUpstreamClient.calls = []
    FakeUpstreamClient.error = None
    FakeUpstreamClient.response = httpx.Response(200, json={"status": "ok"})
    monkeypatch.setattr("backend.app.main.httpx.AsyncClient", FakeUpstreamClient)
    monkeypatch.delenv("GESTURE_SERVICE_URL", raising=False)
    monkeypatch.delenv("GESTURE_INTERNAL_TOKEN", raising=False)
    settings = Settings(
        database=tmp_path / "unused.sqlite3",
        origins=(LOCAL_ORIGIN, "http://127.0.0.1:5173"),
    )
    app = create_app(settings=settings, service=object())
    with TestClient(app, base_url="http://localhost:8000") as test_client:
        yield test_client


def test_health_proxies_to_configured_worker_and_adds_internal_token(client, monkeypatch):
    monkeypatch.setenv("GESTURE_SERVICE_URL", "https://gesture.example")
    monkeypatch.setenv("GESTURE_INTERNAL_TOKEN", "server-only")
    app = create_app(
        settings=Settings(database="unused.sqlite3", origins=(LOCAL_ORIGIN,)),
        service=object(),
    )
    with TestClient(app) as configured_client:
        response = configured_client.get("/api/gesture/v1/health")

    assert response.status_code == 200
    assert FakeUpstreamClient.calls[-1] == (
        "GET",
        "https://gesture.example/api/gesture/v1/health",
        {"X-Internal-Token": "server-only"},
        None,
    )


def test_predict_streams_allowed_video_to_worker_without_logging_body(client, monkeypatch):
    monkeypatch.setenv("GESTURE_SERVICE_URL", "https://gesture.example")
    monkeypatch.setenv("GESTURE_INTERNAL_TOKEN", "server-only")
    app = create_app(
        settings=Settings(database="unused.sqlite3", origins=(LOCAL_ORIGIN,)),
        service=object(),
    )
    with TestClient(app, base_url="http://localhost:8000") as configured_client:
        response = configured_client.post(
            "/api/gesture/v1/predict",
            content=CLIP,
            headers={"origin": LOCAL_ORIGIN, "content-type": "video/webm"},
        )

    assert response.status_code == 200
    assert FakeUpstreamClient.calls[-1] == (
        "POST",
        "https://gesture.example/api/gesture/v1/predict",
        {"X-Internal-Token": "server-only", "Content-Type": "video/webm"},
        CLIP,
    )
    assert "private captured clip" not in response.text


def test_predict_accepts_exact_render_forwarded_origin(client):
    FakeUpstreamClient.response = httpx.Response(200, json={"accepted": True})
    # This fixture deliberately has no worker configured, so origin validation passes first.
    response = client.post(
        "/api/gesture/v1/predict",
        content=CLIP,
        headers={
            "origin": "https://vts.example",
            "content-type": "video/mp4",
            "x-forwarded-host": "vts.example",
            "x-forwarded-proto": "https",
        },
    )

    assert response.status_code == 503  # No worker configured in this fixture.


@pytest.mark.parametrize(
    "headers",
    [
        {"content-type": "video/webm"},
        {"origin": "https://attacker.example", "content-type": "video/webm"},
    ],
)
def test_predict_rejects_missing_or_cross_origin_origin(client, headers):
    response = client.post("/api/gesture/v1/predict", content=CLIP, headers=headers)
    assert response.status_code == 403


def test_predict_rejects_unsupported_media_and_oversized_stream(client):
    unsupported = client.post(
        "/api/gesture/v1/predict",
        content=CLIP,
        headers={"origin": LOCAL_ORIGIN, "content-type": "application/octet-stream"},
    )
    oversized = client.post(
        "/api/gesture/v1/predict",
        content=b"x" * (16 * 1024 * 1024 + 1),
        headers={"origin": LOCAL_ORIGIN, "content-type": "video/webm"},
    )

    assert unsupported.status_code == 415
    assert oversized.status_code == 413


def test_predict_enforces_limit_while_streaming_without_content_length(client):
    oversized_stream = iter([b"x" * (16 * 1024 * 1024), b"x"])
    response = client.post(
        "/api/gesture/v1/predict",
        content=oversized_stream,
        headers={"origin": LOCAL_ORIGIN, "content-type": "video/webm"},
    )

    assert response.status_code == 413


def test_unconfigured_and_failed_upstream_return_generic_503(client, monkeypatch):
    missing = client.get("/api/gesture/v1/health")
    assert missing.status_code == 503
    assert "not configured" in missing.json()["detail"].lower()

    monkeypatch.setenv("GESTURE_SERVICE_URL", "https://gesture.example")
    monkeypatch.setenv("GESTURE_INTERNAL_TOKEN", "server-only")
    app = create_app(
        settings=Settings(database="unused.sqlite3", origins=(LOCAL_ORIGIN,)),
        service=object(),
    )
    FakeUpstreamClient.error = httpx.ConnectError("sensitive upstream detail")
    with TestClient(app) as configured_client:
        response = configured_client.get("/api/gesture/v1/health")

    assert response.status_code == 503
    assert "sensitive upstream detail" not in response.text
