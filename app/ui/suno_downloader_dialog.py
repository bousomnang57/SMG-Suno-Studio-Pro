"""
Suno Downloader Studio Dialog:
Inspired by UseSuno (usesuno.com/tools/downloader).
Download any public Suno song or Hook as MP3, Lossless Studio WAV, Original audio stream,
MP4 video, or HD cover art. Decryption, audio decoding, and format conversion complete 100% locally.
Supports Single Track / Hook mode, Bulk Downloader (up to 20 links), and Suno Playlist / Album extraction.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QPushButton,
    QComboBox, QCheckBox, QProgressBar, QFrame, QTextEdit, QFileDialog, QApplication,
    QMessageBox, QTabWidget, QWidget, QTableWidget, QTableWidgetItem, QHeaderView
)
from PyQt6.QtCore import Qt, pyqtSignal, QUrl, QTimer, QThread
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput

from app.suno_downloader import (
    SUNO_REQUEST_HEADERS,
    SunoBulkDownloadWorker,
    SunoDownloadWorker,
    SunoLinkParser,
)
from app.ui.styles import get_theme


class SunoInspectWorker(QThread):
    """Background worker to resolve Suno link metadata and cover artwork thumbnail."""

    inspected = pyqtSignal(str, dict, bytes)  # (input_url, metadata, cover_bytes)

    def __init__(self, input_url: str, parent=None):
        super().__init__(parent)
        self.input_url = input_url

    def run(self):
        meta = SunoLinkParser.fetch_metadata(self.input_url)
        img_bytes = b""
        img_urls = list(meta.get("image_urls") or [])
        if meta.get("image_url") and meta["image_url"] not in img_urls:
            img_urls.insert(0, str(meta["image_url"]))
        import urllib.request
        for iu in img_urls[:3]:
            try:
                req = urllib.request.Request(iu, headers=SUNO_REQUEST_HEADERS)
                with urllib.request.urlopen(req, timeout=6) as r:
                    data = r.read()
                    if data:
                        img_bytes = data
                        break
            except Exception:
                continue
        self.inspected.emit(self.input_url, meta, img_bytes)


class SunoLinkDownloadDialog(QDialog):
    """Studio Suno Downloader dialog matching usesuno.com/tools/downloader feature set."""

    load_into_editor_requested = pyqtSignal(str)  # audio_path
    load_into_master_requested = pyqtSignal(str)  # audio_path
    load_and_auto_master_requested = pyqtSignal(str)  # audio_path -> Mode 6 DK+TC+YT 1-Click Auto-All
    import_lyrics_requested = pyqtSignal(str, str)  # title, lyrics
    send_to_visual_requested = pyqtSignal(dict)  # formula/tags
    send_to_distro_requested = pyqtSignal(dict)  # title, artist, audio_path, cover_path, lyrics, style
    open_in_suno_browser_requested = pyqtSignal(str)  # song page_url

    def __init__(self, parent=None, theme_key: str = "obsidian", initial_url: str = ""):
        super().__init__(parent)
        self.theme_key = theme_key
        self.download_worker: Optional[SunoDownloadWorker] = None
        self.bulk_worker: Optional[SunoBulkDownloadWorker] = None
        self.inspect_worker: Optional[SunoInspectWorker] = None
        self.last_downloaded_path: str = ""
        self.last_assets: Dict[str, str] = {}
        self.current_metadata: Dict = {}

        # Audio preview player for auditioning stream before/after download
        self.preview_player = QMediaPlayer()
        self.preview_audio_output = QAudioOutput()
        self.preview_player.setAudioOutput(self.preview_audio_output)
        self.preview_player.playbackStateChanged.connect(self._on_preview_state_changed)
        self.preview_player.errorOccurred.connect(self._on_preview_error)

        self.setWindowTitle("📥 Suno Music Downloader — MP3, WAV, Original Audio, Video & Art")
        self.resize(840, 690)
        self.setMinimumSize(780, 620)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        self._init_ui()
        self.apply_theme(theme_key)

        if initial_url:
            self.txt_url.setText(initial_url)
            QTimer.singleShot(150, self._inspect_link)
        else:
            self._auto_paste_clipboard()

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        # ── 1. Top Header (UseSuno Brand styling) ──
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        lbl_logo = QLabel("🎵")
        lbl_logo.setStyleSheet("font-size: 26px;")
        header_row.addWidget(lbl_logo)

        h_col = QVBoxLayout()
        h_col.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.lbl_head_title = QLabel("Suno Downloader Studio")
        self.lbl_head_title.setStyleSheet("font-size: 15px; font-weight: 800;")
        title_row.addWidget(self.lbl_head_title)

        self.badge_unlimited = QLabel("♾️ Unlimited • 0 Credits")
        self.badge_unlimited.setObjectName("badgeUnlimited")
        self.badge_unlimited.setToolTip("Unlimited song downloads with zero monthly quotas, zero rate limits, and zero Suno generation credit usage.")
        title_row.addWidget(self.badge_unlimited)
        title_row.addStretch(1)
        h_col.addLayout(title_row)

        self.lbl_head_sub = QLabel("Download public Suno songs or Hooks cleanly as MP3, Lossless WAV, Original Audio, Lyrics & Cover Art.")
        self.lbl_head_sub.setWordWrap(True)
        self.lbl_head_sub.setStyleSheet("font-size: 10.5px; color: #94a3b8;")
        h_col.addWidget(self.lbl_head_sub)
        header_row.addLayout(h_col)
        header_row.addStretch(1)

        # Destination Folder Pill
        dest_pill = QHBoxLayout()
        dest_pill.setSpacing(4)
        self.lbl_dest_display = QLabel("📂 ~/.lyric_ai_writer/suno_downloads/")
        self.lbl_dest_display.setStyleSheet("font-size: 11px; color: #94a3b8; font-family: monospace;")
        dest_pill.addWidget(self.lbl_dest_display)

        self.btn_change_dest = QPushButton("📁")
        self.btn_change_dest.setFixedSize(26, 24)
        self.btn_change_dest.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_change_dest.setToolTip("Change save directory")
        self.btn_change_dest.clicked.connect(self._browse_dest_folder)
        dest_pill.addWidget(self.btn_change_dest)
        header_row.addLayout(dest_pill)

        root.addLayout(header_row)

        # ── 2. Mode Tabs (Single Song / Hook vs Bulk / Playlist) ──
        self.tabs = QTabWidget()
        self.tabs.setObjectName("sunoDlTabs")
        self.tabs.setUsesScrollButtons(False)

        # Tab 1: Single Song / Hook Downloader
        self.tab_single = QWidget()
        self._init_single_tab(self.tab_single)
        self.tabs.addTab(self.tab_single, "🎵 Single Song / Hook")

        # Tab 2: Bulk / Batch Downloader (Unlimited Tracks / Playlists)
        self.tab_bulk = QWidget()
        self._init_bulk_tab(self.tab_bulk)
        self.tabs.addTab(self.tab_bulk, "📑 Bulk & Playlist Downloader")

        root.addWidget(self.tabs, stretch=1)

        # ── 3. Bottom Global Status & Close ──
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        self.lbl_status = QLabel("Paste any Suno song/hook link and select format to download")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #94a3b8;")
        bottom_row.addWidget(self.lbl_status, stretch=1)

        self.btn_open_folder = QPushButton("📂 Open Folder")
        self.btn_open_folder.setFixedHeight(28)
        self.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_folder.clicked.connect(self._open_downloads_folder)
        bottom_row.addWidget(self.btn_open_folder)

        self.btn_close = QPushButton("Close")
        self.btn_close.setFixedHeight(28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self._on_close)
        bottom_row.addWidget(self.btn_close)

        root.addLayout(bottom_row)

    # ── Single Song / Hook Tab UI ──
    def _init_single_tab(self, parent: QWidget):
        layout = QVBoxLayout(parent)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # Input Row
        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.txt_url = QLineEdit()
        self.txt_url.setPlaceholderText("Paste Suno song or hook link (e.g. suno.com/song/..., suno.com/hook/..., or CDN)...")
        self.txt_url.setFixedHeight(34)
        self.txt_url.textChanged.connect(self._on_url_text_changed)
        self.txt_url.returnPressed.connect(lambda: self._trigger_download("mp3"))
        input_row.addWidget(self.txt_url, stretch=1)

        self.btn_paste = QPushButton("📋 Paste")
        self.btn_paste.setFixedHeight(34)
        self.btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste.clicked.connect(self._paste_from_clipboard)
        input_row.addWidget(self.btn_paste)

        self.btn_inspect = QPushButton("🔍 Inspect")
        self.btn_inspect.setFixedHeight(34)
        self.btn_inspect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inspect.clicked.connect(self._inspect_link)
        input_row.addWidget(self.btn_inspect)
        layout.addLayout(input_row)

        # ── Responsive Song Card (Inspired by UseSuno card design) ──
        self.card_frame = QFrame()
        self.card_frame.setObjectName("sunoSongCard")
        cf_layout = QVBoxLayout(self.card_frame)
        cf_layout.setContentsMargins(12, 10, 12, 10)
        cf_layout.setSpacing(8)

        card_top = QHBoxLayout()
        card_top.setSpacing(12)

        # Artwork / Play Audition Box
        self.art_box = QFrame()
        self.art_box.setFixedSize(96, 96)
        self.art_box.setStyleSheet("background: #0f172a; border-radius: 8px; border: 1px solid #334155;")
        art_layout = QVBoxLayout(self.art_box)
        art_layout.setContentsMargins(0, 0, 0, 0)
        art_layout.setSpacing(0)

        self.lbl_art = QLabel("🎵")
        self.lbl_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_art.setStyleSheet("font-size: 32px;")
        art_layout.addWidget(self.lbl_art, stretch=1)

        self.btn_audition_stream = QPushButton("▶ Audition")
        self.btn_audition_stream.setFixedHeight(22)
        self.btn_audition_stream.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_audition_stream.setStyleSheet("font-size: 11px; font-weight: 700; padding: 0 2px; background: rgba(0,0,0,0.7); color: #38bdf8; border: none; border-bottom-left-radius: 8px; border-bottom-right-radius: 8px;")
        self.btn_audition_stream.clicked.connect(self._toggle_stream_preview)
        art_layout.addWidget(self.btn_audition_stream)
        card_top.addWidget(self.art_box)

        # Track Info Column
        meta_col = QVBoxLayout()
        meta_col.setSpacing(3)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self.lbl_title = QLabel("Ready to inspect Suno track or hook")
        self.lbl_title.setStyleSheet("font-size: 13.5px; font-weight: 800;")
        title_row.addWidget(self.lbl_title, stretch=1)

        self.badge_type = QLabel("🎵 Song")
        self.badge_type.setStyleSheet("font-size: 11px; font-weight: 800; padding: 2px 6px; border-radius: 4px; background: #1e293b; color: #38bdf8;")
        title_row.addWidget(self.badge_type)
        meta_col.addLayout(title_row)

        self.lbl_artist = QLabel("Artist: - • Engine: Suno v4 • Duration: 0:00")
        self.lbl_artist.setStyleSheet("font-size: 10px; color: #94a3b8; font-weight: 600;")
        meta_col.addWidget(self.lbl_artist)

        self.lbl_style = QLabel("Style / Mood: -")
        self.lbl_style.setStyleSheet("font-size: 10px; color: #a855f7; font-weight: 600;")
        self.lbl_style.setWordWrap(True)
        meta_col.addWidget(self.lbl_style)

        card_top.addLayout(meta_col, stretch=1)
        cf_layout.addLayout(card_top)

        # Lyrics & Prompt Box
        self.txt_lyrics = QTextEdit()
        self.txt_lyrics.setReadOnly(True)
        self.txt_lyrics.setFixedHeight(80)
        self.txt_lyrics.setPlaceholderText("Lyrics or prompt will appear here once inspected...")
        self.txt_lyrics.setStyleSheet("font-size: 10px; font-family: 'Consolas', monospace;")
        cf_layout.addWidget(self.txt_lyrics)

        layout.addWidget(self.card_frame)

        # ── 1-Click Format Chips (Inspired by UseSuno download format options) ──
        chips_frame = QFrame()
        chips_frame.setObjectName("sunoChipsFrame")
        cp_layout = QVBoxLayout(chips_frame)
        cp_layout.setContentsMargins(8, 8, 8, 8)
        cp_layout.setSpacing(6)

        chips_hdr = QHBoxLayout()
        chips_hdr.setSpacing(6)
        lbl_chips_head = QLabel("⚡ 1-Click Fast Public Download (♾️ No Login Needed • 0 Credits):")
        lbl_chips_head.setStyleSheet("font-size: 10.5px; font-weight: 700; color: #38bdf8;")
        chips_hdr.addWidget(lbl_chips_head, stretch=1)

        self.combo_wav_sr = QComboBox()
        self.combo_wav_sr.setFixedHeight(22)
        self.combo_wav_sr.addItem("48 kHz 24-bit WAV (YouTube/TuneCore)", 48000)
        self.combo_wav_sr.addItem("44.1 kHz 24-bit WAV (Universal)", 44100)
        self.combo_wav_sr.setToolTip("Sample rate used when exporting Studio WAV & Hook WAV")
        chips_hdr.addWidget(self.combo_wav_sr)

        self.chk_auto_master = QCheckBox("🎛️ Auto-Send → Mode 6")
        self.chk_auto_master.setChecked(False)
        self.chk_auto_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_master.setStyleSheet("font-size: 10px; font-weight: 700; color: #10b981;")
        self.chk_auto_master.setToolTip("Automatically load downloaded WAV/MP3 straight into Mode 6 Pro Mastering Studio")
        chips_hdr.addWidget(self.chk_auto_master)

        self.chk_auto_master_dk_tc_yt = QCheckBox("🛡️ Auto-Master DK+TC+YT")
        self.chk_auto_master_dk_tc_yt.setChecked(False)
        self.chk_auto_master_dk_tc_yt.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_master_dk_tc_yt.setStyleSheet("font-size: 10px; font-weight: 700; color: #38bdf8;")
        self.chk_auto_master_dk_tc_yt.setToolTip(
            "Automatically run Mode 6 DistroKid + TuneCore + YouTube Safe (-14 LUFS / -1.2 dBTP / 48kHz)\n"
            "mastering after download finishes (keeps Content ID OFF unless 100% human-recorded)"
        )
        self.chk_auto_master_dk_tc_yt.toggled.connect(
            lambda checked: self.chk_auto_master.setChecked(True) if checked else None
        )
        chips_hdr.addWidget(self.chk_auto_master_dk_tc_yt)
        cp_layout.addLayout(chips_hdr)

        grid = QGridLayout()
        grid.setSpacing(6)

        self.btn_dl_mp3 = QPushButton("🎵 MP3 (320k)")
        self.btn_dl_mp3.setFixedHeight(30)
        self.btn_dl_mp3.setToolTip("Download high-quality master MP3 audio")
        self.btn_dl_mp3.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_mp3.clicked.connect(lambda: self._trigger_download("mp3"))
        grid.addWidget(self.btn_dl_mp3, 0, 0)

        self.btn_dl_wav = QPushButton("🎚️ Lossless WAV")
        self.btn_dl_wav.setFixedHeight(30)
        self.btn_dl_wav.setToolTip("Convert locally to pristine uncompressed PCM Studio WAV (for DAWs)")
        self.btn_dl_wav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_wav.clicked.connect(lambda: self._trigger_download("wav"))
        grid.addWidget(self.btn_dl_wav, 0, 1)

        self.btn_dl_orig = QPushButton("🔊 Original Stream")
        self.btn_dl_orig.setFixedHeight(30)
        self.btn_dl_orig.setToolTip("Download untouched raw stream direct from Suno CDN")
        self.btn_dl_orig.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_orig.clicked.connect(lambda: self._trigger_download("original"))
        grid.addWidget(self.btn_dl_orig, 0, 2)

        self.btn_dl_hook_mp3 = QPushButton("✂️ 30s Hook MP3")
        self.btn_dl_hook_mp3.setFixedHeight(30)
        self.btn_dl_hook_mp3.setToolTip("Auto-detect Chorus drop & extract 30s TikTok/Promo Hook as 320k MP3 with Cover & Lyrics tags")
        self.btn_dl_hook_mp3.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_hook_mp3.clicked.connect(lambda: self._trigger_download("hook"))
        grid.addWidget(self.btn_dl_hook_mp3, 0, 3)

        self.btn_dl_hook_wav = QPushButton("🎼 30s Hook WAV")
        self.btn_dl_hook_wav.setFixedHeight(30)
        self.btn_dl_hook_wav.setToolTip("Auto-detect Chorus drop & extract 30s Hook as 24-bit 44.1kHz PCM Studio WAV")
        self.btn_dl_hook_wav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_hook_wav.clicked.connect(lambda: self._trigger_download("hook_wav"))
        grid.addWidget(self.btn_dl_hook_wav, 0, 4)

        self.btn_dl_video = QPushButton("🎬 MP4 Video")
        self.btn_dl_video.setFixedHeight(30)
        self.btn_dl_video.setToolTip("Download Suno visualizer music video")
        self.btn_dl_video.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_video.clicked.connect(lambda: self._trigger_download("mp4"))
        grid.addWidget(self.btn_dl_video, 1, 0)

        self.btn_dl_art = QPushButton("🖼️ Cover Art")
        self.btn_dl_art.setFixedHeight(30)
        self.btn_dl_art.setToolTip("Download full-resolution HD album cover artwork (.jpg / .png)")
        self.btn_dl_art.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_art.clicked.connect(lambda: self._trigger_download("cover"))
        grid.addWidget(self.btn_dl_art, 1, 1)

        self.btn_dl_lyrics = QPushButton("📝 Lyrics .txt")
        self.btn_dl_lyrics.setFixedHeight(30)
        self.btn_dl_lyrics.setToolTip("Export full song lyrics with style metadata")
        self.btn_dl_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_lyrics.clicked.connect(lambda: self._trigger_download("lyrics"))
        grid.addWidget(self.btn_dl_lyrics, 1, 2)

        self.btn_dl_bundle = QPushButton("✨ Save All Bundle")
        self.btn_dl_bundle.setFixedHeight(30)
        self.btn_dl_bundle.setObjectName("primaryGenerateButton")
        self.btn_dl_bundle.setToolTip("Download 24-bit WAV + 320k MP3 + Original + 30s Hook + HD Cover Art + Lyrics .txt directly into a song folder")
        self.btn_dl_bundle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_bundle.clicked.connect(lambda: self._trigger_download("bundle"))
        grid.addWidget(self.btn_dl_bundle, 1, 3)

        self.btn_dl_pack = QPushButton("📦 Full Pack (ZIP)")
        self.btn_dl_pack.setFixedHeight(30)
        self.btn_dl_pack.setObjectName("accentButton")
        self.btn_dl_pack.setToolTip("Download complete production bundle (.zip): Original + MP3 + WAV + 30s Hook + Cover Art + Lyrics")
        self.btn_dl_pack.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dl_pack.clicked.connect(lambda: self._trigger_download("pack"))
        grid.addWidget(self.btn_dl_pack, 1, 4)

        cp_layout.addLayout(grid)
        layout.addWidget(chips_frame)

        # Progress bar
        self.progress_single = QProgressBar()
        self.progress_single.setFixedHeight(10)
        self.progress_single.setRange(0, 100)
        self.progress_single.setValue(0)
        self.progress_single.setTextVisible(False)
        self.progress_single.hide()
        layout.addWidget(self.progress_single)

        # Post-Download Integration Card (2 clean rows so zero labels clip)
        self.single_post_frame = QFrame()
        self.single_post_frame.setObjectName("dlPostFrame")
        spf_layout = QGridLayout(self.single_post_frame)
        spf_layout.setContentsMargins(8, 6, 8, 6)
        spf_layout.setSpacing(6)

        self.btn_audition_editor = QPushButton("🎧 Audition in Lyric Editor")
        self.btn_audition_editor.setFixedHeight(28)
        self.btn_audition_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_audition_editor.setToolTip("Load directly into Lyric Editor Workbench stem player")
        self.btn_audition_editor.clicked.connect(self._audition_in_editor)
        spf_layout.addWidget(self.btn_audition_editor, 0, 0)

        self.btn_master_audio = QPushButton("🎛️ Master Audio")
        self.btn_master_audio.setFixedHeight(28)
        self.btn_master_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_master_audio.setToolTip("Open audio in Mode 6 Pro Mastering Studio & Suno Audio Fixer")
        self.btn_master_audio.clicked.connect(self._master_audio)
        spf_layout.addWidget(self.btn_master_audio, 0, 1)

        self.btn_import_lyrics = QPushButton("📝 Import Lyrics to Studio")
        self.btn_import_lyrics.setFixedHeight(28)
        self.btn_import_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_lyrics.clicked.connect(self._import_lyrics)
        spf_layout.addWidget(self.btn_import_lyrics, 0, 2)

        self.btn_send_visual = QPushButton("🎨 Send to Visual Arranger")
        self.btn_send_visual.setFixedHeight(28)
        self.btn_send_visual.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_visual.clicked.connect(self._send_to_visual)
        spf_layout.addWidget(self.btn_send_visual, 0, 3)

        self.btn_send_distro = QPushButton("🚀 Send to Distro Upload")
        self.btn_send_distro.setFixedHeight(28)
        self.btn_send_distro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_distro.setToolTip("Load downloaded Audio + Cover Art + Lyrics into Mode 7 DistroKid & TuneCore Upload Studio")
        self.btn_send_distro.clicked.connect(self._send_to_distro)
        spf_layout.addWidget(self.btn_send_distro, 1, 0)

        self.btn_open_suno_browser = QPushButton("🌐 Get Audio in Browser (Signed In)")
        self.btn_open_suno_browser.setFixedHeight(28)
        self.btn_open_suno_browser.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_suno_browser.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; border-radius: 5px; padding: 3px 10px;"
        )
        self.btn_open_suno_browser.setToolTip("Open this song in Mode 5 Suno Browser (signed in) to download official MP3/WAV audio")
        self.btn_open_suno_browser.clicked.connect(self._open_in_suno_browser)
        spf_layout.addWidget(self.btn_open_suno_browser, 1, 1, 1, 2)

        self.btn_reveal_single = QPushButton("📁 Show File")
        self.btn_reveal_single.setFixedHeight(28)
        self.btn_reveal_single.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reveal_single.clicked.connect(self._reveal_last_file)
        spf_layout.addWidget(self.btn_reveal_single, 1, 3)

        self.single_post_frame.hide()
        layout.addWidget(self.single_post_frame)
        layout.addStretch(1)

    # ── Bulk / Playlist Tab UI ──
    def _init_bulk_tab(self, parent: QWidget):
        layout = QVBoxLayout(parent)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        lbl_bulk_hint = QLabel("Paste unlimited public Suno song/hook links, a playlist URL, or a creator profile (suno.com/@handle):")
        lbl_bulk_hint.setStyleSheet("font-size: 11px; font-weight: 600; color: #94a3b8;")
        layout.addWidget(lbl_bulk_hint)

        self.txt_bulk_input = QTextEdit()
        self.txt_bulk_input.setFixedHeight(95)
        self.txt_bulk_input.setPlaceholderText(
            "https://suno.com/song/xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx\n"
            "https://suno.com/playlist/zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz\n"
            "https://suno.com/@creatorhandle  (auto-extracts public creator tracks)\n"
            "(Parallel 3x fast download • 0 monthly caps)"
        )
        self.txt_bulk_input.setStyleSheet("font-size: 10px; font-family: monospace;")
        layout.addWidget(self.txt_bulk_input)

        b_ctrl = QHBoxLayout()
        b_ctrl.setSpacing(6)

        self.btn_paste_bulk = QPushButton("📋 Paste Clipboard")
        self.btn_paste_bulk.setFixedHeight(28)
        self.btn_paste_bulk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste_bulk.clicked.connect(self._paste_into_bulk)
        b_ctrl.addWidget(self.btn_paste_bulk)

        self.btn_parse_bulk = QPushButton("🔍 Parse Links / Playlist")
        self.btn_parse_bulk.setFixedHeight(28)
        self.btn_parse_bulk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_parse_bulk.clicked.connect(self._parse_bulk_links)
        b_ctrl.addWidget(self.btn_parse_bulk)

        self.btn_clear_bulk = QPushButton("🗑️ Clear")
        self.btn_clear_bulk.setFixedHeight(28)
        self.btn_clear_bulk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_bulk.setToolTip("Clear queue table and input links")
        self.btn_clear_bulk.clicked.connect(self._clear_bulk_queue)
        b_ctrl.addWidget(self.btn_clear_bulk)

        b_ctrl.addStretch(1)

        b_ctrl.addWidget(QLabel("Format:"))
        self.combo_bulk_fmt = QComboBox()
        self.combo_bulk_fmt.setFixedHeight(28)
        self.combo_bulk_fmt.addItem("🎵 MP3 Audio", "mp3")
        self.combo_bulk_fmt.addItem("🎚️ Lossless Studio WAV", "wav")
        self.combo_bulk_fmt.addItem("🔊 Original Stream", "original")
        self.combo_bulk_fmt.addItem("✂️ 30s Hook MP3", "hook")
        self.combo_bulk_fmt.addItem("🎼 30s Hook 24-bit WAV", "hook_wav")
        self.combo_bulk_fmt.addItem("🎬 MP4 Video", "mp4")
        self.combo_bulk_fmt.addItem("🖼️ Cover Artwork (.jpg)", "cover")
        self.combo_bulk_fmt.addItem("📝 Lyrics (.txt)", "lyrics")
        self.combo_bulk_fmt.addItem("✨ Save All (Audio+Hook+Lyric+Art)", "bundle")
        self.combo_bulk_fmt.addItem("📦 Full Bundle (ZIP)", "pack")
        b_ctrl.addWidget(self.combo_bulk_fmt)

        self.btn_start_bulk = QPushButton("⬇️ Download All Queue")
        self.btn_start_bulk.setObjectName("primaryGenerateButton")
        self.btn_start_bulk.setFixedHeight(30)
        self.btn_start_bulk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_bulk.clicked.connect(self._start_bulk_download)
        b_ctrl.addWidget(self.btn_start_bulk)

        layout.addLayout(b_ctrl)

        # Queue Table
        self.tbl_bulk = QTableWidget(0, 4)
        self.tbl_bulk.setHorizontalHeaderLabels(["#", "Track / Link", "Status", "Progress"])
        self.tbl_bulk.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_bulk.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_bulk.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_bulk.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tbl_bulk.setColumnWidth(3, 110)
        self.tbl_bulk.setStyleSheet("font-size: 10px;")
        layout.addWidget(self.tbl_bulk, stretch=1)

        self.progress_bulk = QProgressBar()
        self.progress_bulk.setFixedHeight(8)
        self.progress_bulk.setRange(0, 100)
        self.progress_bulk.setValue(0)
        self.progress_bulk.setTextVisible(False)
        self.progress_bulk.hide()
        layout.addWidget(self.progress_bulk)

    # ── Single Link Actions ──
    def _auto_paste_clipboard(self):
        clip = QApplication.clipboard().text().strip()
        if clip and ("suno.com" in clip or "suno.ai" in clip or SunoLinkParser.extract_uuid(clip)):
            self.txt_url.setText(clip)
            QTimer.singleShot(100, self._inspect_link)

    def _paste_from_clipboard(self):
        clip = QApplication.clipboard().text().strip()
        if clip:
            self.txt_url.setText(clip)
            self._inspect_link()

    def _on_url_text_changed(self, text: str):
        self.single_post_frame.hide()
        self.last_assets = {}
        if not text.strip():
            self.lbl_title.setText("Ready to inspect Suno track or hook")
            self.lbl_artist.setText("Artist: - • Duration: 0:00")
            self.lbl_style.setText("Style / Mood: -")
            self.lbl_art.setPixmap(QPixmap())
            self.lbl_art.setText("🎵")
            self.txt_lyrics.clear()

    def _inspect_link(self):
        raw = self.txt_url.text().strip()
        if not raw:
            return
        self.lbl_status.setText("🔍 Inspecting track, cover art & lyrics from Suno...")
        self.btn_inspect.setEnabled(False)
        if self.inspect_worker and self.inspect_worker.isRunning():
            self.inspect_worker.quit()
        self.inspect_worker = SunoInspectWorker(raw, parent=self)
        self.inspect_worker.inspected.connect(self._on_inspected_metadata)
        self.inspect_worker.start()

    def _on_inspected_metadata(self, _url: str, meta: Dict, img_bytes: bytes):
        self.btn_inspect.setEnabled(True)
        self.current_metadata = meta

        title = meta.get("title") or "Suno Track"
        self.lbl_title.setText(f"🎵 {title}")
        self.badge_type.setText(f"🪝 {meta.get('track_type', 'Song')}" if meta.get("track_type") == "Hook" else "🎵 Song")
        artist = meta.get("artist") or "Suno AI"
        dur = meta.get("duration_str") or "0:00"
        engine = meta.get("model_version", "v6")
        dt_part = f" • {meta['created_at']}" if meta.get("created_at") else ""
        self.lbl_artist.setText(f"Artist: {artist} • Engine: Suno {engine} • Duration: {dur}{dt_part}")

        style = meta.get("style") or "Auto-detected"
        self.lbl_style.setText(f"Style / Mood: {style}")

        if img_bytes:
            pix = QPixmap()
            if pix.loadFromData(img_bytes):
                self.lbl_art.setText("")
                self.lbl_art.setPixmap(
                    pix.scaled(
                        86, 66,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        else:
            self.lbl_art.setPixmap(QPixmap())
            self.lbl_art.setText("🎵")

        lyrics = meta.get("lyrics", "").strip()
        if lyrics:
            self.txt_lyrics.setPlainText(lyrics)
            self.btn_import_lyrics.setEnabled(True)
        else:
            self.txt_lyrics.setPlainText("(No lyrics metadata embedded in track)")
            self.btn_import_lyrics.setEnabled(False)

        uuid = meta.get("uuid")
        if uuid:
            if meta.get("audio_protected"):
                self.lbl_status.setText(
                    f"🔒 Gated Suno v6 Stream ({uuid[:8]}...) — Cover & Lyrics ready directly; click '🌐 Get Audio in Browser (Signed In)' to save official WAV/MP3."
                )
                self.single_post_frame.show()
                aud_ok = bool(self.last_assets.get("audio") and Path(self.last_assets["audio"]).exists())
                self.btn_audition_editor.setEnabled(aud_ok)
                self.btn_master_audio.setEnabled(aud_ok)
                if hasattr(self, "btn_open_suno_browser"):
                    self.btn_open_suno_browser.setVisible(True)
            else:
                self.lbl_status.setText(
                    f"🟢 Open Public Audio '{title}' ({uuid[:8]}...) — MP3 / WAV / Original / 30s Hook / Lyrics / Cover ready!"
                )
                if hasattr(self, "btn_open_suno_browser"):
                    self.btn_open_suno_browser.setVisible(False)
        else:
            self.lbl_status.setText("✓ Ready to download media link")

    def _toggle_stream_preview(self):
        from PyQt6.QtMultimedia import QMediaPlayer
        if self.preview_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.preview_player.pause()
            self.btn_audition_stream.setText("▶ Audition")
        else:
            if self.current_metadata.get("audio_protected"):
                self.lbl_status.setText("🔒 Public preview audio is access-gated — use '🌐 Get Audio in Browser' while signed in.")
                return
            url = self.current_metadata.get("audio_url")
            if not url and self.current_metadata.get("uuid"):
                url = f"https://cdn1.suno.ai/{self.current_metadata['uuid']}.mp3"
            if url:
                self.preview_player.setSource(QUrl(url))
                self.preview_player.play()
                self.btn_audition_stream.setText("⏸ Pause")
            else:
                QMessageBox.information(self, "Audition", "Please inspect a valid Suno track link first.")

    def _on_preview_error(self, _err, err_str: str = ""):
        self.btn_audition_stream.setText("▶ Audition")
        self.lbl_status.setText(f"⚠️ Stream preview unavailable ({err_str or 'requires signed-in Suno Browser'}).")

    def _on_preview_state_changed(self, state):
        from PyQt6.QtMultimedia import QMediaPlayer
        if state != QMediaPlayer.PlaybackState.PlayingState:
            self.btn_audition_stream.setText("▶ Audition")

    def _trigger_download(self, fmt: str):
        raw = self.txt_url.text().strip()
        if not raw:
            QMessageBox.warning(self, "Missing Link", "Please enter or paste a valid Suno song link.")
            return

        dest_dir = self._current_dest_dir()

        self._set_chips_enabled(False)
        self.progress_single.show()
        self.progress_single.setValue(0)
        self.single_post_frame.hide()
        self.lbl_status.setText(f"⬇️ Downloading {fmt.upper()} from Suno CDN...")

        self.download_worker = SunoDownloadWorker(
            input_url_or_uuid=raw,
            media_format=fmt,
            custom_destination_dir=dest_dir,
            wav_sample_rate=self._current_wav_sr(),
            parent=self,
        )
        self.download_worker.progress.connect(self._on_single_progress)
        self.download_worker.status_message.connect(self.lbl_status.setText)
        self.download_worker.finished.connect(self._on_single_finished)
        self.download_worker.start()

    def _set_chips_enabled(self, enabled: bool):
        for btn in [
            self.btn_dl_mp3, self.btn_dl_wav, self.btn_dl_orig,
            self.btn_dl_hook_mp3, self.btn_dl_hook_wav,
            self.btn_dl_video, self.btn_dl_art, self.btn_dl_lyrics,
            self.btn_dl_bundle, self.btn_dl_pack
        ]:
            btn.setEnabled(enabled)

    def _on_single_progress(self, percent: int, cur_b: int, tot_b: int, speed_kbps: float):
        self.progress_single.setValue(percent)
        mb_cur = cur_b / (1024 * 1024)
        mb_tot = tot_b / (1024 * 1024) if tot_b > 0 else 0
        spd_txt = f"{speed_kbps / 1024:.1f} MB/s" if speed_kbps >= 1000 else f"{speed_kbps:.0f} KB/s"
        if tot_b > 0:
            self.lbl_status.setText(f"⬇️ Downloading: {percent}% ({mb_cur:.1f} / {mb_tot:.1f} MB) • {spd_txt}")
        else:
            self.lbl_status.setText(f"⬇️ Downloading: {mb_cur:.1f} MB • {spd_txt}")

    def _on_single_finished(self, success: bool, file_path: str, metadata: Dict, err: str):
        self._set_chips_enabled(True)
        if success and file_path and Path(file_path).exists():
            self.last_downloaded_path = file_path
            self.current_metadata = metadata
            dl_assets = metadata.get("downloaded_assets") or {}
            if isinstance(dl_assets, dict):
                for k, v in dl_assets.items():
                    if v:
                        self.last_assets[k] = str(v)
            p = Path(file_path)
            if p.suffix.lower() in (".jpg", ".jpeg", ".png"):
                self.last_assets["cover"] = file_path
            elif p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"):
                self.last_assets["audio"] = file_path
            elif p.suffix.lower() == ".txt":
                self.last_assets["lyrics"] = file_path

            self.lbl_status.setText(
                f"✅ Saved Cover Art & Lyrics (Audio requires signed-in Suno Browser)"
                if metadata.get("audio_requires_login")
                else f"✅ Ready: {p.name}"
            )
            self.progress_single.setValue(100)
            self.single_post_frame.show()

            aud_path = self.last_assets.get("audio", "")
            is_audio = bool(aud_path and Path(aud_path).exists()) or p.suffix.lower() in [".mp3", ".wav", ".m4a", ".ogg"]
            self.btn_audition_editor.setEnabled(is_audio)
            self.btn_master_audio.setEnabled(is_audio)
            if hasattr(self, "btn_open_suno_browser"):
                self.btn_open_suno_browser.setVisible(bool(metadata.get("audio_requires_login") or metadata.get("audio_protected")))
            if p.suffix.lower() in (".jpg", ".jpeg", ".png"):
                pix = QPixmap(file_path)
                if not pix.isNull():
                    self.lbl_art.setText("")
                    self.lbl_art.setPixmap(pix.scaled(86, 66, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            if is_audio and hasattr(self, "chk_auto_master") and self.chk_auto_master.isChecked():
                QTimer.singleShot(120, self._master_audio)
        else:
            self.progress_single.hide()
            self.lbl_status.setText(f"⚠️ Error: {err}")
            is_auth_gated = ("signed-in suno account" in err.lower() or "403" in err.lower())
            if is_auth_gated:
                self.single_post_frame.show()
                self.btn_audition_editor.setEnabled(False)
                self.btn_master_audio.setEnabled(False)
                if hasattr(self, "btn_open_suno_browser"):
                    self.btn_open_suno_browser.setVisible(True)
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Information)
                box.setWindowTitle("Signed-In Suno Browser Recommended")
                box.setText(
                    "Suno gates unauthenticated direct CDN audio (403 Forbidden) for this song.\n\n"
                    "• HD Cover Art & Clean Lyrics (.txt) download directly right now.\n"
                    "• Opening the song in Mode 5 Suno Browser lets you download the official WAV/MP3 using your own signed-in Suno account (and auto-saves Cover Art & Lyrics alongside it)."
                )
                btn_go = box.addButton("🌐 Save Cover+Lyrics & Open Suno Browser", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() == btn_go:
                    raw_u = self.txt_url.text().strip()
                    target_page = metadata.get("page_url") or raw_u or "https://suno.com/"
                    # Save open Cover Art + Lyrics synchronously via bundle worker if needed, then launch Mode 5 Browser
                    if raw_u:
                        w = SunoDownloadWorker(raw_u, media_format="bundle", custom_destination_dir=self._current_dest_dir(), parent=self)
                        w.run()
                    self.preview_player.stop()
                    self.open_in_suno_browser_requested.emit(target_page)
                    self.accept()
                return
            QMessageBox.warning(self, "Suno Download Notice", err)

    # ── Bulk / Playlist Tab Actions ──
    def _clear_bulk_queue(self):
        self.txt_bulk_input.clear()
        self.tbl_bulk.setRowCount(0)
        self.lbl_status.setText("Queue cleared. Paste unlimited links or playlist above.")

    def _paste_into_bulk(self):
        clip = QApplication.clipboard().text().strip()
        if clip:
            self.txt_bulk_input.append(clip)
            self._parse_bulk_links()

    def _parse_bulk_links(self):
        text = self.txt_bulk_input.toPlainText().strip()
        if not text:
            return

        if "/playlist/" in text or SunoLinkParser.extract_creator_handle(text):
            self.lbl_status.setText("🔍 Resolving public Suno Playlist / Creator links (Unlimited)...")
            QApplication.processEvents()

        urls = SunoLinkParser.expand_links_from_text(text)

        self.tbl_bulk.setRowCount(len(urls))
        for row, u in enumerate(urls):
            self.tbl_bulk.setItem(row, 0, QTableWidgetItem(f"{row + 1:02d}"))
            self.tbl_bulk.setItem(row, 1, QTableWidgetItem(u))
            self.tbl_bulk.setItem(row, 2, QTableWidgetItem("Queued"))
            self.tbl_bulk.setItem(row, 3, QTableWidgetItem("0%"))

        self.lbl_status.setText(f"✓ Found {len(urls)} public Suno tracks in queue (3x Parallel). Click 'Download All Queue' to begin.")

    def _start_bulk_download(self):
        row_count = self.tbl_bulk.rowCount()
        if row_count == 0:
            self._parse_bulk_links()
            row_count = self.tbl_bulk.rowCount()

        if row_count == 0:
            QMessageBox.warning(self, "No Links", "Please paste at least one Suno song link or playlist.")
            return

        urls = [self.tbl_bulk.item(r, 1).text().strip() for r in range(row_count)]
        fmt = self.combo_bulk_fmt.currentData()
        dest_dir = self._current_dest_dir()

        self.btn_start_bulk.setEnabled(False)
        self.progress_bulk.show()
        self.progress_bulk.setValue(0)

        self.bulk_worker = SunoBulkDownloadWorker(
            urls=urls,
            media_format=fmt,
            destination_dir=dest_dir,
            wav_sample_rate=self._current_wav_sr(),
            max_workers=3,
            parent=self,
        )

        def _on_track_start(idx, tot, url):
            row = idx - 1
            if row < self.tbl_bulk.rowCount():
                self.tbl_bulk.setItem(row, 2, QTableWidgetItem("Downloading..."))

        def _on_track_prog(idx, tot, pct, spd):
            row = idx - 1
            if row < self.tbl_bulk.rowCount():
                self.tbl_bulk.setItem(row, 3, QTableWidgetItem(f"{pct}%"))
            total_pct = int(((idx - 1 + (pct / 100.0)) / tot) * 100)
            self.progress_bulk.setValue(total_pct)

        def _on_track_done(idx, ok, path, meta, err):
            row = idx - 1
            if row < self.tbl_bulk.rowCount():
                st = "✓ Done" if ok else f"⚠️ {err[:15]}"
                self.tbl_bulk.setItem(row, 2, QTableWidgetItem(st))
                self.tbl_bulk.setItem(row, 3, QTableWidgetItem("100%" if ok else "Fail"))
                if meta.get("title") and row < self.tbl_bulk.rowCount():
                    self.tbl_bulk.setItem(row, 1, QTableWidgetItem(f"🎵 {meta['title']}"))

        def _on_bulk_finish(succ, fail, paths):
            self.btn_start_bulk.setEnabled(True)
            self.progress_bulk.setValue(100)
            self.lbl_status.setText(f"🎉 Bulk Download Completed: {succ} successful, {fail} failed.")
            QMessageBox.information(
                self, "Bulk Download Complete",
                f"Successfully downloaded {succ} Suno tracks into:\n{dest_dir}"
            )

        self.bulk_worker.track_started.connect(_on_track_start)
        self.bulk_worker.track_progress.connect(_on_track_prog)
        self.bulk_worker.track_finished.connect(_on_track_done)
        self.bulk_worker.batch_finished.connect(_on_bulk_finish)
        self.bulk_worker.start()

    # ── Post-Download Studio Integration ──
    def _audition_in_editor(self):
        aud = self.last_assets.get("audio") or self.last_downloaded_path
        if aud and Path(aud).exists() and Path(aud).suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"):
            self.preview_player.stop()
            self.load_into_editor_requested.emit(aud)
            self.accept()

    def _master_audio(self):
        aud = self.last_assets.get("audio") or self.last_downloaded_path
        if aud and Path(aud).exists() and Path(aud).suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"):
            self.preview_player.stop()
            if getattr(self, "chk_auto_master_dk_tc_yt", None) and self.chk_auto_master_dk_tc_yt.isChecked():
                self.load_and_auto_master_requested.emit(aud)
            else:
                self.load_into_master_requested.emit(aud)
            self.accept()

    def _send_to_distro(self):
        aud = self.last_assets.get("audio", "")
        if not aud and self.last_downloaded_path and Path(self.last_downloaded_path).suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"):
            aud = self.last_downloaded_path
        cov = self.last_assets.get("cover", "")
        lyrics = self.current_metadata.get("lyrics", "").strip()
        if not lyrics and self.last_assets.get("lyrics") and Path(self.last_assets["lyrics"]).exists():
            lyrics = Path(self.last_assets["lyrics"]).read_text(encoding="utf-8", errors="ignore")
        self.preview_player.stop()
        self.send_to_distro_requested.emit({
            "title": self.current_metadata.get("title", "").strip() or "Suno Track",
            "artist": self.current_metadata.get("artist", "").strip(),
            "audio_path": aud if (aud and Path(aud).exists()) else "",
            "cover_path": cov if (cov and Path(cov).exists()) else "",
            "lyrics": lyrics,
            "style": self.current_metadata.get("style", ""),
        })
        self.accept()

    def _import_lyrics(self):
        lyrics = self.current_metadata.get("lyrics", "").strip() or self.txt_lyrics.toPlainText().strip()
        title = self.current_metadata.get("title", "").strip() or "Suno Song"
        if lyrics:
            self.import_lyrics_requested.emit(title, lyrics)
            self.accept()
        else:
            QMessageBox.information(self, "No Lyrics", "No lyrics metadata was found embedded in this track.")

    def _send_to_visual(self):
        style = self.current_metadata.get("style", "")
        lyrics = self.current_metadata.get("lyrics", "")
        title = self.current_metadata.get("title", "")
        self.send_to_visual_requested.emit({
            "title": title,
            "style_prompt": style,
            "lyrics": lyrics,
        })
        self.accept()

    def _open_in_suno_browser(self):
        target = self.current_metadata.get("page_url") or self.txt_url.text().strip() or "https://suno.com/"
        self.preview_player.stop()
        self.open_in_suno_browser_requested.emit(target)
        self.accept()

    def _reveal_last_file(self):
        if self.last_downloaded_path and Path(self.last_downloaded_path).exists():
            p = Path(self.last_downloaded_path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def _open_downloads_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._current_dest_dir()))

    def _browse_dest_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Save Directory", self._current_dest_dir())
        if folder:
            self.lbl_dest_display.setText(f"📂 {folder[:32]}...")
            self.lbl_dest_display.setToolTip(folder)
            self._custom_dir = folder

    def _current_wav_sr(self) -> int:
        if hasattr(self, "combo_wav_sr"):
            try:
                return int(self.combo_wav_sr.currentData() or 44100)
            except Exception:
                pass
        return 44100

    def _current_dest_dir(self) -> str:
        return getattr(self, "_custom_dir", str(SunoDownloadWorker.default_download_dir()))

    def _on_close(self):
        self.preview_player.stop()
        if self.inspect_worker and self.inspect_worker.isRunning():
            self.inspect_worker.quit()
            self.inspect_worker.wait(500)
        if self.download_worker and self.download_worker.isRunning():
            self.download_worker.cancel()
            self.download_worker.wait(800)
        if self.bulk_worker and self.bulk_worker.isRunning():
            self.bulk_worker.cancel()
            self.bulk_worker.wait(800)
        self.reject()

    # ── 5-Theme Styling ──
    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme_key = t.get("id", "obsidian")
        is_dark = t.get("is_dark", True)

        bg = t["bg_window"]
        card = t["bg_card"]
        inp = t["bg_input"]
        border = t["border"]
        border_sub = t["border_subtle"]
        pri = t["text_primary"]
        sec = t["text_secondary"]
        acc = t["accent"]
        acc_sec = t["accent_secondary"]
        acc_grad = t["accent_gradient"]

        self.setStyleSheet(f"""
            QDialog {{ background-color: {bg}; color: {pri}; }}
            QTabWidget::pane {{
                border: 1px solid {border};
                background: {bg};
                border-radius: 8px;
            }}
            QTabBar::tab {{
                background: {t['bg_btn'] if is_dark else '#f1f5f9'};
                color: {sec};
                padding: 6px 14px;
                font-size: 11px;
                font-weight: 700;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background: {card};
                color: {pri};
                border-bottom: 2px solid {acc};
            }}
            QFrame#sunoSongCard, QFrame#sunoChipsFrame, QFrame#dlPostFrame {{
                background-color: {card};
                border: 1px solid {border};
                border-radius: 8px;
            }}
            QLabel {{ color: {pri}; background: transparent; }}
            QLabel#badgeUnlimited {{
                background-color: {t['subtle_pill_bg']};
                color: {t['text_accent']};
                border: 1px solid {t['border_accent']};
                border-radius: 9px;
                padding: 1px 7px;
                font-weight: 800;
                font-size: 11px;
            }}
            QLineEdit, QTextEdit, QComboBox {{
                background-color: {inp};
                color: {pri};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 4px 8px;
            }}
            QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
                border: 1px solid {acc};
            }}
            QProgressBar {{
                background-color: {inp};
                border: 1px solid {border};
                border-radius: 5px;
            }}
            QProgressBar::chunk {{
                background: {acc_grad};
                border-radius: 4px;
            }}
            QPushButton {{
                background-color: {t['bg_btn'] if is_dark else '#ffffff'};
                color: {pri};
                border: 1px solid {border};
                border-radius: 6px;
                font-weight: 700;
                font-size: 11px;
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background-color: {t['bg_btn_hover'] if is_dark else '#f1f5f9'};
                border-color: {acc};
            }}
            QPushButton#primaryGenerateButton {{
                background: {acc_grad};
                color: #ffffff;
                border: 1px solid {acc_sec};
                font-size: 11px;
                font-weight: 800;
            }}
            QPushButton#accentButton {{
                background-color: {t['subtle_pill_bg']};
                color: {t['text_accent']};
                border: 1px solid {t['border_accent']};
                font-weight: 800;
            }}
            QTableWidget {{
                background-color: {card};
                color: {pri};
                gridline-color: {border_sub};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QHeaderView::section {{
                background-color: {inp};
                color: {sec};
                font-weight: 700;
                padding: 3px;
                border: 1px solid {border};
            }}
        """)
