import asyncio
import json
import logging
import math
import tempfile
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
import torch
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from preprocess_single import (
    FEATURES_PER_FRAME_WITH_VELOCITY,
    SEQUENCE_LENGTH,
    add_velocity_features,
    extract_raw_sequence,
    resample_sequence,
)
from train_baseline import SimpleLSTMClassifier

PROJECT_ROOT = Path(__file__).resolve().parent
MODEL_PATH = PROJECT_ROOT / "models" / "combined_lstm.pt"
LABEL_MAP_PATH = PROJECT_ROOT / "models" / "label_map.json"
MODEL_VERSION = "combined-lstm-v1"
MAX_VIDEO_BYTES = 16 * 1024 * 1024
MAX_VIDEO_FRAMES = 240
MIN_VIDEO_FRAMES = 12
MIN_CONFIDENCE = 0.4
LOCAL_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
}
MEDIA_SUFFIXES = {
    "video/webm": ".webm",
    "video/mp4": ".mp4",
}

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GesturePrediction:
    label: str | None
    confidence: float
    accepted: bool
    reason: str | None = None


class InvalidGestureClip(ValueError):
    pass


def interpret_probabilities(
    probabilities: Sequence[float],
    labels: Sequence[str],
    threshold: float = MIN_CONFIDENCE,
) -> GesturePrediction:
    if not labels or len(probabilities) != len(labels):
        raise ValueError("Prediction scores must match the configured vocabulary.")
    if not 0 <= threshold <= 1:
        raise ValueError("The confidence threshold must be between zero and one.")

    scores = [float(score) for score in probabilities]
    if any(not math.isfinite(score) or score < 0 or score > 1 for score in scores):
        raise ValueError("Prediction scores must be finite probabilities.")

    best_index = max(range(len(scores)), key=scores.__getitem__)
    confidence = scores[best_index]
    accepted = confidence >= threshold
    return GesturePrediction(
        label=labels[best_index] if accepted else None,
        confidence=confidence,
        accepted=accepted,
        reason=None if accepted else "low_confidence",
    )


class GestureRecognizer:
    def __init__(self) -> None:
        try:
            label_data = json.loads(LABEL_MAP_PATH.read_text(encoding="utf-8"))
            dimensions = {
                key: int(label_data[key])
                for key in ("input_size", "hidden_size", "num_layers", "num_classes")
            }
            raw_labels = label_data["idx_to_label"]
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
            raise RuntimeError("The gesture model label map is missing or invalid.") from error

        labels = [raw_labels.get(str(index)) for index in range(dimensions["num_classes"])]
        if (
            dimensions["input_size"] != FEATURES_PER_FRAME_WITH_VELOCITY
            or dimensions["num_classes"] != len(labels)
            or any(not isinstance(label, str) or not label.strip() for label in labels)
            or len(set(labels)) != len(labels)
        ):
            raise RuntimeError("The gesture model label map does not match the inference contract.")

        self.labels = labels
        self.model = SimpleLSTMClassifier(
            input_size=dimensions["input_size"],
            hidden_size=dimensions["hidden_size"],
            num_layers=dimensions["num_layers"],
            num_classes=dimensions["num_classes"],
        )
        try:
            state = torch.load(MODEL_PATH, map_location="cpu", weights_only=True)
            self.model.load_state_dict(state)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            raise RuntimeError("The trained gesture model is missing or incompatible.") from error

        self.model.eval()

    @property
    def vocabulary(self) -> list[str]:
        return list(self.labels)

    @property
    def model_version(self) -> str:
        return MODEL_VERSION

    def predict_video(self, clip_path: Path) -> GesturePrediction:
        try:
            raw_sequence = extract_raw_sequence(
                str(clip_path),
                max_frames=MAX_VIDEO_FRAMES,
            )
        except (RuntimeError, ValueError) as error:
            raise InvalidGestureClip("The captured video could not be processed.") from error

        if len(raw_sequence) < MIN_VIDEO_FRAMES:
            raise InvalidGestureClip("The capture is too short to classify.")

        positions = np.asarray(raw_sequence, dtype=np.float32)
        if not np.isfinite(positions).all() or not np.any(np.abs(positions) > 1e-6):
            raise InvalidGestureClip("No hands were detected in the capture.")

        fixed_sequence = resample_sequence(positions, target_length=SEQUENCE_LENGTH)
        features = add_velocity_features(fixed_sequence).astype(np.float32, copy=False)
        if features.shape != (SEQUENCE_LENGTH, FEATURES_PER_FRAME_WITH_VELOCITY):
            raise RuntimeError("The gesture preprocessor produced an incompatible feature shape.")
        if not np.isfinite(features).all():
            raise InvalidGestureClip("The captured motion contains invalid landmark values.")

        with torch.inference_mode():
            logits = self.model(torch.from_numpy(features).unsqueeze(0))
            probabilities = torch.softmax(logits, dim=1)[0].tolist()
        return interpret_probabilities(probabilities, self.labels)


def create_app(recognizer: GestureRecognizer | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.recognizer = recognizer or GestureRecognizer()
        yield

    app = FastAPI(title="VTS-live Local Gesture Inference", lifespan=lifespan)

    @app.middleware("http")
    async def require_loopback_host(request: Request, call_next):
        if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse(
                status_code=403,
                content={"detail": "Gesture inference is available only on this device."},
            )
        return await call_next(request)

    @app.get("/api/gesture/v1/health")
    async def health():
        active_recognizer = app.state.recognizer
        return {
            "status": "ok",
            "api_version": 1,
            "sign_language": "asl",
            "model_version": active_recognizer.model_version,
            "vocabulary": active_recognizer.vocabulary,
            "max_video_bytes": MAX_VIDEO_BYTES,
        }

    @app.post("/api/gesture/v1/predict")
    async def predict(request: Request):
        origin = request.headers.get("origin", "").rstrip("/")
        if origin not in LOCAL_ORIGINS:
            raise HTTPException(status_code=403, detail="Only the local classroom app may submit a capture.")

        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        suffix = MEDIA_SUFFIXES.get(media_type)
        if suffix is None:
            raise HTTPException(status_code=415, detail="Upload a supported WebM or MP4 video capture.")

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_VIDEO_BYTES:
                    raise HTTPException(status_code=413, detail="The video capture exceeds the size limit.")
            except ValueError as error:
                raise HTTPException(status_code=400, detail="The content length is invalid.") from error

        with tempfile.TemporaryDirectory(prefix="vts-gesture-") as directory:
            clip_path = Path(directory) / f"capture{suffix}"
            total_bytes = 0
            with clip_path.open("wb") as clip_file:
                async for chunk in request.stream():
                    if total_bytes + len(chunk) > MAX_VIDEO_BYTES:
                        raise HTTPException(status_code=413, detail="The video capture exceeds the size limit.")
                    clip_file.write(chunk)
                    total_bytes += len(chunk)

            if total_bytes == 0:
                raise HTTPException(status_code=400, detail="The video capture is empty.")

            try:
                prediction = await asyncio.to_thread(
                    app.state.recognizer.predict_video,
                    clip_path,
                )
            except InvalidGestureClip as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            except Exception:
                logger.exception("Local gesture inference failed.")
                raise HTTPException(
                    status_code=503,
                    detail="Gesture inference is temporarily unavailable.",
                ) from None

        return {
            "request_id": str(uuid.uuid4()),
            "api_version": 1,
            "sign_language": "asl",
            "model_version": app.state.recognizer.model_version,
            "accepted": prediction.accepted,
            "label": prediction.label,
            "confidence": prediction.confidence,
            "reason": prediction.reason,
        }

    return app


app = create_app()
