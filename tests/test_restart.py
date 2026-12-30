"""Restart must not wait indefinitely for an in-flight scan to finish."""

import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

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


class _FakeThread:
    def __init__(self, alive):
        self.alive = alive

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        return None


class RestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(900, 720)
        window.show()
        self.app.processEvents()

        def cleanup():
            timer = getattr(window, "restart_timer", None)
            if timer is not None:
                timer.stop()
            window.assistant.thread = None
            window.close()
            self.app.processEvents()

        self.addCleanup(cleanup)
        return window

    def test_restart_relaunches_promptly_when_scanner_is_stopped(self):
        window = self._window()
        window.assistant.thread = _FakeThread(False)
        with patch.object(qt.os, "execv") as execv:
            window.restart()
            QTest.qWait(250)
        execv.assert_called_once_with(sys.executable, [sys.executable, *sys.argv])

    def test_restart_does_not_wait_indefinitely_for_stuck_scanner(self):
        window = self._window()
        window.assistant.thread = _FakeThread(True)
        with patch.object(qt.os, "execv") as execv:
            window.restart()
            QTest.qWait(300)
            execv.assert_not_called()
            QTest.qWait(1100)
        execv.assert_called_once_with(sys.executable, [sys.executable, *sys.argv])
        self.assertFalse(window.restart_timer.isActive())


if __name__ == "__main__":
    unittest.main()
