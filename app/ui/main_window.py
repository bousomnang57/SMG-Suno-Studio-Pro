"""
Main Application Window: Orchestrates Layout, Panels, Workers,
File I/O, Exporting, and Studio Session State.
Includes Bisach Suno AI Visual Studio mode and Lyric Editor Studio mode.
"""

from pathlib import Path
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel,
    QPushButton, QSplitter, QFileDialog, QMessageBox,
    QStatusBar, QMenu, QApplication, QDialog, QListWidget, QListWidgetItem,
    QStackedWidget, QFrame, QComboBox
)
from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QIcon, QPixmap, QKeySequence, QShortcut

from app.config import config_manager, AI_MODELS, is_openai_model, is_claude_model, get_asset_path, APP_VERSION, DEFAULT_UPDATE_URL
from app.license_manager import license_manager
from app.ui.generator_panel import GeneratorPanel
from app.ui.editor_panel import EditorPanel
from app.ui.tools_panel import ToolsPanel
from app.ui.settings_dialog import SettingsDialog
from app.ui.visual_studio_view import VisualStudioView
from app.ui.wizard_view import SongCreationWizardView
from app.ui.batch_generator_view import BatchGeneratorView
from app.ui.suno_browser_view import SunoBrowserView
from app.ui.suno_downloader_dialog import SunoLinkDownloadDialog
from app.ui.select_only_guard import install_select_only_guard
from app.ui.studio_sidebar import StudioSidebar
from app.ui.styles import STUDIO_THEMES, get_theme, get_theme_qss
from app.gemini_client import (
    GenerateLyricWorker, RewriteWorker, RhymeWorker, SunoPromptWorker
)
from app.exporter import Exporter
from app.project_manager import ProjectManager, SongProject

