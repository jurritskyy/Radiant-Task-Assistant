"""OCR engines for Radiant Task Assistant.

One coordinate-aware native fast OCR pass per scan (Apple Vision on macOS,
Windows.Media.Ocr on Windows), with Tesseract for focused crops and fallback.
Engines share the read(image, roi) -> OCRSnapshot interface, so the scanner
uses whichever backend is available without platform-specific OCR code.
"""

from __future__ import annotations

import json
import os
import queue
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Protocol

import cv2
import numpy as np
import pytesseract
from PIL import Image
from pytesseract import Output

from rta_model import OCRLine, OCRSnapshot, OCRWord, group_words_into_lines


class OcrEngine(Protocol):
    """Shared interface for the native fast OCR backends."""

    ready: bool
    error: str

    def read(self, image: np.ndarray, roi=None) -> OCRSnapshot:
        ...

    def ensure_ready(self) -> bool:
        ...


# Windows installers commonly place Tesseract here without adding it to PATH.
_tesseract_candidates = []
if sys.platform == "darwin":
    # Finder-launched apps do not inherit Homebrew's shell PATH.
    _tesseract_candidates.extend((
        "/opt/homebrew/bin/tesseract",  # Apple Silicon Homebrew
        "/usr/local/bin/tesseract",     # Intel Homebrew
        "/opt/local/bin/tesseract",     # MacPorts
    ))
elif sys.platform == "win32":
    _tesseract_candidates.extend((
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ))
_tesseract_from_path = shutil.which("tesseract")
if _tesseract_from_path:
    _tesseract_candidates.insert(0, _tesseract_from_path)
for _tesseract_path in _tesseract_candidates:
    if os.path.isfile(_tesseract_path) and os.access(_tesseract_path, os.X_OK):
        pytesseract.pytesseract.tesseract_cmd = _tesseract_path
        break


# Restrict OCR to the central game area. This excludes the macOS menu bar,
# most screen-edge HUD elements, and the bottom inventory strip.
ROI_LEFT, ROI_TOP, ROI_RIGHT, ROI_BOTTOM = 0.12, 0.13, 0.88, 0.88
PROMPT_ROI = (0.25, 0.25, 0.75, 0.75)
RESPONSE_ROI = (0.08, 0.32, 0.92, 0.94)
RESPONSE_FALLBACK_ROIS = ((0.40, 0.30, 0.995, 0.90), (0.40, 0.43, 0.995, 0.92))
DIALOGUE_FALLBACK_ROI = (0.02, 0.04, 0.99, 0.96)
MAX_OCR_WIDTH = 1450
# Windows native OCR settings: upscale small crops while respecting
# OcrEngine.max_image_dimension, and cap large monitors at native resolution.
WINDOWS_OCR_DEFAULT_ROI = (0.01, 0.16, 0.99, 0.98)
WINDOWS_OCR_MAX_SCALE = 2.0
WINDOWS_OCR_LARGE_CROP_PIXELS = 3_000_000
WINDOWS_OCR_INIT_TIMEOUT_SECONDS = 8.0
WINDOWS_OCR_TIMEOUT_SECONDS = 3.0
WINDOWS_OCR_RESTART_SECONDS = 3.0
WINDOWS_OCR_RETRY_SECONDS = 10.0
VISION_OCR_RETRY_SECONDS = 10.0
OCR_TIMEOUT_SECONDS = 2.2


