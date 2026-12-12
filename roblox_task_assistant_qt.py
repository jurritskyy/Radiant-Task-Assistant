#!/usr/bin/env python3
"""Qt interface for Radiant Task Assistant. Scanner behavior lives in the existing module."""
from __future__ import annotations

import os
import random
import html
import ctypes
import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pyautogui
try:
    from AppKit import (
        NSEvent, NSEventMaskKeyDown, NSEventModifierFlagCommand,
        NSEventModifierFlagControl, NSEventModifierFlagOption, NSEventModifierFlagShift,
        NSApplication, NSInformationalRequest,
    )
except ImportError:
    NSEvent = None
    NSEventMaskKeyDown = 0
    NSEventModifierFlagCommand = 0
    NSEventModifierFlagControl = 0
    NSEventModifierFlagOption = 0
    NSEventModifierFlagShift = 0
    NSApplication = None
    NSInformationalRequest = 0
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
        from pynput import keyboard as pynput_keyboard
    except ImportError:
        pynput_keyboard = None
else:
    pynput_keyboard = None
from PySide6.QtCore import (
    Qt, QEvent, QTimer, QPropertyAnimation, QParallelAnimationGroup, QEasingCurve, Property,
    QSettings, Signal, QObject, QUrl,
)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QAbstractSpinBox, QBoxLayout, QCheckBox, QDialog, QFileDialog, QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QLayout,
    QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QScrollArea,
    QStackedLayout, QStackedWidget, QTextBrowser, QTextEdit, QVBoxLayout, QWidget, QSizePolicy,
    QSpinBox, QComboBox, QRadioButton, QButtonGroup, QSlider, QStyle, QStyleOptionSlider,
)
from PySide6.QtCore import QRectF

from roblox_task_assistant import (
    APP_NAME, APP_VERSION, MACOS_BUNDLE_ID, TaskAssistant, capture_screen,
    macos_accessibility_granted, macos_screen_permission_help,
)
from auto_updater import download_latest_update, schedule_install_and_restart

