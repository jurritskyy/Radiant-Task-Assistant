"""Developer tools expand/collapse motion and restart-button fade."""

import os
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


class DeveloperControlsAnimationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self, developer_enabled=True, **extra_settings):
        settings = _FakeSettings(
            {"developer_tools_enabled": developer_enabled, **extra_settings}
        )
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(900, 720)
        window.show()
        self.app.processEvents()

        def cleanup():
            window.close()
            self.app.processEvents()

        self.addCleanup(cleanup)
        return window

    def test_toggling_developer_tools_animates_sections_and_restart(self):
        window = self._window(True)
        clip = window.automatic_clip
        restart = window.restart_buttons[0]
        self.assertTrue(clip.isVisible())
        start_height = clip.height()
        self.assertGreater(start_height, 0)

        window.developer_check.setChecked(False)
        self.app.processEvents()
        self.assertTrue(clip.isVisible())
        self.assertIn(clip, window._developer_content_animations)
        self.assertTrue(restart.isVisible())
        self.assertIn(restart, window._restart_fade_animations)

        QTest.qWait(120)
        self.assertGreater(clip.height(), 0)
        self.assertLess(clip.height(), start_height)

        QTest.qWait(300)
        self.assertTrue(clip.isVisible())
        self.assertFalse(clip.isEnabled())
        self.assertEqual(clip.height(), 0)
        self.assertEqual(clip.maximumHeight(), 0)
        self.assertEqual(clip.layout().itemAt(0).widget().minimumHeight(), 0)
        self.assertNotIn(clip, window._developer_content_animations)
        self.assertFalse(restart.isVisible())
        self.assertIsNone(restart.graphicsEffect())
        self.assertNotIn(restart, window._restart_fade_animations)

        window.developer_check.setChecked(True)
        self.app.processEvents()
        self.assertTrue(clip.isVisible())
        self.assertTrue(clip.isEnabled())
        self.assertIn(clip, window._developer_content_animations)
        self.assertIn(restart, window._restart_fade_animations)

        QTest.qWait(400)
        self.assertTrue(clip.isVisible())
        self.assertEqual(clip.height(), start_height)
        self.assertEqual(clip.maximumHeight(), 16777215)
        self.assertEqual(clip.layout().itemAt(0).widget().minimumHeight(), 0)
        self.assertTrue(restart.isVisible())
        self.assertIsNone(restart.graphicsEffect())
        self.assertNotIn(clip, window._developer_content_animations)

    def test_reversing_collapse_resumes_from_current_height(self):
        window = self._window(True)
        clip = window.automatic_clip
        expanded_height = clip.height()

        window.developer_check.setChecked(False)
        QTest.qWait(160)
        interrupted_height = clip.height()
        self.assertGreater(interrupted_height, 0)
        self.assertLess(interrupted_height, expanded_height)

        window.developer_check.setChecked(True)
        self.app.processEvents()
        self.assertIn(clip, window._developer_content_animations)
        self.assertLessEqual(abs(clip.height() - interrupted_height), 1)
        self.assertLessEqual(clip.maximumHeight(), interrupted_height + 1)

        QTest.qWait(400)
        self.assertTrue(clip.isVisible())
        self.assertEqual(clip.height(), expanded_height)
        self.assertEqual(clip.maximumHeight(), 16777215)
        self.assertNotIn(clip, window._developer_content_animations)

    def test_parent_layout_tracks_developer_transition_each_frame(self):
        window = self._window(True, shortcut_sound_enabled=True)
        clip = window.automatic_clip
        log_clip = window.log_clip
        card = clip.parentWidget()
        content = window.main_content
        expanded_clip = clip.height()
        expanded_card = card.height()
        expanded_log = log_clip.height()
        expanded_content = content.height()
        self.assertGreater(expanded_content, window.main_scroll.viewport().height())

        window.developer_check.setChecked(False)
        self.app.processEvents()
        self.assertIn(clip, window._developer_content_animations)
        self.assertIn(log_clip, window._developer_content_animations)
        previous = None
        for _ in range(30):
            QTest.qWait(15)
            # Deliver any pending layout request from the last animation tick
            # before sampling, so a slow frame cannot compare new clip height
            # with the previous card height.
            self.app.processEvents()
            current = (
                clip.height(), card.height(), log_clip.height(), content.height()
            )
            if previous is not None:
                for value, prior in zip(current, previous):
                    self.assertLessEqual(value, prior)
            self.assertEqual(
                expanded_card - card.height(), expanded_clip - clip.height()
            )
            self.assertEqual(
                expanded_content - content.height(),
                (expanded_card - card.height())
                + (expanded_log - log_clip.height()),
            )
            previous = current
        self.assertEqual(clip.height(), 0)
        self.assertEqual(clip.maximumHeight(), 0)

    def test_inactive_tab_sections_update_without_waiting_for_animation(self):
        window = self._window(True)
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(450)
        autoclick_clip = window.autoclick_log_clip
        self.assertTrue(autoclick_clip.isVisible())
        window.open_tab("Desk Assistant")
        self.app.processEvents()
        QTest.qWait(450)

        window.developer_check.setChecked(False)
        self.app.processEvents()
        self.assertTrue(autoclick_clip.isHidden())
        self.assertNotIn(autoclick_clip, window._developer_content_animations)
        self.assertIn(window.automatic_clip, window._developer_content_animations)
        QTest.qWait(400)

        window.developer_check.setChecked(True)
        self.app.processEvents()
        self.assertFalse(autoclick_clip.isHidden())
        self.assertNotIn(autoclick_clip, window._developer_content_animations)
        self.assertIn(window.automatic_clip, window._developer_content_animations)
        QTest.qWait(400)
        self.assertFalse(autoclick_clip.isHidden())
        self.assertTrue(window.automatic_clip.isVisible())
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(450)
        self.assertTrue(autoclick_clip.isVisible())


if __name__ == "__main__":
    unittest.main()
