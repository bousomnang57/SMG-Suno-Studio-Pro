"""
Studio Sidebar: grouped, collapsible left navigation for the 8 studio modes.

Modes are grouped by workflow (Write / Produce / Release). Users can hide the
modes they never use (persisted in config as ``hidden_studio_modes``); hidden
modes stay reachable through their Ctrl+1..8 shortcuts.
"""

from PyQt6.QtWidgets import QFrame, QVBoxLayout, QPushButton, QLabel, QMenu
from PyQt6.QtCore import Qt, QPoint, QSize, pyqtSignal

from app.config import config_manager
from app.ui.icons import line_icon
from app.ui.styles import get_theme

# stack index -> (icon, label, tooltip)
STUDIO_MODES = {
    0: ("wizard", "Wizard", "Easy Songwriting Wizard: 5-step guided roadmap"),
    1: ("visual", "Visual", "Visual Arranger & Suno Formula Studio"),
    2: ("batch", "Batch", "Batch Studio: multi-song album & hit generator"),
    3: ("editor", "Editor", "Lyric Editor Workbench: lyrics, chords & syllable meter"),
    4: ("clone", "Clone", "Song DNA & Meaning Cloner"),
    5: ("suno", "Suno", "Suno Browser Studio: auto-fill & downloads"),
    6: ("master", "Master", "Pro Mastering Studio & Suno Audio Fixer"),
    7: ("distro", "Distro", "DistroKid & TuneCore Auto-Upload Studio"),
}

SIDEBAR_GROUPS = [
    ("Write", [0, 3, 1, 2, 4]),
    ("Produce", [5, 6]),
    ("Release", [7]),
]

EXPANDED_WIDTH = 168
COLLAPSED_WIDTH = 54


