"""Pruebas unitarias para FrameCompositor (Rust + Python fallback, RGBA transparente y Chroma)."""

from __future__ import annotations

import numpy as np

from camara_obs.config.models import ChromaConfig, OutlineConfig
from camara_obs.vision.compositor import FrameCompositor, compute_animation_state


def _synthetic_scene() -> tuple[np.ndarray, np.ndarray]:
    frame = np.full((120, 160, 3), (30, 40, 200), dtype=np.uint8)
    frame[40:80, 60:100] = (180, 150, 120)
    mask = np.zeros((120, 160), dtype=np.float32)
    mask[40:80, 60:100] = 1.0
    return frame, mask


def test_rgba_transparent_background_and_premul_invariant() -> None:
    compositor = FrameCompositor(use_native=True)
    frame, mask = _synthetic_scene()
    outline = OutlineConfig(enabled=True, color="#00FFFF", thickness=6, glow_radius=10)

    out = compositor.compose_rgba(frame, mask, outline, elapsed_s=0.0, premultiplied_alpha=True)
    assert out.shape == (120, 160, 4)
    assert out.dtype == np.uint8
    # Fondo lejano: 100% transparente (alpha == 0)
    assert tuple(int(c) for c in out[5, 5]) == (0, 0, 0, 0)
    # Persona preservada en RGB (BGR (180,150,120) -> RGB (120,150,180))
    assert tuple(int(c) for c in out[60, 80]) == (120, 150, 180, 255)
    # Contorno exterior cian (RGB 0,255,255)
    assert tuple(int(c) for c in out[60, 57]) == (0, 255, 255, 255)
    # Invariante premultiplied alpha: R,G,B <= A
    assert bool(np.all(out[:, :, 0] <= out[:, :, 3]))
    assert bool(np.all(out[:, :, 1] <= out[:, :, 3]))
    assert bool(np.all(out[:, :, 2] <= out[:, :, 3]))


def test_rust_and_python_rgba_parity() -> None:
    native = FrameCompositor(use_native=True)
    python = FrameCompositor(use_native=False)
    frame, mask = _synthetic_scene()
    outline = OutlineConfig(
        enabled=True,
        color="#A855F7",
        thickness=6,
        glow_radius=10,
        animation_mode="rainbow_wave",
        animation_speed=1.3,
    )
    out_r = native.compose_rgba(frame, mask, outline, elapsed_s=0.7, work_scale=1.0)
    out_p = python.compose_rgba(frame, mask, outline, elapsed_s=0.7, work_scale=1.0)
    max_diff = int(np.max(np.abs(out_r.astype(np.int16) - out_p.astype(np.int16))))
    assert max_diff <= 1


def test_chroma_background_exact_and_person_preserved() -> None:
    compositor = FrameCompositor()
    frame, mask = _synthetic_scene()
    outline = OutlineConfig(enabled=True, color="#00FFFF", thickness=6, glow_radius=10)
    chroma = ChromaConfig(color="#00FF00")

    out = compositor.compose(frame, mask, outline, chroma, elapsed_s=0.0)
    assert tuple(int(c) for c in out[5, 5]) == (0, 255, 0)
    assert tuple(int(c) for c in out[60, 80]) == (180, 150, 120)
    assert tuple(int(c) for c in out[60, 57]) == (255, 255, 0)


def test_outline_disabled_leaves_only_cutout_on_chroma() -> None:
    compositor = FrameCompositor()
    frame, mask = _synthetic_scene()
    outline = OutlineConfig(enabled=False, color="#00FFFF", thickness=10, glow_radius=15)
    chroma = ChromaConfig(color="#FF00FF")

    out = compositor.compose(frame, mask, outline, chroma, elapsed_s=0.0)
    assert tuple(int(c) for c in out[60, 58]) == (255, 0, 255)
    assert tuple(int(c) for c in out[60, 80]) == (180, 150, 120)


def test_animation_mode_rainbow_changes_color_over_time() -> None:
    compositor = FrameCompositor()
    frame, mask = _synthetic_scene()
    outline = OutlineConfig(
        enabled=True,
        animation_mode="rainbow",
        animation_speed=1.0,
        thickness=6,
        glow_radius=0,
    )
    out_t0 = compositor.compose_rgba(frame, mask, outline, elapsed_s=0.0)
    out_t1 = compositor.compose_rgba(frame, mask, outline, elapsed_s=1.5)
    assert not np.array_equal(out_t0[60, 57], out_t1[60, 57])


def test_animation_mode_rainbow_wave_has_spatial_gradient() -> None:
    compositor = FrameCompositor()
    frame, mask = _synthetic_scene()
    outline = OutlineConfig(
        enabled=True,
        animation_mode="rainbow_wave",
        animation_speed=1.0,
        thickness=6,
        glow_radius=0,
    )
    out = compositor.compose_rgba(frame, mask, outline, elapsed_s=0.25)
    top_edge = tuple(int(c) for c in out[37, 80, :3])
    bottom_edge = tuple(int(c) for c in out[82, 80, :3])
    assert top_edge != bottom_edge
    assert int(out[2, 2, 3]) == 0


def test_animation_mode_breathing_modulates_scales() -> None:
    outline = OutlineConfig(
        enabled=True,
        color="#A855F7",
        animation_mode="breathing",
        animation_speed=1.0,
    )
    _, t0, o0, g0 = compute_animation_state(outline, 0.5)
    _, t1, o1, g1 = compute_animation_state(outline, 1.5)
    assert t0 > t1
    assert o0 > o1
    assert g0 > g1
