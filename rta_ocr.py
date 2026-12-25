"""OCR engines for Radiant Task Assistant.

One coordinate-aware native fast OCR pass per scan (Apple Vision on macOS,
Windows.Media.Ocr on Windows), with Tesseract for focused crops and fallback.
Engines share the read(image, roi) -> OCRSnapshot interface, so the scanner
uses whichever backend is available without platform-specific OCR code.
"""

from __future__ import annotations

import json
import math
import os
import queue
import re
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
# Focused detailed checks may upscale crops above the normal large-crop cut-off
# while the scaled bitmap stays within this many pixels.
WINDOWS_OCR_DETAILED_CROP_PIXELS = 8_000_000
WINDOWS_OCR_INIT_TIMEOUT_SECONDS = 8.0
WINDOWS_OCR_TIMEOUT_SECONDS = 3.0
# A detailed crop can be up to 8 megapixels, so give it a little more time
# than a fast full-frame read before retiring the worker.
WINDOWS_OCR_DETAILED_TIMEOUT_SECONDS = 5.0
WINDOWS_OCR_RESTART_SECONDS = 3.0
WINDOWS_OCR_RETRY_SECONDS = 10.0
# Cap abandoned workers so repeated driver stalls cannot accumulate daemon
# threads and image buffers without bound. Recovery resumes once one exits.
WINDOWS_OCR_MAX_RETIRED_WORKERS = 4
VISION_OCR_RETRY_SECONDS = 10.0
VISION_OCR_IO_TIMEOUT_SECONDS = 1.5
# The accurate recognition model is several times slower than the fast one;
# give it a longer response deadline than a fast full-frame read.
VISION_OCR_ACCURATE_TIMEOUT_SECONDS = 4.0
# The first Vision request after launching the helper can take several seconds
# while macOS loads its recognizer; killing it there would loop forever.
VISION_OCR_STARTUP_TIMEOUT_SECONDS = 10.0
# Request formats understood by vision_ocr.swift. Raw grayscale carries width
# and height after the tag and is the only format this app sends; 0 and bare
# JPEGs stay supported for helpers built by older versions.
VISION_RAW_GRAY = 1
VISION_JPEG = 0
# Optional trailing flags byte on raw requests; older helpers only read the
# width*height pixel bytes and ignore it.
VISION_FLAG_ACCURATE = 1
OCR_TIMEOUT_SECONDS = 2.2

# A strided sample of the task area gates the expensive OCR pass. Sampling
# costs about 0.04 ms on a 3024x1964 Retina frame, against roughly 22 ms to
# encode the same frame for Apple Vision and 260 ms for a Tesseract pass, so
# an unchanged screen can skip OCR entirely. The scanner still reads the full
# frame once per heartbeat so a change smaller than the sampling stride can
# only delay detection, never hide it.
#
# Measured scores on that frame size: identical frame 0.000, one changed OCR
# word (100x28 px) 0.07, a reply line appearing 0.41, a reply button 0.52, a
# whole task card 3.85. The threshold sits well below the smallest reply-sized
# change, and the heartbeat covers anything under it.
#
# The gate starts below the top HUD strip, matching the OCR crops: a cash
# counter, clock, or minimap there changes every frame and would otherwise
# make the whole screen look busy and never trip the gate.
FRAME_GATE_ROI = (0.02, 0.16, 0.98, 0.98)
# A small E badge is only 16-20 px tall on a Retina frame, so a 24 px stride
# let it fall between two sample rows about a third of the time and wait for
# the heartbeat. A 12 px stride still costs well under a millisecond.
FRAME_GATE_STRIDE = 12
# Reuse the last read only when at most this many sampled points moved by more
# than FRAME_GATE_SAMPLE_DELTA. Two tolerates capture noise on an otherwise
# identical frame while still catching a single small UI element appearing.
FRAME_GATE_MAX_CHANGED_SAMPLES = 2
FRAME_GATE_SAMPLE_DELTA = 10
FRAME_GATE_HEARTBEAT_SECONDS = 0.9


