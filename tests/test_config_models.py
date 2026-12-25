"""Pruebas unitarias para los modelos de configuración v2."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from camara_obs.config import (
    AppConfig,
    CameraConfig,
    ChromaConfig,
    MaskConfig,
    OutlineConfig,
    Preset,
    hex_to_bgr,
    hex_to_rgb,
    normalize_hex_color,
)


def test_default_values() -> None:
    cfg = AppConfig()
    assert cfg.camera.width == 1280
    assert cfg.camera.height == 720
    assert cfg.camera.fps == 30
    assert cfg.camera.output_mode == "spout_rgba"
    assert cfg.camera.source_mode == "auto_uvc"
    assert cfg.camera.spout_sender_name == "Camara OBS"
    assert cfg.camera.premultiplied_alpha is True
    assert cfg.camera.virtual_cam_backend == "obs"
    assert cfg.mask.keep_largest_only is True
    assert cfg.mask.min_area_ratio == 0.02
    assert cfg.mask.fill_holes is True
    assert cfg.mask.edge_refine is True
    assert cfg.mask.work_scale == 0.5
    assert cfg.chroma.color == "#00FF00"
    assert cfg.outline.enabled is True
    assert cfg.outline.color == "#00FFFF"
    assert cfg.outline.thickness == 6
    assert cfg.outline.glow_radius == 10
    assert cfg.outline.animation_mode == "static"
    assert cfg.outline.animation_speed == 1.0


def test_hex_color_helpers_and_normalization() -> None:
    assert normalize_hex_color("#00ffaa") == "#00FFAA"
    assert hex_to_rgb("#ff8000") == (255, 128, 0)
    assert hex_to_bgr("#ff8000") == (0, 128, 255)

    with pytest.raises(ValidationError):
        ChromaConfig(color="00FF00")
    with pytest.raises(ValidationError):
        OutlineConfig(color="#GGGGGG")


def test_camera_resolution_fps_and_v2_fields_validation() -> None:
    assert CameraConfig(width=640, height=360, fps=15).width == 640
    assert CameraConfig(width=854, height=480, fps=24).height == 480
    cam = CameraConfig(source_mode="canon_edsdk", output_mode="virtual_cam_chroma")
    assert cam.source_mode == "canon_edsdk"
    assert CameraConfig(spout_sender_name="   ").spout_sender_name == "Camara OBS"

    with pytest.raises(ValidationError):
        CameraConfig(width=1920, height=1080)
    with pytest.raises(ValidationError):
        CameraConfig(fps=60)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        CameraConfig(output_mode="ndi")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"threshold": 0.05},
        {"threshold": 0.95},
        {"temporal_smoothing": 0.99},
        {"temporal_smoothing": -0.1},
        {"edge_feather": 20},
        {"min_area_ratio": -0.01},
        {"min_area_ratio": 0.3},
        {"work_scale": 0.25},
    ],
)
def test_mask_out_of_range(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        MaskConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"thickness": -1},
        {"thickness": 31},
        {"opacity": 1.2},
        {"glow_radius": 41},
        {"glow_intensity": -0.1},
        {"animation_mode": "disco"},
        {"animation_speed": 0.0},
        {"animation_speed": 5.5},
    ],
)
def test_outline_out_of_range(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        OutlineConfig(**kwargs)  # type: ignore[arg-type]


def test_preset_name_required() -> None:
    with pytest.raises(ValidationError):
        Preset(name="   ")
    assert Preset(name="  Mi Preset  ").name == "Mi Preset"


def test_roundtrip_serialization() -> None:
    original = AppConfig(
        camera=CameraConfig(
            output_mode="spout_rgba",
            source_mode="canon_edsdk",
            spout_sender_name="Mi Camara",
        ),
        mask=MaskConfig(work_scale=0.75, min_area_ratio=0.04, fill_holes=True),
        outline=OutlineConfig(
            color="#ff00ff",
            animation_mode="rainbow_wave",
            animation_speed=2.5,
        ),
    )
    data = original.model_dump(mode="json")
    restored = AppConfig.model_validate(data)
    assert restored == original
    assert restored.outline.color == "#FF00FF"
