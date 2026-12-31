"""Theme switching crossfade and theme selector swatch motion."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import roblox_task_assistant_qt as qt
import rta_theme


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


class ThemeTransitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        rta_theme.set_current_theme("amethyst")
        self.addCleanup(rta_theme.set_current_theme, "amethyst")

    def _window(self, show=True):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(900, 720)
        if show:
            window.show()
            self.app.processEvents()
        self.addCleanup(self._close, window)
        return window

    def _close(self, window):
        window.stop_autoclicker()
        window.close()
        self.app.processEvents()

    def test_apply_theme_crossfades_and_cleans_up(self):
        window = self._window()
        window.apply_theme("amethyst")
        self.assertIsNone(getattr(window, "_theme_transition", None))

        window.apply_theme("quartz")
        overlay = window._theme_transition
        self.assertTrue(overlay.isVisible())
        self.assertTrue(
            overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        )
        self.assertGreater(overlay.snapshotOpacity, 0.0)
        self.assertFalse(overlay._snapshot.isNull())
        self.assertEqual(rta_theme.current_theme().key, "quartz")

        QTest.qWait(qt.ThemeTransitionOverlay.FADE_MS + 250)
        self.assertFalse(overlay.isVisible())
        self.assertEqual(overlay.snapshotOpacity, 0.0)
        self.assertTrue(overlay._snapshot.isNull())
        self.assertEqual(rta_theme.current_theme().key, "quartz")

    def test_rapid_switches_reuse_one_overlay(self):
        window = self._window()
        for key in ("quartz", "obsidian", "onyx"):
            window.apply_theme(key)
        overlays = window.findChildren(qt.ThemeTransitionOverlay)
        self.assertEqual(len(overlays), 1)
        self.assertTrue(overlays[0].isVisible())
        QTest.qWait(qt.ThemeTransitionOverlay.FADE_MS + 250)
        self.assertFalse(overlays[0].isVisible())
        self.assertEqual(rta_theme.current_theme().key, "onyx")

    def test_hidden_window_switches_without_a_snapshot(self):
        window = self._window(show=False)
        window.apply_theme("quartz")
        self.assertIsNone(getattr(window, "_theme_transition", None))
        self.assertEqual(rta_theme.current_theme().key, "quartz")

    def test_picker_preview_and_cancel_both_crossfade(self):
        window = self._window()

        def fake_cancel(dialog):
            next(
                button
                for button in dialog.findChildren(qt.ThemeSwatchButton)
                if button._theme.key == "quartz"
            ).click()
            self.assertEqual(rta_theme.current_theme().key, "quartz")
            self.assertTrue(window._theme_transition.isVisible())
            return dialog.reject()

        with patch.object(qt.InWindowDialog, "exec", fake_cancel):
            window.show_theme_picker()
        self.assertEqual(rta_theme.current_theme().key, "amethyst")
        QTest.qWait(qt.ThemeTransitionOverlay.FADE_MS + 250)
        self.assertFalse(window._theme_transition.isVisible())


class ThemeSwatchMotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _swatch(self, key="quartz"):
        button = qt.ThemeSwatchButton(rta_theme.THEMES[key])
        self.addCleanup(button.deleteLater)
        return button

    def test_selection_ring_fades_in_and_out(self):
        button = self._swatch()
        self.assertEqual(button.selectionLevel, 0.0)
        button.setChecked(True)
        QTest.qWait(qt.ThemeSwatchButton.SELECT_MS + 120)
        self.assertAlmostEqual(button.selectionLevel, 1.0, places=2)
        button.setChecked(False)
        QTest.qWait(qt.ThemeSwatchButton.SELECT_MS + 120)
        self.assertAlmostEqual(button.selectionLevel, 0.0, places=2)

    def test_hover_outline_fades_in_and_out(self):
        button = self._swatch()
        button.show()
        self.app.processEvents()
        button.enterEvent(QEnterEvent(QPointF(8, 8), QPointF(8, 8), QPointF(8, 8)))
        QTest.qWait(qt.ThemeSwatchButton.HOVER_MS + 120)
        self.assertAlmostEqual(button.hoverLevel, 1.0, places=2)
        button.leaveEvent(QEvent(QEvent.Type.Leave))
        QTest.qWait(qt.ThemeSwatchButton.HOVER_MS + 120)
        self.assertAlmostEqual(button.hoverLevel, 0.0, places=2)

    def test_swatch_paints_at_animation_extremes(self):
        button = self._swatch("amethyst")
        button.show()
        button.setChecked(True)
        QTest.qWait(qt.ThemeSwatchButton.SELECT_MS + 120)
        button.grab()
        button.setChecked(False)
        QTest.qWait(qt.ThemeSwatchButton.SELECT_MS + 120)
        button.grab()
        self.assertFalse(button.isChecked())


if __name__ == "__main__":
    unittest.main()
