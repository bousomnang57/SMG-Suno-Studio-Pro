"""
SMG Suno Studio Pro — Mode 6: Pro Mastering Studio & Suno Audio Fixer (v2.4.0).
Clean, logo-free professional DAW mastering workstation with:
- 4-Tab Top Studio Ribbon (Auto Studio, Pro DAW / FL, AI & Local, Batch & Help) + Language & AI Hub Controls
- Suno & Audio Batch Queue with Before -> After LUFS, Studio Score, Right-Click Menu & 1-Click Auto Export Setup
- Antialiased Waveform Editor with Draggable Red IN/OUT Trim Flags, Playhead Scrubber, Horizontal & Vertical L/R dBFS Meters
- Zero-Latency Live A/B Monitor ([A: Original] vs [B: Mastered Pro]) with Loudness-Match Option
- 5-Tab Pro DSP Rack:
  1. AI Analysis & Title (6 Stat Cards, Detected Artifacts, AI Mastering Critique, 5-Item Clickable Auto Title AI List & Musical Theme)
  2. EQ 2 (FL Style) (Interactive 7-Band Logarithmic Frequency Response Curve Canvas with Draggable Tokens + 7 Band Sliders)
  3. Multiband & De-AI (De-Box, De-Harsh, De-Phase, Harmonic Air Exciter, 4-Band Multiband Dynamics & Mono Bass Lock)
  4. Stereo, Reverb & Trim (Mid-Side Stereo Width, Vocal/Karaoke Focus Mode, Glue Reverb, Tape Warmth & Precision Trim/Fades)
  5. Limiter & Export (4x True-Peak Brickwall Limiter, Streaming Targets, TPDF Dither, ID3 Metadata & 1-Click Studio Bridges)
"""

from __future__ import annotations

import os
import csv
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QFrame, QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QSlider, QLineEdit, QTextEdit, QProgressBar, QCheckBox,
    QAbstractItemView, QFileDialog, QMessageBox, QSplitter, QGroupBox,
    QListWidget, QListWidgetItem, QDoubleSpinBox, QSpinBox, QMenu, QApplication
)
from PyQt6.QtCore import Qt, QUrl, QTimer, pyqtSignal, QThread
from PyQt6.QtGui import QFont, QColor, QDesktopServices, QAction
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput

from app.config import config_manager
from app.ui.styles import get_theme
from app.audio_mastering_engine import (
    AudioMasteringEngine,
    CONVOLVER_PRESETS,
    FL_EDITION_PROFILES,
    MASTERING_TARGETS,
    DISTRIBUTOR_SPECS,
)
from app.ui.waveform_widget import (
    WaveformEditorPane,
    CompactHorizontalLevelMeter,
    FLParametricEQWidget,
    MaximusDynamicsWidget,
    FruityLimiterGraphWidget,
    WaveCandyVectorscopeWidget,
    RibbonTileButton,
    StereoPhaseCorrelationMeter,
)


class MasterWorker(QThread):
    """Background 64-bit DSP rendering thread for non-blocking UI responsiveness."""
    progress_updated = pyqtSignal(int, str)
    master_completed = pyqtSignal(dict)
    master_failed = pyqtSignal(str)

    def __init__(self, input_path: str, output_path: str, params: dict):
        super().__init__()
        self.input_path = input_path
        self.output_path = output_path
        self.params = params

    def run(self):
        try:
            res = AudioMasteringEngine.process_master(
                input_path=self.input_path,
                output_path=self.output_path,
                target_preset=self.params.get("target_preset", "Suno Master (-13.0 LUFS)"),
                target_sample_rate=self.params.get("target_sample_rate"),
                auto_trim=self.params.get("auto_trim", True),
                trim_head=self.params.get("trim_head", True),
                trim_tail=self.params.get("trim_tail", True),
                trim_threshold_db=self.params.get("trim_threshold_db", -50.0),
                manual_in_sec=self.params.get("manual_in_sec"),
                manual_out_sec=self.params.get("manual_out_sec"),
                fade_in_ms=self.params.get("fade_in_ms", 15.0),
                fade_out_ms=self.params.get("fade_out_ms", 40.0),
                de_ai_filter=self.params.get("de_ai_filter", True),
                de_harsh_amount=self.params.get("de_harsh_amount", 70.0),
                de_box_amount=self.params.get("de_box_amount", 80.0),
                de_phase_amount=self.params.get("de_phase_amount", 50.0),
                de_esser_amount=self.params.get("de_esser_amount", 55.0),
                harmonic_exciter=self.params.get("harmonic_exciter", 35.0),
                human_voice_warmth=self.params.get("human_voice_warmth", 65.0),
                human_voice_de_metallic=self.params.get("human_voice_de_metallic", 75.0),
                tube_mic_saturation=self.params.get("tube_mic_saturation", 40.0),
                eq_sub_cut_hz=self.params.get("eq_sub_cut_hz", 30.0),
                eq_low_gain=self.params.get("eq_low_gain", 1.2),
                eq_mud_cut_gain=self.params.get("eq_mud_cut_gain", -2.4),
                eq_box_cut_gain=self.params.get("eq_box_cut_gain", -1.8),
                eq_mid_gain=self.params.get("eq_mid_gain", 0.6),
                eq_presence_gain=self.params.get("eq_presence_gain", 1.4),
                eq_air_gain=self.params.get("eq_air_gain", 2.0),
                eq_band_freqs=self.params.get("eq_band_freqs"),
                eq_band_qs=self.params.get("eq_band_qs"),
                eq_mode=self.params.get("eq_mode", "Stereo (L+R)"),
                eq_hq_oversample=self.params.get("eq_hq_oversample", False),
                linear_phase_eq=self.params.get("linear_phase_eq", False),
                dynamic_eq=self.params.get("dynamic_eq", True),
                mb_low_gain=self.params.get("mb_low_gain", 0.5),
                mb_mid_gain=self.params.get("mb_mid_gain", 0.0),
                mb_high_gain=self.params.get("mb_high_gain", 0.5),
                maximus_enabled=self.params.get("maximus_enabled", True),
                maximus_low_thresh=self.params.get("maximus_low_thresh", -18.0),
                maximus_mid_thresh=self.params.get("maximus_mid_thresh", -16.0),
                maximus_high_thresh=self.params.get("maximus_high_thresh", -15.0),
                maximus_low_ratio=self.params.get("maximus_low_ratio", 2.8),
                maximus_mid_ratio=self.params.get("maximus_mid_ratio", 2.2),
                maximus_high_ratio=self.params.get("maximus_high_ratio", 2.5),
                maximus_sat=self.params.get("maximus_sat", 25.0),
                maximus_solo=self.params.get("maximus_solo", "None"),
                maximus_xover_lo=self.params.get("maximus_xover_lo", 140.0),
                maximus_xover_hi=self.params.get("maximus_xover_hi", 3500.0),
                maximus_low_sep=self.params.get("maximus_low_sep", -50.0),
                maximus_mid_sep=self.params.get("maximus_mid_sep", 0.0),
                maximus_high_sep=self.params.get("maximus_high_sep", 20.0),
                parallel_glue_pct=self.params.get("parallel_glue_pct", 0.0),
                soundgoodizer_mode=self.params.get("soundgoodizer_mode", "A"),
                soundgoodizer_amount=self.params.get("soundgoodizer_amount", 0.0),
                transient_attack=self.params.get("transient_attack", 15.0),
                transient_sustain=self.params.get("transient_sustain", 0.0),
                mono_bass_hz=self.params.get("mono_bass_hz", 120.0),
                stereo_width=self.params.get("stereo_width", 1.25),
                shaper_mid_db=self.params.get("shaper_mid_db", 0.0),
                shaper_side_db=self.params.get("shaper_side_db", 0.0),
                shaper_delay_ms=self.params.get("shaper_delay_ms", 0.0),
                add_room_depth=self.params.get("add_room_depth", True),
                reverb_mix=self.params.get("reverb_mix", 0.08),
                convolver_preset=self.params.get("convolver_preset", "Off (Early Reflections)"),
                convolver_ir_path=self.params.get("convolver_ir_path", ""),
                tape_warmth=self.params.get("tape_warmth", 0.25),
                vocal_focus_mode=self.params.get("vocal_focus_mode", "Full Mix (Standard)"),
                custom_target_lufs=self.params.get("custom_target_lufs"),
                custom_ceiling_dbtp=self.params.get("custom_ceiling_dbtp"),
                soft_clip_punch=self.params.get("soft_clip_punch", 0.25),
                soft_clip_thresh_db=self.params.get("soft_clip_thresh_db", -3.0),
                limiter_lookahead_ms=self.params.get("limiter_lookahead_ms", 3.0),
                limiter_release_ms=self.params.get("limiter_release_ms", 85.0),
                bypass_eq=self.params.get("bypass_eq", False),
                bypass_deai=self.params.get("bypass_deai", False),
                bypass_maximus=self.params.get("bypass_maximus", False),
                bypass_transient=self.params.get("bypass_transient", False),
                bypass_stereo=self.params.get("bypass_stereo", False),
                bypass_limiter=self.params.get("bypass_limiter", False),
                bypass_human_vocal=self.params.get("bypass_human_vocal", False),
                vocal_pocket_duck=self.params.get("vocal_pocket_duck", 55.0),
                analog_bass_weight=self.params.get("analog_bass_weight", 30.0),
                dither_tpdf=self.params.get("dither_tpdf", True),
                bit_depth=self.params.get("bit_depth", "24-bit"),
                metadata=self.params.get("metadata"),
                progress_callback=lambda pct, msg: self.progress_updated.emit(pct, msg),
            )
            self.master_completed.emit(res)
        except Exception as e:
            self.master_failed.emit(str(e))


class DistroPackWorker(QThread):
    """Background worker for building complete All-25 Commercial Distribution Delivery Packs."""
    progress_updated = pyqtSignal(int, str)
    pack_completed = pyqtSignal(dict)
    pack_failed = pyqtSignal(str)

    def __init__(self, input_path: str, out_root: str, title: str, distributor: str, meta: dict, params: dict):
        super().__init__()
        self.input_path = input_path
        self.out_root = out_root
        self.title = title
        self.distributor = distributor
        self.meta = meta
        self.params = params

    def run(self):
        try:
            res = AudioMasteringEngine.export_distribution_release_pack(
                input_path=self.input_path,
                output_root=self.out_root,
                release_title=self.title,
                distributor=self.distributor,
                release_meta=self.meta,
                dsp_params=self.params,
                progress_callback=lambda pct, msg: self.progress_updated.emit(pct, msg),
            )
            self.pack_completed.emit(res)
        except Exception as e:
            self.pack_failed.emit(str(e))


class VocalMixWorker(QThread):
    """Background worker for mixing a live human vocal stem cleanly over an instrumental/backing track."""
    mix_completed = pyqtSignal(dict)
    mix_failed = pyqtSignal(str)

    def __init__(
        self,
        backing_path: str,
        vocal_path: str,
        output_path: str,
        vocal_gain_db: float = 1.0,
        backing_gain_db: float = -1.5,
        vocal_offset_ms: float = 0.0,
        reduce_orig_vocal: bool = True,
        doubler_pct: float = 35.0,
        metadata: Optional[Dict] = None,
    ):
        super().__init__()
        self.backing_path = backing_path
        self.vocal_path = vocal_path
        self.output_path = output_path
        self.vocal_gain_db = vocal_gain_db
        self.backing_gain_db = backing_gain_db
        self.vocal_offset_ms = vocal_offset_ms
        self.reduce_orig_vocal = reduce_orig_vocal
        self.doubler_pct = doubler_pct
        self.metadata = metadata or {}

    def run(self):
        try:
            res = AudioMasteringEngine.mix_human_vocal_over_backing(
                backing_path=self.backing_path,
                vocal_path=self.vocal_path,
                output_path=self.output_path,
                vocal_gain_db=self.vocal_gain_db,
                backing_gain_db=self.backing_gain_db,
                vocal_offset_ms=self.vocal_offset_ms,
                reduce_orig_vocal=self.reduce_orig_vocal,
                doubler_pct=self.doubler_pct,
                metadata=self.metadata,
            )
            self.mix_completed.emit(res)
        except Exception as e:
            self.mix_failed.emit(str(e))


