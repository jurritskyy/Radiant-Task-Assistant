"""Regression tests for short-card response detection and Vision small text."""

import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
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

    def test_shredding_cant_do_it_is_a_walking_dismissal(self):
        snap = snapshot(
            sender()
            + task_line("can you shred them", 0.34)
            + reply_line("On it", 0.38)
            + reply_line("Can't do it!", 0.42),
            VISION_ROI,
        )
        point = rta.find_response(snap, "walking", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Can't do it!")
        self.assertTrue(rta.is_walking_dismissal("Cant do it!"))

    def test_task_step_hud_does_not_override_an_open_dialogue_card(self):
        # Fast OCR often misses the small task line but still reads the
        # task-step HUD and the reply buttons. The HUD alone classifies as
        # desk, which used to accept a shred request with "On it".
        snap = snapshot(
            task_line("Current task step: Open email", 0.16)
            + sender()
            + reply_line("On it", 0.38)
            + reply_line("Can't do it!", 0.42),
            VISION_ROI,
        )
        full_text = "\n".join(
            line.text for line in rta.group_words_into_lines(snap.words, 15)
        )
        self.assertEqual(rta.classify_task(full_text), "desk")
        self.assertEqual(rta.classify_snapshot_text(snap), "unknown")

    def test_shred_card_with_task_step_hud_classifies_as_walking(self):
        snap = snapshot(
            task_line("Current task step: Open email", 0.16)
            + sender()
            + task_line("can you shred them", 0.34)
            + reply_line("On it", 0.38)
            + reply_line("Can't do it!", 0.42),
            VISION_ROI,
        )
        self.assertEqual(rta.classify_snapshot_text(snap), "walking")
        point = rta.find_response(snap, "walking", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Can't do it!")

    def test_desk_card_with_task_step_hud_still_classifies_as_desk(self):
        snap = snapshot(
            task_line("Current task step: Open email", 0.16)
            + sender()
            + task_line("Please restart the PC", 0.34)
            + reply_line("On it", 0.38),
            VISION_ROI,
        )
        self.assertEqual(rta.classify_snapshot_text(snap), "desk")

    def test_task_step_hud_alone_without_a_card_still_classifies(self):
        words = task_line("Current task step: Open email", 0.16)
        snap = snapshot(words, VISION_ROI)
        snap.text = "\n".join(
            line.text for line in rta.group_words_into_lines(words, 15)
        )
        self.assertEqual(rta.classify_snapshot_text(snap), "desk")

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


def ocr_line(text, cx, cy, h=24, conf=50):
    tokens = text.split()
    widths = [max(18, round(len(token) * h * 0.55)) for token in tokens]
    gap = h * 0.3
    total = sum(widths) + gap * (len(tokens) - 1)
    x = cx - total / 2
    result = []
    for token, width in zip(tokens, widths):
        result.append(rta.OCRWord(
            token,
            int(round(x)),
            int(round(cy - h / 2)),
            int(round(width)),
            int(round(h)),
            conf,
        ))
        x += width + gap
    return result


def build_reply_card(replies, scale=1.0):
    """Build a task card with stacked reply buttons and matching OCR words.

    A reply of None leaves that button's label unreadable/unrecognized, which
    mimics OCR silently missing the short italic positive reply.
    """
    width, height = round(1600 * scale), round(1000 * scale)
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:] = (86, 47, 76)
    cx = round(800 * scale)
    card_half = round(270 * scale)
    image[:, max(0, cx - card_half):cx + card_half] = (100, 55, 90)
    button_w = round(516 * scale)
    button_h = round(49 * scale)
    pitch = round(57 * scale)
    top = round(384 * scale)
    line_h = max(12, round(24 * scale))
    words = []
    words += ocr_line("MAIL FROM Jacob (Product)", cx, round(300 * scale), h=line_h)
    words += ocr_line("Please resend the receipt", cx, round(350 * scale), h=line_h)
    centers = []
    for index, reply in enumerate(replies):
        y0 = top + index * pitch
        y1 = y0 + button_h
        image[y0:y1, cx - button_w // 2:cx + button_w // 2] = (173, 132, 166)
        centers.append((cx, (y0 + y1) // 2))
        if reply is not None:
            words += ocr_line(reply, cx, (y0 + y1) // 2, h=line_h)
    all_lines = rta.group_words_into_lines(words, 15)
    snapshot = rta.OCRSnapshot(
        "\n".join(line.text for line in all_lines),
        words,
        image,
        (0, 0, width, height),
    )
    return snapshot, centers


class ContextualReplyInferenceTests(unittest.TestCase):
    def test_unreadable_top_positive_inferred_from_two_dismissals(self):
        snap, centers = build_reply_card([
            "Will d(L",
            "That sounds pretty complicated.",
            "Are you sure that is necessary.",
        ])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], rta.INFERRED_POSITIVE_LABEL)
        self.assertLessEqual(abs(point[0] - centers[0][0]), 2)
        self.assertLessEqual(abs(point[1] - centers[0][1]), 2)

    def test_middle_missing_positive_inferred_from_outer_dismissals(self):
        snap, centers = build_reply_card([
            "That sounds pretty complicated.",
            None,
            "Are you sure that is necessary.",
        ])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], rta.INFERRED_POSITIVE_LABEL)
        self.assertLessEqual(abs(point[0] - centers[1][0]), 2)
        self.assertLessEqual(abs(point[1] - centers[1][1]), 2)

    def test_two_button_layout_infers_the_non_dismissal_button(self):
        snap, centers = build_reply_card([None, "Maybe later"])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], rta.INFERRED_POSITIVE_LABEL)
        self.assertLessEqual(abs(point[1] - centers[0][1]), 2)

    def test_dialogue_visible_accepts_inferred_button_layout(self):
        snap, _ = build_reply_card([
            "Will d(L",
            "That sounds pretty complicated.",
            "Are you sure that is necessary.",
        ])
        self.assertEqual(rta.classify_task(snap.text), "desk")
        self.assertFalse(any(
            marker in rta.norm(snap.text) for marker in rta.DIALOGUE_MARKERS
        ))
        self.assertTrue(rta.dialogue_visible(snap, "desk"))

    def test_two_unknown_buttons_are_not_inferred(self):
        snap, _ = build_reply_card(["Maybe later", None, None])
        self.assertIsNone(rta.find_response(snap, "desk"))

    def test_no_readable_dismissal_is_not_inferred(self):
        snap, _ = build_reply_card([None, "Interesting option", "Something else"])
        self.assertIsNone(rta.find_response(snap, "desk"))

    def test_copy_category_is_not_inferred(self):
        snap, _ = build_reply_card([
            None,
            "That sounds pretty complicated.",
            "Are you sure that is necessary.",
        ])
        self.assertIsNone(rta.find_response(snap, "copy"))

    def test_walking_task_is_not_inferred(self):
        snap, _ = build_reply_card([
            None,
            "That sounds pretty complicated.",
            "Are you sure that is necessary.",
        ])
        self.assertIsNone(rta.find_response(snap, "walking"))

    def test_missing_button_layout_prevents_inference(self):
        snap, _ = build_reply_card([
            "Will d(L",
            "That sounds pretty complicated.",
            "Are you sure that is necessary.",
        ])
        snap.image[:] = 0
        self.assertIsNone(rta.find_response(snap, "desk"))

    def test_positive_ocr_still_wins_without_inference(self):
        snap, centers = build_reply_card([
            "Will do.",
            "That sounds pretty complicated.",
            "Are you sure that is necessary.",
        ])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Will do.")
        self.assertLessEqual(abs(point[1] - centers[0][1]), 2)

    def test_scaled_cards_still_locate_buttons(self):
        for scale in (0.75, 1.25):
            with self.subTest(scale=scale):
                snap, centers = build_reply_card([
                    "That sounds pretty complicated.",
                    None,
                    "Are you sure that is necessary.",
                ], scale=scale)
                point = rta.find_response(snap, "desk")
                self.assertIsNotNone(point)
                self.assertEqual(point[2], rta.INFERRED_POSITIVE_LABEL)
                self.assertLessEqual(abs(point[0] - centers[1][0]), 2)
                self.assertLessEqual(abs(point[1] - centers[1][1]), 2)

    def test_middle_of_something_counts_as_dismissal(self):
        self.assertTrue(rta.is_dismissal_reply("I'm in the middle of something!"))
        self.assertFalse(rta.is_positive("I'm in the middle of something!"))
        snap, centers = build_reply_card([
            None,
            "I'm in the middle of something!",
        ])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], rta.INFERRED_POSITIVE_LABEL)
        self.assertLessEqual(abs(point[1] - centers[0][1]), 2)

    def test_disputes_busy_enough_counts_as_third_dismissal(self):
        self.assertTrue(rta.is_dismissal_reply("Disputes is busy enough."))
        snap, centers = build_reply_card([
            None,
            "Disputes is busy enough.",
            "Are you sure that is necessary.",
        ])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], rta.INFERRED_POSITIVE_LABEL)
        self.assertLessEqual(abs(point[1] - centers[0][1]), 2)

    def test_disputes_busy_enough_does_not_hide_readable_positive(self):
        snap, centers = build_reply_card([
            "Will do.",
            "Disputes is busy enough.",
            "Are you sure that is necessary.",
        ])
        point = rta.find_response(snap, "desk")
        self.assertIsNotNone(point)
        self.assertEqual(point[2], "Will do.")
        self.assertLessEqual(abs(point[1] - centers[0][1]), 2)

    def test_dismissal_text_recognition_and_stale_label_matching(self):
        self.assertTrue(rta.is_dismissal_reply("That sounds pretty complicated."))
        self.assertTrue(rta.is_dismissal_reply("Are you sure that is necessorv."))
        self.assertFalse(rta.is_dismissal_reply("Will do."))
        self.assertFalse(rta.is_dismissal_reply("No problem"))
        inferred = rta.INFERRED_POSITIVE_LABEL
        self.assertTrue(rta.response_label_matches(inferred, "Will do.", "desk"))
        self.assertTrue(rta.response_label_matches("Will do.", inferred, "desk"))
        self.assertTrue(rta.response_label_matches(inferred, inferred, "desk"))
        self.assertFalse(rta.response_label_matches(
            inferred, "That sounds pretty complicated.", "desk"
        ))


