"""Platform capture and input backends for Radiant Task Assistant.

This module owns the OS-specific screen-capture and pointer/keyboard code:

* Windows uses Pillow's monitor capture plus Win32 ``SendInput`` calls through
  ctypes, with absolute virtual-desktop coordinates for multi-monitor setups.
* macOS uses Quartz/AppKit for capture and PyAutoGUI for pointer input.
* Other platforms fall back to PyAutoGUI.

The scanner depends on the small ``CaptureBackend`` and ``InputBackend``
protocols below, so platform checks stay in one place instead of spreading
through the task logic.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from typing import Optional, Protocol

import cv2
import numpy as np
import pyautogui

# --- Windows native input/capture helpers (Win32 via ctypes) -----------------

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
VK_E = 0x45
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
MONITOR_DEFAULTTONEAREST = 2
WINDOWS_CLICK_HOLD_SECONDS = 0.045

_WIN32_USER32 = None
_WIN32_KERNEL32 = None
_WIN32_ADVAPI32 = None


class _WinPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32)]


class _WinRect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_int32),
        ("top", ctypes.c_int32),
        ("right", ctypes.c_int32),
        ("bottom", ctypes.c_int32),
    ]


class _WinMonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", _WinRect),
        ("rcWork", _WinRect),
        ("dwFlags", ctypes.c_uint32),
    ]


class _WinMouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _WinKeyboardInput(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _WinInputUnion(ctypes.Union):
    _fields_ = [("mi", _WinMouseInput), ("ki", _WinKeyboardInput)]


class _WinInput(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _WinInputUnion)]


class _WinTokenElevation(ctypes.Structure):
    _fields_ = [("TokenIsElevated", ctypes.c_uint32)]


def _windows_user32():
    global _WIN32_USER32
    if _WIN32_USER32 is None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_WinMonitorInfo),
        ]
        user32.GetMonitorInfoW.restype = ctypes.c_int
        user32.GetCursorPos.argtypes = [ctypes.POINTER(_WinPoint)]
        user32.GetCursorPos.restype = ctypes.c_int
        user32.SendInput.argtypes = [
            ctypes.c_uint32, ctypes.POINTER(_WinInput), ctypes.c_int32,
        ]
        user32.SendInput.restype = ctypes.c_uint32
        user32.MapVirtualKeyW.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        user32.MapVirtualKeyW.restype = ctypes.c_uint32
        user32.GetWindowThreadProcessId.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32),
        ]
        user32.GetWindowThreadProcessId.restype = ctypes.c_uint32
        user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int,
        ]
        user32.GetWindowTextW.restype = ctypes.c_int
        _WIN32_USER32 = user32
    return _WIN32_USER32


def _windows_kernel32():
    global _WIN32_KERNEL32
    if _WIN32_KERNEL32 is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [
            ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32,
        ]
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.QueryFullProcessImageNameW.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        _WIN32_KERNEL32 = kernel32
    return _WIN32_KERNEL32


def _windows_advapi32():
    global _WIN32_ADVAPI32
    if _WIN32_ADVAPI32 is None:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        advapi32.OpenProcessToken.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
        ]
        advapi32.OpenProcessToken.restype = ctypes.c_int
        advapi32.GetTokenInformation.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
            ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
        ]
        advapi32.GetTokenInformation.restype = ctypes.c_int
        _WIN32_ADVAPI32 = advapi32
    return _WIN32_ADVAPI32


def _windows_last_error() -> int:
    try:
        return int(ctypes.get_last_error())
    except Exception:
        return 0


def windows_input_error(action: str, detail: str, error_code: int = 0) -> str:
    """Describe a failed Windows input call, including UIPI hints for error 5."""
    message = f"Windows blocked {action}: {detail}"
    if error_code == 5:
        message += (
            " (Windows error 5, access denied). This usually means the foreground "
            "app is elevated while RTA is not (UIPI). Run Roblox and RTA at the "
            "same privilege level, and close UAC or secure-desktop prompts."
        )
    elif error_code:
        reason = ""
        formatter = getattr(ctypes, "FormatError", None)
        if formatter is not None:
            try:
                reason = str(formatter(error_code) or "").strip()
            except Exception:
                reason = ""
        message += f" (Windows error {error_code}{': ' + reason if reason else ''})."
    else:
        message += " (no Windows error code was reported)."
    return message


def windows_virtual_screen_rect() -> tuple[int, int, int, int]:
    """Return (left, top, width, height) for the full Windows virtual desktop."""
    user32 = _windows_user32()
    left = int(user32.GetSystemMetrics(76))   # SM_XVIRTUALSCREEN
    top = int(user32.GetSystemMetrics(77))    # SM_YVIRTUALSCREEN
    width = int(user32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
    height = int(user32.GetSystemMetrics(79)) # SM_CYVIRTUALSCREEN
    if width <= 0 or height <= 0:
        left = top = 0
        width = max(1, int(user32.GetSystemMetrics(0)))
        height = max(1, int(user32.GetSystemMetrics(1)))
    return left, top, width, height


def windows_monitor_rect() -> tuple[int, int, int, int]:
    """Return the monitor containing the foreground window, in screen pixels."""
    try:
        user32 = _windows_user32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            # There may be no foreground window during a background launch or
            # startup capture check. Scanning only captures while Roblox is
            # foreground, so fall back to the primary display here.
            return (
                0, 0,
                max(1, int(user32.GetSystemMetrics(0))),
                max(1, int(user32.GetSystemMetrics(1))),
            )
        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if not monitor:
            raise RuntimeError("Windows could not identify the foreground window's monitor.")
        info = _WinMonitorInfo()
        info.cbSize = ctypes.sizeof(_WinMonitorInfo)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            raise RuntimeError("Windows could not read the foreground monitor information.")
        rect = info.rcMonitor
        width = int(rect.right - rect.left)
        height = int(rect.bottom - rect.top)
        if width <= 0 or height <= 0:
            raise RuntimeError("Windows returned an invalid foreground monitor rectangle.")
        return int(rect.left), int(rect.top), width, height
    except Exception as exc:
        raise RuntimeError(
            f"Windows could not determine the foreground monitor; scanning was skipped: {exc}"
        ) from exc


def windows_absolute_mouse_coords(
    x: int, y: int, virtual_rect: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Normalize screen pixels to 0..65535 across the Windows virtual desktop."""
    left, top, width, height = virtual_rect
    dx = round((x - left) * 65535 / max(1, width - 1))
    dy = round((y - top) * 65535 / max(1, height - 1))
    return max(0, min(65535, int(dx))), max(0, min(65535, int(dy)))