class HistoryDialog(QDialog):
    """Browse and restore recently generated lyric projects."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lyric Project History")
        self.setFixedSize(500, 400)
        self.selected_item = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select a recent song to restore into the studio:"))

        self.list_widget = QListWidget()
        self.history_items = config_manager.get_history()

        for item in self.history_items:
            title = item.get("title", "Untitled")
            genre = item.get("genre", "Unknown")
            lines = len(item.get("lyrics", "").split("\n"))
            list_item = QListWidgetItem(f"🎵 {title}  [{genre}]  •  {lines} lines")
            self.list_widget.addItem(list_item)

        layout.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        btn_cancel = QPushButton("Close")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_load = QPushButton("Load into Studio")
        btn_load.setObjectName("primaryGenerateButton")
        btn_load.clicked.connect(self._on_load)
        btn_row.addWidget(btn_load)

        layout.addLayout(btn_row)

    def _on_load(self):
        row = self.list_widget.currentRow()
        if 0 <= row < len(self.history_items):
            self.selected_item = self.history_items[row]
            self.accept()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SMG Suno AI Lyric Writer — Global Music Studio")
        self.resize(1380, 860)
        self.setMinimumSize(980, 660)

        # Set Window Icon
        logo_path = get_asset_path("logo.png")
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))

        self.current_worker = None
        self.current_project_path = None
        self.suno_hud = None
        self.current_theme = config_manager.get("theme", "obsidian")
        if self.current_theme in ["dark", "dark_modern"]:
            self.current_theme = "obsidian"
        elif self.current_theme in ["light", "modern_light"]:
            self.current_theme = "canvas_light"
        self.is_dark_theme = get_theme(self.current_theme)["is_dark"]
        self.ui_density = str(config_manager.get("ui_density", "comfortable") or "comfortable").lower()
        if self.ui_density not in ("comfortable", "compact"):
            self.ui_density = "comfortable"
        self.latest_update_info = None
        self.update_check_worker = None

        self._init_ui()
        self._setup_global_shortcuts()
        self._connect_panels()
        self._load_last_session()
        install_select_only_guard(QApplication.instance(), self)

        # Check for updates in background (2.5s delay to keep UI boot instantaneous)
        if config_manager.get("auto_check_updates", True):
            QTimer.singleShot(2500, self._check_updates_startup)

        # Clean-PC crash-recovery autosave timer (45s interval)
        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._save_autosave_draft_tick)
        self._autosave_timer.start(45000)
        self._update_pipeline_status()

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        master_layout = QVBoxLayout(central)
        master_layout.setContentsMargins(0, 0, 0, 0)
        master_layout.setSpacing(0)

        # Left sidebar navigation (grouped modes; users can hide modes they don't use)
        self.sidebar = StudioSidebar(self)
        self.sidebar.mode_selected.connect(self._set_studio_mode)
        self.sidebar.hidden_modes_changed.connect(self._on_hidden_modes_changed)
        (self.btn_mode_wizard, self.btn_mode_visual, self.btn_mode_batch, self.btn_mode_editor,
         self.btn_mode_clone, self.btn_mode_suno, self.btn_mode_master, self.btn_mode_distro) = (
            self.sidebar.mode_buttons[i] for i in range(8))

        # Header Bar (Brand | Quick Actions | Production & Utility Capsules)
        header = self._create_header_bar()
        master_layout.addWidget(header)

        # Stacked Widget: Easy Wizard vs Visual Studio vs Batch vs Lyric Editor vs Clone
        self.stack = QStackedWidget()

        # View 0: Easy Song Creation Wizard (ទិសដៅនៃការធ្វើបទចម្រៀង)
        self.wizard_view = SongCreationWizardView(self)
        self.stack.addWidget(self.wizard_view)

        # View 1: Visual Studio View (Pill Tags, Khmer Studio, Live Suno Formula Card)
        self.visual_studio = VisualStudioView(self)
        self.stack.addWidget(self.visual_studio)

        # View 2: Batch Multi-Song Studio Pro (បង្កើតបទបានច្រើន)
        self.batch_view = BatchGeneratorView(self)
        self.stack.addWidget(self.batch_view)

        # View 3: 3-Pane Lyric Editor Workbench
        self.editor_workbench = self._create_editor_workbench()
        self.stack.addWidget(self.editor_workbench)

        # View 4: Song DNA & Semantic Meaning Cloner Workstation
        from app.ui.clone_dialog import SongDNAClonerView
        self.clone_view = SongDNAClonerView(parent=self, is_dark=self.is_dark_theme)
        self.clone_view.send_to_editor_requested.connect(self._load_cloned_song_into_editor)
        self.clone_view.send_to_suno_requested.connect(self._load_cloned_song_into_suno)
        self.clone_view.send_to_batch_requested.connect(self._load_cloned_song_into_batch)
        self.stack.addWidget(self.clone_view)

        # View 5: Native Embedded Suno Browser Studio (Account Switcher, Auto-Fill, Downloads)
        self.suno_browser_view = SunoBrowserView(parent=self, theme_key=self.current_theme)
        self.suno_browser_view.load_audio_into_editor_requested.connect(self._load_downloaded_suno_audio_into_editor)
        self.suno_browser_view.load_audio_into_master_requested.connect(self._load_audio_into_mastering_studio)
        self.suno_browser_view.auto_queue_master_requested.connect(self._quiet_queue_suno_download_to_master)
        self.suno_browser_view.import_all_suno_downloads_requested.connect(self._import_all_suno_downloads_to_master)
        self.suno_browser_view.open_floating_hud_requested.connect(self._open_suno_hud)
        self.suno_browser_view.pull_from_studio_requested.connect(lambda: self._sync_tracks_into_suno_browser(prefer_batch=False))
        self.suno_browser_view.open_link_downloader_requested.connect(self._open_suno_link_downloader)
        self.suno_browser_view.import_lyrics_requested.connect(self._import_downloaded_suno_lyrics)
        self.suno_browser_view.toggle_fullscreen_requested.connect(self._on_suno_fullscreen_toggled)
        self.stack.addWidget(self.suno_browser_view)

        # View 6: Pro Mastering Studio & Suno Audio Fixer (Mastering DAW)
        from app.ui.audio_mastering_view import AudioMasteringView
        self.master_view = AudioMasteringView(parent=self)
        self.master_view.send_to_editor_requested.connect(self._on_master_sent_to_editor)
        self.master_view.send_to_distro_requested.connect(self._on_master_sent_to_distro)
        self.master_view.send_to_distro_configured.connect(self._on_master_sent_to_distro_configured)
        if hasattr(self.master_view, "target_distributor_changed"):
            self.master_view.target_distributor_changed.connect(self._on_master_target_distro_changed)
        self.master_view.switch_to_suno_requested.connect(lambda: self._set_studio_mode(5))
        self.stack.addWidget(self.master_view)

        # View 7: DistroKid & TuneCore Single & Album Auto-Upload Studio
        from app.ui.distro_upload_view import DistroUploadView
        self.distro_view = DistroUploadView(parent=self, theme_key=self.current_theme)
        self.distro_view.pull_from_master_requested.connect(self._sync_master_into_distro)
        self.distro_view.pull_from_batch_requested.connect(self._sync_batch_into_distro)
        self.distro_view.pull_from_editor_requested.connect(self._sync_editor_into_distro)
        self.distro_view.toggle_fullscreen_requested.connect(self._on_suno_fullscreen_toggled)
        self.master_view.keep_to_distro_quietly.connect(self._on_master_kept_quietly)
        self.distro_view.add_master_release_step(self.master_view.release_page)
        self.master_view.vault_updated.connect(self.distro_view.refresh_vault_table)
        self.distro_view.vault_updated.connect(self.master_view._refresh_vault_summary)
        self.stack.addWidget(self.distro_view)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.sidebar)
        body.addWidget(self.stack, stretch=1)
        master_layout.addLayout(body, stretch=1)

        # Status Bar (hosts slim live mode & pipeline status pills to free vertical studio canvas)
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.lbl_ribbon_info = QLabel("🗺️ Wizard Studio • Step-by-step guided song creation")
        self.lbl_ribbon_info.setObjectName("lblRibbonInfo")
        self.lbl_pipeline_stage = QLabel("⚡ 1.Lyrics ○ → 2.Suno ○ → 3.Master ○ → 4.Distro ○")
        self.lbl_pipeline_stage.setToolTip("Live Studio Pipeline tracker from Lyrics -> Suno -> Pro Master -> Distribution Vault")
        self.status_bar.addPermanentWidget(self.lbl_ribbon_info)
        self.status_bar.addPermanentWidget(self.lbl_pipeline_stage)
        self._update_status_bar()

        # Set initial studio mode (first mode the user has not hidden)
        self._set_studio_mode(self.sidebar.first_visible_mode())

    def _create_editor_workbench(self) -> QWidget:
        container = QWidget()
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(4, 2, 4, 4)
        c_layout.setSpacing(3)

        # Workbench Top Control Bar (Easy Control & Distraction-Free Focus)
        self.wb_toolbar = QFrame()
        self.wb_toolbar.setObjectName("editorWorkbenchToolbar")
        self.wb_toolbar.setFixedHeight(34)
        wb_layout = QHBoxLayout(self.wb_toolbar)
        wb_layout.setContentsMargins(8, 2, 8, 2)
        wb_layout.setSpacing(8)

        # Left Toggle: Hide/Show Generator Panel
        self.btn_toggle_generator = QPushButton("◀ Panel")
        self.btn_toggle_generator.setCheckable(True)
        self.btn_toggle_generator.setChecked(True)
        self.btn_toggle_generator.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_generator.setToolTip("Toggle AI Lyric Generator Panel (Left Sidebar)")
        self.btn_toggle_generator.clicked.connect(self._toggle_generator_panel)
        wb_layout.addWidget(self.btn_toggle_generator)

        # Focus Mode Button (Full Width Distraction-Free Lyricist View)
        self.btn_focus_mode = QPushButton("🎯 Focus")
        self.btn_focus_mode.setCheckable(True)
        self.btn_focus_mode.setChecked(False)
        self.btn_focus_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_focus_mode.setToolTip("Toggle Focus Mode (Collapse side panels for full-width lyric writing) [Ctrl+F]")
        self.btn_focus_mode.clicked.connect(self._toggle_focus_mode)
        wb_layout.addWidget(self.btn_focus_mode)

        wb_layout.addStretch(1)

        # Dynamic Editor Status & Lyric Metrics
        self.lbl_editor_status = QLabel("📝 0 Words • 0 Lines • 0 Chords")
        self.lbl_editor_status.setObjectName("lblEditorWorkbenchStatus")
        wb_layout.addWidget(self.lbl_editor_status)

        # Dual Suno Quick-Copy Capsule (1. Style + 2. Lyrics)
        self.btn_suno_copy_style = QPushButton("1. Style")
        self.btn_suno_copy_style.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suno_copy_style.setToolTip("Copy active Suno/Udio Style Prompt to clipboard")
        self.btn_suno_copy_style.clicked.connect(self._quick_copy_suno_style)
        wb_layout.addWidget(self.btn_suno_copy_style)

        self.btn_suno_copy_quick = QPushButton("2. Lyrics")
        self.btn_suno_copy_quick.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suno_copy_quick.setToolTip("Copy formatted lyrics directly to clipboard for Suno AI [Ctrl+Shift+C]")
        self.btn_suno_copy_quick.clicked.connect(self._quick_copy_suno)
        wb_layout.addWidget(self.btn_suno_copy_quick)

        wb_layout.addStretch(1)

        # Right Toggle: Hide/Show Tools Panel
        self.btn_toggle_tools = QPushButton("Tools ▶")
        self.btn_toggle_tools.setCheckable(True)
        self.btn_toggle_tools.setChecked(True)
        self.btn_toggle_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_tools.setToolTip("Toggle Rhyme, Audition & Hit Inspector Panel (Right Sidebar)")
        self.btn_toggle_tools.clicked.connect(self._toggle_tools_panel)
        wb_layout.addWidget(self.btn_toggle_tools)

        c_layout.addWidget(self.wb_toolbar)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setContentsMargins(2, 2, 2, 2)

        self.generator_panel = GeneratorPanel(self)
        self.editor_panel = EditorPanel(self)
        self.tools_panel = ToolsPanel(self)

        # Connect tools panel with editor getter for TTS audition
        self.tools_panel.get_lyrics_func = self.editor_panel.get_lyrics

        self.splitter.addWidget(self.generator_panel)
        self.splitter.addWidget(self.editor_panel)
        self.splitter.addWidget(self.tools_panel)

        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setCollapsible(2, True)

        self.generator_panel.setMinimumWidth(245)
        self.editor_panel.setMinimumWidth(460)
        self.tools_panel.setMinimumWidth(265)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)

        self._saved_splitter_sizes = [275, 735, 325]
        self.splitter.setSizes(self._saved_splitter_sizes)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)

        # Connect text changes for dynamic status bar in workbench
        if hasattr(self.editor_panel, "editor"):
            self.editor_panel.editor.textChanged.connect(self._update_editor_workbench_metrics)

        c_layout.addWidget(self.splitter)
        return container

    def _on_splitter_moved(self, pos, index):
        sizes = self.splitter.sizes()
        if sizes[0] > 20 and sizes[2] > 20:
            self._saved_splitter_sizes = list(sizes)
        self.btn_toggle_generator.setChecked(sizes[0] > 20)
        self.btn_toggle_tools.setChecked(sizes[2] > 20)
        self._update_focus_mode_state()

    def _toggle_generator_panel(self):
        sizes = self.splitter.sizes()
        if self.generator_panel.isVisible() and sizes[0] > 20:
            self._saved_splitter_sizes[0] = sizes[0]
            self.generator_panel.setMinimumWidth(0)
            self.generator_panel.hide()
            self.splitter.setSizes([0, sizes[1] + sizes[0], sizes[2]])
            self.btn_toggle_generator.setChecked(False)
        else:
            self.generator_panel.setMinimumWidth(245)
            self.generator_panel.show()
            restore_w = self._saved_splitter_sizes[0] if self._saved_splitter_sizes[0] > 50 else 275
            self.splitter.setSizes([restore_w, max(460, sizes[1] - restore_w), sizes[2]])
            self.btn_toggle_generator.setChecked(True)
        self._update_focus_mode_state()

    def _toggle_tools_panel(self):
        sizes = self.splitter.sizes()
        if self.tools_panel.isVisible() and sizes[2] > 20:
            self._saved_splitter_sizes[2] = sizes[2]
            self.tools_panel.setMinimumWidth(0)
            self.tools_panel.hide()
            self.splitter.setSizes([sizes[0], sizes[1] + sizes[2], 0])
            self.btn_toggle_tools.setChecked(False)
        else:
            self.tools_panel.setMinimumWidth(265)
            self.tools_panel.show()
            restore_w = self._saved_splitter_sizes[2] if self._saved_splitter_sizes[2] > 50 else 325
            self.splitter.setSizes([sizes[0], max(460, sizes[1] - restore_w), restore_w])
            self.btn_toggle_tools.setChecked(True)
        self._update_focus_mode_state()

    def _toggle_focus_mode(self):
        sizes = self.splitter.sizes()
        is_focused = not self.generator_panel.isVisible() and not self.tools_panel.isVisible()
        if not is_focused:
            if sizes[0] > 20: self._saved_splitter_sizes[0] = sizes[0]
            if sizes[2] > 20: self._saved_splitter_sizes[2] = sizes[2]
            self.generator_panel.setMinimumWidth(0)
            self.tools_panel.setMinimumWidth(0)
            self.generator_panel.hide()
            self.tools_panel.hide()
            total_w = sum(sizes)
            self.splitter.setSizes([0, total_w, 0])
            self.btn_toggle_generator.setChecked(False)
            self.btn_toggle_tools.setChecked(False)
            self.btn_focus_mode.setChecked(True)
            self.btn_focus_mode.setText("🪟 Normal 3-Pane")
            self.status_bar.showMessage("Entered Lyric Focus Mode (Distraction-Free Full Width)", 2500)
        else:
            self.generator_panel.setMinimumWidth(245)
            self.tools_panel.setMinimumWidth(265)
            self.generator_panel.show()
            self.tools_panel.show()
            left_w = self._saved_splitter_sizes[0] if self._saved_splitter_sizes[0] > 50 else 275
            right_w = self._saved_splitter_sizes[2] if self._saved_splitter_sizes[2] > 50 else 325
            total_w = sum(sizes)
            mid_w = max(460, total_w - left_w - right_w)
            self.splitter.setSizes([left_w, mid_w, right_w])
            self.btn_toggle_generator.setChecked(True)
            self.btn_toggle_tools.setChecked(True)
            self.btn_focus_mode.setChecked(False)
            self.btn_focus_mode.setText("🎯 Focus Mode")
            self.status_bar.showMessage("Restored 3-Pane Studio Workbench", 2500)

    def _update_focus_mode_state(self):
        sizes = self.splitter.sizes()
        is_focus = (sizes[0] <= 10 and sizes[2] <= 10)
        self.btn_focus_mode.setChecked(is_focus)
        if is_focus:
            self.btn_focus_mode.setText("🪟 Normal 3-Pane")
        else:
            self.btn_focus_mode.setText("🎯 Focus Mode")

    def _update_editor_workbench_metrics(self):
        if not hasattr(self, "lbl_editor_status") or not hasattr(self, "editor_panel"):
            return
        try:
            lyrics = self.editor_panel.get_lyrics()
            lines = [line.strip() for line in lyrics.split("\n") if line.strip()]
            line_count = len(lines)
            words = [w for w in lyrics.split() if not (w.startswith("[") and w.endswith("]"))]
            word_count = len(words)
            import re
            chords = re.findall(r'\[([A-G][#b]?(?:m|maj|min|dim|aug|sus[24]?|[0-9])*(?:/[A-G][#b]?)?)\]', lyrics)
            chord_count = len(set(chords))
            human_tag = ""
            if word_count >= 10:
                from app.humanizer_engine import HumanizerEngine
                h_res = HumanizerEngine.score_human_authenticity(lyrics)
                human_tag = f" • 👤 Human {h_res['overall_score']}%"
            self.lbl_editor_status.setText(f"📝 {word_count} Words • {line_count} Lines • {chord_count} Chords{human_tag}")
            self._update_pipeline_status()
        except Exception:
            pass

    def _quick_copy_suno_style(self):
        style = ""
        if hasattr(self, "tools_panel") and hasattr(self.tools_panel, "suno_output"):
            style = self.tools_panel.suno_output.toPlainText().strip()
        if not style and hasattr(self, "visual_studio") and hasattr(self.visual_studio, "txt_suno_prompt"):
            style = self.visual_studio.txt_suno_prompt.toPlainText().strip()
        if not style:
            params = self.generator_panel.get_generation_parameters() if hasattr(self, "generator_panel") else {}
            style = f"{params.get('genre', 'Pop')}, {params.get('mood', 'Euphoric')}, {params.get('bpm', '120 BPM')}"
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(style)
            self.status_bar.showMessage(f"✓ Style Prompt copied for Suno AI ({len(style)} chars)!", 3500)
            if hasattr(self, "btn_suno_copy_style"):
                self.btn_suno_copy_style.setText("✓ Style Copied!")
                QTimer.singleShot(1500, lambda: self.btn_suno_copy_style.setText("1. Copy Style") if hasattr(self, "btn_suno_copy_style") else None)

    def _quick_copy_suno(self):
        lyrics = self.editor_panel.get_lyrics().strip()
        if not lyrics:
            self.status_bar.showMessage("Cannot copy: lyrics are currently empty", 3000)
            return
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(lyrics)
            self.status_bar.showMessage("✓ Lyrics copied to clipboard for Suno AI! Ready to paste.", 3500)
            if hasattr(self, "btn_suno_copy_quick"):
                self.btn_suno_copy_quick.setText("✓ Lyrics Copied!")
                QTimer.singleShot(1500, lambda: self.btn_suno_copy_quick.setText("2. Copy Lyrics") if hasattr(self, "btn_suno_copy_quick") else None)

    def _on_ribbon_action_clicked(self):
        mode = self.stack.currentIndex()
        if mode == 0:  # Wizard -> Editor
            self._set_studio_mode(3)
            self.status_bar.showMessage("Switched to Lyric Editor Workbench with current Wizard lyrics", 3000)
        elif mode == 1:  # Visual Studio -> Editor
            params = self.visual_studio.get_generation_parameters()
            self._transfer_to_editor(params)
        elif mode == 2:  # Batch Studio Pro -> Editor
            if hasattr(self, "batch_view"):
                if getattr(self.batch_view, "selected_song", None):
                    self.batch_view._open_selected_in_editor()
                elif getattr(self.batch_view, "all_songs", None) and len(self.batch_view.all_songs) > 0:
                    self.batch_view._forward_to_editor(self.batch_view.all_songs[0])
                else:
                    self._set_studio_mode(3)
        elif mode == 3:  # Editor Workbench -> Visual Studio Arranger
            self._set_studio_mode(1)
            self.status_bar.showMessage("Switched to Suno Visual Arranger", 3000)
        elif mode == 4:  # Song DNA Cloner -> Editor
            if hasattr(self, "clone_view"):
                if hasattr(self.clone_view, "txt_clone_lyrics") and self.clone_view.txt_clone_lyrics.toPlainText().strip():
                    self.clone_view._send_to_editor()
                else:
                    self._set_studio_mode(3)
        elif mode == 5:  # Suno Browser Studio -> 1-Click Auto-Fill
            if hasattr(self, "suno_browser_view"):
                self.suno_browser_view.autofill_all_to_suno()
        elif mode == 6:  # Pro Audio Mastering -> 1-Click Auto All
            if hasattr(self, "master_view"):
                self.master_view._start_1click_auto_all()
        elif mode == 7:  # DistroKid & TuneCore Studio -> Auto-Fill Upload Form
            if hasattr(self, "distro_view"):
                self.distro_view.autofill_active_portal_form()

    def _on_master_sent_to_editor(self, audio_path: str):
        """Handoff mastered audio directly into Lyric Editor Stem Player."""
        p = Path(audio_path)
        if not p.exists():
            return
        self._set_studio_mode(3)
        if hasattr(self, "editor_panel"):
            if hasattr(self.editor_panel, "load_audio_stem"):
                self.editor_panel.load_audio_stem(str(p))
            elif hasattr(self.editor_panel, "stem_player"):
                self.editor_panel.stem_player.setSource(QUrl.fromLocalFile(str(p)))
            if hasattr(self.editor_panel, "_switch_tool_deck"):
                self.editor_panel._switch_tool_deck(1)
        self.status_bar.showMessage(f"🎛️ Loaded mastered audio into Stem Player: {p.name}", 4500)

    def _create_header_bar(self) -> QWidget:
        self.header_frame = QFrame()
        self.header_frame.setObjectName("mainHeaderBar")
        header_vbox = QVBoxLayout(self.header_frame)
        header_vbox.setContentsMargins(10, 4, 10, 4)
        header_vbox.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        # ── Zone 1: Compact Modern Brand Identity (Top-Left) ──
        brand_box = QHBoxLayout()
        brand_box.setSpacing(7)

        self.avatar_lbl = QLabel()
        self.avatar_lbl.setFixedSize(28, 28)
        self.avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._update_brand_logo()
        brand_box.addWidget(self.avatar_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        self.header_title_lbl = QLabel("SMG Suno Studio Pro")
        self.header_title_lbl.setObjectName("headerAppTitle")
        title_col.addWidget(self.header_title_lbl)

        self.header_sub_lbl = QLabel(f"Studio DAW v{APP_VERSION}")
        self.header_sub_lbl.setObjectName("headerAppSub")
        title_col.addWidget(self.header_sub_lbl)
        brand_box.addLayout(title_col)

        top_row.addLayout(brand_box)
        top_row.addStretch(1)


        self.btn_ribbon_suno_hud = QPushButton("🚀 Suno HUD")
        self.btn_ribbon_suno_hud.setObjectName("btnRibbonSunoHud")
        self.btn_ribbon_suno_hud.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ribbon_suno_hud.setFixedHeight(26)
        self.btn_ribbon_suno_hud.setToolTip("Open Always-On-Top Floating Suno Quick-Paste Companion HUD & suno.com/create [Ctrl+U]")
        self.btn_ribbon_suno_hud.setStyleSheet("background: #1e3a8a; color: #dbeafe; border: 1px solid #3b82f6; border-radius: 6px; font-weight: 800; font-size: 10.5px; padding: 0px 9px;")
        self.btn_ribbon_suno_hud.clicked.connect(self._open_suno_hud)
        top_row.addWidget(self.btn_ribbon_suno_hud)

        self.btn_ribbon_action = QPushButton("✍️ Open in Editor ➔")
        self.btn_ribbon_action.setObjectName("btnRibbonAction")
        self.btn_ribbon_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ribbon_action.setFixedHeight(26)
        self.btn_ribbon_action.clicked.connect(self._on_ribbon_action_clicked)
        top_row.addWidget(self.btn_ribbon_action)

        # ── Zone 3: Grouped Production & Utility Capsules (Top-Right) ──
        right_box = QHBoxLayout()
        right_box.setSpacing(5)

        # Production Capsule (New, File, Export)
        self.capsule_prod = QFrame()
        self.capsule_prod.setObjectName("headerCapsuleProd")
        cp_layout = QHBoxLayout(self.capsule_prod)
        cp_layout.setContentsMargins(3, 2, 3, 2)
        cp_layout.setSpacing(3)

        self.header_btn_new = QPushButton("➕ New")
        self.header_btn_new.setMinimumWidth(52)
        self.header_btn_new.setFixedHeight(26)
        self.header_btn_new.setToolTip("New Lyric Project (បទថ្មី) [Ctrl+N]")
        self.header_btn_new.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_btn_new.clicked.connect(self._new_song)
        cp_layout.addWidget(self.header_btn_new)

        self.btn_file = QPushButton("📁 File ▾")
        self.btn_file.setFixedHeight(26)
        self.btn_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_file.setToolTip("Open, save and import projects")
        self.file_menu = QMenu(self)
        self.file_menu.addAction("Open Project / Lyrics…\tCtrl+O", self._open_file)
        self.file_menu.addAction("Save Project\tCtrl+S", self._save_project)
        self.file_menu.addAction("Save Project As…\tCtrl+Shift+S", self._save_project_as)
        self.file_menu.addSeparator()
        self.file_menu.addAction("Download Suno Song by Link…\tCtrl+Shift+D", self._open_suno_link_downloader)
        self.btn_file.setMenu(self.file_menu)
        cp_layout.addWidget(self.btn_file)

        self.btn_export = QPushButton("📤 Export ▾")
        self.btn_export.setFixedHeight(26)
        self.btn_export.setObjectName("accentButton")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setToolTip("Export lyrics, sheet music, media and release kits [Ctrl+E]")
        self.export_menu = QMenu(self)
        m_lyrics = self.export_menu.addMenu("📄 Lyrics && Lead Sheets")
        m_lyrics.addAction("🎯 Synced Lyrics from Audio (.lrc / .srt)…", self._open_lyric_sync)
        m_lyrics.addAction("Subtitles (.srt), estimated from BPM", lambda: self._export("srt"))
        m_lyrics.addAction("Karaoke (.lrc), estimated from BPM", lambda: self._export("lrc"))
        m_lyrics.addAction("Singer Sheet, vocals only (.txt)", lambda: self._export("vocal"))
        m_lyrics.addAction("ChordPro Lead Sheet (.cho)", lambda: self._export("chordpro"))
        m_lyrics.addSeparator()
        m_lyrics.addAction("Printable Lead Sheet (.pdf)", lambda: self._export("pdf"))
        m_lyrics.addAction("Printable Lead Sheet (.html)", lambda: self._export("html"))
        m_lyrics.addAction("Structured Data (.json)", lambda: self._export("json"))
        m_music = self.export_menu.addMenu("🎼 Music Notation")
        m_music.addAction("Vocal Topline MIDI with Lyrics (.mid)", self._export_topline_midi)
        m_music.addAction("MusicXML Sheet Music (.musicxml)", self._export_musicxml)
        m_media = self.export_menu.addMenu("🎬 Media && Promo")
        m_media.addAction("Album Cover Artwork (.png)", self._export_album_cover)
        m_media.addAction("Music Video / 30s Reel (.mp4)…", self._open_music_video_dialog)
        m_media.addAction("Release Promo && Spotify Pitch Pack…", self._open_promo_kit_dialog)
        self.export_menu.addSeparator()
        self.export_menu.addAction("📦 Suno && Udio Production Bundle (.zip)", self._export_bundle)
        self.btn_export.setMenu(self.export_menu)
        cp_layout.addWidget(self.btn_export)
        right_box.addWidget(self.capsule_prod)

        # Utilities Capsule (Model, Settings, Update pill, More ⋯)
        self.capsule_util = QFrame()
        self.capsule_util.setObjectName("headerCapsuleUtil")
        cu_layout = QHBoxLayout(self.capsule_util)
        cu_layout.setContentsMargins(3, 2, 3, 2)
        cu_layout.setSpacing(3)

        # Quick Model Engine Selector (Clear legible width)
        self.header_model_combo = QComboBox()
        self.header_model_combo.setFixedHeight(26)
        self.header_model_combo.setFixedWidth(134)
        self.header_model_combo.addItems(AI_MODELS)
        current_model = config_manager.get("gemini_model", "gemini-flash-lite-latest")
        idx = self.header_model_combo.findText(current_model)
        if idx >= 0:
            self.header_model_combo.setCurrentIndex(idx)
        else:
            self.header_model_combo.setCurrentText(current_model)
        self.header_model_combo.setToolTip("Select AI Engine (Gemini / OpenAI GPT / Local Code)")
        self.header_model_combo.currentTextChanged.connect(self._on_header_model_changed)
        cu_layout.addWidget(self.header_model_combo)

        self.header_btn_settings = QPushButton("⚙️ Settings")
        self.header_btn_settings.setFixedHeight(26)
        self.header_btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_btn_settings.setToolTip("Studio Settings & API Keys [Ctrl+,]")
        self.header_btn_settings.clicked.connect(self._open_settings)
        cu_layout.addWidget(self.header_btn_settings)

        # Update pill: only appears when a new version is found
        self.header_btn_update = QPushButton("🚀 Update")
        self.header_btn_update.setObjectName("headerBtnUpdate")
        self.header_btn_update.setFixedHeight(26)
        self.header_btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_btn_update.setToolTip("New update available! Click to view details, restart, or download installer")
        self.header_btn_update.clicked.connect(lambda: self._open_update_dialog())
        self.header_btn_update.hide()
        cu_layout.addWidget(self.header_btn_update)

        # More ⋯ menu: History, Theme & Density, Updates, License
        self.header_btn_more = QPushButton("⋯")
        self.header_btn_more.setFixedSize(34, 26)
        self.header_btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_btn_more.setToolTip("More: History, Theme, Updates, License")
        self.more_menu = QMenu(self)
        self.more_menu.addAction("📜 Project History…\tCtrl+H", self._open_history)
        self.theme_menu = self.more_menu.addMenu("🎨 Theme")
        self._populate_theme_menu()
        self.more_menu.addSeparator()
        self.more_menu.addAction("🔄 Check for Updates…", lambda: self._open_update_dialog())
        self.act_license = self.more_menu.addAction("🔑 Activate Pro License…", self._open_license_dialog)
        self.header_btn_more.setMenu(self.more_menu)
        self._update_theme_btn_label()
        cu_layout.addWidget(self.header_btn_more)

        right_box.addWidget(self.capsule_util)
        top_row.addLayout(right_box)

        header_vbox.addLayout(top_row)

        self._apply_header_theme(self.current_theme)
        return self.header_frame

    def _update_brand_logo(self):
        logo_path = get_asset_path("logo.png")
        if logo_path.exists():
            pix = QPixmap(str(logo_path)).scaled(
                36, 36,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            self.avatar_lbl.setPixmap(pix)
            self.avatar_lbl.setStyleSheet("border-radius: 8px; border: 1px solid #4338ca; background: #0f172a;")
        else:
            self.avatar_lbl.setText("SMG")
            self.avatar_lbl.setStyleSheet("""
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366f1, stop:1 #a855f7);
                color: #ffffff;
                font-size: 11px;
                font-weight: 900;
                border-radius: 8px;
                border: 1px solid #818cf8;
            """)

    def _populate_theme_menu(self):
        self.theme_menu.clear()
        for t_key, t_data in STUDIO_THEMES.items():
            is_active = (t_key == getattr(self, "current_theme", "obsidian"))
            mark = "✓ " if is_active else "   "
            action = self.theme_menu.addAction(f"{mark}{t_data['icon']} {t_data['name']}")
            action.triggered.connect(lambda _, k=t_key: self.set_theme(k))
        self.theme_menu.addSeparator()
        cur_den = getattr(self, "ui_density", "comfortable")
        for d_key, d_lbl in [("comfortable", "📐 Comfortable UI (Clear)"), ("compact", "📐 Compact UI (Laptop)")]:
            d_mark = "✓ " if cur_den == d_key else "   "
            act_d = self.theme_menu.addAction(f"{d_mark}{d_lbl}")
            act_d.triggered.connect(lambda _, d=d_key: self.set_ui_density(d))

    def set_ui_density(self, density: str):
        d = "compact" if str(density or "").lower().strip() == "compact" else "comfortable"
        self.ui_density = d
        config_manager.set("ui_density", d)
        self._applied_app_qss_theme = None
        self._apply_all_themes(self.current_theme)
        self._populate_theme_menu()
        self._update_theme_btn_label()
        self.status_bar.showMessage(f"Switched UI density to {d.title()}", 2500)

    def _update_theme_btn_label(self):
        t_data = get_theme(getattr(self, "current_theme", "obsidian"))
        density = getattr(self, "ui_density", "comfortable").title()
        self.theme_menu.setTitle(f"{t_data['icon']} Theme: {t_data['name']} · {density}")

    def set_theme(self, theme_id: str):
        t_data = get_theme(theme_id)
        self.current_theme = t_data["id"]
        self.is_dark_theme = t_data["is_dark"]
        config_manager.set("theme", self.current_theme)

        app = QApplication.instance()
        if app:
            den = getattr(self, "ui_density", "comfortable")
            app.setStyleSheet(get_theme_qss(self.current_theme, density=den))
            self._applied_app_qss_theme = (self.current_theme, den)

        self._apply_all_themes(self.current_theme)
        self._update_theme_btn_label()
        self._populate_theme_menu()
        self.status_bar.showMessage(f"Switched to {t_data['name']} Studio Theme", 2500)

    def _toggle_theme(self):
        theme_keys = list(STUDIO_THEMES.keys())
        cur_idx = theme_keys.index(self.current_theme) if self.current_theme in theme_keys else 0
        next_key = theme_keys[(cur_idx + 1) % len(theme_keys)]
        self.set_theme(next_key)

    def _apply_header_theme(self, theme_or_dark=None):
        if isinstance(theme_or_dark, str):
            theme_key = theme_or_dark
        elif isinstance(theme_or_dark, bool):
            theme_key = "obsidian" if theme_or_dark else "canvas_light"
        else:
            theme_key = getattr(self, "current_theme", "obsidian")

        t_data = get_theme(theme_key)
        self.is_dark_theme = t_data["is_dark"]
        self._update_brand_logo()
        if hasattr(self, "sidebar"):
            self.sidebar.apply_theme(theme_key)

        h_start = t_data.get("header_start", "#111424")
        h_end = t_data.get("header_end", "#0a0c16")
        border = t_data.get("border", "#1e2540")
        accent = t_data.get("accent", "#8b5cf6")
        accent_sec = t_data.get("accent_secondary", "#7c3aed")
        text_pri = t_data.get("text_primary", "#ffffff")
        text_sec = t_data.get("text_secondary", "#94a3b8")
        sub_text = t_data.get("header_sub_text", "#38bdf8")
        btn_bg = t_data.get("bg_btn", "#161b2e")
        btn_hover = t_data.get("bg_btn_hover", "#222944")
        border_subtle = t_data.get("border_subtle", "#283256")
        bg_card = t_data.get("bg_card", "#111526")

        if t_data["is_dark"]:
            self.header_frame.setStyleSheet(f"""
                QFrame#mainHeaderBar {{
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {h_start}, stop:1 {h_end});
                    border-bottom: 1px solid {border};
                    padding: 4px 10px;
                }}
            """)
            self.header_title_lbl.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {text_pri}; background: transparent;")
            self.header_sub_lbl.setStyleSheet(f"font-size: 11px; color: {sub_text}; font-weight: 600; background: transparent;")
            
            if hasattr(self, "header_stage_pill"):
                self.header_stage_pill.setStyleSheet(f"""
                    QLabel#headerStagePill {{
                        background: {bg_card};
                        color: {accent};
                        font-size: 11px;
                        font-weight: 800;
                        padding: 3px 10px;
                        border-radius: 12px;
                        border: 1px solid {accent_sec};
                    }}
                """)


            capsule_qss = f"""
                QFrame {{
                    background-color: {bg_card};
                    border: 1px solid {border};
                    border-radius: 8px;
                }}
            """
            if hasattr(self, "capsule_prod"):
                self.capsule_prod.setStyleSheet(capsule_qss)
            if hasattr(self, "capsule_util"):
                self.capsule_util.setStyleSheet(capsule_qss)

            self.header_model_combo.setStyleSheet(f"""
                QComboBox {{
                    background-color: {btn_bg};
                    color: {sub_text};
                    font-weight: 700;
                    font-size: 9pt;
                    border: 1px solid {border_subtle};
                    border-radius: 6px;
                    padding: 3px 6px;
                }}
                QComboBox:hover {{
                    border-color: {accent};
                }}
                QComboBox QAbstractItemView {{
                    background-color: {bg_card};
                    color: {text_pri};
                    selection-background-color: {accent_sec};
                }}
            """)
            header_sub_btn_qss = f"""
                QPushButton {{
                    background-color: {btn_bg};
                    color: {text_pri};
                    border: 1px solid {border_subtle};
                    font-weight: 600;
                    font-size: 9pt;
                    padding: 4px 8px;
                    border-radius: 6px;
                }}
                QPushButton:hover {{
                    background-color: {btn_hover};
                    color: #ffffff;
                    border-color: {accent};
                }}
            """
            for b in [self.header_btn_new, self.btn_file, self.btn_export, self.header_btn_settings]:
                b.setStyleSheet(header_sub_btn_qss)
            self.header_btn_more.setStyleSheet(
                header_sub_btn_qss + "QPushButton { font-size: 13pt; padding: 0px; } QPushButton::menu-indicator { image: none; width: 0px; }")
            if hasattr(self, "header_btn_update"):
                self.header_btn_update.setStyleSheet(f"""
                    QPushButton {{
                        background: {t_data.get('accent_gradient', 'qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, stop:1 #ec4899)')};
                        color: #ffffff;
                        border: 1px solid rgba(255, 255, 255, 0.4);
                        font-weight: 800;
                        font-size: 9pt;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }}
                    QPushButton:hover {{
                        border-color: #ffffff;
                        opacity: 0.92;
                    }}
                """)
            self.export_menu.setStyleSheet(f"background-color: {bg_card}; color: {text_pri}; border: 1px solid {border_subtle}; padding: 4px;")
            for m in (self.file_menu, self.more_menu):
                m.setStyleSheet(f"background-color: {bg_card}; color: {text_pri}; border: 1px solid {border_subtle}; padding: 4px;")
            self._update_license_btn_style()

            if hasattr(self, "lbl_ribbon_info"):
                self.lbl_ribbon_info.setStyleSheet(f"color: {text_sec}; font-size: 11px; font-weight: 600; padding: 0 8px; background: transparent;")
            if hasattr(self, "lbl_pipeline_stage"):
                self.lbl_pipeline_stage.setStyleSheet(f"color: {sub_text}; font-size: 11px; font-weight: 800; padding: 0 8px; background: transparent;")
            if hasattr(self, "btn_ribbon_action"):
                self.btn_ribbon_action.setStyleSheet(f"""
                    QPushButton#btnRibbonAction {{
                        background: {accent_sec};
                        color: #ffffff;
                        font-weight: 700;
                        font-size: 11px;
                        padding: 3px 12px;
                        border-radius: 6px;
                        border: 1px solid {accent};
                    }}
                    QPushButton#btnRibbonAction:hover {{
                        background: {accent};
                    }}
                """)

            # Style Editor Workbench Toolbar
            if hasattr(self, "wb_toolbar"):
                self.wb_toolbar.setStyleSheet(f"""
                    QFrame#editorWorkbenchToolbar {{
                        background-color: {bg_card};
                        border: 1px solid {border};
                        border-radius: 8px;
                    }}
                """)
                wb_btn_qss = f"""
                    QPushButton {{
                        background-color: {btn_bg};
                        color: {text_pri};
                        border: 1px solid {border_subtle};
                        font-weight: 700;
                        font-size: 11px;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }}
                    QPushButton:hover {{
                        background-color: {btn_hover};
                        border-color: {accent};
                    }}
                    QPushButton:checked {{
                        background-color: {accent_sec};
                        color: #ffffff;
                        border-color: {accent};
                    }}
                """
                self.btn_toggle_generator.setStyleSheet(wb_btn_qss)
                self.btn_toggle_tools.setStyleSheet(wb_btn_qss)
                self.btn_focus_mode.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {btn_bg};
                        color: #38bdf8;
                        border: 1px solid {border_subtle};
                        font-weight: 700;
                        font-size: 11px;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }}
                    QPushButton:hover {{
                        background-color: {btn_hover};
                        border-color: #38bdf8;
                    }}
                    QPushButton:checked {{
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #38bdf8);
                        color: #ffffff;
                        border-color: #38bdf8;
                    }}
                """)
                if hasattr(self, "btn_suno_copy_style"):
                    self.btn_suno_copy_style.setStyleSheet(f"""
                        QPushButton {{
                            background-color: {btn_bg};
                            color: {accent};
                            border: 1px solid {accent_sec};
                            font-weight: 700;
                            font-size: 11px;
                            padding: 4px 10px;
                            border-radius: 6px;
                        }}
                        QPushButton:hover {{
                            background-color: {btn_hover};
                        }}
                    """)
                self.btn_suno_copy_quick.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {btn_bg};
                        color: #34d399;
                        border: 1px solid #059669;
                        font-weight: 700;
                        font-size: 11px;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }}
                    QPushButton:hover {{
                        background-color: #065f46;
                        color: #ffffff;
                    }}
                """)
                self.lbl_editor_status.setStyleSheet(f"color: {text_sec}; font-size: 11px; font-weight: 600; background: transparent;")
        else:
            self.header_frame.setStyleSheet("""
                QFrame#mainHeaderBar {
                    background-color: #ffffff;
                    border-bottom: 1px solid #cbd5e1;
                    padding: 4px 10px;
                }
            """)
            self.header_title_lbl.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a; background: transparent;")
            self.header_sub_lbl.setStyleSheet("font-size: 11px; color: #1e293b; font-weight: 600; background: transparent;")

            if hasattr(self, "header_stage_pill"):
                self.header_stage_pill.setStyleSheet("""
                    QLabel#headerStagePill {
                        background: #eff6ff;
                        color: #1d4ed8;
                        font-size: 10px;
                        font-weight: 800;
                        padding: 2px 8px;
                        border-radius: 11px;
                        border: 1px solid #93c5fd;
                    }
                """)


            capsule_qss = """
                QFrame {
                    background-color: #ffffff;
                    border: 1px solid #cbd5e1;
                    border-radius: 8px;
                }
            """
            if hasattr(self, "capsule_prod"):
                self.capsule_prod.setStyleSheet(capsule_qss)
            if hasattr(self, "capsule_util"):
                self.capsule_util.setStyleSheet(capsule_qss)

            self.header_model_combo.setStyleSheet("""
                QComboBox {
                    background-color: #ffffff;
                    color: #1d4ed8;
                    font-weight: 700;
                    font-size: 9pt;
                    border: 1px solid #93c5fd;
                    border-radius: 6px;
                    padding: 3px 6px;
                }
                QComboBox:hover {
                    border-color: #2563eb;
                }
                QComboBox QAbstractItemView {
                    background-color: #ffffff;
                    color: #0f172a;
                    selection-background-color: #2563eb;
                    selection-color: #ffffff;
                }
            """)
            header_sub_btn_qss = """
                QPushButton {
                    background-color: #ffffff;
                    color: #0f172a;
                    border: 1px solid #cbd5e1;
                    font-weight: 700;
                    font-size: 9pt;
                    padding: 4px 8px;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background-color: #f1f5f9;
                    border-color: #2563eb;
                    color: #2563eb;
                }
            """
            for b in [self.header_btn_new, self.btn_file, self.btn_export, self.header_btn_settings]:
                b.setStyleSheet(header_sub_btn_qss)
            self.header_btn_more.setStyleSheet(
                header_sub_btn_qss + "QPushButton { font-size: 13pt; padding: 0px; } QPushButton::menu-indicator { image: none; width: 0px; }")
            if hasattr(self, "header_btn_update"):
                self.header_btn_update.setStyleSheet(f"""
                    QPushButton {{
                        background: {t_data.get('accent_gradient', 'qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, stop:1 #ec4899)')};
                        color: #ffffff;
                        border: 1px solid rgba(255, 255, 255, 0.4);
                        font-weight: 800;
                        font-size: 9pt;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }}
                    QPushButton:hover {{
                        border-color: #ffffff;
                        opacity: 0.92;
                    }}
                """)
            self.export_menu.setStyleSheet("background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; padding: 4px;")
            for m in (self.file_menu, self.more_menu):
                m.setStyleSheet("background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; padding: 4px;")
            self._update_license_btn_style()

            if hasattr(self, "lbl_ribbon_info"):
                self.lbl_ribbon_info.setStyleSheet("color: #334155; font-size: 11px; font-weight: 600; padding: 0 8px; background: transparent;")
            if hasattr(self, "lbl_pipeline_stage"):
                self.lbl_pipeline_stage.setStyleSheet("color: #0284c7; font-size: 11px; font-weight: 800; padding: 0 8px; background: transparent;")
            if hasattr(self, "btn_ribbon_action"):
                self.btn_ribbon_action.setStyleSheet("""
                    QPushButton#btnRibbonAction {
                        background: #2563eb;
                        color: #ffffff;
                        font-weight: 700;
                        font-size: 11px;
                        padding: 3px 12px;
                        border-radius: 6px;
                        border: 1px solid #1d4ed8;
                    }
                    QPushButton#btnRibbonAction:hover {
                        background: #1d4ed8;
                    }
                """)

            # Style Editor Workbench Toolbar
            if hasattr(self, "wb_toolbar"):
                self.wb_toolbar.setStyleSheet("""
                    QFrame#editorWorkbenchToolbar {
                        background-color: #f8fafc;
                        border: 1px solid #e2e8f0;
                        border-radius: 8px;
                    }
                """)
                wb_btn_qss = """
                    QPushButton {
                        background-color: #ffffff;
                        color: #334155;
                        border: 1px solid #cbd5e1;
                        font-weight: 700;
                        font-size: 11px;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }
                    QPushButton:hover {
                        background-color: #f1f5f9;
                        border-color: #94a3b8;
                    }
                    QPushButton:checked {
                        background-color: #2563eb;
                        color: #ffffff;
                        border-color: #1d4ed8;
                    }
                """
                self.btn_toggle_generator.setStyleSheet(wb_btn_qss)
                self.btn_toggle_tools.setStyleSheet(wb_btn_qss)
                self.btn_focus_mode.setStyleSheet("""
                    QPushButton {
                        background-color: #eff6ff;
                        color: #0284c7;
                        border: 1px solid #7dd3fc;
                        font-weight: 700;
                        font-size: 11px;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }
                    QPushButton:hover {
                        background-color: #e0f2fe;
                        border-color: #0284c7;
                    }
                    QPushButton:checked {
                        background-color: #0284c7;
                        color: #ffffff;
                        border-color: #0369a1;
                    }
                """)
                if hasattr(self, "btn_suno_copy_style"):
                    self.btn_suno_copy_style.setStyleSheet("""
                        QPushButton {
                            background-color: #f5f3ff;
                            color: #6d28d9;
                            border: 1px solid #c4b5fd;
                            font-weight: 700;
                            font-size: 11px;
                            padding: 4px 10px;
                            border-radius: 6px;
                        }
                        QPushButton:hover {
                            background-color: #ede9fe;
                            border-color: #7c3aed;
                        }
                    """)
                self.btn_suno_copy_quick.setStyleSheet("""
                    QPushButton {
                        background-color: #f0fdf4;
                        color: #15803d;
                        border: 1px solid #86efac;
                        font-weight: 700;
                        font-size: 11px;
                        padding: 4px 10px;
                        border-radius: 6px;
                    }
                    QPushButton:hover {
                        background-color: #dcfce7;
                        border-color: #16a34a;
                    }
                """)
                self.lbl_editor_status.setStyleSheet("color: #334155; font-size: 11px; font-weight: 700; background: transparent;")

    def _set_studio_mode(self, index: int):
        if index != 5 and hasattr(self, "suno_browser_view") and getattr(self.suno_browser_view, "_is_fullscreen_active", False):
            self.suno_browser_view._exit_fullscreen_view()
        if index != 7 and hasattr(self, "distro_view") and getattr(self.distro_view, "_is_fullscreen_active", False):
            self.distro_view._exit_fullscreen_view()
        self.sidebar.set_current(index)
        self.stack.setCurrentIndex(index)
        if index == 2 and hasattr(self, "batch_view") and hasattr(self.batch_view, "_update_memory_ui"):
            self.batch_view._update_memory_ui()

        mode_titles = ["🗺️ WIZARD", "🎨 VISUAL", "⚡ BATCH", "✍️ EDITOR", "🧬 CLONE", "🌐 SUNO", "🎛️ MASTER", "🚀 DISTRO"]
        ribbon_infos = [
            "🗺️ Wizard Studio • Step-by-step guided song creation with automatic genre & prompt setup",
            "🎨 Visual Arranger • Suno AI visual prompt tags, mood matrix & live formula preview",
            "⚡ Batch Studio Pro • Multi-song generation, anti-cliché shuffler & album story arcs",
            "✍️ Lyric Editor Workbench • 3-pane DAW lyric writing, syllable meter, chord transposer & takes",
            "🧬 Song DNA Cloner • Deep structure & cadence cloner with twin rhyme scheme generator",
            "🌐 Suno Browser Studio • Persistent multi-account login, 1-click Title/Style/Lyrics auto-fill & MP3 download manager",
            "🎛️ Pro Mastering Studio • Suno AI Artifact Removal, FL-Style Parametric EQ, True-Peak Limiter & Loudness Normalization",
            "🚀 DistroKid & TuneCore Studio • Single Song & Full Album Release Packager (24-bit WAV + 3000px Cover) & Form Auto-Fill"
        ]
        action_labels = [
            "✍️ Open in Editor ➔",
            "✍️ Open in Editor ➔",
            "✍️ Open in Editor ➔",
            "🎨 Open in Arranger ➔",
            "✍️ Open in Editor ➔",
            "⚡ Auto-Fill to Suno ➔",
            "⚡ 1-Click Auto All ➔",
            "⚡ Auto-Fill Upload ➔"
        ]

        if hasattr(self, "header_stage_pill") and 0 <= index < len(mode_titles):
            self.header_stage_pill.setText(mode_titles[index])
        if hasattr(self, "lbl_ribbon_info") and 0 <= index < len(ribbon_infos):
            self.lbl_ribbon_info.setText(ribbon_infos[index])
        if hasattr(self, "btn_ribbon_action") and 0 <= index < len(action_labels):
            self.btn_ribbon_action.setText(action_labels[index])

        if index == 1 and hasattr(self, "visual_studio") and hasattr(self.visual_studio, "_check_and_update_columns"):
            QTimer.singleShot(0, self.visual_studio._check_and_update_columns)
        elif index == 2 and hasattr(self, "batch_view") and hasattr(self.batch_view, "_check_and_update_columns"):
            QTimer.singleShot(0, self.batch_view._check_and_update_columns)
        elif index == 3 and hasattr(self, "splitter"):
            if hasattr(self, "_update_editor_workbench_metrics"):
                self._update_editor_workbench_metrics()
        elif index == 4 and hasattr(self, "clone_view"):
            cur_lyrics = self.editor_panel.get_lyrics()
            if cur_lyrics and len(cur_lyrics.strip()) > 30:
                self.clone_view.set_reference(cur_lyrics, self.editor_panel.get_title())
        elif index == 5 and hasattr(self, "suno_browser_view"):
            self._sync_tracks_into_suno_browser()
            self.suno_browser_view.ensure_browser_initialized()
        elif index == 6 and hasattr(self, "master_view"):
            if hasattr(self.master_view, "ensure_queue_hydrated"):
                self.master_view.ensure_queue_hydrated()
        elif index == 7 and hasattr(self, "distro_view"):
            if hasattr(self.distro_view, "ensure_session_hydrated"):
                self.distro_view.ensure_session_hydrated()
            self.distro_view.ensure_browser_initialized()

    def show_master_release_step(self) -> bool:
        """Open Mode 8 on dock step '6.Master' (the Master view's release page)."""
        if not hasattr(self, "distro_view"):
            return False
        self._set_studio_mode(7)
        return self.distro_view.show_master_release_step()

    def _on_hidden_modes_changed(self, hidden: list):
        if self.stack.currentIndex() in hidden:
            self._set_studio_mode(self.sidebar.first_visible_mode())

    def _setup_global_shortcuts(self):
        # Studio Modes 1-8
        QShortcut(QKeySequence("Ctrl+1"), self).activated.connect(lambda: self._set_studio_mode(0))
        QShortcut(QKeySequence("Ctrl+2"), self).activated.connect(lambda: self._set_studio_mode(1))
        QShortcut(QKeySequence("Ctrl+3"), self).activated.connect(lambda: self._set_studio_mode(2))
        QShortcut(QKeySequence("Ctrl+4"), self).activated.connect(lambda: self._set_studio_mode(3))
        QShortcut(QKeySequence("Ctrl+5"), self).activated.connect(lambda: self._set_studio_mode(4))
        QShortcut(QKeySequence("Ctrl+6"), self).activated.connect(lambda: self._set_studio_mode(5))
        QShortcut(QKeySequence("Ctrl+7"), self).activated.connect(lambda: self._set_studio_mode(6))
        QShortcut(QKeySequence("Ctrl+8"), self).activated.connect(lambda: self._set_studio_mode(7))

        # Workflow Actions
        QShortcut(QKeySequence("Ctrl+N"), self).activated.connect(self._new_song)
        QShortcut(QKeySequence("Ctrl+S"), self).activated.connect(self._save_project)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(self._save_project_as)
        QShortcut(QKeySequence("Ctrl+O"), self).activated.connect(self._open_file)
        QShortcut(QKeySequence("Ctrl+E"), self).activated.connect(self._show_export_menu)
        QShortcut(QKeySequence("Ctrl+H"), self).activated.connect(self._open_history)
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self._open_settings)
        QShortcut(QKeySequence("Ctrl+T"), self).activated.connect(self._toggle_theme)
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(self._toggle_focus_mode)
        QShortcut(QKeySequence("Ctrl+U"), self).activated.connect(self._open_suno_hud)
        QShortcut(QKeySequence("Ctrl+Shift+C"), self).activated.connect(self._quick_copy_suno)
        QShortcut(QKeySequence("Ctrl+Shift+D"), self).activated.connect(self._open_suno_link_downloader)
        QShortcut(QKeySequence("F11"), self).activated.connect(self._toggle_fullscreen)
        QShortcut(QKeySequence("Esc"), self).activated.connect(self._on_escape_pressed)

    def _show_export_menu(self):
        if hasattr(self, "export_menu") and hasattr(self, "btn_export"):
            self.export_menu.popup(self.btn_export.mapToGlobal(self.btn_export.rect().bottomLeft()))

    def _toggle_fullscreen(self):
        if self.stack.currentIndex() == 5 and hasattr(self, "suno_browser_view"):
            self.suno_browser_view._toggle_fullscreen_view()
            return
        if self.stack.currentIndex() == 7 and hasattr(self, "distro_view"):
            self.distro_view._toggle_fullscreen_view()
            return

        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _on_suno_fullscreen_toggled(self, is_fs: bool):
        if is_fs:
            if hasattr(self, "header_frame"):
                self.header_frame.hide()
            if hasattr(self, "sidebar"):
                self.sidebar.hide()
            if hasattr(self, "status_bar"):
                self.status_bar.hide()
            if not self.isFullScreen():
                self.showFullScreen()
        else:
            if hasattr(self, "header_frame"):
                self.header_frame.show()
            if hasattr(self, "sidebar"):
                self.sidebar.show()
            if hasattr(self, "status_bar"):
                self.status_bar.show()
            if self.isFullScreen():
                self.showNormal()

    def _on_escape_pressed(self):
        if hasattr(self, "suno_browser_view") and getattr(self.suno_browser_view, "_is_fullscreen_active", False):
            self.suno_browser_view._exit_fullscreen_view()
        elif hasattr(self, "distro_view") and getattr(self.distro_view, "_is_fullscreen_active", False):
            self.distro_view._exit_fullscreen_view()
        elif self.isFullScreen():
            self._toggle_fullscreen()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if hasattr(self, "suno_browser_view") and getattr(self.suno_browser_view, "_is_fullscreen_active", False):
                self.suno_browser_view._exit_fullscreen_view()
                event.accept()
                return
            elif hasattr(self, "distro_view") and getattr(self.distro_view, "_is_fullscreen_active", False):
                self.distro_view._exit_fullscreen_view()
                event.accept()
                return
            elif self.isFullScreen():
                self._toggle_fullscreen()
                event.accept()
                return
        super().keyPressEvent(event)

    def _apply_all_themes(self, theme_or_dark=None):
        if isinstance(theme_or_dark, str):
            theme_key = theme_or_dark
        elif isinstance(theme_or_dark, bool):
            theme_key = "obsidian" if theme_or_dark else "canvas_light"
        else:
            theme_key = getattr(self, "current_theme", "obsidian")

        t_data = get_theme(theme_key)
        self.current_theme = t_data["id"]
        is_dark = t_data["is_dark"]
        self.is_dark_theme = is_dark

        app = QApplication.instance()
        den = getattr(self, "ui_density", "comfortable")
        if app and getattr(self, "_applied_app_qss_theme", None) != (self.current_theme, den):
            app.setStyleSheet(get_theme_qss(self.current_theme, density=den))
            self._applied_app_qss_theme = (self.current_theme, den)

        self._apply_header_theme(theme_key)
        for attr in (
            "generator_panel",
            "editor_panel",
            "tools_panel",
            "visual_studio",
            "wizard_view",
            "batch_view",
            "clone_view",
            "suno_browser_view",
            "master_view",
            "distro_view",
            "suno_hud",
        ):
            view = getattr(self, attr, None)
            if view is not None and hasattr(view, "apply_theme"):
                if getattr(view, "_last_applied_theme_key", None) != self.current_theme:
                    view.apply_theme(theme_key)
                    view._last_applied_theme_key = self.current_theme

    def _connect_panels(self):
        # Master Studio Transport Bar removed: each tab has its own dedicated controls

        # Easy Songwriting Wizard signals
        self.wizard_view.generate_requested.connect(self._start_generation)
        self.wizard_view.open_editor_requested.connect(lambda: self._set_studio_mode(3))
        self.wizard_view.open_batch_requested.connect(self._send_wizard_to_batch)
        self.wizard_view.export_bundle_requested.connect(self._export_bundle)
        self.wizard_view.btn_w_metro.clicked.connect(self.editor_panel._toggle_metronome)
        self.wizard_view.btn_w_record.clicked.connect(self._on_wizard_toggle_recording)
        self.wizard_view.btn_w_play_rec.clicked.connect(self.tools_panel._play_scratch_take)

        # Visual Studio signals
        self.visual_studio.generate_requested.connect(self._start_generation_from_visual)
        self.visual_studio.demo_requested.connect(self._load_demo_from_visual)
        self.visual_studio.open_editor_requested.connect(self._transfer_to_editor)
        self.visual_studio.open_batch_requested.connect(self._send_visual_to_batch)
        self.visual_studio.export_bundle_requested.connect(self._export_bundle)

        # Batch Multi-Song Studio Pro signals
        self.batch_view.open_editor_requested.connect(self._load_song_from_batch)
        self.batch_view.open_visual_requested.connect(self._load_song_into_visual_arranger)
        if hasattr(self.batch_view, "suno_hud_requested"):
            self.batch_view.suno_hud_requested.connect(self._open_suno_hud)
        if hasattr(self.batch_view, "send_to_distro_requested"):
            self.batch_view.send_to_distro_requested.connect(self._send_batch_payload_to_distro)
        if hasattr(self.batch_view, "send_to_suno_browser_requested"):
            self.batch_view.send_to_suno_browser_requested.connect(self._send_batch_track_to_suno_browser)

        # Editor Panel signals
        self.editor_panel.visual_arranger_requested.connect(lambda: self._set_studio_mode(1))
        self.editor_panel.transpose_requested.connect(self._on_transpose_chords)
        self.editor_panel.rhyme_search_requested.connect(self._search_rhyme_from_editor)
        self.editor_panel.clone_song_requested.connect(self._open_song_cloner)
        self.editor_panel.download_suno_requested.connect(self._open_suno_link_downloader)

        # Generator Panel triggers
        self.generator_panel.generate_requested.connect(self._start_generation)
        self.generator_panel.demo_requested.connect(self._load_demo)
        self.generator_panel.load_skeleton_requested.connect(self._on_skeleton_loaded)

        # Editor Panel triggers
        self.editor_panel.rewrite_requested.connect(self._start_rewrite)

        # Tools Panel triggers
        self.tools_panel.rhyme_requested.connect(self._start_rhyme_search)
        self.tools_panel.suno_prompt_requested.connect(self._start_suno_prompt)
        self.tools_panel.transpose_requested.connect(self._on_transpose_chords)
        self.tools_panel.insert_text_requested.connect(self.editor_panel.insert_text_at_cursor)

    def _update_window_title(self):
        base = "SMG Suno AI Lyric Writer — Global Music Studio"
        if self.current_project_path:
            self.setWindowTitle(f"{Path(self.current_project_path).name} — {base}")
        else:
            self.setWindowTitle(base)

    def _sync_style_and_production_state(
        self,
        style_prompt: str = "",
        bpm=None,
        key: str = "",
        genre: str = "",
        negative_prompt: str = "",
    ):
        """Keep Editor BPM, ToolsPanel Suno Style Prompt, Generator Genre, and Visual Arranger in sync."""
        if bpm is not None:
            bpm_val = ProjectManager.parse_bpm(bpm, default=120)
            if hasattr(self, "editor_panel") and hasattr(self.editor_panel, "metro_bpm_spin"):
                self.editor_panel.metro_bpm_spin.setValue(bpm_val)
            if hasattr(self, "visual_studio"):
                self.visual_studio.current_bpm = f"{bpm_val} BPM"
                if hasattr(self.visual_studio, "lbl_bpm_display"):
                    self.visual_studio.lbl_bpm_display.setText(f"{bpm_val} BPM")

        if key and hasattr(self, "visual_studio"):
            self.visual_studio.current_key = key
            if hasattr(self.visual_studio, "lbl_key_display"):
                self.visual_studio.lbl_key_display.setText(key)

        if genre:
            if hasattr(self, "generator_panel") and hasattr(self.generator_panel, "genre_combo"):
                idx = self.generator_panel.genre_combo.findText(genre)
                if idx >= 0:
                    self.generator_panel.genre_combo.setCurrentIndex(idx)
            if hasattr(self, "visual_studio"):
                self.visual_studio.current_genre = genre

        if style_prompt:
            if hasattr(self, "tools_panel"):
                self.tools_panel.set_suno_results(style_prompt)
            if hasattr(self, "visual_studio") and hasattr(self.visual_studio, "txt_suno_prompt"):
                self.visual_studio.txt_suno_prompt.setPlainText(style_prompt)

        if negative_prompt and hasattr(self, "visual_studio") and hasattr(self.visual_studio, "txt_negative"):
            self.visual_studio.txt_negative.setText(negative_prompt)

    def _load_song_from_batch(self, song_data: dict):
        title = song_data.get("title", "Untitled Track")
        lyrics = song_data.get("lyrics", "")
        style = song_data.get("style_prompt", "")
        bpm_str = song_data.get("bpm", "120 BPM")
        key = song_data.get("key", "C")
        genre = song_data.get("genre", "")

        self.editor_panel.set_title(title)
        self.editor_panel.set_lyrics(lyrics)
        self._sync_style_and_production_state(
            style_prompt=style,
            bpm=bpm_str,
            key=key,
            genre=genre,
        )

        self._set_studio_mode(3) # Switch to Lyric Editor
        self.status_bar.showMessage(f"Loaded '{title}' (Lyrics + Style Prompt + {bpm_str}) into Lyric Editor Workbench", 4000)

    def _on_wizard_toggle_recording(self):
        self.tools_panel._toggle_mic_recording()
        if self.tools_panel.melody_recorder.is_recording:
            self.wizard_view.btn_w_record.setText("⏹ Stop Recording")
            self.wizard_view.btn_w_record.setStyleSheet("background-color: #dc2626; color: #ffffff; font-weight: 700; border-radius: 6px; padding: 10px;")
            self.wizard_view.lbl_w_rec_status.setText("Recording from microphone... Sing or hum your melody take")
            self.wizard_view.btn_w_play_rec.setEnabled(False)
        else:
            self.wizard_view.btn_w_record.setText("🔴 Record Scratch Melody (Mic)")
            self.wizard_view.btn_w_record.setStyleSheet("background-color: #fee2e2; color: #dc2626; font-weight: 700; border: 1px solid #fca5a5; border-radius: 6px; padding: 10px;")
            self.wizard_view.lbl_w_rec_status.setText("Voice take saved successfully!")
            self.wizard_view.btn_w_play_rec.setEnabled(True)

    def _on_transpose_chords(self, semitones: int):
        from app.chord_engine import ChordEngine
        lyrics = self.editor_panel.get_lyrics()
        if lyrics:
            transposed = ChordEngine.transpose_lyrics_with_chords(lyrics, semitones)
            self.editor_panel.set_lyrics(transposed)
            dir_str = f"+{semitones}" if semitones > 0 else f"{semitones}"
            self.status_bar.showMessage(f"Transposed chords in lyrics by {dir_str} semitone(s)", 3000)
        self.visual_studio._transpose_chords(semitones)

    def _transfer_to_editor(self, params: dict):
        self._set_studio_mode(3)
        # Update generator panel inputs to match visual studio
        self.generator_panel.custom_notes.setText(params.get("user_notes", ""))
        style_prompt = params.get("style_prompt", "")
        if not style_prompt and hasattr(self.visual_studio, "txt_suno_prompt"):
            style_prompt = self.visual_studio.txt_suno_prompt.toPlainText().strip()
        self._sync_style_and_production_state(
            style_prompt=style_prompt,
            bpm=params.get("bpm"),
            key=params.get("key", ""),
            genre=params.get("genre", ""),
            negative_prompt=params.get("negative_prompt", ""),
        )
        if "theme" in params and params["theme"]:
            t_clean = params["theme"][:40]
            self.editor_panel.set_title(t_clean)
        self.status_bar.showMessage("Transferred formula, BPM & Suno Style Prompt to Lyric Editor Workbench", 3500)

    def _load_song_into_visual_arranger(self, song_data: dict):
        title = song_data.get("title", "Untitled Track")
        genre = song_data.get("genre", "Modern Pop")
        bpm_str = song_data.get("bpm", "120 BPM")
        key = song_data.get("key", "C")
        style = song_data.get("style_prompt", "")

        # Sync visual studio properties directly

        # Update Visual Studio properties
        self.visual_studio.current_bpm = f"{bpm_str}"
        self.visual_studio.current_key = key
        self.visual_studio.current_genre = genre
        if hasattr(self.visual_studio, "lbl_bpm_display"):
            self.visual_studio.lbl_bpm_display.setText(f"{bpm_str}")
        if hasattr(self.visual_studio, "lbl_key_display"):
            self.visual_studio.lbl_key_display.setText(f"{key}")
        if hasattr(self.visual_studio, "txt_suno_prompt"):
            self.visual_studio.txt_suno_prompt.setPlainText(style)
        self.visual_studio._update_formula_card()

        # Switch to Visual Studio tab (index 1)
        self._set_studio_mode(1)
        self.status_bar.showMessage(f"Loaded '{title}' into Visual Arranger (DAW Timeline & Chords)", 3000)

    def _send_visual_to_batch(self, params: dict):
        genre = params.get("genre", "sad song")
        mood = params.get("mood", "emotional")
        theme_txt = f"{genre}, {mood}".strip(", ")
        self.batch_view.txt_theme.setPlainText(theme_txt if theme_txt else "sad song")
        if "user_notes" in params:
            self.batch_view.txt_story_seed.setPlainText(params["user_notes"])
        lang = params.get("language", "Both")
        self.batch_view._set_language("Khmer" if "Khmer" in lang else ("English" if "English" in lang else "Both"))
        self._set_studio_mode(2)
        self.status_bar.showMessage(f"Loaded formula into Batch Studio Pro: '{theme_txt}'", 3000)

    def _send_wizard_to_batch(self, params: dict):
        genre = params.get("genre", "sad song")
        mood = params.get("mood", "emotional")
        theme_txt = f"{genre}, {mood}".strip(", ")
        self.batch_view.txt_theme.setPlainText(theme_txt if theme_txt else "sad song")
        story = params.get("storyline", "") or params.get("theme", "")
        if story:
            self.batch_view.txt_story_seed.setPlainText(story)
        lang = params.get("language", "Both")
        self.batch_view._set_language("Khmer" if "Khmer" in lang else ("English" if "English" in lang else "Both"))
        self._set_studio_mode(2)
        self.status_bar.showMessage(f"Loaded Wizard concept into Batch Studio Pro: '{theme_txt}'", 3000)

    def _start_generation_from_visual(self, params: dict):
        # Switch to editor to see the generated lyrics
        self._set_studio_mode(3)
        p = dict(params or {})
        p.setdefault("source_tab", "Visual")
        self._start_generation(p)

    def _load_demo_from_visual(self, params: dict):
        self._set_studio_mode(3)
        p = dict(params or {})
        p.setdefault("source_tab", "Visual")
        self._load_demo(p)

    def _on_skeleton_loaded(self, skeleton_text: str):
        self.editor_panel.set_lyrics(skeleton_text)
        preset_name = self.generator_panel.preset_combo.currentText()
        if preset_name and not preset_name.startswith("—"):
            import re
            raw_title = preset_name.split("(")[0]
            clean_title = re.sub(r'[^\w\s\-\u1780-\u17FF]', '', raw_title).strip()
            self.editor_panel.set_title(clean_title if clean_title else "Untitled Track")
        self.status_bar.showMessage("Loaded song structure template into editor", 3000)

    def _start_generation(self, params: dict):
        if self.current_worker and self.current_worker.isRunning():
            self.current_worker.wait(1000)

        p = dict(params or {})
        if "source_tab" not in p:
            idx = self.stack.currentIndex() if hasattr(self, "stack") else 3
            p["source_tab"] = "Wizard" if idx == 0 else ("Visual" if idx == 1 else "Editor")
        self._last_gen_source_tab = p["source_tab"]

        # Sync any style_prompt / bpm provided by Wizard or Visual Studio into studio state
        if p.get("style_prompt") or p.get("bpm"):
            self._sync_style_and_production_state(
                style_prompt=p.get("style_prompt", ""),
                bpm=p.get("bpm"),
                key=p.get("key", ""),
                genre=p.get("genre", ""),
            )

        self.generator_panel.set_loading(True)
        self.status_bar.showMessage(f"Composing {p.get('genre')} lyrics with Gemini...")

        self.current_worker = GenerateLyricWorker(p)
        self.current_worker.finished.connect(self._on_generation_finished)
        self.current_worker.error.connect(self._on_worker_error)
        self.current_worker.status_update.connect(lambda msg: self.status_bar.showMessage(msg))
        self.current_worker.start()

    def _load_demo(self, params: dict):
        if self.current_worker and self.current_worker.isRunning():
            self.current_worker.wait(1000)

        self.generator_panel.set_loading(True)
        fake_params = params.copy()
        fake_params["demo_only"] = True
        self.current_worker = GenerateLyricWorker(fake_params)
        self.current_worker.finished.connect(self._on_generation_finished)
        self.current_worker.error.connect(self._on_worker_error)
        self.current_worker.start()

    def _on_generation_finished(self, title: str, lyrics: str):
        self.generator_panel.set_loading(False)
        params = self.generator_panel.get_generation_parameters()
        # Auto-Humanize & Anti-Cliché Gate before entering Editor
        try:
            from app.humanizer_engine import HumanizerEngine
            lyrics = HumanizerEngine.humanize_lyrics_locally(lyrics, language=params.get("language", "English"))
        except Exception:
            pass
        self.editor_panel.set_title(title)
        self.editor_panel.set_lyrics(lyrics)
        self.wizard_view.set_generated_lyrics(title, lyrics)
        self.status_bar.showMessage(f"Lyrics generated & Auto-Humanized: '{title}'", 5000)

        # Persist active session + deduplicated history + Global Song Vault across all tabs
        src_tab = getattr(self, "_last_gen_source_tab", "Studio")
        config_manager.set("last_title", title)
        config_manager.set("last_lyrics", lyrics)
        try:
            from app.anti_cliche_engine import BatchMemoryVault
            BatchMemoryVault.record_single_song(
                title=title,
                lyrics=lyrics,
                genre=params.get("genre", "Pop"),
                bpm=str(params.get("bpm", "")),
                source_tab=src_tab,
            )
            if hasattr(self, "batch_view"):
                if title:
                    self.batch_view.session_memory_titles.add(title)
                self.batch_view._update_memory_ui()
        except Exception:
            pass

        history_entry = {
            "title": title,
            "lyrics": lyrics,
            "genre": params.get("genre", "Pop"),
            "region": params.get("region", "Global"),
            "language": params.get("language", "English"),
            "source_tab": src_tab,
        }
        config_manager.add_history(history_entry)

    def _start_rewrite(self, selected_text: str, instruction: str):
        params = self.generator_panel.get_generation_parameters()
        genre = params.get("genre", "Pop")
        self.status_bar.showMessage(f"Refining selection: {instruction}...")

        self.rewrite_worker = RewriteWorker(selected_text, instruction, genre)
        self.rewrite_worker.finished.connect(self._on_rewrite_finished)
        self.rewrite_worker.error.connect(self._on_worker_error)
        self.rewrite_worker.start()

    def _on_rewrite_finished(self, rewritten_text: str):
        self.editor_panel.replace_selection(rewritten_text)
        self.status_bar.showMessage("Selection successfully updated with Gemini!", 4000)

    def _search_rhyme_from_editor(self, word: str):
        if hasattr(self, "tools_panel"):
            self.tools_panel.tabs.setCurrentIndex(0)
            self.tools_panel.rhyme_input.setText(word)
        self._start_rhyme_search(word)

    def _start_rhyme_search(self, word: str):
        params = self.generator_panel.get_generation_parameters()
        genre = params.get("genre", "Pop")
        self.rhyme_worker = RhymeWorker(word, genre)
        self.rhyme_worker.finished.connect(lambda res: self.tools_panel.set_rhyme_results(res))
        self.rhyme_worker.error.connect(self._on_worker_error)
        self.rhyme_worker.start()

    def _start_suno_prompt(self):
        params = self.generator_panel.get_generation_parameters()
        lyrics = self.editor_panel.get_lyrics()
        self.tools_panel.set_suno_results("Generating Suno & Udio prompts with Gemini...")

        self.suno_worker = SunoPromptWorker(
            genre=params.get("genre", "Pop"),
            region=params.get("region", "Global"),
            mood=params.get("mood", "Euphoric"),
            lyrics_sample=lyrics
        )
        self.suno_worker.finished.connect(lambda res: self.tools_panel.set_suno_results(res))
        self.suno_worker.error.connect(self._on_worker_error)
        self.suno_worker.start()

    def _on_worker_error(self, err_msg: str):
        self.generator_panel.set_loading(False)
        if hasattr(self, "wizard_view") and hasattr(self.wizard_view, "btn_wizard_generate"):
            self.wizard_view.btn_wizard_generate.setEnabled(True)
            self.wizard_view.btn_wizard_generate.setText("⚡ Generate Full Lyrics")
        self.status_bar.showMessage(f"Notice: {err_msg}", 6000)

    def _new_song(self):
        # If in Batch Multi-Song Studio Pro mode (tab index 2), delegate to Batch New Project
        if hasattr(self, "stack") and self.stack.currentIndex() == 2 and hasattr(self, "batch_view"):
            self.batch_view.new_batch_project()
            return

        cur_text = self.editor_panel.get_lyrics().strip()
        if cur_text:
            reply = QMessageBox.question(
                self, "New Song", "Start a new lyric sheet? Any unsaved edits will be cleared.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.current_project_path = None
        self._update_window_title()
        self.editor_panel.set_title("Untitled Song")
        self.editor_panel.set_takes_state({"Take 1 (Main)": ""}, "Take 1 (Main)")
        if hasattr(self, "tools_panel"):
            self.tools_panel.set_suno_results("")
        self.status_bar.showMessage("New lyric session started", 3000)

    def _build_current_project(self) -> SongProject:
        """Snapshot the active studio state across Editor, Generator, Tools, and Visual Arranger."""
        params = self.generator_panel.get_generation_parameters() if hasattr(self, "generator_panel") else {}
        takes, current_take = self.editor_panel.get_takes_state()

        style_prompt = ""
        if hasattr(self, "tools_panel") and hasattr(self.tools_panel, "suno_output"):
            style_prompt = self.tools_panel.suno_output.toPlainText().strip()
        if not style_prompt and hasattr(self, "visual_studio") and hasattr(self.visual_studio, "txt_suno_prompt"):
            style_prompt = self.visual_studio.txt_suno_prompt.toPlainText().strip()
        lyrics_now = self.editor_panel.get_lyrics()
        if not style_prompt and lyrics_now:
            import re as _re_st
            m_st = _re_st.search(r"^\s*\[(?:Style|Style\s*Prompt|Genre|Tags):\s*(.*?)\]\s*$", lyrics_now, _re_st.IGNORECASE | _re_st.MULTILINE)
            if m_st:
                style_prompt = m_st.group(1).strip()
            else:
                m_in = _re_st.search(r"^\s*\[Intro:\s*(.*?)\]\s*$", lyrics_now, _re_st.IGNORECASE | _re_st.MULTILINE)
                if m_in:
                    style_prompt = m_in.group(1).strip()

        negative_prompt = ""
        if hasattr(self, "visual_studio") and hasattr(self.visual_studio, "txt_negative"):
            negative_prompt = self.visual_studio.txt_negative.text().strip()

        bpm = 120
        if hasattr(self, "editor_panel") and hasattr(self.editor_panel, "metro_bpm_spin"):
            bpm = self.editor_panel.metro_bpm_spin.value()

        key = getattr(self.visual_studio, "current_key", "C") if hasattr(self, "visual_studio") else "C"
        prog = self.tools_panel.prog_combo.currentText() if hasattr(self, "tools_panel") and hasattr(self.tools_panel, "prog_combo") else ""

        return SongProject(
            title=self.editor_panel.get_title(),
            lyrics=self.editor_panel.get_lyrics(),
            style_prompt=style_prompt,
            negative_prompt=negative_prompt,
            bpm=bpm,
            key=key,
            genre=params.get("genre", "Pop & Synthpop"),
            mood=params.get("mood", "Euphoric"),
            language=params.get("language", "English"),
            chord_progression=prog,
            takes=takes,
            current_take=current_take,
        )

    def _apply_project(self, project: SongProject):
        """Restore a SongProject across all studio panels."""
        self.editor_panel.set_title(project.title)
        if project.takes:
            self.editor_panel.set_takes_state(project.takes, project.current_take)
        else:
            self.editor_panel.set_lyrics(project.lyrics)

        self._sync_style_and_production_state(
            style_prompt=project.style_prompt,
            bpm=project.bpm,
            key=project.key,
            genre=project.genre,
            negative_prompt=project.negative_prompt,
        )

        if project.chord_progression and hasattr(self, "tools_panel") and hasattr(self.tools_panel, "prog_combo"):
            idx = self.tools_panel.prog_combo.findText(project.chord_progression)
            if idx >= 0:
                self.tools_panel.prog_combo.setCurrentIndex(idx)

    def _save_project(self):
        """Save current studio project (.smgsong). Prompts for path on first save."""
        if not self.current_project_path:
            self._save_project_as()
            return
        try:
            proj = self._build_current_project()
            saved = ProjectManager.save_project(self.current_project_path, proj)
            self.current_project_path = str(saved)
            self._update_window_title()
            self.status_bar.showMessage(f"💾 Project saved: {saved.name}", 4000)
        except Exception as e:
            QMessageBox.critical(self, "Save Project Error", f"Failed to save project:\n{e}")

    def _save_project_as(self):
        """Save current studio project to a chosen .smgsong path."""
        title = self.editor_panel.get_title()
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip() or "Untitled_Song"
        default_path = self.current_project_path or f"{safe_title}.smgsong"
        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Save Studio Project",
            default_path,
            "SMG Studio Project (*.smgsong);;JSON Project (*.json)"
        )
        if not filepath:
            return
        try:
            proj = self._build_current_project()
            saved = ProjectManager.save_project(filepath, proj)
            self.current_project_path = str(saved)
            self._update_window_title()
            self.status_bar.showMessage(f"💾 Studio project saved: {saved.name}", 4500)
        except Exception as e:
            QMessageBox.critical(self, "Save Project Error", f"Failed to save project:\n{e}")

    def _open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Studio Project or Lyrics",
            "",
            "Studio & Lyric Files (*.smgsong *.json *.txt *.lrc *.cho);;SMG Studio Project (*.smgsong);;All Files (*.*)"
        )
        if not path:
            return

        p = Path(path)
        try:
            project = ProjectManager.load_project(str(p))
            self._apply_project(project)
            self.current_project_path = str(p) if p.suffix.lower() == ".smgsong" else None
            self._update_window_title()
            self._set_studio_mode(3) # Switch to Lyric Editor
            self.status_bar.showMessage(f"📂 Loaded studio project: {project.title} ({p.name})", 4500)
        except Exception as e:
            QMessageBox.critical(self, "Error Loading File", str(e))

    def _open_lyric_sync(self):
        """Synced lyrics: editor lyrics timed to the Master's current track (or any chosen audio)."""
        from app.ui.lyric_sync_dialog import LyricSyncDialog

        lyrics = self.editor_panel.get_lyrics()
        title = self.editor_panel.get_title()
        audio = ""
        mv = getattr(self, "master_view", None)
        if mv is not None and 0 <= mv.current_track_idx < len(mv.tracks):
            tr = mv.tracks[mv.current_track_idx]
            for cand in (tr.get("master_path"), tr.get("path")):
                if cand and Path(str(cand)).is_file():
                    audio = str(cand)
                    break
            if not lyrics.strip():
                lyrics = str(tr.get("lyrics") or "")
        LyricSyncDialog(self, audio_path=audio, lyrics=lyrics, title=title).show()

    def _export(self, fmt: str):
        title = self.editor_panel.get_title()
        lyrics = self.editor_panel.get_lyrics()
        if not lyrics.strip():
            QMessageBox.warning(self, "Export", "There are no lyrics to export yet. Generate or write lyrics first.")
            return

        metadata = self.generator_panel.get_generation_parameters()
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip()

        ext_map = {
            "srt": ("Video Subtitles (*.srt)", f"{safe_title}.srt"),
            "lrc": ("Karaoke Timed Lyrics (*.lrc)", f"{safe_title}.lrc"),
            "vocal": ("Singer Vocal Sheet (*.txt)", f"{safe_title}_vocals.txt"),
            "chordpro": ("ChordPro Lead Sheet (*.cho)", f"{safe_title}.cho"),
            "txt": ("Complete Lyric Sheet (*.txt)", f"{safe_title}.txt"),
            "pdf": ("Printable PDF Lead Sheet (*.pdf)", f"{safe_title}.pdf"),
            "html": ("Interactive Printable HTML Lead Sheet (*.html)", f"{safe_title}.html"),
            "json": ("Structured JSON (*.json)", f"{safe_title}.json")
        }

        filter_str, default_name = ext_map.get(fmt, ("All Files (*.*)", f"{safe_title}.{fmt}"))
        filepath, _ = QFileDialog.getSaveFileName(self, f"Export as {fmt.upper()}", default_name, filter_str)

        if not filepath:
            return

        try:
            if fmt == "srt":
                Exporter.export_srt(filepath, title, lyrics, metadata.get("bpm", "120"))
            elif fmt == "vocal":
                Exporter.export_clean_vocal_sheet(filepath, title, lyrics)
            elif fmt == "chordpro":
                Exporter.export_chordpro(filepath, title, lyrics, metadata)
            elif fmt == "txt":
                Exporter.export_txt(filepath, title, lyrics, metadata)
            elif fmt == "lrc":
                Exporter.export_lrc(filepath, title, lyrics, metadata.get("bpm", "120"))
            elif fmt == "pdf":
                Exporter.export_pdf(filepath, title, lyrics, metadata)
            elif fmt == "html":
                Exporter.export_html_lead_sheet(filepath, title, lyrics, metadata)
            elif fmt == "json":
                Exporter.export_json(filepath, title, lyrics, metadata)

            self.status_bar.showMessage(f"Successfully exported to {filepath}", 5000)
            QMessageBox.information(self, "Export Successful", f"Song successfully exported to:\n{filepath}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export: {e}")

    def _export_bundle(self):
        from app.production_packager import ProductionPackager
        from app.chord_engine import CHORD_PROGRESSIONS

        title = self.editor_panel.get_title()
        lyrics = self.editor_panel.get_lyrics()
        if not lyrics.strip():
            QMessageBox.warning(self, "No Lyrics", "Please generate or write some lyrics before exporting.")
            return

        metadata = self.generator_panel.get_generation_parameters()
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip() or "Suno_Project"
        filepath, _ = QFileDialog.getSaveFileName(self, "Export Suno & Udio Production Bundle", f"{safe_title}_Suno_Bundle.zip", "ZIP Archive (*.zip)")

        if not filepath:
            return

        suno_prompt = self.visual_studio.txt_suno_prompt.toPlainText().strip()
        if not suno_prompt and hasattr(self, "tools_panel") and hasattr(self.tools_panel, "suno_output"):
            suno_prompt = self.tools_panel.suno_output.toPlainText().strip()
        if not suno_prompt:
            suno_prompt = f"{metadata.get('genre', 'Pop')}, {metadata.get('mood', 'Uplifting')}, {metadata.get('bpm', '120 BPM')}"
        negative_prompt = self.visual_studio.txt_negative.text().strip()

        prog_name = self.tools_panel.prog_combo.currentText()
        chords = CHORD_PROGRESSIONS.get(prog_name, {}).get("chords_in_c", ["C", "G", "Am", "F"])

        try:
            ProductionPackager.create_production_bundle(
                output_zip_path=filepath,
                title=title,
                lyrics=lyrics,
                suno_style_prompt=suno_prompt,
                negative_prompt=negative_prompt,
                chord_progression_name=prog_name,
                chords=chords,
                metadata=metadata
            )
            self.status_bar.showMessage(f"Production bundle exported: {filepath}", 5000)
            QMessageBox.information(
                self,
                "Bundle Exported Successfully",
                f"Suno & Udio Production Bundle created successfully!\n\nSaved to:\n{filepath}\n\nAssets in ZIP:\n1. Suno Style Prompt Card (.txt)\n2. Lyrics with Audio Tags (.txt)\n3. DAW MIDI Chords (.mid for FL Studio/Ableton)\n4. Printable HTML Lead Sheet (.html)\n5. Project Metadata (.json)\n6. Vocal Topline Melody Guide (.mid with Lyrics)\n7. MusicXML Sheet Music (.musicxml)\n8. High-Res Album Cover Artwork (.png)"
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to create bundle: {e}")

    def _export_topline_midi(self):
        title = self.editor_panel.get_title()
        lyrics = self.editor_panel.get_lyrics()
        if not lyrics.strip():
            QMessageBox.warning(self, "No Lyrics", "Please generate or write some lyrics first.")
            return
        from app.vocal_melody_generator import VocalToplineGenerator
        bpm = 120
        try:
            bpm = self.editor_panel.metro_bpm_spin.value()
        except Exception:
            pass
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip() or "Track"
        filepath, _ = QFileDialog.getSaveFileName(self, "Export Vocal Topline MIDI", f"{safe_title}_Vocal_Topline.mid", "MIDI Files (*.mid)")
        if filepath:
            try:
                events = VocalToplineGenerator.generate_melody_events(lyrics, key="C", scale="Major", bpm=bpm)
                VocalToplineGenerator.export_midi(events, filepath, bpm=bpm, title=title)
                QMessageBox.information(self, "MIDI Exported", f"Successfully exported Type 1 MIDI with lyric events to:\n{filepath}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export MIDI: {e}")

    def _export_musicxml(self):
        title = self.editor_panel.get_title()
        lyrics = self.editor_panel.get_lyrics()
        if not lyrics.strip():
            QMessageBox.warning(self, "No Lyrics", "Please generate or write some lyrics first.")
            return
        from app.vocal_melody_generator import VocalToplineGenerator
        bpm = 120
        try:
            bpm = self.editor_panel.metro_bpm_spin.value()
        except Exception:
            pass
        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip() or "Track"
        filepath, _ = QFileDialog.getSaveFileName(self, "Export MusicXML Sheet Music", f"{safe_title}_Sheet_Music.musicxml", "MusicXML Files (*.musicxml *.xml)")
        if filepath:
            try:
                events = VocalToplineGenerator.generate_melody_events(lyrics, key="C", scale="Major", bpm=bpm)
                VocalToplineGenerator.export_musicxml(events, filepath, title=title, bpm=bpm)
                QMessageBox.information(self, "MusicXML Exported", f"Successfully exported sheet music to:\n{filepath}\n\nOpen in MuseScore, Sibelius, or Dorico.")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export MusicXML: {e}")

    def _export_album_cover(self):
        title = self.editor_panel.get_title()
        artist = "SMG Studio"
        tracks = []
        if hasattr(self, "distro_view"):
            try:
                if hasattr(self.distro_view, "txt_artist") and self.distro_view.txt_artist.text().strip():
                    artist = self.distro_view.txt_artist.text().strip()
                if getattr(self.distro_view, "tracks", None):
                    tracks = list(self.distro_view.tracks)
            except Exception:
                pass
        if not tracks and hasattr(self, "batch_view"):
            try:
                if getattr(self.batch_view, "all_songs", None):
                    tracks = [{"title": s.get("title", "")} for s in self.batch_view.all_songs if s.get("title")]
            except Exception:
                pass
        first_audio = ""
        for tr in tracks:
            ap = str(tr.get("audio_path") or "")
            if ap and Path(ap).exists():
                first_audio = ap
                break
        from app.ui.cover_art_dialog import CoverArtDialog
        dlg = CoverArtDialog(
            self,
            is_dark=self.is_dark_theme,
            title=title,
            artist=artist,
            lyrics=self.editor_panel.get_lyrics(),
            tracks=tracks,
            audio_path=first_audio,
        )
        dlg.exec()

    def _open_history(self):
        dlg = HistoryDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_item:
            item = dlg.selected_item
            self.editor_panel.set_title(item.get("title", "Untitled"))
            self.editor_panel.set_lyrics(item.get("lyrics", ""))
            self._set_studio_mode(3)
            self.status_bar.showMessage(f"Restored from history: {item.get('title')}", 4000)

    def _open_song_cloner(self):
        lyrics = self.editor_panel.get_lyrics()
        title = self.editor_panel.get_title()
        if hasattr(self, "clone_view"):
            if lyrics and len(lyrics.strip()) > 30:
                self.clone_view.set_reference(lyrics, title)
        self._set_studio_mode(4)
        self.status_bar.showMessage("Switched to Song DNA Cloner Workstation", 2500)

    def _load_cloned_song_into_editor(self, title: str, lyrics: str):
        self.editor_panel.set_title(title)
        self.editor_panel.set_lyrics(lyrics)
        style_prompt = ""
        bpm = None
        if hasattr(self, "clone_view"):
            if hasattr(self.clone_view, "txt_clone_style"):
                style_prompt = self.clone_view.txt_clone_style.text().strip()
            if not style_prompt:
                style_prompt = getattr(self.clone_view, "generated_style", "")
            if hasattr(self.clone_view, "spin_target_bpm"):
                bpm = self.clone_view.spin_target_bpm.value()
        self._sync_style_and_production_state(style_prompt=style_prompt, bpm=bpm)
        self._set_studio_mode(3)
        self.status_bar.showMessage(f"Loaded cloned track (Lyrics + Style Prompt + BPM) into Editor: '{title}'", 4000)

    def _load_cloned_song_into_suno(self, title: str, style: str, lyrics: str):
        self.editor_panel.set_title(title)
        self.editor_panel.set_lyrics(lyrics)
        self._sync_style_and_production_state(style_prompt=style)
        if hasattr(self, "suno_browser_view"):
            self.suno_browser_view.load_tracks([{
                "title": title,
                "style_prompt": style,
                "lyrics": lyrics,
            }])
        self._set_studio_mode(5)
        self.status_bar.showMessage(f"🚀 Sent cloned song '{title}' to Suno Browser Studio!", 4000)

    def _load_cloned_song_into_batch(self, theme: str, style: str):
        if hasattr(self, "batch_view"):
            if hasattr(self.batch_view, "txt_theme"):
                self.batch_view.txt_theme.setPlainText(theme)
            if hasattr(self.batch_view, "txt_story_seed") and style:
                self.batch_view.txt_story_seed.setPlainText(f"Cloned sonic DNA: {style}")
        self._set_studio_mode(2)
        self.status_bar.showMessage(f"⚡ Loaded cloned DNA into Batch Studio Pro: '{theme}'", 4000)

    def _open_suno_hud(self):
        """Launch or refresh the Always-On-Top Floating Suno Quick-Paste Companion HUD."""
        from app.ui.suno_hud_dialog import SunoCompanionHUD

        tracks = []
        start_idx = 0
        on_done_cb = None

        # If currently in Batch Studio Pro (or Suno tab with batch songs), load the full Batch Queue
        if (
            hasattr(self, "stack")
            and self.stack.currentIndex() in (2, 5)
            and hasattr(self, "batch_view")
            and getattr(self.batch_view, "all_songs", None)
            and len(self.batch_view.all_songs) > 0
        ):
            tracks = list(self.batch_view.all_songs)
            # Start at first pending track (or selected track)
            sel = getattr(self.batch_view, "selected_song", None)
            if sel in tracks:
                start_idx = tracks.index(sel)
            else:
                for i, tr in enumerate(tracks):
                    if not tr.get("suno_done") and str(tr.get("status", "")).lower() != "done":
                        start_idx = i
                        break

            def _sync_batch_done(song_dict: dict):
                song_dict["status"] = "Done"
                song_dict["suno_done"] = True
                if hasattr(self.batch_view, "_update_filter_counts"):
                    self.batch_view._update_filter_counts()
                if hasattr(self.batch_view, "_update_suno_queue_hud"):
                    self.batch_view._update_suno_queue_hud()
                if hasattr(self.batch_view, "_autosave_batch_session"):
                    self.batch_view._autosave_batch_session()
                self._update_status_bar()

            on_done_cb = _sync_batch_done
        else:
            # Build single active song snapshot from Editor / Visual / Tools
            proj = self._build_current_project()
            tracks = [{
                "title": proj.title or "Untitled Song",
                "style_prompt": proj.style_prompt or "",
                "lyrics": proj.lyrics or "",
                "negative_prompt": proj.negative_prompt or "",
            }]
            on_done_cb = lambda _tr: self._update_status_bar()

        if getattr(self, "suno_hud", None) is None:
            self.suno_hud = SunoCompanionHUD(
                tracks=tracks,
                start_index=start_idx,
                theme_key=self.current_theme,
                on_track_done=on_done_cb,
                parent=self,
            )
        else:
            self.suno_hud.apply_theme(self.current_theme)
            self.suno_hud.update_tracks(tracks, start_index=start_idx, on_track_done=on_done_cb)

        self.suno_hud.show()
        self.suno_hud.raise_()
        self.suno_hud.activateWindow()
        self.status_bar.showMessage("🚀 Suno Quick-Paste Companion HUD opened (Always-On-Top)", 3500)

    def _sync_tracks_into_suno_browser(self, prefer_batch: bool = True):
        """Snapshot current active project or Batch Queue into Suno Browser Left Dock without clobbering user edits/selection."""
        if not hasattr(self, "suno_browser_view"):
            return

        if hasattr(self.suno_browser_view, "_save_current_track_edits"):
            self.suno_browser_view._save_current_track_edits(persist=True)

        tracks = []
        start_idx = 0
        on_done_cb = None
        on_saved_cb = None

        has_batch_songs = (
            hasattr(self, "batch_view")
            and getattr(self.batch_view, "all_songs", None)
            and len(self.batch_view.all_songs) > 0
        )

        if has_batch_songs and prefer_batch:
            tracks = list(self.batch_view.all_songs)
            sel = getattr(self.batch_view, "selected_song", None)
            prev_sel_id = getattr(self, "_last_suno_batch_sel_id", None)
            cur_sel_id = id(sel) if sel is not None else None
            cur_idx = int(getattr(self.suno_browser_view, "current_index", 0) or 0)
            same_queue = (
                len(getattr(self.suno_browser_view, "tracks", [])) == len(tracks)
                and len(tracks) > 0
            )
            if cur_sel_id is not None and cur_sel_id != prev_sel_id and sel in tracks:
                start_idx = tracks.index(sel)
            elif same_queue and 0 <= cur_idx < len(tracks):
                start_idx = cur_idx
            elif sel in tracks:
                start_idx = tracks.index(sel)
            else:
                for i, tr in enumerate(tracks):
                    if not tr.get("suno_done") and str(tr.get("status", "")).lower() != "done":
                        start_idx = i
                        break
            self._last_suno_batch_sel_id = cur_sel_id

            def _sync_batch_done(song_dict: dict):
                song_dict["status"] = "Done"
                song_dict["suno_done"] = True
                if hasattr(self.batch_view, "_update_filter_counts"):
                    self.batch_view._update_filter_counts()
                if hasattr(self.batch_view, "_update_suno_queue_hud"):
                    self.batch_view._update_suno_queue_hud()
                if hasattr(self.batch_view, "_autosave_batch_session"):
                    self.batch_view._autosave_batch_session()
                self._update_status_bar()

            def _sync_batch_saved():
                if hasattr(self.batch_view, "_autosave_batch_session"):
                    self.batch_view._autosave_batch_session()

            on_done_cb = _sync_batch_done
            on_saved_cb = _sync_batch_saved
        else:
            proj = self._build_current_project()
            has_proj_content = bool((proj.lyrics or "").strip() or (proj.style_prompt or "").strip())
            existing_tracks = list(getattr(self.suno_browser_view, "tracks", []) or [])
            if not has_proj_content and existing_tracks:
                if len(existing_tracks) > 1 or any(
                    str(t.get("lyrics") or "").strip() or str(t.get("style_prompt") or "").strip()
                    for t in existing_tracks
                ):
                    return
            tracks = [{
                "title": proj.title or "Untitled Song",
                "style_prompt": proj.style_prompt or "",
                "lyrics": proj.lyrics or "",
                "negative_prompt": proj.negative_prompt or "",
            }]
            on_done_cb = lambda _tr: self._update_status_bar()

        self.suno_browser_view.set_tracks(
            tracks,
            start_index=start_idx,
            on_track_done=on_done_cb,
            on_tracks_saved=on_saved_cb,
        )

    def _load_downloaded_suno_audio_into_editor(self, audio_path: str):
        """Switch to Lyric Editor Workbench and attach downloaded Suno audio into stem player."""
        p = Path(audio_path)
        if not p.exists():
            self.status_bar.showMessage(f"Audio file not found: {p.name}", 3500)
            return

        self._set_studio_mode(3)  # Switch to Editor workbench
        if hasattr(self, "editor_panel"):
            if hasattr(self.editor_panel, "load_audio_stem"):
                self.editor_panel.load_audio_stem(str(p))
            if hasattr(self.editor_panel, "_switch_tool_deck"):
                self.editor_panel._switch_tool_deck(1)  # Deck 1 is Tempo, Metronome & Audio Stem
            self.status_bar.showMessage(f"🎧 Loaded Suno audio '{p.name}' into Editor Stem Player", 4500)

    def _open_music_video_dialog(self):
        """Launch 1-Click Music Video & 30s TikTok/Reels Visualizer Studio from Export Menu."""
        from app.ui.music_video_dialog import MusicVideoDialog
        proj = self._build_current_project()
        audio_p = ""
        cover_p = ""
        if hasattr(self, "master_view"):
            mp = getattr(self.master_view, "current_master_path", "")
            ip = getattr(self.master_view, "current_input_path", "")
            audio_p = mp if (mp and Path(mp).exists()) else (ip if (ip and Path(ip).exists()) else "")
        if hasattr(self, "distro_view") and getattr(self.distro_view, "cover_image_path", ""):
            cover_p = str(self.distro_view.cover_image_path)
        dlg = MusicVideoDialog(
            parent=self,
            theme_key=self.current_theme,
            audio_path=audio_p,
            cover_path=cover_p,
            title=proj.title or "Untitled Track",
            artist=config_manager.get("suno_account_handle", "") or "SMG Studio",
            lyrics_text=proj.lyrics or "",
        )
        dlg.exec()

    def _open_promo_kit_dialog(self):
        """Launch 1-Click Release Marketing, Spotify Pitch & Split Sheet Dialog."""
        from app.ui.promo_kit_dialog import PromoKitDialog
        proj = self._build_current_project()
        info = {
            "title": proj.title or "Untitled Track",
            "artist": config_manager.get("suno_account_handle", "") or "SMG Studio",
            "genre": proj.genre or "Modern Pop",
            "mood": getattr(proj, "mood", "") or "Emotional & Cinematic",
            "language": proj.language or "English",
            "lyrics": proj.lyrics or "",
            "bpm": str(proj.bpm or "110 BPM"),
            "key": str(proj.key or "Am"),
        }
        dlg = PromoKitDialog(parent=self, theme_key=self.current_theme, track_info=info)
        dlg.exec()

    def _open_suno_link_downloader(self, initial_url: str = ""):
        """Launch the Suno Music Downloader dialog to download by link [Ctrl+Shift+D]."""
        dlg = SunoLinkDownloadDialog(parent=self, theme_key=self.current_theme, initial_url=initial_url)
        dlg.load_into_editor_requested.connect(self._load_downloaded_suno_audio_into_editor)
        if hasattr(dlg, "load_into_master_requested"):
            dlg.load_into_master_requested.connect(self._load_audio_into_mastering_studio)
        if hasattr(dlg, "load_and_auto_master_requested"):
            dlg.load_and_auto_master_requested.connect(self._load_audio_into_mastering_and_auto_run)
        if hasattr(dlg, "send_to_distro_requested"):
            dlg.send_to_distro_requested.connect(self._load_downloaded_suno_into_distro)
        if hasattr(dlg, "open_in_suno_browser_requested"):
            dlg.open_in_suno_browser_requested.connect(self._open_url_in_suno_browser)
        dlg.import_lyrics_requested.connect(self._import_downloaded_suno_lyrics)
        dlg.exec()

    def _open_url_in_suno_browser(self, target_url: str):
        """Open a Suno song URL in Mode 5 signed-in Suno Browser so user can download official MP3/WAV."""
        self._set_studio_mode(5)
        if hasattr(self, "suno_browser_view") and target_url:
            self.suno_browser_view.navigate_to(target_url)
            self.status_bar.showMessage("🌐 Opened song in Suno Browser — click the song's '...' -> Download -> MP3/WAV", 5000)

    def _load_downloaded_suno_into_distro(self, payload: dict):
        """Handoff downloaded Suno Audio + Cover Art + Lyrics directly into Mode 7 Distro Upload Studio."""
        if not hasattr(self, "distro_view") or not isinstance(payload, dict):
            return
        title = str(payload.get("title") or "Suno Track").strip()
        artist = str(payload.get("artist") or "").strip()
        audio_path = str(payload.get("audio_path") or "").strip()
        cover_path = str(payload.get("cover_path") or "").strip()
        lyrics = str(payload.get("lyrics") or "").strip()
        self.distro_view.load_tracks_from_studio(
            [{"title": title, "audio_path": audio_path, "lyrics": lyrics}],
            release_title=title,
            artist_name=artist if (artist and artist.lower() != "suno ai") else "",
            release_mode="single",
        )
        if cover_path and Path(cover_path).exists() and hasattr(self.distro_view, "handle_dropped_files"):
            self.distro_view.handle_dropped_files([cover_path])
        self._set_studio_mode(7)
        self.status_bar.showMessage(f"🚀 Loaded downloaded Suno assets for '{title}' into Distro Upload Tab", 4500)

    def _load_audio_into_mastering_studio(self, audio_path: str):
        """Handoff downloaded audio directly into Pro Mastering Studio & Suno Audio Fixer."""
        p = Path(audio_path)
        if not p.exists():
            return
        if hasattr(self, "master_view"):
            self.master_view.add_track_file(str(p), auto_select=True)
            self._set_studio_mode(6)
            self.status_bar.showMessage(f"🎛️ Loaded '{p.name}' into Pro Mastering Studio & Audio Fixer", 4500)

    def _load_audio_into_mastering_and_auto_run(self, audio_path: str):
        """Loads downloaded audio into Mode 6, applies DK+TC+YT Safe preset, and starts 1-Click Auto-All."""
        p = Path(audio_path)
        if not p.exists() or not hasattr(self, "master_view"):
            return
        self.master_view.add_track_file(str(p), auto_select=True)
        self._set_studio_mode(6)
        if hasattr(self.master_view, "_apply_distrokid_tunecore_youtube_safe_preset"):
            self.master_view._apply_distrokid_tunecore_youtube_safe_preset()
        if hasattr(self.master_view, "chk_auto_feed_distro_tab"):
            self.master_view.chk_auto_feed_distro_tab.setChecked(True)
        QTimer.singleShot(150, self.master_view._start_1click_auto_all)
        self.status_bar.showMessage(
            f"🛡️ Auto-Mastering '{p.name}' with DistroKid + TuneCore + YouTube Opus Safe (-14.0 LUFS / -1.2 dBTP)...",
            6000,
        )

    def _quiet_queue_suno_download_to_master(self, audio_path: str):
        """Silently adds a finished Mode 5 official download into Mode 6 queue without switching tabs."""
        p = Path(audio_path)
        if not p.exists() or not hasattr(self, "master_view"):
            return
        if self.master_view.queue_track_quietly(str(p)):
            self.status_bar.showMessage(f"📥 Auto-queued '{p.name}' into Mode 6 Mastering Queue", 4500)

    def _import_all_suno_downloads_to_master(self):
        """Imports all official Suno downloads into Mode 6 queue and switches to Mode 6."""
        if not hasattr(self, "master_view"):
            return
        added = self.master_view.import_official_suno_downloads()
        self._set_studio_mode(6)
        self.status_bar.showMessage(
            f"📥 Imported {added} official Suno track(s) into Mode 6 Mastering Queue"
            if added > 0
            else "🎛️ Opened Mode 6 Mastering Queue (all official Suno downloads already queued)",
            4500,
        )

    def _on_master_target_distro_changed(self, dist_name: str, mode7_platform: str):
        """Auto-sync Mode 7 DistroKid/TuneCore toggle & YouTube Content ID policy when Mode 6 changes."""
        if not hasattr(self, "distro_view") or not hasattr(self, "master_view"):
            return
        if not (getattr(self.master_view, "chk_auto_feed_distro_tab", None) and self.master_view.chk_auto_feed_distro_tab.isChecked()):
            return
        if mode7_platform in ("DistroKid", "TuneCore") and self.distro_view.current_platform != mode7_platform:
            self.distro_view.set_platform(mode7_platform)
        info = getattr(self.master_view, "_last_distro_autodetect_info", None)
        if info and hasattr(self.distro_view, "apply_autodetected_youtube_policy"):
            self.distro_view.apply_autodetected_youtube_policy(info)

    def _on_master_sent_to_distro(self, tracks: list, artist: str, platform: str):
        """Bridge from Mode 6 Mastering Studio straight into Mode 7 DistroKid & TuneCore Studio."""
        self._on_master_sent_to_distro_configured(tracks, artist, platform, "", False)

    def _on_master_sent_to_distro_configured(
        self, tracks: list, artist: str, platform: str, release_mode: str = "", append: bool = False
    ):
        """Bridge from Mode 6 Mastering Studio straight into Mode 7 DistroKid & TuneCore Studio (Single or Album)."""
        if not hasattr(self, "distro_view") or not tracks:
            return
        if platform:
            self.distro_view.set_platform(platform)
        editor_lyrics = self.editor_panel.get_lyrics() if hasattr(self, "editor_panel") else ""
        if len(tracks) == 1 and editor_lyrics and not tracks[0].get("lyrics") and not append:
            tracks[0]["lyrics"] = editor_lyrics
        composer = str(tracks[0].get("composer", "") or "")
        eff_mode = release_mode if release_mode in ("single", "album") else ("album" if (append or len(tracks) >= 2) else "single")
        rel_title = (
            tracks[0].get("title", "New Single")
            if eff_mode == "single"
            else (f"{artist} — Studio Album" if len(tracks) >= 2 and not append else "")
        )
        self.distro_view.load_tracks_from_studio(
            tracks,
            release_title=rel_title,
            artist_name=artist,
            release_mode=eff_mode,
            append=append,
            composer=composer,
        )
        self._set_studio_mode(7)
        auto_stage = bool(
            hasattr(self, "master_view")
            and getattr(self.master_view, "chk_auto_stage_mode7", None)
            and self.master_view.chk_auto_stage_mode7.isChecked()
        )
        if auto_stage and hasattr(self.distro_view, "_start_build_staged_release_pack_async"):
            QTimer.singleShot(250, self.distro_view._start_build_staged_release_pack_async)
            self.status_bar.showMessage(
                f"📦 Auto-Staging {len(tracks)} track(s) ({eff_mode.title()}) in {self.distro_view.current_platform} Upload Studio...",
                5500,
            )
            return
        verb = "Added" if append else "Sent"
        self.status_bar.showMessage(
            f"🚀 {verb} {len(tracks)} track(s) ({eff_mode.title()}) from Mastering Studio to {self.distro_view.current_platform} Upload Tab",
            4500,
        )

    def _on_master_kept_quietly(self, tracks: list, artist: str, platform: str):
        """Append kept master(s) to Mode 7 Distro Upload Queue without switching away from Mode 6."""
        if not hasattr(self, "distro_view") or not tracks:
            return
        if platform:
            self.distro_view.set_platform(platform)
        editor_lyrics = self.editor_panel.get_lyrics() if hasattr(self, "editor_panel") else ""
        editor_title = (self.editor_panel.get_title() if hasattr(self, "editor_panel") else "").strip().lower()
        for tr in tracks:
            if not tr.get("lyrics") and editor_lyrics:
                t_low = str(tr.get("title", "")).strip().lower()
                if len(tracks) == 1 and (not editor_title or editor_title in t_low or t_low in editor_title):
                    tr["lyrics"] = editor_lyrics
        composer = str(tracks[0].get("composer", "") or "")
        self.distro_view.load_tracks_from_studio(
            tracks,
            release_title=str(tracks[0].get("title", "")),
            artist_name=artist,
            release_mode="album" if len(self.distro_view.tracks) >= 1 and (
                str(self.distro_view.tracks[0].get("audio_path", "")).strip()
            ) else "single",
            append=True,
            composer=composer,
        )
        self.status_bar.showMessage(
            f"📌 Kept '{tracks[0].get('title', 'Track')}' & queued silently to {self.distro_view.current_platform} Upload Queue (Mode 7)",
            4500,
        )

    def _sync_master_into_distro(self):
        """Pull queued tracks from Mode 6 Mastering Studio into Mode 7 Distro Tab."""
        if not hasattr(self, "master_view") or not hasattr(self, "distro_view"):
            return
        mv = self.master_view
        artist = mv.txt_dist_artist.text().strip() if hasattr(mv, "txt_dist_artist") else "SMG Studio Artist"
        composer = mv.txt_dist_composer.text().strip() if hasattr(mv, "txt_dist_composer") else ""
        adv_txt = mv.combo_dist_explicit.currentText() if hasattr(mv, "combo_dist_explicit") else ""
        exp_flag = "Explicit" in adv_txt
        inst_flag = "Instrumental" in adv_txt
        if mv.tracks:
            dist_choice = mv._get_active_target_distributor() if hasattr(mv, "_get_active_target_distributor") else ""
            target_plat = ""
            if "tunecore" in dist_choice.lower() or "believe" in dist_choice.lower():
                target_plat = "TuneCore"
            elif "distrokid" in dist_choice.lower():
                target_plat = "DistroKid"
            else:
                from app.audio_mastering_engine import AudioMasteringEngine
                first_tr = mv.tracks[0]
                rec_d = AudioMasteringEngine.recommend_best_distributor(
                    analysis=first_tr.get("analysis"),
                    file_path=str(first_tr.get("master_path") or first_tr.get("path") or ""),
                    title=str(first_tr.get("title", "") or ""),
                    prefer_youtube_earning=True,
                )
                target_plat = str(rec_d.get("mode7_platform") or "DistroKid")
            if target_plat and self.distro_view.current_platform != target_plat:
                self.distro_view.set_platform(target_plat)
            info = getattr(mv, "_last_distro_autodetect_info", None)
            if hasattr(self.distro_view, "apply_autodetected_youtube_policy"):
                self.distro_view.apply_autodetected_youtube_policy(info)
            from app.distro_packager import find_sibling_cover_art
            payload = []
            for idx, tr in enumerate(mv.tracks):
                best_p = tr.get("master_path") if (tr.get("master_path") and Path(str(tr["master_path"])).exists()) else tr.get("path", "")
                cov_p = str(tr.get("cover_path", "") or "").strip()
                if not cov_p or not Path(cov_p).exists():
                    cov_p = find_sibling_cover_art(best_p) or find_sibling_cover_art(tr.get("path", ""))
                payload.append({
                    "title": tr.get("title", f"Track {idx + 1}"),
                    "audio_path": best_p,
                    "lyrics": self.editor_panel.get_lyrics() if (idx == 0 and len(mv.tracks) == 1) else "",
                    "explicit": exp_flag,
                    "instrumental": inst_flag,
                    "cover_path": cov_p,
                })
            rel_t = payload[0]["title"] if len(payload) == 1 else f"{artist} — Mastered Album"
            self.distro_view.load_tracks_from_studio(
                payload, release_title=rel_t, artist_name=artist, composer=composer
            )
            self.status_bar.showMessage(f"🎛️ Pulled {len(payload)} track(s) from Mastering Queue into Distro Tab", 3500)
        else:
            self._sync_editor_into_distro()

    def _sync_batch_into_distro(self):
        """Pull multi-song album tracklist & lyrics from Mode 2 Batch Studio into Mode 7 Distro Tab."""
        if not hasattr(self, "batch_view") or not hasattr(self, "distro_view"):
            return
        songs = getattr(self.batch_view, "all_songs", []) or []
        if not songs:
            self.status_bar.showMessage("No Batch songs generated yet — pulling active Editor song instead", 3500)
            self._sync_editor_into_distro()
            return
        payload = [
            {
                "title": s.get("title", f"Track {i + 1}"),
                "lyrics": s.get("lyrics", ""),
                "audio_path": s.get("audio_path", ""),
            }
            for i, s in enumerate(songs[:30])
        ]
        genre = songs[0].get("genre", "Pop") if songs else "Pop"
        album_title = f"{songs[0].get('title', 'Midnight')} (Full Album)" if len(payload) >= 2 else payload[0]["title"]
        self.distro_view.load_tracks_from_studio(payload, release_title=album_title, genre=genre)
        self.status_bar.showMessage(f"⚡ Imported {len(payload)} Batch song(s) into Distro Album Tracklist", 4000)

    def _send_batch_payload_to_distro(self, songs: list, album_title: str = ""):
        """Direct 1-Click bridge from Mode 2 Batch Tab into Mode 7 Distro Tab."""
        if not hasattr(self, "distro_view") or not songs:
            return
        payload = [
            {
                "title": s.get("title", f"Track {i + 1}"),
                "lyrics": s.get("lyrics", ""),
                "audio_path": s.get("audio_path", ""),
            }
            for i, s in enumerate(songs[:30])
        ]
        genre = str(songs[0].get("genre") or songs[0].get("style_prompt") or "Pop")
        rel_t = album_title or (f"{songs[0].get('title', 'Studio Album')} (Full Album)" if len(payload) >= 2 else payload[0]["title"])
        self.distro_view.load_tracks_from_studio(payload, release_title=rel_t, genre=genre)
        self._set_studio_mode(7)
        self.status_bar.showMessage(f"💿 Loaded {len(payload)} Batch track(s) directly into Mode 7 Distro Tab!", 4500)

    def _send_batch_track_to_suno_browser(self, songs: list, start_idx: int = 0):
        """Direct 1-Click bridge from Mode 2 Batch Tab into Mode 5 Embedded Suno Browser."""
        if not hasattr(self, "suno_browser_view") or not songs:
            return
        def _mark_done(song_dict: dict):
            song_dict["status"] = "Done"
            song_dict["suno_done"] = True
            if hasattr(self.batch_view, "_update_filter_counts"):
                self.batch_view._update_filter_counts()
            if hasattr(self.batch_view, "_update_queue_hud"):
                self.batch_view._update_queue_hud()
            if hasattr(self.batch_view, "_autosave_batch_session"):
                self.batch_view._autosave_batch_session()
            self._update_status_bar()
        self.suno_browser_view.set_tracks(list(songs), start_index=max(0, min(start_idx, len(songs) - 1)), on_track_done=_mark_done)
        self._set_studio_mode(5)
        tr_name = songs[max(0, min(start_idx, len(songs) - 1))].get("title", "Track")
        self.status_bar.showMessage(f"🌐 Loaded Batch Track '{tr_name}' into Mode 5 Suno Browser!", 4500)

    def _sync_editor_into_distro(self):
        """Pull active song title, stem audio & lyrics from Mode 3 Editor into Mode 7 Distro Tab."""
        if not hasattr(self, "editor_panel") or not hasattr(self, "distro_view"):
            return
        title = self.editor_panel.get_title() or "Midnight Neon Lights"
        lyrics = self.editor_panel.get_lyrics() or ""
        stem_audio = getattr(self.editor_panel, "attached_audio_path", "") or ""
        params = self.generator_panel.get_generation_parameters() if hasattr(self, "generator_panel") else {}
        genre = params.get("genre", "Pop")
        self.distro_view.load_tracks_from_studio(
            [{"title": title, "lyrics": lyrics, "audio_path": stem_audio}],
            release_title=title,
            genre=genre,
        )
        self.status_bar.showMessage(f"✍️ Imported '{title}' from Lyric Editor into Distro Single Release", 3500)

    def _import_downloaded_suno_lyrics(self, title: str, lyrics: str):
        """Load lyrics and title extracted from a downloaded Suno song directly into the Editor."""
        if not lyrics:
            return
        if hasattr(self, "editor_panel"):
            if title and title != "Suno Track":
                self.editor_panel.set_title(title)
            self.editor_panel.set_lyrics(lyrics)
        self._set_studio_mode(3)
        self.status_bar.showMessage(f"📝 Loaded lyrics for '{title}' into Lyric Editor Workbench", 4500)

    def _sync_suno_engine_preference(self):
        """Sync preferred Suno Engine character limit from Settings into Visual Studio & Tools Panel."""
        eng = config_manager.get("suno_engine", "Suno v4 / v3.5 (200 chars)")
        if hasattr(self, "visual_studio") and hasattr(self.visual_studio, "vs_engine_combo"):
            for i in range(self.visual_studio.vs_engine_combo.count()):
                txt = self.visual_studio.vs_engine_combo.itemText(i)
                if ("400" in eng and "400" in txt) or ("350" in eng and "Udio" in eng and "Udio" in txt) or ("350" in eng and "v4.5" in eng and "v4.5" in txt) or ("200" in eng and "200" in txt) or ("120" in eng and "120" in txt):
                    self.visual_studio.vs_engine_combo.setCurrentIndex(i)
                    break
        if hasattr(self, "tools_panel") and hasattr(self.tools_panel, "combo_suno_engine"):
            for i in range(self.tools_panel.combo_suno_engine.count()):
                txt = self.tools_panel.combo_suno_engine.itemText(i)
                if ("120" in eng and "120" in txt) or ("350" in eng and "350" in txt) or ("200" in eng and "200" in txt):
                    self.tools_panel.combo_suno_engine.setCurrentIndex(i)
                    break

    def _open_settings(self):
        dlg = SettingsDialog(self, is_dark=self.is_dark_theme)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved_theme = config_manager.get("theme", "obsidian")
            if saved_theme != self.current_theme:
                self.set_theme(saved_theme)
            cur_model = config_manager.get("gemini_model", "gemini-flash-lite-latest")
            idx = self.header_model_combo.findText(cur_model)
            if idx >= 0:
                self.header_model_combo.setCurrentIndex(idx)
            self._sync_suno_engine_preference()
            if getattr(self, "suno_hud", None):
                self.suno_hud._refresh_account_strip()
            self._update_status_bar()
            self.status_bar.showMessage("Settings & Suno Account Profile saved successfully", 3000)

    def _on_header_model_changed(self, new_model: str):
        config_manager.set("gemini_model", new_model)
        self._update_status_bar()
        self.status_bar.showMessage(f"AI Engine switched to: {new_model}", 3000)

    def _update_status_bar(self):
        gem_count = config_manager.get_key_count()
        oai_count = config_manager.get_openai_key_count() if hasattr(config_manager, "get_openai_key_count") else 0
        cl_count = config_manager.get_claude_key_count() if hasattr(config_manager, "get_claude_key_count") else 0
        model = config_manager.get("gemini_model", "gemini-flash-lite-latest")
        lic_info = license_manager.get_license_info()
        lic_badge = "💎 PRO" if lic_info["is_active"] else "🟡 DEMO"
        if is_claude_model(model) and (cl_count > 0 or oai_count > 0):
            badge = f"Claude Pool: {cl_count} keys" if cl_count > 1 else ("Claude Key Verified" if cl_count > 0 else "Claude via OpenRouter")
            self.status_bar.showMessage(f"[{lic_badge}] 🟢 Hybrid Studio (Claude AI + Local Code) | Engine: {model} | ✓ {badge}")
        elif is_openai_model(model) and oai_count > 0:
            badge = f"OpenAI Pool: {oai_count} keys" if oai_count > 1 else "OpenAI Key Verified"
            self.status_bar.showMessage(f"[{lic_badge}] 🟢 Hybrid Studio (OpenAI GPT + Local Code) | Engine: {model} | ✓ {badge}")
        elif gem_count > 0 and model != "local-code-engine":
            tag = "🟢 Hybrid Studio (Gemini Pro + Local Code)" if "pro" in model else "🟢 Hybrid Studio (Gemini AI + Local Code)"
            badge = f"Pool: {gem_count} keys verified" if gem_count > 1 else "Key Verified"
            if oai_count > 0:
                badge += f" + OpenAI ({oai_count})"
            if cl_count > 0:
                badge += f" + Claude ({cl_count})"
            self.status_bar.showMessage(f"[{lic_badge}] {tag} | Engine: {model} | ✓ {badge}")
        elif oai_count > 0 and model != "local-code-engine":
            badge = f"OpenAI Pool: {oai_count} keys" if oai_count > 1 else "OpenAI Key Verified"
            self.status_bar.showMessage(f"[{lic_badge}] 🟢 Hybrid Studio (OpenAI GPT + Local Code) | Engine: {model} | ✓ {badge}")
        elif cl_count > 0 and model != "local-code-engine":
            badge = f"Claude Pool: {cl_count} keys" if cl_count > 1 else "Claude Key Verified"
            self.status_bar.showMessage(f"[{lic_badge}] 🟢 Hybrid Studio (Claude AI + Local Code) | Engine: {model} | ✓ {badge}")
        else:
            self.status_bar.showMessage(f"[{lic_badge}] 🟢 Built-in Local Code Engine Active (All Functions Working 100% • Optional Gemini / OpenAI / Claude Key in Settings)")

    def _load_last_session(self):
        last_lyrics = config_manager.get("last_lyrics", "")
        last_title = config_manager.get("last_title", "")
        last_bpm = config_manager.get("last_bpm", None)
        last_style = config_manager.get("last_style_prompt", "")
        if not last_lyrics or last_title == "Test Downloaded Song":
            try:
                from app.project_manager import ProjectManager
                draft = ProjectManager.load_autosave_draft()
                if draft and (draft.lyrics or "").strip():
                    last_title = draft.title or last_title
                    last_lyrics = draft.lyrics
            except Exception:
                pass
        if not last_lyrics or last_title == "Test Downloaded Song":
            hist = config_manager.get_history()
            if hist and isinstance(hist[0], dict) and hist[0].get("lyrics"):
                last_title = hist[0].get("title", "Untitled Song")
                last_lyrics = hist[0].get("lyrics", "")
        if not last_lyrics or last_title == "Test Downloaded Song":
            last_title = "Midnight Neon Lights"
            last_lyrics = """[Intro: 120 BPM, Global Radio Pop, Analog Synth & Electric Guitar]
[Am] [F] [C] [G]

[Verse 1: Intimate Lead Vocal, Conversational Storytelling]
[Am] Streetlights flicker on the [F] wet windshield glass
[C] Every mile marker lets the [G] old doubts pass
[Am] Coffee on the dashboard, [F] radio turned low
[C] Chasing down a coastline [G] only we would know

[Pre-Chorus: Rising Drum Build, Tight Rhythmic Lift]
[F] Heart beats faster as the [G] skyline clears
[Am] Trading all the silence for the [C] open years

[Chorus: Anthemic Earworm Hook, Full Layered Harmonies]
[F] Underneath the [C] midnight neon lights
[G] We are turning broken [Am] yesterdays to flights
[F] Hands up through the sunroof, [C] racing with the dawn
[G] Yeah, we keep on burning long after the storm is gone!

[Bridge: Stripped Piano Breakdown -> Full Crescendo]
[Dm] Even if the highway [Am] runs out of road
[F] We carry the spark that [G] nobody owed

[Outro: Fading Synth Arpeggio & Reverb Tail]
[Am] (Long after the storm is [F] gone...) [C] [G]
[End]"""
        if last_lyrics:
            self.editor_panel.set_title(last_title)
            self.editor_panel.set_lyrics(last_lyrics)
        if last_bpm is not None or last_style:
            self._sync_style_and_production_state(style_prompt=last_style, bpm=last_bpm)

        # Apply saved theme ID (preserving all 5 themes across restarts)
        self._apply_all_themes(self.current_theme)
        self._sync_suno_engine_preference()

    def _check_updates_startup(self):
        """Silently queries update manifest in background after boot without interrupting user workflow."""
        try:
            from app.updater import UpdateCheckWorker
            update_url = config_manager.get("update_url", DEFAULT_UPDATE_URL)
            self.update_check_worker = UpdateCheckWorker(
                update_url=update_url,
                current_version=APP_VERSION,
                parent=self
            )
            self.update_check_worker.update_available.connect(self._on_update_detected)
            self.update_check_worker.start()
        except Exception as e:
            print(f"Startup update check error: {e}")

    def _on_update_detected(self, manifest: dict):
        """Notifies user via a glowing Update Ready header pill and friendly status message."""
        self.latest_update_info = manifest
        new_ver = manifest.get("version", "")
        if hasattr(self, "header_btn_update"):
            self.header_btn_update.setText(f"🚀 v{new_ver}")
            self.header_btn_update.setToolTip(f"New update v{new_ver} is ready! Click to inspect details, restart, or install")
            self.header_btn_update.show()
            self.capsule_util.adjustSize()
            self.header_frame.adjustSize()
        # Non-intrusive status bar hint matching user instruction
        self.status_bar.showMessage(
            f"🚀 កំណែថ្មី v{new_ver} បានត្រៀមរួចរាល់! ចុចប៊ូតុង 'Update Ready' ដើម្បី Restart ឬទាញយក installer ថ្មី",
            12000
        )

    def _open_update_dialog(self, manifest: dict = None):
        """Opens the full Studio Update Inspector dialog."""
        info = manifest or self.latest_update_info or {}
        from app.ui.update_dialog import StudioUpdateDialog
        dlg = StudioUpdateDialog(self, manifest=info, theme_key=self.current_theme)
        dlg.exec()

    def _open_license_dialog(self):
        """Opens the License Activation Dialog."""
        from app.ui.activation_dialog import LicenseActivationDialog
        dlg = LicenseActivationDialog(self, theme_key=self.current_theme)
        dlg.exec()
        self._update_license_btn_style()
        self._update_status_bar()

    def _update_license_btn_style(self):
        """Shows the license status on the ⋯ menu entry."""
        if not hasattr(self, "act_license"):
            return
        info = license_manager.get_license_info()
        if info["is_active"]:
            self.act_license.setText(f"💎 Pro License: {info['plan_name']} (Active)…")
            self.header_btn_more.setToolTip("More: History, Theme, Updates, License (Pro active)")
        else:
            self.act_license.setText("🔑 Activate Pro License…")
            self.header_btn_more.setToolTip("More: History, Theme, Updates, License (Free demo mode)")

    def closeEvent(self, event):
        workers_to_stop = [
            self.current_worker,
            getattr(self, "rewrite_worker", None),
            getattr(self, "rhyme_worker", None),
            getattr(self, "suno_worker", None),
            getattr(self, "update_check_worker", None)
        ]
        for worker in workers_to_stop:
            if worker and worker.isRunning():
                worker.quit()
                worker.wait(500)

        config_manager.set("last_lyrics", self.editor_panel.get_lyrics())
        config_manager.set("last_title", self.editor_panel.get_title())
        if hasattr(self.editor_panel, "metro_bpm_spin"):
            config_manager.set("last_bpm", self.editor_panel.metro_bpm_spin.value())
        style_out = ""
        if hasattr(self, "tools_panel") and hasattr(self.tools_panel, "suno_output"):
            style_out = self.tools_panel.suno_output.toPlainText().strip()
        if not style_out and hasattr(self, "visual_studio") and hasattr(self.visual_studio, "txt_suno_prompt"):
            style_out = self.visual_studio.txt_suno_prompt.toPlainText().strip()
        config_manager.set("last_style_prompt", style_out)
        if hasattr(self, "master_view") and hasattr(self.master_view, "save_queue_state"):
            self.master_view.save_queue_state()
        if hasattr(self, "distro_view") and hasattr(self.distro_view, "save_session_state"):
            self.distro_view.save_session_state()
        try:
            from PyQt6.QtCore import QUrl
            if hasattr(self, "master_view"):
                qaw = getattr(self.master_view, "queue_analyze_worker", None)
                if qaw and qaw.isRunning():
                    qaw.stop()
                    qaw.wait(400)
            if hasattr(self, "master_view") and hasattr(self.master_view, "player"):
                self.master_view.player.stop()
                self.master_view.player.setSource(QUrl())
            if hasattr(self, "distro_view") and hasattr(self.distro_view, "hook_player"):
                self.distro_view.hook_player.stop()
                self.distro_view.hook_player.setSource(QUrl())
            if hasattr(self, "suno_browser_view") and hasattr(self.suno_browser_view, "shutdown_browser_sessions"):
                self.suno_browser_view.shutdown_browser_sessions()
            if hasattr(self, "distro_view") and hasattr(self.distro_view, "shutdown_browser_sessions"):
                self.distro_view.shutdown_browser_sessions()
        except Exception:
            pass
        try:
            self._save_autosave_draft_tick()
        except Exception:
            pass
        super().closeEvent(event)

    def _save_autosave_draft_tick(self):
        try:
            from app.project_manager import ProjectManager, SongProject
            lyr = self.editor_panel.get_lyrics().strip() if hasattr(self, "editor_panel") else ""
            ttl = self.editor_panel.get_title().strip() if hasattr(self, "editor_panel") else ""
            if lyr or ttl:
                ProjectManager.save_autosave_draft(SongProject(title=ttl or "Untitled Song", lyrics=lyr))
            self._update_pipeline_status()
        except Exception:
            pass

    def _update_pipeline_status(self):
        if not hasattr(self, "lbl_pipeline_stage"):
            return
        try:
            has_lyr = bool(hasattr(self, "editor_panel") and len(self.editor_panel.get_lyrics().strip()) > 20)
            has_suno = bool(hasattr(self, "suno_browser_view") and getattr(self.suno_browser_view, "last_downloaded_audio_path", ""))
            has_mast = bool(hasattr(self, "master_view") and getattr(self.master_view, "current_master_path", ""))
            has_dist = bool(hasattr(self, "distro_view") and getattr(self.distro_view, "last_stage_dir", ""))
            s1 = "✅" if has_lyr else "○"
            s2 = "✅" if has_suno else "○"
            s3 = "✅" if has_mast else "○"
            s4 = "✅" if has_dist else "○"
            self.lbl_pipeline_stage.setText(f"⚡ 1.Lyrics {s1} → 2.Suno {s2} → 3.Master {s3} → 4.Distro {s4}")
        except Exception:
            pass
