"""Garbage-detection model (Keras, binary sigmoid: > threshold = Dirty).

Same model and preprocessing as the original demo: `model.keras` from the
Hugging Face repo, image resized to 224x224 (nearest, like keras `load_img`),
RGB, scaled to [0, 1]. The model is downloaded and loaded once, in a worker
thread at startup, so the API is usable while it loads.
"""

import asyncio
import io
import logging
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError

from app.core.config import settings

logger = logging.getLogger("app.ml")

IMAGE_SIZE = (224, 224)
# Pillow format name -> file extension. Same image types as the original demo (jpg, jpeg, png).
ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png"}


class ModelUnavailableError(Exception):
    pass


class InvalidImageError(Exception):
    pass


@dataclass(slots=True, frozen=True)
class Prediction:
    is_dirty: bool
    dirty_score: float  # raw sigmoid output, 0..1

    @property
    def label(self) -> str:
        return "Dirty" if self.is_dirty else "Clean"

    @property
    def confidence(self) -> float:
        return self.dirty_score if self.is_dirty else 1 - self.dirty_score


_model: Any = None
_status = "not_loaded"  # not_loaded | loading | ready | failed | disabled
_predict_lock = threading.Lock()


def status() -> str:
    return _status


def _load_blocking() -> None:
    global _model, _status
    _status = "loading"
    try:
        from huggingface_hub import hf_hub_download

        path = hf_hub_download(repo_id=settings.ML_MODEL_REPO_ID, filename=settings.ML_MODEL_FILENAME)
        import tensorflow as tf  # imported here: slow, and not needed when the model is disabled

        _model = tf.keras.models.load_model(path)
        _status = "ready"
        logger.info("Garbage-detection model loaded from %s/%s", settings.ML_MODEL_REPO_ID, settings.ML_MODEL_FILENAME)
    except Exception:
        _status = "failed"
        logger.exception("Could not download or load the garbage-detection model")


async def load_model() -> None:
    global _status
    if not settings.ML_MODEL_ENABLED:
        _status = "disabled"
        return
    await asyncio.to_thread(_load_blocking)


def read_image(data: bytes) -> tuple[Image.Image, str]:
    """Decode and check an upload. Returns the RGB image and the file extension to store it with."""
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InvalidImageError("The file is not a readable image") from exc
    ext = ALLOWED_FORMATS.get(img.format or "")
    if ext is None:
        raise InvalidImageError("Only JPG and PNG images are accepted")
    return img.convert("RGB"), ext


def _preprocess(img: Image.Image) -> np.ndarray:
    arr = np.asarray(img.resize(IMAGE_SIZE, Image.Resampling.NEAREST), dtype=np.float32) / 255.0
    return np.expand_dims(arr, axis=0)


def _predict_blocking(img: Image.Image) -> float:
    batch = _preprocess(img)
    with _predict_lock:
        out = _model(batch, training=False)
    return float(np.asarray(out).reshape(-1)[0])


async def predict(img: Image.Image) -> Prediction:
    if _status != "ready":
        raise ModelUnavailableError(_status)
    score = await asyncio.to_thread(_predict_blocking, img)
    return Prediction(is_dirty=score > settings.ML_DIRTY_THRESHOLD, dirty_score=score)
