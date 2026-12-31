#!/usr/bin/env python3
"""
Radiant Task Assistant
Experimental screen-based automation. Keep Roblox in the foreground.
Unknown tasks are never acted on. Walking tasks are dismissed only through a clear decline response.
"""

from __future__ import annotations

import difflib
import json
import math
import os
import random
import re
import subprocess
import shutil
import sys
import ctypes
import struct
import tempfile
import select
import threading
import time
import queue
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np
import pyautogui
import pytesseract
from PIL import Image, ImageDraw, ImageTk
from pytesseract import Output
try:
    from AppKit import NSWorkspace
except ImportError:
    NSWorkspace = None
try:
    from HIServices import AXIsProcessTrusted
except ImportError:
    AXIsProcessTrusted = None

from rta_platform import (
    CaptureBackend, DefaultCaptureBackend, InputBackend, PyAutoGUIInputBackend,
    SleepBlocker, WindowsInputBackend, capture_screen, capture_screen_with_rect,
    create_capture_backend, create_input_backend, map_image_point_to_screen,
    nudge_pointer_target, windows_absolute_mouse_coords, windows_click_mouse,
    windows_confirm_pointer, windows_foreground_process_name,
    windows_foreground_window_title, windows_input_blocked_by_uipi,
    windows_input_error, windows_monitor_rect,
    windows_move_pointer, windows_pointer_position, windows_send_e_key,
    windows_send_pointer_move, windows_virtual_screen_rect,
)
from rta_model import (
    OCRLine, OCRSnapshot, OCRWord, ScanResult, group_words_into_lines, norm,
)
from rta_ocr import (
    MAX_OCR_WIDTH, OCR_TIMEOUT_SECONDS, OcrEngine, PROMPT_ROI, RESPONSE_ROI,
    RESPONSE_FALLBACK_ROIS, DIALOGUE_FALLBACK_ROI, FRAME_GATE_HEARTBEAT_SECONDS,
    FRAME_GATE_MAX_CHANGED_SAMPLES, ROI_BOTTOM, ROI_LEFT,
    ROI_RIGHT, ROI_TOP, VISION_OCR_RETRY_SECONDS, WINDOWS_OCR_DEFAULT_ROI,
    WINDOWS_OCR_INIT_TIMEOUT_SECONDS, WINDOWS_OCR_LARGE_CROP_PIXELS,
    WINDOWS_OCR_MAX_SCALE, WINDOWS_OCR_RESTART_SECONDS,
    WINDOWS_OCR_RETRY_SECONDS, WINDOWS_OCR_TIMEOUT_SECONDS, VisionOCR,
    WindowsOCR, create_fast_ocr, fast_ocr_name, frame_change_count,
    read_screen, sample_frame_region,
    windows_ocr_scale, windows_ocr_words_from_result,
)

import tkinter as tk
from tkinter import ttk, messagebox

APP_NAME = "Radiant Task Assistant"
APP_VERSION = "1.1.0"
MACOS_BUNDLE_ID = "com.robloxtaskassistant.rta"
MACOS_PACKAGED_PERMISSION_HELP = (
    "Opening the app in Finder only allows it to launch; it does not grant screen access.\n\n"
    "For the packaged app, enable Radiant Task Assistant in System Settings > Privacy & Security > "
    "Screen & System Audio Recording, Accessibility, and Input Monitoring (for shortcuts). Then fully "
    "quit and reopen the same copy from Applications.\n\n"
    "If a permission is already enabled but RTA still reports no access, macOS may have a stale record "
    "from an older build. Quit RTA and run these app-specific resets in Terminal, then reopen RTA and "
    "enable the permissions again:\n"
    f"tccutil reset ScreenCapture {MACOS_BUNDLE_ID}\n"
    f"tccutil reset Accessibility {MACOS_BUNDLE_ID}\n"
    f"tccutil reset ListenEvent {MACOS_BUNDLE_ID}\n\n"
    "RTA can also clear these records from Updates > Permissions. If you run from source, grant access "
    "to the terminal app instead."
)
MACOS_SOURCE_PERMISSION_HELP = (
    "For a source run, enable screen access for the terminal app (Terminal, iTerm, or your IDE) in "
    "System Settings > Privacy & Security > Screen & System Audio Recording, then quit and reopen "
    "that terminal app. Finder's Open approval does not grant screen access."
)


def macos_screen_permission_help() -> str:
    return MACOS_PACKAGED_PERMISSION_HELP if getattr(sys, "frozen", False) else MACOS_SOURCE_PERMISSION_HELP

# Performance: one coordinate-aware native fast OCR pass per scan (Apple
# Vision on macOS, Windows OCR on Windows); focused misses use the native
# accurate/detailed pass, and Tesseract is a throttled fallback.
SCAN_INTERVAL = 0.25
TASK_SCAN_INTERVAL = 0.35
AFK_FULL_SCAN_INTERVAL = 0.9
# Frames the fast pass could not read get one accurate native pass on the card
# area before the Tesseract rescue runs. The crop is smaller than the full play
# area, so the accurate model still finishes quickly.
SECOND_OPINION_ROI = (0.08, 0.20, 0.95, 0.96)
SECOND_OPINION_INTERVAL = 0.8
# A screen where the accurate pass also found nothing gets a longer pause, so
# an empty moving scene does not spend the accurate model's time every frame.
SECOND_OPINION_EMPTY_INTERVAL = 2.4
# With native OCR healthy, Tesseract is a throttled rescue path. Running it on
# every cycle kept an idle scanner busy full-time and delayed fresh frames.
TESSERACT_FALLBACK_INTERVAL = 4.0
# A native failure within this window lifts the Tesseract throttle so a broken
# helper degrades to the old fallback speed instead of waiting out intervals.
NATIVE_FAILURE_GRACE_SECONDS = 2.0
TASK_STEP_ROI = (0.30, 0.10, 0.70, 0.23)
STABLE_FRAMES = 2
ACTION_COOLDOWN = 1.0
RESPONSE_RETRY_DELAY = 1.4
RESPONSE_MAX_ATTEMPTS = 3
TASK_FOLLOWUP_DELAY = 0.20
E_HOLD_MIN_SECONDS = 3.0
E_HOLD_MAX_SECONDS = 5.0
# An unreadable foreground app for longer than this is treated as lost focus so
# E cannot stay held in another window; shorter gaps are ordinary query hiccups.
E_HOLD_UNKNOWN_FOCUS_SECONDS = 0.5
E_PROMPT_POLL_SECONDS = 0.24
E_PROMPT_CROP_INTERVAL = 0.45
E_PROMPT_OCR_TIMEOUT = 1.8
E_RETRY_DELAY_SECONDS = 1.25
E_MAX_ATTEMPTS = 3
# After Ctrl+C completes a copy task, ignore an E prompt only while the game
# transition settles. A persistent prompt (for example "E open email" at the
# next desk) is a fresh interaction and must not stay blocked.
COPY_TASK_E_GRACE_SECONDS = 1.5
LOG_THROTTLE_SECONDS = 3.0
# Roblox drops a client after 20 minutes without any input. A one-pixel
# pointer move every few minutes resets that timer without clicking anything.
IDLE_NUDGE_SECONDS = 240.0
# If the scanner sees no change on screen for this long, drop cached crops
# and retry state and force a fresh full-frame scan instead of waiting
# forever. Tasks normally appear within about 1–20 seconds, so one minute
# leaves plenty of headroom before treating the scan as stalled.
STALL_RECOVERY_SECONDS = 60.0

WINDOWS_MOUSE_HOVER_SECONDS = 0.06
# Returned when an unreadable reply button is chosen from the surrounding task
# and dismissal buttons instead of from its own text.
INFERRED_POSITIVE_LABEL = "Positive reply (inferred)"

KNOWN_POSITIVE = {
    "sure thing", "on it", "will do", "no problem", "i'll do it", "ill do it",
    "sounds good", "got it", "absolutely", "of course", "oni", "onit", "restart the pc", "i'll restart the pc",
    "ill restart the pc", "i will restart the pc", "i'll get right to it",
    "ill get right to it", "i will get right to it", "i'll handle that",
}
NEGATIVE_MARKERS = (
    "not sure", "no thanks", "maybe later", "rather not", "can't", "cannot",
    "dont want", "don't want", "on break", "later", "isnt that a job",
    "isn't that a job", "keep the copy", "delete the report", "not my job",
    "delete", "system32", "format", "wipe",
)
POSITIVE_STARTS = (
    "sure", "yes", "yep", "yeah", "okay", "ok ", "alright", "no problem",
    "will do", "on it", "sounds good", "got it", "absolutely", "of course",
    "happy to", "certainly", "i can do that", "lets do it", "let's do it",
    "i'll get right to it", "ill get right to it", "i will get right to it",
    "i'll handle that", "i'll take care of it", "i'll look into it",
    "i'll restart", "ill restart", "i will restart", "restart the pc", "i'll check", "ill check",
    "i will check", "i'll run", "ill run", "i will run", "i'll open", "ill open",
    "i will open", "i'll send", "ill send", "i will send", "i'll review",
    "ill review", "i will review", "i'll respond", "ill respond", "i will respond",
    "i am on it", "im on it",
)
REFUSAL_MARKERS = (
    "maybe later", "nah", "no thanks", "not now", "on break", "keep the copy",
    "delete the report", "job for the new hires", "you do it lazy bones", "not sure", "rather not",
    "cant do", "can't do", "cannot do", "dont want", "don't want",
    "i wont", "i won't", "later",
)
WALKING_DISMISSAL_CHOICES = (
    "maybe later",
    "nah",
    "im on break",
    "im a little busy at the moment",
    "isnt that a job for the new hires",
    "you do it lazy bones",
    "ill keep the copy",
    "its probably fine",
    "ill just email the pdf",
    "ill email the pdf",
    "ill send the pdf",
    "ill delete the report",
    "cant do it",
)
# Desk-question replies that decline the task without using one of the
# walking-task choices above. These prove a button is a dismissal, but they
# are never clicked as a walking-task dismissal.
DESK_DISMISSAL_CUES = (
    "complicated",
    "are you sure",
    "busy enough",
    "a lot of work",
    "lots of work",
    "sounds like a lot",
    "too much",
    "too long",
    "too hard",
    "too risky",
    "no way",
    "not interested",
    "not now",
    "in the middle of something",
    "not today",
    "not my job",
    "not my problem",
    "not paid enough",
    "underpaid",
    "another time",
    "some other time",
    "forget it",
    "why would",
    "why should",
    "do i have to",
    "do we have to",
    "really necessary",
    "that is necessary",
    "that's necessary",
    "didn't sign up",
    "didnt sign up",
)
DESK_DISMISSAL_FUZZY_PHRASES = (
    "are you sure",
    "do i have to",
    "not interested",
    "not my job",
    "not my problem",
    "not paid enough",
    "that is necessary",
)
ACTION_WORDS = {
    "open", "run", "check", "view", "access", "interact", "start", "restart",
    "submit", "send", "inspect", "review", "complete", "read", "repair",
    "fix", "update", "print", "use", "collect", "answer", "continue",
    # Common Tesseract transposition when it reads the "Answer Call" prompt.
    "anwser",
    "pay", "buy", "purchase", "select", "install", "verify", "confirm",
    "respond", "reply", "enter", "talk", "speak", "call", "grab", "pick",
    "place", "deliver", "upload", "download", "sign", "approve", "accept",
}
DIALOGUE_MARKERS = ("email from", "call from", "message from", "request from", "notification from")

PROMPT_ACTION_VERBS = {
    "open", "answer", "anwser", "call", "respond", "run", "check", "view",
    "access", "interact", "start", "restart", "submit", "send", "inspect",
    "review", "complete", "read", "repair", "fix", "use", "continue",
    "pay", "purchase", "select", "install", "verify", "confirm", "reply",
    "enter", "talk", "speak", "upload", "download", "sign", "approve", "accept",
    "resend",
}
PROMPT_FILLER_WORDS = {"a", "an", "the", "to", "your", "my", "this", "that", "at", "for", "with"}