def read_screen(
    image: np.ndarray, roi=None, timeout=OCR_TIMEOUT_SECONDS, psm=11,
    max_width=MAX_OCR_WIDTH, min_confidence=18,
) -> OCRSnapshot:
    height, width = image.shape[:2]
    left, top, right, bottom = roi or (ROI_LEFT, ROI_TOP, ROI_RIGHT, ROI_BOTTOM)
    x0, y0 = int(width * left), int(height * top)
    x1, y1 = int(width * right), int(height * bottom)
    crop = image[y0:y1, x0:x1]
    if crop.size == 0:
        return OCRSnapshot("", [], image, (x0, y0, x1, y1))

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    # Tesseract reads small game text better on plain grayscale than with
    # CLAHE/blur, which erased faint italic reply lines. Upscale focused crops
    # up to 1.5x, capped by max_width, and downscale large captures before
    # OCR; map OCR coordinates back to the original screenshot afterwards.
    scale = min(1.5, max_width / max(1, gray.shape[1]))
    if abs(scale - 1.0) > 0.01:
        interpolation = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=interpolation)
    else:
        scale = 1.0

    data = pytesseract.image_to_data(
        Image.fromarray(gray), output_type=Output.DICT,
        config=f"--oem 3 --psm {psm}", timeout=timeout
    )
    words: list[OCRWord] = []
    inv = 1.0 / scale
    for i, raw in enumerate(data.get("text", [])):
        token = raw.strip()
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError, KeyError):
            conf = -1
        if not token or conf < min_confidence:
            continue
        x = x0 + round(int(data["left"][i]) * inv)
        y = y0 + round(int(data["top"][i]) * inv)
        w = max(1, round(int(data["width"][i]) * inv))
        h = max(1, round(int(data["height"][i]) * inv))
        words.append(OCRWord(token, x, y, w, h, conf))
    lines = group_words_into_lines(words, min_confidence=max(8, min_confidence))
    return OCRSnapshot("\n".join(line.text for line in lines), words, image, (x0, y0, x1, y1))


