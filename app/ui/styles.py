"""
Studio design system: theme tokens and the application stylesheet.

All dark themes share the same neutral charcoal surfaces and differ only in their
accent color; there is one light theme. Rules the stylesheet follows:

- Surfaces are gray. The accent marks selection, focus and the main action only.
- Green / amber / red are reserved for status.
- 6px corners on controls, 10px on panels.

Views read colors through ``get_theme()``; ``get_theme_qss()`` builds the app-wide QSS.
"""

_DARK_NEUTRALS = {
    "is_dark": True,
    "bg_window": "#141416",
    "bg_card": "#1b1b1e",
    "bg_card_alt": "#18181b",
    "bg_input": "#232327",
    "bg_btn": "#232327",
    "bg_btn_hover": "#2d2d32",
    "border": "#2b2b30",
    "border_subtle": "#38383f",
    "text_primary": "#ececee",
    "text_secondary": "#c6c6cd",
    "text_muted": "#9b9ba5",
    "subtle_pill_bg": "#232327",
    "subtle_pill_text": "#c6c6cd",
    "subtle_pill_border": "#38383f",
    "header_start": "#1b1b1e",
    "header_end": "#1b1b1e",
    "header_sub_text": "#9b9ba5",
}


def _dark_theme(theme_id, name, icon, tagline, *, accent, fill, hover, soft, soft_border, text):
    """Charcoal theme with one accent.

    accent: focus rings, sliders and underlines    fill:  solid main button (white text)
    hover:  lighter accent                         soft:  selected background
    soft_border: border of selected items          text:  accent-colored text
    """
    return {
        **_DARK_NEUTRALS,
        "id": theme_id,
        "name": name,
        "icon": icon,
        "tagline": tagline,
        "accent": accent,
        "accent_secondary": fill,
        "accent_hover": hover,
        "accent_gradient": fill,  # flat on purpose; the key is kept for the views that use it
        "bg_btn_secondary": soft,
        "border_accent": soft_border,
        "text_accent": text,
        "active_pill_bg": soft,
        "active_pill_color": text,
    }


STUDIO_THEMES = {
    "obsidian": _dark_theme(
        "obsidian", "Dark Violet", "🟣", "Charcoal studio with a violet accent",
        accent="#7c6cf0", fill="#6a5ae0", hover="#9a8dff",
        soft="#2a2745", soft_border="#4b4583", text="#bdb4ff"),
    "cyber_blue": _dark_theme(
        "cyber_blue", "Dark Blue", "🔵", "Charcoal studio with a blue accent",
        accent="#3d9be0", fill="#1f6fb2", hover="#6bb8f0",
        soft="#1b3246", soft_border="#2f5c80", text="#9fd0f5"),
    "emerald": _dark_theme(
        "emerald", "Dark Green", "🟢", "Charcoal studio with a green accent",
        accent="#2fae80", fill="#16795a", hover="#5cc9a0",
        soft="#18352b", soft_border="#2a6450", text="#92dcc0"),
    "sunset_amber": _dark_theme(
        "sunset_amber", "Dark Amber", "🟠", "Charcoal studio with an amber accent",
        accent="#d9922e", fill="#a35c0c", hover="#eab05c",
        soft="#3a2a16", soft_border="#6f4e22", text="#f0c98a"),
    "canvas_light": {
        "id": "canvas_light",
        "name": "Light",
        "icon": "⚪",
        "tagline": "Clean white studio with a blue accent",
        "is_dark": False,
        "accent": "#2563eb",
        "accent_secondary": "#2563eb",
        "accent_hover": "#1d4ed8",
        "accent_gradient": "#2563eb",
        "bg_window": "#f6f6f7",
        "bg_card": "#ffffff",
        "bg_card_alt": "#f1f1f3",
        "bg_input": "#ffffff",
        "bg_btn": "#ffffff",
        "bg_btn_hover": "#f1f1f3",
        "bg_btn_secondary": "#eaf0fe",
        "border": "#e0e0e4",
        "border_subtle": "#d2d2d8",
        "border_accent": "#b5caf8",
        "text_primary": "#1b1b1f",
        "text_secondary": "#3a3a42",
        "text_muted": "#61616b",
        "text_accent": "#1d4ed8",
        "active_pill_bg": "#eaf0fe",
        "active_pill_color": "#1d4ed8",
        "subtle_pill_bg": "#f1f1f3",
        "subtle_pill_text": "#3a3a42",
        "subtle_pill_border": "#d2d2d8",
        "header_start": "#ffffff",
        "header_end": "#ffffff",
        "header_sub_text": "#61616b",
    },
}


