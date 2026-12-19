"""Tests for platform capture/input math, OCR backends, and scan refresh."""

import ctypes
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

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

    def test_scan_result_defaults(self):
        result = rta_model.ScanResult()
        self.assertIsNone(result.snapshot)
        self.assertEqual(result.category, "unknown")
        self.assertFalse(result.visible)
        self.assertIsNone(result.prompt)
        self.assertFalse(result.prompt_region_checked)
        self.assertFalse(result.fast_ocr_used)


if __name__ == "__main__":
    unittest.main()
