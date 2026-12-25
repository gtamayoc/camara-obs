"""Módulos de segmentación de persona, procesamiento de máscara y composición."""

from camara_obs.vision.compositor import FrameCompositor, compute_animation_state
from camara_obs.vision.mask_processor import MaskProcessor
from camara_obs.vision.segmenter import (
    MODEL_FILENAME,
    MODEL_URL,
    MediaPipeSegmenter,
    PersonSegmenter,
    default_model_dir,
    ensure_model_downloaded,
)

__all__ = [
    "MODEL_FILENAME",
    "MODEL_URL",
    "FrameCompositor",
    "MaskProcessor",
    "MediaPipeSegmenter",
    "PersonSegmenter",
    "compute_animation_state",
    "default_model_dir",
    "ensure_model_downloaded",
]
