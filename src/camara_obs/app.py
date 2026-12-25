"""Punto de entrada de la aplicación de escritorio Camara OBS."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from camara_obs.config.store import ConfigStore
from camara_obs.ui.main_window import MainWindow
from camara_obs.video.capture import CameraDiscovery
from camara_obs.video.pipeline import VideoPipeline


def main() -> int:
    """Inicia la interfaz gráfica de Camara OBS."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = QApplication(sys.argv)
    app.setApplicationName("Camara OBS")

    store = ConfigStore()
    config = store.load()
    discovery = CameraDiscovery()
    pipeline = VideoPipeline(config)

    window = MainWindow(
        config_store=store,
        pipeline=pipeline,
        camera_discovery=discovery,
        initial_config=config,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
