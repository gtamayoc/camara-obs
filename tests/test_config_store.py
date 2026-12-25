"""Pruebas unitarias para ConfigStore, CRUD de presets y migración v1 -> v2."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from camara_obs.config import ConfigStore, default_app_config


def test_load_missing_file_returns_defaults(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "missing.json")
    cfg = store.load()
    names = [p.name for p in cfg.presets]
    assert "Neón Cian" in names
    assert "Arcoíris Vivo" in names
    assert "Respiración Violeta" in names
    assert "Borde Blanco Limpio" in names
    assert "Solo Recorte (Sin Borde)" in names
    assert cfg.active_preset == "Neón Cian"
    assert cfg.camera.output_mode == "spout_rgba"


def test_load_v1_config_migrates_with_v2_defaults(tmp_path: Path) -> None:
    config_path = tmp_path / "config_v1.json"
    v1_payload = {
        "camera": {
            "device_index": 1,
            "device_name": "EOS Webcam Utility",
            "width": 1280,
            "height": 720,
            "fps": 30,
            "virtual_cam_backend": "obs",
            "mirror": True,
        },
        "mask": {
            "threshold": 0.55,
            "edge_feather": 2,
            "temporal_smoothing": 0.4,
            "morph_cleanup": 3,
        },
        "outline": {
            "enabled": True,
            "color": "#00FFFF",
            "thickness": 7,
            "opacity": 1.0,
            "glow_radius": 10,
            "glow_intensity": 0.6,
            "animation_mode": "rainbow_wave",
            "animation_speed": 1.2,
        },
        "chroma": {"color": "#00FF00"},
        "active_preset": "Neón Cian",
        "preview_paused": False,
        "presets": [],
    }
    config_path.write_text(json.dumps(v1_payload), encoding="utf-8")

    loaded = ConfigStore(config_path).load()
    assert loaded.camera.device_index == 1
    assert loaded.camera.mirror is True
    assert loaded.camera.output_mode == "spout_rgba"
    assert loaded.camera.source_mode == "auto_uvc"
    assert loaded.mask.threshold == 0.55
    assert loaded.mask.keep_largest_only is True
    assert loaded.mask.min_area_ratio == 0.02
    assert loaded.mask.fill_holes is True
    assert loaded.mask.work_scale == 0.5
    assert loaded.outline.animation_mode == "rainbow_wave"
    assert len(loaded.presets) >= 5


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    cfg = default_app_config()
    cfg.outline.color = "#FF3366"
    cfg.outline.animation_mode = "breathing"
    cfg.chroma.color = "#FF00FF"
    cfg.camera.source_mode = "canon_edsdk"
    cfg.mask.work_scale = 0.75
    store.save(cfg)

    assert store.path.exists()
    assert not store.path.with_suffix(".json.tmp").exists()

    loaded = store.load()
    assert loaded.outline.color == "#FF3366"
    assert loaded.outline.animation_mode == "breathing"
    assert loaded.chroma.color == "#FF00FF"
    assert loaded.camera.source_mode == "canon_edsdk"
    assert loaded.mask.work_scale == 0.75


def test_corrupt_json_falls_back_to_defaults(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text("{corrupt json", encoding="utf-8")
    store = ConfigStore(config_path)

    with caplog.at_level("WARNING"):
        cfg = store.load()

    assert cfg.active_preset == "Neón Cian"
    assert len(cfg.presets) >= 5
    assert "No se pudo cargar" in caplog.text


def test_preset_crud(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    cfg = default_app_config()

    cfg.outline.color = "#123456"
    cfg.outline.thickness = 12
    cfg = store.save_preset(cfg, "Stream Nocturno")
    assert cfg.active_preset == "Stream Nocturno"

    with pytest.raises(ValueError, match="Ya existe"):
        store.save_preset(cfg, "Stream Nocturno", overwrite=False)

    cfg.outline.thickness = 18
    cfg = store.save_preset(cfg, "Stream Nocturno", overwrite=True)

    cfg = store.apply_preset(cfg, "Arcoíris Vivo")
    assert cfg.outline.animation_mode == "rainbow_wave"
    cfg = store.apply_preset(cfg, "Stream Nocturno")
    assert cfg.outline.color == "#123456"
    assert cfg.outline.thickness == 18

    cfg = store.delete_preset(cfg, "Stream Nocturno")
    assert all(p.name != "Stream Nocturno" for p in cfg.presets)
    assert cfg.active_preset == cfg.presets[0].name


def test_cannot_delete_last_preset(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    cfg = default_app_config()
    cfg.presets = [cfg.presets[0]]
    cfg.active_preset = cfg.presets[0].name

    with pytest.raises(ValueError, match="último preset"):
        store.delete_preset(cfg, cfg.presets[0].name)
