"""Detección y gestión de servicios/procesos de Canon que bloquean EDSDK."""

from __future__ import annotations

import ctypes
import sys
import time
from collections.abc import Callable
from ctypes import POINTER, Structure, byref, c_uint32, c_void_p, c_wchar, c_wchar_p
from dataclasses import dataclass

CANON_BLOCKING_SERVICES: tuple[str, ...] = (
    "EWCService.exe",
    "EWCPairingService.exe",
)

CANON_BLOCKING_PROCESSES: tuple[str, ...] = (
    "EWCService.exe",
    "EWCProxy.exe",
    "EWCPairingService.exe",
    "EWCUPNPSV.exe",
    "EOS Utility.exe",
    "EOS Utility 3.exe",
    "EOSWebcamUtilityPro.exe",
)

_PROCESS_NAMES_TO_STOP: tuple[str, ...] = (
    "EWCProxy",
    "EWCUPNPSV",
    "EOS Utility",
    "EOS Utility 3",
    "EOSWebcamUtilityPro",
)

_SC_MANAGER_CONNECT = 0x0001
_SERVICE_QUERY_CONFIG = 0x0001
_SERVICE_QUERY_STATUS = 0x0004
_SERVICE_START_PENDING = 0x0002
_SERVICE_RUNNING = 0x0004
_SERVICE_AUTO_START = 0x0002

_TH32CS_SNAPPROCESS = 0x00000002
_INVALID_HANDLE_VALUE = c_void_p(-1).value
_SEE_MASK_NOCLOSEPROCESS = 0x00000040
_SW_HIDE = 0
_WAIT_OBJECT_0 = 0x00000000
_ERROR_CANCELLED = 1223


@dataclass(frozen=True, slots=True)
class CanonConflictStatus:
    """Estado actual de servicios y procesos Canon que pueden ocupar el USB."""

    running_services: tuple[str, ...] = ()
    auto_start_services: tuple[str, ...] = ()
    blocking_processes: tuple[str, ...] = ()

    @property
    def has_conflict(self) -> bool:
        return bool(self.running_services or self.blocking_processes)

    @property
    def summary(self) -> str:
        items: list[str] = []
        seen: set[str] = set()
        for name in (*self.running_services, *self.blocking_processes):
            key = name.lower()
            if key not in seen:
                seen.add(key)
                items.append(name)
        if not items:
            return "Sin conflictos detectados."
        return f"Servicios/procesos activos: {', '.join(items)}"


class _ServiceStatus(Structure):
    _fields_ = [
        ("dwServiceType", c_uint32),
        ("dwCurrentState", c_uint32),
        ("dwControlsAccepted", c_uint32),
        ("dwWin32ExitCode", c_uint32),
        ("dwServiceSpecificExitCode", c_uint32),
        ("dwCheckPoint", c_uint32),
        ("dwWaitHint", c_uint32),
    ]


class _QueryServiceConfigW(Structure):
    _fields_ = [
        ("dwServiceType", c_uint32),
        ("dwStartType", c_uint32),
        ("dwErrorControl", c_uint32),
        ("lpBinaryPathName", c_wchar_p),
        ("lpLoadOrderGroup", c_wchar_p),
        ("dwTagId", c_uint32),
        ("lpDependencies", c_wchar_p),
        ("lpServiceStartName", c_wchar_p),
        ("lpDisplayName", c_wchar_p),
    ]


class _ProcessEntry32W(Structure):
    _fields_ = [
        ("dwSize", c_uint32),
        ("cntUsage", c_uint32),
        ("th32ProcessID", c_uint32),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", c_uint32),
        ("cntThreads", c_uint32),
        ("th32ParentProcessID", c_uint32),
        ("pcPriClassBase", ctypes.c_int32),
        ("dwFlags", c_uint32),
        ("szExeFile", c_wchar * 260),
    ]


class _ShellExecuteInfoW(Structure):
    _fields_ = [
        ("cbSize", c_uint32),
        ("fMask", c_uint32),
        ("hwnd", c_void_p),
        ("lpVerb", c_wchar_p),
        ("lpFile", c_wchar_p),
        ("lpParameters", c_wchar_p),
        ("lpDirectory", c_wchar_p),
        ("nShow", ctypes.c_int32),
        ("hInstApp", c_void_p),
        ("lpIDList", c_void_p),
        ("lpClass", c_wchar_p),
        ("hkeyClass", c_void_p),
        ("dwHotKey", c_uint32),
        ("hIconOrMonitor", c_void_p),
        ("hProcess", c_void_p),
    ]


