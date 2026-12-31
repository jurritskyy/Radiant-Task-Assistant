"""Modal backdrop/dialog motion and external Releases warning."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEasingCurve, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QVBoxLayout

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


class ModalMotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        window.resize(900, 720)
        window.show()
        self.app.processEvents()
        self.addCleanup(self._close, window)
        return window

    def _close(self, window):
        window.stop_autoclicker()
        window.close()
        self.app.processEvents()

    def test_modal_backdrop_fades_blur_in_and_out(self):
        window = self._window()
        backdrop = qt.ModalBackdrop(window)
        backdrop.resize(window.size())
        backdrop.refresh()
        backdrop.show()
        backdrop.start_fade()
        self.assertIsNotNone(backdrop._fade_animation)
        QTest.qWait(qt.ModalBackdrop.FADE_IN_MS + 180)
        self.assertGreater(backdrop._fade, 0.95)

        fade_out = backdrop.create_fade_animation(
            0.0, qt.ModalBackdrop.FADE_OUT_MS, QEasingCurve.Type.InCubic
        )
        fade_out.start()
        QTest.qWait(qt.ModalBackdrop.FADE_OUT_MS + 120)
        self.assertLess(backdrop._fade, 0.05)
        backdrop.hide()
        backdrop.deleteLater()

    def test_dialog_window_animates_in_keeps_result_and_animates_out(self):
        window = self._window()
        dialog = qt.InWindowDialog(window)
        dialog.setFixedWidth(340)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Animated dialog", objectName="promptTitle"))

        states = {}

        def inspect_open():
            effect = dialog.graphicsEffect()
            states["effect"] = isinstance(effect, qt.DialogRevealEffect)
            states["progress"] = (
                effect.revealProgress if states["effect"] else 0.0
            )
            backdrop = dialog._backdrop
            states["backdrop"] = backdrop is not None
            states["fade"] = backdrop._fade if backdrop is not None else 0.0
            states["backdrop_animation"] = bool(
                backdrop is not None and backdrop._fade_animation is not None
            )
            dialog.accept()

        def inspect_close():
            states["closing"] = dialog._closing
            states["close_animation"] = dialog._dialog_animation is not None

        safety = QTimer(dialog)
        safety.setSingleShot(True)
        safety.timeout.connect(dialog.reject)
        safety.start(2500)
        QTimer.singleShot(420, inspect_open)
        QTimer.singleShot(455, inspect_close)
        try:
            result = dialog.exec()
        finally:
            safety.stop()

        self.assertEqual(result, QDialog.DialogCode.Accepted)
        self.assertTrue(states["effect"])
        self.assertGreater(states["progress"], 0.25)
        self.assertTrue(states["backdrop"])
        self.assertGreater(states["fade"], 0.25)
        self.assertTrue(states["backdrop_animation"])
        self.assertTrue(states["closing"])
        self.assertTrue(states["close_animation"])
        self.assertFalse(dialog.isVisible())
        self.assertIsNone(dialog.graphicsEffect())
        self.assertIsNone(dialog._backdrop)
        self.assertFalse(dialog._closing)
        self.assertTrue(window.centralWidget().isEnabled())

    def test_releases_warns_about_redirect_before_opening_browser(self):
        window = self._window()
        with patch.object(
            qt, "ask_app_confirmation", return_value=False
        ) as confirm, patch.object(
            qt.QDesktopServices, "openUrl", return_value=True
        ) as open_url:
            self.assertFalse(window.open_releases())
            confirm.assert_called_once()
            title = confirm.call_args.args[1]
            message = confirm.call_args.args[2]
            self.assertIn("GitHub", title)
            self.assertIn("redirect", message.lower())
            self.assertIn("GitHub", message)
            open_url.assert_not_called()

        with patch.object(
            qt, "ask_app_confirmation", return_value=True
        ) as confirm, patch.object(
            qt.QDesktopServices, "openUrl", return_value=True
        ) as open_url:
            self.assertTrue(window.open_releases())
            confirm.assert_called_once()
            open_url.assert_called_once()
            self.assertEqual(
                open_url.call_args.args[0].toString(),
                f"{qt.GITHUB_REPOSITORY_URL}/releases",
            )

    def test_footer_and_update_menu_releases_buttons_use_warning(self):
        window = self._window()
        opened = []
        with patch.object(
            qt, "open_releases_with_warning",
            side_effect=lambda parent: opened.append(parent) or True,
        ):
            window.open_tab("Autoclicker")
            self.app.processEvents()
            QTest.qWait(450)
            window.open_tab("Macro Recorder")
            self.app.processEvents()
            QTest.qWait(450)
            buttons = [
                button for button in window.findChildren(qt.AnimatedButton)
                if button.text().startswith("Releases")
            ]
            self.assertGreaterEqual(len(buttons), 3)
            for button in buttons:
                button.click()
            self.assertEqual(opened, [window] * len(buttons))

            opened.clear()

            def fake_exec(dialog):
                button = next(
                    button for button in dialog.findChildren(qt.AnimatedButton)
                    if button.text().startswith("Releases")
                )
                button.click()
                return QDialog.DialogCode.Rejected

            with patch.object(qt.InWindowDialog, "exec", fake_exec):
                window.show_update_settings()
            self.assertEqual(opened, [window])

    def test_theme_picker_cancel_restores_previous_theme(self):
        window = self._window()
        rta_theme.set_current_theme("amethyst")
        window.apply_theme("amethyst")
        self.addCleanup(rta_theme.set_current_theme, "amethyst")

        def find_button(dialog, text):
            return next(
                button
                for button in dialog.findChildren(qt.AnimatedButton)
                if button.text() == text
            )

        def fake_cancel(dialog):
            swatches = dialog.findChildren(qt.ThemeSwatchButton)
            amethyst = next(button for button in swatches if button._theme.key == "amethyst")
            quartz = next(button for button in swatches if button._theme.key == "quartz")
            self.assertTrue(amethyst.is_default)
            self.assertIn("(default)", amethyst.accessibleName())
            self.assertFalse(quartz.is_default)
            quartz.click()
            self.assertEqual(rta_theme.current_theme().key, "quartz")
            find_button(dialog, "Cancel").click()
            return dialog.result()

        with patch.object(qt.InWindowDialog, "exec", fake_cancel):
            window.show_theme_picker()
        self.assertEqual(rta_theme.current_theme().key, "amethyst")

        def fake_done(dialog):
            next(
                button
                for button in dialog.findChildren(qt.ThemeSwatchButton)
                if button._theme.key == "quartz"
            ).click()
            find_button(dialog, "Apply").click()
            return dialog.result()

        with patch.object(qt.InWindowDialog, "exec", fake_done):
            window.show_theme_picker()
        self.assertEqual(rta_theme.current_theme().key, "quartz")


if __name__ == "__main__":
    unittest.main()
