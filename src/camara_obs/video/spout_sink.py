"""Salida transparente RGBA hacia OBS Studio usando Spout2 (SpoutGL)."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)


class SpoutError(RuntimeError):
    """Error al inicializar o enviar texturas RGBA mediante Spout2."""


class SpoutRgbaSink:
    """Publica frames RGBA (H, W, 4) mediante SpoutGL para transparencia real en OBS."""

    expects_rgba = True

    def __init__(self, sender_name: str = "Camara OBS", *, spout_module: Any = None) -> None:
        self._sender_name = sender_name.strip() or "Camara OBS"
        self._spout_module = spout_module
        self._sender: Any = None
        self._gl_rgba: int = 0x1908
        self._width = 0
        self._height = 0

    @property
    def device_name(self) -> str:
        return f"Spout2: {self._sender_name}"

    def open(self, width: int, height: int, fps: int) -> None:
        mod = self._spout_module
        if mod is None:
            try:
                import SpoutGL as spout_mod
                from SpoutGL.enums import GL_RGBA

                mod = spout_mod
                self._gl_rgba = int(GL_RGBA)
            except Exception as exc:
                msg = f"No se pudo importar SpoutGL: {exc}"
                raise SpoutError(msg) from exc
        else:
            enums = getattr(mod, "enums", None)
            self._gl_rgba = int(getattr(enums, "GL_RGBA", 0x1908))

        try:
            sender = mod.SpoutSender()
            if hasattr(sender, "createOpenGL"):
                sender.createOpenGL()
            sender.setSenderName(self._sender_name)
        except Exception as exc:
            msg = (
                f"No se pudo iniciar el emisor Spout2 '{self._sender_name}': {exc}. "
                "Verifica los drivers gráficos Intel/DirectX."
            )
            raise SpoutError(msg) from exc

        self._sender = sender
        self._width = width
        self._height = height
        logger.info(
            "Emisor Spout2 RGBA activo: %s (%dx%d @ %d FPS)",
            self._sender_name,
            width,
            height,
            fps,
        )

    def send(self, frame_rgba: NDArray[np.uint8]) -> None:
        if self._sender is None:
            return
        if frame_rgba.ndim != 3 or frame_rgba.shape[2] != 4:
            msg = "SpoutRgbaSink requiere un frame RGBA de 4 canales (H, W, 4)."
            raise SpoutError(msg)
        contiguous = np.ascontiguousarray(frame_rgba, dtype=np.uint8)
        height, width = contiguous.shape[:2]
        # Firma SpoutGL: sendImage(buffer, width, height, glFormat, invert, hostFbo)
        self._sender.sendImage(contiguous, width, height, self._gl_rgba, False, 0)

    def close(self) -> None:
        sender = self._sender
        self._sender = None
        if sender is None:
            return
        try:
            if hasattr(sender, "releaseSender"):
                sender.releaseSender()
            elif hasattr(sender, "release"):
                sender.release()
            if hasattr(sender, "closeOpenGL"):
                sender.closeOpenGL()
        except Exception as exc:
            logger.warning("Error al cerrar emisor Spout2: %s", exc)
