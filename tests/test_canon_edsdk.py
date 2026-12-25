"""Pruebas unitarias y de regresión para CanonEdsdkSource y CanonServiceManager."""

from __future__ import annotations

import threading
from ctypes import POINTER, c_uint64
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from camara_obs.video.canon_edsdk import (
    CanonEdsdkError,
    CanonEdsdkSource,
    CtypesEdsdkApi,
    find_edsdk_dll,
    format_edsdk_error,
)
from camara_obs.video.canon_service import CanonServiceManager


class FakeEdsdkApi:
    def __init__(self, *, fail_open: bool = False, notready_reads: int = 0) -> None:
        self.fail_open = fail_open
        self.notready_reads = notready_reads
        self.initialized = False
        self.terminated = False
        self.live_view_enabled = False
        self.camera_closed = False
        self.downloads = 0
        self.pump_calls = 0
        self.thread_ids: dict[str, list[int]] = {}

    def _record(self, name: str) -> None:
        self.thread_ids.setdefault(name, []).append(threading.get_ident())

    def initialize(self) -> None:
        self._record("initialize")
        self.initialized = True

    def terminate(self) -> None:
        self._record("terminate")
        self.terminated = True

    def open_first_camera(self) -> object:
        self._record("open_first_camera")
        if self.fail_open:
            raise CanonEdsdkError("EOS Webcam Utility Pro ocupa la conexión USB.")
        return object()

    def close_camera(self, camera_ref: object) -> None:
        self._record("close_camera")
        self.camera_closed = True

    def enable_pc_live_view(self, camera_ref: object) -> None:
        self._record("enable_pc_live_view")
        self.live_view_enabled = True

    def pump_events(self) -> None:
        self._record("pump_events")
        self.pump_calls += 1

    def download_evf_jpeg(self, camera_ref: object) -> bytes | None:
        self._record("download_evf_jpeg")
        self.downloads += 1
        if self.downloads <= self.notready_reads:
            return None
        img = np.full((90, 160, 3), (50, 120, 200), dtype=np.uint8)
        ok, buf = cv2.imencode(".jpg", img)
        assert ok
        return buf.tobytes()


class _FakeFn:
    def __init__(self) -> None:
        self.argtypes: list[object] = []
        self.restype: object = None


def test_canon_edsdk_source_open_read_close() -> None:
    api = FakeEdsdkApi()
    source = CanonEdsdkSource(320, 180, api=api)
    source.open()
    assert api.initialized
    assert api.live_view_enabled

    frame = source.read()
    assert frame is not None
    assert frame.shape == (180, 320, 3)
    assert api.downloads == 1

    source.close()
    assert api.camera_closed
    assert api.terminated


def test_canon_edsdk_cleans_up_on_open_error() -> None:
    api = FakeEdsdkApi(fail_open=True)
    source = CanonEdsdkSource(320, 180, api=api)
    with pytest.raises(CanonEdsdkError, match="USB"):
        source.open()
    assert api.terminated


def test_find_edsdk_dll_custom_path(tmp_path: Path) -> None:
    fake_dll = tmp_path / "EDSDK.dll"
    fake_dll.write_bytes(b"MZ")
    assert find_edsdk_dll(str(fake_dll)) == fake_dll


def test_ctypes_edsdk_uses_64bit_stream_lengths() -> None:
    fn_names = (
        "EdsInitializeSDK",
        "EdsTerminateSDK",
        "EdsGetEvent",
        "EdsGetCameraList",
        "EdsGetChildCount",
        "EdsGetChildAtIndex",
        "EdsGetDeviceInfo",
        "EdsOpenSession",
        "EdsCloseSession",
        "EdsGetPropertyData",
        "EdsSetPropertyData",
        "EdsSendCommand",
        "EdsCreateMemoryStream",
        "EdsCreateEvfImageRef",
        "EdsDownloadEvfImage",
        "EdsGetPointer",
        "EdsGetLength",
        "EdsRelease",
    )
    fake_lib = SimpleNamespace(**{name: _FakeFn() for name in fn_names})
    CtypesEdsdkApi(lib=fake_lib)

    assert fake_lib.EdsCreateMemoryStream.argtypes[0] is c_uint64
    assert fake_lib.EdsGetLength.argtypes[1] == POINTER(c_uint64)


