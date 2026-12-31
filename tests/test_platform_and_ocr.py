"""Tests for platform capture/input math, OCR backends, and scan refresh."""

import ctypes
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import cv2

import rta_model
import rta_ocr
import rta_platform
import roblox_task_assistant as rta


class FakeCaptureBackend:
    def __init__(self, image=None, rect=None):
        self.image = image if image is not None else np.zeros((100, 200, 3), dtype=np.uint8)
        self.rect = rect
        self.captures = 0

    def capture(self):
        self.captures += 1
        return self.image, self.rect


class FakeInputBackend:
    def __init__(self, position=(10, 20), bounds=(0, 0, 100, 100)):
        self.position = tuple(position)
        self._bounds = tuple(bounds)
        self.moves = []
        self.confirms = []
        self.clicks = 0
        self.keys = []

    def pointer_position(self):
        return self.position

    def bounds(self):
        return self._bounds

    def move_pointer(self, x, y):
        self.moves.append((x, y))
        self.position = (x, y)

    def confirm_pointer(self, x, y):
        self.confirms.append((x, y))

    def click(self):
        self.clicks += 1

    def key_e(self, down):
        self.keys.append(down)


class FakeFastOCR:
    def __init__(self, ready=True):
        self.ready = ready
        self.error = ""
        self.reads = []
        self.result = None

    def read(self, image, roi=None):
        self.reads.append(roi)
        if self.result is not None:
            return self.result
        height, width = image.shape[:2]
        return rta.OCRSnapshot("", [], image, (0, 0, width, height))

    def ensure_ready(self):
        return self.ready


class RaisingFastOCR(FakeFastOCR):
    def __init__(self, message="native OCR failed"):
        super().__init__(ready=True)
        self.message = message

    def read(self, image, roi=None):
        self.reads.append(roi)
        raise RuntimeError(self.message)


class FakeRequestQueue:
    """Queue stand-in for OCR worker requests with optional immediate reply."""

    def __init__(self, handler=None):
        self.items = []
        self.handler = handler

    def put(self, item):
        self.items.append(item)
        if item is not None and self.handler is not None:
            self.handler(item)


class FakeWindowsWorker:
    def __init__(
        self, *, auto_init=True, init_error="", init_error_kind="",
        engine=None, handler=None, start_error=None, started_event=None,
    ):
        self.requests = (
            FakeRequestQueue(handler) if handler is not None else queue.Queue()
        )
        self.init_event = threading.Event()
        self.init_error = init_error
        self.init_error_kind = init_error_kind
        self.engine = (
            object() if engine is None and not init_error else engine
        )
        self.auto_init = auto_init
        self.start_error = start_error
        self.started_event = started_event
        self.alive = False
        self.start_count = 0
        self.join_calls = []
        self.max_dimension = 0

    def start(self):
        self.start_count += 1
        if self.start_error is not None:
            raise self.start_error
        self.alive = not bool(self.init_error) and (self.auto_init or True)
        if self.init_error:
            self.alive = False
            self.init_event.set()
            return
        if self.auto_init:
            self.init_event.set()
        if self.started_event is not None:
            self.started_event.set()

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        self.join_calls.append(timeout)


def wait_until(predicate, timeout=2.0, interval=0.005):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


RESPONSE_IMAGE = np.zeros((1000, 2000, 3), dtype=np.uint8)


def _word(text, x, y, w=100, h=24, conf=30):
    return rta.OCRWord(text, x, y, w, h, conf)


def response_snapshot(
    *, dialogue=True, response=True, response_conf=30,
    response_x=950, response_y=590,
):
    words = []
    if dialogue:
        words.extend([
            _word("Email", 700, 280, 90, 24, 60),
            _word("from", 800, 280, 80, 24, 60),
            _word("Dana", 890, 280, 90, 24, 60),
            _word("Please", 650, 340, 100, 24, 60),
            _word("restart", 760, 340, 110, 24, 60),
            _word("the", 880, 340, 60, 24, 60),
            _word("PC", 950, 340, 50, 24, 60),
        ])
    if response:
        words.extend([
            _word("Will", response_x, response_y, 80, 24, response_conf),
            _word("do", response_x + 90, response_y, 50, 24, response_conf),
        ])
    text = "\n".join(
        line.text for line in rta.group_words_into_lines(words, 8)
    )
    return rta.OCRSnapshot(text, words, RESPONSE_IMAGE, (0, 0, 2000, 1000))


class SequenceCaptureBackend(FakeCaptureBackend):
    def __init__(self, results):
        super().__init__()
        self.results = list(results)
        self.captures = 0

    def capture(self):
        self.captures += 1
        result = self.results[min(self.captures - 1, len(self.results) - 1)]
        if isinstance(result, Exception):
            raise result
        return result


class RaisingCaptureBackend(FakeCaptureBackend):
    def __init__(self, message="capture failed"):
        super().__init__()
        self.message = message

    def capture(self):
        self.captures += 1
        raise RuntimeError(self.message)


def make_assistant(fast_ocr=None, capture=None, input_backend=None, automatic=False):
    assistant = rta.TaskAssistant(
        lambda _message: None,
        lambda: automatic,
        capture_backend=capture or FakeCaptureBackend(),
        input_backend=input_backend or FakeInputBackend(),
        fast_ocr=fast_ocr or FakeFastOCR(ready=False),
    )
    return assistant


class GeometryTests(unittest.TestCase):
    def test_map_point_on_negative_origin_monitor(self):
        x, y, bounds = rta.map_image_point_to_screen(
            100, 200, 1920, 1080, capture_rect=(-1920, 0, 1920, 1080)
        )
        self.assertEqual((x, y), (-1820, 200))
        self.assertEqual(bounds, (-1920, 0, 0, 1080))

    def test_map_point_with_scaled_capture_bitmap(self):
        x, y, bounds = rta.map_image_point_to_screen(
            1280, 720, 2560, 1440, capture_rect=(0, 0, 1920, 1080)
        )
        self.assertEqual((x, y), (960, 540))
        self.assertEqual(bounds, (0, 0, 1920, 1080))

    def test_map_point_keeps_far_edge_inside_bounds(self):
        x, y, bounds = rta.map_image_point_to_screen(
            5000, 3000, 1000, 600, capture_rect=(100, 50, 800, 600)
        )
        self.assertEqual(bounds, (100, 50, 900, 650))
        self.assertLess(x, bounds[2])
        self.assertLess(y, bounds[3])

    def test_map_point_fallback_without_capture_rect(self):
        x, y, bounds = rta.map_image_point_to_screen(
            1000, 500, 2000, 1000, fallback_size=(1000, 500)
        )
        self.assertEqual((x, y), (500, 250))
        self.assertEqual(bounds, (0, 0, 1000, 500))

    def test_virtual_desktop_normalization(self):
        self.assertEqual(
            rta.windows_absolute_mouse_coords(0, 0, (0, 0, 1920, 1080)),
            (0, 0),
        )
        self.assertEqual(
            rta.windows_absolute_mouse_coords(1919, 1079, (0, 0, 1920, 1080)),
            (65535, 65535),
        )
        left, top, width, height = -1920, -200, 3840, 1280
        self.assertEqual(
            rta.windows_absolute_mouse_coords(-1920, -200, (left, top, width, height)),
            (0, 0),
        )
        self.assertEqual(
            rta.windows_absolute_mouse_coords(1919, 1079, (left, top, width, height)),
            (65535, 65535),
        )
        self.assertEqual(
            rta.windows_absolute_mouse_coords(0, 0, (0, 0, 1, 1)),
            (0, 0),
        )

    def test_nudge_pointer_target_stays_inside_bounds(self):
        bounds = (10, 20, 30, 40)
        self.assertEqual(rta.nudge_pointer_target(10, 25, bounds), 11)
        self.assertEqual(rta.nudge_pointer_target(29, 25, bounds), 28)
        self.assertIsNone(rta.nudge_pointer_target(30, 25, bounds))
        self.assertIsNone(rta.nudge_pointer_target(15, 19, bounds))
        self.assertIsNone(rta.nudge_pointer_target(15, 25, (10, 20, 11, 40)))

    def test_win32_struct_layout(self):
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            self.skipTest("Windows x64 layout check requires 64-bit pointers")
        self.assertEqual(ctypes.sizeof(rta_platform._WinMouseInput), 32)
        self.assertEqual(ctypes.sizeof(rta_platform._WinKeyboardInput), 24)
        self.assertEqual(ctypes.sizeof(rta_platform._WinInput), 40)
        self.assertEqual(ctypes.sizeof(rta_platform._WinMonitorInfo), 40)


class WindowsMonitorSelectionTests(unittest.TestCase):
    def test_monitor_lookup_failure_does_not_silently_use_primary_display(self):
        user32 = SimpleNamespace(
            GetForegroundWindow=lambda: 1,
            MonitorFromWindow=lambda *_args: None,
            GetSystemMetrics=lambda *_args: self.fail("primary-display fallback used"),
        )
        with patch.object(rta_platform, "_windows_user32", return_value=user32):
            with self.assertRaisesRegex(RuntimeError, "foreground monitor"):
                rta_platform.windows_monitor_rect()

    def test_missing_foreground_window_falls_back_to_primary_display(self):
        metrics = {0: 1920, 1: 1080}
        user32 = SimpleNamespace(
            GetForegroundWindow=lambda: 0,
            MonitorFromWindow=lambda *_args: self.fail("no foreground window to locate"),
            GetSystemMetrics=lambda index: metrics.get(index, 0),
        )
        with patch.object(rta_platform, "_windows_user32", return_value=user32):
            self.assertEqual(
                rta_platform.windows_monitor_rect(), (0, 0, 1920, 1080),
            )


class MacOSMonitorSelectionTests(unittest.TestCase):
    def _quartz(self, windows, displays, fail_window_list=False):
        class Origin:
            def __init__(self, x, y):
                self.x, self.y = x, y

        class Size:
            def __init__(self, width, height):
                self.width, self.height = width, height

        class Rect:
            def __init__(self, x, y, width, height):
                self.origin = Origin(x, y)
                self.size = Size(width, height)

        class FakeQuartz:
            kCGWindowListOptionOnScreenOnly = 1
            kCGWindowListExcludeDesktopElements = 2
            kCGNullWindowID = 0
            kCGWindowOwnerName = "kCGWindowOwnerName"
            kCGWindowBounds = "kCGWindowBounds"

            @staticmethod
            def CGMainDisplayID():
                return 1

            @staticmethod
            def CGWindowListCopyWindowInfo(_options, _window_id):
                if fail_window_list:
                    raise RuntimeError("window server unavailable")
                return windows

            @staticmethod
            def CGGetActiveDisplayList(_maximum, _output, _count):
                ids = tuple(displays)
                return 0, ids, len(ids)

            @staticmethod
            def CGDisplayBounds(display_id):
                return Rect(*displays[display_id])

        return FakeQuartz

    @staticmethod
    def _roblox_window(x, y, width, height, owner="Roblox"):
        return {
            "kCGWindowOwnerName": owner,
            "kCGWindowBounds": {
                "X": x, "Y": y, "Width": width, "Height": height,
            },
        }

    def test_roblox_window_selects_its_secondary_display_and_rect(self):
        displays = {
            1: (0, 0, 1920, 1080),
            2: (1920, 0, 2560, 1440),
        }
        quartz = self._quartz(
            [self._roblox_window(3000, 200, 1200, 800)], displays
        )
        self.assertEqual(
            rta_platform.macos_capture_display(quartz),
            (2, (1920, 0, 2560, 1440)),
        )

    def test_largest_roblox_window_wins_and_small_windows_are_ignored(self):
        displays = {
            1: (0, 0, 1920, 1080),
            2: (-1920, 0, 1920, 1080),
        }
        windows = [
            self._roblox_window(100, 100, 800, 600),
            self._roblox_window(-1500, 100, 1000, 700),
            self._roblox_window(-1000, 200, 20, 20),
            self._roblox_window(200, 200, 1600, 900, owner="Finder"),
        ]
        quartz = self._quartz(windows, displays)
        self.assertEqual(
            rta_platform.macos_capture_display(quartz),
            (2, (-1920, 0, 1920, 1080)),
        )

    def test_missing_or_invalid_roblox_window_falls_back_to_main_display(self):
        displays = {1: (0, 0, 1920, 1080)}
        for windows in (
            [],
            [self._roblox_window(100, 100, 20, 20)],
            [self._roblox_window(100, 100, 800, 600, owner="Finder")],
        ):
            with self.subTest(windows=windows):
                quartz = self._quartz(windows, displays)
                self.assertEqual(
                    rta_platform.macos_capture_display(quartz), (1, None)
                )
        failing = self._quartz(
            [self._roblox_window(100, 100, 800, 600)], displays,
            fail_window_list=True,
        )
        self.assertEqual(
            rta_platform.macos_capture_display(failing), (1, None)
        )


