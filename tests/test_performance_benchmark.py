"""Benchmark automatizado de rendimiento para la composición Rust RGBA a 720p."""

from __future__ import annotations

import time

import numpy as np

from camara_obs.config.models import OutlineConfig
from camara_obs.vision.compositor import FrameCompositor


def test_rust_compositor_720p_speedup() -> None:
    native = FrameCompositor(use_native=True)
    python = FrameCompositor(use_native=False)
    assert native.backend_name == "rust"

    h, w = 720, 1280
    frame = np.full((h, w, 3), (45, 50, 60), dtype=np.uint8)
    mask = np.zeros((h, w), dtype=np.float32)
    mask[180:700, 420:860] = 1.0
    outline = OutlineConfig(
        enabled=True,
        color="#00FFFF",
        thickness=7,
        glow_radius=12,
        glow_intensity=0.75,
        animation_mode="rainbow_wave",
    )

    # Calentamiento
    native.compose_rgba(frame, mask, outline, elapsed_s=0.1, work_scale=0.5)
    python.compose_rgba(frame, mask, outline, elapsed_s=0.1, work_scale=0.5)

    runs_r = 12
    t0 = time.perf_counter()
    for i in range(runs_r):
        native.compose_rgba(frame, mask, outline, elapsed_s=i * 0.033, work_scale=0.5)
    rust_ms = ((time.perf_counter() - t0) * 1000.0) / runs_r

    runs_p = 3
    t1 = time.perf_counter()
    for i in range(runs_p):
        python.compose_rgba(frame, mask, outline, elapsed_s=i * 0.033, work_scale=0.5)
    python_ms = ((time.perf_counter() - t1) * 1000.0) / runs_p

    speedup = python_ms / rust_ms
    assert speedup >= 5.0, (
        f"Speedup Rust insuficiente: {speedup:.1f}x "
        f"(Rust {rust_ms:.1f} ms vs Py {python_ms:.1f} ms)"
    )
    assert rust_ms < 80.0, f"Composición Rust demasiado lenta a 720p: {rust_ms:.2f} ms"
