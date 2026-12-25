"""Ventana principal de escritorio PySide6 v2 con vista previa RGBA checkerboard y Spout2."""

from __future__ import annotations

from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from camara_obs.config.models import (
    SUPPORTED_FPS,
    SUPPORTED_RESOLUTIONS,
    AppConfig,
    CameraSourceMode,
    ChromaConfig,
    MaskConfig,
    OutlineConfig,
    OutputMode,
    SupportedFps,
)
from camara_obs.config.store import ConfigStore
from camara_obs.ui.controls_panel import ControlsPanel
from camara_obs.ui.obs_guide_dialog import ObsGuideDialog
from camara_obs.video.canon_service import CanonServiceManager
from camara_obs.video.capture import CameraDiscovery, CameraInfo
from camara_obs.video.obs_plugins import ObsSpoutPluginDetector
from camara_obs.video.pipeline import PipelineState, VideoPipeline
from camara_obs.vision.compositor import FrameCompositor

_DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #0F172A;
    color: #E2E8F0;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QGroupBox {
    border: 1px solid #334155;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
    color: #F1F5F9;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: #38BDF8;
}
QPushButton {
    background-color: #1E293B;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #334155;
    border-color: #475569;
}
QPushButton:pressed {
    background-color: #0F172A;
}
QComboBox {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 10px;
    color: #F1F5F9;
}
QScrollArea {
    border: none;
    background-color: transparent;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #334155;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #38BDF8;
    width: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QSlider::sub-page:horizontal {
    background: #0EA5E9;
    border-radius: 3px;
}
QStatusBar {
    background-color: #0B1120;
    border-top: 1px solid #1E293B;
    color: #94A3B8;
}
"""

_OUTPUT_OPTIONS: tuple[tuple[str, OutputMode], ...] = (
    ("Spout2 Transparente (RGBA)", "spout_rgba"),
    ("Cámara Virtual (Chroma Key)", "virtual_cam_chroma"),
)

_SOURCE_OPTIONS: tuple[tuple[str, CameraSourceMode], ...] = (
    ("Webcam / EOS Utility", "auto_uvc"),
    ("Canon EOS R100 (EDSDK)", "canon_edsdk"),
)


def _composite_rgba_over_checkerboard(
    frame_rgba: NDArray[np.uint8],
    *,
    premultiplied: bool = True,
    tile: int = 16,
) -> NDArray[np.uint8]:
    """Descompone un frame RGBA sobre una cuadrícula oscura para visualizar alfa real."""
    h, w = frame_rgba.shape[:2]
    yy = np.arange(h, dtype=np.int32)[:, np.newaxis] // tile
    xx = np.arange(w, dtype=np.int32)[np.newaxis, :] // tile
    parity = (yy + xx) & 1

    bg = np.empty((h, w, 3), dtype=np.float32)
    bg[parity == 0] = (30.0, 41.0, 59.0)    # #1E293B
    bg[parity == 1] = (51.0, 65.0, 85.0)    # #334155

    alpha = frame_rgba[:, :, 3:4].astype(np.float32) / 255.0
    fg_rgb = frame_rgba[:, :, :3].astype(np.float32)
    composed = (
        fg_rgb + bg * (1.0 - alpha)
        if premultiplied
        else fg_rgb * alpha + bg * (1.0 - alpha)
    )
    return np.ascontiguousarray(np.clip(composed, 0.0, 255.0), dtype=np.uint8)


class PreviewWidget(QLabel):
    """Área de vista previa en vivo manteniendo aspecto (con checkerboard para RGBA)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(480, 270)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(
            "background-color: #020617; border: 1px solid #334155; border-radius: 8px; "
            "color: #94A3B8; font-size: 14px;"
        )
        self._last_pixmap: QPixmap | None = None
        self.show_message("Salida detenida.\nPulsa 'Iniciar Salida' para empezar.")

    def show_message(self, text: str) -> None:
        self._last_pixmap = None
        self.clear()
        self.setText(text)

    def show_frame(self, frame: NDArray[np.uint8], *, premultiplied_alpha: bool = True) -> None:
        if frame.ndim == 3 and frame.shape[2] == 4:
            rgb = _composite_rgba_over_checkerboard(frame, premultiplied=premultiplied_alpha)
        else:
            rgb = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

        height, width, channels = rgb.shape
        bytes_per_line = channels * width
        qimage = QImage(
            rgb.data,
            width,
            height,
            bytes_per_line,
            QImage.Format.Format_RGB888,
        ).copy()
        self._last_pixmap = QPixmap.fromImage(qimage)
        self.setText("")
        self._update_scaled_pixmap()

    def _update_scaled_pixmap(self) -> None:
        if self._last_pixmap is None:
            return
        scaled = self._last_pixmap.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        self.setPixmap(scaled)

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._update_scaled_pixmap()


class MainWindow(QMainWindow):
    """Ventana principal de Camara OBS v2."""

    def __init__(
        self,
        config_store: ConfigStore,
        pipeline: VideoPipeline,
        camera_discovery: CameraDiscovery,
        initial_config: AppConfig | None = None,
        *,
        plugin_detector: ObsSpoutPluginDetector | None = None,
        canon_service_manager: CanonServiceManager | None = None,
        auto_discover_cameras: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Camara OBS v2 — Silueta Transparente Spout2 RGBA + Rust")
        self.resize(1160, 760)
        self.setStyleSheet(_DARK_STYLESHEET)

        self._store = config_store
        self._pipeline = pipeline
        self._discovery = camera_discovery
        self._plugin_detector = (
            plugin_detector if plugin_detector is not None else ObsSpoutPluginDetector()
        )
        self._canon_service_manager = (
            canon_service_manager
            if canon_service_manager is not None
            else CanonServiceManager()
        )
        self._config = (
            initial_config.model_copy(deep=True)
            if initial_config is not None
            else self._store.load()
        )
        self._cameras: list[CameraInfo] = []
        self._last_state: PipelineState = "stopped"
        self._default_backend = FrameCompositor().backend_name

        self._build_ui()
        self._load_config_into_ui()
        self._refresh_plugin_banner()
        self._refresh_edsdk_banner()
        if auto_discover_cameras:
            self.refresh_cameras()
        else:
            self._populate_cameras([])

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(500)
        self._save_timer.timeout.connect(self._flush_save)

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(33)
        self._ui_timer.timeout.connect(self._poll_pipeline)
        self._ui_timer.start()

    @property
    def current_config(self) -> AppConfig:
        return self._config.model_copy(deep=True)

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 8)
        root.setSpacing(10)

        root.addWidget(self._build_top_bar())

        self.spout_banner = QFrame()
        self.spout_banner.setVisible(False)
        self.spout_banner.setStyleSheet(
            "QFrame { background-color: #451A03; border: 1px solid #F59E0B; border-radius: 6px; }"
            "QLabel { border: none; background: transparent; color: #FDE68A; }"
        )
        banner_layout = QHBoxLayout(self.spout_banner)
        banner_layout.setContentsMargins(10, 6, 10, 6)
        self.spout_banner_label = QLabel(
            "obs-spout2-plugin no detectado en OBS Studio. "
            "Instálalo para recibir fondo 100% transparente en OBS."
        )
        self.spout_banner_label.setWordWrap(True)
        self.spout_banner_btn = QPushButton("Instalar / Ver guía Spout2")
        banner_layout.addWidget(self.spout_banner_label, 1)
        banner_layout.addWidget(self.spout_banner_btn)
        root.addWidget(self.spout_banner)

        self.edsdk_banner = QFrame()
        self.edsdk_banner.setVisible(False)
        self.edsdk_banner.setStyleSheet(
            "QFrame { background-color: #451A03; border: 1px solid #F59E0B; border-radius: 6px; }"
            "QLabel { border: none; background: transparent; color: #FDE68A; }"
        )
        edsdk_layout = QHBoxLayout(self.edsdk_banner)
        edsdk_layout.setContentsMargins(10, 6, 10, 6)
        self.edsdk_banner_label = QLabel("")
        self.edsdk_banner_label.setWordWrap(True)
        self.edsdk_recheck_btn = QPushButton("Comprobar")
        self.edsdk_release_btn = QPushButton("Liberar cámara (detener EWCService)")
        edsdk_layout.addWidget(self.edsdk_banner_label, 1)
        edsdk_layout.addWidget(self.edsdk_recheck_btn)
        edsdk_layout.addWidget(self.edsdk_release_btn)
        root.addWidget(self.edsdk_banner)

        self.error_banner = QLabel("")
        self.error_banner.setWordWrap(True)
        self.error_banner.setVisible(False)
        self.error_banner.setStyleSheet(
            "background-color: #450A0A; color: #FECACA; border: 1px solid #DC2626; "
            "border-radius: 6px; padding: 8px 12px;"
        )
        root.addWidget(self.error_banner)

        content = QHBoxLayout()
        content.setSpacing(12)

        left_panel = QVBoxLayout()
        left_panel.setSpacing(8)
        self.preview_widget = PreviewWidget()
        left_panel.addWidget(self.preview_widget, 1)

        options_row = QHBoxLayout()
        self.pause_preview_cb = QCheckBox("Pausar vista previa (ahorro de CPU)")
        self.mirror_cb = QCheckBox("Espejar cámara")
        options_row.addWidget(self.pause_preview_cb)
        options_row.addWidget(self.mirror_cb)
        options_row.addStretch(1)
        left_panel.addLayout(options_row)

        content.addLayout(left_panel, 1)

        self.controls_panel = ControlsPanel()
        content.addWidget(self.controls_panel)
        root.addLayout(content, 1)

        self.setCentralWidget(central)

        status_bar = QStatusBar()
        self.metrics_label = QLabel(
            f"Cap: --.- FPS  |  Salida: --.- FPS  |  Seg: --.- ms  |  "
            f"Comp: --.- ms  |  Motor: {self._default_backend.capitalize()}"
        )
        status_bar.addPermanentWidget(self.metrics_label, 1)
        self.setStatusBar(status_bar)

        self._connect_signals()

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setStyleSheet(
            "QFrame { background-color: #1E293B; border: 1px solid #334155; border-radius: 8px; }"
            "QLabel { border: none; background: transparent; }"
        )
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("Fuente:"))
        self.source_combo = QComboBox()
        for label, mode in _SOURCE_OPTIONS:
            self.source_combo.addItem(label, userData=mode)
        row1.addWidget(self.source_combo)

        row1.addWidget(QLabel("Cámara:"))
        self.camera_combo = QComboBox()
        self.camera_combo.setMinimumWidth(190)
        row1.addWidget(self.camera_combo, 1)

        self.refresh_cameras_btn = QPushButton("Actualizar cámaras")
        row1.addWidget(self.refresh_cameras_btn)

        row1.addWidget(QLabel("Resolución:"))
        self.resolution_combo = QComboBox()
        for width, height in SUPPORTED_RESOLUTIONS:
            self.resolution_combo.addItem(f"{width}x{height}", userData=(width, height))
        row1.addWidget(self.resolution_combo)

        row1.addWidget(QLabel("FPS:"))
        self.fps_combo = QComboBox()
        for fps in SUPPORTED_FPS:
            self.fps_combo.addItem(f"{fps}", userData=fps)
        row1.addWidget(self.fps_combo)
        outer.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        row2.addWidget(QLabel("Salida:"))
        self.output_combo = QComboBox()
        for label, out_mode in _OUTPUT_OPTIONS:
            self.output_combo.addItem(label, userData=out_mode)
        row2.addWidget(self.output_combo)

        self.backend_badge = QLabel(f"Motor: {self._default_backend.capitalize()}")
        self.backend_badge.setStyleSheet(
            "background-color: #0F172A; color: #38BDF8; border: 1px solid #38BDF8; "
            "border-radius: 10px; padding: 3px 10px; font-weight: 600;"
        )
        row2.addWidget(self.backend_badge)
        row2.addStretch(1)

        self.state_badge = QLabel("Detenida")
        self._apply_badge_style("stopped")
        row2.addWidget(self.state_badge)

        self.toggle_btn = QPushButton("Iniciar Salida")
        self._apply_toggle_btn_style(running=False)
        row2.addWidget(self.toggle_btn)

        self.obs_guide_btn = QPushButton("Cómo usar en OBS")
        row2.addWidget(self.obs_guide_btn)
        outer.addLayout(row2)
        return bar

    def _apply_badge_style(self, state: PipelineState) -> None:
        if state == "running":
            text, bg, fg = "Activa", "#064E3B", "#6EE7B7"
        elif state == "starting":
            text, bg, fg = "Iniciando...", "#78350F", "#FDE68A"
        elif state == "error":
            text, bg, fg = "Error", "#7F1D1D", "#FCA5A5"
        else:
            text, bg, fg = "Detenida", "#334155", "#CBD5E1"
        self.state_badge.setText(text)
        self.state_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 10px; "
            "padding: 4px 10px; font-weight: 600;"
        )

    def _apply_toggle_btn_style(self, *, running: bool) -> None:
        if running:
            self.toggle_btn.setText("Detener Salida")
            self.toggle_btn.setStyleSheet(
                "background-color: #DC2626; color: #FFFFFF; border: none; "
                "border-radius: 6px; padding: 7px 14px; font-weight: 600;"
            )
        else:
            self.toggle_btn.setText("Iniciar Salida")
            self.toggle_btn.setStyleSheet(
                "background-color: #0EA5E9; color: #0F172A; border: none; "
                "border-radius: 6px; padding: 7px 14px; font-weight: 700;"
            )

    def _connect_signals(self) -> None:
        self.refresh_cameras_btn.clicked.connect(self.refresh_cameras)
        self.source_combo.currentIndexChanged.connect(self._on_camera_settings_changed)
        self.output_combo.currentIndexChanged.connect(self._on_output_mode_changed)
        self.camera_combo.currentIndexChanged.connect(self._on_camera_settings_changed)
        self.resolution_combo.currentIndexChanged.connect(self._on_camera_settings_changed)
        self.fps_combo.currentIndexChanged.connect(self._on_camera_settings_changed)
        self.toggle_btn.clicked.connect(self.toggle_virtual_camera)
        self.obs_guide_btn.clicked.connect(self.show_obs_guide)
        self.spout_banner_btn.clicked.connect(self.show_obs_guide)
        self.edsdk_recheck_btn.clicked.connect(self._refresh_edsdk_banner)
        self.edsdk_release_btn.clicked.connect(self._on_release_canon_camera)
        self.pause_preview_cb.toggled.connect(self._on_preview_pause_toggled)
        self.mirror_cb.toggled.connect(self._on_mirror_toggled)

        self.controls_panel.config_changed.connect(self._on_visual_config_changed)
        self.controls_panel.preset_selected.connect(self._on_preset_selected)
        self.controls_panel.preset_save_requested.connect(self._on_save_new_preset)
        self.controls_panel.preset_update_requested.connect(self._on_update_preset)
        self.controls_panel.preset_delete_requested.connect(self._on_delete_preset)

    def _load_config_into_ui(self) -> None:
        with QSignalBlocker(self.source_combo):
            src_idx = self.source_combo.findData(self._config.camera.source_mode)
            self.source_combo.setCurrentIndex(max(0, src_idx))
        with QSignalBlocker(self.output_combo):
            out_idx = self.output_combo.findData(self._config.camera.output_mode)
            self.output_combo.setCurrentIndex(max(0, out_idx))
        with QSignalBlocker(self.resolution_combo):
            res_idx = self.resolution_combo.findText(
                f"{self._config.camera.width}x{self._config.camera.height}"
            )
            self.resolution_combo.setCurrentIndex(max(0, res_idx))
        with QSignalBlocker(self.fps_combo):
            fps_idx = self.fps_combo.findData(self._config.camera.fps)
            self.fps_combo.setCurrentIndex(max(0, fps_idx))
        with QSignalBlocker(self.pause_preview_cb):
            self.pause_preview_cb.setChecked(self._config.preview_paused)
        with QSignalBlocker(self.mirror_cb):
            self.mirror_cb.setChecked(self._config.camera.mirror)
        self.controls_panel.load_config(self._config)

    def _refresh_plugin_banner(self) -> None:
        if self._config.camera.output_mode != "spout_rgba":
            self.spout_banner.setVisible(False)
            return
        status = self._plugin_detector.detect()
        self.spout_banner.setVisible(not status.installed)

    def _refresh_edsdk_banner(self) -> None:
        if self._config.camera.source_mode != "canon_edsdk":
            self.edsdk_banner.setVisible(False)
            return
        conflict = self._canon_service_manager.detect()
        if not conflict.has_conflict:
            self.edsdk_banner.setVisible(False)
            return
        self.edsdk_banner_label.setText(
            f"Canon EDSDK bloqueado por procesos en segundo plano ({conflict.summary}). "
            "Detén EWCService.exe y pásalo a inicio Manual para usar la EOS R100 nativamente."
        )
        self.edsdk_banner.setVisible(True)

    def _on_release_canon_camera(self) -> None:
        was_running = self._pipeline.is_running
        if was_running:
            self._pipeline.stop()
        ok, message = self._canon_service_manager.release_camera(set_manual=True)
        self._refresh_edsdk_banner()
        if ok:
            self.error_banner.setVisible(False)
            if was_running:
                self._pipeline.start(self._config)
                self._last_state = "starting"
                self._apply_badge_style("starting")
                self._apply_toggle_btn_style(running=True)
        else:
            self.error_banner.setText(message)
            self.error_banner.setVisible(True)

    def _populate_cameras(self, cameras: list[CameraInfo]) -> None:
        self._cameras = cameras
        with QSignalBlocker(self.camera_combo):
            self.camera_combo.clear()
            if not cameras:
                self.camera_combo.addItem("Sin cámaras detectadas (índice 0)", userData=0)
            else:
                for cam in cameras:
                    self.camera_combo.addItem(f"{cam.name} (#{cam.index})", userData=cam.index)
                idx = self.camera_combo.findData(self._config.camera.device_index)
                if idx >= 0:
                    self.camera_combo.setCurrentIndex(idx)

    def refresh_cameras(self) -> None:
        cameras = self._discovery.list_cameras()
        self._populate_cameras(cameras)

    def _schedule_save(self) -> None:
        self._save_timer.start()

    def _flush_save(self) -> None:
        self._store.save(self._config)

    def _restart_pipeline_if_running(self) -> None:
        if self._pipeline.is_running:
            self.error_banner.setVisible(False)
            self._pipeline.restart(self._config)
            self._last_state = "starting"
            self._apply_badge_style("starting")
            self._apply_toggle_btn_style(running=True)

    def _on_output_mode_changed(self) -> None:
        raw_out = self.output_combo.currentData()
        previous = self._config.camera.output_mode
        if raw_out in ("spout_rgba", "virtual_cam_chroma"):
            self._config.camera.output_mode = cast(OutputMode, raw_out)
        self.controls_panel.set_chroma_section_visible(
            self._config.camera.output_mode == "virtual_cam_chroma"
        )
        self._refresh_plugin_banner()
        if self._config.camera.output_mode != previous:
            self._restart_pipeline_if_running()
        else:
            self._pipeline.update_config(self._config)
        self._schedule_save()

    def _on_camera_settings_changed(self) -> None:
        prev = (
            self._config.camera.source_mode,
            self._config.camera.device_index,
            self._config.camera.width,
            self._config.camera.height,
            self._config.camera.fps,
        )
        raw_src = self.source_combo.currentData()
        if raw_src in ("auto_uvc", "canon_edsdk"):
            self._config.camera.source_mode = cast(CameraSourceMode, raw_src)
        cam_idx = self.camera_combo.currentData()
        res = self.resolution_combo.currentData()
        fps = self.fps_combo.currentData()
        if isinstance(cam_idx, int):
            self._config.camera.device_index = cam_idx
            self._config.camera.device_name = self.camera_combo.currentText()
        if isinstance(res, (tuple, list)) and len(res) == 2:
            self._config.camera.width = int(res[0])
            self._config.camera.height = int(res[1])
        if isinstance(fps, int) and fps in SUPPORTED_FPS:
            self._config.camera.fps = cast(SupportedFps, fps)
        curr = (
            self._config.camera.source_mode,
            self._config.camera.device_index,
            self._config.camera.width,
            self._config.camera.height,
            self._config.camera.fps,
        )
        if curr != prev:
            self._refresh_edsdk_banner()
            self._restart_pipeline_if_running()
        else:
            self._pipeline.update_config(self._config)
        self._schedule_save()

    def _on_preview_pause_toggled(self, paused: bool) -> None:
        self._config.preview_paused = paused
        self._pipeline.update_config(self._config)
        if paused:
            self.preview_widget.show_message(
                "Vista previa en pausa para ahorrar CPU.\n"
                "La salida hacia OBS sigue activa."
            )
        elif not self._pipeline.is_running:
            self.preview_widget.show_message(
                "Salida detenida.\nPulsa 'Iniciar Salida' para empezar."
            )
        self._schedule_save()

    def _on_mirror_toggled(self, mirror: bool) -> None:
        self._config.camera.mirror = mirror
        self._pipeline.update_config(self._config)
        self._schedule_save()

    def _on_visual_config_changed(
        self,
        mask: MaskConfig,
        outline: OutlineConfig,
        chroma: ChromaConfig,
    ) -> None:
        self._config.mask = mask
        self._config.outline = outline
        self._config.chroma = chroma
        self._pipeline.update_config(self._config)
        self._schedule_save()

    def _on_preset_selected(self, preset_name: str) -> None:
        try:
            self._config = self._store.apply_preset(self._config, preset_name)
        except KeyError:
            return
        self.controls_panel.load_config(self._config)
        self._pipeline.update_config(self._config)
        self._schedule_save()

    def _on_save_new_preset(self) -> None:
        name, ok = QInputDialog.getText(self, "Guardar preset nuevo", "Nombre del preset:")
        if not ok or not name.strip():
            return
        try:
            self._config = self._store.save_preset(self._config, name, overwrite=False)
        except ValueError as exc:
            QMessageBox.warning(self, "No se pudo guardar", str(exc))
            return
        self.controls_panel.load_config(self._config)
        self._schedule_save()

    def _on_update_preset(self) -> None:
        active = self._config.active_preset
        self._config = self._store.save_preset(self._config, active, overwrite=True)
        self.controls_panel.load_config(self._config)
        self._schedule_save()

    def _on_delete_preset(self) -> None:
        active = self._config.active_preset
        if len(self._config.presets) <= 1:
            QMessageBox.warning(
                self,
                "No se puede eliminar",
                "No se puede eliminar el último preset disponible.",
            )
            return
        confirm = QMessageBox.question(
            self,
            "Eliminar preset",
            f"¿Eliminar el preset '{active}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self._config = self._store.delete_preset(self._config, active)
        self.controls_panel.load_config(self._config)
        self._pipeline.update_config(self._config)
        self._schedule_save()

    def toggle_virtual_camera(self) -> None:
        if self._pipeline.is_running:
            self._pipeline.stop()
            self._apply_badge_style("stopped")
            self._apply_toggle_btn_style(running=False)
            if not self._config.preview_paused:
                self.preview_widget.show_message(
                    "Salida detenida.\nPulsa 'Iniciar Salida' para empezar."
                )
        else:
            self.error_banner.setVisible(False)
            self._pipeline.start(self._config)
            self._apply_badge_style("starting")
            self._apply_toggle_btn_style(running=True)

    def show_obs_guide(self) -> None:
        dialog = ObsGuideDialog(
            self._config.chroma.color,
            output_mode=self._config.camera.output_mode,
            spout_sender_name=self._config.camera.spout_sender_name,
            plugin_detector=self._plugin_detector,
            canon_service_manager=self._canon_service_manager,
            parent=self,
        )
        dialog.exec()
        self._refresh_plugin_banner()
        self._refresh_edsdk_banner()

    def _poll_pipeline(self) -> None:
        metrics = self._pipeline.get_metrics()
        if metrics.state != self._last_state:
            self._last_state = metrics.state
            self._apply_badge_style(metrics.state)
            running_or_starting = metrics.state in ("running", "starting")
            self._apply_toggle_btn_style(running=running_or_starting)
            if metrics.state == "error":
                self.error_banner.setText(metrics.error_message)
                self.error_banner.setVisible(True)
            elif metrics.state == "running":
                if metrics.warning_message:
                    self.error_banner.setText(metrics.warning_message)
                    self.error_banner.setVisible(True)
                    if "edsdk" in metrics.warning_message.lower():
                        self._refresh_edsdk_banner()
                else:
                    self.error_banner.setVisible(False)

        backend_label = metrics.compositor_backend.capitalize()
        self.backend_badge.setText(f"Motor: {backend_label}")

        if metrics.state == "running":
            src_part = f" | {metrics.source_label}" if metrics.source_label else ""
            self.metrics_label.setText(
                f"Cap: {metrics.capture_fps:4.1f} FPS | Salida: {metrics.output_fps:4.1f} FPS | "
                f"Seg: {metrics.segment_ms:4.1f} ms | Comp: {metrics.compose_ms:4.1f} ms | "
                f"Motor: {backend_label}{src_part} | {metrics.virtual_cam_device}"
            )
            if not self._config.preview_paused:
                frame = self._pipeline.get_latest_preview_frame()
                if frame is not None:
                    self.preview_widget.show_frame(
                        frame,
                        premultiplied_alpha=self._config.camera.premultiplied_alpha,
                    )
        elif metrics.state == "starting":
            self.metrics_label.setText(
                f"Cap: --.- FPS  |  Salida: Iniciando...  |  Motor: {backend_label}"
            )
        elif metrics.state == "error":
            self.metrics_label.setText(
                f"Cap:  0.0 FPS  |  Salida: Error  |  Motor: {backend_label}"
            )
        else:
            self.metrics_label.setText(
                f"Cap: --.- FPS  |  Salida: --.- FPS  |  Seg: --.- ms  |  "
                f"Comp: --.- ms  |  Motor: {backend_label}"
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        self._ui_timer.stop()
        if self._save_timer.isActive():
            self._save_timer.stop()
        self._flush_save()
        self._pipeline.stop()
        super().closeEvent(event)
