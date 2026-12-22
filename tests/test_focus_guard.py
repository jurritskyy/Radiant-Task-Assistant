"""The autoclicker and macro recorder act only while RTA is not focused."""

import os
import time
import unittest
from types import MethodType, SimpleNamespace
from unittest.mock import patch

import roblox_task_assistant_qt as qt


class _FakeTimer:
    def __init__(self):
        self.started = []
        self.stopped = 0

    def start(self, delay):
        self.started.append(delay)

    def stop(self):
        self.stopped += 1


class RtaFrontmostTests(unittest.TestCase):
    def test_macos_uses_qt_application_state(self):
        front = SimpleNamespace(
            sharedWorkspace=lambda: SimpleNamespace(
                frontmostApplication=lambda: SimpleNamespace(
                    processIdentifier=lambda: 999999
                )
            )
        )
        app = SimpleNamespace(
            applicationState=lambda: qt.Qt.ApplicationState.ApplicationActive
        )
        with patch.object(qt.sys, "platform", "darwin"), patch.object(
            qt, "QApplication", SimpleNamespace(instance=lambda: app)
        ), patch.object(qt, "NSWorkspace", front):
            self.assertTrue(qt.rta_app_is_frontmost())
        app.applicationState = lambda: qt.Qt.ApplicationState.ApplicationInactive
        with patch.object(qt.sys, "platform", "darwin"), patch.object(
            qt, "QApplication", SimpleNamespace(instance=lambda: app)
        ), patch.object(qt, "NSWorkspace", front):
            self.assertFalse(qt.rta_app_is_frontmost())

    def test_macos_falls_back_to_frontmost_process_id(self):
        front = SimpleNamespace(
            sharedWorkspace=lambda: SimpleNamespace(
                frontmostApplication=lambda: SimpleNamespace(
                    processIdentifier=lambda: os.getpid()
                )
            )
        )
        with patch.object(qt.sys, "platform", "darwin"), patch.object(
            qt, "QApplication", SimpleNamespace(instance=lambda: None)
        ), patch.object(qt, "NSWorkspace", front):
            self.assertTrue(qt.rta_app_is_frontmost())

    def test_windows_compares_foreground_process_id(self):
        with patch.object(qt.sys, "platform", "win32"), patch.object(
            qt, "windows_foreground_process_id", lambda: os.getpid()
        ):
            self.assertTrue(qt.rta_app_is_frontmost())
        with patch.object(qt.sys, "platform", "win32"), patch.object(
            qt, "windows_foreground_process_id", lambda: 0
        ):
            self.assertFalse(qt.rta_app_is_frontmost())