class WindowsUipiTests(unittest.TestCase):
    def test_elevated_foreground_with_non_elevated_rta_is_blocked(self):
        with patch.object(
            rta_platform, "windows_foreground_process_id", return_value=42,
        ), patch.object(
            rta_platform, "windows_process_is_elevated", return_value=True,
        ), patch.object(
            rta_platform, "windows_current_process_is_elevated", return_value=False,
        ):
            self.assertTrue(rta_platform.windows_input_blocked_by_uipi())

    def test_same_privilege_or_unknown_elevation_is_not_blocked(self):
        cases = [
            (True, True),
            (False, False),
            (False, True),
            (None, False),
            (True, None),
        ]
        for target, current in cases:
            with self.subTest(target=target, current=current), patch.object(
                rta_platform, "windows_foreground_process_id", return_value=42,
            ), patch.object(
                rta_platform, "windows_process_is_elevated", return_value=target,
            ), patch.object(
                rta_platform, "windows_current_process_is_elevated", return_value=current,
            ):
                self.assertFalse(rta_platform.windows_input_blocked_by_uipi())

    def test_token_elevation_flag_is_read(self):
        class FakeAdvapi:
            @staticmethod
            def OpenProcessToken(handle, access, token_out):
                token_out._obj.value = 1234
                return 1

            @staticmethod
            def GetTokenInformation(token, info_class, buffer, size, returned):
                elevation = ctypes.cast(
                    buffer, ctypes.POINTER(rta_platform._WinTokenElevation)
                ).contents
                elevation.TokenIsElevated = 1
                return 1

        closed = []
        fake_kernel = SimpleNamespace(
            CloseHandle=lambda handle: closed.append(handle) or 1,
        )
        with patch.object(
            rta_platform, "_windows_advapi32", return_value=FakeAdvapi,
        ), patch.object(
            rta_platform, "_windows_kernel32", return_value=fake_kernel,
        ):
            self.assertTrue(rta_platform._windows_token_is_elevated(99))
        self.assertTrue(closed)

    def test_runas_shell_execute_success_and_cancellation(self):
        calls = []

        class FakeShell:
            result = 33

            @staticmethod
            def ShellExecuteW(hwnd, verb, executable, parameters, directory, show):
                calls.append((hwnd, verb, executable, parameters, directory, show))
                return FakeShell.result

        with patch.object(
            rta_platform.ctypes, "WinDLL", return_value=FakeShell, create=True
        ):
            ok, detail = rta_platform.windows_shell_execute_runas(
                r"C:\RTA\Radiant Task Assistant.exe", "--flag", r"C:\RTA"
            )
            self.assertTrue(ok)
            self.assertEqual(detail, "")
            self.assertEqual(
                calls[-1],
                (None, "runas", r"C:\RTA\Radiant Task Assistant.exe",
                 "--flag", r"C:\RTA", 1),
            )
            FakeShell.result = 5
            ok, detail = rta_platform.windows_shell_execute_runas(
                r"C:\RTA\Radiant Task Assistant.exe", "", r"C:\RTA"
            )
            self.assertFalse(ok)
            self.assertIn("cancelled", detail)


class WindowsClickUipiTests(unittest.TestCase):
    def _snapshot(self):
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        return rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 20, 20, 30, 10, 100)],
            image,
            (0, 0, 200, 100),
        )

    def test_click_is_not_sent_when_uipi_blocks_windows_input(self):
        input_backend = FakeInputBackend(bounds=(0, 0, 200, 100))
        assistant = make_assistant(input_backend=input_backend, automatic=True)
        assistant.capture_rect = (0, 0, 200, 100)
        assistant.last_capture_time = time.monotonic()
        assistant.check_frontmost = lambda: True
        messages = []
        assistant.emit = messages.append
        with patch("roblox_task_assistant.sys.platform", "win32"), patch.object(
            rta, "windows_input_blocked_by_uipi", return_value=True
        ):
            clicked = assistant.click((25, 25, "Will do"), self._snapshot(), "Will do")
        self.assertFalse(clicked)
        self.assertEqual(input_backend.moves, [])
        self.assertEqual(input_backend.confirms, [])
        self.assertEqual(input_backend.clicks, 0)
        self.assertTrue(
            any(
                message.startswith(rta.WINDOWS_UIPI_MESSAGE_PREFIX)
                and "administrator" in message
                for message in messages
            ),
            messages,
        )

    def test_windows_restart_command_targets_running_script_or_frozen_exe(self):
        import roblox_task_assistant_qt as qt

        with patch.object(qt.sys, "frozen", False, create=True), patch.object(
            qt.sys, "executable", "/usr/bin/python3"
        ), patch.object(qt.sys, "argv", ["ignored", "--flag"]):
            executable, parameters, directory = (
                qt.build_windows_elevation_restart_command()
            )
        self.assertEqual(executable, "/usr/bin/python3")
        self.assertIn(str(Path(qt.__file__).resolve()), parameters)
        self.assertIn("--flag", parameters)
        self.assertEqual(directory, str(Path(qt.__file__).resolve().parent))

        with tempfile.TemporaryDirectory() as temp:
            exe = Path(temp) / "Radiant Task Assistant.exe"
            exe.write_bytes(b"")
            with patch.object(
                qt.sys, "frozen", True, create=True
            ), patch.object(
                qt.sys, "executable", str(exe)
            ), patch.object(qt.sys, "argv", [str(exe), "--flag"]):
                executable, parameters, directory = (
                    qt.build_windows_elevation_restart_command()
                )
            self.assertEqual(executable, str(exe))
            self.assertEqual(parameters, "--flag")
            self.assertEqual(directory, str(exe.resolve().parent))

        with patch.object(qt.sys, "platform", "win32"), patch.object(
            qt, "build_windows_elevation_restart_command",
            return_value=("C:/RTA/RTA.exe", "--flag", "C:/RTA"),
        ), patch.object(
            qt, "windows_shell_execute_runas", return_value=(False, "cancelled")
        ) as runas:
            self.assertEqual(
                qt.windows_restart_as_administrator(), (False, "cancelled")
            )
        runas.assert_called_once_with("C:/RTA/RTA.exe", "--flag", "C:/RTA")


class WindowsOcrHelperTests(unittest.TestCase):
    def test_windows_ocr_scale_upscales_small_crops(self):
        self.assertEqual(rta.windows_ocr_scale(1000, 500, 0), 2.0)
        self.assertEqual(rta.windows_ocr_scale(0, 500, 0), 1.0)

    def test_windows_ocr_scale_keeps_large_capture_native(self):
        self.assertEqual(rta.windows_ocr_scale(3000, 1500, 0), 1.0)

    def test_windows_ocr_scale_respects_max_dimension(self):
        self.assertAlmostEqual(rta.windows_ocr_scale(2000, 1000, 1500), 0.75)
        self.assertAlmostEqual(
            rta.windows_ocr_scale(3000, 2000, 1000),
            1000 / 3000,
        )

    def test_detailed_scale_upscales_larger_focused_crops(self):
        # A 4K reply-card crop is above the normal large-crop cut-off, so it
        # stays native for a full-frame pass; a detailed pass upscales it as
        # far as the bitmap budget allows.
        self.assertEqual(rta.windows_ocr_scale(3000, 1500, 0), 1.0)
        detailed = rta.windows_ocr_scale(3000, 1500, 0, detailed=True)
        self.assertGreater(detailed, 1.0)
        self.assertLessEqual(detailed, rta_ocr.WINDOWS_OCR_MAX_SCALE)
        budget = rta_ocr.WINDOWS_OCR_DETAILED_CROP_PIXELS
        self.assertLessEqual(3000 * detailed * 1500 * detailed, budget * 1.01)
        # Small crops already reach 2x, so the detail hint changes nothing.
        self.assertEqual(rta.windows_ocr_scale(1000, 500, 0, detailed=True), 2.0)
        # The engine's own dimension cap still wins.
        self.assertAlmostEqual(
            rta.windows_ocr_scale(3000, 1500, 2000, detailed=True), 2000 / 3000
        )

    def test_windows_ocr_words_map_back_to_screenshot_pixels(self):
        words = [
            SimpleNamespace(
                text=" Will do ",
                bounding_rect=SimpleNamespace(x=10.0, y=20.0, width=30.0, height=8.0),
            ),
            SimpleNamespace(
                text=" ",
                bounding_rect=SimpleNamespace(x=1.0, y=2.0, width=3.0, height=4.0),
            ),
        ]
        result = SimpleNamespace(
            lines=[SimpleNamespace(words=words)]
        )
        mapped = rta.windows_ocr_words_from_result(result, 100, 50, 2.0)
        self.assertEqual(len(mapped), 1)
        word = mapped[0]
        self.assertEqual(word.text, "Will do")
        self.assertEqual((word.x, word.y, word.w, word.h), (105, 60, 15, 4))
        self.assertEqual(word.conf, 100.0)

    def test_fast_ocr_selection_uses_platform_backend(self):
        class DummyWindowsOCR:
            pass

        class DummyVisionOCR:
            pass

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr.WindowsOCR", DummyWindowsOCR
        ):
            self.assertEqual(rta.fast_ocr_name(), "Windows OCR")
            self.assertIsInstance(rta.create_fast_ocr(), DummyWindowsOCR)
        with patch("rta_ocr.sys.platform", "darwin"), patch(
            "rta_ocr.VisionOCR", DummyVisionOCR
        ):
            self.assertEqual(rta.fast_ocr_name(), "Apple Vision")
            self.assertIsInstance(rta.create_fast_ocr(), DummyVisionOCR)

    def test_platform_backend_factories(self):
        self.assertIsInstance(
            rta.create_capture_backend(), rta_platform.DefaultCaptureBackend
        )
        with patch("rta_platform.sys.platform", "darwin"):
            self.assertIsInstance(
                rta.create_input_backend(), rta_platform.PyAutoGUIInputBackend
            )
        with patch("rta_platform.sys.platform", "win32"):
            self.assertIsInstance(
                rta.create_input_backend(), rta_platform.WindowsInputBackend
            )


class TaskAssistantBackendTests(unittest.TestCase):
    def test_capture_frame_records_monitor_rect(self):
        capture = FakeCaptureBackend(rect=(-1920, 0, 1920, 1080))
        assistant = make_assistant(capture=capture)
        image = assistant.capture_frame()
        self.assertEqual(image.shape, (100, 200, 3))
        self.assertEqual(assistant.capture_rect, (-1920, 0, 1920, 1080))
        self.assertEqual(capture.captures, 1)

    def test_scan_refresh_clears_caches_but_keeps_in_flight_flags(self):
        messages = []
        assistant = rta.TaskAssistant(
            messages.append,
            lambda: False,
            capture_backend=FakeCaptureBackend(),
            input_backend=FakeInputBackend(),
            fast_ocr=FakeFastOCR(ready=False),
        )
        assistant.cached_monitor_roi = (0.1, 0.2, 0.3, 0.4)
        assistant.cached_phone_roi = (0.2, 0.2, 0.8, 0.8)
        assistant.last_prompt_roi = (0.25, 0.25, 0.75, 0.75)
        assistant.capture_rect = (0, 0, 1920, 1080)
        assistant.stable_count = 2
        assistant.last_signature = "desk:hello"
        assistant.response_attempts = 2
        assistant.e_retry_signature = "answer call"
        assistant.e_retry_count = 1
        assistant.e_prompt_latched = True
        assistant.pending_monitor_interaction = True
        assistant.copy_task_completed = True

        assistant.request_scan_refresh("Switched tabs")
        self.assertTrue(assistant.apply_scan_refresh())

        self.assertIsNone(assistant.cached_monitor_roi)
        self.assertIsNone(assistant.cached_phone_roi)
        self.assertIsNone(assistant.last_prompt_roi)
        self.assertIsNone(assistant.capture_rect)
        self.assertEqual(assistant.stable_count, 0)
        self.assertEqual(assistant.last_signature, "")
        self.assertEqual(assistant.response_attempts, 0)
        self.assertEqual(assistant.e_retry_signature, "")
        self.assertEqual(assistant.e_retry_count, 0)
        self.assertTrue(assistant.e_prompt_latched)
        self.assertTrue(assistant.pending_monitor_interaction)
        self.assertTrue(assistant.copy_task_completed)
        self.assertTrue(any("Switched tabs" in message for message in messages))
        self.assertFalse(assistant.apply_scan_refresh())

    def test_idle_nudge_moves_one_pixel_and_back(self):
        input_backend = FakeInputBackend(position=(99, 20), bounds=(0, 0, 100, 100))
        assistant = make_assistant(input_backend=input_backend, automatic=True)
        assistant.last_idle_nudge = time.monotonic() - rta.IDLE_NUDGE_SECONDS - 1
        assistant.maybe_nudge_idle()
        self.assertEqual(input_backend.moves, [(98, 20), (99, 20)])
        self.assertEqual(input_backend.position, (99, 20))

    def test_idle_nudge_skips_when_automatic_is_off(self):
        input_backend = FakeInputBackend()
        assistant = make_assistant(input_backend=input_backend, automatic=False)
        assistant.last_idle_nudge = 0.0
        assistant.maybe_nudge_idle()
        self.assertEqual(input_backend.moves, [])

    def test_idle_nudge_wiggles_inside_captured_display_when_cursor_is_elsewhere(self):
        input_backend = FakeInputBackend(position=(-50, 20), bounds=(0, 0, 1920, 1080))
        assistant = make_assistant(input_backend=input_backend, automatic=True)
        assistant.capture_rect = (0, 0, 1920, 1080)
        assistant.last_idle_nudge = time.monotonic() - rta.IDLE_NUDGE_SECONDS - 1
        assistant.maybe_nudge_idle()
        # Center of the captured display, one pixel across, then the cursor
        # returns to where the user left it.
        self.assertEqual(input_backend.moves, [(961, 540), (-50, 20)])
        self.assertEqual(input_backend.position, (-50, 20))

    def test_idle_nudge_from_outside_primary_bounds_uses_desktop_area(self):
        input_backend = FakeInputBackend(position=(150, 20), bounds=(0, 0, 100, 100))
        assistant = make_assistant(input_backend=input_backend, automatic=True)
        assistant.last_idle_nudge = time.monotonic() - rta.IDLE_NUDGE_SECONDS - 1
        assistant.maybe_nudge_idle()
        self.assertEqual(input_backend.moves, [(51, 50), (150, 20)])
        self.assertEqual(input_backend.position, (150, 20))

    def test_click_maps_negative_origin_monitor_rect(self):
        image = np.zeros((1080, 1920, 3), dtype=np.uint8)
        snapshot = rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 100, 200, 20, 12, 100)],
            image,
            (0, 0, 1920, 1080),
        )
        input_backend = FakeInputBackend(bounds=(-1920, 0, 1920, 1080))
        assistant = make_assistant(input_backend=input_backend, automatic=True)
        assistant.capture_rect = (-1920, 0, 1920, 1080)
        assistant.last_capture_time = time.monotonic()
        assistant.check_frontmost = lambda: True
        with patch.object(rta, "macos_accessibility_granted", return_value=True), patch(
            "roblox_task_assistant.sys.platform", "darwin"
        ):
            clicked = assistant.click((110, 206, "Will do"), snapshot, "Will do")
        self.assertTrue(clicked)
        self.assertEqual(input_backend.moves, [(-1810, 206)])
        self.assertEqual(input_backend.clicks, 1)
        self.assertEqual(input_backend.confirms, [])

    def test_windows_click_hovers_confirms_and_clicks(self):
        image = np.zeros((1080, 1920, 3), dtype=np.uint8)
        snapshot = rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 100, 200, 20, 12, 100)],
            image,
            (0, 0, 1920, 1080),
        )
        input_backend = FakeInputBackend(bounds=(-1920, 0, 1920, 1080))
        assistant = make_assistant(input_backend=input_backend, automatic=True)
        assistant.capture_rect = (-1920, 0, 1920, 1080)
        assistant.last_capture_time = time.monotonic()
        assistant.check_frontmost = lambda: True
        with patch("roblox_task_assistant.sys.platform", "win32"):
            clicked = assistant.click((110, 206, "Will do"), snapshot, "Will do")
        self.assertTrue(clicked)
        self.assertEqual(input_backend.moves, [(-1810, 206)])
        self.assertEqual(input_backend.confirms, [(-1810, 206)])
        self.assertEqual(input_backend.clicks, 1)

    def test_response_recheck_vetoes_when_active_monitor_changes(self):
        fast_ocr = FakeFastOCR(ready=True)
        capture = FakeCaptureBackend(rect=(1920, 0, 1920, 1080))
        assistant = make_assistant(fast_ocr=fast_ocr, capture=capture)
        assistant.capture_rect = (0, 0, 1920, 1080)
        self.assertFalse(
            assistant.response_still_visible((100, 100), "Will do", "desk")
        )
        self.assertEqual(fast_ocr.reads, [])
        self.assertEqual(assistant.capture_rect, (0, 0, 1920, 1080))

    def test_copy_task_guard_skips_brief_e_prompt_then_allows_fresh_one(self):
        assistant = make_assistant()
        now = 100.0
        assistant.copy_task_completed = True
        assistant.copy_task_completed_at = now

        self.assertFalse(assistant.allow_e_prompt("E open email", now + 0.5))
        self.assertTrue(assistant.copy_task_completed)
        self.assertTrue(
            assistant.allow_e_prompt(
                "E open email", now + rta.COPY_TASK_E_GRACE_SECONDS
            )
        )
        self.assertFalse(assistant.copy_task_completed)
        self.assertEqual(assistant.copy_task_completed_at, 0.0)

    def test_copy_task_guard_allows_answer_prompt_immediately(self):
        assistant = make_assistant()
        now = 100.0
        assistant.copy_task_completed = True
        assistant.copy_task_completed_at = now

        self.assertTrue(assistant.allow_e_prompt("E answer call", now + 0.3))
        self.assertFalse(assistant.copy_task_completed)

    def test_start_clears_previous_copy_task_guard(self):
        assistant = make_assistant()
        assistant.copy_task_completed = True
        assistant.copy_task_completed_at = 100.0
        assistant.pending_monitor_interaction = True
        assistant.e_prompt_latched = True
        assistant.last_e_prompt = "E open email"
        assistant.sleep_blocker.start = lambda: True
        assistant.sleep_blocker.stop = lambda: None

        with patch.object(assistant, "loop", lambda: None):
            assistant.start()
            assistant.thread.join(2.0)
            assistant.stop()

        self.assertFalse(assistant.copy_task_completed)
        self.assertEqual(assistant.copy_task_completed_at, 0.0)
        self.assertFalse(assistant.pending_monitor_interaction)
        self.assertFalse(assistant.e_prompt_latched)
        self.assertEqual(assistant.last_e_prompt, "")

    def test_scan_result_defaults(self):
        result = rta_model.ScanResult()
        self.assertIsNone(result.snapshot)
        self.assertEqual(result.category, "unknown")
        self.assertFalse(result.visible)
        self.assertIsNone(result.prompt)
        self.assertFalse(result.prompt_region_checked)
        self.assertFalse(result.fast_ocr_used)



