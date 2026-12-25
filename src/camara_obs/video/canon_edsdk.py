"""Captura opcional de Live View EVF directa para Canon EOS R100 vía EDSDK.dll."""

from __future__ import annotations

import ctypes
import logging
import os
import queue
import sys
import threading
import time
from ctypes import POINTER, Structure, byref, c_char, c_int32, c_uint32, c_uint64, c_void_p
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)

EDS_ERR_OK = 0x00000000
EDS_ERR_INTERNAL_ERROR = 0x00000002
EDS_ERR_DEVICE_BUSY = 0x00000081
EDS_ERR_COMM_PORT_IS_IN_USE = 0x000000C0
EDS_ERR_COMM_DISCONNECTED = 0x000000C1
EDS_ERR_SESSION_ALREADY_OPEN = 0x00002003
EDS_ERR_OBJECT_NOTREADY = 0x0000A102

EDS_PROP_ID_EVF_OUTPUT_DEVICE = 0x00000500
EDS_PROP_ID_EVF_MODE = 0x00000501
EDS_EVF_OUTPUT_DEVICE_TFT = 0x00000001
EDS_EVF_OUTPUT_DEVICE_PC = 0x00000002
EDS_CAMERA_COMMAND_EXTEND_SHUTDOWN_TIMER = 0x00000001

_COINIT_APARTMENTTHREADED = 0x2
_S_OK = 0
_S_FALSE = 1
_SHUTDOWN_TIMER_INTERVAL_S = 30.0
_LIVE_VIEW_RETRY_ATTEMPTS = 5
_LIVE_VIEW_RETRY_DELAY_S = 0.1

_EDSDK_ERROR_NAMES: dict[int, tuple[str, str]] = {
    EDS_ERR_OK: ("EDS_ERR_OK", "Sin error."),
    EDS_ERR_INTERNAL_ERROR: (
        "EDS_ERR_INTERNAL_ERROR",
        "Error interno del SDK; suele indicar que EWCService/EOS Utility ocupa la cámara.",
    ),
    EDS_ERR_DEVICE_BUSY: (
        "EDS_ERR_DEVICE_BUSY",
        "La cámara está ocupada por otro proceso o cambiando de modo.",
    ),
    EDS_ERR_COMM_PORT_IS_IN_USE: (
        "EDS_ERR_COMM_PORT_IS_IN_USE",
        "El puerto USB de la cámara ya está en uso por otra aplicación.",
    ),
    EDS_ERR_COMM_DISCONNECTED: (
        "EDS_ERR_COMM_DISCONNECTED",
        "Se perdió la conexión USB con la cámara.",
    ),
    EDS_ERR_SESSION_ALREADY_OPEN: (
        "EDS_ERR_SESSION_ALREADY_OPEN",
        "La sesión con la cámara ya estaba abierta.",
    ),
    EDS_ERR_OBJECT_NOTREADY: (
        "EDS_ERR_OBJECT_NOTREADY",
        "El fotograma EVF aún no está listo.",
    ),
}

DEFAULT_EDSDK_PATHS: tuple[Path, ...] = (
    Path(r"C:\Program Files\Canon\EOS Webcam Utility Pro\EDSDK.dll"),
)


def format_edsdk_error(err: int) -> str:
    """Convierte un código numérico EDSDK en un mensaje legible con nombre simbólico."""
    code = int(err) & 0xFFFFFFFF
    entry = _EDSDK_ERROR_NAMES.get(code)
    if entry is None:
        return f"0x{code:08X}"
    name, description = entry
    return f"0x{code:08X} ({name}): {description}"


class CanonEdsdkError(RuntimeError):
    """Error al inicializar o capturar Live View con Canon EDSDK."""

    def __init__(
        self,
        message: str,
        *,
        error_code: int | None = None,
        likely_busy: bool = False,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.likely_busy = likely_busy


class EdsDeviceInfo(Structure):
    """Estructura EdsDeviceInfo del SDK oficial de Canon."""

    _fields_ = [
        ("szPortName", c_char * 256),
        ("szDeviceDescription", c_char * 256),
        ("deviceSubType", c_uint32),
        ("reserved", c_uint32),
    ]


def find_edsdk_dll(custom_path: str = "") -> Path | None:
    """Localiza EDSDK.dll usando la ruta personalizada o las rutas estándar de Canon."""
    if custom_path.strip():
        candidate = Path(custom_path.strip())
        if candidate.is_file():
            return candidate
    for path in DEFAULT_EDSDK_PATHS:
        if path.is_file():
            return path
    return None


def _co_initialize_sta() -> bool:
    """Inicializa COM en modo STA en Windows y devuelve si requiere CoUninitialize."""
    if sys.platform != "win32":
        return False
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = [c_void_p, c_uint32]
    ole32.CoInitializeEx.restype = c_int32
    hr = int(ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED))
    return hr in (_S_OK, _S_FALSE)