class AutoclickerFocusGuardTests(unittest.TestCase):
    def _window(self, automatic=True):
        fake = SimpleNamespace(
            autoclicker_running=True,
            autoclicker_focus_paused=False,
            automatic=automatic,
            autoclick_count=0,
            mouse_button_combo=SimpleNamespace(currentText=lambda: "Left"),
            repeat_count_mode=SimpleNamespace(isChecked=lambda: False),
            repeat_count_field=SimpleNamespace(value=lambda: 100),
            autoclick_timer=_FakeTimer(),
            logs=[],
            badge_updates=0,
            stopped=None,
        )
        fake._autoclick_log_event = lambda message: fake.logs.append(message)
        fake._autoclick_interval_ms = lambda: 2500
        fake._update_status_badge = lambda: setattr(
            fake, "badge_updates", fake.badge_updates + 1
        )
        fake.stop_autoclicker = lambda reason=None: setattr(fake, "stopped", reason)
        return fake

    def test_clicks_wait_while_rta_is_frontmost_and_resume_when_unfocused(self):
        fake = self._window()
        clicks = []
        with patch.object(qt, "rta_app_is_frontmost", return_value=True), patch.object(
            qt.pyautogui, "mouseDown", side_effect=lambda **kw: clicks.append("down")
        ), patch.object(
            qt.pyautogui, "mouseUp", side_effect=lambda **kw: clicks.append("up")
        ):
            qt.TaskAssistantWindow._autoclick_tick(fake)
            qt.TaskAssistantWindow._autoclick_tick(fake)
        self.assertEqual(clicks, [])
        self.assertEqual(fake.autoclick_count, 0)
        self.assertTrue(fake.autoclicker_focus_paused)
        self.assertEqual(
            fake.autoclick_timer.started,
            [qt.FOCUS_GUARD_POLL_MS, qt.FOCUS_GUARD_POLL_MS],
        )
        self.assertEqual(
            sum("Paused while RTA is in front" in line for line in fake.logs), 1
        )
        with patch.object(qt, "rta_app_is_frontmost", return_value=False), patch.object(
            qt.pyautogui, "mouseDown", side_effect=lambda **kw: clicks.append("down")
        ), patch.object(
            qt.pyautogui, "mouseUp", side_effect=lambda **kw: clicks.append("up")
        ):
            qt.TaskAssistantWindow._autoclick_tick(fake)
        self.assertEqual(clicks, ["down", "up"])
        self.assertEqual(fake.autoclick_count, 1)
        self.assertFalse(fake.autoclicker_focus_paused)
        self.assertEqual(fake.autoclick_timer.started[-1], 2500)
        self.assertIn("Autoclicker resumed.", fake.logs)

    def test_monitor_only_mode_also_pauses_while_rta_is_frontmost(self):
        fake = self._window(automatic=False)
        with patch.object(qt, "rta_app_is_frontmost", return_value=True):
            qt.TaskAssistantWindow._autoclick_tick(fake)
        self.assertEqual(fake.autoclick_count, 0)
        self.assertEqual(fake.autoclick_timer.started, [qt.FOCUS_GUARD_POLL_MS])


class MacroRecordingFocusGuardTests(unittest.TestCase):
    def _window(self):
        fake = SimpleNamespace(
            macro_recording=True,
            macro_events=[],
            macro_record_pressed=set(),
            macro_record_buttons=set(),
            macro_record_last_mouse=None,
            _macro_limit_reason="",
            _macro_ignore_until=0.0,
            _macro_capture_mouse=True,
            _macro_last_press_was_suppressed=False,
            macro_record_started=time.perf_counter() - 1.0,
        )
        fake._append_macro_event = MethodType(
            qt.TaskAssistantWindow._append_macro_event, fake
        )
        fake._record_macro_key = MethodType(
            qt.TaskAssistantWindow._record_macro_key, fake
        )
        fake._record_macro_mouse_move = MethodType(
            qt.TaskAssistantWindow._record_macro_mouse_move, fake
        )
        fake._record_macro_mouse_button = MethodType(
            qt.TaskAssistantWindow._record_macro_mouse_button, fake
        )
        fake._record_macro_scroll = MethodType(
            qt.TaskAssistantWindow._record_macro_scroll, fake
        )
        return fake

    def test_input_while_rta_is_frontmost_is_not_recorded(self):
        fake = self._window()
        with patch.object(qt, "rta_app_is_frontmost", return_value=True):
            fake._record_macro_key("down", "a")
            fake._record_macro_key("up", "a")
            fake._record_macro_mouse_move(40, 50)
            fake._record_macro_scroll(0, 1, 40, 50)
        self.assertEqual(fake.macro_events, [])
        self.assertTrue(fake._macro_last_press_was_suppressed)
        with patch.object(qt, "rta_app_is_frontmost", return_value=False):
            fake._record_macro_key("down", "a")
            fake._record_macro_key("up", "a")
        self.assertEqual(len(fake.macro_events), 2)
        self.assertEqual(fake.macro_events[0]["kind"], "key_down")

    def test_suppressed_stop_click_keeps_last_recorded_click(self):
        fake = self._window()
        with patch.object(qt, "rta_app_is_frontmost", return_value=False):
            fake._record_macro_mouse_button("down", "left", 40, 50)
            fake._record_macro_mouse_button("up", "left", 40, 50)
        self.assertEqual(len(fake.macro_events), 2)
        self.assertFalse(fake._macro_last_press_was_suppressed)
        with patch.object(qt, "rta_app_is_frontmost", return_value=True):
            fake._record_macro_mouse_button("down", "left", 400, 500)
            fake._record_macro_mouse_button("up", "left", 400, 500)
        self.assertEqual(len(fake.macro_events), 2)
        self.assertTrue(fake._macro_last_press_was_suppressed)

    def test_release_after_focus_moves_is_still_recorded(self):
        fake = self._window()
        with patch.object(qt, "rta_app_is_frontmost", return_value=False):
            fake._record_macro_key("down", "w")
            fake._record_macro_mouse_button("down", "left", 40, 50)
        with patch.object(qt, "rta_app_is_frontmost", return_value=True):
            fake._record_macro_key("up", "w")
            fake._record_macro_mouse_button("up", "left", 400, 500)
        self.assertEqual(
            [event["kind"] for event in fake.macro_events],
            ["key_down", "mouse_down", "key_up", "mouse_up"],
        )