class ResponseRecheckTests(unittest.TestCase):
    def _assistant(self, fast_ocr, capture):
        return make_assistant(fast_ocr=fast_ocr, capture=capture)

    def test_fresh_capture_failure_rejects_stale_response(self):
        capture = RaisingCaptureBackend()
        assistant = self._assistant(FakeFastOCR(ready=False), capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        self.assertFalse(
            assistant.response_still_visible((1000, 600), "Will do", "desk")
        )
        self.assertEqual(capture.captures, 1)
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_monitor_change_rejects_with_native_ocr_unavailable(self):
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(1920, 0, 1920, 1080)
        )
        fast_ocr = FakeFastOCR(ready=False)
        assistant = self._assistant(fast_ocr, capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        with patch("roblox_task_assistant.read_screen") as read_screen:
            self.assertFalse(
                assistant.response_still_visible((1000, 600), "Will do", "desk")
            )
        read_screen.assert_not_called()
        self.assertEqual(fast_ocr.reads, [])
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_native_ocr_exception_does_not_approve_stale_response(self):
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(0, 0, 2000, 1000)
        )
        assistant = self._assistant(RaisingFastOCR(), capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=RuntimeError("tesseract timeout"),
        ) as read_screen:
            self.assertFalse(
                assistant.response_still_visible((1000, 600), "Will do", "desk")
            )
        self.assertGreaterEqual(read_screen.call_count, 1)
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_missing_dialogue_rejects_response_only_snapshot(self):
        fresh = response_snapshot(dialogue=False)
        fast_ocr = FakeFastOCR(ready=True)
        fast_ocr.result = fresh
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(0, 0, 2000, 1000)
        )
        assistant = self._assistant(fast_ocr, capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        point = rta.find_response(fresh, "desk", min_confidence=8)
        self.assertIsNotNone(point)
        with patch(
            "roblox_task_assistant.read_screen",
            return_value=fresh,
        ) as read_screen:
            self.assertFalse(
                assistant.response_still_visible(point, "Will do", "desk")
            )
        self.assertTrue(read_screen.called)
        floors = [
            call.kwargs.get("min_confidence")
            for call in read_screen.call_args_list
        ]
        self.assertTrue(all(floor == 8 for floor in floors), floors)
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_successful_native_verification_skips_tesseract(self):
        fresh = response_snapshot()
        fast_ocr = FakeFastOCR(ready=True)
        fast_ocr.result = fresh
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(0, 0, 2000, 1000)
        )
        assistant = self._assistant(fast_ocr, capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        point = rta.find_response(fresh, "desk", min_confidence=8)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=AssertionError("Tesseract should not run"),
        ):
            self.assertTrue(
                assistant.response_still_visible(point, "Will do", "desk")
            )
        self.assertEqual(fast_ocr.reads, [None])
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_focused_tesseract_verification_can_confirm_response(self):
        focused = response_snapshot(dialogue=False)
        dialogue_snapshot = response_snapshot(response=False)
        fast_ocr = FakeFastOCR(ready=False)
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(0, 0, 2000, 1000)
        )
        assistant = self._assistant(fast_ocr, capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        point = rta.find_response(focused, "desk", min_confidence=8)

        def fake_read(image, roi=None, **kwargs):
            if roi == rta.DIALOGUE_FALLBACK_ROI:
                return dialogue_snapshot
            return focused

        with patch(
            "roblox_task_assistant.read_screen", side_effect=fake_read
        ) as read_screen:
            self.assertTrue(
                assistant.response_still_visible(point, "Will do", "desk")
            )
        self.assertEqual(read_screen.call_count, 2)
        for call in read_screen.call_args_list:
            self.assertEqual(call.kwargs.get("min_confidence"), 8)
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_focused_tesseract_low_confidence_floor_is_applied(self):
        low_conf = response_snapshot(
            dialogue=False, response_conf=8, response_y=600
        )
        fast_ocr = FakeFastOCR(ready=False)
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(0, 0, 2000, 1000)
        )
        assistant = self._assistant(fast_ocr, capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        point = rta.find_response(low_conf, "desk", min_confidence=8)
        dialogue_snapshot = response_snapshot(response=False)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=lambda image, roi=None, **kwargs: (
                dialogue_snapshot
                if roi == rta.DIALOGUE_FALLBACK_ROI else low_conf
            ),
        ):
            self.assertTrue(
                assistant.response_still_visible(point, "Will do", "desk")
            )
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))

    def test_failed_focused_tesseract_verification_rejects_response(self):
        fast_ocr = FakeFastOCR(ready=False)
        capture = FakeCaptureBackend(
            image=RESPONSE_IMAGE, rect=(0, 0, 2000, 1000)
        )
        assistant = self._assistant(fast_ocr, capture)
        assistant.capture_rect = (0, 0, 2000, 1000)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=RuntimeError("ocr timeout"),
        ):
            self.assertFalse(
                assistant.response_still_visible((1000, 600), "Will do", "desk")
            )
        self.assertEqual(assistant.capture_rect, (0, 0, 2000, 1000))


class FrameGateTests(unittest.TestCase):
    def _frame(self, value=60, shape=(400, 800, 3)):
        image = np.full(shape, value, dtype=np.uint8)
        return image

    def _assistant(self, fast=None):
        return make_assistant(fast_ocr=fast or FakeFastOCR(ready=True), automatic=True)

    def _seed(self, assistant, text="Will do", age=0.0):
        snapshot = rta.OCRSnapshot(
            text, [rta.OCRWord(text, 100, 100, 60, 20, 90)], RESPONSE_IMAGE, (0, 0, 2000, 1000)
        )
        assistant.note_fast_scan(rta.ScanResult(
            snapshot=snapshot, category="desk", visible=True, prompt=None,
            prompt_region_checked=True, fast_ocr_used=True,
        ))
        assistant.last_fast_scan_time -= age

    def test_identical_frame_reuses_the_previous_fast_scan(self):
        assistant = self._assistant()
        frame = self._frame()
        self.assertIsNone(assistant.reusable_fast_scan(frame))
        self._seed(assistant)
        reused = assistant.reusable_fast_scan(frame)
        self.assertIsNotNone(reused)
        self.assertEqual(reused.snapshot.text, "Will do")
        self.assertTrue(reused.visible)
        self.assertEqual(assistant.frame_gate_skips, 1)

    def test_changed_frame_is_read_again(self):
        assistant = self._assistant()
        frame = self._frame()
        assistant.reusable_fast_scan(frame)
        self._seed(assistant)
        changed = self._frame()
        changed[100:160, 200:500] = 220
        self.assertIsNone(assistant.reusable_fast_scan(changed))
        self.assertEqual(assistant.frame_gate_skips, 0)

    def test_top_hud_changes_do_not_break_the_gate(self):
        assistant = self._assistant()
        frame = self._frame()
        assistant.reusable_fast_scan(frame)
        self._seed(assistant)
        # A ticking counter or clock inside the top strip changes every frame.
        ticking = self._frame()
        ticking[10:60, 40:260] = 240
        self.assertIsNotNone(assistant.reusable_fast_scan(ticking))
        self.assertEqual(assistant.frame_gate_skips, 1)

    def test_small_prompt_badge_is_not_hidden_by_the_gate(self):
        """An E badge is a few dozen pixels on a Retina frame; it must trip the gate."""
        assistant = self._assistant()
        frame = np.full((1964, 3024, 3), 42, dtype=np.uint8)
        assistant.reusable_fast_scan(frame)
        # Seed the cached scan against this exact frame.
        assistant.last_fast_scan_sample = rta_ocr.sample_frame_region(frame)
        assistant.note_fast_scan(rta.ScanResult(
            snapshot=rta.OCRSnapshot("Will do", [], frame, (0, 0, 3024, 1964)),
            category="desk", visible=True, prompt=None,
            prompt_region_checked=True, fast_ocr_used=True,
        ))
        with_badge = frame.copy()
        with_badge[820:852, 1280:1320] = 235
        with_badge[826:846, 1330:1430] = 225
        self.assertIsNone(assistant.reusable_fast_scan(with_badge))
        self.assertEqual(assistant.frame_gate_skips, 0)

    def test_slow_fade_is_detected_on_the_first_step(self):
        """Compared with the cached frame, not the previous one, so a fade accumulates."""
        assistant = self._assistant()
        frame = np.full((1000, 1600, 3), 42, dtype=np.uint8)
        assistant.reusable_fast_scan(frame)
        assistant.last_fast_scan_sample = rta_ocr.sample_frame_region(frame)
        assistant.note_fast_scan(rta.ScanResult(
            snapshot=rta.OCRSnapshot("", [], frame, (0, 0, 1600, 1000)),
            category="desk", visible=False, prompt=None,
            prompt_region_checked=True, fast_ocr_used=True,
        ))
        # A card fading in over five steps: each step alone is small, but it is
        # measured against the cached frame, so the first step already differs.
        for value in (54, 66, 78, 90, 102):
            step = frame.copy()
            step[300:700, 500:1100] = value
            self.assertIsNone(assistant.reusable_fast_scan(step))

    def test_heartbeat_forces_a_real_read(self):
        assistant = self._assistant()
        frame = self._frame()
        assistant.reusable_fast_scan(frame)
        self._seed(assistant, age=rta_ocr.FRAME_GATE_HEARTBEAT_SECONDS + 0.2)
        self.assertIsNone(assistant.reusable_fast_scan(frame))

    def test_no_reuse_when_native_ocr_is_unavailable(self):
        assistant = self._assistant(fast=FakeFastOCR(ready=False))
        frame = self._frame()
        assistant.reusable_fast_scan(frame)
        self._seed(assistant)
        self.assertIsNone(assistant.reusable_fast_scan(frame))

    def test_clear_scan_caches_drops_the_gate_state(self):
        assistant = self._assistant()
        frame = self._frame()
        assistant.reusable_fast_scan(frame)
        self._seed(assistant)
        self.assertIsNotNone(assistant.reusable_fast_scan(frame))
        assistant.clear_scan_caches()
        self.assertIsNone(assistant.last_fast_scan)
        self.assertIsNone(assistant.last_frame_sample)
        self.assertIsNone(assistant.reusable_fast_scan(frame))

    def test_sample_and_score_handle_degenerate_input(self):
        self.assertIsNone(rta_ocr.sample_frame_region(np.zeros((0, 0, 3), np.uint8)))
        self.assertIsNone(rta_ocr.sample_frame_region(None))
        self.assertEqual(
            rta_ocr.frame_change_score(None, np.zeros((4, 4), np.int16)), float("inf")
        )
        self.assertEqual(
            rta_ocr.frame_change_score(
                np.zeros((4, 4), np.int16), np.zeros((5, 5), np.int16)
            ),
            float("inf"),
        )
        self.assertEqual(
            rta_ocr.frame_change_score(
                np.zeros((4, 4), np.int16), np.zeros((4, 4), np.int16)
            ),
            0.0,
        )

    def test_sampling_is_much_cheaper_than_the_frame_it_gates(self):
        frame = np.random.randint(0, 255, (1964, 3024, 3), dtype=np.uint8)
        started = time.perf_counter()
        for _ in range(20):
            sample = rta_ocr.sample_frame_region(frame)
        sampling = (time.perf_counter() - started) / 20
        started = time.perf_counter()
        for _ in range(5):
            cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 94])
        encoding = (time.perf_counter() - started) / 5
        self.assertIsNotNone(sample)
        self.assertLess(sampling, encoding / 4)

    def test_an_unknown_screen_is_cached_for_the_gate(self):
        """An idle screen with no recognised text must reuse the gate too."""
        assistant = self._assistant()
        frame = self._frame()
        assistant.reusable_fast_scan(frame)
        assistant.note_fast_scan(rta.ScanResult(
            snapshot=rta.OCRSnapshot("", [], frame, (0, 0, 800, 400)),
            category="unknown", visible=False, prompt=None,
            prompt_region_checked=True, fast_ocr_used=True,
        ))
        reused = assistant.reusable_fast_scan(frame)
        self.assertIsNotNone(reused)
        self.assertEqual(reused.category, "unknown")
        self.assertEqual(assistant.frame_gate_skips, 1)

    def test_small_prompt_badge_is_sampled_by_the_finer_stride(self):
        """A 16 px badge cannot fall between sample rows at the 12 px stride."""
        self.assertEqual(rta_ocr.FRAME_GATE_STRIDE, 12)
        assistant = self._assistant()
        frame = np.full((1964, 3024, 3), 42, dtype=np.uint8)
        assistant.reusable_fast_scan(frame)
        assistant.last_fast_scan_sample = rta_ocr.sample_frame_region(frame)
        assistant.note_fast_scan(rta.ScanResult(
            snapshot=rta.OCRSnapshot("", [], frame, (0, 0, 3024, 1964)),
            category="unknown", visible=False, prompt=None,
            prompt_region_checked=True, fast_ocr_used=True,
        ))
        for top in (820, 821, 822, 823, 824, 825, 826, 827, 828, 829, 830, 831):
            badge = frame.copy()
            badge[top:top + 16, 1280:1320] = 235
            self.assertIsNone(
                assistant.reusable_fast_scan(badge),
                f"badge at row {top} was hidden by the gate",
            )