def map_image_point_to_screen(
    x: float, y: float, image_width: int, image_height: int,
    capture_rect: Optional[tuple[int, int, int, int]] = None,
    fallback_size: Optional[tuple[int, int]] = None,
) -> tuple[int, int, tuple[int, int, int, int]]:
    """Map an image-space OCR point to physical screen pixels and bounds.

    capture_rect is (left, top, width, height) of the captured monitor. It
    keeps coordinates accurate on secondary or negative-origin monitors and
    when DPI scaling makes the captured bitmap size differ from monitor metrics.
    """
    width = max(1, int(image_width))
    height = max(1, int(image_height))
    if capture_rect is not None:
        left, top, rect_width, rect_height = capture_rect
        rect_width = max(1, int(rect_width))
        rect_height = max(1, int(rect_height))
        bounds = (int(left), int(top), int(left) + rect_width, int(top) + rect_height)
        screen_x = round(left + x * rect_width / width)
        screen_y = round(top + y * rect_height / height)
        # Keep an edge pixel from rounding onto the exclusive far border.
        screen_x = min(max(screen_x, bounds[0]), bounds[2] - 1)
        screen_y = min(max(screen_y, bounds[1]), bounds[3] - 1)
        return int(screen_x), int(screen_y), bounds
    sw, sh = fallback_size or (width, height)
    sw, sh = int(sw), int(sh)
    return round(x * sw / width), round(y * sh / height), (0, 0, sw, sh)


def nudge_pointer_target(
    x: int, y: int, bounds: tuple[int, int, int, int],
) -> Optional[int]:
    """Pick a one-pixel horizontal nudge that stays inside the desktop bounds."""
    left, top, right, bottom = bounds
    if right - left <= 1:
        return None
    if not (left <= x < right and top <= y < bottom):
        return None
    target_x = x + 1 if x + 1 < right else x - 1
    return target_x if left <= target_x < right else None


