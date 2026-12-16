"""
Studio Sidebar: grouped, collapsible left navigation for the 8 studio modes.

Modes are grouped by workflow (Write / Produce / Release). Users can hide the
modes they never use (persisted in config as ``hidden_studio_modes``); hidden
modes stay reachable through their Ctrl+1..8 shortcuts.
"""

from PyQt6.QtWidgets import QFrame, QVBoxLayout, QPushButton, QLabel, QMenu
from PyQt6.QtCore import Qt, QPoint, pyqtSignal

from app.config import config_manager
from app.ui.styles import get_theme

# stack index -> (icon, label, tooltip)
STUDIO_MODES = {
    0: ("🗺️", "Wizard", "Easy Songwriting Wizard: 5-step guided roadmap"),
    1: ("🎨", "Visual", "Visual Arranger & Suno Formula Studio"),
    2: ("⚡", "Batch", "Batch Studio: multi-song album & hit generator"),
    3: ("✍️", "Editor", "Lyric Editor Workbench: lyrics, chords & syllable meter"),
    4: ("🧬", "Clone", "Song DNA & Meaning Cloner"),
    5: ("🌐", "Suno", "Suno Browser Studio: auto-fill & downloads"),
    6: ("🎛️", "Master", "Pro Mastering Studio & Suno Audio Fixer"),
    7: ("🚀", "Distro", "DistroKid & TuneCore Auto-Upload Studio"),
}

SIDEBAR_GROUPS = [
    ("WRITE", [0, 3, 1, 2, 4]),
    ("PRODUCE", [5, 6]),
    ("RELEASE", [7]),
]

EXPANDED_WIDTH = 160
COLLAPSED_WIDTH = 52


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
                icon, name, tip = STUDIO_MODES[idx]
                btn = QPushButton()
                btn.setObjectName("sidebarModeButton")
                btn.setCheckable(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setFixedHeight(34)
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
        self.btn_customize.setToolTip("Choose which modes appear in the sidebar")
        self.btn_customize.clicked.connect(self._show_customize_menu)
        layout.addWidget(self.btn_customize)

        self.btn_collapse = QPushButton()
        self.btn_collapse.setObjectName("sidebarFooterButton")
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setFixedHeight(30)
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
            icon, name, _ = STUDIO_MODES[idx]
            btn.setText(icon if self.collapsed else f"{icon}  {name}")
            btn.setVisible(idx not in self.hidden_modes)
        for lbl, indices in self._group_labels:
            any_visible = any(i not in self.hidden_modes for i in indices)
            lbl.setVisible(any_visible and not self.collapsed)
        hidden_count = len(self.hidden_modes)
        if self.collapsed:
            self.btn_customize.setText("☰")
            self.btn_collapse.setText("»")
            self.btn_collapse.setToolTip("Expand sidebar")
        else:
            suffix = f" · {hidden_count} hidden" if hidden_count else ""
            self.btn_customize.setText(f"☰ Modes{suffix}")
            self.btn_customize.setToolTip(
                f"Choose which modes appear in the sidebar ({hidden_count} hidden; Ctrl+1..8 still opens them)"
                if hidden_count else "Choose which modes appear in the sidebar")
            self.btn_collapse.setText("«  Collapse")
            self.btn_collapse.setToolTip("Collapse sidebar to icons")

    def _show_customize_menu(self):
        menu = QMenu(self)
        title = menu.addAction("Show in sidebar")
        title.setEnabled(False)
        for group_name, indices in SIDEBAR_GROUPS:
            menu.addSeparator()
            for idx in indices:
                icon, name, _ = STUDIO_MODES[idx]
                act = menu.addAction(f"{icon}  {name}")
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
        bg = t.get("bg_card", "#111526")
        border = t.get("border", "#1e2540")
        text_pri = t.get("text_primary", "#ffffff")
        text_sec = t.get("text_secondary", "#94a3b8")
        text_muted = t.get("text_muted", text_sec)
        hover = t.get("bg_btn_hover", "#222944")
        accent = t.get("accent", "#8b5cf6")
        pill_bg = t.get("active_pill_bg", accent)
        pill_fg = t.get("active_pill_color", "#ffffff")
        align = "center" if self.collapsed else "left"
        self.setStyleSheet(f"""
            QFrame#studioSidebar {{
                background-color: {bg};
                border-right: 1px solid {border};
            }}
            QLabel#sidebarGroupLabel {{
                color: {text_muted};
                font-size: 10px;
                font-weight: 800;
                letter-spacing: 1px;
                padding: 6px 8px 2px 8px;
                background: transparent;
            }}
            QPushButton#sidebarModeButton {{
                background: transparent;
                color: {text_sec};
                border: none;
                border-left: 3px solid transparent;
                border-radius: 6px;
                padding: 0 10px;
                text-align: {align};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#sidebarModeButton:hover {{
                background-color: {hover};
                color: {text_pri};
            }}
            QPushButton#sidebarModeButton:checked {{
                background-color: {pill_bg};
                color: {pill_fg};
                border-left: 3px solid {accent};
                font-weight: 800;
            }}
            QPushButton#sidebarFooterButton {{
                background: transparent;
                color: {text_muted};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 0 8px;
                text-align: {align};
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton#sidebarFooterButton:hover {{
                color: {text_pri};
                border-color: {accent};
            }}
        """)
