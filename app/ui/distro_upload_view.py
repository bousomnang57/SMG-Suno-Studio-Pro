"""
8th Studio Tab (Mode 7): DistroKid & TuneCore Single & Album Auto-Upload Studio.

Clean, high-contrast, English-focused split-screen workstation:
- Streamlined Top Bar: Distributor Switcher (DistroKid | TuneCore), Persistent Multi-Account Profile,
  Quick Portal Page Dropdown (New Upload, Releases, Lyrics, Splits/Teams, Royalties, Spotify/Apple Artists),
  spacious URL Bar, Zoom & Full Screen.
- Drag & Drop Support: Drop WAV/MP3 files + JPG/PNG artwork directly onto the dock to auto-configure
  Single or Album tracklists, 3000x3000 RGB Cover Art, and TikTok/Chorus Hook timestamps.
- Clean 4-Step Left Release Builder (Zero Tab Scroll Arrows, High-Contrast Controls):
  1. Release      : Saved Artist Profiles, Title Case Shield, Legal Writer, 3000x3000 RGB Cover Generator
  2. Tracks       : Tracklist Table, Auto-Find Chorus/TikTok Hook (MM:SS) + Built-in Hook Audio Preview, Clean Lyrics
  3. Splits & Stores : Store Delivery Pack, Content ID, 9:16 Spotify Canvas Promo & 100% Royalty Splits Table
  4. QC (100%)    : 7-Point Store Pre-Flight Validator & Staged Folder Inspector
- Pinned 2-Step Action Footer: [Step 1: Build Staged Release Pack] -> [Step 2: Auto-Fill Upload Form]
"""

from __future__ import annotations

import datetime
import os
import shutil
import time
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QPixmap
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from app.account_profile_manager import (
    AccountProfileStore,
    DEFAULT_DISTRO_ACCOUNTS,
    DEFAULT_TUNECORE_ACCOUNTS,
    build_isolated_web_profile,
    create_isolated_popup_page,
    flush_and_shutdown_sessions,
)
from app.config import config_manager
from app.cover_art_generator import COVER_LAYOUT_MODES, CoverArtGenerator, STYLE_PRESETS
from app.distro_packager import (
    DISTRO_GENRES,
    DISTRO_LANGUAGES,
    DISTRO_PERFORMER_ROLES,
    DISTRO_PLATFORMS,
    DISTRO_PRODUCER_ROLES,
    DistroAutoFillBuilder,
    DistroPreflightValidator,
    DistroStagePackager,
    auto_detect_release_metadata,
    clean_lyrics_for_stores,
    classify_store_genres,
    detect_hook_start_timestamp,
    enrich_track_sidecar_metadata,
    find_sibling_cover_art,
    format_store_compliant_title,
    generate_store_cover_3000,
    get_platform_genre_candidates,
    normalize_image_to_store_3000,
    parse_mmss_to_ms,
    recommend_album_track_order,
    validate_cover_art,
)
from app.ui.styles import get_theme
from app.audio_mastering_engine import AudioMasteringEngine


class _AICoverWorker(QThread):
    finished_art = pyqtSignal(object, str, dict)

    def __init__(self, prompt: str, ctx: Dict[str, object], aspect_ratio: str = "1:1"):
        super().__init__()
        self.prompt = prompt
        self.ctx = dict(ctx)
        self.aspect_ratio = aspect_ratio

    def run(self):
        img, info = CoverArtGenerator.generate_ai_image_with_info(
            self.prompt, aspect_ratio=self.aspect_ratio
        )
        self.finished_art.emit(img, info, self.ctx)


class _PreFlightAudioQCWorker(QThread):
    """Background worker for uncached audio mix-translation, AI risk & YouTube Opus checks."""

    finished_audit = pyqtSignal(int, dict)

    def __init__(
        self,
        generation: int,
        items: List[tuple],
        cover_path: str,
        cov_mtime: float,
    ):
        super().__init__()
        self.generation = int(generation)
        self.items = list(items)
        self.cover_path = str(cover_path or "")
        self.cov_mtime = float(cov_mtime)

    @staticmethod
    def audit_item(item, cover_path: str, cov_mtime: float):
        t_idx, ap, mtime = item
        buf, sr = AudioMasteringEngine.load_audio(ap)
        mt = AudioMasteringEngine.inspect_mix_translation(buf, sr)
        ar = AudioMasteringEngine.scan_ai_distribution_risk(
            buf, sr, file_path=ap, cover_path=cover_path
        )
        yt_c = None
        if t_idx == 0:
            try:
                from app.mastering_pro_suite import MasteringProSuite
                yt_c = MasteringProSuite.run_streaming_codec_stress_test(ap).get("youtube_codec")
            except Exception:
                yt_c = None
        return ap, (mtime, mt, cov_mtime, ar, yt_c)

    def run(self):
        out: Dict[str, tuple] = {}
        try:
            if len(self.items) >= 2:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=min(4, len(self.items))) as ex:
                    for ap_res, val_res in ex.map(
                        lambda it: self.audit_item(it, self.cover_path, self.cov_mtime),
                        self.items,
                    ):
                        out[ap_res] = val_res
            else:
                for it in self.items:
                    ap_res, val_res = self.audit_item(it, self.cover_path, self.cov_mtime)
                    out[ap_res] = val_res
        except Exception:
            pass
        self.finished_audit.emit(self.generation, out)


class _BuildStagedPackWorker(QThread):
    """Background worker for building 24-bit WAV + 3000px cover staged release packs."""

    finished_pack = pyqtSignal(object, str)

    def __init__(self, proj: Dict[str, object], auto_master_wav: bool, export_promo_canvas: bool):
        super().__init__()
        self.proj = proj
        self.auto_master_wav = bool(auto_master_wav)
        self.export_promo_canvas = bool(export_promo_canvas)

    def run(self):
        try:
            pack = DistroStagePackager.build_staged_release(
                self.proj,
                auto_master_wav=self.auto_master_wav,
                export_promo_canvas=self.export_promo_canvas,
            )
            self.finished_pack.emit(pack, "")
        except Exception as exc:
            self.finished_pack.emit(None, str(exc))


class _FastCoverRenderWorker(QThread):
    """Background worker for 3000x3000 RGB cover rendering + optional Album Music-DNA scan (zero UI freeze)."""

    finished_render = pyqtSignal(str, object, object, str)

    def __init__(self, payload: Dict[str, object]):
        super().__init__()
        self.payload = payload

    def run(self):
        try:
            dna = self.payload.get("audio_dna")
            tracks = self.payload.get("tracks")
            title = str(self.payload.get("title") or "Untitled Release")
            artist = str(self.payload.get("artist") or "Independent Artist")
            genre = str(self.payload.get("genre") or "Pop")
            style_key = str(self.payload.get("style_key") or "cyberpunk_neon")
            layout_mode = str(self.payload.get("layout_mode") or "Clean Art Only (No Text)")
            out_path = str(self.payload.get("out_path") or "")
            if tracks is not None and dna is None:
                dna = CoverArtGenerator.analyze_album_music_dna(
                    list(tracks), release_title=title, artist=artist, genre=genre
                )
                style_key = str(dna.get("recommended_style_key") or style_key)
            generate_store_cover_3000(
                title=title,
                artist=artist,
                style_key=style_key,
                output_path=out_path,
                layout_mode=layout_mode,
                audio_dna=dna,
                base_artwork=self.payload.get("base_artwork"),
            )
            meta = (title, artist, layout_mode, out_path, style_key)
            self.finished_render.emit(out_path, dna, meta, "")
        except Exception as exc:
            self.finished_render.emit("", None, None, str(exc))


class _ReleaseVideoPackWorker(QThread):
    """Background worker exporting 16:9 YouTube Official Lyric Video + 9:16 TikTok/Shorts Hook MP4."""

    progress = pyqtSignal(int, str)
    finished_videos = pyqtSignal(object, str)

    def __init__(self, kwargs: Dict[str, object]):
        super().__init__()
        self.kwargs = kwargs

    def run(self):
        try:
            from app.studio_deep_features import ReleaseVideoPackEngine

            res = ReleaseVideoPackEngine.build_release_video_pack(
                progress_callback=lambda pct, msg: self.progress.emit(int(pct), str(msg)),
                **self.kwargs,
            )
            self.finished_videos.emit(res, "")
        except Exception as exc:
            self.finished_videos.emit(None, str(exc))


class _StemProofAppealWorker(QThread):
    """Background worker for building 24-bit 4-Stem Proof & SHA-256 Appeal ZIP packs."""

    finished_export = pyqtSignal(object, str)

    def __init__(self, proj: Dict[str, object], out_dir: Optional[Path]):
        super().__init__()
        self.proj = proj
        self.out_dir = out_dir

    def run(self):
        try:
            pack = DistroStagePackager.build_stem_proof_appeal_pack(self.proj, output_dir=self.out_dir)
            self.finished_export.emit(pack, "")
        except Exception as exc:
            self.finished_export.emit(None, str(exc))


from app.upload_ready_vault import UploadReadyVault, get_default_vault