def windows_pointer_position() -> tuple[int, int]:
    point = _WinPoint()
    if not _windows_user32().GetCursorPos(ctypes.byref(point)):
        raise RuntimeError(windows_input_error(
            "reading the pointer position", "GetCursorPos failed",
            _windows_last_error(),
        ))
    return int(point.x), int(point.y)


def windows_send_pointer_move(x: int, y: int) -> None:
    left, top, width, height = windows_virtual_screen_rect()
    dx, dy = windows_absolute_mouse_coords(x, y, (left, top, width, height))
    event = _WinInput(type=INPUT_MOUSE)
    event.u.mi = _WinMouseInput(
        dx, dy, 0,
        MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
        0, 0,
    )
    _send_windows_input(event, f"pointer move to ({x}, {y})")


def windows_move_pointer(x: int, y: int) -> None:
    """Move the pointer with absolute SendInput and confirm GetCursorPos applied it."""
    windows_send_pointer_move(x, y)
    deadline = time.monotonic() + 0.25
    actual_x = actual_y = None
    while True:
        actual_x, actual_y = windows_pointer_position()
        if abs(actual_x - x) <= 1 and abs(actual_y - y) <= 1:
            return
        if time.monotonic() >= deadline:
            break
        time.sleep(0.015)
    raise RuntimeError(
        f"Windows accepted the pointer move to ({x}, {y}), but the cursor ended at "
        f"({actual_x}, {actual_y}). Check display scaling, multi-monitor layout, or "
        "whether another app is controlling the pointer."
    )


def windows_confirm_pointer(x: int, y: int, tolerance: int = 2) -> None:
    actual_x, actual_y = windows_pointer_position()
    if abs(actual_x - x) > tolerance or abs(actual_y - y) > tolerance:
        raise RuntimeError(
            f"Windows cursor moved away from ({x}, {y}) to ({actual_x}, {actual_y}) "
            "before the click."
        )


def _send_windows_input(event: _WinInput, action: str) -> None:
    user32 = _windows_user32()
    sent = int(user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_WinInput)))
    if sent != 1:
        error_code = _windows_last_error()
        raise RuntimeError(windows_input_error(
            action, f"SendInput accepted {sent} of 1 events", error_code,
        ))


def _windows_mouse_button_input(down: bool) -> _WinInput:
    event = _WinInput(type=INPUT_MOUSE)
    event.u.mi = _WinMouseInput(
        0, 0, 0,
        MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP,
        0, 0,
    )
    return event


def windows_click_mouse() -> None:
    """Send a left press and release with a short hold, checking each SendInput."""
    _send_windows_input(_windows_mouse_button_input(True), "left-click press")
    try:
        time.sleep(WINDOWS_CLICK_HOLD_SECONDS)
    finally:
        release_error = None
        for _ in range(2):
            try:
                _send_windows_input(_windows_mouse_button_input(False), "left-click release")
                release_error = None
                break
            except RuntimeError as exc:
                release_error = exc
        if release_error is not None:
            raise release_error


def windows_send_e_key(down: bool) -> None:
    """Send E by scan code through SendInput."""
    user32 = _windows_user32()
    scan_code = int(user32.MapVirtualKeyW(VK_E, 0))
    event = _WinInput(type=INPUT_KEYBOARD)
    if scan_code:
        flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
        event.u.ki = _WinKeyboardInput(0, scan_code, flags, 0, 0)
    else:
        flags = 0 if down else KEYEVENTF_KEYUP
        event.u.ki = _WinKeyboardInput(VK_E, 0, flags, 0, 0)
    _send_windows_input(
        event, "E key-down to Roblox" if down else "E key-up to Roblox",
    )