def test_canon_edsdk_source_runs_all_calls_on_single_sta_thread() -> None:
    api = FakeEdsdkApi()
    source = CanonEdsdkSource(320, 180, api=api)
    source.open()

    read_result: list[np.ndarray | None] = []

    def reader() -> None:
        read_result.append(source.read())

    worker = threading.Thread(target=reader)
    worker.start()
    worker.join(timeout=2.0)
    source.close()

    assert len(read_result) == 1
    assert read_result[0] is not None

    all_tids = {tid for tids in api.thread_ids.values() for tid in tids}
    assert len(all_tids) == 1
    assert threading.get_ident() not in all_tids


def test_canon_edsdk_source_handles_evf_warmup_notready() -> None:
    api = FakeEdsdkApi(notready_reads=3)
    source = CanonEdsdkSource(320, 180, api=api)
    source.open()
    try:
        assert source.read() is None
        assert source.read() is None
        assert source.read() is None
        frame = source.read()
        assert frame is not None
        assert frame.shape == (180, 320, 3)
        assert api.pump_calls >= 4
    finally:
        source.close()


def test_format_edsdk_error_known_codes() -> None:
    assert "EDS_ERR_INTERNAL_ERROR" in format_edsdk_error(0x00000002)
    assert "EDS_ERR_DEVICE_BUSY" in format_edsdk_error(0x00000081)
    assert "EDS_ERR_COMM_PORT_IS_IN_USE" in format_edsdk_error(0x000000C0)
    assert "EDS_ERR_OBJECT_NOTREADY" in format_edsdk_error(0x0000A102)


def test_canon_service_manager_detect_release_and_restore() -> None:
    state = {"running": True, "auto": True, "procs": {"EWCService.exe", "EWCProxy.exe"}}
    elevated_scripts: list[str] = []

    def fake_query(name: str) -> tuple[bool, bool]:
        if name == "EWCService.exe":
            return (state["running"], state["auto"])
        return (False, False)

    def fake_procs() -> set[str]:
        return set(state["procs"])

    def fake_elevated(script: str) -> tuple[bool, str]:
        elevated_scripts.append(script)
        if "Stop-Service" in script:
            state["running"] = False
            state["auto"] = False
            state["procs"] = set()
        elif "Start-Service" in script:
            state["running"] = True
            state["procs"] = {"EWCService.exe"}
        return (True, "")

    manager = CanonServiceManager(
        query_service_fn=fake_query,
        list_processes_fn=fake_procs,
        run_elevated_fn=fake_elevated,
    )

    initial = manager.detect()
    assert initial.has_conflict
    assert "EWCService.exe" in initial.summary
    assert "EWCProxy.exe" in initial.summary

    ok, msg = manager.release_camera(set_manual=True)
    assert ok
    assert "Manual" in msg
    assert any("start= demand" in s for s in elevated_scripts)
    assert not manager.detect().has_conflict

    ok_restore, _ = manager.restore_webcam_utility(set_auto=False)
    assert ok_restore
    assert any("Start-Service" in s for s in elevated_scripts)

    cancel_mgr = CanonServiceManager(
        query_service_fn=lambda _n: (True, True),
        list_processes_fn=lambda: {"EWCService.exe"},
        run_elevated_fn=lambda _s: (False, "Operación cancelada en el diálogo de permisos (UAC)."),
    )
    ok_cancel, msg_cancel = cancel_mgr.release_camera(set_manual=True)
    assert not ok_cancel
    assert "UAC" in msg_cancel
