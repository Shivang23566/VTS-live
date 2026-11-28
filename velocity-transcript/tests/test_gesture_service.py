from pathlib import Path

from fastapi.testclient import TestClient

from gesture_service import (
    MAX_VIDEO_BYTES,
    GesturePrediction,
    create_app,
    interpret_probabilities,
)
from preprocess_single import extract_raw_sequence


LOCAL_ORIGIN = "http://127.0.0.1:5173"


class FakeRecognizer:
    model_version = "combined-lstm-test"
    vocabulary = ["Hello", "Thank you"]
    prediction = GesturePrediction(label="Hello", confidence=0.82, accepted=True)

    def __init__(self):
        self.received_clip = None

    def predict_video(self, clip_path: Path) -> GesturePrediction:
        self.received_clip = clip_path.read_bytes()
        return self.prediction


def create_client(recognizer: FakeRecognizer, base_url: str = "http://127.0.0.1:8001"):
    return TestClient(create_app(recognizer=recognizer), base_url=base_url)


def test_health_reports_asl_model_and_vocabulary():
    recognizer = FakeRecognizer()

    with create_client(recognizer) as client:
        response = client.get("/api/gesture/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "api_version": 1,
        "sign_language": "asl",
        "model_version": "combined-lstm-test",
        "vocabulary": ["Hello", "Thank you"],
        "max_video_bytes": MAX_VIDEO_BYTES,
    }


def test_prediction_accepts_only_same_device_video_and_returns_label():
    recognizer = FakeRecognizer()
    clip = b"bounded in-memory video payload"

    with create_client(recognizer) as client:
        response = client.post(
            "/api/gesture/v1/predict",
            content=clip,
            headers={
                "content-type": "video/webm",
                "origin": LOCAL_ORIGIN,
            },
        )

    assert response.status_code == 200
    assert recognizer.received_clip == clip
    assert response.json()["sign_language"] == "asl"
    assert response.json()["accepted"] is True
    assert response.json()["label"] == "Hello"
    assert response.json()["confidence"] == 0.82


def test_low_confidence_prediction_is_not_exposed_as_text():
    recognizer = FakeRecognizer()
    recognizer.prediction = GesturePrediction(
        label=None,
        confidence=0.31,
        accepted=False,
        reason="low_confidence",
    )

    with create_client(recognizer) as client:
        response = client.post(
            "/api/gesture/v1/predict",
            content=b"video",
            headers={
                "content-type": "video/webm",
                "origin": LOCAL_ORIGIN,
            },
        )

    assert response.status_code == 200
    assert response.json()["accepted"] is False
    assert response.json()["label"] is None
    assert response.json()["reason"] == "low_confidence"


def test_prediction_rejects_missing_or_remote_origin():
    recognizer = FakeRecognizer()

    with create_client(recognizer) as client:
        missing = client.post(
            "/api/gesture/v1/predict",
            content=b"video",
            headers={"content-type": "video/webm"},
        )
        remote = client.post(
            "/api/gesture/v1/predict",
            content=b"video",
            headers={
                "content-type": "video/webm",
                "origin": "https://untrusted.example",
            },
        )

    assert missing.status_code == 403
    assert remote.status_code == 403
    assert recognizer.received_clip is None


def test_service_rejects_non_loopback_host():
    with create_client(FakeRecognizer(), base_url="http://gesture.example") as client:
        response = client.get("/api/gesture/v1/health")

    assert response.status_code == 403


def test_prediction_rejects_unsupported_media_and_oversized_content():
    recognizer = FakeRecognizer()

    with create_client(recognizer) as client:
        media_response = client.post(
            "/api/gesture/v1/predict",
            content=b"video",
            headers={
                "content-type": "application/octet-stream",
                "origin": LOCAL_ORIGIN,
            },
        )
        size_response = client.post(
            "/api/gesture/v1/predict",
            content=b"",
            headers={
                "content-type": "video/webm",
                "content-length": str(MAX_VIDEO_BYTES + 1),
                "origin": LOCAL_ORIGIN,
            },
        )

    assert media_response.status_code == 415
    assert size_response.status_code == 413
    assert recognizer.received_clip is None


def test_prediction_threshold_is_explicit_and_unaccepted_labels_are_hidden():
    accepted = interpret_probabilities([0.6, 0.4], ["Hello", "Thank you"])
    rejected = interpret_probabilities([0.39, 0.38, 0.23], ["Hello", "Thank you", "Pleased"])

    assert accepted == GesturePrediction(label="Hello", confidence=0.6, accepted=True)
    assert rejected == GesturePrediction(
        label=None,
        confidence=0.39,
        accepted=False,
        reason="low_confidence",
    )


def test_video_preprocessing_stops_at_frame_limit_and_releases_resources(monkeypatch):
    import preprocess_single

    class FakeCapture:
        def __init__(self):
            self.frames_read = 0
            self.released = False

        def isOpened(self):
            return True

        def read(self):
            self.frames_read += 1
            return True, preprocess_single.np.zeros((2, 2, 3), dtype=preprocess_single.np.uint8)

        def release(self):
            self.released = True

    class FakeHands:
        def __init__(self, **_kwargs):
            self.closed = False

        def process(self, _frame):
            return type("Results", (), {"multi_hand_landmarks": None})()

        def close(self):
            self.closed = True

    capture = FakeCapture()
    hands = FakeHands()
    monkeypatch.setattr(preprocess_single.cv2, "VideoCapture", lambda _path: capture)
    monkeypatch.setattr(preprocess_single.mp_hands, "Hands", lambda **kwargs: hands)

    import pytest

    with pytest.raises(ValueError, match="exceeds the maximum of 2 frames"):
        extract_raw_sequence("capture.webm", max_frames=2)

    assert capture.frames_read == 3
    assert capture.released is True
    assert hands.closed is True
