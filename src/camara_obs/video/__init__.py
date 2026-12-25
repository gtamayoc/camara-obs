"""Captura de webcam / Canon EDSDK, salida Spout2 RGBA / cámara virtual y pipeline."""

from camara_obs.video.canon_edsdk import (
    CanonEdsdkError,
    CanonEdsdkSource,
    find_edsdk_dll,
    format_edsdk_error,
)
from camara_obs.video.canon_service import CanonConflictStatus, CanonServiceManager
from camara_obs.video.capture import CameraDiscovery, CameraInfo, FrameSource, OpenCVCameraSource
from camara_obs.video.obs_plugins import (
    SPOUT2_RELEASES_URL,
    ObsSpoutPluginDetector,
    ObsSpoutPluginStatus,
)
from camara_obs.video.pipeline import PipelineMetrics, PipelineState, VideoPipeline
from camara_obs.video.spout_sink import SpoutError, SpoutRgbaSink
from camara_obs.video.virtual_cam import FrameSink, VirtualCamError, VirtualCamSink

__all__ = [
    "SPOUT2_RELEASES_URL",
    "CameraDiscovery",
    "CameraInfo",
    "CanonConflictStatus",
    "CanonEdsdkError",
    "CanonEdsdkSource",
    "CanonServiceManager",
    "FrameSink",
    "FrameSource",
    "ObsSpoutPluginDetector",
    "ObsSpoutPluginStatus",
    "OpenCVCameraSource",
    "PipelineMetrics",
    "PipelineState",
    "SpoutError",
    "SpoutRgbaSink",
    "VideoPipeline",
    "VirtualCamError",
    "VirtualCamSink",
    "find_edsdk_dll",
    "format_edsdk_error",
]
