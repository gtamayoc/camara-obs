"""Motor de segmentación de persona ligero para CPU con MediaPipe Tasks."""

from __future__ import annotations

import logging
import os
import time
import urllib.request
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/image_segmenter/"
    "selfie_segmenter_landscape/float16/latest/selfie_segmenter_landscape.tflite"
)
MODEL_FILENAME = "selfie_segmenter_landscape.tflite"
_SEGMENT_INPUT_MAX_SIZE = (320, 180)


def default_model_dir() -> Path:
    """Devuelve el directorio local de caché para modelos TFLite."""
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "camara-obs" / "models"
    return Path.home() / ".cache" / "camara-obs" / "models"


def ensure_model_downloaded(model_dir: Path | None = None) -> Path:
    """Asegura que el modelo selfie_segmenter_landscape.tflite exista en disco."""
    target_dir = model_dir if model_dir is not None else default_model_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    model_path = target_dir / MODEL_FILENAME
    if model_path.exists() and model_path.stat().st_size > 0:
        return model_path

    tmp_path = model_path.with_suffix(model_path.suffix + ".part")
    logger.info("Descargando modelo de segmentación desde %s -> %s", MODEL_URL, model_path)
    try:
        urllib.request.urlretrieve(MODEL_URL, tmp_path)
        if not tmp_path.exists() or tmp_path.stat().st_size == 0:
            msg = "El archivo descargado del modelo está vacío."
            raise RuntimeError(msg)
        os.replace(tmp_path, model_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return model_path


class PersonSegmenter(Protocol):
    """Protocolo para motores de segmentación de persona."""

    def segment(self, frame_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
        """Devuelve una máscara float32 en [0, 1] con forma (H, W)."""
        ...

    def close(self) -> None:
        """Libera recursos nativos del segmentador."""
        ...


class MediaPipeSegmenter:
    """Segmentador ligero en CPU basado en MediaPipe Tasks ImageSegmenter."""

    def __init__(self, model_path: Path | None = None, model_dir: Path | None = None) -> None:
        import mediapipe as mp

        resolved_path = (
            model_path if model_path is not None else ensure_model_downloaded(model_dir=model_dir)
        )
        self._mp: Any = mp
        self._model_path = resolved_path
        options = mp.tasks.vision.ImageSegmenterOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(resolved_path)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            output_confidence_masks=True,
            output_category_mask=False,
        )
        self._segmenter: Any = mp.tasks.vision.ImageSegmenter.create_from_options(options)
        self._person_mask_index = self._resolve_person_index()
        self._last_timestamp_ms = 0

    @property
    def model_path(self) -> Path:
        return self._model_path

    @property
    def labels(self) -> list[str]:
        raw_labels = getattr(self._segmenter, "labels", None)
        if not raw_labels:
            return []
        return [str(label) for label in raw_labels]

    def _resolve_person_index(self) -> int | None:
        labels = [label.lower() for label in self.labels]
        for idx, label in enumerate(labels):
            if any(token in label for token in ("person", "selfie", "foreground")):
                return idx
        return None

    def _next_timestamp_ms(self) -> int:
        now_ms = int(time.monotonic() * 1000)
        ts = max(self._last_timestamp_ms + 1, now_ms)
        self._last_timestamp_ms = ts
        return ts

    def segment(
        self,
        frame_bgr: NDArray[np.uint8],
        *,
        output_size: tuple[int, int] | None = None,
    ) -> NDArray[np.float32]:
        """Ejecuta segmentación en un frame BGR (pre-escalado para bajo coste CPU)."""
        orig_h, orig_w = frame_bgr.shape[:2]
        max_w, max_h = _SEGMENT_INPUT_MAX_SIZE
        if orig_w > max_w or orig_h > max_h:
            infer_bgr = np.asarray(
                cv2.resize(frame_bgr, (max_w, max_h), interpolation=cv2.INTER_AREA),
                dtype=np.uint8,
            )
        else:
            infer_bgr = frame_bgr

        rgb = cv2.cvtColor(infer_bgr, cv2.COLOR_BGR2RGB)
        contiguous_rgb = np.ascontiguousarray(rgb)
        mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=contiguous_rgb)
        result = self._segmenter.segment_for_video(mp_image, self._next_timestamp_ms())

        confidence_masks = result.confidence_masks
        target_w, target_h = output_size if output_size is not None else (orig_w, orig_h)
        if not confidence_masks:
            return np.zeros((target_h, target_w), dtype=np.float32)

        if len(confidence_masks) == 1:
            index = 0
        elif self._person_mask_index is not None and self._person_mask_index < len(
            confidence_masks
        ):
            index = self._person_mask_index
        else:
            index = 1

        mask = np.asarray(confidence_masks[index].numpy_view(), dtype=np.float32).copy()
        if mask.ndim == 3:
            mask = np.squeeze(mask)

        if output_size is not None and (mask.shape[1] != target_w or mask.shape[0] != target_h):
            mask = np.asarray(
                cv2.resize(mask, (target_w, target_h), interpolation=cv2.INTER_LINEAR),
                dtype=np.float32,
            )

        return np.asarray(np.clip(mask, 0.0, 1.0), dtype=np.float32)

    def close(self) -> None:
        if self._segmenter is not None:
            self._segmenter.close()
            self._segmenter = None
