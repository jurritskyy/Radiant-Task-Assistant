"""Focus and scroll stability for action buttons."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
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


class ActionButtonFocusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(800, 720)
        window.show()
        self.app.processEvents()
        self.addCleanup(self._close, window)
        return window

    def _close(self, window):
        window.stop_autoclicker()
        window.close()
        self.app.processEvents()

    def test_autoclicker_buttons_keep_scroll_position_and_clock_across_runs(self):
        window = self._window()
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(450)
        bar = window.tab_scrolls["Autoclicker"].verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(0)
        self.app.processEvents()

        with patch.object(qt, "rta_app_is_frontmost", return_value=True):
            QTest.mouseClick(
                window.autoclick_start_button, Qt.MouseButton.LeftButton
            )
            self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        self.assertIs(window.focusWidget(), window.autoclick_stop_button)
        self.assertEqual(window._program_active_seconds["Autoclicker"], 0.0)
        self.assertIn("Clicking 00:00:00", window.uptime_labels[0].text())

        window._program_active_seconds["Autoclicker"] = 7.0
        window._refresh_uptime_labels()
        QTest.mouseClick(window.autoclick_stop_button, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        self.assertIs(window.focusWidget(), window.autoclick_start_button)
        self.assertEqual(window._program_active_seconds["Autoclicker"], 7.0)
        self.assertIn("Clicking 00:00:07", window.uptime_labels[0].text())
        self.assertTrue(
            window.autoclick_log.toPlainText().splitlines()[-1].endswith(
                "Stopped after 0 scheduled click(s)."
            )
        )

        with patch.object(qt, "rta_app_is_frontmost", return_value=True):
            QTest.mouseClick(
                window.autoclick_start_button, Qt.MouseButton.LeftButton
            )
            self.app.processEvents()
        self.assertEqual(window._program_active_seconds["Autoclicker"], 7.0)
        self.assertIn("Clicking 00:00:07", window.uptime_labels[0].text())

        QTest.mouseClick(window.uptime_labels[0], Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(window._program_active_seconds["Autoclicker"], 0.0)
        self.assertIn("Clicking 00:00:00", window.uptime_labels[0].text())

    def test_autoclicker_defaults_to_one_minute_interval(self):
        window = self._window()
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(450)
        self.assertEqual(
            [field.value() for field in window.interval_fields], [0, 1, 0, 0]
        )
        self.assertEqual(window._autoclick_interval_ms(), 60_000)

    def test_header_timer_badge_resets_the_active_tab_only(self):
        window = self._window()
        badge = window.uptime_labels[0]
        self.assertEqual(
            badge.cursor().shape(), Qt.CursorShape.PointingHandCursor
        )
        self.assertIn("Click to reset", badge.toolTip())
        window._program_active_seconds["Desk Assistant"] = 125.0
        window._refresh_uptime_labels()
        self.assertIn("Scanning 00:02:05", badge.text())

        QTest.mouseClick(badge, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(window._program_active_seconds["Desk Assistant"], 0.0)
        self.assertIn("Scanning 00:00:00", badge.text())

        window.open_tab("Macro Recorder")
        self.app.processEvents()
        QTest.qWait(450)
        window._program_active_seconds["Macro Recorder"] = 42.0
        window._program_active_seconds["Desk Assistant"] = 9.0
        window._refresh_uptime_labels()
        self.assertIn("Active 00:00:42", badge.text())
        badge.setFocus()
        QTest.keyClick(badge, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(window._program_active_seconds["Macro Recorder"], 0.0)
        self.assertEqual(window._program_active_seconds["Desk Assistant"], 9.0)
        self.assertIn("Active 00:00:00", badge.text())

        # A page that is not a timer tab resets Desk Assistant, like the
        # timer display does.
        window.open_tab("Changelog")
        self.app.processEvents()
        QTest.qWait(450)
        window._program_active_seconds["Desk Assistant"] = 15.0
        window._refresh_uptime_labels()
        QTest.mouseClick(badge, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertEqual(window._program_active_seconds["Desk Assistant"], 0.0)
        self.assertIn("Scanning 00:00:00", badge.text())

    def test_scanner_status_buttons_preserve_focus_and_scroll(self):
        window = self._window()
        bar = window.main_scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(0)
        window.start_button.setFocus()
        self.app.processEvents()
        self.assertIs(window.focusWidget(), window.start_button)

        window._set_status("Running")
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        self.assertIs(window.focusWidget(), window.stop_button)

        window._set_status("Stopped")
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        self.assertIs(window.focusWidget(), window.start_button)

    def test_macro_controls_do_not_scroll_to_log_on_record_start(self):
        window = self._window()
        window.open_tab("Macro Recorder")
        self.app.processEvents()
        QTest.qWait(450)
        bar = window.tab_scrolls["Macro Recorder"].verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(0)
        window.macro_start_record_button.setFocus()
        self.app.processEvents()
        self.assertIs(window.focusWidget(), window.macro_start_record_button)

        window.macro_recording = True
        window._update_macro_controls()
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        self.assertIs(window.focusWidget(), window.macro_stop_record_button)

        window.macro_recording = False
        window._update_macro_controls()
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        self.assertIs(window.focusWidget(), window.macro_start_record_button)


if __name__ == "__main__":
    unittest.main()
