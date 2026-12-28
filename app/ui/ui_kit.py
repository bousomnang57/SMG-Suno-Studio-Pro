"""
Shared widget styles for the studio views, built from the theme tokens in ``styles.py``.

Views call these from ``apply_theme()`` instead of writing colors inline, so dark and
light use the same rules: gray controls, one solid main button per screen, and
green / amber / red for status only.
"""

import re

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (
    QComboBox, QGridLayout, QLabel, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionComboBox, QStylePainter, QWidget
)

from app.ui.icons import line_icon

_STATUS_DARK = {
    "ok": ("#6fcf9f", "#1a2f26", "#2b5744"),
    "warn": ("#e6b566", "#33280f", "#5f4a1c"),
    "bad": ("#f08c8c", "#371c1e", "#6b3236"),
}
_STATUS_LIGHT = {
    "ok": ("#1c7d4f", "#eaf6f0", "#bfe3d0"),
    "warn": ("#8f5a00", "#fdf3dc", "#ecd49a"),
    "bad": ("#b3261e", "#fdecea", "#f2c2be"),
}

# Pictographs, dingbats, flags and variation selectors. Arrows and "▾ ✓ ★ ☐ ☑" stay.
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u2604\u2607-\u260F\u2612-\u266C\u2670-\u26FF\u2702-\u2712\u2714-\u27BF"
    "\u23E9-\u23FA\u231A\u231B\u25B6\u25C0\u2B50\u2B55\u200D\uFE0E\uFE0F]+")


def strip_emoji(text: str) -> str:
    """Label text without pictographs, for lists whose data still carries them."""
    return re.sub(r"\s{2,}", " ", _EMOJI.sub(" ", text)).strip()


def tone_colors(t: dict, tone: str) -> tuple:
    """(text, background, border) for ok / warn / bad / accent / neutral."""
    if tone in _STATUS_DARK:
        return (_STATUS_DARK if t["is_dark"] else _STATUS_LIGHT)[tone]
    if tone == "accent":
        return t["text_accent"], t["active_pill_bg"], t["border_accent"]
    return t["text_secondary"], t["subtle_pill_bg"], t["subtle_pill_border"]


def button_qss(t: dict, kind: str = "outline", font: int = 13, pad: str = "4px 11px", extra: str = "") -> str:
    """Button style. kind: primary (one per screen), soft, outline, ghost, danger, stop."""
    text, text2, muted = t["text_primary"], t["text_secondary"], t["text_muted"]
    hover_bg, line = t["bg_btn_hover"], t["border_subtle"]
    fill_hover = t["accent"] if t["is_dark"] else t["accent_hover"]
    bad_fg, bad_bg, bad_line = tone_colors(t, "bad")
    bg, fg, bd, weight, hover = {
        "primary": (t["accent_secondary"], "#ffffff", t["accent_secondary"], 600,
                    f"background: {fill_hover}; border-color: {fill_hover};"),
        "soft": (t["active_pill_bg"], t["active_pill_color"], t["border_accent"], 600, f"border-color: {t['accent']};"),
        "outline": ("transparent", text, line, 500, f"background: {hover_bg}; border-color: {muted};"),
        "ghost": ("transparent", text2, "transparent", 500, f"background: {hover_bg}; color: {text};"),
        "danger": ("transparent", bad_fg, line, 500, f"background: {bad_bg}; border-color: {bad_line};"),
        "stop": (bad_bg, bad_fg, bad_line, 600, f"border-color: {bad_fg};"),
    }[kind]
    return f"""
        QPushButton, QToolButton {{
            background: {bg}; color: {fg}; border: 1px solid {bd}; border-radius: 6px;
            font-size: {font}px; font-weight: {weight}; padding: {pad}; {extra}
        }}
        QPushButton:hover, QToolButton:hover {{ {hover} }}
        QPushButton:checked, QToolButton:checked {{
            background: {t['active_pill_bg']}; color: {t['active_pill_color']}; border-color: {t['border_accent']};
        }}
        QPushButton:disabled, QToolButton:disabled {{
            background: {'transparent' if kind != 'primary' else t['bg_btn']}; color: {t['border_subtle'] if t['is_dark'] else '#a5a5ae'};
            border-color: {t['border'] if kind != 'ghost' else 'transparent'};
        }}
        QToolButton::menu-indicator {{ image: none; width: 0px; }}
    """


def field_qss(t: dict, font: int = 13, pad: str = "3px 8px", extra: str = "") -> str:
    """Line edits, combos and spin boxes."""
    return f"""
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
            background: {t['bg_input']}; color: {t['text_primary']}; border: 1px solid {t['border_subtle']};
            border-radius: 6px; padding: {pad}; font-size: {font}px; font-weight: 400; {extra}
        }}
        QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {t['text_muted']}; }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {t['accent']}; }}
        QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
            color: {t['text_muted']}; background: {t['bg_card_alt']}; border-color: {t['border']};
        }}
    """