def windows_foreground_process_name() -> str:
    try:
        user32 = _windows_user32()
        kernel32 = _windows_kernel32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        process_id = ctypes.c_uint32()
        if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id)):
            return ""
        if not process_id.value:
            return ""
        handle = kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, 0, process_id.value,
        )
        if not handle:
            return ""
        try:
            size = ctypes.c_uint32(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(
                handle, 0, buffer, ctypes.byref(size),
            ):
                return os.path.basename(buffer.value)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        pass
    return ""


def windows_foreground_window_title() -> str:
    try:
        user32 = _windows_user32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = int(user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        return buffer.value
    except Exception:
        return ""


def windows_foreground_process_id() -> int:
    try:
        user32 = _windows_user32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return 0
        process_id = ctypes.c_uint32()
        if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id)):
            return 0
        return int(process_id.value)
    except Exception:
        return 0


def _windows_token_is_elevated(process_handle) -> Optional[bool]:
    """Return whether an open process handle holds an elevated token."""
    if not process_handle:
        return None
    try:
        advapi32 = _windows_advapi32()
        kernel32 = _windows_kernel32()
        token = ctypes.c_void_p()
        if not advapi32.OpenProcessToken(
            process_handle, TOKEN_QUERY, ctypes.byref(token),
        ):
            return None
        try:
            elevation = _WinTokenElevation()
            returned = ctypes.c_uint32()
            if not advapi32.GetTokenInformation(
                token, TOKEN_ELEVATION, ctypes.byref(elevation),
                ctypes.sizeof(elevation), ctypes.byref(returned),
            ):
                return None
            return bool(elevation.TokenIsElevated)
        finally:
            kernel32.CloseHandle(token)
    except Exception:
        return None


def windows_process_is_elevated(process_id: int) -> Optional[bool]:
    """Return whether a Windows process is elevated, or None if unknown."""
    if not process_id:
        return None
    handle = None
    try:
        kernel32 = _windows_kernel32()
        handle = kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, 0, int(process_id),
        )
        return _windows_token_is_elevated(handle)
    except Exception:
        return None
    finally:
        if handle:
            try:
                _windows_kernel32().CloseHandle(handle)
            except Exception:
                pass


def windows_current_process_is_elevated() -> Optional[bool]:
    """Return whether RTA itself is elevated, or None if unknown."""
    try:
        return _windows_token_is_elevated(_windows_kernel32().GetCurrentProcess())
    except Exception:
        return None


def windows_input_blocked_by_uipi() -> bool:
    """Return True when UIPI silently blocks input to the foreground app.

    A non-elevated process cannot inject input into an elevated foreground
    window, and SendInput may still report success. Only report a definite
    mismatch; unknown elevation never blocks input.
    """
    process_id = windows_foreground_process_id()
    if not process_id:
        return False
    if windows_process_is_elevated(process_id) is not True:
        return False
    return windows_current_process_is_elevated() is False


def windows_shell_execute_runas(
    executable: str, parameters: str = "", directory: str = "",
) -> tuple[bool, str]:
    """Start another process elevated through the Windows UAC prompt."""
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteW.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
            ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int,
        ]
        shell32.ShellExecuteW.restype = ctypes.c_ssize_t
        result = int(shell32.ShellExecuteW(
            None, "runas", executable, parameters, directory, 1,
        ))
    except Exception as exc:
        return False, f"Windows could not request administrator rights: {exc}"
    if result > 32:
        return True, ""
    error_code = _windows_last_error()
    if result == 5 or error_code == 1223:
        return False, (
            "Restarting as administrator was cancelled or Windows denied the request."
        )
    detail = f"Windows ShellExecute returned {result}"
    if error_code:
        reason = ""
        formatter = getattr(ctypes, "FormatError", None)
        if formatter is not None:
            try:
                reason = str(formatter(error_code) or "").strip()
            except Exception:
                reason = ""
        detail += f" (error {error_code}{': ' + reason if reason else ''})"
    return False, detail + "."


