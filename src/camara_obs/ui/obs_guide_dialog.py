"""Diálogo de ayuda para Spout2 RGBA transparente, Chroma Key y Canon EOS R100 EDSDK."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from camara_obs.config.models import OutputMode
from camara_obs.video.canon_edsdk import find_edsdk_dll
from camara_obs.video.canon_service import CanonServiceManager
from camara_obs.video.obs_plugins import ObsSpoutPluginDetector, ObsSpoutPluginStatus


class ObsGuideDialog(QDialog):
    """Muestra pasos exactos para conectar Camara OBS en OBS Studio."""

    def __init__(
        self,
        chroma_hex: str,
        *,
        output_mode: OutputMode = "spout_rgba",
        spout_sender_name: str = "Camara OBS",
        plugin_detector: ObsSpoutPluginDetector | None = None,
        canon_service_manager: CanonServiceManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Cómo usar en OBS Studio")
        self.setMinimumWidth(520)

        self._output_mode = output_mode
        self._chroma_hex = chroma_hex
        self._spout_sender_name = spout_sender_name
        self._detector = (
            plugin_detector if plugin_detector is not None else ObsSpoutPluginDetector()
        )
        self._canon_service_manager = (
            canon_service_manager
            if canon_service_manager is not None
            else CanonServiceManager()
        )
        self._last_status: ObsSpoutPluginStatus | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        title = QLabel("Conectar tu silueta transparente en OBS Studio")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #F1F5F9;")
        layout.addWidget(title)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.recheck_btn = QPushButton("Volver a comprobar")
        self.open_installer_btn = QPushButton("Abrir carpeta del instalador")
        self.open_releases_btn = QPushButton("Abrir página oficial en GitHub")
        action_row.addWidget(self.recheck_btn)
        action_row.addWidget(self.open_installer_btn)
        action_row.addWidget(self.open_releases_btn)
        layout.addLayout(action_row)

        color_note = (
            "Verde (#00FF00)"
            if chroma_hex.upper() == "#00FF00"
            else (
                "Magenta (#FF00FF)"
                if chroma_hex.upper() == "#FF00FF"
                else f"Color personalizado ({chroma_hex.upper()})"
            )
        )

        body = QLabel(
            f"""
            <h4 style="color:#38BDF8; margin-bottom:4px;">
              Opción recomendada: Spout2 Transparente (sin verde)
            </h4>
            <ol style="line-height: 1.5; color: #CBD5E1; margin-top:2px;">
              <li>Instala <b>obs-spout2-plugin</b> (cierra OBS antes de instalar).</li>
              <li>En <b>OBS Studio</b>, añade una fuente <b>Spout2 Capture</b>.</li>
              <li>Selecciona el emisor <b>{spout_sender_name}</b>.</li>
              <li>En <b>Composite Mode</b>, elige <b>Premultiplied Alpha</b>
                  (clave para que el fondo sea 100% transparente y el brillo se vea suave).</li>
            </ol>
            <h4 style="color:#94A3B8; margin-bottom:4px;">
              Opción secundaria: Cámara Virtual (Chroma Key)
            </h4>
            <ol style="line-height: 1.45; color: #94A3B8; margin-top:2px;">
              <li>Elige <b>Cámara Virtual (Chroma Key)</b> en Camara OBS.</li>
              <li>En OBS añade <b>Dispositivo de captura de video</b> &rarr;
                  <b>OBS Virtual Camera</b>
                  (NO pulses "Iniciar cámara virtual" dentro de OBS).</li>
              <li>Añade el filtro <b>Clave cromática</b> con color <b>{color_note}</b>.</li>
            </ol>
            <h4 style="color:#A78BFA; margin-bottom:4px;">Nota Canon EOS R100 (EDSDK)</h4>
            <p style="color:#CBD5E1; margin-top:2px;">
              Al poner <i>EWCService.exe</i> en inicio Manual, la librería <i>EDSDK.dll</i>
              sigue intacta y disponible para Camara OBS sin que el servicio de fondo
              ocupe el USB. Puedes restaurar EOS Webcam Utility cuando la necesites en Zoom o Teams.
            </p>
            """
        )
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(body)

        self.edsdk_status_label = QLabel("")
        self.edsdk_status_label.setWordWrap(True)
        layout.addWidget(self.edsdk_status_label)

        canon_row = QHBoxLayout()
        canon_row.setSpacing(8)
        self.release_canon_btn = QPushButton("Liberar cámara (EWCService → Manual)")
        self.restore_ewu_btn = QPushButton("Restaurar EOS Webcam Utility")
        canon_row.addWidget(self.release_canon_btn)
        canon_row.addWidget(self.restore_ewu_btn)
        layout.addLayout(canon_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

        self.recheck_btn.clicked.connect(self.refresh_plugin_status)
        self.open_installer_btn.clicked.connect(self._open_installer_folder)
        self.open_releases_btn.clicked.connect(self._open_releases_page)
        self.release_canon_btn.clicked.connect(self._on_release_canon_camera)
        self.restore_ewu_btn.clicked.connect(self._on_restore_webcam_utility)

        self.refresh_plugin_status()
        self.refresh_canon_status()

    @property
    def last_plugin_status(self) -> ObsSpoutPluginStatus | None:
        return self._last_status

    def refresh_plugin_status(self) -> ObsSpoutPluginStatus:
        status = self._detector.detect()
        self._last_status = status
        if status.installed:
            self.status_label.setText(
                f"obs-spout2-plugin: INSTALADO ({status.plugin_path})"
            )
            self.status_label.setStyleSheet(
                "background-color: #064E3B; color: #6EE7B7; border: 1px solid #10B981; "
                "border-radius: 6px; padding: 8px 10px; font-weight: 600;"
            )
        else:
            installer_info = (
                f"\nInstalador listo en: {status.local_installer_path}"
                if status.local_installer_path is not None
                else ""
            )
            self.status_label.setText(
                "obs-spout2-plugin: NO DETECTADO en OBS Studio." + installer_info
            )
            self.status_label.setStyleSheet(
                "background-color: #451A03; color: #FDE68A; border: 1px solid #F59E0B; "
                "border-radius: 6px; padding: 8px 10px; font-weight: 600;"
            )

        self.open_installer_btn.setEnabled(status.local_installer_path is not None)
        return status

    def refresh_canon_status(self) -> None:
        dll_path = find_edsdk_dll()
        dll_text = str(dll_path) if dll_path is not None else "NO ENCONTRADA"
        conflict = self._canon_service_manager.detect()
        if conflict.has_conflict:
            self.edsdk_status_label.setText(
                f"EDSDK.dll: {dll_text}\n"
                f"Estado USB Canon: BLOQUEADA — {conflict.summary}"
            )
            self.edsdk_status_label.setStyleSheet(
                "background-color: #451A03; color: #FDE68A; border: 1px solid #F59E0B; "
                "border-radius: 6px; padding: 8px 10px; font-weight: 600;"
            )
        else:
            auto_note = (
                f" (inicio automático aún activo: {', '.join(conflict.auto_start_services)})"
                if conflict.auto_start_services
                else " (inicio en Manual)"
            )
            self.edsdk_status_label.setText(
                f"EDSDK.dll: {dll_text}\n"
                f"Estado USB Canon: LIBRE para EDSDK{auto_note}"
            )
            self.edsdk_status_label.setStyleSheet(
                "background-color: #064E3B; color: #6EE7B7; border: 1px solid #10B981; "
                "border-radius: 6px; padding: 8px 10px; font-weight: 600;"
            )

    def _on_release_canon_camera(self) -> None:
        ok, msg = self._canon_service_manager.release_camera(set_manual=True)
        self.refresh_canon_status()
        if not ok:
            self.edsdk_status_label.setText(msg)

    def _on_restore_webcam_utility(self) -> None:
        ok, msg = self._canon_service_manager.restore_webcam_utility(set_auto=False)
        self.refresh_canon_status()
        if not ok:
            self.edsdk_status_label.setText(msg)

    def _open_installer_folder(self) -> None:
        if self._last_status is None or self._last_status.local_installer_path is None:
            return
        folder: Path = self._last_status.local_installer_path.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_releases_page(self) -> None:
        url = self._last_status.releases_url if self._last_status is not None else ""
        if url:
            QDesktopServices.openUrl(QUrl(url))