@unittest.skipUnless(
    sys.platform == "darwin" and shutil.which("swiftc"),
    "Apple Vision helper test requires macOS and swiftc",
)
class VisionHelperProtocolTests(unittest.TestCase):
    """Build the real helper and check both request formats decode."""

    def _build(self, temp):
        source = Path(__file__).resolve().parents[1] / "vision_ocr.swift"
        helper = temp / "vision-helper"
        subprocess.run(
            [
                "swiftc", "-O", "-framework", "AppKit", "-framework", "Vision",
                str(source), "-o", str(helper),
            ],
            check=True,
            capture_output=True,
            timeout=180,
        )
        return helper

    def _ask(self, helper, payload):
        process = subprocess.Popen(
            [str(helper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            process.stdin.write(struct.pack(">I", len(payload)))
            process.stdin.write(payload)
            process.stdin.flush()
            return process.stdout.readline().decode("utf-8").strip()
        finally:
            process.terminate()
            process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()

    def test_helper_accepts_raw_grayscale_and_rejects_malformed_bodies(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            helper = self._build(Path(temp_dir))

            probe = subprocess.run(
                [str(helper), "--probe"], capture_output=True, timeout=60,
            )
            self.assertEqual(probe.returncode, 0, probe.stdout + probe.stderr)
            self.assertIn(b"probe ok", probe.stdout)

            # A well-formed raw request gets past decoding: whatever Vision does
            # with it, the helper must not report a decode error.
            width, height = 240, 160
            raw = struct.pack(">BII", 1, width, height) + bytes([180]) * (width * height)
            self.assertNotIn("decode", self._ask(helper, raw))

            # A truncated body must be refused without crashing the helper.
            self.assertIn("decode", self._ask(helper, raw[:400]))
            self.assertIn("decode", self._ask(helper, b"\x09nonsense"))

    def test_helper_accepts_a_trailing_quality_flag(self):
        """The accurate flag rides after the pixels, where old helpers stop reading."""
        with tempfile.TemporaryDirectory() as temp_dir:
            helper = self._build(Path(temp_dir))
            width, height = 240, 160
            raw = struct.pack(">BII", 1, width, height) + bytes([180]) * (width * height)
            self.assertNotIn("decode", self._ask(helper, raw))
            self.assertNotIn("decode", self._ask(helper, raw + b"\x01"))
            self.assertNotIn("decode", self._ask(helper, raw + b"\x00"))


class AlternateReadingTests(unittest.TestCase):
    def test_line_readings_add_one_word_substitutions(self):
        words = [
            rta.OCRWord("Will", 100, 300, 60, 24, 60, ("Wlll", "Wil")),
            rta.OCRWord("do", 170, 300, 40, 24, 60),
        ]
        line = rta.group_words_into_lines(words, 8)[0]
        readings = line.readings()
        self.assertEqual(readings[0], "Will do")
        self.assertIn("Wlll do", readings)
        self.assertIn("Wil do", readings)
        self.assertLessEqual(len(readings), 5)

    def test_runner_up_reading_recovers_a_garbled_positive_reply(self):
        words = [
            rta.OCRWord("Wlll", 950, 590, 80, 24, 20, ("W", "Will")),
            rta.OCRWord("do", 1040, 590, 50, 24, 20),
        ]
        lines = rta.group_words_into_lines(words, 8)
        snapshot = rta.OCRSnapshot(
            "\n".join(line.text for line in lines), words, IMAGE, (0, 0, 2000, 1000)
        )
        with mock.patch(
            "roblox_task_assistant._find_button_bars", return_value=[]
        ):
            point = rta.find_response(snapshot, "desk", min_confidence=8)
        self.assertIsNotNone(point)
        self.assertNotEqual(rta.norm(point[2]), rta.norm(rta.INFERRED_POSITIVE_LABEL))

    def test_runner_up_reading_recovers_a_garbled_task_category(self):
        words = [
            rta.OCRWord("Can", 700, 280, 60, 24, 60),
            rta.OCRWord("you", 770, 280, 60, 24, 60),
            rta.OCRWord("pint", 840, 280, 70, 24, 20, ("print",)),
            rta.OCRWord("the", 920, 280, 60, 24, 60),
            rta.OCRWord("report", 1000, 280, 90, 24, 60),
        ]
        lines = rta.group_words_into_lines(words, 8)
        snapshot = rta.OCRSnapshot(
            "\n".join(line.text for line in lines), words, IMAGE, (0, 0, 2000, 1000)
        )
        # "pint" is two edits from "print", outside the fuzzy word match, but
        # the engine's runner-up reading identifies the walking task.
        self.assertEqual(rta.classify_task(snapshot.text), "unknown")
        self.assertEqual(rta.classify_snapshot_text(snapshot), "walking")

    def test_garbled_prompt_labels_still_resolve(self):
        cases = {
            "Restart PC": "restart pc",
            "Reslart PC": "restart pc",
            "Open Email": "open email",
            "open emaii": "open email",
            "answar emall": "answer email",
            "resend receipl": "resend receipt",
        }
        for reading, expected in cases.items():
            self.assertEqual(rta.clean_prompt_label(reading), expected, reading)
        # Ordinary dialogue or reply prose must never become an E label.
        for text in (
            "That sounds pretty complicated",
            "I'm in the middle of something",
            "Disputes is busy enough",
            "the report was printed already",
            "PC",
        ):
            self.assertIsNone(rta.clean_prompt_label(text), text)

    def test_conjugated_prompt_like_prose_is_not_an_e_label(self):
        for text in (
            "Answering calls",
            "Answered calls",
            "Answers phone",
            "Opened email",
            "Opening emails",
            "Restarted PC",
            "Restarting workstation",
            "Resending receipts",
            "Resent receipts",
        ):
            self.assertIsNone(rta.clean_prompt_label(text), text)

    def test_runner_up_readings_do_not_invent_a_category_without_alternatives(self):
        words = [rta.OCRWord("random hud 99", 700, 280, 200, 24, 60)]
        snapshot = rta.OCRSnapshot(
            "random hud 99", words, IMAGE, (0, 0, 2000, 1000)
        )
        self.assertEqual(rta.classify_snapshot_text(snapshot), "unknown")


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


class PositiveReplyNegationTests(unittest.TestCase):
    def test_negated_positive_prefixes_are_not_positive(self):
        for text in (
            "Absolutely not", "Of course not", "Sure, not a problem",
            "Sure thing not", "Okay not", "Yes no", "Got it not", "No",
        ):
            with self.subTest(text=text):
                self.assertFalse(rta.is_positive(text))

    def test_affirmative_replies_still_win(self):
        for text in (
            "Will do", "Sure thing", "On it", "I'll do it", "No problem",
            "No problem at all", "Sure, no problem", "Yeah, no problem",
            "Sounds good", "Okay", "Yes",
        ):
            with self.subTest(text=text):
                self.assertTrue(rta.is_positive(text))

    def test_degenerate_zero_pixel_image_does_not_crash_roi_lookup(self):
        snap = rta.OCRSnapshot(
            "Will do",
            [rta.OCRWord("Will do", 0, 0, 1, 1, 50)],
            np.zeros((0, 0, 3), dtype=np.uint8),
            (0, 0, 0, 0),
        )
        self.assertIsNone(rta.locate_dialogue_roi(snap, "desk"))


if __name__ == "__main__":
    unittest.main()
