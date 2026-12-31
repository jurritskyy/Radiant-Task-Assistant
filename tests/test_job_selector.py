"""Job selector placeholder lists Fintech and the upcoming Edy's job."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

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


class JobSelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _window(self):
        settings = _FakeSettings({"developer_tools_enabled": True})
        with patch.object(qt, "QSettings", return_value=settings):
            window = qt.TaskAssistantWindow()
        self.addCleanup(window.close)
        return window

    def test_selector_shows_supported_job_and_wip_placeholder(self):
        window = self._window()
        combo = window.job_combo
        self.assertEqual(combo.objectName(), "jobCombo")
        self.assertEqual(combo.accessibleName(), "Job")
        self.assertEqual(combo.count(), 2)
        self.assertEqual(combo.currentIndex(), 0)
        self.assertEqual(combo.itemText(0), "Fintech")
        self.assertEqual(combo.itemData(0), "fintech")
        self.assertEqual(combo.itemText(1), "Edy's Guns & Ammo (coming soon)")
        self.assertEqual(combo.itemData(1), "edys-guns-ammo")
        self.assertTrue(combo.model().item(0).isEnabled())
        self.assertFalse(combo.model().item(1).isEnabled())
        self.assertEqual(window.job_wip_badge.text(), "WIP")
        self.assertEqual(window.job_summary.text(), "Fintech")

    def test_selector_is_collapsed_by_default_and_expands_from_header(self):
        window = self._window()
        self.assertFalse(window.job_expanded)
        self.assertTrue(window.job_body.isHidden())
        self.assertEqual(
            window.job_toggle_button.accessibleName(), "Expand job selector"
        )
        window.toggle_job_selector()
        self.assertTrue(window.job_expanded)
        self.assertFalse(window.job_body.isHidden())
        self.assertEqual(
            window.job_toggle_button.accessibleName(), "Collapse job selector"
        )
        window.toggle_job_selector()
        self.assertFalse(window.job_expanded)
        self.assertTrue(window.job_toggle_button.accessibleName().startswith("Expand"))


if __name__ == "__main__":
    unittest.main()
