# -*- coding: UTF-8 -*-
"""Non-blocking Win32 input and Smart Hover executor for CK3 (Contract C-06)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time
from typing import Callable

from ..ck3_core.models import ScreenPoint, WidgetNode, is_point_in_viewport

_U32 = ctypes.WinDLL("user32", use_last_error=True)

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_CXSCREEN = 0
SM_CYSCREEN = 1

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
WHEEL_DELTA = 120
SW_RESTORE = 9
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_ESCAPE = 0x1B
VK_C = 0x43
VK_V = 0x56

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MOUSELEAVE = 0x02A3
MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MONITOR_DEFAULTTONEAREST = 2


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUT_UNION)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    ]


_U32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
_U32.ClientToScreen.restype = wt.BOOL
_U32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
_U32.GetClientRect.restype = wt.BOOL
_U32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
_U32.GetWindowRect.restype = wt.BOOL
_U32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
_U32.MonitorFromWindow.restype = wt.HANDLE
_U32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(_MONITORINFO)]
_U32.GetMonitorInfoW.restype = wt.BOOL
_U32.IsWindow.argtypes = [wt.HWND]
_U32.IsWindow.restype = wt.BOOL
_U32.IsIconic.argtypes = [wt.HWND]
_U32.IsIconic.restype = wt.BOOL
_U32.ShowWindow.argtypes = [wt.HWND, wt.INT]
_U32.ShowWindow.restype = wt.BOOL
_U32.SetForegroundWindow.argtypes = [wt.HWND]
_U32.SetForegroundWindow.restype = wt.BOOL
_U32.GetForegroundWindow.argtypes = []
_U32.GetForegroundWindow.restype = wt.HWND
_U32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
_U32.GetCursorPos.restype = wt.BOOL
_U32.SetCursorPos.argtypes = [wt.INT, wt.INT]
_U32.SetCursorPos.restype = wt.BOOL
_U32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_INPUT), wt.INT]
_U32.SendInput.restype = wt.UINT
_U32.MapVirtualKeyW.argtypes = [wt.UINT, wt.UINT]
_U32.MapVirtualKeyW.restype = wt.UINT
_U32.GetAsyncKeyState.argtypes = [wt.INT]
_U32.GetAsyncKeyState.restype = wt.SHORT
_U32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
_U32.PostMessageW.restype = wt.BOOL


def _to_virtual_abs(screen_x: int, screen_y: int) -> tuple[int, int, int]:
    vx = int(_U32.GetSystemMetrics(SM_XVIRTUALSCREEN))
    vy = int(_U32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    vw = int(_U32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    vh = int(_U32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    if vw > 1 and vh > 1:
        ax = int((screen_x - vx) * 65535 / max(1, vw - 1))
        ay = int((screen_y - vy) * 65535 / max(1, vh - 1))
        return (ax, ay, MOUSEEVENTF_VIRTUALDESK | MOUSEEVENTF_ABSOLUTE)
    sw = max(2, int(_U32.GetSystemMetrics(SM_CXSCREEN)))
    sh = max(2, int(_U32.GetSystemMetrics(SM_CYSCREEN)))
    return (int(screen_x * 65535 / (sw - 1)), int(screen_y * 65535 / (sh - 1)), MOUSEEVENTF_ABSOLUTE)


class Win32ActionExecutor:
    """Thread-safe non-blocking Win32 input and tooltip Smart Hover executor."""

    def __init__(
        self,
        hwnd_getter: Callable[[], int] = lambda: 0,
        viewport_getter: Callable[[], tuple[int, int]] = lambda: (0, 0),
        notify_fn: Callable[[Callable[..., None], tuple[object, ...]], None] | None = None,
        send_key_fn: Callable[[str], None] | None = None,
        async_mode: bool = True,
        camera_moving_fn: Callable[[], bool | None] | None = None,
    ) -> None:
        self._hwnd_getter = hwnd_getter
        self._viewport_getter = viewport_getter
        self._notify_fn = notify_fn
        self._send_key_fn = send_key_fn
        self._async_mode = async_mode
        self._camera_moving_fn = camera_moving_fn
        self._action_lock = threading.Lock()
        self._seq_lock = threading.Lock()
        self._motion_seq: int = 0
        self._last_hover_widget_id: int = 0
        self._cursor_dirty_from_hover: bool = False
        self._closed: bool = False
        self.auto_park_edge_enabled: bool = True
        self.tooltip_wait_ms: int = 550

    def close(self) -> None:
        """Stop pending hover/click workers and suppress further Win32/UI callbacks."""
        self._closed = True
        self._cursor_dirty_from_hover = False
        self._bump_motion_seq()

    def _bump_motion_seq(self) -> int:
        with self._seq_lock:
            self._motion_seq += 1
            return self._motion_seq

    def _resolve_screen_point(self, cl_pt: ScreenPoint | None, hwnd: int) -> ScreenPoint | None:
        if cl_pt is None:
            return None
        if hwnd and _U32.IsWindow(wt.HWND(hwnd)):
            pt = wt.POINT(int(round(cl_pt.x)), int(round(cl_pt.y)))
            if _U32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(pt)):
                return ScreenPoint(float(pt.x), float(pt.y))
        return cl_pt

    def _is_within_viewport(self, cl_pt: ScreenPoint | None) -> bool:
        if cl_pt is None:
            return False
        vp_w, vp_h = self._viewport_getter()
        if vp_w <= 0 or vp_h <= 0:
            return True
        return is_point_in_viewport(cl_pt, vp_w, vp_h)

    @staticmethod
    def _send_mouse(ax: int, ay: int, abs_flag: int, flags: int, mouse_data: int = 0) -> int:
        inp = _INPUT()
        inp.type = INPUT_MOUSE
        inp.u.mi = _MOUSEINPUT(ax, ay, mouse_data, abs_flag | flags, 0, 0)
        return int(_U32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))

    def _dispatch_worker(self, fn: Callable[[], None]) -> None:
        if self._async_mode:
            t = threading.Thread(target=fn, daemon=True)
            t.start()
        else:
            fn()

    def _emit_callback(self, cb: Callable[[str], None], value: str) -> None:
        if self._closed:
            return
        if self._notify_fn is not None:
            self._notify_fn(cb, (value,))
        else:
            cb(value)

    @staticmethod
    def _send_vk(vk: int) -> None:
        scan = int(_U32.MapVirtualKeyW(vk, 0)) & 0xFFFF
        down = _INPUT()
        down.type = INPUT_KEYBOARD
        down.u.ki = _KEYBDINPUT(vk, scan, 0, 0, 0)
        _U32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT))
        time.sleep(0.03)
        up = _INPUT()
        up.type = INPUT_KEYBOARD
        up.u.ki = _KEYBDINPUT(vk, scan, KEYEVENTF_KEYUP, 0, 0)
        _U32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT))

    @staticmethod
    def _send_unicode_text(text: str) -> None:
        for ch in text:
            code = ord(ch)
            if code > 0xFFFF:
                continue
            arr = (_INPUT * 2)()
            arr[0].type = INPUT_KEYBOARD
            arr[0].u.ki = _KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0)
            arr[1].type = INPUT_KEYBOARD
            arr[1].u.ki = _KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
            _U32.SendInput(2, arr, ctypes.sizeof(_INPUT))
            time.sleep(0.01)

    def are_modifiers_down(self) -> bool:
        """Return True when Shift, Control, Alt, or Windows key is physically held."""
        if self._closed:
            return False
        return any(
            (int(_U32.GetAsyncKeyState(vk)) & 0x8000) != 0
            for vk in (VK_SHIFT, VK_CONTROL, VK_MENU, 0x5B, 0x5C)
        )

    def send_key_vk(self, vk_code: int, *, wait_modifiers_sec: float = 0.0) -> bool:
        """Send a single virtual key press/release safely (fail-closed on invalid hwnd or held modifiers)."""
        if self._closed:
            return False
        hwnd = int(self._hwnd_getter() or 0)
        if not hwnd or not _U32.IsWindow(wt.HWND(hwnd)):
            return False
        if int(_U32.GetForegroundWindow() or 0) != hwnd:
            return False
        if self._async_mode and wait_modifiers_sec > 0.0 and self.are_modifiers_down():
            self._wait_modifiers_release(max_wait_s=wait_modifiers_sec)
        if self.are_modifiers_down():
            return False
        scan = int(_U32.MapVirtualKeyW(int(vk_code), 0)) & 0xFFFF
        acquired = self._action_lock.acquire(blocking=not self._async_mode)
        if not acquired:
            return False
        try:
            if self._closed or self.are_modifiers_down():
                return False
            if int(_U32.GetForegroundWindow() or 0) != hwnd:
                return False
            down = _INPUT()
            down.type = INPUT_KEYBOARD
            down.u.ki = _KEYBDINPUT(int(vk_code), scan, 0, 0, 0)
            sent_down = int(_U32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_INPUT)))
            if self._async_mode:
                time.sleep(0.02)
            if self.are_modifiers_down() or int(_U32.GetForegroundWindow() or 0) != hwnd:
                up = _INPUT()
                up.type = INPUT_KEYBOARD
                up.u.ki = _KEYBDINPUT(int(vk_code), scan, KEYEVENTF_KEYUP, 0, 0)
                _U32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT))
                return False
            up = _INPUT()
            up.type = INPUT_KEYBOARD
            up.u.ki = _KEYBDINPUT(int(vk_code), scan, KEYEVENTF_KEYUP, 0, 0)
            sent_up = int(_U32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_INPUT)))
        finally:
            self._action_lock.release()
        return bool(sent_down == 1 and sent_up == 1)

    def _wait_modifiers_release(
        self,
        max_wait_s: float = 0.24,
        *,
        vk_codes: tuple[int, ...] = (VK_SHIFT, VK_CONTROL, VK_MENU, 0x5B, 0x5C),
    ) -> None:
        if not self._async_mode:
            return
        deadline = time.monotonic() + max_wait_s
        while time.monotonic() < deadline:
            if not any((int(_U32.GetAsyncKeyState(vk)) & 0x8000) != 0 for vk in vk_codes):
                return
            time.sleep(0.015)

    @staticmethod
    def _compute_park_point(
        avoid_pt: ScreenPoint | None,
        vp_w: int,
        vp_h: int,
    ) -> ScreenPoint:
        w = int(vp_w) if vp_w > 0 else 1920
        h = int(vp_h) if vp_h > 0 else 1080
        m_y = max(32.0, float(round(h * 0.035)))
        park_x = float(round(w * 0.65))
        park_y = float(h) - m_y
        if avoid_pt is not None and abs(avoid_pt.x - park_x) < 60.0 and abs(avoid_pt.y - park_y) < 60.0:
            return ScreenPoint(float(round(w * 0.45)), park_y)
        return ScreenPoint(park_x, park_y)

    @staticmethod
    def _is_cursor_on_client_edge(
        pt_x: int,
        pt_y: int,
        cl_left: int,
        cl_top: int,
        cl_right: int,
        cl_bottom: int,
        margin_px: int = 24,
    ) -> bool:
        if cl_right <= cl_left or cl_bottom <= cl_top:
            return False
        if pt_x < cl_left or pt_x > cl_right or pt_y < cl_top or pt_y > cl_bottom:
            return False
        return (
            (pt_x - cl_left) <= margin_px
            or (cl_right - pt_x) <= margin_px
            or (pt_y - cl_top) <= margin_px
            or (cl_bottom - pt_y) <= margin_px
        )

    def park_if_on_edge(self, margin_px: int = 24) -> bool:
        """Park cursor only when it sits inside CK3's client edge-scroll band (e.g. (0, 0) in fullscreen)."""
        if self._closed or not self.auto_park_edge_enabled:
            return False
        hwnd = int(self._hwnd_getter() or 0)
        if not hwnd or not _U32.IsWindow(wt.HWND(hwnd)) or _U32.IsIconic(wt.HWND(hwnd)):
            return False
        cr = wt.RECT()
        if not _U32.GetClientRect(wt.HWND(hwnd), ctypes.byref(cr)) or cr.right <= 0 or cr.bottom <= 0:
            return False
        tl = wt.POINT(0, 0)
        br = wt.POINT(int(cr.right), int(cr.bottom))
        if not _U32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(tl)):
            return False
        if not _U32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(br)):
            return False
        pt = wt.POINT()
        if not _U32.GetCursorPos(ctypes.byref(pt)):
            return False
        if self._is_cursor_on_client_edge(
            int(pt.x),
            int(pt.y),
            int(tl.x),
            int(tl.y),
            int(br.x),
            int(br.y),
            margin_px=margin_px,
        ):
            return self.park_cursor(force=True)
        return False

    @staticmethod
    def _compute_offscreen_park_screen_point(hwnd: int) -> ScreenPoint | None:
        """Return Level-1 screen coordinates outside CK3 client area (titlebar or secondary desktop)."""
        if not hwnd or not _U32.IsWindow(wt.HWND(hwnd)) or _U32.IsIconic(wt.HWND(hwnd)):
            return None
        wr = wt.RECT()
        cr = wt.RECT()
        if not _U32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(wr)):
            return None
        if not _U32.GetClientRect(wt.HWND(hwnd), ctypes.byref(cr)):
            return None
        if cr.right <= 0 or cr.bottom <= 0:
            return None
        tl = wt.POINT(0, 0)
        br = wt.POINT(int(cr.right), int(cr.bottom))
        if not _U32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(tl)):
            return None
        if not _U32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(br)):
            return None
        cl_left, cl_top, cl_right, cl_bottom = int(tl.x), int(tl.y), int(br.x), int(br.y)
        titlebar_h = cl_top - int(wr.top)
        if titlebar_h >= 12 and (int(wr.right) - int(wr.left)) >= 120:
            return ScreenPoint(
                float((int(wr.left) + int(wr.right)) // 2),
                float(int(wr.top) + max(6, titlebar_h // 2)),
            )
        hmon = _U32.MonitorFromWindow(wt.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            _U32.GetMonitorInfoW(hmon, ctypes.byref(mi))
        vx = int(_U32.GetSystemMetrics(SM_XVIRTUALSCREEN))
        vy = int(_U32.GetSystemMetrics(SM_YVIRTUALSCREEN))
        vw = int(_U32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = int(_U32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        if vw <= 1 or vh <= 1:
            return None
        vright = vx + vw
        vbottom = vy + vh
        mid_y = float((cl_top + cl_bottom) // 2)
        mid_x = float((cl_left + cl_right) // 2)
        if (cl_left - vx) >= 24:
            return ScreenPoint(float(cl_left - 16), mid_y)
        if (vright - cl_right) >= 24:
            return ScreenPoint(float(cl_right + 16), mid_y)
        if (cl_top - vy) >= 24:
            return ScreenPoint(mid_x, float(cl_top - 16))
        if (vbottom - cl_bottom) >= 24:
            return ScreenPoint(mid_x, float(cl_bottom + 16))
        return None

    def _park_cursor_locked(self, hwnd: int, avoid_pt: ScreenPoint | None = None) -> None:
        if hwnd and _U32.IsWindow(wt.HWND(hwnd)):
            if _U32.IsIconic(wt.HWND(hwnd)):
                return
            cr_chk = wt.RECT()
            if _U32.GetClientRect(wt.HWND(hwnd), ctypes.byref(cr_chk)) and (
                int(cr_chk.right) <= 0 or int(cr_chk.bottom) <= 0
            ):
                return
        off_sc = self._compute_offscreen_park_screen_point(hwnd)
        if off_sc is not None:
            px = int(round(off_sc.x))
            py = int(round(off_sc.y))
            _U32.SetCursorPos(px, py)
            ax, ay, abs_flag = _to_virtual_abs(px, py)
            self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_MOVE)
            if hwnd and _U32.IsWindow(wt.HWND(hwnd)):
                _U32.PostMessageW(wt.HWND(hwnd), WM_MOUSELEAVE, 0, 0)
            return
        vp_w, vp_h = self._viewport_getter()
        park_cl = self._compute_park_point(avoid_pt, vp_w, vp_h)
        park_sc = self._resolve_screen_point(park_cl, hwnd)
        if park_sc is None:
            return
        px = int(round(park_sc.x))
        py = int(round(park_sc.y))
        _U32.SetCursorPos(px, py)
        ax, ay, abs_flag = _to_virtual_abs(px, py)
        sent = self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_MOVE)
        if sent == 0 and hwnd and _U32.IsWindow(wt.HWND(hwnd)):
            lparam = ((int(round(park_cl.y)) & 0xFFFF) << 16) | (int(round(park_cl.x)) & 0xFFFF)
            _U32.PostMessageW(wt.HWND(hwnd), WM_MOUSEMOVE, 0, lparam)

    def park_cursor(self, force: bool = True, avoid_pt: ScreenPoint | None = None) -> bool:
        """Move Win32 pointer outside active controls (offscreen Level 1 or safe client margin)."""
        if self._closed:
            return False
        if not force and not self._cursor_dirty_from_hover:
            return False
        hwnd = int(self._hwnd_getter() or 0)
        my_seq = self._bump_motion_seq()

        def _worker() -> None:
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                self._park_cursor_locked(hwnd, avoid_pt=avoid_pt)
                self._cursor_dirty_from_hover = False

        self._dispatch_worker(_worker)
        return True

    def _perform_click_locked(
        self,
        cl_pt: ScreenPoint,
        sc_pt: ScreenPoint,
        hwnd: int,
        right_click: bool = False,
    ) -> None:
        if right_click:
            self._wait_modifiers_release()
        if self._cursor_dirty_from_hover:
            self._park_cursor_locked(hwnd, avoid_pt=cl_pt)
            self._cursor_dirty_from_hover = False
            time.sleep(0.025)
        sx = int(round(sc_pt.x))
        sy = int(round(sc_pt.y))
        _U32.SetCursorPos(sx, sy)
        ax, ay, abs_flag = _to_virtual_abs(sx, sy)
        self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_MOVE)
        time.sleep(0.045)
        down_f = MOUSEEVENTF_RIGHTDOWN if right_click else MOUSEEVENTF_LEFTDOWN
        up_f = MOUSEEVENTF_RIGHTUP if right_click else MOUSEEVENTF_LEFTUP
        sent = self._send_mouse(ax, ay, abs_flag, down_f)
        time.sleep(0.055)
        sent += self._send_mouse(ax, ay, abs_flag, up_f)
        if sent == 0 and hwnd and _U32.IsWindow(wt.HWND(hwnd)):
            lparam = ((int(round(cl_pt.y)) & 0xFFFF) << 16) | (int(round(cl_pt.x)) & 0xFFFF)
            d_msg = WM_RBUTTONDOWN if right_click else WM_LBUTTONDOWN
            u_msg = WM_RBUTTONUP if right_click else WM_LBUTTONUP
            w_btn = MK_RBUTTON if right_click else MK_LBUTTON
            _U32.PostMessageW(wt.HWND(hwnd), WM_MOUSEMOVE, 0, lparam)
            _U32.PostMessageW(wt.HWND(hwnd), d_msg, w_btn, lparam)
            time.sleep(0.055)
            _U32.PostMessageW(wt.HWND(hwnd), u_msg, 0, lparam)

    def _click_point(self, cl_pt: ScreenPoint, right_click: bool = False) -> bool:
        if not self._is_within_viewport(cl_pt):
            return False
        hwnd = int(self._hwnd_getter() or 0)
        sc_pt = self._resolve_screen_point(cl_pt, hwnd)
        if sc_pt is None:
            return False
        self._bump_motion_seq()

        def _worker() -> None:
            with self._action_lock:
                self._perform_click_locked(cl_pt, sc_pt, hwnd, right_click=right_click)

        self._dispatch_worker(_worker)
        return True

    def click_point(self, cl_pt: ScreenPoint, right_click: bool = False) -> bool:
        """Click an arbitrary viewport-verified client point asynchronously under _action_lock."""
        return self._click_point(cl_pt, right_click=right_click)

    def click_point_repeat(self, cl_pt: ScreenPoint, count: int = 1) -> bool:
        """Send repeated left clicks on a verified client point under _action_lock."""
        if not self._is_within_viewport(cl_pt):
            return False
        clicks = max(1, min(15, int(count)))
        if clicks == 1:
            return self._click_point(cl_pt, right_click=False)
        hwnd = int(self._hwnd_getter() or 0)
        sc_pt = self._resolve_screen_point(cl_pt, hwnd)
        if sc_pt is None:
            return False
        self._bump_motion_seq()

        def _worker() -> None:
            with self._action_lock:
                if self._cursor_dirty_from_hover:
                    self._park_cursor_locked(hwnd, avoid_pt=cl_pt)
                    self._cursor_dirty_from_hover = False
                    if self._async_mode:
                        time.sleep(0.025)
                sx = int(round(sc_pt.x))
                sy = int(round(sc_pt.y))
                _U32.SetCursorPos(sx, sy)
                ax, ay, abs_flag = _to_virtual_abs(sx, sy)
                self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_MOVE)
                if self._async_mode:
                    time.sleep(0.045)
                lparam = ((int(round(cl_pt.y)) & 0xFFFF) << 16) | (int(round(cl_pt.x)) & 0xFFFF)
                for idx in range(clicks):
                    if self._closed:
                        return
                    sent = self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_LEFTDOWN)
                    if self._async_mode:
                        time.sleep(0.02)
                    sent += self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_LEFTUP)
                    if sent == 0 and hwnd and _U32.IsWindow(wt.HWND(hwnd)):
                        _U32.PostMessageW(wt.HWND(hwnd), WM_MOUSEMOVE, 0, lparam)
                        _U32.PostMessageW(wt.HWND(hwnd), WM_LBUTTONDOWN, MK_LBUTTON, lparam)
                        if self._async_mode:
                            time.sleep(0.02)
                        _U32.PostMessageW(wt.HWND(hwnd), WM_LBUTTONUP, 0, lparam)
                    if self._async_mode and idx + 1 < clicks:
                        time.sleep(0.025)

        self._dispatch_worker(_worker)
        return True

    def click_widget(self, widget: WidgetNode, right_click: bool = False) -> bool:
        if widget.client_point is None:
            return False
        return self._click_point(widget.client_point, right_click=right_click)

    def adjust_slider(self, widget: WidgetNode, delta_ratio: float) -> bool:
        """Adjust a horizontal slider via native dec/inc buttons when known, or fallback."""
        target_pt = widget.prev_point if delta_ratio < 0 else widget.next_point
        if target_pt is not None and self._is_within_viewport(target_pt):
            if widget.progress_step > 1e-6 and widget.progress_max > widget.progress_min:
                total_steps = (widget.progress_max - widget.progress_min) / widget.progress_step
                if abs(delta_ratio) <= 0.15:
                    clicks = 1 if total_steps <= 25.0 else max(1, min(5, round(abs(delta_ratio) * 0.5 * total_steps)))
                elif widget.progress_page_step > widget.progress_step * 1.1:
                    clicks = max(2, min(10, round(widget.progress_page_step / widget.progress_step)))
                else:
                    clicks = max(2, min(10, round(abs(delta_ratio) * total_steps)))
            else:
                clicks = 1 if abs(delta_ratio) <= 0.15 else 5
            return self.click_point_repeat(target_pt, count=clicks)

        cl_pt = widget.client_point
        if not self._is_within_viewport(cl_pt) or cl_pt is None:
            return False
        if widget.width <= 12.0 or widget.height > widget.width * 1.5:
            steps = 2 if delta_ratio > 0 else -2
            return self.scroll_widget(widget, delta_steps=steps)
        half_w = max(4.0, (widget.width * 0.5) - 4.0)
        cur_ratio = 0.5
        if widget.progress_val is not None and widget.progress_max > widget.progress_min:
            cur_ratio = (widget.progress_val - widget.progress_min) / (widget.progress_max - widget.progress_min)
            cur_ratio = max(0.0, min(1.0, cur_ratio))
        target_ratio = max(0.02, min(0.98, cur_ratio + delta_ratio))
        target_x = cl_pt.x - half_w + (target_ratio * 2.0 * half_w)
        return self._click_point(ScreenPoint(target_x, cl_pt.y), right_click=False)

    def click_screen_center(self, right_click: bool = False) -> bool:
        vp_w, vp_h = self._viewport_getter()
        if vp_w <= 0 or vp_h <= 0:
            return False
        return self._click_point(ScreenPoint(vp_w * 0.5, vp_h * 0.5), right_click=right_click)

    def _sleep_cancelable(self, duration_s: float, my_seq: int) -> bool:
        """Sleep in short slices while checking close/motion cancellation; return False if cancelled."""
        deadline = time.monotonic() + max(0.0, duration_s)
        while time.monotonic() < deadline:
            if self._closed or self._motion_seq != my_seq:
                return False
            time.sleep(min(0.04, max(0.005, deadline - time.monotonic())))
        return not (self._closed or self._motion_seq != my_seq)

    def _wait_camera_settled(
        self,
        my_seq: int,
        min_wait_s: float = 0.14,
        max_wait_s: float = 1.40,
        poll_s: float = 0.04,
    ) -> bool:
        """Wait deterministically until live camera stops panning or fallback budget expires."""
        if not self._async_mode:
            return not (self._closed or self._motion_seq != my_seq)
        if not self._sleep_cancelable(min_wait_s, my_seq):
            return False
        if self._camera_moving_fn is None:
            return self._sleep_cancelable(max(0.0, 0.70 - min_wait_s), my_seq)

        deadline = time.monotonic() + max(0.0, max_wait_s - min_wait_s)
        fallback_deadline = time.monotonic() + max(0.0, 0.70 - min_wait_s)
        while time.monotonic() < deadline:
            if self._closed or self._motion_seq != my_seq:
                return False
            try:
                moving = self._camera_moving_fn()
            except Exception:
                moving = None
            if moving is False:
                return True
            if moving is None and time.monotonic() >= fallback_deadline:
                return True
            time.sleep(poll_s)
        return not (self._closed or self._motion_seq != my_seq)

    def lobby_select_from_find_title(
        self,
        title_widget: WidgetNode,
        close_widget: WidgetNode | None = None,
    ) -> bool:
        """Pan CK3 lobby camera to title via right-click, close find_title_view, then left-click map center."""
        cl_title = title_widget.client_point
        if cl_title is None or not self._is_within_viewport(cl_title):
            return False
        vp_w, vp_h = self._viewport_getter()
        if vp_w <= 0 or vp_h <= 0:
            return False
        hwnd = int(self._hwnd_getter() or 0)
        sc_title = self._resolve_screen_point(cl_title, hwnd)
        cl_center = ScreenPoint(vp_w * 0.5, vp_h * 0.5)
        sc_center = self._resolve_screen_point(cl_center, hwnd)
        if sc_title is None or sc_center is None:
            return False

        cl_close: ScreenPoint | None = None
        sc_close: ScreenPoint | None = None
        if close_widget is not None and close_widget.client_point is not None and self._is_within_viewport(close_widget.client_point):
            cand_sc = self._resolve_screen_point(close_widget.client_point, hwnd)
            if cand_sc is not None:
                cl_close = close_widget.client_point
                sc_close = cand_sc

        my_seq = self._bump_motion_seq()

        def _worker() -> None:
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                self._perform_click_locked(cl_title, sc_title, hwnd, right_click=True)
                if not self._wait_camera_settled(my_seq):
                    return
                if cl_close is not None and sc_close is not None:
                    self._perform_click_locked(cl_close, sc_close, hwnd, right_click=False)
                else:
                    self._send_vk(VK_ESCAPE)
                if self._async_mode and not self._sleep_cancelable(0.16, my_seq):
                    return
                self._perform_click_locked(cl_center, sc_center, hwnd, right_click=False)

        self._dispatch_worker(_worker)
        return True

    def open_find_title(self, query: str) -> bool:
        if self._closed:
            return False
        my_seq = self._bump_motion_seq()
        clean_q = (query or "").strip()

        def _worker() -> None:
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                # Wait briefly so physical Enter/Shift release completes before SDL reads 'V'
                if self._async_mode:
                    self._wait_modifiers_release(0.24, vk_codes=(VK_SHIFT, VK_CONTROL, VK_MENU))
                    time.sleep(0.06)
                if self._closed or self._motion_seq != my_seq:
                    return
                self._send_vk(VK_V)
                if clean_q:
                    if self._async_mode and not self._sleep_cancelable(0.25, my_seq):
                        return
                    self._send_unicode_text(clean_q)

        self._dispatch_worker(_worker)
        return True

    def open_find_character(self, query: str) -> bool:
        """Open CK3 character finder (key C) and optionally paste character query."""
        if self._closed:
            return False
        my_seq = self._bump_motion_seq()
        clean_q = (query or "").strip()

        def _worker() -> None:
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                if self._async_mode:
                    self._wait_modifiers_release(0.24, vk_codes=(VK_SHIFT, VK_CONTROL, VK_MENU))
                    time.sleep(0.06)
                if self._closed or self._motion_seq != my_seq:
                    return
                self._send_vk(VK_C)
                if clean_q:
                    if self._async_mode and not self._sleep_cancelable(0.25, my_seq):
                        return
                    self._send_unicode_text(clean_q)

        self._dispatch_worker(_worker)
        return True

    def scroll_widget_async(
        self,
        widget: WidgetNode,
        delta_steps: int,
        *,
        horizontal: bool = False,
        on_done: Callable[[], None] | None = None,
    ) -> bool:
        """Scroll widget viewport in individual WHEEL_DELTA notches under _action_lock."""
        if self._closed or delta_steps == 0:
            return False
        sa = widget.scroll_area
        cl_pt: ScreenPoint | None = None
        if sa is not None:
            if not horizontal and (sa.clip_right - sa.clip_left) >= 60.0:
                edge_pt = ScreenPoint(
                    sa.clip_left + min(24.0, (sa.clip_right - sa.clip_left) * 0.1),
                    sa.anchor_point.y,
                )
                if self._is_within_viewport(edge_pt):
                    cl_pt = edge_pt
            if cl_pt is None and self._is_within_viewport(sa.anchor_point):
                cl_pt = sa.anchor_point
        if cl_pt is None:
            cl_pt = widget.client_point
        if cl_pt is None or not self._is_within_viewport(cl_pt):
            return False
        hwnd = int(self._hwnd_getter() or 0)
        sc_pt = self._resolve_screen_point(cl_pt, hwnd)
        if sc_pt is None:
            return False

        steps = min(20, max(1, abs(int(delta_steps))))
        notch = WHEEL_DELTA if delta_steps > 0 else -WHEEL_DELTA
        my_seq = self._bump_motion_seq()

        def _worker() -> None:
            if self._closed or self._motion_seq != my_seq:
                return
            if not horizontal:
                self._wait_modifiers_release(0.24, vk_codes=(VK_SHIFT,))
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                sx = int(round(sc_pt.x))
                sy = int(round(sc_pt.y))
                _U32.SetCursorPos(sx, sy)
                ax, ay, abs_flag = _to_virtual_abs(sx, sy)
                self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_MOVE)
                if self._async_mode:
                    time.sleep(0.02)
                wheel_val = int(notch) & 0xFFFFFFFF
                shift_scan = int(_U32.MapVirtualKeyW(VK_SHIFT, 0)) & 0xFFFF if horizontal else 0
                if horizontal:
                    kd = _INPUT()
                    kd.type = INPUT_KEYBOARD
                    kd.u.ki = _KEYBDINPUT(VK_SHIFT, shift_scan, 0, 0, 0)
                    _U32.SendInput(1, ctypes.byref(kd), ctypes.sizeof(_INPUT))
                    if self._async_mode:
                        time.sleep(0.015)
                try:
                    for idx in range(steps):
                        if self._closed or self._motion_seq != my_seq:
                            return
                        self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_WHEEL, mouse_data=wheel_val)
                        if self._async_mode and idx + 1 < steps:
                            time.sleep(0.01)
                finally:
                    if horizontal:
                        ku = _INPUT()
                        ku.type = INPUT_KEYBOARD
                        ku.u.ki = _KEYBDINPUT(VK_SHIFT, shift_scan, KEYEVENTF_KEYUP, 0, 0)
                        _U32.SendInput(1, ctypes.byref(ku), ctypes.sizeof(_INPUT))
            if self._closed or self._motion_seq != my_seq:
                return
            if self._async_mode:
                time.sleep(0.04)
            if self._closed or self._motion_seq != my_seq:
                return
            if on_done is not None:
                if self._notify_fn is not None:
                    self._notify_fn(on_done, ())
                else:
                    on_done()

        self._dispatch_worker(_worker)
        return True

    def scroll_widget(self, widget: WidgetNode, delta_steps: int) -> bool:
        return self.scroll_widget_async(widget, delta_steps)

    def hover_for_tooltip(
        self,
        widget: WidgetNode,
        tooltip_reader_fn: Callable[[], str],
        on_result_cb: Callable[[str], None],
        fast_mode: bool = False,
        tooltip_wait_ms: int | None = None,
    ) -> bool:
        if self._closed:
            return False
        cl_pt = widget.client_point
        if not self._is_within_viewport(cl_pt):
            return False
        hwnd = int(self._hwnd_getter() or 0)
        sc_pt = self._resolve_screen_point(cl_pt, hwnd)
        if sc_pt is None or cl_pt is None:
            return False
        my_seq = self._bump_motion_seq()
        settle_step = 0.025 if fast_mode else 0.035
        poll_step = 0.035 if fast_mode else 0.04
        if fast_mode:
            poll_count = 7
        else:
            eff_wait = max(350, min(1000, int(tooltip_wait_ms if tooltip_wait_ms is not None else self.tooltip_wait_ms)))
            poll_count = max(4, int(round((eff_wait - 70) / (poll_step * 1000.0))))

        def _worker() -> None:
            if self._closed or self._motion_seq != my_seq:
                return
            text = ""
            stale_tip = ""
            same_widget = False
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                same_widget = (self._last_hover_widget_id == widget.widget_id)
                stale_fn = getattr(tooltip_reader_fn, "read_stale", tooltip_reader_fn)
                stale_tip = "" if same_widget else (stale_fn() or "").strip()
                self._last_hover_widget_id = widget.widget_id
                self._cursor_dirty_from_hover = True

                sx = int(round(sc_pt.x))
                sy = int(round(sc_pt.y))
                _U32.SetCursorPos(sx, sy)
                ax, ay, abs_flag = _to_virtual_abs(sx, sy)
                sent = self._send_mouse(ax, ay, abs_flag, MOUSEEVENTF_MOVE)
                if sent == 0 and hwnd and _U32.IsWindow(wt.HWND(hwnd)):
                    lparam = ((int(round(cl_pt.y)) & 0xFFFF) << 16) | (int(round(cl_pt.x)) & 0xFFFF)
                    _U32.PostMessageW(wt.HWND(hwnd), WM_MOUSEMOVE, 0, lparam)

            # Wait outside _action_lock so rapid navigation cancels stale hovers immediately
            for _ in range(2):
                if self._closed or self._motion_seq != my_seq:
                    return
                time.sleep(settle_step)

            for poll_idx in range(poll_count):
                if self._closed or self._motion_seq != my_seq:
                    return
                cand = (tooltip_reader_fn() or "").strip()
                if cand and (same_widget or cand != stale_tip):
                    text = cand
                    break
                if poll_idx + 1 < poll_count:
                    time.sleep(poll_step)

            if self._closed or self._motion_seq != my_seq:
                return
            with self._action_lock:
                if self._closed or self._motion_seq != my_seq:
                    return
                self._park_cursor_locked(hwnd, avoid_pt=cl_pt)
                self._cursor_dirty_from_hover = False
            self._emit_callback(on_result_cb, text)

        self._dispatch_worker(_worker)
        return True

    def restore_window_focus(self, hwnd: int, max_wait_s: float = 0.6) -> bool:
        """Restore foreground focus to CK3 window before clicking after closing a popup dialog."""
        if not hwnd or not _U32.IsWindow(wt.HWND(hwnd)):
            return False
        if _U32.IsIconic(wt.HWND(hwnd)):
            _U32.ShowWindow(wt.HWND(hwnd), SW_RESTORE)
        _U32.SetForegroundWindow(wt.HWND(hwnd))
        if self._async_mode:
            deadline = time.monotonic() + max_wait_s
            while time.monotonic() < deadline:
                if int(_U32.GetForegroundWindow() or 0) == hwnd:
                    break
                time.sleep(0.02)
            time.sleep(0.10)
        return True

    def schedule_after_focus_restore(self, hwnd: int, callback: Callable[[], None]) -> None:
        """Restore CK3 foreground focus in a worker thread, then notify callback on main thread."""
        def _worker() -> None:
            self.restore_window_focus(hwnd)
            if self._notify_fn is not None:
                self._notify_fn(callback, ())
            else:
                callback()

        self._dispatch_worker(_worker)

    def schedule_after_delay(self, delay_s: float, callback: Callable[[], None]) -> None:
        """Wait for pending Win32 action lock plus delay_s off the main thread, then invoke callback."""
        wait_s = max(0.0, float(delay_s))

        def _worker() -> None:
            with self._action_lock:
                if self._closed:
                    return
            if self._async_mode and wait_s > 0.0:
                time.sleep(wait_s)
            if self._closed:
                return
            if self._notify_fn is not None:
                self._notify_fn(callback, ())
            else:
                callback()

        self._dispatch_worker(_worker)