class ScanThrottleTests(unittest.TestCase):
    def test_tesseract_fallback_is_throttled_while_native_is_healthy(self):
        assistant = make_assistant(fast_ocr=FakeFastOCR(ready=True))
        now = time.monotonic()
        self.assertTrue(assistant.tesseract_fallback_due(now))
        assistant.last_frame_sample = np.zeros((4, 4, 3), np.int16)
        assistant.mark_tesseract_fallback(now)
        self.assertFalse(assistant.tesseract_fallback_due(now + 0.5))
        later = now + rta.TESSERACT_FALLBACK_INTERVAL + 0.1
        # The same sampled screen already had its rescue pass.
        self.assertFalse(assistant.tesseract_fallback_due(later))
        # A changed screen may use it again once the interval has elapsed.
        assistant.last_frame_sample = np.full((4, 4, 3), 90, np.int16)
        self.assertTrue(assistant.tesseract_fallback_due(later))

    def test_tesseract_fallback_is_immediate_without_native_or_after_a_failure(self):
        now = time.monotonic()
        no_native = make_assistant(fast_ocr=FakeFastOCR(ready=False))
        no_native.last_tesseract_fallback = now
        self.assertTrue(no_native.tesseract_fallback_due(now))
        failing = make_assistant(fast_ocr=FakeFastOCR(ready=True))
        failing.last_tesseract_fallback = now
        failing.last_native_failure = now - 0.5
        self.assertTrue(failing.tesseract_fallback_due(now))

    def test_scoped_fallback_misses_do_not_suppress_the_full_rescue(self):
        now = time.monotonic()
        assistant = make_assistant(fast_ocr=FakeFastOCR(ready=True))
        assistant.last_frame_sample = np.zeros((4, 4, 3), np.int16)
        assistant.mark_tesseract_fallback(now, scope="prompt")
        self.assertFalse(assistant.tesseract_fallback_due(now, scope="prompt"))
        self.assertTrue(assistant.tesseract_fallback_due(now, scope="full"))
        self.assertTrue(assistant.tesseract_fallback_due(now, scope="response"))
        assistant.mark_tesseract_fallback(now, scope="response")
        self.assertFalse(assistant.tesseract_fallback_due(now, scope="response"))
        self.assertTrue(assistant.tesseract_fallback_due(now, scope="full"))

    def test_fast_read_passes_quality_only_to_capable_engines(self):
        class QualityFastOCR(FakeFastOCR):
            supports_quality = True

            def __init__(self):
                super().__init__(ready=True)
                self.quality_reads = []

            def read(self, image, roi=None, quality="fast"):
                self.quality_reads.append((roi, quality))
                return super().read(image, roi=roi)

        engine = QualityFastOCR()
        assistant = make_assistant(fast_ocr=engine)
        snapshot = assistant._fast_read(
            RESPONSE_IMAGE, roi=(0.1, 0.2, 0.3, 0.4), quality="accurate"
        )
        self.assertIsNotNone(snapshot)
        self.assertEqual(engine.quality_reads, [((0.1, 0.2, 0.3, 0.4), "accurate")])
        plain = FakeFastOCR(ready=True)
        assistant = make_assistant(fast_ocr=plain)
        assistant._fast_read(RESPONSE_IMAGE, quality="accurate")
        self.assertEqual(plain.reads, [None])

    def test_second_opinion_reads_the_card_area_accurately_once_per_screen(self):
        snapshot = response_snapshot()

        class QualityFastOCR(FakeFastOCR):
            supports_quality = True

            def __init__(self):
                super().__init__(ready=True)
                self.quality_reads = []

            def read(self, image, roi=None, quality="fast"):
                self.quality_reads.append((roi, quality))
                return snapshot

        engine = QualityFastOCR()
        assistant = make_assistant(fast_ocr=engine)
        assistant.last_frame_sample = rta_ocr.sample_frame_region(RESPONSE_IMAGE)
        scan = rta.ScanResult()
        now = time.monotonic()
        self.assertTrue(assistant.second_opinion_scan(RESPONSE_IMAGE, scan, now))
        self.assertEqual(scan.category, "desk")
        self.assertTrue(scan.visible)
        self.assertIs(scan.snapshot, snapshot)
        self.assertEqual(engine.quality_reads, [(rta.SECOND_OPINION_ROI, "accurate")])
        # The same sampled screen reuses the accurate outcome.
        self.assertFalse(
            assistant.second_opinion_scan(RESPONSE_IMAGE, rta.ScanResult(), now + 5.0)
        )
        self.assertEqual(len(engine.quality_reads), 1)
        # A changed screen gets a new accurate pass.
        changed = RESPONSE_IMAGE.copy()
        changed[100:200, 100:300] = 200
        assistant.last_frame_sample = rta_ocr.sample_frame_region(changed)
        self.assertTrue(
            assistant.second_opinion_scan(changed, rta.ScanResult(), now + 5.0)
        )
        self.assertEqual(len(engine.quality_reads), 2)

    def test_second_opinion_respects_its_interval(self):
        snapshot = response_snapshot()

        class QualityFastOCR(FakeFastOCR):
            supports_quality = True

            def read(self, image, roi=None, quality="fast"):
                return snapshot

        assistant = make_assistant(fast_ocr=QualityFastOCR(ready=True))
        assistant.last_frame_sample = rta_ocr.sample_frame_region(RESPONSE_IMAGE)
        now = time.monotonic()
        self.assertTrue(assistant.second_opinion_scan(RESPONSE_IMAGE, rta.ScanResult(), now))
        changed = RESPONSE_IMAGE.copy()
        changed[100:200, 100:300] = 200
        assistant.last_frame_sample = rta_ocr.sample_frame_region(changed)
        self.assertFalse(
            assistant.second_opinion_scan(changed, rta.ScanResult(), now + 0.05)
        )

    def test_focused_response_scan_uses_native_accurate_crop_before_tesseract(self):
        snapshot = response_snapshot()

        class QualityFastOCR(FakeFastOCR):
            supports_quality = True

            def __init__(self):
                super().__init__(ready=True)
                self.quality_reads = []

            def read(self, image, roi=None, quality="fast"):
                self.quality_reads.append((roi, quality))
                return snapshot

        engine = QualityFastOCR()
        assistant = make_assistant(fast_ocr=engine)
        assistant.last_frame_sample = rta_ocr.sample_frame_region(RESPONSE_IMAGE)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=AssertionError("Tesseract should not run"),
        ):
            reply = assistant.focused_response_scan(RESPONSE_IMAGE, time.monotonic())
        self.assertIs(reply, snapshot)
        self.assertEqual(
            engine.quality_reads, [(rta.RESPONSE_FALLBACK_ROIS[0], "accurate")]
        )
        # The same screen is not re-read with the native engine.
        with patch("roblox_task_assistant.read_screen", return_value=snapshot):
            assistant.focused_response_scan(RESPONSE_IMAGE, time.monotonic() + 10.0)
        self.assertEqual(len(engine.quality_reads), 1)

    def test_focused_response_scan_falls_back_to_tesseract_when_native_misses(self):
        assistant = make_assistant(fast_ocr=FakeFastOCR(ready=True))
        snapshot = response_snapshot()
        with patch(
            "roblox_task_assistant.read_screen", return_value=snapshot
        ) as read_screen:
            reply = assistant.focused_response_scan(RESPONSE_IMAGE, time.monotonic())
        self.assertIs(reply, snapshot)
        self.assertEqual(read_screen.call_count, 1)


class IdleScanLoopTests(unittest.TestCase):
    def test_unchanged_idle_screen_stays_on_the_gate_after_one_rescue_cascade(self):
        frame = np.full((400, 800, 3), 60, dtype=np.uint8)
        fast = FakeFastOCR(ready=True)
        assistant = rta.TaskAssistant(
            lambda _message: None, lambda: False,
            capture_backend=FakeCaptureBackend(image=frame),
            input_backend=FakeInputBackend(),
            fast_ocr=fast,
        )
        assistant.wait_for_next_scan = lambda _started: None
        empty = rta.OCRSnapshot("", [], frame, (0, 0, 800, 400))
        reads = []

        def fake_read(image, roi=None, **kwargs):
            reads.append(roi)
            return empty

        with patch.object(rta, "frontmost_app_is_roblox", lambda: True), patch.object(
            rta, "read_screen", side_effect=fake_read
        ), patch.object(rta, "SCAN_INTERVAL", 0.0), patch.object(
            rta, "E_PROMPT_CROP_INTERVAL", 0.0
        ), patch.object(rta, "SECOND_OPINION_INTERVAL", 0.0):
            thread = threading.Thread(target=assistant.loop, daemon=True)
            thread.start()
            deadline = time.monotonic() + 5.0
            while assistant.frame_gate_skips < 5 and time.monotonic() < deadline:
                time.sleep(0.005)
            assistant.stop_event.set()
            thread.join(timeout=5.0)
        self.assertGreaterEqual(assistant.frame_gate_skips, 5)
        # The first cycle runs each scoped Tesseract rescue once (prompt crop,
        # full frame, task step, dialogue); identical frames stay on the gate
        # and never run them again.
        self.assertEqual(
            reads,
            [
                rta.PROMPT_ROI,
                None,
                rta.TASK_STEP_ROI,
                rta.DIALOGUE_FALLBACK_ROI,
            ],
        )


class ActivityLogBufferTests(unittest.TestCase):
    """The activity log keeps the session and can show more of it on demand."""

    def _buffer(self, **kwargs):
        import roblox_task_assistant_qt as qt

        return qt.LogBuffer(**kwargs)

    def test_visible_window_is_the_newest_entries(self):
        log = self._buffer(limit=3, capacity=50, step=2)
        for index in range(6):
            log.append(f"[{index}]", f"message {index}")
        self.assertEqual([m for _s, m in log.visible()], ["message 3", "message 4", "message 5"])

    def test_loading_more_reveals_older_entries(self):
        log = self._buffer(limit=2, capacity=50, step=2)
        for index in range(6):
            log.append(f"[{index}]", f"message {index}")
        self.assertTrue(log.can_load_more())
        self.assertEqual(log.load_more(), 4)
        self.assertEqual(
            [m for _s, m in log.visible()],
            ["message 2", "message 3", "message 4", "message 5"],
        )
        log.load_more()
        self.assertEqual(log.visible()[0][1], "message 0")
        self.assertFalse(log.can_load_more())

    def test_history_is_bounded_but_larger_than_the_view(self):
        log = self._buffer(limit=2, capacity=5, step=1)
        for index in range(12):
            log.append("[t]", f"message {index}")
        self.assertEqual(log.total(), 5)
        self.assertEqual([m for _s, m in log.visible()], ["message 10", "message 11"])


    def test_clear_resets_history_and_limit(self):
        log = self._buffer(limit=2, capacity=50, step=2)
        for index in range(6):
            log.append("[t]", f"message {index}")
        log.load_more()
        log.clear()
        self.assertEqual(len(log.visible()), 0)
        self.assertFalse(log.can_load_more())