GITHUB_REPOSITORY = "jurritskyy/Roblox-Task-Assistant"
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
    """Download the latest platform package if a newer private release exists."""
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
    """Explain a missing Screen Recording grant and offer a stale-record repair."""
    status = macos_permission_snapshot()
    settings = QSettings("RobloxTaskAssistant", "RobloxTaskAssistant")
    dialog = QDialog(parent)
    dialog.setWindowTitle("Screen Recording permission needed")
    dialog.setObjectName("updatePrompt")
    dialog.setFixedWidth(470)
    dialog.setStyleSheet("""
        QDialog#updatePrompt { background: #21172F; }
        QLabel { color: #F3ECFA; background: transparent; }
        QLabel#promptTitle { color: #F4ECFC; font-size: 16px; font-weight: 700; }
        QLabel#promptDetail { color: #B6A6C9; font-size: 11px; }
        QPushButton { color: #F2EAF8; border: 0; border-radius: 12px; padding: 8px 12px; font-weight: 700; background: rgba(67, 48, 82, 220); }
        QPushButton:hover { background: #63417E; }
        QPushButton#enableUpdates { background: #8B5CF6; }
        QPushButton#enableUpdates:hover { background: #9B70FF; }
        QPushButton#textAction { color: #C4B5FD; background: transparent; }
    """)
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
    close_button = QPushButton("Close")
    open_button = QPushButton("Open Settings")
    open_button.setObjectName("enableUpdates")
    restart_button = None
    repair_button = None
    if getattr(sys, "frozen", False):
        restart_button = QPushButton("Restart RTA")
        restart_button.setObjectName("textAction")
        restart_button.setToolTip("Quit and reopen RTA so macOS applies a new Screen Recording grant")
        repair_button = QPushButton("Repair")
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
            QMessageBox.information(
                dialog, "Open System Settings",
                "Open System Settings > Privacy & Security > Screen & System Audio Recording manually.",
            )

    def restart():
        if relaunch_app():
            dialog.accept()
            QApplication.quit()
            return
        QMessageBox.information(
            dialog, "Restart RTA",
            "Quit RTA and reopen it from Applications so macOS applies the permission change.",
        )

    def repair():
        reply = QMessageBox.warning(
            dialog,
            "Reset RTA's Screen Recording permission?",
            "Repair removes RTA's macOS Screen Recording record. You will need to enable it again "
            "after RTA reopens.\n\nOnly continue if the toggle already looks enabled but RTA still "
            "cannot read the screen. If you just enabled it, choose Restart RTA instead.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        errors = reset_macos_permissions(["ScreenCapture"])
        if errors:
            QMessageBox.warning(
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
        QMessageBox.information(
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
    dialog.exec()


class UpdateCheckSignals(QObject):
    finished = Signal(object)


class VolumeLevelSlider(QSlider):
    """Six-stop slider with visible track markers and direct-click selection."""
    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)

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
        option, _groove, _left, _span = self._track_geometry()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for value in range(self.minimum(), self.maximum() + 1):
            option.sliderPosition = value
            option.sliderValue = value
            handle = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, option,
                QStyle.SubControl.SC_SliderHandle, self,
            )
            x, y = handle.center().x(), handle.center().y()
            painter.setBrush(QColor("#F5ECFF" if value == self.value() else "#9B7DB1"))
            painter.drawEllipse(QRectF(x - 2.0, y - 2.0, 4.0, 4.0))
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

    def eventFilter(self, watched, event):
        if watched is self.lineEdit():
            if event.type() == QEvent.Type.MouseMove:
                hover = -1
                if event.position().x() >= self.width() - 36:
                    hover = 0 if event.position().y() < self.height() / 2 else 1
                if hover != self._arrow_hover:
                    self._arrow_hover = hover
                    self.update()
            elif event.type() == QEvent.Type.Leave:
                self._arrow_hover = -1
                self.update()
            elif event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                if event.position().x() >= self.width() - 36:
                    self.setFocus(Qt.FocusReason.MouseFocusReason)
                    self._arrow_pressed = 0 if event.position().y() < self.height() / 2 else 1
                    self.stepBy(1 if self._arrow_pressed == 0 else -1)
                    self.update()
                    return True
            elif event.type() == QEvent.Type.MouseButtonRelease and self._arrow_pressed >= 0:
                self._arrow_pressed = -1
                self.update()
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
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self._arrow_pressed >= 0:
            self._arrow_pressed = -1
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        hover = -1
        if event.position().x() >= self.width() - 36:
            hover = 0 if event.position().y() < self.height() / 2 else 1
        if hover != self._arrow_hover:
            self._arrow_hover = hover
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._arrow_hover = -1
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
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
        painter.fillPath(field_path, QColor("#120C1C"))

        arrow_path = QPainterPath()
        arrow_path.moveTo(segment_left, 0.5)
        arrow_path.lineTo(self.width() - 10, 0.5)
        arrow_path.quadTo(self.width() - 0.5, 0.5, self.width() - 0.5, 10)
        arrow_path.lineTo(self.width() - 0.5, self.height() - 10)
        arrow_path.quadTo(self.width() - 0.5, self.height() - 0.5, self.width() - 10, self.height() - 0.5)
        arrow_path.lineTo(segment_left, self.height() - 0.5)
        arrow_path.closeSubpath()
        painter.fillPath(arrow_path, QColor("#382545"))

        if self._arrow_hover == 0 or self._arrow_pressed == 0:
            color = "#8B5CF6" if self._arrow_pressed == 0 else "#604078"
            painter.fillPath(self._arrow_half_path(segment_left, upper=True), QColor(color))
        if self._arrow_hover == 1 or self._arrow_pressed == 1:
            color = "#8B5CF6" if self._arrow_pressed == 1 else "#604078"
            painter.fillPath(self._arrow_half_path(segment_left, upper=False), QColor(color))

        # Draw the number-entry outline only. Its right edge is the divider;
        # the arrow segment has no enclosing stroke around its outside.
        if not self._integrated:
            border_color = QColor("#B99BFF") if self.hasFocus() else QColor(173, 139, 205, 120)
            painter.setPen(QPen(border_color, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(field_path)
            painter.drawLine(segment_left, 1, segment_left, self.height() - 1)
        else:
            # The repeat row provides the only outer outline; retain the
            # internal divider between the number and arrow segment.
            painter.setPen(QPen(QColor(173, 139, 205, 100), 0.8))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawLine(segment_left, 1, segment_left, self.height() - 1)
        painter.setPen(QPen(QColor("#F4EAFF"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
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
            self.set_count_mode(not self._count_mode)
            self.toggled.emit(self._count_mode)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(2, 2, self.width() - 4, self.height() - 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#8B5CF6"))
        painter.drawRoundedRect(track, track.width() / 2, track.width() / 2)
        thumb_size = 20
        thumb_y = 4 + self._thumb_position * (self.height() - thumb_size - 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF((self.width() - thumb_size) / 2, thumb_y, thumb_size, thumb_size))
        painter.end()


class ModernComboBox(QComboBox):
    """Theme-matched dropdown with a crisp custom chevron."""
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#E8DCFF"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        center_x = self.width() - 17
        center_y = self.height() // 2
        painter.drawLine(center_x - 4, center_y - 2, center_x, center_y + 2)
        painter.drawLine(center_x, center_y + 2, center_x + 4, center_y - 2)
        painter.end()


class PillCheckBox(QCheckBox):
    """Accessible animated pill switch with the white selection knob."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 1.0 if self.isChecked() else 0.0
        self._keyboard_focus = False
        self.setFixedSize(46, 28)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.toggled.connect(self._animate_toggle)
        self._animation = QPropertyAnimation(self, b"knobProgress", self)
        self._animation.setDuration(210)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)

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
        self.update()
        super().mousePressEvent(event)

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
        off = QColor("#3C304A")
        on = QColor("#8B5CF6")
        t = self._progress
        color = QColor(*(round(a + (b - a) * t) for a, b in zip(
            (off.red(), off.green(), off.blue()), (on.red(), on.green(), on.blue())
        )))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(1, 2, 44, 24, 12, 12)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(round(12 + 22 * self._progress - 9), 5, 18, 18)
        if self._keyboard_focus:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#C4B5FD"), 1.5))
            painter.drawRoundedRect(0, 1, 45, 26, 13, 13)
        painter.end()


class HoverRestartButton(QPushButton):
    """Animate the compact restart icon open to its label on hover."""
    def __init__(self, parent=None):
        super().__init__("↻", parent)
        self.setObjectName("restartButton")
        self.setAccessibleName("Restart app")
        self.setToolTip("Restart app")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._compact_width = 38
        self._animated_width = self._compact_width
        self.setFixedWidth(self._compact_width)
        self._width_animation = QPropertyAnimation(self, b"animatedWidth", self)
        self._width_animation.setDuration(220)
        self._width_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._width_animation.finished.connect(self._finish_collapse)

    def _get_animated_width(self):
        return self._animated_width

    def _set_animated_width(self, width):
        self._animated_width = round(width)
        self.setFixedWidth(self._animated_width)

    animatedWidth = Property(float, _get_animated_width, _set_animated_width)

    def _expand(self):
        self._width_animation.stop()
        self.setText("↻  Restart")
        self._width_animation.setStartValue(self.width())
        self._width_animation.setEndValue(max(86, self.sizeHint().width()))
        self._width_animation.start()

    def _collapse(self):
        self._width_animation.stop()
        self._width_animation.setStartValue(self.width())
        self._width_animation.setEndValue(self._compact_width)
        self._width_animation.start()

    def _finish_collapse(self):
        if self.width() <= self._compact_width:
            self.setText("↻")

    def enterEvent(self, event):
        self._expand()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._collapse()
        super().leaveEvent(event)


class StarBackdrop(QWidget):
    """Paint a midnight gradient and a few restrained stars behind translucent cards."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("backdrop")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rng = random.Random(31)
        # Small field of softly varied stars, with only a few brighter accents.
        self.stars = [
            (rng.random(), rng.random(), rng.choices((0.7, 1.0, 1.4, 1.9, 2.5), (18, 38, 28, 12, 4))[0], rng.randint(32, 88))
            for _ in range(142)
        ]

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor("#100B1A"))
        gradient.setColorAt(1.0, QColor("#1B1227"))
        painter.fillRect(self.rect(), gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        for x, y, radius, alpha in self.stars:
            painter.setBrush(QColor(190, 165, 225, alpha))
            diameter = max(1, round(radius * 2))
            cx, cy = int(x * self.width()), int(y * self.height())
            painter.drawEllipse(cx - diameter // 2, cy - diameter // 2, diameter, diameter)
        painter.end()


class BootSplash(QWidget):
    """Brief animated startup screen using the app's purple visual theme."""
    def __init__(self):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(460, 220)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._started = time.monotonic()
        self._progress = 0.0
        self._dots = 0
        self._status_text = "Checking for updates"
        self._ready_to_close = False
        app_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        self._logo = QPixmap(str(app_root / "assets" / "RTA-transparent.png"))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(35)
        screen = QApplication.primaryScreen()
        if screen:
            bounds = screen.availableGeometry()
            self.move(bounds.center().x() - self.width() // 2, bounds.center().y() - self.height() // 2)

    def _advance(self):
        elapsed = time.monotonic() - self._started
        self._progress = min(0.94, elapsed / 1.15)
        self._dots = (self._dots + 1) % 4
        self.update()

    def set_ready(self):
        self._ready_to_close = True
        self._progress = 1.0
        self.update()

    def set_status(self, text):
        self._status_text = text
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = QRectF(2, 2, self.width() - 4, self.height() - 4)
        panel = QPainterPath()
        panel.addRoundedRect(bounds, 22, 22)
        gradient = QLinearGradient(bounds.topLeft(), bounds.bottomRight())
        gradient.setColorAt(0.0, QColor("#21172F"))
        gradient.setColorAt(1.0, QColor("#3A1D49"))
        painter.fillPath(panel, gradient)
        painter.setPen(QPen(QColor(190, 155, 225, 125), 1.2))
        painter.drawPath(panel)

        if not self._logo.isNull():
            painter.drawPixmap(QRectF(18, 24, 54, 54).toRect(), self._logo)

        painter.setPen(QColor("#F3ECFA"))
        painter.setFont(QFont("Arial", 18, QFont.Weight.Bold))
        painter.drawText(QRectF(78, 28, 330, 42), Qt.AlignmentFlag.AlignVCenter, APP_NAME)
        painter.setPen(QColor("#C4B5FD"))
        painter.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        painter.drawText(QRectF(80, 72, 160, 24), Qt.AlignmentFlag.AlignVCenter, f"v{APP_VERSION}")
        painter.setPen(QColor("#D0C2DF"))
        painter.setFont(QFont("Arial", 11))
        painter.drawText(
            QRectF(30, 118, 390, 26), Qt.AlignmentFlag.AlignVCenter,
            self._status_text + "." * self._dots,
        )

        track = QRectF(30, 170, self.width() - 60, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(173, 139, 205, 55))
        painter.drawRoundedRect(track, 4, 4)
        fill = QRectF(track.left(), track.top(), track.width() * self._progress, track.height())
        painter.setBrush(QColor("#A879FF"))
        painter.drawRoundedRect(fill, 4, 4)
        painter.end()


class TaskAssistantWindow(QMainWindow):
    activation_hotkey_pressed = Signal()
    hotkey_recorded = Signal(str)
    hotkey_cancelled = Signal()
    hotkey_capture_failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(560, 400)
        self.resize(800, 720)
        self.events = queue.Queue()
        self.tesseract_install_prompted = False
        self.automatic = True
        self.assistant = TaskAssistant(self.events.put, lambda: self.automatic)
        self.settings = QSettings("RobloxTaskAssistant", "RobloxTaskAssistant")
        saved_afk_state = self.settings.value("afk_mode_enabled", False)
        if isinstance(saved_afk_state, str):
            saved_afk_state = saved_afk_state.strip().lower() in {"1", "true", "yes", "on"}
        self.afk_mode = bool(saved_afk_state)
        self.assistant.set_afk_mode(self.afk_mode)
        self.saved_hotkey = str(self.settings.value("activation_hotkey", "") or "")
        saved_developer_state = self.settings.value("developer_tools_enabled", False)
        if isinstance(saved_developer_state, str):
            saved_developer_state = saved_developer_state.strip().lower() in {"1", "true", "yes", "on"}
        self.developer_enabled = bool(saved_developer_state)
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
        self.developer_checks = []
        self.developer_setting_containers = []
        self.secondary_developer_cards = {}
        self.developer_control_cards = []
        self._developer_card_animations = {}
        self._developer_content_animations = {}
        self._restart_fade_animations = {}
        self._visibility_fade_animations = {}
        self.shortcut_rows = []
        self._guide_scroll_pin = None
        self._autoclicker_guide_scroll_pin = None
        self.auto_checks = []
        self.monitor_containers = []
        self.hotkey_values = []
        self.record_hotkey_buttons = []
        self.active_tab_name = "Desk Assistant"
        self._relaunching_for_permission_repair = False
        self._scanner_status = "Stopped"
        self.status_badges = []
        self.main_header_subtitle = None
        self.restart_buttons = []
        self.header_layouts = []
        self.footer_rows = []
        self.activation_hotkey_pressed.connect(self.toggle_scanning_hotkey)
        self.hotkey_recorded.connect(self._save_recorded_hotkey)
        self.hotkey_cancelled.connect(self._cancel_hotkey_recording)
        self.hotkey_capture_failed.connect(self._hotkey_recording_failed)
        self.guide_expanded = False
        self.autoclicker_guide_expanded = False
        self._build_ui()
        self._refresh_hotkey_display()
        self._start_hotkey_listener()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._drain_events)
        self.timer.start(140)

    def show_update_notice(self, update):
        if not update or update.get("error") or not update.get("archive"):
            return
        self.settings.setValue("pending_update_archive", update["archive"])
        dialog = QDialog(self)
        dialog.setWindowTitle("Update downloaded")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(440)
        dialog.setStyleSheet("""
            QDialog#updatePrompt { background: #21172F; }
            QLabel { color: #F3ECFA; background: transparent; }
            QLabel#promptTitle { color: #F4ECFC; font-size: 16px; font-weight: 700; }
            QLabel#promptDetail { color: #B6A6C9; font-size: 11px; }
            QPushButton { color: #F2EAF8; border: 0; border-radius: 12px; padding: 8px 14px; font-weight: 700; background: rgba(67, 48, 82, 220); }
            QPushButton#installUpdate { background: #8B5CF6; }
            QPushButton#installUpdate:hover { background: #9B70FF; }
        """)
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
        later = QPushButton("Later")
        install = QPushButton("Restart to update")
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
        self.tab_pages = {"Desk Assistant": root}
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
        layout = QVBoxLayout(self.main_content)
        layout.setContentsMargins(0, 16, 0, 14)
        layout.setSpacing(7)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        header, self.restart_button, self.status_badge, self.main_header_subtitle = self._make_header(
            "Southwest Florida task handling"
        )
        self.shell_layout.addWidget(header)
        self._add_tab_navigation(self.shell_layout, "Desk Assistant")
        self.shell_layout.addWidget(self.pages, 1)

        self.current_card = self._card(layout, "CURRENT ACTIVITY")
        self.current_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.current_label = QLabel("No task detected", objectName="currentText")
        self.current_label.setWordWrap(True)
        self.current_label.setTextFormat(Qt.TextFormat.PlainText)
        # Keep the activity panel the same height as developer and sound
        # controls appear or disappear; long messages remain available on hover.
        self.current_label.setFixedHeight(40)
        self.current_label.setToolTip("No task detected")
        self.current_card.layout().addWidget(self.current_label)

        actions = QHBoxLayout()
        self.start_button = QPushButton("Start task scanning", objectName="primaryButton")
        self.start_button.setFixedHeight(44)
        self.start_button.clicked.connect(self.start)
        self.stop_button = QPushButton("Stop task scanning", objectName="secondaryButton")
        self.stop_button.setFixedHeight(44)
        self.stop_button.clicked.connect(self.stop)
        self.stop_button.setEnabled(False)
        actions.addWidget(self.start_button)
        actions.addWidget(self.stop_button)
        actions.addStretch(1)
        layout.addLayout(actions)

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
        developer_text.addWidget(QLabel("Show Automatic actions, Restart, and Activity Log.", objectName="mutedText"))
        developer_row.addLayout(developer_text, 1)
        developer_card.layout().addLayout(developer_row)

        self.shortcut_container = QWidget()
        self.shortcut_row = QHBoxLayout(self.shortcut_container)
        self.shortcut_row.setContentsMargins(0, 0, 0, 0)
        self.shortcut_row.setSpacing(8)
        shortcut_text = QVBoxLayout()
        shortcut_text.addWidget(QLabel("Activation shortcut", objectName="strongText"))
        shortcut_text.addWidget(QLabel("Press it to start or stop scanning.", objectName="mutedText"))
        self.shortcut_row.addLayout(shortcut_text, 1)
        self.shortcut_controls = QHBoxLayout()
        self.shortcut_controls.setSpacing(8)
        self.hotkey_value = QLabel("No shortcut saved", objectName="hotkeyValue")
        self.hotkey_values.append(self.hotkey_value)
        self.hotkey_value.setMinimumWidth(100)
        self.hotkey_value.setMaximumWidth(190)
        self.hotkey_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.shortcut_controls.addWidget(self.hotkey_value)
        self.record_hotkey_button = QPushButton("Record", objectName="secondaryButton")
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
        afk_text.addWidget(QLabel("Reuse cached monitor and phone prompt crops; full-scan if both miss.", objectName="mutedText"))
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
        auto_text.addWidget(QLabel("Turn off to monitor tasks without sending clicks or keys.", objectName="mutedText"))
        auto_row.addLayout(auto_text, 1)
        automatic_card.layout().addLayout(auto_row)

        if not self._hotkeys_supported():
            self.record_hotkey_button.setEnabled(False)
            self.hotkey_value.setText("Keyboard shortcut support unavailable")
        self.automatic_container.show()

        self.guide_card = self._card(layout)
        self.guide_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        guide_header = QHBoxLayout()
        guide_header.addWidget(QLabel("HOW IT HANDLES TASKS", objectName="sectionTitle"), 1)
        self.guide_button = QPushButton("Expand  ⌄", objectName="textButton")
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
        guide_layout.setContentsMargins(4, 4, 8, 4)
        guide_layout.setSpacing(10)
        if sys.platform == "win32":
            quick_start = "1. Open Roblox and leave it visible in your normal desktop session. 2. Turn on Developer tools to show Automatic actions and shortcut settings. 3. Turn Automatic actions off to monitor without input, or on to allow clicks and key presses. 4. Start scanning and keep Roblox in front."
            screen_reading = "Windows scans the screen with Tesseract OCR. RTA searches common install locations automatically. If it is missing, choose Install when prompted to install it with winget, or use the linked installer page if winget is unavailable."
        else:
            quick_start = "1. Open Roblox and leave it visible. 2. Allow screen capture and input access for RTA in System Settings > Privacy & Security: Screen Recording, Accessibility, and Input Monitoring for global shortcuts. Quit and reopen RTA after changing permissions. 3. Turn on Developer tools to show Automatic actions and shortcut settings. 4. Turn Automatic actions off to monitor without input, or on to allow clicks and key presses. 5. Start scanning and keep Roblox in front."
            screen_reading = "Apple Vision reads the full screen, with Tesseract for focused checks and fallback. RTA searches common Homebrew locations automatically, including when launched from Finder. If Tesseract is missing, choose Install when prompted to install it with Homebrew."
        guide_items = (
            ("Quick start", quick_start),
            ("What you’ll see", "Current Activity shows the latest detected task or wait state. Turn on the standalone Developer tools pill to show Automatic actions, the Activity Log, and Restart controls. If nothing is detected, make sure the Southwest Florida task prompt is visible and Roblox is foregrounded."),
            ("1. Find the task", "The Task Assistant feature is specific to Roblox Southwest Florida. It checks the middle of the screen for supported desk tasks or labelled E action prompts. When it finds a prompt, it remembers that area to check it faster on the next scan."),
            ("Screen reading", screen_reading),
            ("AFK mode", "Use AFK mode when you plan to leave your camera still. It reuses cached screen crops for the monitor and phone prompts and checks those first. If neither crop finds a prompt, it scans the full task area and refreshes the cached locations when it finds the prompt again."),
            ("2. Accept supported desk requests", "PC restarts, payment and checkout checks, chargebacks, merchant onboarding reminders, and customer receipt resends are handled at the desk. The assistant selects a positive reply, makes one quick scan for the task-specific E action, then presses E even if the varying label is unreadable."),
            ("3. Follow the live action prompt", "The prompt text can change with the task, so the assistant reads the current E label instead of expecting one fixed phrase. It holds E for at least 3 seconds, up to 5 seconds, and releases sooner if the label changes or disappears."),
            ("Shortcut copy", "For the highlighted-text copy question, the assistant selects the Ctrl+C response and stops. It does not press E for this task."),
            ("Walking tasks", "For printing, copies, reports, shredding, and server or UPS errands, it clicks only a clearly recognized dismissal or non-walking alternative. If none is legible, it leaves the task untouched and sends no E action."),
            ("Unclear tasks", "If the task text or response is unclear, the assistant leaves it alone rather than guessing. The activity log records what it detected and what it is waiting for."),
            ("Automatic actions and safety", "With Automatic actions on, clicks and key presses are enabled. Turn it off to monitor without sending input. The saved activation shortcut starts or stops scanning, briefly draws attention to RTA, and can play your selected MP3. Roblox must be the foreground app before the assistant acts; if another app is in front, it waits."),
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
        foreground_note = QLabel("Keep Roblox in front for actions", objectName="mutedText")
        foreground_note.setWordWrap(False)
        foreground_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        foreground_note.setToolTip("Roblox must be the foreground app for actions")
        log_heading.addWidget(foreground_note, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.log_card.layout().addLayout(log_heading)
        self.log_box = QTextEdit()
        self.log_box.setObjectName("activityLog")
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

        footer_row = QHBoxLayout()
        footer_text = "© 2026 Radiant Task Assistant"
        footer = QLabel(footer_text, objectName="footer")
        footer.setWordWrap(True)
        self.footer_rows.append(footer_row)
        footer_row.addWidget(footer, 1)
        self.changelog_button = QPushButton("Changelog  ↗", objectName="textButton")
        self.changelog_button.setAccessibleName("View changelog")
        self.changelog_button.clicked.connect(self.open_changelog)
        footer_row.addWidget(self.changelog_button)
        updates_button = QPushButton("Updates", objectName="textButton")
        updates_button.clicked.connect(self.show_update_settings)
        footer_row.addWidget(updates_button)
        releases_button = QPushButton("Releases  ↗", objectName="textButton")
        releases_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"{GITHUB_REPOSITORY_URL}/releases")))
        footer_row.addWidget(releases_button)
        layout.addLayout(footer_row)
        self._apply_styles()

    def _make_header(self, subtitle, back_button=None):
        header = QFrame(objectName="header")
        header.setFixedHeight(78)
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(20, 12, 18, 12)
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
        subtitle_label = QLabel(subtitle, objectName="subtitle")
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
        restart_slot_layout = QHBoxLayout(restart_slot)
        restart_slot_layout.setContentsMargins(0, 0, 0, 0)
        restart_slot_layout.setSpacing(0)
        restart_slot_layout.addWidget(
            restart, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        status = QLabel(f"●  {self._scanner_status}", objectName="statusBadge")
        status.setFixedSize(118, 40)
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        controls = QWidget(header)
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(8)
        controls_layout.addWidget(restart_slot)
        controls_layout.addWidget(status)
        header_row.addWidget(controls)
        self.header_layouts.append((header_row, controls, header, status))
        self.status_badges.append(status)
        return header, restart, status, subtitle_label

    def open_changelog(self):
        """Switch the main window to its in-window release notes page."""
        if self.active_tab_name != "Changelog":
            self._tab_before_changelog = self.active_tab_name
        self.active_tab_name = "Changelog"
        if getattr(self, "changelog_page", None) is None:
            page = QWidget(objectName="changelogPage")
            page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.changelog_page = page
            layout = QVBoxLayout(page)
            layout.setContentsMargins(22, 18, 22, 18)
            layout.setSpacing(12)
            back = QPushButton("←  Back", objectName="secondaryButton")
            back.setAccessibleName("Back to main window")
            back.clicked.connect(self.close_changelog)
            back_row = QHBoxLayout()
            back_row.setContentsMargins(0, 0, 0, 0)
            back_row.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
            back_row.addStretch(1)
            layout.addLayout(back_row)

            viewer = QTextBrowser()
            viewer.setObjectName("changelogViewer")
            viewer.setOpenExternalLinks(False)
            try:
                changelog = Path(__file__).with_name("CHANGELOG.md").read_text(encoding="utf-8")
            except OSError:
                changelog = (
                    f"# Radiant Task Assistant v{APP_VERSION}\n\n"
                    "Release notes are included in CHANGELOG.md alongside the app files."
                )
            viewer.setMarkdown(changelog)
            layout.addWidget(viewer, 1)
            self.pages.addWidget(page)
        self._update_status_badge()
        self._switch_page(self.changelog_page)

    def show_update_settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Update settings")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(480)
        dialog.setStyleSheet("""
            QDialog#updatePrompt { background: #21172F; }
            QLabel { color: #F3ECFA; background: transparent; }
            QLabel#promptTitle { color: #F4ECFC; font-size: 16px; font-weight: 700; }
            QLabel#promptDetail { color: #B6A6C9; font-size: 11px; }
            QPushButton { color: #F2EAF8; border: 0; border-radius: 12px; padding: 8px 12px; font-weight: 700; background: rgba(67, 48, 82, 220); }
            QPushButton:hover { background: #63417E; }
            QPushButton#enableUpdates { background: #8B5CF6; }
            QPushButton#enableUpdates:hover { background: #9B70FF; }
            QPushButton:disabled,
            QPushButton#enableUpdates:disabled,
            QPushButton#secondaryButton:disabled {
                color: #786E83;
                background: #2A2131;
                border: 1px solid rgba(173, 139, 205, 45);
            }
            QPushButton:disabled:hover,
            QPushButton#enableUpdates:disabled:hover,
            QPushButton#secondaryButton:disabled:hover { background: #2A2131; }
            QPushButton#textAction { color: #C4B5FD; background: transparent; }
        """)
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
        releases_button = QPushButton("Releases ↗")
        releases_button.setObjectName("textAction")
        releases_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"{GITHUB_REPOSITORY_URL}/releases")))
        permissions_button = None
        if sys.platform == "darwin":
            permissions_button = QPushButton("Permissions")
            permissions_button.setObjectName("textAction")
            permissions_button.setToolTip(
                "Check macOS Screen Recording and Accessibility access"
                + (" or repair a stale record" if getattr(sys, "frozen", False) else "")
            )
        close_button = QPushButton("Close")
        manual_button = QPushButton("Turn off")
        enable_button = QPushButton("Turn on")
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

        dialog = QDialog(self)
        dialog.setWindowTitle("macOS permissions")
        dialog.setObjectName("updatePrompt")
        dialog.setFixedWidth(470)
        dialog.setStyleSheet("""
            QDialog#updatePrompt { background: #21172F; }
            QLabel { color: #F3ECFA; background: transparent; }
            QLabel#promptTitle { color: #F4ECFC; font-size: 16px; font-weight: 700; }
            QLabel#promptDetail { color: #B6A6C9; font-size: 11px; }
            QLabel#permissionStatus { color: #E8E0F0; font-size: 12px; }
            QPushButton { color: #F2EAF8; border: 0; border-radius: 12px; padding: 8px 12px; font-weight: 700; background: rgba(67, 48, 82, 220); }
            QPushButton:hover { background: #63417E; }
            QPushButton#enableUpdates { background: #8B5CF6; }
            QPushButton#enableUpdates:hover { background: #9B70FF; }
            QPushButton#textAction { color: #C4B5FD; background: transparent; }
        """)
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
                "keys. Input Monitoring is only needed for the global shortcut. If a toggle is already "
                "on but RTA is still denied, choose Repair to clear a stale record from an older build."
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
        close_button = QPushButton("Close")
        open_button = QPushButton("Open Settings")
        repair_button = None
        restart_button = None
        if packaged:
            repair_button = QPushButton("Repair and Relaunch" if stale else "Repair")
            if stale:
                open_button.setObjectName("textAction")
                repair_button.setObjectName("enableUpdates")
            else:
                open_button.setObjectName("enableUpdates")
                repair_button.setObjectName("textAction")
                restart_button = QPushButton("Restart RTA")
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
                QMessageBox.information(
                    dialog, "Open System Settings",
                    "Open System Settings > Privacy & Security and select the permission pane manually.",
                )

        def repair():
            if not stale:
                reply = QMessageBox.warning(
                    dialog,
                    "Reset RTA's permissions?",
                    "Repair removes RTA's macOS permission records. Screen Recording, Accessibility, "
                    "and Input Monitoring will need to be enabled again.\n\nOnly continue if a "
                    "permission toggle already looks enabled but RTA still reports it as missing. "
                    "If you just enabled one, choose Restart RTA instead.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if reply != QMessageBox.StandardButton.Yes:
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
                QMessageBox.warning(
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
            QMessageBox.information(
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
            QMessageBox.information(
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
        tab_name = getattr(self, "_tab_before_changelog", "Desk Assistant")
        if tab_name not in self.tab_pages:
            tab_name = "Desk Assistant"
        self.open_tab(tab_name)

    def _add_tab_navigation(self, layout, active_tab):
        row = QHBoxLayout()
        row.setContentsMargins(0, 7, 0, 8)
        row.setSpacing(7)
        self.tab_buttons = {}
        for tab_name in ("Desk Assistant", "Autoclicker", "Key Recorder"):
            object_name = "activeTab" if tab_name == active_tab else "tabButton"
            button = QPushButton(tab_name, objectName=object_name)
            button.setAccessibleName(f"Open {tab_name} tab")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, name=tab_name: self.open_tab(name))
            row.addWidget(button)
            self.tab_buttons[tab_name] = button
        row.addStretch(1)
        layout.addLayout(row)

    def open_tab(self, tab_name):
        self.active_tab_name = tab_name
        for name, button in self.tab_buttons.items():
            button.setObjectName("activeTab" if name == tab_name else "tabButton")
            button.style().unpolish(button)
            button.style().polish(button)
        page = self.tab_pages.get(tab_name)
        if page is None:
            page = QWidget(objectName="tabPage")
            page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.tab_pages[tab_name] = page
            self.pages.addWidget(page)
            page_layout = QVBoxLayout(page)
            page_layout.setContentsMargins(0, 0, 0, 0)
            self.tab_scroll = QScrollArea()
            self.tab_scroll.setObjectName("tabScroll")
            self.tab_scroll.setWidgetResizable(True)
            self.tab_scroll.setFrameShape(QFrame.Shape.NoFrame)
            self.tab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
            self.tab_scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            page_layout.addWidget(self.tab_scroll)
            self.tab_scrolls[tab_name] = self.tab_scroll
            content = QWidget(objectName="mainScrollContent")
            content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            content.setMinimumWidth(0)
            content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.tab_scroll.setWidget(content)
            layout = QVBoxLayout(content)
            layout.setContentsMargins(0, 16, 0, 14)
            layout.setSpacing(7)
            layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            if tab_name == "Autoclicker":
                self._build_autoclicker_page(layout)
            else:
                controls = QHBoxLayout()
                start_button = QPushButton("Start key recorder", objectName="primaryButton")
                start_button.setFixedHeight(44)
                start_button.setEnabled(False)
                start_button.setToolTip("This feature is a placeholder and is not implemented yet.")
                stop_button = QPushButton("Stop key recorder", objectName="secondaryButton")
                stop_button.setFixedHeight(44)
                stop_button.setEnabled(False)
                stop_button.setToolTip("This feature is a placeholder and is not implemented yet.")
                controls.addWidget(start_button)
                controls.addWidget(stop_button)
                controls.addStretch(1)
                layout.addLayout(controls)
            self._add_tab_developer_controls(layout, include_monitor_options=True)
            if tab_name == "Autoclicker":
                self._reorder_autoclicker_sections(layout)
            layout.addStretch(1)
            footer_row = QHBoxLayout()
            footer_label = QLabel("© 2026 Radiant Task Assistant", objectName="footer")
            footer_label.setWordWrap(True)
            footer_row.addWidget(footer_label, 1)
            changelog_button = QPushButton("Changelog  ↗", objectName="textButton")
            changelog_button.setAccessibleName("View changelog")
            changelog_button.clicked.connect(self.open_changelog)
            footer_row.addWidget(changelog_button)
            updates_button = QPushButton("Updates", objectName="textButton")
            updates_button.clicked.connect(self.show_update_settings)
            footer_row.addWidget(updates_button)
            releases_button = QPushButton("Releases  ↗", objectName="textButton")
            releases_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"{GITHUB_REPOSITORY_URL}/releases")))
            footer_row.addWidget(releases_button)
            self.footer_rows.append(footer_row)
            layout.addLayout(footer_row)
        self._switch_page(page)
        subtitle = {"Desk Assistant": "Southwest Florida task handling", "Autoclicker": "Configurable mouse clicking", "Key Recorder": "Key Recorder · feature not implemented"}.get(tab_name, tab_name)
        self._fade_header_subtitle(subtitle)
        scroll = self.main_scroll if tab_name == "Desk Assistant" else self.tab_scrolls.get(tab_name)
        if scroll is not None:
            scroll.verticalScrollBar().setValue(0)

    def _reorder_autoclicker_sections(self, layout):
        """Keep developer controls below the run buttons and the log at the bottom."""
        developer_card = self.secondary_developer_cards.get("Autoclicker")
        sections = (developer_card, self.autoclicker_guide_card, self.autoclick_log_clip)
        for section in sections:
            if section is not None:
                layout.removeWidget(section)
        if developer_card is not None:
            layout.insertWidget(4, developer_card)
        layout.insertWidget(5, self.autoclicker_guide_card)
        layout.insertWidget(6, self.autoclick_log_clip)

    def _build_autoclicker_page(self, layout):
        self.autoclicker_running = False
        self.autoclick_count = 0
        self.autoclick_timer = QTimer(self)
        self.autoclick_timer.setSingleShot(True)
        self.autoclick_timer.timeout.connect(self._autoclick_tick)

        interval_card = self._card(layout, "CLICK INTERVAL")
        interval_note = QLabel("Choose the delay between mouse clicks.", objectName="mutedText")
        interval_card.layout().addWidget(interval_note)
        interval_row = QHBoxLayout()
        self.autoclick_interval_row = interval_row
        self.interval_fields = []
        for title, maximum, initial in (("Hours", 999999, 0), ("Minutes", 59, 0), ("Seconds", 59, 10), ("Milliseconds", 999, 0)):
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

        options_card = self._card(layout, "CLICK OPTIONS")
        options_card.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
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

        repeat_card = self._card(layout, "REPEAT")
        repeat_card.layout().setContentsMargins(16, 9, 16, 9)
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
        self.repeat_count_option_card.setMaximumWidth(420)
        self.repeat_count_option_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        count_row = QHBoxLayout(self.repeat_count_option_card)
        self.repeat_count_row = count_row
        count_row.setContentsMargins(5, 0, 0, 0)
        count_row.setSpacing(6)
        self.repeat_count_mode = QRadioButton("Repeat a set number of times", objectName="repeatModeOption")
        self.repeat_count_mode.setAccessibleName("Repeat a set number of times")
        self.repeat_mode_group.addButton(self.repeat_count_mode, 1)
        count_row.addWidget(self.repeat_count_mode, 1)
        self.repeat_count_field = ModernSpinBox(objectName="repeatCountField")
        self.repeat_count_field.setRange(1, 10000000)
        self.repeat_count_field.setValue(100)
        self.repeat_count_field.setFixedHeight(42)
        self.repeat_count_field.setEnabled(True)
        # Match the reference proportions and leave enough room for the option
        # label; the arrows are part of this 150 px field, not a second box.
        self.repeat_count_field.setFixedWidth(150)
        count_row.addWidget(self.repeat_count_field)
        count_row.addStretch(1)
        count_margins = count_row.contentsMargins()
        repeat_option_width = min(
            420,
            self.repeat_count_mode.sizeHint().width()
            + self.repeat_count_field.width()
            + count_row.spacing()
            + count_margins.left()
            + count_margins.right()
            + 2,
        )
        self.repeat_count_option_card.setFixedWidth(repeat_option_width)
        count_with_unit = QWidget()
        count_with_unit_row = QHBoxLayout(count_with_unit)
        count_with_unit_row.setContentsMargins(0, 0, 0, 0)
        count_with_unit_row.setSpacing(8)
        count_with_unit_row.addWidget(self.repeat_count_option_card)
        clicks_label = QLabel("clicks", objectName="mutedText")
        clicks_label.setMinimumWidth(clicks_label.sizeHint().width())
        count_with_unit_row.addWidget(clicks_label, 0, Qt.AlignmentFlag.AlignVCenter)
        count_with_unit_row.addStretch(1)
        repeat_options.addWidget(count_with_unit)
        self.repeat_until_option_card = QFrame(objectName="repeatOptionCard")
        self.repeat_until_option_card.setFixedWidth(repeat_option_width)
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
        self.autoclick_start_button = QPushButton("Start autoclicker", objectName="primaryButton")
        self.autoclick_start_button.setFixedHeight(44)
        self.autoclick_start_button.clicked.connect(self.start_autoclicker)
        self.autoclick_stop_button = QPushButton("Stop autoclicker", objectName="secondaryButton")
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

        log_card = self._card(layout, "ACTION LOG")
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
        self.autoclicker_guide_button = QPushButton("Expand  ⌄", objectName="textButton")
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
        guide_layout.setContentsMargins(4, 4, 8, 4)
        guide_layout.setSpacing(10)
        autoclicker_guide_items = (
            ("Quick start", "Set a fixed delay or turn on a random delay range, choose the mouse button, then choose how many clicks to run. Start autoclicking to begin; Stop ends the run."),
            ("Click interval", "Hours, minutes, seconds, and milliseconds set the fixed delay between clicks. When Use a random interval range is selected, each delay is chosen randomly between the minimum and maximum values in milliseconds, and the fixed interval is ignored."),
            ("Mouse button", "Choose whether each click uses the left, right, or middle mouse button. Clicks are sent at the current pointer location."),
            ("Repeat", "Repeat a set number of times stops after the chosen number of clicks. Repeat until stopped keeps running until you press Stop. Editing the count selects the set-number mode."),
            ("Automatic actions", "When enabled, the autoclicker sends real mouse clicks. When disabled, it runs in monitor-only mode: it follows the interval and repeat settings but sends no clicks."),
            ("Action log", "The log records when a run starts or stops, reports failures, and periodically shows progress for longer runs."),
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
        self.autoclicker_guide_card.layout().addWidget(self.autoclicker_guide_scroll)
        self.autoclicker_guide_animation = QParallelAnimationGroup(self)
        self.autoclicker_guide_min_animation = QPropertyAnimation(self.autoclicker_guide_scroll, b"minimumHeight")
        self.autoclicker_guide_max_animation = QPropertyAnimation(self.autoclicker_guide_scroll, b"maximumHeight")
        for animation in (self.autoclicker_guide_min_animation, self.autoclicker_guide_max_animation):
            animation.setDuration(270)
            animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
            self.autoclicker_guide_animation.addAnimation(animation)
        self.autoclicker_guide_animation.finished.connect(self._autoclicker_guide_animation_finished)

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
        text.addWidget(QLabel("Turn off to monitor without sending mouse clicks or keys.", objectName="mutedText"))
        row.addLayout(text, 1)
        card.layout().addLayout(row)
        clip = self._height_clip(container, self.developer_enabled)
        layout.addWidget(clip)
        self.monitor_containers.append(clip)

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
        return max(72, min(320, self.height() - 560))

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
            self.autoclicker_guide_button.setText("Collapse  ⌃")
            self.autoclicker_guide_scroll.setMinimumHeight(0)
            self.autoclicker_guide_scroll.setMaximumHeight(0)
            start, end = 0, self._autoclicker_guide_height()
        else:
            self.autoclicker_guide_button.setText("Expand  ⌄")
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

    def start_autoclicker(self):
        if self.autoclicker_running:
            return
        self.autoclicker_running = True
        self.autoclick_count = 0
        self._update_status_badge()
        self.autoclick_start_button.setEnabled(False)
        self.autoclick_stop_button.setEnabled(True)
        mode = "clicking" if self.automatic else "monitor-only (no clicks sent)"
        self._autoclick_log_event(f"Started in {mode} mode.")
        self._autoclick_tick()

    def stop_autoclicker(self, reason=None):
        if not getattr(self, "autoclicker_running", False):
            return
        self.autoclicker_running = False
        self.autoclick_timer.stop()
        self._update_status_badge()
        self.autoclick_start_button.setEnabled(True)
        self.autoclick_stop_button.setEnabled(False)
        self._autoclick_log_event(reason or f"Stopped after {self.autoclick_count} scheduled click(s).")

    def _autoclick_log_event(self, message):
        if not hasattr(self, "autoclick_log"):
            return
        stamp = time.strftime("%H:%M:%S")
        self.autoclick_log.append(f"<span style='color:#B6A6C9'>[{stamp}]</span>  {html.escape(message)}")
        scrollbar = self.autoclick_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _autoclick_tick(self):
        if not self.autoclicker_running:
            return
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
        description.addWidget(QLabel("Play a sound when scanning starts or stops.", objectName="mutedText"))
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
        options_layout.setContentsMargins(54, 0, 0, 0)
        options_layout.setSpacing(6)

        def add_sound_row(title, path, choose_callback, preview_callback, reset_callback, label_list, preview_list):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            display_name = "Default" if path == self.default_shortcut_sound_path else Path(path).name if path else "None"
            sound_label = QLabel(f"{title} · {display_name}", objectName="strongText")
            sound_label.setMinimumWidth(0)
            sound_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            sound_label.setToolTip(path or f"Choose the sound used when scanning {title.lower()}.")
            row.addWidget(sound_label, 1)
            label_list.append(sound_label)

            choose_button = QPushButton("Choose MP3", objectName="soundChooseButton")
            choose_button.setFixedSize(112, 36)
            choose_button.clicked.connect(choose_callback)
            row.addWidget(choose_button)
            preview_button = QPushButton("Preview", objectName="secondaryButton")
            preview_button.setFixedSize(88, 36)
            preview_button.setEnabled(bool(path and Path(path).is_file()))
            preview_button.clicked.connect(preview_callback)
            row.addWidget(preview_button)
            preview_list.append(preview_button)
            reset_button = QPushButton("Reset", objectName="secondaryButton")
            reset_button.setFixedSize(76, 30)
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
        volume_row = QHBoxLayout()
        volume_row.setSpacing(16)
        volume_title = QLabel("SFX volume", objectName="mutedText")
        volume_title.setFixedWidth(76)
        volume_row.addWidget(volume_title)
        self.sound_volume_value = QLabel(self._sound_volume_label(self.shortcut_sound_volume), objectName="mutedText")
        self.sound_volume_value.setFixedWidth(76)
        self.sound_volume_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.sound_volume_slider = VolumeLevelSlider(Qt.Orientation.Horizontal)
        self.sound_volume_slider.setRange(1, 6)
        self.sound_volume_slider.setSingleStep(1)
        self.sound_volume_slider.setPageStep(1)
        self.sound_volume_slider.setTracking(True)
        self.sound_volume_slider.setMinimumWidth(72)
        self.sound_volume_slider.setMaximumWidth(520)
        self.sound_volume_slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sound_volume_slider.setObjectName("soundVolumeSlider")
        self.sound_volume_slider.setAccessibleName("SFX volume")
        self.sound_volume_slider.setValue(self.shortcut_sound_volume)
        self.sound_volume_slider.valueChanged.connect(self._sound_volume_changed)
        self.sound_volume_sliders.append(self.sound_volume_slider)
        self.sound_volume_labels.append(self.sound_volume_value)
        volume_well = QFrame(objectName="soundVolumeWell")
        volume_well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        volume_well_layout = QHBoxLayout(volume_well)
        volume_well_layout.setContentsMargins(10, 2, 10, 2)
        volume_well_layout.addWidget(self.sound_volume_slider)
        volume_row.addWidget(volume_well, 1)
        volume_row.addWidget(self.sound_volume_value)
        options_layout.addLayout(volume_row)

        clip = self._height_clip(options, self.shortcut_sound_enabled)
        section.layout().addWidget(clip)
        self.sound_option_containers.append(clip)
        self.sound_option_sections[clip] = section
        enabled.toggled.connect(self._set_sound_options_visibility)

    def _set_sound_options_visibility(self, visible):
        # Reveal the controls by height so they stay inside the SFX card and
        # the header remains fixed as the options open and close.
        for container in self.sound_option_containers:
            section = self.sound_option_sections[container]
            if visible:
                section.show()
            self._animate_card_content_visibility(
                section, container, bool(visible),
                self._sound_option_animations,
                lambda: self.shortcut_sound_enabled,
            )
            if not visible:
                animation = self._sound_option_animations.get(section)
                if animation is None:
                    section.hide()
                else:
                    animation.finished.connect(
                        lambda section=section: section.hide()
                        if not self.shortcut_sound_enabled else None
                    )
        QTimer.singleShot(0, self._refresh_active_page_layouts)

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
        self._refresh_widget_layouts(content)
        if start_height == end_height:
            content.setVisible(bool(state_getter()))
            content.setMaximumHeight(16777215)
            self._refresh_widget_layouts(card)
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
            self._refresh_widget_layouts(card)
            animations.pop(card, None)

        animation.finished.connect(finish)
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
        if self.active_tab_name in ("Autoclicker", "Key Recorder"):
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
        description.addWidget(QLabel("Show restart controls and activity logs.", objectName="mutedText"))
        developer_row.addLayout(description, 1)
        card.layout().addLayout(developer_row)

        shortcut_container = QWidget()
        shortcut_row = QHBoxLayout(shortcut_container)
        shortcut_row.setContentsMargins(0, 0, 0, 0)
        shortcut_row.setSpacing(8)
        shortcut_text = QVBoxLayout()
        shortcut_text.addWidget(QLabel("Activation shortcut", objectName="strongText"))
        shortcut_text.addWidget(QLabel("Acts on the selected tab when its feature is available.", objectName="mutedText"))
        shortcut_row.addLayout(shortcut_text, 1)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        value = QLabel("No shortcut saved", objectName="hotkeyValue")
        value.setMinimumWidth(100)
        value.setMaximumWidth(190)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.hotkey_values.append(value)
        controls.addWidget(value)
        record = QPushButton("Record", objectName="secondaryButton")
        record.setFixedWidth(100)
        record.clicked.connect(self.begin_hotkey_recording)
        self.record_hotkey_buttons.append(record)
        controls.addWidget(record)
        shortcut_row.addLayout(controls)
        self.shortcut_rows.append((shortcut_row, controls, toggle.width() + 8))
        card.layout().addWidget(shortcut_container)
        self._add_shortcut_sound_controls(card.layout())
        if include_monitor_options:
            self._add_tab_monitor_options(card.layout())

        if not self._hotkeys_supported():
            record.setEnabled(False)
            value.setText("Keyboard shortcut support unavailable")

    def _switch_page(self, page):
        """Collapse old tab content upward, then expand the next page into place."""
        if self.pages.currentWidget() is page:
            return
        old_page = self.pages.currentWidget()
        old_animation = getattr(self, "_page_animation", None)
        if old_animation:
            old_animation.stop()
        old_page.setMaximumHeight(16777215)
        collapse = QPropertyAnimation(old_page, b"maximumHeight", self)
        collapse.setDuration(150)
        collapse.setStartValue(max(1, old_page.height()))
        collapse.setEndValue(0)
        collapse.setEasingCurve(QEasingCurve.Type.InCubic)

        def expand_new_page():
            old_page.setMaximumHeight(16777215)
            self.pages.setCurrentWidget(page)
            target_height = max(1, self.pages.height())
            page.setMaximumHeight(0)
            expand = QPropertyAnimation(page, b"maximumHeight", self)
            expand.setDuration(210)
            expand.setStartValue(0)
            expand.setEndValue(target_height)
            expand.setEasingCurve(QEasingCurve.Type.OutCubic)
            expand.finished.connect(lambda: page.setMaximumHeight(16777215))
            expand.finished.connect(lambda: setattr(self, "_page_animation", None))
            self._page_animation = expand
            expand.start()

        collapse.finished.connect(expand_new_page)
        self._page_animation = collapse
        collapse.start()

    def _fade_header_subtitle(self, text):
        subtitle = self.main_header_subtitle
        if subtitle is None:
            return
        previous = getattr(self, "_subtitle_animation", None)
        if previous is not None:
            previous.stop()
        effect = QGraphicsOpacityEffect(subtitle)
        subtitle.setGraphicsEffect(effect)
        fade_out = QPropertyAnimation(effect, b"opacity", self)
        fade_out.setDuration(100)
        fade_out.setStartValue(1.0)
        fade_out.setEndValue(0.0)
        def update_text():
            subtitle.setText(text)
            fade_in = QPropertyAnimation(effect, b"opacity", self)
            fade_in.setDuration(180)
            fade_in.setStartValue(0.0)
            fade_in.setEndValue(1.0)
            fade_in.finished.connect(lambda: subtitle.setGraphicsEffect(None))
            self._subtitle_animation = fade_in
            fade_in.start()
        fade_out.finished.connect(update_text)
        self._subtitle_animation = fade_out
        fade_out.start()

    def _card(self, parent_layout, heading=None):
        card = QFrame(objectName="card")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 13, 16, 13)
        card_layout.setSpacing(8)
        if heading:
            card_layout.addWidget(QLabel(heading, objectName="sectionTitle"))
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(16)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(0, 0, 0, 45))
        card.setGraphicsEffect(shadow)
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
        self.setStyleSheet("""
            QMainWindow { background: #100B1A; }
            QWidget#backdrop { color: #F5ECFF; }
            QStackedWidget#tabPages { background: transparent; border: 0; }
            QWidget#deskPage, QWidget#tabPage, QWidget#changelogPage { background: transparent; }
            QFrame#header {
                border: 1px solid rgba(190, 155, 225, 85); border-radius: 20px;
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #21172F, stop:1 #3A1D49);
            }
            QFrame#card {
                background-color: rgba(40, 29, 55, 170);
                border: 1px solid rgba(173, 139, 205, 95); border-radius: 17px;
            }
            QLabel { color: #F3ECFA; background: transparent; }
            QLabel#appTitle { font-size: 24px; font-weight: 700; }
            QLabel#version { color: #C4B5FD; font-size: 11px; font-weight: 700; padding-bottom: 3px; }
            QLabel#subtitle { color: #D0C2DF; font-size: 11px; }
            QLabel#statusBadge { color: #F5ECFF; background: rgba(18, 12, 28, 145); border-radius: 17px; padding: 8px 12px; font-weight: 700; }
            QLabel#sectionTitle { color: #BFAED0; font-size: 10px; font-weight: 700; }
            QLabel#currentText { color: #F0E9F6; font-size: 14px; padding-top: 3px; }
            QLabel#strongText { color: #F0E9F6; font-size: 13px; font-weight: 700; }
            QLabel#hotkeyValue { color: #D8C5F5; background: rgba(18, 12, 28, 145); border: 1px solid rgba(173, 139, 205, 95); border-radius: 9px; padding: 6px 9px; font-size: 10px; font-weight: 700; }
            QLabel#mutedText, QLabel#footer { color: #B6A6C9; font-size: 10px; }
            QLabel#guideHeading { color: #F4ECFC; font-size: 11px; font-weight: 700; }
            QLabel#guideDetail { color: #DDD2E9; font-size: 11px; }
            QPushButton { color: #F2EAF8; border: 0; border-radius: 13px; padding: 9px 16px; font-weight: 700; }
            QPushButton#primaryButton { background: #8B5CF6; min-width: 150px; }
            QPushButton#primaryButton:hover { background: #9B70FF; }
            QPushButton#soundChooseButton { background: rgba(67, 48, 82, 220); min-width: 0; padding: 9px 8px; }
            QPushButton#soundChooseButton:hover { background: #8B5CF6; }
            QPushButton#soundChooseButton:pressed { background: #7445CA; }
            QFrame#soundVolumeWell { background: rgba(15, 10, 22, 145); border: 0; border-radius: 12px; }
            QSlider#soundVolumeSlider { background: transparent; min-height: 22px; }
            QSlider#soundVolumeSlider::groove:horizontal { height: 6px; background: #21172C; border: 1px solid rgba(173, 139, 205, 90); border-radius: 3px; }
            QSlider#soundVolumeSlider::sub-page:horizontal { background: #6841A8; border-radius: 3px; }
            QSlider#soundVolumeSlider::add-page:horizontal { background: #21172C; border-radius: 3px; }
            QSlider#soundVolumeSlider::handle:horizontal { width: 14px; margin: -5px 0; border-radius: 7px; background: #F5ECFF; border: 1px solid #C4B5FD; }
            QSlider#soundVolumeSlider::handle:horizontal:hover { background: #FFFFFF; border: 2px solid #C4B5FD; }
            QPushButton#secondaryButton { background: rgba(67, 48, 82, 220); }
            QPushButton#tabButton { background: rgba(67, 48, 82, 100); border: 1px solid rgba(173, 139, 205, 95); color: #D9CDE7; min-width: 108px; }
            QPushButton#tabButton:hover { background: rgba(111, 81, 137, 140); }
            QPushButton#activeTab { background: rgba(139, 92, 246, 40); border: 1px solid #B99BFF; color: #E8DCFF; min-width: 120px; }
            QPushButton#activeTab:hover { background: rgba(139, 92, 246, 75); }
            QPushButton#restartButton { background: rgba(67, 48, 82, 220); padding: 7px 9px; min-width: 22px; font-size: 11px; }
            QPushButton#secondaryButton:hover, QPushButton#restartButton:hover { background: rgba(88, 63, 107, 235); }
            QPushButton:disabled,
            QPushButton#primaryButton:disabled,
            QPushButton#secondaryButton:disabled,
            QPushButton#soundChooseButton:disabled,
            QPushButton#restartButton:disabled {
                color: #786E83;
                background: rgba(35, 27, 43, 220);
                border: 1px solid rgba(173, 139, 205, 45);
            }
            QPushButton#textButton { color: #C4B5FD; background: transparent; padding: 5px 8px; }
            QPushButton#textButton:hover { color: #FFFFFF; background: rgba(139, 92, 246, 40); }
            QCheckBox { spacing: 10px; background: transparent; }
            QFrame#randomIntervalToggle { background: rgba(18, 12, 28, 70); border: 1px solid rgba(173, 139, 205, 75); border-radius: 19px; }
            QFrame#randomIntervalToggle[selected="true"] { background: rgba(139, 92, 246, 35); border: 1px solid #8B5CF6; border-radius: 19px; }
            QLabel#randomIntervalLabel { color: #D9CDE7; font-size: 11px; font-weight: 600; background: transparent; }
            QSpinBox#numberField { color: #F3ECFA; background: transparent; border: 0; border-radius: 0; padding: 4px 40px 4px 10px; selection-color: #FFFFFF; selection-background-color: #8B5CF6; }
            QSpinBox#repeatCountField { color: #F3ECFA; background: transparent; border: 0; border-radius: 0; padding: 4px 40px 4px 10px; selection-color: #FFFFFF; selection-background-color: #8B5CF6; }
            QSpinBox#numberField QLineEdit, QSpinBox#repeatCountField QLineEdit { color: #F3ECFA; background: transparent; border: 0; }
            QSpinBox#numberField::up-button, QSpinBox#numberField::down-button,
            QSpinBox#repeatCountField::up-button, QSpinBox#repeatCountField::down-button { subcontrol-origin: border; width: 36px; height: 17px; margin: 0; padding: 0; border: 0; background: transparent; }
            QSpinBox#numberField::up-arrow, QSpinBox#numberField::down-arrow,
            QSpinBox#repeatCountField::up-arrow, QSpinBox#repeatCountField::down-arrow { width: 0; height: 0; image: none; }
            QComboBox#mouseButtonCombo { color: #F3ECFA; background: rgba(18, 12, 28, 190); border: 1px solid rgba(173, 139, 205, 120); border-radius: 10px; padding: 4px 34px 4px 10px; selection-background-color: #8B5CF6; }
            QComboBox#mouseButtonCombo:focus { border: 1px solid #B99BFF; }
            QComboBox#mouseButtonCombo::drop-down { subcontrol-origin: border; subcontrol-position: top right; width: 31px; border: 0; border-left: 1px solid rgba(173, 139, 205, 85); border-top-right-radius: 9px; border-bottom-right-radius: 9px; background: #382545; }
            QComboBox#mouseButtonCombo::drop-down:hover { background: #63417E; }
            QComboBox#mouseButtonCombo::down-arrow { width: 0; height: 0; image: none; }
            QComboBox#mouseButtonCombo QAbstractItemView { color: #F3ECFA; background: #281D37; border: 1px solid rgba(173, 139, 205, 150); border-radius: 11px; padding: 5px; outline: 0; selection-background-color: transparent; }
            QComboBox#mouseButtonCombo QAbstractItemView::item { min-height: 34px; padding: 6px 10px; border-radius: 7px; color: #E8DFF1; }
            QComboBox#mouseButtonCombo QAbstractItemView::item:hover { background: rgba(139, 92, 246, 85); }
            QComboBox#mouseButtonCombo QAbstractItemView::item:selected { background: #8B5CF6; color: #FFFFFF; }
            QFrame#repeatModePill { background: transparent; border: 0; border-radius: 14px; }
            QFrame#repeatOptionCard { background: rgba(18, 12, 28, 50); border: 1px solid rgba(173, 139, 205, 75); border-radius: 12px; }
            QFrame#repeatOptionCard[selected="true"] { background: rgba(139, 92, 246, 35); border-color: #8B5CF6; }
            QRadioButton#repeatModeOption { color: #D9CDE7; spacing: 10px; padding: 7px 10px; border: 0; border-radius: 8px; background: transparent; }
            QRadioButton#repeatModeOption:checked { color: #F6EEFF; background: transparent; }
            QRadioButton#repeatModeOption::indicator { width: 14px; height: 14px; border: 1px solid #9E83B5; border-radius: 7px; background: rgba(18, 12, 28, 180); }
            QRadioButton#repeatModeOption::indicator:checked { border: 1px solid #C9AEFF; background: #8B5CF6; }
            QScrollArea#mainScroll, QScrollArea#tabScroll, QWidget#mainScrollContent,
            QScrollArea#guideScroll, QScrollArea#guideScroll QWidget { background: transparent; border: 0; }
            QWidget#guideBody, QWidget#guideItem { background: transparent; }
            QTextBrowser#changelogViewer { background: rgba(13, 9, 22, 185); color: #E8E0F0; border: 1px solid rgba(118, 89, 143, 125); border-radius: 10px; padding: 10px; font-size: 11px; }
            QTextEdit#activityLog { background: rgba(13, 9, 22, 185); color: #E8E0F0; border: 1px solid rgba(118, 89, 143, 125); border-radius: 10px; padding: 9px; font-family: Menlo, monospace; font-size: 10px; }
            QScrollBar:vertical { width: 8px; background: transparent; margin: 4px 2px; border: none; }
            QScrollBar::handle:vertical { background: #76539A; border: none; border-radius: 4px; min-height: 30px; margin: 1px; }
            QScrollBar::handle:vertical:hover { background: #A77BDF; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; width: 0; border: none; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; border: none; }
        """)

    def _guide_height(self):
        return max(72, min(280, self.height() - 560))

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
            self.guide_button.setText("Collapse  ⌃")
            self.guide_scroll.setMinimumHeight(0)
            self.guide_scroll.setMaximumHeight(0)
            start, end = 0, self._guide_height()
        else:
            self.guide_button.setText("Expand  ⌄")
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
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
        compact_window = self.width() < 720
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
            compact = self.width() < 720
            shortcut_row.setDirection(
                QBoxLayout.Direction.TopToBottom if compact
                else QBoxLayout.Direction.LeftToRight
            )
            shortcut_row.setContentsMargins(0 if compact else indent, 0, 0, 0)
            shortcut_row.setAlignment(
                controls,
                Qt.AlignmentFlag.AlignLeft if compact
                else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )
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

        # These controls live in several nested cards. Fading each clip while
        # parent layouts are reflowing can leave a clip hidden after reactivation.
        # Apply visibility once, synchronously, so the saved toggle is authoritative.
        clips = [self.automatic_clip, self.log_clip, *self.monitor_containers]
        if hasattr(self, "autoclick_log_clip"):
            clips.append(self.autoclick_log_clip)
        for clip in clips:
            animation = self._visibility_fade_animations.pop(clip, None)
            if animation is not None:
                animation.stop()
            clip.setGraphicsEffect(None)
            clip.setVisible(checked)
            self._refresh_widget_layouts(clip.parentWidget())
        for button in self.restart_buttons:
            animation = self._restart_fade_animations.pop(button, None)
            if animation is not None:
                animation.stop()
            button.setGraphicsEffect(None)
            button.setVisible(checked)

    def _set_restart_buttons_visible(self, visible):
        """Fade restart controls with the developer-tools transition."""
        for button in self.restart_buttons:
            previous = self._restart_fade_animations.pop(button, None)
            if previous is not None:
                previous.stop()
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
            animation.setStartValue(effect.opacity())
            animation.setEndValue(end_opacity)

            def finish(button=button, effect=effect, animation=animation, visible=visible):
                if self._restart_fade_animations.get(button) is not animation:
                    return
                self._restart_fade_animations.pop(button, None)
                if not visible:
                    button.hide()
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
            if recording or self.saved_hotkey:
                self._install_windows_hotkey_listener(recording)
            return
        if NSEvent is None or (not recording and not self.saved_hotkey):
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
        if sys.platform != "darwin" or not self.saved_hotkey or self.hotkey_recording:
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
        if not self.hotkey_recording:
            return
        self.hotkey_recording = False
        self._remove_hotkey_monitors()
        self.saved_hotkey = value
        self.settings.setValue("activation_hotkey", value)
        self._refresh_hotkey_display()
        self.events.put(f"Activation shortcut saved: {self._hotkey_label(value)}.")
        self._start_hotkey_listener()
        self._ensure_hotkey_input_monitoring(show_dialog=True)

    def _cancel_hotkey_recording(self):
        self.hotkey_recording = False
        self._remove_hotkey_monitors()
        self._refresh_hotkey_display()
        self.events.put("Shortcut recording cancelled.")
        self._start_hotkey_listener()

    def _hotkey_recording_failed(self, error):
        was_recording = self.hotkey_recording
        self.hotkey_recording = False
        self._remove_hotkey_monitors()
        self._refresh_hotkey_display()
        failure_hint = "Check keyboard permissions" if sys.platform == "win32" else "Check Input Monitoring"
        for value in self.hotkey_values:
            value.setText(failure_hint)
            value.setToolTip(str(error))
        if sys.platform == "win32":
            self.events.put(f"Windows shortcut recording/monitor failed: {error}. Check that pynput is installed and the app is running in your desktop session.")
        else:
            self.events.put(f"Shortcut recording/monitor failed: {error}. Check macOS Input Monitoring permission.")
        if was_recording:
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
        if self.active_tab_name != "Desk Assistant":
            # Key Recorder is still a placeholder; never start another tab's action.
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
        }
        if message in sound_messages:
            if message in {"Scanning stopped from the activation shortcut.", "Autoclicker stopped."}:
                self._play_stop_sound()
            else:
                self._play_shortcut_sound()

    def _set_status(self, text):
        self._scanner_status = text
        self._update_status_badge()
        self.start_button.setEnabled(text not in {"Running", "Stopping"})
        self.stop_button.setEnabled(text == "Running")

    def _update_status_badge(self):
        text = (
            "Running"
            if getattr(self, "autoclicker_running", False)
            else self._scanner_status
        )
        for badge in getattr(self, "status_badges", []):
            badge.setText(f"●  {text}")

    def _drain_events(self):
        try:
            while True:
                message = self.events.get_nowait()
                stamp = time.strftime("[%H:%M:%S]")
                self.log_box.append(
                    f"<span style='color:#9F8EAF'>{stamp}</span>  {html.escape(message)}"
                )
                self.current_label.setText(message)
                self.current_label.setToolTip(message)
                if message.startswith("Tesseract was not found") and not self.tesseract_install_prompted:
                    self.tesseract_install_prompted = True
                    install_command = "brew install tesseract" if sys.platform == "darwin" else "winget install --id UB-Mannheim.TesseractOCR --exact"
                    answer = QMessageBox.question(
                        self,
                        "Tesseract OCR is needed",
                        "RTA needs Tesseract for its focused screen checks.\n\n"
                        f"Install it now? This opens a visible {('Terminal' if sys.platform == 'darwin' else 'command')} window to run:\n{install_command}\n\n"
                        "You can review or cancel the install there. Reopen RTA after it finishes.",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if answer == QMessageBox.StandardButton.Yes:
                        self.assistant.stop()
                        opened, detail = open_tesseract_installer()
                        self.events.put(detail)
                        if not opened:
                            QMessageBox.information(self, "Install Tesseract", detail)
                alive = bool(self.assistant.thread and self.assistant.thread.is_alive())
                if message == "Stopped.":
                    self._set_status("Stopped")
                elif alive and self.assistant.stop_event.is_set():
                    self._set_status("Stopping")
                else:
                    self._set_status("Running" if alive else "Stopped")
        except queue.Empty:
            pass

    def start(self):
        self.assistant.start()
        self._set_status("Running")
        if not self.automatic:
            self.events.put("Monitor-only mode: no clicks or key presses will be sent.")

    def stop(self):
        self.assistant.stop()
        self._set_status("Stopping" if self.assistant.thread and self.assistant.thread.is_alive() else "Stopped")

    def restart(self):
        self.stop_autoclicker()
        self.assistant.stop()
        self._remove_hotkey_monitors()
        self._set_status("Restarting")
        self.current_label.setText("Stopping the scanner before restart…")
        for restart_button in self.restart_buttons:
            restart_button.setEnabled(False)
        self.restart_timer = QTimer(self)
        self.restart_timer.timeout.connect(self._finish_restart)
        self.restart_timer.start(100)

    def _finish_restart(self):
        thread = self.assistant.thread
        if thread and thread.is_alive():
            return
        self.restart_timer.stop()
        os.execv(sys.executable, [sys.executable, *sys.argv])

    def closeEvent(self, event):
        self._stop_sound_playback()
        self.stop_autoclicker()
        self.assistant.stop()
        self._remove_hotkey_monitors()
        thread = self.assistant.thread
        if thread and thread.is_alive():
            thread.join(timeout=0.8)
        pending_update = str(self.settings.value("pending_update_archive", "") or "")
        if pending_update and Path(pending_update).is_file():
            if schedule_install_and_restart(pending_update):
                self.settings.remove("pending_update_archive")
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")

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
                box = QMessageBox(window)
                box.setWindowTitle("Manual update needed")
                box.setIcon(QMessageBox.Icon.Warning)
                box.setText(update_info["error"])
                releases = box.addButton("Open Releases", QMessageBox.ButtonRole.ActionRole)
                box.addButton(QMessageBox.StandardButton.Close)
                box.exec()
                if box.clickedButton() is releases:
                    QDesktopServices.openUrl(QUrl(f"{GITHUB_REPOSITORY_URL}/releases"))
        elif update_info:
            QTimer.singleShot(250, lambda: window.show_update_notice(update_info))
        else:
            window.events.put("Update check complete; RTA is up to date.")

    update_signals.finished.connect(update_check_finished)

    def initialize_main_window():
        try:
            capture_screen()
        except Exception as exc:
            splash.close()
            if (sys.platform == "darwin" and getattr(sys, "frozen", False)
                    and macos_screen_recording_granted() is False):
                show_macos_screen_capture_failure(exc)
            else:
                QMessageBox.critical(
                    None, "Screen capture unavailable",
                    (("Check that Windows is not showing a secure desktop and that screen capture is available.\n\n"
                      if sys.platform == "win32" else
                      macos_screen_permission_help() + "\n\n") + str(exc)),
                )
            app.exit(1)
            return

        window = TaskAssistantWindow()
        startup_state["window"] = window

        def finish_startup():
            splash._timer.stop()
            splash.set_ready()
            window.show()
            splash.close()
            if sys.platform == "darwin" and getattr(sys, "frozen", False):
                window.maybe_prompt_macos_permissions()
                if window._relaunching_for_permission_repair:
                    app.exit(0)
                    return
            if not getattr(sys, "frozen", False):
                return
            if update_preference_missing:
                dialog = QDialog(window)
                dialog.setWindowTitle("Automatic updates")
                dialog.setObjectName("updatePrompt")
                dialog.setFixedWidth(390)
                dialog.setStyleSheet("""
                    QDialog#updatePrompt { background: #21172F; }
                    QLabel { color: #F3ECFA; background: transparent; }
                    QLabel#promptTitle { color: #F4ECFC; font-size: 16px; font-weight: 700; }
                    QLabel#promptDetail { color: #B6A6C9; font-size: 11px; }
                    QPushButton { color: #F2EAF8; border: 0; border-radius: 12px; padding: 8px 14px; font-weight: 700; background: rgba(67, 48, 82, 220); }
                    QPushButton#enableUpdates { background: #8B5CF6; }
                    QPushButton#enableUpdates:hover { background: #9B70FF; }
                """)
                prompt_layout = QVBoxLayout(dialog)
                prompt_layout.setContentsMargins(22, 18, 22, 18)
                prompt_layout.setSpacing(8)
                prompt_title = QLabel("Enable automatic updates?")
                prompt_title.setObjectName("promptTitle")
                prompt_layout.addWidget(prompt_title)
                prompt_detail = QLabel("RTA checks on startup. Change this anytime in Updates.")
                prompt_detail.setObjectName("promptDetail")
                prompt_detail.setWordWrap(True)
                prompt_layout.addWidget(prompt_detail)
                button_row = QHBoxLayout()
                button_row.addStretch(1)
                no_button = QPushButton("Not now")
                no_button.clicked.connect(dialog.reject)
                yes_button = QPushButton("Enable")
                yes_button.setObjectName("enableUpdates")
                yes_button.clicked.connect(dialog.accept)
                button_row.addWidget(no_button)
                button_row.addWidget(yes_button)
                prompt_layout.addSpacing(4)
                prompt_layout.addLayout(button_row)
                enabled = dialog.exec() == QDialog.DialogCode.Accepted
                update_settings.setValue("automatic_updates_enabled", enabled)
                if not enabled:
                    window.events.put("Automatic updates are off. Use Releases at the bottom to update manually.")
                    return
                start_update_check()
            elif saved_update_preference:
                start_update_check()
            else:
                window.events.put("Automatic updates are off. Use Releases at the bottom to update manually.")

        remaining = max(0, 900 - int((time.monotonic() - splash._started) * 1000))
        QTimer.singleShot(remaining, finish_startup)

    QTimer.singleShot(70, initialize_main_window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
