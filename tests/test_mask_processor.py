"""Pruebas unitarias para MaskProcessor v2 (anti-ruido, huecos y escala interna)."""

from __future__ import annotations

import numpy as np

from camara_obs.config.models import MaskConfig
from camara_obs.vision.mask_processor import MaskProcessor


def test_output_shape_dtype_and_range() -> None:
    processor = MaskProcessor()
    raw = np.zeros((120, 160), dtype=np.float32)
    raw[30:90, 50:110] = 0.95
    out = processor.process(raw, MaskConfig(edge_feather=3, morph_cleanup=3, work_scale=0.5))

    assert out.shape == (120, 160)
    assert out.dtype == np.float32
    assert float(out.min()) >= 0.0
    assert float(out.max()) <= 1.0
    assert float(out[60, 80]) > 0.95
    assert float(out[5, 5]) == 0.0


def test_connected_components_removes_dots_and_small_objects() -> None:
    processor = MaskProcessor()
    raw = np.zeros((160, 160), dtype=np.float32)
    # Silueta principal grande
    raw[40:120, 50:110] = 1.0
    # Objeto falso pequeño (8x8 = 64 px << 2% de 25600)
    raw[10:18, 10:18] = 1.0
    # Puntos aislados
    raw[5, 140] = 1.0
    raw[145, 20] = 1.0

    cfg = MaskConfig(
        morph_cleanup=0,
        edge_feather=0,
        edge_refine=False,
        temporal_smoothing=0.0,
        keep_largest_only=True,
        min_area_ratio=0.02,
        work_scale=1.0,
    )
    out = processor.process(raw, cfg)
    assert float(out[14, 14]) == 0.0
    assert float(out[5, 140]) == 0.0
    assert float(out[145, 20]) == 0.0
    assert float(out[80, 80]) == 1.0


def test_fill_internal_holes() -> None:
    processor = MaskProcessor()
    raw = np.zeros((100, 100), dtype=np.float32)
    raw[20:80, 20:80] = 1.0
    # Hueco interno en el centro
    raw[45:55, 45:55] = 0.0

    cfg = MaskConfig(
        morph_cleanup=0,
        edge_feather=0,
        edge_refine=False,
        temporal_smoothing=0.0,
        fill_holes=True,
        work_scale=1.0,
    )
    out = processor.process(raw, cfg)
    assert float(out[50, 50]) == 1.0
    assert float(out[5, 5]) == 0.0


def test_temporal_smoothing_stabilizes_flicker() -> None:
    processor = MaskProcessor()
    cfg = MaskConfig(
        temporal_smoothing=0.8,
        morph_cleanup=0,
        edge_feather=0,
        edge_refine=False,
        threshold=0.5,
        work_scale=1.0,
    )

    frame1 = np.full((32, 32), 1.0, dtype=np.float32)
    frame2 = np.full((32, 32), 0.0, dtype=np.float32)

    out1 = processor.process(frame1, cfg)
    out2 = processor.process(frame2, cfg)

    assert float(out1[16, 16]) == 1.0
    assert float(out2[16, 16]) == 1.0

    processor.reset()
    out_after_reset = processor.process(frame2, cfg)
    assert float(out_after_reset[16, 16]) == 0.0


def test_target_size_scaling_with_work_scale() -> None:
    processor = MaskProcessor()
    raw = np.zeros((144, 256), dtype=np.float32)
    raw[30:130, 80:180] = 1.0
    out = processor.process(
        raw,
        MaskConfig(work_scale=0.5, edge_feather=2),
        target_size=(1280, 720),
    )
    assert out.shape == (720, 1280)
    assert float(out[400, 640]) > 0.9
    assert float(out[10, 10]) == 0.0
