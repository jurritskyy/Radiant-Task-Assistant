"""Release-notes links, pages, and heading anchors."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QUrl

import roblox_task_assistant_qt as qt

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class _EndBlock:
    def isValid(self):
        return False


class _FakeBlock:
    def __init__(self, text, heading=0, next_block=None):
        self._text = text
        self._heading = heading
        self._next = next_block if next_block is not None else _EndBlock()

    def text(self):
        return self._text

    def blockFormat(self):
        return SimpleNamespace(headingLevel=lambda: self._heading)

    def isValid(self):
        return True

    def next(self):
        return self._next


class ChangelogAnchorTests(unittest.TestCase):
    def test_internal_link_scrolls_to_matching_heading(self):
        tail = _FakeBlock("Afterward")
        heading = _FakeBlock("Pre-release history", heading=2, next_block=tail)
        intro = _FakeBlock("Intro", next_block=heading)
        document = SimpleNamespace(begin=lambda: intro)

        class _Bar:
            def __init__(self):
                self._value = 20

            def minimum(self):
                return 0

            def maximum(self):
                return 500

            def value(self):
                return self._value

            def setValue(self, value):
                self._value = max(0, min(500, value))

        bar = _Bar()
        selected = []
        viewer = SimpleNamespace(
            document=lambda: document,
            setTextCursor=selected.append,
            ensureCursorVisible=lambda: None,
            verticalScrollBar=lambda: bar,
            cursorRect=lambda _cursor: SimpleNamespace(top=lambda: 60),
        )
        with patch.object(qt, "QTextCursor", side_effect=lambda block: SimpleNamespace(block=block)):
            qt.TaskAssistantWindow._scroll_changelog_to_anchor(
                SimpleNamespace(), viewer, QUrl("#pre-release-history")
            )

        self.assertEqual(len(selected), 1)
        self.assertIs(selected[0].block, heading)
        self.assertEqual(bar.value(), 68)

    def test_unknown_anchor_does_nothing(self):
        intro = _FakeBlock("Intro")
        document = SimpleNamespace(begin=lambda: intro)
        selected = []
        viewer = SimpleNamespace(
            document=lambda: document,
            setTextCursor=selected.append,
            ensureCursorVisible=lambda: self.fail("should not scroll"),
            verticalScrollBar=lambda: self.fail("should not scroll"),
            cursorRect=lambda _cursor: self.fail("should not measure"),
        )
        with patch.object(qt, "QTextCursor", side_effect=AssertionError("should not create cursor")):
            qt.TaskAssistantWindow._scroll_changelog_to_anchor(
                SimpleNamespace(), viewer, QUrl("#missing")
            )
        self.assertEqual(selected, [])


class ChangelogNavigationTests(unittest.TestCase):
    def test_pre_release_history_anchor_opens_history_page(self):
        opened = []
        window = SimpleNamespace(
            open_pre_release_history=lambda: opened.append(True),
            _scroll_changelog_to_anchor=lambda *_: self.fail("should not scroll"),
        )
        qt.TaskAssistantWindow._handle_changelog_link(
            window, object(), QUrl("#pre-release-history")
        )
        self.assertEqual(opened, [True])

    def test_pre_release_history_file_link_opens_history_page(self):
        opened = []
        window = SimpleNamespace(
            open_pre_release_history=lambda: opened.append(True),
            _scroll_changelog_to_anchor=lambda *_: self.fail("should not scroll"),
        )
        qt.TaskAssistantWindow._handle_changelog_link(
            window, object(), QUrl("CHANGELOG-PRE-RELEASE.md")
        )
        self.assertEqual(opened, [True])

    def test_other_fragment_links_scroll_current_viewer(self):
        scrolled = []
        window = SimpleNamespace(
            open_pre_release_history=lambda: self.fail("should not open history"),
            _scroll_changelog_to_anchor=lambda viewer, url: scrolled.append((viewer, url)),
        )
        viewer = object()
        qt.TaskAssistantWindow._handle_changelog_link(window, viewer, QUrl("#1-0-8"))
        self.assertEqual(scrolled[0][0], viewer)
        self.assertEqual(scrolled[0][1].toString(), "#1-0-8")

    def test_main_changelog_links_to_detailed_history_file(self):
        changelog = (PROJECT_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("(CHANGELOG-PRE-RELEASE.md)", changelog)

    def test_detailed_history_file_has_full_pre_release_notes(self):
        history = (PROJECT_ROOT / "CHANGELOG-PRE-RELEASE.md").read_text(encoding="utf-8")
        self.assertTrue(history.startswith("# Pre-release history\n"))
        self.assertIn("## 0.6.11", history)
        self.assertIn("## 0.4.0", history)
        self.assertIn("Earlier versions (mostly lost)", history)
        self.assertNotIn("\n## 1.0.0", history)


if __name__ == "__main__":
    unittest.main()
