"""Pruebas unitarias para VideoPipeline v2 multi-hilo (Spout2 RGBA + Chroma)."""

from __future__ import annotations

import threading
import time

import numpy as np
from numpy.typing import NDArray

from camara_obs.config import AppConfig, CameraConfig, default_app_config
from camara_obs.video.pipeline import VideoPipeline


class FakeSource:
    def __init__(self, fail_reads: bool = False) -> None:
        self._fail_reads = fail_reads
        self.opened = False
        self.closed = False

    @property
    def actual_size(self) -> tuple[int, int]:
        return (160, 120)

    def open(self) -> None:
        self.opened = True

    def read(self) -> NDArray[np.uint8] | None:
        if self._fail_reads:
            return None
        frame = np.full((120, 160, 3), (40, 40, 40), dtype=np.uint8)
        frame[40:80, 60:100] = (200, 160, 120)
        return frame

    def close(self) -> None:
        self.closed = True


class FakeSegmenter:
    def __init__(self) -> None:
        self.closed = False

    def segment(self, frame_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
        h, w = frame_bgr.shape[:2]
        mask = np.zeros((h, w), dtype=np.float32)
        mask[40:80, 60:100] = 1.0
        return mask

    def close(self) -> None:
        self.closed = True


class FakeSink:
    def __init__(self, *, expects_rgba: bool = False) -> None:
        self.expects_rgba = expects_rgba
        self.device_name = "Spout2: Test" if expects_rgba else "Fake OBS Virtual Camera"
        self.opened = False
        self.closed = False
        self.frames: list[NDArray[np.uint8]] = []
        self._lock = threading.Lock()

    def open(self, width: int, height: int, fps: int) -> None:
        self.opened = True

    def send(self, frame: NDArray[np.uint8]) -> None:
        with self._lock:
            self.frames.append(frame.copy())

    def close(self) -> None:
        self.closed = True

    def latest(self) -> NDArray[np.uint8] | None:
        with self._lock:
            return self.frames[-1] if self.frames else None

    def count(self) -> int:
        with self._lock:
            return len(self.frames)


def _wait_until(predicate: object, timeout: float = 3.0) -> bool:
    assert callable(predicate)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_pipeline_spout_rgba_mode_outputs_transparent_alpha() -> None:
    cfg: AppConfig = default_app_config()
    cfg.camera = CameraConfig(width=640, height=360, fps=30, output_mode="spout_rgba")
    source = FakeSource()
    segmenter = FakeSegmenter()
    sink = FakeSink(expects_rgba=True)

    pipeline = VideoPipeline(
        cfg,
        source_factory=lambda _c: source,
        segmenter_factory=lambda: segmenter,
        sink_factory=lambda _c: sink,
    )
    pipeline.start()
    assert _wait_until(lambda: sink.count() >= 3)

    latest = sink.latest()
    assert latest is not None
    assert latest.shape == (120, 160, 4)
    assert int(latest[2, 2, 3]) == 0
    assert int(latest[60, 80, 3]) == 255

    metrics = pipeline.get_metrics()
    assert metrics.state == "running"
    assert metrics.output_mode == "spout_rgba"
    assert metrics.compositor_backend in ("rust", "python")
    assert metrics.segment_ms >= 0.0
    assert metrics.compose_ms >= 0.0

    pipeline.stop()
    assert source.closed
    assert segmenter.closed
    assert sink.closed


def test_pipeline_chroma_hot_update_and_clean_stop() -> None:
    cfg: AppConfig = default_app_config()
    cfg.camera = CameraConfig(width=640, height=360, fps=30, output_mode="virtual_cam_chroma")
    source = FakeSource()
    segmenter = FakeSegmenter()
    sink = FakeSink(expects_rgba=False)

    pipeline = VideoPipeline(
        cfg,
        source_factory=lambda _c: source,
        segmenter_factory=lambda: segmenter,
        sink_factory=lambda _c: sink,
    )
    pipeline.start()
    assert _wait_until(lambda: sink.count() >= 3)

    updated = cfg.model_copy(deep=True)
    updated.chroma.color = "#FF00FF"
    pipeline.update_config(updated)

    assert _wait_until(
        lambda: (f := sink.latest()) is not None and tuple(int(c) for c in f[2, 2]) == (255, 0, 255)
    )
    assert pipeline.get_latest_preview_frame() is not None

    pipeline.stop()
    assert pipeline.get_metrics().state == "stopped"


def test_pipeline_reports_error_on_camera_disconnect() -> None:
    cfg = default_app_config()
    source = FakeSource(fail_reads=True)
    segmenter = FakeSegmenter()
    sink = FakeSink(expects_rgba=True)

    pipeline = VideoPipeline(
        cfg,
        source_factory=lambda _c: source,
        segmenter_factory=lambda: segmenter,
        sink_factory=lambda _c: sink,
    )
    pipeline.start()
    assert _wait_until(lambda: pipeline.get_metrics().state == "error", timeout=3.0)
    assert "cámara" in pipeline.get_metrics().error_message.lower()
    pipeline.stop()
    assert source.closed
    assert segmenter.closed
    assert sink.closed


def test_pipeline_restart_switches_sink_cleanly() -> None:
    cfg = default_app_config()
    cfg.camera = CameraConfig(width=640, height=360, fps=30, output_mode="spout_rgba")
    sinks: list[FakeSink] = []

    def make_sink(camera_cfg: CameraConfig) -> FakeSink:
        sink = FakeSink(expects_rgba=(camera_cfg.output_mode == "spout_rgba"))
        sinks.append(sink)
        return sink

    pipeline = VideoPipeline(
        cfg,
        source_factory=lambda _c: FakeSource(),
        segmenter_factory=lambda: FakeSegmenter(),
        sink_factory=make_sink,
    )
    pipeline.start()
    assert _wait_until(lambda: pipeline.get_metrics().state == "running")
    assert len(sinks) == 1
    assert sinks[0].expects_rgba is True

    updated = cfg.model_copy(deep=True)
    updated.camera.output_mode = "virtual_cam_chroma"
    pipeline.restart(updated)

    assert _wait_until(
        lambda: pipeline.get_metrics().state == "running"
        and pipeline.get_metrics().output_mode == "virtual_cam_chroma"
    )
    assert len(sinks) == 2
    assert sinks[0].closed is True
    assert sinks[1].expects_rgba is False
    pipeline.stop()
    assert sinks[1].closed is True


def test_pipeline_waits_for_edsdk_evf_warmup_before_failing() -> None:
    class WarmupSource:
        actual_size = (160, 120)
        warmup_timeout_s = 3.0
        camera_name = "Canon EOS R100"

        def __init__(self) -> None:
            self.reads = 0

        def open(self) -> None:
            pass

        def read(self) -> NDArray[np.uint8] | None:
            self.reads += 1
            if self.reads <= 55:
                return None
            frame = np.full((120, 160, 3), (40, 40, 40), dtype=np.uint8)
            frame[40:80, 60:100] = (200, 160, 120)
            return frame

        def close(self) -> None:
            pass

    cfg = default_app_config()
    cfg.camera = CameraConfig(
        width=640,
        height=360,
        fps=30,
        source_mode="canon_edsdk",
        output_mode="spout_rgba",
    )
    sink = FakeSink(expects_rgba=True)
    pipeline = VideoPipeline(
        cfg,
        source_factory=lambda _c: WarmupSource(),
        segmenter_factory=lambda: FakeSegmenter(),
        sink_factory=lambda _c: sink,
    )
    pipeline.start()
    assert _wait_until(lambda: sink.count() >= 1, timeout=4.0)
    metrics = pipeline.get_metrics()
    assert metrics.state == "running"
    assert metrics.source_label == "Canon EOS R100 (EDSDK)"
    pipeline.stop()
