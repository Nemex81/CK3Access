# -*- coding: UTF-8 -*-
"""Win32 ctypes process attachment and ReadProcessMemory backend for CK3."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from typing import Any

__all__ = (
    "INVALID_HANDLE_VALUE",
    "LIST_MODULES_ALL",
    "PROCESS_QUERY_INFORMATION",
    "PROCESS_VM_READ",
    "TH32CS_SNAPPROCESS",
    "Win32MemoryBackend",
    "_K32",
    "_PSAPI",
    "_U32",
    "find_ck3_hwnd",
    "find_ck3_pid",
    "open_readonly_process_handle",
    "read_bytes_from_handle",
)

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
LIST_MODULES_ALL = 0x03


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


def _setup_win32() -> tuple[Any, Any, Any]:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)

    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32FirstW.restype = wt.BOOL
    k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32NextW.restype = wt.BOOL

    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.OpenProcess.restype = wt.HANDLE
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.CloseHandle.restype = wt.BOOL
    k32.ReadProcessMemory.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    k32.ReadProcessMemory.restype = wt.BOOL
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.GetExitCodeProcess.restype = wt.BOOL
    k32.QueryFullProcessImageNameW.argtypes = [
        wt.HANDLE,
        wt.DWORD,
        wt.LPWSTR,
        ctypes.POINTER(wt.DWORD),
    ]
    k32.QueryFullProcessImageNameW.restype = wt.BOOL

    psapi.EnumProcessModulesEx.argtypes = [
        wt.HANDLE,
        ctypes.c_void_p,
        wt.DWORD,
        ctypes.POINTER(wt.DWORD),
        wt.DWORD,
    ]
    psapi.EnumProcessModulesEx.restype = wt.BOOL
    psapi.GetModuleBaseNameW.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
    psapi.GetModuleBaseNameW.restype = wt.DWORD
    psapi.GetModuleFileNameExW.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
    psapi.GetModuleFileNameExW.restype = wt.DWORD

    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    u32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
    u32.EnumWindows.restype = wt.BOOL
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u32.GetWindowThreadProcessId.restype = wt.DWORD
    u32.IsWindowVisible.argtypes = [wt.HWND]
    u32.IsWindowVisible.restype = wt.BOOL
    u32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u32.GetClientRect.restype = wt.BOOL
    u32.IsWindow.argtypes = [wt.HWND]
    u32.IsWindow.restype = wt.BOOL

    return k32, psapi, u32


_K32, _PSAPI, _U32 = _setup_win32()


def find_ck3_pid() -> int:
    """Find running ck3.exe PID using Win32 Toolhelp snapshot without spawning subprocesses."""
    snap = _K32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return 0
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not _K32.Process32FirstW(snap, ctypes.byref(entry)):
            return 0
        while True:
            if entry.szExeFile.lower() == "ck3.exe":
                return int(entry.th32ProcessID)
            if not _K32.Process32NextW(snap, ctypes.byref(entry)):
                break
        return 0
    finally:
        _K32.CloseHandle(snap)


def find_ck3_hwnd(pid: int) -> int:
    """Locate primary visible HWND for ck3.exe if accessible on the current desktop."""
    if pid <= 0:
        return 0
    found: list[tuple[int, int]] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        proc_id = wt.DWORD()
        _U32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
        if proc_id.value == pid and _U32.IsWindowVisible(hwnd):
            cr = wt.RECT()
            if _U32.GetClientRect(hwnd, ctypes.byref(cr)):
                area = max(0, int(cr.right)) * max(0, int(cr.bottom))
                if area >= 40000:
                    found.append((area, int(hwnd)))
        return True

    _U32.EnumWindows(WNDENUMPROC(_cb), 0)
    if not found:
        return 0
    found.sort(reverse=True)
    return found[0][1]


class Win32MemoryBackend:
    """Win32 ReadProcessMemory wrapper with strict handle lifecycle management."""

    def __init__(self, pid: int = 0) -> None:
        self._fixed_pid = int(pid) if pid > 0 else 0
        self._pid: int = 0
        self._hproc: int = 0
        self._exe_base: int = 0
        self._exe_path: str = ""
        self._rpm_count: int = 0

    @property
    def rpm_count(self) -> int:
        return self._rpm_count

    @property
    def pid(self) -> int:
        return self._pid

    @property
    def exe_base(self) -> int:
        return self._exe_base

    @property
    def exe_path(self) -> str:
        return self._exe_path

    def ensure_attached(self) -> bool:
        target_pid = self._fixed_pid or find_ck3_pid()
        if target_pid <= 0:
            self.close()
            return False

        if self._hproc and self._pid == target_pid:
            code = wt.DWORD()
            if _K32.GetExitCodeProcess(self._hproc, ctypes.byref(code)) and code.value == 259:
                return True
            self.close()

        self.close()
        hproc = _K32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, target_pid)
        if not hproc:
            return False

        hmods = (ctypes.c_void_p * 1024)()
        needed = wt.DWORD()
        if not _PSAPI.EnumProcessModulesEx(hproc, hmods, ctypes.sizeof(hmods), ctypes.byref(needed), LIST_MODULES_ALL):
            _K32.CloseHandle(hproc)
            return False

        count = min(1024, int(needed.value) // ctypes.sizeof(ctypes.c_void_p))
        exe_base = 0
        exe_path = ""
        for i in range(count):
            mod = hmods[i]
            if not mod:
                continue
            name_buf = ctypes.create_unicode_buffer(260)
            if _PSAPI.GetModuleBaseNameW(hproc, mod, name_buf, 260):
                if name_buf.value.lower() == "ck3.exe":
                    exe_base = int(mod)
                    path_buf = ctypes.create_unicode_buffer(520)
                    if _PSAPI.GetModuleFileNameExW(hproc, mod, path_buf, 520):
                        exe_path = path_buf.value
                    else:
                        q_buf = ctypes.create_unicode_buffer(520)
                        q_len = wt.DWORD(520)
                        if _K32.QueryFullProcessImageNameW(hproc, 0, q_buf, ctypes.byref(q_len)):
                            exe_path = q_buf.value
                    break

        if exe_base <= 0:
            _K32.CloseHandle(hproc)
            return False

        self._pid = target_pid
        self._hproc = int(hproc)
        self._exe_base = exe_base
        self._exe_path = exe_path
        return True

    def read_bytes(self, addr: int, size: int) -> bytes | None:
        if not self._hproc or addr < 0x10000 or addr > 0x7FFFFFFFFFFF or size <= 0 or size > 32 * 1024 * 1024:
            return None
        self._rpm_count += 1
        buf = ctypes.create_string_buffer(size)
        nread = ctypes.c_size_t()
        ok = _K32.ReadProcessMemory(self._hproc, ctypes.c_void_p(addr), buf, size, ctypes.byref(nread))
        if not ok or nread.value != size:
            return None
        return buf.raw

    def close(self) -> None:
        if self._hproc:
            try:
                _K32.CloseHandle(self._hproc)
            except Exception:
                pass
        self._hproc = 0
        self._pid = 0
        self._exe_base = 0
        self._exe_path = ""


def open_readonly_process_handle(pid: int) -> int | None:
    """Open a lightweight PROCESS_VM_READ handle for read-only asynchronous scans."""
    if pid <= 0:
        return None
    hproc = _K32.OpenProcess(PROCESS_VM_READ, False, wt.DWORD(pid))
    if not hproc or hproc == INVALID_HANDLE_VALUE:
        return None
    return int(hproc)


def read_bytes_from_handle(handle: Any, addr: int, size: int) -> bytes | None:
    """Read memory bytes from a dedicated read-only process handle with strict bounds checks."""
    if (
        not handle
        or handle == INVALID_HANDLE_VALUE
        or addr < 0x10000
        or size <= 0
        or size > 32 * 1024 * 1024
        or addr + size - 1 > 0x7FFFFFFFFFFF
    ):
        return None
    buf = ctypes.create_string_buffer(size)
    nread = ctypes.c_size_t()
    ok = _K32.ReadProcessMemory(wt.HANDLE(handle), ctypes.c_void_p(addr), buf, size, ctypes.byref(nread))
    if not ok or nread.value != size:
        return None
    return buf.raw