def sample_frame_region(
    image: np.ndarray, roi=FRAME_GATE_ROI, stride=FRAME_GATE_STRIDE,
):
    """Return a cheap strided sample of the task area, or None if unusable."""
    if image is None or getattr(image, "ndim", 0) < 2:
        return None
    height, width = image.shape[:2]
    if height <= 0 or width <= 0:
        return None
    left, top, right, bottom = roi
    x0, x1 = max(0, int(width * left)), min(width, int(width * right))
    y0, y1 = max(0, int(height * top)), min(height, int(height * bottom))
    if x1 <= x0 or y1 <= y0:
        return None
    step = max(1, int(stride))
    sample = image[y0:y1:step, x0:x1:step]
    if sample.size == 0:
        return None
    return sample.astype(np.int16)


def frame_change_score(previous, current) -> float:
    """Mean absolute pixel change between two samples; inf when incomparable."""
    if previous is None or current is None:
        return math.inf
    if getattr(previous, "shape", None) != getattr(current, "shape", None):
        return math.inf
    return float(np.abs(current - previous).mean())


def frame_change_count(previous, current, delta=FRAME_GATE_SAMPLE_DELTA):
    """Count sampled points that changed by more than delta.

    A mean over the whole frame dilutes small UI changes: an E badge covers only
    a handful of sampled points on a Retina screen, so its average contribution
    sat below any useful threshold and the prompt was skipped until the next
    heartbeat. Counting changed points instead detects changes of one or two
    samples. Returns None when the two samples cannot be compared.
    """
    if previous is None or current is None:
        return None
    if getattr(previous, "shape", None) != getattr(current, "shape", None):
        return None
    difference = np.abs(current - previous)
    if difference.ndim == 3:
        difference = difference.max(axis=2)
    return int(np.count_nonzero(difference > delta))


def _write_pipe_all(stream, payload: bytes, timeout: float) -> None:
    """Write a full request to a non-blocking pipe within a deadline."""
    _write_pipe_views(stream, (payload,), timeout)


def _write_pipe_views(stream, parts, timeout: float) -> None:
    """Write several buffers to a non-blocking pipe within a deadline.

    os.writev sends the length header, format header, pixel buffer and flags
    in one syscall without first joining them into a single bytes object,
    which avoids copying the whole frame for every OCR request.
    """
    fd = stream.fileno()
    pending = []
    for part in parts:
        view = memoryview(part).cast("B")
        if len(view):
            pending.append(view)
    deadline = time.monotonic() + max(0.0, float(timeout))
    writev = getattr(os, "writev", None)
    while pending:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Vision OCR timed out writing the request")
        _, writable, _ = select.select([], [fd], [], remaining)
        if not writable:
            raise TimeoutError("Vision OCR timed out writing the request")
        try:
            if writev is not None:
                written = writev(fd, pending)
            else:
                written = os.write(fd, pending[0])
        except (BlockingIOError, InterruptedError):
            continue
        if written <= 0:
            raise BrokenPipeError("Vision OCR helper closed its input")
        while written > 0 and pending:
            head = pending[0]
            if written >= len(head):
                written -= len(head)
                pending.pop(0)
            else:
                pending[0] = head[written:]
                written = 0


