"""App themes for Radiant Task Assistant.

A theme is a flat set of semantic colour tokens.  The global Qt stylesheet is
generated from those tokens (see ``stylesheet``) and the hand-painted widgets
read the same tokens through ``current_theme``, so a preset changes every
surface in the window, not just the stylesheet.

Seven presets ship: Amethyst (the original violet look, default), Quartz
(light), Ruby, Jade, Sapphire, Obsidian (soft black) and Onyx (true black).
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap

DEFAULT_THEME_KEY = "amethyst"


@dataclass(frozen=True)
class Theme:
    key: str
    label: str
    description: str = ""
    is_light: bool = False
    show_stars: bool = True
    aura_strength: float = 1.0

    # Backdrop
    window_bg: str = "#100B1A"
    backdrop_top: str = "#100B1A"
    backdrop_bottom: str = "#1B1227"
    aura_core: str = "#A879FF"
    aura_mid: str = "#8B5CF6"
    star: str = "#BEA5E1"

    # Surfaces
    header_start: str = "#21172F"
    header_end: str = "#3A1D49"
    card_top: str = "#3A2652"
    card_mid: str = "#281D37"
    card_bottom: str = "#3C234F"
    dialog_bg: str = "#21172F"
    panel_bg: str = "#0D0916"
    well: str = "#120C1C"
    well_hover: str = "#1E142E"
    control: str = "#433052"
    control_hover: str = "#583F6B"
    tab_hover: str = "#6F5189"
    disabled_bg: str = "#231B2B"
    arrow_bg: str = "#382545"
    arrow_hover: str = "#604078"
    combo_hover: str = "#63417E"
    combo_view_bg: str = "#281D37"
    groove: str = "#21172C"
    modal_dim: str = "#0C0814"

    # Lines
    border: str = "#BE9BE1"
    card_border: str = "#BE98EC"
    control_border: str = "#AD8BCD"
    panel_border: str = "#76598F"
    accent_border: str = "#B99BFF"
    radio_border: str = "#9E83B5"
    accent_soft_border: str = "#C9AEFF"

    # Text
    text: str = "#F3ECFA"
    text_hover: str = "#FFFFFF"
    subtitle: str = "#D0C2DF"
    strong: str = "#F0E9F6"
    heading: str = "#F4ECFC"
    detail: str = "#DDD2E9"
    muted: str = "#B6A6C9"
    muted_dim: str = "#A996BB"
    section: str = "#BFAED0"
    tab_text: str = "#D9CDE7"
    tab_active_text: str = "#E8DCFF"
    disabled_text: str = "#786E83"
    button_text: str = "#F2EAF8"
    on_accent: str = "#FFFFFF"
    action_button: str = "#8B5CF6"
    action_button_hover: str = "#9B70FF"
    action_button_pressed: str = "#7445CA"
    action_button_text: str = "#FFFFFF"
    # Progress fills follow the accent unless a theme supplies its own fill.
    progress_fill: str = "#8B5CF6"
    hotkey_text: str = "#D8C5F5"
    log_text: str = "#E8E0F0"
    log_stamp: str = "#9F8EAF"
    combo_item_text: str = "#E8DFF1"
    radio_checked_text: str = "#F6EEFF"
    uptime_icon: str = "#A78BFA"
    uptime_icon_hover: str = "#D8B4FE"
    link: str = "#C4B5FD"

    # Accent
    accent: str = "#8B5CF6"
    accent_hover: str = "#9B70FF"
    accent_pressed: str = "#7445CA"
    accent_light: str = "#C4B5FD"
    accent_soft: str = "#D8B4FE"
    accent_mid: str = "#A879FF"
    accent_dot: str = "#A78BFA"
    accent_deep: str = "#6841A8"
    accent_bright: str = "#E8DCFF"

    # Controls
    glyph: str = "#E8DCFF"
    slider_handle: str = "#F5ECFF"
    slider_handle_hover: str = "#FFFFFF"
    slider_dot_active: str = "#F5ECFF"
    slider_dot: str = "#9B7DB1"
    switch_off: str = "#3C304A"
    switch_thumb: str = "#FFFFFF"
    scrollbar: str = "#76539A"
    scrollbar_hover: str = "#A77BDF"

    # Logo mark: empty logo_tint keeps the original violet artwork.
    logo_tint: str = ""
    logo_dark: str = ""
    logo_light: str = ""


def _rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _mix(first, second, amount):
    """Blend two hex colours; amount 0 returns first, 1 returns second."""
    amount = max(0.0, min(1.0, float(amount)))
    a, b = _rgb(first), _rgb(second)
    return "#%02X%02X%02X" % tuple(
        round(x + (y - x) * amount) for x, y in zip(a, b)
    )


def _rgba(value, alpha):
    red, green, blue = _rgb(value)
    return f"rgba({red}, {green}, {blue}, {int(alpha)})"


def qcolor(value, alpha=255):
    """QColor from a token, with optional alpha (0-255)."""
    color = QColor(value)
    if alpha < 255:
        color.setAlpha(max(0, min(255, int(alpha))))
    return color


def _make_theme(
    key,
    label,
    description,
    *,
    window_bg,
    backdrop_bottom,
    header_start,
    header_end,
    card_top,
    card_mid,
    card_bottom,
    well,
    control,
    control_hover,
    accent,
    accent_hover,
    accent_pressed,
    accent_light,
    accent_deep,
    text,
    muted,
    border,
    control_border,
    star,
    is_light=False,
    show_stars=True,
    aura_strength=1.0,
    **overrides,
):
    """Build a theme from its identity colours, deriving the secondary tokens."""
    accent_soft = _mix(accent_light, "#FFFFFF", 0.25)
    accent_mid = _mix(accent, "#FFFFFF", 0.25)
    accent_bright = _mix(accent_light, "#FFFFFF", 0.45)
    accent_dot = _mix(accent, "#FFFFFF", 0.2)
    tokens = dict(
        key=key,
        label=label,
        description=description,
        is_light=is_light,
        show_stars=show_stars,
        aura_strength=aura_strength,
        window_bg=window_bg,
        backdrop_top=window_bg,
        backdrop_bottom=backdrop_bottom,
        aura_core=accent_mid,
        aura_mid=accent,
        star=star,
        header_start=header_start,
        header_end=header_end,
        card_top=card_top,
        card_mid=card_mid,
        card_bottom=card_bottom,
        dialog_bg=header_start,
        panel_bg=_mix(window_bg, "#000000", 0.15),
        well=well,
        well_hover=_mix(well, accent, 0.1),
        control=control,
        control_hover=control_hover,
        tab_hover=_mix(control, accent_light, 0.3),
        disabled_bg=_mix(control, window_bg, 0.6),
        arrow_bg=_mix(control, header_start, 0.3),
        arrow_hover=_mix(control_hover, accent, 0.15),
        combo_hover=_mix(control_hover, accent, 0.15),
        combo_view_bg=card_mid,
        groove=header_start,
        modal_dim=_mix(window_bg, "#000000", 0.25),
        border=border,
        card_border=border,
        control_border=control_border,
        panel_border=_mix(control_border, window_bg, 0.4),
        accent_border=accent_light,
        radio_border=_mix(control_border, window_bg, 0.2),
        accent_soft_border=accent_soft,
        text=text,
        text_hover="#1A1226" if is_light else "#FFFFFF",
        subtitle=_mix(text, muted, 0.45),
        strong=text,
        heading=text,
        detail=_mix(text, muted, 0.6),
        muted=muted,
        muted_dim=_mix(muted, window_bg, 0.18),
        section=_mix(muted, text, 0.25),
        tab_text=_mix(text, muted, 0.35),
        tab_active_text=accent_deep if is_light else accent_bright,
        disabled_text=_mix(muted, window_bg, 0.45),
        button_text=text,
        on_accent="#FFFFFF" if is_light else "#08090B",
        action_button=accent,
        action_button_hover=accent_hover,
        action_button_pressed=accent_pressed,
        action_button_text="#FFFFFF" if is_light else "#08090B",
        progress_fill=accent,
        hotkey_text=accent_deep if is_light else _mix(accent_soft, text, 0.25),
        log_text=_mix(text, muted, 0.18),
        log_stamp=muted if is_light else _mix(muted, window_bg, 0.15),
        combo_item_text=_mix(text, muted, 0.15),
        radio_checked_text=text,
        uptime_icon=accent_deep if is_light else accent_dot,
        uptime_icon_hover=text if is_light else accent_soft,
        link=accent_light,
        accent=accent,
        accent_hover=accent_hover,
        accent_pressed=accent_pressed,
        accent_light=accent_light,
        accent_soft=accent_soft,
        accent_mid=accent_mid,
        accent_dot=accent_dot,
        accent_deep=accent_deep,
        accent_bright=accent_bright,
        glyph=_mix(text, accent_light, 0.4),
        slider_handle=_mix(text, "#FFFFFF", 0.3),
        slider_handle_hover="#FFFFFF",
        slider_dot_active=_mix(text, "#FFFFFF", 0.3),
        slider_dot=_mix(control_border, window_bg, 0.2),
        switch_off=_mix(control, window_bg, 0.15),
        switch_thumb="#FFFFFF",
        scrollbar=_mix(accent_deep, control_hover, 0.35),
        scrollbar_hover=_mix(accent, "#FFFFFF", 0.2),
        logo_tint=accent,
    )
    tokens.update(overrides)
    for button_token, accent_token in (
        ("action_button", "accent"),
        ("action_button_hover", "accent_hover"),
        ("action_button_pressed", "accent_pressed"),
    ):
        if not tokens[button_token]:
            tokens[button_token] = tokens[accent_token]
    if not tokens["action_button_text"]:
        tokens["action_button_text"] = tokens["on_accent"]
    if not tokens["progress_fill"]:
        tokens["progress_fill"] = tokens["accent"]
    if tokens.get("logo_tint"):
        tint = tokens["logo_tint"]
        tokens.setdefault("logo_dark", _mix(tint, "#000000", 0.45))
        tokens.setdefault("logo_light", _mix(tint, "#FFFFFF", 0.45))
    known = {field.name for field in fields(Theme)}
    unknown = set(tokens) - known
    if unknown:
        raise ValueError(f"Unknown theme tokens: {sorted(unknown)}")
    return Theme(**tokens)


AMETHYST = Theme(
    key="amethyst",
    label="Amethyst",
    description="The original violet starfield.",
)

QUARTZ = _make_theme(
    "quartz",
    "Quartz",
    "Light surfaces with a neutral grey accent.",
    window_bg="#F4F2F8",
    backdrop_bottom="#EDEAF4",
    header_start="#FFFFFF",
    header_end="#EFE9FB",
    card_top="#FFFFFF",
    card_mid="#FAF7FF",
    card_bottom="#F2ECFB",
    well="#EFEBF6",
    control="#E1E1E5",
    control_hover="#CECED5",
    accent="#6F6F7A",
    accent_hover="#81818C",
    accent_pressed="#5A5A65",
    accent_light="#C2C2CC",
    accent_deep="#474751",
    action_button="#96969F",
    action_button_hover="#7F7F89",
    action_button_pressed="#666670",
    action_button_text="#FFFFFF",
    progress_fill="#96969F",
    text="#221A33",
    muted="#6B617D",
    border="#C9BCE4",
    control_border="#C6BBDD",
    star="#000000",
    is_light=True,
    show_stars=True,
    aura_strength=0.35,
    modal_dim="#1A1226",
    switch_off="#CACAD2",
    slider_dot_active="#6F6F7A",
    slider_dot="#B4B4BF",
    slider_handle="#FFFFFF",
    slider_handle_hover="#F5F3FA",
    glyph="#3D3D48",
    link="#55555F",
    panel_border="#CFC6E0",
    logo_tint="#555555",
    logo_dark="#252525",
    logo_light="#A0A0A0",
)

RUBY = _make_theme(
    "ruby",
    "Ruby",
    "Warm crimson accent on a dark rose backdrop.",
    window_bg="#150A0D",
    backdrop_bottom="#241016",
    header_start="#2A1218",
    header_end="#4A1721",
    card_top="#52262E",
    card_mid="#371D23",
    card_bottom="#4F232D",
    well="#150B0D",
    control="#4A2A31",
    control_hover="#6B3A44",
    accent="#F43F5E",
    accent_hover="#FB5C77",
    accent_pressed="#C92745",
    accent_light="#FDA4AF",
    accent_deep="#9F1239",
    text="#FAF0F0",
    muted="#C9A6A6",
    border="#E1A0A6",
    control_border="#CD8B8B",
    logo_tint="#FF3131",
    star="#E8B8C0",
)

JADE = _make_theme(
    "jade",
    "Jade",
    "Emerald accent on a deep green backdrop.",
    window_bg="#08130F",
    backdrop_bottom="#0E211A",
    header_start="#0F261E",
    header_end="#174A36",
    card_top="#1E4A39",
    card_mid="#153027",
    card_bottom="#1C4534",
    well="#071410",
    control="#214439",
    control_hover="#2D5C4D",
    accent="#10B981",
    accent_hover="#22C98F",
    accent_pressed="#0B8A60",
    accent_light="#6EE7B7",
    accent_deep="#065F46",
    text="#EEFAF3",
    muted="#A6C9B8",
    border="#96E1BE",
    control_border="#8BCDAE",
    logo_tint="#39E64E",
    star="#B8E8D0",
)

SAPPHIRE = _make_theme(
    "sapphire",
    "Sapphire",
    "Sky-blue accent on a deep blue backdrop.",
    window_bg="#0A0F1C",
    backdrop_bottom="#111B33",
    header_start="#121C33",
    header_end="#1B2F5A",
    card_top="#22385E",
    card_mid="#182642",
    card_bottom="#1F3357",
    well="#0A0F1C",
    control="#23375C",
    control_hover="#2F4A7A",
    accent="#3B82F6",
    accent_hover="#5B9BFF",
    accent_pressed="#2563EB",
    accent_light="#93C5FD",
    accent_deep="#1D4ED8",
    text="#EEF4FA",
    muted="#A6B8C9",
    border="#9BB8E1",
    control_border="#8BA6CD",
    logo_tint="#315AFF",
    star="#B8D0E8",
)

OBSIDIAN = _make_theme(
    "obsidian",
    "Obsidian",
    "Soft charcoal black with a steel accent.",
    window_bg="#0E0E11",
    backdrop_bottom="#17171B",
    header_start="#1A1A1F",
    header_end="#27272E",
    card_top="#2B2B32",
    card_mid="#1F1F25",
    card_bottom="#292930",
    well="#0C0C0F",
    control="#2B2B33",
    control_hover="#3A3A45",
    accent="#8B93A7",
    accent_hover="#A7AFC2",
    accent_pressed="#6B7285",
    accent_light="#C4CAD8",
    accent_deep="#4B5263",
    text="#F0F0F4",
    muted="#A8A8B4",
    border="#B9B9C6",
    control_border="#A0A0B0",
    star="#C0C0CC",
    aura_strength=0.7,
    logo_tint="#6F6F6F",
)

ONYX = _make_theme(
    "onyx",
    "Onyx",
    "True black surfaces with a graphite accent.",
    window_bg="#000000",
    backdrop_bottom="#000000",
    show_stars=True,
    aura_core="#000000",
    aura_mid="#000000",
    header_start="#000000",
    header_end="#000000",
    card_top="#000000",
    card_mid="#000000",
    card_bottom="#000000",
    well="#050506",
    control="#16161A",
    control_hover="#222228",
    accent="#7C8496",
    accent_hover="#939CAF",
    accent_pressed="#5F6677",
    accent_light="#B4BCCB",
    accent_deep="#4A5060",
    text="#F4F4F6",
    muted="#9E9EA8",
    border="#3A3A44",
    control_border="#34343E",
    star="#FFFFFF",
    aura_strength=0.35,
    logo_tint="#B8B8B8",
    logo_dark="#5F5F5F",
    logo_light="#E8E8E8",
)

THEMES = {
    theme.key: theme
    for theme in (AMETHYST, QUARTZ, OBSIDIAN, ONYX, RUBY, JADE, SAPPHIRE)
}

_current = THEMES[DEFAULT_THEME_KEY]


def current_theme():
    return _current


def normalize_key(key):
    key = str(key or "").strip().lower()
    return key if key in THEMES else DEFAULT_THEME_KEY


def set_current_theme(key):
    """Switch the active theme; returns the key that was applied."""
    global _current
    key = normalize_key(key)
    _current = THEMES[key]
    return key


# ---------------------------------------------------------------------------
# Stylesheets
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r"\[\[(\w+)(?::(\d+))?\]\]")


def _render(template, theme):
    def replace(match):
        name, alpha = match.group(1), match.group(2)
        try:
            value = getattr(theme, name)
        except AttributeError as exc:
            raise KeyError(f"Unknown theme token: {name}") from exc
        return _rgba(value, alpha) if alpha is not None else value

    return _TOKEN_RE.sub(replace, template)


_MAIN_STYLESHEET = """
QMainWindow { background: [[window_bg]]; }
QWidget#backdrop { color: [[text]]; }
QStackedWidget#tabPages { background: transparent; border: 0; }
QWidget#deskPage, QWidget#tabPage, QWidget#changelogPage, QWidget#preReleaseHistoryPage { background: transparent; }
QFrame#header {
    border: 1px solid [[border:85]]; border-radius: 20px;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 [[header_start]], stop:1 [[header_end]]);
}
QFrame#card {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 [[card_top:185]], stop:0.55 [[card_mid:170]], stop:1 [[card_bottom:180]]);
    border: 1px solid [[card_border:125]]; border-radius: 17px;
}
QLabel { color: [[text]]; background: transparent; }
QLabel#appTitle { font-size: 24px; font-weight: 700; }
QLabel#version { color: [[link]]; font-size: 11px; font-weight: 700; padding-bottom: 3px; }
QLabel#subtitle { color: [[subtitle]]; font-size: 11px; }
QLabel#sessionUptime { color: [[muted_dim]]; font-size: 9px; font-weight: 600; }
QLabel#statusBadge { color: [[text]]; background: [[well:145]]; border-radius: 17px; padding: 8px 12px; font-weight: 700; }
QLabel#sectionTitle { color: [[section]]; font-size: 10px; font-weight: 700; }
QLabel#wipBadge { color: [[heading]]; background: [[accent:40]]; border: 1px solid [[accent_border]]; border-radius: 7px; padding: 1px 6px; font-size: 9px; font-weight: 700; }
QLabel#currentText { color: [[strong]]; font-size: 14px; }
QLabel#strongText { color: [[strong]]; font-size: 13px; font-weight: 700; }
QLabel#hotkeyValue { color: [[hotkey_text]]; background: [[well:145]]; border: 1px solid [[control_border:95]]; border-radius: 9px; padding: 6px 9px; font-size: 10px; font-weight: 700; }
QLabel#mutedText, QLabel#footer { color: [[muted]]; font-size: 10px; }
QLabel#guideHeading { color: [[heading]]; font-size: 11px; font-weight: 700; }
QLabel#guideDetail { color: [[detail]]; font-size: 11px; }
QPushButton { color: [[button_text]]; border: 0; border-radius: 13px; padding: 9px 16px; font-weight: 700; }
QPushButton#primaryButton { background: [[action_button]]; color: [[action_button_text]]; min-width: 150px; }
QPushButton#primaryButton:hover { background: [[action_button_hover]]; }
QPushButton#primaryButton:pressed { background: [[action_button_pressed]]; }
QPushButton#soundChooseButton { background: [[control:220]]; min-width: 0; padding: 9px 8px; }
QPushButton#soundChooseButton:hover { background: [[action_button_hover]]; color: [[action_button_text]]; }
QPushButton#soundChooseButton:pressed { background: [[action_button_pressed]]; }
QPushButton#soundCompactButton { background: [[control:220]]; padding: 5px 8px; }
QPushButton#soundCompactButton:hover { background: [[control_hover:235]]; }
QPushButton#soundResetButton { background: [[control:220]]; padding: 0; font-size: 14px; }
QPushButton#soundResetButton:hover { background: [[control_hover:235]]; }
QPushButton#soundResetButton:pressed { background: [[action_button_pressed]]; }
QFrame#soundVolumeWell { background: [[well:145]]; border: 1px solid [[control_border:60]]; border-radius: 12px; }
QSlider#soundVolumeSlider { background: transparent; min-height: 22px; }
QSlider#soundVolumeSlider::groove:horizontal { height: 6px; background: [[groove]]; border: 1px solid [[control_border:90]]; border-radius: 3px; }
QSlider#soundVolumeSlider::sub-page:horizontal { background: [[accent_deep]]; border-radius: 3px; }
QSlider#soundVolumeSlider::add-page:horizontal { background: [[groove]]; border-radius: 3px; }
QSlider#soundVolumeSlider::handle:horizontal { width: 14px; margin: -5px 0; border-radius: 7px; background: [[slider_handle]]; border: 1px solid [[accent_light]]; }
QSlider#soundVolumeSlider::handle:horizontal:hover { background: [[slider_handle_hover]]; border: 2px solid [[accent_light]]; }
QPushButton#secondaryButton { background: [[control:220]]; }
QPushButton#tabButton { background: [[control:100]]; border: 1px solid [[control_border:95]]; color: [[tab_text]]; min-width: 120px; }
QPushButton#tabButton:hover { background: [[tab_hover:140]]; }
QPushButton#activeTab { background: [[accent:40]]; border: 1px solid [[accent_border]]; color: [[tab_active_text]]; min-width: 120px; }
QPushButton#activeTab:hover { background: [[accent:75]]; }
QPushButton#navThemeButton { color: [[muted]]; background: [[control:55]]; border: 1px solid [[control_border:110]]; padding: 3px 10px; font-size: 11px; font-weight: 600; border-radius: 10px; min-width: 0; }
QPushButton#navThemeButton:hover { color: [[text_hover]]; background: [[control:150]]; }
QPushButton#navThemeButton:pressed { background: [[accent:45]]; }
QPushButton#restartButton { background: [[control:220]]; padding: 7px 9px; min-width: 22px; font-size: 11px; }
QPushButton#secondaryButton:hover, QPushButton#restartButton:hover { background: [[control_hover:235]]; }
QPushButton:disabled,
QPushButton#primaryButton:disabled,
QPushButton#secondaryButton:disabled,
QPushButton#soundChooseButton:disabled,
QPushButton#restartButton:disabled {
    color: [[disabled_text]];
    background: [[disabled_bg:220]];
    border: 1px solid [[control_border:45]];
}
QPushButton#textButton { color: [[link]]; background: transparent; padding: 5px 8px; }
QPushButton#textButton:hover { color: [[text_hover]]; background: [[accent:40]]; }
QCheckBox { spacing: 10px; background: transparent; }
QFrame#randomIntervalToggle { background: [[well:70]]; border: 1px solid [[control_border:75]]; border-radius: 19px; }
QFrame#randomIntervalToggle[selected="true"] { background: [[accent:35]]; border: 1px solid [[accent]]; border-radius: 19px; }
QLabel#randomIntervalLabel { color: [[tab_text]]; font-size: 11px; font-weight: 600; background: transparent; }
QSpinBox#numberField { color: [[text]]; background: transparent; border: 0; border-radius: 0; padding: 4px 40px 4px 10px; selection-color: [[on_accent]]; selection-background-color: [[accent]]; }
QSpinBox#repeatCountField { color: [[text]]; background: transparent; border: 0; border-radius: 0; padding: 4px 40px 4px 10px; selection-color: [[on_accent]]; selection-background-color: [[accent]]; }
QSpinBox#numberField QLineEdit, QSpinBox#repeatCountField QLineEdit { color: [[text]]; background: transparent; border: 0; }
QSpinBox#numberField::up-button, QSpinBox#numberField::down-button,
QSpinBox#repeatCountField::up-button, QSpinBox#repeatCountField::down-button { subcontrol-origin: border; width: 36px; height: 17px; margin: 0; padding: 0; border: 0; background: transparent; }
QSpinBox#numberField::up-arrow, QSpinBox#numberField::down-arrow,
QSpinBox#repeatCountField::up-arrow, QSpinBox#repeatCountField::down-arrow { width: 0; height: 0; image: none; }
QComboBox#mouseButtonCombo, QComboBox#jobCombo { color: [[text]]; background: [[well:190]]; border: 1px solid [[control_border:120]]; border-radius: 10px; padding: 4px 34px 4px 10px; selection-background-color: [[accent]]; }
QComboBox#mouseButtonCombo:focus, QComboBox#jobCombo:focus { border: 1px solid [[accent_border]]; }
QComboBox#mouseButtonCombo::drop-down, QComboBox#jobCombo::drop-down { subcontrol-origin: border; subcontrol-position: top right; width: 31px; border: 0; border-left: 1px solid [[control_border:85]]; border-top-right-radius: 9px; border-bottom-right-radius: 9px; background: [[arrow_bg]]; }
QComboBox#mouseButtonCombo::drop-down:hover, QComboBox#jobCombo::drop-down:hover { background: [[combo_hover]]; }
QComboBox#mouseButtonCombo::down-arrow, QComboBox#jobCombo::down-arrow { width: 0; height: 0; image: none; }
QComboBox#mouseButtonCombo QAbstractItemView, QComboBox#jobCombo QAbstractItemView { color: [[text]]; background: [[combo_view_bg]]; border: 1px solid [[control_border:150]]; border-radius: 11px; padding: 5px; outline: 0; selection-background-color: transparent; }
QComboBox#mouseButtonCombo QAbstractItemView::item, QComboBox#jobCombo QAbstractItemView::item { min-height: 34px; padding: 6px 10px; border-radius: 7px; color: [[combo_item_text]]; }
QComboBox#mouseButtonCombo QAbstractItemView::item:hover, QComboBox#jobCombo QAbstractItemView::item:hover { background: [[accent:85]]; }
QComboBox#mouseButtonCombo QAbstractItemView::item:selected, QComboBox#jobCombo QAbstractItemView::item:selected { background: [[accent]]; color: [[on_accent]]; }
QComboBox#jobCombo QAbstractItemView::item:disabled { color: [[disabled_text]]; }
QFrame#repeatModePill { background: transparent; border: 0; border-radius: 14px; }
QFrame#repeatOptionCard { background: [[well:50]]; border: 1px solid [[control_border:75]]; border-radius: 12px; }
QFrame#repeatOptionCard[selected="true"] { background: [[accent:35]]; border-color: [[accent]]; }
QRadioButton#repeatModeOption { color: [[tab_text]]; spacing: 10px; padding: 7px 10px; border: 0; border-radius: 8px; background: transparent; }
QRadioButton#repeatModeOption:checked { color: [[radio_checked_text]]; background: transparent; }
QRadioButton#repeatModeOption::indicator { width: 14px; height: 14px; border: 1px solid [[radio_border]]; border-radius: 7px; background: [[well:180]]; }
QRadioButton#repeatModeOption::indicator:checked { border: 1px solid [[accent_soft_border]]; background: [[accent]]; }
QScrollArea#mainScroll, QScrollArea#tabScroll, QWidget#mainScrollContent { background: transparent; border: 0; }
QScrollArea#guideScroll { background: [[panel_bg:185]]; border: 1px solid [[panel_border:125]]; border-radius: 10px; }
QScrollArea#guideScroll QWidget { background: transparent; border: 0; }
QWidget#guideBody, QWidget#guideItem { background: transparent; }
QTextBrowser#changelogViewer, QTextBrowser#preReleaseHistoryViewer { background: [[panel_bg:185]]; color: [[log_text]]; border: 1px solid [[panel_border:125]]; border-radius: 10px; padding: 10px; font-size: 11px; }
QTextEdit#activityLog { background: [[panel_bg:185]]; color: [[log_text]]; border: 1px solid [[panel_border:125]]; border-radius: 10px; padding: 9px; font-family: Menlo, monospace; font-size: 10px; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 4px 2px; border: none; }
QScrollBar::handle:vertical { background: [[scrollbar]]; border: none; border-radius: 4px; min-height: 30px; margin: 1px; }
QScrollBar::handle:vertical:hover { background: [[scrollbar_hover]]; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; width: 0; border: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; border: none; }
"""


def stylesheet(theme=None):
    """The full application stylesheet for a theme (current theme by default)."""
    return _render(_MAIN_STYLESHEET, theme or _current)


_DIALOG_STYLESHEET = """
QDialog#updatePrompt { background: [[dialog_bg]]; border: 1px solid [[border:120]]; border-radius: 18px; }
QLabel { color: [[text]]; background: transparent; }
QLabel#promptTitle { color: [[heading]]; font-size: 16px; font-weight: 700; }
QLabel#promptDetail { color: [[muted]]; font-size: 11px; }
QPushButton { color: [[button_text]]; border: 0; border-radius: 12px; padding: 8px 12px; font-weight: 700; background: [[control:220]]; }
QPushButton:hover { background: [[control_hover:235]]; }
QPushButton#enableUpdates, QPushButton#installUpdate, QPushButton#confirmButton { background: [[action_button]]; color: [[action_button_text]]; }
QPushButton#enableUpdates:hover, QPushButton#installUpdate:hover, QPushButton#confirmButton:hover { background: [[action_button_hover]]; }
QPushButton#enableUpdates:pressed, QPushButton#installUpdate:pressed, QPushButton#confirmButton:pressed { background: [[action_button_pressed]]; }
QPushButton:disabled,
QPushButton#enableUpdates:disabled,
QPushButton#installUpdate:disabled,
QPushButton#confirmButton:disabled,
QPushButton#secondaryButton:disabled {
    color: [[disabled_text]];
    background: [[disabled_bg:220]];
    border: 1px solid [[control_border:45]];
}
QPushButton:disabled:hover,
QPushButton#enableUpdates:disabled:hover,
QPushButton#installUpdate:disabled:hover,
QPushButton#confirmButton:disabled:hover,
QPushButton#secondaryButton:disabled:hover { background: [[disabled_bg:220]]; }
QPushButton#textAction { color: [[link]]; background: transparent; }
"""


def dialog_stylesheet(extra="", theme=None):
    """Stylesheet shared by the in-window dialogs, plus caller-specific rules."""
    return _render(_DIALOG_STYLESHEET, theme or _current) + (extra or "")


# ---------------------------------------------------------------------------
# Logo mark
# ---------------------------------------------------------------------------

_LOGO_CACHE = {}
_SCALED_LOGO = None


def _app_root():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _scaled_logo_source():
    """Load and downscale the logo once so every theme reuses it."""
    global _SCALED_LOGO
    if _SCALED_LOGO is None:
        source = QImage(str(_app_root() / "assets" / "RTA-transparent.png"))
        if source.isNull():
            _SCALED_LOGO = QImage()
        else:
            _SCALED_LOGO = source.scaled(
                160, 160,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
    return _SCALED_LOGO


def _tint_logo(image, dark, mid, light):
    """Recolour the violet mark into a dark-to-light gradient of one colour.

    The source art carries its shading in its own luminance, so each pixel is
    mapped through a three-stop ramp (dark, mid, light) at the same relative
    brightness. Alpha is preserved. Vectorised through numpy; the old
    per-pixel QColor loop took ~300 ms on first view of each theme.
    """
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    result = QImage(width, height, QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    if width <= 0 or height <= 0:
        return result
    raw = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(height, width, 4)
    blue = raw[..., 0].astype(np.float64)
    green = raw[..., 1].astype(np.float64)
    red = raw[..., 2].astype(np.float64)
    alpha = raw[..., 3]
    visible = alpha > 0
    if not visible.any():
        return result
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    visible_lum = luminance[visible]
    low = float(visible_lum.min())
    high = float(visible_lum.max())
    span = max(1.0, high - low)
    amount = ((luminance - low) / span)[..., None]
    dark_rgb = np.array(_rgb(dark), dtype=np.float64)
    mid_rgb = np.array(_rgb(mid), dtype=np.float64)
    light_rgb = np.array(_rgb(light), dtype=np.float64)
    lower = amount < 0.5
    start = np.where(lower, dark_rgb, mid_rgb)
    end = np.where(lower, mid_rgb, light_rgb)
    progress = np.where(lower, amount * 2.0, (amount - 0.5) * 2.0)
    colors = np.rint(start + (end - start) * progress).astype(np.uint8)
    colors[~visible] = 0
    pixels = np.frombuffer(result.bits(), dtype=np.uint8).reshape(height, width, 4)
    # Format_ARGB32 is laid out blue, green, red, alpha in memory here.
    pixels[..., 0] = colors[..., 2]
    pixels[..., 1] = colors[..., 1]
    pixels[..., 2] = colors[..., 0]
    pixels[..., 3] = np.where(visible, alpha, 0)
    return result


def themed_logo(theme=None):
    """The app mark for a theme: original art for Amethyst, tinted otherwise."""
    theme = theme or _current
    cached = _LOGO_CACHE.get(theme.key)
    if cached is not None:
        return cached
    if not theme.logo_tint:
        source = QImage(str(_app_root() / "assets" / "RTA-transparent.png"))
        pixmap = QPixmap.fromImage(source) if not source.isNull() else QPixmap()
    else:
        scaled = _scaled_logo_source()
        if scaled.isNull():
            pixmap = QPixmap()
        else:
            pixmap = QPixmap.fromImage(
                _tint_logo(scaled, theme.logo_dark, theme.logo_tint, theme.logo_light)
            )
    _LOGO_CACHE[theme.key] = pixmap
    return pixmap
