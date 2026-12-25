"""Panel lateral de controles en tiempo real para presets, contorno, máscara anti-ruido y Chroma."""

from __future__ import annotations

from typing import cast

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from camara_obs.config.models import (
    AnimationMode,
    AppConfig,
    ChromaConfig,
    MaskConfig,
    OutlineConfig,
    WorkScale,
)

_ANIMATION_OPTIONS: tuple[tuple[str, AnimationMode], ...] = (
    ("Estático", "static"),
    ("Arcoíris", "rainbow"),
    ("Onda Arcoíris", "rainbow_wave"),
    ("Respiración", "breathing"),
)

_WORK_SCALE_OPTIONS: tuple[tuple[str, WorkScale], ...] = (
    ("50% Rápido", 0.5),
    ("75% Equilibrado", 0.75),
    ("100% Máxima", 1.0),
)


def _make_slider(minimum: int, maximum: int, value: int) -> QSlider:
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(minimum, maximum)
    slider.setValue(value)
    return slider


def _make_color_button(hex_color: str) -> QPushButton:
    btn = QPushButton(hex_color.upper())
    _style_color_button(btn, hex_color)
    return btn


def _style_color_button(btn: QPushButton, hex_color: str) -> None:
    color = QColor(hex_color)
    luminance = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    fg = "#0F172A" if luminance > 140 else "#F8FAFC"
    btn.setText(hex_color.upper())
    btn.setStyleSheet(
        f"background-color: {hex_color.upper()}; color: {fg}; "
        "font-weight: 600; border: 1px solid #475569; border-radius: 5px; padding: 4px 10px;"
    )


