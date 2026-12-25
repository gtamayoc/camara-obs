"""Pruebas headless de la interfaz PySide6 v2 (checkerboard RGBA, anti-ruido y Spout2)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from PySide6.QtWidgets import QInputDialog, QMessageBox
from pytestqt.qtbot import QtBot

from camara_obs.config import ConfigStore, default_app_config
from camara_obs.ui.main_window import MainWindow
from camara_obs.ui.obs_guide_dialog import ObsGuideDialog
from camara_obs.video.capture import CameraInfo
from camara_obs.video.obs_plugins import ObsSpoutPluginDetector
from camara_obs.video.pipeline import PipelineMetrics, VideoPipeline


class StubDiscovery:
    def list_cameras(self) -> list[CameraInfo]:
        return [
            CameraInfo(index=0, name="EOS Webcam Utility"),
            CameraInfo(index=1, name="USB2.0 VGA UVC WebCam"),
        ]


class StubPipeline(VideoPipeline):
    def __init__(self) -> None:
        super().__init__(default_app_config())
        self.started = False
        self.updated_configs = 0
        self.stub_metrics = PipelineMetrics(state="stopped", compositor_backend="rust")
        self.stub_frame: NDArray[np.uint8] | None = None

    @property
    def is_running(self) -> bool:
        return self.started

    def start(self, config: object = None) -> None:
        self.started = True
        self.stub_metrics = PipelineMetrics(
            state="running",
            capture_fps=30.0,
            output_fps=29.8,
            fps=29.8,
            segment_ms=11.4,
            compose_ms=2.8,
            frame_time_ms=14.2,
            compositor_backend="rust",
            output_mode="spout_rgba",
            virtual_cam_device="Spout2: Camara OBS",
        )

    def stop(self, timeout: float = 3.0) -> None:
        self.started = False
        self.stub_metrics = PipelineMetrics(state="stopped", compositor_backend="rust")

    def restart(self, config: object = None) -> None:
        self.stop()
        self.start(config)

    def update_config(self, config: object) -> None:
        self.updated_configs += 1

    def get_metrics(self) -> PipelineMetrics:
        return self.stub_metrics

    def get_latest_preview_frame(self) -> NDArray[np.uint8] | None:
        return self.stub_frame


def test_main_window_v2_spout_banner_metrics_and_anti_noise(
    qtbot: QtBot,
    tmp_path: Path,
) -> None:
    store = ConfigStore(tmp_path / "config.json")
    pipeline = StubPipeline()
    missing_detector = ObsSpoutPluginDetector(
        plugin_dirs=(tmp_path / "empty-plugins",),
        local_installer_path=tmp_path / "OBS_Spout2_Plugin_Install_v1.15.0.exe",
    )
    window = MainWindow(
        config_store=store,
        pipeline=pipeline,
        camera_discovery=StubDiscovery(),  # type: ignore[arg-type]
        initial_config=default_app_config(),
        plugin_detector=missing_detector,
    )
    qtbot.addWidget(window)

    assert window.camera_combo.count() == 2
    assert window.state_badge.text() == "Detenida"
    # Banner visible cuando falta obs-spout2-plugin en modo spout_rgba
    assert not window.spout_banner.isHidden()
    assert window.controls_panel.chroma_group.isHidden()

    # Renderizado RGBA en checkerboard
    rgba = np.zeros((60, 80, 4), dtype=np.uint8)
    rgba[15:45, 25:55] = (120, 180, 220, 255)
    window.preview_widget.show_frame(rgba, premultiplied_alpha=True)
    assert window.preview_widget.pixmap() is not None

    # Iniciar salida
    window.toggle_virtual_camera()
    assert pipeline.started
    window._poll_pipeline()
    assert window.state_badge.text() == "Activa"
    assert "29.8" in window.metrics_label.text()
    assert "Rust" in window.metrics_label.text()

    # Cambiar a Cámara Virtual muestra el grupo Chroma y oculta banner Spout2
    window.output_combo.setCurrentIndex(1)
    assert window.current_config.camera.output_mode == "virtual_cam_chroma"
    assert not window.controls_panel.chroma_group.isHidden()
    assert window.spout_banner.isHidden()

    # Cambiar fuente a Canon EOS R100 EDSDK y controles anti-ruido
    window.source_combo.setCurrentIndex(1)
    assert window.current_config.camera.source_mode == "canon_edsdk"
    window.controls_panel.min_area_slider.setValue(5)
    window.controls_panel.work_scale_combo.setCurrentIndex(1)
    assert window.current_config.mask.min_area_ratio == 0.05
    assert window.current_config.mask.work_scale == 0.75

    # Pausar vista previa sin detener pipeline
    window.pause_preview_cb.setChecked(True)
    assert pipeline.started
    assert "pausa" in window.preview_widget.text().lower()

    window.toggle_virtual_camera()
    assert not pipeline.started
    assert window.state_badge.text() == "Detenida"


def test_presets_crud_in_ui(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = ConfigStore(tmp_path / "config.json")
    pipeline = StubPipeline()
    window = MainWindow(
        config_store=store,
        pipeline=pipeline,
        camera_discovery=StubDiscovery(),  # type: ignore[arg-type]
        initial_config=default_app_config(),
    )
    qtbot.addWidget(window)

    idx = window.controls_panel.preset_combo.findText("Arcoíris Vivo")
    assert idx >= 0
    window.controls_panel.preset_combo.setCurrentIndex(idx)
    assert window.current_config.outline.animation_mode == "rainbow_wave"

    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Mi Preset Vivo", True))
    window.controls_panel.thickness_slider.setValue(11)
    window._on_save_new_preset()
    assert window.current_config.active_preset == "Mi Preset Vivo"

    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *a, **kw: QMessageBox.StandardButton.Yes,
    )
    window._on_delete_preset()
    assert window.current_config.active_preset != "Mi Preset Vivo"


def test_obs_guide_dialog_detects_missing_and_installed(qtbot: QtBot, tmp_path: Path) -> None:
    obs_dir = tmp_path / "obs-plugins"
    obs_dir.mkdir()
    detector = ObsSpoutPluginDetector(
        plugin_dirs=(obs_dir,),
        local_installer_path=tmp_path / "missing.exe",
    )
    dialog = ObsGuideDialog("#00FF00", plugin_detector=detector)
    qtbot.addWidget(dialog)
    assert "NO DETECTADO" in dialog.status_label.text()

    (obs_dir / "win-spout.dll").write_bytes(b"MZ")
    dialog.refresh_plugin_status()
    assert "INSTALADO" in dialog.status_label.text()


def test_switching_output_mode_while_running_restarts_pipeline(
    qtbot: QtBot,
    tmp_path: Path,
) -> None:
    import time

    opened_sinks: list[str] = []
    opened_sizes: list[tuple[int, int]] = []

    class FakeSrc:
        actual_size = (160, 120)

        def open(self) -> None:
            pass

        def read(self) -> NDArray[np.uint8]:
            return np.zeros((120, 160, 3), dtype=np.uint8)

        def close(self) -> None:
            pass

    class FakeSeg:
        def segment(self, frame_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
            return np.ones((120, 160), dtype=np.float32)

        def close(self) -> None:
            pass

    class FakeSink:
        def __init__(self, mode: str) -> None:
            self.mode = mode
            self.expects_rgba = mode == "spout_rgba"
            self.device_name = "Spout2: Camara OBS" if self.expects_rgba else "OBS Virtual Camera"

        def open(self, width: int, height: int, fps: int) -> None:
            opened_sinks.append(self.mode)
            opened_sizes.append((width, height))

        def send(self, frame: NDArray[np.uint8]) -> None:
            pass

        def close(self) -> None:
            pass

    cfg = default_app_config()
    cfg.camera.output_mode = "spout_rgba"
    pipeline = VideoPipeline(
        cfg,
        source_factory=lambda _c: FakeSrc(),
        segmenter_factory=lambda: FakeSeg(),
        sink_factory=lambda c: FakeSink(c.output_mode),
    )
    store = ConfigStore(tmp_path / "config.json")
    window = MainWindow(
        config_store=store,
        pipeline=pipeline,
        camera_discovery=StubDiscovery(),  # type: ignore[arg-type]
        initial_config=cfg,
    )
    qtbot.addWidget(window)

    def _wait_for(pred: object, timeout: float = 2.5) -> bool:
        assert callable(pred)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if pred():
                return True
            time.sleep(0.01)
        return False

    window.toggle_virtual_camera()
    assert _wait_for(lambda: pipeline.get_metrics().virtual_cam_device == "Spout2: Camara OBS")

    # Cambiar salida en vivo debe cerrar Spout2 y abrir OBS Virtual Camera sin pulsar Detener.
    window.output_combo.setCurrentIndex(1)
    assert _wait_for(lambda: pipeline.get_metrics().virtual_cam_device == "OBS Virtual Camera")
    assert opened_sinks == ["spout_rgba", "virtual_cam_chroma"]

    # Cambiar resolución en vivo también debe reiniciar el pipeline con el nuevo tamaño.
    res_idx = window.resolution_combo.findText("640x360")
    assert res_idx >= 0
    window.resolution_combo.setCurrentIndex(res_idx)
    assert _wait_for(lambda: len(opened_sizes) >= 3 and opened_sizes[-1] == (640, 360))

    window.toggle_virtual_camera()


def test_edsdk_conflict_banner_and_release_button(qtbot: QtBot, tmp_path: Path) -> None:
    from camara_obs.video.canon_service import CanonServiceManager

    state = {"blocked": True, "release_calls": 0}

    def fake_query(name: str) -> tuple[bool, bool]:
        if name == "EWCService.exe" and state["blocked"]:
            return (True, True)
        return (False, False)

    def fake_procs() -> set[str]:
        return {"EWCService.exe", "EWCProxy.exe"} if state["blocked"] else set()

    def fake_elevated(_script: str) -> tuple[bool, str]:
        state["release_calls"] = int(state["release_calls"]) + 1
        state["blocked"] = False
        return (True, "")

    cfg = default_app_config()
    cfg.camera.source_mode = "canon_edsdk"
    pipeline = StubPipeline()
    manager = CanonServiceManager(
        query_service_fn=fake_query,
        list_processes_fn=fake_procs,
        run_elevated_fn=fake_elevated,
    )
    store = ConfigStore(tmp_path / "config.json")
    window = MainWindow(
        config_store=store,
        pipeline=pipeline,
        camera_discovery=StubDiscovery(),  # type: ignore[arg-type]
        initial_config=cfg,
        canon_service_manager=manager,
    )
    qtbot.addWidget(window)

    assert not window.edsdk_banner.isHidden()
    assert "EWCService.exe" in window.edsdk_banner_label.text()

    window.toggle_virtual_camera()
    assert pipeline.started

    window.edsdk_release_btn.click()
    assert state["release_calls"] == 1
    assert window.edsdk_banner.isHidden()
    assert pipeline.started

    dialog = ObsGuideDialog("#00FF00", canon_service_manager=manager)
    qtbot.addWidget(dialog)
    assert "LIBRE" in dialog.edsdk_status_label.text()
