"""Compact-window responsive layout without clipping or overlap."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QBoxLayout, QLabel, QWidget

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


class ResponsiveLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.show()
        self.app.processEvents()
        QTest.qWait(120)
        self.addCleanup(self._close, window)
        return window

    def _close(self, window):
        window.stop_autoclicker()
        window.close()
        self.app.processEvents()

    def _shrink_to_compact(self, window):
        # Cross the 720 px breakpoint first so the header logo yields and the
        # compact minimum size hint applies.
        window.resize(700, 520)
        self.app.processEvents()
        window.resize(640, 480)
        self.app.processEvents()
        QTest.qWait(120)

    def _scroll_for(self, window, tab_name):
        return window.main_scroll if tab_name == "Desk Assistant" else window.tab_scrolls[tab_name]

    def _assert_content_fits(self, window, tab_name):
        scroll = self._scroll_for(window, tab_name)
        content = scroll.widget()
        minimum = content.minimumSizeHint().width()
        if minimum > content.width():
            offenders = []
            for child in content.findChildren(QWidget):
                if not child.isVisible():
                    continue
                child_minimum = child.minimumSizeHint().width()
                text = ""
                if hasattr(child, "text") and callable(getattr(child, "text")):
                    text = str(child.text())[:60]
                if child_minimum > content.width():
                    offenders.append(
                        (child_minimum, child.metaObject().className(), child.objectName(), text)
                    )
            offenders.sort(reverse=True)
            diagnostics = []
            for child in content.findChildren(QWidget):
                if not child.isVisible():
                    continue
                child_minimum = child.minimumSizeHint().width()
                if child_minimum < 100:
                    continue
                text = ""
                if hasattr(child, "text") and callable(getattr(child, "text")):
                    text = str(child.text())[:32]
                parent_name = (
                    child.parentWidget().objectName()
                    if child.parentWidget() is not None else ""
                )
                diagnostics.append(
                    (
                        child_minimum,
                        child.sizeHint().width(),
                        child.width(),
                        child.metaObject().className(),
                        child.objectName(),
                        parent_name,
                        text,
                    )
                )
            diagnostics.sort(reverse=True)
            self.fail(
                f"{tab_name} content needs {minimum}px but is {content.width()}px wide; "
                f"widest widgets: {offenders[:8]}; "
                f"layout: {diagnostics[:18]}"
            )
        self.assertLessEqual(content.layout().minimumSize().width(), content.width())
        self.assertLessEqual(content.width(), scroll.viewport().width())

    def test_window_reaches_and_clamps_at_compact_minimum(self):
        window = self._window()
        self.assertEqual((window.minimumWidth(), window.minimumHeight()), (640, 480))
        self._shrink_to_compact(window)
        self.assertEqual((window.width(), window.height()), (640, 480))

        window.resize(400, 300)
        self.app.processEvents()
        self.assertEqual((window.width(), window.height()), (640, 480))
        for tab_name in ("Desk Assistant", "Autoclicker", "Macro Recorder"):
            window.open_tab(tab_name)
            self.app.processEvents()
            QTest.qWait(420)
            self._assert_content_fits(window, tab_name)

    def test_compact_lazy_tabs_stack_controls_without_clipping(self):
        window = self._window()
        self._shrink_to_compact(window)

        window.open_tab("Desk Assistant")
        self.app.processEvents()
        QTest.qWait(420)
        self._assert_content_fits(window, "Desk Assistant")
        note = next(
            label for label in window.log_card.findChildren(QLabel)
            if label.text() == "Keep Roblox in front for actions"
        )
        self.assertGreater(note.width(), 0)
        self.assertGreaterEqual(note.width(), note.sizeHint().width())

        # Pages are built lazily in this test, so opening them while already
        # compact must apply the stacked layout immediately.
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(420)
        self._assert_content_fits(window, "Autoclicker")
        self.assertEqual(
            window.autoclicker_options_layout.direction(),
            QBoxLayout.Direction.TopToBottom,
        )
        repeat_card = window.repeat_count_option_card
        self.assertLessEqual(
            repeat_card.geometry().right(), repeat_card.parentWidget().width()
        )

        window.open_tab("Macro Recorder")
        self.app.processEvents()
        QTest.qWait(420)
        self._assert_content_fits(window, "Macro Recorder")
        self.assertTrue(window._macro_run_compact)
        buttons = window.macro_run_buttons
        for button in buttons:
            self.assertGreaterEqual(button.width(), button.sizeHint().width())
            self.assertLessEqual(button.geometry().right(), window.width())
        for index, button in enumerate(buttons):
            for other in buttons[index + 1:]:
                overlap = button.geometry().intersected(other.geometry())
                self.assertFalse(overlap.width() > 0 and overlap.height() > 0)
        # Recording controls sit on the first row and playback on the second.
        self.assertEqual(buttons[0].y(), buttons[1].y())
        self.assertEqual(buttons[2].y(), buttons[3].y())
        self.assertGreater(buttons[2].y(), buttons[0].y())

    def test_theme_button_sits_quietly_in_the_tab_bar(self):
        window = self._window()
        for tab_name in ("Autoclicker", "Macro Recorder"):
            window.open_tab(tab_name)
            self.app.processEvents()
        theme = window.theme_button
        self.assertIsNotNone(theme)
        self.assertEqual(theme.objectName(), "navThemeButton")
        self.assertEqual(theme.text(), "Theme")
        self.assertTrue(theme.isVisible())
        tab = window.tab_buttons["Desk Assistant"]
        self.assertLess(theme.height(), tab.height())
        self.assertGreater(theme.geometry().left(), tab.geometry().right())
        self.assertEqual(len(window.footer_rows), 3)
        for footer_row in window.footer_rows:
            labels = [
                footer_row.itemAt(index).widget().text()
                for index in range(footer_row.count())
                if footer_row.itemAt(index).widget() is not None
                and hasattr(footer_row.itemAt(index).widget(), "text")
            ]
            self.assertNotIn("Theme", labels)

    def test_repeat_count_option_stacks_when_metrics_need_more_room(self):
        window = self._window()
        self._shrink_to_compact(window)
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(420)
        with patch.object(qt.TaskAssistantWindow, "REPEAT_OPTION_COMPACT_ROOM", 0):
            window._refresh_repeat_option_widths()
            self.app.processEvents()
            self.assertTrue(window._repeat_options_stacked)
            self.assertIn("\n", window.repeat_count_mode.text())
            self.assertEqual(
                window.repeat_count_mode.accessibleName(),
                "Repeat a set number of times",
            )
            option_card = window.repeat_count_option_card
            self.assertLessEqual(option_card.geometry().right(), option_card.parentWidget().width())
            self.assertLessEqual(
                window.repeat_count_field.geometry().right(), option_card.width()
            )
            self.assertIs(
                window.repeat_count_clicks_label.parentWidget(), option_card
            )
            self._assert_content_fits(window, "Autoclicker")
        with patch.object(
            qt.TaskAssistantWindow, "REPEAT_OPTION_COMPACT_ROOM", 100000
        ):
            window._refresh_repeat_option_widths()
            self.app.processEvents()
            self.assertFalse(window._repeat_options_stacked)
            self.assertEqual(
                window.repeat_count_mode.text(), "Repeat a set number of times"
            )
            self.assertIsNot(
                window.repeat_count_clicks_label.parentWidget(),
                window.repeat_count_option_card,
            )
            self._assert_content_fits(window, "Autoclicker")
        window._refresh_repeat_option_widths()
        self.app.processEvents()
        self._assert_content_fits(window, "Autoclicker")

    def test_resizing_back_to_wide_restores_side_by_side_layout(self):
        window = self._window()
        self._shrink_to_compact(window)
        window.open_tab("Autoclicker")
        self.app.processEvents()
        QTest.qWait(420)
        self.assertEqual(
            window.autoclicker_options_layout.direction(),
            QBoxLayout.Direction.TopToBottom,
        )
        window.open_tab("Macro Recorder")
        self.app.processEvents()
        QTest.qWait(420)
        self.assertTrue(window._macro_run_compact)

        window.resize(920, 720)
        self.app.processEvents()
        QTest.qWait(160)
        self.assertEqual(
            window.autoclicker_options_layout.direction(),
            QBoxLayout.Direction.LeftToRight,
        )
        self.assertFalse(window._macro_run_compact)
        buttons = window.macro_run_buttons
        self.assertEqual(len({button.y() for button in buttons}), 1)
        self._assert_content_fits(window, "Macro Recorder")


if __name__ == "__main__":
    unittest.main()
