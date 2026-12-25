"""Procesamiento temporal, anti-ruido por componentes conexas y suavizado de máscara."""

from __future__ import annotations

import cv2
import numpy as np
from numpy.typing import NDArray

from camara_obs.config.models import MaskConfig


def _filter_components(
    binary: NDArray[np.uint8],
    *,
    keep_largest_only: bool,
    min_area_ratio: float,
) -> NDArray[np.uint8]:
    """Elimina manchas/puntos aislados y opcionalmente conserva solo la silueta principal."""
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if num_labels <= 1:
        return binary

    total_pixels = binary.shape[0] * binary.shape[1]
    min_area = int(round(max(0.0, min_area_ratio) * total_pixels))

    valid_labels: list[tuple[int, int]] = []
    for label_idx in range(1, num_labels):
        area = int(stats[label_idx, cv2.CC_STAT_AREA])
        if area >= min_area and area > 0:
            valid_labels.append((area, label_idx))

    if not valid_labels:
        # Si ninguna componente alcanza el área mínima, conserva vacía la máscara.
        return np.zeros_like(binary)

    if keep_largest_only:
        _, best_label = max(valid_labels, key=lambda item: item[0])
        return np.where(labels == best_label, np.uint8(255), np.uint8(0))

    labels_arr = np.asarray(labels, dtype=np.int32)
    keep_mask = np.zeros(num_labels, dtype=bool)
    for _, label_idx in valid_labels:
        keep_mask[label_idx] = True
    return np.where(keep_mask[labels_arr], np.uint8(255), np.uint8(0))


def _fill_internal_holes(binary: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Rellena huecos internos encerrados dentro de la silueta mediante flood-fill."""
    h, w = binary.shape[:2]
    padded = np.zeros((h + 2, w + 2), dtype=np.uint8)
    padded[1:-1, 1:-1] = binary

    flood = padded.copy()
    mask = np.zeros((h + 4, w + 4), dtype=np.uint8)
    cv2.floodFill(flood, mask, (0, 0), 255)
    holes = cv2.bitwise_not(flood)[1:-1, 1:-1]
    return np.asarray(cv2.bitwise_or(binary, holes), dtype=np.uint8)


class MaskProcessor:
    """Refina la máscara cruda eliminando ruido, rellenando huecos y estabilizando bordes."""

    def __init__(self) -> None:
        self._prev_mask: NDArray[np.float32] | None = None

    def reset(self) -> None:
        """Limpia el estado temporal acumulado."""
        self._prev_mask = None

    def process(
        self,
        raw_mask: NDArray[np.float32],
        config: MaskConfig,
        *,
        target_size: tuple[int, int] | None = None,
        guide_bgr: NDArray[np.uint8] | None = None,
    ) -> NDArray[np.float32]:
        """Aplica escala de trabajo, EMA temporal, limpieza anti-ruido y refinamiento."""
        mask = np.clip(np.asarray(raw_mask, dtype=np.float32), 0.0, 1.0)
        if mask.ndim == 3:
            mask = np.squeeze(mask)

        base_h, base_w = mask.shape[:2]
        out_w, out_h = target_size if target_size is not None else (base_w, base_h)

        work_w = max(16, int(round(out_w * float(config.work_scale))))
        work_h = max(16, int(round(out_h * float(config.work_scale))))
        if mask.shape[1] != work_w or mask.shape[0] != work_h:
            work_mask = np.asarray(
                cv2.resize(mask, (work_w, work_h), interpolation=cv2.INTER_LINEAR),
                dtype=np.float32,
            )
        else:
            work_mask = mask

        alpha = float(config.temporal_smoothing)
        if (
            self._prev_mask is not None
            and self._prev_mask.shape == work_mask.shape
            and alpha > 0.0
        ):
            smoothed = alpha * self._prev_mask + (1.0 - alpha) * work_mask
        else:
            smoothed = work_mask
        self._prev_mask = smoothed.astype(np.float32, copy=True)

        binary = (smoothed >= float(config.threshold)).astype(np.uint8) * 255

        if config.morph_cleanup > 0:
            ksize = (
                config.morph_cleanup if config.morph_cleanup % 2 == 1 else config.morph_cleanup + 1
            )
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ksize, ksize))
            binary = np.asarray(cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel), dtype=np.uint8)
            binary = np.asarray(cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel), dtype=np.uint8)

        if config.keep_largest_only or config.min_area_ratio > 0.0:
            binary = _filter_components(
                binary,
                keep_largest_only=config.keep_largest_only,
                min_area_ratio=float(config.min_area_ratio),
            )

        if config.fill_holes:
            binary = _fill_internal_holes(binary)

        out = binary.astype(np.float32) / 255.0

        if config.edge_refine and guide_bgr is not None and guide_bgr.size > 0:
            out = np.asarray(cv2.bilateralFilter(out, d=5, sigmaColor=0.25, sigmaSpace=3.0))
        elif config.edge_refine:
            out = np.asarray(cv2.GaussianBlur(out, (3, 3), 0.0), dtype=np.float32)

        if config.edge_feather > 0:
            scaled_feather = max(1, int(round(config.edge_feather * float(config.work_scale))))
            blur_ksize = scaled_feather * 2 + 1
            out = np.asarray(cv2.GaussianBlur(out, (blur_ksize, blur_ksize), 0.0), dtype=np.float32)

        if out.shape[1] != out_w or out.shape[0] != out_h:
            out = np.asarray(
                cv2.resize(out, (out_w, out_h), interpolation=cv2.INTER_LINEAR),
                dtype=np.float32,
            )

        return np.asarray(np.clip(out, 0.0, 1.0), dtype=np.float32)
