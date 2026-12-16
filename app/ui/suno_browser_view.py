"""
6th Studio Tab: Embedded Suno Browser & Auto-Fill Workstation (🌐 Suno).
Provides persistent multi-account login profiles, 1-click React-compatible Title/Style/Lyrics/Exclude
auto-fill into suno.com/create, Batch Studio Pro queue docking, pre-flight style limit trimming,
and automatic MP3/WAV download naming with 1-click Editor Stem Player auditioning.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QLineEdit, QPlainTextEdit, QFrame, QComboBox, QCheckBox,
    QSplitter, QGridLayout, QApplication, QStackedWidget,
    QInputDialog, QMessageBox, QMenu, QScrollArea, QWidgetAction
)
from PyQt6.QtCore import Qt, QUrl, QTimer, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QAction

from app.account_profile_manager import (
    AccountProfileStore,
    DEFAULT_SUNO_ACCOUNTS,
    build_isolated_web_profile,
    create_isolated_popup_page,
    flush_and_shutdown_sessions,
)
from app.config import config_manager
from app.distro_packager import _CHORD_TAG_RE
from app.ui.styles import get_theme


SUNO_MORE_OPTION_PRESETS: Dict[str, Dict[str, object]] = {
    "Human Hit Radio (Recommended)": {
        "exclude": "auto-tune, robotic vocals, metallic fizz, harsh sibilance, lo-fi mud, over-compressed, heavy reverb wash, repetitive loop",
        "vocal_gender": "Auto",
        "duration": "Auto",
        "max_mode": "On",
        "weirdness": 30,
        "style_influence": 75,
        "variety": "Normal",
        "personalize": "Off",
    },
    "Acoustic / Khmer Soul Ballad": {
        "exclude": "harsh distortion, trap hi-hats, EDM drop, auto-tune, robotic vocals, metallic fizz, club kick",
        "vocal_gender": "Auto",
        "duration": "Auto",
        "max_mode": "On",
        "weirdness": 20,
        "style_influence": 75,
        "variety": "Tight",
        "personalize": "Off",
    },
    "Modern Pop / Trap Anthem": {
        "exclude": "muffled bass, clipping, off-beat drums, metallic screech, flat vocals, harsh static",
        "vocal_gender": "Auto",
        "duration": "Auto",
        "max_mode": "On",
        "weirdness": 35,
        "style_influence": 70,
        "variety": "Normal",
        "personalize": "Off",
    },
    "Creative Experimental Blend": {
        "exclude": "clipping, harsh static, muddy sub",
        "vocal_gender": "Auto",
        "duration": "Auto",
        "max_mode": "On",
        "weirdness": 60,
        "style_influence": 50,
        "variety": "High",
        "personalize": "Off",
    },
}


class SunoBrowserView(QWidget):
    """Embedded Suno AI Browser & 1-Click Auto-Fill Workstation."""

    load_audio_into_editor_requested = pyqtSignal(str)
    load_audio_into_master_requested = pyqtSignal(str)
    open_floating_hud_requested = pyqtSignal()
    pull_from_studio_requested = pyqtSignal()
    open_link_downloader_requested = pyqtSignal(str)  # initial_url
    import_lyrics_requested = pyqtSignal(str, str)  # title, lyrics
    toggle_fullscreen_requested = pyqtSignal(bool)  # is_fullscreen
    auto_queue_master_requested = pyqtSignal(str)
    import_all_suno_downloads_requested = pyqtSignal()

    def __init__(self, parent=None, theme_key: str = "obsidian"):
        super().__init__(parent)
        self.theme_key = theme_key
        self._is_fullscreen_active: bool = False
        self._pre_fs_dock_visible: bool = True
        self.tracks: List[Dict] = [{
            "title": "Untitled Song",
            "style_prompt": "",
            "lyrics": "",
            "negative_prompt": "",
        }]
        self.current_index: int = 0
        self.on_track_done: Optional[Callable[[Dict], None]] = None
        self.on_tracks_saved: Optional[Callable[[], None]] = None
        self._loading_track: bool = False
        self._track_autosave_timer = QTimer(self)
        self._track_autosave_timer.setSingleShot(True)
        self._track_autosave_timer.setInterval(450)
        self._track_autosave_timer.timeout.connect(lambda: self._save_current_track_edits(persist=True))
        self.last_downloaded_audio_path: str = ""
        self._last_js_executed: str = ""
        self._zoom_factor: float = 1.0
        self._pending_autofill: Optional[tuple] = None  # (mode, auto_create)
        self._pending_pass2_args: Optional[dict] = None

        self.account_store = AccountProfileStore(
            namespace="Suno",
            config_accounts_key="suno_accounts",
            config_active_id_key="suno_active_account_id",
            config_legacy_slot_key="suno_active_account_slot",
            base_dir=Path.home() / ".lyric_ai_writer" / "suno_web_profiles",
            defaults=DEFAULT_SUNO_ACCOUNTS,
        )
        self.account_slots: List[str] = self.account_store.account_names
        self.current_account_id: str = self.account_store.active_id
        self.current_account_slot: str = self.account_store.active_name

        self.browser_stack: Optional[QStackedWidget] = None
        self._account_sessions: Dict[str, Dict[str, object]] = {}
        self.web_view = None
        self.web_profile = None
        self.web_page = None
        self._browser_initialized = False

        self._init_ui()
        self.apply_theme(theme_key)
        self._restore_tracks_state()
        self._load_current_track()

    def _downloads_dir(self) -> Path:
        d = Path.home() / ".lyric_ai_writer" / "suno_downloads"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _profile_dir(self, slot_name_or_id: str) -> Path:
        return self.account_store.profile_dir(slot_name_or_id)

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 6)
        root.setSpacing(5)

        # ── 1. Top Browser & Account Navigation Bar ──
        self.nav_bar = QFrame()
        self.nav_bar.setObjectName("sunoNavBar")
        self.nav_bar.setFixedHeight(36)
        nav = QHBoxLayout(self.nav_bar)
        nav.setContentsMargins(8, 3, 8, 3)
        nav.setSpacing(6)

        self.btn_toggle_dock = QPushButton("◀ Dock")
        self.btn_toggle_dock.setCheckable(True)
        self.btn_toggle_dock.setChecked(True)
        self.btn_toggle_dock.setFixedHeight(26)
        self.btn_toggle_dock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_dock.setToolTip("Show / Hide Left Song & Queue Control Dock")
        self.btn_toggle_dock.clicked.connect(self._toggle_left_dock)
        nav.addWidget(self.btn_toggle_dock)

        self.lbl_acct = QLabel("👤")
        nav.addWidget(self.lbl_acct)

        self.combo_account = QComboBox()
        self.combo_account.setFixedHeight(26)
        self.combo_account.setMinimumWidth(88)
        self.combo_account.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_account.setMinimumContentsLength(6)
        self.combo_account.setToolTip("Switch persistent Suno login profile (each account keeps isolated signed-in cookies)")
        self.combo_account.currentIndexChanged.connect(self._on_account_combo_changed)
        nav.addWidget(self.combo_account)

        self.btn_account_add = QPushButton("＋")
        self.btn_account_add.setFixedSize(26, 26)
        self.btn_account_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_account_add.setToolTip("Add new isolated Suno account profile")
        self.btn_account_add.clicked.connect(self._prompt_add_account)
        nav.addWidget(self.btn_account_add)

        self.btn_nav_create = QPushButton("🎵 Create")
        self.btn_nav_create.setFixedHeight(26)
        self.btn_nav_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_create.setToolTip("Navigate to https://suno.com/create")
        self.btn_nav_create.clicked.connect(lambda: self.navigate_to("https://suno.com/create"))
        nav.addWidget(self.btn_nav_create)

        self.btn_nav_library = QPushButton("📚 Library")
        self.btn_nav_library.setFixedHeight(26)
        self.btn_nav_library.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_library.setToolTip("Navigate to https://suno.com/me")
        self.btn_nav_library.clicked.connect(lambda: self.navigate_to("https://suno.com/me"))
        nav.addWidget(self.btn_nav_library)

        self.btn_nav_reload = QPushButton("🔄")
        self.btn_nav_reload.setFixedSize(28, 26)
        self.btn_nav_reload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_reload.setToolTip("Reload current Suno page")
        self.btn_nav_reload.clicked.connect(self._reload_page)
        nav.addWidget(self.btn_nav_reload)

        self.txt_url = QLineEdit("https://suno.com/create")
        self.txt_url.setFixedHeight(26)
        self.txt_url.setMinimumWidth(90)
        self.txt_url.returnPressed.connect(lambda: self.navigate_to(self.txt_url.text().strip()))
        nav.addWidget(self.txt_url, stretch=1)

        self.btn_download_link = QPushButton("📥 Link DL")
        self.btn_download_link.setFixedHeight(26)
        self.btn_download_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_link.setToolTip("Download Suno song by link (MP3, MP4 Video, Cover Art) [Ctrl+Shift+D]")
        self.btn_download_link.clicked.connect(lambda: self.open_link_downloader_requested.emit(self.txt_url.text() if "song/" in self.txt_url.text() else ""))
        nav.addWidget(self.btn_download_link)

        self.btn_float_hud = QPushButton("📌 HUD")
        self.btn_float_hud.setFixedHeight(26)
        self.btn_float_hud.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_float_hud.setToolTip("Pop out Always-On-Top Floating Quick-Paste HUD [Ctrl+U]")
        self.btn_float_hud.clicked.connect(self.open_floating_hud_requested.emit)
        nav.addWidget(self.btn_float_hud)

        # Grouped Secondary Browser & Account Menu (Plan, Rename/Delete Account, Zoom, External Browser)
        self.btn_nav_tools = QPushButton("🧰 ▾")
        self.btn_nav_tools.setFixedHeight(26)
        self.btn_nav_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_tools.setToolTip("Browser Tools: Suno Plan, Account Rename/Delete, Page Zoom & External Browser")
        nav_tools_menu = QMenu(self)

        act_plan = nav_tools_menu.addAction("💳 Open Suno Plan / Credits (suno.com/account)")
        act_plan.triggered.connect(lambda: self.navigate_to("https://suno.com/account"))
        act_ext = nav_tools_menu.addAction("↗ Open Current Page in External Browser")
        act_ext.triggered.connect(self._open_external_browser)
        nav_tools_menu.addSeparator()

        act_ren = nav_tools_menu.addAction("✎ Rename Current Suno Account")
        act_ren.triggered.connect(self._prompt_rename_account)
        self.act_account_delete = nav_tools_menu.addAction("🗑 Delete Current Suno Account")
        self.act_account_delete.triggered.connect(self._prompt_delete_account)
        nav_tools_menu.addSeparator()

        zoom_widget = QWidget()
        zoom_row = QHBoxLayout(zoom_widget)
        zoom_row.setContentsMargins(10, 4, 10, 4)
        zoom_row.setSpacing(6)
        zoom_row.addWidget(QLabel("Zoom:"))
        self.btn_zoom_out = QPushButton("-")
        self.btn_zoom_out.setFixedSize(26, 24)
        self.btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(lambda: self._adjust_zoom(-0.1))
        zoom_row.addWidget(self.btn_zoom_out)
        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(40)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_zoom.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        zoom_row.addWidget(self.lbl_zoom)
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedSize(26, 24)
        self.btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(lambda: self._adjust_zoom(0.1))
        zoom_row.addWidget(self.btn_zoom_in)
        btn_zoom_reset = QPushButton("100%")
        btn_zoom_reset.setFixedHeight(24)
        btn_zoom_reset.clicked.connect(lambda: self._adjust_zoom(1.0 - self._zoom_factor))
        zoom_row.addWidget(btn_zoom_reset)
        zoom_action = QWidgetAction(self)
        zoom_action.setDefaultWidget(zoom_widget)
        nav_tools_menu.addAction(zoom_action)

        self.btn_nav_tools.setMenu(nav_tools_menu)
        nav.addWidget(self.btn_nav_tools)

        self.btn_account_rename = None
        self.btn_account_delete = None
        self.btn_nav_account = None
        self.btn_open_ext = None
        self._rebuild_account_combo()

        self.btn_fullscreen = QPushButton("⛶ Full")
        self.btn_fullscreen.setFixedHeight(26)
        self.btn_fullscreen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fullscreen.setToolTip("Toggle Full Screen for Suno website (Press F11 or Esc to exit)")
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen_view)
        nav.addWidget(self.btn_fullscreen)

        root.addWidget(self.nav_bar)

        # ── 2. Split-Pane Workbench: Left Auto-Fill Dock | Right Embedded Suno Browser ──
        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Dock Card (Pinned Header + Scrollable Body so 100% of fields & More Options fit cleanly on 720p screens)
        self.dock_card = QFrame()
        self.dock_card.setObjectName("sunoDockCard")
        self.dock_card.setMinimumWidth(290)
        self.dock_card.setMaximumWidth(430)
        dock_outer = QVBoxLayout(self.dock_card)
        dock_outer.setContentsMargins(6, 5, 6, 5)
        dock_outer.setSpacing(4)

        self.dock_scroll = QScrollArea()
        self.dock_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.dock_scroll.setWidgetResizable(True)
        self.dock_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.dock_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }")
        dock_scroll_content = QWidget()
        d_layout = QVBoxLayout(dock_scroll_content)
        d_layout.setContentsMargins(2, 0, 4, 2)
        d_layout.setSpacing(5)

        # Source & Queue Header
        src_row = QHBoxLayout()
        src_row.setSpacing(4)
        self.lbl_source_mode = QLabel("🎵 Active Studio Song")
        self.lbl_source_mode.setStyleSheet("font-size: 11.5px; font-weight: 800;")
        src_row.addWidget(self.lbl_source_mode, stretch=1)

        self.btn_sync_from_studio = QPushButton("🔄 Sync Studio")
        self.btn_sync_from_studio.setFixedHeight(22)
        self.btn_sync_from_studio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sync_from_studio.setToolTip("Pull latest song or Batch Queue from Studio views")
        self.btn_sync_from_studio.clicked.connect(self.pull_from_studio_requested.emit)
        src_row.addWidget(self.btn_sync_from_studio)
        d_layout.addLayout(src_row)

        self.lbl_account_credits = QLabel("")
        self.lbl_account_credits.setWordWrap(True)
        self.lbl_account_credits.setStyleSheet("font-size: 10px; font-weight: 800; padding: 2px 6px; border-radius: 5px;")
        d_layout.addWidget(self.lbl_account_credits)

        # Queue Navigation Bar (Prev / Pos / Next + Direct Track Selector with Auto-Save)
        self.queue_nav_frame = QFrame()
        self.queue_nav_frame.setObjectName("sunoQueueNavFrame")
        qn_outer = QVBoxLayout(self.queue_nav_frame)
        qn_outer.setContentsMargins(4, 3, 4, 3)
        qn_outer.setSpacing(3)

        qn_layout = QHBoxLayout()
        qn_layout.setContentsMargins(0, 0, 0, 0)
        qn_layout.setSpacing(4)

        self.btn_prev = QPushButton("◀ Prev")
        self.btn_prev.setFixedHeight(22)
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.clicked.connect(self._prev_track)
        qn_layout.addWidget(self.btn_prev)

        self.lbl_queue_pos = QLabel("Track 1 / 1")
        self.lbl_queue_pos.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_queue_pos.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        qn_layout.addWidget(self.lbl_queue_pos, stretch=1)

        self.btn_next = QPushButton("Next ▶")
        self.btn_next.setFixedHeight(22)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.clicked.connect(self._next_track)
        qn_layout.addWidget(self.btn_next)
        qn_outer.addLayout(qn_layout)

        self.combo_track_select = QComboBox()
        self.combo_track_select.setFixedHeight(22)
        self.combo_track_select.setToolTip("Select any track in the queue (auto-saves edits on switch)")
        self.combo_track_select.currentIndexChanged.connect(self._on_track_selector_changed)
        qn_outer.addWidget(self.combo_track_select)
        d_layout.addWidget(self.queue_nav_frame)

        # Primary 1-Click Auto-Fill All Button
        self._autofill_all_btn_label = "⚡ Auto-Fill All (Title + Style + Lyrics)"
        self.btn_autofill_all = QPushButton(self._autofill_all_btn_label)
        self.btn_autofill_all.setFixedHeight(32)
        self.btn_autofill_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_autofill_all.setToolTip("Automatically switch Suno to Custom mode and auto-fill Title, Style, Clean Lyrics, Exclude & More Options (fill-only, does NOT click Create)")
        self.btn_autofill_all.clicked.connect(lambda: self.autofill_all_to_suno(False))
        d_layout.addWidget(self.btn_autofill_all)

        # Editable Title Field
        t_row = QHBoxLayout()
        t_row.setSpacing(4)
        t_row.addWidget(QLabel("Title:"))
        self.txt_title = QLineEdit()
        self.txt_title.setPlaceholderText("Song Title...")
        self.txt_title.textChanged.connect(self._on_track_field_edited)
        t_row.addWidget(self.txt_title, stretch=1)
        d_layout.addLayout(t_row)

        # Style Header + Auto-Fit Guard
        st_hdr = QHBoxLayout()
        st_hdr.setSpacing(3)
        self.lbl_style_tag = QLabel("Style:")
        self.lbl_style_tag.setStyleSheet("font-size: 10px; font-weight: 700;")
        st_hdr.addWidget(self.lbl_style_tag)
        st_hdr.addStretch(1)

        self.chk_human_vocal_style = QCheckBox("🎙️ Human")
        self.chk_human_vocal_style.setChecked(True)
        self.chk_human_vocal_style.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.chk_human_vocal_style.setToolTip("Automatically enrich Style Prompt with organic human studio vocal cues (Neumann U47, Neve 1073 warmth, natural breath, live pocket) before Auto-Fill")
        st_hdr.addWidget(self.chk_human_vocal_style)

        self.chk_auto_fit_style = QCheckBox("✂️ Fit")
        self.chk_auto_fit_style.setChecked(True)
        self.chk_auto_fit_style.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.chk_auto_fit_style.setToolTip("Automatically deduplicate & trim Style Prompt to your Suno engine character limit before injecting")
        st_hdr.addWidget(self.chk_auto_fit_style)

        self.lbl_style_chars = QLabel("0/1000")
        self.lbl_style_chars.setStyleSheet("font-size: 11px; font-weight: 800;")
        st_hdr.addWidget(self.lbl_style_chars)
        d_layout.addLayout(st_hdr)

        self.txt_style = QPlainTextEdit()
        self.txt_style.setPlaceholderText("Suno style tags, genre, BPM, vocal delivery...")
        self.txt_style.setFixedHeight(48)
        self.txt_style.textChanged.connect(self._update_char_counts)
        self.txt_style.textChanged.connect(self._on_track_field_edited)
        d_layout.addWidget(self.txt_style)

        # Lyrics Header & Box
        ly_hdr = QHBoxLayout()
        ly_hdr.setSpacing(3)
        self.lbl_lyrics_tag = QLabel("Lyrics ([Tags]):")
        self.lbl_lyrics_tag.setStyleSheet("font-size: 10px; font-weight: 700;")
        ly_hdr.addWidget(self.lbl_lyrics_tag)
        ly_hdr.addStretch(1)
        self.chk_clean_suno_lyrics = QCheckBox("🧹 Strip Chords")
        self.chk_clean_suno_lyrics.setChecked(True)
        self.chk_clean_suno_lyrics.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.chk_clean_suno_lyrics.setToolTip("Automatically strip [Style: ...], [Title: ...] headers and inline [Am]/[F] chord tags before sending to Suno")
        ly_hdr.addWidget(self.chk_clean_suno_lyrics)
        self.lbl_lyrics_meta = QLabel("0 lines")
        self.lbl_lyrics_meta.setStyleSheet("font-size: 11px; font-weight: 700;")
        ly_hdr.addWidget(self.lbl_lyrics_meta)
        d_layout.addLayout(ly_hdr)

        self.txt_lyrics = QPlainTextEdit()
        self.txt_lyrics.setMinimumHeight(88)
        self.txt_lyrics.setPlaceholderText("[Verse 1]\nLyrics here...")
        self.txt_lyrics.textChanged.connect(self._update_char_counts)
        self.txt_lyrics.textChanged.connect(self._on_track_field_edited)
        d_layout.addWidget(self.txt_lyrics, stretch=1)

        # Negative / Exclude Styles
        self.txt_negative = QLineEdit()
        self.txt_negative.setPlaceholderText("Exclude styles (e.g. auto-tune, robotic vocals, metallic fizz)...")
        self.txt_negative.textChanged.connect(self._on_track_field_edited)
        self.txt_negative.editingFinished.connect(self._save_more_options_state)
        d_layout.addWidget(self.txt_negative)

        # Collapsible Suno "More Options" Preset & Auto-Fill Panel
        self.more_opts_frame = QFrame()
        self.more_opts_frame.setObjectName("sunoMoreOptionsFrame")
        mo_layout = QVBoxLayout(self.more_opts_frame)
        mo_layout.setContentsMargins(6, 4, 6, 4)
        mo_layout.setSpacing(4)

        mo_hdr = QHBoxLayout()
        mo_hdr.setSpacing(3)
        self.btn_toggle_more_opts = QPushButton("▸ Options")
        self.btn_toggle_more_opts.setFixedHeight(22)
        self.btn_toggle_more_opts.setCheckable(True)
        self.btn_toggle_more_opts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_more_opts.setToolTip("Expand Suno More Options (Vocal Gender, Duration, Max Mode, Weirdness, Style Influence, Variety, Personalize)")
        self.btn_toggle_more_opts.toggled.connect(self._toggle_more_options_body)
        mo_hdr.addWidget(self.btn_toggle_more_opts)

        self.combo_more_preset = QComboBox()
        self.combo_more_preset.addItems(list(SUNO_MORE_OPTION_PRESETS.keys()) + ["Custom"])
        self.combo_more_preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_more_preset.setMinimumContentsLength(6)
        self.combo_more_preset.setFixedHeight(22)
        self.combo_more_preset.currentTextChanged.connect(self._on_more_preset_changed)
        mo_hdr.addWidget(self.combo_more_preset, stretch=1)

        self.btn_recommend_more_opts = QPushButton("✨ Auto")
        self.btn_recommend_more_opts.setFixedHeight(22)
        self.btn_recommend_more_opts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recommend_more_opts.setToolTip("Smart-recommend Vocal Gender, Duration, Max Mode, Weirdness, Style Influence & Variety from current song Style/Lyrics")
        self.btn_recommend_more_opts.clicked.connect(self.recommend_more_options_for_song)
        mo_hdr.addWidget(self.btn_recommend_more_opts)

        self.chk_include_more_opts = QCheckBox("+Fill")
        self.chk_include_more_opts.setChecked(True)
        self.chk_include_more_opts.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.chk_include_more_opts.setToolTip("Automatically expand & inject Suno More Options during Auto-Fill All")
        self.chk_include_more_opts.toggled.connect(self._save_more_options_state)
        mo_hdr.addWidget(self.chk_include_more_opts)
        mo_layout.addLayout(mo_hdr)

        self.more_opts_body = QWidget()
        self.more_opts_body.setVisible(False)
        mob_grid = QGridLayout(self.more_opts_body)
        mob_grid.setContentsMargins(0, 2, 0, 2)
        mob_grid.setSpacing(4)

        self.combo_vocal_gender = QComboBox()
        self.combo_vocal_gender.addItems(["Auto", "Male", "Female"])
        self.combo_duration = QComboBox()
        self.combo_duration.addItems(["Auto", "2:00", "2:30", "3:00", "3:30", "4:00"])
        self.combo_max_mode = QComboBox()
        self.combo_max_mode.addItems(["Off", "On"])
        self.combo_weirdness = QComboBox()
        self.combo_weirdness.addItems(["10%", "20%", "25%", "30%", "35%", "40%", "50%", "60%", "75%"])
        self.combo_style_inf = QComboBox()
        self.combo_style_inf.addItems(["40%", "50%", "60%", "70%", "75%", "80%", "90%"])
        self.combo_variety = QComboBox()
        self.combo_variety.addItems(["Tight", "Normal", "Balanced", "High"])
        self.combo_personalize = QComboBox()
        self.combo_personalize.addItems(["Off", "On"])

        more_pairs = [
            ("Vocal:", self.combo_vocal_gender, 0, 0),
            ("Duration:", self.combo_duration, 0, 2),
            ("Max Mode:", self.combo_max_mode, 1, 0),
            ("Weird:", self.combo_weirdness, 1, 2),
            ("Style Inf:", self.combo_style_inf, 2, 0),
            ("Variety:", self.combo_variety, 2, 2),
            ("My Taste:", self.combo_personalize, 3, 0),
        ]
        for lbl_txt, cb, r, c in more_pairs:
            lbl = QLabel(lbl_txt)
            lbl.setStyleSheet("font-size: 11px; font-weight: 700;")
            cb.setFixedHeight(22)
            cb.currentTextChanged.connect(self._on_more_option_edited)
            mob_grid.addWidget(lbl, r, c)
            mob_grid.addWidget(cb, r, c + 1)

        self.btn_fill_options = QPushButton("5. ⚙️ Inject Options")
        self.btn_fill_options.setFixedHeight(22)
        self.btn_fill_options.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_options.setToolTip("Expand Suno More Options and inject Vocal Gender, Duration, Max Mode, Weirdness, Style Influence, Variety & Personalize")
        self.btn_fill_options.clicked.connect(lambda: self._inject_single_field("options"))
        mob_grid.addWidget(self.btn_fill_options, 3, 2, 1, 2)

        mo_layout.addWidget(self.more_opts_body)
        d_layout.addWidget(self.more_opts_frame)
        self._load_more_options_state()

        # Combined Single-Field Menu + Mark Created & Next Track on ONE clean row
        field_done_row = QHBoxLayout()
        field_done_row.setSpacing(4)

        self.btn_fill_single = QPushButton("🧩 Fill Field ▾")
        self.btn_fill_single.setFixedHeight(26)
        self.btn_fill_single.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_single.setToolTip("Inject or copy a single field (Title, Style, Lyrics, Exclude, Options, Lyricist ↑, or Clicked Box)")
        fill_menu = QMenu(self)
        act_t = QAction("1. 📋 Inject Title", self)
        act_t.triggered.connect(lambda: self._inject_single_field("title"))
        act_s = QAction("2. 🎨 Inject Style", self)
        act_s.triggered.connect(lambda: self._inject_single_field("style"))
        act_l = QAction("3. ✍️ Inject Lyrics", self)
        act_l.triggered.connect(lambda: self._inject_single_field("lyrics"))
        act_n = QAction("4. 🚫 Inject Exclude Tags", self)
        act_n.triggered.connect(lambda: self._inject_single_field("negative"))
        act_o = QAction("5. ⚙️ Inject More Options", self)
        act_o.triggered.connect(lambda: self._inject_single_field("options"))
        act_lyr = QAction("✨ Lyricist ↑ Generate", self)
        act_lyr.triggered.connect(self.trigger_suno_lyricist_generate)
        act_foc = QAction("🎯 Paste into Clicked Box", self)
        act_foc.triggered.connect(lambda: self._inject_single_field("focused"))
        for act in (act_t, act_s, act_l, act_n, act_o):
            fill_menu.addAction(act)
        fill_menu.addSeparator()
        fill_menu.addAction(act_lyr)
        fill_menu.addAction(act_foc)
        self.btn_fill_single.setMenu(fill_menu)
        field_done_row.addWidget(self.btn_fill_single, stretch=1)

        # Compatibility aliases (hidden/optional) & Mark Created button
        self.btn_fill_title = None
        self.btn_fill_style = None
        self.btn_fill_lyrics = None
        self.btn_fill_neg = None
        self.btn_lyricist_gen = None
        self.btn_fill_focused = None

        self.btn_mark_done = QPushButton("✅ Done ➔ Next")
        self.btn_mark_done.setFixedHeight(26)
        self.btn_mark_done.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mark_done.setToolTip("Mark current song created in Studio and advance to the next track")
        self.btn_mark_done.clicked.connect(self._mark_created_and_next)
        field_done_row.addWidget(self.btn_mark_done, stretch=1)
        d_layout.addLayout(field_done_row)

        # Smart Download Manager Bar
        self.download_frame = QFrame()
        self.download_frame.setObjectName("sunoDownloadFrame")
        dl_layout = QVBoxLayout(self.download_frame)
        dl_layout.setContentsMargins(6, 4, 6, 4)
        dl_layout.setSpacing(3)

        # Quick Link Downloader Row
        quick_dl_row = QHBoxLayout()
        quick_dl_row.setSpacing(3)
        self.txt_quick_dl = QLineEdit()
        self.txt_quick_dl.setFixedHeight(25)
        self.txt_quick_dl.setPlaceholderText("Paste Suno link (suno.com/song/...)...")
        self.txt_quick_dl.setToolTip("Paste any Suno song link to download Studio WAV, Lyrics & Cover Art immediately")
        self.txt_quick_dl.returnPressed.connect(self._on_quick_download_clicked)
        quick_dl_row.addWidget(self.txt_quick_dl, stretch=1)

        self.btn_paste_quick_dl = QPushButton("📋")
        self.btn_paste_quick_dl.setFixedSize(25, 25)
        self.btn_paste_quick_dl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste_quick_dl.setToolTip("Paste link from clipboard")
        self.btn_paste_quick_dl.clicked.connect(self._paste_into_quick_dl)
        quick_dl_row.addWidget(self.btn_paste_quick_dl)

        self.btn_quick_dl = QPushButton("⬇️")
        self.btn_quick_dl.setFixedSize(28, 25)
        self.btn_quick_dl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_dl.setToolTip("Download Audio (WAV), Clean Lyrics (.txt) & Cover Art (.jpg/.png) from Suno link")
        self.btn_quick_dl.clicked.connect(self._on_quick_download_clicked)
        quick_dl_row.addWidget(self.btn_quick_dl)

        self.btn_open_full_dl = QPushButton("🔍")
        self.btn_open_full_dl.setFixedSize(25, 25)
        self.btn_open_full_dl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_full_dl.setToolTip("Open full Suno Downloader dialog (WAV, MP3, MP4 video, artwork, lyrics preview)")
        self.btn_open_full_dl.clicked.connect(lambda: self.open_link_downloader_requested.emit(self.txt_quick_dl.text().strip()))
        quick_dl_row.addWidget(self.btn_open_full_dl)
        dl_layout.addLayout(quick_dl_row)

        self.lbl_download_status = QLabel("📥 Suno Studio WAV downloads auto-save with song title")
        self.lbl_download_status.setWordWrap(True)
        self.lbl_download_status.setStyleSheet("font-size: 11px; font-weight: 600;")
        dl_layout.addWidget(self.lbl_download_status)

        self.chk_auto_queue_dl_to_master = QCheckBox("⚡ Auto-Queue Official Downloads → Mode 6 Mastering")
        self.chk_auto_queue_dl_to_master.setChecked(bool(config_manager.get("suno_auto_queue_dl_master", True)))
        self.chk_auto_queue_dl_to_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_queue_dl_to_master.setToolTip(
            "Automatically queue every official WAV/MP3 you download in Suno Browser straight into Mode 6 Mastering Queue"
        )
        self.chk_auto_queue_dl_to_master.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.chk_auto_queue_dl_to_master.toggled.connect(
            lambda v: config_manager.set("suno_auto_queue_dl_master", bool(v))
        )
        dl_layout.addWidget(self.chk_auto_queue_dl_to_master)

        dl_btns = QHBoxLayout()
        dl_btns.setSpacing(3)
        self.btn_open_dl_folder = QPushButton("📂 Files")
        self.btn_open_dl_folder.setFixedHeight(23)
        self.btn_open_dl_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_dl_folder.clicked.connect(self._open_downloads_folder)
        dl_btns.addWidget(self.btn_open_dl_folder)

        self.btn_load_dl_to_editor = QPushButton("🎧 Editor")
        self.btn_load_dl_to_editor.setFixedHeight(23)
        self.btn_load_dl_to_editor.setEnabled(False)
        self.btn_load_dl_to_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_dl_to_editor.setToolTip("Audition last downloaded song in Mode 3 Lyric Editor Stem Player")
        self.btn_load_dl_to_editor.clicked.connect(self._send_last_download_to_editor)
        dl_btns.addWidget(self.btn_load_dl_to_editor)

        self.btn_load_dl_to_master = QPushButton("🎛️ Master")
        self.btn_load_dl_to_master.setFixedHeight(23)
        self.btn_load_dl_to_master.setEnabled(False)
        self.btn_load_dl_to_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_dl_to_master.setToolTip("Open audio in Mode 6 Pro Mastering Studio & Suno Audio Fixer")
        self.btn_load_dl_to_master.clicked.connect(self._send_last_download_to_master)
        dl_btns.addWidget(self.btn_load_dl_to_master)

        self.btn_send_all_dl_to_master = QPushButton("🚀 All → M6")
        self.btn_send_all_dl_to_master.setFixedHeight(23)
        self.btn_send_all_dl_to_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_all_dl_to_master.setToolTip(
            "Import all official audio files from ~/.lyric_ai_writer/suno_downloads into Mode 6 Mastering Queue and open Mode 6"
        )
        self.btn_send_all_dl_to_master.clicked.connect(self.import_all_suno_downloads_requested.emit)
        dl_btns.addWidget(self.btn_send_all_dl_to_master)
        dl_layout.addLayout(dl_btns)

        d_layout.addWidget(self.download_frame)
        self.dock_scroll.setWidget(dock_scroll_content)
        dock_outer.addWidget(self.dock_scroll, stretch=1)

        # Right Pane: Embedded Suno WebEngine Container
        self.browser_container = QFrame()
        self.browser_container.setObjectName("sunoBrowserContainer")
        self.browser_layout = QVBoxLayout(self.browser_container)
        self.browser_layout.setContentsMargins(0, 0, 0, 0)
        self.browser_layout.setSpacing(0)

        self.lbl_browser_placeholder = QLabel(
            "🌐 Embedded Suno AI Studio Browser\n\n"
            "Initializing persistent multi-account session for https://suno.com/create..."
        )
        self.lbl_browser_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_browser_placeholder.setStyleSheet("font-size: 13px; font-weight: 700; padding: 24px;")
        self.browser_layout.addWidget(self.lbl_browser_placeholder)

        # Floating Overlay Bar for Full Screen Mode
        self.floating_fs_bar = QFrame(self.browser_container)
        self.floating_fs_bar.setObjectName("floatingFsBar")
        fs_bar_layout = QHBoxLayout(self.floating_fs_bar)
        fs_bar_layout.setContentsMargins(10, 4, 10, 4)
        fs_bar_layout.setSpacing(8)

        lbl_fs_info = QLabel("🌐 Suno Studio Full Screen")
        lbl_fs_info.setStyleSheet("color: #38bdf8; font-weight: 800; font-size: 11px;")
        fs_bar_layout.addWidget(lbl_fs_info)

        self.btn_fs_toggle_dock = QPushButton("◀ Show Dock")
        self.btn_fs_toggle_dock.setFixedHeight(24)
        self.btn_fs_toggle_dock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fs_toggle_dock.clicked.connect(self._toggle_left_dock)
        fs_bar_layout.addWidget(self.btn_fs_toggle_dock)

        self.btn_fs_autofill = QPushButton("⚡ Auto-Fill")
        self.btn_fs_autofill.setFixedHeight(24)
        self.btn_fs_autofill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fs_autofill.clicked.connect(lambda: self.autofill_all_to_suno(False))
        fs_bar_layout.addWidget(self.btn_fs_autofill)

        self.btn_fs_exit = QPushButton("⛷️ Exit Full Screen (Esc / F11)")
        self.btn_fs_exit.setObjectName("primaryGenerateButton")
        self.btn_fs_exit.setFixedHeight(24)
        self.btn_fs_exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fs_exit.clicked.connect(self._exit_fullscreen_view)
        fs_bar_layout.addWidget(self.btn_fs_exit)

        self.floating_fs_bar.hide()

        self.splitter.addWidget(self.dock_card)
        self.splitter.addWidget(self.browser_container)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([350, 950])

        root.addWidget(self.splitter, stretch=1)

    # ── Browser Lifecycle & Persistent Multi-Account Profile Management ──
    def _rebuild_account_combo(self):
        self.account_slots = self.account_store.account_names
        self.current_account_id = self.account_store.active_id
        self.current_account_slot = self.account_store.active_name
        if not hasattr(self, "combo_account"):
            return
        self.combo_account.blockSignals(True)
        self.combo_account.clear()
        sel_idx = 0
        for idx, acct in enumerate(self.account_store.accounts):
            self.combo_account.addItem(acct["name"], acct["id"])
            if acct["id"] == self.current_account_id:
                sel_idx = idx
        if self.combo_account.count() > 0:
            self.combo_account.setCurrentIndex(sel_idx)
        self.combo_account.blockSignals(False)
        if getattr(self, "btn_account_delete", None) is not None:
            self.btn_account_delete.setEnabled(len(self.account_store.accounts) > 1)
        if getattr(self, "act_account_delete", None) is not None:
            self.act_account_delete.setEnabled(len(self.account_store.accounts) > 1)

    def add_account_profile(self, name: str) -> Dict[str, str]:
        entry = self.account_store.add_account(name)
        self._rebuild_account_combo()
        self._activate_account_id(entry["id"], is_new_session=True)
        return entry

    def rename_account_profile(self, new_name: str, acct_id: Optional[str] = None) -> Optional[Dict[str, str]]:
        target_id = acct_id or self.current_account_id
        updated = self.account_store.rename_account(target_id, new_name)
        if updated is None:
            return None
        self._rebuild_account_combo()
        if hasattr(self, "lbl_download_status"):
            self.lbl_download_status.setText(f"✏️ Renamed Suno account to: {updated['name']} (cookies preserved)")
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen" and self._browser_initialized:
            self.lbl_browser_placeholder.setText(
                f"🌐 Embedded Suno Browser Ready ({self.current_account_slot})\n"
                f"URL: {self.txt_url.text()}"
            )
        return updated

    def delete_account_profile(self, acct_id: Optional[str] = None) -> bool:
        target_id = acct_id or self.current_account_id
        ok, removed = self.account_store.delete_account(target_id)
        if not ok or removed is None:
            return False
        sess = self._account_sessions.pop(target_id, None)
        if sess is not None:
            view = sess.get("view")
            page = sess.get("page")
            if self.browser_stack is not None and view is not None:
                try:
                    self.browser_stack.removeWidget(view)
                except Exception:
                    pass
            try:
                if view is not None:
                    view.setPage(None)
                    view.deleteLater()
            except Exception:
                pass
            try:
                if page is not None:
                    page.deleteLater()
            except Exception:
                pass
            prof = sess.get("profile")
            try:
                if prof is not None:
                    prof.deleteLater()
            except Exception:
                pass
        self._rebuild_account_combo()
        self._activate_account_id(self.current_account_id)
        if hasattr(self, "lbl_download_status"):
            self.lbl_download_status.setText(f"🗑️ Removed Suno account '{removed['name']}' • Active: {self.current_account_slot}")
        return True

    def _prompt_add_account(self):
        default_name = f"Account {len(self.account_store.accounts) + 1}"
        name, ok = QInputDialog.getText(
            self,
            "Add Suno Account",
            "Enter a name for the new isolated Suno account profile:",
            text=default_name,
        )
        if ok and name.strip():
            entry = self.add_account_profile(name.strip())
            self.lbl_download_status.setText(f"➕ Created & switched to new Suno account: {entry['name']}")

    def _prompt_rename_account(self):
        cur = self.account_store.active_account
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Suno Account",
            "Edit display name (saved login & cookies stay 100% intact):",
            text=cur["name"],
        )
        if ok and new_name.strip() and new_name.strip() != cur["name"]:
            self.rename_account_profile(new_name.strip(), cur["id"])

    def _prompt_delete_account(self):
        if len(self.account_store.accounts) <= 1:
            self.lbl_download_status.setText("ℹ️ At least one Suno account profile must remain.")
            return
        cur = self.account_store.active_account
        ans = QMessageBox.question(
            self,
            "Delete Suno Account",
            f"Remove '{cur['name']}' from the Suno account switcher?\n"
            "(You can always add another account later.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.delete_account_profile(cur["id"])

    def ensure_browser_initialized(self):
        """Lazily initialize per-account stacked QWebEngineViews on first visit."""
        if self._browser_initialized:
            return
        self._browser_initialized = True

        # In headless offscreen unit-test mode, use lightweight deterministic test surface
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            self.lbl_browser_placeholder.setText(
                f"🌐 Embedded Suno Browser Ready ({self.current_account_slot})\n"
                f"URL: {self.txt_url.text()}"
            )
            return

        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401

            self.lbl_browser_placeholder.hide()
            if self.browser_stack is None:
                self.browser_stack = QStackedWidget(self.browser_container)
                self.browser_layout.addWidget(self.browser_stack, stretch=1)
            self._mount_account_profile(self.current_account_id)
            if hasattr(self, "floating_fs_bar"):
                self.floating_fs_bar.raise_()
        except Exception as e:
            self._browser_initialized = False
            self.lbl_browser_placeholder.show()
            self.lbl_browser_placeholder.setText(
                f"⚠️ Embedded WebEngine unavailable ({e}).\n"
                "Click '↗ Browser' or '📌 Float HUD' above to use your system browser."
            )

    def _mount_account_profile(self, slot_name_or_id: str, initial_url: Optional[str] = None):
        """
        Switch to (or lazily create) a dedicated isolated QWebEngineProfile + QWebEngineView
        for the selected Suno account inside `self.browser_stack`.
        Reusing one profile/view per account ID guarantees 0ms instant switching, 100% cookie
        isolation, and zero Qt6 Chromium storage-lock conflicts.
        """
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen" or self.browser_stack is None:
            return
        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings

            acct = (
                self.account_store.get_by_id(slot_name_or_id)
                or self.account_store.get_by_name(slot_name_or_id)
                or self.account_store.active_account
            )
            aid = acct["id"]

            if aid in self._account_sessions:
                sess = self._account_sessions[aid]
                view = sess["view"]
                self.browser_stack.setCurrentWidget(view)
                self.web_view = view
                self.web_profile = sess["profile"]
                self.web_page = sess["page"]
                cur_u = view.url().toString()
                if cur_u and cur_u != "about:blank":
                    self.txt_url.setText(cur_u)
                view.setZoomFactor(self._zoom_factor)
                self.lbl_account_credits.setText("")
                self.lbl_download_status.setText(f"✅ Suno Active • {acct['name']} (Isolated Cookies)")
                QTimer.singleShot(400, self.detect_account_credits_from_page)
                return

            p_dir = self.account_store.profile_dir(aid)
            storage_name = self.account_store.storage_name(aid)
            profile = build_isolated_web_profile(storage_name, p_dir, self)
            profile.downloadRequested.connect(self._on_download_requested)

            view_owner = self

            class SunoAccountWebPage(QWebEnginePage):
                def createWindow(self, _win_type):
                    return create_isolated_popup_page(self, owner_widget=view_owner)

            view = QWebEngineView(self.browser_stack)
            page = SunoAccountWebPage(profile, view)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.AllowWindowActivationFromJavaScript, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
            page.fullScreenRequested.connect(self._on_web_fullscreen_requested)

            view.setPage(page)

            def _on_url_changed(u, _aid=aid):
                if self.current_account_id == _aid:
                    self.txt_url.setText(u.toString())

            def _on_load_progress(p, _aid=aid):
                if self.current_account_id != _aid:
                    return
                cur_acct = self.account_store.get_by_id(_aid)
                disp = cur_acct["name"] if cur_acct else _aid
                if p < 100:
                    self.lbl_download_status.setText(f"🌐 Loading Suno ({disp}): {p}%")
                else:
                    self.lbl_download_status.setText(f"✅ Suno Ready • {disp} • 1-Click Auto-Fill Armed")

            def _on_load_done(ok, _aid=aid):
                if self.current_account_id == _aid:
                    self._on_web_load_finished(ok)

            view.urlChanged.connect(_on_url_changed)
            view.loadProgress.connect(_on_load_progress)
            view.loadFinished.connect(_on_load_done)

            self.browser_stack.addWidget(view)
            self._account_sessions[aid] = {"profile": profile, "page": page, "view": view}
            self.browser_stack.setCurrentWidget(view)
            self.web_view = view
            self.web_profile = profile
            self.web_page = page

            is_first_mount = len(self._account_sessions) == 1
            target_url = initial_url or (
                (self.txt_url.text().strip() or "https://suno.com/create") if is_first_mount else "https://suno.com/create"
            )
            self.txt_url.setText(target_url)
            self.lbl_account_credits.setText("")
            view.setZoomFactor(self._zoom_factor)
            view.setUrl(QUrl(target_url))
            if hasattr(self, "floating_fs_bar"):
                self.floating_fs_bar.raise_()
        except Exception as e:
            self.lbl_download_status.setText(f"⚠️ Profile switch error: {e}")

    def _activate_account_id(self, acct_id: str, is_new_session: bool = False):
        acct = self.account_store.set_active_by_id(acct_id)
        if acct is None:
            return
        self.current_account_id = acct["id"]
        self.current_account_slot = acct["name"]
        if self._browser_initialized:
            if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
                self.lbl_browser_placeholder.setText(
                    f"🌐 Embedded Suno Browser Ready ({self.current_account_slot})\n"
                    f"URL: {self.txt_url.text()}"
                )
            else:
                self._mount_account_profile(
                    acct["id"],
                    initial_url="https://suno.com/create" if is_new_session else None,
                )
        self.lbl_download_status.setText(f"👤 Switched Suno profile to: {acct['name']}")

    def _on_account_combo_changed(self, index: int):
        if index < 0:
            return
        acct_id = str(self.combo_account.itemData(index) or "").strip()
        if not acct_id:
            self._on_account_slot_changed(self.combo_account.itemText(index))
            return
        self._activate_account_id(acct_id)

    def _on_account_slot_changed(self, slot_name: str):
        if not slot_name:
            return
        acct = self.account_store.get_by_name(slot_name) or self.account_store.get_by_id(slot_name)
        if acct is None:
            return
        self._activate_account_id(acct["id"])

    def shutdown_browser_sessions(self):
        """Cleanly detach pages & flush profiles on exit so all account cookies persist across restarts."""
        flush_and_shutdown_sessions(self._account_sessions)
        self.web_view = None
        self.web_page = None
        self.web_profile = None

    def navigate_to(self, url_str: str):
        if not url_str:
            return
        if not url_str.startswith("http"):
            url_str = "https://" + url_str
        self.txt_url.setText(url_str)
        self.ensure_browser_initialized()
        if self.web_view is not None:
            self.web_view.setUrl(QUrl(url_str))

    def _reload_page(self):
        if self.web_view is not None:
            self.web_view.reload()

    def _adjust_zoom(self, delta: float):
        self._zoom_factor = max(0.6, min(1.5, round(self._zoom_factor + delta, 2)))
        self.lbl_zoom.setText(f"{int(round(self._zoom_factor * 100))}%")
        if self.web_view is not None:
            self.web_view.setZoomFactor(self._zoom_factor)

    def _toggle_left_dock(self):
        visible = not self.dock_card.isVisible()
        self.dock_card.setVisible(visible)
        self.btn_toggle_dock.setChecked(visible)
        self.btn_toggle_dock.setText("◀ Dock" if visible else "▶ Dock (Full Width)")
        if hasattr(self, "btn_fs_toggle_dock"):
            self.btn_fs_toggle_dock.setText("▶ Hide Dock" if visible else "◀ Show Dock")
        self._reposition_floating_bar()

    def _open_external_browser(self):
        url = self.txt_url.text().strip() or "https://suno.com/create"
        QDesktopServices.openUrl(QUrl(url))

    # ── Full Screen Theater Mode (Max Website Real Estate) ──
    def _reposition_floating_bar(self):
        if hasattr(self, "floating_fs_bar") and self.floating_fs_bar.isVisible():
            bw = self.browser_container.width()
            fw = self.floating_fs_bar.sizeHint().width()
            fh = self.floating_fs_bar.sizeHint().height()
            x = max(10, (bw - fw) // 2)
            self.floating_fs_bar.setGeometry(x, 10, fw, fh)
            self.floating_fs_bar.raise_()

    def set_fullscreen_active(self, is_active: bool):
        """Toggle immersion full-screen mode: hides side dock, shows floating controls, maximizes web page."""
        self._is_fullscreen_active = is_active
        if is_active:
            self._pre_fs_dock_visible = self.dock_card.isVisible()
            self.dock_card.hide()
            self.btn_toggle_dock.setChecked(False)
            self.btn_toggle_dock.setText("▶ Dock (Full Width)")
            self.btn_fullscreen.setText("⛷️ Exit Full Screen")
            self.btn_fullscreen.setToolTip("Exit Full Screen mode [F11 or Esc]")
            if hasattr(self, "btn_fs_toggle_dock"):
                self.btn_fs_toggle_dock.setText("◀ Show Dock")
            self.floating_fs_bar.show()
            self.floating_fs_bar.raise_()
            self._reposition_floating_bar()
        else:
            self.floating_fs_bar.hide()
            self.btn_fullscreen.setText("⛶ Full Screen")
            self.btn_fullscreen.setToolTip("Toggle Full Screen for Suno website (Press F11 or Esc to exit)")
            if getattr(self, "_pre_fs_dock_visible", True):
                self.dock_card.show()
                self.btn_toggle_dock.setChecked(True)
                self.btn_toggle_dock.setText("◀ Dock")

    def _toggle_fullscreen_view(self):
        new_state = not self._is_fullscreen_active
        self.set_fullscreen_active(new_state)
        self.toggle_fullscreen_requested.emit(new_state)

    def _exit_fullscreen_view(self):
        if self._is_fullscreen_active:
            self.set_fullscreen_active(False)
            self.toggle_fullscreen_requested.emit(False)

    def _on_web_fullscreen_requested(self, request):
        """Handle HTML5 fullscreen requests from videos, players, or web elements on suno.com."""
        request.accept()
        if request.toggleOn():
            self.set_fullscreen_active(True)
            self.toggle_fullscreen_requested.emit(True)
        else:
            self.set_fullscreen_active(False)
            self.toggle_fullscreen_requested.emit(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reposition_floating_bar()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F11:
            self._toggle_fullscreen_view()
            event.accept()
            return
        elif event.key() == Qt.Key.Key_Escape and self._is_fullscreen_active:
            self._exit_fullscreen_view()
            event.accept()
            return
        super().keyPressEvent(event)

    # ── Smart MP3 / WAV Download Manager ──
    def _on_download_requested(self, download_item):
        try:
            from app.suno_downloader import SunoLinkParser
            suggested = download_item.downloadFileName() or "suno_track.mp3"
            sug_path = Path(suggested)
            ext = sug_path.suffix or ".mp3"
            sug_stem = sug_path.stem.strip()
            generic_names = {"suno_track", "audio", "download", "track", "song", "output", "clip"}
            if sug_stem and sug_stem.lower() not in generic_names and not re.fullmatch(r"[0-9a-f\-]{16,}", sug_stem.lower()):
                raw_title = sug_stem
            else:
                raw_title = self.txt_title.text().strip() or "Suno_Song"
            safe_title = re.sub(r"[^\w\s\-\u1780-\u17FF]", "", raw_title).strip().replace(" ", "_") or "Suno_Song"
            idx_prefix = f"{self.current_index + 1:02d}_" if (len(self.tracks) > 1 and raw_title == self.txt_title.text().strip()) else ""
            dest_dir = self._downloads_dir()
            dest_name = f"{idx_prefix}{safe_title}{ext}"
            dest_path = dest_dir / dest_name
            counter = 2
            while dest_path.exists():
                dest_path = dest_dir / f"{idx_prefix}{safe_title}_{counter}{ext}"
                counter += 1

            dl_url_str = ""
            try:
                dl_url_str = download_item.url().toString()
            except Exception:
                pass
            song_uuid = SunoLinkParser.extract_uuid(dl_url_str) or SunoLinkParser.extract_uuid(self.txt_url.text()) or ""

            download_item.setDownloadDirectory(str(dest_dir))
            download_item.setDownloadFileName(dest_path.name)
            download_item.accept()

            self.last_downloaded_audio_path = str(dest_path)
            self.lbl_download_status.setText(f"⬇️ Downloading: {dest_path.name}...")
            download_item.isFinishedChanged.connect(lambda p=dest_path, uid=song_uuid: self._on_download_finished(p, uid))
        except Exception as e:
            self.lbl_download_status.setText(f"⚠️ Download error: {e}")

    def _on_download_finished(self, dest_path: Path, song_uuid: str = ""):
        if not dest_path.exists():
            return
        if dest_path.suffix.lower() in (".mp3", ".m4a", ".ogg", ".webm", ".wav"):
            from app.suno_downloader import SunoWavConvertWorker
            self.lbl_download_status.setText(f"🎚️ Preparing Studio WAV + Cover Art + Lyrics for {dest_path.name}...")
            conv = SunoWavConvertWorker(str(dest_path), remove_source=(dest_path.suffix.lower() != ".wav"), song_uuid=song_uuid, parent=self)
            self._browser_conv_worker = conv

            def _on_assets_ready(bundle: dict):
                self._last_bundled_assets = dict(bundle or {})

            def _on_conv_done(ok: bool, out_path: str):
                self.last_downloaded_audio_path = out_path
                self.btn_load_dl_to_editor.setEnabled(True)
                self.btn_load_dl_to_master.setEnabled(True)
                extras = []
                b = getattr(self, "_last_bundled_assets", {}) or {}
                if b.get("cover"):
                    extras.append("Cover")
                if b.get("lyrics"):
                    extras.append("Lyrics")
                extra_txt = f" (+ {' + '.join(extras)})" if extras else ""
                self.lbl_download_status.setText(f"✅ Saved Studio WAV{extra_txt}: {Path(out_path).name}")
                if (
                    out_path
                    and Path(out_path).exists()
                    and hasattr(self, "chk_auto_queue_dl_to_master")
                    and self.chk_auto_queue_dl_to_master.isChecked()
                ):
                    self.auto_queue_master_requested.emit(str(out_path))

            conv.assets_ready.connect(_on_assets_ready)
            conv.finished.connect(_on_conv_done)
            conv.start()
        else:
            self.last_downloaded_audio_path = str(dest_path)
            self.btn_load_dl_to_editor.setEnabled(True)
            self.btn_load_dl_to_master.setEnabled(True)
            self.lbl_download_status.setText(f"✅ Saved: {dest_path.name}")
            if (
                dest_path.suffix.lower() in (".mp3", ".wav", ".flac", ".m4a", ".ogg")
                and hasattr(self, "chk_auto_queue_dl_to_master")
                and self.chk_auto_queue_dl_to_master.isChecked()
            ):
                self.auto_queue_master_requested.emit(str(dest_path))

    def _open_downloads_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._downloads_dir())))

    def _send_last_download_to_editor(self):
        if self.last_downloaded_audio_path and Path(self.last_downloaded_audio_path).exists():
            self.load_audio_into_editor_requested.emit(self.last_downloaded_audio_path)

    def _send_last_download_to_master(self):
        if self.last_downloaded_audio_path and Path(self.last_downloaded_audio_path).exists():
            self.load_audio_into_master_requested.emit(self.last_downloaded_audio_path)

    def _paste_into_quick_dl(self):
        txt = QApplication.clipboard().text().strip()
        if txt:
            self.txt_quick_dl.setText(txt)

    def _on_quick_download_clicked(self):
        from app.suno_downloader import SunoDownloadWorker, SunoLinkParser
        url = self.txt_quick_dl.text().strip()
        if not url:
            # Check clipboard for convenience
            clip = QApplication.clipboard().text().strip()
            if clip and ("suno.com" in clip or "suno.ai" in clip or SunoLinkParser.extract_uuid(clip)):
                url = clip
                self.txt_quick_dl.setText(url)
            else:
                self.open_link_downloader_requested.emit("")
                return

        self.lbl_download_status.setText("⬇️ Downloading Suno Studio WAV + Lyrics + Cover Art...")
        self.btn_quick_dl.setEnabled(False)

        worker = SunoDownloadWorker(input_url_or_uuid=url, media_format="bundle", parent=self)
        self._quick_dl_worker = worker

        def _on_prog(pct, cur, tot, spd):
            spd_txt = f"{spd / 1024:.1f} MB/s" if spd >= 1000 else f"{spd:.0f} KB/s"
            self.lbl_download_status.setText(f"⬇️ Downloading: {pct}% • {spd_txt}")

        def _on_done(ok, path, meta, err):
            self.btn_quick_dl.setEnabled(True)
            if ok and path:
                p = Path(path)
                aud_asset = (meta.get("downloaded_assets") or {}).get("audio", "") if isinstance(meta, dict) else ""
                has_audio = bool(aud_asset and Path(aud_asset).exists()) or p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")
                if has_audio:
                    self.last_downloaded_audio_path = aud_asset or path
                    self.lbl_download_status.setText(f"✅ Saved WAV + Lyric + Art: {Path(self.last_downloaded_audio_path).name}")
                    self.btn_load_dl_to_editor.setEnabled(True)
                    self.btn_load_dl_to_master.setEnabled(True)
                else:
                    self.lbl_download_status.setText("✅ Saved Cover Art + Lyrics! Opening song page (MP3 auto-converts to WAV)...")
                    if isinstance(meta, dict) and meta.get("page_url"):
                        self.navigate_to(str(meta["page_url"]))
                self.txt_quick_dl.clear()
            else:
                self.lbl_download_status.setText(f"⚠️ Error: {err[:55]}")

        worker.progress.connect(_on_prog)
        worker.finished.connect(_on_done)
        worker.start()

    # ── Track & Batch Queue Sync ──
    def _get_engine_char_limit(self) -> int:
        eng = config_manager.get("suno_engine", "Suno v6 Pro / Max (1000 chars)")
        m = re.search(r"(\d+)\s*(?:chars|c\b)", str(eng), re.IGNORECASE) or re.search(r"\((\d+)", str(eng))
        return int(m.group(1)) if m else 1000

    @staticmethod
    def _fit_style_to_limit(style_text: str, limit: int) -> str:
        seen = set()
        deduped = []
        for raw in style_text.split(","):
            tok = raw.strip()
            if not tok:
                continue
            k = tok.lower()
            if k not in seen:
                seen.add(k)
                deduped.append(tok)
        out = []
        for tok in deduped:
            cand = ", ".join(out + [tok])
            if len(cand) <= limit:
                out.append(tok)
            else:
                break
        return ", ".join(out) if out else style_text[:limit].rstrip(", ")

    def refresh_account_badge(self):
        prof = config_manager.get_suno_profile()
        short_plan = prof["plan"].split("(")[0].strip()
        rights = "✓ Commercial" if prof["commercial"] else "⚠ Personal"
        self.lbl_account_credits.setText(f"🎵 {short_plan} • ~{prof['credits_remaining']:,} cr • {rights}")

    def _update_char_counts(self):
        style = self.txt_style.toPlainText().strip()
        limit = self._get_engine_char_limit()
        self.lbl_style_chars.setText(f"{len(style)} / {limit}")
        self.lbl_style_chars.setStyleSheet(
            f"font-size: 10px; font-weight: 800; color: {'#ef4444' if len(style) > limit else '#10b981'};"
        )
        lyrics = self.txt_lyrics.toPlainText().strip()
        lines = len([l for l in lyrics.splitlines() if l.strip()])
        self.lbl_lyrics_meta.setText(f"{lines} lines")

    def _toggle_more_options_body(self, expanded: bool):
        self.more_opts_body.setVisible(expanded)
        self.btn_toggle_more_opts.setText("▾ 🎛️ More Options" if expanded else "▸ 🎛️ More Options")

    def _load_more_options_state(self):
        saved = config_manager.get("suno_more_options", {}) or {}
        defaults = SUNO_MORE_OPTION_PRESETS["Human Hit Radio (Recommended)"]
        opts = {**defaults, **saved}
        self._suppress_more_opts_save = True
        try:
            preset_name = str(opts.get("preset", "Human Hit Radio (Recommended)"))
            if self.combo_more_preset.findText(preset_name) >= 0:
                self.combo_more_preset.setCurrentText(preset_name)
            for cb, key, suffix in [
                (self.combo_vocal_gender, "vocal_gender", ""),
                (self.combo_duration, "duration", ""),
                (self.combo_max_mode, "max_mode", ""),
                (self.combo_weirdness, "weirdness", "%"),
                (self.combo_style_inf, "style_influence", "%"),
                (self.combo_variety, "variety", ""),
                (self.combo_personalize, "personalize", ""),
            ]:
                val_str = f"{opts.get(key, '')}{suffix}" if suffix and not str(opts.get(key, "")).endswith(suffix) else str(opts.get(key, ""))
                if cb.findText(val_str) >= 0:
                    cb.setCurrentText(val_str)
            if not self.txt_negative.text().strip():
                self.txt_negative.setText(str(opts.get("exclude", defaults["exclude"])))
            if hasattr(self, "chk_include_more_opts"):
                self.chk_include_more_opts.setChecked(bool(opts.get("include_in_autofill", True)))
        finally:
            self._suppress_more_opts_save = False

    def _get_more_options_payload(self) -> Dict[str, object]:
        weird_val = int("".join(filter(str.isdigit, self.combo_weirdness.currentText())) or "30")
        inf_val = int("".join(filter(str.isdigit, self.combo_style_inf.currentText())) or "75")
        return {
            "preset": self.combo_more_preset.currentText(),
            "include_in_autofill": self.chk_include_more_opts.isChecked() if hasattr(self, "chk_include_more_opts") else True,
            "exclude": self.txt_negative.text().strip(),
            "vocal_gender": self.combo_vocal_gender.currentText(),
            "duration": self.combo_duration.currentText(),
            "max_mode": self.combo_max_mode.currentText(),
            "weirdness": weird_val,
            "style_influence": inf_val,
            "variety": self.combo_variety.currentText(),
            "personalize": self.combo_personalize.currentText(),
        }

    @staticmethod
    def _detect_vocal_gender_from_song(style_txt: str, lyrics_txt: str = "") -> str:
        """
        Auto-detects 'Female', 'Male', or 'Auto' (duet / neutral) from the song's Style prompt
        and Lyrics cues (supports English + Khmer vocal tags).
        """
        st = (style_txt or "").lower()
        ly = (lyrics_txt or "").lower()
        both = f"{st}\n{ly}"

        fem_pat = (
            r"\bfemale(?:\s+vocal|\s+singer|\s+voice|\s+lead)?\b|\bwoman\b|\bsoprano\b|"
            r"\balto(?:\s+vocal)?\b|\bmezzo\b|\bgirl(?:\s+vocal)?\b|\blady\b|\bdiva\b|"
            r"\[(?:female|woman|girl)[^\]]*\]|ស្រី|សំឡេងស្រី|នារី"
        )
        male_pat = (
            r"\bmale(?:\s+vocal|\s+singer|\s+voice|\s+lead)?\b|\bbaritone\b|\btenor\b|"
            r"\bcrooner\b|\bman(?:\s+vocal)?\b|\bguy(?:\s+vocal)?\b|\bboy(?:\s+vocal)?\b|"
            r"\[(?:male|man|boy)[^\]]*\]|ប្រុស|សំឡេងប្រុស|បុរស"
        )

        # Priority 1: Explicit Style prompt cues
        st_f = bool(re.search(fem_pat, st))
        st_m = bool(re.search(male_pat, st))
        if "duet" in st or (st_f and st_m):
            return "Auto"
        if st_f:
            return "Female"
        if st_m:
            return "Male"

        # Priority 2: Explicit Lyrics cues (e.g. [Female Vocal], [Male Verse], Khmer vocal hints)
        ly_f = bool(re.search(fem_pat, ly))
        ly_m = bool(re.search(male_pat, ly))
        if "duet" in both or (ly_f and ly_m):
            return "Auto"
        if ly_f:
            return "Female"
        if ly_m:
            return "Male"
        return "Auto"

    def recommend_more_options_for_song(self):
        """Smart-recommend Suno More Options (Preset, Vocal Gender, Sliders & Exclude) from current song."""
        style_txt = (self.txt_style.toPlainText() or "").lower()
        lyrics_txt = (self.txt_lyrics.toPlainText() or "").lower()
        combined = f"{style_txt}\n{lyrics_txt}"

        if any(k in combined for k in ("acoustic", "ballad", "khmer", "soul", "romvong", "guitar", "piano", "lo-fi", "sad", "slow")):
            preset_name = "Acoustic / Khmer Soul Ballad"
        elif any(k in combined for k in ("trap", "hip-hop", "hip hop", "rap", "edm", "club", "phonk", "808", "rock", "synthwave")):
            preset_name = "Modern Pop / Trap Anthem"
        elif any(k in combined for k in ("experimental", "avant", "psychedelic", "cinematic", "orchestral")):
            preset_name = "Creative Experimental Blend"
        else:
            preset_name = "Human Hit Radio (Recommended)"

        gender = self._detect_vocal_gender_from_song(style_txt, lyrics_txt)

        p = SUNO_MORE_OPTION_PRESETS[preset_name]
        self._suppress_more_opts_save = True
        try:
            self.combo_more_preset.setCurrentText(preset_name)
            self.txt_negative.setText(str(p["exclude"]))
            self.combo_vocal_gender.setCurrentText(gender)
            self.combo_duration.setCurrentText(str(p["duration"]))
            self.combo_max_mode.setCurrentText(str(p["max_mode"]))
            self.combo_weirdness.setCurrentText(f"{p['weirdness']}%")
            self.combo_style_inf.setCurrentText(f"{p['style_influence']}%")
            self.combo_variety.setCurrentText(str(p["variety"]))
            self.combo_personalize.setCurrentText(str(p["personalize"]))
            if hasattr(self, "chk_include_more_opts"):
                self.chk_include_more_opts.setChecked(True)
        finally:
            self._suppress_more_opts_save = False
        self._save_more_options_state()
        if hasattr(self, "chk_human_vocal_style") and self.chk_human_vocal_style.isChecked() and self.txt_style.toPlainText().strip():
            self._prepared_style_text()
        if hasattr(self, "btn_toggle_more_opts") and not self.btn_toggle_more_opts.isChecked():
            self.btn_toggle_more_opts.setChecked(True)
        if hasattr(self, "lbl_download_status"):
            self.lbl_download_status.setText(
                f"✨ Recommended Suno More Options: {preset_name} | Vocal={gender} | Max=On | Weird={p['weirdness']}% | StyleInf={p['style_influence']}%"
            )

    def _save_more_options_state(self):
        if getattr(self, "_suppress_more_opts_save", False):
            return
        config_manager.set("suno_more_options", self._get_more_options_payload())

    def _on_more_option_edited(self, _text: str = ""):
        if getattr(self, "_suppress_more_opts_save", False):
            return
        if self.combo_more_preset.currentText() != "Custom":
            self._suppress_more_opts_save = True
            self.combo_more_preset.setCurrentText("Custom")
            self._suppress_more_opts_save = False
        self._save_more_options_state()

    def _on_more_preset_changed(self, preset_name: str):
        if getattr(self, "_suppress_more_opts_save", False) or preset_name not in SUNO_MORE_OPTION_PRESETS:
            self._save_more_options_state()
            return
        p = SUNO_MORE_OPTION_PRESETS[preset_name]
        self._suppress_more_opts_save = True
        try:
            self.txt_negative.setText(str(p["exclude"]))
            self.combo_vocal_gender.setCurrentText(str(p["vocal_gender"]))
            self.combo_duration.setCurrentText(str(p["duration"]))
            self.combo_max_mode.setCurrentText(str(p["max_mode"]))
            self.combo_weirdness.setCurrentText(f"{p['weirdness']}%")
            self.combo_style_inf.setCurrentText(f"{p['style_influence']}%")
            self.combo_variety.setCurrentText(str(p["variety"]))
            self.combo_personalize.setCurrentText(str(p["personalize"]))
        finally:
            self._suppress_more_opts_save = False
        self._save_more_options_state()
        if hasattr(self, "lbl_download_status"):
            self.lbl_download_status.setText(f"🎛️ Applied Suno Preset: {preset_name}")

    @staticmethod
    def _sanitize_track_dict(tr: dict) -> dict:
        out = {}
        for k, v in (tr or {}).items():
            if isinstance(v, (str, int, float, bool)) or v is None:
                out[k] = v
            elif isinstance(v, (list, dict)):
                out[k] = v
        out.setdefault("title", "Untitled Song")
        out.setdefault("style_prompt", "")
        out.setdefault("lyrics", "")
        out.setdefault("negative_prompt", "")
        return out

    def _restore_tracks_state(self):
        """Restore persisted Suno queue and selected track index from config_manager."""
        saved_tracks = config_manager.get("suno_browser_tracks", [])
        if isinstance(saved_tracks, list):
            valid = [self._sanitize_track_dict(t) for t in saved_tracks if isinstance(t, dict)]
            if valid:
                self.tracks = valid[:100]
        try:
            saved_idx = int(config_manager.get("suno_browser_active_index", 0) or 0)
        except Exception:
            saved_idx = 0
        self.current_index = max(0, min(saved_idx, len(self.tracks) - 1))

    def _persist_tracks_state(self):
        """Persist current Suno track queue edits and selected index to disk."""
        if not self.tracks:
            return
        sanitized = [self._sanitize_track_dict(t) for t in self.tracks[:100]]
        config_manager.config["suno_browser_tracks"] = sanitized
        config_manager.config["suno_browser_active_index"] = int(max(0, min(self.current_index, len(sanitized) - 1)))
        config_manager.save()
        if callable(self.on_tracks_saved):
            try:
                self.on_tracks_saved()
            except Exception:
                pass

    def _on_track_field_edited(self, *_args):
        """Update in-memory track dict immediately on edit and debounce disk persistence."""
        if getattr(self, "_loading_track", False):
            return
        self._save_current_track_edits(persist=False)
        if hasattr(self, "_track_autosave_timer"):
            self._track_autosave_timer.start()

    def _save_current_track_edits(self, persist: bool = True) -> bool:
        """Save edited dock inputs back into self.tracks[self.current_index] (in-place)."""
        if getattr(self, "_loading_track", False) or not self.tracks:
            return False
        if hasattr(self, "_track_autosave_timer") and persist and self._track_autosave_timer.isActive():
            self._track_autosave_timer.stop()

        idx = max(0, min(self.current_index, len(self.tracks) - 1))
        track = self.tracks[idx]
        new_title = self.txt_title.text().strip() or "Untitled Song"
        new_style = self.txt_style.toPlainText().strip()
        new_lyrics = self.txt_lyrics.toPlainText().strip()
        new_neg = self.txt_negative.text().strip()

        changed = (
            str(track.get("title") or "Untitled Song").strip() != new_title
            or str(track.get("style_prompt") or "").strip() != new_style
            or str(track.get("lyrics") or "").strip() != new_lyrics
            or str(track.get("negative_prompt") or "").strip() != new_neg
        )

        track["title"] = new_title
        track["style_prompt"] = new_style
        track["lyrics"] = new_lyrics
        track["negative_prompt"] = new_neg

        if hasattr(self, "combo_track_select") and idx < self.combo_track_select.count():
            done_mark = " ✓" if (track.get("suno_done") or str(track.get("status", "")).lower() == "done") else ""
            label = f"{idx + 1}. {new_title}{done_mark}"
            if self.combo_track_select.itemText(idx) != label:
                self.combo_track_select.blockSignals(True)
                self.combo_track_select.setItemText(idx, label)
                self.combo_track_select.blockSignals(False)

        if persist:
            self._persist_tracks_state()
        return changed

    def hideEvent(self, event):
        self._save_current_track_edits(persist=True)
        super().hideEvent(event)

    def _load_current_track(self):
        self._loading_track = True
        try:
            self.refresh_account_badge()
            track = self.tracks[self.current_index]
            title = str(track.get("title") or "Untitled Song").strip()
            style = str(track.get("style_prompt") or "").strip()
            lyrics = str(track.get("lyrics") or "").strip()
            if not style and lyrics:
                _, extracted_s = self._clean_lyrics_for_suno(lyrics)
                if extracted_s:
                    style = extracted_s
                    track["style_prompt"] = style
            default_neg = str((config_manager.get("suno_more_options", {}) or {}).get("exclude") or SUNO_MORE_OPTION_PRESETS["Human Hit Radio (Recommended)"]["exclude"])
            neg = str(track.get("negative_prompt") or default_neg).strip()

            self.txt_title.setText(title)
            self.txt_style.setPlainText(style)
            self.txt_lyrics.setPlainText(lyrics)
            self.txt_negative.setText(neg)
            self._update_char_counts()

            total = len(self.tracks)
            if hasattr(self, "combo_track_select"):
                self.combo_track_select.blockSignals(True)
                self.combo_track_select.clear()
                for idx, tr in enumerate(self.tracks):
                    t_title = str(tr.get("title") or f"Track {idx + 1}").strip()
                    done_mark = " ✓" if (tr.get("suno_done") or str(tr.get("status", "")).lower() == "done") else ""
                    self.combo_track_select.addItem(f"{idx + 1}. {t_title}{done_mark}")
                self.combo_track_select.setCurrentIndex(self.current_index)
                self.combo_track_select.setVisible(total > 1)
                self.combo_track_select.blockSignals(False)

            if total > 1:
                done_cnt = sum(1 for tr in self.tracks if tr.get("suno_done") or str(tr.get("status", "")).lower() == "done")
                self.lbl_source_mode.setText(f"⚡ Batch Queue ({total} Tracks)")
                self.lbl_queue_pos.setText(f"Track {self.current_index + 1} / {total} • {done_cnt} Done")
                self.queue_nav_frame.setVisible(True)
                self.btn_prev.setEnabled(self.current_index > 0)
                self.btn_next.setEnabled(self.current_index < total - 1)
            else:
                self.lbl_source_mode.setText("🎵 Active Studio Song")
                self.lbl_queue_pos.setText("Track 1 / 1")
                self.queue_nav_frame.setVisible(False)
        finally:
            self._loading_track = False

    def update_tracks(
        self,
        tracks: List[Dict],
        start_index: int = 0,
        on_track_done: Optional[Callable[[Dict], None]] = None,
        on_tracks_saved: Optional[Callable[[], None]] = None,
    ):
        self._save_current_track_edits(persist=False)
        if tracks:
            self.tracks = tracks
        self.current_index = max(0, min(start_index, len(self.tracks) - 1))
        if on_track_done is not None:
            self.on_track_done = on_track_done
        if on_tracks_saved is not None:
            self.on_tracks_saved = on_tracks_saved
        self._load_current_track()
        self._persist_tracks_state()

    set_tracks = update_tracks

    def select_track(self, index: int, announce: bool = True):
        """Auto-save current track edits and switch to the requested track index."""
        if not self.tracks:
            return
        target = max(0, min(int(index), len(self.tracks) - 1))
        saved_changed = self._save_current_track_edits(persist=True)
        if target != self.current_index:
            self.current_index = target
            self._load_current_track()
            self._persist_tracks_state()
            if announce:
                cur_title = str(self.tracks[self.current_index].get("title") or "Untitled Song").strip()
                prefix = "💾 Auto-saved edits & selected" if saved_changed else "💾 Selected"
                self.lbl_download_status.setText(
                    f"{prefix} Track {self.current_index + 1}/{len(self.tracks)}: {cur_title}"
                )

    def _on_track_selector_changed(self, index: int):
        if getattr(self, "_loading_track", False) or index < 0:
            return
        self.select_track(index, announce=True)

    def _prev_track(self):
        if self.current_index > 0:
            self.select_track(self.current_index - 1, announce=True)

    def _next_track(self):
        if self.current_index < len(self.tracks) - 1:
            self.select_track(self.current_index + 1, announce=True)

    def _mark_created_and_next(self):
        self._save_current_track_edits(persist=False)
        track = self.tracks[self.current_index]
        track["suno_done"] = True
        track["status"] = "Done"
        rem = config_manager.consume_suno_credits(10)
        if callable(self.on_track_done):
            try:
                self.on_track_done(track)
            except Exception:
                pass
        if self.current_index < len(self.tracks) - 1:
            self.current_index += 1
        self._load_current_track()
        self._persist_tracks_state()
        self.lbl_download_status.setText(f"✅ Auto-saved & Marked Created! Est. Suno credits left: ~{rem:,}")

    def _clean_lyrics_for_suno(self, raw_lyrics: str) -> tuple[str, str]:
        """
        Prepares studio lyrics for Suno Custom Lyrics box:
        - Extracts any leading [Style: ...] tag for the Style box and removes [Style:] / [Title:] / [End] headers
        - Strips inline [Am] / [F#m7] chord brackets using shared _CHORD_TAG_RE when Strip Chords is enabled
        - Preserves real Suno vocal/section structure cues ([Intro], [Verse 1], [Pre-Chorus], [Chorus], [Bridge], [Outro])
        """
        extracted_style = ""
        if not raw_lyrics:
            return "", extracted_style

        strip_chords = hasattr(self, "chk_clean_suno_lyrics") and self.chk_clean_suno_lyrics.isChecked()
        intro_cue = ""
        out_lines: List[str] = []
        for raw_line in raw_lyrics.splitlines():
            line = raw_line.rstrip()
            st_match = re.match(r"^\s*\[(?:Style|Style\s*Prompt|Genre|Tags):\s*(.*?)\]\s*$", line, re.IGNORECASE)
            if st_match:
                if not extracted_style:
                    extracted_style = st_match.group(1).strip()
                continue
            intro_match = re.match(r"^\s*\[Intro:\s*(.*?)\]\s*$", line, re.IGNORECASE)
            if intro_match and not intro_cue:
                intro_cue = intro_match.group(1).strip()
            if re.match(r"^\s*\[(?:Title|End)\b[^\]]*\]\s*$", line, re.IGNORECASE):
                continue

            if strip_chords:
                line = _CHORD_TAG_RE.sub("", line)
                line = re.sub(r" {2,}", " ", line).strip()
                # Skip lines that were purely instrumental chords e.g. "[Am] [F] [C] [G]"
                if raw_line.strip() and not line:
                    continue

            out_lines.append(line)

        cleaned = "\n".join(out_lines).strip()
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        if not extracted_style and intro_cue:
            extracted_style = intro_cue
        return cleaned, extracted_style

    def _build_lyricist_prompt(
        self,
        title: Optional[str] = None,
        style: Optional[str] = None,
        raw_lyrics: Optional[str] = None,
    ) -> str:
        """Builds a clean song concept brief (no [Am] chord tags) for Suno's '+ Lyricist' ↑ Generate box."""
        eff_title = (title if title is not None else self.txt_title.text()).strip() or "Untitled Song"
        raw_lyr_txt = raw_lyrics if raw_lyrics is not None else self.txt_lyrics.toPlainText()
        clean_lyr, extracted_style = self._clean_lyrics_for_suno(raw_lyr_txt.strip())
        eff_style = (style if style is not None else self._prepared_style_text()).strip() or extracted_style or "modern emotive pop"
        # Grab up to 2 clean vocal lines (skipping section headers) as seed inspiration
        seed_lines = [
            l.strip() for l in clean_lyr.splitlines()
            if l.strip() and not l.strip().startswith("[") and not l.strip().startswith("(")
        ][:2]
        seed_txt = " / ".join(seed_lines)
        prompt = f"Write natural, human hit song lyrics titled \"{eff_title}\" in style ({eff_style[:140]})"
        if seed_txt:
            prompt += f" inspired by: {seed_txt[:140]}"
        return prompt[:320]

    # ── React-Compatible JavaScript Auto-Fill Engine ──
    def _build_autofill_js(
        self,
        title: Optional[str] = None,
        style: Optional[str] = None,
        lyrics: Optional[str] = None,
        negative: Optional[str] = None,
        mode: str = "all",
        auto_create: bool = False,
        lyricist_prompt: str = "",
        is_retry: bool = False,
    ) -> str:
        if title is None:
            title = self.txt_title.text().strip()
        if lyrics is None:
            lyrics = self.txt_lyrics.toPlainText().strip()
        cleaned_lyrics, extracted_style = self._clean_lyrics_for_suno(lyrics)
        lyrics_to_inject = cleaned_lyrics if (hasattr(self, "chk_clean_suno_lyrics") and self.chk_clean_suno_lyrics.isChecked()) else lyrics

        if style is None:
            style = self._prepared_style_text()
        if not style and extracted_style:
            style = extracted_style
        if negative is None:
            negative = self.txt_negative.text().strip()
        if not lyricist_prompt:
            lyricist_prompt = self._build_lyricist_prompt(title=title, style=style, raw_lyrics=lyrics)

        more_opts = self._get_more_options_payload() if hasattr(self, "combo_weirdness") else {}
        # When Vocal Gender is on 'Auto', auto-detect Male / Female from the song's Style prompt & Lyrics!
        if isinstance(more_opts, dict) and str(more_opts.get("vocal_gender", "Auto")) == "Auto":
            detected_gender = self._detect_vocal_gender_from_song(style, lyrics_to_inject)
            if detected_gender in ("Male", "Female"):
                more_opts = dict(more_opts)
                more_opts["vocal_gender"] = detected_gender
                if hasattr(self, "combo_vocal_gender"):
                    self._suppress_more_opts_save = True
                    try:
                        self.combo_vocal_gender.setCurrentText(detected_gender)
                    finally:
                        self._suppress_more_opts_save = False
        include_more_opts = (
            True
            if mode == "options"
            else (bool(more_opts.get("include_in_autofill", True)) if isinstance(more_opts, dict) else True)
        )
        payload = json.dumps({
            "title": title,
            "style": style,
            "lyrics": lyrics_to_inject,
            "negative": negative,
            "mode": mode,
            "auto_create": bool(auto_create),
            "lyricist_prompt": lyricist_prompt,
            "more_options": more_opts,
            "include_more_options": include_more_opts,
            "is_retry": bool(is_retry),
        }, ensure_ascii=False)

        return f"""
        (function() {{
            const data = {payload};

            function queryAllDeep(selector, root) {{
                const start = root || document;
                const results = [];
                try {{
                    results.push(...Array.from(start.querySelectorAll(selector)));
                }} catch (_e) {{}}
                try {{
                    const all = start.querySelectorAll('*');
                    for (const node of all) {{
                        if (node && node.shadowRoot) {{
                            results.push(...queryAllDeep(selector, node.shadowRoot));
                        }}
                    }}
                }} catch (_e) {{}}
                return results;
            }}

            function isVisible(el) {{
                if (!el) return false;
                if (el.disabled || el.readOnly) return false;
                const cs = window.getComputedStyle ? window.getComputedStyle(el) : null;
                if (cs && (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0')) return false;
                if (el.offsetParent !== null) return true;
                const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
                if (rect && (rect.width > 0 || rect.height > 0)) return true;
                return Boolean(cs && cs.position === 'fixed');
            }}

            function hasRetainedValue(el, expected) {{
                if (!el) return false;
                const exp = String(expected == null ? '' : expected).replace(/\\s+/g, ' ').trim();
                if (!exp) return true;
                const raw = (el.isContentEditable || el.getAttribute('contenteditable') === 'true')
                    ? (el.innerText || el.textContent || '')
                    : (el.value || '');
                const act = String(raw || '').replace(/\\s+/g, ' ').trim();
                if (!act) return false;
                const probe = exp.slice(0, Math.min(24, exp.length));
                return act.includes(probe) || act.length >= Math.min(8, exp.length);
            }}

            function setContentEditableLines(el, strVal) {{
                try {{
                    const lines = strVal.split(/\\r?\\n/);
                    const frag = document.createDocumentFragment();
                    for (const line of lines) {{
                        const p = document.createElement('p');
                        if (line.length === 0) {{
                            p.appendChild(document.createElement('br'));
                        }} else {{
                            p.appendChild(document.createTextNode(line));
                        }}
                        frag.appendChild(p);
                    }}
                    el.replaceChildren(frag);
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }} catch (_e) {{
                    el.textContent = strVal;
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
            }}

            function setReactValue(el, val) {{
                if (!el) return false;
                const strVal = String(val == null ? '' : val);
                if (typeof el.scrollIntoView === 'function') {{
                    try {{ el.scrollIntoView({{ block: 'nearest' }}); }} catch (_e) {{}}
                }}
                if (typeof el.focus === 'function') el.focus();
                if (el.isContentEditable || (el.hasAttribute && el.hasAttribute('contenteditable') && String(el.getAttribute('contenteditable')).toLowerCase() !== 'false')) {{
                    let applied = false;
                    // 1) Try synthetic paste first so ProseMirror/TipTap/Lexical convert newlines cleanly into paragraphs
                    try {{
                        if (window.getSelection && document.createRange) {{
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            const sel = window.getSelection();
                            sel.removeAllRanges();
                            sel.addRange(range);
                        }}
                        if (typeof DataTransfer === 'function' && typeof ClipboardEvent === 'function') {{
                            const dt = new DataTransfer();
                            dt.setData('text/plain', strVal);
                            const pasteEvt = new ClipboardEvent('paste', {{ bubbles: true, cancelable: true, clipboardData: dt }});
                            el.dispatchEvent(pasteEvt);
                            if (hasRetainedValue(el, strVal)) applied = true;
                        }}
                    }} catch (_e) {{}}
                    // 2) Fallback to execCommand insertText (select-all + replace)
                    if (!applied) {{
                        try {{
                            if (window.getSelection && document.createRange) {{
                                const range = document.createRange();
                                range.selectNodeContents(el);
                                const sel = window.getSelection();
                                sel.removeAllRanges();
                                sel.addRange(range);
                            }}
                            if (typeof document.execCommand === 'function') {{
                                document.execCommand('insertText', false, strVal);
                                if (hasRetainedValue(el, strVal)) applied = true;
                            }}
                        }} catch (_e) {{}}
                    }}
                    // 3) Fallback to structured paragraph nodes so multiline lyrics never collapse onto 1 line
                    const curTxt = String(el.innerText || el.textContent || '');
                    const needsMultiline = strVal.includes('\\n') && !curTxt.includes('\\n');
                    if (!applied || !hasRetainedValue(el, strVal) || needsMultiline) {{
                        setContentEditableLines(el, strVal);
                    }}
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    return hasRetainedValue(el, strVal);
                }}
                let targetVal = strVal;
                if (el.maxLength && el.maxLength > 0 && targetVal.length > el.maxLength) {{
                    targetVal = targetVal.slice(0, el.maxLength);
                }}
                const prevVal = String(el.value || '');
                const proto = el.tagName === 'TEXTAREA'
                    ? window.HTMLTextAreaElement.prototype
                    : window.HTMLInputElement.prototype;
                const desc = Object.getOwnPropertyDescriptor(proto, 'value');
                if (desc && desc.set) {{
                    desc.set.call(el, targetVal);
                }} else {{
                    el.value = targetVal;
                }}
                if (el._valueTracker && typeof el._valueTracker.setValue === 'function') {{
                    el._valueTracker.setValue(prevVal !== targetVal ? prevVal : '__smg_prev__');
                }}
                // Dispatch standard bubbling 'input' + 'change' (NEVER 'beforeinput' after value set, which can duplicate text!)
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                // Fallback for custom React/editor wrappers that ignore direct value setter
                if (String(el.value || '') !== targetVal) {{
                    try {{
                        if (typeof el.select === 'function') el.select();
                        if (typeof document.execCommand === 'function') {{
                            document.execCommand('insertText', false, targetVal);
                        }}
                    }} catch (_e) {{}}
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                return hasRetainedValue(el, targetVal);
            }}

            function isMainLyricsHint(h) {{
                return /write some lyrics|write your lyrics|write lyrics|one line at a time|add your own lyrics|leave blank(?: for)?(?: an)? instrumental|enter(?: your)?(?: own)? lyrics|paste lyrics|\\[verse\\]|enter your own|song words|your own lyrics/i.test(h || '');
            }}

            function isLyricistBox(el) {{
                if (!el || (el.tagName !== 'TEXTAREA' && el.tagName !== 'INPUT' && !el.isContentEditable && el.getAttribute('contenteditable') !== 'true')) return false;
                const h = ((el.placeholder || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('data-placeholder') || '') + ' ' + (el.name || '')).toLowerCase();
                if (isMainLyricsHint(h)) return false;
                // Only treat as Lyricist prompt box when its OWN placeholder/aria-label explicitly asks for a lyricist idea
                if (/write a .*song about|describe your song idea|lyricist prompt|prompt for lyrics|what is your song about/i.test(h)) return true;
                // Or when it lives inside an explicit modal/popover dialog while another main lyrics textarea exists
                let p = el.parentElement;
                for (let d = 0; d < 4 && p; d++) {{
                    const role = (p.getAttribute && (p.getAttribute('role') || '')).toLowerCase();
                    if (role === 'dialog' || p.getAttribute('aria-modal') === 'true') {{
                        const pt = (p.innerText || p.textContent || '').slice(0, 140).toLowerCase();
                        if (/lyricist|generate lyrics|write a .*song/i.test(pt)) return true;
                    }}
                    p = p.parentElement;
                }}
                return false;
            }}

            function isSearchOrNavInput(el) {{
                if (!el) return false;
                if ((el.type || '').toLowerCase() === 'search') return true;
                const h = ((el.placeholder || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.name || '')).toLowerCase();
                if (/\\bsearch\\b|filter songs/i.test(h)) return true;
                let p = el.parentElement;
                for (let d = 0; d < 5 && p; d++) {{
                    const role = (p.getAttribute && (p.getAttribute('role') || '')).toLowerCase();
                    if (p.tagName === 'NAV' || p.tagName === 'HEADER' || role === 'search') return true;
                    p = p.parentElement;
                }}
                return false;
            }}

            function getAriaAndLabelText(el) {{
                if (!el) return '';
                let parts = [];
                try {{
                    const labelledBy = (el.getAttribute('aria-labelledby') || '').trim();
                    if (labelledBy) {{
                        for (const lid of labelledBy.split(/\\s+/)) {{
                            const lnode = lid ? document.getElementById(lid) : null;
                            if (lnode) parts.push(lnode.innerText || lnode.textContent || '');
                        }}
                    }}
                    if (el.labels && el.labels.length) {{
                        for (const lb of Array.from(el.labels)) {{
                            parts.push(lb.innerText || lb.textContent || '');
                        }}
                    }} else if (el.id) {{
                        const forLbl = document.querySelector(`label[for="${{CSS.escape(el.id)}}"]`);
                        if (forLbl) parts.push(forLbl.innerText || forLbl.textContent || '');
                    }}
                }} catch (_e) {{}}
                return parts.join(' ').replace(/\\s+/g, ' ').trim();
            }}

            function getSectionLabel(el) {{
                let p = el.parentElement;
                let collected = [];
                const ariaLbl = getAriaAndLabelText(el);
                if (ariaLbl) collected.push(ariaLbl.toLowerCase());
                for (let d = 0; d < 5 && p; d++) {{
                    // Only count real sibling text fields (ignore checkboxes/switches/ranges and ignore nested nodes inside el)
                    const subFields = Array.from(p.querySelectorAll('textarea, input[type="text"], input:not([type]), [contenteditable="true"], [contenteditable=""], [contenteditable="plaintext-only"], [role="textbox"]'))
                        .filter(f => !el.contains(f) && !f.contains(el) && isVisible(f) && !isLyricistBox(f) && !isSearchOrNavInput(f));
                    const lbls = Array.from(p.querySelectorAll('label, h1, h2, h3, h4, legend, span, p, button'))
                        .filter(n => {{
                            if (n === el || n.contains(el) || el.contains(n) || n.children.length > 2) return false;
                            // If node n sits inside a nested sibling box wrapping another input field (e.g. .exclude-row), it labels THAT sibling field, not el!
                            const siblingWrap = Array.from(p.children).find(ch => ch !== el && !ch.contains(el) && ch.contains(n) && ch.querySelector('textarea, input[type="text"], input:not([type]), [contenteditable="true"], [role="textbox"]'));
                            if (siblingWrap) return false;
                            // Skip sibling action/pill buttons inside a card (e.g. "Exclude styles" toggle inside Styles card)
                            if (n.tagName === 'BUTTON') {{
                                const bt = (n.innerText || n.textContent || '').trim().toLowerCase();
                                if (/exclude|negative|audio|weirdness|reset|\\+/i.test(bt)) return false;
                            }}
                            return true;
                        }});
                    for (const n of lbls) {{
                        const t = (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim();
                        if (t && t.length <= 42 && !/lyricist|write a .*song/i.test(t)) collected.push(t.toLowerCase());
                    }}
                    if (subFields.length > 1 || collected.length >= 4) break;
                    p = p.parentElement;
                }}
                return collected.join(' | ');
            }}

            function findLyricistContainer() {{
                const tas = Array.from(document.querySelectorAll('textarea, input[type="text"], input:not([type])')).filter(isVisible);
                for (const ta of tas) {{
                    if (isLyricistBox(ta)) {{
                        let p = ta.parentElement;
                        for (let d = 0; d < 3 && p; d++) {{
                            if (p.querySelector('button') && !/lyrics/i.test((p.querySelector('h1,h2,h3,h4')?.innerText || '').trim())) {{
                                return {{ container: p, textarea: ta }};
                            }}
                            p = p.parentElement;
                        }}
                        return {{ container: ta.parentElement, textarea: ta }};
                    }}
                }}
                return null;
            }}

            function closeLyricistPopover() {{
                const found = findLyricistContainer();
                if (!found || !found.container) return false;
                const btns = Array.from(found.container.querySelectorAll('button, [role="button"]')).filter(isVisible);
                for (const b of btns) {{
                    const t = (b.innerText || b.textContent || '').trim();
                    const ar = (b.getAttribute('aria-label') || b.getAttribute('title') || '').toLowerCase();
                    if (t === '×' || t === '✕' || t.toLowerCase() === 'x' || /close|dismiss/i.test(ar)) {{
                        b.click();
                        return true;
                    }}
                }}
                return false;
            }}

            function clickGenerateInLyricist(container) {{
                if (!container) return false;
                const btns = Array.from(container.querySelectorAll('button, [role="button"]')).filter(isVisible);
                for (const b of btns) {{
                    const ar = (b.getAttribute('aria-label') || b.getAttribute('title') || '').toLowerCase();
                    const txt = (b.innerText || b.textContent || '').trim().toLowerCase();
                    if (/generate|submit|send/i.test(ar) || txt === 'generate' || txt === '↑') {{
                        if (!b.disabled && typeof b.click === 'function') {{
                            b.click();
                            return true;
                        }}
                    }}
                }}
                const cand = btns.filter(b => {{
                    const t = (b.innerText || b.textContent || '').trim();
                    const ar = (b.getAttribute('aria-label') || '').toLowerCase();
                    return t !== '×' && t !== '✕' && !/lyricist|close/i.test(ar + ' ' + t);
                }});
                if (cand.length > 0) {{
                    cand[cand.length - 1].click();
                    return true;
                }}
                return false;
            }}

            function isOptionCtrlButton(btn) {{
                if (!btn || !isVisible(btn)) return false;
                const role = (btn.getAttribute('role') || '').toLowerCase();
                if (role === 'switch' || (btn.tagName === 'INPUT' && (btn.type === 'checkbox' || btn.type === 'radio'))) return true;
                const txt = (btn.innerText || btn.textContent || '').replace(/\\s+/g, ' ').trim();
                const ar = (btn.getAttribute('aria-label') || btn.getAttribute('title') || '').toLowerCase();
                if (/info|tooltip|help|reset|clear|close/i.test(ar)) return false;
                if (/^(m|f)$/i.test(txt)) return true;
                if (!txt || /^[i?↺]+$/i.test(txt)) {{
                    return /male|female|on|off|auto|custom|toggle|enable|disable/i.test(ar);
                }}
                return /^(male|female|off|on|auto|custom|tight|normal|balanced|high)$/i.test(txt) || txt.length >= 2;
            }}

            function findRowByLabel(labelRegex) {{
                const optionLabelKeys = [
                    'vocal gender', 'duration', 'max mode', 'weirdness',
                    'style influence', 'audio influence', 'variety', 'personalize', 'my taste'
                ];
                const nodes = queryAllDeep('span, label, div, p, h3, h4')
                    .filter(el => {{
                        if (!isVisible(el) || el.children.length > 4) return false;
                        const ownCtrls = Array.from(el.querySelectorAll('button, [role="radio"], [role="switch"], [role="slider"], input[type="range"], input[type="checkbox"]'))
                            .filter(c => c.getAttribute('role') === 'slider' || c.getAttribute('role') === 'switch' || c.tagName === 'INPUT' || isOptionCtrlButton(c));
                        return ownCtrls.length === 0;
                    }});
                let bestRow = null;
                let bestScore = 9999;
                for (const n of nodes) {{
                    const rawTxt = (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim();
                    const cleanTxt = rawTxt.replace(/\\d+\\s*%/g, '').trim();
                    if (cleanTxt && cleanTxt.length < 48 && labelRegex.test(cleanTxt)) {{
                        let row = n.parentElement;
                        for (let depth = 0; depth < 7 && row; depth++) {{
                            const rowTxt = (row.innerText || row.textContent || '').toLowerCase();
                            let labelHits = 0;
                            for (const k of optionLabelKeys) {{
                                if (rowTxt.includes(k)) labelHits++;
                            }}
                            // Never climb into an outer list container wrapping multiple More Options rows
                            if (labelHits > 1) break;
                            const hasSwitch = Boolean(row.querySelector('[role="switch"], input[type="checkbox"]'));
                            const realBtns = Array.from(row.querySelectorAll('button, [role="radio"], [role="button"]')).filter(isOptionCtrlButton);
                            const hasSlider = Boolean(row.querySelector('input[type="range"], [role="slider"], [data-orientation="horizontal"]'));
                            const hasTicks = Array.from(row.querySelectorAll('div, span')).some(c => c.children && c.children.length >= 5 && c.children.length <= 24);
                            if (hasSwitch || realBtns.length >= 2 || hasSlider || hasTicks) {{
                                if (depth < bestScore) {{
                                    bestScore = depth;
                                    bestRow = row;
                                }}
                                break;
                            }}
                            row = row.parentElement;
                        }}
                    }}
                }}
                return bestRow;
            }}

            function clickOptionButton(row, targetText, allowAuto) {{
                if (!row || !targetText) return false;
                if (typeof row.scrollIntoView === 'function') {{
                    try {{ row.scrollIntoView({{ block: 'center' }}); }} catch (_e) {{}}
                }}
                const targetLow = String(targetText).trim().toLowerCase();

                // 1. Handle binary switch / checkbox controls for On / Off (e.g. Max Mode, Personalize / My Taste)
                if (targetLow === 'on' || targetLow === 'off') {{
                    const wantOn = (targetLow === 'on');
                    const sw = row.querySelector('[role="switch"], input[type="checkbox"]');
                    if (sw && isVisible(sw)) {{
                        const ds = (sw.getAttribute('data-state') || '').toLowerCase();
                        const isOn = (
                            sw.checked === true ||
                            sw.getAttribute('aria-checked') === 'true' ||
                            ds === 'checked' || ds === 'on' || ds === 'active'
                        );
                        if (isOn !== wantOn && typeof sw.click === 'function') {{
                            sw.click();
                        }}
                        return true;
                    }}
                }}

                const btns = Array.from(row.querySelectorAll('button, [role="radio"], [role="button"]'))
                    .filter(isVisible);

                function isBtnSelected(b) {{
                    const ds = (b.getAttribute('data-state') || '').toLowerCase();
                    if (
                        b.getAttribute('aria-pressed') === 'true' ||
                        b.getAttribute('aria-checked') === 'true' ||
                        b.getAttribute('aria-selected') === 'true' ||
                        ds === 'active' || ds === 'on' || ds === 'checked'
                    ) return true;
                    if (
                        b.getAttribute('aria-pressed') === 'false' ||
                        b.getAttribute('aria-checked') === 'false' ||
                        b.getAttribute('aria-selected') === 'false' ||
                        ds === 'inactive' || ds === 'off' || ds === 'unchecked'
                    ) return false;
                    // For Tailwind pills without aria-pressed (e.g. Suno Vocal Gender / Duration):
                    // compare ACTUAL computed backgroundColor pill fill instead of raw className strings
                    // (which contain false-positive 'hover:bg-background' / 'data-[state=on]:bg-...' tokens!).
                    try {{
                        const cs = window.getComputedStyle ? window.getComputedStyle(b) : null;
                        if (cs && cs.backgroundColor) {{
                            const m = cs.backgroundColor.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/i);
                            if (m) {{
                                const r = parseInt(m[1], 10), g = parseInt(m[2], 10), bl = parseInt(m[3], 10);
                                const a = m[4] !== undefined ? parseFloat(m[4]) : 1.0;
                                if (a > 0.08 && (r + g + b_safe(bl)) > 48) return true;
                            }}
                        }}
                    }} catch (_e) {{}}
                    return false;
                }}
                function b_safe(v) {{ return isNaN(v) ? 0 : v; }}

                // Handle Vocal Gender = Auto when only Male/Female toggle pills exist (unselect active pill)
                if (!allowAuto && targetLow === 'auto') {{
                    for (const b of btns) {{
                        const bt = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                        if (bt === 'auto') {{
                            if (!isBtnSelected(b) && typeof b.click === 'function') b.click();
                            return true;
                        }}
                    }}
                    for (const b of btns) {{
                        const bt = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                        if (/^(male|female|m|f)$/.test(bt) && isBtnSelected(b)) {{
                            if (typeof b.click === 'function') b.click();
                            return true;
                        }}
                    }}
                    return true;
                }}

                const aliasMap = {{
                    'male': ['male', 'm'],
                    'female': ['female', 'f'],
                    'on': ['on', 'enabled', 'yes'],
                    'off': ['off', 'disabled', 'no'],
                    'auto': ['auto', 'default'],
                    'custom': ['custom', 'manual']
                }};
                const accepted = aliasMap[targetLow] || [targetLow];

                for (const b of btns) {{
                    const bt = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    const ba = (b.getAttribute('aria-label') || b.getAttribute('title') || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    if (accepted.includes(bt) || accepted.includes(ba)) {{
                        if (!isBtnSelected(b) && typeof b.click === 'function') b.click();
                        return true;
                    }}
                }}
                return false;
            }}

            function setSliderRatio(row, ratio) {{
                if (!row) return false;
                if (typeof row.scrollIntoView === 'function') {{
                    try {{ row.scrollIntoView({{ block: 'center' }}); }} catch (_e) {{}}
                }}
                const clamped = Math.max(0.0, Math.min(1.0, ratio));
                const rangeEl = row.querySelector('input[type="range"]');
                if (rangeEl) {{
                    const mn = parseFloat(rangeEl.min || '0');
                    const mx = parseFloat(rangeEl.max || '100');
                    const val = Math.round(mn + clamped * (mx - mn));
                    return setReactValue(rangeEl, String(val));
                }}
                const ariaSlider = row.querySelector('[role="slider"]');
                const oriented = row.querySelector('[data-orientation="horizontal"]');
                let track = oriented || ariaSlider;
                if (ariaSlider) {{
                    let bestWidth = (track && track.getBoundingClientRect) ? track.getBoundingClientRect().width : 0;
                    let cur = ariaSlider.parentElement;
                    for (let d = 0; d < 5 && cur && cur !== row && row.contains(cur); d++) {{
                        const cTxt = (cur.innerText || cur.textContent || '').trim();
                        if (/weirdness|influence|variety|duration/i.test(cTxt)) break;
                        const r = cur.getBoundingClientRect ? cur.getBoundingClientRect() : null;
                        if (r && r.width > bestWidth && r.height <= 64) {{
                            bestWidth = r.width;
                            track = cur;
                        }}
                        cur = cur.parentElement;
                    }}
                }}
                if (track && track.getBoundingClientRect) {{
                    const rect = track.getBoundingClientRect();
                    if (rect.width > 10) {{
                        const x = rect.left + clamped * rect.width;
                        const y = rect.top + rect.height / 2;
                        const PtrEv = typeof window.PointerEvent === 'function' ? window.PointerEvent : window.MouseEvent;
                        for (const evType of ['pointerdown', 'pointermove', 'pointerup']) {{
                            track.dispatchEvent(new PtrEv(evType, {{ bubbles: true, cancelable: true, clientX: x, clientY: y, pointerId: 1, isPrimary: true, button: 0, buttons: evType === 'pointerup' ? 0 : 1 }}));
                        }}
                        for (const evType of ['mousedown', 'mousemove', 'mouseup', 'click']) {{
                            track.dispatchEvent(new MouseEvent(evType, {{ bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, buttons: evType === 'mouseup' ? 0 : 1 }}));
                        }}
                        // Radix-UI / ARIA slider keyboard fallback if aria-valuenow did not update from pointer events
                        if (ariaSlider && ariaSlider.getAttribute('aria-valuemin') !== null && ariaSlider.getAttribute('aria-valuemax') !== null) {{
                            const mn = parseFloat(ariaSlider.getAttribute('aria-valuemin') || '0');
                            const mx = parseFloat(ariaSlider.getAttribute('aria-valuemax') || '100');
                            const targetVal = Math.round(mn + clamped * (mx - mn));
                            const curNow = parseFloat(ariaSlider.getAttribute('aria-valuenow') || '-999');
                            if (Math.abs(curNow - targetVal) > Math.max(2, (mx - mn) * 0.06)) {{
                                if (typeof ariaSlider.focus === 'function') ariaSlider.focus();
                                const step = Math.max(1, parseFloat(ariaSlider.getAttribute('aria-valuestep') || '1') || 1);
                                const deltaSteps = Math.round((targetVal - (isNaN(curNow) ? mn : curNow)) / step);
                                const keyName = deltaSteps >= 0 ? 'ArrowRight' : 'ArrowLeft';
                                const count = Math.min(120, Math.abs(deltaSteps));
                                for (let k = 0; k < count; k++) {{
                                    ariaSlider.dispatchEvent(new KeyboardEvent('keydown', {{ bubbles: true, cancelable: true, key: keyName }}));
                                }}
                            }}
                        }}
                        // Also click nearest child tick bar if track renders discrete vertical bars inside
                        const ticks = Array.from(track.querySelectorAll('div, span, button')).filter(el => isVisible(el) && el !== ariaSlider && el.children.length === 0);
                        if (ticks.length >= 5 && ticks.length <= 24) {{
                            const tidx = Math.max(0, Math.min(ticks.length - 1, Math.round(clamped * (ticks.length - 1))));
                            if (typeof ticks[tidx].click === 'function') ticks[tidx].click();
                        }}
                        return true;
                    }}
                }}
                // Fallback for Suno discrete vertical tick-bar sliders (>= 5 sibling bar controls in a flex container)
                const containers = Array.from(row.querySelectorAll('div, span')).filter(el => el.children && el.children.length >= 5);
                for (const c of containers) {{
                    const ticks = Array.from(c.children).filter(isVisible);
                    if (ticks.length >= 5 && ticks.length <= 24) {{
                        const idx = Math.max(0, Math.min(ticks.length - 1, Math.round(clamped * (ticks.length - 1))));
                        const targetTick = ticks[idx];
                        const PtrEv = typeof window.PointerEvent === 'function' ? window.PointerEvent : window.MouseEvent;
                        targetTick.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, pointerId: 1, isPrimary: true, button: 0, buttons: 1 }}));
                        targetTick.dispatchEvent(new PtrEv('pointerup', {{ bubbles: true, cancelable: true, pointerId: 1, isPrimary: true, button: 0, buttons: 0 }}));
                        if (typeof targetTick.click === 'function') targetTick.click();
                        return true;
                    }}
                }}
                return false;
            }}

            function isStyleHintText(txt) {{
                return /\\bstyles?\\b|style of music|genre|vibe|describe.*sound|describe.*style|enter styles|add styles|musical style|\\bbpm\\b|instruments?|\\btags\\b|mood|vocal style/i.test(txt || '');
            }}

            if (data.mode === 'focused') {{
                const active = document.activeElement;
                if (active && (active.tagName === 'TEXTAREA' || active.tagName === 'INPUT' || active.isContentEditable || active.getAttribute('role') === 'textbox')) {{
                    const ownH = ((active.placeholder || '') + ' ' + (active.getAttribute('aria-label') || '') + ' ' + (active.getAttribute('data-placeholder') || '') + ' ' + (active.name || '') + ' ' + (active.id || '')).toLowerCase();
                    const secH = getSectionLabel(active);
                    let val = data.lyrics || data.style || data.title;
                    if (isLyricistBox(active)) {{
                        val = data.lyricist_prompt;
                    }} else if (/exclude|negative|avoid/i.test(ownH) && data.negative) {{
                        val = data.negative;
                    }} else if (isStyleHintText(ownH) && data.style) {{
                        val = data.style;
                    }} else if (/title|song name/i.test(ownH) && !isMainLyricsHint(ownH) && data.title) {{
                        val = data.title;
                    }} else if (/exclude|negative|avoid/i.test(secH) && data.negative && !isRichTextBox(active)) {{
                        val = data.negative;
                    }} else if (
                        (isStyleHintText(secH) || (active.maxLength && active.maxLength >= 50 && active.maxLength <= 1200 && !isMainLyricsHint(ownH)))
                        && data.style
                    ) {{
                        val = data.style;
                    }} else if ((active.tagName === 'INPUT' || /title|song name/i.test(secH)) && !isMainLyricsHint(ownH) && data.title) {{
                        val = data.title;
                    }}
                    return setReactValue(active, val) ? 'focused_ok' : 'no_focus';
                }}
                return 'no_focus';
            }}

            // Special Mode: Populate Suno "+ Lyricist" prompt box and click its orange ↑ Generate button
            if (data.mode === 'lyricist_generate') {{
                let found = findLyricistContainer();
                if (!found) {{
                    const allBtns = Array.from(document.querySelectorAll('button, [role="button"]')).filter(isVisible);
                    for (const b of allBtns) {{
                        if (/lyricist|by line|auto/i.test((b.innerText || b.textContent || '').trim())) {{
                            b.click();
                            break;
                        }}
                    }}
                    found = findLyricistContainer();
                }}
                if (found && found.textarea) {{
                    setReactValue(found.textarea, data.lyricist_prompt);
                    const clicked = clickGenerateInLyricist(found.container);
                    return clicked ? 'lyricist_prompt,lyricist_generate' : 'lyricist_prompt';
                }}
                return 'lyricist_not_found';
            }}

            // 1. Ensure Custom Mode toggle / tab is active without accidentally toggling Custom OFF (never match Duration -> Custom)
            let openedCustom = false;
            const switches = Array.from(document.querySelectorAll('button, [role="tab"], [role="radio"], [role="switch"], label, input[type="checkbox"]')).filter(isVisible);
            for (const sw of switches) {{
                const rawTxt = (sw.innerText || sw.textContent || sw.getAttribute('aria-label') || '');
                const firstLine = (rawTxt.split(/\\r?\\n/)[0] || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                const txt = rawTxt.replace(/\\s+/g, ' ').trim().toLowerCase();
                if (txt === 'custom' || firstLine === 'custom' || txt === 'custom mode' || txt.includes('custom mode')) {{
                    // Never mistake More Options -> Duration ("Custom | Auto") for top-level Custom Mode ("Simple | Custom")
                    if (txt === 'custom' || firstLine === 'custom') {{
                        let grpNode = sw.parentElement;
                        if (grpNode && grpNode.children && grpNode.children.length < 2 && grpNode.parentElement) {{
                            grpNode = grpNode.parentElement;
                        }}
                        const grpTxt = grpNode ? (grpNode.innerText || grpNode.textContent || '').slice(0, 80).toLowerCase() : '';
                        if (!/\\bsimple\\b/.test(grpTxt) && (/\\bduration\\b/.test(grpTxt) || /\\bauto\\b/.test(grpTxt))) {{
                            continue;
                        }}
                    }}
                    const ds = (sw.getAttribute('data-state') || '').toLowerCase();
                    const checked = (
                        sw.getAttribute('aria-checked') === 'true' ||
                        sw.getAttribute('aria-selected') === 'true' ||
                        sw.getAttribute('aria-pressed') === 'true' ||
                        sw.checked === true ||
                        ds === 'active' || ds === 'checked' || ds === 'on'
                    );
                    let simpleActive = false;
                    if (sw.parentElement) {{
                        const sibs = Array.from(sw.parentElement.querySelectorAll('button, [role="tab"], [role="radio"]'));
                        for (const sb of sibs) {{
                            if ((sb.innerText || sb.textContent || '').trim().toLowerCase() === 'simple') {{
                                const sds = (sb.getAttribute('data-state') || '').toLowerCase();
                                simpleActive = sb.getAttribute('aria-selected') === 'true' || sb.getAttribute('aria-pressed') === 'true' || sds === 'active';
                            }}
                        }}
                    }}
                    const explicitOff = (
                        sw.getAttribute('aria-checked') === 'false' ||
                        sw.getAttribute('aria-selected') === 'false' ||
                        sw.getAttribute('aria-pressed') === 'false' ||
                        sw.checked === false ||
                        ds === 'inactive' || ds === 'off' || ds === 'unchecked'
                    );
                    const mainTaCount = Array.from(document.querySelectorAll('textarea')).filter(e => isVisible(e) && !isLyricistBox(e)).length;
                    if (!checked && (simpleActive || explicitOff || mainTaCount < 2)) {{
                        if (typeof sw.click === 'function') {{
                            sw.click();
                            openedCustom = true;
                        }}
                    }}
                    break;
                }}
            }}

            // Dismiss + Lyricist overlay ONLY if it has a blocking Close/Dismiss button and distinct popover
            if (data.mode === 'all' || data.mode === 'lyrics') {{
                closeLyricistPopover();
            }}

            // Ensure "Instrumental" toggle is OFF when filling lyrics (otherwise Suno hides the Lyrics textarea!)
            let toggledInstOff = false;
            if ((data.mode === 'all' || data.mode === 'lyrics') && data.lyrics) {{
                const instSw = queryAllDeep('button, [role="switch"], input[type="checkbox"], [role="button"]').filter(isVisible);
                for (const sw of instSw) {{
                    const txt = (sw.innerText || sw.textContent || sw.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    if (txt === 'instrumental') {{
                        const ds = (sw.getAttribute('data-state') || '').toLowerCase();
                        const isOn = sw.checked === true || sw.getAttribute('aria-checked') === 'true' || sw.getAttribute('aria-pressed') === 'true' || ds === 'checked' || ds === 'on' || ds === 'active';
                        if (isOn && typeof sw.click === 'function') {{
                            sw.click();
                            toggledInstOff = true;
                        }}
                        break;
                    }}
                }}
                // If Suno Lyrics section has an "Auto | Write" / "Full Song | By Line" mode tab, ensure Write / Full Song is active
                const lyrModeTabs = queryAllDeep('button, [role="tab"], [role="radio"]').filter(isVisible);
                for (const tb of lyrModeTabs) {{
                    const tt = (tb.innerText || tb.textContent || tb.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    if (tt === 'write' || tt === 'write lyrics' || tt === 'manual' || tt === 'full song' || tt === 'custom lyrics') {{
                        let anc = tb.parentElement;
                        let ancTxt = '';
                        for (let d = 0; d < 3 && anc; d++) {{
                            ancTxt += ' ' + (anc.innerText || anc.textContent || '');
                            anc = anc.parentElement;
                        }}
                        const pTxt = ancTxt.slice(0, 240).toLowerCase();
                        if (tt === 'write' && !/auto|by line|lyric/i.test(pTxt)) continue;
                        const ds = (tb.getAttribute('data-state') || '').toLowerCase();
                        const sel = (
                            tb.getAttribute('aria-selected') === 'true' ||
                            tb.getAttribute('aria-pressed') === 'true' ||
                            tb.getAttribute('aria-checked') === 'true' ||
                            ds === 'active' || ds === 'on' || ds === 'checked'
                        );
                        if (!sel && typeof tb.click === 'function') {{
                            tb.click();
                            toggledInstOff = true;
                        }}
                        break;
                    }}
                }}
            }}

            // Expand collapsed "Lyrics" or "Styles" accordions if present (handles aria-expanded & parent/self data-state="closed")
            let openedLyricsAcc = false;
            if (data.mode === 'all' || data.mode === 'lyrics' || data.mode === 'style') {{
                const lyrAccBtns = queryAllDeep('button, [role="button"], [aria-expanded], [data-state]').filter(isVisible);
                for (const b of lyrAccBtns) {{
                    const bt = (b.innerText || b.textContent || b.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    const isLyrOrStyleHdr = (
                        bt === 'lyrics' || bt === 'styles' || bt === 'style of music' || bt === 'style' ||
                        bt.startsWith('styles') || bt.startsWith('style of music') || /^style\\s+(?:prompt|tags|\\(|\\d)/i.test(bt)
                    );
                    const closestClosed = b.closest ? b.closest('[data-state="closed"], [aria-expanded="false"]') : null;
                    const isClosed = (
                        b.getAttribute('aria-expanded') === 'false' ||
                        (b.getAttribute('data-state') || '').toLowerCase() === 'closed' ||
                        Boolean(closestClosed && !isSearchOrNavInput(closestClosed))
                    );
                    if (isLyrOrStyleHdr && isClosed) {{
                        b.click();
                        openedLyricsAcc = true;
                    }}
                }}
            }}

            // 2. Expand "More Options" / "Advanced Options" accordion if collapsed when filling all/negative/options/title
            let openedMoreOpts = false;
            if (data.mode === 'negative' || data.mode === 'options' || data.mode === 'title' || (data.mode === 'all' && data.include_more_options !== false)) {{
                const moBtns = queryAllDeep('button, [role="button"], div, span').filter(el => {{
                    if (!isVisible(el) || el.children.length > 4) return false;
                    const t = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                    return t.length > 0 && t.length <= 28 && /^(more options|advanced options|advanced|show more|show advanced)$/i.test(t);
                }});
                for (const b of moBtns) {{
                    const clickTarget = (b.tagName === 'BUTTON' || b.getAttribute('role') === 'button') ? b : (b.closest('button, [role="button"]') || b);
                    const expanded = clickTarget.getAttribute('aria-expanded');
                    const anyOptionVisible = Boolean(
                        findRowByLabel(/weirdness/i) ||
                        findRowByLabel(/vocal gender/i) ||
                        findRowByLabel(/style influence/i) ||
                        findRowByLabel(/max mode/i)
                    );
                    if (expanded === 'false' || (expanded !== 'true' && !anyOptionVisible)) {{
                        if (typeof clickTarget.scrollIntoView === 'function') clickTarget.scrollIntoView({{ block: 'center' }});
                        clickTarget.click();
                        openedMoreOpts = true;
                    }}
                    break;
                }}
            }}

            const rawFields = queryAllDeep('textarea, input[type="text"], input:not([type]), [contenteditable="true"], [contenteditable=""], [contenteditable="plaintext-only"], [role="textbox"]')
                .filter(el => isVisible(el) && !isSearchOrNavInput(el));
            // Drop nested contenteditable children inside another matched contenteditable editor
            const fields = rawFields.filter(el => !rawFields.some(other => other !== el && other.contains(el)));

            function getOwnHint(el) {{
                return (
                    (el.placeholder || '') + ' ' +
                    (el.getAttribute('aria-label') || '') + ' ' +
                    (el.getAttribute('data-placeholder') || '') + ' ' +
                    (el.getAttribute('data-testid') || '') + ' ' +
                    (el.name || '') + ' ' +
                    (el.id || '') + ' ' +
                    getAriaAndLabelText(el)
                ).toLowerCase();
            }}

            function isRichTextBox(el) {{
                return Boolean(
                    el && (
                        el.tagName === 'TEXTAREA' ||
                        el.isContentEditable ||
                        el.getAttribute('role') === 'textbox' ||
                        (el.hasAttribute && el.hasAttribute('contenteditable') && String(el.getAttribute('contenteditable')).toLowerCase() !== 'false')
                    )
                );
            }}

            function pickBestField(scorer, excludeSet) {{
                let bestEl = null;
                let bestScore = 0;
                for (const el of fields) {{
                    if (isLyricistBox(el) || excludeSet.has(el)) continue;
                    const s = scorer(el);
                    if (s > bestScore) {{
                        bestScore = s;
                        bestEl = el;
                    }}
                }}
                return bestEl;
            }}

            const claimed = new Set();

            // Pick Styles FIRST so a sibling "Exclude styles" button inside the Styles card never steals the Styles textarea!
            const styleEl = pickBestField((el) => {{
                const own = getOwnHint(el);
                const sec = getSectionLabel(el);
                if (/exclude|negative|avoid|styles to exclude/i.test(own)) return 0;
                if (isMainLyricsHint(own)) return 0;
                if (el.maxLength && el.maxLength >= 2500) return 0;
                let sc = 0;
                if (/\\bstyles?\\b|style of music|genre|vibe|describe.*sound|describe.*style|enter styles|add styles|musical style|\\bbpm\\b|instruments?|\\btags\\b|mood|vocal style/i.test(own)) sc += 320;
                if (/\\bstyles?\\b|style of music|genre/i.test(sec)) sc += 160;
                if (/exclude|negative|avoid/i.test(sec) && sc === 0) return 0;
                if (sc > 0 && el.maxLength && el.maxLength >= 50 && el.maxLength <= 1200) sc += 60;
                if (sc > 0 && isRichTextBox(el)) sc += 40;
                return sc;
            }}, claimed);
            if (styleEl) claimed.add(styleEl);

            const negEl = pickBestField((el) => {{
                const own = getOwnHint(el);
                const sec = getSectionLabel(el);
                if (/\\bstyles?\\b|genre|vibe|describe.*sound/i.test(own) && !/exclude|negative|avoid/i.test(own)) return 0;
                let sc = 0;
                if (/exclude|negative|avoid|styles to exclude/i.test(own)) sc += 340;
                if (/exclude|negative|avoid|styles to exclude/i.test(sec) && el.tagName !== 'TEXTAREA') sc += 140;
                return sc;
            }}, claimed);
            if (negEl) claimed.add(negEl);

            const lyricsEl = pickBestField((el) => {{
                if (!isRichTextBox(el)) return 0;
                const own = getOwnHint(el);
                const sec = getSectionLabel(el);
                if (/exclude|negative|avoid/i.test(own)) return 0;
                if (/\\bstyles?\\b|genre|enter style|add styles|song title|enter a title/i.test(own) && !isMainLyricsHint(own)) return 0;
                let sc = 0;
                if (isMainLyricsHint(own) || /\\blyrics?\\b|paste lyrics/i.test(own)) sc += 340;
                if (/\\blyrics?\\b|custom lyrics|write lyrics|full song/i.test(sec)) sc += 140;
                if (el.maxLength && el.maxLength >= 2000) sc += 120;
                if (el.maxLength && el.maxLength > 0 && el.maxLength <= 1200 && sc < 300) sc -= 120;
                const hRect = el.getBoundingClientRect ? el.getBoundingClientRect().height : 0;
                if (sc > 0 && hRect >= 100) sc += 30;
                return sc;
            }}, claimed);
            if (lyricsEl) claimed.add(lyricsEl);

            const titleEl = pickBestField((el) => {{
                const own = getOwnHint(el);
                const sec = getSectionLabel(el);
                if (/exclude|negative/i.test(own)) return 0;
                let sc = 0;
                if (/title|name your song|song name|enter a title|song title/i.test(own)) sc += 300;
                if (/title|song name/i.test(sec)) sc += 120;
                if (sc > 0 && el.tagName === 'INPUT') sc += 40;
                return sc;
            }}, claimed);
            if (titleEl) claimed.add(titleEl);

            // Safe fallback heuristic — prefer the tallest / highest maxLength textarea for Lyrics,
            // NEVER let lyricsEl steal a short maxLength (<=1200) Styles box, and prefer 50..1200 maxLength boxes for Styles!
            let finalLyricsEl = lyricsEl;
            let finalStyleEl = styleEl;
            let finalTitleEl = titleEl;
            const mainTextareas = fields.filter(el => isRichTextBox(el) && !isLyricistBox(el) && el !== negEl);
            if (!finalLyricsEl) {{
                const cands = mainTextareas.filter(el => {{
                    if (el === finalStyleEl || el === negEl || el === finalTitleEl) return false;
                    // Never treat a 50..1200 char Styles box as Lyrics if it has no lyrics hint
                    if (el.maxLength && el.maxLength >= 50 && el.maxLength <= 1200 && !isMainLyricsHint(getOwnHint(el))) return false;
                    return true;
                }});
                if (cands.length > 0) {{
                    cands.sort((a, b) => {{
                        const mlA = (a.maxLength && a.maxLength > 0) ? a.maxLength : 0;
                        const mlB = (b.maxLength && b.maxLength > 0) ? b.maxLength : 0;
                        const hA = a.getBoundingClientRect ? a.getBoundingClientRect().height : 0;
                        const hB = b.getBoundingClientRect ? b.getBoundingClientRect().height : 0;
                        return ((mlB >= 2000 ? 1000 : 0) + hB) - ((mlA >= 2000 ? 1000 : 0) + hA);
                    }});
                    finalLyricsEl = cands[0];
                }}
            }}
            if (!finalStyleEl) {{
                const styleCands = mainTextareas.filter(el => {{
                    if (el === finalLyricsEl || el === negEl || el === finalTitleEl) return false;
                    const ownS = getOwnHint(el);
                    if (isMainLyricsHint(ownS) || /exclude|negative|avoid/i.test(ownS)) return false;
                    if (el.maxLength && el.maxLength >= 2500) return false;
                    return true;
                }});
                styleCands.sort((a, b) => {{
                    const mlA = (a.maxLength && a.maxLength >= 50 && a.maxLength <= 1200) ? 1 : 0;
                    const mlB = (b.maxLength && b.maxLength >= 50 && b.maxLength <= 1200) ? 1 : 0;
                    return mlB - mlA;
                }});
                const remStyle = styleCands[0]
                    || fields.find(el => el.tagName === 'INPUT' && el !== finalLyricsEl && el !== negEl && el !== finalTitleEl && !isLyricistBox(el) && !/title|song name|exclude|negative|avoid/i.test(getOwnHint(el) + ' ' + getSectionLabel(el)));
                if (remStyle) finalStyleEl = remStyle;
            }}
            if (!finalTitleEl) {{
                const textInputs = fields.filter(el => el.tagName === 'INPUT' && el !== negEl && el !== finalStyleEl && el !== finalLyricsEl);
                if (textInputs.length >= 1) finalTitleEl = textInputs[textInputs.length - 1];
            }}

            let filled = [];
            if ((data.mode === 'all' || data.mode === 'title') && data.title && setReactValue(finalTitleEl, data.title)) filled.push('title');
            if ((data.mode === 'all' || data.mode === 'style') && data.style && setReactValue(finalStyleEl, data.style)) filled.push('style');
            if ((data.mode === 'all' || data.mode === 'lyrics') && data.lyrics && setReactValue(finalLyricsEl, data.lyrics)) filled.push('lyrics');
            if ((data.mode === 'all' || data.mode === 'negative' || data.mode === 'options') && data.negative && setReactValue(negEl, data.negative)) filled.push('negative');

            let openedDurationCustom = false;
            let optFilledCount = 0;
            if ((data.mode === 'options' || (data.mode === 'all' && data.include_more_options !== false)) && data.more_options) {{
                const mo = data.more_options;
                if (mo.vocal_gender && clickOptionButton(findRowByLabel(/vocal gender|gender/i), mo.vocal_gender, false)) {{ filled.push('gender'); optFilledCount++; }}
                if (mo.max_mode && clickOptionButton(findRowByLabel(/max mode/i), mo.max_mode, true)) {{ filled.push('max_mode'); optFilledCount++; }}
                if (mo.personalize && clickOptionButton(findRowByLabel(/personalize|my taste/i), mo.personalize, true)) {{ filled.push('personalize'); optFilledCount++; }}

                const durRow = findRowByLabel(/duration|song length/i);
                const durMap = {{ '2:00': 0.22, '2:30': 0.36, '3:00': 0.50, '3:30': 0.64, '4:00': 0.78 }};
                if (mo.duration === 'Auto') {{
                    if (clickOptionButton(durRow, 'Auto', true)) {{ filled.push('duration'); optFilledCount++; }}
                }} else if (mo.duration && durMap[mo.duration] !== undefined && durRow) {{
                    const hasSlider = Boolean(durRow.querySelector('input[type="range"], [role="slider"]')) || Array.from(durRow.querySelectorAll('div, span')).some(c => c.children && c.children.length >= 5);
                    if (!hasSlider && clickOptionButton(durRow, 'Custom', true)) {{
                        openedDurationCustom = true;
                    }}
                    if (setSliderRatio(durRow, durMap[mo.duration])) {{ filled.push('duration'); optFilledCount++; }}
                }}
                if (typeof mo.weirdness === 'number' && setSliderRatio(findRowByLabel(/weirdness/i), mo.weirdness / 100.0)) {{ filled.push('weirdness'); optFilledCount++; }}
                if (typeof mo.style_influence === 'number' && setSliderRatio(findRowByLabel(/style influence/i), mo.style_influence / 100.0)) {{ filled.push('style_inf'); optFilledCount++; }}

                const varMap = {{ 'Tight': 0.11, 'Normal': 0.22, 'Balanced': 0.50, 'High': 0.80 }};
                if (mo.variety && varMap[mo.variety] !== undefined && setSliderRatio(findRowByLabel(/variety/i), varMap[mo.variety])) {{ filled.push('variety'); optFilledCount++; }}
            }}

            const missingCore = data.mode === 'all' && (
                (data.title && !filled.includes('title')) ||
                (data.style && !filled.includes('style')) ||
                (data.lyrics && !filled.includes('lyrics'))
            );
            const missingMoreOpts = (data.mode === 'options' || (data.mode === 'all' && data.include_more_options !== false)) && (
                (data.negative && !filled.includes('negative')) ||
                optFilledCount < 2
            );
            const needRetry = !data.is_retry && (openedCustom || toggledInstOff || openedLyricsAcc || openedMoreOpts || openedDurationCustom || missingCore || missingMoreOpts);
            if (needRetry) {{
                filled.push('__retry__');
            }} else if ((data.mode === 'all' || data.mode === 'style') && data.style && !filled.includes('style')) {{
                filled.push('__missing_style__');
            }}
            return filled.join(',') || 'copied_fallback';
        }})();
        """

    def _prepared_style_text(self) -> str:
        raw_style = self.txt_style.toPlainText().strip()
        lyrics_txt = self.txt_lyrics.toPlainText().strip()
        if not raw_style:
            _, extracted_style = self._clean_lyrics_for_suno(lyrics_txt)
            raw_style = extracted_style
        if not raw_style and self.tracks and 0 <= self.current_index < len(self.tracks):
            tr = self.tracks[self.current_index]
            tr_style = str(tr.get("style_prompt") or "").strip()
            if tr_style:
                raw_style = tr_style
            elif tr.get("genre") or tr.get("mood"):
                parts = [str(tr.get("genre") or "").strip(), str(tr.get("mood") or "").strip()]
                if tr.get("bpm"):
                    parts.append(f"{tr['bpm']} BPM")
                raw_style = ", ".join(p for p in parts if p)
        if not raw_style and (lyrics_txt or self.txt_title.text().strip()):
            def_genre = str(config_manager.get("default_genre", "") or "Modern Pop").strip()
            def_lang = str(config_manager.get("default_language", "") or "English").strip()
            is_kh = bool(re.search(r"[\u1780-\u17FF]", f"{lyrics_txt}\n{self.txt_title.text()}"))
            raw_style = f"Khmer {def_genre}, expressive studio vocal" if is_kh else f"{def_genre}, {def_lang} studio vocal"

        limit = self._get_engine_char_limit()
        if (
            raw_style
            and hasattr(self, "chk_human_vocal_style")
            and self.chk_human_vocal_style.isChecked()
            and not re.search(
                r"neumann|u47|neve\s*1073|tube\s+vocal|natural\s+breath|live\s+pocket|analog\s+warmth|warm\s+tube",
                raw_style,
                re.IGNORECASE,
            )
        ):
            from app.humanizer_engine import HumanizerEngine
            is_kh = bool(re.search(r"[\u1780-\u17FF]", f"{raw_style}\n{lyrics_txt}")) or ("khmer" in raw_style.lower())
            enriched = HumanizerEngine.humanize_style_prompt_locally(
                raw_style,
                language="Khmer" if is_kh else "English",
                max_chars=limit,
            )
            if enriched and enriched != raw_style:
                raw_style = enriched

        if raw_style:
            if self.chk_auto_fit_style.isChecked() and len(raw_style) > limit:
                raw_style = self._fit_style_to_limit(raw_style, limit)
            if self.txt_style.toPlainText().strip() != raw_style:
                self.txt_style.setPlainText(raw_style)
        return raw_style

    def _on_web_load_finished(self, ok: bool):
        if not ok or self._pending_autofill is None or self.web_view is None:
            return
        cur_url = self.web_view.url().toString().lower()
        if "/create" not in cur_url:
            return
        mode, auto_create = self._pending_autofill
        self._pending_autofill = None
        if mode == "all":
            QTimer.singleShot(650, lambda ac=auto_create: self.autofill_all_to_suno(auto_create=ac))
        else:
            QTimer.singleShot(650, lambda m=mode: self._inject_single_field(m))

    def _run_autofill_pass2(self, args: dict):
        if self.web_page is None:
            return
        attempt = int(args.get("attempt", 1))
        js2 = self._build_autofill_js(
            args.get("title"),
            args.get("style"),
            args.get("raw_lyrics"),
            args.get("negative"),
            mode=args.get("mode", "all"),
            auto_create=bool(args.get("auto_create", False)),
            is_retry=(attempt >= 2),
        )
        self._last_js_executed = js2
        self.web_page.runJavaScript(js2, self._on_js_autofill_result)

    def autofill_all_to_suno(self, auto_create: bool = False):
        """Inject clean Title, Style, Lyrics, Exclude & More Options into Suno (fill-only; never clicks Create)."""
        _ = auto_create  # Strictly fill-only so Suno credits are never spent automatically
        self.ensure_browser_initialized()
        self._save_current_track_edits(persist=True)

        # Auto-pull active Studio song / queue if Suno dock fields are currently empty
        if (
            not self.txt_title.text().strip()
            and not self.txt_style.toPlainText().strip()
            and not self.txt_lyrics.toPlainText().strip()
        ):
            self.pull_from_studio_requested.emit()

        title = self.txt_title.text().strip()
        style = self._prepared_style_text()
        raw_lyrics = self.txt_lyrics.toPlainText().strip()
        cleaned_lyrics, _ = self._clean_lyrics_for_suno(raw_lyrics)
        lyrics_clip = cleaned_lyrics if (hasattr(self, "chk_clean_suno_lyrics") and self.chk_clean_suno_lyrics.isChecked()) else raw_lyrics
        negative = self.txt_negative.text().strip()

        # Always copy clean lyrics to clipboard as immediate paste-ready backup
        if lyrics_clip:
            QApplication.clipboard().setText(lyrics_clip)

        # Ensure we are on suno.com/create before injecting (unless currently signing in)
        if self.web_view is not None:
            cur_url = self.web_view.url().toString().lower()
            is_auth = any(tok in cur_url for tok in ("accounts.google", "clerk.", "sign-in", "/login", "/signin", "oauth"))
            if is_auth:
                self.lbl_download_status.setText("🔐 Please finish signing in to Suno — clean Lyrics copied to clipboard!")
                return
            if cur_url and "/create" not in cur_url:
                self._pending_autofill = ("all", False)
                self.lbl_download_status.setText("🌐 Opening Suno Create page & queuing Auto-Fill All...")
                self.navigate_to("https://suno.com/create")
                return

        js = self._build_autofill_js(
            title, style, raw_lyrics, negative, mode="all", auto_create=False, is_retry=False
        )
        self._last_js_executed = js
        self._pending_pass2_args = {
            "title": title,
            "style": style,
            "raw_lyrics": raw_lyrics,
            "negative": negative,
            "mode": "all",
            "auto_create": False,
        }

        if self.web_page is not None:
            self.web_page.runJavaScript(js, self._on_js_autofill_result)
        else:
            self.lbl_download_status.setText("⚡ Auto-Fill payload prepared & clean Lyrics copied to clipboard!")

        base_btn_txt = getattr(self, "_autofill_all_btn_label", "⚡ Auto-Fill All (Title + Style + Lyrics)")
        self.btn_autofill_all.setText("✓ Auto-Filled Only & Copied!")
        QTimer.singleShot(1600, lambda: self.btn_autofill_all.setText(base_btn_txt))

    def trigger_suno_lyricist_generate(self):
        """Inject a clean song idea into Suno's '+ Lyricist' box and click its orange ↑ Generate button."""
        self.ensure_browser_initialized()
        self._pending_pass2_args = None
        prompt_txt = self._build_lyricist_prompt()
        QApplication.clipboard().setText(prompt_txt)
        js = self._build_autofill_js(mode="lyricist_generate", lyricist_prompt=prompt_txt)
        self._last_js_executed = js
        if self.web_page is not None:
            self.web_page.runJavaScript(js, self._on_js_autofill_result)
        else:
            self.lbl_download_status.setText("✨ Copied clean Lyricist prompt for Suno ↑ Generate!")

    def _inject_single_field(self, field_mode: str):
        self.ensure_browser_initialized()
        self._save_current_track_edits(persist=True)
        title = self.txt_title.text().strip()
        style = self._prepared_style_text()
        raw_lyrics = self.txt_lyrics.toPlainText().strip()
        cleaned_lyrics, _ = self._clean_lyrics_for_suno(raw_lyrics)
        lyrics_clip = cleaned_lyrics if (hasattr(self, "chk_clean_suno_lyrics") and self.chk_clean_suno_lyrics.isChecked()) else raw_lyrics
        negative = self.txt_negative.text().strip()

        clip_map = {
            "title": title,
            "style": style,
            "lyrics": lyrics_clip,
            "negative": negative,
            "options": negative,
            "focused": lyrics_clip or style or title,
        }
        clip_val = clip_map.get(field_mode, "")
        if clip_val:
            QApplication.clipboard().setText(clip_val)

        js = self._build_autofill_js(title, style, raw_lyrics, negative, mode=field_mode, is_retry=False)
        self._last_js_executed = js
        self._pending_pass2_args = (
            {
                "title": title,
                "style": style,
                "raw_lyrics": raw_lyrics,
                "negative": negative,
                "mode": field_mode,
                "auto_create": False,
            }
            if field_mode in ("lyrics", "style", "title", "negative", "options")
            else None
        )
        if self.web_page is not None:
            self.web_page.runJavaScript(js, self._on_js_autofill_result)
        else:
            self.lbl_download_status.setText(f"✓ Copied & prepared '{field_mode}' for Suno!")

    def _on_js_autofill_result(self, result):
        tokens = [t.strip() for t in str(result or "").split(",") if t.strip()]
        need_retry = "__retry__" in tokens
        missing_style = "__missing_style__" in tokens
        clean_tokens = [t for t in tokens if t not in ("__retry__", "__missing_style__")]

        if need_retry and self._pending_pass2_args and self.web_page is not None:
            args = dict(self._pending_pass2_args)
            next_attempt = int(args.get("attempt", 0)) + 1
            if next_attempt <= 2:
                args["attempt"] = next_attempt
                self._pending_pass2_args = args if next_attempt < 2 else None
                self.lbl_download_status.setText(
                    f"⏳ Switching Suno to Custom / Lyrics / More Options (Pass {next_attempt + 1}/3)..."
                )
                QTimer.singleShot(550, lambda a=args: self._run_autofill_pass2(a))
                return

        self._pending_pass2_args = None
        res_str = ", ".join(clean_tokens)
        if missing_style:
            style_clip = self._prepared_style_text()
            if style_clip:
                QApplication.clipboard().setText(style_clip)
            self.lbl_download_status.setText(
                "⚠️ Suno Styles box not detected — Style copied to clipboard! Expand 'Styles' (Custom mode) or click it & press Ctrl+V."
            )
            return
        if res_str and res_str not in ("copied_fallback", "no_focus", "lyricist_not_found"):
            self.lbl_download_status.setText(f"⚡ Auto-filled Suno fields: {res_str} (also copied to clipboard)")
        else:
            self.lbl_download_status.setText("📋 Copied to clipboard! Click target box in Suno and press Ctrl+V.")

    # ── 5-Theme Adaptive Styling ──
    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme_key = t.get("id", "obsidian")
        is_dark = t.get("is_dark", True)

        bg = t["bg_window"]
        card = t["bg_card"]
        inp = t["bg_input"]
        border = t["border"]
        pri = t["text_primary"]
        sec = t["text_secondary"]
        acc = t["accent"]
        acc_grad = t["accent_gradient"]

        self.setStyleSheet(f"""
            SunoBrowserView {{ background-color: {bg}; color: {pri}; }}
            QFrame#sunoNavBar, QFrame#sunoDockCard, QFrame#sunoBrowserContainer {{
                background-color: {card};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QFrame#sunoQueueNavFrame, QFrame#sunoDownloadFrame, QFrame#sunoMoreOptionsFrame {{
                background-color: {inp};
                border: 1px solid {border};
                border-radius: 8px;
            }}
            QLabel {{ color: {pri}; background: transparent; border: none; }}
            QLineEdit, QPlainTextEdit, QComboBox {{
                background-color: {inp};
                color: {pri};
                border: 1px solid {border};
                border-radius: 7px;
                padding: 4px 8px;
                font-size: 11.5px;
            }}
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
                border: 1.5px solid {acc};
            }}
        """)

        btn_qss = (
            f"QPushButton {{ background: {t['bg_btn']}; color: {pri}; border: 1px solid {border}; border-radius: 7px; font-weight: 700; font-size: 11px; padding: 3px 9px; }}"
            f"QPushButton:hover {{ background: {t.get('bg_btn_hover', border)}; border-color: {acc}; color: #ffffff; }}"
            f"QPushButton:pressed {{ background: {t.get('bg_btn_secondary', card)}; }}"
            if is_dark else
            "QPushButton { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 7px; font-weight: 700; font-size: 11px; padding: 3px 9px; }"
            "QPushButton:hover { background: #f8fafc; border-color: #2563eb; color: #1d4ed8; }"
            "QPushButton:pressed { background: #e2e8f0; }"
        )
        for b in [
            self.btn_toggle_dock, self.btn_nav_create, self.btn_nav_library, self.btn_nav_account,
            self.btn_open_ext, getattr(self, "btn_nav_tools", None),
            self.btn_download_link, self.btn_float_hud, self.btn_fullscreen,
            self.btn_sync_from_studio, self.btn_prev, self.btn_next,
            self.btn_fill_single,
            self.btn_fill_title, self.btn_fill_style, self.btn_fill_lyrics, self.btn_fill_neg,
            self.btn_toggle_more_opts, self.btn_recommend_more_opts, self.btn_fill_options,
            self.btn_lyricist_gen, self.btn_fill_focused, self.btn_open_dl_folder, self.btn_load_dl_to_editor,
            self.btn_load_dl_to_master, self.btn_send_all_dl_to_master,
        ]:
            if b is not None:
                b.setStyleSheet(btn_qss)
        icon_btn_qss = (
            f"QPushButton {{ background: {t['bg_btn']}; color: {pri}; border: 1px solid {border}; border-radius: 5px; font-weight: 800; font-size: 10.5px; padding: 0px 2px; }}"
            f"QPushButton:hover {{ background: {t.get('bg_btn_hover', border)}; border-color: {acc}; color: #ffffff; }}"
            if is_dark else
            "QPushButton { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 5px; font-weight: 800; font-size: 10.5px; padding: 0px 2px; }"
            "QPushButton:hover { background: #f8fafc; border-color: #2563eb; color: #1d4ed8; }"
        )
        for ib in (
            self.btn_account_add, self.btn_account_rename, self.btn_account_delete,
            self.btn_nav_reload, self.btn_zoom_out, self.btn_zoom_in,
            self.btn_paste_quick_dl, self.btn_quick_dl, self.btn_open_full_dl,
        ):
            if ib is not None:
                ib.setStyleSheet(icon_btn_qss)

        if hasattr(self, "floating_fs_bar") and self.floating_fs_bar:
            self.floating_fs_bar.setStyleSheet(f"""
                QFrame#floatingFsBar {{
                    background-color: {'rgba(15, 23, 42, 0.92)' if is_dark else 'rgba(255, 255, 255, 0.95)'};
                    border: 1px solid {acc};
                    border-radius: 12px;
                }}
                QFrame#floatingFsBar QLabel {{
                    color: {pri};
                    font-weight: 800;
                    font-size: 11px;
                }}
                QFrame#floatingFsBar QPushButton {{
                    background-color: {'rgba(30, 41, 59, 0.9)' if is_dark else '#f1f5f9'};
                    color: {pri};
                    border: 1px solid {border};
                    border-radius: 5px;
                    font-weight: 700;
                    font-size: 10px;
                    padding: 3px 8px;
                }}
                QFrame#floatingFsBar QPushButton:hover {{
                    border-color: {acc};
                }}
                QFrame#floatingFsBar QPushButton#primaryGenerateButton {{
                    background: {acc_grad};
                    color: #ffffff;
                    border: 1px solid {t['border_accent']};
                    font-weight: 800;
                }}
            """)

        self.btn_autofill_all.setStyleSheet(
            f"background: {acc_grad}; color: #ffffff; border: 1px solid {t['border_accent']}; border-radius: 6px; font-weight: 800; font-size: 11px;"
        )
        self.btn_mark_done.setStyleSheet(
            "background: #065f46; color: #ecfdf5; border: 1px solid #10b981; border-radius: 6px; font-weight: 800; font-size: 10.5px;"
            if is_dark else
            "background: #16a34a; color: #ffffff; border: 1px solid #15803d; border-radius: 6px; font-weight: 800; font-size: 10.5px;"
        )
        self.lbl_account_credits.setStyleSheet(
            f"font-size: 10px; font-weight: 800; padding: 2px 7px; border-radius: 5px; background: {t['subtle_pill_bg']}; color: {t['text_accent']}; border: 1px solid {t['border_accent']};"
        )
        self.lbl_style_tag.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {sec};")
        self.lbl_lyrics_tag.setStyleSheet(f"font-size: 10px; font-weight: 700; color: {sec};")
        self.lbl_download_status.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {acc};")
        self.refresh_account_badge()
