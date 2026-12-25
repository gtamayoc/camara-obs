"""Detección automática de obs-spout2-plugin y del instalador local en Windows."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SPOUT2_RELEASES_URL = "https://github.com/Off-World-Live/obs-spout2-plugin/releases"
INSTALLER_FILENAME = "OBS_Spout2_Plugin_Install_v1.15.0.exe"


@dataclass(frozen=True, slots=True)
class ObsSpoutPluginStatus:
    """Estado de instalación del plugin Spout2 en OBS Studio."""

    installed: bool
    plugin_path: Path | None
    local_installer_path: Path | None
    releases_url: str = SPOUT2_RELEASES_URL


def default_obs_plugin_dirs() -> tuple[Path, ...]:
    """Rutas estándar donde OBS Studio carga plugins en Windows."""
    dirs: list[Path] = [
        Path(r"C:\Program Files\obs-studio\obs-plugins\64bit"),
        Path(r"C:\ProgramData\obs-studio\plugins"),
    ]
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "obs-studio" / "plugins")
    return tuple(dirs)


def default_local_installer_path() -> Path:
    """Ruta del instalador descargado dentro del repositorio."""
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "installers" / INSTALLER_FILENAME


class ObsSpoutPluginDetector:
    """Verifica si obs-spout2-plugin está instalado y localiza el instalador .exe."""

    def __init__(
        self,
        plugin_dirs: tuple[Path, ...] | None = None,
        local_installer_path: Path | None = None,
    ) -> None:
        self._plugin_dirs = plugin_dirs if plugin_dirs is not None else default_obs_plugin_dirs()
        self._local_installer_path = (
            local_installer_path
            if local_installer_path is not None
            else default_local_installer_path()
        )

    def detect(self) -> ObsSpoutPluginStatus:
        """Inspecciona las carpetas de OBS buscando win-spout.dll o obs-spout2."""
        found_path: Path | None = None
        for directory in self._plugin_dirs:
            if not directory.exists():
                continue
            direct_candidates = (
                directory / "win-spout.dll",
                directory / "win-spout" / "bin" / "64bit" / "win-spout.dll",
                directory / "obs-spout2" / "bin" / "64bit" / "obs-spout2.dll",
            )
            for candidate in direct_candidates:
                if candidate.exists():
                    found_path = candidate
                    break
            if found_path is not None:
                break

            try:
                for entry in directory.rglob("*.dll"):
                    lower = entry.name.lower()
                    if "win-spout" in lower or "spout2" in lower:
                        found_path = entry
                        break
            except OSError:
                continue
            if found_path is not None:
                break

        installer = self._local_installer_path if self._local_installer_path.exists() else None
        return ObsSpoutPluginStatus(
            installed=found_path is not None,
            plugin_path=found_path,
            local_installer_path=installer,
            releases_url=SPOUT2_RELEASES_URL,
        )