class AudioMasteringView(QWidget):
    """Pro Mastering Studio & Suno Audio Fixer View (Mode 6)."""

    send_to_editor_requested = pyqtSignal(str)  # audio_path
    send_to_distro_requested = pyqtSignal(list, str, str)  # tracks, artist, platform
    send_to_distro_configured = pyqtSignal(list, str, str, str, bool)  # tracks, artist, platform, release_mode, append
    switch_to_suno_requested = pyqtSignal()
    open_settings_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("audioMasteringView")
        self.setAcceptDrops(True)

        self.tracks: List[Dict] = []
        self.current_track_idx: int = -1
        self.current_theme: str = "obsidian"

        # Active audio paths & A/B state
        self.current_input_path: str = ""
        self.current_master_path: str = ""
        self.is_ab_mastered: bool = False  # True = B: Mastered Pro, False = A: Original
        self._orig_audio_cache = None      # (samples, sr)
        self._master_audio_cache = None    # (samples, sr)

        # Audio Player
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.85)
        self.player.setAudioOutput(self.audio_output)
        self.player.positionChanged.connect(self._on_player_position_changed)
        self.player.durationChanged.connect(self._on_player_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)

        # Background Worker & Batch Queue
        self.worker: Optional[MasterWorker] = None
        self.vocal_mix_worker: Optional[VocalMixWorker] = None
        self.human_vocal_stem_path: str = ""
        self._live_vocal_recorder = None
        self._manual_trim_edited: bool = False
        self._suppress_auto_render: bool = False
        self._pre_bypass_all_states: Optional[List[bool]] = None
        self._resume_play_after_render: bool = False
        self._resume_pos_after_render: int = 0
        self._bypass_render_timer = QTimer(self)
        self._bypass_render_timer.setSingleShot(True)
        self._bypass_render_timer.timeout.connect(self._on_bypass_auto_render_timeout)
        self.batch_running: bool = False
        self.batch_queue_indices: List[int] = []

        self._init_ui()
        self._suppress_auto_render = True
        self._on_daw_chain_preset_changed(0)
        self._suppress_auto_render = False
        self.apply_theme(config_manager.get("theme", "obsidian"))

    # ── UI Construction ──

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 6)
        root.setSpacing(6)

        # ── 1. Top 4-Tab Ribbon Bar + Language & AI Local Hub Cluster (Logo-Free Clean DAW) ──
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(8)

        self.top_ribbon_tabs = QTabWidget()
        self.top_ribbon_tabs.setObjectName("masterRibbonTabs")
        self.top_ribbon_tabs.setFixedHeight(78)

        self.top_ribbon_tabs.addTab(self._create_ribbon_auto_studio(), "Auto Studio")
        self.top_ribbon_tabs.addTab(self._create_ribbon_pro_daw(), "Pro DAW / FL")
        self.top_ribbon_tabs.addTab(self._create_ribbon_ai_local(), "AI && Local")
        self.top_ribbon_tabs.addTab(self._create_ribbon_batch_help(), "Batch && Help")

        top_bar.addWidget(self.top_ribbon_tabs, stretch=1)

        # Right Cluster: Language Selector, AI Status Badge & AI Keys / Local Hub
        right_hub_card = QFrame()
        right_hub_card.setObjectName("masterHeaderCard")
        right_hub_card.setFixedWidth(215)
        right_hub_card.setFixedHeight(78)
        rh_layout = QVBoxLayout(right_hub_card)
        rh_layout.setContentsMargins(8, 5, 8, 5)
        rh_layout.setSpacing(3)

        lang_row = QHBoxLayout()
        lang_row.setSpacing(4)
        lbl_lang = QLabel("Language:")
        lbl_lang.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        lang_row.addWidget(lbl_lang)

        self.combo_ui_lang = QComboBox()
        self.combo_ui_lang.addItems(["English (EN)", "Khmer (ខ្មែរ)", "Bilingual (EN+KH)"])
        self.combo_ui_lang.setFixedHeight(20)
        self.combo_ui_lang.currentTextChanged.connect(self._on_ui_lang_changed)
        lang_row.addWidget(self.combo_ui_lang, stretch=1)
        rh_layout.addLayout(lang_row)

        self.lbl_ai_engine_pill = QLabel("AI: Built-in Local AI")
        self.lbl_ai_engine_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_ai_engine_pill.setFixedHeight(20)
        self.lbl_ai_engine_pill.setStyleSheet(
            "background: rgba(37, 99, 235, 0.14); color: #2563eb; border: 1px solid rgba(37, 99, 235, 0.35); "
            "border-radius: 4px; font-size: 9.5px; font-weight: 800;"
        )
        rh_layout.addWidget(self.lbl_ai_engine_pill)

        self.btn_ai_hub = QPushButton("⚙️ AI Keys / Local Hub")
        self.btn_ai_hub.setFixedHeight(22)
        self.btn_ai_hub.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_hub.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        self.btn_ai_hub.clicked.connect(self._on_ai_hub_clicked)
        rh_layout.addWidget(self.btn_ai_hub)

        top_bar.addWidget(right_hub_card)
        root.addLayout(top_bar)

        # ── 2. Main Dual-Column Workspace Splitter ──
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)

        # ── LEFT PANEL: Suno & Audio Batch Queue + 1-Click Auto Export Setup ──
        left_panel = QFrame()
        left_panel.setObjectName("masterLeftPanel")
        left_panel.setMinimumWidth(425)
        left_panel.setMaximumWidth(475)
        l_layout = QVBoxLayout(left_panel)
        l_layout.setContentsMargins(8, 6, 8, 6)
        l_layout.setSpacing(5)

        q_group = QGroupBox("Suno && Audio Batch Queue")
        q_group.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        qg_layout = QVBoxLayout(q_group)
        qg_layout.setContentsMargins(6, 8, 6, 6)
        qg_layout.setSpacing(4)

        lbl_drag_hint = QLabel("Drag & Drop Suno MP3/WAV/FLAC files here, or click Add Audio")
        lbl_drag_hint.setStyleSheet("font-size: 9.5px; color: #64748b; font-weight: 600;")
        qg_layout.addWidget(lbl_drag_hint)

        # 6-Column Batch Queue Table (Sized for zero header/title truncation)
        self.table_queue = QTableWidget(0, 6)
        self.table_queue.setHorizontalHeaderLabels(["Sel", "Track / AI Auto Title", "BPM / Key", "LUFS", "Score", "Status"])
        hdr = self.table_queue.horizontalHeader()
        hdr.setMinimumSectionSize(24)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(0, 26)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(2, 86)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(3, 74)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(4, 38)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(5, 48)
        self.table_queue.verticalHeader().setVisible(False)
        self.table_queue.verticalHeader().setDefaultSectionSize(22)
        self.table_queue.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_queue.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_queue.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_queue.customContextMenuRequested.connect(self._show_queue_context_menu)
        self.table_queue.cellClicked.connect(self._on_table_row_clicked)
        qg_layout.addWidget(self.table_queue, stretch=1)

        # Queue Action Buttons (+ Add Audio, Check All, Remove)
        q_btns = QHBoxLayout()
        q_btns.setSpacing(6)
        self.btn_q_add = QPushButton("+ Add Audio")
        self.btn_q_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_add.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-size: 10px; font-weight: 800; padding: 5px 10px; border-radius: 5px;"
        )
        self.btn_q_add.clicked.connect(self._browse_audio_file)

        self.btn_q_check = QPushButton("Check All")
        self.btn_q_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_check.setStyleSheet("font-size: 10px; font-weight: 700; padding: 5px 8px;")
        self.btn_q_check.clicked.connect(self._check_all_queue)

        self.btn_q_remove = QPushButton("Remove")
        self.btn_q_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_remove.setStyleSheet("font-size: 10px; font-weight: 700; padding: 5px 8px;")
        self.btn_q_remove.clicked.connect(self._remove_selected_queue)

        q_btns.addWidget(self.btn_q_add)
        q_btns.addWidget(self.btn_q_check)
        q_btns.addWidget(self.btn_q_remove)
        qg_layout.addLayout(q_btns)
        l_layout.addWidget(q_group, stretch=1)

        # 1-Click Auto Export Setup GroupBox
        export_box = QGroupBox("1-Click Auto Export Setup")
        export_box.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        eb_layout = QGridLayout(export_box)
        eb_layout.setContentsMargins(8, 10, 8, 8)
        eb_layout.setHorizontalSpacing(6)
        eb_layout.setVerticalSpacing(5)

        lbl_fmt = QLabel("Output Format:")
        lbl_fmt.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        self.combo_format = QComboBox()
        self.combo_format.addItems([
            "WAV 24-bit PCM (Mastering Studio Pro)",
            "WAV 16-bit PCM (CD / Spotify Standard)",
            "WAV 32-bit Float (DAW Mastering Stem)",
            "MP3 320kbps (Universal Streaming)",
            "FLAC Lossless (24-bit Archival Master)",
        ])
        eb_layout.addWidget(lbl_fmt, 0, 0)
        eb_layout.addWidget(self.combo_format, 0, 1)

        lbl_sr = QLabel("Sample Rate:")
        lbl_sr.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        self.combo_sample_rate = QComboBox()
        self.combo_sample_rate.addItems([
            "44,100 Hz (CD / Spotify Standard)",
            "48,000 Hz (Studio Film / Video)",
            "88,200 Hz (2x Oversampled Studio)",
            "96,000 Hz (Ultra Hi-Res Mastering)",
        ])
        eb_layout.addWidget(lbl_sr, 1, 0)
        eb_layout.addWidget(self.combo_sample_rate, 1, 1)

        lbl_tl = QLabel("Auto Title Lang:")
        lbl_tl.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        tl_row = QHBoxLayout()
        tl_row.setContentsMargins(0, 0, 0, 0)
        tl_row.setSpacing(4)
        self.chk_auto_title = QCheckBox("AI Auto Title")
        self.chk_auto_title.setChecked(True)
        self.chk_auto_title.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        tl_row.addWidget(self.chk_auto_title)
        self.combo_title_lang = QComboBox()
        self.combo_title_lang.addItems(["Auto", "English (EN)", "Khmer (ខ្មែរ)", "Bilingual (KH + EN)", "Keep Original"])
        tl_row.addWidget(self.combo_title_lang, stretch=1)
        eb_layout.addWidget(lbl_tl, 2, 0)
        eb_layout.addLayout(tl_row, 2, 1)

        lbl_od = QLabel("Output Folder:")
        lbl_od.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        od_row = QHBoxLayout()
        od_row.setContentsMargins(0, 0, 0, 0)
        od_row.setSpacing(4)
        default_out = str(Path.home() / ".lyric_ai_writer" / "output_masters")
        self.txt_output_dir = QLineEdit(default_out)
        self.txt_output_dir.setStyleSheet("font-size: 9.5px;")
        btn_browse_out = QPushButton("Browse...")
        btn_browse_out.setFixedWidth(62)
        btn_browse_out.setStyleSheet("font-size: 9.5px; font-weight: 700; padding: 3px 4px;")
        btn_browse_out.clicked.connect(self._browse_output_folder)
        od_row.addWidget(self.txt_output_dir, stretch=1)
        od_row.addWidget(btn_browse_out)
        eb_layout.addWidget(lbl_od, 3, 0)
        eb_layout.addLayout(od_row, 3, 1)

        l_layout.addWidget(export_box)

        # Big 1-CLICK AUTO ALL + STOP Buttons
        auto_row = QHBoxLayout()
        auto_row.setSpacing(6)
        self.btn_1click_big = QPushButton("1-CLICK AUTO ALL (Analyze -> Fix -> Trim -> Title -> Export)")
        self.btn_1click_big.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_1click_big.setFixedHeight(34)
        self.btn_1click_big.setStyleSheet(
            "background: #16a34a; color: #ffffff; font-weight: 900; font-size: 10px; border-radius: 6px; padding: 4px 8px;"
        )
        self.btn_1click_big.clicked.connect(self._start_1click_auto_all)

        self.btn_stop_auto = QPushButton("STOP")
        self.btn_stop_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_auto.setFixedWidth(48)
        self.btn_stop_auto.setFixedHeight(34)
        self.btn_stop_auto.setStyleSheet(
            "background: #dc2626; color: #ffffff; font-weight: 900; font-size: 10px; border-radius: 6px;"
        )
        self.btn_stop_auto.clicked.connect(self._stop_batch)

        auto_row.addWidget(self.btn_1click_big, stretch=1)
        auto_row.addWidget(self.btn_stop_auto)
        l_layout.addLayout(auto_row)

        self.main_splitter.addWidget(left_panel)

        # ── RIGHT PANEL: Waveform Editor, Live A/B Monitor & 5-Tab DSP Rack ──
        right_panel = QFrame()
        right_panel.setObjectName("masterRightPanel")
        r_layout = QVBoxLayout(right_panel)
        r_layout.setContentsMargins(8, 8, 8, 8)
        r_layout.setSpacing(6)

        wf_group = QGroupBox("Waveform Editor, Auto-Trim Silence && Live A/B Monitor")
        wf_group.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        wfg_layout = QVBoxLayout(wf_group)
        wfg_layout.setContentsMargins(8, 8, 8, 6)
        wfg_layout.setSpacing(5)

        # Transport & Live A/B Header Bar
        wf_head = QHBoxLayout()
        wf_head.setSpacing(5)

        self.btn_play_pause = QPushButton("▶ Play")
        self.btn_play_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_pause.setFixedHeight(26)
        self.btn_play_pause.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; font-size: 10px; padding: 3px 12px; border-radius: 4px;"
        )
        self.btn_play_pause.clicked.connect(self._toggle_playback)
        wf_head.addWidget(self.btn_play_pause)

        self.btn_stop = QPushButton("■ Stop")
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.setFixedHeight(26)
        self.btn_stop.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 9px;")
        self.btn_stop.clicked.connect(self._stop_playback)
        wf_head.addWidget(self.btn_stop)

        wf_head.addSpacing(4)
        self.btn_ab_original = QPushButton("A: Original")
        self.btn_ab_original.setCheckable(True)
        self.btn_ab_original.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ab_original.setFixedHeight(26)
        self.btn_ab_original.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 10px;")
        self.btn_ab_original.clicked.connect(lambda: self._set_ab_mode(False))
        wf_head.addWidget(self.btn_ab_original)

        self.btn_ab_master = QPushButton("B: Mastered Pro")
        self.btn_ab_master.setCheckable(True)
        self.btn_ab_master.setChecked(False)
        self.btn_ab_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ab_master.setFixedHeight(26)
        self.btn_ab_master.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 10px;")
        self.btn_ab_master.clicked.connect(self._on_ab_master_clicked)
        wf_head.addWidget(self.btn_ab_master)

        self.combo_monitor_mode = QComboBox()
        self.combo_monitor_mode.addItems(["Stereo", "Mid (Vocal)", "Side", "Mono (Sum)", "Delta (B-A)"])
        self.combo_monitor_mode.setFixedHeight(24)
        self.combo_monitor_mode.setFixedWidth(100)
        self.combo_monitor_mode.setToolTip(
            "Studio Monitor Audition: Stereo | Mid (Vocal Solo) | Side (Stereo Width) | Mono (L+R Phone Check) | Delta (B-A difference)"
        )
        self.combo_monitor_mode.currentTextChanged.connect(self._on_monitor_mode_changed)
        wf_head.addWidget(self.combo_monitor_mode)

        self.lbl_timecode = QLabel("00:11.18 / 06:02.60")
        self.lbl_timecode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_timecode.setFixedHeight(24)
        self.lbl_timecode.setStyleSheet(
            "background: rgba(56, 189, 248, 0.12); color: #0284c7; border: 1px solid rgba(56, 189, 248, 0.35); "
            "border-radius: 4px; font-family: 'Consolas', monospace; font-size: 10px; font-weight: 800; padding: 2px 7px;"
        )
        wf_head.addWidget(self.lbl_timecode)

        lbl_vol = QLabel("Vol:")
        lbl_vol.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        wf_head.addWidget(lbl_vol)

        self.slider_vol = QSlider(Qt.Orientation.Horizontal)
        self.slider_vol.setRange(0, 100)
        self.slider_vol.setValue(85)
        self.slider_vol.setFixedWidth(64)
        self.slider_vol.valueChanged.connect(self._on_vol_changed)
        wf_head.addWidget(self.slider_vol)

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setFixedSize(22, 24)
        btn_zoom_in.clicked.connect(lambda: self.waveform_pane.canvas.set_zoom(self.waveform_pane.canvas.zoom + 0.5))
        btn_zoom_out = QPushButton("-")
        btn_zoom_out.setFixedSize(22, 24)
        btn_zoom_out.clicked.connect(lambda: self.waveform_pane.canvas.set_zoom(self.waveform_pane.canvas.zoom - 0.5))
        btn_zoom_fit = QPushButton("Fit")
        btn_zoom_fit.setFixedSize(28, 24)
        btn_zoom_fit.clicked.connect(lambda: self.waveform_pane.canvas.set_zoom(1.0))
        for zb in [btn_zoom_in, btn_zoom_out, btn_zoom_fit]:
            zb.setStyleSheet("font-weight: 800; font-size: 9.5px; padding: 1px;")
            wf_head.addWidget(zb)

        wf_head.addStretch(1)

        # Horizontal L/R Level Meter in Transport Header (Exact Reference Match)
        self.horiz_meter = CompactHorizontalLevelMeter(self)
        wf_head.addWidget(self.horiz_meter)

        wfg_layout.addLayout(wf_head)

        # Waveform Canvas & Vertical L/R Meter
        self.waveform_pane = WaveformEditorPane(self)
        self.waveform_pane.seek_requested.connect(self._seek_player)
        self.waveform_pane.trim_changed.connect(self._on_waveform_trim_dragged)
        wfg_layout.addWidget(self.waveform_pane)

        r_layout.addWidget(wf_group)

        # Initialize custom IR storage
        self.convolver_ir_path: str = ""

        # Compact FL Studio Signal-Flow Chain Strip (Toggle/Click to inspect or bypass any module)
        chain_bar = QFrame()
        chain_bar.setObjectName("masterHeaderCard")
        chain_bar.setFixedHeight(28)
        cb_lay = QHBoxLayout(chain_bar)
        cb_lay.setContentsMargins(8, 2, 8, 2)
        cb_lay.setSpacing(6)

        lbl_chain = QLabel("FL Signal Flow:")
        lbl_chain.setStyleSheet("font-size: 9.5px; font-weight: 800; color: #38bdf8;")
        cb_lay.addWidget(lbl_chain)

        def _make_chain_chk(text: str, tip: str, tab_idx: int) -> QCheckBox:
            chk = QCheckBox(text)
            chk.setChecked(True)
            chk.setCursor(Qt.CursorShape.PointingHandCursor)
            chk.setToolTip(f"{tip} (Uncheck to bypass in DSP render)")
            chk.setStyleSheet("font-size: 9px; font-weight: 800;")

            def _on_chk_clicked(checked: bool, t_i=tab_idx):
                self.tabs.setCurrentIndex(t_i)

            def _on_chk_toggled(checked: bool, name=text):
                if getattr(self, "_suppress_auto_render", False):
                    return
                if hasattr(self, "btn_bypass_all") and checked and self.btn_bypass_all.isChecked():
                    self.btn_bypass_all.blockSignals(True)
                    self.btn_bypass_all.setChecked(False)
                    self.btn_bypass_all.setText("🔇 Bypass All")
                    self.btn_bypass_all.blockSignals(False)
                    self._pre_bypass_all_states = None
                if hasattr(self, "lbl_status"):
                    state = f"🔊 Enabled {name} module" if checked else f"🔇 Bypassed {name} module"
                    if getattr(self, "chk_auto_bypass_render", None) and self.chk_auto_bypass_render.isChecked() and self.current_master_path:
                        self.lbl_status.setText(f"{state} — auto-auditioning B...")
                    else:
                        self.lbl_status.setText(f"{state} (click Render B to audition)")
                self._schedule_bypass_auto_render()

            chk.clicked.connect(_on_chk_clicked)
            chk.toggled.connect(_on_chk_toggled)
            return chk

        self.chk_mod_eq = _make_chain_chk("PEQ2", "7-Band FL Parametric EQ 2", 1)
        self.chk_mod_deai = _make_chain_chk("De-AI", "Surgical Suno Resonance & Comb Suppressor", 2)
        self.chk_mod_human_vocal = _make_chain_chk("Human Vox", "Deep U47/LA-2A Human Vocal Chain + Side Pocket Duck", 2)
        self.chk_mod_maximus = _make_chain_chk("Maximus 3B", "FL Maximus 3-Band Multiband Dynamics", 2)
        self.chk_mod_trans = _make_chain_chk("Transient", "All-Plugins Transient Attack/Sustain", 4)
        self.chk_mod_stereo = _make_chain_chk("Stereo/IR", "Mid-Side Shaper & Fruity Convolver", 3)
        self.chk_mod_limiter = _make_chain_chk("Limiter 4x", "Fruity 4x Lookahead Brickwall Limiter", 4)
        self.chain_module_chks = [
            self.chk_mod_eq, self.chk_mod_deai, self.chk_mod_human_vocal,
            self.chk_mod_maximus, self.chk_mod_trans, self.chk_mod_stereo, self.chk_mod_limiter
        ]

        for idx_m, m_chk in enumerate(self.chain_module_chks):
            if idx_m > 0:
                arr = QLabel("›")
                arr.setStyleSheet("font-size: 11px; font-weight: 900; color: #64748b;")
                cb_lay.addWidget(arr)
            cb_lay.addWidget(m_chk)
        cb_lay.addStretch(1)

        self.chk_auto_bypass_render = QCheckBox("Live Auto-Audition")
        self.chk_auto_bypass_render.setChecked(True)
        self.chk_auto_bypass_render.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_bypass_render.setToolTip(
            "When checked, toggling any Signal Flow bypass module automatically re-renders B for instant comparison"
        )
        self.chk_auto_bypass_render.setStyleSheet("font-size: 8.5px; font-weight: 700;")
        cb_lay.addWidget(self.chk_auto_bypass_render)

        self.btn_bypass_all = QPushButton("🔇 Bypass All")
        self.btn_bypass_all.setCheckable(True)
        self.btn_bypass_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bypass_all.setFixedHeight(20)
        self.btn_bypass_all.setToolTip(
            "Toggle Master Rack Bypass: disables all 7 DSP modules (preserving your prior module states) for instant raw vs mastered audition"
        )
        self.btn_bypass_all.setStyleSheet(
            "font-size: 8.5px; font-weight: 800; padding: 1px 7px; border-radius: 4px;"
        )
        self.btn_bypass_all.toggled.connect(self._on_bypass_all_toggled)
        cb_lay.addWidget(self.btn_bypass_all)

        r_layout.addWidget(chain_bar)

        # ── 6-Tab Pro Mastering & Distribution DSP Rack ──
        self.tabs = QTabWidget()
        self.tabs.setObjectName("masterRackTabs")

        self.tabs.addTab(self._create_analysis_tab(), "1. AI Analysis && Title")
        self.tabs.addTab(self._create_eq_tab(), "2. EQ 2 (FL Style)")
        self.tabs.addTab(self._create_deai_tab(), "3. Maximus && De-AI")
        self.tabs.addTab(self._create_stereo_tab(), "4. Stereo, IR && Trim")
        self.tabs.addTab(self._create_limiter_tab(), "5. Limiter, Trans && Exp")
        self.tabs.addTab(self._create_distribution_tab(), "6. Distro (All 25)")

        r_layout.addWidget(self.tabs, stretch=1)
        self.main_splitter.addWidget(right_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)

        root.addWidget(self.main_splitter, stretch=1)

        # ── 3. Bottom Full-Width Status Footer ──
        status_footer = QFrame()
        status_footer.setObjectName("masterStatusFooter")
        status_footer.setFixedHeight(26)
        sf_layout = QHBoxLayout(status_footer)
        sf_layout.setContentsMargins(8, 2, 8, 2)
        sf_layout.setSpacing(8)

        self.lbl_status = QLabel("AI Analysis & Auto-Mastering complete!")
        self.lbl_status.setStyleSheet("font-size: 10px; font-weight: 700;")
        sf_layout.addWidget(self.lbl_status, stretch=1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(155)
        self.progress_bar.setFixedHeight(16)
        self.progress_bar.setValue(100)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: 1px solid #3b82f6; border-radius: 3px; text-align: center; font-size: 9px; font-weight: 800; } "
            "QProgressBar::chunk { background-color: #2563eb; }"
        )
        sf_layout.addWidget(self.progress_bar)

        ok_ff = AudioMasteringEngine.is_ffmpeg_available()
        self.lbl_ffmpeg_badge = QLabel("FFmpeg: OK" if ok_ff else "FFmpeg: Built-in WAV")
        self.lbl_ffmpeg_badge.setStyleSheet(
            "background: rgba(22, 163, 74, 0.16); color: #16a34a; border: 1px solid rgba(22, 163, 74, 0.4); "
            "border-radius: 3px; font-size: 9.5px; font-weight: 800; padding: 1px 7px;"
        )
        sf_layout.addWidget(self.lbl_ffmpeg_badge)

        self.lbl_q_count = QLabel("Tracks: 0")
        self.lbl_q_count.setStyleSheet(
            "background: rgba(22, 163, 74, 0.16); color: #16a34a; border: 1px solid rgba(22, 163, 74, 0.4); "
            "border-radius: 3px; font-size: 9.5px; font-weight: 800; padding: 1px 7px;"
        )
        sf_layout.addWidget(self.lbl_q_count)

        root.addWidget(status_footer)

    # ── Top 4-Tab Ribbon Builders ──

    def _make_badge_tool_button(self, badge_txt: str, badge_bg: str, label_txt: str, slot_fn) -> RibbonTileButton:
        btn = RibbonTileButton(badge_txt, badge_bg, label_txt, self)
        btn.clicked.connect(slot_fn)
        return btn

    def _create_ribbon_auto_studio(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 2, 10, 2)
        lay.setSpacing(8)

        self.btn_ribbon_add = self._make_badge_tool_button("+", "#2563eb", "Add Audio", self._browse_audio_file)
        self.btn_ribbon_folder = self._make_badge_tool_button("F+", "#0284c7", "Add Folder", self._browse_audio_folder)
        self.btn_ribbon_auto_all = self._make_badge_tool_button("AI", "#16a34a", "1-Click Auto All", self._start_1click_auto_all)
        self.btn_ribbon_analyze = self._make_badge_tool_button("AN", "#9333ea", "AI Analyze", self._analyze_current_track)
        self.btn_ribbon_title = self._make_badge_tool_button("T", "#d97706", "Auto Title AI", self._generate_ai_titles)
        self.btn_ribbon_trim = self._make_badge_tool_button("TR", "#0891b2", "Auto Trim", self._auto_trim_current)
        self.btn_ribbon_export = self._make_badge_tool_button("EX", "#059669", "Export Master", self._render_master_b)
        self.btn_ribbon_out_dir = self._make_badge_tool_button("OD", "#334155", "Output Folder", self._open_output_folder)
        self.btn_ribbon_human_voice = self._make_badge_tool_button("🎤", "#ec4899", "Human Voice", lambda: (self.tabs.setCurrentIndex(2), self._apply_human_voice_preset(0)))
        self.btn_ribbon_distro = self._make_badge_tool_button("🌍", "#0f766e", "25-Distro Pack", lambda: self.tabs.setCurrentIndex(5))

        self.ribbon_tile_buttons = [
            self.btn_ribbon_add, self.btn_ribbon_folder, self.btn_ribbon_auto_all,
            self.btn_ribbon_analyze, self.btn_ribbon_title, self.btn_ribbon_trim,
            self.btn_ribbon_export, self.btn_ribbon_out_dir, self.btn_ribbon_human_voice,
            self.btn_ribbon_distro
        ]
        for b in self.ribbon_tile_buttons:
            lay.addWidget(b)
        lay.addStretch(1)
        return w

    def _create_ribbon_pro_daw(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(10)

        lay.addWidget(QLabel("FL Edition Chain:"))
        self.combo_daw_chain_preset = QComboBox()
        self.combo_daw_chain_preset.addItems(list(FL_EDITION_PROFILES.keys()))
        self.combo_daw_chain_preset.currentIndexChanged.connect(self._on_daw_chain_preset_changed)
        lay.addWidget(self.combo_daw_chain_preset)

        lay.addWidget(QLabel("Mix / Vocal Focus:"))
        self.combo_vocal_focus = QComboBox()
        self.combo_vocal_focus.addItems([
            "Full Mix (Standard)",
            "Vocal Boost (+2.5 dB Lead Presence)",
            "Instrumental Focus (Karaoke Vocal Cut)",
        ])
        lay.addWidget(self.combo_vocal_focus)

        self.chk_loudness_match_ab = QCheckBox("Loudness-Matched A/B")
        self.chk_loudness_match_ab.setToolTip("Match perceived playback volume between A and B to audition pure tonal & EQ improvements")
        self.chk_loudness_match_ab.toggled.connect(self._on_loudness_match_toggled)
        lay.addWidget(self.chk_loudness_match_ab)

        btn_reset_dsp = QPushButton("🔄 Reset DSP Rack")
        btn_reset_dsp.clicked.connect(self._reset_all_dsp_controls)
        lay.addWidget(btn_reset_dsp)

        lay.addStretch(1)
        return w

    def _create_ribbon_ai_local(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(10)

        lay.addWidget(QLabel("Intelligence Engine:"))
        self.combo_ai_engine_mode = QComboBox()
        self.combo_ai_engine_mode.addItems([
            "Local Studio AI (Offline 64-bit DSP + Spectral Intelligence)",
            "Hybrid Local DSP + Gemini Pro Mastering Critic",
        ])
        self.combo_ai_engine_mode.currentTextChanged.connect(
            lambda txt: self.lbl_ai_engine_pill.setText("AI: Hybrid Gemini + DSP" if "Gemini" in txt else "AI: Built-in Local AI")
        )
        lay.addWidget(self.combo_ai_engine_mode)

        self.chk_auto_analyze_import = QCheckBox("Auto-Analyze on Track Import")
        self.chk_auto_analyze_import.setChecked(True)
        lay.addWidget(self.chk_auto_analyze_import)

        btn_pull_lyrics = QPushButton("📥 Pull Lyrics / Theme from Studio Editor")
        btn_pull_lyrics.setToolTip("Import active song lyrics and genre from Lyric Editor to guide Auto Title AI")
        btn_pull_lyrics.clicked.connect(self._pull_theme_from_studio_editor)
        lay.addWidget(btn_pull_lyrics)

        btn_send_ed = QPushButton("🎧 Send Master to Lyric Editor Stem Player")
        btn_send_ed.clicked.connect(self._send_to_lyric_editor)
        lay.addWidget(btn_send_ed)

        lay.addStretch(1)
        return w

    def _create_ribbon_batch_help(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(10)

        lay.addWidget(QLabel("Export File Naming:"))
        self.combo_naming_pattern = QComboBox()
        self.combo_naming_pattern.addItems([
            "{Title}_Mastered_Pro",
            "{Title} [{BPM}BPM {Key}]",
            "{Index}_{Title}_Master",
            "{Title}",
        ])
        lay.addWidget(self.combo_naming_pattern)

        self.chk_album_consistency = QCheckBox("Lock Album Loudness Consistency")
        self.chk_album_consistency.setChecked(True)
        self.chk_album_consistency.setToolTip(
            "Checked: Locks every track to the uniform album LUFS target.\n"
            "Unchecked: Adapts loudness dynamically per track (+4 dB gentle lift capped at target LUFS) to preserve quiet ballad dynamics."
        )
        self.chk_album_consistency.toggled.connect(
            lambda on: self.lbl_status.setText(
                "🔒 Album Loudness Consistency Locked (uniform target LUFS)"
                if on else "🔓 Dynamic Per-Track Loudness Adaptation enabled"
            )
        )
        lay.addWidget(self.chk_album_consistency)

        btn_export_report = QPushButton("📊 Export Mastering Quality Report (.csv)")
        btn_export_report.clicked.connect(self._export_batch_quality_report)
        lay.addWidget(btn_export_report)

        btn_suno_bridge = QPushButton("🌐 Open Suno Browser")
        btn_suno_bridge.clicked.connect(self.switch_to_suno_requested.emit)
        lay.addWidget(btn_suno_bridge)

        lay.addStretch(1)
        return w

    # ── Tab 1: AI Analysis & Title (100% Clone of Reference Layout + Deep Controls) ──

    def _create_analysis_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        # Top Row: 6 Metric Stat Cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(6)

        self.card_score = self._create_stat_card("Studio Score", "68 -> 91/100", "#16a34a")
        self.card_lufs = self._create_stat_card("Loudness (LUFS)", "-13.6 -> -13.0", "#2563eb")
        self.card_tp = self._create_stat_card("True Peak", "-0.2 dBTP", "#0284c7")
        self.card_bpm = self._create_stat_card("BPM / Key", "128 BPM | C# Major", "#7c3aed")
        self.card_artifact = self._create_stat_card("Suno Artifact Idx", "30 / 100", "#d97706")
        self.card_silence = self._create_stat_card("Silence Head / Tail", "0.12s / 0.00s", "#0d9488")

        for c in [self.card_score, self.card_lufs, self.card_tp, self.card_bpm, self.card_artifact, self.card_silence]:
            cards_row.addWidget(c, stretch=1)

        layout.addLayout(cards_row)

        # Middle Split: Left Column (Issues + Critique) | Right Column (Auto Title AI + Heard Lyrics/Theme)
        mid_split = QHBoxLayout()
        mid_split.setSpacing(8)

        # Left Column
        left_col = QVBoxLayout()
        left_col.setSpacing(6)

        issues_group = QGroupBox("Detected Suno Artifacts && Mix Issues")
        issues_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        ig_lay = QVBoxLayout(issues_group)
        ig_lay.setContentsMargins(6, 6, 6, 4)
        self.txt_issues = QTextEdit()
        self.txt_issues.setReadOnly(True)
        self.txt_issues.setFixedHeight(62)
        self.txt_issues.setStyleSheet("font-size: 9px; font-weight: 700; color: #d97706;")
        self.txt_issues.setText(
            "[!] Inter-Sample Clipping / Hot Peaks (-0.2 dBTP, 0 clipped samples) --> Apply 4x True-Peak Brickwall Limiter\n"
            "[*] Muddy / Boxy Low-Mid Buildup 200-500Hz (Index 46/100) --> Surgical Parametric EQ cut around 250Hz & 500Hz"
        )
        ig_lay.addWidget(self.txt_issues)
        left_col.addWidget(issues_group)

        crit_group = QGroupBox("AI Mastering Engineer Critique")
        crit_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        cg_lay = QVBoxLayout(crit_group)
        cg_lay.setContentsMargins(6, 6, 6, 5)
        cg_lay.setSpacing(4)

        self.txt_critique = QTextEdit()
        self.txt_critique.setReadOnly(True)
        self.txt_critique.setStyleSheet("font-size: 9px;")
        self.txt_critique.setText(
            "[Local Studio AI (Offline DSP + Music Intelligence)]\n"
            "• Track Profile: EDM / Dance Pop | 128 BPM | Key of C# Major | Mood: Vibrant, Euphoric & High-Energy.\n"
            "• Loudness & Dynamics: -13.6 LUFS (True Peak -0.2 dBTP, DR 12.2).\n"
            "• Suno Artifact Scan: Harshness 28/100 | Low-Mid Mud 46/100 | Missing >14kHz Air 18/100.\n"
            "• Fix Applied: Apply 4x True-Peak Brickwall Limiter at -1.0 dBTP ceiling.\n"
            "• Fix Applied: Surgical Parametric EQ cut around 250Hz & 500Hz + clean Multiband Mid control."
        )
        cg_lay.addWidget(self.txt_critique, stretch=1)

        act_btns = QHBoxLayout()
        act_btns.setSpacing(6)
        self.btn_analyze_now = QPushButton("🤖 AI Analyze Now")
        self.btn_analyze_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_analyze_now.setFixedHeight(30)
        self.btn_analyze_now.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; font-size: 10px; padding: 4px 12px; border-radius: 5px;"
        )
        self.btn_analyze_now.clicked.connect(self._analyze_current_track)

        self.btn_apply_fix_render = QPushButton("Apply AI Recommended Fix && Render B")
        self.btn_apply_fix_render.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_fix_render.setFixedHeight(30)
        self.btn_apply_fix_render.setStyleSheet(
            "background: #16a34a; color: #ffffff; font-weight: 900; font-size: 10.5px; padding: 4px 14px; border-radius: 5px;"
        )
        self.btn_apply_fix_render.clicked.connect(self._render_master_b)

        act_btns.addWidget(self.btn_analyze_now)
        act_btns.addWidget(self.btn_apply_fix_render, stretch=1)
        cg_lay.addLayout(act_btns)

        left_col.addWidget(crit_group, stretch=1)
        mid_split.addLayout(left_col, stretch=3)

        # Right Column: Auto Title AI (Meaningful Song Title Generator)
        title_group = QGroupBox("Auto Title AI (Meaningful Song Title Generator)")
        title_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        tg_lay = QVBoxLayout(title_group)
        tg_lay.setContentsMargins(8, 8, 8, 6)
        tg_lay.setSpacing(5)

        active_row = QHBoxLayout()
        active_row.setSpacing(5)
        lbl_act = QLabel("Active Title:")
        lbl_act.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        active_row.addWidget(lbl_act)

        self.txt_active_title = QLineEdit("Skyline Fever")
        self.txt_active_title.setStyleSheet("font-size: 10px; font-weight: 700;")
        active_row.addWidget(self.txt_active_title, stretch=1)

        self.btn_apply_title = QPushButton("Apply Selected Title")
        self.btn_apply_title.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_title.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; font-size: 9.5px; padding: 5px 10px; border-radius: 5px;"
        )
        self.btn_apply_title.clicked.connect(self._apply_active_title_to_track)
        active_row.addWidget(self.btn_apply_title)
        tg_lay.addLayout(active_row)

        self.lbl_title_craft_desc = QLabel(
            "Crafted from musical key (C# Major), tempo (128 BPM), and vibrant, euphoric & high-energy atmosphere."
        )
        self.lbl_title_craft_desc.setWordWrap(True)
        self.lbl_title_craft_desc.setStyleSheet("font-size: 9px; color: #64748b; font-weight: 600;")
        tg_lay.addWidget(self.lbl_title_craft_desc)

        # 5-Item Visible Clickable ListWidget (All 5 titles visible at once with zero scrollbar!)
        self.list_ai_titles = QListWidget()
        self.list_ai_titles.setFixedHeight(102)
        self.list_ai_titles.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_ai_titles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_ai_titles.setSpacing(0)
        self.list_ai_titles.setStyleSheet(
            "QListWidget { font-size: 9.5px; font-weight: 600; padding: 2px; } "
            "QListWidget::item { height: 18px; padding: 0px 4px; margin: 0px; }"
        )
        default_titles = [
            "★ [Best AI Pick] Skyline Fever",
            "2. Electric Paradise",
            "3. Midnight Dancefloor Fire",
            "4. Limitless Rhythm",
            "5. Neon Euphoria (Club Anthem)",
        ]
        for idx, t_str in enumerate(default_titles):
            item = QListWidgetItem(t_str)
            if idx == 0:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.list_ai_titles.addItem(item)
        self.list_ai_titles.setCurrentRow(0)
        self.list_ai_titles.currentTextChanged.connect(self._on_list_title_clicked)
        self.list_ai_titles.itemDoubleClicked.connect(lambda _: self._apply_active_title_to_track())
        tg_lay.addWidget(self.list_ai_titles)

        # Hidden combo_ai_titles synced for backward compatibility
        self.combo_ai_titles = QComboBox()
        self.combo_ai_titles.addItems(default_titles)
        self.combo_ai_titles.hide()

        lbl_heard = QLabel("Heard Lyrics / Musical Theme:")
        lbl_heard.setStyleSheet("font-size: 9.5px; font-weight: 700;")
        tg_lay.addWidget(lbl_heard)

        self.txt_musical_theme = QTextEdit()
        self.txt_musical_theme.setFixedHeight(34)
        self.txt_musical_theme.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.txt_musical_theme.setStyleSheet("font-size: 9px;")
        self.txt_musical_theme.setText("Genre: EDM / Dance Pop | Mood: Vibrant, Euphoric & High-Energy")
        tg_lay.addWidget(self.txt_musical_theme)

        mid_split.addWidget(title_group, stretch=2)
        layout.addLayout(mid_split, stretch=1)
        return widget

    def _create_stat_card(self, title: str, val: str, color_hex: str) -> QFrame:
        card = QFrame()
        card.setObjectName("masterStatCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(8, 5, 8, 5)
        c_layout.setSpacing(2)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("statTitleLabel")
        lbl_t.setStyleSheet("font-size: 9px; font-weight: 700; color: #64748b;")

        lbl_v = QLabel(val)
        lbl_v.setObjectName("valLabel")
        lbl_v.setStyleSheet(f"font-size: 12px; font-weight: 900; color: {color_hex};")

        c_layout.addWidget(lbl_t)
        c_layout.addWidget(lbl_v)
        return card

    # ── Tab 2: EQ 2 (FL Style) with Interactive Frequency Response Curve + 7 Sliders ──

    def _create_eq_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        lbl_eq_title = QLabel("FL Studio Parametric EQ 2 — 7-Band Curve & Live Spectrum")
        lbl_eq_title.setStyleSheet("font-size: 10px; font-weight: 800; color: #0284c7;")
        top_row.addWidget(lbl_eq_title)
        top_row.addStretch()

        top_row.addWidget(QLabel("Mode:"))
        self.combo_eq_mode = QComboBox()
        self.combo_eq_mode.addItems([
            "Stereo (L+R)",
            "Dual M/S (Vocal M + Wide S)",
            "Mid Only (Vocal)",
            "Side Only (Width)",
        ])
        self.combo_eq_mode.currentTextChanged.connect(self._update_eq_badges)
        top_row.addWidget(self.combo_eq_mode)

        self.chk_linear_phase_eq = QCheckBox("Lin-Phase")
        self.chk_linear_phase_eq.setToolTip("Zero-phase mastering EQ (prevents sub-bass phase smear; uncheck for punchy minimum-phase)")
        self.chk_linear_phase_eq.toggled.connect(self._update_eq_badges)
        top_row.addWidget(self.chk_linear_phase_eq)

        self.chk_eq_hq = QCheckBox("HQ 2x")
        self.chk_eq_hq.setToolTip("PEQ2 2x Oversampling: eliminates Nyquist filter cramping on 12kHz air boosts")
        self.chk_eq_hq.toggled.connect(self._update_eq_badges)
        top_row.addWidget(self.chk_eq_hq)

        top_row.addWidget(QLabel("Preset:"))
        self.combo_eq_preset = QComboBox()
        self.combo_eq_preset.addItems([
            "Suno AI De-Box & Air (Default)",
            "Vocal Forward & Presence",
            "Warm Vintage Analog",
            "EDM / Club Sub & Sparkle",
            "Flat Reset (0.0 dB)",
        ])
        self.combo_eq_preset.currentIndexChanged.connect(self._on_eq_preset_changed)
        top_row.addWidget(self.combo_eq_preset)

        self.btn_eq_match_ref = QPushButton("🎯 Match Reference")
        self.btn_eq_match_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eq_match_ref.setToolTip("Load a commercial reference song (.mp3/.wav) and auto-match the 7-Band EQ curve & LUFS target")
        self.btn_eq_match_ref.setStyleSheet("background: #7c3aed; color: #ffffff; font-weight: 800; font-size: 9.5px; padding: 3px 8px; border-radius: 4px;")
        self.btn_eq_match_ref.clicked.connect(self._match_reference_track)
        top_row.addWidget(self.btn_eq_match_ref)

        btn_eq_render = QPushButton("⚡ Apply EQ && Render B")
        btn_eq_render.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_eq_render.setStyleSheet("background: #16a34a; color: #ffffff; font-weight: 800; font-size: 9.5px; padding: 3px 9px; border-radius: 4px;")
        btn_eq_render.clicked.connect(self._render_master_b)
        top_row.addWidget(btn_eq_render)
        layout.addLayout(top_row)

        # Interactive FL Parametric EQ 2 Curve Visualizer
        self.eq_curve_widget = FLParametricEQWidget(self)
        self.eq_curve_widget.band_gain_changed.connect(self._on_eq_curve_node_dragged)
        self.eq_curve_widget.band_moved.connect(self._on_eq_curve_node_moved)
        layout.addWidget(self.eq_curve_widget, stretch=1)

        # 7 Band Sliders Row
        sliders_row = QHBoxLayout()
        sliders_row.setSpacing(8)

        self.slider_sub = self._create_eq_slider(0, "1. Sub Cut", "30 Hz", 0, "#ef4444")
        self.slider_low = self._create_eq_slider(1, "2. Bass", "90 Hz", 1, "#f97316")
        self.slider_mud = self._create_eq_slider(2, "3. De-Mud", "250 Hz", -2, "#eab308")
        self.slider_box = self._create_eq_slider(3, "4. De-Box", "480 Hz", -2, "#22c55e")
        self.slider_mid = self._create_eq_slider(4, "5. Vocal", "1.8 kHz", 1, "#06b6d4")
        self.slider_pres = self._create_eq_slider(5, "6. Presence", "4.5 kHz", 1, "#3b82f6")
        self.slider_air = self._create_eq_slider(6, "7. Air", "12 kHz", 2, "#a855f7")

        self.eq_slider_cols = [
            self.slider_sub, self.slider_low, self.slider_mud,
            self.slider_box, self.slider_mid, self.slider_pres, self.slider_air
        ]
        for s in self.eq_slider_cols:
            sliders_row.addLayout(s)

        layout.addLayout(sliders_row)
        self._sync_eq_sliders_to_curve()
        return widget

    def _create_eq_slider(self, band_idx: int, label: str, freq: str, default_val: int, color_hex: str) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(2)

        lbl_l = QLabel(label)
        lbl_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_l.setStyleSheet(f"font-size: 9.5px; font-weight: 800; color: {color_hex};")

        lbl_f = QLabel(freq)
        lbl_f.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_f.setStyleSheet("font-size: 8.5px; color: #64748b;")

        slider = QSlider(Qt.Orientation.Vertical)
        slider.setRange(-12, 12)
        slider.setValue(default_val)
        slider.setFixedHeight(64)

        lbl_val = QLabel(f"{default_val:+} dB")
        lbl_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_val.setStyleSheet("font-size: 9px; font-weight: 800;")

        def _on_val(v: int):
            lbl_val.setText(f"{v:+} dB")
            self._sync_eq_sliders_to_curve()

        slider.valueChanged.connect(_on_val)

        col.addWidget(lbl_l)
        col.addWidget(lbl_f)
        col.addWidget(slider, alignment=Qt.AlignmentFlag.AlignCenter)
        col.addWidget(lbl_val)
        col.freq_label = lbl_f
        col.slider_widget = slider
        col.val_label = lbl_val
        return col

    def _sync_eq_sliders_to_curve(self):
        if not hasattr(self, "eq_curve_widget") or not hasattr(self, "eq_slider_cols"):
            return
        gains = [float(c.slider_widget.value()) for c in self.eq_slider_cols]
        self.eq_curve_widget.set_band_gains(gains)

    def _on_eq_curve_node_dragged(self, band_idx: int, new_gain_db: float):
        if 0 <= band_idx < len(self.eq_slider_cols):
            sw = self.eq_slider_cols[band_idx].slider_widget
            sw.blockSignals(True)
            sw.setValue(int(round(new_gain_db)))
            sw.blockSignals(False)
            self.eq_slider_cols[band_idx].val_label.setText(f"{int(round(new_gain_db)):+} dB")

    def _on_eq_curve_node_moved(self, band_idx: int, new_freq_hz: float, _new_gain_db: float):
        if 0 <= band_idx < len(self.eq_slider_cols):
            f_txt = f"{new_freq_hz / 1000.0:.1f} kHz" if new_freq_hz >= 1000.0 else f"{int(round(new_freq_hz))} Hz"
            if hasattr(self.eq_slider_cols[band_idx], "freq_label"):
                self.eq_slider_cols[band_idx].freq_label.setText(f_txt)

    def _on_eq_preset_changed(self, idx: int):
        presets = [
            (0, 1, -2, -2, 1, 1, 2),   # Suno AI De-Box & Air
            (0, 0, -3, -2, 2, 2, 2),   # Vocal Forward & Presence
            (0, 2, -1, -1, 1, 0, 1),   # Warm Vintage Analog
            (1, 3, -2, -1, 0, 2, 3),   # EDM / Club Sub & Sparkle
            (0, 0, 0, 0, 0, 0, 0),     # Flat Reset
        ]
        if 0 <= idx < len(presets):
            p = presets[idx]
            for i, val in enumerate(p):
                self.eq_slider_cols[i].slider_widget.setValue(val)
            self._sync_eq_sliders_to_curve()

    # ── Tab 3: Multiband & De-AI ──

    def _create_deai_tab(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(12)

        # Left Group: Surgical Suno De-AI Processors
        g_deai = QGroupBox("Suno AI Artifact && Resonance Suppressors")
        g_deai.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_deai = QGridLayout(g_deai)
        l_deai.setContentsMargins(8, 10, 8, 8)
        l_deai.setVerticalSpacing(8)

        l_deai.addWidget(QLabel("De-Harsh (6.5k-9.5k Hz):"), 0, 0)
        self.slider_deharsh = QSlider(Qt.Orientation.Horizontal)
        self.slider_deharsh.setRange(0, 100)
        self.slider_deharsh.setValue(70)
        self.lbl_deharsh_val = QLabel("70%")
        self.slider_deharsh.valueChanged.connect(lambda v: self.lbl_deharsh_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_deharsh, 0, 1)
        l_deai.addWidget(self.lbl_deharsh_val, 0, 2)

        l_deai.addWidget(QLabel("De-Box Mud (220-480 Hz):"), 1, 0)
        self.slider_debox = QSlider(Qt.Orientation.Horizontal)
        self.slider_debox.setRange(0, 100)
        self.slider_debox.setValue(80)
        self.lbl_debox_val = QLabel("80%")
        self.slider_debox.valueChanged.connect(lambda v: self.lbl_debox_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_debox, 1, 1)
        l_deai.addWidget(self.lbl_debox_val, 1, 2)

        l_deai.addWidget(QLabel("Phase & MP3 Smear:"), 2, 0)
        self.slider_dephase = QSlider(Qt.Orientation.Horizontal)
        self.slider_dephase.setRange(0, 100)
        self.slider_dephase.setValue(50)
        self.lbl_dephase_val = QLabel("50%")
        self.slider_dephase.valueChanged.connect(lambda v: self.lbl_dephase_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_dephase, 2, 1)
        l_deai.addWidget(self.lbl_dephase_val, 2, 2)

        l_deai.addWidget(QLabel("Air Exciter (>14kHz Air):"), 3, 0)
        self.slider_exciter = QSlider(Qt.Orientation.Horizontal)
        self.slider_exciter.setRange(0, 100)
        self.slider_exciter.setValue(35)
        self.lbl_exciter_val = QLabel("35%")
        self.slider_exciter.valueChanged.connect(lambda v: self.lbl_exciter_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_exciter, 3, 1)
        l_deai.addWidget(self.lbl_exciter_val, 3, 2)

        l_deai.addWidget(QLabel("Vocal De-Esser (5.8kHz):"), 4, 0)
        self.slider_deesser = QSlider(Qt.Orientation.Horizontal)
        self.slider_deesser.setRange(0, 100)
        self.slider_deesser.setValue(55)
        self.lbl_deesser_val = QLabel("55%")
        self.slider_deesser.valueChanged.connect(lambda v: self.lbl_deesser_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_deesser, 4, 1)
        l_deai.addWidget(self.lbl_deesser_val, 4, 2)

        l_deai.addWidget(QLabel("FL Soundgoodizer:"), 5, 0)
        sg_row = QHBoxLayout()
        sg_row.setSpacing(4)
        self.combo_soundgoodizer_mode = QComboBox()
        self.combo_soundgoodizer_mode.addItems(["A (Pop Bright)", "B (Warm Punch)", "C (Club Slam)", "D (Vocal Air)"])
        self.combo_soundgoodizer_mode.setFixedWidth(96)
        self.slider_soundgoodizer = QSlider(Qt.Orientation.Horizontal)
        self.slider_soundgoodizer.setRange(0, 100)
        self.slider_soundgoodizer.setValue(22)
        self.slider_soundgoodizer.setToolTip("FL Studio Soundgoodizer A/B/C/D Maximus Parallel Enhancer %")
        self.lbl_soundgoodizer_val = QLabel("22%")
        self.slider_soundgoodizer.valueChanged.connect(lambda v: self.lbl_soundgoodizer_val.setText(f"{v}%"))
        sg_row.addWidget(self.combo_soundgoodizer_mode)
        sg_row.addWidget(self.slider_soundgoodizer, stretch=1)
        l_deai.addLayout(sg_row, 5, 1)
        l_deai.addWidget(self.lbl_soundgoodizer_val, 5, 2)

        layout.addWidget(g_deai, stretch=1)

        # Right Group: FL Studio Maximus 3-Band Dynamics & Human Voice Naturalizer
        g_mb = QGroupBox("FL Studio Maximus 3-Band Dynamics && Human Voice (U87)")
        g_mb.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_mb = QGridLayout(g_mb)
        l_mb.setContentsMargins(8, 10, 8, 8)
        l_mb.setVerticalSpacing(4)

        # Interactive 4-Panel FL Maximus Transfer & GR Visualizer
        self.maximus_widget = MaximusDynamicsWidget(self)
        self.maximus_widget.band_solo_requested.connect(self._on_maximus_solo_clicked)
        l_mb.addWidget(self.maximus_widget, 0, 0, 1, 3)

        l_mb.addWidget(QLabel("Human Voice Preset:"), 1, 0)
        self.combo_human_voice_preset = QComboBox()
        self.combo_human_voice_preset.addItems([
            "Deep Studio U47 + LA-2A Human Voice",
            "Neumann U87 Warm Pop Vocal",
            "Crystal K-Pop / EDM Lead Vocal",
            "Khmer Soulful Acoustic Human",
            "Clean Studio Natural (Subtle)",
        ])
        self.combo_human_voice_preset.currentIndexChanged.connect(self._apply_human_voice_preset)
        l_mb.addWidget(self.combo_human_voice_preset, 1, 1, 1, 2)

        l_mb.addWidget(QLabel("Voice Body / Clean / Tube:"), 2, 0)
        hv_mini = QHBoxLayout()
        hv_mini.setSpacing(6)
        self.slider_human_warmth = QSlider(Qt.Orientation.Horizontal)
        self.slider_human_warmth.setRange(0, 100)
        self.slider_human_warmth.setValue(65)
        self.lbl_human_warmth = QLabel("65%")
        self.slider_human_warmth.valueChanged.connect(lambda v: self.lbl_human_warmth.setText(f"{v}%"))
        self.slider_human_demetal = QSlider(Qt.Orientation.Horizontal)
        self.slider_human_demetal.setRange(0, 100)
        self.slider_human_demetal.setValue(75)
        self.lbl_human_demetal = QLabel("75%")
        self.slider_human_demetal.valueChanged.connect(lambda v: self.lbl_human_demetal.setText(f"{v}%"))
        self.slider_tube_mic = QSlider(Qt.Orientation.Horizontal)
        self.slider_tube_mic.setRange(0, 100)
        self.slider_tube_mic.setValue(40)
        self.lbl_tube_mic = QLabel("40%")
        self.slider_tube_mic.valueChanged.connect(lambda v: self.lbl_tube_mic.setText(f"{v}%"))
        hv_mini.addWidget(QLabel("Body"))
        hv_mini.addWidget(self.slider_human_warmth)
        hv_mini.addWidget(QLabel("Clean"))
        hv_mini.addWidget(self.slider_human_demetal)
        hv_mini.addWidget(QLabel("Tube"))
        hv_mini.addWidget(self.slider_tube_mic)
        l_mb.addLayout(hv_mini, 2, 1, 1, 2)

        l_mb.addWidget(QLabel("Maximus Thresh / Sat:"), 3, 0)
        mx_row = QHBoxLayout()
        mx_row.setSpacing(5)
        self.spin_max_low_th = QSpinBox()
        self.spin_max_low_th.setRange(-36, -4)
        self.spin_max_low_th.setValue(-18)
        self.spin_max_low_th.setSuffix("L")
        self.spin_max_mid_th = QSpinBox()
        self.spin_max_mid_th.setRange(-36, -4)
        self.spin_max_mid_th.setValue(-16)
        self.spin_max_mid_th.setSuffix("M")
        self.spin_max_high_th = QSpinBox()
        self.spin_max_high_th.setRange(-36, -4)
        self.spin_max_high_th.setValue(-15)
        self.spin_max_high_th.setSuffix("H")
        self.slider_maximus_sat = QSlider(Qt.Orientation.Horizontal)
        self.slider_maximus_sat.setRange(0, 100)
        self.slider_maximus_sat.setMinimumWidth(58)
        self.slider_maximus_sat.setValue(25)
        self.slider_maximus_sat.setToolTip("Maximus Tape/Soft Band Saturation %")
        self.combo_maximus_solo = QComboBox()
        self.combo_maximus_solo.addItems(["Full", "LOW", "MID", "HIGH"])
        self.combo_maximus_solo.setFixedWidth(56)
        for sp in (self.spin_max_low_th, self.spin_max_mid_th, self.spin_max_high_th):
            sp.valueChanged.connect(self._sync_maximus_widget)
        self.combo_maximus_solo.currentTextChanged.connect(self._sync_maximus_widget)
        mx_row.addWidget(self.spin_max_low_th)
        mx_row.addWidget(self.spin_max_mid_th)
        mx_row.addWidget(self.spin_max_high_th)
        mx_row.addWidget(QLabel("Sat"))
        mx_row.addWidget(self.slider_maximus_sat, stretch=1)
        mx_row.addWidget(self.combo_maximus_solo)
        l_mb.addLayout(mx_row, 3, 1, 1, 2)

        l_mb.addWidget(QLabel("Band Makeup & MonoHz:"), 4, 0)
        mb_mini = QHBoxLayout()
        self.slider_mb_low = QSlider(Qt.Orientation.Horizontal)
        self.slider_mb_low.setRange(-60, 60)
        self.slider_mb_low.setValue(10)
        self.slider_mb_mid = QSlider(Qt.Orientation.Horizontal)
        self.slider_mb_mid.setRange(-60, 60)
        self.slider_mb_mid.setValue(0)
        self.slider_mb_high = QSlider(Qt.Orientation.Horizontal)
        self.slider_mb_high.setRange(-60, 60)
        self.slider_mb_high.setValue(10)
        self.slider_mono_bass = QSlider(Qt.Orientation.Horizontal)
        self.slider_mono_bass.setRange(40, 200)
        self.slider_mono_bass.setValue(120)
        self.slider_mono_bass.setToolTip("Mono Bass Cutoff Hz")
        mb_mini.addWidget(QLabel("L"))
        mb_mini.addWidget(self.slider_mb_low)
        mb_mini.addWidget(QLabel("M"))
        mb_mini.addWidget(self.slider_mb_mid)
        mb_mini.addWidget(QLabel("H"))
        mb_mini.addWidget(self.slider_mb_high)
        mb_mini.addWidget(QLabel("Mono"))
        mb_mini.addWidget(self.slider_mono_bass)
        l_mb.addLayout(mb_mini, 4, 1, 1, 2)

        l_mb.addWidget(QLabel("Maximus X-Over & Sep:"), 5, 0)
        mx2_row = QHBoxLayout()
        mx2_row.setSpacing(4)
        self.spin_max_xover_lo = QSpinBox()
        self.spin_max_xover_lo.setRange(60, 320)
        self.spin_max_xover_lo.setValue(140)
        self.spin_max_xover_lo.setSuffix("Hz")
        self.spin_max_xover_lo.setToolTip("Maximus Low/Mid Crossover Hz")
        self.spin_max_xover_hi = QSpinBox()
        self.spin_max_xover_hi.setRange(1500, 6500)
        self.spin_max_xover_hi.setSingleStep(100)
        self.spin_max_xover_hi.setValue(3500)
        self.spin_max_xover_hi.setSuffix("Hz")
        self.spin_max_xover_hi.setToolTip("Maximus Mid/High Crossover Hz")
        self.spin_max_low_sep = QSpinBox()
        self.spin_max_low_sep.setRange(-100, 100)
        self.spin_max_low_sep.setValue(-50)
        self.spin_max_low_sep.setSuffix("%L")
        self.spin_max_low_sep.setToolTip("Maximus LOW Band Stereo Separation (-100% Pure Mono to +100% Wide)")
        self.spin_max_high_sep = QSpinBox()
        self.spin_max_high_sep.setRange(-100, 100)
        self.spin_max_high_sep.setValue(20)
        self.spin_max_high_sep.setSuffix("%H")
        self.spin_max_high_sep.setToolTip("Maximus HIGH Band Stereo Separation (-100% Mono to +100% Wide Air)")
        self.slider_parallel_glue = QSlider(Qt.Orientation.Horizontal)
        self.slider_parallel_glue.setRange(0, 100)
        self.slider_parallel_glue.setValue(0)
        self.slider_parallel_glue.setMinimumWidth(48)
        self.slider_parallel_glue.setToolTip("Parallel NY Upward Compression Glue %")
        mx2_row.addWidget(self.spin_max_xover_lo)
        mx2_row.addWidget(self.spin_max_xover_hi)
        mx2_row.addWidget(self.spin_max_low_sep)
        mx2_row.addWidget(self.spin_max_high_sep)
        mx2_row.addWidget(QLabel("NY"))
        mx2_row.addWidget(self.slider_parallel_glue, stretch=1)
        l_mb.addLayout(mx2_row, 5, 1, 1, 2)

        btn_deai_render = QPushButton("⚡ Apply Maximus + Soundgoodizer + Human Vox && Render B")
        btn_deai_render.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_deai_render.setStyleSheet("background: #16a34a; color: #ffffff; font-weight: 800; font-size: 9.5px; padding: 5px 10px; border-radius: 4px;")
        btn_deai_render.clicked.connect(self._render_master_b)
        l_mb.addWidget(btn_deai_render, 6, 0, 1, 3)

        layout.addWidget(g_mb, stretch=1)
        return widget

    # ── Tab 4: Stereo, Reverb & Trim ──

    def _create_stereo_tab(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(12)

        # Left Group: Stereo Imaging, Fruity Convolver IR & Wave Candy Vectorscope
        g_st = QGroupBox("Mid-Side Imager, Fruity Convolver IR && Wave Candy")
        g_st.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_st = QGridLayout(g_st)
        l_st.setContentsMargins(8, 10, 8, 8)
        l_st.setVerticalSpacing(5)

        l_st.addWidget(QLabel("Mid-Side Stereo Width:"), 0, 0)
        self.slider_width = QSlider(Qt.Orientation.Horizontal)
        self.slider_width.setRange(50, 200)
        self.slider_width.setValue(125)
        self.lbl_width_val = QLabel("125%")
        self.slider_width.valueChanged.connect(lambda v: self.lbl_width_val.setText(f"{v}%"))
        l_st.addWidget(self.slider_width, 0, 1)
        l_st.addWidget(self.lbl_width_val, 0, 2)

        l_st.addWidget(QLabel("Convolver IR Preset:"), 1, 0)
        conv_row = QHBoxLayout()
        self.combo_convolver_preset = QComboBox()
        self.combo_convolver_preset.addItems(CONVOLVER_PRESETS)
        self.combo_convolver_preset.currentTextChanged.connect(self._on_convolver_preset_changed)
        self.btn_browse_ir = QPushButton("IR...")
        self.btn_browse_ir.setFixedWidth(40)
        self.btn_browse_ir.setToolTip("Load custom stereo .WAV Impulse Response for Fruity Convolver")
        self.btn_browse_ir.clicked.connect(self._browse_custom_ir)
        conv_row.addWidget(self.combo_convolver_preset, stretch=1)
        conv_row.addWidget(self.btn_browse_ir)
        l_st.addLayout(conv_row, 1, 1, 1, 2)

        l_st.addWidget(QLabel("Ambience / IR Wet Mix:"), 2, 0)
        self.slider_reverb = QSlider(Qt.Orientation.Horizontal)
        self.slider_reverb.setRange(0, 35)
        self.slider_reverb.setValue(8)
        self.lbl_reverb_val = QLabel("8%")
        self.slider_reverb.valueChanged.connect(lambda v: self.lbl_reverb_val.setText(f"{v}%"))
        l_st.addWidget(self.slider_reverb, 2, 1)
        l_st.addWidget(self.lbl_reverb_val, 2, 2)

        l_st.addWidget(QLabel("Analog Tape Saturation:"), 3, 0)
        self.slider_tape = QSlider(Qt.Orientation.Horizontal)
        self.slider_tape.setRange(0, 100)
        self.slider_tape.setValue(25)
        self.lbl_tape_val = QLabel("25%")
        self.slider_tape.valueChanged.connect(lambda v: self.lbl_tape_val.setText(f"{v}%"))
        l_st.addWidget(self.slider_tape, 3, 1)
        l_st.addWidget(self.lbl_tape_val, 3, 2)

        l_st.addWidget(QLabel("Vocal Pocket / Bass Wt:"), 4, 0)
        vb_row = QHBoxLayout()
        vb_row.setSpacing(6)
        self.slider_vocal_pocket = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_pocket.setRange(0, 100)
        self.slider_vocal_pocket.setValue(55)
        self.slider_vocal_pocket.setToolTip("Center-to-Side dynamic vocal pocket ducking: keeps lead voice clearly in front of dense chorus instruments")
        self.lbl_vocal_pocket_val = QLabel("55%")
        self.slider_vocal_pocket.valueChanged.connect(lambda v: self.lbl_vocal_pocket_val.setText(f"{v}%"))

        self.slider_bass_weight = QSlider(Qt.Orientation.Horizontal)
        self.slider_bass_weight.setRange(0, 100)
        self.slider_bass_weight.setValue(30)
        self.slider_bass_weight.setToolTip("Analog 45-115Hz even-harmonic console bass weight for small speakers without clouding vocals")
        self.lbl_bass_weight_val = QLabel("30%")
        self.slider_bass_weight.valueChanged.connect(lambda v: self.lbl_bass_weight_val.setText(f"{v}%"))

        vb_row.addWidget(QLabel("Pocket"))
        vb_row.addWidget(self.slider_vocal_pocket)
        vb_row.addWidget(self.lbl_vocal_pocket_val)
        vb_row.addWidget(QLabel("Bass"))
        vb_row.addWidget(self.slider_bass_weight)
        vb_row.addWidget(self.lbl_bass_weight_val)
        l_st.addLayout(vb_row, 4, 1, 1, 2)

        l_st.addWidget(QLabel("FL Stereo Shaper:"), 5, 0)
        sh_row = QHBoxLayout()
        sh_row.setSpacing(4)
        self.spin_shaper_mid_db = QDoubleSpinBox()
        self.spin_shaper_mid_db.setRange(-6.0, 6.0)
        self.spin_shaper_mid_db.setSingleStep(0.5)
        self.spin_shaper_mid_db.setValue(0.0)
        self.spin_shaper_mid_db.setSuffix("M")
        self.spin_shaper_mid_db.setToolTip("Fruity Stereo Shaper Mid Gain (dB)")
        self.spin_shaper_side_db = QDoubleSpinBox()
        self.spin_shaper_side_db.setRange(-12.0, 6.0)
        self.spin_shaper_side_db.setSingleStep(0.5)
        self.spin_shaper_side_db.setValue(0.0)
        self.spin_shaper_side_db.setSuffix("S")
        self.spin_shaper_side_db.setToolTip("Fruity Stereo Shaper Side Gain (dB)")
        self.spin_shaper_delay_ms = QDoubleSpinBox()
        self.spin_shaper_delay_ms.setRange(0.0, 25.0)
        self.spin_shaper_delay_ms.setSingleStep(1.0)
        self.spin_shaper_delay_ms.setValue(0.0)
        self.spin_shaper_delay_ms.setSuffix("ms")
        self.spin_shaper_delay_ms.setToolTip("Fruity Stereo Shaper Haas-safe Side Delay (>110Hz)")
        sh_row.addWidget(QLabel("Mid"))
        sh_row.addWidget(self.spin_shaper_mid_db)
        sh_row.addWidget(QLabel("Side"))
        sh_row.addWidget(self.spin_shaper_side_db)
        sh_row.addWidget(QLabel("Haas"))
        sh_row.addWidget(self.spin_shaper_delay_ms)
        l_st.addLayout(sh_row, 5, 1, 1, 2)

        meter_col = QVBoxLayout()
        meter_col.addWidget(QLabel("Phase & Wave Candy:"))
        self.phase_meter = StereoPhaseCorrelationMeter(self)
        meter_col.addWidget(self.phase_meter)
        meter_wrap = QHBoxLayout()
        meter_wrap.addLayout(meter_col, stretch=1)
        self.vectorscope = WaveCandyVectorscopeWidget(self)
        meter_wrap.addWidget(self.vectorscope)
        l_st.addLayout(meter_wrap, 6, 0, 1, 3)

        layout.addWidget(g_st, stretch=1)

        # Right Group: Precision Auto-Trim Silence & Fade Designer
        g_tr = QGroupBox("Precision Auto-Trim Silence && Fade Designer")
        g_tr.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_tr = QGridLayout(g_tr)
        l_tr.setContentsMargins(8, 10, 8, 8)
        l_tr.setVerticalSpacing(6)

        self.chk_trim_head = QCheckBox("Auto-Trim Head Silence")
        self.chk_trim_head.setChecked(True)
        self.chk_trim_tail = QCheckBox("Auto-Trim Tail Cutoff")
        self.chk_trim_tail.setChecked(True)
        l_tr.addWidget(self.chk_trim_head, 0, 0)
        l_tr.addWidget(self.chk_trim_tail, 0, 1)

        l_tr.addWidget(QLabel("Manual Trim IN (sec):"), 1, 0)
        self.spin_trim_in = QDoubleSpinBox()
        self.spin_trim_in.setRange(0.0, 3600.0)
        self.spin_trim_in.setDecimals(2)
        self.spin_trim_in.setValue(0.12)
        self.spin_trim_in.valueChanged.connect(lambda _: setattr(self, "_manual_trim_edited", True))
        l_tr.addWidget(self.spin_trim_in, 1, 1)

        l_tr.addWidget(QLabel("Manual Trim OUT (sec):"), 2, 0)
        self.spin_trim_out = QDoubleSpinBox()
        self.spin_trim_out.setRange(0.0, 3600.0)
        self.spin_trim_out.setDecimals(2)
        self.spin_trim_out.setValue(362.60)
        self.spin_trim_out.valueChanged.connect(lambda _: setattr(self, "_manual_trim_edited", True))
        l_tr.addWidget(self.spin_trim_out, 2, 1)

        l_tr.addWidget(QLabel("Fade-In / Fade-Out (ms):"), 3, 0)
        fade_row = QHBoxLayout()
        self.spin_fade_in = QSpinBox()
        self.spin_fade_in.setRange(0, 5000)
        self.spin_fade_in.setSuffix(" ms In")
        self.spin_fade_in.setValue(15)
        self.spin_fade_out = QSpinBox()
        self.spin_fade_out.setRange(0, 10000)
        self.spin_fade_out.setSuffix(" ms Out")
        self.spin_fade_out.setValue(40)
        fade_row.addWidget(self.spin_fade_in)
        fade_row.addWidget(self.spin_fade_out)
        l_tr.addLayout(fade_row, 3, 1)

        layout.addWidget(g_tr, stretch=1)
        return widget

    # ── Tab 5: Limiter & Export ──

    def _create_limiter_tab(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(12)

        # Left Group: 4x Lookahead Fruity Limiter + Transient Processor
        g_lim = QGroupBox("Fruity 4x Lookahead Limiter && Transient Processor")
        g_lim.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_lim = QGridLayout(g_lim)
        l_lim.setContentsMargins(8, 10, 8, 8)
        l_lim.setVerticalSpacing(5)

        self.limiter_graph = FruityLimiterGraphWidget(self)
        l_lim.addWidget(self.limiter_graph, 0, 0, 1, 2)

        l_lim.addWidget(QLabel("Platform Target:"), 1, 0)
        self.combo_target_preset = QComboBox()
        self.combo_target_preset.addItems(list(MASTERING_TARGETS.keys()))
        self.combo_target_preset.currentTextChanged.connect(self._on_target_preset_changed)
        l_lim.addWidget(self.combo_target_preset, 1, 1)

        l_lim.addWidget(QLabel("Ceiling & Envelope:"), 2, 0)
        lim_row = QHBoxLayout()
        lim_row.setSpacing(5)
        self.combo_ceiling = QComboBox()
        self.combo_ceiling.addItems([
            "-1.0 dBTP (Spotify / Apple / Suno Pro)",
            "-0.5 dBTP (Standard Streaming Master)",
            "-0.3 dBTP (Club / DJ Loud Punch)",
            "-0.1 dBTP (CD / Broadcast Max)",
        ])
        self.spin_lookahead_ms = QDoubleSpinBox()
        self.spin_lookahead_ms.setRange(0.5, 10.0)
        self.spin_lookahead_ms.setSingleStep(0.5)
        self.spin_lookahead_ms.setValue(3.0)
        self.spin_lookahead_ms.setSuffix(" ms LA")
        self.spin_release_ms = QSpinBox()
        self.spin_release_ms.setRange(15, 400)
        self.spin_release_ms.setValue(85)
        self.spin_release_ms.setSuffix(" ms Rel")
        lim_row.addWidget(self.combo_ceiling, stretch=1)
        lim_row.addWidget(self.spin_lookahead_ms)
        lim_row.addWidget(self.spin_release_ms)
        l_lim.addLayout(lim_row, 2, 1)

        l_lim.addWidget(QLabel("Transient & Clip:"), 3, 0)
        tr_row = QHBoxLayout()
        self.slider_transient_attack = QSlider(Qt.Orientation.Horizontal)
        self.slider_transient_attack.setRange(-50, 100)
        self.slider_transient_attack.setValue(15)
        self.slider_transient_attack.setToolTip("FL Transient Attack Snap (-50% soft to +100% punchy drums)")
        self.slider_transient_sustain = QSlider(Qt.Orientation.Horizontal)
        self.slider_transient_sustain.setRange(-50, 50)
        self.slider_transient_sustain.setValue(0)
        self.slider_transient_sustain.setToolTip("FL Transient Sustain (-50% tight dry to +50% lush)")
        self.slider_soft_clip = QSlider(Qt.Orientation.Horizontal)
        self.slider_soft_clip.setRange(0, 100)
        self.slider_soft_clip.setValue(25)
        self.slider_soft_clip.setToolTip("Fruity Soft Clipper Analog Saturation Punch %")
        self.spin_soft_clip_thresh_db = QDoubleSpinBox()
        self.spin_soft_clip_thresh_db.setRange(-12.0, 0.0)
        self.spin_soft_clip_thresh_db.setSingleStep(0.5)
        self.spin_soft_clip_thresh_db.setValue(-3.0)
        self.spin_soft_clip_thresh_db.setSuffix(" dB")
        self.spin_soft_clip_thresh_db.setToolTip("Fruity Soft Clipper Knee Threshold (dBFS)")
        tr_row.addWidget(QLabel("Atk"))
        tr_row.addWidget(self.slider_transient_attack)
        tr_row.addWidget(QLabel("Sus"))
        tr_row.addWidget(self.slider_transient_sustain)
        tr_row.addWidget(QLabel("Clip"))
        tr_row.addWidget(self.slider_soft_clip)
        tr_row.addWidget(self.spin_soft_clip_thresh_db)
        l_lim.addLayout(tr_row, 3, 1)

        self.chk_dither_tpdf = QCheckBox("Apply TPDF 24-bit Quantization Dithering")
        self.chk_dither_tpdf.setChecked(True)
        l_lim.addWidget(self.chk_dither_tpdf, 4, 0, 1, 2)

        layout.addWidget(g_lim, stretch=1)

        # Right Group: Direct Export & Ecosystem Bridges
        g_exp = QGroupBox("Reference Track Matcher && Studio Export Bridges")
        g_exp.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_exp = QVBoxLayout(g_exp)
        l_exp.setContentsMargins(8, 10, 8, 8)
        l_exp.setSpacing(5)

        ref_row = QHBoxLayout()
        self.btn_load_ref_track = QPushButton("🎯 Match Commercial Reference Track (.mp3/.wav)")
        self.btn_load_ref_track.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_ref_track.setStyleSheet(
            "background: #7c3aed; color: white; font-weight: 800; font-size: 9.5px; padding: 5px 8px; border-radius: 4px;"
        )
        self.btn_load_ref_track.clicked.connect(self._match_reference_track)
        ref_row.addWidget(self.btn_load_ref_track)
        l_exp.addLayout(ref_row)

        self.lbl_ref_match_status = QLabel("Reference Target: Built-in Suno Pro Curve (-13.0 LUFS / -1.0 dBTP)")
        self.lbl_ref_match_status.setStyleSheet("font-size: 9px; color: #0284c7; font-weight: 700;")
        l_exp.addWidget(self.lbl_ref_match_status)

        meta_row = QHBoxLayout()
        meta_row.addWidget(QLabel("Artist Tag:"))
        self.txt_meta_artist = QLineEdit("SMG Studio Pro")
        meta_row.addWidget(self.txt_meta_artist, stretch=1)
        l_exp.addLayout(meta_row)

        exp_row1 = QHBoxLayout()
        btn_exp_wav = QPushButton("💾 Export 24-bit Studio WAV")
        btn_exp_wav.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exp_wav.setStyleSheet(
            "background: #16a34a; color: white; font-weight: 800; font-size: 10px; padding: 7px 10px; border-radius: 5px;"
        )
        btn_exp_wav.clicked.connect(lambda: self._export_format("wav"))

        btn_exp_mp3 = QPushButton("🎵 Export 320k MP3")
        btn_exp_mp3.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exp_mp3.setStyleSheet(
            "background: #2563eb; color: white; font-weight: 800; font-size: 10px; padding: 7px 10px; border-radius: 5px;"
        )
        btn_exp_mp3.clicked.connect(lambda: self._export_format("mp3"))

        exp_row1.addWidget(btn_exp_wav)
        exp_row1.addWidget(btn_exp_mp3)
        l_exp.addLayout(exp_row1)

        self.btn_exp_inst_wav = QPushButton("🎤 Export 24-bit Instrumental Backing WAV (For Human Vocal Recording)")
        self.btn_exp_inst_wav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exp_inst_wav.setToolTip(
            "Export a 24-bit Stereo Instrumental Backing WAV (center vocal reduced) so you can record live human vocals in your DAW"
        )
        self.btn_exp_inst_wav.setStyleSheet(
            "background: #7c3aed; color: white; font-weight: 800; font-size: 9.5px; padding: 6px 10px; border-radius: 5px;"
        )
        self.btn_exp_inst_wav.clicked.connect(self._export_instrumental_backing_wav)
        l_exp.addWidget(self.btn_exp_inst_wav)

        # Hybrid Live Human Vocal Recording & Overlay Mixdown Strip
        vox_row1 = QHBoxLayout()
        vox_row1.setSpacing(4)
        self.btn_rec_live_vocal = QPushButton("🎙️ Record Live Vocal")
        self.btn_rec_live_vocal.setCheckable(True)
        self.btn_rec_live_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_live_vocal.setToolTip("Record your own live vocal via microphone while monitoring the backing track on headphones")
        self.btn_rec_live_vocal.setStyleSheet("background: #dc2626; color: white; font-weight: 800; font-size: 9px; padding: 4px 6px; border-radius: 4px;")
        self.btn_rec_live_vocal.clicked.connect(self._toggle_record_live_vocal)

        self.btn_load_vocal_stem = QPushButton("📂 Load Vocal Stem")
        self.btn_load_vocal_stem.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_vocal_stem.setToolTip("Import a recorded human vocal .wav/.mp3 stem from your DAW or phone")
        self.btn_load_vocal_stem.setStyleSheet("font-weight: 800; font-size: 9px; padding: 4px 6px;")
        self.btn_load_vocal_stem.clicked.connect(self._load_human_vocal_stem)

        self.btn_mix_human_vocal = QPushButton("🎛️ Mix Vocal -> Master")
        self.btn_mix_human_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mix_human_vocal.setEnabled(False)
        self.btn_mix_human_vocal.setToolTip("Mix your recorded/imported human vocal over the backing track with studio U47/LA-2A chain & load into Master queue")
        self.btn_mix_human_vocal.setStyleSheet("background: #0f766e; color: white; font-weight: 800; font-size: 9px; padding: 4px 6px; border-radius: 4px;")
        self.btn_mix_human_vocal.clicked.connect(self._mix_human_vocal_and_load)

        vox_row1.addWidget(self.btn_rec_live_vocal)
        vox_row1.addWidget(self.btn_load_vocal_stem)
        vox_row1.addWidget(self.btn_mix_human_vocal)
        l_exp.addLayout(vox_row1)

        vox_row2 = QHBoxLayout()
        vox_row2.setSpacing(4)
        vox_row2.addWidget(QLabel("Vocal dB:"))
        self.spin_vocal_gain_db = QDoubleSpinBox()
        self.spin_vocal_gain_db.setRange(-12.0, 12.0)
        self.spin_vocal_gain_db.setSingleStep(0.5)
        self.spin_vocal_gain_db.setValue(1.0)
        self.spin_vocal_gain_db.setFixedWidth(58)
        vox_row2.addWidget(self.spin_vocal_gain_db)

        vox_row2.addWidget(QLabel("Offset ms:"))
        self.spin_vocal_offset_ms = QSpinBox()
        self.spin_vocal_offset_ms.setRange(-2000, 2000)
        self.spin_vocal_offset_ms.setSingleStep(10)
        self.spin_vocal_offset_ms.setValue(0)
        self.spin_vocal_offset_ms.setFixedWidth(56)
        vox_row2.addWidget(self.spin_vocal_offset_ms)

        self.btn_auto_align_vocal = QPushButton("⚡ Align")
        self.btn_auto_align_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_align_vocal.setFixedHeight(22)
        self.btn_auto_align_vocal.setToolTip("Auto-estimate microphone/monitoring latency via envelope cross-correlation")
        self.btn_auto_align_vocal.setStyleSheet("font-weight: 800; font-size: 8.5px; padding: 2px 5px;")
        self.btn_auto_align_vocal.clicked.connect(self._auto_align_vocal_offset)
        vox_row2.addWidget(self.btn_auto_align_vocal)

        vox_row2.addWidget(QLabel("Dbl%:"))
        self.spin_vocal_doubler_pct = QSpinBox()
        self.spin_vocal_doubler_pct.setRange(0, 100)
        self.spin_vocal_doubler_pct.setSingleStep(5)
        self.spin_vocal_doubler_pct.setValue(35)
        self.spin_vocal_doubler_pct.setFixedWidth(48)
        self.spin_vocal_doubler_pct.setToolTip("De-essed stereo micro-doubler level (%) behind recorded human vocal")
        vox_row2.addWidget(self.spin_vocal_doubler_pct)

        self.chk_reduce_orig_vocal = QCheckBox("Carve")
        self.chk_reduce_orig_vocal.setChecked(True)
        self.chk_reduce_orig_vocal.setToolTip("Reduce original center vocal in the backing track before overlaying your human vocal")
        vox_row2.addWidget(self.chk_reduce_orig_vocal)
        vox_row2.addStretch(1)
        l_exp.addLayout(vox_row2)

        self.lbl_human_vocal_status = QLabel("Hybrid Human Vocal: No live vocal stem loaded yet")
        self.lbl_human_vocal_status.setStyleSheet("font-size: 8.5px; color: #64748b; font-weight: 600;")
        l_exp.addWidget(self.lbl_human_vocal_status)

        btn_bridge_editor = QPushButton("✍️ Send Mastered Audio to Lyric Editor Stem Player")
        btn_bridge_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_bridge_editor.setStyleSheet("font-weight: 800; font-size: 10px; padding: 6px 10px;")
        btn_bridge_editor.clicked.connect(self._send_to_lyric_editor)
        l_exp.addWidget(btn_bridge_editor)

        l_exp.addStretch(1)
        layout.addWidget(g_exp, stretch=1)
        return widget

    # ── Tab 6: Music Distribution Compliance & Delivery Pack (All 25 Global Distributors) ──

    def _create_distribution_tab(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        # Left Group: Target Distributor Selector & Live Automated QC Compliance Matrix
        g_qc = QGroupBox("All-25 Music Distribution Target && Automated QC Check")
        g_qc.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_qc = QVBoxLayout(g_qc)
        l_qc.setContentsMargins(8, 10, 8, 8)
        l_qc.setSpacing(5)

        dist_row = QHBoxLayout()
        dist_row.addWidget(QLabel("Target Distributor:"))
        self.combo_distributor = QComboBox()
        self.combo_distributor.addItems(list(DISTRIBUTOR_SPECS.keys()))
        self.combo_distributor.currentTextChanged.connect(self._on_distributor_changed)
        dist_row.addWidget(self.combo_distributor, stretch=1)
        l_qc.addLayout(dist_row)

        self.lbl_distro_spec = QLabel(
            "Spec: -14.0 LUFS | <= -1.0 dBTP | 44.1kHz 24-bit WAV | Art: 3000x3000 RGB JPG/PNG"
        )
        self.lbl_distro_spec.setWordWrap(True)
        self.lbl_distro_spec.setStyleSheet("font-size: 9px; color: #0284c7; font-weight: 700;")
        l_qc.addWidget(self.lbl_distro_spec)

        self.txt_distro_qc = QTextEdit()
        self.txt_distro_qc.setReadOnly(True)
        self.txt_distro_qc.setStyleSheet("font-size: 9px; font-family: 'Consolas', monospace;")
        self.txt_distro_qc.setText(
            "Certified Distributors (25/25 Ready): DistroKid, TuneCore, CD Baby, Too Lost, Ditto Music, Amuse,\n"
            "UnitedMasters, LANDR, Symphonic, RouteNote, AWAL, The Orchard, Believe, INgrooves, EMPIRE, ONErpm,\n"
            "iMusician, EmuBands, Songtradr, Stem, Vydia, Soundrop, SoundCloud for Artists, Record Union, Mogul.\n"
            "Click 'Run Distribution QC Check' to inspect LUFS, True-Peak (-1.0 dBTP), Phase & Dead-Air Silence."
        )
        l_qc.addWidget(self.txt_distro_qc, stretch=1)

        btn_qc = QPushButton("🛡️ Run 25-Distributor Compliance QC Check")
        btn_qc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_qc.setStyleSheet("background: #2563eb; color: #ffffff; font-weight: 800; font-size: 9.5px; padding: 5px 10px; border-radius: 4px;")
        btn_qc.clicked.connect(self._run_distro_qc_check)
        l_qc.addWidget(btn_qc)

        layout.addWidget(g_qc, stretch=3)

        # Right Group: DDEX Release Credits & 1-Click Distribution Pack Builder
        g_rel = QGroupBox("DDEX Release Metadata && 1-Click Delivery Pack")
        g_rel.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_rel = QGridLayout(g_rel)
        l_rel.setContentsMargins(8, 10, 8, 8)
        l_rel.setVerticalSpacing(5)

        l_rel.addWidget(QLabel("Primary Artist:"), 0, 0)
        self.txt_dist_artist = QLineEdit("SMG Studio Artist")
        l_rel.addWidget(self.txt_dist_artist, 0, 1)

        l_rel.addWidget(QLabel("Composer / Lyricist:"), 1, 0)
        self.txt_dist_composer = QLineEdit("SMG Studio Songwriter")
        l_rel.addWidget(self.txt_dist_composer, 1, 1)

        l_rel.addWidget(QLabel("ISRC / UPC Code:"), 2, 0)
        code_row = QHBoxLayout()
        self.txt_dist_isrc = QLineEdit("US-SMG-26-00001")
        self.txt_dist_upc = QLineEdit("019999000001")
        code_row.addWidget(self.txt_dist_isrc)
        code_row.addWidget(self.txt_dist_upc)
        l_rel.addLayout(code_row, 2, 1)

        l_rel.addWidget(QLabel("Advisory & Sync:"), 3, 0)
        self.combo_dist_explicit = QComboBox()
        self.combo_dist_explicit.addItems(["Clean (Radio / All Stores)", "Explicit (Parental Advisory)", "Instrumental (Sync Ready)"])
        l_rel.addWidget(self.combo_dist_explicit, 3, 1)

        l_rel.addWidget(QLabel("AI Disclosure / Rights:"), 4, 0)
        self.combo_dist_ai_disclosure = QComboBox()
        self.combo_dist_ai_disclosure.addItems([
            "AI-Assisted (Paid Commercial License)",
            "Human Vocal + AI Instrumental (Hybrid)",
            "100% Human Recorded (Original Master)",
        ])
        self.combo_dist_ai_disclosure.setToolTip(
            "Embedded transparently into DDEX metadata CSV, QC Certificate & WAV/MP3 tags for store compliance"
        )
        l_rel.addWidget(self.combo_dist_ai_disclosure, 4, 1)

        self.btn_build_distro_pack = QPushButton("🚀 Master && Export Complete Distribution Pack (24b + 16b + Sync + DDEX)")
        self.btn_build_distro_pack.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_build_distro_pack.setFixedHeight(30)
        self.btn_build_distro_pack.setStyleSheet(
            "background: #16a34a; color: #ffffff; font-weight: 900; font-size: 9.5px; padding: 5px 10px; border-radius: 5px;"
        )
        self.btn_build_distro_pack.clicked.connect(self._build_distribution_release_pack)
        l_rel.addWidget(self.btn_build_distro_pack, 5, 0, 1, 2)

        distro_btn_row = QHBoxLayout()
        distro_btn_row.setSpacing(6)

        self.btn_send_single_distro = QPushButton("🎵 Upload Active as Single ➔")
        self.btn_send_single_distro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_single_distro.setFixedHeight(28)
        self.btn_send_single_distro.setStyleSheet(
            "background: #0284c7; color: #ffffff; font-weight: 900; font-size: 9.5px; padding: 4px 8px; border-radius: 5px;"
        )
        self.btn_send_single_distro.setToolTip(
            "Send ONLY the currently selected/mastered track as a Single release to DistroKid & TuneCore"
        )
        self.btn_send_single_distro.clicked.connect(lambda: self._send_queue_to_distro_tab(release_mode="single", append=False))
        distro_btn_row.addWidget(self.btn_send_single_distro)

        self.btn_send_to_distro_tab = QPushButton("💿 Upload Queue as Album ➔")
        self.btn_send_to_distro_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_to_distro_tab.setFixedHeight(28)
        self.btn_send_to_distro_tab.setStyleSheet(
            "background: #7c3aed; color: #ffffff; font-weight: 900; font-size: 9.5px; padding: 4px 8px; border-radius: 5px;"
        )
        self.btn_send_to_distro_tab.setToolTip(
            "Send all checked mastered tracks as an Album / EP tracklist to DistroKid & TuneCore"
        )
        self.btn_send_to_distro_tab.clicked.connect(lambda: self._send_queue_to_distro_tab(release_mode="album", append=False))
        distro_btn_row.addWidget(self.btn_send_to_distro_tab)
        l_rel.addLayout(distro_btn_row, 6, 0, 1, 2)

        self.btn_append_album_distro = QPushButton("➕ Add Active Track to Upload Album Queue")
        self.btn_append_album_distro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_append_album_distro.setFixedHeight(26)
        self.btn_append_album_distro.setStyleSheet(
            "background: #0f766e; color: #ffffff; font-weight: 800; font-size: 9.5px; padding: 3px 8px; border-radius: 5px;"
        )
        self.btn_append_album_distro.setToolTip(
            "Append the active mastered track into the existing Mode 7 Distro Album tracklist without overwriting earlier tracks"
        )
        self.btn_append_album_distro.clicked.connect(lambda: self._send_queue_to_distro_tab(release_mode="album", append=True))
        l_rel.addWidget(self.btn_append_album_distro, 7, 0, 1, 2)

        layout.addWidget(g_rel, stretch=2)
        return widget

    def _active_master_track_dict(self) -> Optional[Dict]:
        if 0 <= self.current_track_idx < len(self.tracks):
            return dict(self.tracks[self.current_track_idx])
        if self.current_input_path:
            return {
                "title": self.txt_active_title.text().strip() or Path(self.current_input_path).stem,
                "path": self.current_input_path,
                "master_path": self.current_master_path,
            }
        return None

    def _send_queue_to_distro_tab(self, release_mode: str = "", append: bool = False):
        dist_choice = self.combo_distributor.currentText()
        platform = "TuneCore" if "TuneCore" in dist_choice else "DistroKid"
        artist = self.txt_dist_artist.text().strip() or "SMG Studio Artist"
        composer = self.txt_dist_composer.text().strip() if hasattr(self, "txt_dist_composer") else ""
        isrc_val = self.txt_dist_isrc.text().strip()
        adv_txt = self.combo_dist_explicit.currentText()
        exp_flag = "Explicit" in adv_txt
        inst_flag = "Instrumental" in adv_txt

        eff_mode = str(release_mode or "").lower()
        if eff_mode == "single" or append:
            active_tr = self._active_master_track_dict()
            selected_tracks = [active_tr] if active_tr else []
        else:
            selected_tracks = [tr for tr in self.tracks if tr.get("checked", True)]
            if not selected_tracks:
                active_tr = self._active_master_track_dict()
                if active_tr:
                    selected_tracks = [active_tr]

        if not selected_tracks:
            self.lbl_status.setText("⚠️ Please add or select a track in Mastering Queue before sending to Upload.")
            return

        payload = []
        for idx, tr in enumerate(selected_tracks):
            best_audio = tr.get("master_path") if (tr.get("master_path") and Path(str(tr["master_path"])).exists()) else tr.get("path", "")
            payload.append({
                "title": tr.get("title", f"Track {idx + 1}"),
                "audio_path": best_audio,
                "isrc": isrc_val if (idx == 0 and not append) else "",
                "explicit": exp_flag,
                "instrumental": inst_flag,
                "composer": composer,
            })

        if eff_mode in ("single", "album"):
            self.send_to_distro_configured.emit(payload, artist, platform, eff_mode, bool(append))
        else:
            self.send_to_distro_requested.emit(payload, artist, platform)

    # ── Drag-and-Drop Support ──

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            local_p = url.toLocalFile()
            if local_p:
                p = Path(local_p)
                if p.is_dir():
                    for root_dir, _, files in os.walk(p):
                        for fn in files:
                            if Path(fn).suffix.lower() in [".mp3", ".wav", ".flac", ".m4a", ".ogg"]:
                                self.add_track_file(os.path.join(root_dir, fn), auto_select=False)
                else:
                    self.add_track_file(local_p, auto_select=True)

    # ── Queue & Track Loading Operations ──

    def load_demo_suno_track(self) -> str:
        """Generates and loads the 'Skyline Fever' demo track so users can audition the full studio immediately."""
        demo_dir = Path(tempfile.gettempdir()) / "smg_suno_demo"
        demo_path = demo_dir / "Skyline_Fever.wav"
        AudioMasteringEngine.generate_demo_suno_track(demo_path, duration_sec=6.0, sr=44100, bpm=128)
        self.add_track_file(str(demo_path), auto_select=True)
        return str(demo_path)

    def add_track_file(self, file_path: str | Path, auto_select: bool = True):
        p = Path(file_path)
        if not p.exists() or p.suffix.lower() not in [".mp3", ".wav", ".flac", ".m4a", ".ogg"]:
            return

        for idx, tr in enumerate(self.tracks):
            if tr["path"] == str(p):
                if auto_select:
                    self._select_track(idx)
                return

        track_data = {
            "path": str(p),
            "title": p.stem.replace("_", " ").title(),
            "bpm": 128,
            "key": "C# Major",
            "lufs": -13.6,
            "target_lufs": -13.0,
            "score": 68,
            "target_score": 91,
            "status": "Ready",
            "master_path": "",
            "checked": True,
            "analysis": None,
        }
        self.tracks.append(track_data)
        self._refresh_table()

        if auto_select or self.current_track_idx == -1:
            self._select_track(len(self.tracks) - 1)

    def _browse_audio_file(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import Suno / Music Tracks", "",
            "Audio Files (*.mp3 *.wav *.flac *.m4a *.ogg);;All Files (*.*)"
        )
        for f in files:
            self.add_track_file(f, auto_select=True)

    def _browse_audio_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Import Audio Folder")
        if folder:
            for root_dir, _, filenames in os.walk(folder):
                for fn in filenames:
                    if Path(fn).suffix.lower() in [".mp3", ".wav", ".flac", ".m4a", ".ogg"]:
                        self.add_track_file(os.path.join(root_dir, fn), auto_select=False)
            if self.tracks and self.current_track_idx == -1:
                self._select_track(0)

    def _check_all_queue(self):
        all_checked = all(tr.get("checked", True) for tr in self.tracks) if self.tracks else False
        for tr in self.tracks:
            tr["checked"] = not all_checked
        self._refresh_table()

    def _remove_selected_queue(self):
        row = self.table_queue.currentRow()
        if 0 <= row < len(self.tracks):
            self.tracks.pop(row)
            if not self.tracks:
                self.current_track_idx = -1
                self.current_input_path = ""
                self.current_master_path = ""
                self._orig_audio_cache = None
                self._master_audio_cache = None
                self.waveform_pane.set_audio_data(np.array([]), 44100, is_mastered=False)
                self._set_ab_mode(False)
            else:
                self._select_track(min(row, len(self.tracks) - 1))
            self._refresh_table()

    def _show_queue_context_menu(self, pos):
        row = self.table_queue.rowAt(pos.y())
        if not (0 <= row < len(self.tracks)):
            return
        self._select_track(row)
        menu = QMenu(self)
        act_play = QAction("▶ Play / Audition Track", self)
        act_play.triggered.connect(self._toggle_playback)
        act_an = QAction("🤖 AI Analyze Track", self)
        act_an.triggered.connect(self._analyze_current_track)
        act_master = QAction("⚡ Render Mastered Pro (B)", self)
        act_master.triggered.connect(self._render_master_b)
        act_editor = QAction("✍️ Send to Lyric Editor Stem Player", self)
        act_editor.triggered.connect(self._send_to_lyric_editor)
        act_rem = QAction("🗑️ Remove from Queue", self)
        act_rem.triggered.connect(self._remove_selected_queue)

        for a in [act_play, act_an, act_master, act_editor, act_rem]:
            menu.addAction(a)
        menu.exec(self.table_queue.viewport().mapToGlobal(pos))

    def _refresh_table(self):
        self.table_queue.setRowCount(len(self.tracks))
        self.lbl_q_count.setText(f"Tracks: {len(self.tracks)}")

        for idx, tr in enumerate(self.tracks):
            chk_item = QTableWidgetItem("✓" if tr.get("checked", True) else "")
            chk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_queue.setItem(idx, 0, chk_item)

            t_item = QTableWidgetItem(tr["title"])
            self.table_queue.setItem(idx, 1, t_item)

            bk_item = QTableWidgetItem(f"{tr['bpm']} / {tr['key']}")
            bk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_queue.setItem(idx, 2, bk_item)

            tgt_l = tr.get("target_lufs", -13.0)
            l_item = QTableWidgetItem(f"{tr['lufs']:.1f} -> {tgt_l:.1f}")
            l_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_queue.setItem(idx, 3, l_item)

            s_item = QTableWidgetItem(str(tr["score"]))
            s_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_queue.setItem(idx, 4, s_item)

            st_item = QTableWidgetItem(tr["status"])
            st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            if tr["status"] == "Mastered":
                st_item.setForeground(QColor("#16a34a"))
            self.table_queue.setItem(idx, 5, st_item)

    def _on_table_row_clicked(self, row: int, col: int):
        if col == 0 and 0 <= row < len(self.tracks):
            self.tracks[row]["checked"] = not self.tracks[row].get("checked", True)
            self._refresh_table()
        else:
            self._select_track(row)

    def _select_track(self, idx: int):
        if not (0 <= idx < len(self.tracks)):
            return
        self.current_track_idx = idx
        track = self.tracks[idx]
        self.current_input_path = track["path"]
        self.current_master_path = track.get("master_path", "")

        self.table_queue.selectRow(idx)
        self.lbl_status.setText(f"Loaded: {Path(self.current_input_path).name}")

        try:
            samples, sr = AudioMasteringEngine.load_audio(self.current_input_path)
            self._orig_audio_cache = (samples, sr)
            self._master_audio_cache = None
            has_master = bool(self.current_master_path and Path(self.current_master_path).exists())
            if has_master:
                m_samples, m_sr = AudioMasteringEngine.load_audio(self.current_master_path)
                self._master_audio_cache = (m_samples, m_sr)
                self.waveform_pane.set_audio_data(m_samples, m_sr, is_mastered=True)
                self.waveform_pane.set_comparison_data(samples)
            else:
                self.waveform_pane.set_comparison_data(None)
                self.waveform_pane.set_audio_data(samples, sr, is_mastered=False)
            if hasattr(self, "eq_curve_widget"):
                spec = AudioMasteringEngine.compute_spectrum_profile(samples, sr)
                self.eq_curve_widget.set_spectrum_data(spec)
                self.eq_curve_widget.set_after_spectrum_data(None)
            if hasattr(self, "phase_meter"):
                corr = AudioMasteringEngine.measure_phase_correlation(samples)
                self.phase_meter.set_correlation(corr)
            if hasattr(self, "vectorscope"):
                self.vectorscope.set_telemetry(AudioMasteringEngine.compute_wave_candy_telemetry(samples, sr))
            dur = len(samples) / float(sr)
            self._manual_trim_edited = False
            self.spin_trim_in.blockSignals(True)
            self.spin_trim_out.blockSignals(True)
            self.spin_trim_in.setValue(0.0)
            self.spin_trim_out.setValue(round(dur, 2))
            self.spin_trim_in.blockSignals(False)
            self.spin_trim_out.blockSignals(False)
        except Exception as e:
            self.lbl_status.setText(f"Waveform preview notice: {e}")

        has_master = bool(self.current_master_path and Path(self.current_master_path).exists())
        self._set_ab_mode(has_master)

        if getattr(self, "chk_auto_analyze_import", None) is None or self.chk_auto_analyze_import.isChecked():
            self._analyze_current_track()

    # ── AI Analysis & Auto Title AI Operations ──

    def _analyze_current_track(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or select an audio track to analyze.")
            return

        self.lbl_status.setText("Analyzing audio spectrum, EBU R128 LUFS & Suno artifacts...")
        QApplication.processEvents()

        try:
            res = AudioMasteringEngine.analyze_track_full(self.current_input_path)
            tgt = MASTERING_TARGETS.get(self.combo_target_preset.currentText(), MASTERING_TARGETS["Suno Master (-13.0 LUFS)"])
            tgt_lufs = tgt["lufs"]
            tgt_tp = tgt["tp"]

            if 0 <= self.current_track_idx < len(self.tracks):
                tr = self.tracks[self.current_track_idx]
                tr["lufs"] = res["lufs"]
                tr["target_lufs"] = tgt_lufs
                tr["bpm"] = res["bpm"]
                tr["key"] = res["key"]
                tr["score"] = res["score"]
                tr["target_score"] = res["target_score"]
                tr["analysis"] = res
                self._refresh_table()

            # Update 6 Stat Cards
            self.card_score.findChild(QLabel, "valLabel").setText(f"{res['score']} -> {res['target_score']}/100")
            self.card_lufs.findChild(QLabel, "valLabel").setText(f"{res['lufs']:.1f} -> {tgt_lufs:.1f}")
            self.card_tp.findChild(QLabel, "valLabel").setText(f"{res['true_peak']:.1f} dBTP")
            self.card_bpm.findChild(QLabel, "valLabel").setText(f"{res['bpm']} BPM | {res['key']}")
            self.card_artifact.findChild(QLabel, "valLabel").setText(f"{res['artifacts']['artifact_index']} / 100")
            self.card_silence.findChild(QLabel, "valLabel").setText(f"{res['head_silence']:.2f}s / {res['tail_silence']:.2f}s")

            # Sync Trim SpinBoxes & Canvas Markers (without marking manual override)
            self.spin_trim_in.blockSignals(True)
            self.spin_trim_out.blockSignals(True)
            self.spin_trim_in.setValue(round(res["head_silence"], 2))
            self.spin_trim_out.setValue(round(max(0.5, res["duration"] - res["tail_silence"]), 2))
            self.spin_trim_in.blockSignals(False)
            self.spin_trim_out.blockSignals(False)
            self.waveform_pane.canvas.set_trim_points(res["head_silence"], max(0.5, res["duration"] - res["tail_silence"]))

            # Update Detected Suno Artifacts & Mix Issues
            art = res["artifacts"]
            issues_txt = "\n".join(art["issues"]) if art["issues"] else "✓ Pristine spectral balance! No severe Suno AI artifacts detected."
            self.txt_issues.setText(issues_txt)

            # Update AI Mastering Engineer Critique (Exact Professional Format)
            genre = res.get("genre", "EDM / Dance Pop")
            mood = res.get("mood", "Vibrant, Euphoric & High-Energy")
            dr_val = res.get("dynamic_range", 12.2)
            critique = (
                f"[Local Studio AI (Offline DSP + Music Intelligence)]\n"
                f"• Track Profile: {genre} | {res['bpm']} BPM | Key of {res['key']} | Mood: {mood}.\n"
                f"• Loudness & Dynamics: {res['lufs']:.1f} LUFS (True Peak {res['true_peak']:.1f} dBTP, DR {dr_val:.1f}).\n"
                f"• Suno Artifact Scan: Harshness {art['harsh_index']}/100 | Low-Mid Mud {art['mud_index']}/100 | "
                f"Missing >14kHz Air {art.get('air_missing_index', 18)}/100.\n"
                f"• Fix Applied: Apply 4x True-Peak Brickwall Limiter at {tgt_tp:.1f} dBTP ceiling.\n"
                f"• Fix Applied: Surgical Parametric EQ cut around 250Hz & 500Hz + clean Multiband Mid control."
            )
            self.txt_critique.setText(critique)
            self.txt_musical_theme.setText(f"Genre: {genre} | Mood: {mood}")

            self._generate_ai_titles()
            self.lbl_status.setText("AI Analysis & Auto-Mastering ready!")
        except Exception as e:
            self.lbl_status.setText(f"Analysis error: {e}")

    def _generate_ai_titles(self):
        if 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            title_base = tr["title"]
            key = tr.get("key", "C# Major")
            bpm = tr.get("bpm", 128)
            analysis = tr.get("analysis") or {}
            mood = analysis.get("mood", "vibrant, euphoric & high-energy").lower()
        else:
            title_base = self.txt_active_title.text().strip() or "Skyline Fever"
            key = "C# Major"
            bpm = 128
            mood = "vibrant, euphoric & high-energy"

        self.lbl_title_craft_desc.setText(
            f"Crafted from musical key ({key}), tempo ({bpm} BPM), and {mood} atmosphere."
        )

        lang_mode = self.combo_title_lang.currentText() if hasattr(self, "combo_title_lang") else "Auto"
        if "Khmer" in lang_mode:
            suggestions = [
                f"★ [Best AI Pick] {title_base} (ពន្លឺរាត្រី)",
                "2. ចង្វាក់បេះដូងរាត្រី (Midnight Pulse)",
                f"3. សុបិន្តលើវេហា ({key})",
                f"4. រលកសំឡេងអនាគត ({bpm} BPM)",
                "5. ភ្លើងពណ៌ស៊ីជម្ពូ (Neon Euphoria)",
            ]
        else:
            suggestions = [
                f"★ [Best AI Pick] {title_base}",
                "2. Electric Paradise",
                "3. Midnight Dancefloor Fire",
                "4. Limitless Rhythm",
                "5. Neon Euphoria (Club Anthem)",
            ]

        self.list_ai_titles.blockSignals(True)
        self.list_ai_titles.clear()
        for idx, s in enumerate(suggestions):
            item = QListWidgetItem(s)
            if idx == 0:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.list_ai_titles.addItem(item)
        self.list_ai_titles.setCurrentRow(0)
        self.list_ai_titles.blockSignals(False)

        self.combo_ai_titles.clear()
        self.combo_ai_titles.addItems(suggestions)
        self.txt_active_title.setText(title_base)

    def _on_list_title_clicked(self, txt: str):
        if not txt:
            return
        clean = txt.replace("★ [Best AI Pick] ", "").strip()
        if len(clean) > 3 and clean[0].isdigit() and clean[1:3] in [". ", ": "]:
            clean = clean[3:].strip()
        self.txt_active_title.setText(clean)

    def _apply_active_title_to_track(self):
        new_title = self.txt_active_title.text().strip()
        if new_title and 0 <= self.current_track_idx < len(self.tracks):
            self.tracks[self.current_track_idx]["title"] = new_title
            self._refresh_table()
            self.lbl_status.setText(f"✓ Applied AI Title: {new_title}")

    def _pull_theme_from_studio_editor(self):
        parent_win = self.window()
        if hasattr(parent_win, "editor_panel"):
            ed_title = parent_win.editor_panel.get_title().strip()
            ed_lyrics = parent_win.editor_panel.get_lyrics().strip()
            snippet = ed_lyrics.splitlines()[0] if ed_lyrics else "Vibrant Studio Production"
            if ed_title:
                self.txt_active_title.setText(ed_title)
            self.txt_musical_theme.setText(f"Studio Title: {ed_title or 'Untitled'} | Lyric Hook: {snippet[:75]}")
            self._generate_ai_titles()
            self.lbl_status.setText("✓ Pulled song title and lyric theme from Studio Editor Workbench.")

    # ── Mastering Processor Operations ──

    def _collect_dsp_params(self) -> Dict:
        ceil_txt = self.combo_ceiling.currentText()
        custom_tp = -1.0
        if "-0.5" in ceil_txt:
            custom_tp = -0.5
        elif "-0.3" in ceil_txt:
            custom_tp = -0.3
        elif "-0.1" in ceil_txt:
            custom_tp = -0.1

        fmt_txt = self.combo_format.currentText()
        bit_depth = "24-bit"
        if "16-bit" in fmt_txt:
            bit_depth = "16-bit"
        elif "32-bit" in fmt_txt:
            bit_depth = "32-bit"

        sr_txt = self.combo_sample_rate.currentText() if hasattr(self, "combo_sample_rate") else "44,100"
        target_sr = 44100
        if "48,000" in sr_txt:
            target_sr = 48000
        elif "88,200" in sr_txt:
            target_sr = 88200
        elif "96,000" in sr_txt:
            target_sr = 96000

        return {
            "target_preset": self.combo_target_preset.currentText(),
            "target_sample_rate": target_sr,
            "auto_trim": self.chk_trim_head.isChecked() or self.chk_trim_tail.isChecked(),
            "trim_head": self.chk_trim_head.isChecked(),
            "trim_tail": self.chk_trim_tail.isChecked(),
            "manual_in_sec": float(self.spin_trim_in.value()) if getattr(self, "_manual_trim_edited", False) else None,
            "manual_out_sec": float(self.spin_trim_out.value()) if getattr(self, "_manual_trim_edited", False) else None,
            "fade_in_ms": float(self.spin_fade_in.value()),
            "fade_out_ms": float(self.spin_fade_out.value()),
            "de_ai_filter": True,
            "de_harsh_amount": float(self.slider_deharsh.value()),
            "de_box_amount": float(self.slider_debox.value()),
            "de_phase_amount": float(self.slider_dephase.value()),
            "de_esser_amount": float(self.slider_deesser.value()) if hasattr(self, "slider_deesser") else 55.0,
            "harmonic_exciter": float(self.slider_exciter.value()),
            "human_voice_warmth": float(self.slider_human_warmth.value()) if hasattr(self, "slider_human_warmth") else 65.0,
            "human_voice_de_metallic": float(self.slider_human_demetal.value()) if hasattr(self, "slider_human_demetal") else 75.0,
            "tube_mic_saturation": float(self.slider_tube_mic.value()) if hasattr(self, "slider_tube_mic") else 40.0,
            "eq_sub_cut_hz": max(18.0, min(80.0, 30.0 + float(self.slider_sub.slider_widget.value()) * 3.5)),
            "eq_low_gain": float(self.slider_low.slider_widget.value()),
            "eq_mud_cut_gain": float(self.slider_mud.slider_widget.value()),
            "eq_box_cut_gain": float(self.slider_box.slider_widget.value()),
            "eq_mid_gain": float(self.slider_mid.slider_widget.value()),
            "eq_presence_gain": float(self.slider_pres.slider_widget.value()),
            "eq_air_gain": float(self.slider_air.slider_widget.value()),
            "eq_band_freqs": self.eq_curve_widget.get_band_freqs() if hasattr(self, "eq_curve_widget") else None,
            "eq_band_qs": self.eq_curve_widget.get_band_qs() if hasattr(self, "eq_curve_widget") else None,
            "eq_mode": self.combo_eq_mode.currentText(),
            "eq_hq_oversample": self.chk_eq_hq.isChecked() if hasattr(self, "chk_eq_hq") else False,
            "linear_phase_eq": self.chk_linear_phase_eq.isChecked() if hasattr(self, "chk_linear_phase_eq") else False,
            "dynamic_eq": True,
            "mb_low_gain": float(self.slider_mb_low.value()) / 10.0,
            "mb_mid_gain": float(self.slider_mb_mid.value()) / 10.0,
            "mb_high_gain": float(self.slider_mb_high.value()) / 10.0,
            "maximus_enabled": self.chk_mod_maximus.isChecked() if hasattr(self, "chk_mod_maximus") else True,
            "maximus_low_thresh": float(self.spin_max_low_th.value()) if hasattr(self, "spin_max_low_th") else -18.0,
            "maximus_mid_thresh": float(self.spin_max_mid_th.value()) if hasattr(self, "spin_max_mid_th") else -16.0,
            "maximus_high_thresh": float(self.spin_max_high_th.value()) if hasattr(self, "spin_max_high_th") else -15.0,
            "maximus_sat": float(self.slider_maximus_sat.value()) if hasattr(self, "slider_maximus_sat") else 25.0,
            "maximus_solo": "None" if (not hasattr(self, "combo_maximus_solo") or self.combo_maximus_solo.currentText() == "Full") else self.combo_maximus_solo.currentText(),
            "maximus_xover_lo": float(self.spin_max_xover_lo.value()) if hasattr(self, "spin_max_xover_lo") else 140.0,
            "maximus_xover_hi": float(self.spin_max_xover_hi.value()) if hasattr(self, "spin_max_xover_hi") else 3500.0,
            "maximus_low_sep": float(self.spin_max_low_sep.value()) if hasattr(self, "spin_max_low_sep") else -50.0,
            "maximus_mid_sep": 0.0,
            "maximus_high_sep": float(self.spin_max_high_sep.value()) if hasattr(self, "spin_max_high_sep") else 20.0,
            "parallel_glue_pct": float(self.slider_parallel_glue.value()) if hasattr(self, "slider_parallel_glue") else 0.0,
            "soundgoodizer_mode": self.combo_soundgoodizer_mode.currentText()[0] if hasattr(self, "combo_soundgoodizer_mode") else "A",
            "soundgoodizer_amount": float(self.slider_soundgoodizer.value()) if hasattr(self, "slider_soundgoodizer") else 0.0,
            "transient_attack": float(self.slider_transient_attack.value()) if hasattr(self, "slider_transient_attack") else 15.0,
            "transient_sustain": float(self.slider_transient_sustain.value()) if hasattr(self, "slider_transient_sustain") else 0.0,
            "mono_bass_hz": float(self.slider_mono_bass.value()),
            "stereo_width": float(self.slider_width.value()) / 100.0,
            "shaper_mid_db": float(self.spin_shaper_mid_db.value()) if hasattr(self, "spin_shaper_mid_db") else 0.0,
            "shaper_side_db": float(self.spin_shaper_side_db.value()) if hasattr(self, "spin_shaper_side_db") else 0.0,
            "shaper_delay_ms": float(self.spin_shaper_delay_ms.value()) if hasattr(self, "spin_shaper_delay_ms") else 0.0,
            "add_room_depth": self.slider_reverb.value() > 0,
            "reverb_mix": float(self.slider_reverb.value()) / 100.0,
            "convolver_preset": self.combo_convolver_preset.currentText() if hasattr(self, "combo_convolver_preset") else "Off (Early Reflections)",
            "convolver_ir_path": getattr(self, "convolver_ir_path", ""),
            "tape_warmth": float(self.slider_tape.value()) / 100.0,
            "vocal_focus_mode": self.combo_vocal_focus.currentText(),
            "custom_ceiling_dbtp": custom_tp,
            "soft_clip_punch": float(self.slider_soft_clip.value()) / 100.0,
            "soft_clip_thresh_db": float(self.spin_soft_clip_thresh_db.value()) if hasattr(self, "spin_soft_clip_thresh_db") else -3.0,
            "limiter_lookahead_ms": float(self.spin_lookahead_ms.value()) if hasattr(self, "spin_lookahead_ms") else 3.0,
            "limiter_release_ms": float(self.spin_release_ms.value()) if hasattr(self, "spin_release_ms") else 85.0,
            "bypass_eq": not self.chk_mod_eq.isChecked() if hasattr(self, "chk_mod_eq") else False,
            "bypass_deai": not self.chk_mod_deai.isChecked() if hasattr(self, "chk_mod_deai") else False,
            "bypass_maximus": not self.chk_mod_maximus.isChecked() if hasattr(self, "chk_mod_maximus") else False,
            "bypass_transient": not self.chk_mod_trans.isChecked() if hasattr(self, "chk_mod_trans") else False,
            "bypass_stereo": not self.chk_mod_stereo.isChecked() if hasattr(self, "chk_mod_stereo") else False,
            "bypass_limiter": not self.chk_mod_limiter.isChecked() if hasattr(self, "chk_mod_limiter") else False,
            "bypass_human_vocal": not self.chk_mod_human_vocal.isChecked() if hasattr(self, "chk_mod_human_vocal") else False,
            "vocal_pocket_duck": float(self.slider_vocal_pocket.value()) if hasattr(self, "slider_vocal_pocket") else 55.0,
            "analog_bass_weight": float(self.slider_bass_weight.value()) if hasattr(self, "slider_bass_weight") else 30.0,
            "dither_tpdf": self.chk_dither_tpdf.isChecked(),
            "bit_depth": bit_depth,
            "metadata": {
                "title": self.txt_active_title.text().strip(),
                "artist": (
                    self.txt_dist_artist.text().strip()
                    if hasattr(self, "txt_dist_artist") and self.txt_dist_artist.text().strip()
                    else self.txt_meta_artist.text().strip()
                ),
                "composer": self.txt_dist_composer.text().strip() if hasattr(self, "txt_dist_composer") else "",
                "isrc": self.txt_dist_isrc.text().strip() if hasattr(self, "txt_dist_isrc") else "",
                "ai_disclosure": (
                    self.combo_dist_ai_disclosure.currentText()
                    if hasattr(self, "combo_dist_ai_disclosure")
                    else "AI-Assisted (Paid Commercial License)"
                ),
                "genre": self.txt_musical_theme.toPlainText().strip(),
            },
        }

    def _release_player_source(self):
        """Releases any open QMediaPlayer file lock on Windows before overwriting audio files."""
        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except Exception:
            pass

    def _on_bypass_all_toggled(self, bypassed: bool):
        chks = getattr(self, "chain_module_chks", [])
        if not chks:
            return
        self._suppress_auto_render = True
        try:
            if bypassed:
                self._pre_bypass_all_states = [c.isChecked() for c in chks]
                for c in chks:
                    c.setChecked(False)
                self.btn_bypass_all.setText("🔊 Restore FX")
                self.btn_bypass_all.setStyleSheet(
                    "background: rgba(245, 158, 11, 0.22); color: #f59e0b; border: 1px solid #f59e0b; "
                    "font-size: 8.5px; font-weight: 900; padding: 1px 7px; border-radius: 4px;"
                )
                self.lbl_status.setText("🔇 MASTER BYPASS ALL active (all 7 DSP modules bypassed)")
            else:
                prev = self._pre_bypass_all_states
                for i, c in enumerate(chks):
                    c.setChecked(prev[i] if (prev and i < len(prev)) else True)
                self._pre_bypass_all_states = None
                self.btn_bypass_all.setText("🔇 Bypass All")
                self.btn_bypass_all.setStyleSheet(
                    "font-size: 8.5px; font-weight: 800; padding: 1px 7px; border-radius: 4px;"
                )
                self.lbl_status.setText("🔊 Restored FL Signal Flow DSP modules")
        finally:
            self._suppress_auto_render = False
        self._schedule_bypass_auto_render()

    def _schedule_bypass_auto_render(self):
        if getattr(self, "_suppress_auto_render", False) or self.batch_running:
            return
        if not (getattr(self, "chk_auto_bypass_render", None) and self.chk_auto_bypass_render.isChecked()):
            return
        if not self.current_input_path or not self.current_master_path:
            return
        self._bypass_render_timer.start(180)

    def _on_bypass_auto_render_timeout(self):
        if self.batch_running or (self.worker and self.worker.isRunning()):
            return
        if self.current_input_path and self.current_master_path:
            self._render_master_b()

    def _render_master_b(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please select or import an audio track to master.")
            return
        if self.worker and self.worker.isRunning():
            self.lbl_status.setText("⏳ Mastering render already in progress...")
            return

        if self.chk_auto_title.isChecked():
            self._apply_active_title_to_track()

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)

        fmt_text = self.combo_format.currentText()
        if "MP3" in fmt_text:
            ext = ".mp3"
        elif "FLAC" in fmt_text:
            ext = ".flac"
        else:
            ext = ".wav"

        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else {}
        raw_title = tr.get("title") or Path(self.current_input_path).stem
        safe_title = "".join(c if (c.isalnum() or c in " _-") else "_" for c in raw_title).strip().replace(" ", "_") or "Master_Track"
        pattern = self.combo_naming_pattern.currentText() if hasattr(self, "combo_naming_pattern") else "{Title}_Mastered_Pro"
        bpm_str = str(tr.get("bpm", 120))
        key_str = "".join(c if (c.isalnum() or c in "#-") else "_" for c in str(tr.get("key", "C"))).strip("_")
        idx_str = f"{max(1, self.current_track_idx + 1):02d}"
        formatted_stem = (
            pattern.replace("{Title}", safe_title)
            .replace("{BPM}", bpm_str)
            .replace("{Key}", key_str)
            .replace("{Index}", idx_str)
        )
        safe_stem = "".join(c if (c.isalnum() or c in " _-[]#") else "_" for c in formatted_stem).strip() or f"{safe_title}_Mastered_Pro"
        out_file = out_dir / f"{safe_stem}{ext}"

        params = self._collect_dsp_params()
        if hasattr(self, "chk_album_consistency") and not self.chk_album_consistency.isChecked():
            tgt_info = MASTERING_TARGETS.get(params.get("target_preset", ""), {"lufs": -14.0})
            album_lufs = float(tgt_info.get("lufs", -14.0))
            orig_lufs = float(tr.get("lufs", -16.2))
            params["custom_target_lufs"] = round(max(-18.0, min(album_lufs, orig_lufs + 4.0)), 2)

        self.btn_ribbon_auto_all.setEnabled(False)
        self.btn_1click_big.setEnabled(False)
        self.btn_stop_auto.setEnabled(True)
        self.progress_bar.setValue(10)
        self.lbl_status.setText(f"Mastering: {raw_title}...")

        self._resume_play_after_render = (self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
        self._resume_pos_after_render = int(self.player.position() or 0)
        self._release_player_source()

        self.worker = MasterWorker(self.current_input_path, str(out_file), params)
        self.worker.progress_updated.connect(self._on_master_progress)
        self.worker.master_completed.connect(self._on_single_master_completed)
        self.worker.master_failed.connect(self._on_master_failed)
        self.worker.start()

    def _on_master_progress(self, pct: int, msg: str):
        self.progress_bar.setValue(pct)
        self.lbl_status.setText(msg)

    def _on_single_master_completed(self, res: dict):
        self.progress_bar.setValue(100)
        out_path = res["output_path"]
        self.current_master_path = out_path

        if 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            tr["master_path"] = out_path
            tr["status"] = "Mastered"
            tr["lufs"] = res["orig_lufs"]
            tr["orig_lufs"] = res["orig_lufs"]
            tr["orig_tp"] = res["orig_tp"]
            tr["final_lufs"] = res["final_lufs"]
            tr["final_tp"] = res["final_tp"]
            tr["target_lufs"] = res["final_lufs"]
            an_dict = tr.get("analysis") or {}
            base_score = int(tr.get("base_score") or an_dict.get("score") or tr.get("score") or 68)
            tr["base_score"] = base_score
            tr["score"] = min(98, max(91, base_score + 23))
            self._refresh_table()

            self.card_score.findChild(QLabel, "valLabel").setText(f"{base_score} -> {tr['score']}/100")
            self.card_lufs.findChild(QLabel, "valLabel").setText(f"{res['orig_lufs']:.1f} -> {res['final_lufs']:.1f}")
            self.card_tp.findChild(QLabel, "valLabel").setText(f"{res['final_tp']:.1f} dBTP")

        try:
            samples, sr = AudioMasteringEngine.load_audio(out_path)
            self._master_audio_cache = (samples, sr)
            if self._orig_audio_cache is None and self.current_input_path and Path(self.current_input_path).exists():
                self._orig_audio_cache = AudioMasteringEngine.load_audio(self.current_input_path)
            if self._orig_audio_cache is not None:
                self.waveform_pane.set_comparison_data(self._orig_audio_cache[0])
            self.waveform_pane.set_audio_data(samples, sr, is_mastered=True, preserve_trim=True)
            if hasattr(self, "eq_curve_widget") and res.get("spectrum_after") is not None:
                self.eq_curve_widget.set_after_spectrum_data(res["spectrum_after"])
            if hasattr(self, "maximus_widget") and res.get("maximus_gr"):
                mgr = res["maximus_gr"]
                self.maximus_widget.set_telemetry(
                    gr_values={
                        "LOW": mgr.get("low_gr", 0.0),
                        "MID": mgr.get("mid_gr", 0.0),
                        "HIGH": mgr.get("high_gr", 0.0),
                        "MASTER": (res.get("limiter_telemetry") or {}).get("max_gr_db", 0.0),
                    }
                )
            if hasattr(self, "limiter_graph") and res.get("limiter_telemetry"):
                self.limiter_graph.set_telemetry(res["limiter_telemetry"])
            if hasattr(self, "vectorscope") and res.get("wave_candy"):
                self.vectorscope.set_telemetry(res["wave_candy"])
                self.phase_meter.set_correlation(res["wave_candy"].get("phase_corr", 0.9))
        except Exception:
            pass

        self._set_ab_mode(True)
        if getattr(self, "_resume_play_after_render", False):
            try:
                self.player.setPosition(int(getattr(self, "_resume_pos_after_render", 0)))
                self.player.play()
            except Exception:
                pass
            self._resume_play_after_render = False
        self.lbl_status.setText("AI Analysis & Auto-Mastering complete!")
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_stop_auto.setEnabled(False)

        if self.batch_running:
            self._process_next_batch_track()

    def _on_master_failed(self, err: str):
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_stop_auto.setEnabled(False)
        self.lbl_status.setText(f"⚠️ Mastering error: {err}")

    # ── Live A/B Monitor & Playback Controls ──

    def _on_ab_master_clicked(self):
        if not self.current_master_path or not Path(self.current_master_path).exists():
            if self.current_input_path and Path(self.current_input_path).exists():
                self.btn_ab_master.setChecked(False)
                self._render_master_b()
                return
        self._set_ab_mode(True)

    def _ab_badge_text(self, is_mastered: bool) -> str:
        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else {}
        if is_mastered:
            fl = tr.get("final_lufs")
            ftp = tr.get("final_tp")
            if fl is not None and ftp is not None:
                return f"B: MASTER {fl:.1f} LUFS ({ftp:.1f} dBTP)"
            return "B: MASTERED PRO"
        ol = tr.get("orig_lufs", tr.get("lufs"))
        if ol is not None and self.current_input_path:
            return f"A: ORIGINAL {float(ol):.1f} LUFS"
        return "A: ORIGINAL SUNO"

    def _compute_live_ab_levels(self, sec: Optional[float] = None):
        use_master = self.is_ab_mastered and self._master_audio_cache is not None
        pair = self._master_audio_cache if use_master else self._orig_audio_cache
        if pair is None:
            return -18.0, -18.5
        buf, sr = pair
        if len(buf) == 0 or sr <= 0:
            return -45.0, -45.0
        cur_s = (self.player.position() / 1000.0) if sec is None else max(0.0, float(sec))
        win = max(256, int(sr * 0.045))
        start = min(max(0, int(cur_s * sr)), max(0, len(buf) - win))
        seg = buf[start:start + win]
        if seg.ndim == 1:
            l_ch, r_ch = seg, seg
        else:
            l_ch, r_ch = seg[:, 0], seg[:, min(1, seg.shape[1] - 1)]
        mode = self.combo_monitor_mode.currentText() if hasattr(self, "combo_monitor_mode") else "Stereo"
        if "Mid" in mode:
            mid = (l_ch + r_ch) * 0.70710678
            l_ch, r_ch = mid, mid
        elif "Side" in mode:
            side = (l_ch - r_ch) * 0.70710678
            l_ch, r_ch = side, -side
        pk_l = float(np.max(np.abs(l_ch))) if len(l_ch) else 1e-6
        pk_r = float(np.max(np.abs(r_ch))) if len(r_ch) else 1e-6
        l_db = max(-60.0, min(0.0, 20.0 * np.log10(max(1e-6, pk_l))))
        r_db = max(-60.0, min(0.0, 20.0 * np.log10(max(1e-6, pk_r))))
        return float(l_db), float(r_db)

    def _set_ab_mode(self, is_mastered: bool):
        has_master = bool(self.current_master_path and Path(self.current_master_path).exists())
        effective_mastered = bool(is_mastered and has_master)
        self.is_ab_mastered = effective_mastered
        self.btn_ab_master.setChecked(effective_mastered)
        self.btn_ab_original.setChecked(not effective_mastered)

        if effective_mastered:
            self.btn_ab_master.setStyleSheet(
                "background: rgba(37, 99, 235, 0.18); color: #2563eb; border: 1.5px solid #2563eb; "
                "font-weight: 900; font-size: 10px; padding: 3px 10px; border-radius: 4px;"
            )
            self.btn_ab_original.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 10px;")
        else:
            self.btn_ab_original.setStyleSheet(
                "background: rgba(245, 158, 11, 0.2); color: #d97706; border: 1.5px solid #d97706; "
                "font-weight: 900; font-size: 10px; padding: 3px 10px; border-radius: 4px;"
            )
            self.btn_ab_master.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 10px;")

        # Swap real waveform audio buffer between A (Original) and B (Mastered Pro)
        if effective_mastered and self._master_audio_cache is not None:
            msamp, msr = self._master_audio_cache
            if self._orig_audio_cache is not None:
                self.waveform_pane.set_comparison_data(self._orig_audio_cache[0])
            self.waveform_pane.set_audio_data(msamp, msr, is_mastered=True, preserve_trim=True)
        elif not effective_mastered and self._orig_audio_cache is not None:
            osamp, osr = self._orig_audio_cache
            self.waveform_pane.set_audio_data(osamp, osr, is_mastered=False, preserve_trim=True)
        self.waveform_pane.set_mode(effective_mastered, badge_text=self._ab_badge_text(effective_mastered))
        self._apply_loudness_match_volume()

        l_db, r_db = self._compute_live_ab_levels()
        self.waveform_pane.set_levels(l_db, r_db)
        self.horiz_meter.set_levels(l_db, r_db)

        current_pos = self.player.position()
        was_playing = (self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
        target_file = self._resolve_monitor_playback_file(effective_mastered)
        if target_file and Path(target_file).exists():
            self.player.setSource(QUrl.fromLocalFile(target_file))
            self.player.setPosition(current_pos)
            if was_playing:
                self.player.play()

    def _resolve_monitor_playback_file(self, is_mastered: bool) -> str:
        mode = self.combo_monitor_mode.currentText() if hasattr(self, "combo_monitor_mode") else "Stereo"
        base_file = self.current_master_path if (is_mastered and self.current_master_path) else self.current_input_path
        if mode == "Stereo" or not base_file or not Path(base_file).exists():
            return base_file or ""
        try:
            import tempfile
            mon_dir = Path(tempfile.gettempdir()) / "smg_monitor_preview"
            safe_m = "".join(c if c.isalnum() else "_" for c in mode)
            prev_wav = mon_dir / f"mon_{safe_m}_{'B' if is_mastered else 'A'}.wav"
            self._release_player_source()
            return AudioMasteringEngine.render_monitor_preview(
                input_path=self.current_input_path,
                master_path=self.current_master_path,
                mode=mode,
                out_preview_path=prev_wav,
                is_mastered=is_mastered,
            )
        except Exception:
            return base_file or ""

    def _on_monitor_mode_changed(self, mode_txt: str):
        self._set_ab_mode(self.is_ab_mastered)
        self.lbl_status.setText(f"🎧 Monitor Mode: {mode_txt}")

    def _on_loudness_match_toggled(self, checked: bool):
        self._apply_loudness_match_volume()
        mode_msg = "Loudness-Matched A/B active (equal perceived level)" if checked else "True-Level A/B active (full loudness gain)"
        self.lbl_status.setText(mode_msg)

    def _apply_loudness_match_volume(self):
        base_vol = self.slider_vol.value() / 100.0
        if not (getattr(self, "chk_loudness_match_ab", None) and self.chk_loudness_match_ab.isChecked()):
            self.audio_output.setVolume(base_vol)
            return

        orig_lufs = -16.2
        master_lufs = -14.0
        if 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            orig_lufs = float(tr.get("lufs", orig_lufs))
            master_lufs = float(tr.get("final_lufs") or tr.get("target_lufs", master_lufs))
        else:
            tgt = MASTERING_TARGETS.get(self.combo_target_preset.currentText()) if hasattr(self, "combo_target_preset") else None
            if tgt:
                master_lufs = float(tgt["lufs"])

        diff_db = master_lufs - orig_lufs
        if diff_db > 0.2 and self.is_ab_mastered:
            scale = max(0.35, min(1.0, 10.0 ** (-diff_db / 20.0)))
        elif diff_db < -0.2 and not self.is_ab_mastered:
            scale = max(0.35, min(1.0, 10.0 ** (diff_db / 20.0)))
        else:
            scale = 1.0
        self.audio_output.setVolume(base_vol * scale)

    def _toggle_playback(self):
        if not self.current_input_path:
            self.load_demo_suno_track()
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _stop_playback(self):
        self.player.stop()
        self.waveform_pane.set_playback_position(0.0)

    def _seek_player(self, sec: float):
        self.player.setPosition(int(sec * 1000))

    def _on_waveform_trim_dragged(self, in_s: float, out_s: float):
        self.spin_trim_in.setValue(round(in_s, 2))
        self.spin_trim_out.setValue(round(out_s, 2))

    def _on_player_position_changed(self, ms: int):
        sec = ms / 1000.0
        self.waveform_pane.set_playback_position(sec)
        tot_ms = max(1, self.player.duration())
        cur_str = f"{int(sec // 60):02d}:{int(sec % 60):02d}.{int((sec * 100) % 100):02d}"
        tot_s = tot_ms / 1000.0
        tot_str = f"{int(tot_s // 60):02d}:{int(tot_s % 60):02d}.{int((tot_s * 100) % 100):02d}"
        self.lbl_timecode.setText(f"{cur_str} / {tot_str}")

        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            l_db, r_db = self._compute_live_ab_levels(sec)
            self.waveform_pane.set_levels(l_db, r_db)
            self.horiz_meter.set_levels(l_db, r_db)

    def _on_player_duration_changed(self, ms: int):
        pass

    def _on_playback_state_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_play_pause.setText("⏸ Pause")
        else:
            self.btn_play_pause.setText("▶ Play")
            l_db, r_db = self._compute_live_ab_levels()
            self.waveform_pane.set_levels(l_db, r_db)
            self.horiz_meter.set_levels(l_db, r_db)

    def _on_vol_changed(self, v: int):
        self._apply_loudness_match_volume()

    # ── Human Voice AI Naturalizer & 25-Distributor Handlers ──

    def _apply_human_voice_preset(self, idx: int):
        if idx == 0:  # Deep Studio U47 + LA-2A Human Voice
            self.slider_human_warmth.setValue(78)
            self.slider_human_demetal.setValue(84)
            self.slider_tube_mic.setValue(48)
            self.slider_deharsh.setValue(78)
            self.slider_debox.setValue(82)
            self.slider_deesser.setValue(64)
            self.slider_exciter.setValue(28)
        elif idx == 1:  # Neumann U87 Warm Pop Vocal
            self.slider_human_warmth.setValue(72)
            self.slider_human_demetal.setValue(80)
            self.slider_tube_mic.setValue(48)
            self.slider_deharsh.setValue(75)
            self.slider_debox.setValue(82)
            self.slider_deesser.setValue(60)
        elif idx == 2:  # Crystal K-Pop / EDM Lead Vocal
            self.slider_human_warmth.setValue(55)
            self.slider_human_demetal.setValue(85)
            self.slider_tube_mic.setValue(35)
            self.slider_exciter.setValue(50)
            self.slider_deesser.setValue(65)
        elif idx == 3:  # Khmer Soulful Acoustic Human
            self.slider_human_warmth.setValue(82)
            self.slider_human_demetal.setValue(70)
            self.slider_tube_mic.setValue(55)
            self.slider_reverb.setValue(12)
        else:  # Clean Studio Natural
            self.slider_human_warmth.setValue(50)
            self.slider_human_demetal.setValue(55)
            self.slider_tube_mic.setValue(25)
        self.lbl_status.setText(f"🎤 Applied Human Voice Preset: {self.combo_human_voice_preset.currentText()}")

    def _on_distributor_changed(self, dist_name: str):
        spec = DISTRIBUTOR_SPECS.get(dist_name)
        if not spec:
            return
        self.lbl_distro_spec.setText(
            f"Spec ({dist_name}): {spec['lufs']:.1f} LUFS | <= {spec['tp']:.1f} dBTP | "
            f"{spec['sr']} Hz {spec['bit_depth']} {spec['format']} | Art: {spec['art_px']} — {spec['notes']}"
        )
        # Auto-align Mastering Target combo when relevant
        if spec["lufs"] <= -15.5:
            self.combo_target_preset.setCurrentText("Apple Digital Masters (-16.0 LUFS)")
        elif spec["lufs"] >= -13.0:
            self.combo_target_preset.setCurrentText("Suno Master (-13.0 LUFS)")
        else:
            self.combo_target_preset.setCurrentText("All 25 Distributors Universal (-14.0 LUFS)")

    def _run_distro_qc_check(self):
        target_path = self.current_master_path if (self.current_master_path and Path(self.current_master_path).exists()) else self.current_input_path
        if not target_path or not Path(target_path).exists():
            self.lbl_status.setText("⚠️ Please add or select an audio track to run Distribution QC.")
            return

        dist_name = self.combo_distributor.currentText()
        qc = AudioMasteringEngine.validate_distribution_qc(target_path, dist_name)
        lines = [
            f"=== {dist_name} Automated QC Report ({'PASSED' if qc['qc_passed'] else 'NEEDS MASTER FIX'}) — Score: {qc['qc_score']}/100 ==="
        ]
        for chk in qc["checks"]:
            icon = "[PASS]" if chk["passed"] else "[FIX ]"
            lines.append(f"  {icon} {chk['name']} : {chk['value']}")
        self.txt_distro_qc.setText("\n".join(lines))
        self.lbl_status.setText(f"🛡️ QC Check ({dist_name}): {qc['qc_score']}/100 ({'PASSED' if qc['qc_passed'] else 'Click Build Pack to auto-fix'})")

    def _build_distribution_release_pack(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or load a track before building the Distribution Pack.")
            return

        out_root = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        dist_name = self.combo_distributor.currentText()
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        meta = {
            "artist": self.txt_dist_artist.text().strip() or "SMG Studio Artist",
            "composer": self.txt_dist_composer.text().strip() or "SMG Studio Songwriter",
            "isrc": self.txt_dist_isrc.text().strip(),
            "upc": self.txt_dist_upc.text().strip(),
            "explicit": self.combo_dist_explicit.currentText(),
            "ai_disclosure": (
                self.combo_dist_ai_disclosure.currentText()
                if hasattr(self, "combo_dist_ai_disclosure")
                else "AI-Assisted (Paid Commercial License)"
            ),
            "genre": self.txt_musical_theme.toPlainText().strip(),
        }
        params = self._collect_dsp_params()

        self.btn_build_distro_pack.setEnabled(False)
        self.progress_bar.setValue(10)
        self.lbl_status.setText(f"🚀 Building All-25 Distribution Pack ({dist_name})...")

        self.distro_worker = DistroPackWorker(self.current_input_path, str(out_root), title, dist_name, meta, params)
        self.distro_worker.progress_updated.connect(self._on_master_progress)
        self.distro_worker.pack_completed.connect(self._on_distro_pack_done)
        self.distro_worker.pack_failed.connect(self._on_master_failed)
        self.distro_worker.start()

    def _on_distro_pack_done(self, res: dict):
        self.btn_build_distro_pack.setEnabled(True)
        self.progress_bar.setValue(100)
        qc = res["qc"]
        self.current_master_path = res["wav_24"]
        lines = [
            f"✅ EXPORTED ALL-25 DISTRIBUTION PACK: {Path(res['pack_dir']).name}",
            f"  • 24-bit Distributor Master : {Path(res['wav_24']).name} ({qc['lufs']:.1f} LUFS / {qc['true_peak']:.2f} dBTP)",
            f"  • 16-bit CD / Store WAV     : {Path(res['wav_16']).name}",
            f"  • Instrumental Sync Mix     : {Path(res['wav_inst']).name}",
            f"  • DDEX Sheet & QC Cert      : {Path(res['csv_path']).name} + {Path(res['cert_path']).name}",
            f"  • QC Score                  : {qc['qc_score']}/100 ({'100% READY FOR ALL 25 DISTRIBUTORS' if qc['qc_passed'] else 'REVIEW'})",
        ]
        self.txt_distro_qc.setText("\n".join(lines))
        self.lbl_status.setText(f"✅ Distribution Pack Ready: {res['pack_dir']}")

    # ── FL Studio Editions Modules & Chain Presets ──

    def _update_eq_badges(self):
        if hasattr(self, "eq_curve_widget"):
            mode_short = self.combo_eq_mode.currentText().split("(")[0].strip()
            lin_p = self.chk_linear_phase_eq.isChecked() if hasattr(self, "chk_linear_phase_eq") else False
            hq = self.chk_eq_hq.isChecked() if hasattr(self, "chk_eq_hq") else False
            self.eq_curve_widget.set_eq_badges(lin_p, mode_short, eq_hq=hq)

    def _on_maximus_solo_clicked(self, band_name: str):
        if hasattr(self, "combo_maximus_solo"):
            self.combo_maximus_solo.blockSignals(True)
            self.combo_maximus_solo.setCurrentText("Full" if band_name == "None" else band_name)
            self.combo_maximus_solo.blockSignals(False)
        self.lbl_status.setText(f"FL Maximus Monitor: {'Full Mix' if band_name == 'None' else f'SOLO {band_name} Band'}")

    def _sync_maximus_widget(self):
        if not hasattr(self, "maximus_widget"):
            return
        solo_txt = self.combo_maximus_solo.currentText() if hasattr(self, "combo_maximus_solo") else "Full"
        self.maximus_widget.set_telemetry(
            thresholds={
                "LOW": float(self.spin_max_low_th.value()),
                "MID": float(self.spin_max_mid_th.value()),
                "HIGH": float(self.spin_max_high_th.value()),
            },
            solo_band="None" if solo_txt == "Full" else solo_txt,
        )

    def _on_convolver_preset_changed(self, preset_name: str):
        if "Custom" in preset_name:
            self._browse_custom_ir()
        elif "Off" not in preset_name and self.slider_reverb.value() < 6:
            self.slider_reverb.setValue(10)
        self.lbl_status.setText(f"Fruity Convolver IR: {preset_name}")

    def _browse_custom_ir(self):
        ir_file, _ = QFileDialog.getOpenFileName(
            self, "Select Studio Impulse Response (.wav)", "", "WAV Audio (*.wav)"
        )
        if ir_file and Path(ir_file).exists():
            self.convolver_ir_path = ir_file
            if self.slider_reverb.value() < 6:
                self.slider_reverb.setValue(12)
            self.lbl_status.setText(f"✓ Loaded Convolver Impulse: {Path(ir_file).name}")

    def _on_daw_chain_preset_changed(self, idx: int):
        name = self.combo_daw_chain_preset.currentText()
        prof = FL_EDITION_PROFILES.get(name)
        if prof:
            for i, val in enumerate(prof["eq_gains"]):
                if i < len(self.eq_slider_cols):
                    self.eq_slider_cols[i].slider_widget.setValue(int(val))
            self._sync_eq_sliders_to_curve()
            if hasattr(self, "chk_linear_phase_eq"):
                self.chk_linear_phase_eq.setChecked(bool(prof.get("linear_phase_eq", False)))
            if hasattr(self, "chk_eq_hq"):
                self.chk_eq_hq.setChecked(bool(prof.get("eq_hq_oversample", False)))
            if hasattr(self, "slider_maximus_sat"):
                self.slider_maximus_sat.setValue(int(prof.get("maximus_sat", 25)))
            if hasattr(self, "spin_max_xover_lo"):
                self.spin_max_xover_lo.setValue(int(prof.get("maximus_xover_lo", 140)))
            if hasattr(self, "spin_max_xover_hi"):
                self.spin_max_xover_hi.setValue(int(prof.get("maximus_xover_hi", 3500)))
            if hasattr(self, "spin_max_low_sep"):
                self.spin_max_low_sep.setValue(int(prof.get("maximus_low_sep", -50)))
            if hasattr(self, "spin_max_high_sep"):
                self.spin_max_high_sep.setValue(int(prof.get("maximus_high_sep", 20)))
            if hasattr(self, "slider_parallel_glue"):
                self.slider_parallel_glue.setValue(int(prof.get("parallel_glue_pct", 0)))
            if hasattr(self, "combo_soundgoodizer_mode") and prof.get("soundgoodizer_mode"):
                sg_m = str(prof["soundgoodizer_mode"]).upper()[:1]
                for i_sg in range(self.combo_soundgoodizer_mode.count()):
                    if self.combo_soundgoodizer_mode.itemText(i_sg).startswith(sg_m):
                        self.combo_soundgoodizer_mode.setCurrentIndex(i_sg)
                        break
            if hasattr(self, "slider_soundgoodizer"):
                self.slider_soundgoodizer.setValue(int(prof.get("soundgoodizer_amount", 0)))
            if hasattr(self, "slider_transient_attack"):
                self.slider_transient_attack.setValue(int(prof.get("transient_attack", 15)))
            if hasattr(self, "slider_transient_sustain"):
                self.slider_transient_sustain.setValue(int(prof.get("transient_sustain", 0)))
            self.slider_deharsh.setValue(int(prof.get("deharsh", 70)))
            self.slider_debox.setValue(int(prof.get("debox", 80)))
            if hasattr(self, "slider_deesser") and "deesser" in prof:
                self.slider_deesser.setValue(int(prof["deesser"]))
            if hasattr(self, "slider_exciter") and "exciter" in prof:
                self.slider_exciter.setValue(int(prof["exciter"]))
            if hasattr(self, "combo_human_voice_preset") and prof.get("human_voice_preset"):
                hv_name = str(prof["human_voice_preset"])
                if self.combo_human_voice_preset.findText(hv_name) >= 0:
                    self.combo_human_voice_preset.blockSignals(True)
                    self.combo_human_voice_preset.setCurrentText(hv_name)
                    self.combo_human_voice_preset.blockSignals(False)
            if hasattr(self, "slider_human_warmth") and "human_warmth" in prof:
                self.slider_human_warmth.setValue(int(prof["human_warmth"]))
            if hasattr(self, "slider_human_demetal") and "human_demetal" in prof:
                self.slider_human_demetal.setValue(int(prof["human_demetal"]))
            if hasattr(self, "slider_tube_mic") and "tube_mic" in prof:
                self.slider_tube_mic.setValue(int(prof["tube_mic"]))
            self.slider_width.setValue(int(prof.get("width", 125)))
            self.slider_reverb.setValue(int(prof.get("reverb", 8)))
            if hasattr(self, "combo_convolver_preset"):
                self.combo_convolver_preset.setCurrentText(str(prof.get("convolver", "Off (Early Reflections)")))
            self.slider_tape.setValue(int(prof.get("tape", 25)))
            if hasattr(self, "slider_vocal_pocket"):
                self.slider_vocal_pocket.setValue(int(prof.get("vocal_pocket_duck", 55)))
            if hasattr(self, "slider_bass_weight"):
                self.slider_bass_weight.setValue(int(prof.get("analog_bass_weight", 30)))
            self.slider_soft_clip.setValue(int(prof.get("soft_clip", 25)))
            if hasattr(self, "spin_soft_clip_thresh_db"):
                self.spin_soft_clip_thresh_db.setValue(float(prof.get("soft_clip_thresh_db", -3.0)))
            tgt = str(prof.get("target_preset", ""))
            if tgt and tgt in MASTERING_TARGETS:
                self.combo_target_preset.setCurrentText(tgt)
            if "Karaoke" in name:
                self.combo_vocal_focus.setCurrentIndex(2)
            elif "Khmer" in name:
                self.combo_vocal_focus.setCurrentIndex(1)
            else:
                self.combo_vocal_focus.setCurrentIndex(0)
        self.lbl_status.setText(f"Loaded FL Chain Preset: {name}")

    def _reset_all_dsp_controls(self):
        self._suppress_auto_render = True
        try:
            self.combo_daw_chain_preset.setCurrentIndex(0)
            self._on_daw_chain_preset_changed(0)
            if hasattr(self, "eq_curve_widget"):
                self.eq_curve_widget.reset_band_freqs_qs()
                default_lbls = ["30 Hz", "90 Hz", "250 Hz", "480 Hz", "1.8 kHz", "4.5 kHz", "12 kHz"]
                for col, lbl in zip(getattr(self, "eq_slider_cols", []), default_lbls):
                    if hasattr(col, "freq_label"):
                        col.freq_label.setText(lbl)
            if hasattr(self, "chk_eq_hq"):
                self.chk_eq_hq.setChecked(False)
            if hasattr(self, "spin_shaper_mid_db"):
                self.spin_shaper_mid_db.setValue(0.0)
            if hasattr(self, "spin_shaper_side_db"):
                self.spin_shaper_side_db.setValue(0.0)
            if hasattr(self, "spin_shaper_delay_ms"):
                self.spin_shaper_delay_ms.setValue(0.0)
            self.slider_dephase.setValue(50)
            self.slider_exciter.setValue(35)
            if hasattr(self, "btn_bypass_all"):
                self.btn_bypass_all.blockSignals(True)
                self.btn_bypass_all.setChecked(False)
                self.btn_bypass_all.setText("🔇 Bypass All")
                self.btn_bypass_all.setStyleSheet(
                    "font-size: 8.5px; font-weight: 800; padding: 1px 7px; border-radius: 4px;"
                )
                self.btn_bypass_all.blockSignals(False)
            self._pre_bypass_all_states = None
            for chk_name in ["chk_mod_eq", "chk_mod_deai", "chk_mod_human_vocal", "chk_mod_maximus", "chk_mod_trans", "chk_mod_stereo", "chk_mod_limiter"]:
                if hasattr(self, chk_name):
                    getattr(self, chk_name).setChecked(True)
            if hasattr(self, "combo_monitor_mode"):
                self.combo_monitor_mode.setCurrentText("Stereo")
            if hasattr(self, "combo_sample_rate"):
                self.combo_sample_rate.setCurrentIndex(0)
            if hasattr(self, "chk_trim_head"):
                self.chk_trim_head.setChecked(True)
            if hasattr(self, "chk_trim_tail"):
                self.chk_trim_tail.setChecked(True)
            if hasattr(self, "chk_album_consistency"):
                self.chk_album_consistency.setChecked(True)
            self._manual_trim_edited = False
        finally:
            self._suppress_auto_render = False
        self.lbl_status.setText("✓ Reset all FL Studio DSP modules to factory Suno Pro defaults.")

    def _on_target_preset_changed(self, preset_name: str):
        tgt = MASTERING_TARGETS.get(preset_name)
        if tgt and 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            tr["target_lufs"] = tgt["lufs"]
            self.card_lufs.findChild(QLabel, "valLabel").setText(f"{tr['lufs']:.1f} -> {tgt['lufs']:.1f}")
            self._refresh_table()

    def _start_1click_auto_all(self):
        self.batch_queue_indices = [i for i, tr in enumerate(self.tracks) if tr.get("checked", True)]
        if not self.batch_queue_indices:
            self.lbl_status.setText("⚠️ No tracks selected in queue. Please add audio or drag-and-drop tracks.")
            return

        self.batch_running = True
        self._process_next_batch_track()

    def _process_next_batch_track(self):
        if not self.batch_queue_indices or not self.batch_running:
            self.batch_running = False
            self.lbl_status.setText("AI Analysis & Auto-Mastering complete!")
            self.btn_ribbon_auto_all.setEnabled(True)
            self.btn_1click_big.setEnabled(True)
            self.btn_stop_auto.setEnabled(False)
            return

        idx = self.batch_queue_indices.pop(0)
        self._select_track(idx)
        if 0 <= idx < len(self.tracks) and not self.tracks[idx].get("analysis"):
            self._analyze_current_track()
        self._render_master_b()

    def _stop_batch(self):
        self.batch_running = False
        if self.worker and self.worker.isRunning():
            self.worker.terminate()
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_stop_auto.setEnabled(False)
        self.lbl_status.setText("Batch processing stopped.")

    def _export_batch_quality_report(self):
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = out_dir / "SMG_Mastering_Quality_Report.csv"
        try:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Track Title", "BPM", "Key", "Original LUFS", "Master LUFS", "Studio Score", "Status", "Output File"])
                for tr in self.tracks:
                    writer.writerow([
                        tr["title"], tr["bpm"], tr["key"],
                        f"{tr['lufs']:.1f}", f"{tr.get('target_lufs', -13.0):.1f}",
                        tr["score"], tr["status"], tr.get("master_path", "")
                    ])
            self.lbl_status.setText(f"✓ Exported Mastering Quality Report: {csv_path.name}")
        except Exception as e:
            self.lbl_status.setText(f"Report export error: {e}")

    # ── Export & Studio Bridge Handlers ──

    def _auto_trim_current(self):
        if not self.current_input_path:
            self.lbl_status.setText("⚠️ No track loaded to trim.")
            return
        try:
            data, sr = AudioMasteringEngine.load_audio(self.current_input_path)
            head_s, tail_s = AudioMasteringEngine.detect_silence(data, sr)
            dur = len(data) / sr
            self.waveform_pane.canvas.set_trim_points(head_s, max(0.5, dur - tail_s))
            self.spin_trim_in.setValue(round(head_s, 2))
            self.spin_trim_out.setValue(round(max(0.5, dur - tail_s), 2))
            self._manual_trim_edited = True
            self.card_silence.findChild(QLabel, "valLabel").setText(f"{head_s:.2f}s / {tail_s:.2f}s")
            self.lbl_status.setText(f"✓ Auto-Trim configured: IN={head_s:.2f}s, Tail Cut={tail_s:.2f}s")
        except Exception as e:
            self.lbl_status.setText(f"Auto-trim error: {e}")

    def _match_reference_track(self, ref_path: Optional[str] = None):
        """Matches the 7-Band FL Parametric EQ 2 and loudness target to a commercial reference track."""
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.load_demo_suno_track()

        if not ref_path:
            ref_path, _ = QFileDialog.getOpenFileName(
                self, "Select Commercial Reference Track (.mp3 / .wav / .flac)", "",
                "Audio Files (*.mp3 *.wav *.flac *.m4a *.ogg)"
            )
        if not ref_path or not Path(ref_path).exists():
            return

        try:
            match_res = AudioMasteringEngine.compute_reference_eq_match(self.current_input_path, ref_path)
            gains = match_res["eq_gains"]
            for idx, g_val in enumerate(gains[:len(self.eq_slider_cols)]):
                self.eq_slider_cols[idx].slider_widget.setValue(g_val)
            self._sync_eq_sliders_to_curve()
            if hasattr(self, "eq_curve_widget") and match_res.get("ref_spectrum_db") is not None:
                self.eq_curve_widget.set_reference_spectrum_data(match_res["ref_spectrum_db"])
            if hasattr(self, "lbl_ref_match_status"):
                self.lbl_ref_match_status.setText(
                    f"✓ Matched Reference: {match_res['ref_name']} ({match_res['ref_lufs']:.1f} LUFS / {match_res['ref_tp']:.1f} dBTP | {match_res['ref_bpm']} BPM)"
                )
            self.lbl_status.setText(
                f"🎯 Matched 7-Band FL Parametric EQ 2 & Loudness to Reference: {match_res['ref_name']} ({match_res['ref_lufs']:.1f} LUFS)"
            )
        except Exception as e:
            self.lbl_status.setText(f"Reference match error: {e}")

    def _export_format(self, fmt: str):
        if fmt == "mp3":
            self.combo_format.setCurrentIndex(3)
        else:
            self.combo_format.setCurrentIndex(0)
        self._render_master_b()

    def _export_instrumental_backing_wav(self):
        """Export a 24-bit Stereo Instrumental Backing WAV (center vocal reduced) for DAW live vocal recording."""
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please select or import an audio track first.")
            return
        if self.worker and self.worker.isRunning():
            self.lbl_status.setText("⏳ Another mastering task is running — please wait a moment.")
            return
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Track"
        out_path = out_dir / f"{safe}_Instrumental_Backing_24bit.wav"

        params = self._collect_dsp_params()
        params["vocal_focus_mode"] = "Instrumental Focus (Karaoke Vocal Cut)"
        params["bit_depth"] = "24-bit"
        meta = dict(params.get("metadata") or {})
        meta["title"] = f"{title} (Instrumental Backing)"
        params["metadata"] = meta

        self.progress_bar.setValue(10)
        self.lbl_status.setText(f"🎤 Exporting 24-bit Instrumental Backing WAV: {out_path.name}...")
        self._release_player_source()
        self.worker = MasterWorker(self.current_input_path, str(out_path), params)
        self.worker.progress_updated.connect(self._on_master_progress)
        self.worker.master_completed.connect(
            lambda res: (
                self.progress_bar.setValue(100),
                self.lbl_status.setText(f"✅ Saved 24-bit Instrumental Backing WAV: {Path(res['output_path']).name}"),
            )
        )
        self.worker.master_failed.connect(self._on_master_failed)
        self.worker.start()

    def _toggle_record_live_vocal(self, checked: bool):
        """Record a live human vocal take via Windows MCI MelodyRecorder while monitoring backing."""
        if self._live_vocal_recorder is None:
            from app.melody_recorder import MelodyRecorder
            self._live_vocal_recorder = MelodyRecorder(self)
            self._live_vocal_recorder.recording_tick.connect(
                lambda sec: self.lbl_human_vocal_status.setText(f"🔴 Recording Live Vocal... {sec // 60:02d}:{sec % 60:02d}")
            )
            self._live_vocal_recorder.error_occurred.connect(
                lambda err: (
                    self.btn_rec_live_vocal.setChecked(False),
                    self.btn_rec_live_vocal.setText("🎙️ Record Live Vocal"),
                    self.lbl_human_vocal_status.setText(f"⚠️ Mic error: {err}"),
                )
            )

        if checked:
            if self._live_vocal_recorder.start_recording():
                self.btn_rec_live_vocal.setText("⏹ Stop Vocal Take")
                self.lbl_human_vocal_status.setText("🔴 Recording Live Vocal... (use headphones for clean backing monitor)")
                if self.current_input_path and Path(self.current_input_path).exists():
                    try:
                        self.player.setSource(QUrl.fromLocalFile(self.current_input_path))
                        self.player.play()
                    except Exception:
                        pass
            else:
                self.btn_rec_live_vocal.setChecked(False)
        else:
            try:
                self.player.stop()
            except Exception:
                pass
            title = self.txt_active_title.text().strip() or "LiveVocal"
            saved_wav = self._live_vocal_recorder.stop_recording(song_title=title)
            self.btn_rec_live_vocal.setText("🎙️ Record Live Vocal")
            if saved_wav and Path(saved_wav).exists():
                self.human_vocal_stem_path = saved_wav
                self.btn_mix_human_vocal.setEnabled(True)
                self.lbl_human_vocal_status.setText(f"✅ Captured Live Vocal: {Path(saved_wav).name} — click 'Mix Vocal -> Master'")
            else:
                self.lbl_human_vocal_status.setText("⚠️ No vocal take saved.")

    def _load_human_vocal_stem(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Recorded Human Vocal Stem", "", "Audio Files (*.wav *.mp3 *.flac *.m4a)"
        )
        if path and Path(path).exists():
            self.human_vocal_stem_path = path
            self.btn_mix_human_vocal.setEnabled(True)
            self.lbl_human_vocal_status.setText(f"🎤 Vocal Stem Ready: {Path(path).name}")

    def _auto_align_vocal_offset(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Load a backing track first before auto-aligning vocal offset.")
            return
        if not self.human_vocal_stem_path or not Path(self.human_vocal_stem_path).exists():
            self.lbl_status.setText("⚠️ Record or load a human vocal stem first before auto-aligning.")
            return
        try:
            est_ms = AudioMasteringEngine.estimate_vocal_offset_ms(
                self.current_input_path, self.human_vocal_stem_path, max_lag_ms=600
            )
            self.spin_vocal_offset_ms.setValue(int(est_ms))
            self.lbl_human_vocal_status.setText(f"⚡ Auto-Aligned Vocal Offset: {est_ms:+d} ms")
            self.lbl_status.setText(f"⚡ Cross-correlation aligned live vocal offset to {est_ms:+d} ms")
        except Exception as e:
            self.lbl_status.setText(f"⚠️ Auto-align error: {e}")

    def _mix_human_vocal_and_load(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please load a backing/instrumental track in Mode 6 first.")
            return
        if not self.human_vocal_stem_path or not Path(self.human_vocal_stem_path).exists():
            self.lbl_status.setText("⚠️ Record or load a human vocal stem first.")
            return

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Track"
        out_path = out_dir / f"{safe}_HumanVocal_Mix_24bit.wav"

        if hasattr(self, "combo_dist_ai_disclosure"):
            self.combo_dist_ai_disclosure.setCurrentText("Human Vocal + AI Instrumental (Hybrid)")

        meta = dict(self._collect_dsp_params().get("metadata") or {})
        meta["title"] = title
        meta["ai_disclosure"] = "Human Vocal + AI Instrumental (Hybrid)"

        self.btn_mix_human_vocal.setEnabled(False)
        self.lbl_status.setText(f"🎛️ Mixing Human Vocal over backing -> {out_path.name}...")
        self.vocal_mix_worker = VocalMixWorker(
            backing_path=self.current_input_path,
            vocal_path=self.human_vocal_stem_path,
            output_path=str(out_path),
            vocal_gain_db=float(self.spin_vocal_gain_db.value()),
            backing_gain_db=-1.5,
            vocal_offset_ms=float(self.spin_vocal_offset_ms.value()),
            reduce_orig_vocal=self.chk_reduce_orig_vocal.isChecked(),
            doubler_pct=float(self.spin_vocal_doubler_pct.value()) if hasattr(self, "spin_vocal_doubler_pct") else 35.0,
            metadata=meta,
        )
        self.vocal_mix_worker.mix_completed.connect(self._on_vocal_mix_done)
        self.vocal_mix_worker.mix_failed.connect(
            lambda err: (
                self.btn_mix_human_vocal.setEnabled(True),
                self.lbl_status.setText(f"⚠️ Vocal mix error: {err}"),
            )
        )
        self.vocal_mix_worker.start()

    def _on_vocal_mix_done(self, res: dict):
        self.btn_mix_human_vocal.setEnabled(True)
        out_p = str(res.get("output_path") or "")
        if out_p and Path(out_p).exists():
            self.add_track_file(out_p, auto_select=True)
            self.lbl_human_vocal_status.setText(f"✅ Hybrid Mix Loaded: {Path(out_p).name} — Ready to Master!")
            self.lbl_status.setText(f"✅ Mixed Human Vocal + Backing ({res.get('lufs', -16.0):.1f} LUFS). Click '1-CLICK AUTO ALL' to finalize master.")

    def _browse_output_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Mastering Output Directory", self.txt_output_dir.text())
        if folder:
            self.txt_output_dir.setText(folder)

    def _open_output_folder(self):
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def _send_to_lyric_editor(self):
        target = self.current_master_path if self.current_master_path else self.current_input_path
        if target and Path(target).exists():
            self.send_to_editor_requested.emit(target)
        else:
            self.lbl_status.setText("⚠️ Please import or master a track first before sending to Lyric Editor.")

    def _on_ui_lang_changed(self, lang_txt: str):
        if "Khmer" in lang_txt:
            self.combo_title_lang.setCurrentText("Khmer (ខ្មែរ)")
        elif "Bilingual" in lang_txt:
            self.combo_title_lang.setCurrentText("Bilingual (KH + EN)")
        else:
            self.combo_title_lang.setCurrentText("Auto")
        self._generate_ai_titles()

    def _on_ai_hub_clicked(self):
        parent_win = self.window()
        if hasattr(parent_win, "_open_settings"):
            parent_win._open_settings()
        else:
            self.open_settings_requested.emit()

    # ── 5-Theme Adaptive Styling ──

    def apply_theme(self, theme_name: str):
        self.current_theme = theme_name
        t = get_theme(theme_name)
        is_dark = t.get("is_dark", True)

        bg_win = t.get("bg_window", "#080c14")
        bg_card = t.get("bg_card", "#0e1526")
        bg_inp = t.get("bg_input", "#0a101d")
        border = t.get("border", "#1e293b")
        txt_pri = t.get("text_primary", "#f8fafc")
        txt_sec = t.get("text_secondary", "#94a3b8")
        accent = t.get("accent", "#38bdf8")

        self.waveform_pane.canvas.apply_theme(t)
        self.waveform_pane.meter.apply_theme(t)
        if hasattr(self, "horiz_meter"):
            self.horiz_meter.apply_theme(t)
        if hasattr(self, "eq_curve_widget"):
            self.eq_curve_widget.apply_theme(t)
        if hasattr(self, "phase_meter"):
            self.phase_meter.apply_theme(t)
        if hasattr(self, "maximus_widget"):
            self.maximus_widget.apply_theme(t)
        if hasattr(self, "limiter_graph"):
            self.limiter_graph.apply_theme(t)
        if hasattr(self, "vectorscope"):
            self.vectorscope.apply_theme(t)
        if hasattr(self, "ribbon_tile_buttons"):
            for rbtn in self.ribbon_tile_buttons:
                rbtn.apply_theme(is_dark)

        btn_bg = t.get("bg_btn", "#151f38") if is_dark else "#ffffff"
        btn_hover = t.get("bg_btn_hover", "#1e2d4f") if is_dark else "#f1f5f9"

        self.setStyleSheet(f"""
            QWidget#audioMasteringView {{
                background-color: {bg_win};
                color: {txt_pri};
            }}
            QFrame#masterHeaderCard, QFrame#masterLeftPanel, QFrame#masterRightPanel, QFrame#masterStatusFooter {{
                background-color: {bg_card};
                border: 1px solid {border};
                border-radius: 7px;
            }}
            QFrame#masterStatCard {{
                background-color: {bg_inp if is_dark else '#ffffff'};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QGroupBox {{
                background-color: {bg_card};
                border: 1px solid {border};
                border-radius: 6px;
                margin-top: 12px;
                padding-top: 8px;
                color: {txt_pri};
                font-weight: 800;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 8px;
                padding: 0 4px;
                color: {accent if is_dark else '#0f172a'};
            }}
            QTableWidget, QListWidget {{
                background-color: {bg_inp if is_dark else '#ffffff'};
                color: {txt_pri};
                border: 1px solid {border};
                gridline-color: {border};
                font-size: 10px;
                border-radius: 5px;
            }}
            QListWidget::item:selected, QTableWidget::item:selected {{
                background-color: rgba(37, 99, 235, 0.22);
                color: {txt_pri};
            }}
            QHeaderView::section {{
                background-color: {bg_card if is_dark else '#f1f5f9'};
                color: {txt_sec if is_dark else '#334155'};
                font-size: 9px;
                font-weight: 800;
                border: 1px solid {border};
                padding: 2px 2px;
            }}
            QTabWidget::pane {{
                border: 1px solid {border};
                background-color: {bg_card};
                border-radius: 6px;
            }}
            QTabBar::tab {{
                background-color: {bg_inp if is_dark else '#e2e8f0'};
                color: {txt_sec if is_dark else '#475569'};
                padding: 5px 11px;
                font-size: 10px;
                font-weight: 800;
                border: 1px solid {border};
                border-bottom: none;
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background-color: {bg_card if is_dark else '#ffffff'};
                color: {accent if is_dark else '#2563eb'};
                border-bottom: 2px solid {accent if is_dark else '#2563eb'};
            }}
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
                background-color: {bg_inp if is_dark else '#ffffff'};
                color: {txt_pri};
                border: 1px solid {border};
                border-radius: 4px;
                padding: 3px 6px;
            }}
            QPushButton {{
                background-color: {btn_bg};
                color: {txt_pri};
                border: 1px solid {border};
                border-radius: 4px;
                padding: 4px 8px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
                border-color: {accent};
            }}
            QLabel {{
                color: {txt_pri};
                background: transparent;
            }}
            QCheckBox {{
                color: {txt_pri};
            }}
        """)