class VisionOCR:
    """Use macOS Vision fast text recognition, falling back cleanly if unavailable."""

    def __init__(self):
        self.process = None
        self.ready = False
        self.error = ""
        self.lock = threading.Lock()
        self.helper_binary = ""
        self.last_spawn = 0.0
        self._preparing = False
        self._prepare_lock = threading.Lock()
        self._last_prepare_attempt = 0.0
        self._schedule_prepare()

    def _schedule_prepare(self):
        with self._prepare_lock:
            if self._preparing:
                return
            self._preparing = True
        threading.Thread(
            target=self._prepare, name="vision-ocr-setup", daemon=True
        ).start()

    def ensure_ready(self) -> bool:
        """Retry a failed helper startup occasionally without blocking scans."""
        if self.ready:
            return True
        if sys.platform != "darwin":
            return False
        if time.monotonic() - self._last_prepare_attempt < VISION_OCR_RETRY_SECONDS:
            return False
        self._schedule_prepare()
        return self.ready

    def _prepare(self):
        try:
            self._prepare_once()
        finally:
            with self._prepare_lock:
                self._preparing = False

    def _prepare_once(self):
        self._last_prepare_attempt = time.monotonic()
        if sys.platform != "darwin":
            self.error = "Apple Vision OCR is only available on macOS; using Tesseract."
            return
        # In a PyInstaller bundle the data files live under _MEIPASS (the
        # Frameworks folder) and mirrored in Resources, neither of which is
        # reliably the directory of this module file. Search all of them so
        # the prebuilt helper is found wherever the bundle places it.
        search_dirs = []
        for candidate in (
            getattr(sys, "_MEIPASS", ""),
            os.path.dirname(os.path.abspath(__file__)),
        ):
            if candidate and candidate not in search_dirs:
                search_dirs.append(candidate)
        if getattr(sys, "frozen", False):
            contents_dir = os.path.dirname(
                os.path.dirname(os.path.abspath(sys.executable))
            )
            for subdir in ("Resources", "Frameworks"):
                candidate = os.path.join(contents_dir, subdir)
                if candidate not in search_dirs:
                    search_dirs.append(candidate)
        bundled = next(
            (
                path
                for path in (
                    os.path.join(directory, "vision-helper")
                    for directory in search_dirs
                )
                if os.path.isfile(path) and os.access(path, os.X_OK)
            ),
            "",
        )
        source = next(
            (
                path
                for path in (
                    os.path.join(directory, "vision_ocr.swift")
                    for directory in search_dirs
                )
                if os.path.isfile(path)
            ),
            os.path.join(search_dirs[0], "vision_ocr.swift") if search_dirs else "vision_ocr.swift",
        )
        binary = os.path.join(tempfile.gettempdir(), f"roblox_task_assistant_vision_{os.getuid()}")
        try:
            if os.path.isfile(bundled) and os.access(bundled, os.X_OK):
                # Packaged builds ship a prebuilt helper inside the signed app
                # bundle, so first run does not need the Swift command line
                # tools. Source runs fall through to compiling from source.
                binary = bundled
            else:
                if not os.path.isfile(source) or not shutil.which("swiftc"):
                    raise RuntimeError("Swift/Vision helper unavailable")
                if not os.path.isfile(binary) or os.path.getmtime(source) > os.path.getmtime(binary):
                    build = binary + ".building"
                    subprocess.run(
                        ["swiftc", "-O", "-target", "arm64-apple-macosx15.0", "-framework", "AppKit", "-framework", "Vision", source, "-o", build],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60,
                    )
                    os.replace(build, binary)
            with self.lock:
                self.helper_binary = binary
                self._spawn_helper()
        except Exception as exc:
            self.error = str(exc)
            self.ready = False

    def _spawn_helper(self):
        """Start the Vision helper. The caller must hold self.lock."""
        self.last_spawn = time.monotonic()
        self.process = subprocess.Popen(
            [self.helper_binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0,
        )
        self.ready = True
        self.error = ""

    def _restart_helper_if_needed(self):
        """Relaunch a helper that exited. The caller must hold self.lock."""
        process = self.process
        if process is not None and process.poll() is None:
            return True
        if time.monotonic() - self.last_spawn < 5.0:
            return False
        if not self.helper_binary or not os.path.isfile(self.helper_binary):
            self.ready = False
            return False
        try:
            self._spawn_helper()
            return True
        except Exception as exc:
            self.error = str(exc)
            self.last_spawn = time.monotonic()
            return False

    def read(self, image: np.ndarray, roi=None) -> OCRSnapshot:
        if not self.ready and not self.helper_binary:
            raise RuntimeError(self.error or "Vision OCR is not ready")
        height, width = image.shape[:2]
        # Default to the same HUD-free area used by Vision before AFK crops
        # were added. Explicit AFK ROIs are normalized to the full screenshot.
        crop_roi = roi or (0.01, 0.16, 0.99, 0.98)
        left, top, right, bottom = crop_roi
        x0, y0 = max(0, int(width * left)), max(0, int(height * top))
        x1, y1 = min(width, int(width * right)), min(height, int(height * bottom))
        crop = image[y0:y1, x0:x1]
        if crop.size == 0:
            return OCRSnapshot("", [], image, (x0, y0, x1, y1))
        ok, encoded = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 94])
        if not ok:
            raise RuntimeError("Could not encode screenshot for Vision OCR")
        payload = encoded.tobytes()
        with self.lock:
            if not self._restart_helper_if_needed():
                raise RuntimeError(self.error or "Vision OCR helper stopped")
            process = self.process
            try:
                process.stdin.write(struct.pack(">I", len(payload)))
                process.stdin.write(payload)
                process.stdin.flush()
                ready, _, _ = select.select([process.stdout], [], [], 1.5)
                if not ready:
                    # A hung helper would otherwise stay alive and time out on
                    # every scan; kill it so the next scan restarts a fresh one.
                    # Keep ready=True so the scanner keeps retrying instead of
                    # falling back to Tesseract permanently.
                    process.kill()
                    process.wait(timeout=1.0)
                    self.process = None
                    self.error = "Vision OCR timed out; restarting the helper."
                    raise RuntimeError("Vision OCR timed out")
                result = json.loads(process.stdout.readline().decode("utf-8"))
            except Exception as exc:
                if self.process is process:
                    try:
                        process.kill()
                        process.wait(timeout=1.0)
                    except Exception:
                        pass
                    self.process = None
                raise RuntimeError(f"Vision OCR failed: {exc}") from exc
        crop_height, crop_width = crop.shape[:2]
        words = []
        rows = result.get("rows", [])
        for row in rows:
            text = str(row.get("text", "")).strip()
            if not text:
                continue
            # Vision coordinates are relative to the supplied crop; map them
            # back to the original screenshot for response clicks and caching.
            x = x0 + round(float(row.get("x", 0)) * crop_width)
            y = y0 + round(float(row.get("y", 0)) * crop_height)
            w = max(1, round(float(row.get("w", 0)) * crop_width))
            h = max(1, round(float(row.get("h", 0)) * crop_height))
            confidence = max(15.0, float(row.get("confidence", 0.5)) * 100)
            words.append(OCRWord(text, x, y, w, h, confidence))
        lines = group_words_into_lines(words)
        return OCRSnapshot("\n".join(line.text for line in lines), words, image, (x0, y0, x1, y1))


