"""Shared OCR data models and text normalization for Radiant Task Assistant."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class OCRWord:
    text: str
    x: int
    y: int
    w: int
    h: int
    conf: float
    alternatives: tuple[str, ...] = ()

    @property
    def right(self): return self.x + self.w
    @property
    def bottom(self): return self.y + self.h
    @property
    def cx(self): return self.x + self.w / 2
    @property
    def cy(self): return self.y + self.h / 2


@dataclass
class OCRLine:
    text: str
    words: list[OCRWord]
    x: int
    y: int
    w: int
    h: int
    confidence: float

    @property
    def cx(self): return self.x + self.w // 2
    @property
    def cy(self): return self.y + self.h // 2
    @property
    def bottom(self): return self.y + self.h

    def readings(self) -> list[str]:
        """Return the line text plus runner-up readings of its words.

        Engines report their top guess only; for faint italic labels that guess
        is often a garbled variant. Substituting one word at a time with its
        runner-up gives the matchers a second chance without accepting a
        reading that changed every word at once.
        """
        base = [word.text for word in self.words] or [self.text]
        results = [self.text]
        seen = {self.text}
        for index, word in enumerate(self.words):
            for alternative in word.alternatives[:2]:
                tokens = list(base)
                tokens[index] = alternative
                candidate = " ".join(tokens)
                if candidate not in seen:
                    seen.add(candidate)
                    results.append(candidate)
            if len(results) >= 5:
                break
        return results


@dataclass
class OCRSnapshot:
    text: str
    words: list[OCRWord]
    image: np.ndarray
    roi: tuple[int, int, int, int]


@dataclass
class ScanResult:
    """State gathered while resolving one screenshot into a scan outcome."""

    snapshot: Optional[OCRSnapshot] = None
    category: str = "unknown"
    visible: bool = False
    prompt: Optional[str] = None
    prompt_region_checked: bool = False
    fast_ocr_used: bool = False



def norm(value: str) -> str:
    value = value.lower().replace("’", "'").replace("–", "-").replace("—", "-")
    value = re.sub(r"\bi'ii\b", "i'll", value)
    value = value.replace("|", " ")
    value = re.sub(r"[^a-z0-9+'% ]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()



def group_words_into_lines(words: list[OCRWord], min_confidence=15) -> list[OCRLine]:
    usable = [w for w in words if norm(w.text) and w.conf >= min_confidence]
    usable.sort(key=lambda w: (w.cy, w.x))
    groups: list[list[OCRWord]] = []
    for word in usable:
        for group in groups:
            cy = sum(w.cy for w in group) / len(group)
            typical_h = max(10, sum(w.h for w in group) / len(group))
            if abs(word.cy - cy) <= max(9, typical_h * 0.72):
                group.append(word)
                break
        else:
            groups.append([word])
    result = []
    for group in groups:
        group.sort(key=lambda w: w.x)
        x0, y0 = min(w.x for w in group), min(w.y for w in group)
        x1, y1 = max(w.right for w in group), max(w.bottom for w in group)
        result.append(OCRLine(
            " ".join(w.text for w in group), group, x0, y0, x1-x0, y1-y0,
            sum(w.conf for w in group) / len(group)
        ))
    return sorted(result, key=lambda line: (line.y, line.x))

