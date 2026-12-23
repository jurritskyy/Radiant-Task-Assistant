"""Background star field randomness and twinkle timing."""

import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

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


if __name__ == "__main__":
    unittest.main()