class DistroUploadView(QWidget):
    """Mode 7 Studio Tab: DistroKid & TuneCore Single & Album Auto-Upload Workstation."""

    pull_from_master_requested = pyqtSignal()
    pull_from_batch_requested = pyqtSignal()
    pull_from_editor_requested = pyqtSignal()
    toggle_fullscreen_requested = pyqtSignal(bool)
    vault_updated = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None, theme_key: str = "obsidian"):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.theme_key = theme_key
        self.current_platform: str = config_manager.get("distro_active_platform", "DistroKid")
        if self.current_platform not in DISTRO_PLATFORMS:
            self.current_platform = "DistroKid"

        self.release_mode: str = "single"  # "single" or "album"
        # Completely independent account stores & isolated cookie directories for DistroKid vs TuneCore
        self.platform_account_stores: Dict[str, AccountProfileStore] = {
            "DistroKid": AccountProfileStore(
                namespace="DistroKid",
                config_accounts_key="distrokid_accounts",
                config_active_id_key="distrokid_active_account_id",
                config_legacy_slot_key="distro_active_account_slot",
                base_dir=Path.home() / ".lyric_ai_writer" / "distro_profiles",
                defaults=DEFAULT_DISTRO_ACCOUNTS,
                fallback_accounts_key="distro_accounts",
            ),
            "TuneCore": AccountProfileStore(
                namespace="TuneCore",
                config_accounts_key="tunecore_accounts",
                config_active_id_key="tunecore_active_account_id",
                config_legacy_slot_key="tunecore_active_account_slot",
                base_dir=Path.home() / ".lyric_ai_writer" / "tunecore_profiles",
                defaults=DEFAULT_TUNECORE_ACCOUNTS,
            ),
        }
        self.account_slots: List[str] = self.account_store.account_names
        self.current_account_id: str = self.account_store.active_id
        self.current_account_slot: str = self.account_store.active_name

        # Saved Artist Profiles (persisted in config)
        saved_profiles = config_manager.get("distro_artist_profiles", None)
        if not isinstance(saved_profiles, dict) or not saved_profiles:
            saved_profiles = {
                "SMG Studio Artist": {
                    "artist_name": "SMG Studio Artist",
                    "songwriter_first": "Alex",
                    "songwriter_last": "Rivers",
                    "record_label": "SMG Independent Records",
                    "primary_genre": "Pop",
                    "language": "English",
                }
            }
        self.artist_profiles: Dict[str, Dict[str, str]] = saved_profiles

        self.tracks: List[Dict[str, object]] = [
            {
                "title": "Midnight Neon Lights",
                "audio_path": "",
                "hook_start": "00:42",
                "lyrics": (
                    "Streetlights flicker on the wet windshield glass\n"
                    "Every mile marker lets the old doubts pass\n\n"
                    "Underneath the midnight neon lights\n"
                    "We are turning broken yesterdays to flights"
                ),
                "featured_artist": "",
                "isrc": "",
                "explicit": False,
                "instrumental": False,
            }
        ]
        self.splits: List[Dict[str, object]] = [
            {
                "name": "Alex Rivers",
                "role": "Primary Artist & Songwriter",
                "email": "artist@example.com",
                "share_pct": 100.0,
            }
        ]
        self.selected_track_idx: int = 0
        self.cover_path: str = ""
        self.last_stage_dir: str = ""
        self.human_contributions: List[Dict[str, str]] = []
        self.ai_tools_used: str = ""
        self.commercial_license_ref: str = str(config_manager.get("distro_commercial_license_ref", "") or "")
        self._last_album_dna: Optional[Dict[str, object]] = None
        self._last_ai_base_artwork = None
        self._studio_cover_meta: Optional[tuple] = None
        self._ai_cover_worker: Optional[_AICoverWorker] = None
        self._last_js_executed: str = ""
        self._updating_track_fields: bool = False
        self._updating_splits_table: bool = False

        # Lightweight Hook Preview Audio Player
        self.hook_player = QMediaPlayer(self)
        self.hook_audio = QAudioOutput(self)
        self.hook_audio.setVolume(0.85)
        self.hook_player.setAudioOutput(self.hook_audio)
        self.hook_player.playbackStateChanged.connect(self._on_hook_playback_changed)

        self.browser_stack: Optional[QStackedWidget] = None
        self._account_sessions: Dict[str, Dict[str, object]] = {}
        self.web_view = None
        self.web_profile = None
        self.web_page = None
        self._browser_initialized: bool = False
        self._pending_autofill: bool = False
        self._next_audio_upload_idx: int = 0
        self._force_cover_pick_until: float = 0.0
        self._last_cover_upload_js: str = ""
        self._zoom_factor: float = 1.0
        self._is_fullscreen_active: bool = False
        self._pre_fs_dock_visible: bool = True
        self.vault: UploadReadyVault = get_default_vault()
        self._translation_cache: Dict[str, tuple] = {}
        self._qc_worker: Optional[_PreFlightAudioQCWorker] = None
        self._active_bg_workers: List[QThread] = []
        self._qc_worker_gen: int = 0
        self._stage_pack_worker: Optional[_BuildStagedPackWorker] = None
        self._stem_proof_worker: Optional[_StemProofAppealWorker] = None
        self._session_hydrated: bool = False
        self._startup_defer_qc: bool = True
        self._qc_debounce_timer = QTimer(self)
        self._qc_debounce_timer.setSingleShot(True)
        self._qc_debounce_timer.setInterval(240)
        self._qc_debounce_timer.timeout.connect(lambda: self.run_preflight_qc(async_audio=True))

        self._setup_ui()
        try:
            self.apply_saved_defaults(silent=True)
            self._restore_saved_session(defer_heavy_preview=True)
            # Lightweight cover path check only during startup (3000px Pillow/QPixmap + QC deferred until Mode 7 opens!)
            if not self.cover_path:
                cache_p = self._default_cover_cache_path()
                if cache_p.exists():
                    self.cover_path = str(cache_p)
            self._refresh_track_table()
            self._load_track_into_inspector(0)
            self._refresh_splits_table()
            self.apply_theme(self.theme_key)
        finally:
            self._startup_defer_qc = False

    def ensure_session_hydrated(self):
        """Lazily renders the 3000px cover preview, Vault table & Pre-Flight QC on first visit to Mode 7."""
        self._startup_defer_qc = False
        if self._session_hydrated:
            return
        self._session_hydrated = True
        if self.cover_path and Path(self.cover_path).exists():
            self._set_cover_file(self.cover_path)
        else:
            self._ensure_default_cover()
        self.refresh_vault_table()
        self.run_preflight_qc(async_audio=True)

    @property
    def account_store(self) -> AccountProfileStore:
        return self.platform_account_stores[self.current_platform]

    def _profile_dir(self, slot_name_or_id: str) -> Path:
        return self.account_store.profile_dir(slot_name_or_id)

    def _default_cover_cache_path(self) -> Path:
        d = Path.home() / ".lyric_ai_writer" / "distro_covers"
        d.mkdir(parents=True, exist_ok=True)
        return d / "Preview_Cover_3000x3000.jpg"

    # ── Clean & Uncluttered UI Construction ──
    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 6)
        root.setSpacing(5)

        # ── 1. Streamlined Top Distributor, Account & Portal Bar ──
        self.nav_bar = QFrame()
        self.nav_bar.setObjectName("distroNavBar")
        self.nav_bar.setFixedHeight(38)
        nav = QHBoxLayout(self.nav_bar)
        nav.setContentsMargins(8, 4, 8, 4)
        nav.setSpacing(6)

        self.btn_toggle_dock = QPushButton("◀ Dock")
        self.btn_toggle_dock.setCheckable(True)
        self.btn_toggle_dock.setChecked(True)
        self.btn_toggle_dock.setFixedHeight(26)
        self.btn_toggle_dock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_dock.setToolTip("Collapse or expand the Release Builder dock")
        self.btn_toggle_dock.clicked.connect(self._toggle_left_dock)
        nav.addWidget(self.btn_toggle_dock)

        self.btn_plat_distrokid = QPushButton("🟦 DistroKid")
        self.btn_plat_distrokid.setCheckable(True)
        self.btn_plat_distrokid.setChecked(self.current_platform == "DistroKid")
        self.btn_plat_distrokid.setFixedHeight(26)
        self.btn_plat_distrokid.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plat_distrokid.setToolTip("Switch to DistroKid Single & Album Upload Portal")
        self.btn_plat_distrokid.clicked.connect(lambda: self.set_platform("DistroKid"))
        nav.addWidget(self.btn_plat_distrokid)

        self.btn_plat_tunecore = QPushButton("🟪 TuneCore")
        self.btn_plat_tunecore.setCheckable(True)
        self.btn_plat_tunecore.setChecked(self.current_platform == "TuneCore")
        self.btn_plat_tunecore.setFixedHeight(26)
        self.btn_plat_tunecore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plat_tunecore.setToolTip("Switch to TuneCore Single & Album Upload Portal")
        self.btn_plat_tunecore.clicked.connect(lambda: self.set_platform("TuneCore"))
        nav.addWidget(self.btn_plat_tunecore)

        self.btn_plat_auto = QPushButton("🔍 Auto")
        self.btn_plat_auto.setFixedHeight(26)
        self.btn_plat_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_plat_auto.setToolTip(
            "1-Click Auto-Detect Target Platform (DistroKid vs. TuneCore) from active track audio & metadata"
        )
        self.btn_plat_auto.clicked.connect(self.auto_detect_platform_for_tracks)
        nav.addWidget(self.btn_plat_auto)

        self.combo_account_slot = QComboBox()
        self.combo_account_slot.setFixedHeight(26)
        self.combo_account_slot.setMinimumWidth(115)
        self.combo_account_slot.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_account_slot.setMinimumContentsLength(10)
        self.combo_account_slot.setToolTip("Persistent Browser Login Profile (each account keeps isolated signed-in cookies)")
        self.combo_account_slot.currentIndexChanged.connect(self._on_account_combo_changed)
        nav.addWidget(self.combo_account_slot)

        self.btn_account_add = QPushButton("＋")
        self.btn_account_add.setFixedSize(26, 26)
        self.btn_account_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_account_add.setToolTip("Add new isolated DistroKid / TuneCore account profile")
        self.btn_account_add.clicked.connect(self._prompt_add_account)
        nav.addWidget(self.btn_account_add)

        self.btn_account_rename = None
        self.btn_account_delete = None

        # Clean Single Dropdown for Portal Destinations (replaces 4 crowded buttons!)
        self.combo_portal_page = QComboBox()
        self.combo_portal_page.setFixedHeight(26)
        self.combo_portal_page.setMinimumWidth(128)
        self.combo_portal_page.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_portal_page.setMinimumContentsLength(10)
        self.combo_portal_page.addItem("➕ New Upload / Dashboard", "new_upload_url")
        self.combo_portal_page.addItem("🎵 Upload Single Song", "single_upload_url")
        self.combo_portal_page.addItem("💿 Upload Album / EP", "album_upload_url")
        self.combo_portal_page.addItem("📀 My Releases", "releases_url")
        self.combo_portal_page.addItem("📝 Store Lyrics & Sync", "lyrics_url")
        self.combo_portal_page.addItem("🤝 Royalty Splits / Teams", "splits_url")
        self.combo_portal_page.addItem("💰 Royalties & Sales", "royalties_url")
        self.combo_portal_page.addItem("📊 Spotify for Artists", "spotify_artists_url")
        self.combo_portal_page.addItem("🍎 Apple for Artists", "apple_artists_url")
        self.combo_portal_page.setToolTip("Jump directly to official DistroKid or TuneCore (web.tunecore.com) pages")
        self.combo_portal_page.activated.connect(self._on_portal_combo_activated)
        nav.addWidget(self.combo_portal_page)

        self.txt_url = QLineEdit(str(DISTRO_PLATFORMS[self.current_platform]["new_upload_url"]))
        self.txt_url.setFixedHeight(26)
        self.txt_url.setMinimumWidth(80)
        self.txt_url.returnPressed.connect(lambda: self.navigate_to(self.txt_url.text().strip()))
        nav.addWidget(self.txt_url, stretch=1)

        self.btn_reload = QPushButton("↻")
        self.btn_reload.setFixedSize(26, 26)
        self.btn_reload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reload.setToolTip("Reload page")
        self.btn_reload.clicked.connect(self._reload_page)
        nav.addWidget(self.btn_reload)

        # Grouped Secondary Account, Zoom & External Browser Tools
        self.btn_nav_tools = QPushButton("🧰 ▾")
        self.btn_nav_tools.setFixedHeight(26)
        self.btn_nav_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_tools.setToolTip("Account Rename/Delete, Page Zoom & External Browser")
        dtools_menu = QMenu(self)
        act_ext = dtools_menu.addAction("↗ Open Current Page in External Browser")
        act_ext.triggered.connect(self._open_external_browser)
        dtools_menu.addSeparator()
        act_ren = dtools_menu.addAction("✎ Rename Current Account Profile")
        act_ren.triggered.connect(self._prompt_rename_account)
        self.act_account_delete = dtools_menu.addAction("🗑 Delete Current Account Profile")
        self.act_account_delete.triggered.connect(self._prompt_delete_account)
        dtools_menu.addSeparator()
        zw = QWidget()
        zlay = QHBoxLayout(zw)
        zlay.setContentsMargins(10, 4, 10, 4)
        zlay.setSpacing(6)
        zlay.addWidget(QLabel("Zoom:"))
        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setFixedSize(24, 24)
        self.btn_zoom_out.clicked.connect(lambda: self._adjust_zoom(-0.1))
        zlay.addWidget(self.btn_zoom_out)
        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setFixedWidth(40)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_zoom.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        zlay.addWidget(self.lbl_zoom)
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedSize(24, 24)
        self.btn_zoom_in.clicked.connect(lambda: self._adjust_zoom(0.1))
        zlay.addWidget(self.btn_zoom_in)
        btn_zr = QPushButton("100%")
        btn_zr.setFixedHeight(24)
        btn_zr.clicked.connect(lambda: self._adjust_zoom(1.0 - self._zoom_factor))
        zlay.addWidget(btn_zr)
        zact = QWidgetAction(self)
        zact.setDefaultWidget(zw)
        dtools_menu.addAction(zact)
        self.btn_nav_tools.setMenu(dtools_menu)
        nav.addWidget(self.btn_nav_tools)
        self.btn_ext_browser = None
        self._rebuild_account_combo()

        self.btn_fullscreen = QPushButton("⛶ Full")
        self.btn_fullscreen.setFixedHeight(26)
        self.btn_fullscreen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fullscreen.setToolTip("Toggle Full Screen for Distributor Browser [F11 / Esc]")
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen_view)
        nav.addWidget(self.btn_fullscreen)

        root.addWidget(self.nav_bar)

        # ── 2. Split Workbench: Left Guided Release Builder | Right Embedded Browser ──
        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        self.dock_card = QFrame()
        self.dock_card.setObjectName("distroDockCard")
        self.dock_card.setMinimumWidth(415)
        self.dock_card.setMaximumWidth(560)
        d_lay = QVBoxLayout(self.dock_card)
        d_lay.setContentsMargins(8, 5, 8, 5)
        d_lay.setSpacing(4)

        # Row 1: Single Song vs. Full Album / EP Switcher
        mode_row = QHBoxLayout()
        mode_row.setSpacing(5)
        self.btn_mode_single = QPushButton("🎵 Single (1 Track)")
        self.btn_mode_single.setCheckable(True)
        self.btn_mode_single.setChecked(True)
        self.btn_mode_single.setFixedHeight(26)
        self.btn_mode_single.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_single.setToolTip("Prepare & auto-fill a 1-track Single release")
        self.btn_mode_single.clicked.connect(lambda: self.set_release_mode("single"))
        mode_row.addWidget(self.btn_mode_single, stretch=1)

        self.btn_mode_album = QPushButton("💿 Album / EP (2–30)")
        self.btn_mode_album.setCheckable(True)
        self.btn_mode_album.setChecked(False)
        self.btn_mode_album.setFixedHeight(26)
        self.btn_mode_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_album.setToolTip("Prepare & auto-fill a multi-track EP (2–6 tracks) or Album (7–30 tracks)")
        self.btn_mode_album.clicked.connect(lambda: self.set_release_mode("album"))
        mode_row.addWidget(self.btn_mode_album, stretch=1)
        d_lay.addLayout(mode_row)

        # Row 2: Clean 1-Click Studio Sync Menu + Store Title Fixer + Reset Menu
        sync_row = QHBoxLayout()
        sync_row.setSpacing(4)

        self.btn_pull_menu = QPushButton("📥 Pull Track ▾")
        self.btn_pull_menu.setFixedHeight(23)
        self.btn_pull_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pull_menu.setToolTip("Import audio & metadata from Mode 6 Mastering, Mode 2 Batch, or Mode 3 Editor")
        pull_menu = QMenu(self)
        act_p_m6 = QAction("🎛️ Pull from Mode 6 Mastering", self)
        act_p_m6.triggered.connect(self.pull_from_master_requested.emit)
        act_p_m2 = QAction("⚡ Pull from Mode 2 Batch Studio", self)
        act_p_m2.triggered.connect(self.pull_from_batch_requested.emit)
        act_p_m3 = QAction("✍️ Pull from Mode 3 Editor", self)
        act_p_m3.triggered.connect(self.pull_from_editor_requested.emit)
        pull_menu.addAction(act_p_m6)
        pull_menu.addAction(act_p_m2)
        pull_menu.addAction(act_p_m3)
        self.btn_pull_menu.setMenu(pull_menu)
        sync_row.addWidget(self.btn_pull_menu, stretch=1)

        self.btn_fix_titles = QPushButton("✨ Fix Titles")
        self.btn_fix_titles.setFixedHeight(23)
        self.btn_fix_titles.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fix_titles.setToolTip(
            "1-Click Store Title Shield: fixes ALL CAPS, strips '_Mastered_Pro' / '01 - ' suffixes, "
            "and formats '(feat. Artist)' to pass Apple Music & Spotify review"
        )
        self.btn_fix_titles.clicked.connect(self.auto_fix_all_store_titles)
        sync_row.addWidget(self.btn_fix_titles, stretch=1)

        self.btn_reset_menu = QPushButton("🧹 Reset")
        self.btn_reset_menu.setFixedHeight(23)
        self.btn_reset_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_menu.setToolTip("Clear Form, Delete Tracks/Staged Pack, Set Current as Default, or Restore Factory Defaults")
        reset_menu = QMenu(self)
        act_clear_form = QAction("🧹 Clear Release Form (Keep Artist Default)", self)
        act_clear_form.triggered.connect(self.clear_release_form)
        act_clear_tracks = QAction("🗑️ Clear Tracklist (Reset to 1 Empty Track)", self)
        act_clear_tracks.triggered.connect(self.clear_all_tracks)
        act_clear_lyrics = QAction("📝 Clear All Track Lyrics", self)
        act_clear_lyrics.triggered.connect(self.clear_all_track_lyrics)
        act_clear_cover = QAction("🖼️ Clear Cover Art", self)
        act_clear_cover.triggered.connect(self.clear_cover_art)
        act_clear_cookies = QAction("🍪 Clear Browser Profile Cookies", self)
        act_clear_cookies.triggered.connect(self.clear_browser_profile_data)
        act_set_def = QAction("⭐ Set Current Metadata as Default", self)
        act_set_def.triggered.connect(self.set_current_as_default)
        act_load_def = QAction("🔄 Load Saved Default", self)
        act_load_def.triggered.connect(lambda: self.apply_saved_defaults(silent=False))
        act_factory = QAction("↺ Restore Factory Defaults", self)
        act_factory.triggered.connect(self.restore_factory_defaults)
        for act in (act_clear_form, act_clear_tracks, act_clear_lyrics, act_clear_cover, act_clear_cookies):
            reset_menu.addAction(act)
        reset_menu.addSeparator()
        for act in (act_set_def, act_load_def, act_factory):
            reset_menu.addAction(act)
        self.btn_reset_menu.setMenu(reset_menu)
        sync_row.addWidget(self.btn_reset_menu)
        d_lay.addLayout(sync_row)

        # Clean 5-Step Sub-Tabs wrapped vertically in slim QScrollArea (hScroll=False, zero clipping!)
        self.dock_tabs = QTabWidget()
        self.dock_tabs.setUsesScrollButtons(False)
        self.dock_tabs.tabBar().setExpanding(True)
        self.dock_tabs.tabBar().setStyleSheet("QTabBar::tab { padding: 3px 4px; font-size: 11px; font-weight: 800; }")

        def _wrap_distro_tab(w: QWidget) -> QScrollArea:
            sa = QScrollArea()
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setWidgetResizable(True)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }")
            sa.setWidget(w)
            return sa

        self.dock_tabs.addTab(_wrap_distro_tab(self._build_step1_release_tab()), "1.Release")
        self.dock_tabs.addTab(_wrap_distro_tab(self._build_step2_tracklist_tab()), "2.Tracks")
        self.dock_tabs.addTab(_wrap_distro_tab(self._build_step3_splits_stores_tab()), "3.Splits")
        self.dock_tabs.addTab(_wrap_distro_tab(self._build_step4_qc_tab()), "4.QC")
        self.dock_tabs.addTab(_wrap_distro_tab(self._build_step5_vault_tab()), "5.Vault(0)")
        self._wrap_distro_tab = _wrap_distro_tab
        self.master_release_tab_index = -1
        d_lay.addWidget(self.dock_tabs, stretch=1)

        # ── Pinned Turbo + 2-Step Upload Action Footer (Always Visible, Never Clipped) ──
        self.action_footer = QFrame()
        self.action_footer.setObjectName("distroActionFooter")
        af_lay = QVBoxLayout(self.action_footer)
        af_lay.setContentsMargins(6, 5, 6, 5)
        af_lay.setSpacing(4)

        self.btn_turbo_stage_fill = QPushButton("🚀⚡ 1-Click Fast Stage + Auto-Fill")
        self.btn_turbo_stage_fill.setFixedHeight(28)
        self.btn_turbo_stage_fill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_turbo_stage_fill.setToolTip(
            "Fastest 1-Click Workflow:\n"
            "1. Fast-stages clean 24-bit WAVs + verified 3000×3000 RGB Cover in background (skips redundant re-mastering)\n"
            "2. Immediately runs DistroKid / TuneCore form Auto-Fill & arms Cover/WAV file pickers"
        )
        self.btn_turbo_stage_fill.clicked.connect(self._start_turbo_stage_and_autofill)
        af_lay.addWidget(self.btn_turbo_stage_fill)

        step_row = QHBoxLayout()
        step_row.setSpacing(5)
        self.btn_build_stage = QPushButton("📦 Step 1: Build Pack")
        self.btn_build_stage.setFixedHeight(26)
        self.btn_build_stage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_build_stage.setToolTip(
            "Validates metadata, prepares zero-EXIF 3000×3000 RGB Cover, "
            "stages clean-PCM 24-bit WAVs (parallel + skips re-mastering Mode 6 WAVs), exports Splits CSV & Clean Lyrics"
        )
        self.btn_build_stage.clicked.connect(self._start_build_staged_release_pack_async)
        step_row.addWidget(self.btn_build_stage, stretch=1)

        self.btn_autofill_form = QPushButton("⚡ Step 2: Auto-Fill DistroKid")
        self.btn_autofill_form.setFixedHeight(26)
        self.btn_autofill_form.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_autofill_form.setToolTip(
            "Populates Artist, Release Title, Genre, Release Date, Legal Songwriter, Track Titles, "
            "and TikTok Preview Hook start times on the open DistroKid / TuneCore form"
        )
        self.btn_autofill_form.clicked.connect(self.autofill_active_portal_form)
        step_row.addWidget(self.btn_autofill_form, stretch=1)
        af_lay.addLayout(step_row)

        sub_act_row = QHBoxLayout()
        sub_act_row.setSpacing(4)
        self.btn_upload_cover_portal = QPushButton("🖼️ Cover")
        self.btn_upload_cover_portal.setFixedHeight(23)
        self.btn_upload_cover_portal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_upload_cover_portal.setToolTip(
            "Automatically upload your 3000×3000px RGB Cover Art directly into TuneCore / DistroKid Upload Artwork"
        )
        self.btn_upload_cover_portal.clicked.connect(lambda: self.upload_cover_art_to_portal(auto_trigger_picker_fallback=True))
        sub_act_row.addWidget(self.btn_upload_cover_portal, stretch=1)

        self.btn_autofill_lyrics = QPushButton("📝 Lyrics")
        self.btn_autofill_lyrics.setFixedHeight(23)
        self.btn_autofill_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_autofill_lyrics.setToolTip("Inject clean plain-text lyrics (no [Tags]) into open store lyrics box & copy")
        self.btn_autofill_lyrics.clicked.connect(self.autofill_current_track_lyrics)
        sub_act_row.addWidget(self.btn_autofill_lyrics, stretch=1)

        self.btn_footer_tools = QPushButton("📂 Tools ▾")
        self.btn_footer_tools.setFixedHeight(23)
        self.btn_footer_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_footer_tools.setToolTip("Open staged release folder or reset Auto-Attach file queue")
        ft_menu = QMenu(self)
        act_ft_open = QAction("📂 Open Staged Release Folder", self)
        act_ft_open.triggered.connect(self._open_staged_folder)
        act_ft_videos = QAction("🎬 Export YouTube (16:9) + Shorts (9:16) Lyric Videos", self)
        act_ft_videos.triggered.connect(self._start_export_release_video_pack)
        act_ft_reset = QAction("↺ Reset Next-Audio Auto-Attach Queue", self)
        act_ft_reset.triggered.connect(self._reset_upload_file_queue)
        ft_menu.addAction(act_ft_open)
        ft_menu.addAction(act_ft_videos)
        ft_menu.addSeparator()
        ft_menu.addAction(act_ft_reset)
        self.btn_footer_tools.setMenu(ft_menu)
        sub_act_row.addWidget(self.btn_footer_tools, stretch=1)
        af_lay.addLayout(sub_act_row)

        attach_opts = QHBoxLayout()
        attach_opts.setSpacing(6)
        self.chk_auto_attach = QCheckBox("📎 Auto-Attach")
        self.chk_auto_attach.setChecked(True)
        self.chk_auto_attach.setToolTip("When clicking Cover or Track file pickers on DistroKid/TuneCore, auto-supply staged 3000px Cover & WAVs")
        self.chk_auto_step_fill = QCheckBox("Auto-Steps")
        self.chk_auto_step_fill.setChecked(False)
        self.chk_auto_step_fill.setToolTip("Automatically run form Auto-Fill after navigating to each TuneCore / DistroKid step page")
        self.chk_fast_pack = QCheckBox("⚡ Fast Pack")
        self.chk_fast_pack.setChecked(bool(config_manager.get("distro_fast_pack", True)))
        self.chk_fast_pack.setToolTip(
            "Turbo Packaging (~1-2s): skips optional 9:16 Spotify promo canvases & back cover during Step 1 "
            "and reuses already-mastered 24-bit WAVs + fresh 3000px cover"
        )
        self.chk_fast_pack.toggled.connect(lambda v: config_manager.set("distro_fast_pack", bool(v)))
        attach_opts.addWidget(self.chk_auto_attach)
        attach_opts.addWidget(self.chk_auto_step_fill)
        attach_opts.addWidget(self.chk_fast_pack)
        af_lay.addLayout(attach_opts)

        self.lbl_status = QLabel("📥 Tip: Drag & drop WAV/MP3 + Cover Art here, or click Step 1 & Step 2")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        af_lay.addWidget(self.lbl_status)

        d_lay.addWidget(self.action_footer)

        # ── Right Pane: Embedded Distributor Browser ──
        self.browser_container = QFrame()
        self.browser_container.setObjectName("distroBrowserContainer")
        self.browser_layout = QVBoxLayout(self.browser_container)
        self.browser_layout.setContentsMargins(0, 0, 0, 0)
        self.browser_layout.setSpacing(0)

        self.lbl_browser_placeholder = QLabel(
            f"🚀 Embedded {self.current_platform} Upload Browser\n\n"
            f"Persistent Login Profile: {self.current_account_slot}\n"
            f"Sign into your {self.current_platform} account here to upload Singles & Full Albums."
        )
        self.lbl_browser_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.browser_layout.addWidget(self.lbl_browser_placeholder)

        # Floating Overlay Bar for Full Screen Mode
        self.floating_fs_bar = QFrame(self.browser_container)
        self.floating_fs_bar.setObjectName("distroFloatingFsBar")
        fs_lay = QHBoxLayout(self.floating_fs_bar)
        fs_lay.setContentsMargins(10, 4, 10, 4)
        fs_lay.setSpacing(8)

        self.lbl_fs_info = QLabel("🚀 Distro Upload Full Screen")
        self.lbl_fs_info.setStyleSheet("color: #38bdf8; font-weight: 800; font-size: 11px;")
        fs_lay.addWidget(self.lbl_fs_info)

        self.btn_fs_toggle_dock = QPushButton("◀ Show Dock")
        self.btn_fs_toggle_dock.setFixedHeight(24)
        self.btn_fs_toggle_dock.clicked.connect(self._toggle_left_dock)
        fs_lay.addWidget(self.btn_fs_toggle_dock)

        self.btn_fs_autofill = QPushButton("⚡ Auto-Fill Form")
        self.btn_fs_autofill.setFixedHeight(24)
        self.btn_fs_autofill.clicked.connect(self.autofill_active_portal_form)
        fs_lay.addWidget(self.btn_fs_autofill)

        self.btn_fs_upload_cover = QPushButton("🖼️ Upload Cover")
        self.btn_fs_upload_cover.setFixedHeight(24)
        self.btn_fs_upload_cover.clicked.connect(lambda: self.upload_cover_art_to_portal(auto_trigger_picker_fallback=True))
        fs_lay.addWidget(self.btn_fs_upload_cover)

        self.btn_fs_exit = QPushButton("⛷️ Exit Full Screen (Esc / F11)")
        self.btn_fs_exit.setFixedHeight(24)
        self.btn_fs_exit.clicked.connect(self._exit_fullscreen_view)
        fs_lay.addWidget(self.btn_fs_exit)
        self.floating_fs_bar.hide()

        self.splitter.addWidget(self.dock_card)
        self.splitter.addWidget(self.browser_container)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([465, 900])

        root.addWidget(self.splitter, stretch=1)
        # Prevent long QLineEdit / QComboBox / QPushButton hints inside dock_card from pushing horizontal overflow
        for le in self.dock_card.findChildren(QLineEdit):
            if le.maximumWidth() > 200 and le.minimumWidth() == 0:
                le.setMinimumWidth(48)
        for cb in self.dock_card.findChildren(QComboBox):
            if cb.maximumWidth() > 200:
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                if cb.minimumContentsLength() == 0 or cb.minimumContentsLength() > 3:
                    cb.setMinimumContentsLength(2)
                cb.setMinimumWidth(40)
        self._update_autofill_button_label()

        # Keep long combo options from bloating left dock minimum width
        for cb in self.dock_card.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            if cb.minimumContentsLength() == 0:
                cb.setMinimumContentsLength(8)

    def add_master_release_step(self, page: QWidget) -> int:
        """Dock step 6: the Master view's distributor target, 25-distro QC and delivery pack."""
        if self.master_release_tab_index >= 0:
            return self.master_release_tab_index
        idx = self.dock_tabs.addTab(self._wrap_distro_tab(page), "6.Master")
        self.dock_tabs.setTabToolTip(idx, "From Master (Mode 6): distributor target, 25-distro QC, delivery pack and Vault")
        self.master_release_tab_index = idx
        return idx

    def show_master_release_step(self) -> bool:
        if self.master_release_tab_index < 0:
            return False
        if hasattr(self, "btn_toggle_dock") and not self.btn_toggle_dock.isChecked():
            self.btn_toggle_dock.click()
        self.dock_tabs.setCurrentIndex(self.master_release_tab_index)
        return True

    def _build_step1_release_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(5, 2, 5, 2)
        lay.setSpacing(2)

        # Saved Artist Profile Bar (1-Click Load / Save Artist Identity)
        prof_row = QHBoxLayout()
        prof_row.setSpacing(4)
        lbl_prof = QLabel("👤 Preset:")
        lbl_prof.setStyleSheet("font-size: 11px; font-weight: 800;")
        prof_row.addWidget(lbl_prof)

        self.combo_artist_profile = QComboBox()
        self.combo_artist_profile.setFixedHeight(22)
        self.combo_artist_profile.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_artist_profile.setMinimumContentsLength(6)
        self.combo_artist_profile.addItems(list(self.artist_profiles.keys()))
        self.combo_artist_profile.activated.connect(self._on_artist_profile_selected)
        prof_row.addWidget(self.combo_artist_profile, stretch=1)

        self.btn_save_profile = QPushButton("💾")
        self.btn_save_profile.setFixedSize(26, 22)
        self.btn_save_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_profile.setToolTip("Save current Artist Name, Legal Songwriter, Label & Genre into preset list")
        self.btn_save_profile.clicked.connect(self.save_current_artist_profile)
        prof_row.addWidget(self.btn_save_profile)

        self.btn_set_default_profile = QPushButton("⭐")
        self.btn_set_default_profile.setFixedSize(26, 22)
        self.btn_set_default_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_set_default_profile.setToolTip("Set current Artist, Songwriter, Label, Genres & Platform as startup Default")
        self.btn_set_default_profile.clicked.connect(self.set_current_as_default)
        prof_row.addWidget(self.btn_set_default_profile)

        self.btn_delete_profile = QPushButton("🗑️")
        self.btn_delete_profile.setFixedSize(26, 22)
        self.btn_delete_profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete_profile.setToolTip("Delete currently selected Artist Preset")
        self.btn_delete_profile.clicked.connect(self.delete_selected_artist_profile)
        prof_row.addWidget(self.btn_delete_profile)
        lay.addLayout(prof_row)

        # Live Distributor Recommendation & Smart Auto-Fill Guide Card
        self.platform_guide_bar = QFrame()
        self.platform_guide_bar.setObjectName("distroCoverCard")
        pg_lay = QVBoxLayout(self.platform_guide_bar)
        pg_lay.setContentsMargins(8, 5, 8, 5)
        pg_lay.setSpacing(4)
        self.lbl_platform_guide = QLabel("")
        self.lbl_platform_guide.setWordWrap(True)
        self.lbl_platform_guide.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_platform_guide.setStyleSheet("font-size: 11px; font-weight: 700; color: #c4b5fd;")
        pg_lay.addWidget(self.lbl_platform_guide)

        pg_btn_row = QHBoxLayout()
        pg_btn_row.setContentsMargins(0, 0, 0, 0)
        pg_btn_row.setSpacing(6)
        self.btn_ai_meta = QPushButton("🤖 AI Meta")
        self.btn_ai_meta.setFixedHeight(24)
        self.btn_ai_meta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_meta.setStyleSheet(
            "background: #0284c7; color: #ffffff; font-size: 11px; font-weight: 800; padding: 2px 10px; border-radius: 6px;"
        )
        self.btn_ai_meta.setToolTip(
            "AI Auto-Detect Genre, Secondary Genre, Language (Khmer/English), Explicit & Instrumental tags from Audio + Lyrics"
        )
        self.btn_ai_meta.clicked.connect(self.auto_detect_all_release_metadata)
        pg_btn_row.addWidget(self.btn_ai_meta, stretch=1)

        self.btn_smart_fill_info = QPushButton("✨ Smart Fill")
        self.btn_smart_fill_info.setFixedHeight(24)
        self.btn_smart_fill_info.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_smart_fill_info.setStyleSheet(
            "background: #7c3aed; color: #ffffff; font-size: 11px; font-weight: 800; padding: 2px 10px; border-radius: 6px;"
        )
        self.btn_smart_fill_info.setToolTip(
            "Smart-populate recommended TuneCore/DistroKid metadata (Release Date +14d, ©/℗ Owner, Performer/Producer, Clean Lyrics & Hook MM:SS)"
        )
        self.btn_smart_fill_info.clicked.connect(self.smart_fill_platform_info)
        pg_btn_row.addWidget(self.btn_smart_fill_info, stretch=1)
        pg_lay.addLayout(pg_btn_row)
        lay.addWidget(self.platform_guide_bar)
        self._refresh_platform_guide()

        # ── Card 1: Release Basics ──
        basics_card = QFrame()
        basics_card.setObjectName("distroSectionCard")
        bc_lay = QVBoxLayout(basics_card)
        bc_lay.setContentsMargins(8, 7, 8, 7)
        bc_lay.setSpacing(5)
        lbl_basics_hdr = QLabel("1. Release Basics")
        lbl_basics_hdr.setProperty("modernSection", True)
        bc_lay.addWidget(lbl_basics_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(5)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)

        self.lbl_release_title = QLabel("Single:")
        self.lbl_release_title.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.txt_release_title = QLineEdit("Midnight Neon Lights")
        self.txt_release_title.setFixedHeight(26)
        self.txt_release_title.setPlaceholderText("Song Title (Single) or Album / EP Title...")
        self.txt_release_title.textChanged.connect(self._on_release_title_edited)
        grid.addWidget(self.lbl_release_title, 0, 0)
        grid.addWidget(self.txt_release_title, 0, 1, 1, 2)

        lbl_art = QLabel("Artist:")
        lbl_art.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.txt_artist_name = QLineEdit("SMG Studio Artist")
        self.txt_artist_name.setFixedHeight(26)
        self.txt_artist_name.setPlaceholderText("Primary Stage / Band Name...")
        self.txt_artist_name.textChanged.connect(lambda _: self._schedule_preflight_qc())
        grid.addWidget(lbl_art, 1, 0)
        grid.addWidget(self.txt_artist_name, 1, 1, 1, 2)

        lbl_sw = QLabel("Writer:")
        lbl_sw.setStyleSheet("font-size: 11px; font-weight: 700;")
        lbl_sw.setToolTip("Mandatory: DistroKid & TuneCore require the songwriter's REAL legal First & Last Name")
        self.txt_sw_first = QLineEdit("Alex")
        self.txt_sw_first.setFixedHeight(26)
        self.txt_sw_first.setPlaceholderText("Legal First Name")
        self.txt_sw_first.textChanged.connect(lambda _: self._schedule_preflight_qc())
        self.txt_sw_last = QLineEdit("Rivers")
        self.txt_sw_last.setFixedHeight(26)
        self.txt_sw_last.setPlaceholderText("Legal Last Name")
        self.txt_sw_last.textChanged.connect(lambda _: self._schedule_preflight_qc())
        grid.addWidget(lbl_sw, 2, 0)
        grid.addWidget(self.txt_sw_first, 2, 1)
        grid.addWidget(self.txt_sw_last, 2, 2)

        lbl_gen = QLabel("Genres:")
        lbl_gen.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.combo_genre = QComboBox()
        self.combo_genre.setFixedHeight(26)
        self.combo_genre.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_genre.setMinimumContentsLength(5)
        self.combo_genre.addItems(DISTRO_GENRES)
        self.combo_genre.currentIndexChanged.connect(lambda _: self._refresh_platform_guide())
        self.combo_secondary_genre = QComboBox()
        self.combo_secondary_genre.setFixedHeight(26)
        self.combo_secondary_genre.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_secondary_genre.setMinimumContentsLength(5)
        self.combo_secondary_genre.addItems(["None (Optional)"] + DISTRO_GENRES)
        self.combo_secondary_genre.currentIndexChanged.connect(lambda _: self._refresh_platform_guide())
        grid.addWidget(lbl_gen, 3, 0)
        grid.addWidget(self.combo_genre, 3, 1)
        grid.addWidget(self.combo_secondary_genre, 3, 2)

        default_date = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
        lbl_ld = QLabel("Lang / Date:")
        lbl_ld.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.combo_language = QComboBox()
        self.combo_language.setFixedHeight(26)
        self.combo_language.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_language.setMinimumContentsLength(5)
        self.combo_language.addItems(DISTRO_LANGUAGES)
        self.combo_language.setCurrentText("English")
        self.txt_release_date = QLineEdit(default_date)
        self.txt_release_date.setFixedHeight(26)
        self.txt_release_date.setPlaceholderText("Release YYYY-MM-DD")
        grid.addWidget(lbl_ld, 4, 0)
        grid.addWidget(self.combo_language, 4, 1)
        grid.addWidget(self.txt_release_date, 4, 2)
        bc_lay.addLayout(grid)
        lay.addWidget(basics_card)

        # ── Card 2: Collapsible Credits, UPC & AI Disclosure ──
        credits_card = QFrame()
        credits_card.setObjectName("distroSectionCard")
        cr_outer = QVBoxLayout(credits_card)
        cr_outer.setContentsMargins(8, 6, 8, 7)
        cr_outer.setSpacing(5)

        self.btn_toggle_credits_card = QPushButton("▾  3. Credits, Label & AI Disclosure")
        self.btn_toggle_credits_card.setCheckable(True)
        self.btn_toggle_credits_card.setChecked(True)
        self.btn_toggle_credits_card.setFixedHeight(24)
        self.btn_toggle_credits_card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_credits_card.setStyleSheet(
            "text-align: left; border: none; background: transparent; font-size: 11.5px; font-weight: 800; padding: 1px 2px;"
        )
        cr_outer.addWidget(self.btn_toggle_credits_card)

        self.credits_body = QWidget()
        cr_body_lay = QVBoxLayout(self.credits_body)
        cr_body_lay.setContentsMargins(0, 0, 0, 0)
        cr_body_lay.setSpacing(5)

        grid_adv = QGridLayout()
        grid_adv.setHorizontalSpacing(6)
        grid_adv.setVerticalSpacing(5)
        grid_adv.setColumnStretch(1, 1)
        grid_adv.setColumnStretch(2, 1)

        lbl_dt = QLabel("Label / ©:")
        lbl_dt.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.txt_record_label = QLineEdit("SMG Independent Records")
        self.txt_record_label.setFixedHeight(26)
        self.txt_record_label.setPlaceholderText("Record Label")
        self.txt_copyright_holder = QLineEdit("SMG Independent Records")
        self.txt_copyright_holder.setFixedHeight(26)
        self.txt_copyright_holder.setPlaceholderText("© / ℗ Owner")
        grid_adv.addWidget(lbl_dt, 0, 0)
        grid_adv.addWidget(self.txt_record_label, 0, 1)
        grid_adv.addWidget(self.txt_copyright_holder, 0, 2)

        lbl_up = QLabel("UPC / Orig:")
        lbl_up.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.txt_upc = QLineEdit("")
        self.txt_upc.setFixedHeight(26)
        self.txt_upc.setPlaceholderText("UPC (Blank=Auto)")
        self.txt_upc.textChanged.connect(lambda _: self._schedule_preflight_qc())
        self.txt_original_release_date = QLineEdit("")
        self.txt_original_release_date.setFixedHeight(26)
        self.txt_original_release_date.setPlaceholderText("Orig Date (Re-Rel)")
        self.txt_original_release_date.setEnabled(False)
        grid_adv.addWidget(lbl_up, 1, 0)
        grid_adv.addWidget(self.txt_upc, 1, 1)
        grid_adv.addWidget(self.txt_original_release_date, 1, 2)

        lbl_perf = QLabel("Performer:")
        lbl_perf.setStyleSheet("font-size: 11px; font-weight: 700;")
        lbl_perf.setToolTip("Required by Apple Music / DistroKid: at least one Performer role & name per song")
        self.combo_performer_role = QComboBox()
        self.combo_performer_role.setEditable(True)
        self.combo_performer_role.setFixedHeight(26)
        self.combo_performer_role.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_performer_role.setMinimumContentsLength(5)
        self.combo_performer_role.addItems(DISTRO_PERFORMER_ROLES)
        self.combo_performer_role.setCurrentText("Vocals")
        self.combo_performer_role.setToolTip(
            "Select a role (e.g. Vocals, Synthesizer) or type comma-separated multi-roles (e.g. Vocals, Synthesizer) for '+ Add another performer'"
        )
        self.combo_performer_role.currentTextChanged.connect(lambda _: self._schedule_preflight_qc())
        self.combo_performer_role.editTextChanged.connect(lambda _: self._schedule_preflight_qc())
        self.txt_performer_name = QLineEdit("")
        self.txt_performer_name.setFixedHeight(26)
        self.txt_performer_name.setPlaceholderText("Name (Auto=Artist)")
        self.txt_performer_name.textChanged.connect(lambda _: self._schedule_preflight_qc())
        grid_adv.addWidget(lbl_perf, 2, 0)
        grid_adv.addWidget(self.combo_performer_role, 2, 1)
        grid_adv.addWidget(self.txt_performer_name, 2, 2)

        lbl_prod = QLabel("Producer:")
        lbl_prod.setStyleSheet("font-size: 11px; font-weight: 700;")
        lbl_prod.setToolTip("Required by Apple Music / DistroKid: at least one Producer role & name per song")
        self.combo_producer_role = QComboBox()
        self.combo_producer_role.setEditable(True)
        self.combo_producer_role.setFixedHeight(26)
        self.combo_producer_role.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_producer_role.setMinimumContentsLength(5)
        self.combo_producer_role.addItems(DISTRO_PRODUCER_ROLES)
        self.combo_producer_role.setCurrentText("Producer")
        self.combo_producer_role.setToolTip(
            "Select a role (e.g. Producer) or type comma-separated roles (e.g. Producer, Mixing Engineer) for '+ Add another producer'"
        )
        self.combo_producer_role.currentTextChanged.connect(lambda _: self._schedule_preflight_qc())
        self.combo_producer_role.editTextChanged.connect(lambda _: self._schedule_preflight_qc())
        self.txt_producer_name = QLineEdit("")
        self.txt_producer_name.setFixedHeight(26)
        self.txt_producer_name.setPlaceholderText("Name (Auto=Writer)")
        self.txt_producer_name.textChanged.connect(lambda _: self._schedule_preflight_qc())
        grid_adv.addWidget(lbl_prod, 3, 0)
        grid_adv.addWidget(self.combo_producer_role, 3, 1)
        grid_adv.addWidget(self.txt_producer_name, 3, 2)

        from app.release_disclosure import AI_DISCLOSURE_LEVELS
        lbl_disc = QLabel("AI Rights:")
        lbl_disc.setStyleSheet("font-size: 11px; font-weight: 700;")
        lbl_disc.setToolTip("Declare AI involvement honestly for DistroKid, TuneCore & streaming platforms")
        self.combo_ai_disclosure = QComboBox()
        self.combo_ai_disclosure.setFixedHeight(26)
        self.combo_ai_disclosure.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_ai_disclosure.setMinimumContentsLength(6)
        self.combo_ai_disclosure.addItems(AI_DISCLOSURE_LEVELS)
        self.combo_ai_disclosure.currentIndexChanged.connect(lambda _: self._schedule_preflight_qc())
        self.btn_ai_policy_log = QPushButton("🧾 Log")
        self.btn_ai_policy_log.setFixedHeight(26)
        self.btn_ai_policy_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_policy_log.setToolTip(
            "Open Per-Distributor AI Policy Checklist & Timestamped Human Authorship Contribution Log"
        )
        self.btn_ai_policy_log.clicked.connect(self.open_ai_disclosure_dialog)
        grid_adv.addWidget(lbl_disc, 4, 0)
        grid_adv.addWidget(self.combo_ai_disclosure, 4, 1)
        grid_adv.addWidget(self.btn_ai_policy_log, 4, 2)
        cr_body_lay.addLayout(grid_adv)

        flags_row = QHBoxLayout()
        flags_row.setSpacing(8)
        self.chk_explicit = QCheckBox("Explicit")
        self.chk_explicit.setChecked(False)
        self.chk_previously_released = QCheckBox("Prev Released")
        self.chk_previously_released.setChecked(False)
        self.chk_previously_released.setToolTip("Check only if this song was previously released (enables Original Release Date)")
        self.chk_previously_released.toggled.connect(self.txt_original_release_date.setEnabled)
        self.chk_auto_master = QCheckBox("24b WAV")
        self.chk_auto_master.setToolTip("24-bit WAV (-14 LUFS) Store Mastering")
        self.chk_auto_master.setChecked(True)
        flags_row.addWidget(self.chk_explicit)
        flags_row.addWidget(self.chk_previously_released)
        flags_row.addWidget(self.chk_auto_master, stretch=1)
        cr_body_lay.addLayout(flags_row)

        cr_outer.addWidget(self.credits_body)
        self.btn_toggle_credits_card.toggled.connect(
            lambda checked: (
                self.credits_body.setVisible(checked),
                self.btn_toggle_credits_card.setText(
                    "▾  3. Credits, Label & AI Disclosure" if checked else "▸  3. Credits, Label & AI Disclosure"
                ),
            )
        )
        self._credits_card_ref = credits_card

        # 3000x3000 Store-Compliant Cover Art Card
        self.cover_card = QFrame()
        self.cover_card.setObjectName("distroCoverCard")
        cc_lay = QHBoxLayout(self.cover_card)
        cc_lay.setContentsMargins(6, 3, 6, 3)
        cc_lay.setSpacing(6)

        self.lbl_cover_thumb = QLabel("3000×3000\nRGB")
        self.lbl_cover_thumb.setFixedSize(64, 64)
        self.lbl_cover_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_cover_thumb.setStyleSheet(
            "border: 1px solid #38bdf8; border-radius: 8px; font-size: 11px; font-weight: 800;"
        )
        cc_lay.addWidget(self.lbl_cover_thumb)

        cov_right = QVBoxLayout()
        cov_right.setSpacing(4)
        lbl_cov_hdr = QLabel("2. 🖼️ Cover Art (3000×3000 RGB)")
        lbl_cov_hdr.setProperty("modernSection", True)
        cov_right.addWidget(lbl_cov_hdr)

        style_row = QHBoxLayout()
        style_row.setSpacing(5)
        self.combo_cover_style = QComboBox()
        self.combo_cover_style.setFixedHeight(26)
        self.combo_cover_style.setMinimumWidth(78)
        self.combo_cover_style.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_cover_style.setMinimumContentsLength(5)
        for s_key, s_info in STYLE_PRESETS.items():
            self.combo_cover_style.addItem(s_info["name"], s_key)
        style_row.addWidget(self.combo_cover_style, stretch=3)

        self.combo_cover_layout = QComboBox()
        self.combo_cover_layout.setFixedHeight(26)
        self.combo_cover_layout.setMinimumWidth(74)
        self.combo_cover_layout.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_cover_layout.setMinimumContentsLength(5)
        self.combo_cover_layout.addItems(list(COVER_LAYOUT_MODES))
        self.combo_cover_layout.setToolTip("3000×3000 Front Cover Typography Layout (Classic Centered | Editorial Modern | Clean Art Only)")
        self.combo_cover_layout.currentIndexChanged.connect(lambda _i: self._reapply_cover_layout())
        style_row.addWidget(self.combo_cover_layout, stretch=2)

        self.chk_cover_use_ai_art = QCheckBox("AI")
        self.chk_cover_use_ai_art.setFixedWidth(36)
        self.chk_cover_use_ai_art.setToolTip(
            "Use Gemini AI Image API (gemini-2.5-flash-image) to generate Suno & TuneCore-grade 3000px artwork on 'Feed All Music' or '3000px'"
        )
        style_row.addWidget(self.chk_cover_use_ai_art, stretch=0)
        cov_right.addLayout(style_row)

        cov_btns = QHBoxLayout()
        cov_btns.setSpacing(4)
        self.btn_cover_from_music = QPushButton("🎵 Auto")
        self.btn_cover_from_music.setFixedHeight(23)
        self.btn_cover_from_music.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cover_from_music.setToolTip(
            "Analyze all tracks' audio (BPM, Key, Energy, Brightness) + lyrics on this release to design a unified 3000×3000 cover & palette"
        )
        self.btn_cover_from_music.clicked.connect(self.design_cover_from_all_music)
        cov_btns.addWidget(self.btn_cover_from_music, stretch=1)

        self.btn_cover_menu = QPushButton("🎨 Art ▾")
        self.btn_cover_menu.setFixedHeight(23)
        self.btn_cover_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cover_menu.setToolTip("Render 3000×3000 preset, open Interactive Cover Art Designer, or load an image file")
        cov_menu = QMenu(self)
        act_c_3k = QAction("🎨 Render 3000×3000 Cover Preset", self)
        act_c_3k.triggered.connect(self._generate_3000_cover)
        act_c_des = QAction("✏️ Open Interactive Cover Designer", self)
        act_c_des.triggered.connect(self.open_cover_designer)
        act_c_img = QAction("📂 Pick Image File (JPG/PNG)...", self)
        act_c_img.triggered.connect(self._browse_and_fit_cover)
        cov_menu.addAction(act_c_3k)
        cov_menu.addAction(act_c_des)
        cov_menu.addSeparator()
        cov_menu.addAction(act_c_img)
        self.btn_cover_menu.setMenu(cov_menu)
        cov_btns.addWidget(self.btn_cover_menu, stretch=1)

        self.btn_clear_cover = QPushButton("✕")
        self.btn_clear_cover.setFixedSize(23, 23)
        self.btn_clear_cover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_cover.setToolTip("Clear current cover artwork")
        self.btn_clear_cover.clicked.connect(self.clear_cover_art)
        cov_btns.addWidget(self.btn_clear_cover)
        cov_right.addLayout(cov_btns)

        self.lbl_cover_status = QLabel("✅ Verified 3000×3000 px RGB")
        self.lbl_cover_status.setWordWrap(True)
        self.lbl_cover_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #10b981;")
        cov_right.addWidget(self.lbl_cover_status)

        cc_lay.addLayout(cov_right, stretch=1)
        lay.addWidget(self.cover_card)
        lay.addWidget(self._credits_card_ref)
        lay.addStretch(1)
        return w

    def _build_step2_tracklist_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(5)

        top_hdr = QVBoxLayout()
        top_hdr.setSpacing(3)
        self.lbl_tracklist_banner = QLabel("🎵 Single (1 Track)")
        self.lbl_tracklist_banner.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_tracklist_banner.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        top_hdr.addWidget(self.lbl_tracklist_banner)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(4)

        self.btn_add_audio = QPushButton("+ Audio")
        self.btn_add_audio.setFixedHeight(23)
        self.btn_add_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_audio.setToolTip("Add WAV/MP3/FLAC file(s) — 2+ files automatically switch to Album/EP mode")
        self.btn_add_audio.clicked.connect(self._browse_add_audio_tracks)
        top_bar.addWidget(self.btn_add_audio)

        self.btn_add_empty_track = QPushButton("+ Track")
        self.btn_add_empty_track.setFixedHeight(23)
        self.btn_add_empty_track.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_empty_track.clicked.connect(self._add_blank_album_track)
        top_bar.addWidget(self.btn_add_empty_track)

        self.btn_detect_hooks = QPushButton("🎯 Hooks")
        self.btn_detect_hooks.setFixedHeight(23)
        self.btn_detect_hooks.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detect_hooks.setToolTip(
            "Auto-detect the best 15s-30s Chorus / TikTok Preview Clip start timestamp (MM:SS) for every track"
        )
        self.btn_detect_hooks.clicked.connect(self.detect_all_track_hooks)
        top_bar.addWidget(self.btn_detect_hooks)

        self.btn_auto_order = QPushButton("🎹 Order")
        self.btn_auto_order.setFixedHeight(23)
        self.btn_auto_order.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_order.setToolTip("AI Album Sequencer: Order Album/EP tracks by BPM & energy arc (Opener -> Climax -> Closer)")
        self.btn_auto_order.clicked.connect(self.auto_order_album_tracks)
        top_bar.addWidget(self.btn_auto_order)
        top_bar.addStretch(1)

        self.btn_move_up = QPushButton("▲")
        self.btn_move_up.setFixedSize(24, 23)
        self.btn_move_up.clicked.connect(lambda: self._move_selected_track(-1))
        top_bar.addWidget(self.btn_move_up)

        self.btn_move_down = QPushButton("▼")
        self.btn_move_down.setFixedSize(24, 23)
        self.btn_move_down.clicked.connect(lambda: self._move_selected_track(1))
        top_bar.addWidget(self.btn_move_down)

        self.btn_remove_track = QPushButton("✕")
        self.btn_remove_track.setFixedSize(24, 23)
        self.btn_remove_track.setToolTip("Remove selected track")
        self.btn_remove_track.clicked.connect(self._remove_selected_track)
        top_bar.addWidget(self.btn_remove_track)
        top_hdr.addLayout(top_bar)
        lay.addLayout(top_hdr)

        self.table_tracks = QTableWidget(0, 5)
        self.table_tracks.setHorizontalHeaderLabels(["#", "Track Title", "Hook", "WAV", "Lyrics"])
        self.table_tracks.verticalHeader().setVisible(False)
        self.table_tracks.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_tracks.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_tracks.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_tracks.setFixedHeight(112)
        hdr = self.table_tracks.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_tracks.setColumnWidth(0, 24)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_tracks.setColumnWidth(2, 50)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_tracks.setColumnWidth(3, 46)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_tracks.setColumnWidth(4, 50)
        self.table_tracks.itemSelectionChanged.connect(self._on_track_selection_changed)
        lay.addWidget(self.table_tracks)

        # Selected Track Details (Title + Hook Start + Preview Hook + Audio + ISRC)
        tr_grid = QGridLayout()
        tr_grid.setHorizontalSpacing(5)
        tr_grid.setVerticalSpacing(4)
        tr_grid.setColumnStretch(1, 1)

        tr_grid.addWidget(QLabel("Title:"), 0, 0)
        self.txt_track_title = QLineEdit()
        self.txt_track_title.setFixedHeight(25)
        self.txt_track_title.setPlaceholderText("Track Title...")
        self.txt_track_title.textChanged.connect(self._on_inspector_track_edited)
        tr_grid.addWidget(self.txt_track_title, 0, 1)

        self.txt_track_isrc = QLineEdit()
        self.txt_track_isrc.setFixedHeight(25)
        self.txt_track_isrc.setPlaceholderText("ISRC Opt.")
        self.txt_track_isrc.setFixedWidth(72)
        self.txt_track_isrc.textChanged.connect(self._on_inspector_track_edited)
        tr_grid.addWidget(self.txt_track_isrc, 0, 2, 1, 2)

        tr_grid.addWidget(QLabel("Audio:"), 1, 0)
        self.txt_track_audio = QLineEdit()
        self.txt_track_audio.setFixedHeight(25)
        self.txt_track_audio.setPlaceholderText("Attach .wav / .mp3 file...")
        self.txt_track_audio.textChanged.connect(self._on_inspector_track_edited)
        tr_grid.addWidget(self.txt_track_audio, 1, 1)

        self.btn_attach_track_audio = QPushButton("📂 File")
        self.btn_attach_track_audio.setFixedHeight(25)
        self.btn_attach_track_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_attach_track_audio.clicked.connect(self._attach_audio_for_selected_track)
        tr_grid.addWidget(self.btn_attach_track_audio, 1, 2)

        self.btn_preview_hook = QPushButton("▶ Hook")
        self.btn_preview_hook.setFixedHeight(25)
        self.btn_preview_hook.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_preview_hook.setToolTip("Audition attached audio starting right at the TikTok / Store Preview Hook timestamp")
        self.btn_preview_hook.clicked.connect(self._toggle_preview_hook_audio)
        tr_grid.addWidget(self.btn_preview_hook, 1, 3)

        tr_grid.addWidget(QLabel("Credits:"), 2, 0)
        cred_row = QHBoxLayout()
        cred_row.setSpacing(4)
        self.txt_track_performer = QLineEdit()
        self.txt_track_performer.setFixedHeight(24)
        self.txt_track_performer.setPlaceholderText("Performer (e.g. Synthesizer: Name)")
        self.txt_track_performer.setToolTip(
            "Optional per-song Performer override for DistroKid 'Add credits for each song': e.g. 'Synthesizer: Somnang Bou' or 'Vocals, Synthesizer'"
        )
        self.txt_track_performer.textChanged.connect(self._on_inspector_track_edited)
        self.txt_track_producer = QLineEdit()
        self.txt_track_producer.setFixedHeight(24)
        self.txt_track_producer.setPlaceholderText("Producer (e.g. Producer: Name)")
        self.txt_track_producer.setToolTip(
            "Optional per-song Producer override for DistroKid 'Add credits for each song': e.g. 'Producer: Somnang Bou' or 'Producer, Mixing Engineer'"
        )
        self.txt_track_producer.textChanged.connect(self._on_inspector_track_edited)
        cred_row.addWidget(self.txt_track_performer, stretch=1)
        cred_row.addWidget(self.txt_track_producer, stretch=1)
        tr_grid.addLayout(cred_row, 2, 1, 1, 3)

        lay.addLayout(tr_grid)

        # Hook Timestamp + Clean Lyrics Header Split cleanly onto 2 slim rows (zero horizontal scroll!)
        hook_row = QHBoxLayout()
        hook_row.setSpacing(5)
        lbl_hk = QLabel("TikTok Hook:")
        lbl_hk.setStyleSheet("font-size: 11px; font-weight: 800;")
        hook_row.addWidget(lbl_hk)

        self.txt_track_hook = QLineEdit("00:42")
        self.txt_track_hook.setFixedSize(56, 24)
        self.txt_track_hook.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.txt_track_hook.setToolTip("TikTok / Apple Music Preview Clip Start Time (MM:SS) — auto-filled on upload form!")
        self.txt_track_hook.textChanged.connect(self._on_inspector_track_edited)
        hook_row.addWidget(self.txt_track_hook)

        self.chk_track_explicit = QCheckBox("Expl")
        self.chk_track_explicit.setToolTip("Mark selected track as Explicit Lyrics")
        self.chk_track_explicit.toggled.connect(self._on_inspector_track_edited)
        hook_row.addWidget(self.chk_track_explicit)

        self.chk_track_instrumental = QCheckBox("Inst")
        self.chk_track_instrumental.setToolTip("Mark selected track as Instrumental (no sung lyrics)")
        self.chk_track_instrumental.toggled.connect(self._on_inspector_track_edited)
        hook_row.addWidget(self.chk_track_instrumental)
        hook_row.addStretch(1)
        lay.addLayout(hook_row)

        lyr_hdr = QHBoxLayout()
        lyr_hdr.setSpacing(5)
        lbl_lyr = QLabel("Lyrics:")
        lbl_lyr.setStyleSheet("font-size: 11px; font-weight: 800;")
        lyr_hdr.addWidget(lbl_lyr, stretch=1)

        self.btn_clean_lyrics = QPushButton("🧹 Clean Lyrics")
        self.btn_clean_lyrics.setFixedHeight(23)
        self.btn_clean_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clean_lyrics.setToolTip("Strip [Verse], [Chorus], [Am] chords & punctuation for Apple Music / Spotify compliance")
        self.btn_clean_lyrics.clicked.connect(self.clean_all_track_lyrics)
        lyr_hdr.addWidget(self.btn_clean_lyrics)
        lay.addLayout(lyr_hdr)

        self.txt_track_lyrics = QPlainTextEdit()
        self.txt_track_lyrics.setPlaceholderText("Plain sung lyrics for Apple Music, Spotify, DistroKid & TuneCore...")
        self.txt_track_lyrics.textChanged.connect(self._on_inspector_track_edited)
        lay.addWidget(self.txt_track_lyrics, stretch=1)
        return w

    def _build_step3_splits_stores_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        # Store Delivery & Promo Assets Card
        st_card = QFrame()
        st_card.setObjectName("distroCoverCard")
        st_lay = QVBoxLayout(st_card)
        st_lay.setContentsMargins(8, 7, 8, 7)
        st_lay.setSpacing(5)

        lbl_st_hdr = QLabel("🌍 Store Delivery, Content ID & Promo")
        lbl_st_hdr.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lbl_st_hdr.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        st_lay.addWidget(lbl_st_hdr)

        self.chk_store_all = QCheckBox("150+ Stores (Spotify, Apple, Tidal)")
        self.chk_store_all.setToolTip("Deliver to All 150+ Streaming Stores (Spotify, Apple Music, Amazon, Tidal, etc.)")
        self.chk_store_all.setChecked(True)
        st_lay.addWidget(self.chk_store_all)

        self.chk_store_social = QCheckBox("TikTok, Reels & YouTube Shorts")
        self.chk_store_social.setToolTip("TikTok, Instagram Reels & YouTube Shorts Viral Audio Pack")
        self.chk_store_social.setChecked(True)
        st_lay.addWidget(self.chk_store_social)

        self.chk_store_cid = QCheckBox("YouTube Content ID Monetization")
        self.chk_store_cid.setToolTip("YouTube Content ID & Social Monetization (100% Original Audio)")
        self.chk_store_cid.setChecked(False)
        st_lay.addWidget(self.chk_store_cid)

        self.chk_export_canvas = QCheckBox("9:16 Canvas (1080×1920) & Copy")
        self.chk_export_canvas.setToolTip("Generate 9:16 Vertical Canvas (1080×1920) & Social Launch Copy")
        self.chk_export_canvas.setChecked(True)
        st_lay.addWidget(self.chk_export_canvas)

        self.chk_accept_mandatory = QCheckBox("Accept Mandatory Store Terms")
        self.chk_accept_mandatory.setChecked(True)
        self.chk_accept_mandatory.setToolTip(
            "Automatically check all 5 DistroKid 'Important checkboxes (mandatory)' & TuneCore distribution confirmations during Auto-Fill"
        )
        st_lay.addWidget(self.chk_accept_mandatory)

        lay.addWidget(st_card)

        # Collaborator Royalty Splits (DistroKid Teams / TuneCore Splits)
        sp_hdr = QVBoxLayout()
        sp_hdr.setSpacing(3)
        self.lbl_splits_total = QLabel("🤝 Royalty Splits: 100% ✅")
        self.lbl_splits_total.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_splits_total.setStyleSheet("font-size: 10.5px; font-weight: 800; color: #10b981;")
        sp_hdr.addWidget(self.lbl_splits_total)

        sp_btns = QHBoxLayout()
        sp_btns.setSpacing(4)
        self.btn_add_split = QPushButton("+ Co-Writer")
        self.btn_add_split.setFixedHeight(23)
        self.btn_add_split.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_split.clicked.connect(self._add_collaborator_split)
        sp_btns.addWidget(self.btn_add_split)

        self.btn_even_splits = QPushButton("⚖️ Even %")
        self.btn_even_splits.setFixedHeight(23)
        self.btn_even_splits.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_even_splits.setToolTip("Divide 100% equally across all listed collaborators")
        self.btn_even_splits.clicked.connect(self._balance_even_splits)
        sp_btns.addWidget(self.btn_even_splits)
        sp_btns.addStretch(1)

        self.btn_remove_split = QPushButton("✕")
        self.btn_remove_split.setFixedSize(24, 23)
        self.btn_remove_split.setToolTip("Delete selected collaborator split row")
        self.btn_remove_split.clicked.connect(self._remove_selected_split)
        sp_btns.addWidget(self.btn_remove_split)

        self.btn_reset_splits = QPushButton("↺ 100%")
        self.btn_reset_splits.setFixedHeight(23)
        self.btn_reset_splits.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_splits.setToolTip("Clear co-writers and reset to 100% Primary Artist")
        self.btn_reset_splits.clicked.connect(self.reset_splits_to_owner)
        sp_btns.addWidget(self.btn_reset_splits)
        sp_hdr.addLayout(sp_btns)
        lay.addLayout(sp_hdr)

        self.table_splits = QTableWidget(0, 3)
        self.table_splits.setHorizontalHeaderLabels(["Collaborator / Role", "Account Email", "Share %"])
        self.table_splits.verticalHeader().setVisible(False)
        self.table_splits.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        shdr = self.table_splits.horizontalHeader()
        shdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        shdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        shdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_splits.setColumnWidth(2, 68)
        self.table_splits.cellChanged.connect(self._on_splits_cell_edited)
        lay.addWidget(self.table_splits, stretch=1)
        return w

    def _build_step4_qc_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        hdr_row = QHBoxLayout()
        self.lbl_qc_score = QLabel("🛡️ Store Pre-Flight Score: 100/100")
        self.lbl_qc_score.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_qc_score.setStyleSheet("font-size: 10.5px; font-weight: 800;")
        hdr_row.addWidget(self.lbl_qc_score, stretch=1)

        self.btn_run_qc = QPushButton("🔄 QC")
        self.btn_run_qc.setFixedHeight(24)
        self.btn_run_qc.setToolTip("Run Store Pre-Flight QC Check")
        self.btn_run_qc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run_qc.clicked.connect(self.run_preflight_qc)
        hdr_row.addWidget(self.btn_run_qc)
        lay.addLayout(hdr_row)

        self.txt_qc_report = QTextEdit()
        self.txt_qc_report.setReadOnly(True)
        self.txt_qc_report.setStyleSheet("font-family: 'Consolas', monospace; font-size: 11px;")
        lay.addWidget(self.txt_qc_report, stretch=1)

        self.lbl_stage_path = QLabel("📁 Staged Release Folder: Not built yet (Click Step 1 below)")
        self.lbl_stage_path.setWordWrap(True)
        self.lbl_stage_path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_stage_path.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(self.lbl_stage_path)

        st_btns = QHBoxLayout()
        st_btns.setSpacing(4)
        self.btn_copy_stage_path = QPushButton("📋 Copy")
        self.btn_copy_stage_path.setFixedHeight(24)
        self.btn_copy_stage_path.setToolTip("Copy Staged Release Folder path")
        self.btn_copy_stage_path.clicked.connect(self._copy_stage_path)
        st_btns.addWidget(self.btn_copy_stage_path, stretch=1)

        self.btn_open_stage_dir = QPushButton("📂 Folder")
        self.btn_open_stage_dir.setFixedHeight(24)
        self.btn_open_stage_dir.clicked.connect(self._open_staged_folder)
        st_btns.addWidget(self.btn_open_stage_dir, stretch=1)

        self.btn_delete_staged = QPushButton("🗑️ Delete")
        self.btn_delete_staged.setFixedHeight(24)
        self.btn_delete_staged.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_delete_staged.setToolTip("Delete the exported staged release folder from disk")
        self.btn_delete_staged.clicked.connect(self.delete_staged_release_dir)
        st_btns.addWidget(self.btn_delete_staged, stretch=1)
        lay.addLayout(st_btns)

        self.btn_export_stem_proof = QPushButton("🛡️ Stem-Proof Appeal ZIP")
        self.btn_export_stem_proof.setFixedHeight(25)
        self.btn_export_stem_proof.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_stem_proof.setToolTip(
            "Extracts 24-bit multi-track WAV stems + SHA-256 DSP Edit Proof ZIP for TuneCore, Believe, AWAL, CD Baby & DistroKid appeals"
        )
        self.btn_export_stem_proof.setStyleSheet(
            "background: #1d4ed8; color: #ffffff; font-weight: 800; font-size: 11px; border-radius: 5px; padding: 3px 8px;"
        )
        self.btn_export_stem_proof.clicked.connect(self.export_stem_proof_appeal_pack)
        lay.addWidget(self.btn_export_stem_proof)

        self.btn_mark_uploaded = QPushButton("✅ Mark Uploaded & Archive")
        self.btn_mark_uploaded.setFixedHeight(26)
        self.btn_mark_uploaded.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_mark_uploaded.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mark_uploaded.setToolTip(
            "Record that this Single/Album was submitted to DistroKid/TuneCore and archive its kept folder to Uploaded_Archive/ to prevent duplicate uploads"
        )
        self.btn_mark_uploaded.setStyleSheet(
            "background: #0f766e; color: #ffffff; font-weight: 800; font-size: 11px; border-radius: 5px; padding: 3px 8px;"
        )
        self.btn_mark_uploaded.clicked.connect(self.mark_current_release_uploaded)
        lay.addWidget(self.btn_mark_uploaded)
        return w

    def _build_step5_vault_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(5)
        self.lbl_vault_hdr = QLabel("📦 Upload-Ready Vault")
        self.lbl_vault_hdr.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_vault_hdr.setStyleSheet("font-size: 10px; font-weight: 800;")
        top.addWidget(self.lbl_vault_hdr, stretch=1)

        self.combo_vault_filter = QComboBox()
        self.combo_vault_filter.setFixedHeight(23)
        self.combo_vault_filter.addItems(["All", "Ready", "Queued", "Staged", "Uploaded"])
        self.combo_vault_filter.currentTextChanged.connect(lambda _t: self.refresh_vault_table())
        top.addWidget(self.combo_vault_filter)

        self.btn_vault_refresh = QPushButton("↻")
        self.btn_vault_refresh.setFixedSize(23, 23)
        self.btn_vault_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_refresh.setToolTip("Reload Upload-Ready Vault index from disk")
        self.btn_vault_refresh.clicked.connect(self.refresh_vault_table)
        top.addWidget(self.btn_vault_refresh)
        lay.addLayout(top)

        self.txt_vault_search = QLineEdit()
        self.txt_vault_search.setFixedHeight(23)
        self.txt_vault_search.setPlaceholderText("🔍 Search Title, Artist, ISRC, UPC...")
        self.txt_vault_search.textChanged.connect(lambda _t: self.refresh_vault_table())
        lay.addWidget(self.txt_vault_search)

        self.table_vault = QTableWidget(0, 4)
        self.table_vault.setHorizontalHeaderLabels(["Title", "LUFS / QC", "Status", "Artist"])
        self.table_vault.verticalHeader().setVisible(False)
        self.table_vault.verticalHeader().setDefaultSectionSize(22)
        self.table_vault.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_vault.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table_vault.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        vhdr = self.table_vault.horizontalHeader()
        vhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        vhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table_vault.setColumnWidth(1, 66)
        vhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_vault.setColumnWidth(2, 58)
        vhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_vault.setColumnWidth(3, 68)
        self.table_vault.doubleClicked.connect(lambda _idx: self.load_selected_vault_entry(append=False))
        lay.addWidget(self.table_vault, stretch=1)

        row1 = QHBoxLayout()
        row1.setSpacing(4)
        self.btn_vault_load_single = QPushButton("🎵 Single")
        self.btn_vault_load_single.setFixedHeight(25)
        self.btn_vault_load_single.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_load_single.setToolTip("Load selected kept master into Mode 7 as a Single release")
        self.btn_vault_load_single.clicked.connect(lambda: self.load_selected_vault_entry(append=False))
        row1.addWidget(self.btn_vault_load_single, stretch=1)

        self.btn_vault_add_album = QPushButton("💿 +Album")
        self.btn_vault_add_album.setFixedHeight(25)
        self.btn_vault_add_album.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_add_album.setToolTip("Append selected kept master to the current Mode 7 Album/EP queue")
        self.btn_vault_add_album.clicked.connect(lambda: self.load_selected_vault_entry(append=True))
        row1.addWidget(self.btn_vault_add_album, stretch=1)

        self.btn_vault_keep_current = QPushButton("📌 Keep")
        self.btn_vault_keep_current.setFixedHeight(25)
        self.btn_vault_keep_current.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_keep_current.setToolTip("Save the active Mode 7 track & artwork directly into the Upload-Ready Vault")
        self.btn_vault_keep_current.clicked.connect(self.keep_active_mode7_track_to_vault)
        row1.addWidget(self.btn_vault_keep_current, stretch=1)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(4)
        self.btn_vault_mark_uploaded = QPushButton("✅ Uploaded")
        self.btn_vault_mark_uploaded.setFixedHeight(25)
        self.btn_vault_mark_uploaded.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_mark_uploaded.setToolTip("Mark selected vault entry Uploaded and archive its folder into Uploaded_Archive/")
        self.btn_vault_mark_uploaded.clicked.connect(self.mark_selected_vault_uploaded)
        row2.addWidget(self.btn_vault_mark_uploaded, stretch=1)

        self.btn_vault_open_dir = QPushButton("📂 Folder")
        self.btn_vault_open_dir.setFixedHeight(25)
        self.btn_vault_open_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_open_dir.clicked.connect(self.open_selected_vault_folder)
        row2.addWidget(self.btn_vault_open_dir, stretch=1)

        self.btn_vault_open_dossier = QPushButton("📜 Dossier")
        self.btn_vault_open_dossier.setFixedHeight(25)
        self.btn_vault_open_dossier.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_open_dossier.setToolTip("Open transparent Rights_and_Provenance_Dossier.txt for the selected kept master")
        self.btn_vault_open_dossier.clicked.connect(self.open_selected_vault_dossier)
        row2.addWidget(self.btn_vault_open_dossier, stretch=1)

        self.btn_vault_delete = QPushButton("🗑️")
        self.btn_vault_delete.setFixedSize(26, 25)
        self.btn_vault_delete.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_delete.setToolTip("Remove selected entry from Upload-Ready Vault")
        self.btn_vault_delete.clicked.connect(self.delete_selected_vault_entry)
        row2.addWidget(self.btn_vault_delete)
        lay.addLayout(row2)

        row3 = QHBoxLayout()
        row3.setSpacing(4)
        self.btn_vault_make_video = QPushButton("🎬 Video")
        self.btn_vault_make_video.setFixedHeight(25)
        self.btn_vault_make_video.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_make_video.setToolTip("Render 16:9 YouTube Visualizer Video or 9:16 TikTok 30s Hook Reel")
        self.btn_vault_make_video.clicked.connect(self.open_video_studio_for_active)
        row3.addWidget(self.btn_vault_make_video, stretch=1)

        self.btn_vault_promo_kit = QPushButton("📣 Promo")
        self.btn_vault_promo_kit.setFixedHeight(25)
        self.btn_vault_promo_kit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_promo_kit.setToolTip("Generate Spotify Editorial Pitch, YouTube SEO, TikTok/FB Captions & Split Sheet")
        self.btn_vault_promo_kit.clicked.connect(self.open_promo_kit_for_active)
        row3.addWidget(self.btn_vault_promo_kit, stretch=1)

        self.btn_vault_daw_session = QPushButton("🎤 DAW")
        self.btn_vault_daw_session.setFixedHeight(25)
        self.btn_vault_daw_session.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_daw_session.setToolTip("Export 24-bit Human Vocal Recording & DAW Session Pack (Instrumental + Guide Vocal + Click Track + Checklist)")
        self.btn_vault_daw_session.clicked.connect(self.open_daw_session_for_active)
        row3.addWidget(self.btn_vault_daw_session, stretch=1)

        self.btn_vault_export_csv = QPushButton("📊 CSV")
        self.btn_vault_export_csv.setFixedHeight(25)
        self.btn_vault_export_csv.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_vault_export_csv.setToolTip("Export full Release Catalog Ledger (ISRC, UPC, LUFS, Distributor, Status) as CSV")
        self.btn_vault_export_csv.clicked.connect(self.export_vault_catalog_csv)
        row3.addWidget(self.btn_vault_export_csv, stretch=1)
        lay.addLayout(row3)
        return w

    # ── Drag & Drop Release Dropzone (Cover Art + Single/Album Audio Routing) ──
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        dropped_paths: List[str] = []
        for u in event.mimeData().urls():
            lp = u.toLocalFile()
            if lp and Path(lp).exists():
                p = Path(lp)
                if p.is_dir():
                    for child in sorted(p.iterdir()):
                        if child.is_file():
                            dropped_paths.append(str(child))
                else:
                    dropped_paths.append(str(p))
        self.handle_dropped_files(dropped_paths)
        event.acceptProposedAction()

    def handle_dropped_files(self, file_paths: List[str]):
        audio_exts = {".wav", ".flac", ".mp3", ".m4a", ".ogg"}
        image_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

        audio_files = [p for p in file_paths if Path(p).suffix.lower() in audio_exts and Path(p).exists()]
        image_files = [p for p in file_paths if Path(p).suffix.lower() in image_exts and Path(p).exists()]

        if image_files:
            out_p = Path.home() / ".lyric_ai_writer" / "distro_covers" / "Dropped_Cover_3000x3000.jpg"
            normalize_image_to_store_3000(image_files[0], out_p)
            self._set_cover_file(str(out_p))

        if audio_files:
            self.import_audio_files(audio_files)

        if image_files or audio_files:
            self.lbl_status.setText(
                f"📥 Dropped {len(audio_files)} audio track(s) & {len(image_files)} cover image(s) — auto-formatted!"
            )

    # ── Saved Artist Profiles & Store Title Shield ──
    def save_current_artist_profile(self):
        artist = self.txt_artist_name.text().strip() or "Independent Artist"
        self.artist_profiles[artist] = {
            "artist_name": artist,
            "songwriter_first": self.txt_sw_first.text().strip(),
            "songwriter_last": self.txt_sw_last.text().strip(),
            "record_label": self.txt_record_label.text().strip(),
            "copyright_holder": self.txt_copyright_holder.text().strip(),
            "primary_genre": self.combo_genre.currentText(),
            "secondary_genre": self.combo_secondary_genre.currentText(),
            "language": self.combo_language.currentText(),
            "performer_role": self.combo_performer_role.currentText(),
            "performer_name": self.txt_performer_name.text().strip(),
            "producer_role": self.combo_producer_role.currentText(),
            "producer_name": self.txt_producer_name.text().strip(),
        }
        config_manager.set("distro_artist_profiles", self.artist_profiles)
        self.combo_artist_profile.blockSignals(True)
        self.combo_artist_profile.clear()
        self.combo_artist_profile.addItems(list(self.artist_profiles.keys()))
        self.combo_artist_profile.setCurrentText(artist)
        self.combo_artist_profile.blockSignals(False)
        self.lbl_status.setText(f"💾 Saved Artist Profile '{artist}' for 1-click reuse on future Singles & Albums!")

    def _on_artist_profile_selected(self, _idx: int):
        prof_name = self.combo_artist_profile.currentText()
        prof = self.artist_profiles.get(prof_name)
        if not prof:
            return
        self.txt_artist_name.setText(prof.get("artist_name", prof_name))
        self.txt_sw_first.setText(prof.get("songwriter_first", ""))
        self.txt_sw_last.setText(prof.get("songwriter_last", ""))
        self.txt_record_label.setText(prof.get("record_label", ""))
        if prof.get("copyright_holder"):
            self.txt_copyright_holder.setText(prof["copyright_holder"])
        g_idx = self.combo_genre.findText(prof.get("primary_genre", "Pop"))
        if g_idx >= 0:
            self.combo_genre.setCurrentIndex(g_idx)
        sg_idx = self.combo_secondary_genre.findText(prof.get("secondary_genre", "None (Optional)"))
        if sg_idx >= 0:
            self.combo_secondary_genre.setCurrentIndex(sg_idx)
        l_idx = self.combo_language.findText(prof.get("language", "English"))
        if l_idx >= 0:
            self.combo_language.setCurrentIndex(l_idx)
        if prof.get("performer_role"):
            self.combo_performer_role.setCurrentText(str(prof["performer_role"]))
        if "performer_name" in prof:
            self.txt_performer_name.setText(str(prof.get("performer_name", "")))
        if prof.get("producer_role"):
            self.combo_producer_role.setCurrentText(str(prof["producer_role"]))
        if "producer_name" in prof:
            self.txt_producer_name.setText(str(prof.get("producer_name", "")))
        self.run_preflight_qc()
        self.lbl_status.setText(f"👤 Loaded Artist Profile: {prof_name}")

    def delete_selected_artist_profile(self):
        prof_name = self.combo_artist_profile.currentText()
        if not prof_name or len(self.artist_profiles) <= 1:
            self.lbl_status.setText("⚠️ Keep at least 1 Artist Profile in presets.")
            return
        self.artist_profiles.pop(prof_name, None)
        config_manager.set("distro_artist_profiles", self.artist_profiles)
        self.combo_artist_profile.blockSignals(True)
        self.combo_artist_profile.clear()
        self.combo_artist_profile.addItems(list(self.artist_profiles.keys()))
        self.combo_artist_profile.setCurrentIndex(0)
        self.combo_artist_profile.blockSignals(False)
        self._on_artist_profile_selected(0)
        self.lbl_status.setText(f"🗑️ Deleted Artist Profile: {prof_name}")

    def set_current_as_default(self):
        defaults = {
            "platform": self.current_platform,
            "release_mode": self.release_mode,
            "artist_name": self.txt_artist_name.text().strip() or "SMG Studio Artist",
            "songwriter_first": self.txt_sw_first.text().strip(),
            "songwriter_last": self.txt_sw_last.text().strip(),
            "record_label": self.txt_record_label.text().strip(),
            "copyright_holder": self.txt_copyright_holder.text().strip(),
            "primary_genre": self.combo_genre.currentText(),
            "secondary_genre": self.combo_secondary_genre.currentText(),
            "language": self.combo_language.currentText(),
            "performer_role": self.combo_performer_role.currentText(),
            "performer_name": self.txt_performer_name.text().strip(),
            "producer_role": self.combo_producer_role.currentText(),
            "producer_name": self.txt_producer_name.text().strip(),
            "cover_style": str(self.combo_cover_style.currentData() or "cyberpunk_neon"),
            "cover_layout_mode": self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)",
            "auto_master": self.chk_auto_master.isChecked(),
            "auto_attach": self.chk_auto_attach.isChecked(),
            "auto_step_fill": self.chk_auto_step_fill.isChecked(),
            "store_all": self.chk_store_all.isChecked(),
            "store_social": self.chk_store_social.isChecked(),
            "store_cid": self.chk_store_cid.isChecked(),
            "export_canvas": self.chk_export_canvas.isChecked(),
        }
        config_manager.set("distro_defaults", defaults)
        self.save_current_artist_profile()
        self.lbl_status.setText(
            f"⭐ Saved '{defaults['artist_name']}' ({defaults['platform']} • {defaults['primary_genre']}) as startup Default!"
        )

    def apply_saved_defaults(self, silent: bool = False):
        defaults = config_manager.get("distro_defaults", None)
        if not isinstance(defaults, dict) or not defaults:
            if not silent:
                self.lbl_status.setText("ℹ️ No custom default saved yet — click '⭐ Default' to set one.")
            return
        if defaults.get("platform") in DISTRO_PLATFORMS:
            self.set_platform(str(defaults["platform"]))
        if defaults.get("release_mode") in ("single", "album"):
            self.set_release_mode(str(defaults["release_mode"]))
        self.txt_artist_name.setText(str(defaults.get("artist_name", "SMG Studio Artist")))
        self.txt_sw_first.setText(str(defaults.get("songwriter_first", "Alex")))
        self.txt_sw_last.setText(str(defaults.get("songwriter_last", "Rivers")))
        self.txt_record_label.setText(str(defaults.get("record_label", "SMG Independent Records")))
        self.txt_copyright_holder.setText(str(defaults.get("copyright_holder", "SMG Independent Records")))
        for combo, key in [
            (self.combo_genre, "primary_genre"),
            (self.combo_secondary_genre, "secondary_genre"),
            (self.combo_language, "language"),
            (self.combo_performer_role, "performer_role"),
            (self.combo_producer_role, "producer_role"),
        ]:
            idx = combo.findText(str(defaults.get(key, "")))
            if idx >= 0:
                combo.setCurrentIndex(idx)
        self.txt_performer_name.setText(str(defaults.get("performer_name", "")))
        self.txt_producer_name.setText(str(defaults.get("producer_name", "")))
        c_idx = self.combo_cover_style.findData(defaults.get("cover_style", "cyberpunk_neon"))
        if c_idx >= 0:
            self.combo_cover_style.setCurrentIndex(c_idx)
        if hasattr(self, "combo_cover_layout") and defaults.get("cover_layout_mode"):
            l_idx = self.combo_cover_layout.findText(str(defaults["cover_layout_mode"]))
            if l_idx >= 0:
                self.combo_cover_layout.setCurrentIndex(l_idx)
        self.chk_auto_master.setChecked(bool(defaults.get("auto_master", True)))
        self.chk_auto_attach.setChecked(bool(defaults.get("auto_attach", True)))
        self.chk_auto_step_fill.setChecked(bool(defaults.get("auto_step_fill", False)))
        self.chk_store_all.setChecked(bool(defaults.get("store_all", True)))
        self.chk_store_social.setChecked(bool(defaults.get("store_social", True)))
        self.chk_store_cid.setChecked(bool(defaults.get("store_cid", False)))
        self.chk_export_canvas.setChecked(bool(defaults.get("export_canvas", True)))
        if self.splits:
            sw_full = f"{self.txt_sw_first.text().strip()} {self.txt_sw_last.text().strip()}".strip()
            self.splits[0]["name"] = sw_full or self.txt_artist_name.text().strip()
            self._refresh_splits_table()
        if not silent:
            self.run_preflight_qc()
            self.lbl_status.setText("🔄 Loaded your saved Default Artist & Release preferences!")

    def clear_cover_art(self):
        self.cover_path = ""
        self.lbl_cover_thumb.setPixmap(QPixmap())
        self.lbl_cover_thumb.setText("No Cover\n(3000×3000)")
        self.lbl_cover_status.setText("⚠️ No cover selected — click 'Generate 3000px' or 'Browse Image'")
        self.lbl_cover_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #f59e0b;")
        self.run_preflight_qc()
        self.lbl_status.setText("🧹 Cleared cover artwork.")

    def clear_all_track_lyrics(self):
        for tr in self.tracks:
            tr["lyrics"] = ""
        self._load_track_into_inspector(self.selected_track_idx)
        self._refresh_track_table()
        self.run_preflight_qc()
        self.lbl_status.setText("🗑️ Cleared lyrics across all tracks.")

    def clear_all_tracks(self):
        self.tracks = [{
            "title": "",
            "audio_path": "",
            "hook_start": "00:42",
            "lyrics": "",
            "featured_artist": "",
            "isrc": "",
            "explicit": False,
            "instrumental": False,
        }]
        self.selected_track_idx = 0
        self._next_audio_upload_idx = 0
        self.set_release_mode("single")
        self._refresh_track_table()
        self._load_track_into_inspector(0)
        self.run_preflight_qc()
        self.lbl_status.setText("🗑️ Cleared tracklist back to 1 empty track.")

    def reset_splits_to_owner(self):
        sw_full = f"{self.txt_sw_first.text().strip()} {self.txt_sw_last.text().strip()}".strip()
        owner = sw_full or self.txt_artist_name.text().strip() or "Primary Artist"
        self.splits = [{
            "name": owner,
            "role": "Primary Artist & Songwriter",
            "email": "artist@example.com",
            "share_pct": 100.0,
        }]
        self._refresh_splits_table()
        self.run_preflight_qc()
        self.lbl_status.setText("↺ Reset Royalty Splits to 100% Primary Artist.")

    def clear_release_form(self):
        self.txt_release_title.blockSignals(True)
        self.txt_release_title.setText("")
        self.txt_release_title.blockSignals(False)
        self.txt_upc.setText("")
        self.chk_explicit.setChecked(False)
        self.chk_previously_released.setChecked(False)
        self.txt_original_release_date.setText("")
        self.txt_release_date.setText((datetime.date.today() + datetime.timedelta(days=7)).isoformat())
        self.last_stage_dir = ""
        self.lbl_stage_path.setText("📁 Staged Release Folder: Not built yet (Click Step 1 below)")
        self.clear_all_tracks()
        self.clear_cover_art()
        self.reset_splits_to_owner()
        self.run_preflight_qc()
        self.lbl_status.setText("🧹 Cleared release form for a fresh release (kept your Artist Default)!")

    def restore_factory_defaults(self):
        config_manager.set("distro_defaults", None)
        self.set_platform("DistroKid")
        self.set_release_mode("single")
        self.txt_release_title.blockSignals(True)
        self.txt_release_title.setText("Midnight Neon Lights")
        self.txt_release_title.blockSignals(False)
        self.txt_artist_name.setText("SMG Studio Artist")
        self.txt_sw_first.setText("Alex")
        self.txt_sw_last.setText("Rivers")
        self.txt_record_label.setText("SMG Independent Records")
        self.txt_copyright_holder.setText("SMG Independent Records")
        self.txt_upc.setText("")
        self.chk_explicit.setChecked(False)
        self.chk_previously_released.setChecked(False)
        self.txt_original_release_date.setText("")
        self.txt_release_date.setText((datetime.date.today() + datetime.timedelta(days=7)).isoformat())
        self.combo_genre.setCurrentText("Pop")
        self.combo_secondary_genre.setCurrentIndex(0)
        self.combo_language.setCurrentText("English")
        self.combo_performer_role.setCurrentText("Vocals")
        self.txt_performer_name.setText("")
        self.combo_producer_role.setCurrentText("Producer")
        self.txt_producer_name.setText("")
        self.chk_auto_master.setChecked(True)
        self.chk_auto_attach.setChecked(True)
        self.chk_auto_step_fill.setChecked(False)
        self.chk_store_all.setChecked(True)
        self.chk_store_social.setChecked(True)
        self.chk_store_cid.setChecked(False)
        self.chk_export_canvas.setChecked(True)
        self.tracks = [{
            "title": "Midnight Neon Lights",
            "audio_path": "",
            "hook_start": "00:42",
            "lyrics": (
                "Streetlights flicker on the wet windshield glass\n"
                "Every mile marker lets the old doubts pass\n\n"
                "Underneath the midnight neon lights\n"
                "We are turning broken yesterdays to flights"
            ),
            "featured_artist": "",
            "isrc": "",
            "explicit": False,
            "instrumental": False,
        }]
        self.selected_track_idx = 0
        self._next_audio_upload_idx = 0
        self.last_stage_dir = ""
        self.lbl_stage_path.setText("📁 Staged Release Folder: Not built yet (Click Step 1 below)")
        self._generate_3000_cover()
        self.reset_splits_to_owner()
        self._refresh_track_table()
        self._load_track_into_inspector(0)
        self.run_preflight_qc()
        self.lbl_status.setText("↺ Restored factory studio defaults for Mode 7 Distro!")

    def delete_staged_release_dir(self):
        target = self.last_stage_dir
        if not target or not Path(target).exists():
            self.lbl_status.setText("ℹ️ No staged release folder on disk to delete.")
            return
        shutil.rmtree(target, ignore_errors=True)
        self.last_stage_dir = ""
        self.lbl_stage_path.setText("📁 Staged Release Folder: Deleted from disk")
        self.lbl_status.setText(f"🗑️ Deleted staged release folder: {Path(target).name}")

    def clear_browser_profile_data(self):
        if self.web_profile is not None:
            try:
                self.web_profile.cookieStore().deleteAllCookies()
                self.web_profile.clearHttpCache()
            except Exception:
                pass
        p_dir = self._profile_dir(self.current_account_id)
        for sub in ("cache", "storage"):
            sub_p = p_dir / sub
            if sub_p.exists():
                shutil.rmtree(sub_p, ignore_errors=True)
        if self.web_view is not None and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            self.web_view.reload()
        self.lbl_status.setText(f"🍪 Cleared cookies & cache for profile '{self.current_account_slot}'.")

    def auto_fix_all_store_titles(self):
        fixed_rel = format_store_compliant_title(self.txt_release_title.text())
        self.txt_release_title.blockSignals(True)
        self.txt_release_title.setText(fixed_rel)
        self.txt_release_title.blockSignals(False)

        for idx, tr in enumerate(self.tracks):
            raw_t = str(tr.get("title", "")) or (fixed_rel if idx == 0 and self.release_mode == "single" else f"Song {idx + 1}")
            tr["title"] = format_store_compliant_title(raw_t, str(tr.get("featured_artist", "")))
        if self.release_mode == "single" and self.tracks:
            self.tracks[0]["title"] = fixed_rel

        self._refresh_track_table()
        self._load_track_into_inspector(self.selected_track_idx)
        self.run_preflight_qc()
        self.lbl_status.setText("✨ Applied Apple Music / Spotify Title Case & stripped forbidden mastering suffixes!")

    # ── Collaborator Royalty Splits Management ──
    def _refresh_splits_table(self):
        self._updating_splits_table = True
        self.table_splits.setRowCount(0)
        self.table_splits.clearContents()
        self.table_splits.setRowCount(len(self.splits))
        for r, sp in enumerate(self.splits):
            name_item = QTableWidgetItem(str(sp.get("name", "")))
            email_item = QTableWidgetItem(str(sp.get("email", "")))
            pct_item = QTableWidgetItem(f"{float(sp.get('share_pct', 0.0)):g}")
            pct_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_splits.setItem(r, 0, name_item)
            self.table_splits.setItem(r, 1, email_item)
            self.table_splits.setItem(r, 2, pct_item)
        self._updating_splits_table = False
        self._update_splits_total_badge()

    def _on_splits_cell_edited(self, row: int, col: int):
        if self._updating_splits_table or row < 0 or row >= len(self.splits):
            return
        item = self.table_splits.item(row, col)
        val = item.text().strip() if item else ""
        if col == 0:
            self.splits[row]["name"] = val
        elif col == 1:
            self.splits[row]["email"] = val
        elif col == 2:
            try:
                num = max(0.0, min(100.0, float(val.replace("%", "").strip() or "0")))
            except ValueError:
                num = 0.0
            self.splits[row]["share_pct"] = num
        self._update_splits_total_badge()
        self.run_preflight_qc()

    def _update_splits_total_badge(self):
        tot = round(sum(float(s.get("share_pct", 0.0) or 0.0) for s in self.splits), 2)
        ok = abs(tot - 100.0) < 0.05
        self.lbl_splits_total.setText(f"🤝 Royalty Splits: {tot:g}% {'✅' if ok else '⚠️ (Must = 100%)'}")
        self.lbl_splits_total.setStyleSheet(
            f"font-size: 10.5px; font-weight: 800; color: {'#10b981' if ok else '#f59e0b'};"
        )

    def _add_collaborator_split(self):
        self.splits.append({
            "name": f"Collaborator {len(self.splits) + 1}",
            "role": "Producer / Co-Writer",
            "email": "cowriter@example.com",
            "share_pct": 0.0,
        })
        self._refresh_splits_table()
        self.run_preflight_qc()

    def _balance_even_splits(self):
        n = len(self.splits)
        if n == 0:
            return
        base = round(100.0 / n, 2)
        for i, sp in enumerate(self.splits):
            sp["share_pct"] = round(100.0 - base * (n - 1), 2) if i == n - 1 else base
        self._refresh_splits_table()
        self.run_preflight_qc()

    def _remove_selected_split(self):
        row = self.table_splits.currentRow()
        if len(self.splits) <= 1:
            self.splits[0]["share_pct"] = 100.0
            self._refresh_splits_table()
            self.run_preflight_qc()
            return
        del self.splits[max(0, row)]
        self._refresh_splits_table()
        self.run_preflight_qc()

    # ── Chorus / TikTok Hook Detector & Audio Preview ──
    def detect_all_track_hooks(self):
        for tr in self.tracks:
            tr["hook_start"] = detect_hook_start_timestamp(
                str(tr.get("audio_path", "")),
                str(tr.get("lyrics", "")),
            )
        self._refresh_track_table()
        self._load_track_into_inspector(self.selected_track_idx)
        self.lbl_status.setText("🎯 Detected optimal Chorus / TikTok Preview Hook start time (MM:SS) for all tracks!")

    def auto_order_album_tracks(self):
        """AI Album Sequencer: Reorder multi-track Album/EP songs by energy & BPM arc."""
        if len(self.tracks) < 2:
            self.lbl_status.setText("ℹ️ Add 2+ tracks in Album/EP mode to run AI Track Sequencer.")
            return
        seq = recommend_album_track_order(self.tracks)
        self.tracks = list(seq.get("ordered_tracks") or self.tracks)
        if self.release_mode != "album":
            self.set_release_mode("album", suppress_placeholder=True)
        else:
            self._refresh_track_table()
        self._load_track_into_inspector(0)
        self.run_preflight_qc()
        self.lbl_status.setText(f"🎹 {seq.get('summary', 'Album tracks ordered cleanly!')}")

    def auto_detect_all_release_metadata(self) -> Dict[str, object]:
        """AI Auto-Detect Genre, Secondary Genre, Language, Explicit/Instrumental & Performer Role from Audio + Lyrics."""
        det = auto_detect_release_metadata(
            self._visible_tracks(),
            artist_name=self.txt_artist_name.text().strip(),
            release_title=self.txt_release_title.text().strip(),
        )
        pri_g = str(det.get("primary_genre") or "Pop")
        sec_g = str(det.get("secondary_genre") or "")
        lang = str(det.get("language") or "English")

        g_idx = self.combo_genre.findText(pri_g, Qt.MatchFlag.MatchExactly)
        if g_idx >= 0:
            self.combo_genre.blockSignals(True)
            self.combo_genre.setCurrentIndex(g_idx)
            self.combo_genre.blockSignals(False)
        if sec_g and sec_g != pri_g:
            sg_idx = self.combo_secondary_genre.findText(sec_g, Qt.MatchFlag.MatchExactly)
            if sg_idx >= 0:
                self.combo_secondary_genre.setCurrentIndex(sg_idx)
        else:
            self.combo_secondary_genre.setCurrentIndex(0)

        l_idx = self.combo_language.findText(lang, Qt.MatchFlag.MatchExactly)
        if l_idx >= 0:
            self.combo_language.setCurrentIndex(l_idx)

        self.chk_explicit.setChecked(bool(det.get("explicit", False)))
        enr_tracks = list(det.get("enriched_tracks") or [])
        for idx, tr in enumerate(self._visible_tracks()):
            exp_flags = list(det.get("track_explicit_flags") or [])
            inst_flags = list(det.get("track_instrumental_flags") or [])
            if idx < len(exp_flags):
                tr["explicit"] = bool(exp_flags[idx])
            if idx < len(inst_flags):
                tr["instrumental"] = bool(inst_flags[idx])
            if idx < len(enr_tracks):
                if not str(tr.get("lyrics", "")).strip() and enr_tracks[idx].get("lyrics"):
                    tr["lyrics"] = enr_tracks[idx]["lyrics"]
                if not str(tr.get("style", "")).strip() and enr_tracks[idx].get("style"):
                    tr["style"] = enr_tracks[idx]["style"]

        perf_role = str(det.get("performer_role") or "Vocals")
        if self.combo_performer_role.currentText() in ("Vocals", "Programming"):
            self.combo_performer_role.setCurrentText(perf_role)

        if self.release_mode == "album":
            cur_rel = self.txt_release_title.text().strip().lower()
            if not cur_rel or "studio album" in cur_rel or "midnight neon lights" == cur_rel:
                sug = str(det.get("album_title_suggestion") or "").strip()
                if sug:
                    self.txt_release_title.blockSignals(True)
                    self.txt_release_title.setText(sug)
                    self.txt_release_title.blockSignals(False)

        self._refresh_platform_guide()
        self._refresh_track_table()
        self._load_track_into_inspector(self.selected_track_idx)
        self.run_preflight_qc()
        self.lbl_status.setText(f"🤖 AI Detected Store Metadata → {det.get('summary', '')}")
        return det

    def _toggle_preview_hook_audio(self):
        if self.hook_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.hook_player.stop()
            return
        vis = self._visible_tracks()
        if not vis:
            return
        tr = vis[min(self.selected_track_idx, len(vis) - 1)]
        ap = str(tr.get("audio_path", "")).strip()
        if not ap or not Path(ap).exists():
            self.lbl_status.setText("⚠️ Attach a WAV/MP3 file to this track first to audition its Hook timestamp.")
            return
        seek_ms = parse_mmss_to_ms(str(tr.get("hook_start", "00:42")))
        self.hook_player.setSource(QUrl.fromLocalFile(ap))
        self.hook_player.setPosition(seek_ms)
        self.hook_player.play()
        self.lbl_status.setText(f"🎧 Playing '{tr.get('title', 'Track')}' from Hook @ {tr.get('hook_start', '00:42')}...")

    def _on_hook_playback_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_preview_hook.setText("⏹ Stop")
        else:
            self.btn_preview_hook.setText("▶ Hook")

    # ── Cover Art Generation & Validation ──
    def _ensure_default_cover(self):
        cache_p = self._default_cover_cache_path()
        layout_mode = self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)"
        title = self.txt_release_title.text().strip() or "Midnight Neon Lights"
        artist = self.txt_artist_name.text().strip() or "SMG Studio Artist"
        if not cache_p.exists() or self._studio_cover_meta is None:
            generate_store_cover_3000(
                title=title,
                artist=artist,
                style_key="cyberpunk_neon",
                output_path=cache_p,
                layout_mode=layout_mode,
            )
            self._studio_cover_meta = (title, artist, layout_mode, str(cache_p))
        self._set_cover_file(str(cache_p))

    def _sync_studio_cover_to_form(self):
        """Re-renders studio-generated artwork whenever Release Title, Artist, or Layout drifts so TuneCore never flags text mismatches."""
        if not self.cover_path or not Path(self.cover_path).exists():
            return
        cov_name = Path(self.cover_path).name
        if cov_name not in ("Preview_Cover_3000x3000.jpg", "Album_DNA_Cover_3000x3000.jpg"):
            return
        layout_mode = self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)"
        title = self.txt_release_title.text().strip() or "Untitled Release"
        artist = self.txt_artist_name.text().strip() or "Independent Artist"
        cur_sig = (title, artist, layout_mode, str(self.cover_path))
        if self._studio_cover_meta == cur_sig:
            return
        self._reapply_cover_layout()

    def _reapply_cover_layout(self):
        layout_mode = self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)"
        style_key = self.combo_cover_style.currentData() or "cyberpunk_neon"
        title = self.txt_release_title.text().strip() or "Untitled Release"
        artist = self.txt_artist_name.text().strip() or "Independent Artist"
        base_img = self._last_ai_base_artwork if (hasattr(self, "chk_cover_use_ai_art") and self.chk_cover_use_ai_art.isChecked()) else None
        out_p = Path(self.cover_path) if (self.cover_path and Path(self.cover_path).name in ("Preview_Cover_3000x3000.jpg", "Album_DNA_Cover_3000x3000.jpg")) else self._default_cover_cache_path()
        generate_store_cover_3000(
            title=title,
            artist=artist,
            style_key=str(style_key),
            output_path=out_p,
            layout_mode=layout_mode,
            audio_dna=getattr(self, "_last_album_dna", None),
            base_artwork=base_img,
        )
        self._studio_cover_meta = (title, artist, layout_mode, str(out_p))
        self._set_cover_file(str(out_p))
        self.lbl_status.setText(f"🎨 Applied Cover Layout: {layout_mode}")

    def _start_ai_cover_worker(self, prompt: str, ctx: Dict[str, object]):
        if self._ai_cover_worker is not None and self._ai_cover_worker.isRunning():
            self.lbl_status.setText("⏳ Gemini AI Cover Art generation already running...")
            return
        if hasattr(self, "btn_gen_cover"):
            self.btn_gen_cover.setEnabled(False)
        if hasattr(self, "btn_cover_from_music"):
            self.btn_cover_from_music.setEnabled(False)
        self.lbl_cover_status.setText("🤖 Generating Gemini AI 1:1 Cover Art...")
        self.lbl_status.setText("🤖 Calling Gemini Image API (gemini-2.5-flash-image) for Suno & TuneCore artwork...")
        self._ai_cover_worker = _AICoverWorker(prompt, ctx, aspect_ratio="1:1")
        self._ai_cover_worker.finished_art.connect(self._on_ai_cover_finished)
        self._ai_cover_worker.start()

    def _on_ai_cover_finished(self, base_img, info: str, ctx: Dict[str, object]):
        if hasattr(self, "btn_gen_cover"):
            self.btn_gen_cover.setEnabled(True)
        if hasattr(self, "btn_cover_from_music"):
            self.btn_cover_from_music.setEnabled(True)
        self._last_ai_base_artwork = base_img
        out_p = Path(str(ctx.get("out_path") or self._default_cover_cache_path()))
        r_title = str(ctx.get("title") or "Untitled Release")
        r_artist = str(ctx.get("artist") or "Independent Artist")
        r_layout = str(ctx.get("layout_mode") or "Clean Art Only (No Text)")
        generate_store_cover_3000(
            title=r_title,
            artist=r_artist,
            style_key=str(ctx.get("style_key") or "cyberpunk_neon"),
            output_path=out_p,
            layout_mode=r_layout,
            audio_dna=ctx.get("audio_dna"),
            base_artwork=base_img,
        )
        self._studio_cover_meta = (r_title, r_artist, r_layout, str(out_p))
        self._set_cover_file(str(out_p))
        if base_img is not None:
            self.lbl_cover_status.setText(f"✅ {info} → 3000×3000 Clean RGB ({out_p.name})")
            self.lbl_status.setText(f"✅ Gemini {info} composited cleanly to 3000×3000 RGB for Suno & TuneCore/DistroKid!")
        else:
            self.lbl_cover_status.setText(f"⚠️ {info} — using Studio Fallback")
            self.lbl_status.setText(f"⚠️ {info} — rendered crisp 3000×3000 fallback artwork.")

    def _generate_3000_cover(self):
        style_key = str(self.combo_cover_style.currentData() or "cyberpunk_neon")
        layout_mode = self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)"
        title = self.txt_release_title.text().strip() or "Untitled Release"
        artist = self.txt_artist_name.text().strip() or "Independent Artist"
        genre = self.combo_genre.currentText() if hasattr(self, "combo_genre") else "Pop"
        out_p = self._default_cover_cache_path()

        use_ai = bool(hasattr(self, "chk_cover_use_ai_art") and self.chk_cover_use_ai_art.isChecked())
        if use_ai and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            vis = self._visible_tracks()
            lyrics_0 = str(vis[0].get("lyrics", "")) if vis else ""
            prompt = CoverArtGenerator.craft_ai_prompt(title, style_key, lyrics=lyrics_0, genre=genre)
            self._start_ai_cover_worker(prompt, {
                "title": title,
                "artist": artist,
                "style_key": style_key,
                "layout_mode": layout_mode,
                "audio_dna": getattr(self, "_last_album_dna", None),
                "out_path": str(out_p),
            })
            return

        if not use_ai:
            self._last_ai_base_artwork = None
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen" and QApplication.instance() is not None:
            self._start_fast_cover_render_worker({
                "title": title,
                "artist": artist,
                "style_key": style_key,
                "layout_mode": layout_mode,
                "audio_dna": getattr(self, "_last_album_dna", None),
                "out_path": str(out_p),
            })
            return
        generate_store_cover_3000(
            title=title,
            artist=artist,
            style_key=style_key,
            output_path=out_p,
            layout_mode=layout_mode,
            audio_dna=getattr(self, "_last_album_dna", None),
        )
        self._studio_cover_meta = (title, artist, layout_mode, str(out_p))
        self._set_cover_file(str(out_p))
        self.lbl_status.setText(f"🎨 Generated 3000×3000 px RGB Cover ({layout_mode})")

    def _start_fast_cover_render_worker(self, payload: Dict[str, object]):
        self.lbl_cover_status.setText("⚡ Rendering 3000×3000 px RGB Cover...")
        self.lbl_status.setText("⚡ Rendering 3000×3000 px RGB Cover in background...")
        worker = _FastCoverRenderWorker(payload)
        self._fast_cover_worker = worker
        self._track_bg_worker(worker)
        worker.finished_render.connect(self._on_fast_cover_render_done)
        worker.start()

    def _on_fast_cover_render_done(self, out_path: str, dna, meta, err: str):
        if err or not out_path or not Path(out_path).exists():
            self.lbl_status.setText(f"⚠️ Cover render failed: {err or 'Unknown error'}")
            return
        if isinstance(dna, dict):
            self._last_album_dna = dna
        if isinstance(meta, tuple) and len(meta) >= 5:
            title, artist, layout_mode, p_str, rec_style = meta[:5]
            self._studio_cover_meta = (title, artist, layout_mode, p_str)
            s_idx = self.combo_cover_style.findData(rec_style)
            if s_idx >= 0:
                self.combo_cover_style.blockSignals(True)
                self.combo_cover_style.setCurrentIndex(s_idx)
                self.combo_cover_style.blockSignals(False)
            self.lbl_status.setText(f"🎨 Ready: 3000×3000 px RGB Cover ({layout_mode})")
        self._set_cover_file(out_path)

    def design_cover_from_all_music(self) -> Dict[str, object]:
        """Scans every track's audio & lyrics in the current release to design a unified 3000px Cover."""
        vis = self._visible_tracks()
        title = self.txt_release_title.text().strip() or (str(vis[0].get("title", "")) if vis else "Untitled Release")
        artist = self.txt_artist_name.text().strip() or "Independent Artist"
        genre = self.combo_genre.currentText() if hasattr(self, "combo_genre") else "Pop"
        layout_mode = self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)"
        out_p = Path.home() / ".lyric_ai_writer" / "distro_covers" / "Album_DNA_Cover_3000x3000.jpg"
        use_ai = bool(hasattr(self, "chk_cover_use_ai_art") and self.chk_cover_use_ai_art.isChecked())

        if not use_ai and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen" and QApplication.instance() is not None:
            self._last_ai_base_artwork = None
            self._start_fast_cover_render_worker({
                "tracks": list(vis),
                "title": title,
                "artist": artist,
                "genre": genre,
                "layout_mode": layout_mode,
                "audio_dna": None,
                "out_path": str(out_p),
            })
            return dict(getattr(self, "_last_album_dna", None) or {})

        dna = CoverArtGenerator.analyze_album_music_dna(vis, release_title=title, artist=artist, genre=genre)
        self._last_album_dna = dna
        rec_style = str(dna.get("recommended_style_key") or "cyberpunk_neon")

        s_idx = self.combo_cover_style.findData(rec_style)
        if s_idx >= 0:
            self.combo_cover_style.blockSignals(True)
            self.combo_cover_style.setCurrentIndex(s_idx)
            self.combo_cover_style.blockSignals(False)

        if use_ai:
            prompt = CoverArtGenerator.craft_album_ai_prompt(
                vis, release_title=title, artist=artist, style_key=rec_style, genre=genre, audio_dna=dna
            )
            if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                self._start_ai_cover_worker(prompt, {
                    "title": title,
                    "artist": artist,
                    "style_key": rec_style,
                    "layout_mode": layout_mode,
                    "audio_dna": dna,
                    "out_path": str(out_p),
                })
                return dna
            base_img = CoverArtGenerator.generate_ai_image_pil(prompt)
            self._last_ai_base_artwork = base_img
        else:
            base_img = None
            self._last_ai_base_artwork = None

        generate_store_cover_3000(
            title=title,
            artist=artist,
            style_key=rec_style,
            output_path=out_p,
            layout_mode=layout_mode,
            audio_dna=dna,
            base_artwork=base_img,
        )
        self._studio_cover_meta = (title, artist, layout_mode, str(out_p))
        self._set_cover_file(str(out_p))
        src_note = "AI Art + Audio-DNA" if base_img is not None else "Audio-DNA Blend"
        self.lbl_cover_status.setText(f"✅ {src_note}: {dna.get('summary', '')}")
        self.lbl_status.setText(f"🎵 Designed 3000×3000 Cover fed by {len(vis)} track(s): {dna.get('summary', '')}")
        return dna

    def _browse_and_fit_cover(self):
        fn, _ = QFileDialog.getOpenFileName(
            self,
            "Select Cover Image (Auto-Fits to 3000×3000 RGB)",
            str(Path.home()),
            "Images (*.jpg *.jpeg *.png *.webp *.bmp)",
        )
        if not fn:
            return
        out_p = Path.home() / ".lyric_ai_writer" / "distro_covers" / "Custom_Cover_3000x3000.jpg"
        normalize_image_to_store_3000(fn, out_p)
        self._set_cover_file(str(out_p))
        self.lbl_status.setText("✅ Image center-cropped and normalized to exact 3000×3000 px RGB")

    def _set_cover_file(self, path_str: str):
        self.cover_path = path_str
        info = validate_cover_art(path_str)
        if Path(path_str).exists():
            pix = QPixmap(path_str)
            if not pix.isNull():
                self.lbl_cover_thumb.setPixmap(
                    pix.scaled(
                        90,
                        90,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        if info["ok"]:
            self.lbl_cover_status.setText(f"✅ {info['detail']}")
            self.lbl_cover_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #10b981;")
        else:
            self.lbl_cover_status.setText(f"⚠️ {info['detail']}")
            self.lbl_cover_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #f59e0b;")
        self.run_preflight_qc()

    # ── Single vs. Album Mode & Tracklist Management ──
    def set_release_mode(self, mode: str, suppress_placeholder: bool = False):
        mode = "album" if str(mode).lower() == "album" else "single"
        self.release_mode = mode
        self.btn_mode_single.setChecked(mode == "single")
        self.btn_mode_album.setChecked(mode == "album")
        self.lbl_release_title.setText("Single:" if mode == "single" else "Album:")

        if mode == "album" and len(self.tracks) < 2 and not suppress_placeholder:
            self.tracks.append({
                "title": "Electric Horizon",
                "audio_path": "",
                "hook_start": "00:45",
                "lyrics": "Chasing electric horizons across the open sky\nNothing gonna dim the fire tonight",
                "featured_artist": "",
                "isrc": "",
                "explicit": False,
                "instrumental": False,
            })

        if mode == "single" and self.tracks:
            tr0_title = str(self.tracks[0].get("title", "") or "").strip()
            cur_rel = self.txt_release_title.text().strip()
            if tr0_title and (
                not cur_rel
                or "studio album" in cur_rel.lower()
                or "full album" in cur_rel.lower()
                or "(ep)" in cur_rel.lower()
            ):
                fixed_s = format_store_compliant_title(tr0_title, str(self.tracks[0].get("featured_artist", "")))
                self.tracks[0]["title"] = fixed_s
                self.txt_release_title.blockSignals(True)
                self.txt_release_title.setText(fixed_s)
                self.txt_release_title.blockSignals(False)

        self._refresh_track_table()
        self._update_autofill_button_label()
        # Smartly align TuneCore URL when switching between Single (/singles/new) & Album (/albums/new)
        if self.current_platform == "TuneCore":
            cur_u = self.txt_url.text().strip().lower()
            if "/singles/new" in cur_u or "/albums/new" in cur_u or cur_u.endswith("/dashboard"):
                key = "single_upload_url" if mode == "single" else "album_upload_url"
                tgt_u = str(DISTRO_PLATFORMS["TuneCore"][key])
                self.txt_url.setText(tgt_u)
                if self._browser_initialized and self.web_view is not None and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
                    self.web_view.setUrl(QUrl(tgt_u))
        self.run_preflight_qc()

    def set_platform(self, platform_name: str):
        if platform_name not in DISTRO_PLATFORMS:
            return
        self.current_platform = platform_name
        config_manager.set("distro_active_platform", platform_name)
        self.btn_plat_distrokid.setChecked(platform_name == "DistroKid")
        self.btn_plat_tunecore.setChecked(platform_name == "TuneCore")
        # Switch the account dropdown & active account ID to this website's own independent account store
        self._rebuild_account_combo()
        target_url = self._current_platform_target_url()
        if self._browser_initialized:
            if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
                self.txt_url.setText(target_url)
                self.lbl_browser_placeholder.setText(
                    f"🚀 Embedded {self.current_platform} Browser Ready ({self.current_account_slot})\nURL: {target_url}"
                )
            else:
                # Mount or switch instantaneously to this platform's own isolated account QWebEngineView
                self._mount_account_profile(self.current_account_id, initial_url=target_url)
        else:
            self.txt_url.setText(target_url)
            self.lbl_browser_placeholder.setText(
                f"🚀 Embedded {self.current_platform} Upload Browser\n\n"
                f"Persistent Login Profile: {self.current_account_slot}\n"
                f"Sign into your {self.current_platform} account here to upload Singles & Full Albums."
            )
        self._update_autofill_button_label()
        if hasattr(self, "chk_auto_step_fill"):
            self.chk_auto_step_fill.setChecked(platform_name == "TuneCore")
        self._refresh_platform_guide()
        self.run_preflight_qc()
        self.lbl_status.setText(f"🚀 Switched to {platform_name} • Active Account: {self.current_account_slot}")

    def auto_detect_platform_for_tracks(self):
        """1-Click Auto-Detect best upload portal (DistroKid vs. TuneCore) & compliant 11-channel YouTube rights."""
        from app.audio_mastering_engine import AudioMasteringEngine

        vis = self._visible_tracks()
        tr = vis[self.selected_track_idx] if (vis and 0 <= self.selected_track_idx < len(vis)) else (vis[0] if vis else {})
        ap = str(tr.get("audio_path", "") or "").strip()
        title = str(tr.get("title", "") or self.txt_release_title.text().strip() or "")
        genre_txt = self.combo_genre.currentText() if hasattr(self, "combo_genre") else ""
        cur_disc = (
            self.combo_ai_disclosure.currentText()
            if hasattr(self, "combo_ai_disclosure")
            else "AI-Assisted (Paid Commercial License)"
        )
        rec = AudioMasteringEngine.recommend_best_distributor(
            analysis={"genre": genre_txt} if genre_txt else None,
            file_path=ap,
            title=title,
            prefer_youtube_earning=True,
            ai_disclosure=cur_disc,
            human_contributions=list(getattr(self, "human_contributions", []) or []),
            license_ref=str(getattr(self, "commercial_license_ref", "") or ""),
        )
        mode7_plat = str(rec.get("mode7_platform") or "DistroKid")
        cid_ok = bool(rec.get("youtube_content_id_recommended", False))
        if hasattr(self, "chk_store_cid") and self.chk_store_cid.isChecked() != cid_ok:
            self.chk_store_cid.setChecked(cid_ok)
        if mode7_plat != self.current_platform:
            self.set_platform(mode7_plat)
        else:
            self.run_preflight_qc()
        self.lbl_status.setText(
            f"🔍 Auto-Detected {mode7_plat} ({rec.get('distributor')}) • {rec.get('youtube_summary', rec.get('reason', ''))} • Account: {self.current_account_slot}"
        )

    def apply_autodetected_youtube_policy(self, info: Optional[Dict[str, object]] = None):
        """Safely aligns AI Disclosure & YouTube Content ID toggle from Mode 6 auto-detect metadata."""
        from app.release_disclosure import ReleaseDisclosureManager

        data = dict(info or {})
        rec_disc = str(data.get("recommended_ai_disclosure") or "").strip()
        if rec_disc and hasattr(self, "combo_ai_disclosure"):
            cur_disc = self.combo_ai_disclosure.currentText()
            if not ReleaseDisclosureManager.is_pure_human_disclosure(cur_disc) and "Hybrid" in rec_disc:
                idx = self.combo_ai_disclosure.findText(rec_disc)
                if idx >= 0 and idx != self.combo_ai_disclosure.currentIndex():
                    self.combo_ai_disclosure.setCurrentIndex(idx)
        pure_human = (
            ReleaseDisclosureManager.is_pure_human_disclosure(self.combo_ai_disclosure.currentText())
            if hasattr(self, "combo_ai_disclosure")
            else False
        )
        if hasattr(self, "chk_store_cid") and not pure_human and self.chk_store_cid.isChecked():
            self.chk_store_cid.setChecked(False)
        self.run_preflight_qc()

    def _refresh_platform_guide(self):
        if not hasattr(self, "lbl_platform_guide"):
            return
        is_dark = get_theme(getattr(self, "theme_key", "obsidian")).get("is_dark", True)
        g_map_txt = ""
        if hasattr(self, "combo_genre"):
            p_g = self.combo_genre.currentText()
            p_cands = get_platform_genre_candidates(p_g, self.current_platform)
            s_g = self.combo_secondary_genre.currentText() if hasattr(self, "combo_secondary_genre") else ""
            s_cands = get_platform_genre_candidates(s_g, self.current_platform) if (s_g and not s_g.startswith("None")) else []
            p_lbl = p_cands[0] if p_cands else p_g
            g_map_txt = f" | Genre → {p_lbl}" + (f" / {s_cands[0]}" if s_cands else "")
        if self.current_platform == "TuneCore":
            col = "#c4b5fd" if is_dark else "#6d28d9"
            self.lbl_platform_guide.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {col};")
            self.lbl_platform_guide.setText(
                f"🟪 TuneCore Auto-Fill{g_map_txt}: Legal Writer + ©/℗ Owner + Date (+14d) • "
                "Free UPC (blank) • Auto-Steps ON"
            )
            if hasattr(self, "btn_smart_fill_info"):
                self.btn_smart_fill_info.setText("✨ Fill TuneCore")
        else:
            col = "#7dd3fc" if is_dark else "#0369a1"
            self.lbl_platform_guide.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {col};")
            self.lbl_platform_guide.setText(
                f"🟦 DistroKid Auto-Fill{g_map_txt}: Legal Writer + Performer/Producer + Hook MM:SS + Mandatory Boxes"
            )
            if hasattr(self, "btn_smart_fill_info"):
                self.btn_smart_fill_info.setText("✨ Smart Fill")

    def smart_fill_platform_info(self) -> Dict[str, object]:
        """Auto-populates recommended metadata, +14d TuneCore date, credits, hooks & clean lyrics for Auto-Fill."""
        is_tc = (self.current_platform == "TuneCore")
        lead_days = 14 if is_tc else 7
        target_dt = (datetime.date.today() + datetime.timedelta(days=lead_days)).isoformat()
        cur_dt_str = self.txt_release_date.text().strip()
        try:
            cur_dt = datetime.date.fromisoformat(cur_dt_str)
            if is_tc and (cur_dt - datetime.date.today()).days < 12:
                self.txt_release_date.setText(target_dt)
        except Exception:
            self.txt_release_date.setText(target_dt)

        artist = self.txt_artist_name.text().strip() or "SMG Studio Artist"
        if not self.txt_artist_name.text().strip():
            self.txt_artist_name.setText(artist)
        lbl = self.txt_record_label.text().strip() or artist
        if not self.txt_record_label.text().strip():
            self.txt_record_label.setText(lbl)
        if not self.txt_copyright_holder.text().strip():
            self.txt_copyright_holder.setText(lbl)

        sw_full = f"{self.txt_sw_first.text().strip()} {self.txt_sw_last.text().strip()}".strip()
        if not self.txt_performer_name.text().strip():
            self.txt_performer_name.setText(artist)
        if not self.txt_producer_name.text().strip():
            self.txt_producer_name.setText(sw_full or artist)

        self.clean_all_track_lyrics()
        self.auto_fix_all_store_titles()
        self.auto_detect_all_release_metadata()

        for tr in self.tracks:
            ap = str(tr.get("audio_path", "")).strip()
            if ap and Path(ap).exists() and (not tr.get("hook_start") or tr.get("hook_start") == "00:42"):
                tr["hook_start"] = detect_hook_start_timestamp(ap, str(tr.get("lyrics", "")))
            if not str(tr.get("performer_name", "")).strip():
                tr["performer_name"] = artist
            if not str(tr.get("producer_name", "")).strip():
                tr["producer_name"] = sw_full or artist

        if is_tc:
            self.chk_auto_step_fill.setChecked(True)
            self.chk_auto_attach.setChecked(True)
            self.chk_store_all.setChecked(True)
            self.chk_store_social.setChecked(True)
            self.chk_accept_mandatory.setChecked(True)
        if self.combo_secondary_genre.currentText() == self.combo_genre.currentText():
            self.combo_secondary_genre.setCurrentIndex(0)
        self._refresh_platform_guide()

        self._refresh_track_table()
        self._load_track_into_inspector(self.selected_track_idx)
        qc = self.run_preflight_qc()
        self.lbl_status.setText(
            f"✨ Smart-Filled {self.current_platform} Release Info (Date: {self.txt_release_date.text()} | QC: {qc['score']}/100) — Ready for Step 1 & Step 2!"
        )
        return qc

    def _on_portal_combo_activated(self, _index: int):
        url_key = str(self.combo_portal_page.currentData() or "new_upload_url")
        info = DISTRO_PLATFORMS.get(self.current_platform, DISTRO_PLATFORMS["DistroKid"])
        url = str(info.get(url_key, info["new_upload_url"]))
        self.navigate_to(url)

    def _update_autofill_button_label(self):
        visible_count = 1 if self.release_mode == "single" else len(self.tracks)
        fmt = "Single" if self.release_mode == "single" else f"Album • {visible_count} Trk"
        if hasattr(self, "btn_turbo_stage_fill"):
            self.btn_turbo_stage_fill.setText(f"🚀⚡ 1-Click Fast Stage + Fill {self.current_platform} ({fmt})")
        self.btn_autofill_form.setText(f"⚡ Step 2: Fill {self.current_platform}")
        self.btn_autofill_form.setToolTip(f"Populates Artist, Release Title, Genre, Release Date, Legal Songwriter, Track Titles & Hooks on {self.current_platform}")

    def _on_release_title_edited(self, text: str):
        if self.release_mode == "single" and self.tracks:
            self.tracks[0]["title"] = text.strip()
            if self.selected_track_idx == 0 and not self._updating_track_fields:
                self._updating_track_fields = True
                self.txt_track_title.setText(text.strip())
                self._updating_track_fields = False
            self._refresh_track_table()
        self._schedule_preflight_qc()

    def _visible_tracks(self) -> List[Dict[str, object]]:
        if self.release_mode == "single":
            return self.tracks[:1]
        return self.tracks

    def _refresh_track_table(self):
        vis = self._visible_tracks()
        fmt = DistroPreflightValidator.classify_release_format(len(vis), self.release_mode)
        self.lbl_tracklist_banner.setText(f"{'🎵' if self.release_mode == 'single' else '💿'} {fmt}")

        self.table_tracks.blockSignals(True)
        self.table_tracks.setRowCount(0)
        self.table_tracks.clearContents()
        self.table_tracks.setRowCount(len(vis))

        for r, tr in enumerate(vis):
            num_item = QTableWidgetItem(f"{r + 1:02d}")
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            title_item = QTableWidgetItem(str(tr.get("title", "")).strip() or f"Song {r + 1}")

            hk_item = QTableWidgetItem(str(tr.get("hook_start", "00:42")).strip() or "00:42")
            hk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            ap = str(tr.get("audio_path", "")).strip()
            aud_str = f"✓ {Path(ap).suffix.upper().lstrip('.')}" if (ap and Path(ap).exists()) else "+ WAV"
            aud_item = QTableWidgetItem(aud_str)
            aud_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            lyr = str(tr.get("lyrics", "")).strip()
            if not lyr:
                lyr_str = "—"
            elif "[" in lyr or "]" in lyr:
                lyr_str = "Clean!"
            else:
                lyr_str = "✓ OK"
            lyr_item = QTableWidgetItem(lyr_str)
            lyr_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.table_tracks.setItem(r, 0, num_item)
            self.table_tracks.setItem(r, 1, title_item)
            self.table_tracks.setItem(r, 2, hk_item)
            self.table_tracks.setItem(r, 3, aud_item)
            self.table_tracks.setItem(r, 4, lyr_item)

        sel_row = min(max(0, self.selected_track_idx), max(0, len(vis) - 1))
        self.selected_track_idx = sel_row
        if len(vis) > 0:
            self.table_tracks.selectRow(sel_row)
        self.table_tracks.blockSignals(False)
        self._update_autofill_button_label()

    def _on_track_selection_changed(self):
        row = self.table_tracks.currentRow()
        if row >= 0:
            self._load_track_into_inspector(row)

    def _load_track_into_inspector(self, idx: int):
        vis = self._visible_tracks()
        if not vis or idx < 0 or idx >= len(vis):
            return
        self.selected_track_idx = idx
        tr = vis[idx]
        self._updating_track_fields = True
        self.txt_track_title.setText(str(tr.get("title", "")))
        self.txt_track_hook.setText(str(tr.get("hook_start", "00:42")))
        self.txt_track_isrc.setText(str(tr.get("isrc", "")))
        self.txt_track_audio.setText(str(tr.get("audio_path", "")))
        self.chk_track_explicit.setChecked(bool(tr.get("explicit", False)))
        self.chk_track_instrumental.setChecked(bool(tr.get("instrumental", False)))
        perf_r = str(tr.get("performer_role", "") or "").strip()
        perf_n = str(tr.get("performer_name", "") or "").strip()
        prod_r = str(tr.get("producer_role", "") or "").strip()
        prod_n = str(tr.get("producer_name", "") or "").strip()
        self.txt_track_performer.setText(f"{perf_r}: {perf_n}" if (perf_r and perf_n) else (perf_r or (f": {perf_n}" if perf_n else "")))
        self.txt_track_producer.setText(f"{prod_r}: {prod_n}" if (prod_r and prod_n) else (prod_r or (f": {prod_n}" if prod_n else "")))
        self.txt_track_lyrics.setPlainText(str(tr.get("lyrics", "")))
        self._updating_track_fields = False

    @staticmethod
    def _split_role_and_name(raw_txt: str) -> tuple[str, str]:
        txt = str(raw_txt or "").strip()
        if not txt:
            return "", ""
        if ":" in txt:
            r_part, n_part = txt.split(":", 1)
            return r_part.strip(), n_part.strip()
        return txt, ""

    def _on_inspector_track_edited(self):
        if self._updating_track_fields:
            return
        vis = self._visible_tracks()
        if not vis or self.selected_track_idx >= len(vis):
            return
        tr = self.tracks[self.selected_track_idx]
        tr["title"] = self.txt_track_title.text().strip()
        tr["hook_start"] = self.txt_track_hook.text().strip() or "00:42"
        tr["isrc"] = self.txt_track_isrc.text().strip()
        tr["audio_path"] = self.txt_track_audio.text().strip()
        tr["explicit"] = self.chk_track_explicit.isChecked()
        tr["instrumental"] = self.chk_track_instrumental.isChecked()
        p_r, p_n = self._split_role_and_name(self.txt_track_performer.text())
        pr_r, pr_n = self._split_role_and_name(self.txt_track_producer.text())
        tr["performer_role"] = p_r
        tr["performer_name"] = p_n
        tr["producer_role"] = pr_r
        tr["producer_name"] = pr_n
        tr["lyrics"] = self.txt_track_lyrics.toPlainText()

        if self.release_mode == "single" and self.selected_track_idx == 0:
            self.txt_release_title.blockSignals(True)
            self.txt_release_title.setText(str(tr["title"]))
            self.txt_release_title.blockSignals(False)

        self._refresh_track_table()
        self._schedule_preflight_qc()

    def _apply_or_normalize_cover_from_tracks(self, explicit_cov: str = "", tracks_hint: Optional[List[Dict[str, object]]] = None, append: bool = False) -> bool:
        """Applies explicit cover art or auto-discovers sibling cover art beside imported WAV/MP3s (3000px RGB normalized)."""
        cand = str(explicit_cov or "").strip()
        if not cand or not Path(cand).exists():
            for tr in (tracks_hint or self.tracks):
                tr_cov = str(tr.get("cover_path", "") or "").strip()
                if tr_cov and Path(tr_cov).exists():
                    cand = tr_cov
                    break
                ap = str(tr.get("audio_path", "") or "").strip()
                if ap:
                    sib = find_sibling_cover_art(ap)
                    if sib and Path(sib).exists():
                        cand = sib
                        break
        if cand and Path(cand).exists() and (not append or not self.cover_path or not Path(self.cover_path).exists() or "Preview_Cover_3000x3000" in str(self.cover_path)):
            info = validate_cover_art(cand)
            if info.get("ok"):
                self._set_cover_file(cand)
            else:
                out_p = Path.home() / ".lyric_ai_writer" / "distro_covers" / "Store_Cover_3000x3000.jpg"
                try:
                    normalize_image_to_store_3000(cand, out_p)
                    self._set_cover_file(str(out_p))
                except Exception:
                    self._set_cover_file(cand)
            return True
        return False

    def _browse_add_audio_tracks(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Mastered WAV / FLAC / MP3 Track(s)",
            str(Path.home()),
            "Audio Files (*.wav *.flac *.mp3 *.m4a *.ogg)",
        )
        if not files:
            return
        self.import_audio_files(files)

    def import_audio_files(self, file_paths: List[str], release_title: str = ""):
        valid = [str(p) for p in file_paths if p and Path(p).exists()]
        if not valid:
            return
        if len(valid) == 1 and self.release_mode == "single":
            p = Path(valid[0])
            enr = enrich_track_sidecar_metadata({
                "title": format_store_compliant_title(release_title or p.stem),
                "audio_path": str(p),
                "lyrics": str(self.tracks[0].get("lyrics", "")),
                "style": str(self.tracks[0].get("style", "")),
            })
            stem_title = str(enr.get("title") or "").strip() or format_store_compliant_title(release_title or p.stem)
            self.tracks[0]["audio_path"] = str(p)
            if enr.get("lyrics") and not str(self.tracks[0].get("lyrics", "")).strip():
                self.tracks[0]["lyrics"] = str(enr["lyrics"])
            if enr.get("style"):
                self.tracks[0]["style"] = str(enr["style"])
            self.tracks[0]["hook_start"] = detect_hook_start_timestamp(str(p), str(self.tracks[0].get("lyrics", "")))
            if stem_title:
                self.tracks[0]["title"] = stem_title
                self.txt_release_title.setText(stem_title)
            self._apply_or_normalize_cover_from_tracks(tracks_hint=[self.tracks[0]], append=False)
            self.auto_detect_all_release_metadata()
            return

        new_tracks = []
        for p_str in valid[:30]:
            p = Path(p_str)
            clean_t = format_store_compliant_title(p.stem)
            enr = enrich_track_sidecar_metadata({
                "title": clean_t,
                "audio_path": str(p),
                "lyrics": "",
                "featured_artist": "",
                "isrc": "",
                "explicit": self.chk_explicit.isChecked(),
                "instrumental": False,
                "cover_path": find_sibling_cover_art(p),
            })
            enr["hook_start"] = detect_hook_start_timestamp(str(p), str(enr.get("lyrics", "")))
            new_tracks.append(enr)
        self.tracks = new_tracks
        if len(new_tracks) >= 2:
            self.set_release_mode("album", suppress_placeholder=True)
            alb_t = format_store_compliant_title(release_title) if release_title else format_store_compliant_title(
                f"{new_tracks[0]['title']} (EP)" if len(new_tracks) <= 4 else f"{self.txt_artist_name.text().strip() or 'Studio'} — {new_tracks[0]['title']}"
            )
            self.txt_release_title.setText(alb_t)
        else:
            self.set_release_mode("single")
        self._apply_or_normalize_cover_from_tracks(tracks_hint=self.tracks, append=False)
        self.auto_detect_all_release_metadata()

    def load_tracks_from_studio(
        self,
        tracks_list: List[Dict[str, object]],
        release_title: str = "",
        artist_name: str = "",
        genre: str = "",
        release_mode: str = "",
        append: bool = False,
        composer: str = "",
    ):
        """Bridge receiver for Mastered Queue, Batch Album, or Active Editor Song."""
        if not tracks_list:
            return
        normalized: List[Dict[str, object]] = []
        for idx, item in enumerate(tracks_list[:30], 1):
            raw_lyr = str(item.get("lyrics", "") or "")
            cleaned_lyr = clean_lyrics_for_stores(raw_lyr) if raw_lyr else ""
            ap = str(item.get("audio_path", "") or item.get("master_path", "") or item.get("path", "")).strip()
            raw_t = str(item.get("title", "")).strip() or f"Song {idx}"
            tr_item = enrich_track_sidecar_metadata({
                "title": format_store_compliant_title(raw_t, str(item.get("featured_artist", ""))),
                "audio_path": ap,
                "hook_start": str(item.get("hook_start", "")).strip() or detect_hook_start_timestamp(ap, raw_lyr),
                "lyrics": cleaned_lyr,
                "style": str(item.get("style", "") or "").strip(),
                "featured_artist": str(item.get("featured_artist", "")).strip(),
                "isrc": str(item.get("isrc", "")).strip(),
                "explicit": bool(item.get("explicit", False)),
                "instrumental": bool(item.get("instrumental", False)),
                "vault_id": str(item.get("vault_id", "")).strip(),
                "cover_path": str(item.get("cover_path", "")).strip(),
            })
            normalized.append(tr_item)

        if append:
            existing = [
                dict(t) for t in self.tracks
                if (str(t.get("audio_path", "")).strip() or str(t.get("lyrics", "")).strip() or str(t.get("title", "")).strip() not in ("", "Midnight Neon Lights", "Untitled Midnight", "Electric Horizon"))
            ]
            # Replace same-audio track if already in album queue, else append up to 30 tracks
            for new_tr in normalized:
                replaced = False
                if new_tr["audio_path"]:
                    for i, ex in enumerate(existing):
                        if ex.get("audio_path") == new_tr["audio_path"]:
                            existing[i] = new_tr
                            replaced = True
                            break
                if not replaced and len(existing) < 30:
                    existing.append(new_tr)
            self.tracks = existing or normalized
        else:
            self.tracks = normalized

        if artist_name:
            self.txt_artist_name.setText(artist_name)
        if composer and composer != "SMG Studio Songwriter":
            c_parts = composer.strip().split(None, 1)
            if c_parts:
                self.txt_sw_first.setText(c_parts[0])
                if len(c_parts) > 1:
                    self.txt_sw_last.setText(c_parts[1])
        if genre:
            pri_g, sec_g = classify_store_genres(genre)
            g_idx = self.combo_genre.findText(pri_g, Qt.MatchFlag.MatchExactly)
            if g_idx < 0:
                g_idx = self.combo_genre.findText(pri_g, Qt.MatchFlag.MatchContains)
            if g_idx >= 0:
                self.combo_genre.setCurrentIndex(g_idx)
            if sec_g and sec_g != pri_g:
                sg_idx = self.combo_secondary_genre.findText(sec_g, Qt.MatchFlag.MatchExactly)
                if sg_idx >= 0:
                    self.combo_secondary_genre.setCurrentIndex(sg_idx)
            else:
                self.combo_secondary_genre.setCurrentIndex(0)

        if self.tracks and all(bool(t.get("instrumental", False)) for t in self.tracks):
            self.combo_performer_role.setCurrentText("Programming")
        elif self.combo_performer_role.currentText() == "Programming":
            self.combo_performer_role.setCurrentText("Vocals")

        eff_mode = str(release_mode or "").lower()
        if eff_mode not in ("single", "album"):
            eff_mode = "album" if len(self.tracks) >= 2 else "single"

        if eff_mode == "album":
            self.set_release_mode("album", suppress_placeholder=append or len(self.tracks) >= 1)
            if release_title and not append:
                self.txt_release_title.setText(format_store_compliant_title(release_title))
            elif not self.txt_release_title.text().strip() or self.txt_release_title.text().strip() in ("Midnight Neon Lights", self.tracks[0]["title"]):
                base_a = artist_name or self.txt_artist_name.text().strip() or str(self.tracks[0]["title"])
                self.txt_release_title.setText(
                    format_store_compliant_title(
                        f"{self.tracks[0]['title']} (EP)"
                        if len(self.tracks) <= 4
                        else f"{base_a} — {self.tracks[0]['title']}"
                    )
                )
        else:
            self.set_release_mode("single")
            single_t = format_store_compliant_title(release_title or str(self.tracks[0]["title"]), str(self.tracks[0].get("featured_artist", "")))
            self.tracks[0]["title"] = single_t
            self.txt_release_title.setText(single_t)

        focus_idx = len(self.tracks) - 1 if append else 0
        self._refresh_track_table()
        self._load_track_into_inspector(focus_idx)
        first_cov = str(tracks_list[0].get("cover_path", "") or "").strip()
        if not self._apply_or_normalize_cover_from_tracks(explicit_cov=first_cov, tracks_hint=self.tracks, append=append):
            if not append or not self.cover_path or not Path(self.cover_path).exists():
                self.design_cover_from_all_music()
        if not genre:
            self.auto_detect_all_release_metadata()
        self.save_session_state()
        self.refresh_vault_table()
        self.run_preflight_qc(async_audio=True)
        self.lbl_status.setText(
            f"🚀 {'Added to Album Queue' if append else 'Loaded'} ({len(self.tracks)} track(s), {self.release_mode.upper()}) for {self.current_platform}!"
        )

    def _add_blank_album_track(self):
        if self.release_mode == "single":
            self.set_release_mode("album")
        if len(self.tracks) >= 30:
            return
        idx = len(self.tracks) + 1
        self.tracks.append({
            "title": f"Horizon Song {idx}",
            "audio_path": "",
            "hook_start": "00:42",
            "lyrics": "",
            "featured_artist": "",
            "isrc": "",
            "explicit": self.chk_explicit.isChecked(),
            "instrumental": False,
        })
        self._refresh_track_table()
        self._load_track_into_inspector(len(self.tracks) - 1)
        self.run_preflight_qc()

    def _move_selected_track(self, delta: int):
        if self.release_mode == "single" or len(self.tracks) < 2:
            return
        cur = self.selected_track_idx
        nxt = cur + delta
        if 0 <= nxt < len(self.tracks):
            self.tracks[cur], self.tracks[nxt] = self.tracks[nxt], self.tracks[cur]
            self.selected_track_idx = nxt
            self._refresh_track_table()
            self._load_track_into_inspector(nxt)

    def _remove_selected_track(self):
        if len(self.tracks) <= 1:
            self.tracks[0].update({
                "title": "",
                "audio_path": "",
                "hook_start": "00:42",
                "lyrics": "",
                "featured_artist": "",
                "isrc": "",
                "explicit": False,
                "instrumental": False,
            })
            self._refresh_track_table()
            self._load_track_into_inspector(0)
            self.run_preflight_qc()
            self.lbl_status.setText("🗑️ Cleared selected track details.")
            return
        del self.tracks[self.selected_track_idx]
        if len(self.tracks) == 1 and self.release_mode == "album":
            self.set_release_mode("single")
        else:
            self.selected_track_idx = max(0, min(self.selected_track_idx, len(self.tracks) - 1))
            self._refresh_track_table()
            self._load_track_into_inspector(self.selected_track_idx)
            self.run_preflight_qc()

    def _attach_audio_for_selected_track(self):
        fn, _ = QFileDialog.getOpenFileName(
            self,
            "Select Audio File for Selected Track",
            str(Path.home()),
            "Audio Files (*.wav *.flac *.mp3 *.m4a *.ogg)",
        )
        if not fn:
            return
        self.txt_track_audio.setText(fn)
        auto_hk = detect_hook_start_timestamp(fn, self.txt_track_lyrics.toPlainText())
        self.txt_track_hook.setText(auto_hk)

    def clean_all_track_lyrics(self):
        for tr in self.tracks:
            tr["lyrics"] = clean_lyrics_for_stores(str(tr.get("lyrics", "")))
        self._load_track_into_inspector(self.selected_track_idx)
        self._refresh_track_table()
        self.run_preflight_qc()
        self.lbl_status.setText("🧹 Stripped all [Section] & [Chord] tags for Apple Music / Spotify / DistroKid compliance")

    # ── Project Snapshot, Pre-Flight QC & Release Staging ──
    def build_project_dict(self) -> Dict[str, object]:
        sec_g = self.combo_secondary_genre.currentText()
        if sec_g.startswith("None"):
            sec_g = ""
        lbl = self.txt_record_label.text().strip()
        c_hold = self.txt_copyright_holder.text().strip() or lbl or self.txt_artist_name.text().strip()
        artist = self.txt_artist_name.text().strip()
        sw_first = self.txt_sw_first.text().strip()
        sw_last = self.txt_sw_last.text().strip()
        legal_full = f"{sw_first} {sw_last}".strip()
        return {
            "platform": self.current_platform,
            "release_mode": self.release_mode,
            "artist_name": artist,
            "release_title": self.txt_release_title.text().strip(),
            "songwriter_first": sw_first,
            "songwriter_middle": "",
            "songwriter_last": sw_last,
            "songwriter_role": "Music & lyrics",
            "performer_role": self.combo_performer_role.currentText(),
            "performer_name": self.txt_performer_name.text().strip() or artist or legal_full,
            "producer_role": self.combo_producer_role.currentText(),
            "producer_name": self.txt_producer_name.text().strip() or legal_full or artist,
            "primary_genre": self.combo_genre.currentText(),
            "secondary_genre": sec_g,
            "language": self.combo_language.currentText(),
            "release_date": self.txt_release_date.text().strip(),
            "previously_released": self.chk_previously_released.isChecked(),
            "original_release_date": self.txt_original_release_date.text().strip(),
            "record_label": lbl,
            "copyright_holder": c_hold,
            "copyright_year": str(datetime.date.today().year),
            "upc": self.txt_upc.text().strip(),
            "explicit": self.chk_explicit.isChecked(),
            "ai_disclosure": (
                self.combo_ai_disclosure.currentText()
                if hasattr(self, "combo_ai_disclosure")
                else "AI-Assisted (Paid Commercial License)"
            ),
            "ai_tools_used": str(getattr(self, "ai_tools_used", "") or ""),
            "commercial_license_ref": str(
                getattr(self, "commercial_license_ref", "")
                or config_manager.get("distro_commercial_license_ref", "")
                or ""
            ),
            "human_contributions": [dict(c) for c in getattr(self, "human_contributions", [])],
            "cover_path": self.cover_path,
            "cover_style": str(self.combo_cover_style.currentData() or "cyberpunk_neon"),
            "cover_layout_mode": self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)",
            "audio_dna": getattr(self, "_last_album_dna", None),
            "stores_options": {
                "all_streaming_stores": self.chk_store_all.isChecked(),
                "social_viral_pack": self.chk_store_social.isChecked(),
                "youtube_content_id": self.chk_store_cid.isChecked(),
                "export_vertical_canvas": self.chk_export_canvas.isChecked(),
                "accept_mandatory_terms": self.chk_accept_mandatory.isChecked(),
            },
            "splits": [dict(s) for s in self.splits],
            "stage_dir": self.last_stage_dir,
            "tracks": [dict(t) for t in self.tracks],
        }

    def _schedule_preflight_qc(self):
        if getattr(self, "_startup_defer_qc", False):
            return
        if hasattr(self, "_qc_debounce_timer"):
            self._qc_debounce_timer.start()

    def _track_bg_worker(self, worker: QThread):
        """Retains QThread references until finished so GC never destroys a running thread."""
        self._active_bg_workers.append(worker)
        worker.finished.connect(
            lambda w=worker: self._active_bg_workers.remove(w) if w in self._active_bg_workers else None
        )

    def _on_async_qc_finished(self, generation: int, results_map: dict):
        if int(generation) != int(getattr(self, "_qc_worker_gen", 0)):
            return
        if isinstance(results_map, dict) and results_map:
            self._translation_cache.update(results_map)
        self.run_preflight_qc(async_audio=False)

    def run_preflight_qc(self, async_audio: bool = False) -> Dict[str, object]:
        if getattr(self, "_startup_defer_qc", False):
            return {"score": 100, "format_label": "Single", "summary_text": "", "duplicate_warnings": []}
        proj = self.build_project_dict()
        res = DistroPreflightValidator.validate_release(proj)
        score = res["score"]
        summary_lines = [str(res["summary_text"])]

        # Duplicate-Upload Guard against Uploaded Vault Archive (memoized per vault index mtime)
        dup_hits: List[str] = []
        if hasattr(self, "vault"):
            artist_val = str(proj.get("artist_name", ""))
            v_idx_path = getattr(self.vault, "index_path", None)
            v_mtime = os.path.getmtime(v_idx_path) if (v_idx_path and Path(v_idx_path).exists()) else 0.0
            dup_cache = getattr(self, "_vault_dup_cache", None)
            if not isinstance(dup_cache, dict) or dup_cache.get("_mtime") != v_mtime:
                dup_cache = {"_mtime": v_mtime}
                self._vault_dup_cache = dup_cache
            for tr in self._visible_tracks():
                dk = (str(tr.get("isrc", "")), str(tr.get("audio_path", "")), str(tr.get("title", "")), artist_val)
                if dk in dup_cache:
                    dup = dup_cache[dk]
                else:
                    dup = self.vault.find_uploaded_duplicate(
                        isrc=dk[0], audio_path=dk[1], title=dk[2], artist=dk[3]
                    )
                    dup_cache[dk] = dup
                if dup:
                    dup_hits.append(
                        f"⚠️ DUPLICATE GUARD: '{tr.get('title')}' was already marked Uploaded to "
                        f"{dup.get('uploaded_platform', 'store')} ({str(dup.get('uploaded_at', ''))[:10]})"
                    )
        if dup_hits:
            summary_lines.extend(["", *dup_hits])

        # Pre-Distribution Acoustic Mix Translation, YouTube Opus Codec & Forensic AI Audit (cached per audio+cover mtime)
        trans_lines: List[str] = []
        risk_lines: List[str] = []
        yt_opus_lines: List[str] = []
        cov_mtime = os.path.getmtime(self.cover_path) if (self.cover_path and Path(self.cover_path).exists()) else 0.0
        vis_tracks = [
            (t_idx, tr, str(tr.get("audio_path", "") or "").strip())
            for t_idx, tr in enumerate(self._visible_tracks()[:4])
        ]
        vis_tracks = [(t_idx, tr, ap) for (t_idx, tr, ap) in vis_tracks if ap and Path(ap).exists()]

        uncached_items = []
        for t_idx, tr, ap in vis_tracks:
            try:
                mtime = os.path.getmtime(ap)
                cached = self._translation_cache.get(ap)
                if not (cached and cached[0] == mtime and len(cached) >= 5 and cached[2] == cov_mtime):
                    uncached_items.append((t_idx, ap, mtime))
            except Exception:
                pass

        pending_bg_scan = False
        if uncached_items:
            if async_audio and QApplication.instance() is not None:
                pending_bg_scan = True
                self._qc_worker_gen = int(getattr(self, "_qc_worker_gen", 0)) + 1
                gen = self._qc_worker_gen
                cov_str = str(self.cover_path or "")
                worker = _PreFlightAudioQCWorker(gen, uncached_items, cov_str, cov_mtime)
                self._qc_worker = worker
                self._track_bg_worker(worker)
                worker.finished_audit.connect(self._on_async_qc_finished)
                worker.start()
            elif len(uncached_items) >= 2:
                try:
                    from concurrent.futures import ThreadPoolExecutor
                    with ThreadPoolExecutor(max_workers=min(4, len(uncached_items))) as _qc_ex:
                        for ap_res, val_res in _qc_ex.map(
                            lambda it: _PreFlightAudioQCWorker.audit_item(it, str(self.cover_path or ""), cov_mtime),
                            uncached_items,
                        ):
                            self._translation_cache[ap_res] = val_res
                except Exception:
                    for it in uncached_items:
                        try:
                            ap_res, val_res = _PreFlightAudioQCWorker.audit_item(it, str(self.cover_path or ""), cov_mtime)
                            self._translation_cache[ap_res] = val_res
                        except Exception:
                            pass
            else:
                try:
                    ap_res, val_res = _PreFlightAudioQCWorker.audit_item(
                        uncached_items[0], str(self.cover_path or ""), cov_mtime
                    )
                    self._translation_cache[ap_res] = val_res
                except Exception:
                    pass

        for t_idx, tr, ap in vis_tracks:
            try:
                mtime = os.path.getmtime(ap)
                cached = self._translation_cache.get(ap)
                if not (cached and cached[0] == mtime and len(cached) >= 5 and cached[2] == cov_mtime):
                    continue
                mt, ar, yt_c = cached[1], cached[3], cached[4]
                t_lbl = tr.get("title") or Path(ap).stem
                trans_lines.append(f"🔊 {t_lbl}: {mt['summary']}")
                for rec in mt.get("recommendations", [])[:2]:
                    trans_lines.append(f"   • {rec}")
                risk_lines.append(
                    f"🧬 {t_lbl}: AI Signature Risk {ar['ai_risk_score']}/100 ({ar['risk_tier']}) "
                    f"[Frame:{ar['frame_lock_score']}% | Phase:{ar['phase_lock_score']}% | Voc:{ar['vocoder_score']}% | WM:{ar.get('hf_watermark_score', 18)}%]"
                )
                if yt_c:
                    yt_mark = "✅ PASS" if yt_c.get("passed") else "⚠️ TIGHTEN TO -1.2 dBTP"
                    yt_opus_lines.append(
                        f"🟥 {t_lbl} ({yt_c.get('label', 'YouTube 128k Opus')}): Post-Opus {yt_c.get('post_tp_dbtp', -1.0):.2f} dBTP "
                        f"(Overshoot {yt_c.get('overshoot_db', 0.0):+.2f} dB) → {yt_mark}"
                    )
                for cw in ar.get("chunk_warnings", [])[:2]:
                    risk_lines.append(f"   ⚠️ {cw}")
                for rec in ar.get("recommendations", [])[:2]:
                    risk_lines.append(f"   → {rec}")
            except Exception:
                pass
        if trans_lines:
            summary_lines.extend(["", "── Acoustic Mix Translation ──", *trans_lines])
        if risk_lines:
            summary_lines.extend(["", "── Audio Quality & Provenance Summary ──", *risk_lines])
        elif pending_bg_scan:
            summary_lines.extend([
                "",
                "── Audio Quality & Provenance Summary ──",
                f"   ⏳ Auditing {len(uncached_items)} uncached track(s) & YouTube 128k Opus headroom in background...",
            ])

        from app.release_disclosure import ReleaseDisclosureManager
        dist_key = "TuneCore" if "tune" in str(self.current_platform or "").lower() else "DistroKid"
        cid_enabled = bool((proj.get("stores_options") or {}).get("youtube_content_id", False))
        disc_eval = ReleaseDisclosureManager.evaluate_distributor_compliance(
            disclosure_label=str(proj.get("ai_disclosure") or ""),
            distributor=dist_key,
            youtube_content_id=cid_enabled,
            license_ref=str(proj.get("commercial_license_ref") or ""),
            human_contributions=list(proj.get("human_contributions") or []),
        )
        yt_matrix = ReleaseDisclosureManager.evaluate_youtube_monetization_channels(
            disclosure_label=str(proj.get("ai_disclosure") or ""),
            distributor=dist_key,
            license_ref=str(proj.get("commercial_license_ref") or ""),
            human_contributions=list(proj.get("human_contributions") or []),
            composition_owned=True,
        )
        yt_earn_safe = (not cid_enabled) or bool(disc_eval.get("is_pure_human"))
        yt_earn_status = (
            "✅ SAFE: Art Track & Channel YPP Eligible (Content ID OFF for Hybrid/AI)"
            if (yt_earn_safe and not cid_enabled) else (
                "✅ SAFE: 100% Human Master Eligible for Full YouTube Monetization & Content ID"
                if yt_earn_safe else "⚠️ FIX: Uncheck YouTube Content ID unless track is 100% human-performed"
            )
        )
        summary_lines.extend([
            "",
            f"── YouTube 11-Channel Safe Monetization & {dist_key} Gate ({disc_eval['score']}%) ──",
            f"   🧾 Declared: {disc_eval['ai_disclosure']} | Human Log Entries: {len(proj.get('human_contributions') or [])}",
            f"   💳 YouTube Monetization: {yt_earn_status}",
            f"   📺 {yt_matrix['summary_line']}",
            *([f"   {line}" for line in yt_opus_lines]),
        ])
        for ch_info in yt_matrix.get("channels", []):
            ch_mark = "✅ ON " if ch_info.get("eligible") else "🛑 OFF"
            summary_lines.append(f"      [{ch_mark}] {ch_info.get('name')} — {ch_info.get('note')}")
        for dw in disc_eval.get("warnings", []):
            summary_lines.append(f"   ⚠️ {dw}")

        ai_slop = dict(res.get("ai_slop") or {})
        if ai_slop:
            summary_lines.extend([
                "",
                f"── Catalog & Lyrics Quality Audit (Slop Risk: {ai_slop.get('slop_score', 0)}/100) ──",
            ])
            for sw in ai_slop.get("warnings", [])[:5]:
                summary_lines.append(f"   ⚠️ {sw}")
            if not ai_slop.get("warnings"):
                summary_lines.append("   ✅ Lyrics & track lengths clear store structural quality checks.")
            summary_lines.append(
                "   ℹ️ Keep YouTube Content ID OFF on AI-assisted/hybrid releases & click '🧾 Policy & Log' to archive human authorship proof."
            )

        self.lbl_qc_score.setText(
            f"{'⚠️' if dup_hits else '🛡️'} Store Pre-Flight Score: {score}/100 ({res['format_label']})"
        )
        color = "#f59e0b" if dup_hits else ("#10b981" if score >= 85 else ("#f59e0b" if score >= 60 else "#ef4444"))
        self.lbl_qc_score.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {color};")
        self.txt_qc_report.setPlainText("\n".join(summary_lines))
        self.dock_tabs.setTabText(3, f"4.QC {score}%")
        res["duplicate_warnings"] = dup_hits
        return res

    def _prepare_release_pack_project(self) -> Dict[str, object]:
        self.clean_all_track_lyrics()
        self.auto_fix_all_store_titles()
        self.auto_detect_all_release_metadata()
        self._sync_studio_cover_to_form()
        proj = self.build_project_dict()
        # Mark fresh verified 3000px studio cover so build_staged_release copies it in ~1ms
        layout_mode = self.combo_cover_layout.currentText() if hasattr(self, "combo_cover_layout") else "Clean Art Only (No Text)"
        title = self.txt_release_title.text().strip() or "Untitled Release"
        artist = self.txt_artist_name.text().strip() or "Independent Artist"
        if self.cover_path and self._studio_cover_meta == (title, artist, layout_mode, str(self.cover_path)):
            proj["fresh_cover_verified"] = True
        return proj

    def _effective_export_promo_canvas(self, force_fast: bool = False) -> bool:
        if force_fast:
            return False
        if hasattr(self, "chk_fast_pack") and self.chk_fast_pack.isChecked():
            return False
        return bool(self.chk_export_canvas.isChecked())

    def _apply_built_staged_pack(self, pack: Dict[str, object]) -> Dict[str, object]:
        self.last_stage_dir = str(pack["stage_dir"])
        self.cover_path = str(pack["cover_path"])

        for idx, et in enumerate(pack["tracks"]):
            if idx < len(self.tracks):
                if et.get("wav_path"):
                    self.tracks[idx]["audio_path"] = et["wav_path"]
                if et.get("hook_start"):
                    self.tracks[idx]["hook_start"] = et["hook_start"]

        self._set_cover_file(self.cover_path)
        self._next_audio_upload_idx = 0
        self._refresh_track_table()
        self._load_track_into_inspector(self.selected_track_idx)
        self.lbl_stage_path.setText(f"📁 Staged Release Folder: {self.last_stage_dir}")

        if hasattr(self, "vault"):
            self.vault.mark_tracks_status(
                self._visible_tracks(),
                "Staged",
                platform=self.current_platform,
                stage_dir=self.last_stage_dir,
                artist=self.txt_artist_name.text().strip(),
            )
            self.save_session_state()
            self.refresh_vault_table()
            self.vault_updated.emit()

        cb = QApplication.clipboard()
        if cb:
            cb.setText(self.last_stage_dir)

        self.run_preflight_qc(async_audio=True)
        self.lbl_status.setText(
            f"📦 Staged {len(pack['tracks'])} track(s) + 3000px Cover + Kept in Vault & copied folder path!"
        )
        return pack

    def _start_export_release_video_pack(self):
        """1-Click exports both 16:9 YouTube Official Lyric Video & 9:16 TikTok/Reels/Shorts Hook MP4."""
        vis = self._visible_tracks()
        tr = vis[min(self.selected_track_idx, len(vis) - 1)] if vis else None
        audio_p = str(tr.get("audio_path", "")).strip() if tr else ""
        if not audio_p or not Path(audio_p).exists():
            self.lbl_status.setText("⚠️ Attach or stage an audio track first to export Release Lyric Videos.")
            return
        title = str(tr.get("title") or self.txt_release_title.text().strip() or Path(audio_p).stem)
        artist = self.txt_artist_name.text().strip() or "SMG Studio Artist"
        lyrics_txt = str(tr.get("lyrics") or "") if tr else ""
        out_dir = (
            Path(self.last_stage_dir) / "Promo_Assets"
            if (self.last_stage_dir and Path(self.last_stage_dir).exists())
            else (Path.home() / ".lyric_ai_writer" / "release_videos")
        )
        self.lbl_status.setText("🎬 Rendering 16:9 YouTube Official Lyric Video + 9:16 Shorts Hook in background...")
        worker = _ReleaseVideoPackWorker({
            "audio_path": audio_p,
            "output_dir": str(out_dir),
            "title": title,
            "artist": artist,
            "cover_path": str(self.cover_path or ""),
            "lyrics_text": lyrics_txt,
        })
        self._video_pack_worker = worker
        self._track_bg_worker(worker)
        worker.progress.connect(lambda pct, msg: self.lbl_status.setText(f"🎬 [{pct}%] {msg}"))
        worker.finished_videos.connect(self._on_release_video_pack_done)
        worker.start()

    def _on_release_video_pack_done(self, res, err: str):
        if err or not isinstance(res, dict):
            self.lbl_status.setText(f"⚠️ Release Video Pack export failed: {err or 'Unknown error'}")
            return
        self.lbl_status.setText(
            f"🎬 Exported YouTube 16:9 + Shorts 9:16 MP4s -> {res.get('output_dir', '')}"
        )

    def _start_turbo_stage_and_autofill(self):
        """1-Click Fast Stage + Auto-Fill: builds pack in background, then immediately fills active store form."""
        self._autofill_after_stage = True
        self._start_build_staged_release_pack_async(force_fast=True)

    def _start_build_staged_release_pack_async(self, checked: bool = False, force_fast: bool = False):
        if self._stage_pack_worker and self._stage_pack_worker.isRunning():
            return
        proj = self._prepare_release_pack_project()
        self.btn_build_stage.setEnabled(False)
        if hasattr(self, "btn_turbo_stage_fill"):
            self.btn_turbo_stage_fill.setEnabled(False)
        want_canvas = self._effective_export_promo_canvas(force_fast=force_fast)
        mode_lbl = "Fast-Staging" if not want_canvas else "Building"
        self.lbl_status.setText(f"⚡ {mode_lbl} 24-bit WAV + 3000px Cover release pack in parallel...")
        worker = _BuildStagedPackWorker(
            proj,
            auto_master_wav=self.chk_auto_master.isChecked(),
            export_promo_canvas=want_canvas,
        )
        self._stage_pack_worker = worker
        self._track_bg_worker(worker)
        worker.finished_pack.connect(self._on_staged_release_pack_done)
        worker.start()

    def _on_staged_release_pack_done(self, pack, err: str):
        self.btn_build_stage.setEnabled(True)
        if hasattr(self, "btn_turbo_stage_fill"):
            self.btn_turbo_stage_fill.setEnabled(True)
        auto_fill_next = bool(getattr(self, "_autofill_after_stage", False))
        self._autofill_after_stage = False
        if err or not isinstance(pack, dict):
            self.lbl_status.setText(f"⚠️ Staged release build failed: {err or 'Unknown error'}")
            return
        self._apply_built_staged_pack(pack)
        if auto_fill_next:
            self.autofill_active_portal_form()

    def build_staged_release_pack(self) -> Dict[str, object]:
        proj = self._prepare_release_pack_project()
        pack = DistroStagePackager.build_staged_release(
            proj,
            auto_master_wav=self.chk_auto_master.isChecked(),
            export_promo_canvas=self._effective_export_promo_canvas(),
        )
        return self._apply_built_staged_pack(pack)

    # ── Persistent Upload-Ready Vault & Session Restore Helpers ──

    def _selected_vault_entry(self) -> Optional[Dict[str, object]]:
        if not hasattr(self, "table_vault"):
            return None
        row = self.table_vault.currentRow()
        entries = getattr(self, "_vault_rows_cache", [])
        if 0 <= row < len(entries):
            return entries[row]
        return None

    def refresh_vault_table(self):
        if not hasattr(self, "vault") or not hasattr(self, "table_vault"):
            return
        flt = self.combo_vault_filter.currentText() if hasattr(self, "combo_vault_filter") else "All"
        q_txt = self.txt_vault_search.text().strip() if hasattr(self, "txt_vault_search") else ""
        if q_txt and hasattr(self.vault, "search_entries"):
            entries = self.vault.search_entries(query=q_txt, status_filter=None if flt == "All" else flt)
        else:
            entries = self.vault.list_entries(status_filter=None if flt == "All" else flt, include_uploaded=True)
        self._vault_rows_cache = entries

        self.table_vault.setRowCount(len(entries))
        for r, e in enumerate(entries):
            t_item = QTableWidgetItem(str(e.get("title", "Untitled")))
            t_item.setToolTip(str(e.get("bundle_dir", "")))
            lufs_qc = f"{float(e.get('final_lufs', -14.0)):.1f} • {int(e.get('qc_score', 94))}"
            lq_item = QTableWidgetItem(lufs_qc)
            lq_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            st = str(e.get("status", "Ready"))
            if st == "Uploaded":
                st_txt = f"✅ {e.get('uploaded_platform') or 'Sent'}"
                st_col = QColor("#0ea5e9")
            elif st == "Staged":
                st_txt = "📦 Staged"
                st_col = QColor("#8b5cf6")
            elif st == "Queued":
                st_txt = "🟡 Queued"
                st_col = QColor("#f59e0b")
            else:
                st_txt = "🟢 Ready"
                st_col = QColor("#10b981")
            st_item = QTableWidgetItem(st_txt)
            st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            st_item.setForeground(st_col)

            ar_item = QTableWidgetItem(str(e.get("artist", "")))
            self.table_vault.setItem(r, 0, t_item)
            self.table_vault.setItem(r, 1, lq_item)
            self.table_vault.setItem(r, 2, st_item)
            self.table_vault.setItem(r, 3, ar_item)

        s = self.vault.counts_summary()
        active_cnt = s["ready"] + s["queued"] + s["staged"]
        if hasattr(self, "dock_tabs"):
            self.dock_tabs.setTabText(4, f"5.Vault ({active_cnt})")

    def open_cover_designer(self):
        """Launch Interactive Cover Art Designer preloaded with active Mode 7 release & artwork."""
        from app.ui.cover_art_dialog import CoverArtDialog
        title = self.txt_release_title.text().strip() if hasattr(self, "txt_release_title") else ""
        artist = self.txt_artist.text().strip() if hasattr(self, "txt_artist") else "SMG Studio"
        lyrics = str((self.tracks[0].get("lyrics") or "") if self.tracks else "")
        cur_cov = str(getattr(self, "cover_image_path", "") or "")
        first_audio = str((self.tracks[0].get("audio_path") or "") if self.tracks else "")
        dlg = CoverArtDialog(
            parent=self,
            is_dark=getattr(self, "theme_key", "obsidian") != "canvas_light",
            title=title or "Untitled Release",
            artist=artist or "SMG Studio",
            lyrics=lyrics,
            initial_image_path=cur_cov if (cur_cov and Path(cur_cov).exists()) else "",
            tracks=list(self.tracks or []),
            audio_path=first_audio if (first_audio and Path(first_audio).exists()) else "",
        )
        dlg.cover_generated.connect(self._set_cover_file)
        dlg.exec()

    def open_ai_disclosure_dialog(self):
        """Open AI-Assistance Disclosure, Per-Distributor Policy Checklist & Timestamped Human Authorship Log."""
        from app.ui.release_disclosure_dialog import ReleaseDisclosureDialog
        proj = self.build_project_dict()
        tr0 = self.tracks[0] if self.tracks else {}
        dist_key = "TuneCore" if "tune" in str(self.current_platform or "").lower() else "DistroKid"
        dlg = ReleaseDisclosureDialog(
            parent=self,
            is_dark=getattr(self, "theme_key", "obsidian") != "canvas_light",
            title=str(proj.get("release_title") or "Untitled Release"),
            artist=str(proj.get("artist_name") or "Independent Artist"),
            songwriter_legal=f"{proj.get('songwriter_first', '')} {proj.get('songwriter_last', '')}".strip(),
            distributor=dist_key,
            ai_disclosure=str(proj.get("ai_disclosure") or "AI-Assisted (Paid Commercial License)"),
            ai_tools_used=str(proj.get("ai_tools_used") or ""),
            license_ref=str(proj.get("commercial_license_ref") or ""),
            youtube_content_id=bool((proj.get("stores_options") or {}).get("youtube_content_id", False)),
            lyrics=str(tr0.get("lyrics") or ""),
            audio_path=str(tr0.get("audio_path") or ""),
            human_contributions=list(self.human_contributions),
        )
        dlg.disclosure_applied.connect(self._apply_disclosure_payload)
        dlg.exec()

    def _apply_disclosure_payload(self, payload: dict):
        if "ai_disclosure" in payload and hasattr(self, "combo_ai_disclosure"):
            idx = self.combo_ai_disclosure.findText(str(payload["ai_disclosure"]))
            if idx >= 0:
                self.combo_ai_disclosure.setCurrentIndex(idx)
        self.ai_tools_used = str(payload.get("ai_tools_used") or "")
        self.commercial_license_ref = str(payload.get("commercial_license_ref") or "")
        if "youtube_content_id" in payload and hasattr(self, "chk_store_cid"):
            self.chk_store_cid.setChecked(bool(payload["youtube_content_id"]))
        if "human_contributions" in payload:
            self.human_contributions = [dict(c) for c in payload["human_contributions"]]
        self.run_preflight_qc()
        self.lbl_status.setText(
            f"🧾 Updated AI Disclosure ({self.combo_ai_disclosure.currentText()}) & "
            f"{len(self.human_contributions)} Human Authorship log entries."
        )

    def open_daw_session_for_active(self):
        """Open Human Vocal Recording & 24-bit DAW Session Pack Exporter for selected Vault entry or active track."""
        from app.ui.daw_session_dialog import DAWSessionPackDialog
        e = self._selected_vault_entry()
        if e:
            audio_p = UploadReadyVault.best_audio_path(e)
            title = str(e.get("title") or "")
            artist = str(e.get("artist") or "SMG Studio")
            lyrics = str(e.get("raw_lyrics") or e.get("lyrics") or "")
        else:
            tr = self.tracks[0] if self.tracks else {}
            audio_p = str(tr.get("audio_path") or "")
            title = str(tr.get("title") or (self.txt_release_title.text().strip() if hasattr(self, "txt_release_title") else ""))
            artist = self.txt_artist.text().strip() if hasattr(self, "txt_artist") else "SMG Studio"
            lyrics = str(tr.get("lyrics") or "")
        dlg = DAWSessionPackDialog(
            parent=self,
            is_dark=getattr(self, "theme_key", "obsidian") != "canvas_light",
            audio_path=audio_p if (audio_p and Path(audio_p).exists()) else "",
            title=title or "Untitled Track",
            artist=artist or "SMG Studio",
            lyrics=lyrics,
        )
        dlg.exec()

    def open_video_studio_for_active(self):
        """Open 1-Click Music Video & 30s TikTok Reel Maker for selected Vault entry or active Mode 7 track."""
        from app.ui.music_video_dialog import MusicVideoDialog
        e = self._selected_vault_entry()
        if e:
            audio_p = UploadReadyVault.best_audio_path(e)
            cover_p = str(e.get("kept_cover_path") or "")
            title = str(e.get("title") or "")
            artist = str(e.get("artist") or "SMG Studio")
            lyrics = str(e.get("raw_lyrics") or e.get("lyrics") or "")
        else:
            tr = self.tracks[0] if self.tracks else {}
            audio_p = str(tr.get("audio_path") or "")
            cover_p = str(getattr(self, "cover_image_path", "") or "")
            title = str(tr.get("title") or (self.txt_release_title.text().strip() if hasattr(self, "txt_release_title") else ""))
            artist = self.txt_artist.text().strip() if hasattr(self, "txt_artist") else "SMG Studio"
            lyrics = str(tr.get("lyrics") or "")
        dlg = MusicVideoDialog(
            parent=self,
            theme_key=getattr(self, "theme_key", "obsidian"),
            audio_path=audio_p,
            cover_path=cover_p,
            title=title,
            artist=artist,
            lyrics_text=lyrics,
        )
        dlg.exec()

    def open_promo_kit_for_active(self):
        """Open 1-Click Release Marketing & Spotify Editorial Pitch Pack dialog for active/selected release."""
        from app.ui.promo_kit_dialog import PromoKitDialog
        e = self._selected_vault_entry()
        if e:
            info = {
                "title": str(e.get("title") or "Untitled Track"),
                "artist": str(e.get("artist") or "SMG Studio"),
                "genre": str(e.get("genre") or "Modern Pop"),
                "lyrics": str(e.get("raw_lyrics") or e.get("lyrics") or ""),
                "isrc": str(e.get("isrc") or ""),
                "upc": str(e.get("upc") or ""),
                "distributor": str(e.get("uploaded_platform") or getattr(self, "current_platform", "DistroKid")),
                "account_label": str(getattr(self, "current_account_slot", "Default")),
            }
        else:
            tr = self.tracks[0] if self.tracks else {}
            info = {
                "title": str(tr.get("title") or (self.txt_release_title.text().strip() if hasattr(self, "txt_release_title") else "Untitled Track")),
                "artist": self.txt_artist.text().strip() if hasattr(self, "txt_artist") else "SMG Studio",
                "genre": self.combo_genre.currentText() if hasattr(self, "combo_genre") else "Modern Pop",
                "language": self.combo_language.currentText() if hasattr(self, "combo_language") else "English",
                "lyrics": str(tr.get("lyrics") or ""),
                "isrc": str(tr.get("isrc") or ""),
                "distributor": str(getattr(self, "current_platform", "DistroKid")),
                "account_label": str(getattr(self, "current_account_slot", "Default")),
            }
        dlg = PromoKitDialog(parent=self, theme_key=getattr(self, "theme_key", "obsidian"), track_info=info)
        dlg.exec()

    def export_vault_catalog_csv(self):
        """Export the full Release Catalog Ledger to CSV."""
        default_csv = str(Path.home() / ".lyric_ai_writer" / "exports" / "SMG_Release_Catalog_Ledger.csv")
        fp, _ = QFileDialog.getSaveFileName(self, "Export Release Catalog CSV", default_csv, "CSV Files (*.csv)")
        if not fp:
            return
        saved = self.vault.export_catalog_csv(fp)
        self.lbl_status.setText(f"📊 Exported Release Catalog CSV: {Path(saved).name}")

    def load_selected_vault_entry(self, append: bool = False):
        e = self._selected_vault_entry()
        if not e:
            self.lbl_status.setText("⚠️ Select a kept release inside '5. Vault' first.")
            return
        best_p = UploadReadyVault.best_audio_path(e)
        if not best_p or not Path(best_p).exists():
            self.lbl_status.setText(f"⚠️ Audio file not found for kept entry '{e.get('title', '')}'.")
            return
        payload = [{
            "title": str(e.get("title", "Track")),
            "audio_path": best_p,
            "isrc": str(e.get("isrc", "")),
            "explicit": bool(e.get("explicit", False)),
            "instrumental": bool(e.get("instrumental", False)),
            "composer": str(e.get("composer", "")),
            "vault_id": str(e.get("vault_id", "")),
            "lyrics": str(e.get("raw_lyrics") or e.get("lyrics") or ""),
            "hook_start": str(e.get("hook_start", "00:42")),
            "cover_path": str(e.get("cover_path", "")),
        }]
        if e.get("distributor") in DISTRO_PLATFORMS and not append:
            self.set_platform(str(e["distributor"]))
        self.load_tracks_from_studio(
            payload,
            release_title=str(e.get("title", "")) if not append else "",
            artist_name=str(e.get("artist", "")),
            genre=str(e.get("genre", "")),
            release_mode="album" if append else "single",
            append=append,
            composer=str(e.get("composer", "")),
        )
        if e.get("status") != "Uploaded":
            self.vault.mark_status(str(e["vault_id"]), "Queued", platform=self.current_platform)
            self.refresh_vault_table()
            self.vault_updated.emit()

    def keep_active_mode7_track_to_vault(self):
        vis = self._visible_tracks()
        if not vis or self.selected_track_idx >= len(vis):
            return
        tr = vis[self.selected_track_idx]
        ap = str(tr.get("audio_path", "") or "").strip()
        if not ap or not Path(ap).exists():
            self.lbl_status.setText("⚠️ Attach a valid audio file to the active track before keeping in Vault.")
            return
        entry = self.vault.keep_master(
            master_path=ap,
            source_path=ap,
            title=str(tr.get("title", "") or self.txt_release_title.text().strip()),
            artist=self.txt_artist_name.text().strip() or "SMG Studio Artist",
            composer=f"{self.txt_sw_first.text().strip()} {self.txt_sw_last.text().strip()}".strip(),
            isrc=str(tr.get("isrc", "")),
            upc=self.txt_upc.text().strip(),
            genre=self.combo_genre.currentText(),
            lyrics=str(tr.get("lyrics", "")),
            cover_path=self.cover_path,
            explicit=bool(tr.get("explicit", False)),
            instrumental=bool(tr.get("instrumental", False)),
            distributor=self.current_platform,
            hook_start=str(tr.get("hook_start", "")),
            status="Ready",
            vault_id=str(tr.get("vault_id", "")),
            ensure_cover=True,
            commercial_license_ref=str(config_manager.get("distro_commercial_license_ref", "") or ""),
        )
        self.tracks[self.selected_track_idx]["vault_id"] = str(entry["vault_id"])
        self.save_session_state()
        self.refresh_vault_table()
        self.vault_updated.emit()
        self.lbl_status.setText(f"📌 Kept '{entry['title']}' in persistent Upload-Ready Vault!")

    def mark_selected_vault_uploaded(self):
        e = self._selected_vault_entry()
        if not e:
            self.lbl_status.setText("⚠️ Select a Vault row to mark Uploaded.")
            return
        updated = self.vault.mark_status(
            str(e["vault_id"]),
            "Uploaded",
            platform=self.current_platform,
            stage_dir=self.last_stage_dir,
            archive_on_uploaded=True,
        )
        self.refresh_vault_table()
        self.run_preflight_qc(async_audio=True)
        self.vault_updated.emit()
        if updated:
            self.lbl_status.setText(
                f"✅ Marked '{updated['title']}' as Uploaded ({self.current_platform}) & archived to Uploaded_Archive/!"
            )

    def mark_current_release_uploaded(self):
        vis = self._visible_tracks()
        if not vis:
            return
        updated = self.vault.mark_tracks_status(
            vis,
            "Uploaded",
            platform=self.current_platform,
            stage_dir=self.last_stage_dir,
            artist=self.txt_artist_name.text().strip(),
        )
        self.save_session_state()
        self.refresh_vault_table()
        self.run_preflight_qc(async_audio=True)
        self.vault_updated.emit()
        self.lbl_status.setText(
            f"✅ Marked {len(updated)} track(s) as Uploaded on {self.current_platform} & archived kept bundles!"
        )

    def open_selected_vault_folder(self):
        e = self._selected_vault_entry()
        target = Path(str(e.get("bundle_dir", ""))) if e else self.vault.base_dir
        if not target.exists():
            target = self.vault.base_dir
        target.mkdir(parents=True, exist_ok=True)
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        self.lbl_status.setText(f"📂 Opened Vault folder: {target}")

    def open_selected_vault_dossier(self):
        e = self._selected_vault_entry()
        if not e:
            self.lbl_status.setText("⚠️ Select a kept release inside '5.Vault' to view its Rights Dossier.")
            return
        d_path = Path(str(e.get("dossier_path") or (Path(str(e.get("bundle_dir", ""))) / "Rights_and_Provenance_Dossier.txt")))
        if not d_path.exists():
            self.lbl_status.setText("⚠️ Rights Dossier not found — click '📌 Keep Active' to regenerate bundle.")
            return
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d_path)))
        self.lbl_status.setText(f"📜 Rights Dossier Ready: {d_path.name}")

    def delete_selected_vault_entry(self):
        e = self._selected_vault_entry()
        if not e:
            return
        if self.vault.remove_entry(str(e["vault_id"]), delete_files=False):
            self.refresh_vault_table()
            self.vault_updated.emit()
            self.lbl_status.setText(f"🗑️ Removed '{e.get('title', '')}' from Upload-Ready Vault index.")

    def save_session_state(self):
        try:
            if not hasattr(self, "vault"):
                return
            self.vault.save_mode7_session({
                "platform": self.current_platform,
                "release_mode": self.release_mode,
                "artist_name": self.txt_artist_name.text().strip(),
                "release_title": self.txt_release_title.text().strip(),
                "cover_path": self.cover_path,
                "last_stage_dir": self.last_stage_dir,
                "tracks": [dict(t) for t in self.tracks],
            })
        except Exception:
            pass

    def _restore_saved_session(self, defer_heavy_preview: bool = False):
        try:
            sess = self.vault.load_mode7_session()
            saved_tracks = sess.get("tracks")
            if not isinstance(saved_tracks, list) or not saved_tracks:
                return
            has_real = any(
                (str(t.get("audio_path", "")).strip() and Path(str(t.get("audio_path", "")).strip()).exists())
                or str(t.get("vault_id", "")).strip()
                for t in saved_tracks
            )
            if not has_real:
                return
            self.tracks = [dict(t) for t in saved_tracks[:30]]
            if sess.get("artist_name"):
                self.txt_artist_name.setText(str(sess["artist_name"]))
            mode = str(sess.get("release_mode", "")).lower()
            if mode in ("single", "album"):
                self.set_release_mode(mode, suppress_placeholder=(mode == "album"))
            if sess.get("release_title"):
                self.txt_release_title.setText(str(sess["release_title"]))
            cov = str(sess.get("cover_path", "") or "").strip()
            if cov and Path(cov).exists():
                if defer_heavy_preview:
                    self.cover_path = cov
                else:
                    self._set_cover_file(cov)
            st_dir = str(sess.get("last_stage_dir", "") or "").strip()
            if st_dir and Path(st_dir).exists():
                self.last_stage_dir = st_dir
                self.lbl_stage_path.setText(f"📁 Staged Release Folder: {st_dir}")
        except Exception:
            pass

    # ── Transparent Client-Side Form Auto-Fill ──
    def autofill_active_portal_form(self):
        self._sync_studio_cover_to_form()
        proj = self.build_project_dict()
        js = DistroAutoFillBuilder.build_autofill_js(self.current_platform, proj)
        self._last_js_executed = js

        if self.last_stage_dir:
            cb = QApplication.clipboard()
            if cb:
                cb.setText(self.last_stage_dir)

        self.ensure_browser_initialized()
        if self.web_view is not None and self.web_page is not None:
            cur_u = self.web_view.url().toString().lower()
            is_auth = any(tok in cur_u for tok in ("/signin", "/sign-in", "/login", "challenge", "sso.", "accounts."))
            if is_auth:
                self.lbl_status.setText(
                    f"🔑 Please sign into your {self.current_platform} account first, then click Auto-Fill."
                )
                return
            # Auto-navigate from DistroKid MyMusic or TuneCore Dashboard straight to Single/Album upload form
            if self.current_platform == "TuneCore" and cur_u.endswith("/dashboard"):
                key = "single_upload_url" if self.release_mode == "single" else "album_upload_url"
                tgt = str(DISTRO_PLATFORMS["TuneCore"][key])
                self._pending_autofill = True
                self.lbl_status.setText(f"🌐 Opening TuneCore {self.release_mode.title()} Upload & queuing Auto-Fill...")
                self.navigate_to(tgt)
                return
            if self.current_platform == "DistroKid" and "/mymusic" in cur_u:
                tgt = str(DISTRO_PLATFORMS["DistroKid"]["new_upload_url"])
                self._pending_autofill = True
                self.lbl_status.setText("🌐 Opening DistroKid Upload Form & queuing Auto-Fill...")
                self.navigate_to(tgt)
                return
            self.web_page.runJavaScript(js, self._on_autofill_js_completed)
        else:
            tr_count = 1 if self.release_mode == "single" else len(self.tracks)
            self.lbl_status.setText(
                f"⚡ Prepared {self.current_platform} Auto-Fill script ({tr_count} track(s) + Hook start times)"
            )

    def _get_ready_cover_path(self) -> Optional[str]:
        """Ensures a store-compliant 3000x3000 RGB JPG/PNG cover file exists on disk."""
        if self.cover_path and Path(self.cover_path).exists():
            info = validate_cover_art(self.cover_path)
            if info.get("ok"):
                return str(self.cover_path)
            out_p = Path.home() / ".lyric_ai_writer" / "distro_covers" / "Store_Cover_3000x3000.jpg"
            try:
                normalize_image_to_store_3000(self.cover_path, out_p)
                self._set_cover_file(str(out_p))
                return str(out_p)
            except Exception:
                return str(self.cover_path)
        try:
            self._ensure_default_cover()
            if self.cover_path and Path(self.cover_path).exists():
                return str(self.cover_path)
        except Exception:
            pass
        return None

    def upload_cover_art_to_portal(
        self,
        auto_trigger_picker_fallback: bool = True,
        from_autofill: bool = False,
    ):
        """
        Uploads the staged 3000x3000 RGB Cover Art directly into TuneCore's Upload Artwork
        page (or DistroKid Cover picker) via DataTransfer injection + automatic picker arming.
        """
        cov_p = self._get_ready_cover_path()
        if not cov_p or not Path(cov_p).exists():
            self.lbl_status.setText("⚠️ No Cover Art ready yet — click 🎨 3000px or 📂 Image first.")
            return

        # Arm chooseFiles() override for 12s so even lazy React file inputs with empty accept="" get cover art!
        self._force_cover_pick_until = time.monotonic() + 12.0
        js = DistroAutoFillBuilder.build_cover_upload_js(
            cov_p, trigger_button=bool(auto_trigger_picker_fallback)
        )
        self._last_cover_upload_js = js

        cb = QApplication.clipboard()
        if cb and not from_autofill:
            cb.setText(str(Path(cov_p).parent))

        self.ensure_browser_initialized()
        if self.web_page is not None:
            def _on_cov_js(res):
                if isinstance(res, dict) and res.get("ok"):
                    att = int(res.get("attachedInputs", 0) or 0)
                    clk = bool(res.get("clickedButton", False))
                    drp = bool(res.get("droppedZone", False))
                    if att > 0:
                        self.lbl_status.setText(
                            f"✅ Uploaded 3000×3000 Cover Art ({Path(cov_p).name}) into {self.current_platform}!"
                        )
                    elif clk:
                        self.lbl_status.setText(
                            f"📎 Auto-attaching Cover Art ({Path(cov_p).name}) via Upload Artwork picker..."
                        )
                    elif drp:
                        self.lbl_status.setText(
                            f"✅ Dropped 3000×3000 Cover Art ({Path(cov_p).name}) onto {self.current_platform} Artwork zone!"
                        )
                elif not from_autofill:
                    self.lbl_status.setText(
                        f"📎 Armed 3000×3000 Cover Art ({Path(cov_p).name}) — click 'UPLOAD ARTWORK FILE' to attach!"
                    )

            self.web_page.runJavaScript(js, _on_cov_js)
        else:
            self.lbl_status.setText(f"🖼️ Prepared 3000×3000 Cover Upload ({Path(cov_p).name})")

    def _on_autofill_js_completed(self, result):
        if isinstance(result, dict):
            if result.get("reason") == "auth_page":
                self.lbl_status.setText(
                    f"🔑 Please sign into your {self.current_platform} account first, open New Upload, then click Auto-Fill."
                )
                return
            filled = int(result.get("filled", 0) or 0)
            t_cnt = int(result.get("trackCount", 1) or 1)
            has_art = bool(result.get("hasArtworkTarget") or "artwork" in str(result.get("stage", "")).lower())
            has_art_prev = bool(result.get("hasArtworkPreview", False))
            if has_art and getattr(self, "chk_auto_attach", None) and self.chk_auto_attach.isChecked():
                self._force_cover_pick_until = time.monotonic() + 12.0
                if not has_art_prev:
                    self.upload_cover_art_to_portal(auto_trigger_picker_fallback=True, from_autofill=True)
                if filled == 0:
                    return
            if filled > 0:
                pg = str(result.get("priGenre") or self.combo_genre.currentText() or "Pop")
                sg = str(result.get("secGenre") or "").strip()
                lg = str(result.get("language") or self.combo_language.currentText() or "English")
                g_tag = f"{pg}/{sg}" if sg else pg
                self.lbl_status.setText(
                    f"✅ Auto-filled {filled} field(s) ({t_cnt} track(s) • {g_tag} • {lg} + Hook times) on {self.current_platform}!"
                )
            else:
                self.lbl_status.setText(
                    f"⚠️ Open {self.current_platform}'s Single/Album Upload form (and ensure signed in), then click Auto-Fill."
                )

    def autofill_current_track_lyrics(self):
        vis = self._visible_tracks()
        if not vis:
            return
        tr = vis[min(self.selected_track_idx, len(vis) - 1)]
        clean_lyr = clean_lyrics_for_stores(str(tr.get("lyrics", "")))
        cb = QApplication.clipboard()
        if cb:
            cb.setText(clean_lyr)
        js = DistroAutoFillBuilder.build_lyrics_autofill_js(clean_lyr, str(tr.get("title", "")))
        self._last_js_executed = js
        if self.web_page is not None:
            self.web_page.runJavaScript(js)
        self.lbl_status.setText(f"📝 Clean store lyrics for '{tr.get('title', 'Track')}' injected & copied to clipboard!")

    def _on_stem_proof_export_done(self, pack, err: str):
        self.btn_export_stem_proof.setEnabled(True)
        if err or not isinstance(pack, dict):
            self.lbl_status.setText(f"⚠️ Stem-Proof export error: {err or 'Unknown error'}")
            return
        zpath = str(pack.get("zip_path", ""))
        cb = QApplication.clipboard()
        if cb and zpath:
            cb.setText(zpath)
        self.lbl_status.setText(f"✅ Stem-Proof Appeal ZIP Ready & Copied: {Path(zpath).name}")

    def export_stem_proof_appeal_pack(self):
        if self._stem_proof_worker and self._stem_proof_worker.isRunning():
            return
        proj = self.build_project_dict()
        out_dir = Path(self.last_stage_dir) if self.last_stage_dir else None
        self.btn_export_stem_proof.setEnabled(False)
        self.lbl_status.setText("🛡️ Building 24-bit 4-Stem Proof & SHA-256 Appeal ZIP for all distributors...")
        worker = _StemProofAppealWorker(proj, out_dir)
        self._stem_proof_worker = worker
        self._track_bg_worker(worker)
        worker.finished_export.connect(self._on_stem_proof_export_done)
        worker.start()

    def _copy_stage_path(self):
        if not self.last_stage_dir:
            self.build_staged_release_pack()
        cb = QApplication.clipboard()
        if cb and self.last_stage_dir:
            cb.setText(self.last_stage_dir)
            self.lbl_status.setText(f"📋 Copied staged folder path: {self.last_stage_dir}")

    def _open_staged_folder(self):
        target = Path(self.last_stage_dir) if self.last_stage_dir else (Path.home() / ".lyric_ai_writer" / "distro_releases")
        target.mkdir(parents=True, exist_ok=True)
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    # ── Embedded WebEngine Lifecycle & Multi-Account Profiles ──
    def _rebuild_account_combo(self):
        self.account_slots = self.account_store.account_names
        self.current_account_id = self.account_store.active_id
        self.current_account_slot = self.account_store.active_name
        if not hasattr(self, "combo_account_slot"):
            return
        self.combo_account_slot.blockSignals(True)
        self.combo_account_slot.clear()
        sel_idx = 0
        for idx, acct in enumerate(self.account_store.accounts):
            self.combo_account_slot.addItem(acct["name"], acct["id"])
            if acct["id"] == self.current_account_id:
                sel_idx = idx
        if self.combo_account_slot.count() > 0:
            self.combo_account_slot.setCurrentIndex(sel_idx)
        self.combo_account_slot.blockSignals(False)
        if getattr(self, "btn_account_delete", None) is not None:
            self.btn_account_delete.setEnabled(len(self.account_store.accounts) > 1)
        if getattr(self, "act_account_delete", None) is not None:
            self.act_account_delete.setEnabled(len(self.account_store.accounts) > 1)

    def _current_platform_target_url(self) -> str:
        url_key = str(self.combo_portal_page.currentData() or "new_upload_url") if hasattr(self, "combo_portal_page") else "new_upload_url"
        if self.current_platform == "TuneCore" and url_key == "new_upload_url":
            url_key = "single_upload_url" if self.release_mode == "single" else "album_upload_url"
        return str(DISTRO_PLATFORMS[self.current_platform].get(url_key, DISTRO_PLATFORMS[self.current_platform]["new_upload_url"]))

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
        if hasattr(self, "lbl_status"):
            self.lbl_status.setText(f"✏️ Renamed distributor account to: {updated['name']} (cookies preserved)")
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen" and self._browser_initialized:
            self.lbl_browser_placeholder.setText(
                f"🚀 Embedded {self.current_platform} Browser Ready ({self.current_account_slot})\nURL: {self.txt_url.text()}"
            )
        return updated

    def _session_key(self, acct_id: str, platform: Optional[str] = None) -> str:
        return f"{platform or self.current_platform}:{acct_id}"

    def delete_account_profile(self, acct_id: Optional[str] = None) -> bool:
        target_id = acct_id or self.current_account_id
        ok, removed = self.account_store.delete_account(target_id)
        if not ok or removed is None:
            return False
        s_key = self._session_key(target_id)
        sess = self._account_sessions.pop(s_key, None)
        if sess is not None:
            view = sess.get("view")
            page = sess.get("page")
            prof = sess.get("profile")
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
            try:
                if prof is not None:
                    prof.deleteLater()
            except Exception:
                pass
        self._rebuild_account_combo()
        self._activate_account_id(self.current_account_id)
        if hasattr(self, "lbl_status"):
            self.lbl_status.setText(f"🗑️ Removed {self.current_platform} account '{removed['name']}' • Active: {self.current_account_slot}")
        return True

    def _prompt_add_account(self):
        default_name = f"Account {len(self.account_store.accounts) + 1}"
        name, ok = QInputDialog.getText(
            self,
            "Add Distributor Account",
            "Enter a name for the new isolated DistroKid / TuneCore account profile:",
            text=default_name,
        )
        if ok and name.strip():
            entry = self.add_account_profile(name.strip())
            self.lbl_status.setText(f"➕ Created & switched to new distributor account: {entry['name']}")

    def _prompt_rename_account(self):
        cur = self.account_store.active_account
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Distributor Account",
            "Edit display name (saved DistroKid / TuneCore logins stay 100% intact):",
            text=cur["name"],
        )
        if ok and new_name.strip() and new_name.strip() != cur["name"]:
            self.rename_account_profile(new_name.strip(), cur["id"])

    def _prompt_delete_account(self):
        if len(self.account_store.accounts) <= 1:
            self.lbl_status.setText("ℹ️ At least one distributor account profile must remain.")
            return
        cur = self.account_store.active_account
        ans = QMessageBox.question(
            self,
            "Delete Distributor Account",
            f"Remove '{cur['name']}' from the DistroKid / TuneCore account switcher?\n"
            "(You can always add another account later.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.delete_account_profile(cur["id"])

    def ensure_browser_initialized(self):
        if self._browser_initialized:
            return
        self._browser_initialized = True

        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            self.lbl_browser_placeholder.setText(
                f"🚀 Embedded {self.current_platform} Browser Ready ({self.current_account_slot})\n"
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
        except Exception as exc:
            self._browser_initialized = False
            self.lbl_browser_placeholder.show()
            self.lbl_browser_placeholder.setText(
                f"⚠️ Embedded WebEngine unavailable ({exc}).\n"
                "Click '↗ Browser' above to open DistroKid / TuneCore in your system browser."
            )

    def _reset_upload_file_queue(self):
        self._next_audio_upload_idx = 0
        self.lbl_status.setText("↺ Reset auto-attach queue back to Track 01 + Cover Art.")

    def _is_artwork_page_context(self) -> bool:
        try:
            u = (self.web_view.url().toString() if self.web_view is not None else self.txt_url.text()).lower()
        except Exception:
            u = ""
        return any(k in u for k in ("artwork", "cover-art", "cover_art", "/cover", "album-art"))

    def _resolve_picker_files_for_mime(self, accepted_mime_types: List[str], multi: bool = False) -> List[str]:
        """Resolves staged Cover Art (3000px JPG) or sequential Track WAVs for QWebEnginePage.chooseFiles."""
        mimes = " ".join(str(m).lower() for m in (accepted_mime_types or []))
        has_audio = any(k in mimes for k in ("audio", "wav", "mp3", "flac", "aac", "m4a", "ogg"))
        is_image = any(k in mimes for k in ("image", "jpg", "jpeg", "png", "gif", "tif", "tiff", "bmp", "webp", "avif")) and not has_audio
        forced_cover = (time.monotonic() < float(getattr(self, "_force_cover_pick_until", 0.0)))
        if not has_audio and (is_image or forced_cover or self._is_artwork_page_context()):
            if forced_cover:
                self._force_cover_pick_until = 0.0
            cov_p = self._get_ready_cover_path()
            if cov_p and Path(cov_p).exists():
                self.lbl_status.setText(f"📎 Auto-attached Cover Art: {Path(cov_p).name}")
                return [str(cov_p)]
            return []

        vis = self._visible_tracks()
        valid_tracks = [str(tr.get("audio_path", "")).strip() for tr in vis if tr.get("audio_path") and Path(str(tr.get("audio_path"))).exists()]
        if not valid_tracks:
            return []
        if multi:
            self.lbl_status.setText(f"📎 Auto-attached {len(valid_tracks)} staged track(s)!")
            return valid_tracks
        idx = self._next_audio_upload_idx % len(valid_tracks)
        chosen = valid_tracks[idx]
        self._next_audio_upload_idx += 1
        self.lbl_status.setText(f"📎 Auto-attached Track {idx + 1}/{len(valid_tracks)}: {Path(chosen).name}")
        return [chosen]

    def _mount_account_profile(self, slot_name_or_id: str, initial_url: Optional[str] = None):
        """
        Switch to (or lazily create) a dedicated isolated QWebEngineProfile + DistroWebEnginePage
        + QWebEngineView for the selected (platform, account_id) inside `self.browser_stack`.
        DistroKid and TuneCore each maintain completely separate profiles & views so switching
        between DistroKid / TuneCore / Account 1 / Account 2 / Account 3 / New Accounts NEVER
        crosses cookies or loses logins!
        """
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen" or self.browser_stack is None:
            return
        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings

            plat = self.current_platform
            store = self.platform_account_stores[plat]
            acct = (
                store.get_by_id(slot_name_or_id)
                or store.get_by_name(slot_name_or_id)
                or store.active_account
            )
            aid = acct["id"]
            s_key = self._session_key(aid, plat)

            if s_key in self._account_sessions:
                sess = self._account_sessions[s_key]
                view = sess["view"]
                self.browser_stack.setCurrentWidget(view)
                self.web_view = view
                self.web_profile = sess["profile"]
                self.web_page = sess["page"]
                view.setZoomFactor(self._zoom_factor)
                cur_u = view.url().toString()
                if cur_u and cur_u != "about:blank":
                    self.txt_url.setText(cur_u)
                self.lbl_status.setText(f"✅ {plat} Active • {acct['name']} (Isolated Cookies)")
                return

            view_ref = self

            class DistroWebEnginePage(QWebEnginePage):
                def chooseFiles(self, mode, old_files, accepted_mime_types):
                    if view_ref.chk_auto_attach.isChecked():
                        multi = (mode == QWebEnginePage.FileSelectionMode.FileSelectOpenMultiple)
                        auto_files = view_ref._resolve_picker_files_for_mime(accepted_mime_types, multi=multi)
                        if auto_files:
                            return auto_files
                    return super().chooseFiles(mode, old_files, accepted_mime_types)

                def createWindow(self, _win_type):
                    return create_isolated_popup_page(self, owner_widget=view_ref)

            p_dir = store.profile_dir(aid)
            storage_name = store.storage_name(aid)
            profile = build_isolated_web_profile(storage_name, p_dir, self)

            view = QWebEngineView(self.browser_stack)
            page = DistroWebEnginePage(profile, view)
            settings = page.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.AllowWindowActivationFromJavaScript, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)

            def _on_load_finished(ok: bool, _skey=s_key):
                if not ok or view_ref._session_key(view_ref.current_account_id) != _skey:
                    return
                # Proactively tag image-less Artwork <input type="file"> on TuneCore so manual clicks
                # pass image MIME types to DistroWebEnginePage.chooseFiles() even before clicking Auto-Fill.
                try:
                    page.runJavaScript("""
                    (function(){
                        try {
                            const inputs = Array.from(document.querySelectorAll('input[type="file"]'));
                            inputs.forEach((f) => {
                                const acc = (f.getAttribute('accept') || '').toLowerCase();
                                if (acc) return;
                                const ctx = (f.closest('section, form, div, label') || f.parentElement);
                                const txt = (ctx ? (ctx.innerText || '') : '').toLowerCase();
                                const meta = `${f.id} ${f.name} ${txt.slice(0,260)} ${window.location.href}`.toLowerCase();
                                if ((meta.includes('artwork') || meta.includes('cover')) && !meta.includes('audio')) {
                                    f.setAttribute('accept', 'image/jpeg,image/png,image/gif,image/*');
                                }
                            });
                        } catch (_e) {}
                    })();
                    """)
                except Exception:
                    pass
                if view_ref._pending_autofill or view_ref.chk_auto_step_fill.isChecked():
                    view_ref._pending_autofill = False
                    QTimer.singleShot(600, view_ref.autofill_active_portal_form)

            def _on_url_changed(u, _skey=s_key):
                if view_ref._session_key(view_ref.current_account_id) == _skey:
                    view_ref.txt_url.setText(u.toString())

            def _on_load_progress(p, _skey=s_key, _plat=plat, _aid=aid):
                if view_ref._session_key(view_ref.current_account_id) != _skey:
                    return
                cur_acct = view_ref.platform_account_stores[_plat].get_by_id(_aid)
                disp = cur_acct["name"] if cur_acct else _aid
                if p < 100:
                    view_ref.lbl_status.setText(f"🌐 Loading {_plat} ({disp}): {p}%")
                else:
                    view_ref.lbl_status.setText(f"✅ {_plat} Ready • {disp} • Pickers & Auto-Fill Armed")

            page.loadFinished.connect(_on_load_finished)
            view.setPage(page)
            view.urlChanged.connect(_on_url_changed)
            view.loadProgress.connect(_on_load_progress)

            self.browser_stack.addWidget(view)
            self._account_sessions[s_key] = {
                "profile": profile,
                "page": page,
                "view": view,
                "platform": plat,
            }
            self.browser_stack.setCurrentWidget(view)
            self.web_view = view
            self.web_profile = profile
            self.web_page = page

            target_url = initial_url or self._current_platform_target_url()
            self.txt_url.setText(target_url)
            view.setZoomFactor(self._zoom_factor)
            view.setUrl(QUrl(target_url))
            if hasattr(self, "floating_fs_bar"):
                self.floating_fs_bar.raise_()
        except Exception as exc:
            self.lbl_status.setText(f"⚠️ Profile switch error: {exc}")

    def _activate_account_id(self, acct_id: str, is_new_session: bool = False):
        acct = self.account_store.set_active_by_id(acct_id)
        if acct is None:
            return
        self.current_account_id = acct["id"]
        self.current_account_slot = acct["name"]
        if self._browser_initialized:
            if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
                self.lbl_browser_placeholder.setText(
                    f"🚀 Embedded {self.current_platform} Browser Ready ({self.current_account_slot})\nURL: {self.txt_url.text()}"
                )
            else:
                self._mount_account_profile(
                    acct["id"],
                    initial_url=self._current_platform_target_url() if is_new_session else None,
                )
        self.lbl_status.setText(f"👤 Switched distributor profile to: {acct['name']}")

    def _on_account_combo_changed(self, index: int):
        if index < 0:
            return
        acct_id = str(self.combo_account_slot.itemData(index) or "").strip()
        if not acct_id:
            self._on_account_slot_changed(self.combo_account_slot.itemText(index))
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
        """Cleanly detach pages & flush profiles on exit so all DistroKid & TuneCore logins persist."""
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

    def _open_external_browser(self):
        url = self.txt_url.text().strip() or str(DISTRO_PLATFORMS[self.current_platform]["new_upload_url"])
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            QDesktopServices.openUrl(QUrl(url))

    def _toggle_left_dock(self):
        vis = not self.dock_card.isVisible()
        self.dock_card.setVisible(vis)
        self.btn_toggle_dock.setChecked(vis)
        self.btn_toggle_dock.setText("◀ Dock" if vis else "▶ Dock")
        self.btn_fs_toggle_dock.setText("▶ Hide Dock" if vis else "◀ Show Dock")
        self._reposition_floating_bar()

    # ── Full Screen Mode ──
    def _reposition_floating_bar(self):
        if self.floating_fs_bar.isVisible():
            bw = self.browser_container.width()
            fw = self.floating_fs_bar.sizeHint().width()
            fh = self.floating_fs_bar.sizeHint().height()
            self.floating_fs_bar.setGeometry(max(10, (bw - fw) // 2), 10, fw, fh)
            self.floating_fs_bar.raise_()

    def set_fullscreen_active(self, is_active: bool):
        self._is_fullscreen_active = is_active
        if is_active:
            self._pre_fs_dock_visible = self.dock_card.isVisible()
            self.dock_card.hide()
            self.btn_toggle_dock.setChecked(False)
            self.btn_toggle_dock.setText("▶ Dock")
            self.btn_fullscreen.setText("⛷️ Exit Full Screen")
            self.btn_fs_toggle_dock.setText("◀ Show Dock")
            self.floating_fs_bar.show()
            self.floating_fs_bar.raise_()
            self._reposition_floating_bar()
        else:
            self.floating_fs_bar.hide()
            self.btn_fullscreen.setText("⛶ Full Screen")
            if self._pre_fs_dock_visible:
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reposition_floating_bar()

    # ── High-Contrast 5-Theme Adaptive Styling (Clean & Easy to Read!) ──
    def apply_theme(self, theme_key: str):
        t = get_theme(theme_key)
        self.theme_key = t["id"]
        is_dark = t["is_dark"]

        bg_card = t.get("bg_card", "#111526")
        bg_input = t.get("bg_input", "#0c0f1d")
        border = t.get("border", "#1e2540")
        border_sub = t.get("border_subtle", "#334155")
        text_pri = t.get("text_primary", "#f8fafc")
        text_sec = t.get("text_secondary", "#94a3b8")
        accent = t.get("accent", "#8b5cf6")
        accent_sec = t.get("accent_secondary", "#7c3aed")
        btn_bg = t.get("bg_btn", "#161b2e")
        btn_hover = t.get("bg_btn_hover", "#222944")
        chk_border = "#64748b" if is_dark else "#94a3b8"

        self.setStyleSheet(f"""
            QFrame#distroNavBar, QFrame#distroDockCard, QFrame#distroBrowserContainer {{
                background-color: {bg_card};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QFrame#distroSectionCard, QFrame#distroCoverCard, QFrame#distroActionFooter {{
                background-color: {bg_input};
                border: 1px solid {border_sub};
                border-radius: 9px;
            }}
            QFrame#distroFloatingFsBar {{
                background-color: {'rgba(15, 23, 42, 0.94)' if is_dark else 'rgba(255, 255, 255, 0.96)'};
                border: 1px solid {accent};
                border-radius: 9px;
            }}
            QFrame#distroNavBar QPushButton, QFrame#distroDockCard QPushButton {{
                background-color: {btn_bg};
                color: {text_pri};
                border: 1px solid {border_sub};
                border-radius: 7px;
                font-size: 11px;
                font-weight: 700;
                padding: 3px 8px;
            }}
            QFrame#distroNavBar QPushButton:hover, QFrame#distroDockCard QPushButton:hover {{
                background-color: {btn_hover};
                border-color: {accent};
            }}
            QFrame#distroNavBar QLineEdit, QFrame#distroDockCard QLineEdit,
            QFrame#distroNavBar QComboBox, QFrame#distroDockCard QComboBox {{
                padding: 3px 8px;
                font-size: 11.5px;
                border-radius: 7px;
            }}
            QFrame#distroDockCard QCheckBox {{
                color: {text_pri};
                font-size: 11px;
                font-weight: 700;
                spacing: 6px;
            }}
            QFrame#distroDockCard QCheckBox::indicator {{
                width: 15px;
                height: 15px;
                border-radius: 4px;
                border: 1.5px solid {chk_border};
                background-color: {bg_input};
            }}
            QFrame#distroDockCard QCheckBox::indicator:checked {{
                background-color: #10b981;
                border: 1.5px solid #34d399;
            }}
            QFrame#distroDockCard QTableWidget {{
                background-color: {bg_input};
                color: {text_pri};
                gridline-color: {border_sub};
                border: 1px solid {border_sub};
                border-radius: 8px;
                font-size: 11px;
            }}
            QFrame#distroDockCard QHeaderView::section {{
                background-color: {btn_bg};
                color: {text_sec};
                border: none;
                border-bottom: 1px solid {border_sub};
                padding: 4px 5px;
                font-size: 11px;
                font-weight: 800;
            }}
            QFrame#distroDockCard QTabBar::tab {{
                min-width: 0px;
                margin-right: 2px;
                padding: 5px 7px;
                font-size: 11px;
                font-weight: 800;
                border: none;
                border-bottom: 2px solid transparent;
            }}
            QFrame#distroDockCard QTabBar::tab:selected {{
                color: {accent if is_dark else '#2563eb'};
                border-bottom: 2.5px solid {accent if is_dark else '#2563eb'};
            }}
        """)

        icon_btn_qss = f"""
            QPushButton {{
                background-color: {btn_bg};
                color: {text_pri};
                border: 1px solid {border_sub};
                border-radius: 6px;
                font-size: 11px;
                font-weight: 800;
                padding: 0px;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
                border-color: {accent};
            }}
        """
        for ib in (
            self.btn_account_add,
            self.btn_account_rename,
            self.btn_account_delete,
            self.btn_reload,
            self.btn_zoom_out,
            self.btn_zoom_in,
            self.btn_move_up,
            self.btn_move_down,
            self.btn_remove_track,
            self.btn_remove_split,
            self.btn_delete_profile,
            self.btn_clear_cover,
        ):
            if ib is not None:
                ib.setStyleSheet(icon_btn_qss)

        pill_qss = f"""
            QPushButton {{
                background-color: {btn_bg};
                color: {text_pri};
                border: 1px solid {border_sub};
                border-radius: 6px;
                font-size: 10.5px;
                font-weight: 700;
                padding: 3px 8px;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
                border-color: {accent};
            }}
            QPushButton:checked {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent_sec}, stop:1 {accent});
                color: #ffffff;
                border: 1px solid {accent};
                font-weight: 800;
            }}
        """
        for b in (
            self.btn_plat_distrokid,
            self.btn_plat_tunecore,
            getattr(self, "btn_plat_auto", None),
            self.btn_mode_single,
            self.btn_mode_album,
            self.btn_toggle_dock,
            getattr(self, "btn_nav_tools", None),
        ):
            if b is not None:
                b.setStyleSheet(pill_qss)

        self.btn_fix_titles.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_bg};
                color: {'#38bdf8' if is_dark else '#0284c7'};
                border: 1px solid {'#0284c7' if is_dark else '#38bdf8'};
                border-radius: 6px;
                font-size: 10.5px;
                font-weight: 800;
                padding: 2px 7px;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
            }}
        """)

        if hasattr(self, "btn_turbo_stage_fill"):
            self.btn_turbo_stage_fill.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7c3aed, stop:1 #059669);
                    color: #ffffff;
                    font-size: 11.5px;
                    font-weight: 900;
                    border-radius: 7px;
                    border: 1px solid #34d399;
                    padding: 4px 10px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6d28d9, stop:1 #047857);
                }
            """)

        self.btn_build_stage.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #0ea5e9);
                color: #ffffff;
                font-size: 10.5px;
                font-weight: 800;
                border-radius: 6px;
                border: 1px solid #38bdf8;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background: #0369a1;
            }
        """)

        self.btn_autofill_form.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #059669, stop:1 #10b981);
                color: #ffffff;
                font-size: 11px;
                font-weight: 900;
                border-radius: 6px;
                border: 1px solid #34d399;
                padding: 5px 10px;
            }
            QPushButton:hover {
                background: #047857;
            }
        """)

        self.lbl_status.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {text_sec};")
        self.lbl_browser_placeholder.setStyleSheet(
            f"font-size: 13px; font-weight: 700; padding: 24px; color: {text_pri};"
        )
        self._refresh_platform_guide()