def _read_pipe_line(stream, timeout: float) -> bytes:
    """Read one newline-terminated response without blocking past a deadline."""
    fd = stream.fileno()
    deadline = time.monotonic() + max(0.0, float(timeout))
    chunks = bytearray()
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Vision OCR timed out waiting for a response")
        readable, _, _ = select.select([fd], [], [], remaining)
        if not readable:
            raise TimeoutError("Vision OCR timed out waiting for a response")
        try:
            chunk = os.read(fd, 4096)
        except (BlockingIOError, InterruptedError):
            continue
        if not chunk:
            raise EOFError("Vision OCR helper closed its output")
        newline = chunk.find(b"\n")
        if newline >= 0:
            chunks.extend(chunk[:newline])
            return bytes(chunks)
        chunks.extend(chunk)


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

    supports_quality = True

    def __init__(self):
        self.process = None
        self.ready = False
        self.error = ""
        self.lock = threading.Lock()
        self.helper_binary = ""
        self.last_spawn = 0.0
        self._helper_warm = False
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
        self._helper_warm = False
        self.process = subprocess.Popen(
            [self.helper_binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0,
        )
        try:
            for stream in (self.process.stdin, self.process.stdout):
                fileno = getattr(stream, "fileno", None)
                if fileno is not None:
                    os.set_blocking(fileno(), False)
        except Exception:
            try:
                self.process.kill()
                self.process.wait(timeout=1.0)
            except Exception:
                pass
            self.process = None
            raise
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

    def read(self, image: np.ndarray, roi=None, quality="fast") -> OCRSnapshot:
        if not self.ready and not self.helper_binary:
            raise RuntimeError(self.error or "Vision OCR is not ready")
        accurate = str(quality or "").lower() == "accurate"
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
        # Vision recognizes luminance, and the helper can build its image from
        # raw pixels, so send 8-bit grayscale with no JPEG encode or decode:
        # preparing the payload costs about 1 ms instead of 11 ms of encoding,
        # and the helper skips decoding entirely.
        if crop.ndim == 3:
            crop = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        crop = np.ascontiguousarray(crop)
        crop_height, crop_width = crop.shape[:2]
        format_header = struct.pack(">BII", VISION_RAW_GRAY, crop_width, crop_height)
        pixels = memoryview(crop).cast("B")
        # The accurate flag is a trailing byte so helpers built by older
        # versions, which read width*height pixel bytes after the header,
        # still decode the request (at their fast recognition level).
        tail = bytes((VISION_FLAG_ACCURATE,)) if accurate else b""
        body_length = len(format_header) + len(pixels) + len(tail)
        with self.lock:
            if not self._restart_helper_if_needed():
                raise RuntimeError(self.error or "Vision OCR helper stopped")
            process = self.process
            try:
                # Bounded pipe I/O keeps a hung helper from blocking forever on
                # a full stdin pipe or a partial response without a newline.
                timeout = (
                    VISION_OCR_IO_TIMEOUT_SECONDS if self._helper_warm
                    else VISION_OCR_STARTUP_TIMEOUT_SECONDS
                )
                if accurate:
                    timeout = max(timeout, VISION_OCR_ACCURATE_TIMEOUT_SECONDS)
                _write_pipe_views(
                    process.stdin,
                    (struct.pack(">I", body_length), format_header, pixels, tail),
                    timeout,
                )
                line = _read_pipe_line(process.stdout, timeout)
                result = json.loads(line.decode("utf-8"))
                self._helper_warm = True
            except TimeoutError as exc:
                if self.process is process:
                    try:
                        process.kill()
                        process.wait(timeout=1.0)
                    except Exception:
                        pass
                    self.process = None
                self.error = "Vision OCR timed out; restarting the helper."
                raise RuntimeError(f"Vision OCR failed: {exc}") from exc
            except Exception as exc:
                if self.process is process:
                    try:
                        process.kill()
                        process.wait(timeout=1.0)
                    except Exception:
                        pass
                    self.process = None
                raise RuntimeError(f"Vision OCR failed: {exc}") from exc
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
            alternatives = []
            for alternative in row.get("alternatives") or ():
                text_value = str(alternative).strip()
                if text_value and text_value != text:
                    alternatives.append(text_value)
            words.append(OCRWord(
                text, x, y, w, h, confidence, tuple(alternatives[:2])
            ))
        lines = group_words_into_lines(words)
        return OCRSnapshot("\n".join(line.text for line in lines), words, image, (x0, y0, x1, y1))


def windows_ocr_scale(
    width: int, height: int, max_dimension: int = 0, detailed: bool = False,
) -> float:
    """Choose a Windows OCR scale factor capped by OcrEngine.max_image_dimension."""
    if width <= 0 or height <= 0:
        return 1.0
    # Upscale smaller captures so short italic labels read reliably, but keep
    # large/4K monitors at native resolution to stay fast and memory-light.
    scale = 1.0 if width * height > WINDOWS_OCR_LARGE_CROP_PIXELS else WINDOWS_OCR_MAX_SCALE
    if detailed:
        # Focused checks trade a little time for legibility: allow the 2x
        # upscale on larger crops while the scaled bitmap fits the budget. A
        # 4K reply-card crop lands around 1.2x; a 1080p crop still gets 2x.
        budget_scale = math.sqrt(
            WINDOWS_OCR_DETAILED_CROP_PIXELS / float(width * height)
        )
        scale = max(scale, min(WINDOWS_OCR_MAX_SCALE, budget_scale))
    if max_dimension > 0:
        scale = min(scale, max_dimension / width, max_dimension / height)
    return scale


def windows_ocr_target_size(
    width: int, height: int, max_dimension: int = 0, detailed: bool = False,
) -> tuple[int, int]:
    """Return positive integer bitmap dimensions within max_dimension."""
    if width <= 0 or height <= 0:
        return max(1, int(width)), max(1, int(height))
    scale = windows_ocr_scale(width, height, max_dimension, detailed=detailed)
    out_width = max(1, int(round(width * scale)))
    out_height = max(1, int(round(height * scale)))
    if max_dimension > 0:
        # Guard against rounding back onto the exclusive maximum border.
        out_width = min(out_width, int(max_dimension))
        out_height = min(out_height, int(max_dimension))
    return max(1, out_width), max(1, out_height)


def windows_ocr_words_from_result(
    result, x0: int, y0: int, scale: float, scale_y: float | None = None,
) -> list[OCRWord]:
    """Map Windows.Media.Ocr word boxes back into full-screenshot pixels."""
    scale_x = float(scale)
    vertical = float(scale) if scale_y is None else float(scale_y)
    if not math.isfinite(scale_x) or scale_x <= 0:
        scale_x = 1.0
    if not math.isfinite(vertical) or vertical <= 0:
        vertical = 1.0
    inverse_x = 1.0 / scale_x
    inverse_y = 1.0 / vertical
    words: list[OCRWord] = []
    for line in result.lines:
        for word in line.words:
            text = str(word.text).strip()
            if not text:
                continue
            rect = word.bounding_rect
            x = x0 + round(float(rect.x) * inverse_x)
            y = y0 + round(float(rect.y) * inverse_y)
            w = max(1, round(float(rect.width) * inverse_x))
            h = max(1, round(float(rect.height) * inverse_y))
            # Windows.Media.Ocr does not expose per-word confidence scores;
            # treat recognized words as high confidence for the shared filters.
            words.append(OCRWord(text, x, y, w, h, 100.0))
    return words


def _create_windows_ocr_engine(ocr, globalization):
    """Prefer English for RTA's task dialogue, then use installed alternatives."""
    try:
        engine = ocr.OcrEngine.try_create_from_language(
            globalization.Language("en-US")
        )
    except Exception:
        engine = None
    if engine is not None:
        return engine

    try:
        engine = ocr.OcrEngine.try_create_from_user_profile_languages()
    except Exception:
        engine = None
    if engine is not None:
        return engine

    try:
        languages = ocr.OcrEngine.available_recognizer_languages
    except Exception:
        return None
    for language in languages:
        try:
            engine = ocr.OcrEngine.try_create_from_language(language)
        except Exception:
            continue
        if engine is not None:
            return engine
    return None


class _WindowsOCRWorker(threading.Thread):
    """Own all WinRT OCR calls on one thread to avoid thread-mode errors."""

    def __init__(self):
        super().__init__(name="windows-ocr-worker", daemon=True)
        self.init_event = threading.Event()
        self.requests: queue.Queue = queue.Queue()
        self.init_error = ""
        self.init_error_kind = ""
        self.engine = None
        self.language_tag = ""
        self.max_dimension = 0

    def run(self):
        modules = None
        try:
            # Import WinRT projections inside the worker thread. PyWinRT binds
            # the apartment/thread mode on first use, so importing or creating
            # the engine on the scanner/UI thread would break later calls.
            try:
                import winrt.windows.foundation  # noqa: F401
                import winrt.windows.foundation.collections  # noqa: F401
                import winrt.windows.globalization as globalization
                import winrt.windows.graphics.imaging as imaging
                import winrt.windows.media.ocr as ocr
                import winrt.windows.storage.streams as streams
            except Exception as exc:
                self.init_error_kind = "import"
                self.init_error = f"Windows OCR could not start: {exc}"
                return
            try:
                engine = _create_windows_ocr_engine(ocr, globalization)
                if engine is None:
                    self.init_error_kind = "language"
                    self.init_error = (
                        "Windows OCR is unavailable. Install a Windows language pack "
                        "with OCR support in Settings > Time & language > Language & "
                        "region, then reopen RTA."
                    )
                    return
                self.engine = engine
                try:
                    self.language_tag = str(engine.language.language_tag)
                except Exception:
                    self.language_tag = ""
                self.max_dimension = int(ocr.OcrEngine.max_image_dimension) or 0
                modules = (imaging, streams)
            except Exception as exc:
                self.init_error_kind = "startup"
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
            crop, x0, y0, done = item[0], item[1], item[2], item[3]
            detailed = bool(item[4]) if len(item) > 4 else False
            try:
                done["result"] = self._recognize(
                    crop, x0, y0, imaging, streams, detailed=detailed
                )
            except Exception as exc:
                done["error"] = str(exc)
            finally:
                done["event"].set()
                # Do not keep the screenshot crop alive while idle between scans.
                crop = None
                item = None

    def _recognize(
        self, crop: np.ndarray, x0: int, y0: int, imaging, streams, detailed=False,
    ):
        crop_height, crop_width = crop.shape[:2]
        out_width, out_height = windows_ocr_target_size(
            crop_width, crop_height, self.max_dimension, detailed=detailed
        )
        if (out_width, out_height) != (crop_width, crop_height):
            interpolation = (
                cv2.INTER_CUBIC
                if out_width > crop_width or out_height > crop_height
                else cv2.INTER_AREA
            )
            crop = cv2.resize(
                crop, (out_width, out_height), interpolation=interpolation
            )
        out_height, out_width = crop.shape[:2]
        rgba = np.ascontiguousarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGBA))
        writer = streams.DataWriter()
        bitmap = None
        try:
            writer.write_bytes(rgba.tobytes())
            buffer = writer.detach_buffer()
            bitmap = imaging.SoftwareBitmap(
                imaging.BitmapPixelFormat.RGBA8, out_width, out_height
            )
            try:
                bitmap.copy_from_buffer(buffer)
                result = self.engine.recognize_async(bitmap).get()
            finally:
                close_bitmap = getattr(bitmap, "close", None)
                if close_bitmap is not None:
                    try:
                        close_bitmap()
                    except Exception:
                        pass
        finally:
            close_writer = getattr(writer, "close", None)
            if close_writer is not None:
                try:
                    close_writer()
                except Exception:
                    pass
        return windows_ocr_words_from_result(
            result, x0, y0, out_width / crop_width, out_height / crop_height
        )