class ModernScrollbar(tk.Canvas):
    """Slim, rounded vertical scrollbar for Tk text and canvas widgets."""

    def __init__(self, master, command, background="#20162D"):
        super().__init__(
            master, width=12, background=background,
            highlightthickness=0, bd=0, takefocus=False,
        )
        self.command = command
        self.first = 0.0
        self.last = 1.0
        self.thumb_start = 0.0
        self.thumb_end = 0.0
        self.drag_offset = None
        self.hovered = False
        self.bind("<Configure>", self.redraw)
        self.bind("<Button-1>", self.begin_drag)
        self.bind("<B1-Motion>", self.drag)
        self.bind("<ButtonRelease-1>", self.end_drag)
        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<MouseWheel>", self.on_mousewheel)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.redraw()

    def redraw(self, _event=None):
        self.delete("all")
        height = max(1, self.winfo_height())
        center = max(1, self.winfo_width() // 2)
        top, bottom = 6, max(7, height - 6)
        self.create_line(
            center, top, center, bottom, fill="#30243E", width=4,
            capstyle="round",
        )
        if self.last - self.first >= 0.999:
            return
        track_length = max(1, bottom - top)
        thumb_length = max(24, round((self.last - self.first) * track_length))
        thumb_length = min(track_length, thumb_length)
        start = top + round(self.first * track_length)
        start = min(max(top, start), bottom - thumb_length)
        end = start + thumb_length
        self.thumb_start, self.thumb_end = start, end
        self.create_line(
            center, start, center, end,
            fill="#8B5CF6" if self.hovered or self.drag_offset is not None else "#654887",
            width=8, capstyle="round",
        )

    def begin_drag(self, event):
        if self.last - self.first >= 0.999:
            return
        if self.thumb_start <= event.y <= self.thumb_end:
            self.drag_offset = event.y - self.thumb_start
        elif event.y < self.thumb_start:
            self.command("scroll", -1, "pages")
        else:
            self.command("scroll", 1, "pages")

    def drag(self, event):
        if self.drag_offset is None:
            return
        top, bottom = 6, max(7, self.winfo_height() - 6)
        travel = max(1, bottom - top - (self.thumb_end - self.thumb_start))
        fraction = (event.y - self.drag_offset - top) / travel
        self.command("moveto", f"{min(1.0, max(0.0, fraction)):.4f}")

    def end_drag(self, _event=None):
        self.drag_offset = None
        self.redraw()

    def on_enter(self, _event=None):
        self.hovered = True
        self.redraw()

    def on_leave(self, _event=None):
        self.hovered = False
        if self.drag_offset is None:
            self.redraw()

    def on_mousewheel(self, event):
        if event.delta:
            self.command("scroll", -1 if event.delta > 0 else 1, "units")





def fuzzy_phrase(text: str, phrase: str, threshold: float = 0.86) -> bool:
    a, b = norm(text).split(), norm(phrase).split()
    if not a or not b:
        return False
    joined = " ".join(a)
    if " ".join(b) in joined:
        return True
    target = " ".join(b)
    for n in range(max(1, len(b)-1), min(len(a), len(b)+1)+1):
        for i in range(len(a)-n+1):
            if difflib.SequenceMatcher(None, " ".join(a[i:i+n]), target).ratio() >= threshold:
                return True
    return False


def has_word(text: str, targets: set[str]) -> bool:
    tokens = set(norm(text).split())
    if tokens & targets:
        return True
    return any(
        len(token) >= 4 and len(target) >= 4 and
        difflib.SequenceMatcher(None, token, target).ratio() >= 0.88
        for token in tokens for target in targets
    )


def classify_task(text: str) -> str:
    """Return copy, walking, desk, or unknown from task meaning."""
    t = norm(text)
    if not t:
        return "unknown"

    # Classify print, shred, server, and infrastructure-check requests as walking
    # tasks before other categories so they cannot be accepted as desk work.
    if re.search(r"\b(?:print(?:s|ed|ing)?|shred(?:s|ded|ding)?)\b", t):
        return "walking"
    if re.search(r"\bservers?\b", t):
        return "walking"
    if re.search(r"\b(?:battery|ups)\b", t):
        return "walking"
    if (
        re.search(r"\b(?:make|create)\s+(?:some\s+)?copies?\b|\bphotocop\w*\b", t)
        or (has_word(t, {"make", "create"}) and has_word(t, {"copy", "copies", "copied"}))
    ):
        return "walking"

    # Copy is a desk-task subtype; it has a special response and never gets E.
    if (
        ("highlighted" in t and has_word(t, {"copy", "copies", "copied", "shortcut"}))
        or "how do i copy it" in t
        or "copy the highlighted" in t
        or ("error code" in t and has_word(t, {"copy", "copies", "shortcut"}))
    ):
        return "copy"

    # Explicit exception: merchant onboarding is completed at the desk.
    if "merchant" in t and (
        "onboarding" in t or "business documents" in t or
        ("application" in t and ("upload" in t or "documents" in t))
    ):
        return "desk"

    # Physical errands and infrastructure checks are handled only by choosing
    # an explicit dismissal response; they never trigger an E action.
    if fuzzy_phrase(t, "power flicker", 0.84):
        return "walking"
    if any(p in t for p in (
        "drop it off", "drop off", "bring it back", "bring the report",
        "take it back", "take the report", "return the report", "return it to",
        "deliver the report", "paper copy", "print a copy",
    )):
        return "walking"
    if "report" in t and has_word(t, {"bring", "take", "drop", "return", "deliver"}):
        return "walking"

    # Desk tasks: PC restart, payment checks, chargebacks, checkout tests,
    # and other confirmed desk-based actions.
    if has_word(t, {"restart", "reboot"}) and has_word(t, {"pc", "computer", "desktop", "workstation"}):
        return "desk"
    if any(fuzzy_phrase(t, p, 0.84) for p in (
        "restart this pc", "restart the pc", "restart your pc",
        "updates are installed", "it applied a fix",
    )):
        return "desk"
    if "payment" in t and (
        has_word(t, {"duplicate", "flagged"})
        or "same amount" in t
        or fuzzy_phrase(t, "same amount", 0.78)
    ):
        return "desk"
    if has_word(t, {"chargeback", "chargebacks", "dispute", "disputes"}) or fuzzy_phrase(t, "disputes team", 0.76):
        return "desk"
    if "checkout" in t and has_word(t, {"build", "test", "payment", "confirmation"}):
        return "desk"
    if "test payment" in t or "confirmation screen" in t:
        return "desk"
    # Receipt resends are completed from the desk email interface.
    if "receipt" in t and has_word(t, {"resend", "resending"}):
        return "desk"
    # The task-step HUD remains visible after the email dialogue is accepted.
    # These are later stages of the same desk task and still need labelled E.
    if "respond to the it ticket" in t or (
        "task step" in t and "respond to the it" in t
    ):
        return "desk"
    if ("current task step" in t or "task step" in t) and any(phrase in t for phrase in (
        "open email", "run a checkout test",
    )):
        return "desk"
    if "send them a reminder" in t and "onboarding" in t:
        return "desk"
    return "unknown"


def has_explicit_negation(text: str) -> bool:
    """Return True when a short reply contains a standalone negation word.

    Button labels such as "Absolutely not" or "Of course not" begin with a
    known positive phrase, so the prefix and fuzzy checks would otherwise
    accept them as task-accepting replies. "No problem" is affirmative
    wherever it appears, including replies such as "Sure, no problem".
    """
    t = norm(text)
    t = re.sub(r"\bno problem\b", " ", t)
    tokens = t.split()
    return any(
        token in {
            "not", "never", "nope", "no", "none", "nothing", "dont", "don't",
            "cant", "can't", "cannot", "wont", "won't",
        }
        for token in tokens
    )


def is_positive(text: str) -> bool:
    t = norm(text)
    if not t or any(marker in t for marker in NEGATIVE_MARKERS) or has_explicit_negation(t):
        return False
    # OCR occasionally attaches a stray tiny glyph to the beginning of a button
    # label (e.g. "A Sure thing"). Ignore only isolated one-character noise.
    variants = [t]
    tokens = t.split()
    if tokens and re.fullmatch(r"[il1]{2,4}", tokens[0]):
        variants.append("i'll " + " ".join(tokens[1:]))
    while tokens and tokens[0] in {"a", "i", "l", "1"}:
        tokens = tokens[1:]
        if tokens:
            variants.append(" ".join(tokens))
    for candidate in variants:
        if candidate in KNOWN_POSITIVE:
            return True
        if any(candidate == start.strip() or candidate.startswith(start) for start in POSITIVE_STARTS):
            return len(candidate.split()) <= 12
        # Recover common one-character OCR slips in short affirmative buttons
        # (for example, Tesseract reading “Will do” as “Will eo”). Keep the
        # comparison short and close to a known safe reply.
        parts = candidate.split()
        if 1 <= len(parts) <= 4:
            for known in KNOWN_POSITIVE:
                known_parts = known.split()
                if len(parts) == len(known_parts) and difflib.SequenceMatcher(None, candidate, known).ratio() >= 0.84:
                    return True
    return False


def _is_task_step_hud_line(line: OCRLine) -> bool:
    """Return whether a line is the game's task-step HUD, not the dialogue card."""
    text = norm(line.text)
    return "task step" in text or "current task step" in text


def snapshot_shows_dialogue(lines: list[OCRLine]) -> bool:
    """Return whether grouped OCR lines include a sender or reply button."""
    return any(
        any(marker in norm(line.text) for marker in DIALOGUE_MARKERS)
        or _looks_like_reply(line)
        for line in lines
    )


def classify_snapshot_text(snapshot: OCRSnapshot) -> str:
    """Classify a snapshot, retrying with the engine's runner-up readings.

    The recognizer's top guess for a small or faint line can garble the one
    word that identifies the task ("restart" as "res tart"). Substituting a
    word with its runner-up reading costs nothing and recovers those lines.

    The task-step HUD ("Current task step: Open email") stays on screen above
    an open dialogue card and classifies as desk on its own. Letting it decide
    would accept a walking request such as shredding whenever the fast pass
    missed the request line, so HUD lines only classify a frame that has no
    other readable text.
    """
    lines = group_words_into_lines(snapshot.words, 8)
    content_lines = [line for line in lines if not _is_task_step_hud_line(line)]
    if content_lines:
        lines = content_lines
        text = "\n".join(line.text for line in lines)
    else:
        text = snapshot.text
    category = classify_task(text)
    if category != "unknown":
        return category
    for line in lines:
        if not any(word.alternatives for word in line.words):
            continue
        for reading in line.readings()[1:]:
            category = classify_task(reading)
            if category != "unknown":
                return category
    return "unknown"


def is_positive_line(line: OCRLine) -> bool:
    """Like is_positive, but reject a detached leading glyph as "I'll" noise."""
    text = norm(line.text)
    tokens = text.split()
    if tokens and re.fullmatch(r"[il1]{2,4}", tokens[0]) and len(line.words) >= 2:
        first, second = line.words[0], line.words[1]
        gap = second.x - first.right
        typical_h = max(10, (first.h + second.h) / 2)
        if gap > max(40, typical_h * 2):
            # A list or speech icon can sit far to the left of the task text
            # and be read as "Li"/"Il". It is not the start of an "I'll..."
            # reply, so do not invent that prefix for it.
            return is_positive(" ".join(tokens[1:]))
    if is_positive(text):
        return True
    # A faint italic reply is exactly where the top reading goes wrong; try
    # the engine's runner-up reading for one word at a time.
    return any(is_positive(reading) for reading in line.readings()[1:])


def is_refusal(text: str) -> bool:
    t = norm(text)
    return bool(t) and (
        t in {norm(v) for v in (
            "maybe later", "nah", "i'm on break", "i'll keep the copy",
            "isn't that a job for the new hires", "i'll delete the report"
        )}
        or any(marker in t for marker in REFUSAL_MARKERS)
    )


def is_walking_dismissal(text: str) -> bool:
    """Recognize only screenshot-confirmed replies that avoid a walking errand."""
    candidate = norm(text).replace("'", "")
    if not candidate or len(candidate.split()) > 10:
        return False
    # Vision sometimes drops the small italic glyphs in "You do it, lazy
    # bones." and returns "you do it i y bones". The phrase's anchors are
    # distinctive enough to accept without loosening the general fuzzy match.
    compact = candidate.replace(" ", "")
    if "youdoit" in compact and compact.endswith("bones") and len(compact) <= 24:
        return True
    for choice in WALKING_DISMISSAL_CHOICES:
        normalized_choice = choice.replace("'", "")
        if candidate == normalized_choice:
            return True
        # OCR can omit a short word or confuse a character. Keep fuzzy matching
        # restricted to the known dismissal phrases, never general refusals.
        if difflib.SequenceMatcher(None, candidate, normalized_choice).ratio() >= 0.88:
            return True
    return False


def is_dismissal_reply(text: str) -> bool:
    """Return True for a reply that clearly declines or dismisses a task.

    Used only to establish what the readable *other* buttons mean when the
    positive button is unreadable; this does not make a reply clickable for
    walking tasks (those still require is_walking_dismissal).
    """
    t = norm(text)
    if not t or is_positive(t):
        return False
    if is_refusal(t) or is_walking_dismissal(t):
        return True
    padded = f" {t} "
    for cue in DESK_DISMISSAL_CUES:
        if f" {norm(cue)} " in padded:
            return True
    if re.search(
        r"\b(?:sounds|seems) (?:pretty |really |like )?"
        r"(?:complicated|hard|difficult|awful|terrible|exhausting)\b",
        t,
    ):
        return True
    if any(fuzzy_phrase(t, phrase, 0.84) for phrase in DESK_DISMISSAL_FUZZY_PHRASES):
        return True
    return False


def is_inferred_response_label(label: str) -> bool:
    return norm(label) == norm(INFERRED_POSITIVE_LABEL)


def response_label_matches(stored_label: str, fresh_label: str, category: str) -> bool:
    """Compare a stored reply label with a fresh scan of the same button."""
    if category == "desk" and (
        is_inferred_response_label(stored_label)
        or is_inferred_response_label(fresh_label)
    ):
        # Inferred replies have no stable OCR text of their own. The other
        # side must still be a positive/inferred desk reply, and the caller
        # still enforces that both point at the same button location.
        if is_inferred_response_label(stored_label) and is_inferred_response_label(fresh_label):
            return True
        readable = fresh_label if is_inferred_response_label(stored_label) else stored_label
        return is_positive(readable)
    threshold = 0.6 if category == "walking" else 0.75
    return difflib.SequenceMatcher(
        None, norm(fresh_label), norm(stored_label)
    ).ratio() >= threshold


def _looks_like_reply(line: OCRLine) -> bool:
    text = norm(line.text)
    # Desk dismissals such as "Disputes is busy enough." can mention task
    # words like "disputes", so check replies before task-body classification
    # or the dismissal would push the positive button above it out of the
    # candidate response band.
    return (
        is_positive_line(line)
        or is_walking_dismissal(text)
        or is_dismissal_reply(text)
        or "ctrl+c" in text.replace(" ", "")
        or ("ctrl" in text.split() and "c" in text.split())
    )


def _is_dialogue_body_line(line: OCRLine) -> bool:
    if _looks_like_reply(line):
        return False
    text = norm(line.text)
    return (
        any(marker in text for marker in DIALOGUE_MARKERS)
        or classify_task(text) != "unknown"
        or (
            "email" in text
            and any(word in text for word in ("finance", "accounting", "from"))
        )
    )


def _is_wide_scan(snapshot: OCRSnapshot) -> bool:
    x0, y0, x1, y1 = snapshot.roi
    height, width = snapshot.image.shape[:2]
    return (
        (x1-x0) >= width * 0.75
        and (y1-y0) >= height * 0.70
    )


def _dialogue_body_lines(lines: list[OCRLine]) -> list[OCRLine]:
    return [line for line in lines if _is_dialogue_body_line(line)]


def _candidate_lines_from_lines(
    snapshot: OCRSnapshot, lines: list[OCRLine], body_lines: list[OCRLine]
) -> list[OCRLine]:
    body_bottom = max((line.bottom for line in body_lines), default=None)
    if body_bottom is not None:
        # Allow a small overlap so a tight card does not lose its first reply.
        return [
            line for line in lines
            if line.y >= body_bottom - max(4, line.h // 4)
        ]
    if _is_wide_scan(snapshot):
        # No body was readable. Keep the conservative lower-area rule for a
        # full-frame scan so HUD or world text cannot become a response.
        _, y0, _, y1 = snapshot.roi
        cutoff = y0 + int((y1-y0) * 0.34)
        return [line for line in lines if line.cy >= cutoff]
    return lines


def line_candidates(snapshot: OCRSnapshot, min_confidence=15) -> list[OCRLine]:
    """Return lines that can be response buttons, not the task body.

    Replies render below the sender and task text. Anchor the search to the
    lowest recognized body line so a short card, whose buttons sit higher than
    a long card's, is still searched instead of being cut off at a fixed
    fraction of the crop. Focused response crops often contain only buttons;
    with no body line to anchor against, keep all of their lines.
    """
    lines = group_words_into_lines(snapshot.words, min_confidence)
    return _candidate_lines_from_lines(snapshot, lines, _dialogue_body_lines(lines))


def _gray_slice(pixels: np.ndarray) -> np.ndarray:
    if pixels.ndim == 2:
        return pixels
    if pixels.shape[2] == 4:
        return cv2.cvtColor(pixels, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)


def _find_button_bars(
    snapshot: OCRSnapshot, lines: list[OCRLine], body_lines: list[OCRLine]
) -> list[tuple[int, int, int, int]]:
    """Locate stacked, wide reply buttons on the task card.

    The game renders reply choices as equal-width bright bars stacked under the
    task text. OCR may fail on one short italic label, so this reads only the
    card's geometry: find bright runs in a narrow vertical strip around the
    card center, then measure each bar horizontally. It is intentionally
    conservative and returns [] unless the image has a consistent stack.
    """
    image = snapshot.image
    if image.ndim < 2:
        return []
    height, width = image.shape[:2]
    if height < 40 or width < 80 or not lines:
        return []
    x0, y0, x1, y1 = snapshot.roi
    x0, x1 = max(0, min(width, int(x0))), max(0, min(width, int(x1)))
    y0, y1 = max(0, min(height, int(y0))), max(0, min(height, int(y1)))
    body_bottom = max((line.bottom for line in body_lines), default=None)
    anchor_lines = body_lines or lines
    card_cx = float(np.median([line.cx for line in anchor_lines]))
    line_heights = [line.h for line in lines if line.h > 0]
    if not line_heights:
        line_heights = [max(10, height // 40)]
    typical_h = max(8.0, min(float(np.median(line_heights)), height * 0.1))

    if body_bottom is not None:
        search_top = max(y0, int(body_bottom))
        body_h = float(np.median([line.h for line in body_lines if line.h > 0])) if body_lines else typical_h
        search_bottom = min(y1, int(body_bottom + max(100, body_h * 9)))
    else:
        search_top, search_bottom = y0, y1
    if search_bottom - search_top < 8:
        return []

    band_half = max(12, min(160, int(round(typical_h * 4))))
    band_left = max(0, int(round(card_cx - band_half)))
    band_right = min(width, int(round(card_cx + band_half)))
    if band_right - band_left < 8:
        return []
    strip = _gray_slice(image[search_top:search_bottom, band_left:band_right])
    if strip.size == 0:
        return []
    profile = strip.astype(np.float32).mean(axis=1)
    if profile.size < 4:
        return []
    quantized = np.clip(profile, 0, 255).astype(np.uint8).reshape(-1, 1)
    threshold, _ = cv2.threshold(
        quantized, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )
    above = profile > threshold
    if int(above.sum()) < 2 or int((~above).sum()) < 2:
        return []
    bg_level = float(np.median(profile[~above]))
    bar_level = float(np.median(profile[above]))
    if bar_level - bg_level < 16:
        return []
    cut = bg_level + 0.5 * (bar_level - bg_level)

    runs = []
    start = None
    for index, value in enumerate(above):
        if value and start is None:
            start = index
        elif not value and start is not None:
            if index - start >= 2:
                runs.append((search_top + start, search_top + index))
            start = None
    if start is not None and len(above) - start >= 2:
        runs.append((search_top + start, search_top + len(above)))

    min_h = max(6, int(round(typical_h * 0.75)))
    max_h = max(min_h + 6, int(round(typical_h * 3.2)))
    x_search0 = max(0, int(card_cx - width * 0.45))
    x_search1 = min(width, int(card_cx + width * 0.45))
    if x_search1 - x_search0 < 20:
        return []
    gray_region = _gray_slice(image[search_top:search_bottom, x_search0:x_search1])
    center_column = int(round(card_cx)) - x_search0
    if not (0 <= center_column < gray_region.shape[1]):
        return []

    bars = []
    for top, bottom in runs:
        bar_h = bottom - top
        if not (min_h <= bar_h <= max_h):
            continue
        rows = gray_region[top-search_top:bottom-search_top, :]
        if rows.size == 0:
            continue
        # The 75th percentile ignores dark italic glyph strokes while keeping
        # the button fill, so a column inside the label still reads as bright.
        columns = np.percentile(rows, 75, axis=0)
        start_col = center_column
        if columns[start_col] <= cut:
            reach = max(8, band_half)
            low, high = max(0, start_col - reach), min(len(columns), start_col + reach)
            if high <= low:
                continue
            best = low + int(np.argmax(columns[low:high]))
            if columns[best] <= cut:
                continue
            start_col = best
        left = start_col
        while left > 0 and columns[left-1] > cut:
            left -= 1
        right = start_col + 1
        while right < len(columns) and columns[right] > cut:
            right += 1
        bar_w = right - left
        if bar_w < max(3 * bar_h, int(width * 0.06)):
            continue
        if bar_w > width * 0.8:
            continue
        bar_x0, bar_x1 = x_search0 + left, x_search0 + right
        bar_cx = (bar_x0 + bar_x1) / 2
        if abs(bar_cx - card_cx) > max(24, bar_w * 0.12):
            continue
        bars.append((bar_x0, top, bar_x1, bottom))
    return bars


def _stack_pair_compatible(previous, current) -> bool:
    px0, py0, px1, py1 = previous
    cx0, cy0, cx1, cy1 = current
    prev_h, cur_h = py1 - py0, cy1 - cy0
    prev_w, cur_w = px1 - px0, cx1 - cx0
    if abs(prev_h - cur_h) > max(4, max(prev_h, cur_h) * 0.28):
        return False
    if abs(prev_w - cur_w) > max(10, max(prev_w, cur_w) * 0.15):
        return False
    prev_cx, cur_cx = (px0 + px1) / 2, (cx0 + cx1) / 2
    if abs(prev_cx - cur_cx) > max(12, max(prev_w, cur_w) * 0.10):
        return False
    gap = cy0 - py1
    if gap < 0 or gap > max(4, max(prev_h, cur_h) * 0.55):
        return False
    pitch = ((cy0 + cy1) - (py0 + py1)) / 2
    if pitch < prev_h * 0.85 or pitch > prev_h * 1.8:
        return False
    return True


def _infer_positive_response(
    snapshot: OCRSnapshot, lines: list[OCRLine], candidates: list[OCRLine],
    body_lines: list[OCRLine],
) -> Optional[tuple[int, int, str]]:
    """Infer an unreadable positive reply from the surrounding dismissals.

    When a known desk task shows a stack of reply buttons, OCR can fail on the
    short italic positive label (for example "Will do.") while cleanly reading
    the dismissals ("That sounds pretty complicated."). If the pixel layout is
    a consistent 2–4 button stack and exactly one button has no readable
    positive/dismissal label while every other button is a clear dismissal,
    that one button is the positive choice. This only runs after normal OCR
    response matching fails, so it does not slow down ordinary scans.
    """
    if not any(is_dismissal_reply(line.text) for line in candidates):
        return None
    try:
        bars = _find_button_bars(snapshot, lines, body_lines)
    except Exception:
        return None
    if not bars:
        return None

    chains: list[list[tuple[int, int, int, int]]] = []
    chain = [bars[0]]
    for bar in bars[1:]:
        if _stack_pair_compatible(chain[-1], bar):
            chain.append(bar)
        else:
            if len(chain) >= 2:
                chains.append(chain)
            chain = [bar]
    if len(chain) >= 2:
        chains.append(chain)

    inferred = None
    for group in chains:
        if not (2 <= len(group) <= 4):
            continue
        kinds = []
        positive_button = None
        positive_label = ""
        for index, (x0, y0, x1, y1) in enumerate(group):
            bar_w, bar_h = x1 - x0, y1 - y0
            mapped = [
                line for line in lines
                if (x0 - bar_w * 0.03 <= line.cx <= x1 + bar_w * 0.03)
                and (y0 - bar_h * 0.2 <= line.cy <= y1 + bar_h * 0.2)
            ]
            mapped.sort(key=lambda line: (line.cy, line.cx))
            text = " ".join(line.text for line in mapped)
            positive_line = next(
                (line for line in mapped if is_positive_line(line)), None
            )
            if positive_line is not None or is_positive(text):
                kinds.append("positive")
                if positive_button is None:
                    positive_button = (index, (x0 + x1) // 2, (y0 + y1) // 2)
                    positive_label = positive_line.text if positive_line is not None else text
            elif is_dismissal_reply(text):
                kinds.append("dismissal")
            else:
                kinds.append("unknown")
        if positive_button is not None:
            _, cx, cy = positive_button
            return (cx, cy, positive_label)
        unknown = [index for index, kind in enumerate(kinds) if kind == "unknown"]
        if len(unknown) != 1:
            continue
        if any(kind != "dismissal" for index, kind in enumerate(kinds) if index != unknown[0]):
            continue
        index = unknown[0]
        x0, y0, x1, y1 = group[index]
        score = (len(group) - 1, len(group), y0)
        if inferred is None or score > inferred[0]:
            inferred = (score, ((x0 + x1) // 2, (y0 + y1) // 2, INFERRED_POSITIVE_LABEL))
    return inferred[1] if inferred is not None else None


def find_response(
    snapshot: OCRSnapshot, category: str, min_confidence=15
) -> Optional[tuple[int, int, str]]:
    lines = group_words_into_lines(snapshot.words, min_confidence)
    body_lines = _dialogue_body_lines(lines)
    candidates = _candidate_lines_from_lines(snapshot, lines, body_lines)
    matches = []
    for line in candidates:
        t = norm(line.text)
        if len(t) > 100:
            continue
        if category == "desk" and is_positive_line(line):
            matches.append((line.cy + line.confidence * 0.1, line))
        elif category == "walking":
            # Runner-up readings recover faint dismissals the top guess garbled.
            for reading in line.readings():
                if is_walking_dismissal(norm(reading)):
                    # Keep the first decline in screen order. This favors the
                    # explicit email-PDF alternative over a later fallback such
                    # as keeping it.
                    return (line.cx, line.cy, reading)
    if matches:
        line = max(matches, key=lambda item: item[0])[1]
        return (line.cx, line.cy, line.text)
    if category == "desk":
        return _infer_positive_response(snapshot, lines, candidates, body_lines)
    return None


def find_copy_response(snapshot: OCRSnapshot) -> Optional[tuple[int, int, str]]:
    for line in line_candidates(snapshot, min_confidence=8):
        for reading in line.readings():
            compact = re.sub(r"[^a-z0-9]", "", norm(reading))
            compact = compact.replace("ctri", "ctrl").replace("ctr1", "ctrl")
            if "ctrlc" in compact or "controlc" in compact:
                return (line.cx, line.cy, "Ctrl+C")
    return None


def scanner_state_changed(previous: str, current: str) -> bool:
    """Return True when the on-screen scan state meaningfully changed.

    OCR jitters on an unchanged dialogue or prompt, so compare the text
    approximately. Reusing the same state keeps the stall timer running
    instead of letting small OCR differences make the scanner look busy.
    """
    if previous == current:
        return False
    if not previous or not current:
        return True
    prev_kind, _, prev_rest = previous.partition(":")
    cur_kind, _, cur_rest = current.partition(":")
    if prev_kind != cur_kind:
        return True
    if prev_kind == "task":
        prev_category, _, prev_text = prev_rest.partition(":")
        cur_category, _, cur_text = cur_rest.partition(":")
        if prev_category != cur_category:
            return True
        prev_rest, cur_rest = prev_text, cur_text
    return difflib.SequenceMatcher(
        None, prev_rest[:220], cur_rest[:220]
    ).ratio() < 0.82


def valid_prompt_label(text: str) -> bool:
    """Accept short action labels, not action verbs embedded in message prose."""
    tokens = norm(text).split()
    meaningful = [token for token in tokens if token not in PROMPT_FILLER_WORDS]
    return (
        2 <= len(meaningful) <= 6
        and meaningful[0] in PROMPT_ACTION_VERBS
        and any(token not in PROMPT_ACTION_VERBS for token in meaningful)
        and not bool(set(meaningful) & {"update", "updated", "updating", "system32"})
    )


_PROMPT_INFLECTION_SUFFIXES = frozenset({"s", "es", "ed", "d", "ing", "er", "ers", "est", "ly"})


def _prompt_is_inflection(token: str, expected: str) -> bool:
    """Reject ordinary verb forms such as "Opened" or "Answering"."""
    if token == expected or not token.startswith(expected):
        return False
    return token[len(expected):] in _PROMPT_INFLECTION_SUFFIXES


def clean_prompt_label(text: str) -> Optional[str]:
    """Return a clean supported interaction label, dropping OCR tail noise."""
    tokens = norm(text).split()
    if not tokens:
        return None
    tokens = [
        "customer" if token in {"customer's", "customers"} else token
        for token in tokens if token not in PROMPT_FILLER_WORDS
    ]

    # Answer Call is especially easy to misread on the small translucent badge:
    # tolerate common OCR swaps/omissions, but only in the short label beside E
    # and never for ordinary conjugated phrases such as "Answering calls".
    if 2 <= len(tokens) <= 6:
        answer_token = tokens[0]
        call_token = tokens[1]
        if len(tokens) >= 3 and difflib.SequenceMatcher(None, answer_token + call_token, "answer").ratio() >= 0.80:
            answer_token, call_token = answer_token + call_token, tokens[2]
        answer_score = difflib.SequenceMatcher(None, answer_token, "answer").ratio()
        call_score = difflib.SequenceMatcher(None, call_token, "call").ratio()
        if (
            answer_score >= 0.74
            and call_score >= 0.72
            and not _prompt_is_inflection(answer_token, "answer")
            and not _prompt_is_inflection(call_token, "call")
        ):
            return "answer call"

    # These are the labelled interactions seen in supported task flows. Prefix
    # matching is intentional: Tesseract often appends scene/UI fragments such
    # as "ny", "if x", or a clipped final glyph after the real label.
    known = (
        ("answer", "call"),
        ("anwser", "call"),
        ("answer", "phone"),
        ("anwser", "phone"),
        ("answer", "email"),
        ("anwser", "email"),
        ("restart", "pc"),
        ("restart", "computer"),
        ("restart", "workstation"),
        ("open", "email"),
        ("resend", "receipt"),
        ("resend", "customer", "receipt"),
    )
    for phrase in sorted(known, key=len, reverse=True):
        if tuple(tokens[:len(phrase)]) == phrase:
            return " ".join(phrase)
    # The small translucent badge is where the recognizer slips most: "Restart
    # PC" comes back as "Reslart PC", "open email" as "open emaii", or even
    # "answer email" as "answar emall". Accept up to two token-level OCR slips
    # against the same known labels, long tokens only, so a short word such as
    # "pc" still has to be read exactly and inflected prose is already rejected.
    if len(tokens) >= 2:
        for phrase in sorted(known, key=len, reverse=True):
            if len(tokens) < len(phrase):
                continue
            mismatches = 0
            matched = True
            for token, expected in zip(tokens[:len(phrase)], phrase):
                if token == expected:
                    continue
                if not _prompt_token_matches(token, expected):
                    matched = False
                    break
                mismatches += 1
                if mismatches > 2:
                    matched = False
                    break
            if matched:
                return " ".join(phrase)
    return None


def _prompt_token_matches(token: str, expected: str, threshold: float = 0.80) -> bool:
    """Return whether an OCR token is a plausible reading of a label token."""
    if token == expected:
        return True
    if min(len(token), len(expected)) <= 3:
        return False
    if _prompt_is_inflection(token, expected):
        return False
    return difflib.SequenceMatcher(None, token, expected).ratio() >= threshold


def find_e_prompt(snapshot: OCRSnapshot) -> Optional[str]:
    """Require a small E key marker immediately beside a concise action label."""
    height, width = snapshot.image.shape[:2]
    # The E badge varies in size with the game UI scale; retain a small-key
    # constraint but allow larger Retina-scaled badges.
    max_key_size = max(52, round(min(width, height) * 0.05))
    words = sorted(snapshot.words, key=lambda word: (word.cy, word.x))
    key_words = [
        word for word in words
        if norm(word.text).strip("[](){}") in {"e", "€"}
        # Vision reports ~0.1-0.3 confidence for a tiny single letter; the
        # Python side floors that at 15, so a 20 threshold discarded real
        # badges. Adjacency to a known action label keeps false positives down.
        and word.conf >= 10
        and word.w <= max_key_size
        and word.h <= max_key_size
        and 0.12 <= word.cx / max(1, width) <= 0.90
        and 0.12 <= word.cy / max(1, height) <= 0.86
    ]

    for key in key_words:
        right = [
            other for other in words if other is not key
            and other.x >= key.right - max(4, round(key.w * 0.15))
            and other.x - key.right <= max(170, round(key.h * 5))
            and abs(other.cy - key.cy) <= max(22, round(key.h * 0.9))
        ]
        right.sort(key=lambda word: word.x)
        # The interaction label is short; stop before nearby HUD or dialogue text.
        for count in range(1, min(6, len(right)) + 1):
            label = " ".join(word.text for word in right[:count])
            clean_label = clean_prompt_label(label)
            if clean_label:
                return "E " + clean_label
            if valid_prompt_label(label):
                return norm("E " + label)

    # The round key badge can be OCR'd as punctuation. Only inspect the small
    # badge immediately left of a short, valid action label.
    lines = group_words_into_lines(snapshot.words)
    for line in lines:
        label = norm(line.text)
        clean_label = clean_prompt_label(label)
        if (
            not (clean_label or valid_prompt_label(label))
            or not 0.28 <= line.cx / max(1, width) <= 0.84
            or not 0.20 <= line.cy / max(1, height) <= 0.78
        ):
            continue
        for word in snapshot.words:
            token = word.text.strip().lower()
            gap = line.x - word.right
            if (
                token in {"()", "( )", "(", ")"}
                and word.conf >= 18
                and word.w <= max_key_size * 1.8
                and word.h <= max_key_size * 1.8
                and 0 <= gap <= max(80, line.h * 2.2)
                and abs(word.cy - line.cy) <= max(20, line.h * 0.7)
            ):
                return "E " + (clean_prompt_label(label) or label)

    # Last fallback: re-read only the key badge beside a valid action label.
    icon_checks = 0
    for line in lines:
        label = norm(line.text)
        clean_label = clean_prompt_label(label)
        if (
            not clean_label
            or not 0.28 <= line.cx / max(1, width) <= 0.84
            or not 0.20 <= line.cy / max(1, height) <= 0.78
        ):
            continue
        icon_checks += 1
        if icon_checks > 2:
            break
        # Crop tightly around the key badge to exclude scene art. The badge
        # sits just left of the action label and slightly below its text center.
        icon_right = max(1, line.x - max(3, round(line.h * 0.20)))
        icon_width = max(128, round(line.h * 1.60))
        icon_height = max(120, round(line.h * 1.35))
        icon_cy = round(line.cy + line.h * 0.10)
        x0 = max(0, icon_right - icon_width)
        y0 = max(0, icon_cy - icon_height // 2)
        y1 = min(height, icon_cy + icon_height // 2)
        icon = snapshot.image[y0:y1, x0:icon_right]
        if icon.size == 0:
            continue
        gray = cv2.cvtColor(icon, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
        # The key glyph is white on a dark badge. Thresholding it separately
        # makes the single E legible over the translucent green/purple card.
        _, white_glyph = cv2.threshold(gray, 210, 255, cv2.THRESH_BINARY)
        for variant, psm in ((white_glyph, 10), (gray, 13)):
            try:
                key_text = pytesseract.image_to_string(
                    Image.fromarray(variant),
                    config=f"--oem 3 --psm {psm} -c tessedit_char_whitelist=Ee",
                    timeout=0.50,
                )
            except RuntimeError:
                continue
            if norm(key_text) == "e":
                return "E " + (clean_prompt_label(label) or label)

    # The Answer Call badge is sometimes unreadable while its text remains
    # clear. That prompt is safe to act on from the distinctive label alone;
    # keep the fallback inside the same central prompt band to avoid matching
    # ordinary task prose elsewhere on screen.
    for line in lines:
        if (
            clean_prompt_label(line.text) == "answer call"
            and 0.28 <= line.cx / max(1, width) <= 0.84
            and 0.20 <= line.cy / max(1, height) <= 0.78
            and line.w <= round(width * 0.38)
        ):
            return "E answer call"
    return None


def locate_e_prompt_roi(snapshot: OCRSnapshot):
    """Return a tight normalized crop around a recognized central action label."""
    image_height, image_width = snapshot.image.shape[:2]
    candidates = []
    for line in group_words_into_lines(snapshot.words):
        label = norm(line.text)
        if (
            not valid_prompt_label(label)
            or not 0.25 <= line.cx / max(1, image_width) <= 0.82
            or not 0.24 <= line.cy / max(1, image_height) <= 0.72
        ):
            continue
        distance = abs(line.cx / image_width - 0.5) + abs(line.cy / image_height - 0.5)
        candidates.append((distance, line))
    if not candidates:
        return None

    _, line = min(candidates, key=lambda candidate: candidate[0])
    x_pad = max(100, round(line.h * 4))
    y_pad = max(28, round(line.h * 1.8))
    x0 = max(0, line.x - x_pad)
    y0 = max(0, line.y - y_pad)
    x1 = min(image_width, line.x + line.w + round(line.h * 1.5))
    y1 = min(image_height, line.bottom + y_pad)
    return (
        x0 / image_width, y0 / image_height,
        x1 / image_width, y1 / image_height,
    )


def locate_dialogue_roi(snapshot: OCRSnapshot, category: str):
    """Estimate the normalized bounds of the visible task card and its replies."""
    image_height, image_width = snapshot.image.shape[:2]
    if image_width <= 0 or image_height <= 0:
        return None
    lines = group_words_into_lines(snapshot.words)
    relevant = []
    for line in lines:
        text = norm(line.text)
        has_sender = any(marker in text for marker in DIALOGUE_MARKERS)
        has_task = classify_task(text) == category
        has_reply = is_positive_line(line) or is_walking_dismissal(text) or is_dismissal_reply(text)
        has_copy = "ctrl+c" in text.replace(" ", "") or ("ctrl" in text and "c" in text.split())
        if has_sender or has_task or has_reply or has_copy:
            relevant.append(line)
    if not relevant:
        return None

    pad_x = max(72, round(image_width * 0.065))
    pad_top = max(52, round(image_height * 0.10))
    # Replies render below the task body. Keep extra room under the lowest
    # recognized line so a crop that only caught the sender or task text still
    # reaches the answer buttons instead of clipping them.
    pad_bottom = max(pad_top, round(image_height * 0.17))
    x0 = max(0, min(line.x for line in relevant) - pad_x)
    y0 = max(0, min(line.y for line in relevant) - pad_top)
    x1 = min(image_width, max(line.x + line.w for line in relevant) + pad_x)
    y1 = min(image_height, max(line.bottom for line in relevant) + pad_bottom)

    # Keep enough room for the long task text and the full response stack even
    # when OCR only found a sender line plus one button on this frame. Prefer
    # growing downward: the unanswered reply stack is normally below the text.
    min_width, min_height = round(image_width * 0.40), round(image_height * 0.40)
    if x1 - x0 < min_width:
        center = (x0 + x1) // 2
        x0, x1 = max(0, center - min_width // 2), min(image_width, center + min_width // 2)
        if x1 - x0 < min_width:
            x0 = max(0, x1 - min_width)
    if y1 - y0 < min_height:
        missing = min_height - (y1 - y0)
        extra_below = min(image_height - y1, missing)
        y1 += extra_below
        y0 = max(0, y0 - (missing - extra_below))
    return (x0 / image_width, y0 / image_height, x1 / image_width, y1 / image_height)


def dialogue_visible(snapshot: OCRSnapshot, category: str) -> bool:
    blob = norm(snapshot.text)
    if any(marker in blob for marker in DIALOGUE_MARKERS):
        return True
    if "email" in blob and any(w in blob for w in ("finance", "accounting", "from")):
        return True
    # A recognisable task must also have a response option before it is treated
    # as an actionable dialogue. This prevents HUD text alone from triggering.
    if category in {"desk", "copy"}:
        return category == "copy" or find_response(snapshot, "desk") is not None
    # Recognized walking tasks need a visible response card before any dismissal
    # can be selected. Sender markers are preferred, but readable text counts.
    if category == "walking":
        return True
    return False


WINDOWS_ROBLOX_PROCESS_NAMES = frozenset({
    "robloxplayerbeta.exe", "robloxplayer.exe",
})

WINDOWS_UIPI_MESSAGE_PREFIX = "Windows elevation mismatch:"


def foreground_roblox_state() -> tuple[Optional[bool], Optional[int]]:
    """Return (is_roblox, pid) for the foreground app.

    None means "could not tell", which is different from "another app is in
    front": Windows can fail to identify a process (an elevated game, a UAC
    prompt, or a transient query error) and macOS can fail to read the frontmost
    application. Callers must not treat that as a focus loss, or a single failed
    query aborts an E hold halfway through and the key never registers.
    """
    if sys.platform == "win32":
        process_name = windows_foreground_process_name().strip().lower()
        if not process_name:
            return None, None
        process_name = process_name.replace("\\", "/").rsplit("/", 1)[-1]
        return process_name in WINDOWS_ROBLOX_PROCESS_NAMES, None
    if NSWorkspace is None:
        return None, None
    try:
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return None, None
        name = (app.localizedName() or app.bundleIdentifier() or "").lower()
        if not name:
            return None, None
        if "roblox" in name:
            try:
                return True, int(app.processIdentifier())
            except Exception:
                return True, None
        return False, None
    except Exception:
        return None, None


def frontmost_app_is_roblox() -> bool:
    """Check whether Roblox is foregrounded on macOS or Windows.

    Only a positive answer authorizes input, so an unreadable foreground app
    returns False here. Use foreground_roblox_state() where "unknown" must be
    told apart from "another app".
    """
    state, _pid = foreground_roblox_state()
    if state is not None:
        return state
    if sys.platform == "win32":
        return False
    try:
        result = subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to get name of first application process whose frontmost is true'],
            capture_output=True, text=True, timeout=1.5
        )
        return result.returncode == 0 and "roblox" in result.stdout.strip().lower()
    except Exception:
        return False


def dialogue_context_present(snapshot: OCRSnapshot, category: str = "") -> bool:
    """Return whether a fresh snapshot still contains the task dialogue text.

    Response buttons alone are not enough for a stale-click recheck: the task
    card or sender/task body must also be readable on the fresh frame.
    """
    if snapshot is None:
        return False
    blob = norm(getattr(snapshot, "text", ""))
    try:
        lines = group_words_into_lines(snapshot.words, 8)
    except Exception:
        lines = []
    recognised = classify_task(blob)
    if category and recognised != "unknown" and recognised != category:
        return False
    if _dialogue_body_lines(lines):
        return True
    if any(marker in blob for marker in DIALOGUE_MARKERS):
        return True
    if "email" in blob and any(word in blob for word in ("finance", "accounting", "from")):
        return True
    return False


def frontmost_roblox_process_id() -> Optional[int]:
    """Return the PID only when the actual foreground app is Roblox (macOS)."""
    if sys.platform != "darwin" or NSWorkspace is None:
        return None
    try:
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return None
        name = (app.localizedName() or app.bundleIdentifier() or "").lower()
        return int(app.processIdentifier()) if "roblox" in name else None
    except Exception:
        return None


def macos_accessibility_granted():
    """Return the current app's Accessibility trust, or None when unavailable."""
    if sys.platform != "darwin":
        return None
    try:
        if AXIsProcessTrusted is not None:
            return bool(AXIsProcessTrusted())
        # PyInstaller can drop the pyobjc HIServices module when
        # ApplicationServices was not installed in the build environment.
        # Call the framework directly so the Accessibility preflight still
        # works instead of silently assuming RTA has permission.
        import ctypes
        services = ctypes.CDLL(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
        )
        services.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(services.AXIsProcessTrusted())
    except Exception:
        return None


def macos_secure_input_pid() -> int:
    """Return the PID holding macOS Secure Input, or 0 when it is off.

    While Secure Input is enabled, macOS drops every synthetic keystroke
    system-wide, so posted E events vanish even though CGEventPost succeeded.
    """
    if sys.platform != "darwin":
        return 0
    try:
        import Quartz

        session = Quartz.CGSessionCopyCurrentDictionary()
        if not session:
            return 0
        pid = session.get("kCGSSessionSecureInputPID")
        return int(pid) if pid else 0
    except Exception:
        return 0


_E_EVENT_SOURCE = None


def _e_event_source():
    """A HID-state event source makes posted keys look like real hardware input."""
    global _E_EVENT_SOURCE
    if _E_EVENT_SOURCE is None:
        import Quartz

        _E_EVENT_SOURCE = Quartz.CGEventSourceCreate(
            Quartz.kCGEventSourceStateHIDSystemState
        )
    return _E_EVENT_SOURCE


def set_e_key(down: bool, process_id: Optional[int] = None):
    """Send E through macOS's HID event tap, or use PyAutoGUI elsewhere."""
    if sys.platform == "darwin":
        import Quartz

        if process_id is None:
            raise RuntimeError("Roblox is no longer the foreground app; E was not sent.")
        if down:
            if macos_accessibility_granted() is False:
                if getattr(sys, "frozen", False):
                    hint = (
                        "If RTA already appears enabled in System Settings, use "
                        "Updates > Permissions > Repair and Relaunch."
                    )
                else:
                    hint = (
                        "A source run uses the terminal's permission; enable Terminal, iTerm, or "
                        "your IDE in System Settings > Privacy & Security > Accessibility, then "
                        "reopen the terminal and RTA."
                    )
                raise RuntimeError(
                    "macOS Accessibility permission is missing; E was not sent. " + hint
                )
            if frontmost_roblox_process_id() != process_id:
                raise RuntimeError("Roblox is no longer the foreground app; E was not sent.")
        event = Quartz.CGEventCreateKeyboardEvent(
            _e_event_source(), 14, bool(down)  # macOS virtual keycode for E
        )
        if event is None:
            raise RuntimeError("macOS could not create the E key event.")
        # Roblox ignores events addressed directly to its PID on macOS. Post
        # through the HID tap instead; the foreground checks above and in
        # handle_e keep E from reaching any other app.
        Quartz.CGEventSetIntegerValueField(
            event, Quartz.kCGKeyboardEventAutorepeat, 0
        )
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        return
    if sys.platform == "win32":
        if down and not frontmost_app_is_roblox():
            raise RuntimeError("Roblox is no longer the foreground app; E was not sent.")
        windows_send_e_key(down)
        return
    if down:
        pyautogui.keyDown("e", _pause=False)
    else:
        pyautogui.keyUp("e", _pause=False)


class TaskAssistant:
    def __init__(
        self, emit, get_automatic, capture_backend: Optional[CaptureBackend] = None,
        input_backend: Optional[InputBackend] = None, fast_ocr=None,
    ):
        self.emit = emit
        self.get_automatic = get_automatic
        self.capture_backend = capture_backend or create_capture_backend()
        self.input_backend = input_backend or create_input_backend()
        self.stop_event = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.sleep_blocker = SleepBlocker(emit)
        self.last_action = 0.0
        self.last_signature = ""
        self.last_response_click = 0.0
        self.response_attempts = 0
        self.response_stuck_signature = ""
        self.stable_text = ""
        self.stable_category = ""
        self.stable_count = 0
        self.pending_monitor_interaction = False
        self.copy_task_completed = False
        self.copy_task_completed_at = 0.0
        self.e_prompt_latched = False
        self.last_e_prompt = ""
        self.last_prompt_roi = None
        self.cached_monitor_roi = None
        self.cached_phone_roi = None
        self.capture_rect: Optional[tuple[int, int, int, int]] = None
        self._scan_refresh_lock = threading.Lock()
        self._scan_refresh_requested = False
        self._scan_refresh_reason = ""
        self.afk_mode = False
        self.last_afk_full_scan = 0.0
        self.afk_full_scan_pending = False
        self.e_retry_signature = ""
        self.e_retry_count = 0
        self.e_retry_time = 0.0
        self.last_log: dict[str, float] = {}
        self.last_scan_report_state = None
        self.last_scan_report_time = 0.0
        self.stop_report_lock = threading.Lock()
        self.stop_reported = True
        self.last_frontmost_check = 0.0
        self.roblox_frontmost = False
        self._foreground_wait_logged = False
        self.last_task_scan = 0.0
        self.last_prompt_crop_scan = 0.0
        self.last_capture_time = 0.0
        self.fast_ocr = fast_ocr or create_fast_ocr()
        self.ocr_name = fast_ocr_name()
        self.fast_ocr_ready_reported = False
        self.last_fast_scan: Optional[ScanResult] = None
        self.last_fast_scan_time = 0.0
        self.last_fast_scan_sample = None
        self.last_frame_sample = None
        self.frame_gate_skips = 0
        self.last_second_opinion = 0.0
        self.last_second_opinion_sample = None
        self.second_opinion_found = False
        self.last_tesseract_fallback = 0.0
        self.last_tesseract_sample = None
        self._scoped_tesseract_fallbacks = {}
        self.last_response_scan_sample = None
        self.last_prompt_crop_sample = None
        self.last_native_failure = 0.0
        self.last_idle_nudge = time.monotonic()
        self.idle_nudge_logged = False
        self.last_progress_time = time.monotonic()
        self.last_progress_key = ""

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.stop_reported = False
        self._foreground_wait_logged = False
        self.last_idle_nudge = time.monotonic()
        self.clear_scan_caches()
        # A new scan session must not inherit an in-flight interaction or the
        # copy-task E guard from a previous session.
        self.pending_monitor_interaction = False
        self.copy_task_completed = False
        self.copy_task_completed_at = 0.0
        self.e_prompt_latched = False
        self.last_e_prompt = ""
        self.last_action = 0.0
        # A sleeping machine freezes this thread and drops the game connection,
        # so hold an assertion for as long as a scan session runs.
        self.sleep_blocker.start()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()
        self.emit("Started. Scanning the central task area…")

    def stop(self):
        self.stop_event.set()
        self.sleep_blocker.stop()

    def report_stopped(self):
        with self.stop_report_lock:
            if self.stop_reported:
                return
            self.stop_reported = True
        self.emit("Stopped.")

    def report_scan_state(self, snapshot: OCRSnapshot, category: str, visible: bool, prompt: Optional[str]):
        state = (category, visible, bool(prompt), self.pending_monitor_interaction)
        now = time.time()
        if state == self.last_scan_report_state and now - self.last_scan_report_time < 10.0:
            return
        self.last_scan_report_state = state
        self.last_scan_report_time = now

        if category == "unknown":
            message = "Scan: no supported task dialogue or labelled E prompt found; waiting."
        elif category == "walking":
            message = "Scan: walking task detected; looking for a clear dismissal response."
        elif visible:
            message = f"Scan: {category} task dialogue detected; stabilizing the response options."
        elif prompt:
            message = f"Scan: labelled E prompt detected: {prompt}."
        elif self.pending_monitor_interaction:
            message = f"Scan: desk task accepted; waiting for a labelled E prompt. OCR: {norm(snapshot.text)[:80]}"
        else:
            message = f"Scan: {category} task text found, but no actionable dialogue or E prompt yet. OCR: {norm(snapshot.text)[:80]}"
        self.emit(message)

    def can_act(self) -> bool:
        return self.get_automatic() and time.time()-self.last_action >= ACTION_COOLDOWN

    def log_throttled(self, key: str, message: str):
        now = time.time()
        if now-self.last_log.get(key, 0) >= LOG_THROTTLE_SECONDS:
            self.emit(message)
            self.last_log[key] = now

    def log_windows_uipi_blocked(self, action: str):
        """Explain that UIPI silently drops Windows input at mismatched elevation."""
        self.log_throttled(
            "windows_uipi",
            f"{WINDOWS_UIPI_MESSAGE_PREFIX} {action} was not sent because Roblox is "
            "running as administrator while RTA is not. Windows silently blocks "
            "synthetic input between different privilege levels. Restart RTA as "
            "administrator, or restart Roblox without administrator rights.",
        )

    def log_foreground_wait(self, message: str):
        """Log the foreground wait once per episode, not every few seconds."""
        if not getattr(self, "_foreground_wait_logged", False):
            self._foreground_wait_logged = True
            self.emit(message)

    def log_tesseract_missing(self):
        if sys.platform == "win32":
            message = "Tesseract was not found. Install Tesseract for Windows and add it to PATH."
        else:
            message = "Tesseract was not found. Install it with: brew install tesseract"
        self.log_throttled("tesseract_missing", message)

    def clear_scan_caches(self):
        """Drop cached crops and retry/stall state.

        Keeps the E-prompt latch and pending-interaction flags so refreshing
        never repeats an interaction that is still in flight.
        """
        self.cached_monitor_roi = None
        self.cached_phone_roi = None
        self.last_prompt_roi = None
        self.capture_rect = None
        self.stable_text = ""
        self.stable_category = ""
        self.stable_count = 0
        self.last_signature = ""
        self.response_attempts = 0
        self.response_stuck_signature = ""
        self.last_response_click = 0.0
        self.e_retry_signature = ""
        self.e_retry_count = 0
        self.e_retry_time = 0.0
        self.last_afk_full_scan = 0.0
        self.afk_full_scan_pending = False
        self.last_task_scan = 0.0
        self.last_prompt_crop_scan = 0.0
        self.last_progress_key = ""
        self.last_progress_time = time.monotonic()
        # A cached fast scan describes the frame it was read from, so drop it
        # with the other caches; the next cycle reads the screen again.
        self.last_fast_scan = None
        self.last_fast_scan_time = 0.0
        self.last_fast_scan_sample = None
        self.last_frame_sample = None
        self.last_second_opinion = 0.0
        self.last_second_opinion_sample = None
        self.second_opinion_found = False
        self.last_tesseract_fallback = 0.0
        self.last_tesseract_sample = None
        self._scoped_tesseract_fallbacks = {}
        self.last_response_scan_sample = None
        self.last_prompt_crop_sample = None

    def request_scan_refresh(self, reason: str = "Switched tabs"):
        """Ask the scanner to clear its caches and rescan fresh on its next cycle."""
        with self._scan_refresh_lock:
            self._scan_refresh_reason = reason
            self._scan_refresh_requested = True

    def apply_scan_refresh(self) -> bool:
        """Apply a pending tab-switch refresh at a safe point in the scan loop."""
        with self._scan_refresh_lock:
            if not self._scan_refresh_requested:
                return False
            reason = self._scan_refresh_reason or "Scan refresh requested"
            self._scan_refresh_requested = False
            self._scan_refresh_reason = ""
        self.clear_scan_caches()
        self.log_throttled(
            "scan_refresh",
            f"{reason}; cleared cached scan regions and retry state, rescanning fresh.",
        )
        return True

    def capture_frame(self) -> np.ndarray:
        """Capture the active display and remember its screen rect for clicks."""
        image, rect = self.capture_backend.capture()
        self.capture_rect = rect
        return image

    def maybe_nudge_idle(self):
        """Reset Roblox's idle timer with a tiny pointer wiggle over the game.

        The wiggle has to reach Roblox's own window. Moving the cursor where it
        happens to sit (another monitor, the menu bar, or outside the primary
        display bounds) never reaches the game, so its idle timer kept running
        and the session was disconnected after 20 minutes. When the cursor is
        not over the captured Roblox display, nudge inside that display instead
        and put the cursor back where it was.
        """
        if not self.get_automatic():
            return
        now = time.monotonic()
        if now - self.last_idle_nudge < IDLE_NUDGE_SECONDS:
            return
        self.last_idle_nudge = now
        if not self.idle_nudge_logged:
            self.idle_nudge_logged = True
            self.emit("Anti-idle enabled: nudging the pointer every 4 minutes while scanning.")
        try:
            origin_x, origin_y = self.input_backend.pointer_position()
            bounds = self.input_backend.bounds()
            area = self.capture_rect or bounds
            left, top, right, bottom = area
            if left <= origin_x < right and top <= origin_y < bottom:
                target_x = nudge_pointer_target(origin_x, origin_y, area)
                if target_x is not None and self.move_pointer(target_x, origin_y):
                    self.move_pointer(origin_x, origin_y)
                return
            if right - left <= 2 or bottom - top <= 2:
                return
            x = left + (right - left) // 2
            y = top + (bottom - top) // 2
            target_x = nudge_pointer_target(x, y, area)
            if target_x is not None and self.move_pointer(target_x, y):
                self.move_pointer(origin_x, origin_y)
        except Exception:
            pass

    def allow_e_prompt(self, prompt: Optional[str], now: float) -> bool:
        """Return whether a labelled E prompt may run after a copy task.

        The Ctrl+C reply completes the copy task, so an E prompt still fading
        in right after it is skipped briefly. A fresh phone prompt or any
        prompt that persists past the transition is a new interaction.
        """
        if not self.copy_task_completed:
            return True
        if not prompt:
            return False
        prompt_text = norm(prompt)
        if (
            "answer call" in prompt_text
            or "answer email" in prompt_text
            or now - self.copy_task_completed_at >= COPY_TASK_E_GRACE_SECONDS
        ):
            self.copy_task_completed = False
            self.copy_task_completed_at = 0.0
            return True
        return False

    def reset_scan_state(self, message: str):
        """Drop cached crops and retry state after a long unproductive stretch."""
        self.clear_scan_caches()
        self.pending_monitor_interaction = False
        self.copy_task_completed = False
        self.copy_task_completed_at = 0.0
        self.e_prompt_latched = False
        self.last_e_prompt = ""
        self.emit(message)

    def maybe_recover_stalled_scan(self, now: float):
        """Clear cached state when the scanner sees no change for too long.

        A missing prompt, a wrong cached crop, or a dialogue whose clicks all
        failed used to leave the scanner stuck indefinitely. Resetting the
        caches and retry counters lets the next full scan start cleanly.
        """
        if not self.get_automatic():
            return
        if now - self.last_progress_time < STALL_RECOVERY_SECONDS:
            return
        self.reset_scan_state(
            "No scanner progress for 1 minute; clearing cached scan regions and retrying with a fresh full scan."
        )

    def check_frontmost(self) -> bool:
        now = time.time()
        if now-self.last_frontmost_check >= 0.45:
            self.roblox_frontmost = frontmost_app_is_roblox()
            self.last_frontmost_check = now
        if self.roblox_frontmost:
            self._foreground_wait_logged = False
        return self.roblox_frontmost

    def recheck_frontmost(self) -> bool:
        """Force a fresh foreground check, bypassing the short cache."""
        self.last_frontmost_check = 0.0
        return self.check_frontmost()

    def _fast_read(self, image: np.ndarray, roi=None, quality=None) -> Optional[OCRSnapshot]:
        """Run native OCR when ready, returning None if unavailable or failed.

        Callers fall back to Tesseract only when this returns None; a
        successful native read (even with no text) never triggers a second
        Tesseract pass. Engines that support it accept a quality hint
        ("accurate" reads small text far more reliably at a higher cost);
        engines without it keep their default read.
        """
        if not self.fast_ocr.ready:
            return None
        try:
            if quality and getattr(self.fast_ocr, "supports_quality", False):
                if roi is None:
                    return self.fast_ocr.read(image, quality=quality)
                return self.fast_ocr.read(image, roi=roi, quality=quality)
            if roi is None:
                return self.fast_ocr.read(image)
            return self.fast_ocr.read(image, roi=roi)
        except Exception as exc:
            self.last_native_failure = time.monotonic()
            self.log_throttled(
                "fast_ocr",
                f"{self.ocr_name} failed; using Tesseract fallback: {exc}",
            )
            return None

    def set_afk_mode(self, enabled: bool):
        self.afk_mode = bool(enabled)
        if self.afk_mode:
            self.last_afk_full_scan = 0.0
        self.emit(
            "AFK mode enabled: reusing the cached monitor and phone prompt crops."
            if self.afk_mode else "AFK mode disabled: returning to normal full-area scanning."
        )

    def cache_e_prompt_roi(self, snapshot: OCRSnapshot, prompt: str):
        roi = locate_e_prompt_roi(snapshot)
        if not roi:
            return
        self.last_prompt_roi = roi
        label = norm(prompt)
        if any(phrase in label for phrase in ("answer call", "anwser call", "answer email", "anwser email", "answer phone", "anwser phone")):
            self.cached_phone_roi = roi
        else:
            self.cached_monitor_roi = roi

    def cache_dialogue_roi(self, snapshot: OCRSnapshot, category: str):
        roi = locate_dialogue_roi(snapshot, category)
        if roi:
            self.cached_monitor_roi = roi

    def scan_cached_prompt_regions(self, image: np.ndarray):
        """Try the remembered monitor and phone crops; caller does a full scan on a miss."""
        regions = (("monitor", self.cached_monitor_roi), ("phone", self.cached_phone_roi))
        for _name, roi in regions:
            if not roi:
                continue
            snapshot = self._fast_read(image, roi=roi)
            if snapshot is None:
                try:
                    snapshot = read_screen(
                        image, roi=roi, timeout=0.55, psm=6, max_width=1500,
                    )
                except pytesseract.pytesseract.TesseractNotFoundError:
                    raise
                except Exception:
                    continue
            prompt = find_e_prompt(snapshot)
            if prompt:
                self.cache_e_prompt_roi(snapshot, prompt)
                return snapshot, "desk", False, prompt
            category = classify_snapshot_text(snapshot)
            if category == "unknown" or not dialogue_visible(snapshot, category):
                continue
            # A remembered crop can catch the sender or task-step text while
            # clipping the reply stack below it. Treat it as a dialogue only
            # when an actionable answer is actually visible; otherwise let the
            # caller run a fresh full-frame scan that can see the buttons.
            if category == "desk" and not find_response(snapshot, "desk"):
                continue
            if category == "walking" and not find_response(snapshot, "walking"):
                continue
            if category == "copy" and not find_copy_response(snapshot):
                continue
            self.cache_dialogue_roi(snapshot, category)
            return snapshot, category, True, None
        return None

    def scan_e_prompt(self, image: np.ndarray, timeout=E_PROMPT_OCR_TIMEOUT):
        """Use full-frame fast OCR text, then focused Tesseract when unavailable."""
        snapshot = self._fast_read(image)
        if snapshot is not None:
            prompt = find_e_prompt(snapshot)
            if prompt:
                self.cache_e_prompt_roi(snapshot, prompt)
            return snapshot, prompt
        if self.last_prompt_roi:
            try:
                snapshot = read_screen(
                    image, roi=self.last_prompt_roi, timeout=timeout,
                    psm=6, max_width=1500,
                )
                prompt = find_e_prompt(snapshot)
                if prompt:
                    self.cache_e_prompt_roi(snapshot, prompt)
                    return snapshot, prompt
            except RuntimeError:
                # A stale or expensive cached crop must not prevent a fresh search.
                pass
            self.last_prompt_roi = None

        snapshot = read_screen(
            image, roi=PROMPT_ROI, timeout=timeout, psm=6, max_width=1500,
        )
        prompt = find_e_prompt(snapshot)
        if prompt:
            self.cache_e_prompt_roi(snapshot, prompt)
        return snapshot, prompt

    def reusable_fast_scan(self, image: np.ndarray) -> Optional[ScanResult]:
        """Return the last fast scan when this frame shows the same screen.

        The gate samples the task area on a coarse stride and compares it with
        the previous cycle. An unchanged screen reuses the previous fast-OCR
        result instead of encoding and re-reading identical pixels; the
        heartbeat keeps a real read at least every FRAME_GATE_HEARTBEAT_SECONDS
        so a change smaller than the sampling stride is delayed, never missed.
        """
        previous = self.last_fast_scan
        sample = sample_frame_region(image)
        # Compare against the frame the cached scan was read from, not the frame
        # before this one. Against the previous frame a prompt that fades in, or
        # a badge that is only a few dozen pixels, changes too little per cycle
        # to ever cross the threshold, so the gate kept reusing a stale snapshot
        # and the prompt was missed until the next heartbeat.
        changed = frame_change_count(self.last_fast_scan_sample, sample)
        self.last_frame_sample = sample
        if not self.fast_ocr.ready or previous is None or previous.snapshot is None:
            return None
        if time.monotonic() - self.last_fast_scan_time >= FRAME_GATE_HEARTBEAT_SECONDS:
            return None
        if changed is None or changed > FRAME_GATE_MAX_CHANGED_SAMPLES:
            return None
        self.frame_gate_skips += 1
        return ScanResult(
            snapshot=previous.snapshot,
            category=previous.category,
            visible=previous.visible,
            prompt=previous.prompt,
            prompt_region_checked=True,
            fast_ocr_used=True,
        )

    def note_fast_scan(self, scan: ScanResult):
        """Remember a fresh fast scan and the frame sample it was read from."""
        self.last_fast_scan = scan
        self.last_fast_scan_time = time.monotonic()
        self.last_fast_scan_sample = self.last_frame_sample

    @staticmethod
    def same_sampled_screen(one, two) -> bool:
        """Return whether two frame samples show the same screen content."""
        if one is None or two is None:
            return False
        return frame_change_count(one, two, delta=2) == 0

    def _tesseract_fallback_state(self, scope: str):
        if scope == "full":
            return self.last_tesseract_fallback, self.last_tesseract_sample
        return self._scoped_tesseract_fallbacks.get(scope, (0.0, None))

    def tesseract_fallback_due(self, now: float, scope: str = "full") -> bool:
        """Return whether the slow Tesseract rescue passes may run now.

        While native OCR is healthy it does the reading and Tesseract is a
        throttled safety net: running it every cycle kept an idle scanner busy
        full-time and delayed fresh frames. Each rescue scope keeps its own
        last sample and timestamp, so a focused prompt or reply-crop miss does
        not suppress the full-frame/task-step/dialogue rescue on the same
        screen. A screen whose sampled pixels already received a rescue pass
        in that scope does not ask again, and a recent native failure lifts
        the throttle so a broken helper degrades to the old fallback speed.
        """
        if not self.fast_ocr.ready:
            return True
        if (
            self.last_native_failure
            and now - self.last_native_failure < NATIVE_FAILURE_GRACE_SECONDS
        ):
            return True
        last_time, last_sample = self._tesseract_fallback_state(scope)
        if now - last_time < TESSERACT_FALLBACK_INTERVAL:
            return False
        return not self.same_sampled_screen(self.last_frame_sample, last_sample)

    def mark_tesseract_fallback(self, now: float, scope: str = "full"):
        """Remember when a Tesseract rescue last ran and on which screen."""
        if scope == "full":
            self.last_tesseract_fallback = now
            self.last_tesseract_sample = self.last_frame_sample
        else:
            self._scoped_tesseract_fallbacks[scope] = (now, self.last_frame_sample)

    def second_opinion_scan(self, image: np.ndarray, scan: ScanResult, now: float) -> bool:
        """Re-read the task-card area with the accurate native model.

        The fast full-frame pass is tuned for speed and regularly misses the
        small italic reply labels and short task lines. One accurate pass on
        the card crop is cheaper than the Tesseract rescues it replaces, and a
        screen whose sampled pixels already received an accurate pass reuses
        that outcome instead of asking again.
        """
        if now - self.last_second_opinion < SECOND_OPINION_INTERVAL:
            return False
        if self.same_sampled_screen(self.last_frame_sample, self.last_second_opinion_sample):
            return False
        if (
            not self.second_opinion_found
            and now - self.last_second_opinion < SECOND_OPINION_EMPTY_INTERVAL
        ):
            return False
        self.last_second_opinion = now
        self.last_second_opinion_sample = self.last_frame_sample
        self.second_opinion_found = False
        snapshot = self._fast_read(image, roi=SECOND_OPINION_ROI, quality="accurate")
        if snapshot is None:
            return False
        prompt = find_e_prompt(snapshot)
        category = classify_snapshot_text(snapshot)
        if prompt:
            category, visible = "desk", False
        else:
            if category == "unknown":
                return False
            visible = dialogue_visible(snapshot, category)
        self.second_opinion_found = True
        scan.snapshot = snapshot
        scan.category = category
        scan.visible = visible
        if prompt:
            scan.prompt = prompt
            self.cache_e_prompt_roi(snapshot, prompt)
        return True

    def focused_response_scan(self, image: np.ndarray, now: float) -> Optional[OCRSnapshot]:
        """Read the lower reply-card crops the full-frame pass misreads.

        The native engine reads these crops first (accurately when it supports
        it, and upscaled on Windows); Tesseract stays as a throttled fallback.
        """
        sample = self.last_frame_sample
        if not self.same_sampled_screen(sample, self.last_response_scan_sample):
            if now - self.last_task_scan >= TASK_SCAN_INTERVAL:
                self.last_task_scan = now
                self.last_response_scan_sample = sample
                for response_roi in RESPONSE_FALLBACK_ROIS:
                    reply_scan = self._fast_read(
                        image, roi=response_roi, quality="accurate"
                    )
                    if reply_scan is not None and dialogue_visible(reply_scan, "desk"):
                        return reply_scan
        if not self.tesseract_fallback_due(now, scope="response"):
            return None
        self.mark_tesseract_fallback(now, scope="response")
        for response_roi in RESPONSE_FALLBACK_ROIS:
            try:
                reply_scan = read_screen(
                    image, roi=response_roi, timeout=0.75,
                    psm=6, max_width=2200, min_confidence=8,
                )
            except pytesseract.pytesseract.TesseractNotFoundError:
                raise
            except RuntimeError:
                continue
            if dialogue_visible(reply_scan, "desk"):
                return reply_scan
        return None

    def click(self, point, snapshot: OCRSnapshot, label: str, category: str = "") -> bool:
        if not self.get_automatic():
            self.log_throttled("monitor_only_click", "Task response detected in monitor-only mode; no click was sent.")
            return False
        if not self.can_act():
            self.log_throttled("click_cooldown", "Task response detected; waiting for the previous action to finish before clicking.")
            return False
        if not self.check_frontmost():
            self.log_foreground_wait("Waiting: Roblox must be the foreground app before I can click or press keys.")
            return False
        try:
            x, y = point[0], point[1]
        except Exception:
            x = y = None
        ih, iw = snapshot.image.shape[:2]
        try:
            valid_source = (
                x is not None and y is not None
                and math.isfinite(float(x)) and math.isfinite(float(y))
                and 0 <= x < iw and 0 <= y < ih
            )
        except (TypeError, ValueError, OverflowError):
            valid_source = False
        if not valid_source:
            self.log_throttled(
                "click_coordinates",
                f"Could not click {label}: detected image position ({x}, {y}) was invalid.",
            )
            return False
        # Focused fallback scans can take seconds. If the player dismissed the
        # dialogue meanwhile, the stored frame still shows its buttons and the
        # click would land on the game behind them. Recheck slow detections.
        if (
            category
            and time.monotonic() - self.last_capture_time > 0.6
            and not self.response_still_visible(point, label, category)
        ):
            self.log_throttled(
                "stale_response",
                "The response changed before the click was sent; skipping it instead of clicking after it disappeared.",
            )
            return False
        if self.capture_rect is not None:
            # Use the captured monitor's screen rect so secondary monitors,
            # negative origins, and mixed DPI scaling map correctly.
            screen_x, screen_y, bounds = map_image_point_to_screen(
                x, y, iw, ih, capture_rect=self.capture_rect,
            )
        else:
            left, top, right, bottom = self.input_backend.bounds()
            screen_x, screen_y, _ = map_image_point_to_screen(
                x, y, iw, ih,
                fallback_size=(right - left, bottom - top),
            )
            screen_x += left
            screen_y += top
            bounds = (left, top, right, bottom)
        left, top, right, bottom = bounds
        if not (left <= screen_x < right and top <= screen_y < bottom):
            self.log_throttled(
                "click_coordinates",
                f"Could not click {label}: detected screen position ({screen_x}, {screen_y}) "
                "was outside the active display bounds.",
            )
            return False
        if sys.platform == "win32" and windows_input_blocked_by_uipi():
            self.log_windows_uipi_blocked("The response click")
            return False
        if sys.platform == "darwin" and macos_accessibility_granted() is False:
            self.log_throttled(
                "click_accessibility",
                "macOS Accessibility permission is missing, so clicks are dropped. Enable RTA in "
                "System Settings > Privacy & Security > Accessibility, then quit and reopen RTA.",
            )
            return False
        if not self.move_pointer(screen_x, screen_y):
            if sys.platform == "win32":
                self.log_throttled(
                    "click_dropped",
                    "Windows did not apply the click; the pointer never reached "
                    f"({screen_x}, {screen_y}). See the pointer input details above.",
                )
            else:
                # macOS drops posted mouse events when the process is not
                # trusted, so the click never happens. Say that instead of
                # claiming success.
                self.log_throttled(
                    "click_dropped",
                    "macOS did not apply the click; the pointer never moved. Accessibility is "
                    "probably not trusted for this launch, so quit and reopen RTA.",
                )
            return False
        if sys.platform == "win32":
            # Hover briefly after the verified move, confirm the cursor stayed
            # on the reply, then recheck cancellation, automatic mode, and the
            # foreground app immediately before committing the click.
            try:
                time.sleep(WINDOWS_MOUSE_HOVER_SECONDS)
                self.input_backend.confirm_pointer(screen_x, screen_y)
            except Exception as exc:
                self.log_throttled(
                    "click_pointer_lost",
                    f"Windows pointer check failed before clicking {label}: {exc}",
                )
                return False
            if self.stop_event.is_set():
                self.log_throttled(
                    "click_cancelled",
                    f"Scanner stop was requested before clicking {label}; no click was sent.",
                )
                return False
            if not self.get_automatic():
                self.log_throttled(
                    "monitor_only_click",
                    "Automatic actions were disabled before the click was sent; no click was sent.",
                )
                return False
            if not self.recheck_frontmost():
                self.log_foreground_wait(
                    "Waiting: Roblox must be the foreground app before I can click or press keys."
                )
                return False
        self.emit(f"Selecting response: {label} at ({screen_x}, {screen_y}).")
        try:
            self.input_backend.click()
        except Exception as exc:
            if sys.platform == "win32":
                self.log_throttled(
                    "click_input",
                    f"Windows did not send the click for {label}: {exc}",
                )
                return False
            raise
        self.last_action = time.time()
        return True

    def move_pointer(self, x: int, y: int) -> bool:
        """Move the pointer and confirm the system applied it.

        CGEvent posts are dropped silently when Accessibility trust is missing,
        which used to look like a successful click in the Activity Log. On
        Windows, SendInput uses absolute virtual-desktop coordinates and checks
        GetCursorPos so multi-monitor and DPI scaling clicks land correctly.
        """
        try:
            self.input_backend.move_pointer(x, y)
            return True
        except Exception as exc:
            if sys.platform == "win32":
                self.log_throttled(
                    "pointer_input",
                    f"Windows could not move the pointer to ({x}, {y}): {exc}",
                )
            return False

    def _response_matches(
        self, point, label: str, category: str, snapshot: OCRSnapshot,
        image_shape, min_confidence: int = 15,
    ) -> bool:
        if category == "copy":
            fresh_point = find_copy_response(snapshot)
        else:
            fresh_point = find_response(
                snapshot, category, min_confidence=min_confidence
            )
        if not fresh_point:
            return False
        # Any clear dismissal near the original point is safe to click for a
        # walking task, so its label only needs a loose match; desk/copy
        # replies must stay the same action they were when found. Inferred
        # desk replies have no OCR label of their own, so the fresh scan just
        # has to find a positive/inferred reply at the same button location.
        if not response_label_matches(label, fresh_point[2], category):
            return False
        height, width = image_shape[:2]
        if category == "walking":
            tolerance = max(96, int(min(width, height) * 0.05))
        else:
            tolerance = max(48, int(min(width, height) * 0.03))
        return (
            abs(fresh_point[0] - point[0]) <= tolerance
            and abs(fresh_point[1] - point[1]) <= tolerance
        )

    def response_still_visible(self, point, label: str, category: str) -> bool:
        """Recheck a response found in an older frame before clicking it.

        Always captures a fresh frame and fails closed if capture or OCR cannot
        establish that both the dialogue and response remain visible. Falls back
        to focused Tesseract verification when native OCR is unavailable or
        fails, without modifying the stored capture rectangle.
        """
        original_rect = self.capture_rect
        try:
            image, fresh_rect = self.capture_backend.capture()
        except Exception:
            return False
        if image is None or not hasattr(image, "shape") or len(image.shape) < 2:
            return False
        if original_rect is not None:
            try:
                monitor_changed = (
                    fresh_rect is None
                    or tuple(fresh_rect) != tuple(original_rect)
                )
            except Exception:
                return False
            if monitor_changed:
                # The active monitor changed between the scan and this
                # recheck; skip the click and let the next full scan remap.
                return False
        dialogue_verified = False
        if self.fast_ocr.ready:
            fresh = None
            try:
                fresh = self.fast_ocr.read(image)
            except Exception:
                fresh = None
            if fresh is not None:
                dialogue_verified = dialogue_context_present(fresh, category)
                if dialogue_verified and self._response_matches(
                    point, label, category, fresh, image.shape,
                ):
                    # One successful native pass that still shows the task and
                    # the same reply is enough; do not run Tesseract after it.
                    return True

        dialogue_checked = False

        def verify_match(refound: OCRSnapshot, min_confidence: int) -> bool:
            nonlocal dialogue_verified, dialogue_checked
            if refound is None:
                return False
            if not self._response_matches(
                point, label, category, refound, image.shape,
                min_confidence=min_confidence,
            ):
                return False
            if dialogue_verified:
                return True
            if dialogue_context_present(refound, category):
                dialogue_verified = True
                return True
            if not dialogue_checked:
                dialogue_checked = True
                try:
                    dialogue_snapshot = read_screen(
                        image, roi=DIALOGUE_FALLBACK_ROI, timeout=1.2,
                        psm=6, max_width=1900, min_confidence=8,
                    )
                except pytesseract.pytesseract.TesseractNotFoundError:
                    raise
                except Exception:
                    dialogue_snapshot = None
                if dialogue_snapshot is not None and dialogue_context_present(
                    dialogue_snapshot, category
                ):
                    dialogue_verified = True
                    return True
            return False

        # Points found by the focused Tesseract fallback are exactly the ones
        # the fast full-frame pass tends to miss, so a fast-OCR-only recheck
        # would veto valid clicks forever. Verify with the same focused scans
        # on this fresh frame before deciding the response is gone.
        if category == "copy":
            scans = (
                (RESPONSE_ROI, 11),
                *((roi, 11) for roi in RESPONSE_FALLBACK_ROIS),
            )
            for response_roi, psm in scans:
                try:
                    refound = read_screen(
                        image, roi=response_roi, timeout=1.0,
                        psm=psm, max_width=2200, min_confidence=8,
                    )
                except pytesseract.pytesseract.TesseractNotFoundError:
                    raise
                except Exception:
                    continue
                if verify_match(refound, 8):
                    return True
            return False
        for response_roi in (RESPONSE_ROI, *RESPONSE_FALLBACK_ROIS):
            try:
                refound = read_screen(
                    image, roi=response_roi, timeout=1.0,
                    psm=6, max_width=2200, min_confidence=8,
                )
            except pytesseract.pytesseract.TesseractNotFoundError:
                raise
            except Exception:
                continue
            if verify_match(refound, 8):
                return True
        return False

    def stable(self, category: str, text: str) -> bool:
        compact = norm(text)
        if not compact:
            self.stable_text, self.stable_category, self.stable_count = "", "", 0
            return False
        if category == self.stable_category:
            ratio = difflib.SequenceMatcher(None, compact[:220], self.stable_text[:220]).ratio()
            self.stable_count = self.stable_count+1 if compact == self.stable_text or ratio >= 0.68 else 1
        else:
            self.stable_count = 1
        self.stable_category, self.stable_text = category, compact
        return self.stable_count >= STABLE_FRAMES

    def signature(self, category: str, snapshot: OCRSnapshot) -> str:
        return category + ":" + norm(snapshot.text)[:220]

    def signature_similar(self, one: str, two: str) -> bool:
        a, _, old = one.partition(":")
        b, _, new = two.partition(":")
        return a == b and difflib.SequenceMatcher(None, old, new).ratio() >= 0.72

    def already_handled(self, signature: str) -> bool:
        if not self.last_signature:
            return False
        return self.signature_similar(signature, self.last_signature)

    def note_response_click(self, signature: str):
        # Counts retries for the same still-visible dialogue. A click can be
        # dropped while the game is fading in or hitching; treating the first
        # click as success left the dialogue on screen until it changed.
        if not self.last_signature or not self.signature_similar(signature, self.last_signature):
            self.response_attempts = 0
        self.response_attempts += 1
        self.last_signature = signature
        self.last_response_click = time.monotonic()

    def handle_dialogue(self, snapshot: OCRSnapshot, category: str):
        if self.afk_mode:
            self.cache_dialogue_roi(snapshot, category)
        signature = self.signature(category, snapshot)
        if self.already_handled(signature):
            if self.response_attempts >= RESPONSE_MAX_ATTEMPTS:
                if self.response_stuck_signature != signature:
                    self.response_stuck_signature = signature
                    self.emit(
                        "The same dialogue stayed visible after 3 clicks; leaving it "
                        "until the task changes."
                    )
                return
            if time.monotonic() - self.last_response_click < RESPONSE_RETRY_DELAY:
                return
            self.log_throttled(
                "response_retry",
                f"The same dialogue is still visible after a click; retrying "
                f"({min(self.response_attempts + 1, RESPONSE_MAX_ATTEMPTS)}/{RESPONSE_MAX_ATTEMPTS}).",
            )
        else:
            self.response_attempts = 0
            self.response_stuck_signature = ""
        if category == "walking":
            if not self.get_automatic():
                self.log_throttled(
                    "walking_monitor",
                    "Walking task detected in monitor-only mode; no response was clicked.",
                )
                return
            if not self.can_act():
                return
            point = find_response(snapshot, "walking")
            if not point:
                # Only scan the response band and known response-card regions.
                # If no explicit dismissal is legible, leave the task untouched.
                response_rois = (RESPONSE_ROI, *RESPONSE_FALLBACK_ROIS)
                for response_roi in response_rois:
                    response_snapshot = self._fast_read(
                        snapshot.image, roi=response_roi, quality="accurate"
                    )
                    if response_snapshot is None:
                        continue
                    point = find_response(
                        response_snapshot, "walking", min_confidence=8
                    )
                    if point:
                        snapshot = response_snapshot
                        break
                if not point:
                    for response_roi in response_rois:
                        try:
                            response_snapshot = read_screen(
                                snapshot.image, roi=response_roi, timeout=1.0,
                                psm=6, max_width=2200, min_confidence=8,
                            )
                        except pytesseract.pytesseract.TesseractNotFoundError:
                            raise
                        except RuntimeError:
                            continue
                        point = find_response(
                            response_snapshot, "walking", min_confidence=8
                        )
                        if point:
                            snapshot = response_snapshot
                            break
            if point and self.click(point, snapshot, point[2], "walking"):
                self.note_response_click(signature)
                self.emit("Walking task dismissed with a clear decline; no E action sent.")
            else:
                self.log_throttled(
                    "walking_dismissal",
                    "Walking task recognised, but its dismissal response was not clicked. Leaving it untouched.",
                )
            return
        if category == "unknown":
            self.log_throttled("unknown", "Task text is unclear or unrecognised. Waiting for another clear scan.")
            return
        if not self.get_automatic():
            self.log_throttled("task_monitor_only", "Task detected in monitor-only mode; no response was clicked.")
            return
        if not self.can_act():
            self.log_throttled("task_action_cooldown", "Task detected; waiting for the previous action to finish.")
            return
        if category == "copy":
            point = find_copy_response(snapshot)
            if not point:
                # Italic shortcut text can be faint in the sparse game OCR:
                # read the response crops with the accurate native model first.
                for response_roi in (RESPONSE_ROI, *RESPONSE_FALLBACK_ROIS):
                    response_snapshot = self._fast_read(
                        snapshot.image, roi=response_roi, quality="accurate"
                    )
                    if response_snapshot is None:
                        continue
                    point = find_copy_response(response_snapshot)
                    if point:
                        snapshot = response_snapshot
                        self.emit("Found the Ctrl+C choice in the focused scan.")
                        break
            if not point:
                # Re-read the response band at higher resolution with both
                # block and sparse layouts, allowing low-confidence glyphs
                # only for this tightly constrained Ctrl+C label.
                focused_scans = (
                    (RESPONSE_ROI, 6), (RESPONSE_ROI, 11),
                    *((roi, 11) for roi in RESPONSE_FALLBACK_ROIS),
                )
                for response_roi, psm in focused_scans:
                    try:
                        response_snapshot = read_screen(
                            snapshot.image, roi=response_roi, timeout=1.0,
                            psm=psm, max_width=2200, min_confidence=8,
                        )
                    except pytesseract.pytesseract.TesseractNotFoundError:
                        raise
                    except RuntimeError:
                        continue
                    point = find_copy_response(response_snapshot)
                    if point:
                        snapshot = response_snapshot
                        self.emit("Found the Ctrl+C choice in the focused response scan.")
                        break
            if point and self.click(point, snapshot, "Ctrl+C", "copy"):
                self.pending_monitor_interaction = False
                self.copy_task_completed = True
                self.copy_task_completed_at = time.monotonic()
                self.emit("Ctrl+C selected. Copy task complete; skipping E interaction.")
                self.note_response_click(signature)
            else:
                self.log_throttled("copy", "Copy task recognised, but Ctrl+C was not located clearly. Retrying.")
            return
        if category == "desk":
            point = find_response(snapshot, "desk")
            if point and is_inferred_response_label(point[2]):
                # The inferred reply is a layout guess. Give the reply crop one
                # accurate native read so a real positive label is preferred
                # over the guess whenever the engine can actually read it.
                inferred_point = point
                point = None
                accurate_snapshot = self._fast_read(
                    snapshot.image, roi=RESPONSE_ROI, quality="accurate"
                )
                if accurate_snapshot is not None:
                    focused_point = find_response(
                        accurate_snapshot, "desk", min_confidence=10
                    )
                    if focused_point and not is_inferred_response_label(focused_point[2]):
                        point = focused_point
                        snapshot = accurate_snapshot
                        self.emit(
                            f"Found a clear positive reply in the accurate "
                            f"{self.ocr_name} scan."
                        )
                if point is None:
                    point = inferred_point
            if not point:
                # Short italic replies ("Will do.") are the ones both engines
                # lose most often: cropping makes them larger for OCR, and the
                # accurate model plus low confidence floor keeps faint italic
                # text instead of dropping it before the positive-reply check.
                response_snapshot = self._fast_read(
                    snapshot.image, roi=RESPONSE_ROI, quality="accurate"
                )
                if response_snapshot is not None:
                    point = find_response(
                        response_snapshot, "desk", min_confidence=10
                    )
                    if point:
                        snapshot = response_snapshot
                        self.emit(
                            f"Found a short positive reply in the focused "
                            f"{self.ocr_name} scan."
                        )
            if not point:
                # The full task card is text-dense. Re-read only the lower
                # response buttons with a block-oriented OCR mode before giving up.
                try:
                    response_snapshot = read_screen(
                        snapshot.image, roi=RESPONSE_ROI, timeout=1.2, psm=6,
                        min_confidence=8,
                    )
                    point = find_response(response_snapshot, "desk", min_confidence=8)
                    if not point:
                        for response_roi in RESPONSE_FALLBACK_ROIS:
                            try:
                                response_snapshot = read_screen(
                                    snapshot.image, roi=response_roi, timeout=1.0,
                                    psm=6, max_width=2200, min_confidence=8,
                                )
                            except pytesseract.pytesseract.TesseractNotFoundError:
                                raise
                            except RuntimeError:
                                continue
                            point = find_response(
                                response_snapshot, "desk", min_confidence=8
                            )
                            if point:
                                break
                    if point:
                        snapshot = response_snapshot
                        self.emit("Found a clear positive reply in the focused response scan.")
                except pytesseract.pytesseract.TesseractNotFoundError:
                    raise
                except RuntimeError:
                    pass
            if point and self.click(point, snapshot, point[2], "desk"):
                if is_inferred_response_label(point[2]):
                    self.log_throttled(
                        "inferred_response",
                        "Inferred the positive reply from the button layout: "
                        "the other buttons are clear dismissals.",
                    )
                self.pending_monitor_interaction = True
                self.emit("Desk task accepted. Sending its expected E action…")
                # This is a new post-task interaction, even if OCR did not
                # catch a blank frame between the response and its prompt.
                self.e_prompt_latched = False
                self.last_e_prompt = ""
                self.note_response_click(signature)
                # The E action is guaranteed after an accepted desk reply.
                # Make one fast check for its label, then send E either way.
                self.last_task_scan = 0.0
                # Do not let a previous phone prompt crop redirect the check
                # for this newly opened task's E prompt.
                self.last_prompt_roi = None
                time.sleep(TASK_FOLLOWUP_DELAY)
                prompt = None
                followup_snapshot = None
                try:
                    followup_image = self.capture_frame()
                    followup_snapshot = self._fast_read(followup_image)
                    if followup_snapshot is None:
                        followup_snapshot = read_screen(
                            followup_image, roi=PROMPT_ROI, timeout=0.55,
                            psm=6, max_width=1500,
                        )
                    prompt = find_e_prompt(followup_snapshot)
                    if prompt:
                        self.cache_e_prompt_roi(followup_snapshot, prompt)
                except pytesseract.pytesseract.TesseractNotFoundError:
                    self.log_tesseract_missing()
                    followup_snapshot = None
                except Exception as exc:
                    self.log_throttled(
                        "followup_prompt_scan",
                        f"Quick follow-up scan failed; sending E anyway: {exc}",
                    )
                prompt_roi = self.last_prompt_roi or PROMPT_ROI
                followup_crop_text = ""
                if followup_snapshot is not None:
                    try:
                        crop_snapshot = self._fast_read(
                            followup_image, roi=prompt_roi
                        )
                        if crop_snapshot is None:
                            crop_snapshot = read_screen(
                                followup_image, roi=prompt_roi, timeout=0.55,
                                psm=6, max_width=1500,
                            )
                        followup_crop_text = norm(crop_snapshot.text)
                        if not prompt:
                            prompt = find_e_prompt(crop_snapshot)
                    except pytesseract.pytesseract.TesseractNotFoundError:
                        self.log_tesseract_missing()
                    except Exception:
                        pass
                if prompt:
                    self.emit(f"Quick scan found the task E prompt: {prompt}.")
                else:
                    self.emit("Quick scan found no task E label; sending E anyway.")
                self.handle_e(
                    prompt or "E follow-up action",
                    expected_followup=True,
                    expected_baseline_text=followup_crop_text,
                    expected_roi=prompt_roi,
                )
            elif point:
                self.log_throttled("desk_click_blocked", "A positive desk reply was found, but the click was blocked. Waiting to retry.")
            else:
                self.log_throttled("desk", "Desk task recognised, but no clear positive response was found. Retrying.")

    def handle_e(
        self, prompt: str, expected_followup=False,
        expected_baseline_text="", expected_roi=None,
    ):
        signature = norm(prompt)
        if not expected_followup and not self.can_act():
            self.log_throttled("e_cooldown", "Answer prompt detected; waiting for the action cooldown before pressing E.")
            return
        if expected_followup and not self.get_automatic():
            self.emit("Automatic actions were turned off before the task's E action; E was not sent.")
            return
        if not expected_followup:
            if signature != self.e_retry_signature:
                self.e_retry_signature = signature
                self.e_retry_count = 0
                self.e_retry_time = 0.0
            if self.e_retry_count >= E_MAX_ATTEMPTS:
                self.log_throttled("e_retry_limit", "The same E prompt remained after three attempts; waiting for it to change.")
                return
            if self.e_retry_count and time.monotonic() - self.e_retry_time < E_RETRY_DELAY_SECONDS:
                return
        if self.e_prompt_latched:
            self.log_throttled("e_latched", "Answer prompt detected; waiting for the current E interaction to finish.")
            return
        if sys.platform == "darwin" and macos_accessibility_granted() is False:
            if getattr(sys, "frozen", False):
                hint = (
                    "Open Updates > Permissions and choose Repair and Relaunch, or enable RTA in "
                    "System Settings > Privacy & Security > Accessibility."
                )
            else:
                hint = (
                    "Enable the terminal app that launched RTA in System Settings > Privacy & "
                    "Security > Accessibility, then reopen the terminal and RTA."
                )
            self.log_throttled(
                "e_accessibility",
                "macOS Accessibility permission is missing, so E was not sent. " + hint,
            )
            return
        if not self.check_frontmost():
            self.log_throttled("focus", "Waiting: Roblox must be in front before sending E.")
            return
        if sys.platform == "win32" and windows_input_blocked_by_uipi():
            self.log_windows_uipi_blocked("The E key press")
            return
        target_process_id = None
        if sys.platform == "darwin":
            target_process_id = frontmost_roblox_process_id()
            if target_process_id is None:
                self.log_throttled("focus", "Roblox is no longer in front; E was not sent.")
                return
        secure_pid = macos_secure_input_pid()
        if secure_pid and secure_pid != target_process_id:
            # macOS drops synthetic keystrokes while another process holds
            # Secure Input; retrying cannot help until that app releases it.
            self.log_throttled(
                "e_secure_input",
                "macOS Secure Input is enabled by another app, so the system drops "
                "synthetic E presses. Close it or move its focus away (terminals, "
                "password managers, browsers with a password field); RTA will retry.",
            )
            return
        if expected_followup:
            self.emit("Task reply accepted; sending the expected E action without depending on its label.")
        else:
            self.emit(f"Valid labelled E prompt detected: {prompt}.")
        self.e_prompt_latched = True
        attempt = 0
        verification_outcome = "unverified"
        cancelled = False
        baseline_prompt = (
            norm(prompt)
            if norm(prompt) != "e follow-up action"
            else ""
        )
        retry_limit = E_MAX_ATTEMPTS

        def focus_state() -> Optional[bool]:
            """True when Roblox is in front, False when another app is, None if unknown."""
            state, pid = foreground_roblox_state()
            if state is None:
                return None
            if not state:
                return False
            if target_process_id is not None and pid is not None and pid != target_process_id:
                return False
            return True

        while attempt < retry_limit and not self.stop_event.is_set():
            attempt += 1
            started = time.monotonic()
            try:
                set_e_key(True, target_process_id)
                if sys.platform == "win32":
                    self.emit(
                        "Windows accepted the E key-down event; holding E and checking for a prompt change."
                    )
                else:
                    self.emit("Sent E key-down to Roblox; holding it for the interaction.")
            except Exception as exc:
                self.e_prompt_latched = False
                self.emit(f"Could not send E to Roblox: {exc}")
                return
            try:
                # The game accepts the prompt only after a full three-second
                # hold, so this hold is not a latency budget to trim; releasing
                # early cancels the interaction. It is still released
                # immediately if the user stops the scanner, turns off
                # Automatic actions, or another app takes the foreground.
                #
                # An unreadable foreground app (elevated Roblox, a UAC prompt, a
                # transient query failure) is not the same as losing focus: a
                # single failed query used to release E mid-hold and the key
                # never registered. Unknown is tolerated for a moment, then
                # treated as lost so E cannot sit held in someone else's window.
                unknown_since = None
                while time.monotonic() - started < E_HOLD_MIN_SECONDS:
                    if self.stop_event.is_set():
                        break
                    if not self.get_automatic():
                        cancelled = True
                        self.emit(
                            "Automatic actions were turned off while E was held; releasing E immediately."
                        )
                        break
                    state = focus_state()
                    if state is False:
                        self.emit("Roblox lost foreground focus; releasing E immediately.")
                        break
                    if state is None:
                        if unknown_since is None:
                            unknown_since = time.monotonic()
                        elif time.monotonic() - unknown_since >= E_HOLD_UNKNOWN_FOCUS_SECONDS:
                            self.emit(
                                "Could not confirm Roblox still had focus; releasing E."
                            )
                            break
                    else:
                        unknown_since = None
                    time.sleep(min(
                        0.10,
                        E_HOLD_MIN_SECONDS - (time.monotonic() - started),
                    ))
            finally:
                try:
                    set_e_key(False, target_process_id)
                except Exception as exc:
                    # Send a best-effort system key-up too, so an input backend
                    # error cannot leave E logically held after the attempt.
                    try:
                        key_e = getattr(self.input_backend, "key_e", None)
                        if key_e is not None:
                            key_e(False)
                        elif sys.platform == "win32":
                            windows_send_e_key(False)
                        else:
                            pyautogui.keyUp("e", _pause=False)
                    except Exception:
                        pass
                    self.emit(f"E release needed a fallback key-up: {exc}")

            if self.stop_event.is_set():
                cancelled = True
                break
            if cancelled:
                break

            # Give the UI a short moment to react before checking the prompt.
            time.sleep(0.18)
            # Use precisely the crop that identified the follow-up prompt.
            # If no localized crop was available, use the standard prompt crop
            # that the follow-up scan uses, never a new full-screen scan.
            prompt_roi = expected_roi or self.last_prompt_roi or PROMPT_ROI
            try:
                probe_image = self.capture_frame()
                probe = self._fast_read(probe_image, roi=prompt_roi)
                if probe is None:
                    probe = read_screen(
                        probe_image, roi=prompt_roi, timeout=E_PROMPT_OCR_TIMEOUT,
                        psm=6, max_width=1500,
                    )
                current_prompt = find_e_prompt(probe)
                current_crop_text = norm(probe.text)
            except pytesseract.pytesseract.TesseractNotFoundError:
                self.log_tesseract_missing()
                if attempt >= 2:
                    break
                time.sleep(0.25)
                continue
            except Exception as exc:
                if attempt >= 2:
                    self.log_throttled(
                        "e_followup_verify",
                        f"Could not recheck the E prompt crop twice; leaving the task for the next scan: {exc}",
                    )
                    break
                self.log_throttled(
                    "e_followup_verify",
                    f"Could not recheck the E prompt crop; retrying once before leaving it: {exc}",
                )
                time.sleep(0.25)
                continue

            if baseline_prompt and current_prompt:
                current_signature = norm(current_prompt)
                unchanged = difflib.SequenceMatcher(
                    None, baseline_prompt, current_signature
                ).ratio() >= 0.72
                verification_outcome = "same_prompt" if unchanged else "prompt_changed"
            else:
                unchanged = bool(
                    expected_baseline_text
                    and len(expected_baseline_text) >= 6
                    and current_crop_text
                    and difflib.SequenceMatcher(
                        None, expected_baseline_text, current_crop_text
                    ).ratio() >= 0.88
                )
                if unchanged:
                    verification_outcome = "same_text"
                elif current_prompt:
                    verification_outcome = "prompt_changed"
                elif current_crop_text:
                    verification_outcome = "prompt_not_recognized"
                else:
                    verification_outcome = "unverified"
            if not unchanged:
                break
            if attempt < retry_limit:
                # Confirm once more after a short pause so a normal UI
                # transition is not mistaken for a missed key press.
                time.sleep(0.25)
                confirm_prompt = None
                confirm_text = ""
                try:
                    confirm_image = self.capture_frame()
                    confirm = self._fast_read(confirm_image, roi=prompt_roi)
                    if confirm is None:
                        confirm = read_screen(
                            confirm_image, roi=prompt_roi,
                            timeout=E_PROMPT_OCR_TIMEOUT, psm=6, max_width=1500,
                        )
                    confirm_prompt = find_e_prompt(confirm)
                    confirm_text = norm(confirm.text)
                    if baseline_prompt and confirm_prompt:
                        still_unchanged = difflib.SequenceMatcher(
                            None, baseline_prompt, norm(confirm_prompt)
                        ).ratio() >= 0.72
                    else:
                        still_unchanged = bool(
                            expected_baseline_text and len(expected_baseline_text) >= 6
                            and confirm_text
                            and difflib.SequenceMatcher(
                                None, expected_baseline_text, confirm_text
                            ).ratio() >= 0.88
                        )
                except pytesseract.pytesseract.TesseractNotFoundError:
                    self.log_tesseract_missing()
                    still_unchanged = None
                except Exception:
                    still_unchanged = None
                if still_unchanged:
                    verification_outcome = "same_prompt" if confirm_prompt else "same_text"
                elif still_unchanged is False:
                    verification_outcome = (
                        "prompt_changed" if confirm_prompt else
                        "prompt_not_recognized" if confirm_text else
                        "unverified"
                    )
                else:
                    verification_outcome = "unverified"
                if still_unchanged is False:
                    break
                if still_unchanged:
                    self.emit(
                        f"The same E prompt is still visible in its original crop; retrying E ({attempt + 1}/{retry_limit})."
                    )
                else:
                    self.emit("Could not confirm that E cleared the prompt; retrying before giving up.")
                time.sleep(0.10)
            else:
                self.emit("The same E prompt remained after three E attempts; waiting for the prompt to change.")
        if cancelled:
            # Do not count a user-cancelled hold as a completed E interaction
            # or leave the retry counters saying the prompt was attempted.
            self.e_prompt_latched = False
            self.last_task_scan = 0.0
            return
        self.e_prompt_latched = False
        if not expected_followup:
            self.e_retry_signature = signature
            self.e_retry_count += 1
            self.e_retry_time = time.monotonic()
        self.last_action = time.time()
        # Do not wait out the normal task-scan interval after a phone/desk
        # interaction; the next dialogue can appear as soon as E is released.
        self.last_task_scan = 0.0
        if sys.platform == "win32":
            if verification_outcome == "prompt_changed":
                message = (
                    "The E prompt changed after Windows accepted the key event; "
                    "the interaction appears to have advanced."
                )
            elif verification_outcome in {"same_prompt", "same_text"}:
                message = (
                    "Windows accepted the E key event, but the original prompt "
                    "or its crop text remained after retries; interaction was not confirmed."
                )
            elif verification_outcome == "prompt_not_recognized":
                message = (
                    "Windows accepted the E key event, but OCR no longer recognized "
                    "the original prompt; interaction was not confirmed."
                )
            else:
                message = (
                    "Windows accepted the E key event, but OCR could not confirm "
                    "whether Roblox responded."
                )
            self.emit(message)
        elif self.pending_monitor_interaction:
            self.emit("Monitor interaction sent. Waiting for the prompt to disappear.")
        else:
            self.emit("Task/phone interaction sent. Waiting for the task dialogue.")

    def wait_for_next_scan(self, cycle_started: float):
        """Keep the target scan cadence without adding a full sleep after OCR."""
        remaining = SCAN_INTERVAL - (time.monotonic() - cycle_started)
        if remaining > 0:
            self.stop_event.wait(remaining)

    def loop(self):
        while not self.stop_event.is_set():
            cycle_started = time.monotonic()
            try:
                self.apply_scan_refresh()
                if not self.check_frontmost():
                    self.stable_text, self.stable_category, self.stable_count = "", "", 0
                    self.last_signature = ""
                    self.log_foreground_wait(
                        "Waiting: bring Roblox to the foreground before scanning."
                    )
                    self.wait_for_next_scan(cycle_started)
                    continue
                self.maybe_nudge_idle()
                ensure_ready = getattr(self.fast_ocr, "ensure_ready", None)
                if ensure_ready is not None:
                    ensure_ready()
                image = self.capture_frame()
                self.last_capture_time = time.monotonic()
                if self.fast_ocr.ready and not self.fast_ocr_ready_reported:
                    language = getattr(self.fast_ocr, "language_tag", "")
                    language_note = f" ({language})" if language else ""
                    self.emit(
                        f"{self.ocr_name}{language_note} fast OCR ready; using full-frame detection."
                    )
                    self.fast_ocr_ready_reported = True
                scan = ScanResult()
                # Identical task area: the previous fast-OCR result still
                # describes this frame, so skip capture-to-OCR work.
                reused_result = self.reusable_fast_scan(image)
                cached_result = None
                if reused_result is None and self.afk_mode:
                    cached_result = self.scan_cached_prompt_regions(image)
                if self.afk_mode and reused_result is None and cached_result is None:
                    # No remembered crop matched, so the full scan below is the
                    # only way to see a task. Mark the attempt and drop the
                    # timestamp again if that scan finds nothing: otherwise the
                    # interval would keep this cycle's miss "fresh" and the
                    # scanner could sit idle with no full scan at all.
                    now = time.monotonic()
                    if now - self.last_afk_full_scan < AFK_FULL_SCAN_INTERVAL:
                        self.wait_for_next_scan(cycle_started)
                        continue
                    self.last_afk_full_scan = now
                    self.afk_full_scan_pending = True
                fallback_needed = False
                if reused_result is not None:
                    scan = reused_result
                elif cached_result is not None:
                    scan.snapshot, scan.category, scan.visible, scan.prompt = cached_result
                    scan.prompt_region_checked = True
                    # Remember the crop result too so an unchanged AFK screen
                    # is served by the frame gate like any other scan.
                    self.note_fast_scan(scan)
                # If both AFK crops miss, use the normal full-area fast OCR/Tesseract scan.
                elif self.fast_ocr.ready:
                    fast_snapshot = self._fast_read(image)
                    if fast_snapshot is None:
                        # The native read raised; let the Tesseract path below run.
                        fallback_needed = True
                    else:
                        scan.snapshot = fast_snapshot
                        scan.fast_ocr_used = True
                        scan.prompt_region_checked = True
                        scan.prompt = find_e_prompt(scan.snapshot)
                        scan.category = classify_snapshot_text(scan.snapshot)
                        scan.visible = dialogue_visible(scan.snapshot, scan.category)
                        if scan.prompt:
                            scan.category, scan.visible = "desk", False
                        elif scan.category == "unknown":
                            # Keep the snapshot so the frame gate can cache an
                            # idle screen too; the focused fallbacks below still
                            # run on this fresh frame.
                            scan.visible = False
                            fallback_needed = True
                        elif scan.category == "desk" and not scan.visible:
                            # Task-step HUD text can identify the work before
                            # its reply card is readable; check the lower card.
                            reply_scan = self.focused_response_scan(image, time.monotonic())
                            if reply_scan is not None:
                                scan.snapshot, scan.visible = reply_scan, True
                        self.note_fast_scan(scan)
                else:
                    # Tesseract remains the fallback while fast OCR is building
                    # or if its native backend cannot start on this system.
                    try:
                        prompt_snapshot, scan.prompt = self.scan_e_prompt(image)
                        scan.prompt_region_checked = True
                        if scan.prompt:
                            scan.snapshot = prompt_snapshot
                            scan.category, scan.visible = "desk", False
                    except RuntimeError as exc:
                        self.log_throttled(
                            "prompt_ocr_timeout",
                            f"Prompt scan timed out; trying the wider task area: {exc}",
                        )
                if scan.snapshot is None or fallback_needed:
                    # Full-frame fast OCR could not classify this frame, or the
                    # native engine is unavailable. Focused crops catch the
                    # small E badge, and one accurate native pass on the card
                    # area recovers text the fast model could not read before
                    # the slow Tesseract rescue is considered.
                    now = time.monotonic()
                    if (
                        now - self.last_prompt_crop_scan >= E_PROMPT_CROP_INTERVAL
                        and not self.same_sampled_screen(
                            self.last_frame_sample, self.last_prompt_crop_sample
                        )
                    ):
                        self.last_prompt_crop_scan = now
                        self.last_prompt_crop_sample = self.last_frame_sample
                        # Crop the badge area so OCR sees it larger.
                        prompt_roi = self.last_prompt_roi or PROMPT_ROI
                        crop_snapshot = self._fast_read(image, roi=prompt_roi)
                        crop_prompt = (
                            find_e_prompt(crop_snapshot)
                            if crop_snapshot is not None else None
                        )
                        if not crop_prompt and self.tesseract_fallback_due(now, scope="prompt"):
                            try:
                                crop_snapshot = read_screen(
                                    image, roi=prompt_roi,
                                    timeout=E_PROMPT_OCR_TIMEOUT,
                                    psm=6, max_width=1500,
                                )
                                crop_prompt = find_e_prompt(crop_snapshot)
                            except RuntimeError:
                                crop_prompt = None
                            self.mark_tesseract_fallback(now, scope="prompt")
                        if crop_prompt:
                            scan.snapshot = crop_snapshot
                            scan.prompt = crop_prompt
                            scan.category, scan.visible = "desk", False
                            self.cache_e_prompt_roi(crop_snapshot, crop_prompt)
                    if not scan.prompt and not scan.visible:
                        self.second_opinion_scan(image, scan, now)
                    if scan.category == "desk" and not scan.visible and not scan.prompt:
                        reply_scan = self.focused_response_scan(image, now)
                        if reply_scan is not None:
                            scan.snapshot, scan.visible = reply_scan, True
                    if (
                        (scan.snapshot is None or scan.category == "unknown")
                        and not scan.prompt
                        and self.tesseract_fallback_due(now)
                    ):
                        if (
                            scan.snapshot is None
                            and now - self.last_task_scan < TASK_SCAN_INTERVAL
                        ):
                            self.wait_for_next_scan(cycle_started)
                            continue
                        if scan.snapshot is None:
                            # Keep the old full-scan pacing while native OCR is
                            # unavailable, so Tesseract cannot run every cycle.
                            self.last_task_scan = now
                        self.mark_tesseract_fallback(now)
                        if scan.snapshot is None:
                            scan.snapshot = read_screen(image)
                        else:
                            rescue_snapshot = read_screen(image)
                            if classify_snapshot_text(rescue_snapshot) != "unknown":
                                scan.snapshot = rescue_snapshot
                                scan.fast_ocr_used = False
                        if self.stop_event.is_set():
                            break
                        scan.category = classify_snapshot_text(scan.snapshot)
                        if scan.category == "unknown" and not snapshot_shows_dialogue(
                            group_words_into_lines(scan.snapshot.words, 8)
                        ):
                            try:
                                task_step = read_screen(
                                    image, roi=TASK_STEP_ROI, timeout=1.2,
                                    psm=7, max_width=1100,
                                )
                                scan.category = classify_task(task_step.text)
                            except RuntimeError as exc:
                                self.log_throttled(
                                    "task_step_ocr", f"Task-step OCR timed out; using the wider scan only: {exc}"
                                )
                        if scan.category == "unknown":
                            # Dialogue cards can sit on either side of the avatar.
                            # A wider block-oriented pass recovers text outside the
                            # central sparse OCR crop without affecting known tasks.
                            try:
                                dialogue_scan = read_screen(
                                    image, roi=DIALOGUE_FALLBACK_ROI, timeout=1.6,
                                    psm=6, max_width=1900,
                                )
                                dialogue_category = classify_snapshot_text(dialogue_scan)
                                if dialogue_category != "unknown":
                                    scan.snapshot = dialogue_scan
                                    scan.category = dialogue_category
                                    scan.fast_ocr_used = False
                            except RuntimeError as exc:
                                self.log_throttled(
                                    "dialogue_ocr", f"Focused dialogue scan timed out; retrying the usual scan: {exc}"
                                )
                        scan.visible = dialogue_visible(scan.snapshot, scan.category)
                        if not scan.prompt and not scan.fast_ocr_used:
                            scan.prompt = find_e_prompt(scan.snapshot)
                        if scan.prompt:
                            self.cache_e_prompt_roi(scan.snapshot, scan.prompt)
                        if not scan.prompt and not scan.visible and not scan.prompt_region_checked:
                            # Retry the center after a transient prompt OCR timeout.
                            try:
                                prompt_snapshot, prompt = self.scan_e_prompt(image)
                                if prompt:
                                    scan.snapshot = prompt_snapshot
                                    scan.category, scan.visible = "desk", False
                                    scan.prompt = prompt
                            except RuntimeError:
                                pass
                snapshot, category, visible, prompt = (
                    scan.snapshot, scan.category, scan.visible, scan.prompt
                )
                if self.afk_full_scan_pending:
                    # This cycle's full scan is done. If it found nothing to act
                    # on, drop the timestamp so the next cycle scans again
                    # instead of waiting out the interval on a remembered miss.
                    self.afk_full_scan_pending = False
                    if not visible and not prompt:
                        self.last_afk_full_scan = 0.0
                self.report_scan_state(snapshot, category, visible, prompt)
                now = time.monotonic()
                if prompt:
                    state_key = "prompt:" + norm(prompt)
                elif visible:
                    state_key = "task:" + category + ":" + norm(snapshot.text)[:220]
                else:
                    state_key = ""
                # Only a meaningful change in what is on screen counts as
                # progress. A stuck dialogue or prompt then triggers the same
                # clean reset as sees-nothing stalls, so retries do not stay
                # disabled. OCR jitter on an unchanged prompt is ignored.
                if scanner_state_changed(self.last_progress_key, state_key):
                    self.last_progress_key = state_key
                    self.last_progress_time = now
                else:
                    self.last_progress_key = state_key
                    self.maybe_recover_stalled_scan(now)
                if self.afk_mode and visible:
                    self.cache_dialogue_roi(snapshot, category)
                if self.afk_mode and prompt:
                    self.cache_e_prompt_roi(snapshot, prompt)

                # Reset retry state when a prompt disappears or the dialogue advances.
                if not prompt and self.e_retry_signature:
                    self.e_retry_signature = ""
                    self.e_retry_count = 0
                    self.e_retry_time = 0.0
                if visible:
                    self.e_retry_signature = ""
                    self.e_retry_count = 0
                    self.e_retry_time = 0.0

                # Reset the latch only after the labelled prompt has vanished.
                if not prompt and self.e_prompt_latched:
                    self.e_prompt_latched = False
                    self.last_e_prompt = ""
                    if self.pending_monitor_interaction:
                        self.pending_monitor_interaction = False
                        self.emit("E prompt disappeared; desk interaction appears to have advanced.")
                elif prompt:
                    # Some task stages replace one labelled E prompt with the
                    # next without a blank frame. Treat a clearly changed
                    # action label as a new interaction, while retaining the
                    # latch across minor OCR variation in the same label.
                    prompt_signature = norm(prompt)
                    if self.e_retry_signature and prompt_signature != self.e_retry_signature:
                        self.e_retry_signature = ""
                        self.e_retry_count = 0
                        self.e_retry_time = 0.0
                    if self.last_e_prompt:
                        similarity = difflib.SequenceMatcher(
                            None, self.last_e_prompt, prompt_signature
                        ).ratio()
                        if similarity < 0.72:
                            self.e_prompt_latched = False
                    self.last_e_prompt = prompt_signature

                if visible:
                    # A dialogue appearing again means the previous labelled
                    # E interaction advanced. Reset even when OCR never caught
                    # a blank frame between two identical Answer Call prompts.
                    if self.e_prompt_latched:
                        self.e_prompt_latched = False
                        self.last_e_prompt = ""
                    # A new non-copy task dialogue begins a new task lifecycle.
                    # The copy response itself is complete and must never
                    # trigger the E prompt that may appear after its dialogue.
                    if category != "copy" and self.copy_task_completed:
                        self.copy_task_completed = False
                        self.copy_task_completed_at = 0.0
                    if self.stable(category, snapshot.text):
                        self.handle_dialogue(snapshot, category)
                else:
                    self.stable_text, self.stable_category, self.stable_count = "", "", 0
                    if not self.pending_monitor_interaction and not prompt:
                        self.last_signature = ""

                # At the desk, email/call prompts still need their E badge and
                # a supported label before opening the next request.
                if prompt and not visible and self.allow_e_prompt(prompt, now):
                    self.handle_e(prompt)

            except pytesseract.pytesseract.TesseractNotFoundError:
                self.log_tesseract_missing()
                self.stop_event.wait(2)
            except RuntimeError as exc:
                self.log_throttled("scan_runtime_error", f"Scan failed; retrying: {exc}")
            except Exception as exc:
                self.log_throttled("scan_error", f"Error while scanning: {exc}")
                self.stop_event.wait(0.7)
            self.wait_for_next_scan(cycle_started)
        # Release the sleep assertion here as well as in stop(): a loop that
        # exits on its own must not leave the machine unable to idle-sleep.
        self.sleep_blocker.stop()
        self.report_stopped()


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("720x610")
        self.root.minsize(620, 520)
        self.events = queue.Queue()
        self.automatic = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Stopped")
        self.current = tk.StringVar(value="No task detected")
        self.assistant = TaskAssistant(self.log, lambda: self.automatic.get())
        self.build_ui()
        self.root.bind("<Configure>", self.on_root_configure, add="+")
        self.root.after(150, self.drain_events)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    @staticmethod
    def rounded_rect_photo(width, height, fill, outline=None, radius=14, border=1):
        scale = 4
        width, height = max(1, int(width)), max(1, int(height))
        image = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        pad = max(1, border * scale // 2)
        x0 = min(pad, width * scale - 1)
        y0 = min(pad, height * scale - 1)
        x1 = max(x0, width * scale - pad - 1)
        y1 = max(y0, height * scale - pad - 1)
        draw.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=min(radius * scale, (x1 - x0) // 2, (y1 - y0) // 2),
            fill=fill,
            outline=outline or fill,
            width=max(1, border * scale),
        )
        image = image.resize((width, height), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(image)

    @staticmethod
    def mix_color(start, end, amount):
        start_rgb = tuple(int(start[index:index + 2], 16) for index in (1, 3, 5))
        end_rgb = tuple(int(end[index:index + 2], 16) for index in (1, 3, 5))
        return "#%02x%02x%02x" % tuple(
            round(a + (b - a) * amount) for a, b in zip(start_rgb, end_rgb)
        )

    def make_rounded_card(self, parent, padding, pady=(0, 0), expand=False):
        card = tk.Canvas(
            parent, height=72, background="#100B1A", highlightthickness=0, bd=0
        )
        content = ttk.Frame(card, style="Card.TFrame", padding=padding)
        inset = 7
        window = card.create_window(inset, inset, anchor="nw", window=content)

        def resize(_event=None):
            width = max(1, card.winfo_width())
            if expand:
                height = max(1, card.winfo_height() - inset * 2)
            else:
                card.itemconfigure(window, width=max(1, width - inset * 2))
                content.update_idletasks()
                height = max(1, content.winfo_reqheight())
                requested = height + inset * 2
                if abs(int(float(card.cget("height"))) - requested) > 1:
                    card.configure(height=requested)
            card.itemconfigure(window, width=max(1, width - inset * 2), height=height)
            background_size = (width, height + inset * 2)
            if getattr(card, "background_size", None) != background_size:
                card.delete("card-bg")
                card.card_image = self.rounded_rect_photo(
                    background_size[0], background_size[1],
                    "#20162D", "#352943", radius=16, border=1
                )
                card.create_image(0, 0, image=card.card_image, anchor="nw", tags="card-bg")
                card.tag_lower("card-bg")
                card.background_size = background_size

        def schedule_resize(_event=None):
            if getattr(card, "resize_pending", False):
                return
            card.resize_pending = True

            def reflow():
                card.resize_pending = False
                resize()

            card.after_idle(reflow)

        card.bind("<Configure>", resize)
        if not expand:
            content.bind("<Configure>", schedule_resize)
        content.reflow = resize
        card.pack(fill="both" if expand else "x", expand=expand, pady=pady)
        return content

    def make_rounded_button(self, parent, label, command, primary=True, width=170):
        height = 38
        canvas = tk.Canvas(
            parent, width=width, height=height, background="#100B1A",
            highlightthickness=0, bd=0, takefocus=True,
        )
        normal = "#8B5CF6" if primary else "#30243E"
        hover = "#7C3AED" if primary else "#403050"
        foreground = "#FFFFFF" if primary else "#E9D5FF"

        def paint(color):
            canvas.current_color = color
            canvas.delete("all")
            canvas.button_image = self.rounded_rect_photo(
                width, height, color, color, radius=14, border=0
            )
            canvas.create_image(0, 0, image=canvas.button_image, anchor="nw")
            canvas.create_text(
                width / 2, height / 2, text=label, fill=foreground,
                font=("Helvetica", 10, "bold"),
            )

        def animate_to(target):
            if getattr(canvas, "animation_id", None):
                try:
                    canvas.after_cancel(canvas.animation_id)
                except tk.TclError:
                    pass
            start = getattr(canvas, "current_color", normal)
            steps = 5

            def tick(step):
                eased = 1 - (1 - step / steps) ** 2
                paint(self.mix_color(start, target, eased))
                if step < steps:
                    canvas.animation_id = canvas.after(18, lambda: tick(step + 1))
                else:
                    canvas.animation_id = None

            tick(1)

        paint(normal)
        canvas.bind("<Enter>", lambda _event: animate_to(hover))
        canvas.bind("<Leave>", lambda _event: animate_to(normal))
        canvas.bind("<Button-1>", lambda _event: command())
        canvas.bind("<Return>", lambda _event: command())
        canvas.bind("<space>", lambda _event: command())
        return canvas

    def build_ui(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        self.root.configure(background="#100B1A")
        style.configure("Root.TFrame", background="#100B1A")
        style.configure("Card.TFrame", background="#20162D")
        style.configure("Badge.TFrame", background="#281A3A")
        style.configure("CardHeading.TLabel", background="#20162D", foreground="#B6A6C9", font=("Helvetica", 9, "bold"))
        style.configure("CardBody.TLabel", background="#20162D", foreground="#E8E0F0", font=("Helvetica", 11))
        style.configure("GuidanceHeading.TLabel", background="#20162D", foreground="#F5ECFF", font=("Helvetica", 10, "bold"))
        style.configure("GuidanceToggle.TLabel", background="#20162D", foreground="#C4B5FD", font=("Helvetica", 9, "bold"))
        style.configure("GuidanceToggleHover.TLabel", background="#20162D", foreground="#F5ECFF", font=("Helvetica", 9, "bold"))
        style.configure("Status.TLabel", background="#281A3A", foreground="#F5ECFF", font=("Helvetica", 15, "bold"))
        style.configure("StatusDot.TLabel", background="#281A3A", foreground="#756487", font=("Helvetica", 13, "bold"))

        outer = ttk.Frame(self.root, style="Root.TFrame", padding=(18, 16, 18, 14))
        self.outer = outer
        outer.pack(fill="both", expand=True)
        background = tk.Canvas(
            outer, background="#100B1A", highlightthickness=0, bd=0,
        )
        self.background_canvas = background
        background.place(x=0, y=0, relwidth=1, relheight=1)
        background.tk.call("lower", background._w)
        star_rng = random.Random(29)
        stars = []
        for index in range(36):
            if index % 2:
                x = star_rng.uniform(0.982, 0.996)
            else:
                x = star_rng.uniform(0.004, 0.018)
            stars.append((x, star_rng.random(), star_rng.choice((0.75, 1.0, 1.25))))

        def draw_app_background(event):
            width, height = max(1, event.width), max(1, event.height)
            scale = 2
            image = Image.new("RGB", (width * scale, height * scale))
            draw = ImageDraw.Draw(image)
            top = (16, 11, 26)
            bottom = (39, 24, 57)
            for y in range(height * scale):
                t = y / max(1, height * scale - 1)
                color = tuple(round(a + (b - a) * t) for a, b in zip(top, bottom))
                draw.line((0, y, width * scale, y), fill=color)
            for sx, sy, radius in stars:
                x, y = round(sx * width * scale), round(sy * height * scale)
                r = max(1, round(radius * scale))
                draw.ellipse((x - r, y - r, x + r, y + r), fill="#4A3A61")
            image = image.resize((width, height), Image.Resampling.LANCZOS)
            self.app_background_image = ImageTk.PhotoImage(image)
            background.delete("background")
            background.create_image(
                0, 0, image=self.app_background_image,
                anchor="nw", tags="background",
            )
            background.tag_lower("background")

        background.bind("<Configure>", draw_app_background)

        header = ttk.Frame(outer, style="Root.TFrame")
        header.pack(fill="x", pady=(0, 12))
        banner = tk.Canvas(header, height=72, highlightthickness=0, bd=0, background="#100B1A")
        banner.pack(fill="x")
        self.banner = banner
        title_item = banner.create_text(20, 21, text=APP_NAME, anchor="w", fill="#FBF8FF", font=("Helvetica", 20, "bold"), tags="banner-text")
        version_item = banner.create_text(0, 21, text=f"v{APP_VERSION}", anchor="w", fill="#C4B5FD", font=("Helvetica", 9, "bold"), tags="banner-text")
        banner.create_text(21, 49, text="Screen-aware task handling", anchor="w", fill="#D0C2DF", font=("Helvetica", 9), tags="banner-text")
        badge_width, badge_height = 112, 36
        self.status_badge_image = self.rounded_rect_photo(
            badge_width, badge_height, "#281A3A", radius=18, border=0
        )
        badge_background = banner.create_image(
            0, 0, image=self.status_badge_image, anchor="nw", tags="status-badge"
        )
        self.status_dot_item = banner.create_oval(
            0, 0, 0, 0, fill="#94A3B8", outline="", tags="status-badge"
        )
        status_text_item = banner.create_text(
            0, 0, text=self.status.get(), anchor="w", fill="#F5ECFF",
            font=("Helvetica", 12, "bold"), tags="status-badge",
        )
        banner.tag_raise("status-badge")
        self.status.trace_add(
            "write", lambda *_: banner.itemconfigure(status_text_item, text=self.status.get())
        )

        restart_width, restart_height = 84, 30
        self.restart_button_normal = self.rounded_rect_photo(
            restart_width, restart_height, "#30243E", radius=15, border=0
        )
        self.restart_button_hover = self.rounded_rect_photo(
            restart_width, restart_height, "#403050", radius=15, border=0
        )
        restart_background = banner.create_image(
            0, 0, image=self.restart_button_normal, anchor="nw", tags="restart-control"
        )
        restart_label = banner.create_text(
            0, 0, text="↻ Restart", anchor="center", fill="#E9D5FF",
            font=("Helvetica", 9, "bold"), tags="restart-control",
        )

        def restart_hover(_event=None):
            banner.itemconfigure(restart_background, image=self.restart_button_hover)

        def restart_leave(_event=None):
            banner.itemconfigure(restart_background, image=self.restart_button_normal)

        banner.tag_bind("restart-control", "<Button-1>", lambda _event: self.restart())
        banner.tag_bind("restart-control", "<Enter>", restart_hover)
        banner.tag_bind("restart-control", "<Leave>", restart_leave)

        def draw_gradient(event):
            banner.delete("gradient")
            width, height = max(1, event.width), max(1, event.height)
            start = (23, 19, 42)
            end = (58, 28, 73)
            scale = 4
            large_width, large_height = width * scale, height * scale
            image = Image.new("RGBA", (large_width, large_height), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            for x in range(large_width):
                ratio = x / max(1, large_width - 1)
                color = tuple(round(a + (b - a) * ratio) for a, b in zip(start, end))
                draw.line((x, 0, x, large_height), fill=(*color, 255))
            mask = Image.new("L", (large_width, large_height), 0)
            ImageDraw.Draw(mask).rounded_rectangle(
                (0, 0, large_width - 1, large_height - 1), radius=17 * scale, fill=255
            )
            image.putalpha(mask)
            image = image.resize((width, height), Image.Resampling.LANCZOS)
            self.banner_image = ImageTk.PhotoImage(image)
            banner.create_image(0, 0, image=self.banner_image, anchor="nw", tags="gradient")
            banner.tag_lower("gradient")
            center_y = event.height / 2
            badge_left = event.width - 18 - badge_width
            banner.coords(badge_background, badge_left, center_y - badge_height / 2)
            banner.coords(self.status_dot_item, badge_left + 12, center_y - 4, badge_left + 20, center_y + 4)
            banner.coords(status_text_item, badge_left + 29, center_y)
            restart_left = badge_left - 10 - restart_width
            banner.coords(restart_background, restart_left, center_y - restart_height / 2)
            banner.coords(restart_label, restart_left + restart_width / 2, center_y)
            title_bounds = banner.bbox(title_item)
            if title_bounds:
                banner.coords(version_item, title_bounds[2] + 10, 21)

        banner.bind("<Configure>", draw_gradient)

        activity = self.make_rounded_card(outer, padding=14)
        ttk.Label(activity, text="CURRENT ACTIVITY", style="CardHeading.TLabel").pack(anchor="w")
        ttk.Label(activity, textvariable=self.current, style="CardBody.TLabel", wraplength=660, justify="left").pack(anchor="w", pady=(6, 0))

        controls = ttk.Frame(outer, style="Root.TFrame")
        controls.pack(fill="x", pady=(10, 8))
        self.make_rounded_button(controls, "Start scanning", self.start, primary=True, width=154).pack(side="left")
        self.make_rounded_button(controls, "Stop", self.stop, primary=False, width=78).pack(side="left", padx=(8, 0))

        mode = self.make_rounded_card(outer, padding=(14, 9), pady=(0, 8))
        mode_controls = ttk.Frame(mode, style="Card.TFrame")
        mode_controls.pack(anchor="w")
        self.auto_switch = tk.Canvas(
            mode_controls, width=46, height=26, background="#20162D",
            highlightthickness=0, bd=0, takefocus=True,
        )
        self.auto_switch.pack(side="left", padx=(0, 10))
        self.auto_switch.bind("<Button-1>", self.toggle_automatic)
        self.auto_switch.bind("<Return>", self.toggle_automatic)
        self.auto_switch.bind("<space>", self.toggle_automatic)
        self.automatic.trace_add("write", self.draw_automatic_switch)
        ttk.Label(mode_controls, text="Automatic actions", style="CardBody.TLabel", font=("Helvetica", 11, "bold")).pack(side="left")
        ttk.Label(mode, text="Turn off to monitor tasks without sending clicks or keys.", style="CardHeading.TLabel").pack(anchor="w", padx=(56, 0), pady=(3, 0))
        self.draw_automatic_switch()

        guidance = self.make_rounded_card(outer, padding=(14, 9), pady=(0, 10))
        self.guidance_card = guidance
        self.guidance_expanded = False
        guidance_header = ttk.Frame(guidance, style="Card.TFrame")
        guidance_header.pack(fill="x")
        guidance_title = ttk.Label(guidance_header, text="HOW IT HANDLES TASKS", style="CardHeading.TLabel")
        guidance_title.pack(side="left")
        self.guidance_toggle = ttk.Label(guidance_header, text="Expand  ⌄", style="GuidanceToggle.TLabel")
        self.guidance_toggle.pack(side="right")
        guidance_view = ttk.Frame(guidance, style="Card.TFrame")
        guidance_view.pack_propagate(False)
        self.guidance_view = guidance_view
        guidance_canvas = tk.Canvas(
            guidance_view, height=142, background="#20162D",
            highlightthickness=0, bd=0,
        )
        self.guidance_canvas = guidance_canvas
        guidance_scrollbar = ModernScrollbar(guidance_view, command=guidance_canvas.yview)
        guidance_canvas.configure(yscrollcommand=guidance_scrollbar.set)
        guidance_canvas.pack(side="left", fill="both", expand=True)
        guidance_scrollbar.pack(side="right", fill="y")
        self.guidance_body = ttk.Frame(guidance_canvas, style="Card.TFrame")
        guidance_window = guidance_canvas.create_window(
            (0, 0), window=self.guidance_body, anchor="nw"
        )

        def resize_guidance_content(_event=None):
            guidance_canvas.configure(scrollregion=guidance_canvas.bbox("all"))

        def resize_guidance_view(event):
            guidance_canvas.itemconfigure(guidance_window, width=event.width)
            for detail_label in self.guidance_detail_labels:
                detail_label.configure(wraplength=max(260, event.width - 30))

        self.guidance_detail_labels = []
        guidance_canvas.bind("<Configure>", resize_guidance_view)
        self.guidance_body.bind("<Configure>", resize_guidance_content)
        guidance_canvas.bind(
            "<MouseWheel>",
            lambda event: guidance_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units"),
        )
        guidance_items = (
            ("Desk requests", "Supported PC restarts, payment and checkout checks, chargebacks, and onboarding reminders get a positive reply. The assistant then waits for a labelled E action prompt."),
            ("Shortcut copy", "For a highlighted-text shortcut question, it selects Ctrl+C and stops; it does not press E."),
    ("Walking tasks", "For printing, copies, reports, shredding, and server or UPS errands, the assistant clicks only a clearly recognized dismissal or non-walking alternative. It never starts the errand or sends E for it."),
            ("Unclear tasks", "Unknown tasks are left untouched rather than guessed."),
            ("Safety", "Turn off Automatic actions for monitor-only mode. Roblox must be frontmost before clicks or keys are sent."),
        )
        for heading, detail in guidance_items:
            item = ttk.Frame(self.guidance_body, style="Card.TFrame")
            item.pack(fill="x", anchor="w", pady=(8, 0))
            ttk.Label(item, text=heading, style="GuidanceHeading.TLabel").pack(anchor="w")
            detail_label = ttk.Label(item, text=detail, style="CardBody.TLabel", wraplength=680, justify="left")
            detail_label.pack(anchor="w", pady=(2, 0))
            self.guidance_detail_labels.append(detail_label)
        self.guidance_toggle.bind("<Button-1>", self.toggle_guidance)
        self.guidance_toggle.bind("<Enter>", lambda _event: self.guidance_toggle.configure(style="GuidanceToggleHover.TLabel"))
        self.guidance_toggle.bind("<Leave>", lambda _event: self.guidance_toggle.configure(style="GuidanceToggle.TLabel"))
        guidance_title.bind("<Button-1>", self.toggle_guidance)
        guidance_header.bind("<Button-1>", self.toggle_guidance)
        # Keep the initial window compact; the detailed guide is one click away.

        log_card = self.make_rounded_card(outer, padding=12, expand=True)
        self.log_card = log_card
        log_header = ttk.Frame(log_card, style="Card.TFrame")
        log_header.pack(fill="x", pady=(0, 8))
        ttk.Label(log_header, text="ACTIVITY LOG", style="CardHeading.TLabel").pack(side="left")
        ttk.Label(log_header, text="Roblox must be the foreground app for actions", style="CardHeading.TLabel").pack(side="right")
        log_body = ttk.Frame(log_card, style="Card.TFrame")
        log_body.pack(fill="both", expand=True)
        self.log_box = tk.Text(
            log_body, height=6, wrap="word", state="disabled", font=("Menlo", 9),
            background="#120D1D", foreground="#E8E0F0", insertbackground="#E8E0F0",
            relief="flat", borderwidth=0, highlightthickness=1,
            highlightbackground="#352943", highlightcolor="#A78BFA", padx=10, pady=9,
        )
        scrollbar = ModernScrollbar(log_body, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scrollbar.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.log_box.tag_configure("time", foreground="#9F8EAF")
        self.log_box.tag_configure("message", foreground="#E8E0F0")

        tk.Label(
            outer,
            text=("Windows screen capture and input access are required."
                  if sys.platform == "win32" else
                  "Needs macOS Screen Recording and Accessibility permissions."),
            background="#100B1A", foreground="#9F8EAF", font=("Helvetica", 9),
            anchor="w", padx=0, pady=0,
        ).pack(anchor="w", pady=(12, 0))

    def log(self, message):
        self.events.put(message)

    def set_status_dot(self, color):
        if hasattr(self, "banner") and hasattr(self, "status_dot_item"):
            self.banner.itemconfigure(self.status_dot_item, fill=color)

    def draw_automatic_switch(self, *_args):
        if not hasattr(self, "auto_switch"):
            return
        target = 1.0 if self.automatic.get() else 0.0
        if not hasattr(self, "switch_position"):
            self.switch_position = target
            self.render_automatic_switch(target)
            return
        if getattr(self.auto_switch, "switch_animation_id", None):
            try:
                self.auto_switch.after_cancel(self.auto_switch.switch_animation_id)
            except tk.TclError:
                pass
        start = self.switch_position
        steps = 6

        def animate(step):
            linear = step / steps
            eased = linear * linear * (3 - 2 * linear)
            position = start + (target - start) * eased
            self.render_automatic_switch(position)
            if step < steps:
                self.auto_switch.switch_animation_id = self.auto_switch.after(
                    16, lambda: animate(step + 1)
                )
            else:
                self.auto_switch.switch_animation_id = None

        animate(1)

    def render_automatic_switch(self, position):
        self.auto_switch.delete("all")
        track = self.mix_color("#392B49", "#8B5CF6", position)
        scale = 4
        image = Image.new("RGBA", (46 * scale, 26 * scale), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((2 * scale, 2 * scale, 44 * scale, 24 * scale), radius=11 * scale, fill=track)
        knob_x = (13 + 20 * position) * scale
        draw.ellipse((knob_x - 8 * scale, 5 * scale, knob_x + 8 * scale, 21 * scale), fill="#FFFFFF")
        image = image.resize((46, 26), Image.Resampling.LANCZOS)
        self.auto_switch_image = ImageTk.PhotoImage(image)
        self.auto_switch.create_image(0, 0, image=self.auto_switch_image, anchor="nw")
        self.switch_position = position

    def toggle_automatic(self, _event=None):
        self.automatic.set(not self.automatic.get())
        return "break"

    def toggle_guidance(self, _event=None):
        if self.guidance_expanded:
            self.guidance_view.pack_forget()
            self.guidance_toggle.configure(text="Expand  ⌄")
            self.guidance_expanded = False
        else:
            available_height = max(54, min(142, self.root.winfo_height() - 520))
            self.guidance_canvas.configure(height=available_height)
            self.guidance_view.configure(height=available_height)
            self.guidance_view.pack(fill="x", pady=(8, 0))
            self.guidance_toggle.configure(text="Collapse  ⌃")
            self.guidance_expanded = True
        self.root.after_idle(self.guidance_card.reflow)
        return "break"

    def on_root_configure(self, event):
        if event.widget is not self.root or not self.guidance_expanded:
            return
        available_height = max(54, min(142, event.height - 520))
        if int(float(self.guidance_canvas.cget("height"))) != available_height:
            self.guidance_canvas.configure(height=available_height)
            self.guidance_view.configure(height=available_height)
            self.root.after_idle(self.guidance_card.reflow)

    def drain_events(self):
        try:
            while True:
                message = self.events.get_nowait()
                alive = bool(self.assistant.thread and self.assistant.thread.is_alive())
                stopping = alive and self.assistant.stop_event.is_set()
                if message == "Stopped.":
                    self.status.set("Stopped")
                    self.set_status_dot("#94A3B8")
                elif stopping:
                    self.status.set("Stopping")
                    self.set_status_dot("#F59E0B")
                else:
                    self.status.set("Running" if alive else "Stopped")
                    self.set_status_dot("#16A34A" if alive else "#94A3B8")
                self.current.set(message)
                self.log_box.configure(state="normal")
                self.log_box.insert("end", time.strftime("[%H:%M:%S] "), "time")
                self.log_box.insert("end", message + "\n", "message")
                # Trim oldest entries so a long session cannot grow the
                # legacy log box without bound.
                self._log_lines = getattr(self, "_log_lines", 0) + 1
                if self._log_lines > 400:
                    self.log_box.delete("1.0", "101.0")
                    self._log_lines -= 100
                self.log_box.see("end")
                self.log_box.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(150, self.drain_events)

    def start(self):
        self.assistant.start()
        self.status.set("Running")
        self.set_status_dot("#16A34A")
        if not self.automatic.get():
            self.log("Monitor-only mode: no clicks or key presses will be sent.")

    def stop(self):
        self.assistant.stop()
        running = bool(self.assistant.thread and self.assistant.thread.is_alive())
        self.status.set("Stopping" if running else "Stopped")
        self.set_status_dot("#F59E0B" if running else "#94A3B8")
        if not running:
            self.current.set("Stopped.")

    def restart(self):
        self.assistant.stop()
        self.status.set("Restarting")
        self.set_status_dot("#F59E0B")
        self.current.set("Stopping the scanner before restart…")
        self.log("Restart requested. Waiting for the scanner to stop.")
        self.root.after(100, self.finish_restart)

    def finish_restart(self):
        thread = self.assistant.thread
        if thread and thread.is_alive():
            self.root.after(100, self.finish_restart)
            return
        os.execv(sys.executable, [sys.executable, *sys.argv])

    def close(self):
        self.assistant.stop()
        self.root.after(250, self.root.destroy)


def main():
    try:
            capture_screen()
    except Exception as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Screen capture unavailable",
            (("Check Windows display permissions and close protected or secure desktops.\n\n"
              if sys.platform == "win32" else
              macos_screen_permission_help() + "\n\n") + str(exc)),
        )
        return
    root = tk.Tk()
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
