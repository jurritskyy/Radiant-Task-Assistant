"""Activation SFX visibility has to stay in sync on tabs that are not active."""

import unittest
from types import SimpleNamespace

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


if __name__ == "__main__":
    unittest.main()