def _asset_url(name: str) -> str:
    """Absolute forward-slash path, safe for the frozen .exe and file associations."""
    try:
        from app.config import get_asset_path
        return str(get_asset_path(name)).replace("\\", "/")
    except Exception:
        return f"assets/{name}"


def get_theme(theme_id_or_dark=None) -> dict:
    """Resolves theme dictionary with backward-compatible aliases and bool/dict support."""
    if isinstance(theme_id_or_dark, dict):
        return theme_id_or_dark
    if isinstance(theme_id_or_dark, bool):
        return STUDIO_THEMES["obsidian"] if theme_id_or_dark else STUDIO_THEMES["canvas_light"]
    if not theme_id_or_dark:
        return STUDIO_THEMES["obsidian"]
    t = str(theme_id_or_dark).lower().strip()
    if t in ["dark", "dark_modern", "obsidian_violet", "default"]:
        t = "obsidian"
    elif t in ["light", "canvas", "modern_light", "canvas_light"]:
        t = "canvas_light"
    elif t in ["blue", "cyber", "midnight", "cyber_blue"]:
        t = "cyber_blue"
    elif t in ["green", "mint", "forest", "emerald"]:
        t = "emerald"
    elif t in ["amber", "sunset", "warm", "gold", "sunset_amber"]:
        t = "sunset_amber"
    return STUDIO_THEMES.get(t, STUDIO_THEMES["obsidian"])


