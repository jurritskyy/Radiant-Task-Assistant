"""Dock/taskbar app icon cross-fades to the glowing logo while active."""

import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import roblox_task_assistant_qt as qt


class _FakeSettings:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def value(self, key, default=None):
        return self.values.get(key, default)

    def setValue(self, key, value):
        self.values[key] = value

    def remove(self, key):
        self.values.pop(key, None)

    def sync(self):
        pass


class ActivityIconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        # Keep the UI event drain from resetting the status while no
        # scanner thread is running in these focused icon tests.
        window.timer.stop()
        window.show()
        self.app.processEvents()
        QTest.qWait(120)
        self.addCleanup(self._close, window)
        return window

    def _close(self, window):
        window.stop_autoclicker()
        window.close()
        self.app.processEvents()

    @staticmethod
    def _icon_pixels(window, size=128):
        image = (
            window.windowIcon()
            .pixmap(size, size)
            .toImage()
            .convertToFormat(QImage.Format.Format_ARGB32)
        )
        row = image.bytesPerLine()
        pixels = np.frombuffer(image.constBits(), dtype=np.uint8, count=image.sizeInBytes())
        return (
            pixels.reshape(image.height(), row)[:, : image.width() * 4]
            .reshape(image.height(), image.width(), 4)
            .copy()
        )

    def test_activity_icon_crossfades_in_and_back_out(self):
        window = self._window()
        icon = window.activity_icon
        self.assertFalse(icon.active)
        self.assertFalse(icon._timer.isActive())
        idle = self._icon_pixels(window)
        self.assertGreater(int(idle.sum()), 0)

        icon.set_active(True)
        self.app.processEvents()
        self.assertTrue(icon.active)
        self.assertTrue(icon._timer.isActive())
        QTest.qWait(700)
        self.assertGreater(icon._level, 0.9)
        active = self._icon_pixels(window)
        changed = np.abs(active.astype(int) - idle.astype(int)).sum(axis=2) > 8
        self.assertGreater(int(changed.sum()), 200)

        icon.set_active(False)
        deadline = time.monotonic() + 2.0
        while icon._timer.isActive() and time.monotonic() < deadline:
            QTest.qWait(50)
        self.assertFalse(icon._timer.isActive())
        self.assertEqual(icon._level, 0.0)
        self.assertTrue(np.array_equal(idle, self._icon_pixels(window)))

    def test_tool_states_drive_the_activity_icon(self):
        window = self._window()
        window.timer.stop()
        icon = window.activity_icon

        window._set_status("Running")
        self.assertTrue(icon.active)
        self.assertTrue(icon._timer.isActive())
        window._set_status("Stopped")
        self.assertFalse(icon.active)

        window.macro_recording = True
        window._update_status_badge()
        self.assertTrue(icon.active)
        window.macro_recording = False
        window.macro_playing = True
        window._macro_playback_paused_at = None
        window._update_status_badge()
        self.assertTrue(icon.active)
        window._macro_playback_paused_at = time.perf_counter()
        window._update_status_badge()
        self.assertFalse(icon.active)
        window._macro_playback_paused_at = None
        window.macro_playing = False

        window.autoclicker_running = True
        window.autoclicker_focus_paused = True
        window._update_status_badge()
        self.assertTrue(icon.active)
        self.assertIn("Running", window.status_badges[0].text())
        window.autoclicker_focus_paused = False
        window._update_status_badge()
        self.assertTrue(icon.active)
        self.assertIn("Running", window.status_badges[0].text())
        window.autoclicker_running = False
        window._update_status_badge()
        self.assertFalse(icon.active)

    def test_closing_window_stops_icon_animation(self):
        window = self._window()
        icon = window.activity_icon
        icon.set_active(True)
        self.app.processEvents()
        QTest.qWait(120)
        self.assertTrue(icon._timer.isActive())
        window.close()
        self.app.processEvents()
        self.assertFalse(icon._timer.isActive())
        self.assertFalse(icon.active)

    def test_glowing_asset_is_bundled(self):
        root = Path(__file__).resolve().parents[1]
        asset = root / "assets" / "RTA-active.png"
        self.assertTrue(asset.is_file())
        image = QImage(str(asset))
        self.assertEqual((image.width(), image.height()), (1024, 1024))
        for relative in (
            "Radiant Task Assistant.spec",
            "build_macos_app.command",
            "build_windows.bat",
            ".github/workflows/release.yml",
        ):
            contents = (root / relative).read_text(encoding="utf-8")
            self.assertIn("RTA-active.png", contents, relative)


if __name__ == "__main__":
    unittest.main()