def text_qss(t: dict, role: str = "body", extra: str = "") -> str:
    """Label text. role: title, section, body, hint, accent."""
    size, weight, color = {
        "title": (16, 700, t["text_primary"]),
        "section": (13, 600, t["text_primary"]),
        "body": (13, 400, t["text_secondary"]),
        "hint": (12, 400, t["text_muted"]),
        "accent": (12, 600, t["text_accent"]),
    }[role]
    return f"color: {color}; font-size: {size}px; font-weight: {weight}; background: transparent; border: none; {extra}"


def badge_qss(t: dict, tone: str = "neutral", font: int = 12, selector: str = "") -> str:
    """Small status label. Pass a selector (e.g. "QPushButton") for clickable badges."""
    fg, bg, bd = tone_colors(t, tone)
    body = (f"background: {bg}; color: {fg}; border: 1px solid {bd}; border-radius: 6px; "
            f"padding: 2px 8px; font-size: {font}px; font-weight: 600;")
    if not selector:
        return body
    return f"{selector} {{ {body} }} {selector}:hover {{ border-color: {fg}; }}"


def panel_qss(t: dict, name: str, surface: str = "bg_card", border: bool = True, radius: int = 10) -> str:
    """Frame surface, scoped to an object name so children keep their own look."""
    line = f"1px solid {t['border']}" if border else "none"
    return f"QFrame#{name} {{ background: {t[surface]}; border: {line}; border-radius: {radius}px; }}"


def set_icon(btn, name: str, t: dict, size: int = 16, color: str | None = None) -> None:
    """Theme-tinted line icon on a button, with a little space before the label if it has one."""
    gap = 0.25 if btn.text() else 0
    solid = btn.property("kind") in ("primary", "stop")
    btn.setIcon(line_icon(name, color or ("#ffffff" if solid else t["text_muted"]), t["active_pill_color"], gap))
    btn.setIconSize(QSize(round(size * (1 + gap)), size))


def set_label_icon(label, name: str, t: dict, size: int = 28) -> None:
    """Accent line icon shown in a label (dialog headers, empty artwork)."""
    label.setText("")
    label.setPixmap(line_icon(name, t["active_pill_color"]).pixmap(QSize(size, size)))


class _PlainTextDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.text = strip_emoji(option.text)


class PlainCombo(QComboBox):
    """Combo box that shows its entries without pictographs.

    Only the display changes: ``currentText()`` keeps the full entry, which presets,
    prompts and saved settings rely on.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setItemDelegate(_PlainTextDelegate(self))

    def paintEvent(self, _event):
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        option.currentText = strip_emoji(option.currentText)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)


class ElidedLabel(QLabel):
    """One-line label that ends in "…" when space is short instead of widening its panel."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        shown = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(QRect(0, 0, self.width(), self.height()),
                         int(self.alignment() | Qt.AlignmentFlag.AlignVCenter), shown)


def _set_look(widget, name: str, value: str) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_kind(btn, kind: str) -> None:
    """Give a button a role from the app theme.

    primary, soft, ghost, link, warn, danger, stop, small, chip, icon, card, badge, badge-ok … or "" (outlined).
    """
    _set_look(btn, "kind", kind)


def set_role(widget, role: str) -> None:
    """Give a label or frame a role from the app theme.

    Labels: title, section, value, field, hint, accent, ok, warn, bad, badge, badge-ok, badge-warn, badge-bad,
    badge-accent. Frames: panel, subpanel, clear, line.
    """
    _set_look(widget, "role", role)


def button_text(text: str) -> str:
    """Data text for a button: no pictographs, and "&" shown instead of read as a shortcut."""
    return strip_emoji(text).replace("&", "&&")


class CardGrid(QWidget):
    """Grid of equal buttons that uses as many columns as fit, so it never runs off the panel."""

    def __init__(self, min_width: int, max_cols: int, spacing: int = 6, parent=None):
        super().__init__(parent)
        self._min_width, self._max_cols, self._cols = min_width, max_cols, 0
        self._cards = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        set_role(self, "clear")

    def add(self, card) -> None:
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._cards.append(card)
        self._cols = 0
        self._arrange()

    def minimumSizeHint(self) -> QSize:
        return QSize(self._min_width, super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def _arrange(self) -> None:
        gap = self._grid.spacing()
        cols = max(1, min(self._max_cols, (self.width() + gap) // (self._min_width + gap)))
        if cols == self._cols:
            return
        self._cols = cols
        for i, card in enumerate(self._cards):
            self._grid.addWidget(card, i // cols, i % cols)
        for c in range(self._max_cols):
            self._grid.setColumnStretch(c, 1 if c < cols else 0)
        self.updateGeometry()