class WindowsOCR:
    """Use Windows.Media.Ocr for fast native OCR, with Tesseract fallback."""

    # Windows.Media.Ocr exposes a single recognition model, so an "accurate"
    # hint is spent on detail instead: focused crops upscale further (see
    # windows_ocr_scale(detailed=True)), which is what reads small italic text.
    supports_quality = True

    def __init__(self):
        self.ready = False
        self.error = ""
        self.init_error_kind = ""
        self.language_tag = ""
        self.lock = threading.Lock()
        self._read_lock = threading.Lock()
        self._worker = None
        self._starting_worker = None
        self._retired_workers = []
        self._last_worker_attempt = 0.0
        self._prepare_lock = threading.Lock()
        self._preparing = False
        self._last_prepare_attempt = 0.0
        self._closed = False
        if sys.platform != "win32":
            self.error = "Windows OCR is only available on Windows; using Tesseract."
            self.init_error_kind = "platform"
            return
        self._schedule_prepare()

    @staticmethod
    def _worker_alive(worker) -> bool:
        if worker is None:
            return False
        is_alive = getattr(worker, "is_alive", None)
        if is_alive is None:
            return True
        try:
            return bool(is_alive())
        except Exception:
            return False

    def _reap_retired_locked(self) -> int:
        """Drop retired workers that have actually exited."""
        if not self._retired_workers:
            return 0
        still_alive = []
        for worker in self._retired_workers:
            if self._worker_alive(worker):
                still_alive.append(worker)
                continue
            join = getattr(worker, "join", None)
            if join is not None:
                try:
                    join(0)
                except Exception:
                    pass
        self._retired_workers = still_alive
        return len(still_alive)

    def _retire_worker_locked(self, worker):
        if worker is None:
            return
        if worker not in self._retired_workers:
            requests = getattr(worker, "requests", None)
            if requests is not None:
                try:
                    requests.put(None)
                except Exception:
                    pass
            self._retired_workers.append(worker)
        self._reap_retired_locked()

    def _retire_active_worker_locked(self, error: str = ""):
        worker = self._worker
        self._worker = None
        self.ready = False
        if worker is not None:
            self._retire_worker_locked(worker)
        if error:
            self.error = error
        return worker

    def _schedule_prepare(self):
        if self._closed:
            return
        with self._prepare_lock:
            if self._preparing or self._closed:
                return
            self._preparing = True
        threading.Thread(
            target=self._prepare, name="windows-ocr-setup", daemon=True
        ).start()

    def ensure_ready(self) -> bool:
        """Retry Windows OCR startup asynchronously without blocking scans."""
        if sys.platform != "win32":
            return False
        now = time.monotonic()
        should_prepare = False
        with self.lock:
            if self._closed:
                return False
            self._reap_retired_locked()
            if self.ready:
                if self._worker_alive(self._worker):
                    return True
                self._retire_active_worker_locked(
                    self.error or "Windows OCR worker stopped; restarting."
                )
            elif self._worker is not None:
                # A worker only becomes active together with ready=True.
                self._retire_active_worker_locked(
                    self.error or "Windows OCR worker is not ready; restarting."
                )
            if now - self._last_prepare_attempt < WINDOWS_OCR_RETRY_SECONDS:
                return False
            if now - self._last_worker_attempt < WINDOWS_OCR_RESTART_SECONDS:
                return False
            if len(self._retired_workers) >= WINDOWS_OCR_MAX_RETIRED_WORKERS:
                self.error = (
                    "Windows OCR has too many stalled workers; waiting for one "
                    "to exit before retrying."
                )
                return False
            should_prepare = True
        if should_prepare:
            self._schedule_prepare()
        return self.ready

    def _prepare(self):
        self._last_prepare_attempt = time.monotonic()
        try:
            self._start_worker_locked(force=True)
        except Exception as exc:
            with self.lock:
                self.ready = False
                self.init_error_kind = "startup"
                self.error = f"Windows OCR could not start: {exc}"
        finally:
            with self._prepare_lock:
                self._preparing = False

    def _start_worker_locked(self, force: bool = False) -> bool:
        """Start a fresh worker; never called from the scanner read path."""
        with self.lock:
            if self._closed:
                return False
            self._reap_retired_locked()
            if self.ready and self._worker_alive(self._worker):
                return True
            if self._worker is not None:
                self._retire_active_worker_locked(
                    self.error or "Windows OCR worker stopped; restarting."
                )
            self.ready = False
            now = time.monotonic()
            if not force and now - self._last_worker_attempt < WINDOWS_OCR_RESTART_SECONDS:
                return False
            self._reap_retired_locked()
            if len(self._retired_workers) >= WINDOWS_OCR_MAX_RETIRED_WORKERS:
                self.error = (
                    "Windows OCR has too many stalled workers; waiting for one "
                    "to exit before retrying."
                )
                return False
            self._last_worker_attempt = now
            worker = _WindowsOCRWorker()
            self._starting_worker = worker
            try:
                worker.start()
            except Exception as exc:
                self._starting_worker = None
                self.ready = False
                self.init_error_kind = "startup"
                self.error = f"Windows OCR could not start: {exc}"
                return False
        try:
            initialized = worker.init_event.wait(WINDOWS_OCR_INIT_TIMEOUT_SECONDS)
        except Exception as exc:
            with self.lock:
                if self._starting_worker is worker:
                    self._starting_worker = None
                self._retire_worker_locked(worker)
                self.ready = False
                self.init_error_kind = "startup"
                self.error = f"Windows OCR could not start: {exc}"
            return False
        with self.lock:
            if self._starting_worker is worker:
                self._starting_worker = None
            if self._closed or worker in self._retired_workers:
                if worker not in self._retired_workers:
                    self._retire_worker_locked(worker)
                return False
            if not initialized:
                self._retire_worker_locked(worker)
                self.ready = False
                self.init_error_kind = "timeout"
                self.error = "Windows OCR initialization timed out; using Tesseract."
                return False
            if worker.init_error:
                self._retire_worker_locked(worker)
                self.ready = False
                self.init_error_kind = getattr(worker, "init_error_kind", "") or "startup"
                self.error = worker.init_error
                return False
            if worker.engine is None:
                self._retire_worker_locked(worker)
                self.ready = False
                self.init_error_kind = "startup"
                self.error = "Windows OCR engine did not start; using Tesseract."
                return False
            if (
                self._worker is not None
                and self._worker is not worker
                and self._worker_alive(self._worker)
            ):
                # Another caller already installed a usable worker.
                self._retire_worker_locked(worker)
                return True
            self._worker = worker
            self.ready = True
            self.error = ""
            self.init_error_kind = ""
            self.language_tag = getattr(worker, "language_tag", "")
            return True

    def read(self, image: np.ndarray, roi=None, quality="fast") -> OCRSnapshot:
        detailed = str(quality or "").lower() == "accurate"
        height, width = image.shape[:2]
        crop_roi = roi or WINDOWS_OCR_DEFAULT_ROI
        left, top, right, bottom = crop_roi
        x0, y0 = max(0, int(width * left)), max(0, int(height * top))
        x1, y1 = min(width, int(width * right)), min(height, int(height * bottom))
        crop = image[y0:y1, x0:x1]
        with self._read_lock:
            with self.lock:
                self._reap_retired_locked()
                if self._closed:
                    raise RuntimeError(self.error or "Windows OCR backend is closed.")
                worker = self._worker
                if worker is not None and not self._worker_alive(worker):
                    self._retire_active_worker_locked(
                        self.error or "Windows OCR worker stopped; restarting."
                    )
                    worker = None
                if worker is None or not self.ready:
                    if worker is not None:
                        self._retire_active_worker_locked(
                            self.error or "Windows OCR is not ready; using Tesseract for this scan."
                        )
                    self.ready = False
                    raise RuntimeError(
                        self.error or "Windows OCR is not ready; using Tesseract for this scan."
                    )
                if crop.size == 0:
                    return OCRSnapshot("", [], image, (x0, y0, x1, y1))
                done = {"event": threading.Event(), "result": None, "error": ""}
                try:
                    worker.requests.put((crop, x0, y0, done, detailed))
                except Exception as exc:
                    self._retire_active_worker_locked(
                        f"Windows OCR could not queue a scan: {exc}"
                    )
                    raise RuntimeError(self.error) from exc

            # Do not hold the state lock while WinRT recognizes the image. close()
            # must be able to retire the worker even if recognition stalls.
            timeout = (
                WINDOWS_OCR_DETAILED_TIMEOUT_SECONDS
                if detailed
                else WINDOWS_OCR_TIMEOUT_SECONDS
            )
            completed = done["event"].wait(timeout)
            with self.lock:
                if not completed:
                    if self._worker is worker:
                        self._retire_active_worker_locked(
                            "Windows OCR timed out; replacing the OCR worker."
                        )
                    raise RuntimeError(
                        self.error or "Windows OCR timed out; replacing the OCR worker."
                    )
                if self._closed or self._worker is not worker or not self.ready:
                    raise RuntimeError(
                        self.error or "Windows OCR worker stopped during recognition."
                    )
                if done["error"]:
                    error = (
                        "Windows OCR recognition failed; replacing the worker: "
                        f"{done['error']}"
                    )
                    self._retire_active_worker_locked(error)
                    raise RuntimeError(error)
                words = done["result"] or []
                done["result"] = None
        lines = group_words_into_lines(words)
        return OCRSnapshot(
            "\n".join(line.text for line in lines), words, image, (x0, y0, x1, y1)
        )

    def close(self, timeout: float = 1.0):
        """Close the backend and briefly join its active or initializing worker."""
        with self.lock:
            self._closed = True
            self._reap_retired_locked()
            workers = []
            for worker in (self._worker, self._starting_worker):
                if worker is not None and worker not in workers:
                    workers.append(worker)
            self._worker = None
            self._starting_worker = None
            self.ready = False
            self.error = "Windows OCR backend is closed."
            for worker in workers:
                self._retire_worker_locked(worker)

        deadline = time.monotonic() + max(0.0, float(timeout))
        for worker in workers:
            join = getattr(worker, "join", None)
            if join is not None:
                try:
                    join(max(0.0, deadline - time.monotonic()))
                except Exception:
                    pass
        with self.lock:
            self._reap_retired_locked()


