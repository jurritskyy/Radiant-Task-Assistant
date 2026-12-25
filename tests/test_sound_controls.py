"""Activation SFX visibility has to stay in sync on tabs that are not active."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import roblox_task_assistant_qt as qt


class _FakeWidget:
    def __init__(self, *, visible, hidden=None):
        self.visible = visible
        self.hidden = (not visible) if hidden is None else hidden
        self.visible_calls = []
        self.min_height = None
        self.max_height = None

    def isVisible(self):
        return self.visible

    def isHidden(self):
        return self.hidden

    def setVisible(self, visible):
        self.visible_calls.append(visible)
        self.visible = visible
        self.hidden = not visible

    def setMinimumHeight(self, height):
        self.min_height = height

    def setMaximumHeight(self, height):
        self.max_height = height

    def setEnabled(self, enabled):
        self.enabled = bool(enabled)

    def setAttribute(self, *_args):
        pass


class SoundOptionsVisibilityTests(unittest.TestCase):
    def _window(self):
        refreshed = []
        window = SimpleNamespace(
            _sound_option_animations={},
            _refresh_widget_layouts=refreshed.append,
        )
        return window, refreshed

    def test_turning_sfx_off_closes_cards_on_inactive_tabs(self):
        window, refreshed = self._window()
        # isVisible is false because the tab page is hidden, but the card
        # itself is still marked shown after being expanded earlier.
        section = _FakeWidget(visible=False, hidden=False)
        content = _FakeWidget(visible=False, hidden=False)

        qt.TaskAssistantWindow._animate_sound_section(window, section, content, False)

        self.assertFalse(section.visible)
        self.assertTrue(section.hidden)
        self.assertEqual(section.visible_calls, [False])
        self.assertEqual(section.max_height, 16777215)
        self.assertEqual(content.max_height, 16777215)
        self.assertEqual(refreshed, [section])

    def test_turning_sfx_off_skips_cards_that_are_already_closed(self):
        window, refreshed = self._window()
        section = _FakeWidget(visible=False, hidden=True)
        content = _FakeWidget(visible=False, hidden=True)

        qt.TaskAssistantWindow._animate_sound_section(window, section, content, False)

        self.assertEqual(section.visible_calls, [])
        self.assertEqual(refreshed, [])


class SoundAnimationLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_sfx_transition_reflows_card_and_scroll_content_each_frame(self):
        settings = SimpleNamespace(
            value=lambda key, default=None: {
                "developer_tools_enabled": True,
                "shortcut_sound_enabled": True,
            }.get(key, default),
            setValue=lambda *_args: None,
            remove=lambda *_args: None,
            sync=lambda: None,
        )
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(900, 720)
        window.show()
        window.open_tab("Desk Assistant")
        self.app.processEvents()
        QTest.qWait(300)
        self.addCleanup(self._close, window)

        section = next(iter(window.sound_option_sections.values()))
        card = section.parentWidget()
        content = window.main_content
        expanded_section = section.height()
        expanded_card = card.height()
        expanded_content = content.height()
        self.assertGreater(expanded_content, window.main_scroll.viewport().height())

        window.shortcut_sound_checks[0].setChecked(False)
        self.app.processEvents()
        animation = window._sound_option_animations[section]
        previous = (section.height(), card.height(), content.height())
        for step in range(1, 9):
            animation.setCurrentTime(step * 40)
            self.app.processEvents()
            current = (section.height(), card.height(), content.height())
            for value, prior in zip(current, previous):
                self.assertLessEqual(value, prior)
            self.assertEqual(
                expanded_section - section.height(),
                expanded_card - card.height(),
            )
            self.assertEqual(
                expanded_section - section.height(),
                expanded_content - content.height(),
            )
            previous = current
        self.assertEqual(section.height(), 0)
        self.assertEqual(section.maximumHeight(), 0)
        self.assertFalse(section.isEnabled())
        self.assertTrue(section.isVisible())

        window.shortcut_sound_checks[0].setChecked(True)
        self.app.processEvents()
        animation = window._sound_option_animations[section]
        previous = (section.height(), card.height(), content.height())
        for step in range(1, 9):
            animation.setCurrentTime(step * 40)
            self.app.processEvents()
            current = (section.height(), card.height(), content.height())
            for value, prior in zip(current, previous):
                self.assertGreaterEqual(value, prior)
            self.assertEqual(
                section.height(),
                expanded_section + card.height() - expanded_card,
            )
            self.assertEqual(
                section.height(),
                expanded_section + content.height() - expanded_content,
            )
            previous = current
        self.assertEqual(section.height(), expanded_section)
        self.assertEqual(card.height(), expanded_card)
        self.assertEqual(content.height(), expanded_content)
        self.assertTrue(section.isEnabled())

    def _close(self, window):
        window.close()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
