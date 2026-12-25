"""Pruebas unitarias para SpoutRgbaSink y ObsSpoutPluginDetector."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from camara_obs.video.obs_plugins import ObsSpoutPluginDetector
from camara_obs.video.spout_sink import SpoutError, SpoutRgbaSink


class FakeSpoutSender:
    def __init__(self) -> None:
        self.opengl_created = False
        self.opengl_closed = False
        self.released = False
        self.sender_name = ""
        self.sent: list[tuple[tuple[int, ...], int, int, int]] = []

    def createOpenGL(self) -> None:
        self.opengl_created = True

    def setSenderName(self, name: str) -> None:
        self.sender_name = name

    def sendImage(
        self,
        buf: np.ndarray,
        width: int,
        height: int,
        gl_format: int,
        invert: bool,
        host_fbo: int,
    ) -> None:
        self.sent.append((buf.shape, width, height, gl_format))

    def releaseSender(self) -> None:
        self.released = True

    def closeOpenGL(self) -> None:
        self.opengl_closed = True


def test_spout_rgba_sink_lifecycle() -> None:
    sender = FakeSpoutSender()
    fake_mod = SimpleNamespace(
        SpoutSender=lambda: sender,
        enums=SimpleNamespace(GL_RGBA=6408),
    )
    sink = SpoutRgbaSink("Camara Test", spout_module=fake_mod)
    sink.open(320, 180, 30)
    assert sender.opengl_created
    assert sender.sender_name == "Camara Test"
    assert sink.device_name == "Spout2: Camara Test"

    frame = np.zeros((180, 320, 4), dtype=np.uint8)
    sink.send(frame)
    assert sender.sent == [((180, 320, 4), 320, 180, 6408)]

    with pytest.raises(SpoutError, match="4 canales"):
        sink.send(np.zeros((180, 320, 3), dtype=np.uint8))

    sink.close()
    assert sender.released
    assert sender.opengl_closed


def test_obs_spout_plugin_detector(tmp_path: Path) -> None:
    obs_dir = tmp_path / "obs-plugins"
    obs_dir.mkdir()
    installer = tmp_path / "OBS_Spout2_Plugin_Install_v1.15.0.exe"
    installer.write_bytes(b"MZtest")

    detector = ObsSpoutPluginDetector(
        plugin_dirs=(obs_dir,),
        local_installer_path=installer,
    )
    status_missing = detector.detect()
    assert not status_missing.installed
    assert status_missing.local_installer_path == installer

    plugin_file = obs_dir / "win-spout.dll"
    plugin_file.write_bytes(b"MZdll")
    status_found = detector.detect()
    assert status_found.installed
    assert status_found.plugin_path == plugin_file
