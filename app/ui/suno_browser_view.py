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
    QSplitter, QGridLayout, QApplication
)
from PyQt6.QtCore import Qt, QUrl, QTimer, pyqtSignal
from PyQt6.QtGui import QDesktopServices

from app.config import config_manager, SUNO_PLANS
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
        self.last_downloaded_audio_path: str = ""
        self._last_js_executed: str = ""
        self._zoom_factor: float = 1.0
        self._pending_autofill: Optional[tuple] = None  # (mode, auto_create)
        self._pending_pass2_args: Optional[dict] = None

        self.account_slots = [
            "Account 1 (Primary)",
            "Account 2 (Backup)",
            "Account 3 (Studio)",
        ]
        saved_slot = config_manager.get("suno_active_account_slot", "Account 1 (Primary)")
        self.current_account_slot = saved_slot if saved_slot in self.account_slots else self.account_slots[0]

        self.web_view = None
        self.web_profile = None
        self.web_page = None
        self._browser_initialized = False

        self._init_ui()
        self.apply_theme(theme_key)
        self._load_current_track()

    def _downloads_dir(self) -> Path:
        d = Path.home() / ".lyric_ai_writer" / "suno_downloads"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _profile_dir(self, slot_name: str) -> Path:
        slug = re.sub(r"[^a-z0-9]+", "_", slot_name.lower()).strip("_") or "account_1"
        p = Path.home() / ".lyric_ai_writer" / "suno_web_profiles" / slug
        p.mkdir(parents=True, exist_ok=True)
        return p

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
        self.combo_account.addItems(self.account_slots)
        self.combo_account.setCurrentText(self.current_account_slot)
        self.combo_account.setFixedHeight(26)
        self.combo_account.setMinimumWidth(138)
        self.combo_account.setToolTip("Switch persistent Suno login profile (each slot keeps its own signed-in cookies)")
        self.combo_account.currentTextChanged.connect(self._on_account_slot_changed)
        nav.addWidget(self.combo_account)

        self.lbl_account_credits = QLabel("")
        self.lbl_account_credits.setStyleSheet("font-size: 10.5px; font-weight: 800; padding: 2px 7px; border-radius: 5px;")
        nav.addWidget(self.lbl_account_credits)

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

        self.btn_nav_account = QPushButton("💳 Plan")
        self.btn_nav_account.setFixedHeight(26)
        self.btn_nav_account.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_account.setToolTip("Navigate to https://suno.com/account")
        self.btn_nav_account.clicked.connect(lambda: self.navigate_to("https://suno.com/account"))
        nav.addWidget(self.btn_nav_account)

        self.btn_nav_reload = QPushButton("🔄")
        self.btn_nav_reload.setFixedSize(28, 26)
        self.btn_nav_reload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_reload.setToolTip("Reload current Suno page")
        self.btn_nav_reload.clicked.connect(self._reload_page)
        nav.addWidget(self.btn_nav_reload)

        self.txt_url = QLineEdit("https://suno.com/create")
        self.txt_url.setFixedHeight(26)
        self.txt_url.returnPressed.connect(lambda: self.navigate_to(self.txt_url.text().strip()))
        nav.addWidget(self.txt_url, stretch=1)

        self.btn_zoom_out = QPushButton("-")
        self.btn_zoom_out.setFixedSize(24, 26)
        self.btn_zoom_out.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_out.clicked.connect(lambda: self._adjust_zoom(-0.1))
        nav.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(36)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_zoom.setStyleSheet("font-size: 10px; font-weight: 700;")
        nav.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedSize(24, 26)
        self.btn_zoom_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom_in.clicked.connect(lambda: self._adjust_zoom(0.1))
        nav.addWidget(self.btn_zoom_in)

        self.btn_open_ext = QPushButton("↗ Browser")
        self.btn_open_ext.setFixedHeight(26)
        self.btn_open_ext.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_ext.setToolTip("Open current Suno URL in your external default browser")
        self.btn_open_ext.clicked.connect(self._open_external_browser)
        nav.addWidget(self.btn_open_ext)

        self.btn_download_link = QPushButton("📥 Download by Link")
        self.btn_download_link.setFixedHeight(26)
        self.btn_download_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_link.setToolTip("Download Suno song by link (MP3, MP4 Video, Cover Art) [Ctrl+Shift+D]")
        self.btn_download_link.clicked.connect(lambda: self.open_link_downloader_requested.emit(self.txt_url.text() if "song/" in self.txt_url.text() else ""))
        nav.addWidget(self.btn_download_link)

        self.btn_float_hud = QPushButton("📌 Float HUD")
        self.btn_float_hud.setFixedHeight(26)
        self.btn_float_hud.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_float_hud.setToolTip("Pop out Always-On-Top Floating Quick-Paste HUD [Ctrl+U]")
        self.btn_float_hud.clicked.connect(self.open_floating_hud_requested.emit)
        nav.addWidget(self.btn_float_hud)

        self.btn_fullscreen = QPushButton("⛶ Full Screen")
        self.btn_fullscreen.setFixedHeight(26)
        self.btn_fullscreen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fullscreen.setToolTip("Toggle Full Screen for Suno website (Press F11 or Esc to exit)")
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen_view)
        nav.addWidget(self.btn_fullscreen)

        root.addWidget(self.nav_bar)

        # ── 2. Split-Pane Workbench: Left Auto-Fill Dock | Right Embedded Suno Browser ──
        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Dock Card
        self.dock_card = QFrame()
        self.dock_card.setObjectName("sunoDockCard")
        self.dock_card.setMinimumWidth(275)
        self.dock_card.setMaximumWidth(390)
        d_layout = QVBoxLayout(self.dock_card)
        d_layout.setContentsMargins(10, 8, 10, 8)
        d_layout.setSpacing(6)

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

        # Queue Navigation Bar
        self.queue_nav_frame = QFrame()
        self.queue_nav_frame.setObjectName("sunoQueueNavFrame")
        qn_layout = QHBoxLayout(self.queue_nav_frame)
        qn_layout.setContentsMargins(4, 3, 4, 3)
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
        d_layout.addWidget(self.queue_nav_frame)

        # Primary 1-Click Auto-Fill All Button
        self.btn_autofill_all = QPushButton("⚡ Auto-Fill All to Suno (Title + Style + Lyrics + Options)")
        self.btn_autofill_all.setFixedHeight(34)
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
        t_row.addWidget(self.txt_title, stretch=1)
        d_layout.addLayout(t_row)

        # Style Header + Auto-Fit Guard
        st_hdr = QHBoxLayout()
        st_hdr.setSpacing(4)
        self.lbl_style_tag = QLabel("Style of Music:")
        self.lbl_style_tag.setStyleSheet("font-size: 10px; font-weight: 700;")
        st_hdr.addWidget(self.lbl_style_tag)
        st_hdr.addStretch(1)

        self.chk_human_vocal_style = QCheckBox("🎙️ Human")
        self.chk_human_vocal_style.setChecked(True)
        self.chk_human_vocal_style.setToolTip("Automatically enrich Style Prompt with organic human studio vocal cues (Neumann U47, Neve 1073 warmth, natural breath, live pocket) before Auto-Fill")
        st_hdr.addWidget(self.chk_human_vocal_style)

        self.chk_auto_fit_style = QCheckBox("✂️ Auto-Fit")
        self.chk_auto_fit_style.setChecked(True)
        self.chk_auto_fit_style.setToolTip("Automatically deduplicate & trim Style Prompt to your Suno engine character limit before injecting")
        st_hdr.addWidget(self.chk_auto_fit_style)

        self.lbl_style_chars = QLabel("0 / 1000")
        self.lbl_style_chars.setStyleSheet("font-size: 10px; font-weight: 800;")
        st_hdr.addWidget(self.lbl_style_chars)
        d_layout.addLayout(st_hdr)

        self.txt_style = QPlainTextEdit()
        self.txt_style.setPlaceholderText("Suno style tags, genre, BPM, vocal delivery...")
        self.txt_style.setFixedHeight(54)
        self.txt_style.textChanged.connect(self._update_char_counts)
        d_layout.addWidget(self.txt_style)

        # Lyrics Header & Box
        ly_hdr = QHBoxLayout()
        self.lbl_lyrics_tag = QLabel("Custom Lyrics (with [Section] tags):")
        self.lbl_lyrics_tag.setStyleSheet("font-size: 10px; font-weight: 700;")
        ly_hdr.addWidget(self.lbl_lyrics_tag)
        ly_hdr.addStretch(1)
        self.chk_clean_suno_lyrics = QCheckBox("🧹 Strip Chords")
        self.chk_clean_suno_lyrics.setChecked(True)
        self.chk_clean_suno_lyrics.setToolTip("Automatically strip [Style: ...], [Title: ...] headers and inline [Am]/[F] chord tags before sending to Suno")
        ly_hdr.addWidget(self.chk_clean_suno_lyrics)
        self.lbl_lyrics_meta = QLabel("0 lines")
        self.lbl_lyrics_meta.setStyleSheet("font-size: 10px; font-weight: 700;")
        ly_hdr.addWidget(self.lbl_lyrics_meta)
        d_layout.addLayout(ly_hdr)

        self.txt_lyrics = QPlainTextEdit()
        self.txt_lyrics.setPlaceholderText("[Verse 1]\nLyrics here...")
        self.txt_lyrics.textChanged.connect(self._update_char_counts)
        d_layout.addWidget(self.txt_lyrics, stretch=1)

        # Negative / Exclude Styles
        self.txt_negative = QLineEdit()
        self.txt_negative.setPlaceholderText("Exclude styles (e.g. auto-tune, robotic vocals, metallic fizz)...")
        self.txt_negative.editingFinished.connect(self._save_more_options_state)
        d_layout.addWidget(self.txt_negative)

        # Collapsible Suno "More Options" Preset & Auto-Fill Panel
        self.more_opts_frame = QFrame()
        self.more_opts_frame.setObjectName("sunoMoreOptionsFrame")
        mo_layout = QVBoxLayout(self.more_opts_frame)
        mo_layout.setContentsMargins(6, 4, 6, 4)
        mo_layout.setSpacing(4)

        mo_hdr = QHBoxLayout()
        mo_hdr.setSpacing(4)
        self.btn_toggle_more_opts = QPushButton("▸ 🎛️ More Options")
        self.btn_toggle_more_opts.setFixedHeight(22)
        self.btn_toggle_more_opts.setCheckable(True)
        self.btn_toggle_more_opts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_more_opts.setToolTip("Expand Suno More Options (Vocal Gender, Duration, Max Mode, Weirdness, Style Influence, Variety, Personalize)")
        self.btn_toggle_more_opts.toggled.connect(self._toggle_more_options_body)
        mo_hdr.addWidget(self.btn_toggle_more_opts)

        self.combo_more_preset = QComboBox()
        self.combo_more_preset.addItems(list(SUNO_MORE_OPTION_PRESETS.keys()) + ["Custom"])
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
            lbl.setStyleSheet("font-size: 9.5px; font-weight: 700;")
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

        # 2x2 Individual Field Fill & Copy Grid
        grid = QGridLayout()
        grid.setSpacing(4)

        self.btn_fill_title = QPushButton("1. 📋 Title")
        self.btn_fill_title.setFixedHeight(26)
        self.btn_fill_title.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_title.setToolTip("Inject Title into Suno & copy to clipboard")
        self.btn_fill_title.clicked.connect(lambda: self._inject_single_field("title"))
        grid.addWidget(self.btn_fill_title, 0, 0)

        self.btn_fill_style = QPushButton("2. 🎨 Style")
        self.btn_fill_style.setFixedHeight(26)
        self.btn_fill_style.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_style.setToolTip("Inject Style Prompt into Suno & copy to clipboard")
        self.btn_fill_style.clicked.connect(lambda: self._inject_single_field("style"))
        grid.addWidget(self.btn_fill_style, 0, 1)

        self.btn_fill_lyrics = QPushButton("3. ✍️ Lyrics")
        self.btn_fill_lyrics.setFixedHeight(26)
        self.btn_fill_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_lyrics.setToolTip("Inject Lyrics into Suno & copy to clipboard")
        self.btn_fill_lyrics.clicked.connect(lambda: self._inject_single_field("lyrics"))
        grid.addWidget(self.btn_fill_lyrics, 1, 0)

        self.btn_fill_neg = QPushButton("4. 🚫 Exclude")
        self.btn_fill_neg.setFixedHeight(26)
        self.btn_fill_neg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_neg.setToolTip("Inject Exclude/Negative tags into Suno & copy to clipboard")
        self.btn_fill_neg.clicked.connect(lambda: self._inject_single_field("negative"))
        grid.addWidget(self.btn_fill_neg, 1, 1)

        d_layout.addLayout(grid)

        # Suno Lyricist Generate (↑) Action
        gen_row = QHBoxLayout()
        gen_row.setSpacing(4)
        self.btn_lyricist_gen = QPushButton("✨ Lyricist ↑ Generate")
        self.btn_lyricist_gen.setFixedHeight(26)
        self.btn_lyricist_gen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lyricist_gen.setToolTip("Send a clean song prompt to Suno's '+ Lyricist' box and click its orange ↑ Generate button")
        self.btn_lyricist_gen.clicked.connect(self.trigger_suno_lyricist_generate)
        gen_row.addWidget(self.btn_lyricist_gen)
        d_layout.addLayout(gen_row)

        # Universal Focused Field Fallback
        self.btn_fill_focused = QPushButton("🎯 Paste Lyrics into Clicked Suno Box")
        self.btn_fill_focused.setFixedHeight(26)
        self.btn_fill_focused.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fill_focused.setToolTip("Future-proof fallback: click any box inside the Suno web page, then click here to fill it directly")
        self.btn_fill_focused.clicked.connect(lambda: self._inject_single_field("focused"))
        d_layout.addWidget(self.btn_fill_focused)

        # Mark Created & Next Track
        self.btn_mark_done = QPushButton("✅ Mark Created (-10 cr) ➔ Next Track")
        self.btn_mark_done.setFixedHeight(30)
        self.btn_mark_done.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mark_done.clicked.connect(self._mark_created_and_next)
        d_layout.addWidget(self.btn_mark_done)

        # Smart Download Manager Bar
        self.download_frame = QFrame()
        self.download_frame.setObjectName("sunoDownloadFrame")
        dl_layout = QVBoxLayout(self.download_frame)
        dl_layout.setContentsMargins(6, 6, 6, 6)
        dl_layout.setSpacing(4)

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
        self.lbl_download_status.setStyleSheet("font-size: 9.5px; font-weight: 600;")
        dl_layout.addWidget(self.lbl_download_status)

        dl_btns = QHBoxLayout()
        dl_btns.setSpacing(4)
        self.btn_open_dl_folder = QPushButton("📂 Downloads")
        self.btn_open_dl_folder.setFixedHeight(23)
        self.btn_open_dl_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_dl_folder.clicked.connect(self._open_downloads_folder)
        dl_btns.addWidget(self.btn_open_dl_folder)

        self.btn_load_dl_to_editor = QPushButton("🎧 Audition in Editor")
        self.btn_load_dl_to_editor.setFixedHeight(23)
        self.btn_load_dl_to_editor.setEnabled(False)
        self.btn_load_dl_to_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_dl_to_editor.clicked.connect(self._send_last_download_to_editor)
        dl_btns.addWidget(self.btn_load_dl_to_editor)

        self.btn_load_dl_to_master = QPushButton("🎛️ Master")
        self.btn_load_dl_to_master.setFixedHeight(23)
        self.btn_load_dl_to_master.setEnabled(False)
        self.btn_load_dl_to_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_dl_to_master.setToolTip("Open audio in Mode 6 Pro Mastering Studio & Suno Audio Fixer")
        self.btn_load_dl_to_master.clicked.connect(self._send_last_download_to_master)
        dl_btns.addWidget(self.btn_load_dl_to_master)
        dl_layout.addLayout(dl_btns)

        d_layout.addWidget(self.download_frame)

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
        self.splitter.setSizes([315, 960])

        root.addWidget(self.splitter, stretch=1)

    # ── Browser Lifecycle & Persistent Multi-Account Profile Management ──
    def ensure_browser_initialized(self):
        """Lazily initialize QWebEngineView on first visit to keep application startup instantaneous."""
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
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings

            self.lbl_browser_placeholder.hide()
            self.web_view = QWebEngineView(self.browser_container)
            self.browser_layout.addWidget(self.web_view, stretch=1)
            self._mount_account_profile(self.current_account_slot)
        except Exception as e:
            self._browser_initialized = False
            self.lbl_browser_placeholder.show()
            self.lbl_browser_placeholder.setText(
                f"⚠️ Embedded WebEngine unavailable ({e}).\n"
                "Click '↗ Browser' or '📌 Float HUD' above to use your system browser."
            )

    def _mount_account_profile(self, slot_name: str):
        """Attach a dedicated persistent QWebEngineProfile for the selected Suno account slot."""
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen" or self.web_view is None:
            return
        try:
            from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings

            p_dir = self._profile_dir(slot_name)
            storage_name = f"SMGSuno_{re.sub(r'[^a-zA-Z0-9]', '', slot_name)}"
            profile = QWebEngineProfile(storage_name, self)
            profile.setPersistentStoragePath(str(p_dir / "storage"))
            profile.setCachePath(str(p_dir / "cache"))
            profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
            )
            profile.downloadRequested.connect(self._on_download_requested)

            page = QWebEnginePage(profile, self.web_view)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
            page.fullScreenRequested.connect(self._on_web_fullscreen_requested)

            self.web_view.setPage(page)
            self.web_profile = profile
            self.web_page = page
            self.web_view.urlChanged.connect(lambda u: self.txt_url.setText(u.toString()))
            self.web_view.loadFinished.connect(self._on_web_load_finished)
            self.web_view.loadProgress.connect(
                lambda p: self.lbl_download_status.setText(f"🌐 Loading Suno website: {p}%")
                if p < 100 else self.lbl_download_status.setText(f"✅ Suno Ready • {slot_name} • 1-Click Auto-Fill Armed")
            )
            target_url = self.txt_url.text().strip() or "https://suno.com/create"
            self.web_view.setUrl(QUrl(target_url))
            self.web_view.setZoomFactor(self._zoom_factor)
        except Exception as e:
            self.lbl_download_status.setText(f"⚠️ Profile switch error: {e}")

    def _on_account_slot_changed(self, slot_name: str):
        if not slot_name:
            return
        self.current_account_slot = slot_name
        config_manager.set("suno_active_account_slot", slot_name)
        if self._browser_initialized:
            if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
                self.lbl_browser_placeholder.setText(
                    f"🌐 Embedded Suno Browser Ready ({self.current_account_slot})\n"
                    f"URL: {self.txt_url.text()}"
                )
            else:
                self._mount_account_profile(slot_name)
        self.lbl_download_status.setText(f"👤 Switched to persistent profile: {slot_name}")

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

            conv.assets_ready.connect(_on_assets_ready)
            conv.finished.connect(_on_conv_done)
            conv.start()
        else:
            self.last_downloaded_audio_path = str(dest_path)
            self.btn_load_dl_to_editor.setEnabled(True)
            self.btn_load_dl_to_master.setEnabled(True)
            self.lbl_download_status.setText(f"✅ Saved: {dest_path.name}")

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

        has_female = bool(re.search(r"\bfemale(?:\s+vocal)?\b|\bwoman\b|\bsoprano\b|\balto vocal\b|\bgirl vocal\b", style_txt))
        has_male = bool(re.search(r"\bmale(?:\s+vocal|\s+singer)?\b|\bbaritone\b|\btenor\b|\bman vocal\b", style_txt))
        is_duet = "duet" in style_txt or (has_female and has_male)
        gender = "Auto" if is_duet else ("Female" if has_female else ("Male" if has_male else "Auto"))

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

    def _load_current_track(self):
        self.refresh_account_badge()
        track = self.tracks[self.current_index]
        title = str(track.get("title") or "Untitled Song").strip()
        style = str(track.get("style_prompt") or "").strip()
        lyrics = str(track.get("lyrics") or "").strip()
        default_neg = str((config_manager.get("suno_more_options", {}) or {}).get("exclude") or SUNO_MORE_OPTION_PRESETS["Human Hit Radio (Recommended)"]["exclude"])
        neg = str(track.get("negative_prompt") or default_neg).strip()

        self.txt_title.setText(title)
        self.txt_style.setPlainText(style)
        self.txt_lyrics.setPlainText(lyrics)
        self.txt_negative.setText(neg)
        self._update_char_counts()

        total = len(self.tracks)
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

    def update_tracks(
        self,
        tracks: List[Dict],
        start_index: int = 0,
        on_track_done: Optional[Callable[[Dict], None]] = None,
    ):
        if tracks:
            self.tracks = tracks
        self.current_index = max(0, min(start_index, len(self.tracks) - 1))
        if on_track_done is not None:
            self.on_track_done = on_track_done
        self._load_current_track()

    set_tracks = update_tracks

    def _prev_track(self):
        if self.current_index > 0:
            self.current_index -= 1
            self._load_current_track()

    def _next_track(self):
        if self.current_index < len(self.tracks) - 1:
            self.current_index += 1
            self._load_current_track()

    def _mark_created_and_next(self):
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
        self.lbl_download_status.setText(f"✅ Marked Created! Est. Suno credits left: ~{rem:,}")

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
        out_lines: List[str] = []
        for raw_line in raw_lyrics.splitlines():
            line = raw_line.rstrip()
            st_match = re.match(r"^\s*\[Style:\s*(.*?)\]\s*$", line, re.IGNORECASE)
            if st_match:
                if not extracted_style:
                    extracted_style = st_match.group(1).strip()
                continue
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

            function isVisible(el) {{
                if (!el) return false;
                const cs = window.getComputedStyle ? window.getComputedStyle(el) : null;
                if (cs && (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0')) return false;
                if (el.offsetParent !== null) return true;
                const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
                if (rect && (rect.width > 0 || rect.height > 0)) return true;
                return Boolean(cs && cs.position === 'fixed');
            }}

            function setReactValue(el, val) {{
                if (!el) return false;
                if (typeof el.focus === 'function') el.focus();
                if (el.isContentEditable || el.getAttribute('contenteditable') === 'true') {{
                    let inserted = false;
                    try {{
                        if (window.getSelection && document.createRange) {{
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            const sel = window.getSelection();
                            sel.removeAllRanges();
                            sel.addRange(range);
                        }}
                        if (typeof document.execCommand === 'function') {{
                            inserted = document.execCommand('insertText', false, val);
                        }}
                    }} catch (_e) {{}}
                    if (!inserted) {{
                        el.textContent = val;
                    }}
                    try {{
                        el.dispatchEvent(new InputEvent('input', {{ bubbles: true, inputType: 'insertText', data: val }}));
                    }} catch (_e) {{
                        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    }}
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    return true;
                }}
                const proto = el.tagName === 'TEXTAREA'
                    ? window.HTMLTextAreaElement.prototype
                    : window.HTMLInputElement.prototype;
                const desc = Object.getOwnPropertyDescriptor(proto, 'value');
                if (el._valueTracker && typeof el._valueTracker.setValue === 'function') {{
                    el._valueTracker.setValue('');
                }}
                if (desc && desc.set) {{
                    desc.set.call(el, val);
                }} else {{
                    el.value = val;
                }}
                try {{
                    el.dispatchEvent(new InputEvent('input', {{ bubbles: true, inputType: 'insertText', data: val }}));
                }} catch (_e) {{
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                }}
                el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                return true;
            }}

            function isMainLyricsHint(h) {{
                return /write your lyrics|one line at a time|add your own lyrics|\\[verse\\]|enter your own|song words/i.test(h || '');
            }}

            function isLyricistBox(el) {{
                if (!el || (el.tagName !== 'TEXTAREA' && el.tagName !== 'INPUT')) return false;
                const h = ((el.placeholder || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.name || '')).toLowerCase();
                if (isMainLyricsHint(h)) return false;
                if (/write a .*song|song about|lyricist|describe your song idea|prompt for lyrics/i.test(h)) return true;
                // Only inspect immediate tight wrapper that contains JUST this box (never the shared Lyrics card)
                let p = el.parentElement;
                for (let d = 0; d < 2 && p; d++) {{
                    const nestedTas = Array.from(p.querySelectorAll('textarea')).filter(t => isVisible(t) && t !== el);
                    if (nestedTas.length > 0) break;
                    const hasLyricsHdr = Array.from(p.querySelectorAll('h1,h2,h3,h4,label,span,button'))
                        .some(n => /^[\\s▾▸v>]*lyrics$/i.test((n.innerText || n.textContent || '').trim()));
                    if (hasLyricsHdr) break;
                    const pt = (p.innerText || p.textContent || '').slice(0, 120).toLowerCase();
                    if (/\\+?\\s*lyricist|write a blues song|write a .*song about/i.test(pt)) return true;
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

            function getSectionLabel(el) {{
                let p = el.parentElement;
                let collected = [];
                for (let d = 0; d < 4 && p; d++) {{
                    const subFields = Array.from(p.querySelectorAll('textarea, input:not([type="hidden"]), [contenteditable="true"]'))
                        .filter(f => isVisible(f) && !isLyricistBox(f) && !isSearchOrNavInput(f));
                    if (subFields.length > 1) break;
                    const lbls = Array.from(p.querySelectorAll('label, h1, h2, h3, h4, legend, span, p, button'))
                        .filter(n => n !== el && !n.contains(el) && n.children.length <= 2);
                    for (const n of lbls) {{
                        const t = (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim();
                        if (t && t.length <= 42 && !/lyricist|write a .*song/i.test(t)) collected.push(t.toLowerCase());
                    }}
                    if (collected.length >= 3) break;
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
                const txt = (btn.innerText || btn.textContent || '').replace(/\\s+/g, ' ').trim();
                const ar = (btn.getAttribute('aria-label') || btn.getAttribute('title') || '').toLowerCase();
                if (/info|tooltip|help|reset|clear/i.test(ar)) return false;
                if (!txt || txt.length < 2 || /^[i?↺]+$/i.test(txt)) return false;
                return /^(male|female|off|on|auto|custom)$/i.test(txt) || txt.length >= 2;
            }}

            function findRowByLabel(labelRegex) {{
                const optionLabelKeys = ['vocal gender', 'duration', 'max mode', 'weirdness', 'style influence', 'variety', 'personalize'];
                const nodes = Array.from(document.querySelectorAll('span, label, div, p'))
                    .filter(el => {{
                        if (!isVisible(el) || el.children.length > 2) return false;
                        // A pure label node must not itself contain real toggle buttons or sliders
                        const ownCtrls = Array.from(el.querySelectorAll('button, [role="radio"], [role="button"], [role="slider"], input[type="range"]'))
                            .filter(c => c.getAttribute('role') === 'slider' || c.tagName === 'INPUT' || isOptionCtrlButton(c));
                        return ownCtrls.length === 0;
                    }});
                let bestRow = null;
                let bestScore = 9999;
                for (const n of nodes) {{
                    const txt = (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim();
                    if (txt && txt.length < 44 && labelRegex.test(txt)) {{
                        let row = n.parentElement;
                        for (let depth = 0; depth < 5 && row; depth++) {{
                            const rowTxt = (row.innerText || row.textContent || '').toLowerCase();
                            let labelHits = 0;
                            for (const k of optionLabelKeys) {{
                                if (rowTxt.includes(k)) labelHits++;
                            }}
                            // Never climb into an outer list container wrapping multiple More Options rows
                            if (labelHits > 1) break;
                            const realBtns = Array.from(row.querySelectorAll('button, [role="radio"], [role="button"]')).filter(isOptionCtrlButton);
                            const hasSlider = Boolean(row.querySelector('input[type="range"], [role="slider"], [data-orientation="horizontal"]'));
                            const hasTicks = Array.from(row.querySelectorAll('div, span')).some(c => c.children && c.children.length >= 5 && c.children.length <= 24);
                            if (realBtns.length >= 2 || hasSlider || hasTicks) {{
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
                if (!row || !targetText || (!allowAuto && targetText === 'Auto')) return false;
                const btns = Array.from(row.querySelectorAll('button, [role="radio"], [role="button"]'))
                    .filter(isVisible);
                for (const b of btns) {{
                    if ((b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase() === targetText.toLowerCase()) {{
                        const ds = (b.getAttribute('data-state') || '').toLowerCase();
                        const arCls = (b.className || '').toLowerCase();
                        const alreadyOn = (
                            b.getAttribute('aria-pressed') === 'true' ||
                            b.getAttribute('aria-checked') === 'true' ||
                            b.getAttribute('aria-selected') === 'true' ||
                            ds === 'active' || ds === 'on' || ds === 'checked' ||
                            /border-white|bg-background|selected/i.test(arCls)
                        );
                        if (!alreadyOn && typeof b.click === 'function') b.click();
                        return true;
                    }}
                }}
                return false;
            }}

            function setSliderRatio(row, ratio) {{
                if (!row) return false;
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
                    for (let d = 0; d < 4 && cur && cur !== row && row.contains(cur); d++) {{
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
                            track.dispatchEvent(new PtrEv(evType, {{ bubbles: true, cancelable: true, clientX: x, clientY: y, pointerId: 1, isPrimary: true, button: 0, buttons: 1 }}));
                        }}
                        for (const evType of ['mousedown', 'mousemove', 'mouseup', 'click']) {{
                            track.dispatchEvent(new MouseEvent(evType, {{ bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, buttons: 1 }}));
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

            if (data.mode === 'focused') {{
                const active = document.activeElement;
                if (active && (active.tagName === 'TEXTAREA' || active.tagName === 'INPUT' || active.isContentEditable)) {{
                    const val = isLyricistBox(active) ? data.lyricist_prompt : (data.lyrics || data.style || data.title);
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
                const txt = (sw.innerText || sw.textContent || sw.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                if (txt === 'custom' || txt === 'custom mode' || txt.includes('custom mode')) {{
                    // Never mistake More Options -> Duration ("Custom | Auto") for top-level Custom Mode ("Simple | Custom")
                    if (txt === 'custom') {{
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

            // Expand collapsed "Lyrics" accordion if present
            let openedLyricsAcc = false;
            if (data.mode === 'all' || data.mode === 'lyrics') {{
                const lyrAccBtns = Array.from(document.querySelectorAll('button, [role="button"]')).filter(isVisible);
                for (const b of lyrAccBtns) {{
                    const bt = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                    if (bt === 'lyrics' && b.getAttribute('aria-expanded') === 'false') {{
                        b.click();
                        openedLyricsAcc = true;
                        break;
                    }}
                }}
            }}

            // 2. Expand "More Options" accordion if collapsed when filling all/negative/options
            let openedMoreOpts = false;
            if (data.mode === 'negative' || data.mode === 'options' || (data.mode === 'all' && data.include_more_options !== false)) {{
                const moBtns = Array.from(document.querySelectorAll('button, [role="button"]')).filter(isVisible);
                for (const b of moBtns) {{
                    if (/more options/i.test((b.innerText || b.textContent || '').trim())) {{
                        const expanded = b.getAttribute('aria-expanded');
                        if (expanded === 'false' || (expanded !== 'true' && !findRowByLabel(/weirdness/i) && !findRowByLabel(/vocal gender/i))) {{
                            if (typeof b.scrollIntoView === 'function') b.scrollIntoView({{ block: 'center' }});
                            b.click();
                            openedMoreOpts = true;
                        }}
                        break;
                    }}
                }}
            }}

            const fields = Array.from(document.querySelectorAll('textarea, input[type="text"], input:not([type]), [contenteditable="true"]'))
                .filter(el => isVisible(el) && !isSearchOrNavInput(el));

            let lyricsEl = null, styleEl = null, titleEl = null, negEl = null;
            for (const el of fields) {{
                if (isLyricistBox(el)) continue;
                const hint = (
                    (el.placeholder || '') + ' ' +
                    (el.getAttribute('aria-label') || '') + ' ' +
                    (el.name || '') + ' ' +
                    (el.id || '') + ' ' +
                    getSectionLabel(el)
                ).toLowerCase();

                if (!negEl && /exclude|negative|avoid/i.test(hint)) {{
                    negEl = el;
                }} else if (!lyricsEl && (el.tagName === 'TEXTAREA' || el.isContentEditable) && /\\blyrics?\\b|write your lyrics|write your own|enter your own|add your own lyrics|\\[verse\\]|song words/i.test(hint)) {{
                    lyricsEl = el;
                }} else if (!styleEl && /style|genre|vibe|describe the style|sound|enter styles|add styles|bpm|instrument/i.test(hint) && !/exclude/i.test(hint)) {{
                    styleEl = el;
                }} else if (!titleEl && /title|name your song|song name|enter a title/i.test(hint)) {{
                    titleEl = el;
                }}
            }}

            // Fallback heuristic excluding + Lyricist & Exclude textareas
            const mainTextareas = fields.filter(el => (el.tagName === 'TEXTAREA' || el.isContentEditable) && !isLyricistBox(el) && el !== negEl);
            if (!lyricsEl && mainTextareas.length >= 1) lyricsEl = mainTextareas[0];
            if (!styleEl) {{
                const remStyle = mainTextareas.find(el => el !== lyricsEl && el !== negEl);
                if (remStyle) styleEl = remStyle;
            }}
            if (!titleEl) {{
                const textInputs = fields.filter(el => el.tagName === 'INPUT' && el !== negEl && el !== styleEl);
                if (textInputs.length >= 1) titleEl = textInputs[textInputs.length - 1];
            }}

            let filled = [];
            if ((data.mode === 'all' || data.mode === 'title') && data.title && setReactValue(titleEl, data.title)) filled.push('title');
            if ((data.mode === 'all' || data.mode === 'style') && data.style && setReactValue(styleEl, data.style)) filled.push('style');
            if ((data.mode === 'all' || data.mode === 'lyrics') && data.lyrics && setReactValue(lyricsEl, data.lyrics)) filled.push('lyrics');
            if ((data.mode === 'all' || data.mode === 'negative' || data.mode === 'options') && data.negative && setReactValue(negEl, data.negative)) filled.push('negative');

            let openedDurationCustom = false;
            if ((data.mode === 'options' || (data.mode === 'all' && data.include_more_options !== false)) && data.more_options) {{
                const mo = data.more_options;
                if (mo.vocal_gender && clickOptionButton(findRowByLabel(/vocal gender/i), mo.vocal_gender, false)) filled.push('gender');
                if (mo.max_mode && clickOptionButton(findRowByLabel(/max mode/i), mo.max_mode, true)) filled.push('max_mode');
                if (mo.personalize && clickOptionButton(findRowByLabel(/personalize|my taste/i), mo.personalize, true)) filled.push('personalize');

                const durRow = findRowByLabel(/duration/i);
                const durMap = {{ '2:00': 0.22, '2:30': 0.36, '3:00': 0.50, '3:30': 0.64, '4:00': 0.78 }};
                if (mo.duration === 'Auto') {{
                    if (clickOptionButton(durRow, 'Auto', true)) filled.push('duration');
                }} else if (mo.duration && durMap[mo.duration] !== undefined && durRow) {{
                    const hasSlider = Boolean(durRow.querySelector('input[type="range"], [role="slider"]')) || Array.from(durRow.querySelectorAll('div, span')).some(c => c.children && c.children.length >= 5);
                    if (!hasSlider && clickOptionButton(durRow, 'Custom', true)) {{
                        openedDurationCustom = true;
                    }}
                    if (setSliderRatio(durRow, durMap[mo.duration])) filled.push('duration');
                }}
                if (typeof mo.weirdness === 'number' && setSliderRatio(findRowByLabel(/weirdness/i), mo.weirdness / 100.0)) filled.push('weirdness');
                if (typeof mo.style_influence === 'number' && setSliderRatio(findRowByLabel(/style influence/i), mo.style_influence / 100.0)) filled.push('style_inf');

                const varMap = {{ 'Tight': 0.11, 'Normal': 0.22, 'Balanced': 0.50, 'High': 0.80 }};
                if (mo.variety && varMap[mo.variety] !== undefined && setSliderRatio(findRowByLabel(/variety/i), varMap[mo.variety])) filled.push('variety');
            }}

            const missingCore = data.mode === 'all' && (
                (data.title && !filled.includes('title')) ||
                (data.style && !filled.includes('style')) ||
                (data.lyrics && !filled.includes('lyrics'))
            );
            const needRetry = !data.is_retry && (openedCustom || openedLyricsAcc || openedMoreOpts || openedDurationCustom || missingCore);
            if (needRetry) filled.push('__retry__');
            return filled.join(',') || 'copied_fallback';
        }})();
        """

    def _prepared_style_text(self) -> str:
        raw_style = self.txt_style.toPlainText().strip()
        lyrics_txt = self.txt_lyrics.toPlainText().strip()
        if not raw_style:
            _, extracted_style = self._clean_lyrics_for_suno(lyrics_txt)
            raw_style = extracted_style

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
                self.txt_style.setPlainText(raw_style)

        if self.chk_auto_fit_style.isChecked() and raw_style:
            if len(raw_style) > limit:
                fitted = self._fit_style_to_limit(raw_style, limit)
                self.txt_style.setPlainText(fitted)
                return fitted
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
        js2 = self._build_autofill_js(
            args.get("title"),
            args.get("style"),
            args.get("raw_lyrics"),
            args.get("negative"),
            mode=args.get("mode", "all"),
            auto_create=bool(args.get("auto_create", False)),
            is_retry=True,
        )
        self._last_js_executed = js2
        self.web_page.runJavaScript(js2, self._on_js_autofill_result)

    def autofill_all_to_suno(self, auto_create: bool = False):
        """Inject clean Title, Style, Lyrics, Exclude & More Options into Suno (fill-only; never clicks Create)."""
        _ = auto_create  # Strictly fill-only so Suno credits are never spent automatically
        self.ensure_browser_initialized()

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

        base_btn_txt = "⚡ Auto-Fill All to Suno (Title + Style + Lyrics + Options)"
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
        clean_tokens = [t for t in tokens if t != "__retry__"]

        if need_retry and self._pending_pass2_args and self.web_page is not None:
            args = self._pending_pass2_args
            self._pending_pass2_args = None
            self.lbl_download_status.setText("⏳ Switching Suno to Custom / More Options & completing Auto-Fill...")
            QTimer.singleShot(350, lambda a=args: self._run_autofill_pass2(a))
            return

        self._pending_pass2_args = None
        res_str = ", ".join(clean_tokens)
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
                border-radius: 8px;
            }}
            QFrame#sunoQueueNavFrame, QFrame#sunoDownloadFrame, QFrame#sunoMoreOptionsFrame {{
                background-color: {inp};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QLabel {{ color: {pri}; background: transparent; border: none; }}
            QLineEdit, QPlainTextEdit, QComboBox {{
                background-color: {inp};
                color: {pri};
                border: 1px solid {border};
                border-radius: 5px;
                padding: 3px 6px;
                font-size: 10.5px;
            }}
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
                border: 1px solid {acc};
            }}
        """)

        btn_qss = (
            f"QPushButton {{ background: {t['bg_btn']}; color: {pri}; border: 1px solid {border}; border-radius: 5px; font-weight: 700; font-size: 10px; padding: 2px 7px; }}"
            f"QPushButton:hover {{ background: {t.get('bg_btn_hover', border)}; border-color: {acc}; color: #ffffff; }}"
            f"QPushButton:pressed {{ background: {t.get('bg_btn_secondary', card)}; }}"
            if is_dark else
            "QPushButton { background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 5px; font-weight: 700; font-size: 10px; padding: 2px 7px; }"
            "QPushButton:hover { background: #f8fafc; border-color: #2563eb; color: #1d4ed8; }"
            "QPushButton:pressed { background: #e2e8f0; }"
        )
        for b in [
            self.btn_toggle_dock, self.btn_nav_create, self.btn_nav_library, self.btn_nav_account,
            self.btn_nav_reload, self.btn_zoom_out, self.btn_zoom_in, self.btn_open_ext,
            self.btn_download_link, self.btn_float_hud, self.btn_fullscreen,
            self.btn_sync_from_studio, self.btn_prev, self.btn_next,
            self.btn_fill_title, self.btn_fill_style, self.btn_fill_lyrics, self.btn_fill_neg,
            self.btn_toggle_more_opts, self.btn_recommend_more_opts, self.btn_fill_options,
            self.btn_lyricist_gen, self.btn_fill_focused, self.btn_open_dl_folder, self.btn_load_dl_to_editor,
            self.btn_paste_quick_dl, self.btn_quick_dl, self.btn_open_full_dl,
        ]:
            if hasattr(self, b.__repr__() if False else "") or b is not None:
                b.setStyleSheet(btn_qss)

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
        self.lbl_download_status.setStyleSheet(f"font-size: 9.5px; font-weight: 600; color: {acc};")
        self.refresh_account_badge()