class SleepBlockerTests(unittest.TestCase):
    def test_start_holds_and_stop_releases_on_macos(self):
        created = []

        def create(reason="RTA"):
            created.append(reason)
            return 4242

        released = []
        messages = []
        with patch("rta_platform.sys.platform", "darwin"), patch.object(
            rta_platform, "macos_create_sleep_assertion", create
        ), patch.object(
            rta_platform, "macos_release_sleep_assertion", released.append
        ):
            blocker = rta_platform.SleepBlocker(messages.append)
            self.assertTrue(blocker.start())
            self.assertTrue(blocker.active)
            self.assertEqual(released, [])
            blocker.stop()
            self.assertFalse(blocker.active)
            self.assertEqual(released, [4242])
            # Stopping twice must not release an id twice.
            blocker.stop()
            self.assertEqual(released, [4242])
        self.assertTrue(any("Keeping this Mac awake" in m for m in messages))

    def test_failed_assertion_is_reported_and_inactive(self):
        messages = []
        with patch("rta_platform.sys.platform", "darwin"), patch.object(
            rta_platform, "macos_create_sleep_assertion", lambda reason="RTA": 0
        ):
            blocker = rta_platform.SleepBlocker(messages.append)
            self.assertFalse(blocker.start())
            self.assertFalse(blocker.active)
        self.assertTrue(any("may idle-sleep" in m for m in messages))

    def test_windows_path_uses_execution_state(self):
        calls = []
        with patch("rta_platform.sys.platform", "win32"), patch.object(
            rta_platform, "windows_set_awake", lambda awake: calls.append(awake) or True
        ):
            blocker = rta_platform.SleepBlocker(lambda _m: None)
            self.assertTrue(blocker.start())
            blocker.stop()
        self.assertEqual(calls, [True, False])

    def test_scanner_start_and_stop_drive_the_blocker(self):
        assistant = make_assistant(automatic=False)
        started, stopped = [], []
        assistant.sleep_blocker.start = lambda: started.append(True) or True
        assistant.sleep_blocker.stop = lambda: stopped.append(True)
        with patch.object(assistant, "loop", lambda: None):
            assistant.start()
            assistant.thread.join(2.0)
            assistant.stop()
        self.assertEqual(started, [True])
        self.assertTrue(stopped)

    @unittest.skipUnless(sys.platform == "darwin", "pmset is macOS only")
    def test_real_assertion_is_visible_to_the_system(self):
        blocker = rta_platform.SleepBlocker(lambda _m: None)
        if not blocker.start():
            self.skipTest("This environment does not allow IOPM assertions")
        # Match this process only: another RTA instance on the machine may hold
        # an assertion with the same name.
        ours = f"pid {os.getpid()}("
        try:
            listed = subprocess.run(
                ["pmset", "-g", "assertions"], capture_output=True, text=True,
            ).stdout
            mine = [
                line for line in listed.splitlines()
                if ours in line and "Radiant Task Assistant is scanning" in line
            ]
            self.assertTrue(mine, listed)
        finally:
            blocker.stop()
        after = subprocess.run(
            ["pmset", "-g", "assertions"], capture_output=True, text=True,
        ).stdout
        self.assertFalse([
            line for line in after.splitlines()
            if ours in line and "Radiant Task Assistant is scanning" in line
        ])


class EHoldCancellationTests(unittest.TestCase):
    def _assistant(self, automatic):
        assistant = make_assistant(automatic=automatic)
        assistant.last_prompt_roi = (0.25, 0.25, 0.75, 0.75)
        assistant._fast_read = lambda image, roi=None: rta.OCRSnapshot(
            "", [], image, (0, 0, image.shape[1], image.shape[0])
        )
        assistant.capture_frame = lambda: RESPONSE_IMAGE
        return assistant

    def _run_handle_e(self, assistant, during_hold):
        events = []
        started = time.monotonic()
        real_sleep = time.sleep

        def fake_sleep(_seconds):
            during_hold()
            return real_sleep(0.02)

        with patch("roblox_task_assistant.sys.platform", "linux"), patch.object(
            assistant, "check_frontmost", lambda: True
        ), patch.object(
            rta, "foreground_roblox_state", lambda: (True, None)
        ), patch.object(
            rta, "set_e_key", lambda down, process_id=None: events.append(
                (down, round(time.monotonic() - started, 2))
            )
        ), patch.object(rta, "macos_secure_input_pid", lambda: 0), patch.object(
            rta, "E_HOLD_MIN_SECONDS", 0.5
        ), patch.object(rta.time, "sleep", fake_sleep):
            assistant.handle_e("E answer call")
        return events, time.monotonic() - started

    def test_turning_off_automatic_actions_releases_e_immediately(self):
        flags = {"automatic": True}
        assistant = rta.TaskAssistant(
            lambda _message: None,
            lambda: flags["automatic"],
            capture_backend=FakeCaptureBackend(),
            input_backend=FakeInputBackend(),
            fast_ocr=FakeFastOCR(ready=True),
        )
        assistant.last_prompt_roi = (0.25, 0.25, 0.75, 0.75)
        assistant._fast_read = lambda image, roi=None: rta.OCRSnapshot(
            "", [], image, (0, 0, image.shape[1], image.shape[0])
        )
        assistant.capture_frame = lambda: RESPONSE_IMAGE

        events, elapsed = self._run_handle_e(
            assistant, lambda: flags.__setitem__("automatic", False)
        )
        self.assertEqual([down for down, _t in events], [True, False])
        self.assertLess(elapsed, 0.4)
        self.assertFalse(assistant.e_prompt_latched)
        self.assertEqual(assistant.e_retry_count, 0)

    def test_stop_during_hold_releases_e_without_counting_a_retry(self):
        assistant = self._assistant(automatic=True)
        events, elapsed = self._run_handle_e(
            assistant, assistant.stop_event.set
        )
        self.assertEqual([down for down, _t in events], [True, False])
        self.assertLess(elapsed, 0.4)
        self.assertEqual(assistant.e_retry_count, 0)

    def test_followup_e_is_not_sent_after_automatic_actions_are_turned_off(self):
        assistant = self._assistant(automatic=False)
        sent = []
        with patch.object(rta, "set_e_key", lambda *args, **kwargs: sent.append(args)):
            assistant.handle_e("E follow-up action", expected_followup=True)
        self.assertEqual(sent, [])
        self.assertFalse(assistant.e_prompt_latched)

    def _run_hold_with_focus(self, states, hold_seconds=0.9):
        """Run one E hold whose foreground query returns each state in turn."""
        assistant = self._assistant(automatic=True)
        events = []
        started = time.monotonic()
        index = {"value": 0}

        def foreground_state():
            state = states[min(index["value"], len(states) - 1)]
            index["value"] += 1
            return state, None

        with patch("roblox_task_assistant.sys.platform", "win32"), patch.object(
            assistant, "check_frontmost", lambda: True
        ), patch.object(rta, "windows_input_blocked_by_uipi", lambda: False), patch.object(
            rta, "foreground_roblox_state", foreground_state
        ), patch.object(
            rta, "set_e_key", lambda down, process_id=None: events.append(
                (down, round(time.monotonic() - started, 2))
            )
        ), patch.object(rta, "macos_secure_input_pid", lambda: 0), patch.object(
            rta, "E_HOLD_MIN_SECONDS", hold_seconds
        ), patch.object(rta, "E_MAX_ATTEMPTS", 1):
            assistant.handle_e("E answer call")
        return events, time.monotonic() - started

    def test_unreadable_foreground_poll_does_not_abort_the_hold(self):
        """A single failed focus query must not release E mid-press."""
        events, elapsed = self._run_hold_with_focus(
            [True, True, None, True, True, True, True, True, True, True, True, True]
        )
        self.assertEqual([down for down, _t in events], [True, False])
        self.assertGreaterEqual(elapsed, 0.85)

    def test_sustained_unreadable_focus_releases_e(self):
        events, _elapsed = self._run_hold_with_focus([True] + [None] * 40, hold_seconds=1.5)
        self.assertEqual([down for down, _t in events], [True, False])
        # Released once the unknown window (0.5 s) elapsed, not at the full 1.5 s.
        self.assertLess(events[-1][1], 1.2)

    def test_another_app_in_front_releases_e_immediately(self):
        events, _elapsed = self._run_hold_with_focus([True, False, False], hold_seconds=1.5)
        self.assertEqual([down for down, _t in events], [True, False])
        # The key-up time, not the whole call: the post-release probe adds to elapsed.
        self.assertLess(events[-1][1], 0.4)

    def test_e_is_not_sent_when_uipi_blocks_windows_input(self):
        assistant = self._assistant(automatic=True)
        sent = []
        with patch("roblox_task_assistant.sys.platform", "win32"), patch.object(
            assistant, "check_frontmost", lambda: True
        ), patch.object(
            rta, "windows_input_blocked_by_uipi", lambda: True
        ), patch.object(
            rta, "set_e_key", lambda *args, **kwargs: sent.append(args)
        ):
            assistant.handle_e("E answer call")
        self.assertEqual(sent, [])
        self.assertFalse(assistant.e_prompt_latched)


class WindowsHoverRecheckTests(unittest.TestCase):
    def _windows_click(self, assistant, input_backend, snapshot, during_hover):
        assistant.capture_rect = (0, 0, 2000, 1000)
        assistant.last_capture_time = time.monotonic()
        with patch("roblox_task_assistant.sys.platform", "win32"), patch(
            "roblox_task_assistant.time.sleep", side_effect=during_hover
        ):
            return assistant.click((1000, 600, "Will do"), snapshot, "Will do")

    def _snapshot(self):
        return rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 990, 590, 100, 20, 100)],
            RESPONSE_IMAGE,
            (0, 0, 2000, 1000),
        )

    def test_stop_during_hover_cancels_click(self):
        input_backend = FakeInputBackend(bounds=(0, 0, 2000, 1000))
        assistant = make_assistant(
            input_backend=input_backend, automatic=True
        )
        assistant.check_frontmost = lambda: True

        def during_hover(_seconds):
            assistant.stop_event.set()

        self.assertFalse(self._windows_click(
            assistant, input_backend, self._snapshot(), during_hover
        ))
        self.assertEqual(input_backend.moves, [(1000, 600)])
        self.assertEqual(input_backend.confirms, [(1000, 600)])
        self.assertEqual(input_backend.clicks, 0)

    def test_automatic_disabled_during_hover_cancels_click(self):
        input_backend = FakeInputBackend(bounds=(0, 0, 2000, 1000))
        state = {"automatic": True}
        assistant = make_assistant(
            input_backend=input_backend, automatic=True
        )
        assistant.get_automatic = lambda: state["automatic"]
        assistant.check_frontmost = lambda: True

        def during_hover(_seconds):
            state["automatic"] = False

        self.assertFalse(self._windows_click(
            assistant, input_backend, self._snapshot(), during_hover
        ))
        self.assertEqual(input_backend.clicks, 0)

    def test_foreground_change_during_hover_cancels_click(self):
        input_backend = FakeInputBackend(bounds=(0, 0, 2000, 1000))
        assistant = make_assistant(
            input_backend=input_backend, automatic=True
        )
        values = iter([True, False])
        with patch(
            "roblox_task_assistant.frontmost_app_is_roblox",
            side_effect=lambda: next(values, False),
        ) as frontmost:
            self.assertFalse(self._windows_click(
                assistant, input_backend, self._snapshot(), lambda _s: None
            ))
        self.assertEqual(frontmost.call_count, 2)
        self.assertEqual(input_backend.clicks, 0)

    def test_pointer_confirmation_failure_cancels_click(self):
        input_backend = FakeInputBackend(bounds=(0, 0, 2000, 1000))
        input_backend.confirm_pointer = lambda _x, _y: (_ for _ in ()).throw(
            RuntimeError("pointer moved")
        )
        assistant = make_assistant(
            input_backend=input_backend, automatic=True
        )
        assistant.check_frontmost = lambda: True
        self.assertFalse(self._windows_click(
            assistant, input_backend, self._snapshot(), lambda _s: None
        ))
        self.assertEqual(input_backend.clicks, 0)


class SourceCoordinateValidationTests(unittest.TestCase):
    def test_invalid_source_points_are_rejected_without_input(self):
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        snapshot = rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 20, 20, 30, 10, 100)],
            image,
            (0, 0, 200, 100),
        )
        invalid_points = [
            (-1, 20, "Will do"),
            (200, 20, "Will do"),
            (20, -1, "Will do"),
            (20, 100, "Will do"),
            (float("nan"), 20, "Will do"),
            (float("inf"), 20, "Will do"),
            (float("-inf"), 20, "Will do"),
            ("10", 20, "Will do"),
            (None, 20, "Will do"),
        ]
        for point in invalid_points:
            input_backend = FakeInputBackend(bounds=(-200, 0, 2000, 100))
            assistant = make_assistant(
                input_backend=input_backend, automatic=True
            )
            assistant.capture_rect = (-200, 0, 200, 100)
            assistant.last_capture_time = time.monotonic()
            assistant.check_frontmost = lambda: True
            with patch(
                "roblox_task_assistant.frontmost_app_is_roblox",
                return_value=True,
            ):
                clicked = assistant.click(point, snapshot, "Will do")
            self.assertFalse(clicked, point)
            self.assertEqual(input_backend.moves, [], point)
            self.assertEqual(input_backend.clicks, 0, point)

    def test_valid_source_edge_on_negative_monitor_still_clicks(self):
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        snapshot = rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 0, 0, 10, 10, 100)],
            image,
            (0, 0, 200, 100),
        )
        input_backend = FakeInputBackend(bounds=(-200, 0, 2000, 100))
        assistant = make_assistant(
            input_backend=input_backend, automatic=True
        )
        assistant.capture_rect = (-200, 0, 200, 100)
        assistant.last_capture_time = time.monotonic()
        assistant.check_frontmost = lambda: True
        with patch("roblox_task_assistant.sys.platform", "darwin"), patch(
            "roblox_task_assistant.macos_accessibility_granted",
            return_value=True,
        ):
            clicked = assistant.click((0, 0, "Will do"), snapshot, "Will do")
        self.assertTrue(clicked)
        self.assertEqual(input_backend.moves, [(-200, 0)])
        self.assertEqual(input_backend.clicks, 1)


class CaptureRectClearingTests(unittest.TestCase):
    def test_capture_frame_clears_rect_when_backend_returns_none(self):
        capture = FakeCaptureBackend(rect=(-1920, 0, 1920, 1080))
        assistant = make_assistant(capture=capture)
        assistant.capture_frame()
        self.assertEqual(assistant.capture_rect, (-1920, 0, 1920, 1080))
        capture.rect = None
        assistant.capture_frame()
        self.assertIsNone(assistant.capture_rect)


