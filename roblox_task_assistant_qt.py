#!/usr/bin/env python3
"""Qt interface for Radiant Task Assistant. Scanner behavior lives in the existing module."""
from __future__ import annotations

import os
import random
import html
import ctypes
import json
import math
import queue
import re
import shutil
import subprocess
import sys
import collections
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pyautogui
try:
    from AppKit import (
        NSEvent, NSApplication, NSInformationalRequest, NSWorkspace,
        NSEventMaskKeyDown, NSEventMaskKeyUp, NSEventMaskFlagsChanged,
        NSEventMaskMouseMoved, NSEventMaskLeftMouseDown, NSEventMaskLeftMouseUp,
        NSEventMaskRightMouseDown, NSEventMaskRightMouseUp,
        NSEventMaskOtherMouseDown, NSEventMaskOtherMouseUp, NSEventMaskScrollWheel,
        NSEventMaskLeftMouseDragged, NSEventMaskRightMouseDragged,
        NSEventMaskOtherMouseDragged,
        NSEventTypeKeyDown, NSEventTypeKeyUp, NSEventTypeFlagsChanged,
        NSEventTypeMouseMoved, NSEventTypeLeftMouseDown, NSEventTypeLeftMouseUp,
        NSEventTypeRightMouseDown, NSEventTypeRightMouseUp,
        NSEventTypeOtherMouseDown, NSEventTypeOtherMouseUp, NSEventTypeScrollWheel,
        NSEventTypeLeftMouseDragged, NSEventTypeRightMouseDragged,
        NSEventTypeOtherMouseDragged,
        NSEventModifierFlagCommand, NSEventModifierFlagControl,
        NSEventModifierFlagOption, NSEventModifierFlagShift,
    )
except ImportError:
    NSEvent = None
    NSApplication = None
    NSWorkspace = None
    NSInformationalRequest = 0
    NSEventMaskKeyDown = 0
    NSEventMaskKeyUp = 0
    NSEventMaskFlagsChanged = 0
    NSEventMaskMouseMoved = 0
    NSEventMaskLeftMouseDown = 0
    NSEventMaskLeftMouseUp = 0
    NSEventMaskRightMouseDown = 0
    NSEventMaskRightMouseUp = 0
    NSEventMaskOtherMouseDown = 0
    NSEventMaskOtherMouseUp = 0
    NSEventMaskScrollWheel = 0
    NSEventMaskLeftMouseDragged = 0
    NSEventMaskRightMouseDragged = 0
    NSEventMaskOtherMouseDragged = 0
    NSEventTypeKeyDown = 0
    NSEventTypeKeyUp = 0
    NSEventTypeFlagsChanged = 0
    NSEventTypeMouseMoved = 0
    NSEventTypeLeftMouseDown = 0
    NSEventTypeLeftMouseUp = 0
    NSEventTypeRightMouseDown = 0
    NSEventTypeRightMouseUp = 0
    NSEventTypeOtherMouseDown = 0
    NSEventTypeOtherMouseUp = 0
    NSEventTypeScrollWheel = 0
    NSEventTypeLeftMouseDragged = 0
    NSEventTypeRightMouseDragged = 0
    NSEventTypeOtherMouseDragged = 0
    NSEventModifierFlagCommand = 0
    NSEventModifierFlagControl = 0
    NSEventModifierFlagOption = 0
    NSEventModifierFlagShift = 0
try:
    import Quartz
except ImportError:
    Quartz = None
try:
    from HIServices import (
        AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt,
    )
except ImportError:
    AXIsProcessTrusted = None
    AXIsProcessTrustedWithOptions = None
    kAXTrustedCheckOptionPrompt = ""
if sys.platform == "win32":
    try:
        from pynput import keyboard as pynput_keyboard, mouse as pynput_mouse
    except ImportError:
        pynput_keyboard = None
        pynput_mouse = None
else:
    pynput_keyboard = None
    pynput_mouse = None
from PySide6.QtCore import (
    Qt, QCoreApplication, QEvent, QTimer, QPropertyAnimation, QParallelAnimationGroup, QEasingCurve, Property,
    QSettings, QStandardPaths, Signal, QObject, QPoint, QSize, QUrl,
)
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QIcon, QImage, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QRadialGradient, QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication, QAbstractSpinBox, QBoxLayout, QCheckBox, QDialog, QFileDialog, QFrame,
    QGraphicsBlurEffect, QGraphicsEffect, QGraphicsOpacityEffect,
    QGraphicsPixmapItem, QGraphicsScene, QGridLayout, QLayout,
    QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea,
    QStackedLayout, QStackedWidget, QTextBrowser, QTextEdit, QVBoxLayout, QWidget, QSizePolicy,
    QSpinBox, QComboBox, QRadioButton, QButtonGroup, QSlider, QStyle, QStyleOptionSlider,
)
from PySide6.QtCore import QPointF, QRect, QRectF

from roblox_task_assistant import (
    APP_NAME, APP_VERSION, MACOS_BUNDLE_ID, TaskAssistant,
    WINDOWS_UIPI_MESSAGE_PREFIX, capture_screen,
    macos_accessibility_granted, macos_screen_permission_help,
)
from auto_updater import download_latest_update, schedule_install_and_restart
from rta_platform import windows_foreground_process_id, windows_shell_execute_runas
import rta_theme

GITHUB_REPOSITORY = "jurritskyy/Radiant-Task-Assistant"
GITHUB_REPOSITORY_URL = f"https://github.com/{GITHUB_REPOSITORY}"

SOUND_VOLUME_LABELS = {
    1: "Very quiet", 2: "Quiet", 3: "Soft", 4: "Medium", 5: "Loud", 6: "Full",
}
MACOS_SOUND_VOLUME_LEVELS = {
    1: "0.15", 2: "0.25", 3: "0.35", 4: "0.50", 5: "0.65", 6: "0.80",
}
WINDOWS_SOUND_VOLUME_LEVELS = {
    1: 150, 2: 250, 3: 350, 4: 500, 5: 650, 6: 800,
}

MACRO_FILE_FORMAT = "rta-macro"
MACRO_FILE_VERSION = 1
MACRO_MAX_EVENTS = 50_000
MACRO_MAX_DURATION = 20 * 60
MACRO_MOUSE_SAMPLE_INTERVAL = 0.033
MACRO_MOUSE_MIN_DISTANCE = 3.0
MACRO_PLAYBACK_COUNTDOWN = 3
FOCUS_GUARD_POLL_MS = 100
MACRO_MODIFIER_KEYS = {"shift", "ctrl", "alt", "meta"}
MACRO_EVENT_KINDS = {
    "key_down", "key_up", "mouse_move", "mouse_down", "mouse_up", "scroll",
}

# Physical ANSI key codes mapped to pyautogui-compatible names. Holding Shift
# still produces the same physical macro key, which is what games expect.
MACOS_KEYCODE_KEYS = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c",
    9: "v", 10: "`", 11: "b", 12: "q", 13: "w", 14: "e", 15: "r", 16: "y",
    17: "t", 18: "1", 19: "2", 20: "3", 21: "4", 22: "6", 23: "5", 24: "=",
    25: "9", 26: "7", 27: "-", 28: "8", 29: "0", 30: "]", 31: "o", 32: "u",
    33: "[", 34: "i", 35: "p", 36: "enter", 37: "l", 38: "j", 39: "'",
    40: "k", 41: ";", 42: "\\", 43: ",", 44: "/", 45: "n", 46: "m", 47: ".",
    48: "tab", 49: "space", 50: "`", 51: "backspace", 53: "esc",
    54: "meta", 55: "meta", 56: "shift", 57: "capslock", 58: "alt",
    59: "ctrl", 60: "shift", 61: "alt", 62: "ctrl", 64: "f17",
    65: "num.", 67: "num*", 69: "num+", 75: "num/", 76: "enter", 78: "num-",
    79: "f18", 80: "f19", 81: "num=", 82: "num0", 83: "num1", 84: "num2",
    85: "num3", 86: "num4", 87: "num5", 88: "num6", 89: "num7", 90: "num8",
    91: "num9", 92: "f20", 96: "f5", 97: "f6", 98: "f7", 99: "f3",
    100: "f8", 101: "f9", 103: "f11", 105: "f13", 106: "f16", 107: "f14",
    109: "f10", 111: "f12", 113: "f15", 115: "home", 116: "pageup",
    117: "delete", 118: "f4", 119: "end", 120: "f2", 121: "pagedown",
    122: "f1", 123: "left", 124: "right", 125: "down", 126: "up",
}

MACOS_MODIFIER_KEYCODES = {
    54: ("meta", "command"),
    55: ("meta", "command"),
    56: ("shift", "shift"),
    58: ("alt", "option"),
    59: ("ctrl", "control"),
    60: ("shift", "shift"),
    61: ("alt", "option"),
    62: ("ctrl", "control"),
}

MACRO_KEY_LABELS = {
    "meta": "⌘" if sys.platform == "darwin" else "Win",
    "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift",
    "space": "Space", "enter": "Enter", "tab": "Tab", "esc": "Esc",
    "backspace": "Backspace", "delete": "Delete", "insert": "Insert",
    "home": "Home", "end": "End", "pageup": "Page Up", "pagedown": "Page Down",
    "up": "↑", "down": "↓", "left": "←", "right": "→",
    "capslock": "Caps Lock", "numlock": "Num Lock",
}


def macro_time_label(seconds):
    """Compact duration text for macro status labels."""
    seconds = float(seconds or 0)
    if not math.isfinite(seconds):
        seconds = 0.0
    seconds = max(0.0, seconds)
    if seconds < 59.95:
        return f"{seconds:.1f}s"
    total = int(round(seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def rta_app_is_frontmost() -> bool:
    """Return True while RTA itself is the focused application.

    The autoclicker and Macro Recorder only act while another app is in front,
    so their synthetic input can never land on RTA's own window.
    """
    if sys.platform == "win32":
        try:
            return windows_foreground_process_id() == os.getpid()
        except Exception:
            return False
    try:
        app = QApplication.instance()
        if app is not None and app.applicationState() == Qt.ApplicationState.ApplicationActive:
            return True
    except Exception:
        pass
    if sys.platform == "darwin":
        try:
            front = (
                NSWorkspace.sharedWorkspace().frontmostApplication()
                if NSWorkspace is not None else None
            )
            if front is not None:
                return int(front.processIdentifier()) == os.getpid()
        except Exception:
            pass
    return False


def build_windows_elevation_restart_command():
    """Return (executable, parameters, directory) for an elevated Windows relaunch."""
    if getattr(sys, "frozen", False):
        executable = sys.executable
        arguments = list(sys.argv[1:])
        directory = str(Path(sys.executable).resolve().parent)
    else:
        executable = sys.executable
        script = str(Path(__file__).resolve())
        arguments = [script, *sys.argv[1:]]
        directory = str(Path(__file__).resolve().parent)
    return executable, subprocess.list2cmdline(arguments), directory


def windows_restart_as_administrator():
    """Ask Windows to relaunch RTA at the same privilege level as Roblox."""
    if sys.platform != "win32":
        return False, "This option is only available on Windows."
    executable, parameters, directory = build_windows_elevation_restart_command()
    return windows_shell_execute_runas(executable, parameters, directory)


def uptime_clock_text(seconds):
    """HH:MM:SS uptime text, with a day prefix for long sessions."""
    seconds = float(seconds or 0)
    if not math.isfinite(seconds):
        seconds = 0.0
    total = max(0, int(seconds))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    clock = f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{days}d {clock}" if days else clock


def open_tesseract_installer():
    """Open a visible, user-confirmed Tesseract install path for this platform."""
    if sys.platform == "darwin":
        brew = next((path for path in (
            "/opt/homebrew/bin/brew", "/usr/local/bin/brew",
        ) if os.path.isfile(path)), None)
        if not brew:
            QDesktopServices.openUrl(QUrl("https://brew.sh/"))
            return False, "Homebrew is not installed. Install Homebrew, then choose Install Tesseract again."

        fd, script_path = tempfile.mkstemp(prefix="rta-install-tesseract-", suffix=".command")
        script = (
            "#!/bin/zsh\n"
            f'"{brew}" install tesseract\n'
            "result=$?\n"
            "echo\n"
            "if [ $result -eq 0 ]; then\n"
            '  echo "Tesseract installed. Quit and reopen Radiant Task Assistant."\n'
            "else\n"
            '  echo "Installation did not complete. Review the error above."\n'
            "fi\n"
            'read -k 1 "?Press any key to close this window..."\n'
            'rm -f -- "$0"\n'
        )
        with os.fdopen(fd, "w", encoding="utf-8") as installer:
            installer.write(script)
        os.chmod(script_path, 0o700)
        try:
            subprocess.Popen(["open", script_path])
        except OSError as exc:
            try:
                os.unlink(script_path)
            except OSError:
                pass
            return False, f"Could not open Terminal for installation: {exc}"
        return True, "Terminal opened to install Tesseract with Homebrew. Reopen RTA when installation finishes."

    if sys.platform == "win32":
        winget = shutil.which("winget")
        if winget:
            try:
                subprocess.Popen(
                    ["cmd.exe", "/k", "winget install --id UB-Mannheim.TesseractOCR --exact"],
                    creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
                )
            except OSError as exc:
                return False, f"Could not open a command window for installation: {exc}"
            return True, "A command window opened to install Tesseract. Reopen RTA when installation finishes."
        QDesktopServices.openUrl(QUrl("https://github.com/UB-Mannheim/tesseract/wiki"))
        return False, "Windows Package Manager (winget) was not found. The Tesseract Windows installer page was opened."

    return False, "Automatic installation is not configured for this operating system."


def latest_repository_version():
    """Download the latest platform package if a newer public release exists."""
    return download_latest_update(APP_VERSION)


MACOS_TCC_SERVICES = ("ScreenCapture", "Accessibility", "ListenEvent")
MACOS_TCC_BY_PERMISSION = {
    "screen": "ScreenCapture",
    "accessibility": "Accessibility",
    "input": "ListenEvent",
}
MACOS_PRIVACY_PANES = {
    "screen": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
    "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "input": "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent",
}


def macos_screen_recording_granted():
    if sys.platform != "darwin" or Quartz is None:
        return None
    try:
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        return None


def macos_input_monitoring_state():
    """Return granted/denied/unknown for Input Monitoring, or None off macOS."""
    if sys.platform != "darwin":
        return None
    try:
        iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        iokit.IOHIDCheckAccess.argtypes = [ctypes.c_uint32]
        iokit.IOHIDCheckAccess.restype = ctypes.c_uint32
        # kIOHIDRequestTypeListenEvent = 1; access types are granted/denied/unknown.
        return {0: "granted", 1: "denied", 2: "unknown"}.get(iokit.IOHIDCheckAccess(1), "unknown")
    except Exception:
        return None


def request_macos_input_monitoring():
    """Trigger the Input Monitoring prompt and return the resulting state."""
    if sys.platform != "darwin":
        return None
    try:
        iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        iokit.IOHIDRequestAccess.argtypes = [ctypes.c_uint32]
        iokit.IOHIDRequestAccess.restype = ctypes.c_bool
        iokit.IOHIDRequestAccess(1)  # kIOHIDRequestTypeListenEvent
    except Exception:
        pass
    return macos_input_monitoring_state()


def macos_permission_snapshot():
    return {
        "screen": macos_screen_recording_granted(),
        "accessibility": macos_accessibility_granted(),
        "input": macos_input_monitoring_state(),
    }


def macos_permission_status_text(status, key):
    value = status.get(key)
    if key == "input":
        return {"granted": "Granted", "denied": "Not granted", "unknown": "Not requested"}.get(
            value, "Unknown"
        )
    if value is None:
        return "Unknown"
    return "Granted" if value else "Not granted"


def open_macos_privacy_settings(service, register_accessibility=True):
    """Open the matching Privacy & Security pane, registering Accessibility first."""
    if service == "accessibility" and register_accessibility and AXIsProcessTrustedWithOptions is not None:
        try:
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        except Exception:
            pass
    url = MACOS_PRIVACY_PANES.get(service)
    return bool(url and QDesktopServices.openUrl(QUrl(url)))


def reset_macos_permissions(services=None, bundle_id=MACOS_BUNDLE_ID):
    """Clear stale TCC rows for RTA only, returning a list of failures."""
    errors = []
    for service in services or MACOS_TCC_SERVICES:
        try:
            result = subprocess.run(
                ["/usr/bin/tccutil", "reset", service, bundle_id],
                text=True, capture_output=True, timeout=20,
            )
        except Exception as exc:
            errors.append(f"{service}: {exc}")
            continue
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            errors.append(f"{service}: {detail or f'tccutil exited with {result.returncode}'}")
    return errors


def relaunch_app():
    """Start a fresh copy so macOS re-evaluates the current TCC records."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return False
    try:
        bundle = Path(sys.executable).resolve().parents[2]
        subprocess.run(
            ["/usr/bin/open", "-n", str(bundle)],
            check=True, capture_output=True, timeout=15,
        )
    except Exception:
        return False
    return True


def show_macos_screen_capture_failure(exc, parent=None):
    """Explain a missing Screen Recording grant and offer a stale-record repair.

    Shown as an in-window dialog over the main window, like every other
    app popup, so the first-run permission flow matches the rest of RTA.
    """
    status = macos_permission_snapshot()
    settings = QSettings("RobloxTaskAssistant", "RobloxTaskAssistant")
    dialog = InWindowDialog(parent)
    dialog.setWindowTitle("Screen Recording permission needed")
    dialog.setObjectName("updatePrompt")
    dialog.setFixedWidth(470)
    dialog.apply_theme_styles()
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(8)
    title = QLabel("Screen Recording permission needed")
    title.setObjectName("promptTitle")
    layout.addWidget(title)
    detail = QLabel(
        "RTA could not read the screen. If the toggle is already on in System Settings, macOS is "
        "matching a permission record from an older RTA build.\n\n"
        f"Screen Recording: <b>{macos_permission_status_text(status, 'screen')}</b><br><br>"
        "Turn RTA on under System Settings > Privacy & Security > Screen & System Audio Recording, "
        "then quit and reopen RTA. If RTA is not listed, click + and choose it from Applications."
    )
    detail.setObjectName("promptDetail")
    detail.setWordWrap(True)
    detail.setTextFormat(Qt.TextFormat.RichText)
    layout.addWidget(detail)
    error_label = QLabel(str(exc))
    error_label.setObjectName("promptDetail")
    error_label.setWordWrap(True)
    layout.addWidget(error_label)
    actions = QHBoxLayout()
    actions.setSpacing(8)
    actions.addStretch(1)
    close_button = AnimatedButton("Close")
    open_button = AnimatedButton("Open Settings")
    open_button.setObjectName("enableUpdates")
    restart_button = None
    repair_button = None
    if getattr(sys, "frozen", False):
        restart_button = AnimatedButton("Restart RTA")
        restart_button.setObjectName("textAction")
        restart_button.setToolTip("Quit and reopen RTA so macOS applies a new Screen Recording grant")
        repair_button = AnimatedButton("Repair")
        repair_button.setObjectName("textAction")
        repair_button.setToolTip(
            "Only use this if Screen Recording already looks enabled but RTA still cannot read the screen"
        )
        actions.addWidget(repair_button)
    actions.addWidget(close_button)
    if restart_button is not None:
        actions.addWidget(restart_button)
    actions.addWidget(open_button)
    layout.addSpacing(4)
    layout.addLayout(actions)

    def open_settings():
        if not open_macos_privacy_settings("screen"):
            show_app_alert(
                dialog, "Open System Settings",
                "Open System Settings > Privacy & Security > Screen & System Audio Recording manually.",
            )

    def restart():
        if relaunch_app():
            dialog.accept()
            QApplication.quit()
            return
        show_app_alert(
            dialog, "Restart RTA",
            "Quit RTA and reopen it from Applications so macOS applies the permission change.",
        )

    def repair():
        if not ask_app_confirmation(
            dialog,
            "Reset RTA's Screen Recording permission?",
            "Repair removes RTA's macOS Screen Recording record. You will need to enable it again "
            "after RTA reopens.\n\nOnly continue if the toggle already looks enabled but RTA still "
            "cannot read the screen. If you just enabled it, choose Restart RTA instead.",
            "Repair",
        ):
            return
        errors = reset_macos_permissions(["ScreenCapture"])
        if errors:
            show_app_alert(
                dialog, "Permission repair failed",
                "RTA could not clear its old Screen Recording record:\n\n" + "\n".join(errors)
                + "\n\nYou can run this in Terminal instead:\n"
                f"tccutil reset ScreenCapture {MACOS_BUNDLE_ID}",
            )
            return
        settings.setValue("macos_permissions_working", False)
        settings.setValue("macos_permission_setup_shown", False)
        settings.setValue("macos_permission_repair_pending", True)
        settings.sync()
        if relaunch_app():
            dialog.accept()
            QApplication.quit()
            return
        show_app_alert(
            dialog, "Permissions reset",
            "RTA's old Screen Recording record was cleared. Quit RTA, reopen it, and enable "
            "Screen Recording in System Settings.",
        )
        dialog.reject()

    close_button.clicked.connect(dialog.reject)
    open_button.clicked.connect(open_settings)
    if restart_button is not None:
        restart_button.clicked.connect(restart)
    if repair_button is not None:
        repair_button.clicked.connect(repair)
    return dialog.exec()


class UpdateCheckSignals(QObject):
    finished = Signal(object)


class AnimatedButton(QPushButton):
    """Button with smooth hover sheen, press feedback and click ripple.

    The stylesheet still supplies the base colours and hover states; these
    layers add motion on top at a low alpha so text stays crisp. They only
    paint while an interaction is animating, so idle and scrolling cost
    nothing extra.
    """

    RIPPLE_MS = 380

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hover_level = 0.0
        self._press_level = 0.0
        self._pulse_level = 0.0
        self._ripples = []
        self._ripple_timer = QTimer(self)
        self._ripple_timer.setInterval(16)
        self._ripple_timer.timeout.connect(self._advance_ripples)
        self._hover_animation = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_animation = QPropertyAnimation(self, b"pressLevel", self)
        self._press_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pulse_animation = QPropertyAnimation(self, b"pulseLevel", self)
        self._pulse_animation.setDuration(320)
        self._pulse_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_hover_level(self):
        return self._hover_level

    def _set_hover_level(self, value):
        self._hover_level = max(0.0, min(1.0, float(value)))
        self.update()

    hoverLevel = Property(float, _get_hover_level, _set_hover_level)

    def _get_press_level(self):
        return self._press_level

    def _set_press_level(self, value):
        self._press_level = max(0.0, min(1.0, float(value)))
        self.update()

    pressLevel = Property(float, _get_press_level, _set_press_level)

    def _get_pulse_level(self):
        return self._pulse_level

    def _set_pulse_level(self, value):
        self._pulse_level = max(0.0, min(1.0, float(value)))
        self.update()

    pulseLevel = Property(float, _get_pulse_level, _set_pulse_level)

    @staticmethod
    def _animate_level(animation, current, target, duration):
        animation.stop()
        animation.setDuration(duration)
        animation.setStartValue(float(current))
        animation.setEndValue(float(target))
        animation.start()

    def pulse(self):
        """Flash the button once, used when switching to an active tab."""
        self._pulse_animation.stop()
        self._pulse_level = 1.0
        self._pulse_animation.setStartValue(1.0)
        self._pulse_animation.setEndValue(0.0)
        self._pulse_animation.start()
        self.update()

    def enterEvent(self, event):
        if self.isEnabled():
            self._animate_level(
                self._hover_animation, self._hover_level, 1.0, 170
            )
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate_level(self._hover_animation, self._hover_level, 0.0, 220)
        self._animate_level(self._press_animation, self._press_level, 0.0, 140)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._start_ripple(event.position())
            self._animate_level(
                self._press_animation, self._press_level, 1.0, 90
            )
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._animate_level(
                self._press_animation, self._press_level, 0.0, 180
            )
        super().mouseReleaseEvent(event)

    def _start_ripple(self, position):
        self._ripples.append([float(position.x()), float(position.y()), time.monotonic()])
        if not self._ripple_timer.isActive():
            self._ripple_timer.start()

    def _advance_ripples(self):
        now = time.monotonic()
        lifetime = self.RIPPLE_MS / 1000.0
        self._ripples = [
            ripple for ripple in self._ripples if now - ripple[2] < lifetime
        ]
        if not self._ripples:
            self._ripple_timer.stop()
        self.update()

    def hideEvent(self, event):
        self._ripples.clear()
        self._ripple_timer.stop()
        super().hideEvent(event)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self._hover_animation.stop()
            self._press_animation.stop()
            self._pulse_animation.stop()
            self._hover_level = 0.0
            self._press_level = 0.0
            self._pulse_level = 0.0
            self._ripples.clear()
            self._ripple_timer.stop()
            self.update()
        super().changeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isEnabled():
            return
        hover = self._hover_level
        press = self._press_level
        pulse = self._pulse_level
        if (
            hover <= 0.001
            and press <= 0.001
            and pulse <= 0.001
            and not self._ripples
        ):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        bounds = QRectF(self.rect())
        corner = min(13.0, self.height() / 2.0)
        clip = QPainterPath()
        clip.addRoundedRect(bounds, corner, corner)
        painter.setClipPath(clip)
        if hover > 0.001:
            sheen = QLinearGradient(0, 0, 0, self.height())
            sheen.setColorAt(0.0, QColor(255, 255, 255, round(22 * hover)))
            sheen.setColorAt(0.45, QColor(255, 255, 255, round(8 * hover)))
            sheen.setColorAt(1.0, rta_theme.qcolor(theme.accent, round(18 * hover)))
            painter.fillRect(bounds, sheen)
        if press > 0.001:
            painter.fillRect(bounds, rta_theme.qcolor(theme.window_bg, round(34 * press)))
        if pulse > 0.001:
            painter.fillRect(bounds, rta_theme.qcolor(theme.accent_light, round(92 * pulse)))
        if self._ripples:
            now = time.monotonic()
            lifetime = self.RIPPLE_MS / 1000.0
            painter.setPen(Qt.PenStyle.NoPen)
            for x, y, started in self._ripples:
                progress = max(0.0, min(1.0, (now - started) / lifetime))
                ripple_radius = math.hypot(
                    max(x, self.width() - x), max(y, self.height() - y)
                ) * (0.15 + 0.95 * progress)
                alpha = round(44 * (1.0 - progress) ** 1.5)
                if alpha <= 0:
                    continue
                painter.setBrush(QColor(255, 255, 255, alpha))
                painter.drawEllipse(QPointF(x, y), ripple_radius, ripple_radius)
        painter.end()


class ChevronToggleButton(AnimatedButton):
    """Expand/collapse button whose chevron rotates and label crossfades."""

    def __init__(self, parent=None, target_name="guide"):
        super().__init__("", objectName="textButton", parent=parent)
        self._expanded = False
        self._target_name = target_name
        self._reveal = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._animation = QPropertyAnimation(self, b"revealProgress", self)
        self._animation.setDuration(220)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._sync_guide_accessibility()

    def _sync_guide_accessibility(self):
        label = f"{'Collapse' if self._expanded else 'Expand'} {self._target_name}"
        self.setAccessibleName(label)
        self.setToolTip(label)

    def _get_reveal(self):
        return self._reveal

    def _set_reveal(self, value):
        self._reveal = max(0.0, min(1.0, float(value)))
        self.update()

    revealProgress = Property(float, _get_reveal, _set_reveal)

    def set_expanded(self, expanded, animate=True):
        self._expanded = bool(expanded)
        self._sync_guide_accessibility()
        target = 1.0 if self._expanded else 0.0
        self._animation.stop()
        if not animate or not self.isVisible():
            self._reveal = target
            self.update()
            return
        self._animation.setStartValue(self._reveal)
        self._animation.setEndValue(target)
        self._animation.start()

    def sizeHint(self):
        metrics = self.fontMetrics()
        text_width = max(
            metrics.horizontalAdvance("Expand"),
            metrics.horizontalAdvance("Collapse"),
        )
        width = text_width + 6 + 9 + 18
        height = max(25, metrics.height() + 10)
        return QSize(width, height)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.font())
        metrics = painter.fontMetrics()
        reveal = self._reveal
        bounds = QRectF(self.rect())
        label_width = max(
            metrics.horizontalAdvance("Expand"),
            metrics.horizontalAdvance("Collapse"),
        )
        gap = 6.0
        chevron_width = 9.0
        left = max(2.0, (bounds.width() - (label_width + gap + chevron_width)) / 2.0)
        text_rect = QRectF(left, 0, label_width, bounds.height())
        theme = rta_theme.current_theme()
        base = _blend_color(
            QColor(theme.link), QColor(theme.text_hover), self._hover_level
        )
        flags = int(Qt.AlignmentFlag.AlignLeft.value) | int(
            Qt.AlignmentFlag.AlignVCenter.value
        )
        if reveal < 0.999:
            painter.setOpacity(1.0 - reveal)
            painter.setPen(base)
            painter.drawText(
                text_rect.translated(0, -6.0 * reveal), flags, "Expand"
            )
        if reveal > 0.001:
            painter.setOpacity(reveal)
            painter.setPen(base)
            painter.drawText(
                text_rect.translated(0, 6.0 * (1.0 - reveal)), flags, "Collapse"
            )
        painter.setOpacity(1.0)
        center = QPointF(
            left + label_width + gap + chevron_width / 2.0,
            bounds.height() / 2.0,
        )
        painter.save()
        painter.translate(center)
        painter.rotate(180.0 * reveal)
        painter.setPen(
            QPen(
                base,
                1.8,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawLine(QPointF(-3.5, -1.5), QPointF(0.0, 2.0))
        painter.drawLine(QPointF(0.0, 2.0), QPointF(3.5, -1.5))
        painter.restore()
        painter.end()


class VolumeLevelSlider(QSlider):
    """Six-stop slider with visible track markers and direct-click selection."""
    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self._hovered = False
        self._glow_level = 0.0
        self._glow_animation = QPropertyAnimation(self, b"glowLevel", self)
        self._glow_animation.setDuration(170)
        self._glow_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.sliderPressed.connect(self._refresh_glow)
        self.sliderReleased.connect(self._refresh_glow)

    def _get_glow_level(self):
        return self._glow_level

    def _set_glow_level(self, value):
        self._glow_level = max(0.0, min(1.0, float(value)))
        self.update()

    glowLevel = Property(float, _get_glow_level, _set_glow_level)

    def _refresh_glow(self, *_args):
        target = 1.0 if (self._hovered or self.isSliderDown()) else 0.0
        self._glow_animation.stop()
        self._glow_animation.setDuration(170 if target else 240)
        self._glow_animation.setStartValue(self._glow_level)
        self._glow_animation.setEndValue(target)
        self._glow_animation.start()

    def enterEvent(self, event):
        self._hovered = True
        self._refresh_glow()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._refresh_glow()
        super().leaveEvent(event)

    def _paint_handle_glow(self):
        option, groove, _left, _span = self._track_geometry()
        option.sliderPosition = self.value()
        option.sliderValue = self.value()
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option,
            QStyle.SubControl.SC_SliderHandle, self,
        )
        center = QPointF(handle.center())
        level = self._glow_level
        # An elliptical halo that fades to zero exactly at the widget's top and
        # bottom edges, so the glow reads as light around the knob rather than
        # a bright band cut off by the 22 px track.
        radius_y = self.height() / 2.0 - 0.5
        radius_x = radius_y * 1.75
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.save()
        painter.translate(center)
        painter.scale(radius_x / radius_y, 1.0)
        theme = rta_theme.current_theme()
        glow = QRadialGradient(QPointF(0.0, 0.0), radius_y)
        glow.setColorAt(0.0, rta_theme.qcolor(theme.accent_soft, round(150 * level)))
        glow.setColorAt(0.45, rta_theme.qcolor(theme.accent_mid, round(78 * level)))
        glow.setColorAt(0.78, rta_theme.qcolor(theme.accent, round(26 * level)))
        glow.setColorAt(1.0, rta_theme.qcolor(theme.accent, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(0.0, 0.0), radius_y, radius_y)
        painter.restore()
        painter.end()

    def _track_geometry(self):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        groove = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option,
            QStyle.SubControl.SC_SliderGroove, self,
        )
        option.sliderPosition = self.minimum()
        option.sliderValue = self.minimum()
        first = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option,
            QStyle.SubControl.SC_SliderHandle, self,
        )
        option.sliderPosition = self.maximum()
        option.sliderValue = self.maximum()
        last = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option,
            QStyle.SubControl.SC_SliderHandle, self,
        )
        first_x, last_x = first.center().x(), last.center().x()
        left = min(first_x, last_x)
        span = max(1, abs(last_x - first_x))
        return option, groove, left, span

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.orientation() == Qt.Orientation.Horizontal:
            option, _groove, left, span = self._track_geometry()
            value = QStyle.sliderValueFromPosition(
                self.minimum(), self.maximum(), round(event.position().x()) - left,
                span, option.upsideDown,
            )
            self.setValue(value)
            self.setSliderDown(True)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            option, _groove, left, span = self._track_geometry()
            value = QStyle.sliderValueFromPosition(
                self.minimum(), self.maximum(), round(event.position().x()) - left,
                span, option.upsideDown,
            )
            self.setValue(value)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.maximum() <= self.minimum():
            return
        if self._glow_level > 0.001:
            self._paint_handle_glow()
        option, groove, _left, _span = self._track_geometry()
        # QRect.center() truncates, which put the 4 px markers a pixel above
        # the groove's true middle. Use the float centre of the bar instead.
        groove_center_y = groove.top() + groove.height() / 2.0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        theme = rta_theme.current_theme()
        for value in range(self.minimum(), self.maximum() + 1):
            option.sliderPosition = value
            option.sliderValue = value
            handle = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, option,
                QStyle.SubControl.SC_SliderHandle, self,
            )
            x = handle.left() + handle.width() / 2.0
            painter.setBrush(
                QColor(theme.slider_dot_active if value == self.value() else theme.slider_dot)
            )
            painter.drawEllipse(QRectF(x - 2.0, groove_center_y - 2.0, 4.0, 4.0))
        painter.end()


class _WindowsMciPlayback:
    """Play an MP3 through MCI so Windows can honor the saved SFX volume."""

    def __init__(self, path, volume):
        import ctypes

        self._ctypes = ctypes
        self._winmm = ctypes.WinDLL("winmm.dll")
        self._winmm.mciSendStringW.argtypes = [
            ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p,
        ]
        self._winmm.mciSendStringW.restype = ctypes.c_uint
        self._alias = f"rta{time.time_ns()}"
        self._closed = False
        self._command_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self.volume_applied = False
        try:
            self._send(f'open "{path}" type mpegvideo alias {self._alias}')
            try:
                self._send(f"setaudio {self._alias} volume to {int(volume)}")
                self.volume_applied = True
            except OSError:
                # Some codecs expose playback but not per-file volume control.
                pass
            self._send(f"play {self._alias}")
        except Exception:
            self.stop()
            raise
        threading.Thread(
            target=self._monitor, name="RTA-sfx-playback", daemon=True
        ).start()

    def _send(self, command):
        buffer = self._ctypes.create_unicode_buffer(256)
        with self._command_lock:
            error = self._winmm.mciSendStringW(command, buffer, 255, None)
        if error:
            raise OSError(f"MCI error {error}: {buffer.value}")
        return buffer.value

    def _monitor(self):
        while not self._closed:
            time.sleep(0.05)
            try:
                if self._send(f"status {self._alias} mode") != "playing":
                    break
            except OSError:
                break
        self.stop()

    def stop(self):
        with self._lifecycle_lock:
            if self._closed:
                return
            self._closed = True
        for command in (f"stop {self._alias}", f"close {self._alias}"):
            try:
                self._send(command)
            except OSError:
                pass

    def poll(self):
        return 0 if self._closed else None


class ModernSpinBox(QSpinBox):
    """Number field with an integrated, fully clickable vertical arrow segment."""
    def __init__(self, parent=None, **kwargs):
        object_name = kwargs.pop("objectName", "numberField")
        super().__init__(parent)
        self.setObjectName(object_name)
        self._integrated = object_name == "repeatCountField"
        # Native macOS spin buttons paint their own dark subcontrol blocks.
        # This widget draws and handles the arrow segment itself instead.
        self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setFrame(False)
        self._arrow_hover = -1
        self._arrow_pressed = -1
        self.setMouseTracking(True)
        self.lineEdit().setMouseTracking(True)
        self.lineEdit().installEventFilter(self)
        # Give the number a little breathing room from the field's left edge.
        self.lineEdit().setTextMargins(6, 0, 0, 0)
        self._hover_levels = [0.0, 0.0]
        self._press_levels = [0.0, 0.0]
        self._arrow_timer = QTimer(self)
        self._arrow_timer.setInterval(16)
        self._arrow_timer.timeout.connect(self._advance_arrow_levels)

    def _target_arrow_levels(self):
        hover_targets = [
            1.0 if self._arrow_hover == index else 0.0 for index in (0, 1)
        ]
        press_targets = [
            1.0 if self._arrow_pressed == index else 0.0 for index in (0, 1)
        ]
        return hover_targets, press_targets

    def _refresh_arrow_animation(self):
        if not self._arrow_timer.isActive():
            self._arrow_timer.start()
        if self.isVisible():
            self.update()

    def _advance_arrow_levels(self):
        hover_targets, press_targets = self._target_arrow_levels()
        moving = False
        for levels, targets in (
            (self._hover_levels, hover_targets),
            (self._press_levels, press_targets),
        ):
            for index in (0, 1):
                current = levels[index]
                target = targets[index]
                if abs(target - current) <= 0.01:
                    levels[index] = target
                else:
                    levels[index] = current + (target - current) * 0.32
                    moving = True
        if self.isVisible():
            self.update()
        if not moving:
            self._arrow_timer.stop()

    def eventFilter(self, watched, event):
        if watched is self.lineEdit():
            if event.type() == QEvent.Type.MouseMove:
                hover = -1
                if event.position().x() >= self.width() - 36:
                    hover = 0 if event.position().y() < self.height() / 2 else 1
                if hover != self._arrow_hover:
                    self._arrow_hover = hover
                    self._refresh_arrow_animation()
            elif event.type() == QEvent.Type.Leave:
                self._arrow_hover = -1
                self._refresh_arrow_animation()
            elif event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                if event.position().x() >= self.width() - 36:
                    self.setFocus(Qt.FocusReason.MouseFocusReason)
                    self._arrow_pressed = 0 if event.position().y() < self.height() / 2 else 1
                    self.stepBy(1 if self._arrow_pressed == 0 else -1)
                    self._refresh_arrow_animation()
                    return True
            elif event.type() == QEvent.Type.MouseButtonRelease and self._arrow_pressed >= 0:
                self._arrow_pressed = -1
                self._refresh_arrow_animation()
                return True
        return super().eventFilter(watched, event)

    def stepBy(self, steps):
        super().stepBy(steps)
        self.lineEdit().selectAll()

    def mousePressEvent(self, event):
        # Qt's styled spin subcontrols can miss clicks on the narrow arrow
        # strip on some macOS styles. Handle that strip explicitly so every
        # numeric field responds consistently to its visible chevrons.
        if event.button() == Qt.MouseButton.LeftButton and event.position().x() >= self.width() - 36:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._arrow_pressed = 0 if event.position().y() < self.height() / 2 else 1
            self.stepBy(1 if self._arrow_pressed == 0 else -1)
            self._refresh_arrow_animation()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._arrow_pressed >= 0:
            self._arrow_pressed = -1
            self._refresh_arrow_animation()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        hover = -1
        if event.position().x() >= self.width() - 36:
            hover = 0 if event.position().y() < self.height() / 2 else 1
        if hover != self._arrow_hover:
            self._arrow_hover = hover
            self._refresh_arrow_animation()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._arrow_hover = -1
        self._refresh_arrow_animation()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        segment_left = self.width() - 36

        # Paint both halves ourselves. Letting the platform paint the spinbox
        # first leaves a dark native frame visible outside the rounded arrows.
        field_path = QPainterPath()
        field_path.moveTo(10, 0.5)
        field_path.lineTo(segment_left, 0.5)
        field_path.lineTo(segment_left, self.height() - 0.5)
        field_path.lineTo(10, self.height() - 0.5)
        field_path.quadTo(0.5, self.height() - 0.5, 0.5, self.height() - 10)
        field_path.lineTo(0.5, 10)
        field_path.quadTo(0.5, 0.5, 10, 0.5)
        # Keep the number area visibly recessed even when it is integrated
        # into the repeat row's single outer outline. The path rounds only
        # its left corners; its right edge meets the arrow divider cleanly.
        painter.fillPath(field_path, QColor(theme.well))

        arrow_path = QPainterPath()
        arrow_path.moveTo(segment_left, 0.5)
        arrow_path.lineTo(self.width() - 10, 0.5)
        arrow_path.quadTo(self.width() - 0.5, 0.5, self.width() - 0.5, 10)
        arrow_path.lineTo(self.width() - 0.5, self.height() - 10)
        arrow_path.quadTo(self.width() - 0.5, self.height() - 0.5, self.width() - 10, self.height() - 0.5)
        arrow_path.lineTo(segment_left, self.height() - 0.5)
        arrow_path.closeSubpath()
        painter.fillPath(arrow_path, QColor(theme.arrow_bg))

        for index, upper in ((0, True), (1, False)):
            hover = self._hover_levels[index]
            press = self._press_levels[index]
            if hover <= 0.002 and press <= 0.002:
                continue
            color = _blend_color(QColor(theme.arrow_bg), QColor(theme.arrow_hover), hover)
            color = _blend_color(color, QColor(theme.accent), press)
            painter.fillPath(self._arrow_half_path(segment_left, upper=upper), color)

        # Draw the number-entry outline only. Its right edge is the divider;
        # the arrow segment has no enclosing stroke around its outside.
        if not self._integrated:
            border_color = (
                QColor(theme.accent_border) if self.hasFocus()
                else rta_theme.qcolor(theme.control_border, 120)
            )
            painter.setPen(QPen(border_color, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(field_path)
            painter.drawLine(segment_left, 1, segment_left, self.height() - 1)
        else:
            # The repeat row provides the only outer outline; retain the
            # internal divider between the number and arrow segment.
            painter.setPen(QPen(rta_theme.qcolor(theme.control_border, 100), 0.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(segment_left, 1, segment_left, self.height() - 1)
        painter.setPen(QPen(QColor(theme.glyph), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center_x = self.width() - 18
        upper_y = max(10, self.height() // 4)
        lower_y = min(self.height() - 10, (self.height() * 3) // 4)
        painter.drawLine(center_x - 3, upper_y + 1, center_x, upper_y - 2)
        painter.drawLine(center_x, upper_y - 2, center_x + 3, upper_y + 1)
        painter.drawLine(center_x - 3, lower_y - 1, center_x, lower_y + 2)
        painter.drawLine(center_x, lower_y + 2, center_x + 3, lower_y - 1)
        painter.end()

    def _arrow_half_path(self, segment_left, upper):
        """Inset hover/pressed fill that respects the segment's rounded end."""
        path = QPainterPath()
        mid = self.height() / 2
        left, right = segment_left + 1, self.width() - 1
        if upper:
            path.moveTo(left, 1)
            path.lineTo(right - 8, 1)
            path.quadTo(right, 1, right, 9)
            path.lineTo(right, mid - 1)
            path.lineTo(left, mid - 1)
        else:
            path.moveTo(left, mid)
            path.lineTo(right, mid)
            path.lineTo(right, self.height() - 9)
            path.quadTo(right, self.height() - 1, right - 8, self.height() - 1)
            path.lineTo(left, self.height() - 1)
        path.closeSubpath()
        return path


class VerticalRepeatSwitch(QWidget):
    """Small vertical pill switch selecting one of the repeat modes."""
    toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._count_mode = False
        self._thumb_position = 1.0
        self.setFixedSize(30, 58)
        self.setAccessibleName("Repeat mode")
        self.setToolTip("Switch between repeat a set number of times and repeat until stopped")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._thumb_animation = QPropertyAnimation(self, b"thumbPosition", self)
        self._thumb_animation.setDuration(230)
        self._thumb_animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._hover_level = 0.0
        self._press_level = 0.0
        self._hover_animation = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_animation.setDuration(170)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_animation = QPropertyAnimation(self, b"pressLevel", self)
        self._press_animation.setDuration(120)
        self._press_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_hover_level(self):
        return self._hover_level

    def _set_hover_level(self, value):
        self._hover_level = max(0.0, min(1.0, float(value)))
        self.update()

    hoverLevel = Property(float, _get_hover_level, _set_hover_level)

    def _get_press_level(self):
        return self._press_level

    def _set_press_level(self, value):
        self._press_level = max(0.0, min(1.0, float(value)))
        self.update()

    pressLevel = Property(float, _get_press_level, _set_press_level)

    @staticmethod
    def _animate_level(animation, current, target, duration):
        animation.stop()
        animation.setDuration(duration)
        animation.setStartValue(float(current))
        animation.setEndValue(float(target))
        animation.start()

    def enterEvent(self, event):
        self._animate_level(self._hover_animation, self._hover_level, 1.0, 170)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate_level(self._hover_animation, self._hover_level, 0.0, 220)
        self._animate_level(self._press_animation, self._press_level, 0.0, 140)
        super().leaveEvent(event)

    def _get_thumb_position(self):
        return self._thumb_position

    def _set_thumb_position(self, value):
        self._thumb_position = float(value)
        self.update()

    thumbPosition = Property(float, _get_thumb_position, _set_thumb_position)

    def set_count_mode(self, count_mode):
        self._count_mode = bool(count_mode)
        self._thumb_animation.stop()
        self._thumb_animation.setStartValue(self._thumb_position)
        self._thumb_animation.setEndValue(0.0 if self._count_mode else 1.0)
        self._thumb_animation.start()
        self.setToolTip(
            "Repeat a set number of times" if self._count_mode
            else "Repeat until stopped"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._animate_level(self._press_animation, self._press_level, 1.0, 90)
            self.set_count_mode(not self._count_mode)
            self.toggled.emit(self._count_mode)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._animate_level(self._press_animation, self._press_level, 0.0, 180)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        track = QRectF(2, 2, self.width() - 4, self.height() - 4)
        hover = self._hover_level
        press = self._press_level
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.accent))
        painter.drawRoundedRect(track, track.width() / 2, track.width() / 2)
        if press > 0.001:
            painter.setBrush(rta_theme.qcolor(theme.window_bg, round(46 * press)))
            painter.drawRoundedRect(track, track.width() / 2, track.width() / 2)
        if hover > 0.001:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(rta_theme.qcolor(theme.accent_light, round(120 * hover)), 1.2)
            )
            outline = QRectF(1.1, 1.1, self.width() - 2.2, self.height() - 2.2)
            painter.drawRoundedRect(
                outline, outline.width() / 2, outline.width() / 2
            )
        thumb_size = 20.0 - 1.8 * press
        thumb_y = 14.0 + self._thumb_position * (self.height() - 28.0) - thumb_size / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.switch_thumb))
        painter.drawEllipse(QRectF((self.width() - thumb_size) / 2, thumb_y, thumb_size, thumb_size))
        painter.end()


class ModernComboBox(QComboBox):
    """Theme-matched dropdown with a crisp custom rotating chevron."""

    def __init__(self, parent=None, **kwargs):
        super().__init__(parent, **kwargs)
        self._chevron_progress = 0.0
        self._chevron_animation = QPropertyAnimation(self, b"chevronProgress", self)
        self._chevron_animation.setDuration(180)
        self._chevron_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_chevron_progress(self):
        return self._chevron_progress

    def _set_chevron_progress(self, value):
        self._chevron_progress = max(0.0, min(1.0, float(value)))
        self.update()

    chevronProgress = Property(
        float, _get_chevron_progress, _set_chevron_progress
    )

    def _animate_chevron(self, opened):
        self._chevron_animation.stop()
        self._chevron_animation.setStartValue(self._chevron_progress)
        self._chevron_animation.setEndValue(1.0 if opened else 0.0)
        self._chevron_animation.start()

    def showPopup(self):
        self._animate_chevron(True)
        super().showPopup()

    def hidePopup(self):
        self._animate_chevron(False)
        super().hidePopup()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        painter.setPen(QPen(QColor(theme.glyph), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.save()
        painter.translate(self.width() - 17, self.height() / 2.0)
        painter.rotate(180.0 * self._chevron_progress)
        painter.drawLine(-4, -2, 0, 2)
        painter.drawLine(0, 2, 4, -2)
        painter.restore()
        painter.end()


class PillCheckBox(QCheckBox):
    """Accessible animated pill switch with the white selection knob."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 1.0 if self.isChecked() else 0.0
        self._keyboard_focus = False
        self._hover_level = 0.0
        self._press_level = 0.0
        self.setFixedSize(46, 28)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toggled.connect(self._animate_toggle)
        self._animation = QPropertyAnimation(self, b"knobProgress", self)
        self._animation.setDuration(210)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._hover_animation = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_animation.setDuration(170)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_animation = QPropertyAnimation(self, b"pressLevel", self)
        self._press_animation.setDuration(120)
        self._press_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_hover_level(self):
        return self._hover_level

    def _set_hover_level(self, value):
        self._hover_level = max(0.0, min(1.0, float(value)))
        self.update()

    hoverLevel = Property(float, _get_hover_level, _set_hover_level)

    def _get_press_level(self):
        return self._press_level

    def _set_press_level(self, value):
        self._press_level = max(0.0, min(1.0, float(value)))
        self.update()

    pressLevel = Property(float, _get_press_level, _set_press_level)

    def _animate_level(self, animation, current, target, duration):
        animation.stop()
        animation.setDuration(duration)
        animation.setStartValue(float(current))
        animation.setEndValue(float(target))
        animation.start()

    def enterEvent(self, event):
        self._animate_level(self._hover_animation, self._hover_level, 1.0, 170)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate_level(self._hover_animation, self._hover_level, 0.0, 220)
        self._animate_level(self._press_animation, self._press_level, 0.0, 140)
        super().leaveEvent(event)

    def hitButton(self, position):
        # The native checkbox indicator is not painted; the full custom pill is clickable.
        return self.rect().contains(position)

    def _get_progress(self):
        return self._progress

    def _set_progress(self, value):
        self._progress = float(value)
        self.update()

    knobProgress = Property(float, _get_progress, _set_progress)

    def _animate_toggle(self, checked):
        self._animation.stop()
        self._animation.setStartValue(self._progress)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def setCheckedSilently(self, checked):
        """Sync the Qt state without signals while keeping the custom pill in sync."""
        previous_block_state = self.blockSignals(True)
        super().setChecked(bool(checked))
        self.blockSignals(previous_block_state)
        self._animate_toggle(self.isChecked())

    def mousePressEvent(self, event):
        self._keyboard_focus = False
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._animate_level(self._press_animation, self._press_level, 1.0, 90)
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._animate_level(self._press_animation, self._press_level, 0.0, 180)
        super().mouseReleaseEvent(event)

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._keyboard_focus = False
        self.update()
        super().focusOutEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        off = QColor(theme.switch_off)
        on = QColor(theme.accent)
        t = self._progress
        color = QColor(*(round(a + (b - a) * t) for a, b in zip(
            (off.red(), off.green(), off.blue()), (on.red(), on.green(), on.blue())
        )))
        hover = self._hover_level
        press = self._press_level
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(1, 2, 44, 24, 12, 12)
        if press > 0.001:
            painter.setBrush(rta_theme.qcolor(theme.window_bg, round(46 * press)))
            painter.drawRoundedRect(1, 2, 44, 24, 12, 12)
        knob = 18.0 - 1.6 * press
        knob_x = 12.0 + 22.0 * self._progress - knob / 2.0
        knob_y = 14.0 - knob / 2.0
        painter.setBrush(QColor(theme.switch_thumb))
        painter.drawEllipse(QRectF(knob_x, knob_y, knob, knob))
        if hover > 0.001:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(rta_theme.qcolor(theme.accent_light, round(120 * hover)), 1.2)
            )
            painter.drawRoundedRect(
                QRectF(0.7, 1.7, 44.6, 24.6), 12.3, 12.3
            )
        if self._keyboard_focus:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.link), 1.4))
            painter.drawRoundedRect(
                QRectF(0.75, 1.75, 44.5, 24.5), 12.25, 12.25
            )
        painter.end()


class FadeLabel(QLabel):
    """Label whose text fades in place without changing layout or pill size.

    A QGraphicsOpacityEffect renders the whole widget into an offscreen
    pixmap, which re-hints the glyphs (letters appear to shift) and fades any
    stylesheet background along with the words. Painting the text directly
    with an alpha painter keeps the layout and the pill steady, so only the
    words fade.
    """

    def __init__(self, *args, pill=False, **kwargs):
        super().__init__(*args, **kwargs)
        self._fade_alpha = 1.0
        self._pill = bool(pill)
        self._text_fade = None

    def _get_fade_alpha(self):
        return self._fade_alpha

    def _set_fade_alpha(self, value):
        self._fade_alpha = max(0.0, min(1.0, float(value)))
        self.update()

    textAlpha = Property(float, _get_fade_alpha, _set_fade_alpha)

    def _paint_pill_background(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rta_theme.qcolor(rta_theme.current_theme().well, 145))
        painter.drawRoundedRect(QRectF(self.rect()), 17, 17)

    def paintEvent(self, event):
        if self._fade_alpha >= 0.999 and not self._pill:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        if self._pill:
            self._paint_pill_background(painter)
        painter.setOpacity(self._fade_alpha)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        self._paint_text(painter)
        painter.end()

    def _paint_text(self, painter):
        flags = int(self.alignment().value)
        if self.wordWrap():
            flags |= int(Qt.TextFlag.TextWordWrap.value)
        painter.drawText(self.contentsRect(), flags, self.text())


class StatusBadge(FadeLabel):
    """Status pill with the splash-style violet glow while work is active."""

    ACTIVE_LABELS = {
        "Running", "Stopping", "Restarting", "Recording", "Playing", "Starting",
    }
    UPDATE_MS = 45

    def __init__(self, text="", parent=None):
        super().__init__(text, objectName="statusBadge", pill=True, parent=parent)
        self._glow_active = False
        self._glow_level = 0.0
        self._glow_clock = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(self.UPDATE_MS)
        self._timer.timeout.connect(self._advance_glow)

    def set_active(self, active):
        active = bool(active)
        if active == self._glow_active:
            return
        self._glow_active = active
        if active:
            self._glow_clock = time.monotonic()
        if self.isVisible() and not self._timer.isActive():
            self._timer.start()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if (self._glow_active or self._glow_level > 0.001) and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _advance_glow(self):
        target = 1.0 if self._glow_active else 0.0
        if abs(target - self._glow_level) > 0.004:
            self._glow_level += (target - self._glow_level) * 0.22
        else:
            self._glow_level = target
        if not self._glow_active and self._glow_level <= 0.004:
            self._glow_level = 0.0
            self._timer.stop()
        self.update()

    def _paint_pill_background(self, painter):
        super()._paint_pill_background(painter)
        if self._glow_level <= 0.001:
            return
        theme = rta_theme.current_theme()
        strength = theme.aura_strength
        bounds = QRectF(self.rect())
        elapsed = time.monotonic() - self._glow_clock
        pulse = 0.5 + 0.5 * math.sin(elapsed * 2.4)
        level = self._glow_level
        glow = QRadialGradient(bounds.center(), self.width() * 0.62)
        glow.setColorAt(
            0.0, rta_theme.qcolor(theme.accent_mid, round((85 + 50 * pulse) * level * strength))
        )
        glow.setColorAt(
            0.55, rta_theme.qcolor(theme.accent, round((42 + 26 * pulse) * level * strength))
        )
        glow.setColorAt(1.0, rta_theme.qcolor(theme.accent, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawRoundedRect(bounds, 17, 17)
        rim = rta_theme.qcolor(theme.accent_bright, round((80 + 100 * pulse) * level))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rim, 1.1))
        painter.drawRoundedRect(bounds.adjusted(0.55, 0.55, -0.55, -0.55), 16.5, 16.5)

    def _paint_text(self, painter):
        text = self.text()
        alignment = int(self.alignment().value)
        if (
            self._glow_level <= 0.001
            or not text.startswith("●")
            or self.wordWrap()
            or not (alignment & int(Qt.AlignmentFlag.AlignHCenter.value))
        ):
            super()._paint_text(painter)
            return
        bounds = QRectF(self.contentsRect())
        metrics = painter.fontMetrics()
        full_width = metrics.horizontalAdvance(text)
        dot = "●"
        dot_width = metrics.horizontalAdvance(dot)
        left = bounds.x() + max(0.0, (bounds.width() - full_width) / 2.0)
        elapsed = time.monotonic() - self._glow_clock
        pulse = 0.5 + 0.5 * math.sin(elapsed * 2.4)
        level = self._glow_level
        center = QPointF(left + dot_width / 2.0, bounds.center().y())
        radius = 8.0 + 2.5 * pulse
        theme = rta_theme.current_theme()
        strength = theme.aura_strength
        halo = QRadialGradient(center, radius)
        halo.setColorAt(
            0.0, rta_theme.qcolor(theme.accent_mid, round((150 + 70 * pulse) * level * strength))
        )
        halo.setColorAt(
            0.55, rta_theme.qcolor(theme.accent, round((70 + 40 * pulse) * level * strength))
        )
        halo.setColorAt(1.0, rta_theme.qcolor(theme.accent, 0))
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, radius, radius)
        painter.restore()
        normal = painter.pen().color()
        active = _blend_color(QColor(theme.accent_dot), QColor(theme.accent_soft), pulse)
        painter.setPen(_blend_color(normal, active, level))
        flags = int(Qt.AlignmentFlag.AlignLeft.value) | int(Qt.AlignmentFlag.AlignVCenter.value)
        painter.drawText(
            QRectF(left, bounds.y(), dot_width, bounds.height()), flags, dot
        )
        painter.setPen(normal)
        painter.drawText(
            QRectF(
                left + dot_width,
                bounds.y(),
                max(0.0, full_width - dot_width),
                bounds.height(),
            ),
            flags,
            text[1:],
        )


class HoverRestartButton(QPushButton):
    """Animate the compact restart icon open to its label on hover."""
    def __init__(self, parent=None):
        super().__init__("↻", parent)
        self.setObjectName("restartButton")
        self.setAccessibleName("Restart app")
        self.setToolTip("Restart app")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._compact_width = 40
        self._animated_width = self._compact_width
        self.setFixedWidth(self._compact_width)
        self._width_animation = QPropertyAnimation(self, b"animatedWidth", self)
        self._width_animation.setDuration(220)
        self._width_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setText("")

    def _get_animated_width(self):
        return self._animated_width

    def _set_animated_width(self, width):
        self._animated_width = round(width)
        self.setFixedWidth(self._animated_width)

    animatedWidth = Property(float, _get_animated_width, _set_animated_width)

    def _expand(self):
        self._width_animation.stop()
        self._width_animation.setStartValue(self.width())
        self._width_animation.setEndValue(98)
        self._width_animation.start()

    def _collapse(self):
        self._width_animation.stop()
        self._width_animation.setStartValue(self.width())
        self._width_animation.setEndValue(self._compact_width)
        self._width_animation.start()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().buttonText().color())
        width = self.width()
        progress = max(0.0, min(1.0, (width - self._compact_width) / (98 - self._compact_width)))
        metrics = painter.fontMetrics()
        icon_width = metrics.horizontalAdvance('↻')
        label_width = metrics.horizontalAdvance('Restart')
        gap = 6
        group_width = icon_width + gap + label_width
        final_icon_center = (98 - group_width) / 2 + icon_width / 2
        icon_center = self._compact_width / 2 + (final_icon_center - self._compact_width / 2) * progress
        painter.drawText(
            QRectF(icon_center - icon_width / 2, 0, icon_width, self.height()),
            Qt.AlignmentFlag.AlignCenter,
            '↻',
        )
        alpha = max(0.0, min(1.0, (width - 74) / 20))
        if alpha > 0.01:
            painter.setOpacity(alpha)
            label_left = (98 - group_width) / 2 + icon_width + gap
            painter.drawText(
                QRectF(label_left, 0, label_width + 4, self.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                'Restart',
            )
        painter.end()

    def enterEvent(self, event):
        self._expand()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._collapse()
        super().leaveEvent(event)


def _generate_stars(count, rng):
    """Return normalized star positions, radii, and alpha values."""
    return [
        (
            rng.random(),
            rng.random(),
            rng.choices((0.7, 1.0, 1.4, 1.9, 2.5), (18, 38, 28, 12, 4))[0],
            rng.randint(32, 88),
        )
        for _ in range(count)
    ]


def _blend_color(first, second, amount):
    amount = max(0.0, min(1.0, float(amount)))
    return QColor(
        round(first.red() + (second.red() - first.red()) * amount),
        round(first.green() + (second.green() - first.green()) * amount),
        round(first.blue() + (second.blue() - first.blue()) * amount),
        round(first.alpha() + (second.alpha() - first.alpha()) * amount),
    )


def _paint_pulse_glow(painter, center, radius, pulse):
    """Paint the soft accent halo used by the splash logo and header accents."""
    theme = rta_theme.current_theme()
    strength = theme.aura_strength
    glow = QRadialGradient(center, radius)
    glow.setColorAt(0.0, rta_theme.qcolor(theme.accent_mid, round((95 + 45 * pulse) * strength)))
    glow.setColorAt(0.55, rta_theme.qcolor(theme.accent, round((35 + 22 * pulse) * strength)))
    glow.setColorAt(1.0, rta_theme.qcolor(theme.accent, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(center, radius, radius)


class StarBackdrop(QWidget):
    """Paint a midnight gradient and a randomized, gently twinkling star field."""
    STAR_COUNT = 240
    STAR_UPDATE_MS = 70
    SCROLL_PAUSE_MS = 180

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("backdrop")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Seed from system entropy so the layout changes on every app launch.
        rng = random.Random()
        self.stars = _generate_stars(self.STAR_COUNT, rng)
        self._star_phases = [rng.uniform(0.0, math.tau) for _ in self.stars]
        self._star_speeds = [rng.uniform(0.85, 1.8) for _ in self.stars]
        self._started = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(self.STAR_UPDATE_MS)
        self._timer.timeout.connect(self.update)
        self._resume_timer = QTimer(self)
        self._resume_timer.setSingleShot(True)
        self._resume_timer.setInterval(self.SCROLL_PAUSE_MS)
        self._resume_timer.timeout.connect(self._resume_updates)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._resume_timer.isActive() and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._resume_timer.stop()
        self._timer.stop()

    def pause_updates(self, resume_ms=None):
        """Freeze the twinkle while a page scrolls, then resume when idle.

        Repainting the full backdrop also repaints translucent cards above it,
        which is costly during a scroll. Pausing for a moment keeps scrolling
        smooth while leaving the field fully animated whenever it is idle.
        """
        if self._timer.isActive():
            self._timer.stop()
        if self.isVisible():
            self._resume_timer.start(
                self.SCROLL_PAUSE_MS if resume_ms is None else int(resume_ms)
            )

    def _resume_updates(self):
        if self.isVisible() and not self._timer.isActive():
            self._timer.start()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor(theme.backdrop_top))
        gradient.setColorAt(1.0, QColor(theme.backdrop_bottom))
        painter.fillRect(self.rect(), gradient)
        elapsed = time.monotonic() - self._started
        width = max(1, self.width())
        height = max(1, self.height())
        span = max(width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        # Broad, slow accent auras echo the splash halo across every page.
        strength = theme.aura_strength
        auras = (
            (QPointF(width * 0.10, height * 0.04), span * 0.50,
             0.5 + 0.5 * math.sin(elapsed * 0.55), 34, 18),
            (QPointF(width * 0.92, height * 0.94), span * 0.55,
             0.5 + 0.5 * math.sin(elapsed * 0.43 + 2.2), 28, 14),
        )
        for center, radius, pulse, core_alpha, mid_alpha in auras:
            level = (0.55 + 0.45 * pulse) * strength
            aura = QRadialGradient(center, radius)
            aura.setColorAt(0.0, rta_theme.qcolor(theme.aura_core, round(core_alpha * level)))
            aura.setColorAt(0.5, rta_theme.qcolor(theme.aura_mid, round(mid_alpha * level)))
            aura.setColorAt(1.0, rta_theme.qcolor(theme.aura_mid, 0))
            painter.setBrush(aura)
            painter.drawEllipse(center, radius, radius)
        if not theme.show_stars:
            painter.end()
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for (x, y, radius, alpha), phase, speed in zip(
            self.stars, self._star_phases, self._star_speeds
        ):
            # Slow brightness swings give the field noticeable life without
            # making the backdrop feel busy.
            twinkle = 0.62 + 0.38 * math.sin(elapsed * speed + phase)
            painter.setBrush(rta_theme.qcolor(theme.star, max(8, round(alpha * twinkle))))
            diameter = max(1, round(radius * 2))
            cx, cy = int(x * width), int(y * height)
            painter.drawEllipse(cx - diameter // 2, cy - diameter // 2, diameter, diameter)
        painter.end()


class GlowLogo(QWidget):
    """Header app mark with the same slow pulsing halo as the boot splash."""

    UPDATE_MS = 45
    LOGO_SIZE = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(42, 42)
        self._logo = rta_theme.themed_logo()
        self._started = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(self.UPDATE_MS)
        self._timer.timeout.connect(self.update)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._timer.isActive():
            self._started = time.monotonic()
            self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        elapsed = time.monotonic() - self._started
        pulse = 0.5 + 0.5 * math.sin(elapsed * 2.4)
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = 18.0 + 4.0 * pulse
        _paint_pulse_glow(painter, center, radius, pulse)
        if not self._logo.isNull():
            scale = 1.0 + 0.03 * math.sin(elapsed * 3.2)
            size = self.LOGO_SIZE * scale
            painter.save()
            painter.translate(center)
            painter.drawPixmap(
                QRectF(-size / 2, -size / 2, size, size),
                self._logo,
                QRectF(self._logo.rect()),
            )
            painter.restore()
        painter.end()


_ACTIVITY_ICON_LAYERS = {}


def _asset_mtime(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _activity_icon_layers():
    """Return aligned idle and glowing app-icon layers at icon resolution."""
    app_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    base_path = app_root / "assets" / "RTA-transparent.png"
    active_path = app_root / "assets" / "RTA-active.png"
    key = (
        str(base_path),
        _asset_mtime(base_path),
        str(active_path),
        _asset_mtime(active_path),
    )
    cached = _ACTIVITY_ICON_LAYERS.get(key)
    if cached is not None:
        return cached

    size = ActivityIconAnimator.ICON_SIZE
    idle = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    idle.fill(Qt.GlobalColor.transparent)
    base = QImage(str(base_path))
    if not base.isNull():
        span = round(size * ActivityIconAnimator.LOGO_SPAN_RATIO)
        scaled = base.scaled(
            span,
            span,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(idle)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(
            (size - scaled.width()) // 2,
            (size - scaled.height()) // 2,
            scaled,
        )
        painter.end()

    glowing = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    glowing.fill(Qt.GlobalColor.transparent)
    active = QImage(str(active_path))
    if active.isNull():
        glowing = idle
    else:
        scaled = active.scaled(
            size,
            size,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter = QPainter(glowing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(0, 0, scaled)
        painter.end()

    _ACTIVITY_ICON_LAYERS.clear()
    _ACTIVITY_ICON_LAYERS[key] = (idle, glowing)
    return idle, glowing


class ActivityIconAnimator(QObject):
    """Cross-fade the Dock/taskbar app icon to the glowing logo while active."""

    UPDATE_MS = 45
    ICON_SIZE = 512
    LOGO_SPAN_RATIO = 900 / 1024
    PULSE_RATE = 2.4
    PULSE_FLOOR = 0.78
    FADE_RATE = 0.22
    MIN_STEP = 0.004

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._idle_layer, self._active_layer = _activity_icon_layers()
        self._idle_icon = QIcon(QPixmap.fromImage(self._idle_layer))
        self._active = False
        self._level = 0.0
        self._started = time.monotonic()
        self._last_alpha = None
        self._timer = QTimer(self)
        self._timer.setInterval(self.UPDATE_MS)
        self._timer.timeout.connect(self._advance)
        self._apply_icon(0.0)

    @property
    def active(self):
        return self._active

    def set_active(self, active):
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        if active:
            self._started = time.monotonic()
            if not self._timer.isActive():
                self._timer.start()
            self._advance()
        elif self._level <= 0.0:
            self._apply_icon(0.0)
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start()

    def _advance(self):
        target = 1.0 if self._active else 0.0
        if abs(target - self._level) > self.MIN_STEP:
            self._level += (target - self._level) * self.FADE_RATE
        else:
            self._level = target
        if self._active:
            elapsed = time.monotonic() - self._started
            pulse = self.PULSE_FLOOR + (1.0 - self.PULSE_FLOOR) * (
                0.5 + 0.5 * math.sin(elapsed * self.PULSE_RATE)
            )
            self._apply_icon(self._level * pulse)
            return
        if self._level <= self.MIN_STEP:
            self._level = 0.0
            self._apply_icon(0.0)
            self._timer.stop()
            return
        self._apply_icon(self._level)

    def _apply_icon(self, alpha):
        alpha = max(0.0, min(1.0, float(alpha)))
        if self._last_alpha is not None and abs(alpha - self._last_alpha) < self.MIN_STEP:
            return
        self._last_alpha = alpha
        if alpha <= 0.0:
            icon = self._idle_icon
        else:
            image = QImage(
                self.ICON_SIZE,
                self.ICON_SIZE,
                QImage.Format.Format_ARGB32_Premultiplied,
            )
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(0, 0, self._idle_layer)
            painter.setOpacity(alpha)
            painter.drawImage(0, 0, self._active_layer)
            painter.end()
            icon = QIcon(QPixmap.fromImage(image))
        self._window.setWindowIcon(icon)
        handle = self._window.windowHandle()
        if handle is not None:
            handle.setIcon(icon)

    def stop(self):
        self._timer.stop()
        self._active = False
        self._level = 0.0
        self._apply_icon(0.0)


def _blurred_window_snapshot(window):
    """Return a half-resolution blurred copy of the window for modal backdrops."""
    snapshot = window.grab()
    if snapshot.isNull():
        return QPixmap()
    scale = max(1.0, window.devicePixelRatioF())
    small = snapshot.scaled(
        max(1, int(snapshot.width() / scale / 2)),
        max(1, int(snapshot.height() / scale / 2)),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    # scaled() keeps the source pixmap's devicePixelRatio, so on a Retina
    # display the pixmap item's logical size is half the render target and
    # the blur only lands in the top-left quarter. The device pixels are
    # already the intended half-resolution size, so drop the DPR to 1.
    small.setDevicePixelRatio(1.0)
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(small)
    blur = QGraphicsBlurEffect()
    blur.setBlurRadius(18)
    blur.setBlurHints(QGraphicsBlurEffect.BlurHint.PerformanceHint)
    item.setGraphicsEffect(blur)
    scene.addItem(item)
    image = QImage(small.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    scene.render(painter, QRectF(image.rect()), QRectF(small.rect()))
    painter.end()
    return QPixmap.fromImage(image)


class DialogRevealEffect(QGraphicsEffect):
    """Fade and scale an in-window dialog card into place from its center.

    Rendering through an effect keeps the dialog's children from reflowing
    while it grows. At full size the source is drawn directly so text stays
    crisp and stops re-rasterising.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 0.0

    def _get_progress(self):
        return self._progress

    def _set_progress(self, value):
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    revealProgress = Property(float, _get_progress, _set_progress)

    def boundingRectFor(self, rect):
        return rect

    def draw(self, painter):
        progress = self._progress
        if progress >= 0.999:
            self.drawSource(painter)
            return
        offset = QPoint()
        pixmap = self.sourcePixmap(
            Qt.CoordinateSystem.LogicalCoordinates,
            offset,
            QGraphicsEffect.PixmapPadMode.NoPad,
        )
        if pixmap.isNull():
            return
        center = self.sourceBoundingRect().center()
        scale = 0.93 + 0.07 * progress
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(progress)
        painter.translate(center.x(), center.y())
        painter.scale(scale, scale)
        painter.translate(-center.x(), -center.y())
        painter.drawPixmap(QPointF(offset), pixmap)
        painter.restore()


class ModalBackdrop(QWidget):
    """Dimmed, blurred snapshot of the window behind an in-window dialog."""

    FADE_IN_MS = 220
    FADE_OUT_MS = 150

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("modalBackdrop")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._snapshot = QPixmap()
        self._fade = 0.0
        self._fade_animation = None
        self._dismiss = None

    def refresh(self):
        self._snapshot = _blurred_window_snapshot(self.parentWidget())
        self._fade = 0.0
        self.update()

    def _get_fade(self):
        return self._fade

    def _set_fade(self, value):
        self._fade = max(0.0, min(1.0, float(value)))
        self.update()

    backdropFade = Property(float, _get_fade, _set_fade)

    def create_fade_animation(self, target, duration, easing):
        if self._fade_animation is not None:
            self._fade_animation.stop()
        animation = QPropertyAnimation(self, b"backdropFade", self)
        animation.setDuration(duration)
        animation.setStartValue(self._fade)
        animation.setEndValue(float(target))
        animation.setEasingCurve(easing)
        self._fade_animation = animation
        return animation

    def start_fade(self):
        animation = self.create_fade_animation(
            1.0, self.FADE_IN_MS, QEasingCurve.Type.OutCubic
        )
        animation.start()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(self._fade)
        if not self._snapshot.isNull():
            painter.drawPixmap(self.rect(), self._snapshot)
        painter.fillRect(
            self.rect(),
            rta_theme.qcolor(rta_theme.current_theme().modal_dim, 150),
        )
        painter.end()

    def mousePressEvent(self, event):
        # Clicking the blurred area is the same as choosing the dialog's
        # cancel/close action.
        if self._dismiss is not None:
            self._dismiss()
        event.accept()


class InWindowDialog(QDialog):
    """App-styled modal card that sits over the main window.

    The card is a child widget (not a separate window), so it stays aligned
    with the program buttons while a blurred snapshot dims the rest of the UI.
    """

    CARD_STYLE = ""
    OPEN_MS = 220
    CLOSE_MS = 150

    def __init__(self, parent=None, *, width=None):
        window = parent.window() if parent is not None else None
        super().__init__(window)
        self.setWindowFlags(Qt.WindowType.Widget)
        self.setObjectName("updatePrompt")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setModal(True)
        self._window = window
        self._backdrop = None
        self._dialog_animation = None
        self._closing = False
        self._pending_result = None
        self._disabled_widgets = []
        self._dismiss_on_backdrop = True
        self._theme_extra_css = ""
        self._theme_styled = False
        if width is not None:
            self.setFixedWidth(width)

    def apply_theme_styles(self, extra=None):
        """Apply the current theme's dialog styles plus optional caller rules."""
        if extra is not None:
            self._theme_extra_css = extra
        self._theme_styled = True
        self.setStyleSheet(
            rta_theme.dialog_stylesheet(getattr(self, "_theme_extra_css", ""))
        )
        self.update()

    def _content_size(self):
        width = self.width()
        if width <= 0:
            width = 460
        self.setFixedWidth(width)
        layout = self.layout()
        if layout is None:
            return 120
        layout.activate()
        height = layout.heightForWidth(width)
        if height <= 0:
            height = layout.sizeHint().height()
        return max(1, height)

    def _prepare_geometry(self):
        if self._window is None:
            return
        if not self._theme_styled:
            self.apply_theme_styles()
        width = self.width() or 460
        width = min(width, max(300, self._window.width() - 48))
        self.setFixedWidth(width)
        height = self._content_size()
        height = min(height, max(160, self._window.height() - 48))
        self.setFixedSize(width, height)
        x = max(12, (self._window.width() - width) // 2)
        y = max(12, (self._window.height() - height) // 2)
        self.move(x, y)

    def _enter_modal(self):
        if self._window is None:
            return
        self._prepare_geometry()
        if self._backdrop is None:
            self._backdrop = ModalBackdrop(self._window)
            self._backdrop.setGeometry(self._window.rect())
            self._backdrop._dismiss = self.reject if self._dismiss_on_backdrop else None
            self._backdrop.hide()
        self._backdrop.refresh()
        self._backdrop.setGeometry(self._window.rect())
        self._backdrop.show()
        self._backdrop.raise_()
        self._backdrop.start_fade()

        central = getattr(self._window, "centralWidget", lambda: None)()
        if central is not None and central.isEnabled():
            central.setEnabled(False)
            self._disabled_widgets.append(central)
        for other in self._window.findChildren(InWindowDialog):
            if other is self or not other.isVisible() or not other.isEnabled():
                continue
            other.setEnabled(False)
            self._disabled_widgets.append(other)
        self.raise_()

    def _leave_modal(self):
        if self._dialog_animation is not None:
            self._dialog_animation.stop()
            self._dialog_animation = None
        self._closing = False
        self._pending_result = None
        self.setGraphicsEffect(None)
        if self._backdrop is not None:
            if self._backdrop._fade_animation is not None:
                self._backdrop._fade_animation.stop()
                self._backdrop._fade_animation = None
            self._backdrop.hide()
            self._backdrop.deleteLater()
            self._backdrop = None
        for widget in reversed(self._disabled_widgets):
            try:
                widget.setEnabled(True)
            except RuntimeError:
                pass
        self._disabled_widgets = []

    def _primary_button(self):
        buttons = [
            button for button in self.findChildren(QPushButton)
            if button.isVisible() and button.isEnabled()
        ]
        for button in buttons:
            if button.objectName() in {"enableUpdates", "installUpdate", "confirmButton"}:
                return button
        return buttons[-1] if buttons else None

    def _focus_primary(self):
        button = self._primary_button()
        if button is not None:
            button.setFocus(Qt.FocusReason.OtherFocusReason)

    def _animate_in(self):
        if self._dialog_animation is not None:
            return
        effect = self.graphicsEffect()
        if not isinstance(effect, DialogRevealEffect):
            effect = DialogRevealEffect(self)
            effect.revealProgress = 0.0
            self.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"revealProgress", self)
        animation.setDuration(self.OPEN_MS)
        animation.setStartValue(effect.revealProgress)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        def finish():
            if self._dialog_animation is not animation:
                return
            effect.revealProgress = 1.0
            # Keep the effect attached at full size so the dialog's text is
            # never re-rasterised mid-session (which reads as a glyph shift).
            self._dialog_animation = None

        animation.finished.connect(finish)
        self._dialog_animation = animation
        animation.start()

    def _animate_out(self):
        if self._dialog_animation is not None:
            self._dialog_animation.stop()
        self._dialog_animation = None
        group = QParallelAnimationGroup(self)
        effect = self.graphicsEffect()
        if isinstance(effect, DialogRevealEffect):
            fade = QPropertyAnimation(effect, b"revealProgress", self)
            fade.setDuration(self.CLOSE_MS)
            fade.setStartValue(effect.revealProgress)
            fade.setEndValue(0.0)
            fade.setEasingCurve(QEasingCurve.Type.InCubic)
            group.addAnimation(fade)
        if self._backdrop is not None:
            fade = self._backdrop.create_fade_animation(
                0.0, self.CLOSE_MS, QEasingCurve.Type.InCubic
            )
            group.addAnimation(fade)

        def finish():
            if self._dialog_animation is not group:
                return
            self._dialog_animation = None
            result = self._pending_result
            self._closing = False
            self._pending_result = None
            QDialog.done(self, result)

        group.finished.connect(finish)
        self._dialog_animation = group
        group.start()

    def done(self, result):
        if self._closing:
            return
        if (
            self._window is None
            or self._backdrop is None
            or not self.isVisible()
        ):
            super().done(result)
            return
        self._closing = True
        self._pending_result = result
        self._animate_out()

    def exec(self):
        if self._window is None:
            return super().exec()
        self._enter_modal()
        try:
            return super().exec()
        finally:
            self._leave_modal()

    def showEvent(self, event):
        super().showEvent(event)
        if self._window is None:
            return
        self._prepare_geometry()
        if self._backdrop is not None:
            self._backdrop.raise_()
        self.raise_()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._animate_in()
        QTimer.singleShot(0, self._focus_primary)

    def closeEvent(self, event):
        if self._window is not None and self._backdrop is not None:
            event.ignore()
            if not self._closing:
                self.reject()
            return
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if self._closing:
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = QApplication.focusWidget()
            target = focused if isinstance(focused, QPushButton) else self._primary_button()
            if isinstance(target, QPushButton) and target.isEnabled():
                target.click()
                event.accept()
                return
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        # WA_TranslucentBackground keeps the corners transparent; paint the
        # rounded card ourselves because a styled background is suppressed on
        # embedded translucent dialogs.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        bounds = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        card = QPainterPath()
        card.addRoundedRect(bounds, 18, 18)
        painter.fillPath(card, QColor(theme.dialog_bg))
        painter.setPen(QPen(rta_theme.qcolor(theme.border, 120), 1))
        painter.drawPath(card)
        painter.end()


def show_app_alert(parent, title, message, *, confirm_text="OK"):
    """Show an app-styled alert inside the main window."""
    dialog = InWindowDialog(parent)
    dialog.setFixedWidth(440)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(8)
    title_label = QLabel(title, objectName="promptTitle")
    layout.addWidget(title_label)
    detail = QLabel(message, objectName="promptDetail")
    detail.setWordWrap(True)
    layout.addWidget(detail)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    ok = AnimatedButton(confirm_text, objectName="enableUpdates")
    buttons.addWidget(ok)
    layout.addSpacing(4)
    layout.addLayout(buttons)
    ok.clicked.connect(dialog.accept)
    dialog.exec()


def ask_app_confirmation(parent, title, message, confirm_text="Continue", cancel_text="Cancel"):
    """Ask for confirmation in an app-styled in-window dialog."""
    dialog = InWindowDialog(parent)
    dialog.setFixedWidth(440)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(22, 18, 22, 18)
    layout.setSpacing(8)
    layout.addWidget(QLabel(title, objectName="promptTitle"))
    detail = QLabel(message, objectName="promptDetail")
    detail.setWordWrap(True)
    layout.addWidget(detail)
    buttons = QHBoxLayout()
    buttons.setSpacing(8)
    buttons.addStretch(1)
    cancel = AnimatedButton(cancel_text)
    cancel.clicked.connect(dialog.reject)
    confirm = AnimatedButton(confirm_text, objectName="confirmButton")
    confirm.clicked.connect(dialog.accept)
    buttons.addWidget(cancel)
    buttons.addWidget(confirm)
    layout.addSpacing(4)
    layout.addLayout(buttons)
    return dialog.exec() == QDialog.DialogCode.Accepted


def open_releases_with_warning(parent):
    """Warn that Releases opens GitHub in the browser, then redirect on confirm."""
    if not ask_app_confirmation(
        parent,
        "Open GitHub Releases?",
        "Radiant Task Assistant releases are published on GitHub. If you continue, "
        "you will be redirected away from RTA to the releases page in your web browser.",
        "Continue to GitHub",
        "Cancel",
    ):
        return False
    return bool(QDesktopServices.openUrl(QUrl(f"{GITHUB_REPOSITORY_URL}/releases")))


class BootSplash(QWidget):
    """Brief animated startup screen using the app's purple starry theme."""
    STAR_COUNT = 64

    def __init__(self):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(460, 220)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._started = time.monotonic()
        self._elapsed = 0.0
        self._last_advance = self._started
        self._progress = 0.03
        self._target_progress = 0.08
        self._dots = 0
        self._status_text = "Starting up"
        self._ready_to_close = False
        rng = random.Random()
        self.stars = _generate_stars(self.STAR_COUNT, rng)
        self._star_phases = [rng.uniform(0.0, math.tau) for _ in self.stars]
        self._logo = rta_theme.themed_logo()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(35)
        screen = QApplication.primaryScreen()
        if screen:
            bounds = screen.availableGeometry()
            self.move(bounds.center().x() - self.width() // 2, bounds.center().y() - self.height() // 2)

    def _advance(self):
        now = time.monotonic()
        self._elapsed = now - self._started
        step_seconds = max(0.0, min(0.1, now - self._last_advance))
        self._last_advance = now
        remaining = self._target_progress - self._progress
        if abs(remaining) <= 0.002:
            self._progress = self._target_progress
        else:
            self._progress += remaining * (1.0 - math.exp(-step_seconds / 0.24))
        self._dots = int(self._elapsed / 0.32) % 4
        self.update()

    def set_stage(self, status, progress):
        """Set the current startup step and ease the bar toward its progress."""
        self._status_text = status
        target = max(0.0, min(0.97, float(progress)))
        self._target_progress = max(self._target_progress, target)
        self.repaint()

    def set_ready(self):
        self._ready_to_close = True
        self._timer.stop()
        self._elapsed = time.monotonic() - self._started
        self._progress = 1.0
        self._target_progress = 1.0
        self._status_text = "Ready"
        self.repaint()

    def set_status(self, text):
        self._status_text = text
        self.repaint()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        bounds = QRectF(2, 2, self.width() - 4, self.height() - 4)
        panel = QPainterPath()
        panel.addRoundedRect(bounds, 22, 22)
        gradient = QLinearGradient(bounds.topLeft(), bounds.bottomRight())
        gradient.setColorAt(0.0, QColor(theme.dialog_bg))
        gradient.setColorAt(1.0, QColor(theme.header_end))
        painter.fillPath(panel, gradient)

        # Twinkling randomized starfield clipped to the rounded splash panel.
        painter.save()
        painter.setClipPath(panel)
        painter.setPen(Qt.PenStyle.NoPen)
        if theme.show_stars:
            for (x, y, radius, alpha), phase in zip(self.stars, self._star_phases):
                twinkle = 0.72 + 0.28 * math.sin(self._elapsed * 2.1 + phase)
                color = QColor(theme.star)
                color.setAlpha(max(12, round(alpha * twinkle)))
                painter.setBrush(color)
                diameter = max(1, round(radius * 1.8))
                cx, cy = int(x * self.width()), int(y * self.height())
                painter.drawEllipse(cx - diameter // 2, cy - diameter // 2, diameter, diameter)
        painter.restore()

        painter.setPen(QPen(rta_theme.qcolor(theme.border, 125), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(panel)

        logo_rect = QRectF(18, 24, 54, 54)
        pulse = 0.5 + 0.5 * math.sin(self._elapsed * 2.4)
        glow_radius = 46.0 + 8.0 * pulse
        _paint_pulse_glow(painter, logo_rect.center(), glow_radius, pulse)

        if not self._logo.isNull():
            scale = 1.0 + 0.035 * math.sin(self._elapsed * 3.2)
            painter.save()
            painter.translate(logo_rect.center())
            painter.scale(scale, scale)
            painter.drawPixmap(
                QRectF(-27, -27, 54, 54), self._logo, QRectF(self._logo.rect())
            )
            painter.restore()

        painter.setPen(QColor(theme.text))
        painter.setFont(QFont("Arial", 18, QFont.Weight.Bold))
        painter.drawText(QRectF(78, 28, 330, 42), Qt.AlignmentFlag.AlignVCenter, APP_NAME)
        painter.setPen(QColor(theme.link))
        painter.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        painter.drawText(QRectF(80, 72, 160, 24), Qt.AlignmentFlag.AlignVCenter, f"v{APP_VERSION}")
        painter.setPen(QColor(theme.subtitle))
        painter.setFont(QFont("Arial", 11))
        painter.drawText(
            QRectF(30, 118, 390, 26), Qt.AlignmentFlag.AlignVCenter,
            self._status_text + "." * self._dots,
        )

        track = QRectF(30, 170, self.width() - 60, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rta_theme.qcolor(theme.control_border, 55))
        painter.drawRoundedRect(track, 4, 4)
        progress = max(0.0, min(1.0, self._progress))
        if progress > 0.0:
            fill = QRectF(
                track.left(), track.top(),
                max(track.height(), track.width() * progress), track.height(),
            )
            fill_path = QPainterPath()
            fill_path.addRoundedRect(fill, 4, 4)
            fill_gradient = QLinearGradient(fill.topLeft(), fill.topRight())
            fill_gradient.setColorAt(0.0, QColor(theme.progress_fill))
            fill_gradient.setColorAt(1.0, QColor(theme.progress_fill))
            painter.setBrush(fill_gradient)
            painter.drawPath(fill_path)

            painter.save()
            painter.setClipPath(fill_path)
            sheen_x = track.left() - 90 + ((self._elapsed * 190) % (track.width() + 180))
            sheen = QRectF(sheen_x, track.top() - 1, 78, track.height() + 2)
            sheen_gradient = QLinearGradient(sheen.topLeft(), sheen.topRight())
            sheen_gradient.setColorAt(0.0, QColor(255, 255, 255, 0))
            sheen_gradient.setColorAt(0.5, QColor(255, 255, 255, 80))
            sheen_gradient.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.setBrush(sheen_gradient)
            painter.drawRoundedRect(sheen, 2, 2)
            painter.restore()
        painter.end()


class UptimeBadge(QLabel):
    """Clickable header timer pill painted directly so its corners stay round.

    A stylesheet border-radius is unreliable on a short translucent QLabel, so
    the pill is drawn here at exactly half the widget height. Clicking it (or
    pressing Enter/Space while focused) resets the active tab's timer.
    """

    reset_requested = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setObjectName("uptimeBadge")
        self._hovered = False
        self._pressed = False
        font = QFont(self.font())
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Bold)
        self.setFont(font)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hover_level = 0.0
        self._press_level = 0.0
        self._pulse_level = 0.0
        self._hover_animation = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_animation.setDuration(170)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_animation = QPropertyAnimation(self, b"pressLevel", self)
        self._press_animation.setDuration(120)
        self._press_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pulse_animation = QPropertyAnimation(self, b"pulseLevel", self)
        self._pulse_animation.setDuration(320)
        self._pulse_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_hover_level(self):
        return self._hover_level

    def _set_hover_level(self, value):
        self._hover_level = max(0.0, min(1.0, float(value)))
        self.update()

    hoverLevel = Property(float, _get_hover_level, _set_hover_level)

    def _get_press_level(self):
        return self._press_level

    def _set_press_level(self, value):
        self._press_level = max(0.0, min(1.0, float(value)))
        self.update()

    pressLevel = Property(float, _get_press_level, _set_press_level)

    def _get_pulse_level(self):
        return self._pulse_level

    def _set_pulse_level(self, value):
        self._pulse_level = max(0.0, min(1.0, float(value)))
        self.update()

    pulseLevel = Property(float, _get_pulse_level, _set_pulse_level)

    @staticmethod
    def _animate_level(animation, current, target, duration):
        animation.stop()
        animation.setDuration(duration)
        animation.setStartValue(float(current))
        animation.setEndValue(float(target))
        animation.start()

    def _play_pulse(self):
        self._pulse_animation.stop()
        self._pulse_level = 1.0
        self._pulse_animation.setStartValue(1.0)
        self._pulse_animation.setEndValue(0.0)
        self._pulse_animation.start()

    def sizeHint(self):
        base = super().sizeHint()
        return QSize(base.width() + 18, max(18, base.height() + 2))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = rta_theme.current_theme()
        bounds = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = min(bounds.height() / 2, 9.0)
        level = max(
            self._hover_level,
            self._press_level,
            1.0 if self.hasFocus() else 0.0,
        )
        border = _blend_color(
            rta_theme.qcolor(theme.control_border, 75),
            rta_theme.qcolor(theme.border, 165),
            level,
        )
        fill = _blend_color(
            rta_theme.qcolor(theme.well, 130),
            rta_theme.qcolor(theme.well_hover, 185),
            level,
        )
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(bounds, radius, radius)
        if self._pulse_level > 0.001:
            pulse = self._pulse_level
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(rta_theme.qcolor(theme.accent_light, round(80 * pulse)))
            painter.drawRoundedRect(bounds, radius, radius)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(rta_theme.qcolor(theme.accent_soft, round(150 * pulse)), 1.2))
            painter.drawRoundedRect(
                bounds.adjusted(1.0, 1.0, -1.0, -1.0), radius - 1, radius - 1
            )
        icon_rect = QRectF(bounds.x() + 5, bounds.y(), 13, bounds.height())
        painter.setPen(_blend_color(QColor(theme.uptime_icon), QColor(theme.uptime_icon_hover), level))
        painter.drawText(
            icon_rect,
            Qt.AlignmentFlag.AlignCenter,
            "↺",
        )
        painter.setPen(_blend_color(QColor(theme.hotkey_text), QColor(theme.text), level))
        painter.drawText(
            bounds.adjusted(20, 0, -8, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            self.text(),
        )
        painter.end()

    def enterEvent(self, event):
        self._hovered = True
        self._animate_level(self._hover_animation, self._hover_level, 1.0, 170)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self._animate_level(self._hover_animation, self._hover_level, 0.0, 220)
        self._animate_level(self._press_animation, self._press_level, 0.0, 140)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self._pressed = True
            self._animate_level(self._press_animation, self._press_level, 1.0, 90)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed and self.rect().contains(
            event.position().toPoint()
        )
        self._pressed = False
        self._animate_level(self._press_animation, self._press_level, 0.0, 180)
        if was_pressed and event.button() == Qt.MouseButton.LeftButton:
            self._play_pulse()
            self.reset_requested.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space,
        ):
            self._play_pulse()
            self.reset_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ThemeTransitionOverlay(QWidget):
    """Crossfades a snapshot of the old theme over the restyled window.

    A theme switch is one synchronous stylesheet swap, so on its own it cuts
    straight from one palette to the next. Holding the previous frame on top
    and fading it out turns that cut into a short dissolve. The snapshot is
    taken through the window, so the theme picker dialog dissolves with
    everything else, and grabbing while an earlier fade is still running makes
    rapid switching chain smoothly instead of flashing. Mouse events pass
    straight through, so the picker stays clickable mid-fade.
    """

    FADE_MS = 260

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("themeTransition")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._snapshot = QPixmap()
        self._opacity = 0.0
        self._animation = QPropertyAnimation(self, b"snapshotOpacity", self)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._animation.finished.connect(self._finish)

    def _get_opacity(self):
        return self._opacity

    def _set_opacity(self, value):
        self._opacity = max(0.0, min(1.0, float(value)))
        self.update()

    snapshotOpacity = Property(float, _get_opacity, _set_opacity)

    def hold(self, snapshot):
        """Freeze the current frame on top before the new theme is applied."""
        self._animation.stop()
        self._snapshot = snapshot
        self._opacity = 1.0
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.update()

    def release(self):
        """Fade the held frame out to reveal the new theme underneath."""
        self._animation.stop()
        self._animation.setDuration(max(1, round(self.FADE_MS * self._opacity)))
        self._animation.setStartValue(self._opacity)
        self._animation.setEndValue(0.0)
        self._animation.start()

    def _finish(self):
        self.hide()
        self._snapshot = QPixmap()

    def paintEvent(self, _event):
        if self._snapshot.isNull() or self._opacity <= 0.0:
            return
        parent = self.parentWidget()
        if parent is not None and self.size() != parent.size():
            self.setGeometry(parent.rect())
        painter = QPainter(self)
        painter.setOpacity(self._opacity)
        painter.drawPixmap(
            QRectF(self.rect()), self._snapshot, QRectF(self._snapshot.rect())
        )
        painter.end()


class ThemeSwatchButton(QPushButton):
    """Selectable preview card for one app theme."""

    CARD_WIDTH = 250
    CARD_HEIGHT = 96
    HOVER_MS = 160
    SELECT_MS = 220

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self._theme = theme
        self._hover_level = 0.0
        self._selection_level = 0.0
        self._hover_animation = QPropertyAnimation(self, b"hoverLevel", self)
        self._hover_animation.setDuration(self.HOVER_MS)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._selection_animation = QPropertyAnimation(self, b"selectionLevel", self)
        self._selection_animation.setDuration(self.SELECT_MS)
        self._selection_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.is_default = theme.key == rta_theme.DEFAULT_THEME_KEY
        self.setCheckable(True)
        self.setFixedSize(self.CARD_WIDTH, self.CARD_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        accessible = f"{theme.label} theme"
        if self.is_default:
            accessible += " (default)"
        self.setAccessibleName(accessible)
        tooltip = theme.description
        if self.is_default:
            tooltip += " This is the default theme."
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toggled.connect(self._animate_selection)

    def _get_hover_level(self):
        return self._hover_level

    def _set_hover_level(self, value):
        self._hover_level = max(0.0, min(1.0, float(value)))
        self.update()

    hoverLevel = Property(float, _get_hover_level, _set_hover_level)

    def _get_selection_level(self):
        return self._selection_level

    def _set_selection_level(self, value):
        self._selection_level = max(0.0, min(1.0, float(value)))
        self.update()

    selectionLevel = Property(float, _get_selection_level, _set_selection_level)

    def _animate_selection(self, checked):
        AnimatedButton._animate_level(
            self._selection_animation,
            self._selection_level,
            1.0 if checked else 0.0,
            self.SELECT_MS,
        )

    def enterEvent(self, event):
        AnimatedButton._animate_level(
            self._hover_animation, self._hover_level, 1.0, self.HOVER_MS
        )
        super().enterEvent(event)

    def leaveEvent(self, event):
        AnimatedButton._animate_level(
            self._hover_animation, self._hover_level, 0.0, self.HOVER_MS
        )
        super().leaveEvent(event)

    def paintEvent(self, _event):
        theme = self._theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        card = QPainterPath()
        card.addRoundedRect(bounds, 14, 14)
        painter.setClipPath(card)
        gradient = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
        gradient.setColorAt(0.0, QColor(theme.backdrop_top))
        gradient.setColorAt(1.0, QColor(theme.backdrop_bottom))
        painter.fillPath(card, gradient)

        header = QRectF(bounds.left() + 12, bounds.top() + 12, bounds.width() - 24, 34)
        header_path = QPainterPath()
        header_path.addRoundedRect(header, 9, 9)
        header_gradient = QLinearGradient(header.topLeft(), header.topRight())
        header_gradient.setColorAt(0.0, QColor(theme.header_start))
        header_gradient.setColorAt(1.0, QColor(theme.header_end))
        painter.fillPath(header_path, header_gradient)
        painter.setPen(QPen(rta_theme.qcolor(theme.border, 110), 1))
        painter.drawPath(header_path)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.accent))
        painter.drawEllipse(QPointF(header.left() + 16, header.center().y()), 4.0, 4.0)
        painter.setPen(QColor(theme.text))
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(
            QRectF(header.left() + 28, header.top(), header.width() - 36, header.height()),
            int(Qt.AlignmentFlag.AlignLeft.value) | int(Qt.AlignmentFlag.AlignVCenter.value),
            theme.label,
        )
        if self.is_default:
            badge = QRectF(header.right() - 62, header.center().y() - 9, 54, 18)
            painter.setPen(QPen(rta_theme.qcolor(theme.control_border, 90), 1))
            painter.setBrush(rta_theme.qcolor(theme.well, 150))
            painter.drawRoundedRect(badge, 9, 9)
            badge_font = QFont(self.font())
            badge_font.setPixelSize(8)
            badge_font.setWeight(QFont.Weight.Bold)
            badge_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
            painter.setFont(badge_font)
            painter.setPen(QColor(theme.muted))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "DEFAULT")

        button = QRectF(bounds.left() + 14, header.bottom() + 12, 82, 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.action_button))
        painter.drawRoundedRect(button, 11, 11)
        pill = QRectF(button.right() + 10, button.top(), 96, 22)
        painter.setBrush(rta_theme.qcolor(theme.well, 170))
        painter.drawRoundedRect(pill, 11, 11)
        painter.setPen(QPen(rta_theme.qcolor(theme.control_border, 90), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(pill, 11, 11)
        painter.setPen(QColor(theme.action_button_text))
        painter.drawText(button, Qt.AlignmentFlag.AlignCenter, "Button")
        painter.setPen(QColor(theme.muted))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, "Status")
        painter.setClipping(False)

        ring = QRectF(self.rect()).adjusted(1.1, 1.1, -1.1, -1.1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        selection = self._selection_level
        focus = 1.0 if self.hasFocus() else 0.0
        outline = max(self._hover_level, focus) * (1.0 - selection)
        if outline > 0.001:
            painter.setPen(QPen(rta_theme.qcolor(theme.accent, round(150 * outline)), 1.6))
            painter.drawRoundedRect(ring, 14, 14)
        if selection > 0.001:
            # Soft accent bloom behind the ring, so a selection settles in
            # rather than snapping on with the click.
            painter.setPen(QPen(rta_theme.qcolor(theme.accent, round(70 * selection)), 5.0))
            painter.drawRoundedRect(ring, 15, 15)
            painter.setPen(
                QPen(
                    rta_theme.qcolor(theme.accent, round(255 * selection)),
                    1.4 + 0.8 * selection,
                )
            )
            painter.drawRoundedRect(ring, 14, 14)
        painter.end()


class LogBuffer:
    """Session history for an activity log, with a visible window over it.

    The log widget keeps only a few hundred entries on screen so it stays fast,
    which used to throw earlier messages away for good. This keeps the whole
    session in memory instead and lets the view show more of it on request, so
    a message that scrolled out of the visible window can still be read back.
    """

    def __init__(self, limit=300, capacity=5000, step=300):
        self.limit = max(1, int(limit))
        self.capacity = max(self.limit, int(capacity))
        self.step = max(1, int(step))
        self.entries = collections.deque(maxlen=self.capacity)

    def __len__(self):
        return len(self.entries)

    def append(self, stamp, message):
        self.entries.append((stamp, message))

    def visible(self):
        """Return the entries the view should show at the current limit."""
        if self.limit >= len(self.entries):
            return list(self.entries)
        return list(collections.deque(self.entries, maxlen=self.limit))

    def total(self):
        return len(self.entries)

    def can_load_more(self):
        return self.limit < len(self.entries)

    def load_more(self):
        """Widen the visible window by one step; returns the new limit."""
        self.limit = min(self.capacity, self.limit + self.step)
        return self.limit

    def clear(self):
        self.entries.clear()
        self.limit = min(self.limit, 300)


class TaskAssistantWindow(QMainWindow):
    activation_hotkey_pressed = Signal()
    hotkey_recorded = Signal(str)
    hotkey_cancelled = Signal()
    hotkey_capture_failed = Signal(str)
    macro_hotkey_pressed = Signal()
    macro_play_hotkey_pressed = Signal()
    macro_error = Signal(str)
    MACRO_RUN_WIDE_MIN_WIDTH = 700
    AUTOCLICKER_OPTIONS_WIDE_MIN_WIDTH = 880
    REPEAT_COUNT_TEXT = "Repeat a set number of times"
    REPEAT_COUNT_STACKED_TEXT = "Repeat a set\nnumber of times"
    # Width available inside the stacked Autoclicker REPEAT card at the
    # 640 px minimum window size. The count option switches to two rows when
    # its single-line layout cannot fit in this space.
    REPEAT_OPTION_COMPACT_ROOM = 506

    def __init__(self, startup_progress=None):
        super().__init__()

        def report_startup(status, progress):
            if startup_progress is not None:
                startup_progress(status, progress)

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.activity_icon = ActivityIconAnimator(self)
        # Allow a compact window while responsive rows stack instead of
        # clipping. Below this floor controls would run out of room.
        self.setMinimumSize(640, 480)
        self.resize(920, 740)
        self.events = queue.Queue()
        self.tesseract_install_prompted = False
        self.windows_uipi_prompted = False
        self._restarting_for_elevation = False
        self.automatic = True
        self.assistant = TaskAssistant(self.events.put, lambda: self.automatic)
        self.settings = QSettings("RobloxTaskAssistant", "RobloxTaskAssistant")
        rta_theme.set_current_theme(
            self.settings.value("theme", rta_theme.DEFAULT_THEME_KEY)
        )
        saved_afk_state = self.settings.value("afk_mode_enabled", False)
        if isinstance(saved_afk_state, str):
            saved_afk_state = saved_afk_state.strip().lower() in {"1", "true", "yes", "on"}
        self.afk_mode = bool(saved_afk_state)
        self.assistant.set_afk_mode(self.afk_mode)
        self.saved_hotkey = str(self.settings.value("activation_hotkey", "") or "")
        self.macro_play_hotkey = str(self.settings.value("macro_play_hotkey", "") or "")
        saved_developer_state = self.settings.value("developer_tools_enabled", False)
        if isinstance(saved_developer_state, str):
            saved_developer_state = saved_developer_state.strip().lower() in {"1", "true", "yes", "on"}
        self.developer_enabled = bool(saved_developer_state)
        saved_macro_mouse = self.settings.value("macro_record_mouse", True)
        if isinstance(saved_macro_mouse, str):
            saved_macro_mouse = saved_macro_mouse.strip().lower() in {"1", "true", "yes", "on"}
        self.macro_capture_mouse = bool(saved_macro_mouse)
        saved_macro_loop = self.settings.value("macro_loop_playback", False)
        if isinstance(saved_macro_loop, str):
            saved_macro_loop = saved_macro_loop.strip().lower() in {"1", "true", "yes", "on"}
        self.macro_loop_playback = bool(saved_macro_loop)
        try:
            saved_macro_speed = float(self.settings.value("macro_playback_speed", 1.0))
        except (TypeError, ValueError):
            saved_macro_speed = 1.0
        self.macro_playback_speed = saved_macro_speed if saved_macro_speed in {0.5, 1.0, 1.5, 2.0} else 1.0
        app_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        self.default_shortcut_sound_path = str(app_root / "assets" / "activation-default.mp3")
        saved_shortcut_sound = str(self.settings.value("shortcut_sound_path", "") or "")
        if saved_shortcut_sound and Path(saved_shortcut_sound).is_file():
            self.shortcut_sound_path = saved_shortcut_sound
        else:
            self.shortcut_sound_path = self.default_shortcut_sound_path
            if saved_shortcut_sound:
                self.settings.remove("shortcut_sound_path")
        saved_stop_sound = str(self.settings.value("stop_sound_path", "") or "")
        self.stop_sound_path = saved_stop_sound if saved_stop_sound and Path(saved_stop_sound).is_file() else self.default_shortcut_sound_path
        if saved_stop_sound and not Path(saved_stop_sound).is_file():
            self.settings.remove("stop_sound_path")
        saved_sound_enabled = self.settings.value("shortcut_sound_enabled", False)
        if isinstance(saved_sound_enabled, str):
            saved_sound_enabled = saved_sound_enabled.strip().lower() in {"1", "true", "yes", "on"}
        self.shortcut_sound_enabled = bool(saved_sound_enabled)
        self._shortcut_sound_playback = None
        self._windows_volume_warning_shown = False
        try:
            saved_volume = int(self.settings.value("shortcut_sound_volume", 4))
        except (TypeError, ValueError):
            saved_volume = 4
        self.shortcut_sound_volume = min(6, max(1, saved_volume))
        self.shortcut_sound_checks = []
        self.shortcut_sound_labels = []
        self.shortcut_sound_preview_buttons = []
        self.sound_volume_sliders = []
        self.sound_volume_labels = []
        self.stop_sound_path_labels = []
        self.stop_sound_preview_buttons = []
        self.sound_option_containers = []
        self.sound_option_sections = {}
        self._sound_option_animations = {}
        self.hotkey_monitors = []
        self.hotkey_recording = False
        self._hotkey_permission_notice_shown = False
        self._hotkey_permission_dialog_shown = False
        self.macro_recording = False
        self.macro_playing = False
        self.macro_events = []
        self.macro_duration = 0.0
        self.macro_record_started = 0.0
        self.macro_record_pressed = set()
        self.macro_record_buttons = set()
        self.macro_record_last_mouse = None
        self._macro_last_press_was_suppressed = False
        self._macro_capture_mouse = self.macro_capture_mouse
        self._macro_ignore_until = 0.0
        self._macro_limit_reason = ""
        self._macro_permission_notice_shown = False
        self.macro_recorder_monitors = []
        self.macro_playback_pressed = set()
        self.macro_playback_buttons = set()
        # Inputs actually sent via pyautogui (subset of the logical sets
        # above). Tracked separately so a mid-playback Automatic toggle
        # cannot strand a physically held key/button.
        self.macro_playback_physical_pressed = set()
        self.macro_playback_physical_buttons = set()
        self._macro_scroll_remainder = 0.0
        self.macro_playback_timer = None
        self._macro_playback_started = 0.0
        self._macro_playback_paused_at = None
        self._macro_playback_announced = False
        self._macro_playback_index = 0
        self._macro_playback_cycle = 1
        self._macro_countdown_remaining = 0
        self._macro_countdown_timer = None
        self._macro_loaded_path = ""
        self.developer_checks = []
        self.developer_setting_containers = []
        self.secondary_developer_cards = {}
        self.developer_control_cards = []
        self._developer_card_animations = {}
        self._developer_content_animations = {}
        self.job_expanded = False
        self._job_animations = {}
        self._restart_fade_animations = {}
        self._visibility_fade_animations = {}
        self.shortcut_rows = []
        self._guide_scroll_pin = None
        self._autoclicker_guide_scroll_pin = None
        self._macro_guide_scroll_pin = None
        self.auto_checks = []
        self.monitor_containers = []
        self.hotkey_values = []
        self.record_hotkey_buttons = []
        self.macro_play_hotkey_values = []
        self.macro_play_record_buttons = []
        self.macro_play_hotkey_recording = False
        self.active_tab_name = "Job Assistant"
        self._relaunching_for_permission_repair = False
        self._scanner_status = "Stopped"
        self.status_badges = []
        self.header_logos = []
        self.main_header_subtitle = None
        self.restart_buttons = []
        self.restart_slots = []
        self.header_layouts = []
        self.footer_rows = []
        self.changelog_button = None
        self.theme_button = None
        self.uptime_labels = []
        self.session_uptime_labels = []
        self._session_started_at = time.monotonic()
        self._uptime_last_sample = self._session_started_at
        self._program_active_seconds = {
            "Job Assistant": 0.0,
            "Autoclicker": 0.0,
            "Macro Recorder": 0.0,
        }
        self.activation_hotkey_pressed.connect(self.toggle_scanning_hotkey)
        self.hotkey_recorded.connect(self._save_recorded_hotkey)
        self.hotkey_cancelled.connect(self._cancel_hotkey_recording)
        self.hotkey_capture_failed.connect(self._hotkey_recording_failed)
        self.macro_hotkey_pressed.connect(
            self._macro_hotkey_stop, Qt.ConnectionType.QueuedConnection
        )
        self.macro_play_hotkey_pressed.connect(
            self._macro_play_hotkey_toggle, Qt.ConnectionType.QueuedConnection
        )
        self.macro_error.connect(self._macro_log_event, Qt.ConnectionType.QueuedConnection)
        self.guide_expanded = False
        self.autoclicker_guide_expanded = False
        self.macro_guide_expanded = False
        report_startup("Building interface", 0.58)
        self._build_ui()
        if startup_progress is not None:
            report_startup("Preparing tabs", 0.7)
            self._prebuild_tab_pages()
        self._refresh_hotkey_display()
        report_startup("Starting shortcuts", 0.82)
        self._start_hotkey_listener()
        report_startup("Finishing setup", 0.92)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._drain_events)
        self.timer.start(140)
        self._refresh_uptime_labels()
        self._uptime_timer = QTimer(self)
        self._uptime_timer.timeout.connect(self._tick_uptime)
        self._uptime_timer.start(250)

    def show_update_notice(self, update):
        if not update or update.get("error") or not update.get("archive"):
            return
        self.settings.setValue("pending_update_archive", update["archive"])
        dialog = InWindowDialog(self)
        dialog.setWindowTitle("Update downloaded")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(440)
        dialog.apply_theme_styles()
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)
        title = QLabel(f"RTA {update['version']} is ready")
        title.setObjectName("promptTitle")
        layout.addWidget(title)
        detail = QLabel("Restart RTA to install the update. Your settings will be kept.")
        detail.setObjectName("promptDetail")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        later = AnimatedButton("Later")
        install = AnimatedButton("Restart to update")
        install.setObjectName("installUpdate")
        buttons.addWidget(later)
        buttons.addWidget(install)
        layout.addSpacing(4)
        layout.addLayout(buttons)
        later.clicked.connect(dialog.reject)
        install.clicked.connect(dialog.accept)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.close()

    def _build_ui(self):
        background = StarBackdrop()
        self.background = background
        root = QWidget(objectName="deskPage")
        root.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.main_page = root
        self.pages = QStackedWidget(background)
        self.pages.setObjectName("tabPages")
        self.pages.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.page_stack = self.pages.layout()
        self.pages.addWidget(root)
        self.shell_layout = QVBoxLayout(background)
        # Inset the shared header, tabs, and page from the native window frame.
        self.shell_layout.setContentsMargins(18, 12, 18, 14)
        self.shell_layout.setSpacing(0)
        self.setCentralWidget(background)
        self.tab_pages = {"Job Assistant": root}
        self.tab_scrolls = {}
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        self.main_scroll = QScrollArea()
        self.main_scroll.setObjectName("mainScroll")
        self.main_scroll.setWidgetResizable(True)
        self.main_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.main_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Reserve scrollbar width so expanding controls cannot rewrap nearby
        # text and make the page appear to jump sideways or vertically.
        self.main_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.main_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.main_content = QWidget(objectName="mainScrollContent")
        self.main_content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.main_content.setMinimumWidth(0)
        self.main_content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        root_layout.addWidget(self.main_scroll)
        self.main_scroll.setWidget(self.main_content)
        self._watch_scroll_activity(self.main_scroll)
        layout = QVBoxLayout(self.main_content)
        layout.setContentsMargins(0, 16, 0, 4)
        layout.setSpacing(7)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        header, self.restart_button, self.status_badge, self.main_header_subtitle = self._make_header(
            "Southwest Florida task handling"
        )
        self.shell_layout.addWidget(header)
        self._add_tab_navigation(self.shell_layout, "Job Assistant")
        self.shell_layout.addWidget(self.pages, 1)

        actions = QHBoxLayout()
        self.start_button = AnimatedButton("Start task scanning", objectName="primaryButton")
        self.start_button.setFixedHeight(44)
        self.start_button.clicked.connect(self.start)
        self.stop_button = AnimatedButton("Stop task scanning", objectName="secondaryButton")
        self.stop_button.setFixedHeight(44)
        self.stop_button.clicked.connect(self.stop)
        self.stop_button.setEnabled(False)
        actions.addWidget(self.start_button)
        actions.addWidget(self.stop_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.job_card = self._card(layout)
        self.job_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.job_card.layout().setContentsMargins(16, 11, 16, 11)
        self.job_card.layout().setSpacing(6)
        job_header = QHBoxLayout()
        job_header.setSpacing(7)
        job_header.addWidget(QLabel("JOB", objectName="sectionTitle"))
        self.job_summary = QLabel("Fintech", objectName="strongText")
        job_header.addWidget(self.job_summary)
        self.job_wip_badge = QLabel("WIP", objectName="wipBadge")
        job_header.addWidget(self.job_wip_badge)
        job_header.addStretch(1)
        self.job_toggle_button = ChevronToggleButton(target_name="job selector")
        self.job_toggle_button.clicked.connect(self.toggle_job_selector)
        job_header.addWidget(self.job_toggle_button)
        self.job_card.layout().addLayout(job_header)

        self.job_body = QWidget()
        job_body_layout = QVBoxLayout(self.job_body)
        job_body_layout.setContentsMargins(0, 2, 0, 0)
        job_body_layout.setSpacing(6)
        job_row = QHBoxLayout()
        job_row.setSpacing(10)
        self.job_combo = ModernComboBox()
        self.job_combo.setObjectName("jobCombo")
        self.job_combo.setAccessibleName("Job")
        self.job_combo.setFixedHeight(36)
        self.job_combo.setMinimumWidth(220)
        self.job_combo.addItem("Fintech", "fintech")
        self.job_combo.addItem("Edy's Guns & Ammo (coming soon)", "edys-guns-ammo")
        next_job_item = self.job_combo.model().item(1)
        if next_job_item is not None:
            next_job_item.setEnabled(False)
            next_job_item.setToolTip("Edy's Guns & Ammo support is a work in progress.")
        self.job_combo.setCurrentIndex(0)
        self.job_combo.setToolTip(
            "Job switching is a work in progress. Fintech is the only supported job for now."
        )
        self.job_combo.currentIndexChanged.connect(self._job_selection_changed)
        job_row.addWidget(self.job_combo)
        job_row.addStretch(1)
        job_body_layout.addLayout(job_row)
        job_note = QLabel(
            "Job switching is coming soon. Fintech is supported now; "
            "Edy's Guns & Ammo is next.",
            objectName="mutedText",
        )
        job_note.setWordWrap(True)
        job_body_layout.addWidget(job_note)
        self.job_body.setVisible(False)
        self.job_card.layout().addWidget(self.job_body)

        self.current_card = self._card(layout, "CURRENT ACTIVITY")
        self.current_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.current_card.layout().setContentsMargins(16, 11, 16, 11)
        self.current_card.layout().setSpacing(5)
        self.current_label = FadeLabel("No task detected", objectName="currentText")
        self.current_label.setWordWrap(True)
        self.current_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.current_label.setTextFormat(Qt.TextFormat.PlainText)
        # Keep the activity panel compact while long messages remain on hover.
        self.current_label.setFixedHeight(28)
        self.current_label.setToolTip("No task detected")
        self.current_card.layout().addWidget(self.current_label)

        developer_card = self._card(layout)
        self.developer_control_cards.append(developer_card)
        developer_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        developer_row = QHBoxLayout()
        self.developer_check = PillCheckBox()
        self.developer_checks.append(self.developer_check)
        self.developer_check.setAccessibleName("Developer tools")
        self.developer_check.setChecked(self.developer_enabled)
        self.developer_check.toggled.connect(self._developer_tools_changed)
        developer_row.addWidget(self.developer_check)
        developer_text = QVBoxLayout()
        developer_text.addWidget(QLabel("Developer tools", objectName="strongText"))
        developer_summary = QLabel(
            "Show Automatic actions, Restart, and Activity Log.", objectName="mutedText"
        )
        developer_summary.setWordWrap(True)
        developer_text.addWidget(developer_summary)
        developer_row.addLayout(developer_text, 1)
        developer_card.layout().addLayout(developer_row)

        self.shortcut_container = QWidget()
        self.shortcut_row = QHBoxLayout(self.shortcut_container)
        self.shortcut_row.setContentsMargins(0, 0, 0, 0)
        self.shortcut_row.setSpacing(8)
        shortcut_text = QVBoxLayout()
        shortcut_text.addWidget(QLabel("Activation shortcut", objectName="strongText"))
        shortcut_note = QLabel("Press it to start or stop scanning.", objectName="mutedText")
        shortcut_note.setWordWrap(True)
        shortcut_text.addWidget(shortcut_note)
        self.shortcut_row.addLayout(shortcut_text, 1)
        self.shortcut_controls = QHBoxLayout()
        self.shortcut_controls.setSpacing(8)
        self.hotkey_value = QLabel("No shortcut saved", objectName="hotkeyValue")
        self.hotkey_values.append(self.hotkey_value)
        self.hotkey_value.setMinimumWidth(100)
        self.hotkey_value.setMaximumWidth(190)
        self.hotkey_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.shortcut_controls.addWidget(self.hotkey_value)
        self.record_hotkey_button = AnimatedButton("Record", objectName="secondaryButton")
        self.record_hotkey_buttons.append(self.record_hotkey_button)
        self.record_hotkey_button.setFixedWidth(100)
        self.record_hotkey_button.clicked.connect(self.begin_hotkey_recording)
        self.shortcut_controls.addWidget(self.record_hotkey_button)
        self.shortcut_row.addLayout(self.shortcut_controls)
        self.shortcut_rows.append((self.shortcut_row, self.shortcut_controls, self.developer_check.width() + 8))
        developer_card.layout().addWidget(self.shortcut_container)
        self._add_shortcut_sound_controls(developer_card.layout())

        self.afk_settings_container = QWidget()
        afk_row = QHBoxLayout(self.afk_settings_container)
        afk_row.setContentsMargins(0, 0, 0, 0)
        self.afk_check = PillCheckBox()
        self.afk_check.setAccessibleName("AFK mode")
        self.afk_check.setChecked(self.afk_mode)
        self.afk_check.toggled.connect(self._afk_mode_changed)
        afk_row.addWidget(self.afk_check)
        afk_text = QVBoxLayout()
        afk_text.addWidget(QLabel("AFK mode", objectName="strongText"))
        afk_note = QLabel(
            "Reuse cached monitor and phone prompt crops; full-scan if both miss.",
            objectName="mutedText",
        )
        afk_note.setWordWrap(True)
        afk_text.addWidget(afk_note)
        afk_row.addLayout(afk_text, 1)
        developer_card.layout().addWidget(self.afk_settings_container)

        self.automatic_container = QWidget()
        automatic_container_layout = QVBoxLayout(self.automatic_container)
        automatic_container_layout.setContentsMargins(0, 0, 0, 0)
        automatic_container_layout.setSpacing(0)
        self.automatic_clip = self._height_clip(self.automatic_container, self.developer_enabled)
        developer_card.layout().addWidget(self.automatic_clip)
        self.automatic_card = self._card(automatic_container_layout)
        self.automatic_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        automatic_card = self.automatic_card
        auto_row = QHBoxLayout()
        self.auto_check = PillCheckBox()
        self.auto_checks.append(self.auto_check)
        self.auto_check.setAccessibleName("Automatic actions")
        self.auto_check.setChecked(True)
        self.auto_check.toggled.connect(self._automatic_changed)
        auto_row.addWidget(self.auto_check)
        auto_text = QVBoxLayout()
        auto_text.addWidget(QLabel("Automatic actions", objectName="strongText"))
        auto_note = QLabel(
            "Turn off to monitor tasks without sending clicks or keys.",
            objectName="mutedText",
        )
        auto_note.setWordWrap(True)
        auto_text.addWidget(auto_note)
        auto_row.addLayout(auto_text, 1)
        automatic_card.layout().addLayout(auto_row)

        if not self._hotkeys_supported():
            self.record_hotkey_button.setEnabled(False)
            self.hotkey_value.setText("Keyboard shortcut support unavailable")
        self.automatic_container.show()

        self.guide_card = self._card(layout)
        self.guide_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        guide_header = QHBoxLayout()
        guide_header.addWidget(QLabel("HOW THE JOB ASSISTANT WORKS", objectName="sectionTitle"), 1)
        self.guide_button = ChevronToggleButton()
        self.guide_button.clicked.connect(self.toggle_guide)
        guide_header.addWidget(self.guide_button)
        self.guide_card.layout().addLayout(guide_header)

        self.guide_scroll = QScrollArea()
        self.guide_scroll.setObjectName("guideScroll")
        self.guide_scroll.setWidgetResizable(True)
        self.guide_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.guide_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.guide_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.guide_scroll.setMinimumHeight(0)
        self.guide_scroll.setMaximumHeight(0)
        self.guide_scroll.hide()
        guide_body = QWidget(objectName="guideBody")
        guide_body.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        guide_layout = QVBoxLayout(guide_body)
        guide_layout.setContentsMargins(10, 8, 10, 8)
        guide_layout.setSpacing(10)
        if sys.platform == "win32":
            quick_start = (
                "1. Open Roblox and keep it visible. "
                "2. Turn on Developer tools to show Automatic actions, shortcut controls, and the Activity Log. "
                "3. Leave Automatic actions off to monitor without input or turn it on to allow clicks and key presses. "
                "Select Start task scanning and keep Roblox in front."
            )
            screen_reading = (
                "Windows OCR reads the play area for fast full-frame scans, and re-reads the task card and reply buttons "
                "with a larger, more detailed crop whenever the fast pass misses them. Tesseract stays available as a "
                "throttled fallback. RTA finds standard Tesseract install locations automatically and can offer a winget "
                "install if it is missing. Restart RTA after installing Tesseract."
            )
        else:
            quick_start = (
                "1. Open Roblox and keep it visible. "
                "2. In System Settings > Privacy & Security, allow Screen Recording and Accessibility for RTA "
                "(or your terminal when running from source), plus Input Monitoring for the activation shortcut or Macro Recorder. "
                "Then quit and reopen it. "
                "3. Turn on Developer tools, leave Automatic actions off to monitor without input or turn it on to allow clicks and key presses, "
                "select Start task scanning, and keep Roblox in front."
            )
            screen_reading = (
                "Apple Vision reads the play area for fast full-frame scans, and re-reads the task card and reply buttons "
                "with its accurate model whenever the fast pass misses them. Tesseract stays available as a throttled "
                "fallback. RTA finds common Homebrew locations automatically and can offer an install when Tesseract is "
                "missing. Restart RTA after installing Tesseract."
            )
        guide_items = (
            ("Quick start", quick_start),
            ("What you'll see", "Current Activity shows the latest detection or wait state. Developer tools reveals Automatic actions, shortcut and sound controls, the Restart button, and the Activity Log. If nothing is detected, confirm Roblox is in front and the task card or E prompt is fully visible."),
            ("Finding tasks", "RTA checks the play area below the HUD for supported desk requests and labelled E prompts. A still screen is not read again until it changes, so scanning stays light when nothing is happening. When it finds a task, it remembers the region so later checks are faster. If a cached crop misses, it scans the full play area again."),
            ("Screen reading", screen_reading),
            ("AFK mode", "Use AFK mode when the camera stays still. It checks cached monitor and phone crops first, then falls back to a full-area scan if neither matches. A successful full scan refreshes the cached crops."),
            ("Desk requests", "PC restarts, payment and checkout checks, chargebacks, merchant onboarding reminders, and receipt resends are handled at the desk. RTA selects a clearly positive reply, makes one quick scan for the task's E prompt, then sends the expected E hold even if the changing label is unreadable. At the desk it still waits for a supported Answer Call or Answer Email prompt before opening the next request."),
            ("E prompts", "E prompts change with the task, so RTA reads the current label instead of expecting a fixed phrase. It holds E for three seconds, rechecks the prompt, and retries up to three times while it remains. E releases immediately if scanning stops, Automatic actions is turned off, or Roblox loses focus."),
            ("Walking tasks", "For printing, copies, reports, shredding, and server or UPS errands, RTA clicks only a clearly recognized dismissal or non-walking alternative. It never accepts the errand or sends E. If no safe response is readable, it leaves the task untouched."),
            ("Shortcut copy", "When the task asks how to copy highlighted text, RTA selects the Ctrl+C reply and stops. It does not press E for this task."),
            ("Faster task loop", "Prefer desk tasks. After a task completes and its green confirmation clears, sit at a different second-floor desk to receive a new task immediately instead of waiting at the same one."),
            ("Unclear tasks", "If the task or reply cannot be read clearly, RTA waits and leaves it untouched rather than guessing. The Activity Log records what was detected and what it is waiting for."),
            ("Automatic actions and safety", "Automatic actions controls whether RTA sends clicks and key presses; turn it off to monitor only. Roblox must stay in the foreground before RTA acts, and it waits when another app is in front. The activation shortcut starts or stops scanning, briefly draws attention to RTA, and can play your chosen sound. On Windows, RTA warns before acting if Roblox is elevated and Windows would block input."),
        )
        for heading, detail in guide_items:
            item = QWidget(objectName="guideItem")
            item.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            item_layout = QVBoxLayout(item)
            item_layout.setContentsMargins(0, 0, 0, 0)
            item_layout.setSpacing(2)
            item_layout.addWidget(QLabel(heading, objectName="guideHeading"))
            description = QLabel(detail, objectName="guideDetail")
            description.setWordWrap(True)
            item_layout.addWidget(description)
            guide_layout.addWidget(item)
        guide_layout.addStretch(1)
        self.guide_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.guide_scroll.setWidget(guide_body)
        self._watch_scroll_activity(self.guide_scroll)
        self.guide_card.layout().addWidget(self.guide_scroll)
        self.guide_animation = QParallelAnimationGroup(self)
        self.guide_min_animation = QPropertyAnimation(self.guide_scroll, b"minimumHeight")
        self.guide_max_animation = QPropertyAnimation(self.guide_scroll, b"maximumHeight")
        for animation in (self.guide_min_animation, self.guide_max_animation):
            animation.setDuration(270)
            animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
            self.guide_animation.addAnimation(animation)
        self.guide_animation.finished.connect(self._guide_animation_finished)

        self.log_card = self._card(layout)
        log_heading = QHBoxLayout()
        log_heading.addWidget(QLabel("ACTIVITY LOG", objectName="sectionTitle"), 1)
        self.log_history = LogBuffer()
        self.log_more_button = AnimatedButton("Load earlier  ⌃", objectName="textButton")
        self.log_more_button.setAccessibleName("Load earlier activity log messages")
        self.log_more_button.setToolTip(
            "Show older messages from this session; the log keeps the whole session in memory"
        )
        self.log_more_button.clicked.connect(self.load_earlier_log)
        self.log_more_button.setEnabled(False)
        log_heading.addWidget(
            self.log_more_button, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        foreground_note = QLabel("Keep Roblox in front for actions", objectName="mutedText")
        foreground_note.setWordWrap(True)
        foreground_note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        foreground_note.setToolTip("Roblox must be the foreground app for actions")
        log_heading.addWidget(foreground_note, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.log_card.layout().addLayout(log_heading)
        self.log_box = QTextEdit()
        self.log_box.setObjectName("activityLog")
        # The widget shows only the newest entries so it stays fast, but every
        # message is kept in log_history, so Load earlier can bring back
        # anything that scrolled out instead of losing it.
        self.log_box.document().setMaximumBlockCount(self.log_history.limit)
        self.log_box.setReadOnly(True)
        self.log_box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.log_box.setMinimumHeight(72)
        self.log_card.layout().addWidget(self.log_box, 1)
        layout.removeWidget(self.log_card)
        self.log_container = QWidget()
        log_container_layout = QVBoxLayout(self.log_container)
        log_container_layout.setContentsMargins(0, 0, 0, 0)
        log_container_layout.setSpacing(0)
        log_container_layout.addWidget(self.log_card, 1)
        self.log_clip = self._height_clip(self.log_container, self.developer_enabled)
        layout.addWidget(self.log_clip, 1)
        layout.setStretchFactor(self.log_clip, 1)

        self._add_footer(layout)
        self._apply_styles()
        self._stabilize_header_clocks()

        self._refresh_repeat_option_widths()

    def _add_footer(self, layout):
        """Add the shared footer with Changelog, Updates and Releases."""
        footer_row = QHBoxLayout()
        footer = QLabel("© 2026 Radiant Task Assistant", objectName="footer")
        footer.setWordWrap(True)
        footer_row.addWidget(footer, 1)
        changelog_button = AnimatedButton("Changelog", objectName="textButton")
        changelog_button.setAccessibleName("View changelog")
        changelog_button.clicked.connect(self.open_changelog)
        footer_row.addWidget(changelog_button)
        updates_button = AnimatedButton("Updates", objectName="textButton")
        updates_button.clicked.connect(self.show_update_settings)
        footer_row.addWidget(updates_button)
        releases_button = AnimatedButton("Releases  ↗", objectName="textButton")
        releases_button.clicked.connect(self.open_releases)
        footer_row.addWidget(releases_button)
        self.footer_rows.append(footer_row)
        if self.changelog_button is None:
            self.changelog_button = changelog_button
        layout.addLayout(footer_row)
        return footer_row

    def _make_header(self, subtitle, back_button=None):
        header = QFrame(objectName="header")
        header.setFixedHeight(86)
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(20, 10, 18, 10)
        header_logo = GlowLogo()
        self.header_logos.append(header_logo)
        header_row.addWidget(header_logo, 0, Qt.AlignmentFlag.AlignVCenter)
        if back_button is not None:
            header_row.addWidget(back_button)
        title_col = QVBoxLayout()
        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        name_row.addWidget(QLabel(APP_NAME, objectName="appTitle"))
        version = QLabel(f"v{APP_VERSION}", objectName="version")
        version.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        name_row.addWidget(version)
        name_row.addStretch(1)
        title_col.addLayout(name_row)
        subtitle_label = FadeLabel(subtitle, objectName="subtitle")
        title_col.addWidget(subtitle_label)
        header_row.addLayout(title_col, 1)
        restart = HoverRestartButton()
        restart.clicked.connect(self.restart)
        restart.setVisible(self.developer_enabled)
        self.restart_buttons.append(restart)
        # Reserve a permanent slot for Restart. Its hover width animation and
        # Developer tools visibility must not resize the header or move Status.
        restart_slot = QWidget()
        restart_slot.setFixedSize(98, 40)
        self.restart_slots.append(restart_slot)
        restart_slot_layout = QHBoxLayout(restart_slot)
        restart_slot_layout.setContentsMargins(0, 0, 0, 0)
        restart_slot_layout.setSpacing(0)
        restart_slot_layout.addWidget(
            restart, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        status = StatusBadge(f"●  {self._scanner_status}")
        status.setFixedSize(118, 40)
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        controls = QWidget(header)
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(3)
        controls_row = QHBoxLayout()
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(8)
        controls_row.addStretch(1)
        controls_row.addWidget(restart_slot)
        controls_row.addWidget(status)
        controls_layout.addLayout(controls_row)
        uptime = UptimeBadge()
        uptime.setAccessibleName("Program uptime; activate to reset")
        uptime.setToolTip("Total active time for this tab. Click to reset.")
        uptime.reset_requested.connect(self.reset_uptime)
        session_uptime = QLabel("", objectName="sessionUptime")
        session_uptime.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        session_uptime.setAccessibleName("Session uptime")
        session_uptime.setToolTip("Time since Radiant Task Assistant launched")
        clock_row = QHBoxLayout()
        clock_row.setContentsMargins(0, 0, 0, 0)
        clock_row.setSpacing(8)
        clock_row.addStretch(1)
        clock_row.addWidget(uptime, 0, Qt.AlignmentFlag.AlignVCenter)
        clock_row.addWidget(session_uptime, 0, Qt.AlignmentFlag.AlignVCenter)
        controls_layout.addLayout(clock_row)
        self.uptime_labels.append(uptime)
        self.session_uptime_labels.append(session_uptime)
        header_row.addWidget(controls, 0, Qt.AlignmentFlag.AlignVCenter)
        self.header_layouts.append((header_row, controls, header, status))
        self.status_badges.append(status)
        return header, restart, status, subtitle_label

    def _create_release_notes_page(
        self,
        page_name,
        viewer_name,
        filename,
        fallback,
        back_accessible_name,
        back_handler,
    ):
        """Build a Back-button page that renders a Markdown notes file."""
        page = QWidget(objectName=page_name)
        page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        back = AnimatedButton("←  Back", objectName="secondaryButton")
        back.setAccessibleName(back_accessible_name)
        back.clicked.connect(back_handler)
        back_row = QHBoxLayout()
        back_row.setContentsMargins(0, 0, 0, 0)
        back_row.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        back_row.addStretch(1)
        layout.addLayout(back_row)

        viewer = QTextBrowser()
        viewer.setObjectName(viewer_name)
        viewer.setOpenExternalLinks(False)
        viewer.setOpenLinks(False)
        try:
            markdown = Path(__file__).with_name(filename).read_text(encoding="utf-8")
        except OSError:
            markdown = fallback
        viewer.setMarkdown(markdown)
        viewer.anchorClicked.connect(
            lambda url, source=viewer: self._handle_changelog_link(source, url)
        )
        self._watch_scroll_activity(viewer)
        layout.addWidget(viewer, 1)
        return page, viewer

    def open_releases(self):
        """Confirm the external redirect before opening GitHub Releases."""
        return open_releases_with_warning(self)

    def open_changelog(self):
        """Switch the main window to its in-window release notes page."""
        if self.active_tab_name != "Changelog":
            self._tab_before_changelog = self.active_tab_name
        self.active_tab_name = "Changelog"
        if getattr(self, "changelog_page", None) is None:
            self.changelog_page, self.changelog_viewer = self._create_release_notes_page(
                "changelogPage",
                "changelogViewer",
                "CHANGELOG.md",
                fallback=(
                    f"# Radiant Task Assistant v{APP_VERSION}\n\n"
                    "Release notes are included in CHANGELOG.md alongside the app files."
                ),
                back_accessible_name="Back to main window",
                back_handler=self.close_changelog,
            )
            self.pages.addWidget(self.changelog_page)
        self._update_status_badge()
        self._refresh_uptime_labels()
        # The release-notes page is not a tab, so clear the tab highlight and
        # say what page this is instead of leaving the previous tab's subtitle.
        self._set_active_tab(None)
        self._fade_header_subtitle("Release notes and version history")
        self._switch_page(self.changelog_page)

    def open_pre_release_history(self):
        """Show the detailed pre-1.0 history on its own page."""
        if self.active_tab_name != "Changelog":
            self._tab_before_changelog = self.active_tab_name
        self.active_tab_name = "Changelog"
        if getattr(self, "pre_release_history_page", None) is None:
            (
                self.pre_release_history_page,
                self.pre_release_history_viewer,
            ) = self._create_release_notes_page(
                "preReleaseHistoryPage",
                "preReleaseHistoryViewer",
                "CHANGELOG-PRE-RELEASE.md",
                fallback=(
                    "# Pre-release history\n\n"
                    "Detailed pre-1.0 notes are included in CHANGELOG-PRE-RELEASE.md "
                    "alongside the app files."
                ),
                back_accessible_name="Back to release notes",
                back_handler=self.close_pre_release_history,
            )
            self.pages.addWidget(self.pre_release_history_page)
        self._update_status_badge()
        self._refresh_uptime_labels()
        self._set_active_tab(None)
        self._fade_header_subtitle("Detailed pre-1.0 release history")
        self._switch_page(self.pre_release_history_page)

    def show_update_settings(self):
        dialog = InWindowDialog(self)
        dialog.setWindowTitle("Update settings")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(480)
        dialog.apply_theme_styles()
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)
        enabled = self.settings.value("automatic_updates_enabled", True)
        if isinstance(enabled, str):
            enabled = enabled.strip().lower() in {"1", "true", "yes", "on"}
        title = QLabel("Automatic updates")
        title.setObjectName("promptTitle")
        layout.addWidget(title)
        detail = QLabel(f"Updates are <b>{'on' if enabled else 'off'}</b>. RTA can check for new versions whenever it starts.")
        detail.setObjectName("promptDetail")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)
        releases_button = AnimatedButton("Releases ↗")
        releases_button.setObjectName("textAction")
        releases_button.clicked.connect(self.open_releases)
        permissions_button = None
        if sys.platform == "darwin":
            permissions_button = AnimatedButton("Permissions")
            permissions_button.setObjectName("textAction")
            permissions_button.setToolTip(
                "Check macOS Screen Recording and Accessibility access"
                + (" or repair a stale record" if getattr(sys, "frozen", False) else "")
            )
        close_button = AnimatedButton("Close")
        manual_button = AnimatedButton("Turn off")
        enable_button = AnimatedButton("Turn on")
        # Highlight the action that would change the current setting; mute and
        # disable the button that already matches it.
        manual_button.setObjectName("enableUpdates" if enabled else "secondaryButton")
        manual_button.setEnabled(bool(enabled))
        enable_button.setObjectName("secondaryButton" if enabled else "enableUpdates")
        enable_button.setEnabled(not bool(enabled))
        actions.addWidget(releases_button)
        if permissions_button is not None:
            actions.addWidget(permissions_button)
        actions.addWidget(close_button)
        actions.addWidget(manual_button)
        actions.addWidget(enable_button)
        layout.addSpacing(4)
        layout.addLayout(actions)
        close_button.clicked.connect(dialog.reject)
        if permissions_button is not None:
            permissions_button.clicked.connect(lambda: dialog.done(2))
        enable_button.clicked.connect(dialog.accept)
        def disable_updates():
            self.settings.setValue("automatic_updates_enabled", False)
            self.events.put("Automatic updates are off. Use Releases at the bottom to update manually.")
            dialog.reject()

        manual_button.clicked.connect(disable_updates)
        dialog.exec()
        clicked = dialog.result()
        if clicked == QDialog.DialogCode.Accepted:
            self.settings.setValue("automatic_updates_enabled", True)
            self.events.put("Automatic updates enabled; RTA will check on its next launch.")
        elif clicked == 2:
            self.show_macos_permission_dialog()

    def _prepare_for_relaunch(self):
        """Stop background work before a fresh process takes over."""
        self._stop_sound_playback()
        self.stop_macro_recording()
        self.stop_macro_playback()
        self.stop_autoclicker()
        self.assistant.stop()
        self._remove_hotkey_monitors()
        thread = self.assistant.thread
        if thread and thread.is_alive():
            thread.join(timeout=0.8)

    def show_macos_permission_dialog(self, stale=False, after_repair=False):
        """Show the current permission state with a one-click stale-grant repair."""
        if sys.platform != "darwin":
            return
        packaged = bool(getattr(sys, "frozen", False))
        status = macos_permission_snapshot()
        missing = []
        if status.get("screen") is False:
            missing.append(("screen", "Screen Recording"))
        if status.get("accessibility") is False:
            missing.append(("accessibility", "Accessibility"))
        if status.get("input") in ("denied", "unknown"):
            missing.append(("input", "Input Monitoring"))

        dialog = InWindowDialog(self)
        dialog.setWindowTitle("macOS permissions")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(470)
        dialog.apply_theme_styles(
            f"QLabel#permissionStatus {{ color: {rta_theme.current_theme().log_text}; font-size: 12px; }}"
        )
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)

        if stale:
            title_text = "Repair macOS permissions"
            lead = (
                "macOS still has a permission record from an older RTA build. That is why a toggle "
                "can look enabled while RTA is still denied."
            )
        elif after_repair:
            title_text = "Enable macOS permissions"
            lead = (
                "RTA's old permission records were cleared. Open Settings, enable RTA, then quit and "
                "reopen RTA. Future updates keep these permissions."
            )
        elif packaged:
            title_text = "Set up macOS permissions"
            lead = (
                "RTA needs Screen Recording to read the screen and Accessibility to send clicks and "
                "keys. Input Monitoring is needed for the global shortcut and Macro Recorder keyboard "
                "capture. If a toggle is already on but RTA is still denied, choose Repair to clear a "
                "stale record from an older build."
            )
        else:
            title_text = "macOS permissions"
            lead = (
                "You are running RTA from source. macOS grants Screen Recording and Accessibility to "
                "the terminal app that launched RTA (Terminal, iTerm, or your IDE), not to RTA itself. "
                "Grant them to that app, then quit and reopen both the terminal and RTA. The packaged "
                "app has its own permission entry and repair flow."
            )

        title = QLabel(title_text)
        title.setObjectName("promptTitle")
        layout.addWidget(title)
        detail = QLabel(lead)
        detail.setObjectName("promptDetail")
        detail.setWordWrap(True)
        detail.ensurePolished()
        detail.setMinimumHeight(detail.heightForWidth(max(1, dialog.width() - 44)))
        layout.addWidget(detail)

        status_label = QLabel(
            f"Screen Recording: <b>{macos_permission_status_text(status, 'screen')}</b><br>"
            f"Accessibility: <b>{macos_permission_status_text(status, 'accessibility')}</b><br>"
            f"Input Monitoring: <b>{macos_permission_status_text(status, 'input')}</b>"
        )
        status_label.setObjectName("permissionStatus")
        status_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(status_label)

        if missing:
            if packaged:
                tip_text = (
                    "In System Settings, turn RTA on. If it is not listed, click + and choose "
                    "Radiant Task Assistant from Applications. Then choose Restart RTA (or quit and "
                    "reopen RTA) after changing access."
                )
            else:
                tip_text = (
                    "In System Settings, enable the terminal app that launched RTA (Terminal, iTerm, "
                    "or your IDE). If it is not listed, click + and choose it. Quit and reopen both "
                    "the terminal and RTA after changing access."
                )
            tip = QLabel(tip_text)
            tip.setObjectName("promptDetail")
            tip.setWordWrap(True)
            tip.ensurePolished()
            tip.setMinimumHeight(tip.heightForWidth(max(1, dialog.width() - 44)))
            layout.addWidget(tip)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)
        close_button = AnimatedButton("Close")
        open_button = AnimatedButton("Open Settings")
        repair_button = None
        restart_button = None
        if packaged:
            repair_button = AnimatedButton("Repair and Relaunch" if stale else "Repair")
            if stale:
                open_button.setObjectName("textAction")
                repair_button.setObjectName("enableUpdates")
            else:
                open_button.setObjectName("enableUpdates")
                repair_button.setObjectName("textAction")
                restart_button = AnimatedButton("Restart RTA")
                restart_button.setObjectName("textAction")
                restart_button.setToolTip(
                    "Quit and reopen RTA so macOS applies the permission changes"
                )
            repair_button.setToolTip(
                "Clear RTA's stale macOS permission record and reopen RTA"
                if stale else
                "Only use this if a permission toggle already looks enabled but RTA still reports it as missing"
            )
        else:
            open_button.setObjectName("enableUpdates")
        actions.addWidget(close_button)
        if stale:
            actions.addWidget(open_button)
            if missing and repair_button is not None:
                actions.addWidget(repair_button)
        else:
            if restart_button is not None:
                actions.addWidget(restart_button)
            if missing and repair_button is not None:
                actions.addWidget(repair_button)
            actions.addWidget(open_button)
        layout.addSpacing(4)
        layout.addLayout(actions)

        def open_settings():
            service = missing[0][0] if missing else "accessibility"
            if not open_macos_privacy_settings(service, register_accessibility=packaged):
                show_app_alert(
                    dialog, "Open System Settings",
                    "Open System Settings > Privacy & Security and select the permission pane manually.",
                )

        def repair():
            if not stale:
                confirmed = ask_app_confirmation(
                    dialog,
                    "Reset RTA's permissions?",
                    "Repair removes RTA's macOS permission records. Screen Recording, Accessibility, "
                    "and Input Monitoring will need to be enabled again.\n\nOnly continue if a "
                    "permission toggle already looks enabled but RTA still reports it as missing. "
                    "If you just enabled one, choose Restart RTA instead.",
                    "Repair",
                )
                if not confirmed:
                    return
            services = [MACOS_TCC_BY_PERMISSION[service] for service, _name in missing]
            if status.get("input") != "granted" and "ListenEvent" not in services:
                # Input Monitoring often reports "unknown" for a stale old-app
                # record, so clear it whenever it is not currently granted.
                services.append("ListenEvent")
            errors = reset_macos_permissions(services)
            if errors:
                commands = "\n".join(
                    f"tccutil reset {service} {MACOS_BUNDLE_ID}" for service in services
                )
                show_app_alert(
                    dialog, "Permission repair failed",
                    "RTA could not clear its old permission records:\n\n" + "\n".join(errors)
                    + "\n\nYou can run these in Terminal instead:\n" + commands,
                )
                return
            self.settings.setValue("macos_permissions_working", False)
            self.settings.setValue("macos_permission_setup_shown", False)
            self.settings.setValue("macos_permission_repair_pending", True)
            self.settings.sync()
            self._prepare_for_relaunch()
            if relaunch_app():
                self._relaunching_for_permission_repair = True
                dialog.accept()
                QApplication.quit()
                return
            show_app_alert(
                dialog, "Permissions reset",
                "RTA's old permission records were cleared. Quit RTA, reopen it, and enable "
                "the permissions in System Settings.",
            )
            dialog.reject()

        def restart():
            self._prepare_for_relaunch()
            if relaunch_app():
                dialog.accept()
                QApplication.quit()
                return
            show_app_alert(
                dialog, "Restart RTA",
                "Quit RTA and reopen it from Applications so macOS applies the permission change.",
            )

        close_button.clicked.connect(dialog.reject)
        open_button.clicked.connect(open_settings)
        if restart_button is not None:
            restart_button.clicked.connect(restart)
        if repair_button is not None:
            repair_button.clicked.connect(repair)
        dialog.exec()

    def maybe_prompt_macos_permissions(self):
        """Prompt once for setup, or once per version when a working grant is lost."""
        if sys.platform != "darwin" or not getattr(sys, "frozen", False):
            return
        status = macos_permission_snapshot()
        working = bool(status["screen"]) and bool(status["accessibility"])
        if working:
            self.settings.setValue("macos_permissions_working", True)
            self.settings.remove("macos_permission_repair_pending")
            return
        if self.settings.value("macos_permission_repair_pending", False, type=bool):
            self.settings.remove("macos_permission_repair_pending")
            self.settings.setValue("macos_permission_setup_shown", True)
            self.show_macos_permission_dialog(after_repair=True)
            return
        was_working = self.settings.value("macos_permissions_working", False, type=bool)
        if was_working:
            prompt_key = f"macos_permission_repair_prompted_{APP_VERSION}"
            if not self.settings.value(prompt_key, False, type=bool):
                self.settings.setValue(prompt_key, True)
                self.show_macos_permission_dialog(stale=True)
            return
        if not self.settings.value("macos_permission_setup_shown", False, type=bool):
            self.settings.setValue("macos_permission_setup_shown", True)
            self.show_macos_permission_dialog()

    def close_changelog(self):
        """Return to the tab that opened the release notes page."""
        tab_name = getattr(self, "_tab_before_changelog", "Job Assistant")
        if tab_name not in self.tab_pages:
            tab_name = "Job Assistant"
        self.open_tab(tab_name)

    def close_pre_release_history(self):
        """Return from the detailed history page to the main changelog."""
        self.open_changelog()

    def _handle_changelog_link(self, viewer, url):
        """Route links in the rendered release notes.

        The Pre-release history link opens its own detailed notes page. Other
        fragment links scroll within the current viewer.
        """
        filename = Path(url.path()).name.lower() if url.path() else ""
        anchor = url.fragment().strip().lower()
        if filename == "changelog-pre-release.md" or (
            not url.scheme() and not filename and anchor == "pre-release-history"
        ):
            self.open_pre_release_history()
            return
        if not url.scheme() or url.scheme() == "file":
            self._scroll_changelog_to_anchor(viewer, url)

    def _scroll_changelog_to_anchor(self, viewer, url):
        """Scroll the rendered Markdown changelog to an internal heading link.

        Qt's Markdown importer does not create named anchors for headings, so
        links such as [Pre-release history](#pre-release-history) do nothing
        unless we resolve the heading ourselves.
        """
        anchor = (url.fragment() or url.toString().lstrip("#")).strip().lower()
        if not anchor:
            return
        document = viewer.document()
        block = document.begin()
        while block.isValid():
            if block.blockFormat().headingLevel() > 0:
                slug = re.sub(r"[^a-z0-9]+", "-", block.text().strip().lower()).strip("-")
                if slug == anchor:
                    cursor = QTextCursor(block)
                    viewer.setTextCursor(cursor)
                    viewer.ensureCursorVisible()
                    bar = viewer.verticalScrollBar()
                    offset = viewer.cursorRect(cursor).top()
                    bar.setValue(
                        max(bar.minimum(), min(bar.maximum(), bar.value() + offset - 12))
                    )
                    return
            block = block.next()

    def _add_tab_navigation(self, layout, active_tab):
        row = QHBoxLayout()
        row.setContentsMargins(0, 7, 0, 8)
        row.setSpacing(7)
        self.tab_buttons = {}
        for tab_name in ("Job Assistant", "Autoclicker", "Macro Recorder"):
            object_name = "activeTab" if tab_name == active_tab else "tabButton"
            button = AnimatedButton(tab_name, objectName=object_name)
            button.setAccessibleName(f"Open {tab_name} tab")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, name=tab_name: self.open_tab(name))
            row.addWidget(button)
            self.tab_buttons[tab_name] = button
        row.addStretch(1)
        theme_button = AnimatedButton("Theme", objectName="navThemeButton")
        theme_button.setAccessibleName("Choose app theme")
        theme_button.setToolTip("Choose how RTA looks")
        theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        theme_button.setFixedHeight(28)
        theme_button.clicked.connect(self.show_theme_picker)
        row.addWidget(theme_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.theme_button = theme_button
        layout.addLayout(row)

    def _ensure_tab_page(self, tab_name):
        page = self.tab_pages.get(tab_name)
        if page is not None:
            return page
        previous_name = self.active_tab_name
        self.active_tab_name = tab_name
        try:
            page = QWidget(objectName="tabPage")
            page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            tab_scroll = QScrollArea()
            tab_scroll.setObjectName("tabScroll")
            tab_scroll.setWidgetResizable(True)
            tab_scroll.setFrameShape(QFrame.Shape.NoFrame)
            tab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            tab_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            page_layout.addWidget(tab_scroll)
            self.tab_scrolls[tab_name] = tab_scroll
            self._watch_scroll_activity(tab_scroll)
            content = QWidget(objectName="mainScrollContent")
            content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            content.setMinimumWidth(0)
            content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            tab_scroll.setWidget(content)
            layout = QVBoxLayout(content)
            layout.setContentsMargins(0, 16, 0, 4)
            layout.setSpacing(7)
            layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            if tab_name == "Autoclicker":
                self._build_autoclicker_page(layout)
            elif tab_name == "Macro Recorder":
                self._build_macro_recorder_page(layout)
            self._add_tab_developer_controls(layout, include_monitor_options=True)
            if tab_name == "Autoclicker":
                self._reorder_autoclicker_sections(layout)
            elif tab_name == "Macro Recorder":
                self._reorder_macro_recorder_sections(layout)
            layout.addStretch(1)
            self._add_footer(layout)
            self.tab_pages[tab_name] = page
            self.pages.addWidget(page)
        finally:
            self.active_tab_name = previous_name
        self._apply_responsive_layout()
        return page

    def _prebuild_tab_pages(self):
        """Build the secondary tabs during the splash so first switches do not lag."""
        for tab_name in ("Autoclicker", "Macro Recorder"):
            if tab_name not in self.tab_pages:
                self._ensure_tab_page(tab_name)

    def open_tab(self, tab_name):
        previous_tab = getattr(self, "active_tab_name", "")
        self.active_tab_name = tab_name
        if previous_tab and previous_tab != tab_name:
            # Drop cached OCR crops, retry counters, and stall state so the
            # scanner rescans fresh after a tab switch instead of reusing
            # stale regions from before.
            assistant = getattr(self, "assistant", None)
            if assistant is not None:
                assistant.request_scan_refresh(
                    f"Switched to {tab_name}; refreshing scan cache"
                )
        self._refresh_uptime_labels()
        self._set_active_tab(tab_name)
        page = self._ensure_tab_page(tab_name)
        if tab_name == "Autoclicker":
            self._refresh_repeat_option_widths()
        scroll = self.main_scroll if tab_name == "Job Assistant" else self.tab_scrolls.get(tab_name)
        if scroll is not None:
            scroll.verticalScrollBar().setValue(0)
        self._switch_page(page)
        subtitle = {
            "Job Assistant": "Southwest Florida task handling",
            "Autoclicker": "Configurable mouse clicking",
            "Macro Recorder": "Record and replay keyboard and mouse input",
        }.get(tab_name, tab_name)
        self._fade_header_subtitle(subtitle)

    def _job_selection_changed(self, index):
        if index >= 0:
            self.job_summary.setText(self.job_combo.itemText(index))

    def toggle_job_selector(self):
        self.job_expanded = not self.job_expanded
        self.job_toggle_button.set_expanded(self.job_expanded)
        self._animate_card_content_visibility(
            self.job_card,
            self.job_body,
            self.job_expanded,
            self._job_animations,
            lambda: self.job_expanded,
        )

    def _reorder_autoclicker_sections(self, layout):
        """Keep developer controls below the run buttons and the log at the bottom."""
        developer_card = self.secondary_developer_cards.get("Autoclicker")
        sections = (developer_card, self.autoclicker_guide_card, self.autoclick_log_clip)
        for section in sections:
            if section is not None:
                layout.removeWidget(section)
        insert_at = layout.indexOf(self.autoclicker_options_row) + 1
        if developer_card is not None:
            layout.insertWidget(insert_at, developer_card)
            insert_at += 1
        layout.insertWidget(insert_at, self.autoclicker_guide_card)
        insert_at += 1
        layout.insertWidget(insert_at, self.autoclick_log_clip)

    def _build_autoclicker_page(self, layout):
        self.autoclicker_running = False
        self.autoclicker_focus_paused = False
        self.autoclick_count = 0
        self.autoclick_timer = QTimer(self)
        self.autoclick_timer.setSingleShot(True)
        self.autoclick_timer.timeout.connect(self._autoclick_tick)

        interval_card = self._card(layout, "CLICK INTERVAL")
        interval_note = QLabel("Choose the delay between mouse clicks.", objectName="mutedText")
        interval_note.setWordWrap(True)
        interval_card.layout().addWidget(interval_note)
        interval_row = QHBoxLayout()
        self.autoclick_interval_row = interval_row
        self.interval_fields = []
        for title, maximum, initial in (("Hours", 999999, 0), ("Minutes", 59, 1), ("Seconds", 59, 0), ("Milliseconds", 999, 0)):
            column = QVBoxLayout()
            column.addWidget(QLabel(title, objectName="mutedText"))
            field = ModernSpinBox(objectName="numberField")
            field.setRange(0, maximum)
            field.setValue(initial)
            field.setFixedHeight(36)
            field.setKeyboardTracking(False)
            column.addWidget(field)
            interval_row.addLayout(column, 1)
            self.interval_fields.append(field)
        interval_card.layout().addLayout(interval_row)

        options_row = QWidget()
        options_row.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        options_row_layout = QHBoxLayout(options_row)
        options_row_layout.setContentsMargins(0, 0, 0, 0)
        options_row_layout.setSpacing(7)
        self.autoclicker_options_row = options_row
        self.autoclicker_options_layout = options_row_layout
        options_card = self._card(options_row_layout, "CLICK OPTIONS")
        options_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        random_toggle = QFrame(objectName="randomIntervalToggle")
        random_toggle.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        random_toggle.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        random_toggle.setFixedHeight(38)
        random_toggle_layout = QHBoxLayout(random_toggle)
        random_toggle_layout.setContentsMargins(9, 4, 12, 4)
        random_toggle_layout.setSpacing(9)
        self.random_interval_check = PillCheckBox()
        self.random_interval_check.setAccessibleName("Use random click interval range")
        random_toggle_layout.addWidget(self.random_interval_check)
        random_toggle_label = QLabel("Use a random interval range", objectName="randomIntervalLabel")
        random_toggle_layout.addWidget(random_toggle_label)
        self.random_interval_toggle = random_toggle
        options_card.layout().addWidget(random_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        range_row = QHBoxLayout()
        self.autoclick_range_row = range_row
        range_row.setContentsMargins(0, 0, 0, 0)
        range_row.setSpacing(14)
        minimum_column = QVBoxLayout()
        minimum_column.setContentsMargins(0, 0, 0, 0)
        minimum_column.setSpacing(4)
        minimum_column.addWidget(QLabel("Minimum interval (ms)", objectName="mutedText"))
        self.random_min_field = ModernSpinBox(objectName="numberField")
        self.random_min_field.setRange(1, 10000000)
        self.random_min_field.setValue(5)
        self.random_min_field.setFixedHeight(36)
        minimum_column.addWidget(self.random_min_field)
        range_row.addLayout(minimum_column, 1)
        maximum_column = QVBoxLayout()
        maximum_column.setContentsMargins(0, 0, 0, 0)
        maximum_column.setSpacing(4)
        maximum_column.addWidget(QLabel("Maximum interval (ms)", objectName="mutedText"))
        self.random_max_field = ModernSpinBox(objectName="numberField")
        self.random_max_field.setRange(1, 10000000)
        self.random_max_field.setValue(100)
        self.random_max_field.setFixedHeight(36)
        maximum_column.addWidget(self.random_max_field)
        range_row.addLayout(maximum_column, 1)
        range_content = QWidget()
        range_content.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        range_content.setLayout(range_row)
        self.random_range_container = QWidget()
        self.random_range_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        range_clip_layout = QVBoxLayout(self.random_range_container)
        range_clip_layout.setContentsMargins(0, 0, 0, 0)
        range_clip_layout.setSpacing(0)
        range_clip_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        range_clip_layout.addWidget(range_content, 0, Qt.AlignmentFlag.AlignTop)
        self.random_range_content = range_content
        self.random_range_container.hide()
        options_card.layout().addWidget(self.random_range_container)
        self._random_range_animation_map = {}
        self.random_interval_check.toggled.connect(self._set_random_interval_visibility)
        self.random_interval_check.toggled.connect(self._update_random_interval_toggle_style)
        mouse_row = QHBoxLayout()
        self.autoclick_mouse_row = mouse_row
        mouse_row.setContentsMargins(0, 0, 0, 0)
        mouse_row.setSpacing(10)
        mouse_row.addWidget(QLabel("Mouse button", objectName="mutedText"))
        self.mouse_button_combo = ModernComboBox()
        self.mouse_button_combo.setObjectName("mouseButtonCombo")
        self.mouse_button_combo.addItems(["Left", "Right", "Middle"])
        self.mouse_button_combo.setMinimumWidth(140)
        self.mouse_button_combo.setFixedHeight(36)
        mouse_row.addWidget(self.mouse_button_combo)
        mouse_row.addStretch(1)
        options_card.layout().addLayout(mouse_row)
        options_card.layout().addStretch(1)

        repeat_card = self._card(options_row_layout, "REPEAT")
        repeat_card.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        repeat_card.layout().setContentsMargins(16, 13, 16, 13)
        self.repeat_mode_group = QButtonGroup(self)
        self.repeat_mode_group.setExclusive(True)
        repeat_pill = QFrame(objectName="repeatModePill")
        repeat_pill.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        repeat_pill_layout = QHBoxLayout(repeat_pill)
        repeat_pill_layout.setContentsMargins(8, 5, 8, 5)
        repeat_pill_layout.setSpacing(10)
        self.repeat_mode_switch = VerticalRepeatSwitch()
        repeat_pill_layout.addWidget(self.repeat_mode_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        repeat_options = QVBoxLayout()
        repeat_options.setContentsMargins(0, 0, 0, 0)
        repeat_options.setSpacing(5)
        repeat_options.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.repeat_count_option_card = QFrame(objectName="repeatOptionCard")
        # Keep the outline close to the reference: it ends shortly after
        # the count field and its trailing "clicks" label.
        self.repeat_count_option_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        count_row = QGridLayout(self.repeat_count_option_card)
        self.repeat_count_row = count_row
        count_row.setContentsMargins(5, 0, 0, 0)
        count_row.setHorizontalSpacing(6)
        count_row.setVerticalSpacing(0)
        self.repeat_count_mode = QRadioButton(self.REPEAT_COUNT_TEXT, objectName="repeatModeOption")
        self.repeat_count_mode.setAccessibleName(self.REPEAT_COUNT_TEXT)
        self.repeat_mode_group.addButton(self.repeat_count_mode, 1)
        self.repeat_count_field = ModernSpinBox(objectName="repeatCountField")
        self.repeat_count_field.setRange(1, 10000000)
        self.repeat_count_field.setValue(100)
        self.repeat_count_field.setFixedHeight(42)
        self.repeat_count_field.setEnabled(True)
        # Match the reference proportions and leave enough room for the option
        # label; the arrows are part of this 150 px field, not a second box.
        self.repeat_count_field.setFixedWidth(150)
        count_with_unit = QWidget()
        count_with_unit_row = QHBoxLayout(count_with_unit)
        self.repeat_count_with_unit_row = count_with_unit_row
        count_with_unit_row.setContentsMargins(0, 0, 0, 0)
        count_with_unit_row.setSpacing(8)
        count_with_unit_row.addStretch(1)
        self.repeat_count_clicks_label = QLabel("clicks", objectName="mutedText")
        repeat_options.addWidget(count_with_unit)
        self.repeat_until_option_card = QFrame(objectName="repeatOptionCard")
        self.repeat_until_option_card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.repeat_until_option_card.setMinimumHeight(44)
        until_row = QHBoxLayout(self.repeat_until_option_card)
        until_row.setContentsMargins(5, 2, 5, 2)
        until_row.setSpacing(6)
        self.repeat_until_mode = QRadioButton("Repeat until stopped", objectName="repeatModeOption")
        self.repeat_until_mode.setAccessibleName("Repeat until stopped")
        self.repeat_mode_group.addButton(self.repeat_until_mode, 2)
        until_row.addWidget(self.repeat_until_mode, 1)
        self.repeat_until_mode.setChecked(True)
        repeat_options.addWidget(self.repeat_until_option_card)
        repeat_pill_layout.addLayout(repeat_options, 0)
        repeat_pill_layout.addStretch(1)
        repeat_card.layout().addWidget(repeat_pill)
        repeat_card.layout().addStretch(1)
        options_row_layout.setStretchFactor(options_card, 1)
        options_row_layout.setStretchFactor(repeat_card, 1)
        layout.addWidget(options_row)
        self._refresh_repeat_option_widths()
        self.repeat_count_mode.toggled.connect(self._repeat_mode_changed)
        self.repeat_count_mode.toggled.connect(
            lambda checked: self.repeat_mode_switch.set_count_mode(True) if checked else None
        )
        self.repeat_until_mode.toggled.connect(
            lambda checked: self.repeat_mode_switch.set_count_mode(False) if checked else None
        )
        self.repeat_count_mode.toggled.connect(self._update_repeat_option_cards)
        self.repeat_until_mode.toggled.connect(self._update_repeat_option_cards)
        self.repeat_mode_switch.toggled.connect(self._repeat_switch_changed)
        self.repeat_count_field.valueChanged.connect(self._repeat_count_edited)
        self._update_repeat_option_cards()

        run_row = QHBoxLayout()
        self.autoclick_start_button = AnimatedButton("Start autoclicker", objectName="primaryButton")
        self.autoclick_start_button.setFixedHeight(44)
        self.autoclick_start_button.clicked.connect(self.start_autoclicker)
        self.autoclick_stop_button = AnimatedButton("Stop autoclicker", objectName="secondaryButton")
        self.autoclick_stop_button.setFixedHeight(44)
        self.autoclick_stop_button.clicked.connect(self.stop_autoclicker)
        run_row.addWidget(self.autoclick_start_button)
        run_row.addWidget(self.autoclick_stop_button)
        run_row.addStretch(1)
        self.autoclick_stop_button.setEnabled(False)
        layout.addLayout(run_row)
        # Keep the primary actions immediately available, before configuration.
        layout.removeItem(run_row)
        layout.insertLayout(0, run_row)

        log_card = self._card(layout, "ACTIVITY LOG")
        self.autoclick_log_card = log_card
        layout.removeWidget(log_card)
        self.autoclick_log_clip = self._height_clip(log_card, self.developer_enabled)
        layout.addWidget(self.autoclick_log_clip)
        self.autoclick_log = QTextEdit()
        self.autoclick_log.setObjectName("activityLog")
        self.autoclick_log.setReadOnly(True)
        self.autoclick_log.document().setMaximumBlockCount(300)
        self.autoclick_log.setMinimumHeight(84)
        self.autoclick_log.setMaximumHeight(150)
        log_card.layout().addWidget(self.autoclick_log)

        self.autoclicker_guide_card = self._card(layout)
        self.autoclicker_guide_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        guide_header = QHBoxLayout()
        guide_header.addWidget(QLabel("HOW THE AUTOCLICKER WORKS", objectName="sectionTitle"), 1)
        self.autoclicker_guide_button = ChevronToggleButton()
        self.autoclicker_guide_button.clicked.connect(self.toggle_autoclicker_guide)
        guide_header.addWidget(self.autoclicker_guide_button)
        self.autoclicker_guide_card.layout().addLayout(guide_header)

        self.autoclicker_guide_scroll = QScrollArea()
        self.autoclicker_guide_scroll.setObjectName("guideScroll")
        self.autoclicker_guide_scroll.setWidgetResizable(True)
        self.autoclicker_guide_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.autoclicker_guide_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.autoclicker_guide_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.autoclicker_guide_scroll.setMinimumHeight(0)
        self.autoclicker_guide_scroll.setMaximumHeight(0)
        self.autoclicker_guide_scroll.hide()
        guide_body = QWidget(objectName="guideBody")
        guide_body.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        guide_layout = QVBoxLayout(guide_body)
        guide_layout.setContentsMargins(10, 8, 10, 8)
        guide_layout.setSpacing(10)
        autoclicker_guide_items = (
            ("Quick start", "Choose a fixed interval or turn on a random range, pick the mouse button, and choose Repeat. Press Start autoclicker to begin and Stop autoclicker to end the run. Clicks pause while RTA is in front and resume when you switch to another app."),
            ("Click interval", "A fixed interval sets the hours, minutes, seconds, and milliseconds between clicks. With random interval range enabled, each delay is chosen between the minimum and maximum values in milliseconds, and the fixed interval is ignored."),
            ("Mouse button", "Choose Left, Right, or Middle. Each click is sent at the pointer's current location."),
            ("Repeat", "Repeat a set number of times stops after the chosen number of clicks. Repeat until stopped keeps running until you press Stop autoclicker. Editing the count switches to the set-number mode."),
            ("Focus guard", "The autoclicker clicks only while another app is focused. If RTA comes to the front, the run pauses without counting a click and resumes when you switch away."),
            ("Automatic actions", "When enabled, scheduled clicks are sent. When disabled, the autoclicker runs in monitor-only mode, following the timing and repeat settings without sending clicks."),
            ("Activity log", "The log records starts, stops, pauses, resumes, failures, and progress updates for longer runs."),
        )
        for heading, detail in autoclicker_guide_items:
            item = QWidget(objectName="guideItem")
            item.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            item_layout = QVBoxLayout(item)
            item_layout.setContentsMargins(0, 0, 0, 0)
            item_layout.setSpacing(3)
            item_layout.addWidget(QLabel(heading, objectName="guideHeading"))
            description = QLabel(detail, objectName="guideDetail")
            description.setWordWrap(True)
            item_layout.addWidget(description)
            guide_layout.addWidget(item)
        guide_layout.addStretch(1)
        self.autoclicker_guide_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.autoclicker_guide_scroll.setWidget(guide_body)
        self._watch_scroll_activity(self.autoclicker_guide_scroll)
        self.autoclicker_guide_card.layout().addWidget(self.autoclicker_guide_scroll)
        self.autoclicker_guide_animation = QParallelAnimationGroup(self)
        self.autoclicker_guide_min_animation = QPropertyAnimation(self.autoclicker_guide_scroll, b"minimumHeight")
        self.autoclicker_guide_max_animation = QPropertyAnimation(self.autoclicker_guide_scroll, b"maximumHeight")
        for animation in (self.autoclicker_guide_min_animation, self.autoclicker_guide_max_animation):
            animation.setDuration(270)
            animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
            self.autoclicker_guide_animation.addAnimation(animation)
        self.autoclicker_guide_animation.finished.connect(self._autoclicker_guide_animation_finished)

    def _build_macro_recorder_page(self, layout):
        run_row = QGridLayout()
        run_row.setContentsMargins(0, 0, 0, 0)
        run_row.setHorizontalSpacing(7)
        run_row.setVerticalSpacing(8)
        self.macro_run_layout = run_row
        self.macro_start_record_button = AnimatedButton("Start recording", objectName="primaryButton")
        self.macro_start_record_button.setFixedHeight(44)
        self.macro_start_record_button.clicked.connect(self.start_macro_recording)
        self.macro_stop_record_button = AnimatedButton("Stop recording", objectName="secondaryButton")
        self.macro_stop_record_button.setFixedHeight(44)
        self.macro_stop_record_button.clicked.connect(self._stop_macro_recording_from_button)
        self.macro_play_button = AnimatedButton("Play recording", objectName="primaryButton")
        self.macro_play_button.setFixedHeight(44)
        self.macro_play_button.clicked.connect(self.play_macro_recording)
        self.macro_stop_playback_button = AnimatedButton("Stop playback", objectName="secondaryButton")
        self.macro_stop_playback_button.setFixedHeight(44)
        self.macro_stop_playback_button.clicked.connect(self.stop_macro_playback)
        self.macro_run_buttons = (
            self.macro_start_record_button, self.macro_stop_record_button,
            self.macro_play_button, self.macro_stop_playback_button,
        )
        self._macro_run_compact = False
        for column, button in enumerate(self.macro_run_buttons):
            run_row.addWidget(button, 0, column)
        run_row.setColumnStretch(4, 1)
        layout.addLayout(run_row)

        status_card = self._card(layout, "RECORDING")
        self.macro_status_label = QLabel("No recording yet.", objectName="strongText")
        self.macro_status_label.setWordWrap(True)
        status_card.layout().addWidget(self.macro_status_label)
        self.macro_status_detail = QLabel(
            "Record keyboard and mouse input, then play it back like a macro.",
            objectName="mutedText",
        )
        self.macro_status_detail.setWordWrap(True)
        status_card.layout().addWidget(self.macro_status_detail)

        file_row = QHBoxLayout()
        self.macro_save_button = AnimatedButton("Save recording…", objectName="secondaryButton")
        self.macro_save_button.setFixedHeight(36)
        self.macro_save_button.setToolTip(
            "Recordings save to Documents/Radiant Task Assistant/Macros by default."
        )
        self.macro_save_button.clicked.connect(self.save_macro_recording)
        self.macro_load_button = AnimatedButton("Load recording…", objectName="secondaryButton")
        self.macro_load_button.setFixedHeight(36)
        self.macro_load_button.clicked.connect(self.load_macro_recording)
        self.macro_clear_button = AnimatedButton("Clear", objectName="secondaryButton")
        self.macro_clear_button.setFixedHeight(36)
        self.macro_clear_button.clicked.connect(self.clear_macro_recording)
        file_row.addWidget(self.macro_save_button)
        file_row.addWidget(self.macro_load_button)
        file_row.addWidget(self.macro_clear_button)
        file_row.addStretch(1)
        status_card.layout().addLayout(file_row)

        options_card = self._card(layout, "RECORDING OPTIONS")
        mouse_row = QHBoxLayout()
        self.macro_mouse_check = PillCheckBox()
        self.macro_mouse_check.setAccessibleName("Record mouse input")
        self.macro_mouse_check.setChecked(self.macro_capture_mouse)
        self.macro_mouse_check.toggled.connect(self._macro_mouse_toggled)
        mouse_row.addWidget(self.macro_mouse_check)
        mouse_text = QVBoxLayout()
        mouse_text.setSpacing(2)
        mouse_text.addWidget(QLabel("Record mouse input", objectName="strongText"))
        mouse_note = QLabel(
            "Capture mouse movement, clicks, drags, and scrolling with keyboard input.",
            objectName="mutedText",
        )
        mouse_note.setWordWrap(True)
        mouse_text.addWidget(mouse_note)
        mouse_row.addLayout(mouse_text, 1)
        options_card.layout().addLayout(mouse_row)

        loop_row = QHBoxLayout()
        self.macro_loop_check = PillCheckBox()
        self.macro_loop_check.setAccessibleName("Loop macro playback")
        self.macro_loop_check.setChecked(self.macro_loop_playback)
        self.macro_loop_check.toggled.connect(self._macro_loop_toggled)
        loop_row.addWidget(self.macro_loop_check)
        loop_text = QVBoxLayout()
        loop_text.setSpacing(2)
        loop_text.addWidget(QLabel("Loop playback", objectName="strongText"))
        loop_note = QLabel(
            "Replay the recording continuously until you stop it.",
            objectName="mutedText",
        )
        loop_note.setWordWrap(True)
        loop_text.addWidget(loop_note)
        loop_row.addLayout(loop_text, 1)
        options_card.layout().addLayout(loop_row)

        speed_row = QHBoxLayout()
        speed_text = QVBoxLayout()
        speed_text.setSpacing(2)
        speed_text.addWidget(QLabel("Playback speed", objectName="strongText"))
        speed_note = QLabel(
            "Slow down or speed up the recorded timing.", objectName="mutedText"
        )
        speed_note.setWordWrap(True)
        speed_text.addWidget(speed_note)
        speed_row.addLayout(speed_text, 1)
        self.macro_speed_combo = ModernComboBox()
        self.macro_speed_combo.setObjectName("mouseButtonCombo")
        for label, value in (("0.5×", 0.5), ("1×", 1.0), ("1.5×", 1.5), ("2×", 2.0)):
            self.macro_speed_combo.addItem(label, value)
        index = self.macro_speed_combo.findData(self.macro_playback_speed)
        self.macro_speed_combo.setCurrentIndex(max(0, index))
        self.macro_speed_combo.setMinimumWidth(120)
        self.macro_speed_combo.setFixedHeight(36)
        self.macro_speed_combo.currentIndexChanged.connect(self._macro_speed_changed)
        speed_row.addWidget(self.macro_speed_combo)
        options_card.layout().addLayout(speed_row)

        log_card = self._card(layout, "ACTIVITY LOG")
        self.macro_log_card = log_card
        layout.removeWidget(log_card)
        self.macro_log_clip = self._height_clip(log_card, self.developer_enabled)
        layout.addWidget(self.macro_log_clip)
        self.macro_log = QTextEdit()
        self.macro_log.setObjectName("activityLog")
        self.macro_log.setReadOnly(True)
        self.macro_log.document().setMaximumBlockCount(300)
        self.macro_log.setMinimumHeight(72)
        self.macro_log.setMaximumHeight(150)
        log_card.layout().addWidget(self.macro_log)

        self.macro_guide_card = self._card(layout)
        self.macro_guide_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        guide_header = QHBoxLayout()
        guide_header.addWidget(QLabel("HOW THE MACRO RECORDER WORKS", objectName="sectionTitle"), 1)
        self.macro_guide_button = ChevronToggleButton()
        self.macro_guide_button.clicked.connect(self.toggle_macro_guide)
        guide_header.addWidget(self.macro_guide_button)
        self.macro_guide_card.layout().addLayout(guide_header)

        self.macro_guide_scroll = QScrollArea()
        self.macro_guide_scroll.setObjectName("guideScroll")
        self.macro_guide_scroll.setWidgetResizable(True)
        self.macro_guide_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.macro_guide_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.macro_guide_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.macro_guide_scroll.setMinimumHeight(0)
        self.macro_guide_scroll.setMaximumHeight(0)
        self.macro_guide_scroll.hide()
        guide_body = QWidget(objectName="guideBody")
        guide_body.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        guide_layout = QVBoxLayout(guide_body)
        guide_layout.setContentsMargins(10, 8, 10, 8)
        guide_layout.setSpacing(10)
        guide_items = (
            ("Quick start", "Select Start recording, perform the actions you want to replay, then stop with Stop recording or the activation shortcut. Select Play recording to replay; a three-second countdown gives you time to switch to the game."),
            ("What gets recorded", "Keyboard presses and releases are captured with their timing. With Record mouse input on, RTA also captures pointer movement, clicks, drags, and vertical wheel scrolling. Turn it off for keyboard-only macros."),
            ("Recording controls", "The activation shortcut starts or stops recording while the Macro Recorder tab is selected. Stop recording also works when RTA is in front. Input aimed at RTA's own controls is ignored. Starting a recording or playback stops task scanning and the autoclicker first so their input cannot enter the macro."),
            ("Focus guard", "Recording ignores input aimed at RTA's window so its controls are not captured, while still recording releases of keys pressed in the game. Playback pauses if RTA comes to the front, releases held inputs, excludes paused time from the timeline, and resumes when you switch away."),
            ("Playback", "Playback moves the real pointer, clicks mouse buttons, and sends key presses. The optional Macro play shortcut in Developer tools toggles playback from anywhere. Stop playback, press either shortcut, or close RTA to stop the run and release any held keys or buttons."),
            ("Loop and speed", "Loop playback repeats the macro until you stop it. Playback speed changes timing without altering the recorded events, and saved macros can be replayed at a different speed."),
            ("Save and load", "Save recording writes a JSON macro file; recordings default to Documents/Radiant Task Assistant/Macros. Loading replaces the current recording after confirmation. Pointer coordinates are replayed as recorded, so a different display layout may require a new recording."),
            ("Permissions", "On macOS, recording keyboard input needs Input Monitoring; recording or replaying mouse input and replaying keys need Accessibility. Use the macOS permissions dialog or Updates > Permissions if a toggle looks enabled but RTA is still denied. On Windows, Roblox and RTA must run at the same privilege level or Windows blocks synthetic clicks and keys."),
            ("Limits and safety", "A recording can hold up to 50,000 events or 20 minutes, whichever comes first; RTA stops and keeps what was captured. Secure desktops, UAC prompts, lock screens, and some exclusive fullscreen or anti-cheat surfaces cannot be captured or controlled."),
        )
        for heading, detail in guide_items:
            item = QWidget(objectName="guideItem")
            item.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            item_layout = QVBoxLayout(item)
            item_layout.setContentsMargins(0, 0, 0, 0)
            item_layout.setSpacing(2)
            item_layout.addWidget(QLabel(heading, objectName="guideHeading"))
            description = QLabel(detail, objectName="guideDetail")
            description.setWordWrap(True)
            item_layout.addWidget(description)
            guide_layout.addWidget(item)
        guide_layout.addStretch(1)
        self.macro_guide_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.macro_guide_scroll.setWidget(guide_body)
        self._watch_scroll_activity(self.macro_guide_scroll)
        self.macro_guide_card.layout().addWidget(self.macro_guide_scroll)
        self.macro_guide_animation = QParallelAnimationGroup(self)
        self.macro_guide_min_animation = QPropertyAnimation(self.macro_guide_scroll, b"minimumHeight")
        self.macro_guide_max_animation = QPropertyAnimation(self.macro_guide_scroll, b"maximumHeight")
        for animation in (self.macro_guide_min_animation, self.macro_guide_max_animation):
            animation.setDuration(270)
            animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
            self.macro_guide_animation.addAnimation(animation)
        self.macro_guide_animation.finished.connect(self._macro_guide_animation_finished)
        self._update_macro_controls()
        self._update_macro_status()

    def _reorder_macro_recorder_sections(self, layout):
        """Keep the run buttons first, then options, logs, and the guide."""
        developer_card = self.secondary_developer_cards.get("Macro Recorder")
        sections = (developer_card, self.macro_guide_card, self.macro_log_clip)
        for section in sections:
            if section is not None:
                layout.removeWidget(section)
        if developer_card is not None:
            layout.insertWidget(3, developer_card)
        layout.insertWidget(4, self.macro_guide_card)
        layout.insertWidget(5, self.macro_log_clip)

    def _macro_guide_height(self):
        return self._expanded_guide_height()

    def _macro_guide_animation_finished(self):
        if not self.macro_guide_expanded:
            self.macro_guide_scroll.hide()
            self.macro_guide_scroll.setMinimumHeight(0)
            self.macro_guide_scroll.setMaximumHeight(0)
        self._release_scroll_position(self._macro_guide_scroll_pin)
        self._macro_guide_scroll_pin = None

    def toggle_macro_guide(self):
        self.macro_guide_expanded = not self.macro_guide_expanded
        self._release_scroll_position(self._macro_guide_scroll_pin)
        self._macro_guide_scroll_pin = self._pin_scroll_position(self.macro_guide_card)
        self.macro_guide_animation.stop()
        self.macro_guide_scroll.show()
        if self.macro_guide_expanded:
            self.macro_guide_button.set_expanded(True)
            self.macro_guide_scroll.setMinimumHeight(0)
            start, end = self.macro_guide_scroll.height(), self._macro_guide_height()
        else:
            self.macro_guide_button.set_expanded(False)
            start, end = self.macro_guide_scroll.height(), 0
        self.macro_guide_min_animation.setStartValue(0)
        self.macro_guide_min_animation.setEndValue(0)
        self.macro_guide_max_animation.setStartValue(start)
        self.macro_guide_max_animation.setEndValue(end)
        self.macro_guide_animation.start()

    def _macro_mouse_toggled(self, checked):
        self.macro_capture_mouse = bool(checked)
        self.settings.setValue("macro_record_mouse", self.macro_capture_mouse)

    def _macro_loop_toggled(self, checked):
        self.macro_loop_playback = bool(checked)
        self.settings.setValue("macro_loop_playback", self.macro_loop_playback)

    def _macro_speed_changed(self, _index):
        value = self.macro_speed_combo.currentData()
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 1.0
        if value not in {0.5, 1.0, 1.5, 2.0}:
            value = 1.0
        self.macro_playback_speed = value
        self.settings.setValue("macro_playback_speed", value)

    def _update_macro_controls(self):
        if not hasattr(self, "macro_start_record_button"):
            return
        recording = self.macro_recording
        playing = self.macro_playing
        has_recording = bool(self.macro_events)
        self._apply_button_states(
            (
                self.macro_start_record_button,
                self.macro_stop_record_button,
                self.macro_play_button,
                self.macro_stop_playback_button,
            ),
            (
                not recording and not playing,
                recording,
                has_recording and not recording and not playing,
                playing,
            ),
        )
        self.macro_save_button.setEnabled(has_recording and not recording and not playing)
        self.macro_load_button.setEnabled(not recording and not playing)
        self.macro_clear_button.setEnabled(has_recording and not recording and not playing)
        self.macro_mouse_check.setEnabled(not recording)
        self.macro_loop_check.setEnabled(not playing)
        self.macro_speed_combo.setEnabled(not playing)

    def _update_macro_status(self):
        if not hasattr(self, "macro_status_label"):
            return
        now = time.perf_counter()
        if self.macro_recording:
            elapsed = max(0.0, now - self.macro_record_started)
            if len(self.macro_events) >= MACRO_MAX_EVENTS and not self._macro_limit_reason:
                self._macro_limit_reason = (
                    f"Recording stopped at the {MACRO_MAX_EVENTS:,}-event limit."
                )
            elif elapsed >= MACRO_MAX_DURATION and not self._macro_limit_reason:
                self._macro_limit_reason = (
                    f"Recording stopped at the {macro_time_label(MACRO_MAX_DURATION)} limit."
                )
            if self._macro_limit_reason:
                self.stop_macro_recording(reason=self._macro_limit_reason)
                return
            self.macro_status_label.setText(f"● Recording · {macro_time_label(elapsed)}")
            mode = "keyboard + mouse" if self._macro_capture_mouse else "keyboard only"
            self.macro_status_detail.setText(
                f"{len(self.macro_events):,} event(s) captured ({mode}). "
                "Press the activation shortcut or Stop recording to finish."
            )
        elif self.macro_playing:
            if self._macro_countdown_remaining > 0:
                self.macro_status_label.setText("Playback starting…")
                self.macro_status_detail.setText(
                    f"Starting in {self._macro_countdown_remaining} second(s). "
                    "Switch to the game now."
                )
            elif getattr(self, "_macro_playback_paused_at", None) is not None:
                self.macro_status_label.setText("⏸ Paused · RTA is in front")
                self.macro_status_detail.setText(
                    "Playback resumes when you switch to another app."
                )
            else:
                elapsed = max(0.0, now - self._macro_playback_started)
                self.macro_status_label.setText(
                    f"▶ Playing · {macro_time_label(elapsed)} / "
                    f"{macro_time_label(self.macro_duration)}"
                )
                loop_text = f" Loop {self._macro_playback_cycle}." if self.macro_loop_playback else ""
                mode = "sending input" if self.automatic else "monitor-only, no input sent"
                self.macro_status_detail.setText(f"{mode}.{loop_text}")
        elif self.macro_events:
            source = Path(self._macro_loaded_path).name if self._macro_loaded_path else "unsaved recording"
            self.macro_status_label.setText("Ready to play")
            self.macro_status_detail.setText(
                f"{len(self.macro_events):,} event(s) · "
                f"{macro_time_label(self.macro_duration)} · {source}"
            )
        else:
            self.macro_status_label.setText("No recording yet.")
            self.macro_status_detail.setText(
                "Record keyboard and mouse input, then play it back like a macro."
            )
        self._update_macro_controls()
        self._update_status_badge()

    @staticmethod
    def _macro_supported():
        if sys.platform == "darwin":
            return NSEvent is not None
        if sys.platform == "win32":
            return pynput_keyboard is not None
        return False

    def _macro_log_event(self, message):
        if not hasattr(self, "macro_log"):
            return
        stamp = time.strftime("%H:%M:%S")
        stamp_color = rta_theme.current_theme().muted
        self.macro_log.append(
            f"<span style='color:{stamp_color}'>[{stamp}]</span>  {html.escape(str(message))}"
        )
        scrollbar = self.macro_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _macro_ensure_permissions(self, for_playback=False):
        if sys.platform != "darwin":
            return True
        missing = []
        if not for_playback:
            state = macos_input_monitoring_state()
            if state != "granted":
                state = request_macos_input_monitoring()
            if state != "granted":
                missing.append("Input Monitoring")
        if (for_playback or self.macro_capture_mouse) and macos_accessibility_granted() is False:
            missing.append("Accessibility")
        if not missing:
            self._macro_permission_notice_shown = False
            return True
        message = (
            "macOS permission needed for the macro recorder: "
            + ", ".join(missing)
            + ". Open the permissions dialog, enable RTA, then restart it."
        )
        self._macro_log_event(message)
        self.events.put(message)
        if not self._macro_permission_notice_shown:
            self._macro_permission_notice_shown = True
            QTimer.singleShot(0, self.show_macos_permission_dialog)
        return False

    def _macro_stop_other_tools(self):
        if getattr(self, "autoclicker_running", False):
            self.stop_autoclicker("Stopped for the macro recorder.")
        thread = self.assistant.thread
        if thread and thread.is_alive() and not self.assistant.stop_event.is_set():
            self.stop()
            self._macro_log_event("Stopped task scanning for the macro recorder.")
        # Scanner stop is asynchronous; join briefly so a scan cycle already
        # in flight cannot inject synthetic input into the recording/playback.
        # If the scanner is still winding down after the join (for example it
        # is mid E-hold), refuse to start rather than racing its synthetic
        # input; the caller tells the user to try again in a moment.
        thread = self.assistant.thread
        if thread and thread.is_alive():
            thread.join(timeout=3.0)
            if thread.is_alive():
                self._macro_log_event(
                    "Task scanning is still stopping; wait a moment and try again."
                )
                return False
        return True

    def start_macro_recording(self, from_hotkey=False):
        if self.macro_recording or self.macro_playing:
            return False
        if not self._macro_supported():
            self._macro_log_event("Macro recording is unavailable on this platform.")
            return False
        if not self._macro_ensure_permissions(for_playback=False):
            return False
        if not self._macro_stop_other_tools():
            return False
        self._macro_capture_mouse = self.macro_capture_mouse
        self.macro_events = []
        self.macro_duration = 0.0
        self._macro_loaded_path = ""
        self.macro_record_started = time.perf_counter()
        self._macro_ignore_until = self.macro_record_started + (0.35 if from_hotkey else 0.20)
        self.macro_record_pressed.clear()
        self.macro_record_buttons.clear()
        self.macro_record_last_mouse = None
        self._macro_limit_reason = ""
        self._macro_last_press_was_suppressed = False
        self.macro_recording = True
        self._remove_hotkey_monitors()
        if not self._install_macro_recorder():
            self.macro_recording = False
            self._start_hotkey_listener()
            self._update_macro_controls()
            self._update_status_badge()
            return False
        mode = "keyboard and mouse" if self._macro_capture_mouse else "keyboard only"
        self._macro_log_event(
            f"Recording started ({mode}). Press the activation shortcut or Stop recording to finish."
        )
        self._update_macro_controls()
        self._update_macro_status()
        self._update_status_badge()
        return True

    def _stop_macro_recording_from_button(self, _checked=False):
        # Clicking Stop while RTA is in front is already ignored by the focus
        # guard. Only trim when a focus-transition race let the press through.
        self.stop_macro_recording(
            trim_stop_click=not self._macro_last_press_was_suppressed
        )

    def _trim_macro_stop_click(self):
        """Drop the click pair produced by clicking Stop recording."""
        cutoff = time.perf_counter() - 1.0
        events = self.macro_events
        if not events:
            return
        last = events[-1]
        if last.get("kind") == "mouse_down":
            # The mouse-up was not captured yet (a listener may lag behind the
            # button's clicked signal), so drop the lone press.
            button = last.get("button")
            if (
                button in self.macro_record_buttons
                and self.macro_record_started + float(last.get("t", 0.0)) >= cutoff
            ):
                events.pop()
                self.macro_record_buttons.discard(button)
            return
        if len(events) < 2:
            return
        up, down = events[-1], events[-2]
        if up.get("kind") != "mouse_up" or down.get("kind") != "mouse_down":
            return
        button = up.get("button")
        if not button or button != down.get("button"):
            return
        if self.macro_record_started + float(down.get("t", 0.0)) < cutoff:
            return
        events.pop()
        events.pop()
        self.macro_record_buttons.discard(button)

    def stop_macro_recording(self, reason=None, via_hotkey=False, trim_stop_click=False):
        if not self.macro_recording:
            return
        if trim_stop_click:
            self._trim_macro_stop_click()
        self.macro_recording = False
        now = time.perf_counter()
        self.macro_duration = max(0.0, now - self.macro_record_started)
        self._remove_macro_recorder()
        self.macro_record_pressed.clear()
        self.macro_record_buttons.clear()
        self.macro_record_last_mouse = None
        if self.macro_events:
            self.macro_duration = max(
                self.macro_duration, float(self.macro_events[-1].get("t", 0.0))
            )
        else:
            self.macro_duration = 0.0
        self._macro_limit_reason = ""
        self._start_hotkey_listener()
        if reason:
            self._macro_log_event(reason)
        elif self.macro_events:
            self._macro_log_event(
                f"Recording stopped: {len(self.macro_events):,} event(s) over "
                f"{macro_time_label(self.macro_duration)}."
            )
        else:
            self._macro_log_event("Recording stopped: no input was captured.")
        if via_hotkey:
            self._shortcut_feedback(
                "Macro recording stopped from the activation shortcut."
            )
        self._update_macro_controls()
        self._update_macro_status()
        self._update_status_badge()

    def _macro_hotkey_stop(self):
        if self.macro_recording:
            self.stop_macro_recording(via_hotkey=True)

    def _macro_play_hotkey_toggle(self):
        if self.macro_playing:
            self.stop_macro_playback()
            self._shortcut_feedback(
                "Macro playback stopped from the Macro play shortcut."
            )
        elif not self.macro_recording and self.macro_events:
            self.play_macro_recording()
            if self.macro_playing:
                self._shortcut_feedback(
                    "Macro playback started from the Macro play shortcut."
                )
        elif not self.macro_recording:
            self._macro_log_event(
                "Macro play shortcut pressed, but there is no recording to play."
            )

    def _install_macro_recorder(self):
        self._remove_macro_recorder()
        if sys.platform == "darwin":
            return self._install_macos_macro_recorder()
        if sys.platform == "win32":
            return self._install_windows_macro_recorder()
        return False

    def _remove_macro_recorder(self):
        for monitor in self.macro_recorder_monitors:
            if NSEvent is not None and not hasattr(monitor, "stop"):
                try:
                    NSEvent.removeMonitor_(monitor)
                except Exception as exc:
                    self._macro_log_event(f"Could not remove an input monitor: {exc}")
            elif hasattr(monitor, "stop"):
                try:
                    monitor.stop()
                except Exception as exc:
                    self._macro_log_event(f"Could not stop an input listener: {exc}")
        self.macro_recorder_monitors = []

    def _install_macos_macro_recorder(self):
        if NSEvent is None:
            self._macro_log_event("macOS event monitors are unavailable.")
            return False
        mask = (
            NSEventMaskKeyDown | NSEventMaskKeyUp | NSEventMaskFlagsChanged
        )
        if self._macro_capture_mouse:
            mask |= (
                NSEventMaskMouseMoved
                | NSEventMaskLeftMouseDown | NSEventMaskLeftMouseUp
                | NSEventMaskRightMouseDown | NSEventMaskRightMouseUp
                | NSEventMaskOtherMouseDown | NSEventMaskOtherMouseUp
                | NSEventMaskScrollWheel
                | NSEventMaskLeftMouseDragged
                | NSEventMaskRightMouseDragged
                | NSEventMaskOtherMouseDragged
            )

        def handle(event):
            if not self.macro_recording:
                return
            try:
                self._handle_macos_macro_event(event)
            except Exception as exc:
                self.macro_error.emit(f"Input capture error: {exc}")

        global_monitor = None
        local_monitor = None
        try:
            global_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mask, handle)
            local_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
                mask, lambda event: (handle(event), event)[1]
            )
        except Exception as exc:
            for monitor in (global_monitor, local_monitor):
                if monitor is not None:
                    try:
                        NSEvent.removeMonitor_(monitor)
                    except Exception:
                        pass
            self._macro_log_event(f"Could not start input recording: {exc}")
            return False
        if global_monitor is None or local_monitor is None:
            for monitor in (global_monitor, local_monitor):
                if monitor is not None:
                    try:
                        NSEvent.removeMonitor_(monitor)
                    except Exception:
                        pass
            self._macro_log_event("macOS did not create the input monitors.")
            return False
        self.macro_recorder_monitors.extend((global_monitor, local_monitor))
        return True

    def _handle_macos_macro_event(self, event):
        event_type = event.type()
        if event_type == NSEventTypeKeyDown:
            if event.isARepeat():
                return
            key = self._macos_macro_key(event)
            if not key:
                return
            if self._macro_event_is_shortcut(event):
                self._discard_macro_shortcut_modifiers()
                self.macro_hotkey_pressed.emit()
                return
            self._record_macro_key("down", key)
            return
        if event_type == NSEventTypeKeyUp:
            key = self._macos_macro_key(event)
            if key:
                self._record_macro_key("up", key)
            return
        if event_type == NSEventTypeFlagsChanged:
            mapping = MACOS_MODIFIER_KEYCODES.get(int(event.keyCode()))
            if not mapping:
                return
            key, flag_name = mapping
            flag_mask = {
                "command": NSEventModifierFlagCommand,
                "control": NSEventModifierFlagControl,
                "option": NSEventModifierFlagOption,
                "shift": NSEventModifierFlagShift,
            }.get(flag_name, 0)
            action = "down" if flag_mask and int(event.modifierFlags()) & flag_mask else "up"
            self._record_macro_key(action, key)
            return
        if not self._macro_capture_mouse:
            return
        if event_type in (
            NSEventTypeMouseMoved, NSEventTypeLeftMouseDragged,
            NSEventTypeRightMouseDragged, NSEventTypeOtherMouseDragged,
        ):
            x, y = self._macos_mouse_location(event)
            self._record_macro_mouse_move(x, y)
            return
        if event_type in (
            NSEventTypeLeftMouseDown, NSEventTypeRightMouseDown, NSEventTypeOtherMouseDown,
        ):
            button = self._macos_mouse_button(event, event_type)
            if button:
                x, y = self._macos_mouse_location(event)
                self._record_macro_mouse_button("down", button, x, y)
            return
        if event_type in (
            NSEventTypeLeftMouseUp, NSEventTypeRightMouseUp, NSEventTypeOtherMouseUp,
        ):
            button = self._macos_mouse_button(event, event_type)
            if button:
                x, y = self._macos_mouse_location(event)
                self._record_macro_mouse_button("up", button, x, y)
            return
        if event_type == NSEventTypeScrollWheel:
            x, y = self._macos_mouse_location(event)
            try:
                dx = float(event.scrollingDeltaX())
                dy = float(event.scrollingDeltaY())
            except Exception:
                dx = dy = 0.0
            self._record_macro_scroll(dx, dy, x, y)

    def _macro_event_is_shortcut(self, event):
        if not (self.saved_hotkey or self.macro_play_hotkey):
            return False
        key = self._event_key_name(event)
        if not key:
            return False
        spec = self._hotkey_spec([*self._event_modifiers(event), key])
        return bool(spec and (spec == self.saved_hotkey or spec == self.macro_play_hotkey))

    def _discard_macro_shortcut_modifiers(self):
        """Drop the modifier downs that belong to the stop shortcut, not the macro."""
        while self.macro_events:
            last = self.macro_events[-1]
            if last.get("kind") != "key_down":
                break
            key = last.get("key")
            if key not in MACRO_MODIFIER_KEYS or key not in self.macro_record_pressed:
                break
            self.macro_events.pop()
            self.macro_record_pressed.discard(key)

    def _macos_macro_key(self, event):
        key = MACOS_KEYCODE_KEYS.get(int(event.keyCode()))
        if key:
            return key
        fallback = self._event_key_name(event)
        if fallback and (len(fallback) == 1 or fallback.startswith("f")):
            return fallback
        return None

    @staticmethod
    def _macos_mouse_button(event, event_type):
        if event_type in (NSEventTypeLeftMouseDown, NSEventTypeLeftMouseUp):
            return "left"
        if event_type in (NSEventTypeRightMouseDown, NSEventTypeRightMouseUp):
            return "right"
        if event_type in (NSEventTypeOtherMouseDown, NSEventTypeOtherMouseUp):
            return {2: "middle"}.get(int(event.buttonNumber()))
        return None

    @staticmethod
    def _macos_mouse_location(event):
        if Quartz is None:
            return 0.0, 0.0
        try:
            cg_event = event.CGEvent()
            if cg_event is not None:
                point = Quartz.CGEventGetLocation(cg_event)
                return float(point.x), float(point.y)
        except Exception:
            pass
        try:
            point = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
            return float(point.x), float(point.y)
        except Exception:
            return 0.0, 0.0

    def _install_windows_macro_recorder(self):
        if pynput_keyboard is None:
            self._macro_log_event("Install the pynput package to record input on Windows.")
            return False
        keyboard = pynput_keyboard
        pressed_modifiers = set()

        def modifier_for(key):
            name = str(getattr(key, "name", "") or "").lower()
            if not name:
                name = str(key).replace("Key.", "").lower()
            if name.startswith("ctrl"):
                return "ctrl"
            if name.startswith("alt"):
                return "alt"
            if name.startswith("shift"):
                return "shift"
            if name in {"cmd", "cmd_l", "cmd_r", "win", "win_l", "win_r"}:
                return "meta"
            return None

        def on_press(key):
            if not self.macro_recording:
                return
            try:
                modifier = modifier_for(key)
                if modifier:
                    if modifier not in pressed_modifiers:
                        pressed_modifiers.add(modifier)
                        self._record_macro_key("down", modifier)
                    return
                name = self._pynput_macro_key(key)
                if not name:
                    return
                hotkey_name = self._pynput_key_name(key)
                if hotkey_name and (self.saved_hotkey or self.macro_play_hotkey):
                    ordered = [
                        "cmd" if value == "meta" else value
                        for value in ("ctrl", "alt", "shift", "meta")
                        if value in pressed_modifiers
                    ]
                    spec = self._hotkey_spec([*ordered, hotkey_name])
                    if spec and spec in {self.saved_hotkey, self.macro_play_hotkey}:
                        self._discard_macro_shortcut_modifiers()
                        self.macro_hotkey_pressed.emit()
                        return
                self._record_macro_key("down", name)
            except Exception as exc:
                self.macro_error.emit(f"Input capture error: {exc}")

        def on_release(key):
            if not self.macro_recording:
                return
            try:
                modifier = modifier_for(key)
                if modifier:
                    pressed_modifiers.discard(modifier)
                    self._record_macro_key("up", modifier)
                    return
                name = self._pynput_macro_key(key)
                if name:
                    self._record_macro_key("up", name)
            except Exception as exc:
                self.macro_error.emit(f"Input capture error: {exc}")

        try:
            keyboard_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
            keyboard_listener.daemon = True
            keyboard_listener.start()
            self.macro_recorder_monitors.append(keyboard_listener)
        except Exception as exc:
            self._macro_log_event(f"Could not start keyboard recording: {exc}")
            return False

        if not self._macro_capture_mouse:
            return True
        if pynput_mouse is None:
            self.macro_error.emit(
                "Mouse capture is unavailable; recording keyboard input only."
            )
            return True

        def on_move(x, y):
            if self.macro_recording:
                self._record_macro_mouse_move(x, y)

        def on_click(x, y, button, pressed):
            if not self.macro_recording:
                return
            name = str(getattr(button, "name", "") or "").lower()
            if name not in {"left", "right", "middle"}:
                return
            self._record_macro_mouse_button(
                "down" if pressed else "up", name, float(x), float(y)
            )

        def on_scroll(x, y, dx, dy):
            if self.macro_recording:
                self._record_macro_scroll(float(dx), float(dy), float(x), float(y))

        try:
            mouse_listener = pynput_mouse.Listener(
                on_move=on_move, on_click=on_click, on_scroll=on_scroll
            )
            mouse_listener.daemon = True
            mouse_listener.start()
            self.macro_recorder_monitors.append(mouse_listener)
        except Exception as exc:
            self.macro_error.emit(
                f"Mouse capture could not start; continuing with keyboard only: {exc}"
            )
        return True

    @staticmethod
    def _pynput_macro_key(key):
        keycode = getattr(key, "vk", None)
        if keycode is not None:
            if 48 <= keycode <= 57:
                return chr(keycode)
            if 65 <= keycode <= 90:
                return chr(keycode).lower()
            if 96 <= keycode <= 105:
                return f"num{keycode - 96}"
            if 112 <= keycode <= 135:
                return f"f{keycode - 111}"
            special = {
                8: "backspace", 9: "tab", 13: "enter", 19: "pause", 20: "capslock",
                27: "esc", 32: "space", 33: "pageup", 34: "pagedown", 35: "end",
                36: "home", 37: "left", 38: "up", 39: "right", 40: "down",
                44: "printscreen", 45: "insert", 46: "delete",
                91: "meta", 92: "meta", 106: "num*", 107: "num+", 109: "num-",
                110: "num.", 111: "num/", 144: "numlock", 145: "scrolllock",
                186: ";", 187: "=", 188: ",", 189: "-", 190: ".", 191: "/",
                192: "`", 219: "[", 220: "\\", 221: "]", 222: "'",
            }
            if keycode in special:
                return special[keycode]
        name = str(getattr(key, "name", "") or "").lower()
        aliases = {
            "alt_gr": None, "caps_lock": "capslock", "page_up": "pageup",
            "page_down": "pagedown", "print_screen": "printscreen",
            "scroll_lock": "scrolllock", "cmd": "meta", "cmd_l": "meta",
            "cmd_r": "meta", "ctrl": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl",
            "shift": "shift", "shift_l": "shift", "shift_r": "shift",
            "alt": "alt", "alt_l": "alt", "alt_r": "alt",
        }
        if name in aliases:
            return aliases[name]
        character = getattr(key, "char", None)
        if character and character.isprintable() and not character.isspace():
            return character.lower()
        return None

    def _record_macro_key(self, action, key):
        if not self.macro_recording or not key:
            return
        now = time.perf_counter()
        if now < self._macro_ignore_until:
            return
        if action == "down":
            if key in self.macro_record_pressed:
                return
            if rta_app_is_frontmost():
                # Typing inside RTA must not become part of the macro.
                self._macro_last_press_was_suppressed = True
                return
            self.macro_record_pressed.add(key)
        else:
            if key not in self.macro_record_pressed:
                return
            # A key pressed in the game still gets its key_up if focus moved
            # to RTA before release, so the recording stays balanced.
            self.macro_record_pressed.discard(key)
        self._append_macro_event(now, {"kind": f"key_{action}", "key": key})

    def _record_macro_mouse_move(self, x, y):
        if not self.macro_recording or not self._macro_capture_mouse:
            return
        now = time.perf_counter()
        if now < self._macro_ignore_until or rta_app_is_frontmost():
            return
        last = self.macro_record_last_mouse
        if last is not None:
            last_time, last_x, last_y = last
            if (
                now - last_time < MACRO_MOUSE_SAMPLE_INTERVAL
                and abs(float(x) - last_x) + abs(float(y) - last_y) < MACRO_MOUSE_MIN_DISTANCE
            ):
                return
        self.macro_record_last_mouse = (now, float(x), float(y))
        self._append_macro_event(
            now, {"kind": "mouse_move", "x": round(float(x), 1), "y": round(float(y), 1)}
        )

    def _record_macro_mouse_button(self, action, button, x, y):
        if not self.macro_recording or not self._macro_capture_mouse:
            return
        now = time.perf_counter()
        if now < self._macro_ignore_until:
            return
        if action == "down":
            if button in self.macro_record_buttons:
                return
            if rta_app_is_frontmost():
                # Clicking RTA's own controls must not become part of the macro.
                self._macro_last_press_was_suppressed = True
                return
            self.macro_record_buttons.add(button)
            self._macro_last_press_was_suppressed = False
        else:
            if button not in self.macro_record_buttons:
                return
            # Keep releases of clicks recorded in the game even if focus moved
            # to RTA before the button came up.
            self.macro_record_buttons.discard(button)
        self.macro_record_last_mouse = (now, float(x), float(y))
        self._append_macro_event(now, {
            "kind": f"mouse_{action}", "button": button,
            "x": round(float(x), 1), "y": round(float(y), 1),
        })

    def _record_macro_scroll(self, dx, dy, x, y):
        if not self.macro_recording or not self._macro_capture_mouse:
            return
        now = time.perf_counter()
        if now < self._macro_ignore_until or rta_app_is_frontmost():
            return
        self._append_macro_event(now, {
            "kind": "scroll", "dx": round(float(dx), 3), "dy": round(float(dy), 3),
            "x": round(float(x), 1), "y": round(float(y), 1),
        })

    def _append_macro_event(self, now, payload):
        if not self.macro_recording:
            return
        if len(self.macro_events) >= MACRO_MAX_EVENTS:
            self._macro_limit_reason = (
                f"Recording stopped at the {MACRO_MAX_EVENTS:,}-event limit."
            )
            return
        elapsed = max(0.0, now - self.macro_record_started)
        if elapsed >= MACRO_MAX_DURATION:
            self._macro_limit_reason = (
                f"Recording stopped at the {macro_time_label(MACRO_MAX_DURATION)} limit."
            )
            return
        self.macro_events.append({"t": round(elapsed, 3), **payload})

    def play_macro_recording(self, _checked=False):
        if self.macro_recording or self.macro_playing:
            return
        if not self.macro_events:
            self._macro_log_event("There is no recording to play yet.")
            return
        if not self._macro_ensure_permissions(for_playback=True):
            return
        if not self._macro_stop_other_tools():
            return
        self.macro_playing = True
        self.macro_duration = max(
            self.macro_duration, float(self.macro_events[-1].get("t", 0.0))
        )
        self._macro_playback_index = 0
        self._macro_playback_cycle = 1
        self._macro_playback_paused_at = None
        self._macro_playback_announced = False
        self._macro_countdown_remaining = MACRO_PLAYBACK_COUNTDOWN
        if self._macro_countdown_timer is None:
            self._macro_countdown_timer = QTimer(self)
            self._macro_countdown_timer.setSingleShot(True)
            self._macro_countdown_timer.timeout.connect(self._macro_countdown_tick)
        if self._macro_countdown_remaining > 0:
            self._macro_log_event(
                f"Playback starts in {self._macro_countdown_remaining} seconds. "
                "Switch to the game now."
            )
            self._macro_countdown_timer.start(1000)
        else:
            self._begin_macro_playback()
        self._update_macro_controls()
        self._update_macro_status()
        self._update_status_badge()

    def _macro_countdown_tick(self):
        if not self.macro_playing:
            return
        self._macro_countdown_remaining -= 1
        if self._macro_countdown_remaining > 0:
            self._macro_log_event(
                f"Playback starts in {self._macro_countdown_remaining}…"
            )
            self._macro_countdown_timer.start(1000)
            self._update_macro_status()
            return
        self._begin_macro_playback()

    def _begin_macro_playback(self):
        if not self.macro_playing:
            return
        self._macro_countdown_remaining = 0
        self._macro_playback_started = time.perf_counter()
        self._macro_playback_index = 0
        self._macro_playback_cycle = 1
        self._macro_playback_paused_at = None
        self._macro_playback_announced = False
        self.macro_playback_pressed.clear()
        self.macro_playback_buttons.clear()
        self.macro_playback_physical_pressed.clear()
        self.macro_playback_physical_buttons.clear()
        self._macro_scroll_remainder = 0.0
        if self.macro_playback_timer is None:
            self.macro_playback_timer = QTimer(self)
            self.macro_playback_timer.setSingleShot(True)
            self.macro_playback_timer.timeout.connect(self._macro_playback_step)
        self._macro_playback_step()

    def _pause_macro_playback_for_focus(self):
        if self._macro_playback_paused_at is None:
            # Release anything the macro was holding before giving the user
            # back control of the app.
            self._release_macro_playback_inputs()
            self._macro_playback_paused_at = time.perf_counter()
            self._macro_log_event(
                "Playback paused while RTA is in front; it resumes when you switch to another app."
            )
        if self.macro_playback_timer is not None:
            self.macro_playback_timer.start(FOCUS_GUARD_POLL_MS)

    def _macro_playback_step(self):
        if not self.macro_playing or self._macro_countdown_remaining > 0:
            return
        if rta_app_is_frontmost():
            self._pause_macro_playback_for_focus()
            return
        if self._macro_playback_paused_at is not None:
            # Do not count time spent paused as playback time, so events that
            # were due while RTA was in front still play once focus leaves RTA.
            self._macro_playback_started += max(
                0.0, time.perf_counter() - self._macro_playback_paused_at
            )
            self._macro_playback_paused_at = None
            if self._macro_playback_announced:
                self._macro_log_event("Playback resumed.")
        if not self._macro_playback_announced:
            self._macro_playback_announced = True
            mode = "sending input" if self.automatic else "monitor-only, no input sent"
            loop = " Looping until stopped." if self.macro_loop_playback else ""
            self._macro_log_event(
                f"Playing {len(self.macro_events):,} event(s) at "
                f"{self.macro_playback_speed:g}× ({mode}).{loop}"
            )
        try:
            speed = max(0.01, float(self.macro_playback_speed or 1.0))
            events = self.macro_events
            elapsed = (time.perf_counter() - self._macro_playback_started) * speed
            while self._macro_playback_index < len(events):
                event = events[self._macro_playback_index]
                if float(event.get("t", 0.0)) > elapsed + 0.0005:
                    break
                self._apply_macro_event(event)
                self._macro_playback_index += 1
            if self._macro_playback_index >= len(events):
                if self.macro_loop_playback and events:
                    self._release_macro_playback_inputs()
                    total = max(
                        0.05, self.macro_duration, float(events[-1].get("t", 0.0))
                    )
                    self._macro_playback_started += total / speed
                    self._macro_playback_index = 0
                    self._macro_playback_cycle += 1
                    if self._macro_playback_cycle <= 3 or self._macro_playback_cycle % 10 == 0:
                        self._macro_log_event(
                            f"Loop {self._macro_playback_cycle}: replaying the recording."
                        )
                    self.macro_playback_timer.start(0)
                    return
                self.stop_macro_playback(completed=True)
                return
            next_t = float(events[self._macro_playback_index].get("t", 0.0))
            target = self._macro_playback_started + (next_t / speed)
            delay_ms = max(0, int(round((target - time.perf_counter()) * 1000)))
            self.macro_playback_timer.start(min(delay_ms, 2_147_483_647))
        except Exception as exc:
            self._macro_playback_failed(exc)

    def _apply_macro_event(self, event):
        if not self.macro_playing:
            return
        kind = event.get("kind")
        if kind in {"key_down", "key_up"}:
            key = self._macro_pyautogui_key(str(event.get("key", "")))
            if not key:
                return
            if kind == "key_down":
                if key in self.macro_playback_pressed:
                    return
                if self.automatic:
                    pyautogui.keyDown(key, _pause=False)
                    self.macro_playback_physical_pressed.add(key)
                self.macro_playback_pressed.add(key)
            else:
                if key not in self.macro_playback_pressed:
                    return
                self.macro_playback_pressed.discard(key)
                # Release even if Automatic was toggled off mid-hold: this
                # key was physically pressed by playback and must come up.
                if key in self.macro_playback_physical_pressed:
                    pyautogui.keyUp(key, _pause=False)
                    self.macro_playback_physical_pressed.discard(key)
            return
        if kind == "mouse_move":
            if not self.automatic:
                return
            x, y = float(event.get("x", 0.0)), float(event.get("y", 0.0))
            held = next(iter(self.macro_playback_physical_buttons), None)
            if held:
                pyautogui.dragTo(
                    x, y, duration=0, button=held, mouseDownUp=False, _pause=False
                )
            else:
                pyautogui.moveTo(x, y, duration=0, _pause=False)
            return
        if kind in {"mouse_down", "mouse_up"}:
            button = str(event.get("button", ""))
            if button not in {"left", "right", "middle"}:
                return
            x, y = float(event.get("x", 0.0)), float(event.get("y", 0.0))
            if kind == "mouse_down":
                if button in self.macro_playback_buttons:
                    return
                if self.automatic:
                    pyautogui.moveTo(x, y, duration=0, _pause=False)
                    pyautogui.mouseDown(x, y, button=button, duration=0, _pause=False)
                    self.macro_playback_physical_buttons.add(button)
                self.macro_playback_buttons.add(button)
            else:
                if button not in self.macro_playback_buttons:
                    return
                self.macro_playback_buttons.discard(button)
                if button in self.macro_playback_physical_buttons:
                    pyautogui.moveTo(x, y, duration=0, _pause=False)
                    pyautogui.mouseUp(x, y, button=button, duration=0, _pause=False)
                    self.macro_playback_physical_buttons.discard(button)
            return
        if kind == "scroll":
            if not self.automatic:
                return
            try:
                dy = float(event.get("dy", 0.0))
            except (TypeError, ValueError):
                dy = 0.0
            if not math.isfinite(dy):
                return
            # Trackpads report fractional deltas; accumulate them so small
            # scrolls are not rounded away event-by-event.
            total = self._macro_scroll_remainder + dy
            sent = max(-10, min(10, int(round(total))))
            self._macro_scroll_remainder = total - sent
            if not sent:
                return
            x, y = int(round(float(event.get("x", 0.0)))), int(round(float(event.get("y", 0.0))))
            pyautogui.scroll(sent, x=x, y=y, _pause=False)

    @staticmethod
    def _macro_pyautogui_key(key):
        if not key:
            return None
        if key == "meta":
            key = "command" if sys.platform == "darwin" else "win"
        aliases = {
            "num.": "decimal", "num*": "multiply", "num+": "add",
            "num-": "subtract", "num/": "divide", "num=": "=",
        }
        key = aliases.get(key, key)
        if key in pyautogui.KEYBOARD_KEYS:
            return key
        return None

    def _release_macro_playback_inputs(self):
        # Release only inputs playback physically pressed. In monitor-only
        # playback this set is empty, so the user's own held keys are safe;
        # after a mid-playback Automatic toggle-off it still frees ours.
        keys = list(self.macro_playback_physical_pressed)
        buttons = list(self.macro_playback_physical_buttons)
        self.macro_playback_pressed.clear()
        self.macro_playback_buttons.clear()
        self.macro_playback_physical_pressed.clear()
        self.macro_playback_physical_buttons.clear()
        self._macro_scroll_remainder = 0.0
        if not keys and not buttons:
            return
        prior_pause = pyautogui.PAUSE
        try:
            pyautogui.PAUSE = 0
            for key in keys:
                try:
                    pyautogui.keyUp(key, _pause=False)
                except Exception:
                    pass
            for button in buttons:
                try:
                    pyautogui.mouseUp(button=button, _pause=False)
                except Exception:
                    pass
        finally:
            pyautogui.PAUSE = prior_pause

    def stop_macro_playback(self, completed=False, reason=None):
        if not self.macro_playing:
            return
        self.macro_playing = False
        if self._macro_countdown_timer is not None:
            self._macro_countdown_timer.stop()
        if self.macro_playback_timer is not None:
            self.macro_playback_timer.stop()
        self._macro_countdown_remaining = 0
        self._macro_playback_paused_at = None
        self._macro_playback_announced = False
        self._release_macro_playback_inputs()
        if completed:
            self._macro_log_event(
                f"Playback finished after {len(self.macro_events):,} event(s)."
            )
        elif reason:
            self._macro_log_event(reason)
        else:
            self._macro_log_event("Playback stopped.")
        self._update_macro_controls()
        self._update_macro_status()
        self._update_status_badge()

    def _macro_playback_failed(self, exc):
        message = f"Playback stopped because input failed: {exc}"
        self._macro_log_event(message)
        self.stop_macro_playback(reason=message)

    def _macro_file_payload(self):
        try:
            screen = [int(pyautogui.size().width), int(pyautogui.size().height)]
        except Exception:
            screen = []
        return {
            "format": MACRO_FILE_FORMAT,
            "version": MACRO_FILE_VERSION,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "platform": sys.platform,
            "app_version": APP_VERSION,
            "screen": screen,
            "duration": round(float(self.macro_duration), 3),
            "events": self.macro_events,
        }

    def _write_macro_file(self, path):
        try:
            payload = self._macro_file_payload()
            Path(path).write_text(
                json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as exc:
            return str(exc)
        self._macro_loaded_path = str(path)
        self._macro_log_event(
            f"Saved {len(self.macro_events):,} event(s) to {Path(path).name}."
        )
        return None

    def _read_macro_file(self, path):
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            return None, 0.0, f"Could not read the macro file: {exc}"
        if not isinstance(payload, dict):
            return None, 0.0, "The selected file is not an RTA macro recording."
        if payload.get("format") not in (None, MACRO_FILE_FORMAT):
            return None, 0.0, "The selected file is not an RTA macro recording."
        raw_events = payload.get("events")
        if not isinstance(raw_events, list) or not raw_events:
            return None, 0.0, "The macro file does not contain any recorded events."
        if len(raw_events) > MACRO_MAX_EVENTS:
            return None, 0.0, (
                f"The macro file has more than {MACRO_MAX_EVENTS:,} events and is too large to load."
            )
        cleaned = []
        try:
            for raw in raw_events:
                if not isinstance(raw, dict):
                    raise ValueError("an event is not an object")
                kind = str(raw.get("kind", ""))
                if kind not in MACRO_EVENT_KINDS:
                    raise ValueError(f"unsupported event kind {kind!r}")
                t = float(raw.get("t", -1))
                if not math.isfinite(t) or t < 0 or t > MACRO_MAX_DURATION + 60:
                    raise ValueError("an event time is outside the supported range")
                event = {"t": round(t, 3), "kind": kind}

                def finite_number(value):
                    # JSON can carry NaN/Infinity; those crash round()/timers.
                    number = float(value)
                    if not math.isfinite(number):
                        raise ValueError("an event value is not finite")
                    return number

                if kind in {"key_down", "key_up"}:
                    key = str(raw.get("key", ""))
                    if not key or len(key) > 64:
                        raise ValueError("an event has an invalid key")
                    event["key"] = key
                elif kind in {"mouse_down", "mouse_up"}:
                    button = str(raw.get("button", ""))
                    if button not in {"left", "right", "middle"}:
                        raise ValueError("an event has an invalid mouse button")
                    event["button"] = button
                    event["x"] = round(finite_number(raw.get("x", 0.0)), 1)
                    event["y"] = round(finite_number(raw.get("y", 0.0)), 1)
                elif kind == "mouse_move":
                    event["x"] = round(finite_number(raw.get("x", 0.0)), 1)
                    event["y"] = round(finite_number(raw.get("y", 0.0)), 1)
                elif kind == "scroll":
                    event["dx"] = round(finite_number(raw.get("dx", 0.0)), 3)
                    event["dy"] = round(finite_number(raw.get("dy", 0.0)), 3)
                    event["x"] = round(finite_number(raw.get("x", 0.0)), 1)
                    event["y"] = round(finite_number(raw.get("y", 0.0)), 1)
                cleaned.append(event)
        except (TypeError, ValueError, OverflowError) as exc:
            return None, 0.0, f"The macro file is not valid: {exc}"
        cleaned.sort(key=lambda item: item["t"])
        try:
            duration = float(payload.get("duration") or 0.0)
        except (TypeError, ValueError):
            duration = 0.0
        if not math.isfinite(duration):
            duration = 0.0
        # Clamp so a bogus header cannot stall loop scheduling for days.
        duration = min(
            max(duration, cleaned[-1]["t"], 0.0), MACRO_MAX_DURATION + 60
        )
        return cleaned, duration, None

    @staticmethod
    def _macro_recordings_folder(create=False):
        """Return the default folder for saved macros, creating it when asked."""
        documents = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        base = Path(documents) if documents else Path.home()
        if not base.is_dir():
            base = Path.home()
        folder = base / "Radiant Task Assistant" / "Macros"
        if create:
            try:
                folder.mkdir(parents=True, exist_ok=True)
                return folder
            except OSError:
                return base
        return folder if folder.is_dir() else base

    def save_macro_recording(self, _checked=False):
        if not self.macro_events or self.macro_recording or self.macro_playing:
            return
        folder = self._macro_recordings_folder(create=True)
        default = folder / f"RTA macro {time.strftime('%Y-%m-%d %H%M')}.rta-rec.json"
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save macro recording",
            str(default),
            "RTA macro (*.rta-rec.json);;JSON (*.json)",
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".rta-rec.json"
        error = self._write_macro_file(path)
        if error:
            show_app_alert(self, "Save macro recording", error)
            return
        self._update_macro_status()

    def load_macro_recording(self, _checked=False):
        if self.macro_recording or self.macro_playing:
            return
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Load macro recording",
            str(self._macro_recordings_folder()),
            "RTA macro (*.rta-rec.json *.json);;All files (*)",
        )
        if not path:
            return
        if self.macro_events:
            if not self._macro_confirm(
                "Load macro recording",
                "Replace the current recording with the selected file?",
                "Replace",
            ):
                return
        events, duration, error = self._read_macro_file(path)
        if error:
            show_app_alert(self, "Load macro recording", error)
            return
        self.macro_events = events
        self.macro_duration = duration
        self._macro_loaded_path = str(path)
        self._macro_log_event(
            f"Loaded {len(events):,} event(s) over {macro_time_label(duration)} "
            f"from {Path(path).name}."
        )
        self._update_macro_controls()
        self._update_macro_status()

    def _macro_confirm(self, title, message, confirm_text):
        """Ask for confirmation in an in-window app dialog."""
        return ask_app_confirmation(self, title, message, confirm_text)

    def clear_macro_recording(self, _checked=False):
        if self.macro_recording or self.macro_playing or not self.macro_events:
            return
        if not self._macro_confirm(
            "Clear macro recording",
            "Remove the current macro recording from RTA?",
            "Remove",
        ):
            return
        self.macro_events = []
        self.macro_duration = 0.0
        self._macro_loaded_path = ""
        self._macro_log_event("Cleared the macro recording.")
        self._update_macro_controls()
        self._update_macro_status()

    def _add_tab_monitor_options(self, layout):
        """Add the monitor-only switch, revealed with Developer tools."""
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(0)
        card = self._card(container_layout, "AUTOMATIC ACTIONS")
        row = QHBoxLayout()
        toggle = PillCheckBox()
        toggle.setAccessibleName("Automatic actions")
        toggle.setChecked(self.automatic)
        toggle.toggled.connect(self._automatic_changed)
        self.auto_checks.append(toggle)
        row.addWidget(toggle)
        text = QVBoxLayout()
        text.addWidget(QLabel("Automatic actions", objectName="strongText"))
        monitor_note = QLabel(
            "Turn off to monitor without sending mouse clicks or keys.",
            objectName="mutedText",
        )
        monitor_note.setWordWrap(True)
        text.addWidget(monitor_note)
        row.addLayout(text, 1)
        card.layout().addLayout(row)
        clip = self._height_clip(container, self.developer_enabled)
        layout.addWidget(clip)
        self.monitor_containers.append(clip)

    def _arrange_repeat_count_card(self, stacked):
        """Place the count field beside or below its radio label."""
        if getattr(self, "_repeat_options_stacked", None) == stacked:
            return
        self._repeat_options_stacked = stacked
        count_row = self.repeat_count_row
        outer_row = self.repeat_count_with_unit_row
        clicks_label = self.repeat_count_clicks_label
        for widget in (
            self.repeat_count_mode,
            self.repeat_count_field,
            clicks_label,
            self.repeat_count_option_card,
        ):
            count_row.removeWidget(widget)
            outer_row.removeWidget(widget)
        if stacked:
            self.repeat_count_mode.setText(self.REPEAT_COUNT_STACKED_TEXT)
            count_row.setContentsMargins(5, 2, 5, 5)
            count_row.setHorizontalSpacing(6)
            count_row.setVerticalSpacing(4)
            count_row.addWidget(self.repeat_count_mode, 0, 0, 1, 2)
            count_row.addWidget(self.repeat_count_field, 1, 0)
            count_row.addWidget(
                clicks_label,
                1,
                1,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
            count_row.setColumnStretch(0, 0)
            count_row.setColumnStretch(1, 1)
            outer_row.insertWidget(0, self.repeat_count_option_card)
        else:
            self.repeat_count_mode.setText(self.REPEAT_COUNT_TEXT)
            count_row.setContentsMargins(5, 0, 0, 0)
            count_row.setHorizontalSpacing(6)
            count_row.setVerticalSpacing(0)
            count_row.addWidget(self.repeat_count_mode, 0, 0)
            count_row.addWidget(self.repeat_count_field, 0, 1)
            count_row.setColumnStretch(0, 1)
            count_row.setColumnStretch(1, 0)
            outer_row.insertWidget(0, self.repeat_count_option_card)
            outer_row.insertWidget(
                1, clicks_label, 0, Qt.AlignmentFlag.AlignVCenter
            )
        count_row.invalidate()

    def _refresh_repeat_option_widths(self):
        """Match the repeat option cards to the styled radio label's width."""
        if not hasattr(self, "repeat_count_mode") or not hasattr(
            self, "repeat_count_clicks_label"
        ):
            return
        for widget in (
            self.repeat_count_mode,
            self.repeat_count_field,
            self.repeat_count_option_card,
            self.repeat_count_clicks_label,
            self.repeat_until_option_card,
        ):
            widget.ensurePolished()
        clicks_label = self.repeat_count_clicks_label
        clicks_label.setMinimumWidth(clicks_label.sizeHint().width())
        clicks_width = clicks_label.sizeHint().width()
        count_row = self.repeat_count_row
        field_width = self.repeat_count_field.minimumWidth()
        horizontal_spacing = count_row.horizontalSpacing()
        # Measure the single-line layout first so the visible text does not
        # affect the breakpoint decision.
        self.repeat_count_mode.setText(self.REPEAT_COUNT_TEXT)
        self.repeat_count_mode.ensurePolished()
        radio_width = max(
            self.repeat_count_mode.sizeHint().width(),
            self.repeat_count_mode.fontMetrics().horizontalAdvance(
                self.REPEAT_COUNT_TEXT
            )
            + 14
            + 10
            + 24,
        )
        horizontal_option_width = (
            radio_width
            + field_width
            + horizontal_spacing
            + 5
            + 2
        )
        horizontal_total = (
            horizontal_option_width
            + self.repeat_count_with_unit_row.spacing()
            + clicks_width
        )
        stacked = horizontal_total > self.REPEAT_OPTION_COMPACT_ROOM
        if stacked:
            self.repeat_count_mode.setText(self.REPEAT_COUNT_STACKED_TEXT)
            self.repeat_count_mode.ensurePolished()
            stacked_radio_width = max(
                self.repeat_count_mode.sizeHint().width(),
                max(
                    self.repeat_count_mode.fontMetrics().horizontalAdvance(line)
                    for line in self.REPEAT_COUNT_STACKED_TEXT.splitlines()
                )
                + 14
                + 10
                + 24,
            )
            repeat_option_width = (
                max(
                    stacked_radio_width,
                    field_width + horizontal_spacing + clicks_width,
                )
                + 5
                + 5
                + 2
            )
        else:
            repeat_option_width = horizontal_option_width
        self._arrange_repeat_count_card(stacked)
        self.repeat_count_option_card.setFixedWidth(repeat_option_width)
        self.repeat_until_option_card.setFixedWidth(repeat_option_width)
        self.repeat_count_option_card.updateGeometry()

    def _repeat_mode_changed(self, checked):
        self.repeat_count_field.setEnabled(True)

    def _repeat_switch_changed(self, count_mode):
        self.repeat_count_mode.setChecked(bool(count_mode))
        self.repeat_until_mode.setChecked(not bool(count_mode))

    def _update_repeat_option_cards(self, _checked=False):
        for card, selected in (
            (self.repeat_count_option_card, self.repeat_count_mode.isChecked()),
            (self.repeat_until_option_card, self.repeat_until_mode.isChecked()),
        ):
            card.setProperty("selected", selected)
            card.style().unpolish(card)
            card.style().polish(card)
            card.update()

    def _repeat_count_edited(self, _value):
        if not self.repeat_count_mode.isChecked():
            self.repeat_count_mode.setChecked(True)

    def _autoclicker_guide_height(self):
        return self._expanded_guide_height()

    def _update_random_interval_toggle_style(self, checked):
        self.random_interval_toggle.setProperty("selected", bool(checked))
        self.random_interval_toggle.style().unpolish(self.random_interval_toggle)
        self.random_interval_toggle.style().polish(self.random_interval_toggle)
        self.random_interval_toggle.update()

    def _set_random_interval_visibility(self, checked):
        """Expand or collapse the options card with its random range fields."""
        self._animate_card_content_visibility(
            self.random_range_container.parentWidget(),
            self.random_range_container,
            bool(checked),
            self._random_range_animation_map,
            self.random_interval_check.isChecked,
        )

    def _autoclicker_guide_animation_finished(self):
        if not self.autoclicker_guide_expanded:
            self.autoclicker_guide_scroll.hide()
            self.autoclicker_guide_scroll.setMinimumHeight(0)
            self.autoclicker_guide_scroll.setMaximumHeight(0)
        self._release_scroll_position(self._autoclicker_guide_scroll_pin)
        self._autoclicker_guide_scroll_pin = None

    def toggle_autoclicker_guide(self):
        self.autoclicker_guide_expanded = not self.autoclicker_guide_expanded
        self._release_scroll_position(self._autoclicker_guide_scroll_pin)
        self._autoclicker_guide_scroll_pin = self._pin_scroll_position(self.autoclicker_guide_card)
        self.autoclicker_guide_animation.stop()
        self.autoclicker_guide_scroll.show()
        if self.autoclicker_guide_expanded:
            self.autoclicker_guide_button.set_expanded(True)
            self.autoclicker_guide_scroll.setMinimumHeight(0)
            start, end = self.autoclicker_guide_scroll.height(), self._autoclicker_guide_height()
        else:
            self.autoclicker_guide_button.set_expanded(False)
            start, end = self.autoclicker_guide_scroll.height(), 0
        self.autoclicker_guide_min_animation.setStartValue(0)
        self.autoclicker_guide_min_animation.setEndValue(0)
        self.autoclicker_guide_max_animation.setStartValue(start)
        self.autoclicker_guide_max_animation.setEndValue(end)
        self.autoclicker_guide_animation.start()

    def _autoclick_interval_ms(self):
        if self.random_interval_check.isChecked():
            lower = self.random_min_field.value()
            upper = max(lower, self.random_max_field.value())
            return random.randint(lower, upper)
        hours, minutes, seconds, milliseconds = (field.value() for field in self.interval_fields)
        return max(1, (((hours * 60 + minutes) * 60 + seconds) * 1000) + milliseconds)

    def _apply_button_states(self, buttons, desired):
        """Apply enabled states without letting focus jump to a distant log.

        Disabling the focused button makes Qt advance focus to the next
        focusable widget, which can be a read-only Activity Log far below the
        fold and drag the page scroll area down with it. Enable the buttons
        that are becoming available first, then hand focus to one of them
        before disabling the focused button.
        """
        states = list(zip(buttons, (bool(enabled) for enabled in desired)))
        focused = self.focusWidget()
        for button, enabled in states:
            if enabled:
                button.setEnabled(True)
        for button, enabled in states:
            if enabled:
                continue
            if button is focused:
                fallback = next(
                    (
                        other for other, other_enabled in states
                        if other_enabled and other is not button
                    ),
                    None,
                )
                if fallback is not None:
                    fallback.setFocus(Qt.FocusReason.OtherFocusReason)
                else:
                    button.clearFocus()
            button.setEnabled(False)

    def start_autoclicker(self):
        if self.autoclicker_running:
            return
        if self.macro_recording:
            self.stop_macro_recording("Stopped for the autoclicker.")
        if self.macro_playing:
            self.stop_macro_playback(reason="Playback stopped for the autoclicker.")
        self.autoclicker_running = True
        self.autoclicker_focus_paused = False
        self.autoclick_count = 0
        self._update_status_badge()
        self._apply_button_states(
            (self.autoclick_start_button, self.autoclick_stop_button),
            (False, True),
        )
        mode = "clicking" if self.automatic else "monitor-only (no clicks sent)"
        self._autoclick_log_event(f"Started in {mode} mode.")
        self._autoclick_tick()

    def stop_autoclicker(self, reason=None):
        if not getattr(self, "autoclicker_running", False):
            return
        self.autoclicker_running = False
        self.autoclicker_focus_paused = False
        self.autoclick_timer.stop()
        self._update_status_badge()
        self._apply_button_states(
            (self.autoclick_start_button, self.autoclick_stop_button),
            (True, False),
        )
        if not isinstance(reason, str) or not reason:
            reason = f"Stopped after {self.autoclick_count} scheduled click(s)."
        self._autoclick_log_event(reason)

    def _autoclick_log_event(self, message):
        if not hasattr(self, "autoclick_log"):
            return
        stamp = time.strftime("%H:%M:%S")
        stamp_color = rta_theme.current_theme().muted
        self.autoclick_log.append(f"<span style='color:{stamp_color}'>[{stamp}]</span>  {html.escape(message)}")
        scrollbar = self.autoclick_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _autoclick_tick(self):
        if not self.autoclicker_running:
            return
        if rta_app_is_frontmost():
            # Never click RTA's own window. Wait until another app is focused
            # and then resume on the next tick without advancing the run.
            if not getattr(self, "autoclicker_focus_paused", False):
                self.autoclicker_focus_paused = True
                self._autoclick_log_event(
                    "Paused while RTA is in front; the autoclicker resumes when "
                    "you switch to another app."
                )
                self._update_status_badge()
            self.autoclick_timer.start(FOCUS_GUARD_POLL_MS)
            return
        if getattr(self, "autoclicker_focus_paused", False):
            self.autoclicker_focus_paused = False
            self._autoclick_log_event("Autoclicker resumed.")
            self._update_status_badge()
        if self.automatic:
            button = {"Left": "left", "Right": "right", "Middle": "middle"}[self.mouse_button_combo.currentText()]
            prior_pause = pyautogui.PAUSE
            try:
                pyautogui.PAUSE = 0
                try:
                    pyautogui.mouseDown(button=button, _pause=False)
                finally:
                    pyautogui.mouseUp(button=button, _pause=False)
            except Exception as exc:
                self.events.put(f"Autoclicker stopped: {exc}")
                self.stop_autoclicker(f"Stopped because a click failed: {exc}")
                return
            finally:
                pyautogui.PAUSE = prior_pause
        self.autoclick_count += 1
        if self.autoclick_count % 100 == 0:
            verb = "clicks sent" if self.automatic else "scheduled cycles monitored"
            self._autoclick_log_event(f"{self.autoclick_count} {verb}.")
        if self.repeat_count_mode.isChecked() and self.autoclick_count >= self.repeat_count_field.value():
            self.stop_autoclicker(f"Completed the configured run of {self.autoclick_count} clicks.")
            return
        delay = min(self._autoclick_interval_ms(), 2_147_483_647)
        self.autoclick_timer.start(delay)

    def _add_shortcut_sound_controls(self, layout):
        """Add optional, user-selected MP3 feedback controls to a developer card."""
        header_widget = QWidget()
        header_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        header = QHBoxLayout(header_widget)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        enabled = PillCheckBox()
        enabled.setAccessibleName("Activation SFX")
        enabled.setChecked(self.shortcut_sound_enabled)
        enabled.toggled.connect(
            lambda checked, source=enabled: self._shortcut_sound_enabled_changed(checked, source)
        )
        self.shortcut_sound_checks.append(enabled)
        header.addWidget(enabled)
        description = QVBoxLayout()
        description.setSpacing(2)
        description.addWidget(QLabel("Activation SFX", objectName="strongText"))
        sound_note = QLabel(
            "Play a sound when scanning starts or stops.", objectName="mutedText"
        )
        sound_note.setWordWrap(True)
        description.addWidget(sound_note)
        header.addLayout(description, 1)
        header_widget.setFixedHeight(max(44, header_widget.sizeHint().height()))
        layout.addWidget(header_widget, 0, Qt.AlignmentFlag.AlignTop)

        section = self._card(layout)
        section.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        section.layout().setSpacing(6)
        section.setVisible(self.shortcut_sound_enabled)
        options = QWidget()
        options.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        options_layout = QVBoxLayout(options)
        options_layout.setContentsMargins(0, 0, 0, 0)
        options_layout.setSpacing(6)

        def add_sound_row(title, path, choose_callback, preview_callback, reset_callback, label_list, preview_list):
            row = QHBoxLayout()
            row.setContentsMargins(54, 0, 0, 0)
            row.setSpacing(8)
            display_name = "Default" if path == self.default_shortcut_sound_path else Path(path).name if path else "None"
            sound_label = QLabel(f"{title} · {display_name}", objectName="strongText")
            sound_label.setMinimumWidth(0)
            sound_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            sound_label.setToolTip(path or f"Choose the sound used when scanning {title.lower()}.")
            row.addWidget(sound_label, 1)
            label_list.append(sound_label)

            choose_button = AnimatedButton("Choose MP3", objectName="soundChooseButton")
            choose_button.setFixedSize(112, 36)
            choose_button.clicked.connect(choose_callback)
            row.addWidget(choose_button)
            preview_button = AnimatedButton("Preview", objectName="soundCompactButton")
            preview_button.setFixedSize(76, 30)
            preview_button.setEnabled(bool(path and Path(path).is_file()))
            preview_button.clicked.connect(preview_callback)
            row.addWidget(preview_button)
            preview_list.append(preview_button)
            reset_button = AnimatedButton("↺", objectName="soundResetButton")
            reset_button.setFixedSize(36, 30)
            reset_button.setAccessibleName(f"Reset {title}")
            reset_button.setToolTip(f"Reset {title} to the default sound")
            reset_button.clicked.connect(reset_callback)
            row.addWidget(reset_button)
            options_layout.addLayout(row)

        add_sound_row(
            "Start SFX", self.shortcut_sound_path, self._choose_shortcut_sound,
            lambda: self._play_shortcut_sound(force=True), self._reset_shortcut_sound,
            self.shortcut_sound_labels, self.shortcut_sound_preview_buttons,
        )
        add_sound_row(
            "Stop SFX", self.stop_sound_path, self._choose_stop_sound,
            lambda: self._play_stop_sound(force=True), self._reset_stop_sound,
            self.stop_sound_path_labels, self.stop_sound_preview_buttons,
        )
        # Keep playback volume in its own inset strip so it reads as a separate
        # control from the two sound files above it.
        options_layout.addSpacing(6)
        volume_well = QFrame(objectName="soundVolumeWell")
        volume_well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        volume_well_layout = QHBoxLayout(volume_well)
        volume_well_layout.setContentsMargins(54, 4, 14, 4)
        volume_well_layout.setSpacing(14)
        volume_title = QLabel("SFX volume", objectName="mutedText")
        volume_title.setFixedWidth(76)
        volume_well_layout.addWidget(volume_title)
        self.sound_volume_value = QLabel(self._sound_volume_label(self.shortcut_sound_volume), objectName="mutedText")
        self.sound_volume_value.setFixedWidth(76)
        self.sound_volume_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.sound_volume_slider = VolumeLevelSlider(Qt.Orientation.Horizontal)
        self.sound_volume_slider.setRange(1, 6)
        self.sound_volume_slider.setSingleStep(1)
        self.sound_volume_slider.setPageStep(1)
        self.sound_volume_slider.setTracking(True)
        self.sound_volume_slider.setMinimumWidth(72)
        self.sound_volume_slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sound_volume_slider.setObjectName("soundVolumeSlider")
        self.sound_volume_slider.setAccessibleName("SFX volume")
        self.sound_volume_slider.setValue(self.shortcut_sound_volume)
        self.sound_volume_slider.valueChanged.connect(self._sound_volume_changed)
        self.sound_volume_sliders.append(self.sound_volume_slider)
        self.sound_volume_labels.append(self.sound_volume_value)
        volume_well_layout.addWidget(self.sound_volume_slider, 1)
        volume_well_layout.addWidget(self.sound_volume_value)
        options_layout.addWidget(volume_well)

        clip = self._height_clip(options, self.shortcut_sound_enabled)
        section.layout().addWidget(clip)
        self.sound_option_containers.append(clip)
        self.sound_option_sections[clip] = section
        enabled.toggled.connect(self._set_sound_options_visibility)

    def _set_sound_options_visibility(self, visible):
        # Open and close the whole SFX card, keeping its contents at natural
        # height so text never compresses or shifts during the transition.
        for container in self.sound_option_containers:
            section = self.sound_option_sections[container]
            self._animate_sound_section(section, container, bool(visible))
        QTimer.singleShot(0, self._refresh_active_page_layouts)

    def _animate_sound_section(self, section, content, visible):
        previous = self._sound_option_animations.pop(section, None)
        if previous is not None:
            previous.stop()
        if not visible and not section.isVisible():
            if not section.isHidden():
                # The card lives on a tab that is currently hidden. There is
                # no visible animation to run, so close it now; otherwise that
                # tab would still show the open SFX card when opened later.
                section.setVisible(False)
                section.setMinimumHeight(0)
                section.setMaximumHeight(16777215)
                section.setEnabled(False)
                section.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                content.setMinimumHeight(0)
                content.setMaximumHeight(16777215)
                self._refresh_widget_layouts(section)
            return
        section.setEnabled(True)
        section.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        margins = section.layout().contentsMargins()
        content_layout = content.layout()
        inner = (
            content_layout.itemAt(0).widget()
            if content_layout is not None and content_layout.count()
            else None
        )
        if inner is not None:
            content_layout.activate()
            natural_height = max(1, inner.sizeHint().height())
        else:
            natural_height = max(1, content.sizeHint().height())
        target = natural_height + margins.top() + margins.bottom()
        if not section.isVisible():
            content.setMinimumHeight(0)
            content.setMaximumHeight(16777215)
            content.show()
            section.setMinimumHeight(0)
            section.setMaximumHeight(1)
            section.show()
            start_height = 1
        else:
            start_height = max(1, section.height())
        if visible:
            content.setMinimumHeight(natural_height)
            content.setMaximumHeight(16777215)
        else:
            content.setMinimumHeight(max(1, content.height()))

        self._refresh_animated_layout(section)
        animation = QPropertyAnimation(section, b"maximumHeight", self)
        animation.setDuration(320)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.setStartValue(start_height)
        animation.setEndValue(max(1, target) if visible else 0)

        def finish():
            if self._sound_option_animations.get(section) is not animation:
                return
            self._sound_option_animations.pop(section, None)
            if visible and self.shortcut_sound_enabled:
                content.setMinimumHeight(0)
                content.setMaximumHeight(16777215)
                section.setMinimumHeight(0)
                section.setMaximumHeight(16777215)
                section.setEnabled(True)
                section.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
                section.show()
            else:
                # Keep the zero-height card in the layout so its surrounding
                # spacing disappears through the animation, not in a final jump.
                section.setMinimumHeight(0)
                section.setMaximumHeight(0)
                section.setEnabled(False)
                section.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                content.setMinimumHeight(0)
                content.setMaximumHeight(16777215)
            self._refresh_animated_layout(section)

        self._sound_option_animations[section] = animation
        animation.valueChanged.connect(
            lambda *_: self._refresh_animated_layout(section)
        )
        animation.finished.connect(finish)
        animation.start()

    def _animate_card_content_visibility(
        self, card, content, visible, animations, state_getter
    ):
        """Expand or collapse content so its containing card can reflow naturally."""
        previous = animations.pop(card, None)
        if previous is not None:
            previous.stop()
        elif content.isHidden() == (not visible):
            return

        if not card.isVisible():
            content.setVisible(visible)
            content.setMinimumHeight(0)
            content.setMaximumHeight(16777215)
            self._refresh_widget_layouts(card)
            return

        # Let the scroll area keep its natural anchor while the card grows.
        # Pinning the scrollbar on every range change made this card jump when
        # its maximum scroll value changed during the height animation.
        was_hidden = content.isHidden()
        start_height = 0 if was_hidden else max(0, content.height())
        content_layout = content.layout()
        inner_content = (
            content_layout.itemAt(0).widget()
            if content_layout is not None and content_layout.count()
            else None
        )
        if inner_content is not None:
            natural_height = max(0, inner_content.sizeHint().height())
            inner_content.setMinimumHeight(natural_height)
        else:
            natural_height = max(0, content.sizeHint().height())
        end_height = natural_height if visible else 0

        # Apply the collapsed height before showing the widget. Showing it
        # unrestricted for one event-loop frame makes the whole card jump.
        content.setMinimumHeight(0)
        content.setMaximumHeight(start_height)
        content.show()
        self._refresh_animated_layout(content)
        if start_height == end_height:
            content.setVisible(bool(state_getter()))
            content.setMaximumHeight(16777215)
            self._refresh_animated_layout(card)
            return

        animation = QPropertyAnimation(content, b"maximumHeight", self)
        animation.setDuration(320)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.setStartValue(start_height)
        animation.setEndValue(end_height)

        def finish():
            if animations.get(card) is not animation:
                return
            content.setVisible(bool(state_getter()))
            content.setMinimumHeight(0)
            content.setMaximumHeight(16777215)
            self._refresh_animated_layout(card)
            animations.pop(card, None)

        animation.finished.connect(finish)
        animation.valueChanged.connect(
            lambda *_: self._refresh_animated_layout(card)
        )
        animations[card] = animation
        animation.start()

    def _animate_content_fade(
        self, card, content, visible, animations, state_getter
    ):
        """Fade a full-size panel so rounded cards are never clipped mid-transition."""
        previous = animations.pop(content, None)
        if previous is not None:
            self._release_scroll_position(getattr(previous, "_scroll_pin", None))
            previous._scroll_pin = None
            previous.stop()
        elif content.isHidden() == (not visible):
            return

        if not card.isVisible():
            content.setVisible(bool(visible))
            content.setGraphicsEffect(None)
            self._refresh_widget_layouts(card)
            return

        scroll_pin = self._pin_scroll_position(card)
        was_hidden = content.isHidden()
        effect = content.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(content)
            content.setGraphicsEffect(effect)
            effect.setOpacity(0.0 if was_hidden else 1.0)
        start_opacity = effect.opacity()
        content.show()
        if visible:
            self._refresh_widget_layouts(card)
            end_opacity = 1.0
        else:
            end_opacity = 0.0

        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(240)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.setStartValue(start_opacity)
        animation.setEndValue(end_opacity)
        animation._scroll_pin = scroll_pin

        def finish():
            if animations.get(content) is not animation:
                return
            should_show = bool(state_getter())
            effect.setOpacity(1.0 if should_show else 0.0)
            content.setVisible(should_show)
            content.setGraphicsEffect(None)
            if not should_show:
                self._refresh_widget_layouts(card)
            self._release_scroll_position(animation._scroll_pin)
            animations.pop(content, None)

        animation.finished.connect(finish)
        animations[content] = animation
        animation.start()

    @staticmethod
    def _pin_scroll_position(widget):
        current = widget
        while current is not None and not isinstance(current, QScrollArea):
            current = current.parentWidget()
        if current is None:
            return None

        scrollbar = current.verticalScrollBar()
        start_value = scrollbar.value()
        resetting = False

        def keep_position(*_args):
            nonlocal resetting
            if resetting:
                return
            target = max(scrollbar.minimum(), min(start_value, scrollbar.maximum()))
            if scrollbar.value() != target:
                resetting = True
                scrollbar.setValue(target)
                resetting = False

        scrollbar.rangeChanged.connect(keep_position)
        scrollbar.valueChanged.connect(keep_position)
        return scrollbar, keep_position, start_value

    @staticmethod
    def _release_scroll_position(pin):
        if pin is None:
            return
        scrollbar, keep_position, start_value = pin
        try:
            scrollbar.rangeChanged.disconnect(keep_position)
            scrollbar.valueChanged.disconnect(keep_position)
        except (RuntimeError, TypeError):
            pass
        scrollbar.setValue(max(scrollbar.minimum(), min(start_value, scrollbar.maximum())))

    @staticmethod
    def _refresh_widget_layouts(widget):
        """Recalculate a changed panel and every containing card immediately."""
        current = widget
        while current is not None:
            current.updateGeometry()
            layout = current.layout()
            if layout is not None:
                layout.invalidate()
                layout.activate()
            current = current.parentWidget()

    def _refresh_animated_layout(self, widget):
        """Reflow ancestors now and deliver queued layout requests this frame.

        Scroll-area contents resize through posted layout events, so waiting
        for the next event-loop turn leaves the card and scroll range a frame
        behind the animated height.
        """
        self._refresh_widget_layouts(widget)
        if getattr(self, "_flushing_layout_requests", False):
            return
        self._flushing_layout_requests = True
        try:
            QCoreApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        finally:
            self._flushing_layout_requests = False

    def _reset_shortcut_sound(self):
        self.settings.remove("shortcut_sound_path")
        self.shortcut_sound_path = self.default_shortcut_sound_path
        for label in self.shortcut_sound_labels:
            label.setText("Enable SFX · Default")
            label.setToolTip("Bundled default activation sound")
        for button in self.shortcut_sound_preview_buttons:
            button.setEnabled(Path(self.shortcut_sound_path).is_file())

    def _choose_stop_sound(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Choose stop sound", self.stop_sound_path, "MP3 audio (*.mp3)")
        if not filename:
            return
        self.stop_sound_path = filename
        self.settings.setValue("stop_sound_path", filename)
        for label in self.stop_sound_path_labels:
            label.setText(f"Stop SFX · {Path(filename).name}")
        for button in self.stop_sound_preview_buttons:
            button.setEnabled(True)

    def _reset_stop_sound(self):
        self.settings.remove("stop_sound_path")
        self.stop_sound_path = self.default_shortcut_sound_path
        for label in self.stop_sound_path_labels:
            label.setText("Stop SFX · Default")
        for button in self.stop_sound_preview_buttons:
            button.setEnabled(Path(self.stop_sound_path).is_file())

    @staticmethod
    def _sound_volume_label(level):
        return SOUND_VOLUME_LABELS.get(int(level), "Medium")

    def _sound_volume_changed(self, level):
        self.shortcut_sound_volume = min(6, max(1, int(level)))
        self.settings.setValue("shortcut_sound_volume", self.shortcut_sound_volume)
        for slider in self.sound_volume_sliders:
            if slider.value() != self.shortcut_sound_volume:
                slider.blockSignals(True)
                slider.setValue(self.shortcut_sound_volume)
                slider.blockSignals(False)
        for label in self.sound_volume_labels:
            label.setText(self._sound_volume_label(self.shortcut_sound_volume))

    def _stop_sound_playback(self):
        playback = self._shortcut_sound_playback
        self._shortcut_sound_playback = None
        if playback is None:
            return
        for method_name in ("stop", "terminate", "kill"):
            method = getattr(playback, method_name, None)
            if not callable(method):
                continue
            try:
                method()
                break
            except Exception:
                continue

    def _warn_windows_volume_unavailable(self):
        if self._windows_volume_warning_shown:
            return
        self._windows_volume_warning_shown = True
        self.events.put(
            "Windows could not apply the saved SFX volume; playing at the system volume."
        )

    def _play_sound_file(self, path):
        self._stop_sound_playback()
        try:
            if sys.platform == "darwin":
                volume = MACOS_SOUND_VOLUME_LEVELS[self.shortcut_sound_volume]
                self._shortcut_sound_playback = subprocess.Popen(
                    ["/usr/bin/afplay", "-v", volume, str(path)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            elif sys.platform == "win32":
                volume = WINDOWS_SOUND_VOLUME_LEVELS[self.shortcut_sound_volume]
                try:
                    playback = _WindowsMciPlayback(path, volume)
                    self._shortcut_sound_playback = playback
                    if not playback.volume_applied:
                        self._warn_windows_volume_unavailable()
                except Exception:
                    from playsound3 import playsound
                    self._shortcut_sound_playback = playsound(path, block=False)
                    self._warn_windows_volume_unavailable()
            else:
                from playsound3 import playsound
                self._shortcut_sound_playback = playsound(path, block=False)
        except Exception as exc:
            self.events.put(f"Could not play sound: {exc}")

    def _play_stop_sound(self, force=False):
        if not force and not self.shortcut_sound_enabled:
            return
        if self.stop_sound_path and Path(self.stop_sound_path).is_file():
            self._play_sound_file(self.stop_sound_path)

    def _shortcut_sound_enabled_changed(self, enabled, source):
        self.shortcut_sound_enabled = bool(enabled)
        self.settings.setValue("shortcut_sound_enabled", self.shortcut_sound_enabled)
        self.settings.sync()
        for check in self.shortcut_sound_checks:
            if check is source or check.isChecked() == self.shortcut_sound_enabled:
                continue
            check.setCheckedSilently(self.shortcut_sound_enabled)

    def _choose_shortcut_sound(self):
        current = self.shortcut_sound_path
        filename, _ = QFileDialog.getOpenFileName(
            self, "Choose shortcut sound", current, "MP3 audio (*.mp3)"
        )
        if not filename:
            return
        self.shortcut_sound_path = filename
        self.settings.setValue("shortcut_sound_path", filename)
        display_name = Path(filename).name
        for label in self.shortcut_sound_labels:
            label.setText(f"Enable SFX · {display_name}")
            label.setToolTip(filename)
        for button in self.shortcut_sound_preview_buttons:
            button.setEnabled(True)

    def _play_shortcut_sound(self, force=False):
        if not force and not self.shortcut_sound_enabled:
            return
        if not self.shortcut_sound_path or not Path(self.shortcut_sound_path).is_file():
            fallback = Path(self.default_shortcut_sound_path)
            if fallback.is_file():
                self.shortcut_sound_path = str(fallback)
                self.settings.remove("shortcut_sound_path")
                for label in self.shortcut_sound_labels:
                    label.setText(f"Enable SFX · {fallback.name}")
                    label.setToolTip("Bundled default activation sound")
            else:
                self.events.put("The selected MP3 is missing, and the bundled default sound was not found. Choose another MP3.")
                return
        self._play_sound_file(self.shortcut_sound_path)

    def _add_tab_developer_controls(self, layout, include_monitor_options=False):
        """Add shared developer settings to a secondary feature tab."""
        card = self._card(layout)
        self.developer_control_cards.append(card)
        if self.active_tab_name in ("Autoclicker", "Macro Recorder"):
            self.secondary_developer_cards[self.active_tab_name] = card
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        developer_row = QHBoxLayout()
        toggle = PillCheckBox()
        toggle.setAccessibleName("Developer tools")
        toggle.setChecked(self.developer_enabled)
        toggle.toggled.connect(self._developer_tools_changed)
        self.developer_checks.append(toggle)
        developer_row.addWidget(toggle)
        description = QVBoxLayout()
        description.addWidget(QLabel("Developer tools", objectName="strongText"))
        developer_summary = QLabel(
            "Show Automatic actions, Restart, and Activity Log.", objectName="mutedText"
        )
        developer_summary.setWordWrap(True)
        description.addWidget(developer_summary)
        developer_row.addLayout(description, 1)
        card.layout().addLayout(developer_row)

        shortcut_container = QWidget()
        shortcut_row = QHBoxLayout(shortcut_container)
        shortcut_row.setContentsMargins(0, 0, 0, 0)
        shortcut_row.setSpacing(8)
        shortcut_text = QVBoxLayout()
        shortcut_text.addWidget(QLabel("Activation shortcut", objectName="strongText"))
        shortcut_note = QLabel(
            "Acts on the selected tab when its feature is available.",
            objectName="mutedText",
        )
        shortcut_note.setWordWrap(True)
        shortcut_text.addWidget(shortcut_note)
        shortcut_row.addLayout(shortcut_text, 1)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        value = QLabel("No shortcut saved", objectName="hotkeyValue")
        value.setMinimumWidth(100)
        value.setMaximumWidth(190)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.hotkey_values.append(value)
        controls.addWidget(value)
        record = AnimatedButton("Record", objectName="secondaryButton")
        record.setFixedWidth(100)
        record.clicked.connect(self.begin_hotkey_recording)
        self.record_hotkey_buttons.append(record)
        controls.addWidget(record)
        shortcut_row.addLayout(controls)
        self.shortcut_rows.append((shortcut_row, controls, toggle.width() + 8))
        card.layout().addWidget(shortcut_container)

        macro_play_record = None
        macro_play_value = None
        if self.active_tab_name != "Autoclicker":
            macro_play_container = QWidget()
            macro_play_row = QHBoxLayout(macro_play_container)
            macro_play_row.setContentsMargins(0, 0, 0, 0)
            macro_play_row.setSpacing(8)
            macro_play_text = QVBoxLayout()
            macro_play_text.addWidget(QLabel("Macro play shortcut", objectName="strongText"))
            macro_play_note = QLabel(
                "Toggles macro playback start and stop.", objectName="mutedText"
            )
            macro_play_note.setWordWrap(True)
            macro_play_text.addWidget(macro_play_note)
            macro_play_row.addLayout(macro_play_text, 1)
            macro_play_controls = QHBoxLayout()
            macro_play_controls.setSpacing(8)
            macro_play_value = QLabel("No shortcut saved", objectName="hotkeyValue")
            macro_play_value.setMinimumWidth(100)
            macro_play_value.setMaximumWidth(190)
            macro_play_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.macro_play_hotkey_values.append(macro_play_value)
            macro_play_controls.addWidget(macro_play_value)
            macro_play_record = AnimatedButton("Record", objectName="secondaryButton")
            macro_play_record.setFixedWidth(100)
            macro_play_record.clicked.connect(self.begin_macro_play_hotkey_recording)
            self.macro_play_record_buttons.append(macro_play_record)
            macro_play_controls.addWidget(macro_play_record)
            macro_play_row.addLayout(macro_play_controls)
            self.shortcut_rows.append((macro_play_row, macro_play_controls, toggle.width() + 8))
            card.layout().addWidget(macro_play_container)
        self._add_shortcut_sound_controls(card.layout())
        if include_monitor_options:
            self._add_tab_monitor_options(card.layout())

        if not self._hotkeys_supported():
            record.setEnabled(False)
            value.setText("Keyboard shortcut support unavailable")
            if macro_play_record is not None:
                macro_play_record.setEnabled(False)
                macro_play_value.setText("Keyboard shortcut support unavailable")

    def _watch_scroll_activity(self, scrollable):
        """Pause backdrop animation while a scrollable view is moving."""
        scrollable.verticalScrollBar().valueChanged.connect(
            lambda _value: self.background.pause_updates()
        )

    def _switch_page(self, page):
        """Collapse the current page upward, then expand the new page down."""
        phase = getattr(self, "_page_phase", None)
        if self.pages.currentWidget() is page:
            if phase == "collapse":
                # Clicking the tab that is currently collapsing cancels the
                # switch and rolls the same page back down.
                animation = getattr(self, "_page_animation", None)
                if animation is not None:
                    animation.stop()
                self._page_target = page
                self._start_page_expand(page, start_height=max(1, page.height()))
            return
        self._page_target = page
        if phase == "collapse":
            # Let the running collapse finish, then expand the newest tab.
            return
        if phase == "expand":
            animation = getattr(self, "_page_animation", None)
            if animation is not None:
                animation.stop()
            self._page_phase = None
        self._start_page_collapse()

    def _start_page_collapse(self):
        current = self.pages.currentWidget()
        if current is None:
            return
        self.background.pause_updates(420)
        current.setMinimumHeight(0)
        start_height = max(1, current.height())
        animation = QPropertyAnimation(current, b"maximumHeight", self)
        animation.setDuration(170)
        animation.setStartValue(start_height)
        animation.setEndValue(0)
        animation.setEasingCurve(QEasingCurve.Type.InCubic)
        animation.finished.connect(self._finish_page_collapse)
        self._page_animation = animation
        self._page_phase = "collapse"
        animation.start()

    def _finish_page_collapse(self):
        if getattr(self, "_page_phase", None) != "collapse":
            return
        previous = self.pages.currentWidget()
        target = getattr(self, "_page_target", None)
        if target is None or self.pages.indexOf(target) < 0:
            if previous is not None:
                previous.setMaximumHeight(16777215)
            self._page_animation = None
            self._page_phase = None
            return
        target.setMinimumHeight(0)
        target.setMaximumHeight(0)
        self.pages.setCurrentWidget(target)
        if previous is not None:
            previous.setMaximumHeight(16777215)
        self._refresh_widget_layouts(target)
        self._start_page_expand(target, start_height=0)

    def _start_page_expand(self, page, start_height=0):
        page.setMinimumHeight(0)
        page.setMaximumHeight(max(0, start_height))
        page.show()
        target_height = max(1, self.pages.height())
        animation = QPropertyAnimation(page, b"maximumHeight", self)
        animation.setDuration(240)
        animation.setStartValue(max(0, start_height))
        animation.setEndValue(target_height)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(self._finish_page_expand)
        self._page_animation = animation
        self._page_phase = "expand"
        animation.start()

    def _finish_page_expand(self):
        if getattr(self, "_page_phase", None) != "expand":
            return
        page = self.pages.currentWidget()
        if page is not None:
            page.setMinimumHeight(0)
            page.setMaximumHeight(16777215)
            self._refresh_widget_layouts(page)
        self._page_animation = None
        self._page_phase = None

    def _fade_header_subtitle(self, text):
        if self.main_header_subtitle is not None:
            self._fade_label_text(self.main_header_subtitle, text)

    def _card(self, parent_layout, heading=None):
        card = QFrame(objectName="card")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 13, 16, 13)
        card_layout.setSpacing(8)
        if heading:
            card_layout.addWidget(QLabel(heading, objectName="sectionTitle"))
        # QGraphicsDropShadowEffect offscreens every card on each repaint,
        # which made scrolling crawl; the violet border and gradient in the
        # card stylesheet supply the glow accent without that cost.
        parent_layout.addWidget(card)
        return card

    @staticmethod
    def _height_clip(content, visible=True):
        """Wrap natural-size content in a top-anchored area for height reveals."""
        clip = QWidget()
        clip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        clip_layout = QVBoxLayout(clip)
        clip_layout.setContentsMargins(0, 0, 0, 0)
        clip_layout.setSpacing(0)
        clip_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        clip_layout.addWidget(content, 0, Qt.AlignmentFlag.AlignTop)
        clip.setVisible(bool(visible))
        return clip

    def _apply_styles(self):
        self.setStyleSheet(rta_theme.stylesheet())

    def apply_theme(self, key):
        """Switch to a theme preset, persist it and crossfade to the new look."""
        overlay = None
        if self.isVisible() and rta_theme.normalize_key(key) != rta_theme.current_theme().key:
            overlay = self._hold_theme_snapshot()
        try:
            key = rta_theme.set_current_theme(key)
            if hasattr(self, "settings"):
                self.settings.setValue("theme", key)
            self._apply_styles()
            for logo in self.header_logos:
                logo._logo = rta_theme.themed_logo()
            for dialog in self.findChildren(InWindowDialog):
                dialog.apply_theme_styles()
            self._refresh_log_theme()
            for widget in self.findChildren(QWidget):
                widget.update()
            self.update()
        finally:
            if overlay is not None:
                overlay.release()

    def _hold_theme_snapshot(self):
        """Cover the window with its current frame while the theme restyles."""
        overlay = getattr(self, "_theme_transition", None)
        if overlay is None:
            overlay = ThemeTransitionOverlay(self)
            self._theme_transition = overlay
        overlay.hold(self.grab())
        return overlay

    def _refresh_log_theme(self):
        """Re-render the activity log so existing timestamps take the new colours."""
        log_box = getattr(self, "log_box", None)
        history = getattr(self, "log_history", None)
        if log_box is None or history is None:
            return
        scrollbar = log_box.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 2
        log_box.clear()
        for stamp, message in history.visible():
            log_box.append(self._log_html(stamp, message))
        if at_bottom:
            scrollbar = log_box.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    def show_theme_picker(self):
        previous_key = rta_theme.current_theme().key
        dialog = InWindowDialog(self)
        dialog.setWindowTitle("App theme")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(560)
        dialog.apply_theme_styles()
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        title = QLabel("App theme")
        title.setObjectName("promptTitle")
        layout.addWidget(title)
        detail = QLabel("Pick how RTA looks. Changes preview live; Cancel restores your previous theme.")
        detail.setObjectName("promptDetail")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        grid = QGridLayout()
        grid.setSpacing(10)
        buttons = {}

        def choose(key):
            self.apply_theme(key)
            for button_key, button in buttons.items():
                button.setChecked(button_key == rta_theme.current_theme().key)
                button.update()
            dialog.apply_theme_styles()
            dialog.update()

        for index, theme in enumerate(rta_theme.THEMES.values()):
            button = ThemeSwatchButton(theme)
            button.setChecked(theme.key == rta_theme.current_theme().key)
            button.clicked.connect(lambda _checked=False, k=theme.key: choose(k))
            grid.addWidget(button, index // 2, index % 2)
            buttons[theme.key] = button
        # Keep Apply reachable at the minimum window height, even on a resize.
        previews = QWidget()
        previews.setLayout(grid)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(previews)
        scroll.setStyleSheet('QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }')
        grid.setContentsMargins(0, 0, 0, 0)
        dialog.setFixedWidth(584)
        scroll.setMinimumHeight(210)
        scroll.setMaximumHeight(grid.sizeHint().height())
        layout.addWidget(scroll, 1)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)
        cancel = AnimatedButton("Cancel", objectName="secondaryButton")
        cancel.clicked.connect(dialog.reject)
        actions.addWidget(cancel)
        close = AnimatedButton("Apply", objectName="confirmButton")
        close.clicked.connect(dialog.accept)
        actions.addWidget(close)
        layout.addLayout(actions)
        result = QDialog.DialogCode.Rejected
        try:
            result = dialog.exec()
        finally:
            if result != QDialog.DialogCode.Accepted:
                self.apply_theme(previous_key)
            dialog.deleteLater()

    def _stabilize_header_clocks(self):
        """Give both header clocks a fixed width and tabular digits.

        The timers tick every 250 ms; proportional digits and auto-sized
        labels made the pill and the header items beside it shift a pixel
        every second, which read as constant jitter.
        """
        samples = (
            (self.uptime_labels, '↺ Scanning 88:88:88', 20),
            (self.session_uptime_labels, 'Up 88:88:88', 2),
        )
        for labels, sample, padding in samples:
            for clock in labels:
                clock.ensurePolished()
                font = clock.font()
                if hasattr(font, 'setFeature'):
                    font.setFeature(QFont.Tag('tnum'), 1)
                    clock.setFont(font)
                clock.setFixedWidth(clock.fontMetrics().horizontalAdvance(sample) + padding)

    def _expanded_guide_height(self):
        return max(140, min(460, self.height() - 360))

    def _guide_height(self):
        return self._expanded_guide_height()

    def _guide_animation_finished(self):
        if not self.guide_expanded:
            self.guide_scroll.hide()
            self.guide_scroll.setMinimumHeight(0)
            self.guide_scroll.setMaximumHeight(0)
        self._release_scroll_position(self._guide_scroll_pin)
        self._guide_scroll_pin = None

    def toggle_guide(self):
        self.guide_expanded = not self.guide_expanded
        self._release_scroll_position(self._guide_scroll_pin)
        self._guide_scroll_pin = self._pin_scroll_position(self.guide_card)
        self.guide_animation.stop()
        self.guide_scroll.show()
        if self.guide_expanded:
            self.guide_button.set_expanded(True)
            self.guide_scroll.setMinimumHeight(0)
            start, end = self.guide_scroll.height(), self._guide_height()
        else:
            self.guide_button.set_expanded(False)
            start, end = self.guide_scroll.height(), 0
        # Animate only the upper bound. Moving min and max together makes the
        # scroll area repeatedly renegotiate its layout while it is resizing.
        self.guide_min_animation.setStartValue(0)
        self.guide_min_animation.setEndValue(0)
        self.guide_max_animation.setStartValue(start)
        self.guide_max_animation.setEndValue(end)
        self.guide_animation.start()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.ActivationChange, QEvent.Type.WindowStateChange):
            # macOS can restore a window after Alt-Tab with stale child geometry;
            # recompute nested cards once the native activation/layout settles.
            QTimer.singleShot(0, self._refresh_active_page_layouts)
            QTimer.singleShot(80, self._refresh_active_page_layouts)

    def _refresh_active_page_layouts(self):
        page = getattr(self, "pages", None)
        page = page.currentWidget() if page is not None else None
        if page is not None:
            self._refresh_widget_layouts(page)
        for section in getattr(self, "sound_option_sections", {}).values():
            self._refresh_widget_layouts(section)

    def _arrange_macro_run_buttons(self, compact):
        """Keep the four Macro Recorder run buttons from overlapping."""
        layout = getattr(self, "macro_run_layout", None)
        if (
            layout is None
            or getattr(self, "_macro_run_compact", None) == compact
        ):
            return
        for button in self.macro_run_buttons:
            layout.removeWidget(button)
        for column in range(5):
            layout.setColumnStretch(column, 0)
        if compact:
            positions = ((0, 0), (0, 1), (1, 0), (1, 1))
            layout.setColumnStretch(2, 1)
        else:
            positions = ((0, 0), (0, 1), (0, 2), (0, 3))
            layout.setColumnStretch(4, 1)
        for button, (row, column) in zip(self.macro_run_buttons, positions):
            layout.addWidget(button, row, column)
        layout.invalidate()
        self._macro_run_compact = compact

    def _apply_responsive_layout(self):
        """Stack rows that no longer fit side by side at compact widths."""
        if hasattr(self, "autoclick_interval_row"):
            direction = (
                QBoxLayout.Direction.TopToBottom
                if self.width() < 720 else QBoxLayout.Direction.LeftToRight
            )
            for responsive_row in (
                self.autoclick_interval_row,
                self.autoclick_range_row,
                self.autoclick_mouse_row,
            ):
                responsive_row.setDirection(direction)
        options_layout = getattr(self, "autoclicker_options_layout", None)
        if options_layout is not None:
            options_direction = (
                QBoxLayout.Direction.TopToBottom
                if self.width() < self.AUTOCLICKER_OPTIONS_WIDE_MIN_WIDTH
                else QBoxLayout.Direction.LeftToRight
            )
            if options_layout.direction() != options_direction:
                options_layout.setDirection(options_direction)
        self._arrange_macro_run_buttons(
            self.width() < self.MACRO_RUN_WIDE_MIN_WIDTH
        )
        compact_window = self.width() < 720
        for logo in self.header_logos:
            logo.setVisible(not compact_window)
        for restart_slot in self.restart_slots:
            # A fixed 98 px placeholder would prevent the header from fitting
            # inside a 640 px window on platforms with wider title fonts.
            restart_slot.setVisible(not compact_window)
        for header_row, controls, header, status in self.header_layouts:
            # Keep status/restart beside the title at compact widths instead
            # of dropping the status badge onto a second row.
            header_row.setDirection(QBoxLayout.Direction.LeftToRight)
            header_row.setAlignment(controls, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for footer_row in self.footer_rows:
            footer_row.setDirection(
                QBoxLayout.Direction.TopToBottom if compact_window
                else QBoxLayout.Direction.LeftToRight
            )
        for shortcut_row, controls, indent in self.shortcut_rows:
            shortcut_row.setDirection(
                QBoxLayout.Direction.TopToBottom if compact_window
                else QBoxLayout.Direction.LeftToRight
            )
            shortcut_row.setContentsMargins(0 if compact_window else indent, 0, 0, 0)
            shortcut_row.setAlignment(
                controls,
                Qt.AlignmentFlag.AlignLeft if compact_window
                else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout()
        if getattr(self, "guide_expanded", False):
            target = self._guide_height()
            if self.guide_animation.state() == QParallelAnimationGroup.State.Running:
                self.guide_min_animation.setEndValue(0)
                self.guide_max_animation.setEndValue(target)
            else:
                self.guide_scroll.setMinimumHeight(0)
                self.guide_scroll.setMaximumHeight(target)
        if getattr(self, "autoclicker_guide_expanded", False):
            target = self._autoclicker_guide_height()
            if self.autoclicker_guide_animation.state() == QParallelAnimationGroup.State.Running:
                self.autoclicker_guide_min_animation.setEndValue(0)
                self.autoclicker_guide_max_animation.setEndValue(target)
            else:
                self.autoclicker_guide_scroll.setMinimumHeight(0)
                self.autoclicker_guide_scroll.setMaximumHeight(target)
        cover = getattr(self, '_page_cover', None)
        if cover is not None and cover.size() != self.pages.size():
            cover.hide()
            cover.deleteLater()
            self._page_cover = None
        for dialog in self.findChildren(InWindowDialog):
            if dialog.isVisible() and not dialog._closing:
                dialog._prepare_geometry()
                if dialog._backdrop is not None:
                    dialog._backdrop.setGeometry(self.rect())
                    dialog._backdrop.raise_()
                dialog.raise_()

    def _afk_mode_changed(self, checked):
        self.afk_mode = bool(checked)
        self.settings.setValue("afk_mode_enabled", self.afk_mode)
        self.assistant.set_afk_mode(self.afk_mode)

    def _automatic_changed(self, checked):
        self.automatic = bool(checked)
        for toggle in self.auto_checks:
            if toggle.isChecked() != self.automatic:
                toggle.setChecked(self.automatic)

    def _developer_tools_changed(self, checked):
        checked = bool(checked)
        if checked == self.developer_enabled:
            return
        self.developer_enabled = checked
        for toggle in self.developer_checks:
            if toggle.isChecked() != checked:
                toggle.setCheckedSilently(checked)
        self.settings.setValue("developer_tools_enabled", checked)

        for clip in self._developer_clips():
            self._set_developer_clip_visible(clip, checked)
        self._set_restart_buttons_visible(checked)

    def _developer_clips(self):
        clips = [self.automatic_clip, self.log_clip, *self.monitor_containers]
        for clip_name in ("autoclick_log_clip", "macro_log_clip"):
            clip = getattr(self, clip_name, None)
            if clip is not None:
                clips.append(clip)
        return clips

    def _set_developer_clip_visible(self, clip, visible):
        """Reveal or collapse a developer-only section with a height animation."""
        animations = self._developer_content_animations
        previous = animations.pop(clip, None)
        if previous is not None:
            previous.stop()
        parent = clip.parentWidget()
        layout = clip.layout()
        inner = layout.itemAt(0).widget() if layout is not None and layout.count() else None
        context_visible = (
            self.isVisible()
            and parent is not None
            and parent.isVisibleTo(self)
        )
        settled = (
            not clip.isHidden() and clip.maximumHeight() > 0
            if visible
            else clip.isHidden() or clip.maximumHeight() == 0
        )
        if not context_visible or (previous is None and settled):
            clip.setMinimumHeight(0)
            clip.setMaximumHeight(16777215)
            if inner is not None:
                inner.setMinimumHeight(0)
            clip.setVisible(bool(visible))
            clip.setEnabled(bool(visible))
            clip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not visible)
            self._refresh_widget_layouts(parent or clip)
            return

        clip.setEnabled(bool(visible))
        clip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not visible)
        was_hidden = clip.isHidden()
        start_height = 0 if was_hidden else max(0, clip.height())
        if inner is not None:
            natural_height = max(1, inner.sizeHint().height())
        else:
            natural_height = max(1, clip.sizeHint().height())

        # Measure the fully open layout, including stretch space on tall
        # windows, then constrain it back to the starting height before paint.
        clip.setMinimumHeight(0)
        clip.setMaximumHeight(16777215)
        clip.setVisible(True)
        if inner is not None:
            inner.setMinimumHeight(natural_height)
        self._refresh_animated_layout(clip)
        end_height = max(natural_height, clip.height()) if visible else 0
        clip.setMaximumHeight(start_height)
        self._refresh_animated_layout(clip)

        if start_height == end_height:
            finish_height = bool(end_height) and visible
            clip.setVisible(finish_height)
            clip.setMinimumHeight(0)
            clip.setMaximumHeight(16777215)
            if inner is not None:
                inner.setMinimumHeight(0)
            clip.setEnabled(finish_height)
            clip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not finish_height)
            self._refresh_animated_layout(parent or clip)
            return

        animation = QPropertyAnimation(clip, b"maximumHeight", self)
        animation.setDuration(320)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.setStartValue(start_height)
        animation.setEndValue(end_height)

        def finish():
            if animations.get(clip) is not animation:
                return
            animations.pop(clip, None)
            clip.setMinimumHeight(0)
            clip.setMaximumHeight(16777215 if visible else 0)
            if inner is not None:
                inner.setMinimumHeight(0)
            clip.setEnabled(bool(visible))
            clip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not visible)
            self._refresh_animated_layout(parent or clip)

        animation.finished.connect(finish)
        animation.valueChanged.connect(
            lambda *_: self._refresh_animated_layout(parent or clip)
        )
        animations[clip] = animation
        animation.start()

    def _set_restart_buttons_visible(self, visible):
        """Fade restart controls with the developer-tools transition."""
        visible = bool(visible)
        for button in self.restart_buttons:
            previous = self._restart_fade_animations.pop(button, None)
            if previous is not None:
                previous.stop()
            if not self.isVisible():
                button.setGraphicsEffect(None)
                button.setVisible(visible)
                continue
            if visible:
                if button.isVisible() and button.graphicsEffect() is None:
                    continue
                button.setVisible(True)
                effect = button.graphicsEffect()
                if not isinstance(effect, QGraphicsOpacityEffect):
                    effect = QGraphicsOpacityEffect(button)
                    button.setGraphicsEffect(effect)
                    effect.setOpacity(0.0)
                end_opacity = 1.0
            else:
                if not button.isVisible():
                    continue
                effect = button.graphicsEffect()
                if not isinstance(effect, QGraphicsOpacityEffect):
                    effect = QGraphicsOpacityEffect(button)
                    button.setGraphicsEffect(effect)
                    effect.setOpacity(1.0)
                end_opacity = 0.0
            animation = QPropertyAnimation(effect, b"opacity", self)
            animation.setDuration(220)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            animation.setStartValue(effect.opacity())
            animation.setEndValue(end_opacity)

            def finish(button=button, effect=effect, animation=animation, visible=visible):
                if self._restart_fade_animations.get(button) is not animation:
                    return
                self._restart_fade_animations.pop(button, None)
                effect.setOpacity(1.0 if visible else 0.0)
                button.setVisible(visible)
                button.setGraphicsEffect(None)

            animation.finished.connect(finish)
            self._restart_fade_animations[button] = animation
            animation.start()

    @staticmethod
    def _event_key_name(event):
        code = int(event.keyCode())
        special_keys = {
            53: "esc", 36: "enter", 48: "tab", 49: "space",
            71: "numlock",
            122: "f1", 120: "f2", 99: "f3", 118: "f4", 96: "f5",
            97: "f6", 98: "f7", 100: "f8", 101: "f9", 109: "f10",
            103: "f11", 111: "f12", 105: "f13", 107: "f14", 113: "f15",
        }
        if code in special_keys:
            return special_keys[code]
        for getter in (event.characters, event.charactersIgnoringModifiers):
            characters = getter()
            if characters:
                character = str(characters)[0]
                if character.isprintable() and not character.isspace():
                    return character.lower()
        return None

    @staticmethod
    def _event_modifiers(event):
        flags = int(event.modifierFlags())
        modifiers = []
        if flags & int(NSEventModifierFlagControl):
            modifiers.append("ctrl")
        if flags & int(NSEventModifierFlagOption):
            modifiers.append("alt")
        if flags & int(NSEventModifierFlagShift):
            modifiers.append("shift")
        if flags & int(NSEventModifierFlagCommand):
            modifiers.append("cmd")
        return modifiers

    @staticmethod
    def _hotkey_spec(parts):
        modifiers = [part for part in ("ctrl", "alt", "shift", "cmd") if part in parts]
        key = next((part for part in parts if part not in modifiers), None)
        if not modifiers or not key:
            return ""
        if key.isalnum() and len(key) == 1:
            key_token = key
        elif len(key) == 1:
            key_token = f"<sym:{ord(key)}>"
        else:
            key_token = f"<{key}>"
        return "+".join([*(f"<{modifier}>" for modifier in modifiers), key_token])

    @staticmethod
    def _hotkey_label(spec):
        if not spec:
            return "No shortcut saved"
        names = {
            "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift",
            "cmd": "Win" if sys.platform == "win32" else "⌘",
            "numlock": "Num Lock",
        }
        symbol_names = {"+": "Plus", "-": "Minus", "*": "Asterisk", "/": "Slash", ".": "Period", ",": "Comma", "=": "Equals", "'": "Quote", '"': "Double Quote", "\\": "Backslash", "[": "Left Bracket", "]": "Right Bracket", "{": "Left Brace", "}": "Right Brace", "|": "Pipe", "<": "Less Than", ">": "Greater Than"}
        parts = []
        for token in spec.split("+"):
            value = token.strip("<>").lower()
            if value.startswith("sym:"):
                try:
                    parts.append(symbol_names.get(chr(int(value.split(":", 1)[1])), chr(int(value.split(":", 1)[1]))))
                except (ValueError, OverflowError):
                    parts.append(value)
            else:
                parts.append(names.get(value, value.upper() if value.startswith("f") and value[1:].isdigit() else value.upper()))
        return " + ".join(parts)

    def _refresh_hotkey_display(self):
        for value in self.hotkey_values:
            value.setText(self._hotkey_label(self.saved_hotkey))
        for button in self.record_hotkey_buttons:
            button.setText("Record")
        for value in self.macro_play_hotkey_values:
            value.setText(self._hotkey_label(self.macro_play_hotkey))
        for button in self.macro_play_record_buttons:
            button.setText("Record")

    def _remove_hotkey_monitors(self):
        for monitor in self.hotkey_monitors:
            if NSEvent is not None and not hasattr(monitor, "stop"):
                try:
                    NSEvent.removeMonitor_(monitor)
                except Exception as exc:
                    self.events.put(f"Could not remove a keyboard monitor: {exc}")
            elif hasattr(monitor, "stop"):
                try:
                    monitor.stop()
                except Exception as exc:
                    self.events.put(f"Could not stop the keyboard listener: {exc}")
        self.hotkey_monitors = []

    @staticmethod
    def _hotkeys_supported():
        return NSEvent is not None or (
            sys.platform == "win32" and pynput_keyboard is not None
        )

    @staticmethod
    def _pynput_key_name(key):
        character = getattr(key, "char", None)
        if character and character.isprintable() and not character.isspace():
            return character.lower()
        name = str(getattr(key, "name", "") or "").lower()
        aliases = {
            "esc": "esc", "enter": "enter", "tab": "tab", "space": "space",
            "num_lock": "numlock", "backspace": "backspace", "delete": "delete",
            "insert": "insert", "home": "home", "end": "end", "page_up": "pageup",
            "page_down": "pagedown", "up": "up", "down": "down", "left": "left",
            "right": "right",
        }
        if name in aliases:
            return aliases[name]
        if name.startswith("f") and name[1:].isdigit():
            return name
        virtual_key = getattr(key, "vk", None)
        if virtual_key is not None:
            if 48 <= virtual_key <= 57 or 65 <= virtual_key <= 90:
                return chr(virtual_key).lower()
            punctuation = {
                186: ";", 187: "=", 188: ",", 189: "-", 190: ".", 191: "/",
                192: "`", 219: "[", 220: "\\", 221: "]", 222: "'",
            }
            if virtual_key in punctuation:
                return punctuation[virtual_key]
        return None

    def _install_windows_hotkey_listener(self, recording=False):
        if pynput_keyboard is None:
            self.hotkey_capture_failed.emit("Install the pynput package to enable Windows shortcuts.")
            return

        pressed_modifiers = set()
        pressed_keys = set()
        keyboard = pynput_keyboard

        def modifier_for(key):
            name = str(getattr(key, "name", "") or "").lower()
            if not name:
                name = str(key).replace("Key.", "").lower()
            if name.startswith("ctrl"):
                return "ctrl"
            if name.startswith("alt"):
                return "alt"
            if name.startswith("shift"):
                return "shift"
            if name in {"cmd", "cmd_l", "cmd_r", "win", "win_l", "win_r"}:
                return "cmd"
            return None

        def on_press(key):
            try:
                modifier = modifier_for(key)
                if modifier:
                    pressed_modifiers.add(modifier)
                    return
                name = self._pynput_key_name(key)
                if recording and name == "esc":
                    self.hotkey_cancelled.emit()
                    return
                if not name or not pressed_modifiers or name in pressed_keys:
                    return
                pressed_keys.add(name)
                ordered_modifiers = [
                    value for value in ("ctrl", "alt", "shift", "cmd")
                    if value in pressed_modifiers
                ]
                spec = self._hotkey_spec([*ordered_modifiers, name])
                if recording and spec:
                    self.hotkey_recorded.emit(spec)
                elif spec and spec == self.saved_hotkey:
                    self.activation_hotkey_pressed.emit()
                elif spec and spec == self.macro_play_hotkey:
                    self.macro_play_hotkey_pressed.emit()
            except Exception as exc:
                self.hotkey_capture_failed.emit(str(exc))

        def on_release(key):
            modifier = modifier_for(key)
            if modifier:
                pressed_modifiers.discard(modifier)
            else:
                name = self._pynput_key_name(key)
                if name:
                    pressed_keys.discard(name)

        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.daemon = True
        listener.start()
        self.hotkey_monitors.append(listener)

    def _install_hotkey_monitors(self, recording=False):
        self._remove_hotkey_monitors()
        if sys.platform == "win32":
            if recording or self.saved_hotkey or self.macro_play_hotkey:
                self._install_windows_hotkey_listener(recording)
            return
        if NSEvent is None or (
            not recording and not (self.saved_hotkey or self.macro_play_hotkey)
        ):
            return

        def handle(event):
            try:
                if event.isARepeat():
                    return
                key = self._event_key_name(event)
                if recording:
                    if key == "esc":
                        self.hotkey_cancelled.emit()
                        return
                    modifiers = self._event_modifiers(event)
                    if key and modifiers:
                        spec = self._hotkey_spec([*modifiers, key])
                        if spec:
                            self.hotkey_recorded.emit(spec)
                elif key:
                    spec = self._hotkey_spec([*self._event_modifiers(event), key])
                    if spec and spec == self.saved_hotkey:
                        self.activation_hotkey_pressed.emit()
                    elif spec and spec == self.macro_play_hotkey:
                        self.macro_play_hotkey_pressed.emit()
            except Exception as exc:
                self.hotkey_capture_failed.emit(str(exc))

        try:
            global_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                NSEventMaskKeyDown, handle
            )
            if global_monitor is not None:
                self.hotkey_monitors.append(global_monitor)
            local_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
                NSEventMaskKeyDown, lambda event: (handle(event), event)[1]
            )
            if local_monitor is not None:
                self.hotkey_monitors.append(local_monitor)
            if global_monitor is None or local_monitor is None:
                self._remove_hotkey_monitors()
                raise RuntimeError("macOS did not create the keyboard event monitor")
        except Exception as exc:
            self.hotkey_monitors = []
            self.hotkey_capture_failed.emit(str(exc))

    def _ensure_hotkey_input_monitoring(self, show_dialog=False):
        """Check Input Monitoring so the global shortcut does not fail silently."""
        if (
            sys.platform != "darwin"
            or not (self.saved_hotkey or self.macro_play_hotkey)
            or self.hotkey_recording
            or self.macro_play_hotkey_recording
        ):
            return True
        if macos_input_monitoring_state() == "granted":
            return True
        if request_macos_input_monitoring() == "granted":
            self.events.put(
                "Input Monitoring is granted; the activation shortcut now works while RTA is "
                "in the background."
            )
            return True
        if not self._hotkey_permission_notice_shown:
            self._hotkey_permission_notice_shown = True
            self.events.put(
                "The activation shortcut needs Input Monitoring permission. Enable Roblox Task "
                "Assistant in System Settings > Privacy & Security > Input Monitoring, then quit "
                "and reopen RTA."
            )
        if show_dialog and not self._hotkey_permission_dialog_shown:
            self._hotkey_permission_dialog_shown = True
            QTimer.singleShot(0, self.show_macos_permission_dialog)
        return False

    def _start_hotkey_listener(self):
        self._install_hotkey_monitors(recording=False)
        self._ensure_hotkey_input_monitoring()

    def begin_hotkey_recording(self):
        if not self._hotkeys_supported():
            return
        if self.hotkey_recording:
            self._cancel_hotkey_recording()
            return
        if self.macro_play_hotkey_recording:
            self._cancel_macro_play_hotkey_recording()
        self.hotkey_recording = True
        for value in self.hotkey_values:
            value.setText("Press modifier + key (Esc cancels)")
            modifier_help = (
                "Ctrl, Alt, Shift, or Windows" if sys.platform == "win32"
                else "Ctrl, Option, Shift, or Command"
            )
            value.setToolTip(f"Use {modifier_help} with a letter, number, symbol, or function key.")
        for button in self.record_hotkey_buttons:
            button.setText("Cancel")
        self._install_hotkey_monitors(recording=True)

    def _save_recorded_hotkey(self, value):
        if not (self.hotkey_recording or self.macro_play_hotkey_recording):
            return
        if self.macro_play_hotkey_recording:
            self._save_recorded_macro_play_hotkey(value)
            return
        self.hotkey_recording = False
        self._remove_hotkey_monitors()
        if value and value == self.macro_play_hotkey:
            self._refresh_hotkey_display()
            self.events.put(
                f"Activation shortcut was not saved: {self._hotkey_label(value)} "
                "is already the Macro play shortcut."
            )
            self._start_hotkey_listener()
            return
        self.saved_hotkey = value
        self.settings.setValue("activation_hotkey", value)
        self._refresh_hotkey_display()
        self.events.put(f"Activation shortcut saved: {self._hotkey_label(value)}.")
        self._start_hotkey_listener()
        self._ensure_hotkey_input_monitoring(show_dialog=True)

    def _cancel_hotkey_recording(self):
        if self.macro_play_hotkey_recording:
            self._cancel_macro_play_hotkey_recording()
            return
        self.hotkey_recording = False
        self._remove_hotkey_monitors()
        self._refresh_hotkey_display()
        self.events.put("Shortcut recording cancelled.")
        self._start_hotkey_listener()

    def begin_macro_play_hotkey_recording(self):
        if not self._hotkeys_supported():
            return
        if self.macro_play_hotkey_recording:
            self._cancel_macro_play_hotkey_recording()
            return
        if self.hotkey_recording:
            self._cancel_hotkey_recording()
        self.macro_play_hotkey_recording = True
        for value in self.macro_play_hotkey_values:
            value.setText("Press modifier + key (Esc cancels)")
            modifier_help = (
                "Ctrl, Alt, Shift, or Windows" if sys.platform == "win32"
                else "Ctrl, Option, Shift, or Command"
            )
            value.setToolTip(f"Use {modifier_help} with a letter, number, symbol, or function key.")
        for button in self.macro_play_record_buttons:
            button.setText("Cancel")
        self._install_hotkey_monitors(recording=True)

    def _save_recorded_macro_play_hotkey(self, value):
        if not self.macro_play_hotkey_recording:
            return
        self.macro_play_hotkey_recording = False
        self._remove_hotkey_monitors()
        if value and value == self.saved_hotkey:
            self._refresh_macro_play_hotkey_display()
            self.events.put(
                f"Macro play shortcut was not saved: {self._hotkey_label(value)} "
                "is already the activation shortcut."
            )
            self._start_hotkey_listener()
            return
        self.macro_play_hotkey = value
        self.settings.setValue("macro_play_hotkey", value)
        self._refresh_macro_play_hotkey_display()
        self.events.put(f"Macro play shortcut saved: {self._hotkey_label(value)}.")
        self._start_hotkey_listener()
        self._ensure_hotkey_input_monitoring(show_dialog=True)

    def _cancel_macro_play_hotkey_recording(self):
        self.macro_play_hotkey_recording = False
        self._remove_hotkey_monitors()
        self._refresh_macro_play_hotkey_display()
        self.events.put("Macro play shortcut recording cancelled.")
        self._start_hotkey_listener()

    def _refresh_macro_play_hotkey_display(self):
        for value in self.macro_play_hotkey_values:
            value.setText(self._hotkey_label(self.macro_play_hotkey))
        for button in self.macro_play_record_buttons:
            button.setText("Record")

    def _hotkey_recording_failed(self, error):
        was_recording = self.hotkey_recording
        was_macro_recording = self.macro_play_hotkey_recording
        self.hotkey_recording = False
        self.macro_play_hotkey_recording = False
        self._remove_hotkey_monitors()
        self._refresh_hotkey_display()
        self._refresh_macro_play_hotkey_display()
        failure_hint = "Check keyboard permissions" if sys.platform == "win32" else "Check Input Monitoring"
        for value in self.hotkey_values:
            value.setText(failure_hint)
            value.setToolTip(str(error))
        if sys.platform == "win32":
            self.events.put(f"Windows shortcut recording/monitor failed: {error}. Check that pynput is installed and the app is running in your desktop session.")
        else:
            self.events.put(f"Shortcut recording/monitor failed: {error}. Check macOS Input Monitoring permission.")
        if was_recording or was_macro_recording:
            self._start_hotkey_listener()


    def toggle_scanning_hotkey(self):
        if self.active_tab_name == "Autoclicker":
            if self.autoclicker_running:
                self.stop_autoclicker()
                self._shortcut_feedback("Autoclicker stopped.")
            else:
                self.start_autoclicker()
                self._shortcut_feedback("Autoclicker started.")
            return
        if self.active_tab_name == "Macro Recorder":
            if self.macro_recording:
                self.stop_macro_recording(via_hotkey=True)
            elif self.macro_playing:
                self.stop_macro_playback()
                self._shortcut_feedback(
                    "Macro playback stopped from the activation shortcut."
                )
            elif self.start_macro_recording(from_hotkey=True):
                self._shortcut_feedback(
                    "Macro recording started from the activation shortcut."
                )
            return
        if self.active_tab_name != "Job Assistant":
            return
        thread = self.assistant.thread
        if thread and thread.is_alive():
            if self.assistant.stop_event.is_set():
                self._shortcut_feedback("Scanning is already stopping.")
                QTimer.singleShot(120, self.toggle_scanning_hotkey)
            else:
                self.stop()
                self._shortcut_feedback("Scanning stopped from the activation shortcut.")
        else:
            self.start()
            self._shortcut_feedback("Scanning started from the activation shortcut.")

    def _shortcut_feedback(self, message):
        """Log shortcut actions and briefly draw attention without raising the window."""
        self.events.put(message)
        if sys.platform == "darwin" and NSApplication is not None:
            try:
                app = NSApplication.sharedApplication()
                request_id = app.requestUserAttention_(NSInformationalRequest)
                QTimer.singleShot(2200, lambda app=app, request_id=request_id: app.cancelUserAttentionRequest_(request_id))
            except Exception:
                QApplication.alert(self, 1800)
        else:
            QApplication.alert(self, 1800)
        sound_messages = {
            "Scanning started from the activation shortcut.",
            "Scanning stopped from the activation shortcut.",
            "Autoclicker started.",
            "Autoclicker stopped.",
            "Macro recording started from the activation shortcut.",
            "Macro recording stopped from the activation shortcut.",
            "Macro playback stopped from the activation shortcut.",
            "Macro playback started from the Macro play shortcut.",
            "Macro playback stopped from the Macro play shortcut.",
        }
        if message in sound_messages:
            stop_messages = {
                "Scanning stopped from the activation shortcut.",
                "Autoclicker stopped.",
                "Macro recording stopped from the activation shortcut.",
                "Macro playback stopped from the activation shortcut.",
                "Macro playback stopped from the Macro play shortcut.",
            }
            if message in stop_messages:
                self._play_stop_sound()
            else:
                self._play_shortcut_sound()

    def _set_status(self, text):
        self._scanner_status = text
        self._update_status_badge()
        self._apply_button_states(
            (self.start_button, self.stop_button),
            (text not in {"Running", "Stopping"}, text == "Running"),
        )

    def _fade_label_text(self, label, text, *, out_ms=90, in_ms=170):
        """Swap a label's text and fade it in place without moving the layout.

        Paint-level opacity keeps the glyphs and any pill background fixed,
        unlike an opacity effect which rasterises the widget into a pixmap and
        makes letters appear to shift while the fade runs.
        """
        if label.text() == text:
            return
        previous = getattr(label, "_text_fade", None)
        if previous is not None:
            previous.stop()
            previous.deleteLater()
            label._text_fade = None
        label.setText(text)
        if not hasattr(label, "_set_fade_alpha"):
            return
        start = label._fade_alpha if label._fade_alpha < 0.95 else 0.4
        animation = QPropertyAnimation(label, b"textAlpha", self)
        animation.setDuration(max(1, in_ms))
        animation.setStartValue(start)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        def finish():
            if getattr(label, "_text_fade", None) is animation:
                label._set_fade_alpha(1.0)
                label._text_fade = None

        animation.finished.connect(finish)
        label._text_fade = animation
        animation.start()

    def _set_active_tab(self, tab_name):
        """Highlight one tab button (or none); the page crossfade carries the switch."""
        for name, button in self.tab_buttons.items():
            active = name == tab_name
            desired = "activeTab" if active else "tabButton"
            if button.objectName() != desired:
                button.setObjectName(desired)
                button.style().unpolish(button)
                button.style().polish(button)
                if active and hasattr(button, "pulse"):
                    button.pulse()

    def _update_status_badge(self):
        if getattr(self, "macro_recording", False):
            text = "Recording"
        elif getattr(self, "macro_playing", False):
            if self._macro_countdown_remaining > 0:
                text = "Starting"
            elif getattr(self, "_macro_playback_paused_at", None) is not None:
                text = "Paused"
            else:
                text = "Playing"
        elif getattr(self, "autoclicker_running", False):
            text = "Running"
        else:
            text = self._scanner_status
        active = text in StatusBadge.ACTIVE_LABELS
        for badge in getattr(self, "status_badges", []):
            if hasattr(badge, "set_active"):
                badge.set_active(active)
            self._fade_label_text(badge, f"●  {text}", out_ms=70, in_ms=150)
        activity_icon = getattr(self, "activity_icon", None)
        if activity_icon is not None:
            activity_icon.set_active(active)

    def _scanner_is_active(self):
        thread = getattr(self.assistant, "thread", None)
        return bool(
            thread is not None
            and thread.is_alive()
            and not self.assistant.stop_event.is_set()
        )

    def _uptime_tab_name(self):
        tab = self.active_tab_name
        if tab not in self._program_active_seconds:
            tab = "Job Assistant"
        return tab

    def reset_uptime(self, tab_name=None):
        """Reset the active tab's header timer (or a named tab's)."""
        tab = tab_name or self._uptime_tab_name()
        if tab not in self._program_active_seconds:
            return
        self._program_active_seconds[tab] = 0.0
        self._refresh_uptime_labels()

    def _tick_uptime(self, now=None):
        now = time.monotonic() if now is None else now
        elapsed = max(0.0, now - self._uptime_last_sample)
        self._uptime_last_sample = now
        if self._scanner_is_active():
            self._program_active_seconds["Job Assistant"] += elapsed
        if getattr(self, "autoclicker_running", False):
            self._program_active_seconds["Autoclicker"] += elapsed
        if getattr(self, "macro_recording", False) or getattr(self, "macro_playing", False):
            self._program_active_seconds["Macro Recorder"] += elapsed
        self._refresh_uptime_labels(now)

    def _refresh_uptime_labels(self, now=None):
        now = time.monotonic() if now is None else now
        tab = self._uptime_tab_name()
        metric_names = {
            "Job Assistant": "Scanning",
            "Autoclicker": "Clicking",
            "Macro Recorder": "Active",
        }
        tooltips = {
            "Job Assistant": (
                "Total time task scanning has been running this session. Click to reset."
            ),
            "Autoclicker": (
                "Total time the autoclicker has been running this session. Click to reset."
            ),
            "Macro Recorder": (
                "Total time recording or playing macros this session. Click to reset."
            ),
        }
        session = uptime_clock_text(now - self._session_started_at)
        active = uptime_clock_text(self._program_active_seconds[tab])
        active_text = f"{metric_names[tab]} {active}"
        session_text = f"Up {session}"
        for label in getattr(self, "uptime_labels", []):
            label.setText(active_text)
            label.setToolTip(tooltips[tab])
        for label in getattr(self, "session_uptime_labels", []):
            label.setText(session_text)

    def _log_html(self, stamp, message):
        return (
            f"<span style='color:{rta_theme.current_theme().log_stamp}'>{stamp}</span>  "
            f"{html.escape(message)}"
        )

    def append_log(self, stamp, message):
        """Record one message and show it, keeping the whole session readable."""
        self.log_history.append(stamp, message)
        self.log_box.append(self._log_html(stamp, message))
        self.log_more_button.setEnabled(self.log_history.can_load_more())

    def _top_visible_entry(self):
        """Return the index of the history entry at the top of the visible area.

        The log is rebuilt from history whenever more entries are shown, so the
        view must be re-anchored on the line the reader was looking at rather
        than on a scrollbar pixel value, which changes with the document length.
        """
        block = self.log_box.cursorForPosition(QPoint(0, 0)).block()
        return max(0, min(block.blockNumber(), len(self.log_history.visible()) - 1))

    def _restore_top_entry(self, index):
        """Scroll so the entry at index sits at the top of the viewport."""
        entries = self.log_history.visible()
        if not entries:
            return
        index = max(0, min(index, len(entries) - 1))
        scrollbar = self.log_box.verticalScrollBar()
        block = self.log_box.document().findBlockByNumber(index)
        while not block.isValid() and index > 0:
            index -= 1
            block = self.log_box.document().findBlockByNumber(index)
        if not block.isValid():
            scrollbar.setValue(0)
            return
        layout = self.log_box.document().documentLayout()
        # A scrollbar value of exactly the block's top still leaves the previous
        # line's bottom edge in view, so start just past it.
        target = int(layout.blockBoundingRect(block).top()) + 1
        for _attempt in range(4):
            scrollbar.setValue(max(0, min(target, scrollbar.maximum())))
            first = self.log_box.cursorForPosition(QPoint(0, 0)).block().blockNumber()
            if first == index:
                return
            target += 1 if first < index else -1

    def load_earlier_log(self):
        """Widen the visible window and keep the reader where they were."""
        if not self.log_history.can_load_more():
            return
        scrollbar = self.log_box.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 2
        before = len(self.log_history.visible())
        top_index = self._top_visible_entry()
        self.log_history.load_more()
        self.log_box.document().setMaximumBlockCount(self.log_history.limit)
        self.log_box.clear()
        for stamp, message in self.log_history.visible():
            self.log_box.append(self._log_html(stamp, message))
        if at_bottom:
            scrollbar = self.log_box.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
        else:
            # The same line is now further down the document because older
            # entries were prepended; keep it under the reader's eyes.
            added = len(self.log_history.visible()) - before
            self._restore_top_entry(top_index + max(0, added))
        self.log_more_button.setEnabled(self.log_history.can_load_more())

    def _drain_events(self):
        try:
            while True:
                message = self.events.get_nowait()
                stamp = time.strftime("[%H:%M:%S]")
                self.append_log(stamp, message)
                self._fade_label_text(self.current_label, message, out_ms=80, in_ms=160)
                self.current_label.setToolTip(message)
                if message.startswith("Tesseract was not found") and not self.tesseract_install_prompted:
                    self.tesseract_install_prompted = True
                    install_command = "brew install tesseract" if sys.platform == "darwin" else "winget install --id UB-Mannheim.TesseractOCR --exact"
                    answer = ask_app_confirmation(
                        self,
                        "Tesseract OCR is needed",
                        "RTA needs Tesseract for its focused screen checks.\n\n"
                        f"Install it now? This opens a visible {('Terminal' if sys.platform == 'darwin' else 'command')} window to run:\n{install_command}\n\n"
                        "You can review or cancel the install there. Reopen RTA after it finishes.",
                        "Install",
                    )
                    if answer:
                        self.assistant.stop()
                        opened, detail = open_tesseract_installer()
                        self.events.put(detail)
                        if not opened:
                            show_app_alert(self, "Install Tesseract", detail)
                if (
                    message.startswith(WINDOWS_UIPI_MESSAGE_PREFIX)
                    and not self.windows_uipi_prompted
                ):
                    self.windows_uipi_prompted = True
                    answer = ask_app_confirmation(
                        self,
                        "Windows blocks clicks and E",
                        "Roblox is running as administrator while RTA is not. "
                        "Windows silently blocks RTA's clicks and E key when the "
                        "two run at different privilege levels.\n\n"
                        "Restart RTA as administrator to match Roblox? Windows will "
                        "ask for permission. Alternatively, close Roblox and reopen "
                        "it without administrator rights.",
                        "Restart as administrator",
                        "Not now",
                    )
                    if answer:
                        self.restart_as_administrator()
                alive = bool(self.assistant.thread and self.assistant.thread.is_alive())
                if message == "Stopped.":
                    self._set_status("Stopped")
                elif alive and self.assistant.stop_event.is_set():
                    self._set_status("Stopping")
                else:
                    self._set_status("Running" if alive else "Stopped")
        except queue.Empty:
            pass
        self._update_macro_status()

    def start(self):
        if self.macro_recording:
            self.stop_macro_recording("Stopped for task scanning.")
        if self.macro_playing:
            self.stop_macro_playback(reason="Playback stopped for task scanning.")
        self.assistant.start()
        self._set_status("Running")
        if not self.automatic:
            self.events.put("Monitor-only mode: no clicks or key presses will be sent.")

    def stop(self):
        self.assistant.stop()
        self._set_status("Stopping" if self.assistant.thread and self.assistant.thread.is_alive() else "Stopped")

    RESTART_SCANNER_GRACE_SECONDS = 1.0

    def restart(self):
        self.stop_macro_recording()
        self.stop_macro_playback()
        self.stop_autoclicker()
        self.assistant.stop()
        self._remove_hotkey_monitors()
        self._set_status("Restarting")
        self.current_label.setText("Stopping the scanner before restart…")
        for restart_button in self.restart_buttons:
            restart_button.setEnabled(False)
        self._restart_started = time.monotonic()
        self.restart_timer = QTimer(self)
        self.restart_timer.timeout.connect(self._finish_restart)
        self.restart_timer.start(100)

    def _finish_restart(self):
        thread = self.assistant.thread
        # A scan cycle can chain several OCR calls, so waiting for the thread
        # to exit on its own can leave Restart stuck for a long time. Give it
        # a short grace period (enough to release a held E key) and relaunch
        # even if an OCR request is still in flight; process replacement ends
        # the daemon scanner thread.
        grace_elapsed = (
            time.monotonic() - getattr(self, "_restart_started", 0.0)
            >= self.RESTART_SCANNER_GRACE_SECONDS
        )
        if thread and thread.is_alive() and not grace_elapsed:
            return
        self.restart_timer.stop()
        pending_update = str(self.settings.value("pending_update_archive", "") or "")
        if pending_update and Path(pending_update).is_file():
            # The normal close path installs the downloaded update first.
            self.close()
            return
        if sys.platform == "darwin" and getattr(sys, "frozen", False):
            if relaunch_app():
                QApplication.quit()
                return
        os.execv(sys.executable, [sys.executable, *sys.argv])

    def restart_as_administrator(self):
        """Relaunch elevated on Windows so UIPI allows clicks and E to Roblox."""
        if sys.platform != "win32":
            return False
        ok, detail = windows_restart_as_administrator()
        if not ok:
            show_app_alert(
                self,
                "Restart as administrator",
                detail + "\n\nClose RTA, right-click its shortcut, and choose "
                "Run as administrator.",
            )
            return False
        self._restarting_for_elevation = True
        self.close()
        return True

    def closeEvent(self, event):
        self._stop_sound_playback()
        self.stop_macro_recording()
        self.stop_macro_playback()
        self.stop_autoclicker()
        self.assistant.stop()
        if getattr(self, "activity_icon", None) is not None:
            self.activity_icon.stop()
        self._remove_hotkey_monitors()
        thread = self.assistant.thread
        if thread and thread.is_alive():
            thread.join(timeout=0.8)
        pending_update = str(self.settings.value("pending_update_archive", "") or "")
        if (
            pending_update
            and Path(pending_update).is_file()
            and not self._restarting_for_elevation
        ):
            if schedule_install_and_restart(pending_update):
                self.settings.remove("pending_update_archive")
        event.accept()


FROZEN_OCR_SMOKE_ARG = "--rta-frozen-ocr-smoke"


def _write_diagnostic(message: str):
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(message + "\n")
        stream.flush()
    except Exception:
        pass


def run_private_diagnostic(argv) -> int | None:
    """Handle private startup diagnostics before creating QApplication."""
    if FROZEN_OCR_SMOKE_ARG not in list(argv):
        return None
    try:
        from rta_ocr import run_frozen_windows_ocr_smoke

        exit_code, detail = run_frozen_windows_ocr_smoke()
    except Exception as exc:
        exit_code = 11
        detail = f"Windows OCR smoke check could not run: {exc}"
    _write_diagnostic(
        f"RTA frozen OCR smoke check {'passed' if exit_code == 0 else 'failed'} "
        f"(code {exit_code}): {detail}"
    )
    return exit_code


def main():
    diagnostic_code = run_private_diagnostic(sys.argv[1:])
    if diagnostic_code is not None:
        return diagnostic_code
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    rta_theme.set_current_theme(
        QSettings("RobloxTaskAssistant", "RobloxTaskAssistant").value(
            "theme", rta_theme.DEFAULT_THEME_KEY
        )
    )

    splash = BootSplash()
    splash.show()
    splash.raise_()
    update_signals = UpdateCheckSignals()
    startup_state = {"window": None}
    update_settings = QSettings("RobloxTaskAssistant", "RobloxTaskAssistant")
    saved_update_preference = update_settings.value("automatic_updates_enabled", None)
    if isinstance(saved_update_preference, str):
        saved_update_preference = saved_update_preference.strip().lower() in {"1", "true", "yes", "on"}
    update_preference_missing = saved_update_preference is None

    def start_update_check():
        window = startup_state["window"]
        if window:
            window.events.put("Checking for updates…")
        threading.Thread(
            target=lambda: update_signals.finished.emit(latest_repository_version()),
            name="RTA-update-check", daemon=True,
        ).start()

    def update_check_finished(update_info):
        window = startup_state["window"]
        if not window or not window.isVisible():
            return
        if update_info and update_info.get("error"):
            window.events.put(update_info["error"])
            if update_info.get("manual_update"):
                if ask_app_confirmation(
                    window, "Manual update needed",
                    update_info["error"]
                    + "\n\nOpen Releases will redirect you to GitHub in your web browser.",
                    "Open Releases", "Close",
                ):
                    QDesktopServices.openUrl(QUrl(f"{GITHUB_REPOSITORY_URL}/releases"))
        elif update_info:
            QTimer.singleShot(250, lambda: window.show_update_notice(update_info))
        else:
            window.events.put("Update check complete; RTA is up to date.")

    update_signals.finished.connect(update_check_finished)

    def initialize_main_window():
        window = None
        skip_permission_prompt = False
        splash.set_stage("Checking screen capture", 0.22)
        try:
            capture_screen()
        except Exception as exc:
            splash.close()
            splash._timer.stop()
            # Show the main window first so the failure notice can use the
            # same in-window app dialog as every other popup, instead of a
            # separate system-style window before the UI exists.
            window = TaskAssistantWindow()
            startup_state["window"] = window
            window.resize(1100, 900)
            window.show()
            if (sys.platform == "darwin" and getattr(sys, "frozen", False)
                    and macos_screen_recording_granted() is False):
                result = show_macos_screen_capture_failure(exc, parent=window)
                if result == QDialog.DialogCode.Accepted:
                    # Restart/Repair already relaunched a fresh copy.
                    app.exit(1)
                    return
                # Closed: dismiss only the popup and keep the app running
                # behind it. Scanning stays unavailable until Screen
                # Recording is granted, and the permissions prompt below
                # should not immediately nag again for the same thing.
                skip_permission_prompt = True
            else:
                show_app_alert(
                    window, "Screen capture unavailable",
                    (("Check that Windows is not showing a secure desktop and that screen capture is available.\n\n"
                      if sys.platform == "win32" else
                      macos_screen_permission_help() + "\n\n") + str(exc)),
                )
                app.exit(1)
                return

        if window is None:
            splash.set_stage("Loading interface", 0.42)
            window = TaskAssistantWindow(startup_progress=splash.set_stage)
            startup_state["window"] = window
            splash.set_stage("Finishing startup", 0.95)

        def finish_startup():
            splash._timer.stop()
            splash.set_ready()
            window.show()
            splash.close()
            if (sys.platform == "darwin" and getattr(sys, "frozen", False)
                    and not skip_permission_prompt):
                window.maybe_prompt_macos_permissions()
                if window._relaunching_for_permission_repair:
                    app.exit(0)
                    return
            if not getattr(sys, "frozen", False):
                return
            if update_preference_missing:
                enabled = ask_app_confirmation(
                    window,
                    "Enable automatic updates?",
                    "RTA checks on startup. Change this anytime in Updates.",
                    "Enable",
                    "Not now",
                )
                update_settings.setValue("automatic_updates_enabled", enabled)
                if not enabled:
                    window.events.put("Automatic updates are off. Use Releases at the bottom to update manually.")
                    return
                start_update_check()
            elif saved_update_preference:
                start_update_check()
            else:
                window.events.put("Automatic updates are off. Use Releases at the bottom to update manually.")

        remaining = max(0, 1400 - int((time.monotonic() - splash._started) * 1000))
        QTimer.singleShot(remaining, finish_startup)

    QTimer.singleShot(70, initialize_main_window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
