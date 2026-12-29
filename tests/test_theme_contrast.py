"""Theme-specific logo contrast and neutral Quartz buttons."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication

import rta_theme


class ThemeLogoAndButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _luminance(color):
        return (
            0.2126 * color.red()
            + 0.7152 * color.green()
            + 0.0722 * color.blue()
        )

    def test_monochrome_marks_contrast_with_their_backgrounds(self):
        for key in ("quartz", "obsidian", "onyx"):
            with self.subTest(theme=key):
                theme = rta_theme.THEMES[key]
                logo = rta_theme.themed_logo(theme)
                self.assertFalse(logo.isNull())
                image = logo.toImage().convertToFormat(
                    QImage.Format.Format_ARGB32
                )
                luminances = [
                    self._luminance(image.pixelColor(x, y))
                    for y in range(image.height())
                    for x in range(image.width())
                    if image.pixelColor(x, y).alpha() >= 200
                ]
                self.assertTrue(luminances)
                # Opaque core pixels, rather than antialiased transparent edges,
                # must sit on the opposite side of the background's brightness.
                logo_luminance = sum(luminances) / len(luminances)
                background = self._luminance(
                    rta_theme.qcolor(theme.backdrop_top)
                )
                self.assertGreater(abs(logo_luminance - background), 65)

    def test_quartz_action_buttons_are_grey(self):
        theme = rta_theme.QUARTZ
        for value in (
            theme.action_button,
            theme.action_button_hover,
            theme.action_button_pressed,
        ):
            red, green, blue = rta_theme._rgb(value)
            self.assertLess(max(red, green, blue) - min(red, green, blue), 20)
        self.assertEqual(theme.action_button_text, "#FFFFFF")

        css = rta_theme.stylesheet(theme)
        self.assertIn(
            "QPushButton#primaryButton { background: #96969F; color: #FFFFFF;",
            css,
        )
        self.assertIn(
            "QPushButton#primaryButton:hover { background: #7F7F89; }", css
        )

    def test_other_action_buttons_keep_their_accent(self):
        for key, theme in rta_theme.THEMES.items():
            if key == "quartz":
                continue
            with self.subTest(theme=key):
                self.assertEqual(theme.action_button, theme.accent)
                self.assertEqual(theme.action_button_hover, theme.accent_hover)


if __name__ == "__main__":
    unittest.main()
