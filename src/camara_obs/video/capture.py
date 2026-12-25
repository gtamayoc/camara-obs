"""Descubrimiento y captura de webcams con OpenCV (DirectShow en Windows)."""

from __future__ import annotations

import logging
import subprocess
import sys
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CameraInfo:
    """Metadatos de una cámara disponible en el sistema."""

    index: int
    name: str


class FrameSource(Protocol):
    """Protocolo para fuentes de fotogramas de video."""

    def open(self) -> None:
        """Abre el dispositivo de captura."""
        ...

    def read(self) -> NDArray[np.uint8] | None:
        """Lee un fotograma BGR o devuelve None si no está disponible."""
        ...

    def close(self) -> None:
        """Libera el dispositivo de captura."""
        ...

    @property
    def actual_size(self) -> tuple[int, int]:
        """Devuelve (ancho, alto) efectivos de los fotogramas."""
        ...


def _query_windows_camera_names() -> list[str]:
    """Consulta nombres amigables de cámaras en Windows sin bloquear indefinidamente."""
    if sys.platform != "win32":
        return []
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        (
            "Get-CimInstance Win32_PnPEntity "
            "| Where-Object { $_.PNPClass -in @('Camera','Image') } "
            "| Select-Object -ExpandProperty Name"
        ),
    ]
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("No se pudieron consultar nombres de cámara vía PowerShell: %s", exc)
        return []

    if completed.returncode != 0:
        return []
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


class CameraDiscovery:
    """Lista las cámaras físicas o virtuales disponibles para captura."""

    def __init__(self, max_indices: int = 6) -> None:
        self._max_indices = max_indices

    def list_cameras(self) -> list[CameraInfo]:
        """Sondea los índices de OpenCV y los empareja con nombres amigables."""
        friendly_names = _query_windows_camera_names()
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        found: list[CameraInfo] = []

        for index in range(self._max_indices):
            cap = cv2.VideoCapture(index, backend)
            try:
                if cap.isOpened():
                    name = (
                        friendly_names[index]
                        if index < len(friendly_names)
                        else f"Cámara {index}"
                    )
                    found.append(CameraInfo(index=index, name=name))
            finally:
                cap.release()

        if not found and friendly_names:
            for index, name in enumerate(friendly_names):
                found.append(CameraInfo(index=index, name=name))
        return found


class OpenCVCameraSource:
    """Fuente de video basada en cv2.VideoCapture optimizada para baja latencia."""

    def __init__(self, device_index: int, width: int, height: int, fps: int) -> None:
        self._device_index = device_index
        self._requested_width = width
        self._requested_height = height
        self._requested_fps = fps
        self._cap: cv2.VideoCapture | None = None
        self._actual_size: tuple[int, int] = (width, height)

    @property
    def actual_size(self) -> tuple[int, int]:
        return self._actual_size

    def open(self) -> None:
        """Abre la cámara con DirectShow en Windows (fallback a backend por defecto)."""
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self._device_index, backend)
        if not cap.isOpened() and backend != cv2.CAP_ANY:
            cap.release()
            cap = cv2.VideoCapture(self._device_index)

        if not cap.isOpened():
            cap.release()
            msg = (
                f"No se pudo abrir la cámara {self._device_index}. "
                "Verifica que no esté siendo usada por otra aplicación."
            )
            raise RuntimeError(msg)

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._requested_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._requested_height)
        cap.set(cv2.CAP_PROP_FPS, self._requested_fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or self._requested_width
        actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or self._requested_height
        self._actual_size = (self._requested_width, self._requested_height)
        self._cap = cap
        logger.info(
            "Cámara %d abierta (nativa %dx%d, salida %dx%d @ %d FPS).",
            self._device_index,
            actual_w,
            actual_h,
            self._requested_width,
            self._requested_height,
            self._requested_fps,
        )

    def read(self) -> NDArray[np.uint8] | None:
        if self._cap is None:
            return None
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return None
        arr = np.asarray(frame, dtype=np.uint8)
        target_w, target_h = self._requested_width, self._requested_height
        if arr.shape[1] != target_w or arr.shape[0] != target_h:
            arr = np.asarray(
                cv2.resize(arr, (target_w, target_h), interpolation=cv2.INTER_LINEAR),
                dtype=np.uint8,
            )
        return arr

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
