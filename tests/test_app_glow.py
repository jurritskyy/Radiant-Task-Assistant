"""Splash-style glow accents in the main window."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor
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


class GlowAccentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_header_logo_timer_runs_only_while_visible(self):
        logo = qt.GlowLogo()
        self.assertFalse(logo._logo.isNull())
        self.assertFalse(logo._timer.isActive())
        logo.show()
        self.app.processEvents()
        self.assertTrue(logo._timer.isActive())
        self.assertFalse(logo.grab().isNull())
        logo.hide()
        self.app.processEvents()
        self.assertFalse(logo._timer.isActive())
        logo.deleteLater()

    def test_status_badge_glows_while_active_and_settles_when_idle(self):
        badge = qt.StatusBadge("●  Stopped")
        badge.setFixedSize(118, 40)
        badge.show()
        self.app.processEvents()
        self.assertFalse(badge._timer.isActive())

        badge.set_active(True)
        self.assertTrue(badge._timer.isActive())
        for _ in range(40):
            badge._advance_glow()
        self.assertGreater(badge._glow_level, 0.9)
        self.assertFalse(badge.grab().isNull())

        badge.set_active(False)
        for _ in range(80):
            badge._advance_glow()
        self.assertEqual(badge._glow_level, 0.0)
        self.assertFalse(badge._timer.isActive())

        badge.set_active(True)
        badge.hide()
        self.app.processEvents()
        self.assertFalse(badge._timer.isActive())
        badge.deleteLater()

    def test_window_header_and_cards_use_glow_accents(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(900, 720)
        window.show()
        self.app.processEvents()
        try:
            self.assertEqual(len(window.header_logos), 1)
            logo = window.header_logos[0]
            self.assertTrue(logo.isVisible())
            self.assertTrue(logo._timer.isActive())

            badge = window.status_badge
            self.assertIsInstance(badge, qt.StatusBadge)
            window._set_status("Running")
            self.assertTrue(badge._glow_active)
            window._set_status("Stopped")
            self.assertFalse(badge._glow_active)

            shadow = window.current_card.graphicsEffect()
            self.assertIsInstance(shadow, qt.QGraphicsDropShadowEffect)
            self.assertEqual(shadow.color(), QColor(139, 92, 246, 62))

            window.resize(560, 720)
            self.app.processEvents()
            self.assertFalse(logo.isVisible())
            window.resize(900, 720)
            self.app.processEvents()
            self.assertTrue(logo.isVisible())
        finally:
            window.close()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