def fast_ocr_name() -> str:
    return "Windows OCR" if sys.platform == "win32" else "Apple Vision"


def create_fast_ocr():
    if sys.platform == "win32":
        return WindowsOCR()
    return VisionOCR()



FROZEN_OCR_SMOKE_OK = 0
FROZEN_OCR_SMOKE_LANGUAGE_UNAVAILABLE = 10
FROZEN_OCR_SMOKE_STARTUP_FAILED = 11
FROZEN_OCR_SMOKE_RECOGNITION_FAILED = 12


def make_windows_ocr_smoke_image() -> np.ndarray:
    """Create a deterministic high-contrast BGR image for OCR checks."""
    from PIL import ImageDraw, ImageFont

    image = Image.new("RGB", (1000, 220), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=64)
    except TypeError:
        font = ImageFont.load_default()
    draw.text((40, 55), "Radiant OCR 12345", fill="black", font=font)
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def windows_ocr_smoke_text_ok(snapshot: OCRSnapshot) -> bool:
    blob = " ".join(word.text for word in snapshot.words).lower()
    compact = re.sub(r"[^a-z0-9]+", "", blob)
    return "radiant" in compact and "12345" in compact


def run_frozen_windows_ocr_smoke(
    init_timeout: float = 10.0,
) -> tuple[int, str]:
    """Run native Windows OCR on a generated image for frozen-build checks."""
    if sys.platform != "win32":
        return (
            FROZEN_OCR_SMOKE_STARTUP_FAILED,
            "Windows OCR smoke check requires Windows.",
        )
    try:
        backend = WindowsOCR()
    except Exception as exc:
        return (
            FROZEN_OCR_SMOKE_STARTUP_FAILED,
            f"Windows OCR backend could not be created: {exc}",
        )
    try:
        deadline = time.monotonic() + max(0.1, float(init_timeout))
        while not getattr(backend, "ready", False) and time.monotonic() < deadline:
            if getattr(backend, "error", "") and not getattr(
                backend, "_preparing", False
            ):
                break
            time.sleep(0.05)
        if not getattr(backend, "ready", False):
            kind = getattr(backend, "init_error_kind", "")
            detail = getattr(backend, "error", "") or "Windows OCR did not initialize."
            if kind == "language":
                return FROZEN_OCR_SMOKE_LANGUAGE_UNAVAILABLE, detail
            return FROZEN_OCR_SMOKE_STARTUP_FAILED, detail
        try:
            image = make_windows_ocr_smoke_image()
            try:
                snapshot = backend.read(image, roi=(0.0, 0.0, 1.0, 1.0))
            except Exception as exc:
                return (
                    FROZEN_OCR_SMOKE_RECOGNITION_FAILED,
                    f"Windows OCR recognition failed: {exc}",
                )
        except Exception as exc:
            return (
                FROZEN_OCR_SMOKE_RECOGNITION_FAILED,
                f"Windows OCR smoke image or recognition failed: {exc}",
            )
        if snapshot is None or not getattr(snapshot, "words", None):
            return (
                FROZEN_OCR_SMOKE_RECOGNITION_FAILED,
                "Windows OCR returned no recognized words.",
            )
        if not windows_ocr_smoke_text_ok(snapshot):
            return (
                FROZEN_OCR_SMOKE_RECOGNITION_FAILED,
                f"Windows OCR recognized unexpected text: {snapshot.text!r}",
            )
        return (
            FROZEN_OCR_SMOKE_OK,
            f"Windows OCR recognized {len(snapshot.words)} words: {snapshot.text!r}",
        )
    finally:
        close = getattr(backend, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass
