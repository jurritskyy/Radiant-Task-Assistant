"""Splash-style glow accents in the main window."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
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

    def test_active_status_badge_does_not_clip_recording_label(self):
        badge = qt.StatusBadge("●  Recording")
        badge.setFixedSize(118, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.ensurePolished()
        badge._glow_level = 1.0
        plain = qt.FadeLabel("●  Recording", objectName="statusBadge", pill=True)
        plain.setFixedSize(118, 40)
        plain.setAlignment(Qt.AlignmentFlag.AlignCenter)
        plain.ensurePolished()

        def render(widget):
            image = QImage(118, 40, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setFont(widget.font())
            painter.setPen(widget.palette().color(widget.foregroundRole()))
            widget._paint_text(painter)
            painter.end()
            return image

        def right_edge(image):
            return max(
                x
                for x in range(image.width())
                for y in range(image.height())
                if QColor.fromRgba(image.pixel(x, y)).alpha() > 0
            )

        badge_edge = right_edge(render(badge))
        plain_edge = right_edge(render(plain))
        # Font hinting differs by a pixel between platforms; what matters is
        # that the custom split drawing stays inside the pill and matches the
        # normal centred label's extent.
        self.assertLessEqual(abs(badge_edge - plain_edge), 1)
        self.assertLess(badge_edge, 118)
        badge.deleteLater()
        plain.deleteLater()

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

            # Card glow comes from the lightweight violet border and gradient;
            # per-card drop-shadow effects offscreen every card while scrolling.
            self.assertIsNone(window.current_card.graphicsEffect())
            self.assertIn("rgba(190, 152, 236, 125)", window.styleSheet())

            # The compact layout stacks rows so the window can shrink to
            # 640x480 without clipping, and the logo yields below 720 px.
            self.assertEqual(window.minimumWidth(), 640)
            self.assertEqual(window.minimumHeight(), 480)
            window.resize(700, 720)
            self.app.processEvents()
            window.resize(560, 720)
            self.app.processEvents()
            self.assertGreaterEqual(window.width(), window.minimumWidth())
            self.assertLess(window.width(), 720)
            self.assertFalse(logo.isVisible())
            window.resize(900, 720)
            self.app.processEvents()
            self.assertTrue(logo.isVisible())
        finally:
            window.close()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
