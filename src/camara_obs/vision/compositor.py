"""Compositor acelerado con Rust (PyO3) y fallback Python para RGBA transparente y Chroma Key."""

from __future__ import annotations

import colorsys
import logging
import math
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from camara_obs.config.models import ChromaConfig, OutlineConfig, hex_to_bgr, hex_to_rgb

logger = logging.getLogger(__name__)

_native: Any = None
try:
    from camara_obs import _native as _native_mod

    _native = _native_mod
except ImportError:
    logger.debug("Módulo nativo camara_obs._native no disponible; usando fallback Python.")


def _build_rainbow_lut() -> NDArray[np.uint8]:
    """Genera una LUT de 256 colores arcoíris en formato BGR."""
    lut = np.empty((256, 3), dtype=np.uint8)
    for i in range(256):
        r, g, b = colorsys.hsv_to_rgb(i / 256.0, 1.0, 1.0)
        lut[i, 0] = int(round(b * 255.0))
        lut[i, 1] = int(round(g * 255.0))
        lut[i, 2] = int(round(r * 255.0))
    return lut


_RAINBOW_LUT_BGR: NDArray[np.uint8] = _build_rainbow_lut()
_RAINBOW_LUT_RGB: NDArray[np.uint8] = _RAINBOW_LUT_BGR[:, ::-1].copy()


def compute_animation_state(
    outline: OutlineConfig,
    elapsed_s: float,
) -> tuple[tuple[int, int, int] | None, float, float, float]:
    """Calcula color BGR (o None para rainbow_wave) y escalas de grosor, opacidad y brillo."""
    mode = outline.animation_mode
    speed = float(outline.animation_speed)

    if mode == "static":
        return hex_to_bgr(outline.color), 1.0, 1.0, 1.0

    if mode == "rainbow":
        hue = (elapsed_s * speed * 0.25) % 1.0
        r, g, b = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
        bgr = (int(round(b * 255.0)), int(round(g * 255.0)), int(round(r * 255.0)))
        return bgr, 1.0, 1.0, 1.0

    if mode == "rainbow_wave":
        return None, 1.0, 1.0, 1.0

    wave = 0.5 + 0.5 * math.sin(2.0 * math.pi * speed * 0.5 * elapsed_s)
    thickness_scale = 0.8 + 0.35 * wave
    opacity_scale = 0.45 + 0.55 * wave
    glow_scale = 0.4 + 0.8 * wave
    return hex_to_bgr(outline.color), thickness_scale, opacity_scale, glow_scale