def get_theme_qss(theme_id: str, density: str = "comfortable") -> str:
    """Builds the application stylesheet for a theme and density (comfortable / compact)."""
    t = get_theme(theme_id)
    is_dark = t["is_dark"]
    compact = str(density or "comfortable").lower().strip() == "compact"

    window, card, alt = t["bg_window"], t["bg_card"], t["bg_card_alt"]
    field, btn, btn_h = t["bg_input"], t["bg_btn"], t["bg_btn_hover"]
    line, line2 = t["border"], t["border_subtle"]
    accent, fill = t["accent"], t["accent_secondary"]
    soft, soft_line = t["active_pill_bg"], t["border_accent"]
    text, text2, muted, text_acc = t["text_primary"], t["text_secondary"], t["text_muted"], t["text_accent"]

    ok_fg, ok_bg, ok_bd = ("#6fcf9f", "#1a2f26", "#2b5744") if is_dark else ("#1c7d4f", "#eaf6f0", "#bfe3d0")
    warn_fg, warn_bg, warn_bd = ("#e0b05c", "#33291a", "#5c4a2a") if is_dark else ("#8f5b00", "#fdf4e1", "#edd6a4")
    bad_fg, bad_bg, bad_bd = ("#f08c8c", "#371c1e", "#6b3236") if is_dark else ("#b3261e", "#fdecea", "#f2c2be")
    fill_hover = accent if is_dark else t["accent_hover"]
    handle = "#45454d" if is_dark else "#c9c9d0"
    chevron = _asset_url("chevron_down_dark.svg" if is_dark else "chevron_down_light.svg")

    chevron_up = _asset_url("chevron_up_dark.svg" if is_dark else "chevron_up_light.svg")
    check = _asset_url("check_white.svg")

    ctrl_font = "12px" if compact else "13px"
    small_font = "11px" if compact else "12px"
    btn_pad = "4px 9px" if compact else "6px 12px"
    in_pad = "4px 8px" if compact else "5px 10px"
    tab_pad = "5px 10px" if compact else "7px 14px"
    grp_pad = "12px 8px 8px 8px" if compact else "16px 12px 10px 12px"
    grp_mt = "12px" if compact else "15px"

    return f"""
/* ── Surfaces and text ── */
QWidget {{
    background-color: {window};
    color: {text2};
    font-family: "Segoe UI", "Khmer OS Battambang", "Noto Sans Khmer", "Khmer UI", "Leelawadee UI", sans-serif;
    font-size: 10pt;
    selection-background-color: {fill};
    selection-color: #ffffff;
}}
QDialog {{ background-color: {window}; color: {text}; }}
QToolBar {{
    background-color: {card};
    border-bottom: 1px solid {line};
    padding: 6px;
    spacing: 8px;
}}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QLabel {{ color: {text2}; }}
QLabel:disabled, QCheckBox:disabled {{ color: {muted}; }}
QLabel#headingLabel {{ font-size: 12pt; font-weight: 700; color: {text}; }}
QLabel#genreDescription {{ color: {muted}; font-size: 9pt; }}
QLabel#badgeLabel {{
    background-color: {soft};
    color: {text_acc};
    border: 1px solid {soft_line};
    border-radius: 6px;
    padding: 2px 6px;
    font-size: 9pt;
    font-weight: 600;
}}
QLabel[modernSection="true"] {{
    color: {text};
    font-size: {ctrl_font};
    font-weight: 700;
    background: transparent;
}}
QLabel[modernHint="true"] {{
    color: {muted};
    font-size: {small_font};
    background: transparent;
}}
QLabel[modernBadge="info"] {{
    background-color: {soft};
    color: {text_acc};
    border: 1px solid {soft_line};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: {small_font};
    font-weight: 600;
}}
QLabel[modernBadge="success"] {{
    background-color: {ok_bg};
    color: {ok_fg};
    border: 1px solid {ok_bd};
    border-radius: 6px;
    padding: 3px 8px;
    font-size: {small_font};
    font-weight: 600;
}}

/* ── Panels ── */
QGroupBox {{
    background-color: {card};
    color: {text};
    border: 1px solid {line};
    border-radius: 10px;
    margin-top: {grp_mt};
    padding: {grp_pad};
    font-size: {ctrl_font};
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: {text};
    background-color: {card};
    border-radius: 4px;
}}
QFrame[modernCard="true"] {{
    background-color: {card};
    border: 1px solid {line};
    border-radius: 10px;
}}
QFrame[modernSubCard="true"] {{
    background-color: {alt};
    border: 1px solid {line};
    border-radius: 10px;
}}

/* ── Fields ── */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {field};
    border: 1px solid {line2};
    border-radius: 6px;
    padding: {in_pad};
    font-size: {ctrl_font};
    color: {text};
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {muted}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {accent}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    color: {muted};
    background-color: {alt};
    border: 1px solid {line};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    border: none;
    width: 24px;
}}
QComboBox::down-arrow {{
    image: url("{chevron}");
    width: 12px;
    height: 12px;
    margin-right: 8px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    background: transparent;
    border: none;
    width: 20px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; margin-top: 2px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 2px; }}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {btn_h}; border-radius: 4px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{chevron_up}"); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{chevron}"); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background-color: {card};
    color: {text};
    border: 1px solid {line2};
    selection-background-color: {soft};
    selection-color: {text};
    padding: 4px;
}}
QTextEdit, QPlainTextEdit {{
    background-color: {alt if is_dark else field};
    border: 1px solid {line};
    border-radius: 6px;
    color: {text};
    font-family: "Cascadia Code", "Consolas", "Khmer OS Battambang", monospace;
    font-size: 10pt;
    padding: 10px;
}}
QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {accent}; }}

/* ── Buttons ── */
QPushButton {{
    background-color: {btn};
    color: {text};
    border: 1px solid {line2};
    border-radius: 6px;
    padding: {btn_pad};
    font-size: {ctrl_font};
    font-weight: 600;
}}
QPushButton:hover {{ background-color: {btn_h}; border-color: {muted}; }}
QPushButton:pressed {{ background-color: {line}; }}
QPushButton:disabled {{ background-color: {alt}; border-color: {line}; color: {muted}; }}
QPushButton:checked {{ background-color: {soft}; border-color: {soft_line}; color: {text_acc}; }}
/* Menu buttons already carry a "▾" in their label */
QPushButton::menu-indicator {{ image: none; width: 0px; }}
QPushButton#primaryGenerateButton, QPushButton[modernPrimary="true"], QPushButton[modernSuccess="true"] {{
    background-color: {fill};
    color: #ffffff;
    border: 1px solid {fill};
    font-weight: 700;
}}
QPushButton#primaryGenerateButton {{ font-size: 10pt; padding: 9px 18px; }}
QPushButton#primaryGenerateButton:hover, QPushButton[modernPrimary="true"]:hover, QPushButton[modernSuccess="true"]:hover {{
    background-color: {fill_hover};
    border-color: {fill_hover};
}}
QPushButton#accentButton {{ background-color: {soft}; border: 1px solid {soft_line}; color: {text_acc}; }}
QPushButton#accentButton:hover {{ border-color: {accent}; }}
QPushButton#sectionButton {{
    background-color: transparent;
    border: 1px solid {line2};
    color: {muted};
    padding: 4px 8px;
    font-size: 9pt;
}}
QPushButton#sectionButton:hover {{ background-color: {btn_h}; color: {text}; }}
QPushButton[modernSubtle="true"] {{ background-color: {btn}; color: {text2}; border: 1px solid {line2}; }}
QPushButton[modernSubtle="true"]:hover {{ background-color: {btn_h}; border-color: {muted}; color: {text}; }}

/* Button roles, set with setProperty("kind", …); see ui_kit.set_kind */
QPushButton[kind="primary"] {{ background-color: {fill}; color: #ffffff; border: 1px solid {fill}; }}
QPushButton[kind="primary"]:hover {{ background-color: {fill_hover}; border-color: {fill_hover}; }}
QPushButton[kind="soft"] {{ background-color: {soft}; color: {text_acc}; border: 1px solid {soft_line}; }}
QPushButton[kind="soft"]:hover {{ border-color: {accent}; }}
QPushButton[kind="ghost"] {{ background-color: transparent; color: {text2}; border: 1px solid transparent; }}
QPushButton[kind="ghost"]:hover {{ background-color: {btn_h}; color: {text}; }}
QPushButton[kind="ghost"]:checked {{ background-color: {soft}; color: {text_acc}; border-color: {soft_line}; }}
QPushButton[kind="link"] {{
    background-color: transparent; color: {text_acc}; border: none; padding: 4px 2px; text-align: left;
}}
QPushButton[kind="link"]:hover {{ color: {text}; }}
QPushButton[kind="warn"] {{ background-color: {warn_bg}; color: {warn_fg}; border: 1px solid {warn_bd}; }}
QPushButton[kind="primary"]:disabled, QPushButton[kind="soft"]:disabled, QPushButton[kind="warn"]:disabled {{
    background-color: {alt}; border-color: {line}; color: {muted};
}}
QPushButton[kind="ghost"]:disabled, QPushButton[kind="link"]:disabled {{ color: {muted}; }}

QPushButton[kind="small"], QPushButton[kind="chip"] {{ font-size: {small_font}; font-weight: 500; padding: 3px 9px; }}
QPushButton[kind="chip"] {{ background-color: transparent; color: {text2}; }}
QPushButton[kind="chip"]:hover {{ background-color: {btn_h}; color: {text}; }}
QPushButton[kind="chip"]:checked, QPushButton[kind="small"]:checked {{ background-color: {soft}; color: {text_acc}; border-color: {soft_line}; }}
QPushButton[kind="icon"] {{ background-color: transparent; border: 1px solid transparent; padding: 0px; }}
QPushButton[kind="icon"]:hover {{ background-color: {btn_h}; }}
QPushButton[kind="card"] {{
    background-color: {card}; color: {text}; border: 1px solid {line}; border-radius: 10px;
    padding: 9px 12px; text-align: left; font-weight: 500;
}}
QPushButton[kind="card"]:hover {{ border-color: {muted}; background-color: {btn_h}; }}
QPushButton[kind="card"]:checked {{ background-color: {soft}; border-color: {accent}; color: {text}; }}
QPushButton[kind="stop"] {{ background-color: {bad_bg}; color: {bad_fg}; border: 1px solid {bad_bd}; }}
QPushButton[kind="stop"]:hover {{ border-color: {bad_fg}; }}
QPushButton[kind="danger"] {{ background-color: transparent; color: {bad_fg}; }}
QPushButton[kind="danger"]:hover {{ background-color: {bad_bg}; border-color: {bad_bd}; }}
QPushButton[kind="danger"]:disabled, QPushButton[kind="stop"]:disabled {{
    background-color: transparent; border-color: {line}; color: {muted};
}}

/* Text and panel roles, set with setProperty("role", …); see ui_kit.set_role */
QLabel[role="figure"] {{ font-size: 32px; font-weight: 700; color: {text_acc}; }}
QFrame[role="bar"] {{ background-color: {accent}; border: none; border-radius: 4px; }}
QLabel[role="title"] {{ font-size: 16px; font-weight: 700; color: {text}; }}
QLabel[role="section"] {{ font-size: {ctrl_font}; font-weight: 600; color: {text}; }}
QLabel[role="value"] {{ font-size: {ctrl_font}; color: {text}; }}
QLabel[role="field"] {{ font-size: {small_font}; color: {text2}; }}
QLabel[role="hint"] {{ font-size: {small_font}; color: {muted}; }}
QLabel[role="accent"] {{ font-size: {small_font}; font-weight: 600; color: {text_acc}; }}
QLabel[role="ok"] {{ font-size: {small_font}; font-weight: 600; color: {ok_fg}; }}
QLabel[role="warn"] {{ font-size: {small_font}; font-weight: 600; color: {warn_fg}; }}
QLabel[role="bad"] {{ font-size: {small_font}; font-weight: 600; color: {bad_fg}; }}
QLabel[role^="badge"], QPushButton[kind^="badge"] {{
    background-color: {btn}; color: {text2}; border: 1px solid {line}; border-radius: 6px;
    padding: 2px 8px; font-size: {small_font}; font-weight: 600;
}}
QLabel[role="badge-ok"], QPushButton[kind="badge-ok"] {{ background-color: {ok_bg}; color: {ok_fg}; border-color: {ok_bd}; }}
QLabel[role="badge-warn"], QPushButton[kind="badge-warn"] {{ background-color: {warn_bg}; color: {warn_fg}; border-color: {warn_bd}; }}
QLabel[role="badge-bad"], QPushButton[kind="badge-bad"] {{ background-color: {bad_bg}; color: {bad_fg}; border-color: {bad_bd}; }}
QLabel[role="badge-accent"], QPushButton[kind="badge-accent"] {{ background-color: {soft}; color: {text_acc}; border-color: {soft_line}; }}
QFrame[role="panel"] {{ background-color: {card}; border: 1px solid {line}; border-radius: 10px; }}
QFrame[role="subpanel"] {{ background-color: {alt}; border: 1px solid {line}; border-radius: 6px; }}
QFrame[role="clear"], QWidget[role="clear"], QScrollArea[role="clear"] > QWidget > QWidget {{ background: transparent; border: none; }}
QFrame[role="line"] {{ background-color: {line}; border: none; max-height: 1px; }}

QCheckBox, QRadioButton {{ color: {text2}; spacing: 8px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {muted}; background-color: transparent; }}
QRadioButton::indicator:checked {{ width: 8px; height: 8px; border: 4px solid {accent}; background-color: #ffffff; }}
QCheckBox::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {muted};
    border-radius: 4px;
    background-color: {field};
}}
QCheckBox::indicator:hover {{ border-color: {accent}; }}
QCheckBox::indicator:checked {{ background-color: {fill}; border-color: {fill}; image: url("{check}"); }}
QCheckBox::indicator:disabled {{ border-color: {line2}; background-color: {alt}; }}
QCheckBox::indicator:checked:disabled {{ background-color: {handle}; }}
QCheckBox[modernChip="true"] {{
    background-color: {alt};
    color: {text2};
    border: 1px solid {line2};
    border-radius: 6px;
    padding: 4px 8px;
    font-size: {small_font};
    font-weight: 600;
    spacing: 6px;
}}
QCheckBox[modernChip="true"]:hover {{ border-color: {muted}; color: {text}; }}
QCheckBox[modernChip="true"]:checked {{ background-color: {soft}; color: {text_acc}; border: 1px solid {soft_line}; }}

/* ── Menus and tooltips ── */
QMenu {{
    background-color: {card};
    color: {text};
    border: 1px solid {line2};
    border-radius: 6px;
    padding: 5px;
}}
QMenu::item {{ padding: 6px 16px; border-radius: 4px; background: transparent; }}
QMenu::item:selected {{ background-color: {soft}; color: {text}; }}
QMenu::item:disabled {{ color: {muted}; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 5px 8px; }}
QToolTip {{
    background-color: {card};
    color: {text};
    border: 1px solid {line2};
    padding: 5px 8px;
    font-size: 9pt;
}}

/* ── Tabs ── */
QTabWidget::pane {{
    border: 1px solid {line};
    border-radius: 10px;
    background-color: {card};
    top: -1px;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {muted};
    border: none;
    border-bottom: 2px solid transparent;
    padding: {tab_pad};
    margin-right: 2px;
    font-size: {ctrl_font};
    font-weight: 600;
}}
QTabWidget[role="compact"] QTabBar::tab {{ padding: 6px 6px; margin-right: 0; }}
QTabBar::tab:hover:!selected {{ color: {text}; }}
QTabBar::tab:selected {{ color: {text}; border-bottom: 2px solid {accent}; }}

/* ── Tables and lists ── */
QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{ background-color: {soft}; color: {text}; }}
QTableWidget, QTreeWidget, QListWidget {{
    background-color: {alt if is_dark else field};
    alternate-background-color: {alt};
    color: {text};
    border: 1px solid {line};
    border-radius: 6px;
    gridline-color: {line};
    selection-background-color: {soft};
    selection-color: {text};
    font-size: {small_font};
    outline: none;
}}
QHeaderView::section {{
    background-color: {alt};
    color: {muted};
    border: none;
    border-bottom: 1px solid {line2};
    padding: 5px 7px;
    font-size: {small_font};
    font-weight: 600;
}}

/* ── Sliders, progress, scrollbars, splitters ── */
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {line2}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {text if is_dark else "#ffffff"};
    border: 1px solid {accent};
    width: 14px;
    margin-top: -6px;
    margin-bottom: -6px;
    border-radius: 7px;
}}
QSlider::sub-page:horizontal:disabled, QSlider::add-page:vertical:disabled {{ background: {handle}; }}
QSlider::handle:horizontal:disabled, QSlider::handle:vertical:disabled {{ background: {handle}; border-color: {handle}; }}
QProgressBar {{
    background-color: {alt};
    border: 1px solid {line};
    border-radius: 5px;
    text-align: center;
    color: {text};
    font-weight: 600;
}}
QProgressBar::chunk {{ background-color: {fill if is_dark else soft_line}; border-radius: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px 1px; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 1px 2px; }}
QScrollBar::handle:vertical {{ background: {handle}; min-height: 28px; border-radius: 3px; }}
QScrollBar::handle:horizontal {{ background: {handle}; min-width: 28px; border-radius: 3px; }}
QScrollBar::handle:hover {{ background: {muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background-color: transparent; }}
QSplitter::handle:hover {{ background-color: {accent}; }}
QStatusBar {{
    background-color: {card};
    border-top: 1px solid {line};
    color: {muted};
    font-size: 9pt;
}}
QStatusBar::item {{ border: none; }}
"""