def macos_capture_display(quartz) -> tuple[int, Optional[tuple[int, int, int, int]]]:
    """Return (display_id, rect) for the display holding the Roblox window.

    The Windows path already screenshots the monitor with the Roblox window;
    doing the same on macOS keeps scans and clicks correct when Roblox runs on
    a secondary display. rect is the display's (left, top, width, height) in
    screen points, the same space clicks use; (main display, None) keeps the
    previous main-display fallback when window or display info is unavailable.
    """
    main = quartz.CGMainDisplayID()
    try:
        windows = quartz.CGWindowListCopyWindowInfo(
            quartz.kCGWindowListOptionOnScreenOnly
            | quartz.kCGWindowListExcludeDesktopElements,
            quartz.kCGNullWindowID,
        ) or []
    except Exception:
        windows = []
    center = None
    best_area = 0.0
    for window in windows:
        try:
            owner = str(window.get(quartz.kCGWindowOwnerName, "") or "")
            if "roblox" not in owner.lower():
                continue
            bounds = window.get(quartz.kCGWindowBounds) or {}
            width = float(bounds.get("Width", 0) or 0)
            height = float(bounds.get("Height", 0) or 0)
            left = float(bounds.get("X", 0) or 0)
            top = float(bounds.get("Y", 0) or 0)
        except Exception:
            continue
        if width < 40 or height < 40:
            continue
        area = width * height
        if area > best_area:
            best_area = area
            center = (left + width / 2.0, top + height / 2.0)
    if center is None:
        return main, None
    try:
        result = quartz.CGGetActiveDisplayList(64, None, None)
        ids = result[1] if len(result) > 1 and result[1] is not None else ()
        count = int(result[2]) if len(result) > 2 and result[2] else len(ids)
        for index in range(min(count, len(ids))):
            display_id = int(ids[index])
            bounds = quartz.CGDisplayBounds(display_id)
            left, top = float(bounds.origin.x), float(bounds.origin.y)
            width, height = float(bounds.size.width), float(bounds.size.height)
            if width <= 0 or height <= 0:
                continue
            if left <= center[0] < left + width and top <= center[1] < top + height:
                return display_id, (
                    int(round(left)), int(round(top)),
                    int(round(width)), int(round(height)),
                )
    except Exception:
        return main, None
    return main, None


def capture_screen_with_rect() -> tuple[np.ndarray, Optional[tuple[int, int, int, int]]]:
    """Capture the active display and return its screen rect on Windows."""
    if sys.platform == "darwin":
        # Capture in-process so macOS evaluates Screen Recording access for the
        # RTA app itself instead of a child `screencapture` command.
        import Quartz

        if not Quartz.CGPreflightScreenCaptureAccess():
            Quartz.CGRequestScreenCaptureAccess()
        if not Quartz.CGPreflightScreenCaptureAccess():
            raise PermissionError(
                "macOS reports that Radiant Task Assistant does not currently have Screen Recording access."
            )

        # The scanner thread has no NSAutoreleasePool draining it, so without
        # one every capture's autoreleased objects (and their full-frame
        # WindowServer IOSurfaces) accumulate until the app quits -- that
        # grew WindowServer to tens of GB. Drain a pool per capture instead.
        # Dropping the Python references below is what releases the CGImage
        # (PyObjC owns it and CFReleases on dealloc); do not also call
        # CGImageRelease manually, which double-frees and crashes.
        from AppKit import NSBitmapImageRep
        from Foundation import NSAutoreleasePool

        display_id, display_rect = macos_capture_display(Quartz)
        cg_image = bitmap = pixels = rgba = None
        pool = NSAutoreleasePool.alloc().init()
        try:
            cg_image = Quartz.CGDisplayCreateImage(display_id)
            if cg_image is None:
                raise RuntimeError("CoreGraphics could not capture the main display.")
            bitmap = NSBitmapImageRep.alloc().initWithCGImage_(cg_image)
            width, height = bitmap.pixelsWide(), bitmap.pixelsHigh()
            row_bytes = bitmap.bytesPerRow()
            if width <= 0 or height <= 0 or bitmap.bitsPerPixel() != 32:
                raise RuntimeError("CoreGraphics returned an unsupported screen image format.")
            pixels = np.frombuffer(bitmap.bitmapData(), dtype=np.uint8)
            pixels = pixels[:height * row_bytes].reshape(height, row_bytes)
            rgba = pixels[:, :width * 4].reshape(height, width, 4)
            # cvtColor returns an owning copy, so it stays valid after the
            # bitmap, CGImage, and pool are released in the finally block.
            return cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR), display_rect
        finally:
            rgba = pixels = bitmap = cg_image = None
            # Deallocating the pool drains it. Do not call pool.drain() too:
            # PyObjC also releases the pool on dealloc, so that double-releases.
            del pool

    if sys.platform == "win32":
        # Screenshot the monitor containing the foreground Roblox window so
        # secondary monitors, negative origins, and mixed sizes all map back
        # to the right screen coordinates.
        from PIL import ImageGrab

        left, top, width, height = windows_monitor_rect()
        try:
            shot = ImageGrab.grab(
                bbox=(left, top, left + width, top + height),
                all_screens=True,
            )
        except Exception as exc:
            raise RuntimeError(
                f"Windows could not capture the monitor at ({left}, {top}) "
                f"size {width}x{height}: {exc}"
            ) from exc
        image = cv2.cvtColor(np.array(shot), cv2.COLOR_RGB2BGR)
        return image, (left, top, width, height)

    shot = pyautogui.screenshot()
    return cv2.cvtColor(np.array(shot), cv2.COLOR_RGB2BGR), None


