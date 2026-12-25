"""Persistencia JSON atómica y gestión de presets para Camara OBS."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from pydantic import ValidationError

from camara_obs.config.models import (
    AppConfig,
    CameraConfig,
    ChromaConfig,
    MaskConfig,
    OutlineConfig,
    Preset,
)

logger = logging.getLogger(__name__)


def default_config_path() -> Path:
    """Devuelve la ruta por defecto del archivo config.json en Windows o POSIX."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "camara-obs" / "config.json"
    return Path.home() / ".camara-obs" / "config.json"


def builtin_presets() -> list[Preset]:
    """Devuelve los presets integrados iniciales."""
    return [
        Preset(
            name="Neón Cian",
            builtin=True,
            mask=MaskConfig(),
            outline=OutlineConfig(
                enabled=True,
                color="#00FFFF",
                thickness=6,
                opacity=1.0,
                glow_radius=10,
                glow_intensity=0.6,
                animation_mode="static",
                animation_speed=1.0,
            ),
            chroma=ChromaConfig(color="#00FF00"),
        ),
        Preset(
            name="Arcoíris Vivo",
            builtin=True,
            mask=MaskConfig(),
            outline=OutlineConfig(
                enabled=True,
                color="#FF00FF",
                thickness=7,
                opacity=1.0,
                glow_radius=12,
                glow_intensity=0.7,
                animation_mode="rainbow_wave",
                animation_speed=1.0,
            ),
            chroma=ChromaConfig(color="#00FF00"),
        ),
        Preset(
            name="Respiración Violeta",
            builtin=True,
            mask=MaskConfig(),
            outline=OutlineConfig(
                enabled=True,
                color="#A855F7",
                thickness=8,
                opacity=1.0,
                glow_radius=16,
                glow_intensity=0.75,
                animation_mode="breathing",
                animation_speed=0.8,
            ),
            chroma=ChromaConfig(color="#00FF00"),
        ),
        Preset(
            name="Borde Blanco Limpio",
            builtin=True,
            mask=MaskConfig(edge_feather=2),
            outline=OutlineConfig(
                enabled=True,
                color="#FFFFFF",
                thickness=4,
                opacity=0.95,
                glow_radius=4,
                glow_intensity=0.35,
                animation_mode="static",
                animation_speed=1.0,
            ),
            chroma=ChromaConfig(color="#00FF00"),
        ),
        Preset(
            name="Solo Recorte (Sin Borde)",
            builtin=True,
            mask=MaskConfig(),
            outline=OutlineConfig(enabled=False),
            chroma=ChromaConfig(color="#00FF00"),
        ),
    ]


def default_app_config() -> AppConfig:
    """Construye una configuración inicial válida con los presets integrados."""
    presets = builtin_presets()
    first = presets[0]
    return AppConfig(
        camera=CameraConfig(),
        mask=first.mask.model_copy(deep=True),
        outline=first.outline.model_copy(deep=True),
        chroma=first.chroma.model_copy(deep=True),
        active_preset=first.name,
        preview_paused=False,
        presets=presets,
    )


class ConfigStore:
    """Lee, valida y guarda AppConfig en disco usando escritura atómica."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path if path is not None else default_config_path()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> AppConfig:
        """Carga config.json; si falta o está corrupto devuelve defaults."""
        if not self._path.exists():
            return default_app_config()

        try:
            raw_text = self._path.read_text(encoding="utf-8")
            raw_data = json.loads(raw_text)
            config = AppConfig.model_validate(raw_data)
        except (OSError, json.JSONDecodeError, ValidationError) as exc:
            logger.warning(
                "No se pudo cargar '%s' (%s). Se restaurarán los valores por defecto.",
                self._path,
                exc,
            )
            return default_app_config()

        if not config.presets:
            config.presets = builtin_presets()
            config.active_preset = config.presets[0].name
        return config

    def save(self, config: AppConfig) -> None:
        """Guarda config.json de forma atómica."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(config.model_dump(mode="json"), indent=2, ensure_ascii=False)
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self._path)

    def apply_preset(self, config: AppConfig, preset_name: str) -> AppConfig:
        """Aplica los parámetros visuales de un preset existente."""
        for preset in config.presets:
            if preset.name == preset_name:
                return config.model_copy(
                    update={
                        "mask": preset.mask.model_copy(deep=True),
                        "outline": preset.outline.model_copy(deep=True),
                        "chroma": preset.chroma.model_copy(deep=True),
                        "active_preset": preset.name,
                    }
                )
        msg = f"No se encontró el preset '{preset_name}'."
        raise KeyError(msg)

    def save_preset(
        self,
        config: AppConfig,
        name: str,
        *,
        overwrite: bool = False,
    ) -> AppConfig:
        """Crea un preset nuevo o sobrescribe uno existente con el estado actual."""
        cleaned = name.strip()
        if not cleaned:
            msg = "El nombre del preset no puede estar vacío."
            raise ValueError(msg)

        new_presets: list[Preset] = []
        found = False
        for preset in config.presets:
            if preset.name == cleaned:
                if not overwrite:
                    msg = f"Ya existe un preset llamado '{cleaned}'."
                    raise ValueError(msg)
                found = True
                new_presets.append(
                    Preset(
                        name=cleaned,
                        builtin=preset.builtin,
                        mask=config.mask.model_copy(deep=True),
                        outline=config.outline.model_copy(deep=True),
                        chroma=config.chroma.model_copy(deep=True),
                    )
                )
            else:
                new_presets.append(preset.model_copy(deep=True))

        if not found:
            new_presets.append(
                Preset(
                    name=cleaned,
                    builtin=False,
                    mask=config.mask.model_copy(deep=True),
                    outline=config.outline.model_copy(deep=True),
                    chroma=config.chroma.model_copy(deep=True),
                )
            )

        return config.model_copy(update={"presets": new_presets, "active_preset": cleaned})

    def delete_preset(self, config: AppConfig, name: str) -> AppConfig:
        """Elimina un preset impidiendo dejar la lista vacía."""
        if len(config.presets) <= 1:
            msg = "No se puede eliminar el último preset disponible."
            raise ValueError(msg)

        remaining = [
            preset.model_copy(deep=True) for preset in config.presets if preset.name != name
        ]
        if len(remaining) == len(config.presets):
            msg = f"No se encontró el preset '{name}'."
            raise KeyError(msg)

        active = config.active_preset
        if active == name:
            active = remaining[0].name
            return self.apply_preset(
                config.model_copy(update={"presets": remaining, "active_preset": active}),
                active,
            )

        return config.model_copy(update={"presets": remaining})
