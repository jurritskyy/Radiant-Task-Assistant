"""Regression tests for short-card response detection and Vision small text."""

import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

import roblox_task_assistant as rta


HEIGHT, WIDTH = 1000, 2000
IMAGE = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
VISION_ROI = (0.01, 0.16, 0.99, 0.98)


def word(text, cx, cy, w=100, h=24, conf=20):
    return rta.OCRWord(
        text,
        int(cx - w / 2),
        int(cy - h / 2),
        w,
        h,
        conf,
    )


def snapshot(words, roi):
    x0, y0, x1, y1 = roi
    return rta.OCRSnapshot(
        "test",
        words,
        IMAGE,
        (int(x0 * WIDTH), int(y0 * HEIGHT), int(x1 * WIDTH), int(y1 * HEIGHT)),
    )


def sender(y=0.30):
    return [
        word("Email", WIDTH * 0.48, y * HEIGHT),
        word("from", WIDTH * 0.52, y * HEIGHT),
        word("Dana", WIDTH * 0.57, y * HEIGHT),
    ]


def task_line(text, y=0.34):
    words = []
    x = 0.40
    for token in text.split():
        words.append(word(token, WIDTH * x, y * HEIGHT))
        x += 0.035
    return words


def reply_line(text, y):
    words = []
    x = 0.45
    for token in text.split():
        words.append(word(token, WIDTH * x, y * HEIGHT))
        x += 0.04
    return words


class ShortCardResponseTests(unittest.TestCase):
    def test_short_desk_card_reply_above_old_cutoff(self):
        snap = snapshot(
            sender()
            + task_line("Please restart the PC")
            + reply_line("Will do", 0.40),
            VISION_ROI,
        )
        point = rta.find_response(snap, "desk", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Will do")

    def test_long_desk_card_reply_is_found(self):
        snap = snapshot(
            sender()
            + task_line("Please restart the PC", 0.34)
            + task_line("and check the update", 0.38)
            + task_line("before the next shift", 0.42)
            + reply_line("Will do", 0.56),
            VISION_ROI,
        )
        point = rta.find_response(snap, "desk", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Will do")

    def test_focused_response_crop_keeps_top_lines(self):
        snap = snapshot(reply_line("Will do", 0.38), rta.RESPONSE_ROI)
        point = rta.find_response(snap, "desk", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Will do")

    def test_wide_scan_without_body_stays_conservative(self):
        snap = snapshot(reply_line("Will do", 0.40), VISION_ROI)
        self.assertIsNone(rta.find_response(snap, "desk", min_confidence=8))

    def test_short_walking_dismissal(self):
        snap = snapshot(
            sender()
            + task_line("Please print the report")
            + reply_line("Maybe later", 0.40),
            VISION_ROI,
        )
        point = rta.find_response(snap, "walking", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Maybe later")

    def test_short_copy_shortcut(self):
        snap = snapshot(
            sender()
            + task_line("Please copy the highlighted text")
            + [word("Ctrl+C", WIDTH * 0.47, 0.40 * HEIGHT, 120, 26)],
            VISION_ROI,
        )
        point = rta.find_copy_response(snap)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Ctrl+C")


@unittest.skipUnless(
    sys.platform == "darwin" and shutil.which("swiftc"),
    "Apple Vision helper test requires macOS and swiftc",
)
class VisionSmallTextTests(unittest.TestCase):
    def test_helper_reads_small_italic_text(self):
        from PIL import Image, ImageDraw, ImageFont

        font_path = "/System/Library/Fonts/Supplemental/Arial Italic.ttf"
        if not Path(font_path).is_file():
            self.skipTest("Arial Italic font is unavailable")
        source = Path(__file__).resolve().parents[1] / "vision_ocr.swift"
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            image = Image.new("RGB", (1600, 1000), (38, 32, 50))
            draw = ImageDraw.Draw(image)
            draw.text(
                (200, 20),
                "Email from Dana - Please restart the PC before the next shift.",
                font=ImageFont.truetype(font_path, 26),
                fill=(220, 215, 225),
            )
            draw.text(
                (200, 120),
                "Will do",
                font=ImageFont.truetype(font_path, 18),
                fill=(235, 230, 240),
            )
            image_path = temp / "frame.jpg"
            image.save(image_path, quality=94)
            payload = image_path.read_bytes()

            helper = temp / "vision-helper"
            subprocess.run(
                [
                    "swiftc", "-O", "-framework", "AppKit", "-framework", "Vision",
                    str(source), "-o", str(helper),
                ],
                check=True,
                capture_output=True,
                timeout=120,
            )
            process = subprocess.Popen(
                [str(helper)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
            try:
                process.stdin.write(struct.pack(">I", len(payload)))
                process.stdin.write(payload)
                process.stdin.flush()
                line = process.stdout.readline()
                self.assertTrue(line, "Vision helper returned no result")
            finally:
                process.terminate()
                process.wait(timeout=5)
                process.stdin.close()
                process.stdout.close()

            result = json.loads(line.decode("utf-8"))
            rows = [row.get("text", "") for row in result.get("rows", [])]
            self.assertTrue(
                any("Will do" in text for text in rows),
                f"Small italic reply was not recognized: {rows}",
            )


if __name__ == "__main__":
    unittest.main()