def capture_screen() -> np.ndarray:
    image, _rect = capture_screen_with_rect()
    return image


# --- Backend contracts and implementations -----------------------------------


class CaptureBackend(Protocol):
    """A screen-capture implementation that also reports its screen rect."""

    def capture(self) -> tuple[np.ndarray, Optional[tuple[int, int, int, int]]]:
        ...


class InputBackend(Protocol):
    """Pointer input with platform-appropriate verification."""

    def pointer_position(self) -> tuple[int, int]:
        ...

    def bounds(self) -> tuple[int, int, int, int]:
        """Return (left, top, right, bottom) of the desktop input area."""
        ...

    def move_pointer(self, x: int, y: int) -> None:
        ...

    def confirm_pointer(self, x: int, y: int) -> None:
        ...

    def click(self) -> None:
        ...

    def key_e(self, down: bool) -> None:
        """Press or release E through the platform input path."""
        ...


class DefaultCaptureBackend:
    def capture(self) -> tuple[np.ndarray, Optional[tuple[int, int, int, int]]]:
        return capture_screen_with_rect()


class WindowsInputBackend:
    def pointer_position(self) -> tuple[int, int]:
        return windows_pointer_position()

    def bounds(self) -> tuple[int, int, int, int]:
        left, top, width, height = windows_virtual_screen_rect()
        return left, top, left + width, top + height

    def move_pointer(self, x: int, y: int) -> None:
        windows_move_pointer(x, y)

    def confirm_pointer(self, x: int, y: int) -> None:
        windows_confirm_pointer(x, y)

    def click(self) -> None:
        windows_click_mouse()

    def key_e(self, down: bool) -> None:
        windows_send_e_key(down)


class PyAutoGUIInputBackend:
    """macOS (and fallback) pointer input using PyAutoGUI."""

    def pointer_position(self) -> tuple[int, int]:
        x, y = pyautogui.position()
        return int(x), int(y)

    def bounds(self) -> tuple[int, int, int, int]:
        width, height = pyautogui.size()
        return 0, 0, int(width), int(height)

    def move_pointer(self, x: int, y: int) -> None:
        for _ in range(2):
            pyautogui.moveTo(x, y, _pause=False)
            deadline = time.monotonic() + 0.2
            while True:
                px, py = pyautogui.position()
                if abs(px - x) <= 1 and abs(py - y) <= 1:
                    return
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.02)
        raise RuntimeError(
            f"The system did not apply the pointer move to ({x}, {y}). "
            "macOS may be missing Accessibility trust; quit and reopen RTA after granting it."
        )

    def confirm_pointer(self, x: int, y: int) -> None:
        # PyAutoGUI moves are verified inside move_pointer; nothing else to check.
        return None

    def click(self) -> None:
        pyautogui.click(_pause=False)

    def key_e(self, down: bool) -> None:
        if down:
            pyautogui.keyDown("e", _pause=False)
        else:
            pyautogui.keyUp("e", _pause=False)


def create_capture_backend() -> CaptureBackend:
    return DefaultCaptureBackend()


def create_input_backend() -> InputBackend:
    if sys.platform == "win32":
        return WindowsInputBackend()
    return PyAutoGUIInputBackend()


# --- Keeping the machine awake while scanning --------------------------------
#
# A sleeping Mac freezes the scanner thread and drops the game's connection, so
# scanning would stop silently. These assertions ask the OS to stay awake while
# a scan session runs; they do not stop the user from sleeping it manually.

_IOKIT_FRAMEWORK = "/System/Library/Frameworks/IOKit.framework/IOKit"
_COREFOUNDATION_FRAMEWORK = (
    "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
)
_kIOPMAssertionLevelOn = 255
_kCFStringEncodingUTF8 = 0x08000100
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _macos_iokit():
    """Load IOKit and CoreFoundation with the signatures IOPM needs.

    IOPMAssertionCreateWithName takes CFStringRef arguments, so the assertion
    type and reason must be real CFStrings. Passing c_char_p crashes the
    process rather than returning an error.
    """
    iokit = ctypes.CDLL(_IOKIT_FRAMEWORK)
    iokit.IOPMAssertionCreateWithName.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    iokit.IOPMAssertionCreateWithName.restype = ctypes.c_int
    iokit.IOPMAssertionRelease.argtypes = [ctypes.c_uint32]
    iokit.IOPMAssertionRelease.restype = ctypes.c_int
    core_foundation = ctypes.CDLL(_COREFOUNDATION_FRAMEWORK)
    core_foundation.CFStringCreateWithCString.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32,
    ]
    core_foundation.CFStringCreateWithCString.restype = ctypes.c_void_p
    core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
    return iokit, core_foundation


def macos_create_sleep_assertion(reason: str = "Radiant Task Assistant is scanning") -> int:
    """Hold a "don't idle-sleep" assertion; returns its id, or 0 on failure."""
    core_foundation = None
    strings = []
    try:
        iokit, core_foundation = _macos_iokit()
        for text in (b"PreventUserIdleSystemSleep", reason.encode("utf-8", "replace")):
            string = core_foundation.CFStringCreateWithCString(
                None, text, _kCFStringEncodingUTF8
            )
            if not string:
                return 0
            strings.append(string)
        assertion_id = ctypes.c_uint32(0)
        status = iokit.IOPMAssertionCreateWithName(
            strings[0], _kIOPMAssertionLevelOn, strings[1],
            ctypes.byref(assertion_id),
        )
        return int(assertion_id.value) if status == 0 else 0
    except Exception:
        return 0
    finally:
        if core_foundation is not None:
            for string in strings:
                try:
                    core_foundation.CFRelease(string)
                except Exception:
                    pass


def macos_release_sleep_assertion(assertion_id: int) -> None:
    if not assertion_id:
        return
    try:
        iokit, _core_foundation = _macos_iokit()
        iokit.IOPMAssertionRelease(int(assertion_id))
    except Exception:
        pass


def windows_set_awake(awake: bool) -> bool:
    """Keep the session awake with SetThreadExecutionState."""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetThreadExecutionState.argtypes = [ctypes.c_uint32]
        kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if awake else ES_CONTINUOUS
        return bool(kernel32.SetThreadExecutionState(flags))
    except Exception:
        return False


class SleepBlocker:
    """Hold a system-sleep assertion while scanning, and release it on stop."""

    def __init__(self, emit=None):
        self.emit = emit or (lambda _message: None)
        self.assertion_id = 0
        self.active = False

    def start(self) -> bool:
        if self.active:
            return True
        if sys.platform == "darwin":
            self.assertion_id = macos_create_sleep_assertion()
            self.active = bool(self.assertion_id)
        elif sys.platform == "win32":
            self.active = windows_set_awake(True)
        else:
            self.active = False
        if self.active:
            self.emit(
                "Keeping this Mac awake while scanning so the game's connection "
                "is not dropped by system sleep."
            )
        else:
            self.emit(
                "Could not hold a sleep assertion; this machine may idle-sleep "
                "and drop the game's connection while scanning."
            )
        return self.active

    def stop(self) -> None:
        if not self.active:
            return
        self.active = False
        if sys.platform == "darwin":
            macos_release_sleep_assertion(self.assertion_id)
            self.assertion_id = 0
        elif sys.platform == "win32":
            windows_set_awake(False)