def _query_windows_service(service_name: str) -> tuple[bool, bool]:
    """Consulta si un servicio de Windows está corriendo y si tiene inicio automático."""
    if sys.platform != "win32":
        return (False, False)

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.OpenSCManagerW.argtypes = [c_wchar_p, c_wchar_p, c_uint32]
    advapi32.OpenSCManagerW.restype = c_void_p
    advapi32.OpenServiceW.argtypes = [c_void_p, c_wchar_p, c_uint32]
    advapi32.OpenServiceW.restype = c_void_p
    advapi32.QueryServiceStatus.argtypes = [c_void_p, POINTER(_ServiceStatus)]
    advapi32.QueryServiceStatus.restype = ctypes.c_int32
    advapi32.QueryServiceConfigW.argtypes = [c_void_p, c_void_p, c_uint32, POINTER(c_uint32)]
    advapi32.QueryServiceConfigW.restype = ctypes.c_int32
    advapi32.CloseServiceHandle.argtypes = [c_void_p]
    advapi32.CloseServiceHandle.restype = ctypes.c_int32

    scm = advapi32.OpenSCManagerW(None, None, _SC_MANAGER_CONNECT)
    if not scm:
        return (False, False)

    service = None
    try:
        service = advapi32.OpenServiceW(
            scm,
            service_name,
            _SERVICE_QUERY_STATUS | _SERVICE_QUERY_CONFIG,
        )
        if not service:
            return (False, False)

        status = _ServiceStatus()
        is_running = False
        if advapi32.QueryServiceStatus(service, byref(status)):
            is_running = status.dwCurrentState in (_SERVICE_RUNNING, _SERVICE_START_PENDING)

        is_auto = False
        bytes_needed = c_uint32(0)
        advapi32.QueryServiceConfigW(service, None, 0, byref(bytes_needed))
        if bytes_needed.value > 0:
            buf = ctypes.create_string_buffer(bytes_needed.value)
            if advapi32.QueryServiceConfigW(
                service,
                buf,
                bytes_needed.value,
                byref(bytes_needed),
            ):
                cfg = ctypes.cast(buf, POINTER(_QueryServiceConfigW)).contents
                is_auto = cfg.dwStartType == _SERVICE_AUTO_START

        return (is_running, is_auto)
    finally:
        if service:
            advapi32.CloseServiceHandle(service)
        advapi32.CloseServiceHandle(scm)