class WindowsInputErrorTests(unittest.TestCase):
    def test_windows_input_error_uses_formatted_reason_string(self):
        with patch.object(
            rta_platform.ctypes,
            "FormatError",
            create=True,
            return_value="The parameter is incorrect.",
        ) as formatter:
            message = rta_platform.windows_input_error(
                "click", "SendInput failed", 87
            )
        formatter.assert_called_once_with(87)
        self.assertIn("Windows error 87: The parameter is incorrect.", message)

    def test_windows_input_error_preserves_uipi_hint(self):
        message = rta_platform.windows_input_error("click", "SendInput failed", 5)
        self.assertIn("Windows error 5, access denied", message)
        self.assertIn("UIPI", message)


class ForegroundProcessIdentityTests(unittest.TestCase):
    def _is_roblox(self, process_name, title=""):
        with patch("roblox_task_assistant.sys.platform", "win32"), patch(
            "roblox_task_assistant.windows_foreground_process_name",
            return_value=process_name,
        ), patch(
            "roblox_task_assistant.windows_foreground_window_title",
            return_value=title,
        ):
            return rta.frontmost_app_is_roblox()

    def test_player_executables_are_authorized(self):
        self.assertTrue(self._is_roblox("RobloxPlayerBeta.exe"))
        self.assertTrue(self._is_roblox("RobloxPlayer.exe"))
        self.assertTrue(self._is_roblox(r"C:\Games\RobloxPlayerBeta.exe"))

    def test_studio_installers_browsers_and_substrings_are_rejected(self):
        self.assertFalse(self._is_roblox("RobloxStudioBeta.exe"))
        self.assertFalse(self._is_roblox("RobloxPlayerInstaller.exe"))
        self.assertFalse(self._is_roblox("chrome.exe", "Roblox - Google Chrome"))
        self.assertFalse(self._is_roblox("MyRobloxHelper.exe"))
        self.assertFalse(self._is_roblox("RobloxPlayerBeta.exe.bak"))

    def test_missing_process_or_window_is_rejected(self):
        self.assertFalse(self._is_roblox("", "Roblox"))
        self.assertFalse(self._is_roblox("", ""))
        self.assertFalse(self._is_roblox("   ", "RobloxPlayerBeta.exe"))


class OcrFallbackTests(unittest.TestCase):
    def test_scan_e_prompt_falls_back_when_native_ready_but_raises(self):
        fast = RaisingFastOCR()
        assistant = make_assistant(fast_ocr=fast)
        fallback_snapshot = rta.OCRSnapshot(
            "", [], RESPONSE_IMAGE, (500, 250, 1500, 750)
        )
        with patch(
            "roblox_task_assistant.read_screen", return_value=fallback_snapshot
        ) as read_screen:
            snapshot, prompt = assistant.scan_e_prompt(RESPONSE_IMAGE)
        self.assertIs(snapshot, fallback_snapshot)
        self.assertIsNone(prompt)
        self.assertEqual(fast.reads, [None])
        read_screen.assert_called_once()

    def test_scan_e_prompt_propagates_missing_tesseract(self):
        fast = RaisingFastOCR()
        assistant = make_assistant(fast_ocr=fast)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=rta.pytesseract.pytesseract.TesseractNotFoundError(),
        ):
            with self.assertRaises(rta.pytesseract.pytesseract.TesseractNotFoundError):
                assistant.scan_e_prompt(RESPONSE_IMAGE)

    def test_successful_native_empty_read_does_not_run_tesseract(self):
        fast = FakeFastOCR(ready=True)
        assistant = make_assistant(fast_ocr=fast)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=AssertionError("Tesseract should not run"),
        ):
            snapshot, prompt = assistant.scan_e_prompt(RESPONSE_IMAGE)
        self.assertIsNotNone(snapshot)
        self.assertIsNone(prompt)
        self.assertEqual(fast.reads, [None])

    def test_scan_cached_prompt_regions_falls_back_on_native_exception(self):
        fast = RaisingFastOCR()
        assistant = make_assistant(fast_ocr=fast)
        assistant.cached_monitor_roi = (0.1, 0.2, 0.3, 0.4)
        fallback_snapshot = rta.OCRSnapshot(
            "", [], RESPONSE_IMAGE, (200, 200, 600, 400)
        )
        with patch(
            "roblox_task_assistant.read_screen", return_value=fallback_snapshot
        ) as read_screen:
            result = assistant.scan_cached_prompt_regions(RESPONSE_IMAGE)
        self.assertIsNone(result)
        self.assertEqual(fast.reads, [(0.1, 0.2, 0.3, 0.4)])
        read_screen.assert_called_once()

    def test_scan_cached_prompt_regions_propagates_missing_tesseract(self):
        assistant = make_assistant(fast_ocr=FakeFastOCR(ready=False))
        assistant.cached_monitor_roi = (0.1, 0.2, 0.3, 0.4)
        with patch(
            "roblox_task_assistant.read_screen",
            side_effect=rta.pytesseract.pytesseract.TesseractNotFoundError(),
        ):
            with self.assertRaises(rta.pytesseract.pytesseract.TesseractNotFoundError):
                assistant.scan_cached_prompt_regions(RESPONSE_IMAGE)

    def test_tesseract_missing_message_matches_ui_prompt_prefix(self):
        messages = []
        assistant = rta.TaskAssistant(
            messages.append,
            lambda: False,
            capture_backend=FakeCaptureBackend(),
            input_backend=FakeInputBackend(),
            fast_ocr=FakeFastOCR(ready=False),
        )
        with patch("roblox_task_assistant.sys.platform", "win32"):
            assistant.log_tesseract_missing()
        self.assertTrue(any(
            message.startswith("Tesseract was not found") for message in messages
        ))

    def test_windows_ocr_ready_then_error_counts_before_read_fallback(self):
        fast = RaisingFastOCR("driver failure")
        assistant = make_assistant(fast_ocr=fast)
        self.assertIsNone(assistant._fast_read(RESPONSE_IMAGE))
        self.assertEqual(fast.reads, [None])


class WindowsOcrLifecycleTests(unittest.TestCase):
    def _new_ocr(self, factory):
        with patch.object(
            rta_ocr.WindowsOCR, "_schedule_prepare", lambda self: None
        ):
            backend = rta_ocr.WindowsOCR()
        return backend

    def _cleanup(self, backend, workers):
        for worker in workers:
            worker.alive = False
        if backend is not None:
            backend.close(timeout=0.05)

    def test_read_never_starts_worker_or_waits_for_initialization(self):
        created = []

        def factory():
            worker = FakeWindowsWorker()
            created.append(worker)
            return worker

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ):
            backend = self._new_ocr(factory)
            backend.error = "Windows OCR is not ready; using Tesseract for this scan."
            started = time.monotonic()
            with self.assertRaises(RuntimeError):
                backend.read(RESPONSE_IMAGE)
            elapsed = time.monotonic() - started
        self.assertFalse(backend.ready)
        self.assertEqual(created, [])
        self.assertLess(elapsed, 0.5)
        self._cleanup(backend, created)

    def test_recognition_timeout_retires_worker_and_marks_unavailable(self):
        created = []
        factory = lambda: created.append(FakeWindowsWorker()) or created[-1]
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(rta_ocr, "WINDOWS_OCR_TIMEOUT_SECONDS", 0.03):
            backend = self._new_ocr(factory)
            self.assertTrue(backend._start_worker_locked(force=True))
            worker = created[0]
            self.assertTrue(backend.ready)
            with self.assertRaises(RuntimeError) as raised:
                backend.read(RESPONSE_IMAGE)
            self.assertIn("timed out", str(raised.exception))
            self.assertFalse(backend.ready)
            self.assertIsNone(backend._worker)
            self.assertEqual(backend._retired_workers, [worker])
            self.assertEqual(worker.start_count, 1)
            started = time.monotonic()
            with patch.object(
                rta_ocr, "WINDOWS_OCR_TIMEOUT_SECONDS", 8.0
            ), patch.object(rta_ocr, "WINDOWS_OCR_INIT_TIMEOUT_SECONDS", 8.0):
                with self.assertRaises(RuntimeError):
                    backend.read(RESPONSE_IMAGE)
            self.assertLess(time.monotonic() - started, 0.5)
            self.assertEqual(created, [worker])
        self._cleanup(backend, created)

    def test_initialization_timeout_retires_worker(self):
        created = []
        factory = lambda: created.append(
            FakeWindowsWorker(auto_init=False)
        ) or created[-1]
        with patch("rta_ocr._WindowsOCRWorker", factory), patch.object(
            rta_ocr, "WINDOWS_OCR_INIT_TIMEOUT_SECONDS", 0.03
        ):
            backend = self._new_ocr(factory)
            self.assertFalse(backend._start_worker_locked(force=True))
            worker = created[0]
            self.assertFalse(backend.ready)
            self.assertIn("initialization timed out", backend.error)
            self.assertEqual(backend._retired_workers, [worker])
            self.assertIn(None, list(worker.requests.queue))
        self._cleanup(backend, created)

    def test_init_failure_is_asynchronous_and_recovers(self):
        created = []
        configs = [
            {"init_error": "import failed", "init_error_kind": "import"},
            {},
        ]

        def factory():
            worker = FakeWindowsWorker(**configs[min(len(created), 1)])
            created.append(worker)
            return worker

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ):
            backend = self._new_ocr(factory)
            self.assertFalse(backend._start_worker_locked(force=True))
            self.assertFalse(backend.ready)
            self.assertEqual(backend.init_error_kind, "import")
            backend._last_prepare_attempt = 0.0
            backend._last_worker_attempt = 0.0
            backend.ensure_ready()
            self.assertTrue(wait_until(lambda: backend.ready))
            self.assertEqual(len(created), 2)
            self.assertTrue(created[1].alive)
        self._cleanup(backend, created)

    def test_dead_worker_marks_unavailable_and_restarts_asynchronously(self):
        created = []
        factory = lambda: created.append(FakeWindowsWorker()) or created[-1]
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ):
            backend = self._new_ocr(factory)
            self.assertTrue(backend._start_worker_locked(force=True))
            worker1 = created[0]
            worker1.alive = False
            self.assertFalse(backend.ensure_ready())
            self.assertFalse(backend.ready)
            self.assertEqual(len(created), 1)
            backend._last_worker_attempt = 0.0
            backend._last_prepare_attempt = 0.0
            self.assertFalse(backend.ready)
            backend.ensure_ready()
            self.assertTrue(wait_until(lambda: backend.ready))
            self.assertEqual(len(created), 2)
        self._cleanup(backend, created)

    def test_only_one_preparation_thread_runs_at_a_time(self):
        started = threading.Event()
        created = []

        def factory():
            worker = FakeWindowsWorker(auto_init=False, started_event=started)
            created.append(worker)
            return worker

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(rta_ocr, "WINDOWS_OCR_INIT_TIMEOUT_SECONDS", 2.0):
            backend = self._new_ocr(factory)
            backend._schedule_prepare()
            self.assertTrue(started.wait(1.0))
            backend._schedule_prepare()
            backend._schedule_prepare()
            backend.ensure_ready()
            self.assertEqual(len(created), 1)
            self.assertTrue(backend._preparing)
            created[0].init_event.set()
            self.assertTrue(wait_until(lambda: backend.ready))
            self.assertTrue(wait_until(lambda: not backend._preparing))
            self.assertEqual(len(created), 1)
        self._cleanup(backend, created)

    def test_retired_workers_are_bounded_and_reap_allows_recovery(self):
        created = []
        factory = lambda: created.append(FakeWindowsWorker()) or created[-1]
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(rta_ocr, "WINDOWS_OCR_TIMEOUT_SECONDS", 0.02):
            backend = self._new_ocr(factory)
            for _index in range(rta_ocr.WINDOWS_OCR_MAX_RETIRED_WORKERS):
                self.assertTrue(backend._start_worker_locked(force=True))
                with self.assertRaises(RuntimeError):
                    backend.read(RESPONSE_IMAGE)
            self.assertEqual(
                len(backend._retired_workers),
                rta_ocr.WINDOWS_OCR_MAX_RETIRED_WORKERS,
            )
            self.assertFalse(backend._start_worker_locked(force=True))
            self.assertEqual(
                len(created), rta_ocr.WINDOWS_OCR_MAX_RETIRED_WORKERS
            )
            self.assertIn("too many stalled workers", backend.error)
            backend._last_prepare_attempt = 0.0
            backend._last_worker_attempt = 0.0
            self.assertFalse(backend.ensure_ready())
            self.assertEqual(
                len(created), rta_ocr.WINDOWS_OCR_MAX_RETIRED_WORKERS
            )
            created[0].alive = False
            backend.ensure_ready()
            self.assertTrue(wait_until(lambda: backend.ready))
            self.assertEqual(
                len(created), rta_ocr.WINDOWS_OCR_MAX_RETIRED_WORKERS + 1
            )
            self.assertLess(
                len(backend._retired_workers),
                rta_ocr.WINDOWS_OCR_MAX_RETIRED_WORKERS,
            )
            self.assertIn(0, created[0].join_calls)
        self._cleanup(backend, created)

    def test_late_result_does_not_contaminate_newer_request(self):
        created = []
        fresh_words = [rta.OCRWord("Fresh", 10, 10, 50, 20, 100)]
        old_words = [rta.OCRWord("Stale", 10, 10, 50, 20, 100)]

        def respond(item):
            done = item[3]
            done["result"] = list(fresh_words)
            done["event"].set()

        def factory():
            if not created:
                worker = FakeWindowsWorker()
            else:
                worker = FakeWindowsWorker(handler=respond)
            created.append(worker)
            return worker

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(rta_ocr, "WINDOWS_OCR_TIMEOUT_SECONDS", 0.03):
            backend = self._new_ocr(factory)
            self.assertTrue(backend._start_worker_locked(force=True))
            with self.assertRaises(RuntimeError):
                backend.read(RESPONSE_IMAGE)
            old_request = created[0].requests.get_nowait()
            old_done = old_request[3]
            self.assertTrue(backend._start_worker_locked(force=True))
            snapshot = backend.read(RESPONSE_IMAGE)
            self.assertEqual([word.text for word in snapshot.words], ["Fresh"])
            old_done["result"] = old_words
            old_done["event"].set()
            second = backend.read(RESPONSE_IMAGE)
            self.assertEqual([word.text for word in second.words], ["Fresh"])
        self._cleanup(backend, created)