def _co_uninitialize() -> None:
    """Libera COM en el hilo actual."""
    if sys.platform != "win32":
        return
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    ole32.CoUninitialize()


class EdsdkApi(Protocol):
    """Interfaz mínima de EDSDK inyectable para pruebas unitarias."""

    def initialize(self) -> None: ...
    def terminate(self) -> None: ...
    def open_first_camera(self) -> Any: ...
    def close_camera(self, camera_ref: Any) -> None: ...
    def enable_pc_live_view(self, camera_ref: Any) -> None: ...
    def download_evf_jpeg(self, camera_ref: Any) -> bytes | None: ...


class CtypesEdsdkApi:
    """Enlace ctypes directo contra EDSDK.dll en Windows x64."""

    def __init__(self, dll_path: Path | None = None, *, lib: Any | None = None) -> None:
        self._dll_path = dll_path
        self._dll_dir_handle: Any = None
        if lib is not None:
            self._lib = lib
        else:
            if dll_path is None:
                msg = "Se requiere dll_path o lib para inicializar CtypesEdsdkApi."
                raise ValueError(msg)
            if hasattr(os, "add_dll_directory"):
                self._dll_dir_handle = os.add_dll_directory(str(dll_path.parent))
            self._lib = ctypes.WinDLL(str(dll_path))
        self._bind_signatures()

    def _bind_signatures(self) -> None:
        lib = self._lib
        lib.EdsInitializeSDK.argtypes = []
        lib.EdsInitializeSDK.restype = c_uint32

        lib.EdsTerminateSDK.argtypes = []
        lib.EdsTerminateSDK.restype = c_uint32

        lib.EdsGetEvent.argtypes = []
        lib.EdsGetEvent.restype = c_uint32

        lib.EdsGetCameraList.argtypes = [POINTER(c_void_p)]
        lib.EdsGetCameraList.restype = c_uint32

        lib.EdsGetChildCount.argtypes = [c_void_p, POINTER(c_uint32)]
        lib.EdsGetChildCount.restype = c_uint32

        lib.EdsGetChildAtIndex.argtypes = [c_void_p, c_int32, POINTER(c_void_p)]
        lib.EdsGetChildAtIndex.restype = c_uint32

        lib.EdsGetDeviceInfo.argtypes = [c_void_p, POINTER(EdsDeviceInfo)]
        lib.EdsGetDeviceInfo.restype = c_uint32

        lib.EdsOpenSession.argtypes = [c_void_p]
        lib.EdsOpenSession.restype = c_uint32

        lib.EdsCloseSession.argtypes = [c_void_p]
        lib.EdsCloseSession.restype = c_uint32

        lib.EdsGetPropertyData.argtypes = [c_void_p, c_uint32, c_int32, c_uint32, c_void_p]
        lib.EdsGetPropertyData.restype = c_uint32

        lib.EdsSetPropertyData.argtypes = [c_void_p, c_uint32, c_int32, c_uint32, c_void_p]
        lib.EdsSetPropertyData.restype = c_uint32

        lib.EdsSendCommand.argtypes = [c_void_p, c_uint32, c_int32]
        lib.EdsSendCommand.restype = c_uint32

        # En EDSDK v13+ (64-bit) los tamaños de stream son EdsUInt64.
        lib.EdsCreateMemoryStream.argtypes = [c_uint64, POINTER(c_void_p)]
        lib.EdsCreateMemoryStream.restype = c_uint32

        lib.EdsCreateEvfImageRef.argtypes = [c_void_p, POINTER(c_void_p)]
        lib.EdsCreateEvfImageRef.restype = c_uint32

        lib.EdsDownloadEvfImage.argtypes = [c_void_p, c_void_p]
        lib.EdsDownloadEvfImage.restype = c_uint32

        lib.EdsGetPointer.argtypes = [c_void_p, POINTER(c_void_p)]
        lib.EdsGetPointer.restype = c_uint32

        lib.EdsGetLength.argtypes = [c_void_p, POINTER(c_uint64)]
        lib.EdsGetLength.restype = c_uint32

        lib.EdsRelease.argtypes = [c_void_p]
        lib.EdsRelease.restype = c_uint32

    def _release(self, ref: c_void_p) -> None:
        if ref.value:
            self._lib.EdsRelease(ref)

    def pump_events(self) -> None:
        self._lib.EdsGetEvent()

    def initialize(self) -> None:
        err = int(self._lib.EdsInitializeSDK())
        if err != EDS_ERR_OK:
            msg = f"No se pudo inicializar Canon EDSDK ({format_edsdk_error(err)})."
            raise CanonEdsdkError(msg, error_code=err)

    def terminate(self) -> None:
        self._lib.EdsTerminateSDK()

    def get_camera_name(self, camera_ref: Any) -> str:
        if not isinstance(camera_ref, c_void_p) or not camera_ref.value:
            return "Canon EOS"
        info = EdsDeviceInfo()
        err = int(self._lib.EdsGetDeviceInfo(camera_ref, byref(info)))
        if err != EDS_ERR_OK:
            return "Canon EOS"
        decoded = info.szDeviceDescription.decode("utf-8", errors="replace").strip()
        return decoded or "Canon EOS"

    def open_first_camera(self) -> c_void_p:
        camera_list = c_void_p()
        err = int(self._lib.EdsGetCameraList(byref(camera_list)))
        if err != EDS_ERR_OK:
            msg = f"No se pudo obtener la lista de cámaras Canon ({format_edsdk_error(err)})."
            raise CanonEdsdkError(msg, error_code=err)

        try:
            count = c_uint32(0)
            err = int(self._lib.EdsGetChildCount(camera_list, byref(count)))
            if err != EDS_ERR_OK or count.value == 0:
                msg = (
                    "No se detectó ninguna cámara Canon EOS por USB. "
                    "Verifica que la EOS R100 esté encendida y libera "
                    "EWCService.exe / EOS Webcam Utility Pro si ocupa la conexión."
                )
                raise CanonEdsdkError(msg, error_code=err if err != EDS_ERR_OK else None)

            cam_ref = c_void_p()
            err = int(self._lib.EdsGetChildAtIndex(camera_list, 0, byref(cam_ref)))
            if err != EDS_ERR_OK:
                msg = f"No se pudo seleccionar la cámara Canon ({format_edsdk_error(err)})."
                raise CanonEdsdkError(msg, error_code=err)
        finally:
            self._release(camera_list)

        err = int(self._lib.EdsOpenSession(cam_ref))
        if err in (EDS_ERR_DEVICE_BUSY, EDS_ERR_INTERNAL_ERROR):
            self.pump_events()
            time.sleep(0.25)
            err = int(self._lib.EdsOpenSession(cam_ref))

        if err != EDS_ERR_OK:
            self._release(cam_ref)
            likely_busy = err in (
                EDS_ERR_INTERNAL_ERROR,
                EDS_ERR_DEVICE_BUSY,
                EDS_ERR_COMM_PORT_IS_IN_USE,
                EDS_ERR_SESSION_ALREADY_OPEN,
            )
            msg = (
                f"No se pudo abrir sesión con la Canon EOS ({format_edsdk_error(err)}). "
                "Detén EWCService.exe / 'EOS Webcam Utility Pro' o 'EOS Utility' "
                "para liberar el USB."
            )
            raise CanonEdsdkError(msg, error_code=err, likely_busy=likely_busy)
        return cam_ref

    def _set_property_u32_with_retry(self, camera_ref: Any, prop_id: int, value: int) -> int:
        data = c_uint32(value)
        last_err = EDS_ERR_OK
        for attempt in range(_LIVE_VIEW_RETRY_ATTEMPTS):
            last_err = int(
                self._lib.EdsSetPropertyData(
                    camera_ref,
                    prop_id,
                    0,
                    ctypes.sizeof(data),
                    byref(data),
                )
            )
            if last_err == EDS_ERR_OK:
                return EDS_ERR_OK
            if last_err != EDS_ERR_DEVICE_BUSY:
                return last_err
            self.pump_events()
            if attempt + 1 < _LIVE_VIEW_RETRY_ATTEMPTS:
                time.sleep(_LIVE_VIEW_RETRY_DELAY_S)
        return last_err

    def enable_pc_live_view(self, camera_ref: Any) -> None:
        self.pump_events()

        evf_mode = c_uint32(0)
        get_err = int(
            self._lib.EdsGetPropertyData(
                camera_ref,
                EDS_PROP_ID_EVF_MODE,
                0,
                ctypes.sizeof(evf_mode),
                byref(evf_mode),
            )
        )
        # Solo habilitar EVF_MODE si está apagado (0); algunas cámaras EOS R (p. ej. R100)
        # reportan 2 en modo de video/EVF activo y rechazan escribir 1 con DEVICE_BUSY.
        if get_err == EDS_ERR_OK and evf_mode.value == 0:
            mode_err = self._set_property_u32_with_retry(camera_ref, EDS_PROP_ID_EVF_MODE, 1)
            if mode_err != EDS_ERR_OK:
                logger.debug(
                    "No se pudo cambiar EVF_MODE de 0 a 1 (%s); se intentará EVF_OUTPUT_DEVICE=PC.",
                    format_edsdk_error(mode_err),
                )

        err = self._set_property_u32_with_retry(
            camera_ref,
            EDS_PROP_ID_EVF_OUTPUT_DEVICE,
            EDS_EVF_OUTPUT_DEVICE_PC,
        )
        if err != EDS_ERR_OK:
            msg = (
                "No se pudo activar Live View hacia PC en la Canon EOS "
                f"({format_edsdk_error(err)})."
            )
            raise CanonEdsdkError(
                msg,
                error_code=err,
                likely_busy=(err == EDS_ERR_DEVICE_BUSY),
            )
        self.pump_events()

    def disable_pc_live_view(self, camera_ref: Any) -> None:
        if not isinstance(camera_ref, c_void_p) or not camera_ref.value:
            return
        device = c_uint32(0)
        get_err = int(
            self._lib.EdsGetPropertyData(
                camera_ref,
                EDS_PROP_ID_EVF_OUTPUT_DEVICE,
                0,
                ctypes.sizeof(device),
                byref(device),
            )
        )
        new_device = (device.value & ~EDS_EVF_OUTPUT_DEVICE_PC) if get_err == EDS_ERR_OK else 0
        self._set_property_u32_with_retry(camera_ref, EDS_PROP_ID_EVF_OUTPUT_DEVICE, new_device)
        self.pump_events()

    def extend_shutdown_timer(self, camera_ref: Any) -> None:
        if isinstance(camera_ref, c_void_p) and camera_ref.value:
            self._lib.EdsSendCommand(camera_ref, EDS_CAMERA_COMMAND_EXTEND_SHUTDOWN_TIMER, 0)

    def close_camera(self, camera_ref: Any) -> None:
        if isinstance(camera_ref, c_void_p) and camera_ref.value:
            try:
                self.disable_pc_live_view(camera_ref)
            except Exception:
                logger.debug("No se pudo desactivar EVF PC antes de cerrar sesión.", exc_info=True)
            self._lib.EdsCloseSession(camera_ref)
            self._release(camera_ref)

    def download_evf_jpeg(self, camera_ref: Any) -> bytes | None:
        self.pump_events()
        stream_ref = c_void_p()
        evf_ref = c_void_p()
        err = int(self._lib.EdsCreateMemoryStream(0, byref(stream_ref)))
        if err != EDS_ERR_OK:
            return None

        try:
            err = int(self._lib.EdsCreateEvfImageRef(stream_ref, byref(evf_ref)))
            if err != EDS_ERR_OK:
                return None

            err = int(self._lib.EdsDownloadEvfImage(camera_ref, evf_ref))
            if err in (EDS_ERR_OBJECT_NOTREADY, EDS_ERR_DEVICE_BUSY):
                return None
            if err == EDS_ERR_COMM_DISCONNECTED:
                msg = (
                    "Se desconectó la cámara Canon EOS durante Live View "
                    f"({format_edsdk_error(err)})."
                )
                raise CanonEdsdkError(msg, error_code=err)
            if err != EDS_ERR_OK:
                return None

            data_ptr = c_void_p()
            length = c_uint64(0)
            if int(self._lib.EdsGetPointer(stream_ref, byref(data_ptr))) != EDS_ERR_OK:
                return None
            if int(self._lib.EdsGetLength(stream_ref, byref(length))) != EDS_ERR_OK:
                return None
            if length.value == 0 or not data_ptr.value:
                return None
            return ctypes.string_at(data_ptr.value, int(length.value))
        finally:
            self._release(evf_ref)
            self._release(stream_ref)