def _list_running_process_names() -> set[str]:
    """Enumera los nombres de ejecutables activos usando CreateToolhelp32Snapshot."""
    if sys.platform != "win32":
        return set()

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [c_uint32, c_uint32]
    kernel32.CreateToolhelp32Snapshot.restype = c_void_p
    kernel32.Process32FirstW.argtypes = [c_void_p, POINTER(_ProcessEntry32W)]
    kernel32.Process32FirstW.restype = ctypes.c_int32
    kernel32.Process32NextW.argtypes = [c_void_p, POINTER(_ProcessEntry32W)]
    kernel32.Process32NextW.restype = ctypes.c_int32
    kernel32.CloseHandle.argtypes = [c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int32

    snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == _INVALID_HANDLE_VALUE:
        return set()

    names: set[str] = set()
    try:
        entry = _ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(_ProcessEntry32W)
        if kernel32.Process32FirstW(snapshot, byref(entry)):
            while True:
                if entry.szExeFile:
                    names.add(entry.szExeFile)
                if not kernel32.Process32NextW(snapshot, byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)
    return names


def _run_elevated_powershell(script: str, timeout_ms: int = 30000) -> tuple[bool, str]:
    """Ejecuta un comando PowerShell con elevación UAC estándar de Windows."""
    if sys.platform != "win32":
        return (False, "La gestión de servicios Canon solo está disponible en Windows.")

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [POINTER(_ShellExecuteInfoW)]
    shell32.ShellExecuteExW.restype = ctypes.c_int32
    kernel32.WaitForSingleObject.argtypes = [c_void_p, c_uint32]
    kernel32.WaitForSingleObject.restype = c_uint32
    kernel32.GetExitCodeProcess.argtypes = [c_void_p, POINTER(c_uint32)]
    kernel32.GetExitCodeProcess.restype = ctypes.c_int32
    kernel32.CloseHandle.argtypes = [c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int32

    escaped = script.replace('"', '`"')
    params = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "{escaped}"'

    sei = _ShellExecuteInfoW()
    sei.cbSize = ctypes.sizeof(_ShellExecuteInfoW)
    sei.fMask = _SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb = "runas"
    sei.lpFile = "powershell.exe"
    sei.lpParameters = params
    sei.nShow = _SW_HIDE

    if not shell32.ShellExecuteExW(byref(sei)):
        err = ctypes.get_last_error()
        if err == _ERROR_CANCELLED:
            return (False, "Operación cancelada en el diálogo de permisos (UAC).")
        return (False, f"No se pudo solicitar elevación UAC (error Win32 {err}).")

    h_process = sei.hProcess
    if not h_process:
        return (True, "Comando elevado enviado.")

    try:
        wait_res = kernel32.WaitForSingleObject(h_process, timeout_ms)
        if wait_res != _WAIT_OBJECT_0:
            return (False, "Tiempo de espera agotado ejecutando la operación elevada.")

        exit_code = c_uint32(0)
        if not kernel32.GetExitCodeProcess(h_process, byref(exit_code)):
            return (False, "No se pudo verificar el resultado del comando elevado.")
        if exit_code.value != 0:
            return (
                False,
                f"El comando elevado terminó con código de salida {exit_code.value}.",
            )
        return (True, "")
    finally:
        kernel32.CloseHandle(h_process)


QueryServiceFn = Callable[[str], tuple[bool, bool]]
ListProcessesFn = Callable[[], set[str]]
RunElevatedFn = Callable[[str], tuple[bool, str]]


class CanonServiceManager:
    """Detecta, libera y restaura los servicios de EOS Webcam Utility Pro."""

    def __init__(
        self,
        *,
        query_service_fn: QueryServiceFn | None = None,
        list_processes_fn: ListProcessesFn | None = None,
        run_elevated_fn: RunElevatedFn | None = None,
    ) -> None:
        self._query_service = (
            query_service_fn if query_service_fn is not None else _query_windows_service
        )
        self._list_processes = (
            list_processes_fn if list_processes_fn is not None else _list_running_process_names
        )
        self._run_elevated = (
            run_elevated_fn if run_elevated_fn is not None else _run_elevated_powershell
        )

    def detect(self) -> CanonConflictStatus:
        """Inspecciona servicios y procesos Canon que puedan bloquear EDSDK."""
        running_services: list[str] = []
        auto_services: list[str] = []
        for service in CANON_BLOCKING_SERVICES:
            is_running, is_auto = self._query_service(service)
            if is_running:
                running_services.append(service)
            if is_auto:
                auto_services.append(service)

        running_procs_lower = {name.lower() for name in self._list_processes()}
        blocking_procs = [
            proc for proc in CANON_BLOCKING_PROCESSES if proc.lower() in running_procs_lower
        ]

        return CanonConflictStatus(
            running_services=tuple(running_services),
            auto_start_services=tuple(auto_services),
            blocking_processes=tuple(blocking_procs),
        )

    def release_camera(self, *, set_manual: bool = True) -> tuple[bool, str]:
        """Detiene servicios/procesos de Canon y opcionalmente los pasa a inicio Manual."""
        status = self.detect()
        if not status.has_conflict and (not set_manual or not status.auto_start_services):
            return (True, "La cámara Canon ya está libre para EDSDK.")

        commands: list[str] = []
        if set_manual:
            for service in CANON_BLOCKING_SERVICES:
                commands.append(f"sc.exe config {service} start= demand | Out-Null")

        service_list = ",".join(f"'{name}'" for name in CANON_BLOCKING_SERVICES)
        proc_list = ",".join(f"'{name}'" for name in _PROCESS_NAMES_TO_STOP)
        commands.append(
            f"Stop-Service -Name {service_list} -Force -ErrorAction SilentlyContinue"
        )
        commands.append(
            f"Stop-Process -Name {proc_list} -Force -ErrorAction SilentlyContinue"
        )
        commands.append(
            "$deadline = (Get-Date).AddSeconds(3); "
            "while ((Get-Date) -lt $deadline) { "
            "$busy = Get-Process -Name 'EWCService','EWCProxy' -ErrorAction SilentlyContinue; "
            "if (-not $busy) { break }; "
            "Start-Sleep -Milliseconds 150 "
            "}"
        )

        ok, err_msg = self._run_elevated("; ".join(commands))
        if not ok:
            return (False, err_msg)

        deadline = time.monotonic() + 1.5
        after = self.detect()
        while after.has_conflict and time.monotonic() < deadline:
            time.sleep(0.1)
            after = self.detect()

        if after.has_conflict:
            return (
                False,
                f"Aún quedan procesos bloqueando la cámara Canon. {after.summary}",
            )

        suffix = " (inicio configurado en Manual)" if set_manual else ""
        return (True, f"Cámara Canon liberada para EDSDK{suffix}.")

    def restore_webcam_utility(self, *, set_auto: bool = False) -> tuple[bool, str]:
        """Reactiva los servicios de EOS Webcam Utility Pro cuando se necesiten."""
        commands: list[str] = []
        if set_auto:
            for service in CANON_BLOCKING_SERVICES:
                commands.append(f"sc.exe config {service} start= auto | Out-Null")

        service_list = ",".join(f"'{name}'" for name in CANON_BLOCKING_SERVICES)
        commands.append(f"Start-Service -Name {service_list} -ErrorAction SilentlyContinue")

        ok, err_msg = self._run_elevated("; ".join(commands))
        if not ok:
            return (False, err_msg)

        mode_note = " (inicio Automático)" if set_auto else " (inicio Manual)"
        return (True, f"Servicios de EOS Webcam Utility Pro iniciados{mode_note}.")