class WindowsOcrRecoveryTests(unittest.TestCase):
    def _new_backend(self):
        with patch.object(rta_ocr.WindowsOCR, "_schedule_prepare", lambda self: None):
            return rta_ocr.WindowsOCR()

    def _cleanup(self, backend, workers):
        for worker in workers:
            worker.alive = False
        backend.close(timeout=0.05)

    def test_recognition_error_retires_worker_and_recovers(self):
        created = []
        fresh_words = [rta.OCRWord("Recovered", 10, 10, 80, 20, 100)]

        def fail(item):
            done = item[3]
            done["error"] = "injected recognition error"
            done["event"].set()

        def succeed(item):
            done = item[3]
            done["result"] = list(fresh_words)
            done["event"].set()

        def factory():
            handler = fail if not created else succeed
            worker = FakeWindowsWorker(handler=handler)
            created.append(worker)
            return worker

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ):
            backend = self._new_backend()
            try:
                self.assertTrue(backend._start_worker_locked(force=True))
                failed_worker = created[0]
                with self.assertRaisesRegex(RuntimeError, "recognition failed"):
                    backend.read(RESPONSE_IMAGE)
                self.assertFalse(backend.ready)
                self.assertIsNone(backend._worker)
                self.assertIn("injected recognition error", backend.error)
                self.assertIn(failed_worker, backend._retired_workers)

                backend._last_prepare_attempt = 0.0
                backend._last_worker_attempt = 0.0
                backend.ensure_ready()
                self.assertTrue(wait_until(lambda: backend.ready))
                snapshot = backend.read(RESPONSE_IMAGE)
                self.assertEqual([word.text for word in snapshot.words], ["Recovered"])
                self.assertEqual(len(created), 2)
            finally:
                self._cleanup(backend, created)

    def test_close_during_initialization_prevents_worker_install(self):
        started = threading.Event()
        created = []

        def factory():
            worker = FakeWindowsWorker(auto_init=False, started_event=started)
            created.append(worker)
            return worker

        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(rta_ocr, "WINDOWS_OCR_INIT_TIMEOUT_SECONDS", 2.0):
            backend = self._new_backend()
            backend._schedule_prepare()
            self.assertTrue(started.wait(1.0))
            worker = created[0]
            backend.close(timeout=0.05)
            self.assertTrue(backend._closed)
            self.assertIn(None, list(worker.requests.queue))

            worker.init_event.set()
            self.assertTrue(wait_until(lambda: not backend._preparing))
            self.assertFalse(backend.ready)
            self.assertIsNone(backend._worker)
            self.assertFalse(backend.ensure_ready())
            self.assertEqual(len(created), 1)
            self._cleanup(backend, created)

    def test_close_is_not_blocked_by_recognition_wait(self):
        created = []
        factory = lambda: created.append(FakeWindowsWorker()) or created[-1]
        errors = []
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(rta_ocr, "WINDOWS_OCR_TIMEOUT_SECONDS", 0.6):
            backend = self._new_backend()
            try:
                self.assertTrue(backend._start_worker_locked(force=True))
                worker = created[0]

                def read():
                    try:
                        backend.read(RESPONSE_IMAGE)
                    except Exception as exc:
                        errors.append(exc)

                reader = threading.Thread(target=read)
                reader.start()
                self.assertTrue(wait_until(lambda: worker.requests.qsize() == 1))
                started = time.monotonic()
                backend.close(timeout=0.05)
                self.assertLess(time.monotonic() - started, 0.35)
                reader.join(1.0)
                self.assertFalse(reader.is_alive())
                self.assertTrue(errors)
                self.assertIn("closed", str(errors[0]).lower())
            finally:
                self._cleanup(backend, created)

    def test_english_ocr_is_preferred_when_available(self):
        calls = []
        english_engine = object()

        class Language:
            def __init__(self, language_tag):
                self.language_tag = language_tag

        class OcrEngine:
            available_recognizer_languages = [Language("fr-FR")]

            @staticmethod
            def try_create_from_language(language):
                calls.append(language.language_tag)
                return english_engine if language.language_tag == "en-US" else None

            @staticmethod
            def try_create_from_user_profile_languages():
                calls.append("profile")
                return None

        engine = rta_ocr._create_windows_ocr_engine(
            SimpleNamespace(OcrEngine=OcrEngine), SimpleNamespace(Language=Language)
        )
        self.assertIs(engine, english_engine)
        self.assertEqual(calls, ["en-US"])


class WindowsOcrScalingTests(unittest.TestCase):
    def test_target_size_exact_maximum_is_not_resized(self):
        self.assertEqual(
            rta_ocr.windows_ocr_target_size(4096, 2048, 4096), (4096, 2048)
        )
        self.assertEqual(
            rta_ocr.windows_ocr_target_size(3000, 1500, 4096), (3000, 1500)
        )

    def test_target_size_respects_maximum_near_and_extreme_ratios(self):
        cases = [
            (4097, 100, 4096),
            (4100, 2000, 4096),
            (10_000, 10, 4096),
            (10_000, 10_000, 4096),
            (10**9, 1, 4096),
            (1, 10**9, 4096),
        ]
        for width, height, maximum in cases:
            out_width, out_height = rta_ocr.windows_ocr_target_size(
                width, height, maximum
            )
            self.assertGreaterEqual(out_width, 1, (width, height))
            self.assertGreaterEqual(out_height, 1, (width, height))
            self.assertLessEqual(out_width, maximum, (width, height))
            self.assertLessEqual(out_height, maximum, (width, height))

    def test_target_size_preserves_small_upscale_and_limits_it(self):
        self.assertEqual(rta_ocr.windows_ocr_target_size(1000, 500, 0), (2000, 1000))
        self.assertEqual(rta_ocr.windows_ocr_target_size(1000, 500, 600), (600, 300))

    def test_recognize_passes_actual_bounded_bitmap_and_maps_words(self):
        class FakeDataWriter:
            def __init__(self):
                self.payload = None
                self.closed = False

            def write_bytes(self, payload):
                self.payload = bytes(payload)

            def detach_buffer(self):
                return self.payload

            def close(self):
                self.closed = True

        class FakeBitmap:
            instances = []

            def __init__(self, pixel_format, width, height):
                self.pixel_format = pixel_format
                self.width = width
                self.height = height
                self.buffer_length = None
                self.closed = False
                FakeBitmap.instances.append(self)

            def copy_from_buffer(self, buffer):
                self.buffer_length = len(buffer)

            def close(self):
                self.closed = True

        class FakeImaging:
            BitmapPixelFormat = SimpleNamespace(RGBA8="RGBA8")
            SoftwareBitmap = FakeBitmap

        writer_instances = []

        class FakeWriter(FakeDataWriter):
            def __init__(self):
                super().__init__()
                writer_instances.append(self)

        class FakeStreams:
            DataWriter = FakeWriter

        result = SimpleNamespace(
            lines=[
                SimpleNamespace(
                    words=[
                        SimpleNamespace(
                            text="Hello",
                            bounding_rect=SimpleNamespace(
                                x=100.0, y=50.0, width=20.0, height=10.0
                            ),
                        )
                    ]
                )
            ]
        )

        class FakeAsync:
            def get(self):
                return result

        class FakeEngine:
            def __init__(self):
                self.dimensions = []

            def recognize_async(self, bitmap):
                self.dimensions.append((bitmap.width, bitmap.height))
                return FakeAsync()

        worker = SimpleNamespace(
            engine=FakeEngine(), max_dimension=4096
        )
        crop = np.zeros((2000, 4100, 3), dtype=np.uint8)
        words = rta_ocr._WindowsOCRWorker._recognize(
            worker, crop, 0, 0, FakeImaging, FakeStreams
        )
        bitmap = FakeBitmap.instances[0]
        out_width, out_height = worker.engine.dimensions[0]
        self.assertLessEqual(out_width, 4096)
        self.assertLessEqual(out_height, 4096)
        self.assertEqual((out_width, out_height), (bitmap.width, bitmap.height))
        self.assertEqual(bitmap.buffer_length, out_width * out_height * 4)
        self.assertTrue(bitmap.closed)
        self.assertTrue(writer_instances[0].closed)
        expected = (
            round(100.0 * 4100 / out_width),
            round(50.0 * 2000 / out_height),
            max(1, round(20.0 * 4100 / out_width)),
            max(1, round(10.0 * 2000 / out_height)),
        )
        self.assertEqual(len(words), 1)
        self.assertEqual(
            (words[0].x, words[0].y, words[0].w, words[0].h), expected
        )

    def test_recognize_skips_resize_when_original_is_within_limit(self):
        class FakeWriter:
            def write_bytes(self, payload):
                self.payload = payload

            def detach_buffer(self):
                return self.payload

        class FakeBitmap:
            instances = []

            def __init__(self, _fmt, width, height):
                self.width = width
                self.height = height
                FakeBitmap.instances.append(self)

            def copy_from_buffer(self, _buffer):
                pass

        imaging = SimpleNamespace(
            BitmapPixelFormat=SimpleNamespace(RGBA8="RGBA8"),
            SoftwareBitmap=FakeBitmap,
        )
        streams = SimpleNamespace(DataWriter=FakeWriter)
        result = SimpleNamespace(lines=[])
        engine = SimpleNamespace(
            recognize_async=lambda _bitmap: SimpleNamespace(get=lambda: result)
        )
        worker = SimpleNamespace(engine=engine, max_dimension=4096)
        crop = np.zeros((1500, 3000, 3), dtype=np.uint8)
        with patch.object(
            rta_ocr.cv2,
            "resize",
            side_effect=AssertionError("resize should not run"),
        ):
            words = rta_ocr._WindowsOCRWorker._recognize(
                worker, crop, 0, 0, imaging, streams
            )
        self.assertEqual(words, [])
        self.assertEqual(
            (FakeBitmap.instances[-1].width, FakeBitmap.instances[-1].height),
            (3000, 1500),
        )
        # The detailed hint upscales the same 4.5 MP crop within the 8 MP
        # budget instead of staying at native resolution.
        words = rta_ocr._WindowsOCRWorker._recognize(
            worker, crop, 0, 0, imaging, streams, detailed=True
        )
        expected = rta_ocr.windows_ocr_target_size(3000, 1500, 4096, detailed=True)
        self.assertGreater(expected[0], 3000)
        self.assertEqual(
            (FakeBitmap.instances[-1].width, FakeBitmap.instances[-1].height),
            expected,
        )

    def test_detailed_read_gets_a_longer_wait_than_a_fast_read(self):
        def slow_handler(item):
            done = item[3]

            def respond():
                done["result"] = []
                done["event"].set()

            timer = threading.Timer(0.12, respond)
            timer.daemon = True
            timer.start()

        created = []
        factory = lambda: created.append(
            FakeWindowsWorker(handler=slow_handler)
        ) or created[-1]
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(
            rta_ocr.WindowsOCR, "_schedule_prepare", lambda self: None
        ), patch.object(
            rta_ocr, "WINDOWS_OCR_TIMEOUT_SECONDS", 0.04
        ), patch.object(
            rta_ocr, "WINDOWS_OCR_DETAILED_TIMEOUT_SECONDS", 0.5
        ):
            backend = rta_ocr.WindowsOCR()
            self.assertTrue(backend._start_worker_locked(force=True))
            # The fast wait expires before the fake helper answers.
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                backend.read(RESPONSE_IMAGE)
            self.assertFalse(backend.ready)
            self.assertTrue(backend._start_worker_locked(force=True))
            snapshot = backend.read(RESPONSE_IMAGE, quality="accurate")
            self.assertEqual(snapshot.words, [])
            backend.close(timeout=0.05)
        for worker in created:
            worker.alive = False
        self.assertEqual(len(created), 2)

    def test_read_routes_quality_hint_to_the_ocr_worker(self):
        seen = []

        def handler(item):
            seen.append(bool(item[4]) if len(item) > 4 else False)
            done = item[3]
            done["result"] = []
            done["event"].set()

        created = []
        factory = lambda: created.append(
            FakeWindowsWorker(handler=handler)
        ) or created[-1]
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr._WindowsOCRWorker", factory
        ), patch.object(
            rta_ocr.WindowsOCR, "_schedule_prepare", lambda self: None
        ):
            backend = rta_ocr.WindowsOCR()
            self.assertTrue(backend._start_worker_locked(force=True))
            backend.read(RESPONSE_IMAGE)
            backend.read(RESPONSE_IMAGE, quality="accurate")
            backend.close(timeout=0.05)
        for worker in created:
            worker.alive = False
        self.assertEqual(seen, [False, True])