def windows_ocr_scale(width: int, height: int, max_dimension: int = 0) -> float:
    """Choose a Windows OCR scale factor capped by OcrEngine.max_image_dimension."""
    if width <= 0 or height <= 0:
        return 1.0
    # Upscale smaller captures so short italic labels read reliably, but keep
    # large/4K monitors at native resolution to stay fast and memory-light.
    scale = 1.0 if width * height > WINDOWS_OCR_LARGE_CROP_PIXELS else WINDOWS_OCR_MAX_SCALE
    if max_dimension > 0:
        scale = min(scale, max_dimension / width, max_dimension / height)
    return max(0.05, scale)


def windows_ocr_words_from_result(
    result, x0: int, y0: int, scale: float,
) -> list[OCRWord]:
    """Map Windows.Media.Ocr word boxes back into full-screenshot pixels."""
    inverse = 1.0 / max(0.05, float(scale))
    words: list[OCRWord] = []
    for line in result.lines:
        for word in line.words:
            text = str(word.text).strip()
            if not text:
                continue
            rect = word.bounding_rect
            x = x0 + round(float(rect.x) * inverse)
            y = y0 + round(float(rect.y) * inverse)
            w = max(1, round(float(rect.width) * inverse))
            h = max(1, round(float(rect.height) * inverse))
            # Windows.Media.Ocr does not expose per-word confidence scores;
            # treat recognized words as high confidence for the shared filters.
            words.append(OCRWord(text, x, y, w, h, 100.0))
    return words