class CanonEdsdkSource:
    """Fuente FrameSource para Live View Canon EOS con actor STA en hilo único."""

    def __init__(
        self,
        width: int,
        height: int,
        *,
        custom_dll_path: str = "",
        api: EdsdkApi | None = None,
        warmup_timeout_s: float = 6.0,
    ) -> None:
        self._width = width
        self._height = height
        self._custom_dll_path = custom_dll_path
        self._api = api
        self._camera_ref: Any = None
        self._initialized = False
        self._warmup_timeout_s = max(0.0, float(warmup_timeout_s))
        self._camera_name = "Canon EOS"
        self._last_keepalive = 0.0

        self._cmd_queue: queue.Queue[tuple[str, queue.Queue[tuple[Any, BaseException | None]]]] = (
            queue.Queue()
        )
        self._worker_thread: threading.Thread | None = None

    @property
    def actual_size(self) -> tuple[int, int]:
        return (self._width, self._height)

    @property
    def warmup_timeout_s(self) -> float:
        return self._warmup_timeout_s

    @property
    def camera_name(self) -> str:
        return self._camera_name

    def _start_worker_if_needed(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        self._worker_thread = threading.Thread(
            target=self._sta_worker_loop,
            name="camara-obs-edsdk-sta",
            daemon=True,
        )
        self._worker_thread.start()

    def _dispatch(self, cmd: str) -> Any:
        thread = self._worker_thread
        if thread is None or not thread.is_alive():
            return None
        reply_q: queue.Queue[tuple[Any, BaseException | None]] = queue.Queue(maxsize=1)
        self._cmd_queue.put((cmd, reply_q))
        while True:
            try:
                result, exc = reply_q.get(timeout=0.05)
                break
            except queue.Empty:
                if not thread.is_alive():
                    return None
        if exc is not None:
            raise exc
        return result

    def _open_impl(self) -> None:
        if self._api is None:
            dll_path = find_edsdk_dll(self._custom_dll_path)
            if dll_path is None:
                msg = (
                    "No se encontró EDSDK.dll. Instala Canon EOS Webcam Utility Pro o "
                    "indica la ruta de EDSDK.dll en la configuración."
                )
                raise CanonEdsdkError(msg)
            self._api = CtypesEdsdkApi(dll_path)
            logger.info("Usando Canon EDSDK desde: %s", dll_path)

        self._api.initialize()
        self._initialized = True
        try:
            self._camera_ref = self._api.open_first_camera()
            get_name = getattr(self._api, "get_camera_name", None)
            if callable(get_name):
                self._camera_name = str(get_name(self._camera_ref) or "Canon EOS")
            self._api.enable_pc_live_view(self._camera_ref)
            self._last_keepalive = time.monotonic()
        except Exception:
            self._close_impl()
            raise

    def _read_impl(self) -> NDArray[np.uint8] | None:
        if self._api is None or self._camera_ref is None:
            return None

        now = time.monotonic()
        if now - self._last_keepalive >= _SHUTDOWN_TIMER_INTERVAL_S:
            extend_fn = getattr(self._api, "extend_shutdown_timer", None)
            if callable(extend_fn):
                extend_fn(self._camera_ref)
            self._last_keepalive = now

        pump_fn = getattr(self._api, "pump_events", None)
        if callable(pump_fn):
            pump_fn()

        jpeg_bytes = self._api.download_evf_jpeg(self._camera_ref)
        if not jpeg_bytes:
            return None
        buffer = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        if frame is None:
            return None
        arr = np.asarray(frame, dtype=np.uint8)
        if arr.shape[1] != self._width or arr.shape[0] != self._height:
            arr = np.asarray(
                cv2.resize(arr, (self._width, self._height), interpolation=cv2.INTER_LINEAR),
                dtype=np.uint8,
            )
        return arr

    def _close_impl(self) -> None:
        if self._api is None:
            return
        try:
            if self._camera_ref is not None:
                self._api.close_camera(self._camera_ref)
                self._camera_ref = None
        finally:
            if self._initialized:
                self._api.terminate()
                self._initialized = False

    def _sta_worker_loop(self) -> None:
        com_initialized = _co_initialize_sta()
        try:
            while True:
                cmd, reply_q = self._cmd_queue.get()
                if cmd == "open":
                    try:
                        self._open_impl()
                        reply_q.put((None, None))
                    except BaseException as exc:
                        reply_q.put((None, exc))
                        break
                elif cmd == "read":
                    try:
                        frame = self._read_impl()
                        reply_q.put((frame, None))
                    except BaseException as exc:
                        reply_q.put((None, exc))
                elif cmd == "close":
                    try:
                        self._close_impl()
                        reply_q.put((None, None))
                    except BaseException as exc:
                        reply_q.put((None, exc))
                    break
        finally:
            if com_initialized:
                _co_uninitialize()

    def open(self) -> None:
        self._start_worker_if_needed()
        try:
            self._dispatch("open")
        except BaseException:
            self.close()
            raise

    def read(self) -> NDArray[np.uint8] | None:
        if self._worker_thread is None or not self._worker_thread.is_alive():
            return None
        result = self._dispatch("read")
        if result is None:
            return None
        return np.asarray(result, dtype=np.uint8)

    def close(self) -> None:
        thread = self._worker_thread
        if thread is not None and thread.is_alive():
            try:
                self._dispatch("close")
            finally:
                thread.join(timeout=3.0)
        self._worker_thread = None
