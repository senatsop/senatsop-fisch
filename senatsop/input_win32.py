"""External Win32 mouse and keyboard input helpers (zero memory/process injection)."""

from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import time
from typing import Callable, Iterator

import win32api
import win32con

user32 = ctypes.windll.user32

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
SW_RESTORE = 9

SPECIAL_VK_MAP = {
    "enter": win32con.VK_RETURN,
    "return": win32con.VK_RETURN,
    "esc": win32con.VK_ESCAPE,
    "escape": win32con.VK_ESCAPE,
    "space": win32con.VK_SPACE,
    "tab": win32con.VK_TAB,
    "backspace": win32con.VK_BACK,
    "shift": win32con.VK_SHIFT,
    "ctrl": win32con.VK_CONTROL,
    "alt": win32con.VK_MENU,
}


def focus_roblox_window() -> bool:
    """Bring the Roblox client window to foreground if found (never raises)."""
    try:
        hwnd = user32.FindWindowW(None, "Roblox")
        if not hwnd:
            found: list[int] = []
            enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def _cb(h: int, _lp: int) -> bool:
                if user32.IsWindowVisible(h):
                    length = user32.GetWindowTextLengthW(h)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(h, buf, length + 1)
                        if "roblox" in buf.value.lower():
                            found.append(h)
                            return False
                return True

            user32.EnumWindows(enum_proc(_cb), 0)
            if found:
                hwnd = found[0]
        if not hwnd:
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def set_dpi_aware() -> None:
    """Enable per-monitor DPI awareness so screen coordinates match physical pixels."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def get_screen_size() -> tuple[int, int]:
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def interruptible_sleep(
    duration: float,
    stop_check: Callable[[], bool] | None = None,
    interval: float = 0.05,
) -> bool:
    """Sleep up to duration seconds, aborting early if stop_check() returns True.

    Returns True if the full duration elapsed, False if interrupted.
    """
    if duration <= 0:
        return not (stop_check and stop_check())
    end_time = time.perf_counter() + duration
    while True:
        if stop_check and stop_check():
            return False
        remaining = end_time - time.perf_counter()
        if remaining <= 0:
            return True
        time.sleep(min(interval, remaining))


def _resolve_vk(key: str) -> tuple[int, bool]:
    lower = key.strip().lower()
    vk: int | None = SPECIAL_VK_MAP.get(lower)
    shift_needed = False

    if vk is None and len(key) == 1:
        packed = win32api.VkKeyScan(key)
        if packed != -1:
            vk = packed & 0xFF
            shift_needed = bool((packed >> 8) & 1)

    if vk is None:
        raise ValueError(f"Unsupported key format: {key!r}")
    return vk, shift_needed


def send_key_press(key: str, hold_seconds: float = 0.06) -> None:
    """Press and release a single key via Win32 keybd_event."""
    if not key:
        return
    vk, shift_needed = _resolve_vk(key)
    scan = win32api.MapVirtualKey(vk, 0)
    if shift_needed:
        win32api.keybd_event(win32con.VK_SHIFT, win32api.MapVirtualKey(win32con.VK_SHIFT, 0), 0, 0)
    win32api.keybd_event(vk, scan, 0, 0)
    time.sleep(hold_seconds)
    win32api.keybd_event(vk, scan, win32con.KEYEVENTF_KEYUP, 0)
    if shift_needed:
        win32api.keybd_event(
            win32con.VK_SHIFT,
            win32api.MapVirtualKey(win32con.VK_SHIFT, 0),
            win32con.KEYEVENTF_KEYUP,
            0,
        )


def send_key_combo(mod_key: str, key: str, hold_seconds: float = 0.05) -> None:
    """Hold a modifier key, press and release key, then release the modifier."""
    if not mod_key or not key:
        return
    mod_vk, _ = _resolve_vk(mod_key)
    key_vk, _ = _resolve_vk(key)
    mod_scan = win32api.MapVirtualKey(mod_vk, 0)
    key_scan = win32api.MapVirtualKey(key_vk, 0)
    win32api.keybd_event(mod_vk, mod_scan, 0, 0)
    try:
        time.sleep(0.02)
        win32api.keybd_event(key_vk, key_scan, 0, 0)
        time.sleep(hold_seconds)
        win32api.keybd_event(key_vk, key_scan, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
    finally:
        win32api.keybd_event(mod_vk, mod_scan, win32con.KEYEVENTF_KEYUP, 0)


def type_text(text: str, char_delay: float = 0.03) -> None:
    """Type plain text character by character (used for inventory search)."""
    for ch in text:
        send_key_press(ch, hold_seconds=0.015)
        time.sleep(char_delay)


def mouse_left_down() -> None:
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)


def mouse_left_up() -> None:
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def is_left_mouse_down() -> bool:
    """Query OS left mouse button physical state via GetAsyncKeyState(VK_LBUTTON)."""
    try:
        return bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return False


@contextmanager
def high_resolution_timer() -> Iterator[None]:
    """Request 1ms Windows multimedia timer resolution for tight vision loops."""
    applied = False
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
        applied = True
    except Exception:
        applied = False
    try:
        yield
    finally:
        if applied:
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass


def move_cursor_for_roblox(x: int, y: int) -> None:
    """Move cursor to (x, y) plus a 1px relative move so Roblox registers the hover."""
    user32.SetCursorPos(int(x), int(y))
    user32.mouse_event(MOUSEEVENTF_MOVE, 0, 1, 0, 0)


def click_at(
    x: int,
    y: int,
    click_count: int = 1,
    move_delay: float = 0.04,
    hold_seconds: float = 0.05,
    click_gap: float = 0.06,
) -> None:
    """Move cursor with Roblox relative nudge and perform left clicks."""
    move_cursor_for_roblox(int(x), int(y))
    time.sleep(move_delay)
    count = max(1, int(click_count))
    for idx in range(count):
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        if hold_seconds > 0:
            time.sleep(hold_seconds)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        if idx + 1 < count and click_gap > 0:
            time.sleep(click_gap)


def drag_mouse(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    duration: float = 0.35,
    steps: int = 20,
    stop_check: Callable[[], bool] | None = None,
) -> bool:
    """Press left button at (x1, y1), smoothly drag to (x2, y2), and release."""
    n_steps = max(1, int(steps))
    move_cursor_for_roblox(int(x1), int(y1))
    time.sleep(0.04)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    try:
        if not interruptible_sleep(0.05, stop_check):
            return False
        step_sleep = max(0.005, float(duration) / n_steps)
        for i in range(1, n_steps + 1):
            if stop_check and stop_check():
                return False
            t = i / n_steps
            nx = int(round(x1 + (x2 - x1) * t))
            ny = int(round(y1 + (y2 - y1) * t))
            move_cursor_for_roblox(nx, ny)
            time.sleep(step_sleep)
        time.sleep(0.04)
        return True
    finally:
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def scroll_zoom(
    amount: int,
    direction: str,
    stop_check: Callable[[], bool] | None = None,
) -> bool:
    """Perform smooth scroll steps ('up' zooms in, 'down' zooms out)."""
    steps = max(0, int(amount))
    wheel_data = WHEEL_DELTA if direction == "up" else -WHEEL_DELTA
    for _ in range(steps):
        if stop_check and stop_check():
            return False
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, wheel_data, 0)
        if not interruptible_sleep(0.1, stop_check):
            return False
    return True


def look_action(
    center_x: int,
    center_y: int,
    pixels: int,
    direction: str,
    stop_check: Callable[[], bool] | None = None,
) -> bool:
    """Right-drag camera vertically in 100 small steps, then restore cursor."""
    total_px = int(pixels)
    if total_px <= 0:
        return True
    cx, cy = int(center_x), int(center_y)
    steps = 100
    delta_y = (total_px / steps) * (1.0 if direction == "down" else -1.0)
    move_cursor_for_roblox(cx, cy)
    user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
    try:
        time.sleep(0.025)
        accum = 0.0
        for _ in range(steps):
            if stop_check and stop_check():
                return False
            accum += delta_y
            step_int = int(round(accum))
            if step_int != 0:
                user32.mouse_event(MOUSEEVENTF_MOVE, 0, step_int, 0, 0)
                accum -= step_int
            time.sleep(0.001)
        return True
    finally:
        user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        move_cursor_for_roblox(cx, cy)
