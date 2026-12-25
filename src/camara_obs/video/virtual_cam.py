"""Salida hacia cámara virtual usando pyvirtualcam (OBS Virtual Camera por defecto)."""

from __future__ import annotations

import logging
from typing import Any, Protocol

import cv2
import numpy as np
from numpy.typing import NDArray

from camara_obs.config.models import VirtualCamBackend

logger = logging.getLogger(__name__)


class VirtualCamError(RuntimeError):
    """Error al abrir o escribir en la cámara virtual."""


class FrameSink(Protocol):
    """Protocolo para destinos de fotogramas procesados."""

    def open(self, width: int, height: int, fps: int) -> None:
        """Abre la cámara virtual con las dimensiones indicadas."""
        ...

    def send(self, frame_bgr: NDArray[np.uint8]) -> None:
        """Envía un fotograma BGR a la cámara virtual."""
        ...

    def close(self) -> None:
        """Cierra la cámara virtual."""
        ...

    @property
    def device_name(self) -> str:
        """Nombre del dispositivo virtual abierto."""
        ...


class VirtualCamSink:
    """Adaptador de pyvirtualcam que convierte BGR a RGB y reporta errores claros."""

    def __init__(self, backend: VirtualCamBackend = "obs") -> None:
        self._backend = backend
        self._cam: Any = None
        self._device_name = ""

    @property
    def device_name(self) -> str:
        return self._device_name

    def open(self, width: int, height: int, fps: int) -> None:
        import pyvirtualcam

        backend_arg: str | None = None if self._backend == "auto" else self._backend
        try:
            cam = pyvirtualcam.Camera(
                width=width,
                height=height,
                fps=fps,
                fmt=pyvirtualcam.PixelFormat.RGB,
                backend=backend_arg,
            )
        except Exception as exc:
            msg = (
                "No se pudo abrir la cámara virtual "
                f"(backend='{self._backend}'): {exc}. "
                "Si usas OBS Virtual Camera, asegúrate de NO tener pulsado "
                "'Iniciar cámara virtual' dentro de OBS Studio."
            )
            raise VirtualCamError(msg) from exc

        self._cam = cam
        self._device_name = str(getattr(cam, "device", self._backend))
        logger.info(
            "Cámara virtual abierta: %s (%dx%d @ %d FPS)",
            self._device_name,
            width,
            height,
            fps,
        )

    def send(self, frame_bgr: NDArray[np.uint8]) -> None:
        if self._cam is None:
            return
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        self._cam.send(rgb)

    def close(self) -> None:
        if self._cam is not None:
            try:
                self._cam.close()
            finally:
                self._cam = None
                self._device_name = ""
