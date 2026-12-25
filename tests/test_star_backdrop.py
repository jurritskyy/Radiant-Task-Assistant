"""Background star field randomness and twinkle timing."""

import math
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import roblox_task_assistant_qt as qt


class StarBackdropAnimationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_layout_is_randomized_and_has_twinkle_phases(self):
        first = qt.StarBackdrop()
        second = qt.StarBackdrop()
        self.assertEqual(len(first.stars), qt.StarBackdrop.STAR_COUNT)
        self.assertNotEqual(first.stars, second.stars)
        self.assertEqual(len(first._star_phases), len(first.stars))
        self.assertEqual(len(first._star_speeds), len(first.stars))
        self.assertTrue(all(0 <= phase < math.tau for phase in first._star_phases))
        self.assertTrue(all(0.85 <= speed <= 1.8 for speed in first._star_speeds))

    def test_timer_runs_only_while_visible(self):
        backdrop = qt.StarBackdrop()
        backdrop.resize(320, 200)
        self.assertFalse(backdrop._timer.isActive())
        backdrop.show()
        self.app.processEvents()
        self.assertTrue(backdrop._timer.isActive())
        self.assertFalse(backdrop.grab().isNull())
        backdrop.hide()
        self.app.processEvents()
        self.assertFalse(backdrop._timer.isActive())
        backdrop.deleteLater()

    def test_scrolling_pauses_twinkle_then_resumes_when_idle(self):
        backdrop = qt.StarBackdrop()
        backdrop.resize(320, 200)
        backdrop.show()
        self.app.processEvents()
        backdrop.pause_updates()
        self.assertFalse(backdrop._timer.isActive())
        self.assertTrue(backdrop._resume_timer.isActive())
        QTest.qWait(backdrop.SCROLL_PAUSE_MS + 60)
        self.app.processEvents()
        self.assertTrue(backdrop._timer.isActive())
        backdrop.hide()
        self.app.processEvents()
        backdrop.deleteLater()

    def test_window_scroll_pauses_backdrop_twinkle(self):
        class Settings:
            def value(self, key, default=None):
                return {"developer_tools_enabled": True}.get(key, default)

            def setValue(self, *_args):
                pass

            def remove(self, *_args):
                pass

            def sync(self):
                pass

        with patch.object(qt, "QSettings", return_value=Settings()):
            window = qt.TaskAssistantWindow()
        window.resize(800, 720)
        window.show()
        self.app.processEvents()
        try:
            self.assertTrue(window.background._timer.isActive())
            window.main_scroll.verticalScrollBar().setValue(40)
            self.app.processEvents()
            self.assertFalse(window.background._timer.isActive())
            self.assertTrue(window.background._resume_timer.isActive())
        finally:
            window.close()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
