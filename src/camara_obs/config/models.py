"""Modelos Pydantic tipados para la configuración de Camara OBS."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

SUPPORTED_RESOLUTIONS: tuple[tuple[int, int], ...] = (
    (640, 360),
    (854, 480),
    (1280, 720),
)
SUPPORTED_FPS: tuple[int, ...] = (15, 24, 30)
SUPPORTED_WORK_SCALES: tuple[float, ...] = (0.5, 0.75, 1.0)

AnimationMode = Literal["static", "rainbow", "rainbow_wave", "breathing"]
VirtualCamBackend = Literal["obs", "unitycapture", "auto"]
OutputMode = Literal["spout_rgba", "virtual_cam_chroma"]
CameraSourceMode = Literal["auto_uvc", "canon_edsdk"]
WorkScale = float
SupportedFps = Literal[15, 24, 30]


def normalize_hex_color(value: str) -> str:
    """Valida y normaliza un color hexadecimal en formato #RRGGBB."""
    cleaned = value.strip()
    if not _HEX_COLOR_RE.match(cleaned):
        msg = f"Color hexadecimal inválido '{value}'. Use el formato #RRGGBB."
        raise ValueError(msg)
    return cleaned.upper()


HexColor = Annotated[str, AfterValidator(normalize_hex_color)]


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convierte #RRGGBB a una tupla (R, G, B)."""
    normalized = normalize_hex_color(hex_color)
    return (
        int(normalized[1:3], 16),
        int(normalized[3:5], 16),
        int(normalized[5:7], 16),
    )


def hex_to_bgr(hex_color: str) -> tuple[int, int, int]:
    """Convierte #RRGGBB a una tupla (B, G, R) para OpenCV."""
    r, g, b = hex_to_rgb(hex_color)
    return (b, g, r)


class CameraConfig(BaseModel):
    """Parámetros de captura, fuente y salida de video."""

    device_index: int = Field(default=0, ge=0)
    device_name: str = ""
    width: int = 1280
    height: int = 720
    fps: SupportedFps = 30
    source_mode: CameraSourceMode = "auto_uvc"
    edsdk_dll_path: str = ""
    output_mode: OutputMode = "spout_rgba"
    spout_sender_name: str = "Camara OBS"
    premultiplied_alpha: bool = True
    virtual_cam_backend: VirtualCamBackend = "obs"
    mirror: bool = False

    @model_validator(mode="after")
    def _validate_resolution(self) -> CameraConfig:
        if (self.width, self.height) not in SUPPORTED_RESOLUTIONS:
            allowed = ", ".join(f"{w}x{h}" for w, h in SUPPORTED_RESOLUTIONS)
            msg = f"Resolución {self.width}x{self.height} no soportada. Permitidas: {allowed}."
            raise ValueError(msg)
        return self

    @field_validator("spout_sender_name")
    @classmethod
    def _validate_sender_name(cls, value: str) -> str:
        cleaned = value.strip()
        return cleaned if cleaned else "Camara OBS"


class MaskConfig(BaseModel):
    """Parámetros del procesamiento anti-ruido y escala de la máscara."""

    threshold: float = Field(default=0.5, ge=0.1, le=0.9)
    edge_feather: int = Field(default=3, ge=0, le=15)
    temporal_smoothing: float = Field(default=0.35, ge=0.0, le=0.95)
    morph_cleanup: int = Field(default=3, ge=0, le=9)
    keep_largest_only: bool = True
    min_area_ratio: float = Field(default=0.02, ge=0.0, le=0.25)
    fill_holes: bool = True
    edge_refine: bool = True
    work_scale: WorkScale = 0.5

    @field_validator("work_scale")
    @classmethod
    def _validate_work_scale(cls, value: float) -> float:
        if value not in SUPPORTED_WORK_SCALES:
            allowed = ", ".join(str(s) for s in SUPPORTED_WORK_SCALES)
            msg = f"work_scale={value} no soportado. Permitidos: {allowed}."
            raise ValueError(msg)
        return float(value)


class OutlineConfig(BaseModel):
    """Parámetros del contorno, brillo y animación de la silueta."""

    enabled: bool = True
    color: HexColor = "#00FFFF"
    thickness: int = Field(default=6, ge=0, le=30)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    glow_radius: int = Field(default=10, ge=0, le=40)
    glow_intensity: float = Field(default=0.6, ge=0.0, le=1.0)
    animation_mode: AnimationMode = "static"
    animation_speed: float = Field(default=1.0, ge=0.1, le=5.0)


class ChromaConfig(BaseModel):
    """Parámetros del fondo Chroma Key sólido (modo secundario)."""

    color: HexColor = "#00FF00"


class Preset(BaseModel):
    """Preset visual reutilizable de máscara, contorno y Chroma Key."""

    name: str
    builtin: bool = False
    mask: MaskConfig = Field(default_factory=MaskConfig)
    outline: OutlineConfig = Field(default_factory=OutlineConfig)
    chroma: ChromaConfig = Field(default_factory=ChromaConfig)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            msg = "El nombre del preset no puede estar vacío."
            raise ValueError(msg)
        return cleaned


class AppConfig(BaseModel):
    """Configuración raíz persistida de la aplicación."""

    camera: CameraConfig = Field(default_factory=CameraConfig)
    mask: MaskConfig = Field(default_factory=MaskConfig)
    outline: OutlineConfig = Field(default_factory=OutlineConfig)
    chroma: ChromaConfig = Field(default_factory=ChromaConfig)
    active_preset: str = "Neón Cian"
    preview_paused: bool = False
    presets: list[Preset] = Field(default_factory=list)