class MacroPlaybackFocusGuardTests(unittest.TestCase):
    class FakePlayback:
        _macro_playback_step = qt.TaskAssistantWindow._macro_playback_step
        _pause_macro_playback_for_focus = (
            qt.TaskAssistantWindow._pause_macro_playback_for_focus
        )
        _release_macro_playback_inputs = (
            qt.TaskAssistantWindow._release_macro_playback_inputs
        )

        def __init__(self):
            self.macro_playing = True
            self._macro_countdown_remaining = 0
            self._macro_playback_started = 5.0
            self._macro_playback_paused_at = None
            self._macro_playback_announced = False
            self._macro_playback_index = 0
            self._macro_playback_cycle = 1
            self.macro_playback_speed = 1.0
            self.macro_events = [{"t": 0.0, "kind": "key_down", "key": "a"}]
            self.macro_loop_playback = False
            self.macro_duration = 0.0
            self.automatic = True
            self.macro_playback_pressed = set()
            self.macro_playback_buttons = set()
            self.macro_playback_physical_pressed = set()
            self.macro_playback_physical_buttons = set()
            self._macro_scroll_remainder = 0.0
            self.macro_playback_timer = _FakeTimer()
            self.logs = []
            self.applied = []
            self.completed = False

        def _macro_log_event(self, message):
            self.logs.append(message)

        def _apply_macro_event(self, event):
            self.applied.append(event)

        def stop_macro_playback(self, completed=False, reason=None):
            self.completed = completed

        def _macro_playback_failed(self, exc):
            raise AssertionError(str(exc))

    def test_playback_pauses_while_rta_is_frontmost_and_resumes_unfocused(self):
        fake = self.FakePlayback()
        fake.macro_playback_pressed.add("a")
        fake.macro_playback_physical_pressed.add("a")
        releases = []
        with patch.object(qt, "rta_app_is_frontmost", return_value=True), patch.object(
            qt.time, "perf_counter", return_value=100.0
        ), patch.object(
            qt.pyautogui, "keyUp", side_effect=lambda key, **kw: releases.append(key)
        ):
            qt.TaskAssistantWindow._macro_playback_step(fake)
        self.assertEqual(fake.applied, [])
        self.assertEqual(releases, ["a"])
        self.assertEqual(fake._macro_playback_paused_at, 100.0)
        self.assertEqual(fake.macro_playback_timer.started, [qt.FOCUS_GUARD_POLL_MS])
        self.assertTrue(any("paused" in line.lower() for line in fake.logs))
        self.assertFalse(fake.completed)

        with patch.object(qt, "rta_app_is_frontmost", return_value=False), patch.object(
            qt.time, "perf_counter", return_value=103.0
        ):
            qt.TaskAssistantWindow._macro_playback_step(fake)
        self.assertIsNone(fake._macro_playback_paused_at)
        self.assertEqual(fake._macro_playback_started, 8.0)
        self.assertEqual(len(fake.applied), 1)
        self.assertEqual(fake.applied[0]["key"], "a")
        self.assertTrue(fake.completed)
        self.assertTrue(
            any(line.startswith("Playing 1 event") for line in fake.logs)
        )


if __name__ == "__main__":
    unittest.main()