class StudioSidebar(QFrame):
    mode_selected = pyqtSignal(int)
    hidden_modes_changed = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("studioSidebar")
        self.mode_buttons = {}
        self._group_labels = []
        self._current_index = 0

        raw_hidden = config_manager.get("hidden_studio_modes", []) or []
        self.hidden_modes = {int(i) for i in raw_hidden if str(i).isdigit() and int(i) in STUDIO_MODES}
        if len(self.hidden_modes) >= len(STUDIO_MODES):
            self.hidden_modes = set()
        self.collapsed = bool(config_manager.get("sidebar_collapsed", False))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(2)

        for group_name, indices in SIDEBAR_GROUPS:
            lbl = QLabel(group_name)
            lbl.setObjectName("sidebarGroupLabel")
            layout.addWidget(lbl)
            self._group_labels.append((lbl, indices))
            for idx in indices:
                _, name, tip = STUDIO_MODES[idx]
                btn = QPushButton()
                btn.setObjectName("sidebarModeButton")
                btn.setCheckable(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFixedHeight(34)
                btn.setIconSize(QSize(18, 18))
                btn.setAccessibleName(name)
                btn.setToolTip(f"{name}: {tip}  [Ctrl+{idx + 1}]")
                btn.clicked.connect(lambda _=False, i=idx: self.mode_selected.emit(i))
                self.mode_buttons[idx] = btn
                layout.addWidget(btn)
            layout.addSpacing(8)

        layout.addStretch(1)

        self.btn_customize = QPushButton()
        self.btn_customize.setObjectName("sidebarFooterButton")
        self.btn_customize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_customize.setFixedHeight(30)
        self.btn_customize.setIconSize(QSize(16, 16))
        self.btn_customize.setToolTip("Choose which modes appear in the sidebar")
        self.btn_customize.clicked.connect(self._show_customize_menu)
        layout.addWidget(self.btn_customize)

        self.btn_collapse = QPushButton()
        self.btn_collapse.setObjectName("sidebarFooterButton")
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setFixedHeight(30)
        self.btn_collapse.setIconSize(QSize(16, 16))
        self.btn_collapse.clicked.connect(self.toggle_collapsed)
        layout.addWidget(self.btn_collapse)

        self._refresh()

    # ── Public API ──
    def set_current(self, index: int):
        self._current_index = index
        for idx, btn in self.mode_buttons.items():
            btn.setChecked(idx == index)

    def first_visible_mode(self) -> int:
        for _, indices in SIDEBAR_GROUPS:
            for idx in indices:
                if idx not in self.hidden_modes:
                    return idx
        return 0

    def set_mode_hidden(self, index: int, hidden: bool):
        if hidden:
            if len(self.hidden_modes | {index}) >= len(STUDIO_MODES):
                return  # always keep at least one mode visible
            self.hidden_modes.add(index)
        else:
            self.hidden_modes.discard(index)
        config_manager.set("hidden_studio_modes", sorted(self.hidden_modes))
        self._refresh()
        self.hidden_modes_changed.emit(sorted(self.hidden_modes))

    def show_all_modes(self):
        self.hidden_modes.clear()
        config_manager.set("hidden_studio_modes", [])
        self._refresh()
        self.hidden_modes_changed.emit([])

    def toggle_collapsed(self):
        self.collapsed = not self.collapsed
        config_manager.set("sidebar_collapsed", self.collapsed)
        self._refresh()
        self.apply_theme()

    # ── Internals ──
    def _refresh(self):
        self.setFixedWidth(COLLAPSED_WIDTH if self.collapsed else EXPANDED_WIDTH)
        for idx, btn in self.mode_buttons.items():
            name = STUDIO_MODES[idx][1]
            btn.setText("" if self.collapsed else f"  {name}")
            btn.setVisible(idx not in self.hidden_modes)
        for lbl, indices in self._group_labels:
            any_visible = any(i not in self.hidden_modes for i in indices)
            lbl.setVisible(any_visible and not self.collapsed)
        hidden_count = len(self.hidden_modes)
        if self.collapsed:
            self.btn_customize.setText("")
            self.btn_collapse.setText("")
            self.btn_collapse.setToolTip("Expand sidebar")
        else:
            suffix = f" · {hidden_count} hidden" if hidden_count else ""
            self.btn_customize.setText(f"  Modes{suffix}")
            self.btn_customize.setToolTip(
                f"Choose which modes appear in the sidebar ({hidden_count} hidden; Ctrl+1..8 still opens them)"
                if hidden_count else "Choose which modes appear in the sidebar")
            self.btn_collapse.setText("  Collapse")
            self.btn_collapse.setToolTip("Collapse sidebar to icons")

    def _show_customize_menu(self):
        menu = QMenu(self)
        title = menu.addAction("Show in sidebar")
        title.setEnabled(False)
        for group_name, indices in SIDEBAR_GROUPS:
            menu.addSeparator()
            for idx in indices:
                name = STUDIO_MODES[idx][1]
                act = menu.addAction(name)
                act.setCheckable(True)
                act.setChecked(idx not in self.hidden_modes)
                act.toggled.connect(lambda checked, i=idx: self.set_mode_hidden(i, not checked))
        menu.addSeparator()
        act_all = menu.addAction("Show all modes")
        act_all.setEnabled(bool(self.hidden_modes))
        act_all.triggered.connect(self.show_all_modes)
        menu.exec(self.btn_customize.mapToGlobal(QPoint(0, -menu.sizeHint().height())))

    def apply_theme(self, theme_key=None):
        if theme_key is not None:
            self._theme_key = theme_key
        t = get_theme(getattr(self, "_theme_key", None))
        muted, text = t["text_muted"], t["text_primary"]
        soft, soft_text = t["active_pill_bg"], t["active_pill_color"]
        align = "center" if self.collapsed else "left"
        pad = "0px" if self.collapsed else "0px 10px"

        for idx, btn in self.mode_buttons.items():
            btn.setIcon(line_icon(STUDIO_MODES[idx][0], muted, soft_text))
        self.btn_customize.setIcon(line_icon("list", muted))
        self.btn_collapse.setIcon(line_icon("expand" if self.collapsed else "collapse", muted))

        self.setStyleSheet(f"""
            QFrame#studioSidebar {{
                background-color: {t["bg_card"]};
                border: none;
                border-right: 1px solid {t["border"]};
            }}
            QLabel#sidebarGroupLabel {{
                color: {muted};
                font-size: 12px;
                padding: 6px 10px 3px 10px;
                background: transparent;
            }}
            QPushButton#sidebarModeButton, QPushButton#sidebarFooterButton {{
                background: transparent;
                border: none;
                border-radius: 6px;
                padding: {pad};
                text-align: {align};
                font-size: 13px;
                font-weight: 500;
                color: {t["text_secondary"]};
            }}
            QPushButton#sidebarFooterButton {{ font-size: 12px; color: {muted}; }}
            QPushButton#sidebarModeButton:hover, QPushButton#sidebarFooterButton:hover {{
                background-color: {t["bg_btn_hover"]};
                color: {text};
            }}
            QPushButton#sidebarModeButton:checked {{
                background-color: {soft};
                color: {soft_text};
                font-weight: 600;
            }}
        """)
