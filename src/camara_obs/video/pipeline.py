"""Pipeline multi-hilo productor/consumidor con Rust/PyO3, Spout2 RGBA y Canon EDSDK."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np
from numpy.typing import NDArray

from camara_obs.config.models import AppConfig, CameraConfig, CameraSourceMode, OutputMode
from camara_obs.video.canon_edsdk import CanonEdsdkError, CanonEdsdkSource
from camara_obs.video.canon_service import CanonServiceManager
from camara_obs.video.capture import FrameSource, OpenCVCameraSource
from camara_obs.video.spout_sink import SpoutRgbaSink
from camara_obs.video.virtual_cam import FrameSink, VirtualCamSink
from camara_obs.vision.compositor import FrameCompositor
from camara_obs.vision.mask_processor import MaskProcessor
from camara_obs.vision.segmenter import MediaPipeSegmenter, PersonSegmenter

logger = logging.getLogger(__name__)

PipelineState = Literal["stopped", "starting", "running", "error"]

SourceFactory = Callable[[CameraConfig], FrameSource]
SegmenterFactory = Callable[[], PersonSegmenter]
SinkFactory = Callable[[CameraConfig], FrameSink]

_MAX_CONSECUTIVE_READ_FAILURES = 45


@dataclass(frozen=True, slots=True)
class PipelineMetrics:
    """Instantánea de métricas desglosadas y estado del pipeline."""

    fps: float = 0.0
    capture_fps: float = 0.0
    output_fps: float = 0.0
    segment_ms: float = 0.0
    compose_ms: float = 0.0
    frame_time_ms: float = 0.0
    compositor_backend: str = "rust"
    output_mode: OutputMode = "spout_rgba"
    source_mode: CameraSourceMode = "auto_uvc"
    source_label: str = ""
    state: PipelineState = "stopped"
    virtual_cam_device: str = ""
    error_message: str = ""
    warning_message: str = ""


def _default_source_factory(camera: CameraConfig) -> FrameSource:
    if camera.source_mode == "canon_edsdk":
        return CanonEdsdkSource(
            width=camera.width,
            height=camera.height,
            custom_dll_path=camera.edsdk_dll_path,
        )
    return OpenCVCameraSource(
        device_index=camera.device_index,
        width=camera.width,
        height=camera.height,
        fps=camera.fps,
    )


def _default_segmenter_factory() -> PersonSegmenter:
    return MediaPipeSegmenter()


def _default_sink_factory(camera: CameraConfig) -> FrameSink:
    if camera.output_mode == "spout_rgba":
        return SpoutRgbaSink(sender_name=camera.spout_sender_name)
    return VirtualCamSink(backend=camera.virtual_cam_backend)


class VideoPipeline:
    """Desacopla captura (hilo productor) del procesamiento IA/composición (hilo consumidor)."""

    def __init__(
        self,
        initial_config: AppConfig,
        *,
        source_factory: SourceFactory | None = None,
        segmenter_factory: SegmenterFactory | None = None,
        sink_factory: SinkFactory | None = None,
        use_native_compositor: bool = True,
    ) -> None:
        self._config_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._preview_lock = threading.Lock()
        self._frame_cond = threading.Condition()

        self._config = initial_config.model_copy(deep=True)
        self._source_factory: SourceFactory = (
            source_factory if source_factory is not None else _default_source_factory
        )
        self._using_default_source = source_factory is None
        self._segmenter_factory: SegmenterFactory = (
            segmenter_factory if segmenter_factory is not None else _default_segmenter_factory
        )
        self._sink_factory: SinkFactory = (
            sink_factory if sink_factory is not None else _default_sink_factory
        )
        self._use_native_compositor = use_native_compositor

        self._stop_event = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._process_thread: threading.Thread | None = None

        self._latest_raw_frame: NDArray[np.uint8] | None = None
        self._latest_raw_seq = 0
        self._capture_fps = 0.0
        self._capture_error: str | None = None

        self._latest_preview_frame: NDArray[np.uint8] | None = None
        self._metrics = PipelineMetrics(
            output_mode=initial_config.camera.output_mode,
            source_mode=initial_config.camera.source_mode,
        )

    @property
    def is_running(self) -> bool:
        thread = self._process_thread
        return thread is not None and thread.is_alive()

    def update_config(self, config: AppConfig) -> None:
        """Actualiza máscara anti-ruido, contorno, animación y pausa en caliente."""
        with self._config_lock:
            self._config = config.model_copy(deep=True)

    def get_metrics(self) -> PipelineMetrics:
        with self._state_lock:
            return self._metrics

    def get_latest_preview_frame(self) -> NDArray[np.uint8] | None:
        with self._preview_lock:
            if self._latest_preview_frame is None:
                return None
            return self._latest_preview_frame.copy()

    def _set_metrics(
        self,
        *,
        state: PipelineState | None = None,
        capture_fps: float | None = None,
        output_fps: float | None = None,
        segment_ms: float | None = None,
        compose_ms: float | None = None,
        frame_time_ms: float | None = None,
        compositor_backend: str | None = None,
        output_mode: OutputMode | None = None,
        source_mode: CameraSourceMode | None = None,
        source_label: str | None = None,
        virtual_cam_device: str | None = None,
        error_message: str | None = None,
        warning_message: str | None = None,
    ) -> None:
        with self._state_lock:
            cur = self._metrics
            new_out_fps = cur.output_fps if output_fps is None else output_fps
            self._metrics = PipelineMetrics(
                fps=new_out_fps,
                capture_fps=cur.capture_fps if capture_fps is None else capture_fps,
                output_fps=new_out_fps,
                segment_ms=cur.segment_ms if segment_ms is None else segment_ms,
                compose_ms=cur.compose_ms if compose_ms is None else compose_ms,
                frame_time_ms=cur.frame_time_ms if frame_time_ms is None else frame_time_ms,
                compositor_backend=(
                    cur.compositor_backend if compositor_backend is None else compositor_backend
                ),
                output_mode=cur.output_mode if output_mode is None else output_mode,
                source_mode=cur.source_mode if source_mode is None else source_mode,
                source_label=cur.source_label if source_label is None else source_label,
                state=cur.state if state is None else state,
                virtual_cam_device=(
                    cur.virtual_cam_device if virtual_cam_device is None else virtual_cam_device
                ),
                error_message=cur.error_message if error_message is None else error_message,
                warning_message=cur.warning_message if warning_message is None else warning_message,
            )

    def start(self, config: AppConfig | None = None) -> None:
        """Inicia los hilos productor (captura) y consumidor (IA/composición/salida)."""
        if config is not None:
            self.update_config(config)

        if self.is_running:
            return

        with self._config_lock:
            cam_cfg = self._config.camera

        self._stop_event.clear()
        with self._frame_cond:
            self._latest_raw_frame = None
            self._latest_raw_seq = 0
            self._capture_fps = 0.0
            self._capture_error = None

        self._set_metrics(
            state="starting",
            capture_fps=0.0,
            output_fps=0.0,
            segment_ms=0.0,
            compose_ms=0.0,
            frame_time_ms=0.0,
            output_mode=cam_cfg.output_mode,
            source_mode=cam_cfg.source_mode,
            error_message="",
            warning_message="",
        )
        self._process_thread = threading.Thread(
            target=self._process_loop,
            name="camara-obs-process",
            daemon=True,
        )
        self._process_thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        """Detiene limpiamente productor y consumidor."""
        self._stop_event.set()
        with self._frame_cond:
            self._frame_cond.notify_all()

        proc = self._process_thread
        if proc is not None and proc.is_alive():
            proc.join(timeout=timeout)
        cap = self._capture_thread
        if cap is not None and cap.is_alive():
            cap.join(timeout=timeout)

        self._process_thread = None
        self._capture_thread = None
        with self._state_lock:
            if self._metrics.state != "error":
                self._metrics = PipelineMetrics(
                    state="stopped",
                    compositor_backend=self._metrics.compositor_backend,
                    output_mode=self._metrics.output_mode,
                    source_mode=self._metrics.source_mode,
                )

    def restart(self, config: AppConfig) -> None:
        """Detiene y reinicia el pipeline para aplicar cambios de fuente, resolución o salida."""
        self.stop()
        self.start(config)

    def _open_source_with_fallback(
        self,
        camera_cfg: CameraConfig,
    ) -> tuple[FrameSource, CameraSourceMode, str]:
        warning = ""
        try:
            source = self._source_factory(camera_cfg)
            source.open()
            return source, camera_cfg.source_mode, warning
        except Exception as exc:
            if self._using_default_source and camera_cfg.source_mode == "canon_edsdk":
                detail = str(exc)
                if isinstance(exc, CanonEdsdkError):
                    conflict = CanonServiceManager().detect()
                    if conflict.has_conflict:
                        detail = (
                            f"{detail} {conflict.summary}. "
                            "Pulsa 'Liberar cámara (detener EWCService)' para usar EDSDK nativo."
                        )
                warning = (
                    f"Canon EDSDK no disponible ({detail}). "
                    "Se activó el modo compatible UVC / EOS Webcam Utility."
                )
                logger.warning(warning)
                fallback = OpenCVCameraSource(
                    device_index=camera_cfg.device_index,
                    width=camera_cfg.width,
                    height=camera_cfg.height,
                    fps=camera_cfg.fps,
                )
                fallback.open()
                return fallback, "auto_uvc", warning
            raise

    def _capture_loop(self, source: FrameSource) -> None:
        read_failures = 0
        window_start = time.monotonic()
        capture_started_at = window_start
        warmup_timeout_s = max(0.0, float(getattr(source, "warmup_timeout_s", 0.0)))
        received_first_frame = False
        frames = 0
        try:
            while not self._stop_event.is_set():
                frame = source.read()
                if frame is None:
                    if (
                        not received_first_frame
                        and warmup_timeout_s > 0.0
                        and (time.monotonic() - capture_started_at) < warmup_timeout_s
                    ):
                        time.sleep(0.025)
                        continue
                    read_failures += 1
                    if read_failures >= _MAX_CONSECUTIVE_READ_FAILURES:
                        msg = (
                            "Se perdió la señal de la cámara después de varios intentos. "
                            "Verifica la conexión e intenta iniciar de nuevo."
                        )
                        with self._frame_cond:
                            self._capture_error = msg
                            self._frame_cond.notify_all()
                        return
                    time.sleep(0.008)
                    continue

                received_first_frame = True
                read_failures = 0
                frames += 1
                now = time.monotonic()
                dt = now - window_start
                cap_fps: float | None = None
                if dt >= 0.5:
                    cap_fps = frames / dt
                    frames = 0
                    window_start = now

                with self._frame_cond:
                    # Slot único: sobrescribe cualquier frame anterior aún no consumido.
                    self._latest_raw_frame = frame
                    self._latest_raw_seq += 1
                    if cap_fps is not None:
                        self._capture_fps = cap_fps
                    self._frame_cond.notify()
        except Exception as exc:
            logger.exception("Error en hilo de captura: %s", exc)
            with self._frame_cond:
                self._capture_error = str(exc)
                self._frame_cond.notify_all()

    def _process_loop(self) -> None:
        with self._config_lock:
            camera_cfg = self._config.camera.model_copy(deep=True)

        source: FrameSource | None = None
        segmenter: PersonSegmenter | None = None
        sink: FrameSink | None = None
        mask_processor = MaskProcessor()
        compositor = FrameCompositor(use_native=self._use_native_compositor)
        had_error = False

        try:
            source, effective_source_mode, warning = self._open_source_with_fallback(camera_cfg)
            segmenter = self._segmenter_factory()

            sink = self._sink_factory(camera_cfg)
            # SpoutGL requiere inicializarse en el mismo hilo donde se envía sendImage().
            sink.open(camera_cfg.width, camera_cfg.height, camera_cfg.fps)

            if effective_source_mode == "canon_edsdk":
                cam_name = str(getattr(source, "camera_name", "") or "Canon EOS")
                source_label = f"{cam_name} (EDSDK)"
            else:
                source_label = "UVC"

            self._set_metrics(
                state="running",
                compositor_backend=compositor.backend_name,
                output_mode=camera_cfg.output_mode,
                source_mode=effective_source_mode,
                source_label=source_label,
                virtual_cam_device=sink.device_name,
                error_message="",
                warning_message=warning,
            )

            self._capture_thread = threading.Thread(
                target=self._capture_loop,
                args=(source,),
                name="camara-obs-capture",
                daemon=True,
            )
            self._capture_thread.start()

            start_t = time.monotonic()
            last_seq = 0
            ema_seg_ms = 0.0
            ema_comp_ms = 0.0
            ema_total_ms = 0.0
            fps_window_start = start_t
            fps_count = 0

            while not self._stop_event.is_set():
                with self._frame_cond:
                    if self._latest_raw_seq == last_seq and self._capture_error is None:
                        self._frame_cond.wait(timeout=0.05)
                    if self._capture_error is not None:
                        raise RuntimeError(self._capture_error)
                    if self._latest_raw_seq == last_seq or self._latest_raw_frame is None:
                        continue
                    frame = self._latest_raw_frame
                    last_seq = self._latest_raw_seq
                    cap_fps = self._capture_fps

                loop_start = time.monotonic()
                with self._config_lock:
                    cfg = self._config

                if cfg.camera.mirror:
                    frame = np.asarray(cv2.flip(frame, 1), dtype=np.uint8)

                h, w = frame.shape[:2]
                elapsed_s = loop_start - start_t

                seg_t0 = time.monotonic()
                raw_mask = segmenter.segment(frame)
                refined_mask = mask_processor.process(
                    raw_mask,
                    cfg.mask,
                    target_size=(w, h),
                    guide_bgr=frame if cfg.mask.edge_refine else None,
                )
                seg_ms = (time.monotonic() - seg_t0) * 1000.0

                comp_t0 = time.monotonic()
                expects_rgba = bool(getattr(sink, "expects_rgba", False))
                if expects_rgba or camera_cfg.output_mode == "spout_rgba":
                    composed = compositor.compose_rgba(
                        frame,
                        refined_mask,
                        cfg.outline,
                        elapsed_s=elapsed_s,
                        premultiplied_alpha=cfg.camera.premultiplied_alpha,
                        work_scale=float(cfg.mask.work_scale),
                    )
                else:
                    composed = compositor.compose(
                        frame,
                        refined_mask,
                        cfg.outline,
                        cfg.chroma,
                        elapsed_s=elapsed_s,
                        work_scale=float(cfg.mask.work_scale),
                    )
                comp_ms = (time.monotonic() - comp_t0) * 1000.0

                sink.send(composed)

                if not cfg.preview_paused:
                    with self._preview_lock:
                        self._latest_preview_frame = composed

                total_ms = (time.monotonic() - loop_start) * 1000.0
                ema_seg_ms = seg_ms if ema_seg_ms == 0.0 else (0.85 * ema_seg_ms + 0.15 * seg_ms)
                ema_comp_ms = (
                    comp_ms if ema_comp_ms == 0.0 else (0.85 * ema_comp_ms + 0.15 * comp_ms)
                )
                ema_total_ms = (
                    total_ms if ema_total_ms == 0.0 else (0.85 * ema_total_ms + 0.15 * total_ms)
                )

                fps_count += 1
                now = time.monotonic()
                window_dt = now - fps_window_start
                if window_dt >= 0.5:
                    out_fps = fps_count / window_dt
                    fps_count = 0
                    fps_window_start = now
                    self._set_metrics(
                        capture_fps=cap_fps,
                        output_fps=out_fps,
                        segment_ms=ema_seg_ms,
                        compose_ms=ema_comp_ms,
                        frame_time_ms=ema_total_ms,
                    )
                elif fps_count == 1:
                    self._set_metrics(
                        capture_fps=cap_fps,
                        segment_ms=ema_seg_ms,
                        compose_ms=ema_comp_ms,
                        frame_time_ms=ema_total_ms,
                    )

        except Exception as exc:
            had_error = True
            logger.exception("Error en el pipeline de video: %s", exc)
            self._set_metrics(
                state="error",
                capture_fps=0.0,
                output_fps=0.0,
                error_message=str(exc),
            )
        finally:
            self._stop_event.set()
            with self._frame_cond:
                self._frame_cond.notify_all()
            cap = self._capture_thread
            if cap is not None and cap.is_alive():
                cap.join(timeout=2.0)
            self._capture_thread = None

            if sink is not None:
                sink.close()
            if segmenter is not None:
                segmenter.close()
            if source is not None:
                source.close()
            if not had_error:
                self._set_metrics(
                    state="stopped",
                    capture_fps=0.0,
                    output_fps=0.0,
                    virtual_cam_device="",
                )