class _WindowsOCRWorker(threading.Thread):
    """Own all WinRT OCR calls on one thread to avoid thread-mode errors."""

    def __init__(self):
        super().__init__(name="windows-ocr-worker", daemon=True)
        self.init_event = threading.Event()
        self.requests: queue.Queue = queue.Queue()
        self.init_error = ""
        self.engine = None
        self.max_dimension = 0

    def run(self):
        modules = None
        try:
            # Import WinRT projections inside the worker thread. PyWinRT binds
            # the apartment/thread mode on first use, so importing or creating
            # the engine on the scanner/UI thread would break later calls.
            import winrt.windows.foundation  # noqa: F401
            import winrt.windows.foundation.collections  # noqa: F401
            import winrt.windows.globalization as globalization
            import winrt.windows.graphics.imaging as imaging
            import winrt.windows.media.ocr as ocr
            import winrt.windows.storage.streams as streams

            engine = ocr.OcrEngine.try_create_from_user_profile_languages()
            if engine is None:
                for language in ocr.OcrEngine.available_recognizer_languages:
                    engine = ocr.OcrEngine.try_create_from_language(language)
                    if engine is not None:
                        break
            if engine is None:
                engine = ocr.OcrEngine.try_create_from_language(
                    globalization.Language("en-US")
                )
            if engine is None:
                raise RuntimeError(
                    "Windows OCR is unavailable. Install a Windows language pack "
                    "with OCR support in Settings > Time & language > Language & "
                    "region, then reopen RTA."
                )
            self.engine = engine
            self.max_dimension = int(ocr.OcrEngine.max_image_dimension) or 0
            modules = (imaging, streams)
        except Exception as exc:
            self.init_error = f"Windows OCR could not start: {exc}"
        finally:
            self.init_event.set()
        if modules is None:
            return
        imaging, streams = modules
        while True:
            item = self.requests.get()
            if item is None:
                return
            crop, x0, y0, done = item
            try:
                done["result"] = self._recognize(crop, x0, y0, imaging, streams)
            except Exception as exc:
                done["error"] = str(exc)
            finally:
                done["event"].set()

    def _recognize(self, crop: np.ndarray, x0: int, y0: int, imaging, streams):
        crop_height, crop_width = crop.shape[:2]
        scale = windows_ocr_scale(crop_width, crop_height, self.max_dimension)
        if abs(scale - 1.0) > 0.01:
            interpolation = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
            crop = cv2.resize(
                crop, None, fx=scale, fy=scale, interpolation=interpolation
            )
        else:
            scale = 1.0
        out_height, out_width = crop.shape[:2]
        rgba = np.ascontiguousarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGBA))
        writer = streams.DataWriter()
        writer.write_bytes(rgba.tobytes())
        buffer = writer.detach_buffer()
        bitmap = imaging.SoftwareBitmap(
            imaging.BitmapPixelFormat.RGBA8, out_width, out_height
        )
        try:
            bitmap.copy_from_buffer(buffer)
            result = self.engine.recognize_async(bitmap).get()
        finally:
            close = getattr(bitmap, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:
                    pass
        return windows_ocr_words_from_result(result, x0, y0, scale)


class WindowsOCR:
    """Use Windows.Media.Ocr for fast native OCR, with Tesseract fallback."""

    def __init__(self):
        self.ready = False
        self.error = ""
        self.lock = threading.Lock()
        self._worker = None
        self._last_worker_attempt = 0.0
        self._prepare_lock = threading.Lock()
        self._preparing = False
        self._last_prepare_attempt = 0.0
        if sys.platform != "win32":
            self.error = "Windows OCR is only available on Windows; using Tesseract."
            return
        self._schedule_prepare()

    def _schedule_prepare(self):
        with self._prepare_lock:
            if self._preparing:
                return
            self._preparing = True
        threading.Thread(
            target=self._prepare, name="windows-ocr-setup", daemon=True
        ).start()

    def ensure_ready(self) -> bool:
        """Retry Windows OCR startup occasionally without blocking scans."""
        if self.ready:
            return True
        if sys.platform != "win32":
            return False
        now = time.monotonic()
        if now - self._last_prepare_attempt < WINDOWS_OCR_RETRY_SECONDS:
            return False
        if now - self._last_worker_attempt < WINDOWS_OCR_RESTART_SECONDS:
            return False
        self._schedule_prepare()
        return self.ready

    def _prepare(self):
        self._last_prepare_attempt = time.monotonic()
        try:
            with self.lock:
                self._start_worker_locked(force=True)
        except Exception as exc:
            self.error = f"Windows OCR could not start: {exc}"
        finally:
            with self._prepare_lock:
                self._preparing = False

    def _start_worker_locked(self, force: bool = False) -> bool:
        if self._worker is not None and self._worker.is_alive() and self.ready:
            return True
        now = time.monotonic()
        if not force and now - self._last_worker_attempt < WINDOWS_OCR_RESTART_SECONDS:
            return False
        self._last_worker_attempt = now
        worker = _WindowsOCRWorker()
        worker.start()
        if not worker.init_event.wait(WINDOWS_OCR_INIT_TIMEOUT_SECONDS):
            worker.requests.put(None)
            self.error = "Windows OCR initialization timed out; using Tesseract."
            return False
        if worker.init_error:
            self.error = worker.init_error
            return False
        if worker.engine is None:
            self.error = "Windows OCR engine did not start; using Tesseract."
            return False
        self._worker = worker
        self.ready = True
        self.error = ""
        return True

    def read(self, image: np.ndarray, roi=None) -> OCRSnapshot:
        if not self.ready:
            raise RuntimeError(self.error or "Windows OCR is not ready")
        height, width = image.shape[:2]
        crop_roi = roi or WINDOWS_OCR_DEFAULT_ROI
        left, top, right, bottom = crop_roi
        x0, y0 = max(0, int(width * left)), max(0, int(height * top))
        x1, y1 = min(width, int(width * right)), min(height, int(height * bottom))
        crop = image[y0:y1, x0:x1]
        if crop.size == 0:
            return OCRSnapshot("", [], image, (x0, y0, x1, y1))
        with self.lock:
            worker = self._worker
            if worker is None or not worker.is_alive():
                if not self._start_worker_locked():
                    raise RuntimeError(
                        self.error or "Windows OCR is restarting; using Tesseract for this scan."
                    )
                worker = self._worker
            done = {"event": threading.Event(), "result": None, "error": ""}
            worker.requests.put((crop, x0, y0, done))
            if not done["event"].wait(WINDOWS_OCR_TIMEOUT_SECONDS):
                # WinRT's async call can stall on a driver/game hitch. Retire the
                # worker so the next scan can start a fresh one; the old daemon
                # thread exits when its call returns. Keep ready=True so the
                # scanner retries instead of disabling OCR permanently.
                self._worker = None
                self.error = "Windows OCR timed out; replacing the OCR worker."
                worker.requests.put(None)
                raise RuntimeError(self.error)
            if done["error"]:
                raise RuntimeError(f"Windows OCR failed: {done['error']}")
            words = done["result"] or []
        lines = group_words_into_lines(words)
        return OCRSnapshot(
            "\n".join(line.text for line in lines), words, image, (x0, y0, x1, y1)
        )


def fast_ocr_name() -> str:
    return "Windows OCR" if sys.platform == "win32" else "Apple Vision"


def create_fast_ocr():
    if sys.platform == "win32":
        return WindowsOCR()
    return VisionOCR()