class FrameCompositor:
    """Compone la silueta recortada con contorno animado en RGBA transparente o BGR Chroma Key."""

    def __init__(self, *, use_native: bool = True) -> None:
        self._use_native = use_native and (_native is not None)
        self._wave_grid_shape: tuple[int, int] | None = None
        self._wave_grid: NDArray[np.float32] | None = None

    @property
    def backend_name(self) -> str:
        """Devuelve 'rust' si usa el núcleo compilado PyO3, o 'python' en fallback."""
        return "rust" if self._use_native else "python"

    def _get_wave_grid(self, height: int, width: int) -> NDArray[np.float32]:
        if self._wave_grid is None or self._wave_grid_shape != (height, width):
            y_norm = np.linspace(0.0, 0.5, height, dtype=np.float32)[:, np.newaxis]
            x_norm = np.linspace(0.0, 0.5, width, dtype=np.float32)[np.newaxis, :]
            self._wave_grid = (x_norm + y_norm).astype(np.float32)
            self._wave_grid_shape = (height, width)
        return self._wave_grid

    def _compute_distance_field(
        self,
        clean_mask: NDArray[np.float32],
        work_scale: float,
    ) -> NDArray[np.float32]:
        height, width = clean_mask.shape[:2]
        eff_scale = min(float(work_scale), 0.25) if width >= 640 and height >= 360 else work_scale
        if eff_scale < 0.99 and width >= 64 and height >= 64:
            sw = max(16, int(round(width * eff_scale)))
            sh = max(16, int(round(height * eff_scale)))
            small_mask = cv2.resize(clean_mask, (sw, sh), interpolation=cv2.INTER_NEAREST)
            fg_bin = (small_mask >= 0.5).astype(np.uint8)
            dist_small = cv2.distanceTransform(1 - fg_bin, cv2.DIST_L2, 3) * (1.0 / eff_scale)
            dist = np.asarray(
                cv2.resize(dist_small, (width, height), interpolation=cv2.INTER_LINEAR),
                dtype=np.float32,
            )
            return np.ascontiguousarray(dist, dtype=np.float32)

        fg_bin = (clean_mask >= 0.5).astype(np.uint8)
        dist = np.asarray(cv2.distanceTransform(1 - fg_bin, cv2.DIST_L2, 3), dtype=np.float32)
        return np.ascontiguousarray(dist, dtype=np.float32)

    def _prepare_mask(
        self,
        mask: NDArray[np.float32],
        height: int,
        width: int,
    ) -> NDArray[np.float32]:
        if mask.dtype == np.float32 and mask.shape == (height, width) and mask.flags.c_contiguous:
            return mask
        clean = np.clip(np.asarray(mask, dtype=np.float32), 0.0, 1.0)
        if clean.shape != (height, width):
            clean = np.asarray(
                cv2.resize(clean, (width, height), interpolation=cv2.INTER_LINEAR),
                dtype=np.float32,
            )
        return np.ascontiguousarray(clean, dtype=np.float32)

    def compose_rgba(
        self,
        frame_bgr: NDArray[np.uint8],
        mask: NDArray[np.float32],
        outline: OutlineConfig,
        *,
        elapsed_s: float = 0.0,
        premultiplied_alpha: bool = True,
        work_scale: float = 0.5,
    ) -> NDArray[np.uint8]:
        """Genera un frame RGBA (H, W, 4) con fondo 100% transparente (alpha == 0)."""
        height, width = frame_bgr.shape[:2]
        clean_mask = self._prepare_mask(mask, height, width)
        need_dist = outline.enabled and (outline.thickness > 0 or outline.glow_radius > 0)
        dist = (
            self._compute_distance_field(clean_mask, work_scale)
            if need_dist
            else np.zeros((height, width), dtype=np.float32)
        )

        if self._use_native and _native is not None:
            contiguous_frame = np.ascontiguousarray(frame_bgr, dtype=np.uint8)
            color_rgb = hex_to_rgb(outline.color)
            result = _native.compose_rgba(
                contiguous_frame,
                clean_mask,
                dist,
                bool(outline.enabled),
                color_rgb,
                float(outline.thickness),
                float(outline.opacity),
                float(outline.glow_radius),
                float(outline.glow_intensity),
                outline.animation_mode,
                float(outline.animation_speed),
                float(elapsed_s),
                bool(premultiplied_alpha),
            )
            return np.asarray(result, dtype=np.uint8)

        return self._compose_rgba_python(
            frame_bgr,
            clean_mask,
            dist,
            outline,
            elapsed_s=elapsed_s,
            premultiplied_alpha=premultiplied_alpha,
        )

    def _compose_rgba_python(
        self,
        frame_bgr: NDArray[np.uint8],
        clean_mask: NDArray[np.float32],
        dist: NDArray[np.float32],
        outline: OutlineConfig,
        *,
        elapsed_s: float,
        premultiplied_alpha: bool,
    ) -> NDArray[np.uint8]:
        height, width = frame_bgr.shape[:2]
        out = np.zeros((height, width, 4), dtype=np.uint8)

        color_bgr, t_scale, o_scale, g_scale = compute_animation_state(outline, elapsed_s)
        eff_t = float(outline.thickness) * t_scale
        eff_o = float(outline.opacity) * o_scale
        eff_g = float(outline.glow_radius) * g_scale
        eff_gi = min(1.0, float(outline.glow_intensity) * g_scale)

        effect_alpha = np.zeros((height, width), dtype=np.float32)
        if outline.enabled and (eff_t > 0.0 or eff_g > 0.0):
            if eff_t > 0.0 and eff_o > 0.0:
                outline_a = np.clip(eff_t - dist + 0.5, 0.0, 1.0) * eff_o
            else:
                outline_a = np.zeros((height, width), dtype=np.float32)
            if eff_g > 0.0 and eff_gi > 0.0:
                glow_d = np.maximum(dist - eff_t, 0.0)
                glow_a = (np.clip(1.0 - glow_d / eff_g, 0.0, 1.0) ** 2) * eff_gi
            else:
                glow_a = np.zeros((height, width), dtype=np.float32)
            effect_alpha = np.clip(np.maximum(outline_a, glow_a), 0.0, 1.0)
            effect_alpha[effect_alpha < 0.03] = 0.0

        fg_a = clean_mask.copy()
        fg_a[fg_a < 0.02] = 0.0
        fg_a[fg_a > 0.98] = 1.0

        eff_contrib = effect_alpha * (1.0 - fg_a)
        out_a = np.clip(fg_a + eff_contrib, 0.0, 1.0)
        active = out_a > 0.0
        if not np.any(active):
            return out

        fg_rgb = frame_bgr[:, :, ::-1].astype(np.float32)
        fa = fg_a[active, np.newaxis]
        ec = eff_contrib[active, np.newaxis]
        oa = out_a[active, np.newaxis]

        if color_bgr is not None:
            eff_rgb = np.array((color_bgr[2], color_bgr[1], color_bgr[0]), dtype=np.float32)
        else:
            phase = (elapsed_s * float(outline.animation_speed) * 0.35) % 1.0
            wave_vals = (self._get_wave_grid(height, width)[active] + phase) % 1.0
            lut_idx = (wave_vals * 255.0).astype(np.uint8)
            eff_rgb = _RAINBOW_LUT_RGB[lut_idx].astype(np.float32)

        premul = fg_rgb[active] * fa + eff_rgb * ec
        a_u8 = np.clip(np.round(oa * 255.0), 0.0, 255.0)
        if premultiplied_alpha:
            rgb_u8 = np.clip(np.round(premul), 0.0, a_u8).astype(np.uint8)
        else:
            safe_oa = np.maximum(oa, 1e-6)
            rgb_u8 = np.clip(np.round(premul / safe_oa), 0.0, 255.0).astype(np.uint8)

        out[active, :3] = rgb_u8
        out[active, 3] = a_u8[:, 0].astype(np.uint8)
        return out

    def compose(
        self,
        frame_bgr: NDArray[np.uint8],
        mask: NDArray[np.float32],
        outline: OutlineConfig,
        chroma: ChromaConfig,
        elapsed_s: float = 0.0,
        *,
        work_scale: float = 1.0,
    ) -> NDArray[np.uint8]:
        """Genera un frame BGR con fondo Chroma Key exacto, contorno animado y silueta."""
        height, width = frame_bgr.shape[:2]
        clean_mask = self._prepare_mask(mask, height, width)
        need_dist = outline.enabled and (outline.thickness > 0 or outline.glow_radius > 0)
        dist = (
            self._compute_distance_field(clean_mask, work_scale)
            if need_dist
            else np.zeros((height, width), dtype=np.float32)
        )
        chroma_bgr = hex_to_bgr(chroma.color)

        if self._use_native and _native is not None:
            contiguous_frame = np.ascontiguousarray(frame_bgr, dtype=np.uint8)
            color_rgb = hex_to_rgb(outline.color)
            result = _native.compose_chroma_bgr(
                contiguous_frame,
                clean_mask,
                dist,
                chroma_bgr,
                bool(outline.enabled),
                color_rgb,
                float(outline.thickness),
                float(outline.opacity),
                float(outline.glow_radius),
                float(outline.glow_intensity),
                outline.animation_mode,
                float(outline.animation_speed),
                float(elapsed_s),
            )
            return np.asarray(result, dtype=np.uint8)

        return self._compose_chroma_python(
            frame_bgr,
            clean_mask,
            dist,
            outline,
            chroma_bgr,
            elapsed_s=elapsed_s,
        )

    def _compose_chroma_python(
        self,
        frame_bgr: NDArray[np.uint8],
        clean_mask: NDArray[np.float32],
        dist: NDArray[np.float32],
        outline: OutlineConfig,
        chroma_bgr: tuple[int, int, int],
        *,
        elapsed_s: float,
    ) -> NDArray[np.uint8]:
        height, width = frame_bgr.shape[:2]
        canvas = np.empty((height, width, 3), dtype=np.uint8)
        canvas[:, :] = chroma_bgr

        color_bgr, thickness_scale, opacity_scale, glow_scale = compute_animation_state(
            outline, elapsed_s
        )
        eff_t = float(outline.thickness) * thickness_scale
        eff_o = float(outline.opacity) * opacity_scale
        eff_g = float(outline.glow_radius) * glow_scale
        eff_gi = min(1.0, float(outline.glow_intensity) * glow_scale)

        if outline.enabled and (eff_t > 0.0 or eff_g > 0.0):
            if eff_t > 0.0 and eff_o > 0.0:
                outline_alpha = np.clip(eff_t - dist + 0.5, 0.0, 1.0) * eff_o
            else:
                outline_alpha = np.zeros((height, width), dtype=np.float32)

            if eff_g > 0.0 and eff_gi > 0.0:
                glow_dist = np.maximum(dist - eff_t, 0.0)
                glow_alpha = (np.clip(1.0 - glow_dist / eff_g, 0.0, 1.0) ** 2) * eff_gi
            else:
                glow_alpha = np.zeros((height, width), dtype=np.float32)

            effect_alpha = np.clip(np.maximum(outline_alpha, glow_alpha), 0.0, 1.0)
            effect_alpha[effect_alpha < 0.03] = 0.0

            active = effect_alpha > 0.0
            if np.any(active):
                alpha_vals = effect_alpha[active, np.newaxis]
                bg_vals = np.array(chroma_bgr, dtype=np.float32)
                if color_bgr is not None:
                    effect_colors = np.array(color_bgr, dtype=np.float32)
                else:
                    phase = (elapsed_s * float(outline.animation_speed) * 0.35) % 1.0
                    wave_vals = (self._get_wave_grid(height, width)[active] + phase) % 1.0
                    lut_idx = (wave_vals * 255.0).astype(np.uint8)
                    effect_colors = _RAINBOW_LUT_BGR[lut_idx].astype(np.float32)

                blended = effect_colors * alpha_vals + bg_vals * (1.0 - alpha_vals)
                canvas[active] = np.clip(blended, 0.0, 255.0).astype(np.uint8)

        fg_alpha = clean_mask.copy()
        fg_alpha[fg_alpha < 0.02] = 0.0
        fg_alpha[fg_alpha > 0.98] = 1.0

        fg_active = fg_alpha > 0.0
        if np.any(fg_active):
            fg_blend = fg_alpha[fg_active, np.newaxis]
            fg_pixels = frame_bgr[fg_active].astype(np.float32)
            base_pixels = canvas[fg_active].astype(np.float32)
            composed = fg_pixels * fg_blend + base_pixels * (1.0 - fg_blend)
            canvas[fg_active] = np.clip(composed, 0.0, 255.0).astype(np.uint8)

        return canvas