class ControlsPanel(QScrollArea):
    """Panel lateral scrollable con todos los ajustes visuales en vivo."""

    config_changed = Signal(object, object, object)
    preset_selected = Signal(str)
    preset_save_requested = Signal()
    preset_update_requested = Signal()
    preset_delete_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(340)
        self.setMaximumWidth(400)

        self._outline_color = "#00FFFF"
        self._chroma_color = "#00FF00"

        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(12)

        root.addWidget(self._build_presets_group())
        root.addWidget(self._build_outline_group())
        root.addWidget(self._build_mask_group())
        self.chroma_group = self._build_chroma_group()
        root.addWidget(self.chroma_group)
        root.addStretch(1)

        self.setWidget(container)
        self._connect_signals()

    def set_chroma_section_visible(self, visible: bool) -> None:
        """Muestra u oculta el grupo Fondo Chroma Key según el modo de salida."""
        self.chroma_group.setVisible(visible)

    def _build_presets_group(self) -> QGroupBox:
        group = QGroupBox("Presets")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        self.preset_combo = QComboBox()
        layout.addWidget(self.preset_combo)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.save_preset_btn = QPushButton("Guardar nuevo")
        self.update_preset_btn = QPushButton("Actualizar")
        self.delete_preset_btn = QPushButton("Eliminar")
        btn_row.addWidget(self.save_preset_btn)
        btn_row.addWidget(self.update_preset_btn)
        btn_row.addWidget(self.delete_preset_btn)
        layout.addLayout(btn_row)
        return group

    def _build_outline_group(self) -> QGroupBox:
        group = QGroupBox("Contorno y Brillo")
        form = QFormLayout(group)
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.outline_enabled_cb = QCheckBox("Activar contorno de silueta")
        form.addRow(self.outline_enabled_cb)

        self.outline_color_btn = _make_color_button(self._outline_color)
        form.addRow("Color:", self.outline_color_btn)

        self.animation_combo = QComboBox()
        for label, mode in _ANIMATION_OPTIONS:
            self.animation_combo.addItem(label, userData=mode)
        form.addRow("Animación:", self.animation_combo)

        self.speed_slider = _make_slider(1, 50, 10)
        self.speed_label = QLabel("1.0x")
        form.addRow("Velocidad:", self._row_with_value(self.speed_slider, self.speed_label))

        self.thickness_slider = _make_slider(0, 30, 6)
        self.thickness_label = QLabel("6 px")
        form.addRow("Grosor:", self._row_with_value(self.thickness_slider, self.thickness_label))

        self.opacity_slider = _make_slider(0, 100, 100)
        self.opacity_label = QLabel("100%")
        form.addRow("Opacidad:", self._row_with_value(self.opacity_slider, self.opacity_label))

        self.glow_radius_slider = _make_slider(0, 40, 10)
        self.glow_radius_label = QLabel("10 px")
        form.addRow(
            "Radio brillo:",
            self._row_with_value(self.glow_radius_slider, self.glow_radius_label),
        )

        self.glow_intensity_slider = _make_slider(0, 100, 60)
        self.glow_intensity_label = QLabel("60%")
        form.addRow(
            "Intensidad:",
            self._row_with_value(self.glow_intensity_slider, self.glow_intensity_label),
        )
        return group

    def _build_mask_group(self) -> QGroupBox:
        group = QGroupBox("Recorte de Silueta y Anti-Ruido")
        form = QFormLayout(group)
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.keep_largest_cb = QCheckBox("Solo silueta principal (elimina puntos)")
        form.addRow(self.keep_largest_cb)

        self.min_area_slider = _make_slider(0, 25, 2)
        self.min_area_label = QLabel("2%")
        form.addRow("Área mínima:", self._row_with_value(self.min_area_slider, self.min_area_label))

        self.fill_holes_cb = QCheckBox("Rellenar huecos internos")
        form.addRow(self.fill_holes_cb)

        self.edge_refine_cb = QCheckBox("Refinar bordes")
        form.addRow(self.edge_refine_cb)

        self.work_scale_combo = QComboBox()
        for label, scale in _WORK_SCALE_OPTIONS:
            self.work_scale_combo.addItem(label, userData=scale)
        form.addRow("Escala interna:", self.work_scale_combo)

        self.threshold_slider = _make_slider(10, 90, 50)
        self.threshold_label = QLabel("50%")
        form.addRow("Umbral:", self._row_with_value(self.threshold_slider, self.threshold_label))

        self.feather_slider = _make_slider(0, 15, 3)
        self.feather_label = QLabel("3 px")
        form.addRow("Suavizado:", self._row_with_value(self.feather_slider, self.feather_label))

        self.temporal_slider = _make_slider(0, 95, 35)
        self.temporal_label = QLabel("35%")
        form.addRow("Estabilidad:", self._row_with_value(self.temporal_slider, self.temporal_label))
        return group

    def _build_chroma_group(self) -> QGroupBox:
        group = QGroupBox("Fondo Chroma Key (solo Cámara Virtual)")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        self.chroma_green_btn = QPushButton("Verde (#00FF00)")
        self.chroma_magenta_btn = QPushButton("Magenta (#FF00FF)")
        quick_row.addWidget(self.chroma_green_btn)
        quick_row.addWidget(self.chroma_magenta_btn)
        layout.addLayout(quick_row)

        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("Color activo:"))
        self.chroma_custom_btn = _make_color_button(self._chroma_color)
        custom_row.addWidget(self.chroma_custom_btn, 1)
        layout.addLayout(custom_row)
        return group

    def _row_with_value(self, slider: QSlider, value_label: QLabel) -> QWidget:
        wrapper = QWidget()
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        value_label.setMinimumWidth(46)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        return wrapper

    def _connect_signals(self) -> None:
        self.preset_combo.currentTextChanged.connect(self._on_preset_changed)
        self.save_preset_btn.clicked.connect(self.preset_save_requested.emit)
        self.update_preset_btn.clicked.connect(self.preset_update_requested.emit)
        self.delete_preset_btn.clicked.connect(self.preset_delete_requested.emit)

        self.outline_enabled_cb.toggled.connect(self._emit_visual_config)
        self.outline_color_btn.clicked.connect(self._pick_outline_color)
        self.animation_combo.currentIndexChanged.connect(self._emit_visual_config)
        self.speed_slider.valueChanged.connect(self._emit_visual_config)
        self.thickness_slider.valueChanged.connect(self._emit_visual_config)
        self.opacity_slider.valueChanged.connect(self._emit_visual_config)
        self.glow_radius_slider.valueChanged.connect(self._emit_visual_config)
        self.glow_intensity_slider.valueChanged.connect(self._emit_visual_config)

        self.keep_largest_cb.toggled.connect(self._emit_visual_config)
        self.min_area_slider.valueChanged.connect(self._emit_visual_config)
        self.fill_holes_cb.toggled.connect(self._emit_visual_config)
        self.edge_refine_cb.toggled.connect(self._emit_visual_config)
        self.work_scale_combo.currentIndexChanged.connect(self._emit_visual_config)
        self.threshold_slider.valueChanged.connect(self._emit_visual_config)
        self.feather_slider.valueChanged.connect(self._emit_visual_config)
        self.temporal_slider.valueChanged.connect(self._emit_visual_config)

        self.chroma_green_btn.clicked.connect(lambda: self.set_chroma_color("#00FF00"))
        self.chroma_magenta_btn.clicked.connect(lambda: self.set_chroma_color("#FF00FF"))
        self.chroma_custom_btn.clicked.connect(self._pick_chroma_color)

    def _on_preset_changed(self, name: str) -> None:
        if name:
            self.preset_selected.emit(name)

    def _pick_outline_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._outline_color), self, "Color del contorno")
        if chosen.isValid():
            self._outline_color = chosen.name().upper()
            _style_color_button(self.outline_color_btn, self._outline_color)
            self._emit_visual_config()

    def _pick_chroma_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._chroma_color), self, "Color Chroma Key")
        if chosen.isValid():
            self.set_chroma_color(chosen.name().upper())

    def set_chroma_color(self, hex_color: str) -> None:
        self._chroma_color = hex_color.upper()
        _style_color_button(self.chroma_custom_btn, self._chroma_color)
        self._emit_visual_config()

    def _refresh_value_labels(self) -> None:
        self.speed_label.setText(f"{self.speed_slider.value() / 10.0:.1f}x")
        self.thickness_label.setText(f"{self.thickness_slider.value()} px")
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")
        self.glow_radius_label.setText(f"{self.glow_radius_slider.value()} px")
        self.glow_intensity_label.setText(f"{self.glow_intensity_slider.value()}%")
        self.min_area_label.setText(f"{self.min_area_slider.value()}%")
        self.threshold_label.setText(f"{self.threshold_slider.value()}%")
        self.feather_label.setText(f"{self.feather_slider.value()} px")
        self.temporal_label.setText(f"{self.temporal_slider.value()}%")

    def current_mask_config(self) -> MaskConfig:
        raw_scale = self.work_scale_combo.currentData()
        scale = cast(WorkScale, raw_scale if raw_scale in (0.5, 0.75, 1.0) else 0.5)
        return MaskConfig(
            threshold=self.threshold_slider.value() / 100.0,
            edge_feather=self.feather_slider.value(),
            temporal_smoothing=self.temporal_slider.value() / 100.0,
            keep_largest_only=self.keep_largest_cb.isChecked(),
            min_area_ratio=self.min_area_slider.value() / 100.0,
            fill_holes=self.fill_holes_cb.isChecked(),
            edge_refine=self.edge_refine_cb.isChecked(),
            work_scale=scale,
        )

    def current_outline_config(self) -> OutlineConfig:
        mode = cast(AnimationMode, self.animation_combo.currentData())
        return OutlineConfig(
            enabled=self.outline_enabled_cb.isChecked(),
            color=self._outline_color,
            thickness=self.thickness_slider.value(),
            opacity=self.opacity_slider.value() / 100.0,
            glow_radius=self.glow_radius_slider.value(),
            glow_intensity=self.glow_intensity_slider.value() / 100.0,
            animation_mode=mode,
            animation_speed=self.speed_slider.value() / 10.0,
        )

    def current_chroma_config(self) -> ChromaConfig:
        return ChromaConfig(color=self._chroma_color)

    def _emit_visual_config(self) -> None:
        self._refresh_value_labels()
        self.config_changed.emit(
            self.current_mask_config(),
            self.current_outline_config(),
            self.current_chroma_config(),
        )

    def load_config(self, config: AppConfig) -> None:
        """Sincroniza todos los widgets con AppConfig sin disparar señales recursivas."""
        with QSignalBlocker(self.preset_combo):
            self.preset_combo.clear()
            for preset in config.presets:
                self.preset_combo.addItem(preset.name)
            idx = self.preset_combo.findText(config.active_preset)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)

        self._outline_color = config.outline.color.upper()
        _style_color_button(self.outline_color_btn, self._outline_color)
        self._chroma_color = config.chroma.color.upper()
        _style_color_button(self.chroma_custom_btn, self._chroma_color)

        widgets_to_block = (
            self.outline_enabled_cb,
            self.animation_combo,
            self.speed_slider,
            self.thickness_slider,
            self.opacity_slider,
            self.glow_radius_slider,
            self.glow_intensity_slider,
            self.keep_largest_cb,
            self.min_area_slider,
            self.fill_holes_cb,
            self.edge_refine_cb,
            self.work_scale_combo,
            self.threshold_slider,
            self.feather_slider,
            self.temporal_slider,
        )
        blockers = [QSignalBlocker(w) for w in widgets_to_block]
        try:
            self.outline_enabled_cb.setChecked(config.outline.enabled)
            anim_idx = self.animation_combo.findData(config.outline.animation_mode)
            self.animation_combo.setCurrentIndex(max(0, anim_idx))
            self.speed_slider.setValue(int(round(config.outline.animation_speed * 10)))
            self.thickness_slider.setValue(config.outline.thickness)
            self.opacity_slider.setValue(int(round(config.outline.opacity * 100)))
            self.glow_radius_slider.setValue(config.outline.glow_radius)
            self.glow_intensity_slider.setValue(int(round(config.outline.glow_intensity * 100)))

            self.keep_largest_cb.setChecked(config.mask.keep_largest_only)
            self.min_area_slider.setValue(int(round(config.mask.min_area_ratio * 100)))
            self.fill_holes_cb.setChecked(config.mask.fill_holes)
            self.edge_refine_cb.setChecked(config.mask.edge_refine)
            scale_idx = self.work_scale_combo.findData(config.mask.work_scale)
            self.work_scale_combo.setCurrentIndex(max(0, scale_idx))
            self.threshold_slider.setValue(int(round(config.mask.threshold * 100)))
            self.feather_slider.setValue(config.mask.edge_feather)
            self.temporal_slider.setValue(int(round(config.mask.temporal_smoothing * 100)))
        finally:
            del blockers

        self.set_chroma_section_visible(config.camera.output_mode == "virtual_cam_chroma")
        self._refresh_value_labels()