@unittest.skipUnless(
    sys.platform == "darwin",
    "Vision helper pipe I/O uses macOS pipe select support",
)
class VisionOcrPipeIOTests(unittest.TestCase):
    def _spawn_fake_helper(self, script):
        process = subprocess.Popen(
            [sys.executable, "-c", script],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0,
        )
        self.addCleanup(self._cleanup_process, process)
        vision = rta_ocr.VisionOCR.__new__(rta_ocr.VisionOCR)
        vision.lock = threading.Lock()
        vision.helper_binary = sys.executable
        vision.last_spawn = 0.0
        vision.process = None
        vision.ready = False
        vision.error = ""
        vision._helper_warm = False
        vision._preparing = False
        vision._prepare_lock = threading.Lock()
        vision._last_prepare_attempt = 0.0
        with patch("rta_ocr.subprocess.Popen", return_value=process):
            with vision.lock:
                vision._spawn_helper()
        return vision, process

    @staticmethod
    def _cleanup_process(process):
        if process.poll() is None:
            try:
                process.kill()
            except Exception:
                pass
        try:
            process.wait(timeout=2.0)
        except Exception:
            pass
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    def test_partial_response_line_times_out(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, write_fd)
        os.set_blocking(read_fd, False)
        with os.fdopen(read_fd, "rb", buffering=0) as stream:
            os.write(write_fd, b'{"rows": [')
            started = time.monotonic()
            with self.assertRaises(TimeoutError):
                rta_ocr._read_pipe_line(stream, 0.05)
            self.assertLess(time.monotonic() - started, 1.0)

    def test_blocked_request_write_times_out(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        os.set_blocking(write_fd, False)
        with os.fdopen(write_fd, "wb", buffering=0) as stream:
            with self.assertRaises(TimeoutError):
                rta_ocr._write_pipe_all(
                    stream, b"x" * (1024 * 1024), 0.05
                )

    def test_read_returns_parsed_words_from_helper(self):
        script = (
            "import json, struct, sys\n"
            "while True:\n"
            "    header = sys.stdin.buffer.read(4)\n"
            "    if len(header) < 4:\n"
            "        break\n"
            "    size = struct.unpack('>I', header)[0]\n"
            "    payload = sys.stdin.buffer.read(size)\n"
            "    if len(payload) < size:\n"
            "        break\n"
            "    row = {'text': 'Will do', 'confidence': 0.9,\n"
            "           'x': 0.1, 'y': 0.2, 'w': 0.1, 'h': 0.05}\n"
            "    sys.stdout.write(json.dumps({'rows': [row]}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        vision, _process = self._spawn_fake_helper(script)
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        snapshot = vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertEqual(len(snapshot.words), 1)
        word = snapshot.words[0]
        self.assertEqual(word.text, "Will do")
        self.assertEqual((word.x, word.y, word.w, word.h), (20, 20, 20, 5))
        self.assertEqual(vision.error, "")

    def test_payload_sent_to_vision_is_tagged_raw_grayscale(self):
        """The helper must receive tag 1, the crop size, and 8-bit pixels."""
        script = (
            "import json, struct, sys\n"
            "while True:\n"
            "    header = sys.stdin.buffer.read(4)\n"
            "    if len(header) < 4:\n"
            "        break\n"
            "    size = struct.unpack('>I', header)[0]\n"
            "    payload = sys.stdin.buffer.read(size)\n"
            "    if len(payload) < size:\n"
            "        break\n"
            "    tag, width, height = struct.unpack('>BII', payload[:9])\n"
            "    echo = '%d %d %d %d' % (tag, width, height, len(payload) - 9)\n"
            "    row = {'text': echo, 'confidence': 0.9,\n"
            "           'x': 0.1, 'y': 0.2, 'w': 0.1, 'h': 0.05}\n"
            "    sys.stdout.write(json.dumps({'rows': [row]}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        vision, _process = self._spawn_fake_helper(script)
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        snapshot = vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertTrue(snapshot.words, "fake helper returned no rows")
        tag, width, height, pixels = (
            int(part) for part in snapshot.words[0].text.split()
        )
        self.assertEqual(tag, rta_ocr.VISION_RAW_GRAY)
        self.assertEqual((width, height), (200, 100))
        self.assertEqual(pixels, width * height)

    def test_accurate_read_sends_trailing_flag_and_gets_the_longer_timeout(self):
        script = (
            "import json, struct, sys, time\n"
            "while True:\n"
            "    header = sys.stdin.buffer.read(4)\n"
            "    if len(header) < 4:\n"
            "        break\n"
            "    size = struct.unpack('>I', header)[0]\n"
            "    payload = sys.stdin.buffer.read(size)\n"
            "    if len(payload) < size:\n"
            "        break\n"
            "    if payload[-1] == 1:\n"
            "        time.sleep(0.08)\n"
            "    row = {'text': '%d %d' % (len(payload), payload[-1]), 'confidence': 0.9,\n"
            "           'x': 0.1, 'y': 0.2, 'w': 0.1, 'h': 0.05}\n"
            "    sys.stdout.write(json.dumps({'rows': [row]}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        vision, process = self._spawn_fake_helper(script)
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        with patch("rta_ocr.VISION_OCR_IO_TIMEOUT_SECONDS", 0.15):
            fast = vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertEqual(
            [int(part) for part in fast.words[0].text.split()],
            [9 + 200 * 100, image[0, 0, 0]],
        )
        with patch(
            "rta_ocr.VISION_OCR_IO_TIMEOUT_SECONDS", 0.05
        ), patch("rta_ocr.VISION_OCR_ACCURATE_TIMEOUT_SECONDS", 0.4):
            accurate = vision.read(
                image, roi=(0.0, 0.0, 1.0, 1.0), quality="accurate"
            )
        self.assertEqual(
            [int(part) for part in accurate.words[0].text.split()],
            [9 + 200 * 100 + 1, rta_ocr.VISION_FLAG_ACCURATE],
        )
        self.assertIs(vision.process, process, "accurate read should not time out")

    def test_read_keeps_runner_up_alternatives_from_helper(self):
        script = (
            "import json, struct, sys\n"
            "while True:\n"
            "    header = sys.stdin.buffer.read(4)\n"
            "    if len(header) < 4:\n"
            "        break\n"
            "    size = struct.unpack('>I', header)[0]\n"
            "    payload = sys.stdin.buffer.read(size)\n"
            "    if len(payload) < size:\n"
            "        break\n"
            "    row = {'text': 'Wlll do', 'confidence': 0.4,\n"
            "           'alternatives': ['Wil do', 'Will do', 'Wall do'],\n"
            "           'x': 0.1, 'y': 0.2, 'w': 0.1, 'h': 0.05}\n"
            "    sys.stdout.write(json.dumps({'rows': [row]}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        vision, _process = self._spawn_fake_helper(script)
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        snapshot = vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertEqual(snapshot.words[0].text, "Wlll do")
        self.assertEqual(snapshot.words[0].alternatives, ("Wil do", "Will do"))

    def test_cold_start_gets_longer_timeout_and_helper_is_reused(self):
        script = (
            "import json, struct, sys, time\n"
            "first = True\n"
            "while True:\n"
            "    header = sys.stdin.buffer.read(4)\n"
            "    if len(header) < 4:\n"
            "        break\n"
            "    size = struct.unpack('>I', header)[0]\n"
            "    payload = sys.stdin.buffer.read(size)\n"
            "    if len(payload) < size:\n"
            "        break\n"
            "    if first:\n"
            "        time.sleep(0.35)\n"
            "    text = 'First warmup' if first else 'Second warm'\n"
            "    first = False\n"
            "    row = {'text': text, 'confidence': 0.9,\n"
            "           'x': 0.1, 'y': 0.2, 'w': 0.1, 'h': 0.05}\n"
            "    sys.stdout.write(json.dumps({'rows': [row]}) + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        vision, process = self._spawn_fake_helper(script)
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        with patch(
            "rta_ocr.VISION_OCR_STARTUP_TIMEOUT_SECONDS", 1.0
        ), patch("rta_ocr.VISION_OCR_IO_TIMEOUT_SECONDS", 0.1):
            first = vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
            self.assertEqual(first.words[0].text, "First warmup")
            self.assertIs(vision.process, process)
            self.assertIsNone(process.poll())
            second = vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertEqual(second.words[0].text, "Second warm")
        self.assertIs(vision.process, process)
        self.assertIsNone(process.poll())

    def test_read_times_out_and_resets_helper_when_response_stalls(self):
        vision, process = self._spawn_fake_helper("import time\ntime.sleep(30)\n")
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        with patch("rta_ocr.VISION_OCR_IO_TIMEOUT_SECONDS", 0.15):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertIsNone(vision.process)
        self.assertIn("timed out", vision.error)
        self.assertIsNotNone(process.poll())

    def test_read_times_out_when_helper_never_drains_request(self):
        vision, process = self._spawn_fake_helper("import time\ntime.sleep(30)\n")
        image = np.zeros((100, 200, 3), dtype=np.uint8)
        big = np.frombuffer(b"x" * (1024 * 1024), dtype=np.uint8)
        with patch("rta_ocr.cv2.imencode", return_value=(True, big)), patch(
            "rta_ocr.VISION_OCR_IO_TIMEOUT_SECONDS", 0.15
        ):
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                vision.read(image, roi=(0.0, 0.0, 1.0, 1.0))
        self.assertIsNone(vision.process)
        self.assertIn("timed out", vision.error)
        self.assertIsNotNone(process.poll())


class FrozenOcrSmokeTests(unittest.TestCase):
    def _run_with_backend(self, backend_factory):
        with patch("rta_ocr.sys.platform", "win32"), patch(
            "rta_ocr.WindowsOCR", backend_factory
        ):
            return rta_ocr.run_frozen_windows_ocr_smoke(init_timeout=0.2)

    def test_smoke_success_and_cleanup(self):
        closed = []

        class Backend:
            ready = True
            error = ""
            init_error_kind = ""
            _preparing = False

            def read(self, image, roi=None):
                self.seen_roi = roi
                words = [
                    rta.OCRWord("Radiant", 40, 60, 200, 60, 100),
                    rta.OCRWord("OCR", 260, 60, 100, 60, 100),
                    rta.OCRWord("12345", 380, 60, 180, 60, 100),
                ]
                return rta.OCRSnapshot(
                    "Radiant OCR 12345", words, image, (0, 0, 1000, 220)
                )

            def close(self):
                closed.append(True)

        code, detail = self._run_with_backend(Backend)
        self.assertEqual(code, rta_ocr.FROZEN_OCR_SMOKE_OK)
        self.assertIn("Radiant", detail)
        self.assertEqual(len(closed), 1)

    def test_smoke_distinguishes_language_and_startup_failure(self):
        class LanguageBackend:
            ready = False
            error = "Windows OCR is unavailable. Install a language pack."
            init_error_kind = "language"
            _preparing = False

            def close(self):
                pass

        code, detail = self._run_with_backend(LanguageBackend)
        self.assertEqual(code, rta_ocr.FROZEN_OCR_SMOKE_LANGUAGE_UNAVAILABLE)
        self.assertIn("language", detail.lower())

        class ImportBackend:
            ready = False
            error = "Windows OCR could not start: import winrt failed"
            init_error_kind = "import"
            _preparing = False

            def close(self):
                pass

        code, detail = self._run_with_backend(ImportBackend)
        self.assertEqual(code, rta_ocr.FROZEN_OCR_SMOKE_STARTUP_FAILED)
        self.assertIn("winrt", detail)

    def test_smoke_distinguishes_recognition_failure_and_bad_text(self):
        class RaiseBackend:
            ready = True
            error = ""
            init_error_kind = ""
            _preparing = False

            def read(self, image, roi=None):
                raise RuntimeError("driver failure")

            def close(self):
                pass

        code, detail = self._run_with_backend(RaiseBackend)
        self.assertEqual(code, rta_ocr.FROZEN_OCR_SMOKE_RECOGNITION_FAILED)
        self.assertIn("driver failure", detail)

        class WrongTextBackend(RaiseBackend):
            def read(self, image, roi=None):
                return rta.OCRSnapshot(
                    "Unrelated", [rta.OCRWord("Unrelated", 1, 1, 50, 20, 100)],
                    image, (0, 0, 1000, 220),
                )

        code, _detail = self._run_with_backend(WrongTextBackend)
        self.assertEqual(code, rta_ocr.FROZEN_OCR_SMOKE_RECOGNITION_FAILED)

        with patch(
            "rta_ocr.make_windows_ocr_smoke_image",
            side_effect=RuntimeError("image generator failed"),
        ):
            code, detail = self._run_with_backend(RaiseBackend)
        self.assertEqual(code, rta_ocr.FROZEN_OCR_SMOKE_RECOGNITION_FAILED)
        self.assertIn("image generator failed", detail)

    def test_smoke_image_is_deterministic_bgr(self):
        first = rta_ocr.make_windows_ocr_smoke_image()
        second = rta_ocr.make_windows_ocr_smoke_image()
        self.assertEqual(first.shape, (220, 1000, 3))
        self.assertTrue(np.array_equal(first, second))
        self.assertGreater(int(first.sum()), 0)

    @unittest.skipUnless(
        sys.platform == "win32",
        "Windows-only: requires Windows.Media.Ocr and an installed OCR language",
    )
    def test_real_windows_ocr_recognizes_generated_image(self):
        backend = rta_ocr.WindowsOCR()
        try:
            deadline = time.monotonic() + 15.0
            while (
                not backend.ready
                and time.monotonic() < deadline
                and not (backend.error and not getattr(backend, "_preparing", False))
            ):
                time.sleep(0.05)
            self.assertTrue(backend.ready, backend.error)
            image = rta_ocr.make_windows_ocr_smoke_image()
            snapshot = backend.read(image, roi=(0.0, 0.0, 1.0, 1.0))
            self.assertEqual(snapshot.roi, (0, 0, 1000, 220))
            self.assertTrue(snapshot.words)
            self.assertTrue(
                rta_ocr.windows_ocr_smoke_text_ok(snapshot), snapshot.text
            )
            for word in snapshot.words:
                self.assertIsInstance(word, rta.OCRWord)
                self.assertGreaterEqual(word.w, 1)
                self.assertGreaterEqual(word.h, 1)
        finally:
            backend.close(timeout=1.0)


class BuildConfigurationTests(unittest.TestCase):
    def test_windows_build_and_ci_both_collect_certifi(self):
        root = Path(__file__).resolve().parents[1]
        batch = (root / "build_windows.bat").read_text(encoding="utf-8")
        workflow = (root / ".github/workflows/release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("--collect-data certifi", batch)
        self.assertIn("--collect-data certifi", workflow)
        self.assertIn("--rta-frozen-ocr-smoke", workflow)
        self.assertLess(
            workflow.index("name: Frozen OCR smoke check"),
            workflow.index("name: Build Windows installer"),
        )


class LauncherSetupTests(unittest.TestCase):
    """The double-click launchers install what the scanner needs."""

    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]

    def test_macos_launcher_installs_environment_packages_and_tesseract(self):
        script = (self.root / "Open Radiant Task Assistant.command").read_text(
            encoding="utf-8"
        )
        self.assertIn("-m venv .venv", script)
        self.assertIn("pip install -r requirements.txt", script)
        self.assertIn("brew", script)
        self.assertIn("tesseract", script)
        # zsh ties $path to $PATH, so a variable of that name breaks lookups.
        self.assertNotRegex(script, r"(?m)^\s*path=")
        self.assertIn("--check", script)

    def test_windows_launcher_installs_environment_packages_and_tesseract(self):
        script = (self.root / "Open Radiant Task Assistant.bat").read_text(
            encoding="utf-8"
        )
        self.assertIn("-m venv .venv", script)
        self.assertIn("pip install -r requirements.txt", script)
        self.assertIn("winget install", script)
        self.assertIn("--check", script)
        # Batch files need CRLF endings or cmd.exe misreads labels and blocks.
        raw = (self.root / "Open Radiant Task Assistant.bat").read_bytes()
        self.assertIn(b"\r\n", raw)


if __name__ == "__main__":
    unittest.main()
