"""
Easy Song Creation Wizard & Step-by-Step Production Roadmap (ទិសដៅនៃការធ្វើបទចម្រៀង).
Professional DAW-grade Songwriting Wizard guiding creators across 5 intuitive steps:
1. Vibe & Concept (8 Studio Genres, Story Seeds & Language)
2. Harmony & Rhythm (Rhythm Groove Engine, Chords & Vocal Persona)
3. AI Lyrics Studio (Gemini AI, Hit Potential Scorer & Humanizer)
4. Vocal Booth & Prompter (Live Teleprompter, Metronome, Groove & Mic Scratchpad)
5. Master Production Hub (Suno 1-Click Copy & Multi-Format Exporters)
"""

import re
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QFrame, QGridLayout,
    QStackedWidget, QSlider, QComboBox, QMessageBox, QGroupBox,
    QApplication, QFileDialog, QMenu, QScrollArea, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QFont, QAction

from app.chord_engine import AudioChordSynthesizer, CHORD_PROGRESSIONS, VOCAL_RANGES
from app.rhythm_engine import RhythmEngine
from app.hit_analyzer import HitAnalyzer
from app.ui.hit_analyzer_dialog import HitAnalyzerDialog
from app.exporter import Exporter
from app.humanizer_engine import HumanizerEngine
from app.ui.styles import get_theme
from app.ui.ui_kit import CardGrid, PlainCombo, button_text, set_icon, set_kind, set_role


class SongCreationWizardView(QWidget):
    BUTTON_ICONS = {
        "btn_w_surprise": "shuffle", "btn_w_roll_hook": "shuffle", "btn_w_play_groove": "play", "btn_w_stop_groove": "stop",
        "btn_w_play_chords": "play", "btn_w_stop_chords": "stop", "btn_wizard_humanize": "refine",
        "btn_w_open_hit_inspector": "search", "btn_w_copy_lyrics": "copy", "btn_w_step3_copy_style": "copy",
        "btn_w_metro": "tempo", "btn_w_play_rec": "play", "btn_copy_style": "copy", "btn_copy_suno_lyrics": "copy",
        "btn_ex_zip": "download", "btn_ex_format": "export", "btn_open_full": "editor", "btn_w_batch": "batch",
    }

    generate_requested = pyqtSignal(dict)
    open_editor_requested = pyqtSignal()
    open_batch_requested = pyqtSignal(dict)
    export_bundle_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_dark = False
        self.current_step = 0

        # State stored across steps (Default: Clean English Radio Pop Workflow)
        self.state_genre = "Global Radio Pop"
        self.state_language = "English"
        self.state_mood = "Uplifting & Inspiring"
        self.state_theme = "Late night drive through neon city lights, chasing second chances"
        self.state_bpm = 120
        self.state_vocal = "Tenor / Modern Pop Vocal"
        self.state_chords = "Billboard Pop Standard (I - V - vi - IV)"
        self.state_structure = "Commercial Radio Hit (Intro-V1-Pre-Chorus-V2-Chorus-Bridge-Chorus)"
        self.state_rhyme = "AABB (Classic Couplets)"
        self.current_title = "Midnight Neon Lights"
        self.current_lyrics = ""

        self._init_ui()
        for combo in self.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        self.input_theme.setCursorPosition(0)

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 14, 18, 14)
        main_layout.setSpacing(12)

        # Title & Subtitle Header
        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        self.main_title = QLabel("Songwriting wizard")
        set_role(self.main_title, "title")
        title_box.addWidget(self.main_title)

        self.sub_title = QLabel("From first idea to Suno and export in five steps")
        set_role(self.sub_title, "hint")
        self.sub_title.setWordWrap(True)
        self.sub_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_box.addWidget(self.sub_title)

        main_layout.addLayout(title_box)

        # 5-Step Visual Stepper Bar (Clickable Pills)
        self.stepper_frame = self._create_stepper_bar()
        main_layout.addWidget(self.stepper_frame)

        def _wrap_wiz_scroll(w: QWidget) -> QScrollArea:
            sa = QScrollArea()
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setWidgetResizable(True)
            sa.setWidget(w)
            return sa

        # Main Wizard Stack (5 Steps — each wrapped cleanly in QScrollArea so all controls fit 720p/660p screens)
        self.step_stack = QStackedWidget()
        self.step_stack.addWidget(_wrap_wiz_scroll(self._create_step1_concept()))
        self.step_stack.addWidget(_wrap_wiz_scroll(self._create_step2_harmony()))
        self.step_stack.addWidget(_wrap_wiz_scroll(self._create_step3_lyrics()))
        self.step_stack.addWidget(_wrap_wiz_scroll(self._create_step4_audition()))
        self.step_stack.addWidget(_wrap_wiz_scroll(self._create_step5_export()))
        main_layout.addWidget(self.step_stack, stretch=1)

        # Bottom Navigation Controls
        self.nav_frame = QFrame()
        set_role(self.nav_frame, "clear")
        nav_layout = QHBoxLayout(self.nav_frame)
        nav_layout.setContentsMargins(0, 8, 0, 0)

        self.btn_prev = QPushButton("Back")
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.setEnabled(False)
        self.btn_prev.clicked.connect(self._go_prev)
        nav_layout.addWidget(self.btn_prev)

        nav_layout.addStretch()

        self.lbl_step_indicator = QLabel("Step 1 of 5 · Style and story")
        set_role(self.lbl_step_indicator, "hint")
        nav_layout.addWidget(self.lbl_step_indicator)

        nav_layout.addStretch()

        self.btn_next = QPushButton("Next step")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_next, "primary")
        self.btn_next.clicked.connect(self._go_next)
        nav_layout.addWidget(self.btn_next)

        main_layout.addWidget(self.nav_frame)

    # --- Stepper Bar Component ---
    def _create_stepper_bar(self) -> QFrame:
        self.stepper_frame = QFrame()
        set_role(self.stepper_frame, "clear")
        layout = QHBoxLayout(self.stepper_frame)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)

        self.step_buttons = []
        steps = [
            "1  Concept",
            "2  Tempo and chords",
            "3  Lyrics",
            "4  Vocal booth",
            "5  Export"
        ]
        for i, text in enumerate(steps):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setChecked(i == 0)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, idx=i: self._jump_to_step(idx))
            set_kind(btn, "ghost")
            layout.addWidget(btn, stretch=1)
            self.step_buttons.append(btn)

        return self.stepper_frame



    def _update_stepper(self):
        for i, btn in enumerate(self.step_buttons):
            btn.setChecked(i == self.current_step)
        # Step 3 has its own main button, "Generate lyrics"
        set_kind(self.btn_next, "soft" if self.current_step == 2 else "primary")

        step_names = [
            "Style and story",
            "Tempo, groove and chords",
            "Write the lyrics",
            "Sing it through",
            "Copy to Suno or export"
        ]
        self.lbl_step_indicator.setText(f"Step {self.current_step + 1} of 5 · {step_names[self.current_step]}")
        self.btn_prev.setEnabled(self.current_step > 0)
        if self.current_step == 4:
            self.btn_next.setText("Open in Editor")
        else:
            self.btn_next.setText("Next step")

    def _jump_to_step(self, step_idx: int):
        self.current_step = step_idx
        self.step_stack.setCurrentIndex(step_idx)
        self._update_stepper()
        if step_idx == 2:
            self._refresh_step3_summary()
        elif step_idx == 3:
            # Sync teleprompter when opening step 4
            self._sync_teleprompter()
        elif step_idx == 4:
            # Sync export summaries when opening step 5
            self._sync_export_step()

    # --- Step 1: Concept, Genre & Mood ---
    def _create_step1_concept(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        self.step1_header = QLabel("Musical style")
        set_role(self.step1_header, "section")
        layout.addWidget(self.step1_header)

        # 8 Rich Genre Cards Grid (4x2) — Clean English-First Order
        grid_genres = CardGrid(300, 2, 8)

        genres = [
            ("Global Radio Pop", "Catchy international earworm Billboard radio pop", "Global Radio Pop"),
            ("80s Synthwave && Retro", "Analog Moog bass, LinnDrum, retro neon synth-pop", "Synthwave Pop"),
            ("Acoustic Folk && Indie", "Warm fingerpicked acoustic guitar & intimate vocal", "Acoustic Indie"),
            ("EDM && Club Festival", "Mainstage festival drop with euphoric synths", "EDM Dance"),
            ("Modern Hip-Hop && Trap", "Melodic 808 sub-bass bounce with crisp trap hi-hats", "Modern Trap"),
            ("Late-Night R&&B Soul", "Lush Rhodes chords, neo-soul groove & silky vocals", "Modern R&B"),
            ("Golden Vintage Ballad", "60s/70s nostalgic orchestral ballad (World / Khmer Classic)", "Khmer pop ballad"),
            ("Festive World Folk Dance", "Upbeat celebratory acoustic rhythm (Romvong / World Folk)", "Khmer Romvong")
        ]

        self.genre_buttons = []
        for i, (title, desc, key) in enumerate(genres):
            card = QPushButton(f"{title}\n{button_text(desc)}")
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setCheckable(True)
            if i == 0:
                card.setChecked(True)
            set_kind(card, "card")
            card.clicked.connect(lambda _, k=key, b=card: self._select_genre_card(k, b))
            grid_genres.add(card)
            self.genre_buttons.append(card)

        layout.addWidget(grid_genres)

        # Story Seed Quick Inspiration Pills
        self.lbl_story_seeds = QLabel("Story ideas")
        set_role(self.lbl_story_seeds, "field")
        layout.addWidget(self.lbl_story_seeds)

        seeds_row = CardGrid(110, 6)
        story_presets = [
            ("Midnight Drive", "Late night drive through neon city lights, chasing second chances"),
            ("Heartbreak", "Bittersweet heartbreak after a summer romance fades away"),
            ("Rainy Cafe", "Sitting in a rainy coffee shop remembering our first conversation"),
            ("Chasing Dreams", "Rising from nothing and overcoming every doubt to reach the stage"),
            ("Coastal Memories", "Walking along the ocean shore where we promised never to part"),
            ("Electric Night", "Dancing under festival lights like tomorrow never comes")
        ]
        self.seed_buttons = []
        for label, val in story_presets:
            btn = QPushButton(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            set_kind(btn, "small")
            btn.clicked.connect(lambda _, v=val: self.input_theme.setText(v))
            seeds_row.add(btn)
            self.seed_buttons.append(btn)
        layout.addWidget(seeds_row)

        # Mood, Theme & Language Row
        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self.input_theme = QLineEdit("Late night drive through neon city lights, chasing second chances")
        self.input_theme.setPlaceholderText("Enter song topic, story concept, or emotional hook...")
        input_row.addWidget(self.input_theme, stretch=2)

        self.combo_mood = PlainCombo()
        self.combo_mood.addItems([
            "Uplifting & Inspiring",
            "Heartfelt & Nostalgic",
            "Romantic & Intimate",
            "Energetic & Euphoric",
            "Sad & Melancholic",
            "Dark & Cinematic"
        ])
        input_row.addWidget(self.combo_mood, stretch=1)

        # Language Selector (Default: English)
        self.combo_lang = PlainCombo()
        self.combo_lang.addItems([
            "🇬🇧 English",
            "🇰🇭 Khmer (ភាសាខ្មែរ)",
            "🌟 Bilingual (50/50 Dual Engine)"
        ])
        self.combo_lang.currentTextChanged.connect(self._on_language_changed)
        input_row.addWidget(self.combo_lang, stretch=1)

        layout.addLayout(input_row)

        # Human Story DNA & Vocal Persona Row
        dna_row = QHBoxLayout()
        dna_row.setSpacing(8)

        self.lbl_w_vocal_tag = QLabel("Vocal")
        set_role(self.lbl_w_vocal_tag, "field")
        dna_row.addWidget(self.lbl_w_vocal_tag)

        self.combo_w_vocal = PlainCombo()
        self.combo_w_vocal.addItems([
            "Auto Vocal",
            "Male Lead Vocal",
            "Female Lead Vocal",
            "Duet (Male + Female)",
            "Soft Intimate Whisper",
            "Raspy Soulful Belt",
        ])
        dna_row.addWidget(self.combo_w_vocal, stretch=1)

        self.lbl_w_pov_tag = QLabel("Point of view")
        set_role(self.lbl_w_pov_tag, "field")
        dna_row.addWidget(self.lbl_w_pov_tag)

        self.combo_w_pov = PlainCombo()
        self.combo_w_pov.addItems([
            "1st Person (I / Me)",
            "2nd Person (You / Direct)",
            "Storyteller (3rd Person)",
            "Dialogue / Call & Response",
        ])
        dna_row.addWidget(self.combo_w_pov, stretch=1)

        self.btn_w_human_mode = QPushButton("Avoid clichés: on")
        self.btn_w_human_mode.setCheckable(True)
        self.btn_w_human_mode.setChecked(True)
        self.btn_w_human_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_human_mode.setToolTip("Enforce concrete sensory details and ban repetitive AI lyric clichés")
        self.btn_w_human_mode.toggled.connect(self._on_human_mode_toggled)
        set_kind(self.btn_w_human_mode, "ghost")
        dna_row.addWidget(self.btn_w_human_mode)

        self.btn_w_surprise = QPushButton("Surprise me")
        self.btn_w_surprise.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_surprise.setToolTip("Roll a brand-new, non-repeating human story concept & mood")
        self.btn_w_surprise.clicked.connect(self._roll_surprise_concept)
        dna_row.addWidget(self.btn_w_surprise)

        layout.addLayout(dna_row)

        # English Title & Chorus Hook Starter Bar (Clean 1-row songwriting accelerator)
        hook_row = QHBoxLayout()
        hook_row.setSpacing(8)

        self.lbl_w_title_tag = QLabel("Song title")
        set_role(self.lbl_w_title_tag, "field")
        hook_row.addWidget(self.lbl_w_title_tag)

        self.input_song_title = QLineEdit(self.current_title)
        self.input_song_title.setPlaceholderText("Enter English song title (e.g. Midnight Neon Lights)...")
        self.input_song_title.textChanged.connect(self._on_title_input_changed)
        hook_row.addWidget(self.input_song_title, stretch=2)

        self.lbl_w_hook_tag = QLabel("Hook style")
        set_role(self.lbl_w_hook_tag, "field")
        hook_row.addWidget(self.lbl_w_hook_tag)

        self.combo_w_hook_style = PlainCombo()
        self.combo_w_hook_style.addItems([
            "Anthemic Earworm Chorus",
            "Confessional Diary Hook",
            "Melodic Call & Response",
            "Dark Atmospheric Hook",
            "Acoustic Heartfelt Refrain",
        ])
        hook_row.addWidget(self.combo_w_hook_style, stretch=1)

        self.btn_w_roll_hook = QPushButton("Suggest title and hook")
        self.btn_w_roll_hook.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_roll_hook.setToolTip("Generate a catchy English song title and chorus hook idea matching your style")
        self.btn_w_roll_hook.clicked.connect(self._roll_english_title_and_hook)
        hook_row.addWidget(self.btn_w_roll_hook)

        layout.addLayout(hook_row)
        layout.addStretch()
        return widget

    def _on_title_input_changed(self, text: str):
        if text.strip():
            self.current_title = text.strip()

    def _roll_english_title_and_hook(self):
        import random
        hooks_pool = [
            ("Midnight Neon Lights", "Late night drive through neon city lights — 'We are burning brighter than the dashboard glow'"),
            ("Echoes in the Rearview", "Leaving old heartbreak behind on an open highway — 'Every mile between us turns the static into gold'"),
            ("Paper Crown in the Rain", "Rising from self-doubt under city streetlights — 'They can wash the sidewalk, never wash away our name'"),
            ("Two Cups of Cold Coffee", "Bittersweet morning-after reflection — 'Your jacket on the chair still remembers who we were'"),
            ("Electric Heartbeat at 2 AM", "Euphoric dancefloor connection — 'Hold the rhythm steady till the skyline starts to break'"),
            ("Wildflowers on Concrete", "Unstoppable ambition and hope — 'Growing through the cracks where nobody thought we'd bloom'"),
            ("Static on Channel Nine", "Nostalgic 80s synthwave romance — 'Rewind the cassette tape to the summer we were fearless'"),
            ("Last Train to Nowhere", "Acoustic indie storytelling — 'Ticket in my pocket and a suitcase full of songs'"),
        ]
        title, concept = random.choice(hooks_pool)
        self.current_title = title
        if hasattr(self, "input_song_title"):
            self.input_song_title.setText(title)
        if hasattr(self, "input_theme"):
            self.input_theme.setText(concept)
        if hasattr(self, "btn_w_roll_hook"):
            self.btn_w_roll_hook.setText("✓ Title and hook set")
            QTimer.singleShot(1400, lambda: self.btn_w_roll_hook.setText("Suggest title and hook") if hasattr(self, "btn_w_roll_hook") else None)

    def _on_human_mode_toggled(self, checked: bool):
        if checked:
            self.btn_w_human_mode.setText("Avoid clichés: on")
            set_kind(self.btn_w_human_mode, "ghost")
        else:
            self.btn_w_human_mode.setText("Avoid clichés: off")
            set_kind(self.btn_w_human_mode, "ghost")

    def _roll_surprise_concept(self):
        from app.anti_cliche_engine import AntiClicheEngine
        import random
        lang = "Khmer" if ("Khmer" in self.state_language or "ខ្មែរ" in self.state_language) else ("Both" if "Both" in self.state_language else "English")
        concept = AntiClicheEngine.roll_fresh_concept(lang)
        fresh_text = f"{concept.get('theme', '')} — {concept.get('seed', '')}".strip(" —")
        if fresh_text:
            self.input_theme.setText(fresh_text)
        if self.combo_mood.count() > 0:
            self.combo_mood.setCurrentIndex(random.randrange(self.combo_mood.count()))
        if self.combo_w_pov.count() > 0:
            self.combo_w_pov.setCurrentIndex(random.randrange(self.combo_w_pov.count()))
        self.btn_w_surprise.setText("New idea set")
        QTimer.singleShot(1400, lambda: self.btn_w_surprise.setText("Surprise me") if hasattr(self, "btn_w_surprise") else None)

    def _select_genre_card(self, genre_key: str, active_btn: QPushButton):
        self.state_genre = genre_key
        for btn in self.genre_buttons:
            btn.setChecked(btn == active_btn)

    def _on_language_changed(self, lang_text: str):
        if "ខ្មែរ" in lang_text:
            self.state_language = "Khmer (ភាសាខ្មែរ)"
        elif "English" in lang_text:
            self.state_language = "English"
        else:
            self.state_language = "Both (Khmer + English 50/50 Dual)"

    # --- Step 2: Harmony, BPM & Rhythm Groove ---
    def _create_step2_harmony(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # 1. BPM & Rhythm Groove Engine Box
        self.bpm_box = QGroupBox("Tempo and groove")
        b_layout = QVBoxLayout(self.bpm_box)
        b_layout.setSpacing(6)

        bpm_header_row = QHBoxLayout()
        self.lbl_bpm_display = QLabel("120 BPM")
        set_role(self.lbl_bpm_display, "section")
        bpm_header_row.addWidget(self.lbl_bpm_display)
        bpm_header_row.addStretch()

        # Rhythm Groove Selector inside Step 2
        lbl_grv = QLabel("Groove")
        set_role(lbl_grv, "field")
        bpm_header_row.addWidget(lbl_grv)

        self.combo_w_groove = PlainCombo()
        self.combo_w_groove.addItems(RhythmEngine.get_available_grooves())
        if self.combo_w_groove.count() > 0:
            pop_idx = next((i for i in range(self.combo_w_groove.count()) if "Pop" in self.combo_w_groove.itemText(i) or "120" in self.combo_w_groove.itemText(i)), 0)
            self.combo_w_groove.setCurrentIndex(pop_idx)
        self.combo_w_groove.currentTextChanged.connect(self._on_wizard_groove_changed)
        bpm_header_row.addWidget(self.combo_w_groove)

        self.btn_w_play_groove = QPushButton("Play groove")
        self.btn_w_play_groove.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_play_groove, "small")
        self.btn_w_play_groove.clicked.connect(self._toggle_wizard_groove)
        bpm_header_row.addWidget(self.btn_w_play_groove)

        self.btn_w_stop_groove = QPushButton("Stop")
        self.btn_w_stop_groove.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_stop_groove, "small")
        self.btn_w_stop_groove.clicked.connect(self._stop_wizard_groove)
        bpm_header_row.addWidget(self.btn_w_stop_groove)

        b_layout.addLayout(bpm_header_row)

        # Preset BPM pills
        preset_row = QHBoxLayout()
        self.bpm_preset_btns = []
        presets = [("Ballad (74 BPM)", 74), ("Mid-Tempo (96 BPM)", 96), ("Dance Pop (120 BPM)", 120), ("Trap / EDM (140 BPM)", 140)]
        for text, val in presets:
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            set_kind(btn, "small")
            btn.clicked.connect(lambda _, v=val: self._set_bpm_val(v))
            preset_row.addWidget(btn)
            self.bpm_preset_btns.append(btn)
        b_layout.addLayout(preset_row)

        self.bpm_slider = QSlider(Qt.Orientation.Horizontal)
        self.bpm_slider.setRange(50, 180)
        self.bpm_slider.setValue(120)
        self.bpm_slider.valueChanged.connect(self._set_bpm_val)
        b_layout.addWidget(self.bpm_slider)
        layout.addWidget(self.bpm_box)

        # 2. Singer Vocal Range & Key
        self.vocal_box = QGroupBox("Vocal range")
        v_layout = QVBoxLayout(self.vocal_box)
        v_layout.setSpacing(5)

        self.combo_vocal = PlainCombo()
        self.combo_vocal.addItems(list(VOCAL_RANGES.keys()))
        self.combo_vocal.setCurrentIndex(0)
        v_layout.addWidget(self.combo_vocal)

        self.lbl_vocal_info = QLabel("Suggested keys: C major, G major, A minor, F major")
        set_role(self.lbl_vocal_info, "hint")
        v_layout.addWidget(self.lbl_vocal_info)
        layout.addWidget(self.vocal_box)

        # 3. Chord Progression & Audio Synth
        self.prog_box = QGroupBox("Chord progression")
        p_layout = QVBoxLayout(self.prog_box)
        p_layout.setSpacing(6)

        self.combo_chords = PlainCombo()
        self.combo_chords.addItems(list(CHORD_PROGRESSIONS.keys()))
        self.combo_chords.setCurrentIndex(0)
        self.combo_chords.currentTextChanged.connect(self._on_chord_selected)
        p_layout.addWidget(self.combo_chords)

        self.lbl_chord_preview = QLabel("Chords: [C] - [G] - [Am] - [F] (Uplifting Pop Anthem)")
        set_role(self.lbl_chord_preview, "accent")
        p_layout.addWidget(self.lbl_chord_preview)

        # Synth audition row
        synth_row = QHBoxLayout()
        self.btn_w_play_chords = QPushButton("Play chords")
        self.btn_w_play_chords.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_play_chords, "small")
        self.btn_w_play_chords.clicked.connect(self._play_wizard_chords)

        self.btn_w_stop_chords = QPushButton("Stop")
        self.btn_w_stop_chords.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_stop_chords, "small")
        self.btn_w_stop_chords.clicked.connect(self._stop_wizard_chords)

        synth_row.addWidget(self.btn_w_play_chords)
        synth_row.addWidget(self.btn_w_stop_chords)
        synth_row.addStretch()
        p_layout.addLayout(synth_row)

        layout.addWidget(self.prog_box)
        layout.addStretch()
        return widget

    def _on_wizard_groove_changed(self, groove_name: str):
        bpm = RhythmEngine.get_groove_default_bpm(groove_name)
        if bpm:
            self._set_bpm_val(bpm)

    def _toggle_wizard_groove(self):
        grv = self.combo_w_groove.currentText()
        bpm = self.state_bpm
        RhythmEngine.play_groove(grv, bpm)
        self.btn_w_play_groove.setText("Playing...")
        set_kind(self.btn_w_play_groove, "small")

    def _stop_wizard_groove(self):
        RhythmEngine.stop_groove()
        self.btn_w_play_groove.setText("Play groove")
        if self.is_dark:
            set_kind(self.btn_w_play_groove, "small")
        else:
            set_kind(self.btn_w_play_groove, "small")

    def _play_wizard_chords(self):
        info = CHORD_PROGRESSIONS.get(self.state_chords)
        if info:
            chords = info.get("chords_in_c", ["Am", "Dm", "E7", "Am"])
            AudioChordSynthesizer.play_progression(chords, bpm=self.state_bpm)

    def _stop_wizard_chords(self):
        AudioChordSynthesizer.stop()

    def _set_bpm_val(self, val: int):
        self.state_bpm = val
        self.bpm_slider.setValue(val)
        self.lbl_bpm_display.setText(f"{val} BPM")

    def _on_chord_selected(self, name: str):
        self.state_chords = name
        info = CHORD_PROGRESSIONS.get(name)
        if info:
            chords_str = " - ".join(f"[{c}]" for c in info.get("chords_in_c", []))
            self.lbl_chord_preview.setText(f"Chords: {chords_str} ({info.get('mood')})")

    # --- Step 3: AI Lyric Generation & Studio Inspector ---
    def _create_step3_lyrics(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # Split: Left Controls / Right Lyrics Editor
        split_row = QHBoxLayout()
        split_row.setSpacing(12)

        # Left Column: Structure, Tone & Generation Controls (flexible 270..365px)
        left_col = QFrame()
        left_col.setMinimumWidth(270)
        left_col.setMaximumWidth(365)
        l_layout = QVBoxLayout(left_col)
        l_layout.setContentsMargins(0, 0, 0, 0)
        l_layout.setSpacing(8)

        # Summary Badge Capsule
        self.action_card = QFrame()
        set_role(self.action_card, "panel")
        a_layout = QVBoxLayout(self.action_card)
        a_layout.setSpacing(6)

        self.lbl_gen_summary = QLabel("Global Radio Pop • 120 BPM • C-G-Am-F")
        set_role(self.lbl_gen_summary, "accent")
        self.lbl_gen_summary.setWordWrap(True)
        a_layout.addWidget(self.lbl_gen_summary)

        # Structure Blueprint Selector
        lbl_st = QLabel("Structure")
        set_role(lbl_st, "field")
        a_layout.addWidget(lbl_st)

        self.combo_w_structure = PlainCombo()
        self.combo_w_structure.addItems([
            "Commercial Radio Hit (Intro-V1-Pre-Chorus-V2-Chorus-Bridge-Chorus)",
            "Suno Fast Hook (<2 Minutes High Impact)",
            "Emotive Duet / Male-Female Dialogue",
            "Golden Vintage Classic (Intro-V1-V2-Chorus-Solo-V3-Outro)"
        ])
        a_layout.addWidget(self.combo_w_structure)

        # Big Trigger Button
        self.btn_wizard_generate = QPushButton("Generate lyrics")
        self.btn_wizard_generate.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_wizard_generate, "primary")
        self.btn_wizard_generate.clicked.connect(self._trigger_generate)
        a_layout.addWidget(self.btn_wizard_generate)

        # Humanize Button
        self.btn_wizard_humanize = QPushButton("Humanize")
        self.btn_wizard_humanize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_wizard_humanize.setToolTip("Transform into a human masterpiece: inject natural breath pauses, sensory realism, and vulnerable bridge revelation")
        self.btn_wizard_humanize.clicked.connect(self._humanize_wizard_lyrics)
        a_layout.addWidget(self.btn_wizard_humanize)

        l_layout.addWidget(self.action_card)

        # Hit Potential Live Capsule
        self.card_hit_capsule = QFrame()
        set_role(self.card_hit_capsule, "panel")
        h_layout = QVBoxLayout(self.card_hit_capsule)
        h_layout.setSpacing(4)

        lbl_h_title = QLabel("Quality check")
        set_role(lbl_h_title, "field")
        h_layout.addWidget(lbl_h_title)

        self.lbl_w_hit_score = QLabel("Write or generate lyrics to see a score")
        self.lbl_w_hit_score.setWordWrap(True)
        set_role(self.lbl_w_hit_score, "hint")
        h_layout.addWidget(self.lbl_w_hit_score)

        self.btn_w_open_hit_inspector = QPushButton("See details")
        self.btn_w_open_hit_inspector.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_open_hit_inspector, "small")
        self.btn_w_open_hit_inspector.clicked.connect(self._open_hit_dialog)
        h_layout.addWidget(self.btn_w_open_hit_inspector)

        l_layout.addWidget(self.card_hit_capsule)
        l_layout.addStretch()
        split_row.addWidget(left_col)

        # Right Column: Live Lyrics Studio Editor (Stretch 1)
        right_col = QVBoxLayout()
        right_col.setSpacing(6)

        # Toolstrip above lyrics editor
        t_row = QHBoxLayout()
        self.lbl_step3_preview = QLabel("Lyrics")
        set_role(self.lbl_step3_preview, "section")
        t_row.addWidget(self.lbl_step3_preview)
        t_row.addStretch()

        self.btn_w_load_template = QPushButton("Load template")
        self.btn_w_load_template.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_load_template.setToolTip("Instantly load a complete radio-ready English song tailored to your selected genre, title & tempo")
        set_kind(self.btn_w_load_template, "small")
        self.btn_w_load_template.clicked.connect(self._load_english_hit_template)
        t_row.addWidget(self.btn_w_load_template)

        self.btn_w_insert_hook = QPushButton("Add chorus hook")
        self.btn_w_insert_hook.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_insert_hook.setToolTip("Insert a catchy 4-line English chorus hook into your lyrics")
        set_kind(self.btn_w_insert_hook, "small")
        self.btn_w_insert_hook.clicked.connect(self._insert_english_chorus_hook)
        t_row.addWidget(self.btn_w_insert_hook)

        self.btn_w_copy_lyrics = QPushButton("Copy all")
        self.btn_w_copy_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_copy_lyrics, "small")
        self.btn_w_copy_lyrics.clicked.connect(self._copy_lyrics)
        t_row.addWidget(self.btn_w_copy_lyrics)

        self.btn_w_clean_tags = QPushButton("Remove tags")
        self.btn_w_clean_tags.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_clean_tags, "small")
        self.btn_w_clean_tags.clicked.connect(self._clean_lyrics_tags)
        t_row.addWidget(self.btn_w_clean_tags)

        right_col.addLayout(t_row)

        # Live 2-Step Suno Style Strip right inside Step 3
        s3_style_row = QHBoxLayout()
        s3_style_row.setSpacing(6)
        self.txt_w_step3_style = QLineEdit()
        self.txt_w_step3_style.setPlaceholderText("Live Suno Style Prompt auto-built from Steps 1 & 2...")
        s3_style_row.addWidget(self.txt_w_step3_style, stretch=1)

        self.btn_w_step3_copy_style = QPushButton("Copy style")
        self.btn_w_step3_copy_style.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_step3_copy_style, "small")
        self.btn_w_step3_copy_style.clicked.connect(self._copy_step3_style_prompt)
        s3_style_row.addWidget(self.btn_w_step3_copy_style)

        right_col.addLayout(s3_style_row)

        self.txt_preview = QTextEdit()
        self.txt_preview.setPlaceholderText("Full structured lyrics ([Intro], [Verse 1], [Pre-Chorus], [Chorus], [Bridge], [Outro]) will appear here after clicking Generate or Load English Hit Template...")
        self.txt_preview.setFont(QFont("Segoe UI", 11))
        self.txt_preview.textChanged.connect(self._on_lyrics_edited)
        right_col.addWidget(self.txt_preview, stretch=1)

        split_row.addLayout(right_col, stretch=1)
        layout.addLayout(split_row)
        self._load_english_hit_template(initial=True)
        return widget

    def _load_english_hit_template(self, initial: bool = False):
        title = (self.input_song_title.text().strip() if hasattr(self, "input_song_title") and self.input_song_title.text().strip() else self.current_title) or "Midnight Neon Lights"
        self.current_title = title
        sample = f"""=== {title} ===

[Intro: {self.state_bpm} BPM, {self.state_genre}, Atmospheric Synth & Guitar]
(Instrumentals build around {self.state_chords})

[Verse 1: Intimate Lead Vocal, Conversational Storytelling]
Streetlights flicker on the wet windshield glass
Every mile marker lets the old doubts pass
Coffee on the dashboard, radio turned low
Chasing down a coastline only we would know

[Pre-Chorus: Rising Drum Build, Tight Rhythmic Lift]
Heart beats faster as the skyline clears
Trading all the hesitation for the open years
Hold your breath, count it down from three—

[Chorus: Anthemic Earworm Hook, Full Layered Harmonies]
Underneath the midnight neon lights
We are turning broken yesterdays to flights
Hands up through the sunroof, racing with the dawn
Yeah, we keep on burning long after the storm is gone!

[Verse 2: Bass & Drums Lock In, Vivid Sensory Detail]
Polaroid snapshot tucked inside the door
We don't have to wonder what we're waiting for
Every red stoplight turning into green
Brightest little chapter that this town has ever seen

[Chorus: Anthemic Earworm Hook, Soaring Lead Belt]
Underneath the midnight neon lights
We are turning broken yesterdays to flights
Hands up through the sunroof, racing with the dawn
Yeah, we keep on burning long after the storm is gone!

[Bridge: Stripped Acoustic & Vocal Breakdown -> Crescendo]
(Quiet piano and vocal breath)
Even if the highway runs out of road
We carry the spark that nobody owed
(Drums crash back in — Key Change +1!)

[Final Chorus: Maximum Energy, Stadium Ad-Libs]
Underneath the midnight neon lights! (Neon lights!)
We are turning broken yesterdays to flights!
Hands up through the sunroof, racing with the dawn
Yeah, we keep on burning long after the storm is gone!

[Outro: Fading Synth Arpeggio & Reverb Tail]
(Long after the storm is gone...)
[End]"""
        self.txt_preview.setPlainText(sample)
        if not initial and hasattr(self, "btn_w_load_template"):
            self.btn_w_load_template.setText("✓ Template loaded")
            QTimer.singleShot(1400, lambda: self.btn_w_load_template.setText("Load template") if hasattr(self, "btn_w_load_template") else None)

    def _insert_english_chorus_hook(self):
        import random
        hooks = [
            "\n[Chorus: Anthemic Billboard Hook, Full Harmonies]\nWe are dancing on the edge of midnight gold\nEvery secret that we kept is finally told\nTurn the volume up until the speakers shake\nThis is the promise that we'll never break!\n",
            "\n[Chorus: Emotional Melodic Hook, Soaring Vocal]\nI still see your shadow in the rearview glass\nTrying hard to outrun every ghost we passed\nIf the city lights go out before the dawn\nTell me how to love you when the road is gone!\n",
            "\n[Chorus: High-Energy Festival Drop Hook]\nLight it up, let the skyline burn tonight\nEvery heartbeat locking into satellite\nZero gravity, we're rising off the floor\nWe don't look behind us anymore!\n",
        ]
        cursor = self.txt_preview.textCursor()
        cursor.insertText(random.choice(hooks))
        self.txt_preview.setTextCursor(cursor)

    def _copy_lyrics(self):
        text = self.txt_preview.toPlainText().strip()
        if text:
            QApplication.clipboard().setText(text)
            self.btn_w_copy_lyrics.setText("✓ Copied!")
            QTimer.singleShot(1500, lambda: self.btn_w_copy_lyrics.setText("Copy all") if hasattr(self, "btn_w_copy_lyrics") else None)

    def _clean_lyrics_tags(self):
        text = self.txt_preview.toPlainText()
        cleaned = re.sub(r'\[[A-G][b#]?[^\]]*\]', '', text)
        cleaned = re.sub(r'\[.*?\]', '', cleaned)
        cleaned = "\n".join(l.strip() for l in cleaned.split("\n") if l.strip())
        self.txt_preview.setPlainText(cleaned)

    def _build_wizard_style_prompt(self) -> str:
        mood_clean = self.combo_mood.currentText().split("(")[-1].strip(")") if hasattr(self, "combo_mood") else self.state_mood
        vocal = self.combo_w_vocal.currentText() if hasattr(self, "combo_w_vocal") else "Auto Vocal"
        vocal_tag = "" if vocal.startswith("Auto") else f", {vocal.lower()}"
        style = f"{self.state_genre.lower()}, {self.state_bpm} bpm, {mood_clean.lower()}{vocal_tag}, organic studio mix"
        return style[:180]

    def _refresh_step3_summary(self):
        vocal = self.combo_w_vocal.currentText() if hasattr(self, "combo_w_vocal") else "Auto"
        pov = self.combo_w_pov.currentText().split("(")[0].strip() if hasattr(self, "combo_w_pov") else "1st Person"
        if hasattr(self, "lbl_gen_summary"):
            self.lbl_gen_summary.setText(f"{self.state_genre} • {self.state_bpm} BPM • {vocal} • {pov}")
        if hasattr(self, "txt_w_step3_style"):
            self.txt_w_step3_style.setText(self._build_wizard_style_prompt())
            self.txt_w_step3_style.setCursorPosition(0)

    def _copy_step3_style_prompt(self):
        style = self.txt_w_step3_style.text().strip() if hasattr(self, "txt_w_step3_style") else self._build_wizard_style_prompt()
        if style:
            QApplication.clipboard().setText(style)
            self.btn_w_step3_copy_style.setText("✓ Copied")
            QTimer.singleShot(1500, lambda: self.btn_w_step3_copy_style.setText("Copy style") if hasattr(self, "btn_w_step3_copy_style") else None)

    def _on_lyrics_edited(self):
        lyrics = self.txt_preview.toPlainText()
        self.current_lyrics = lyrics
        if len(lyrics.strip()) > 30:
            from app.anti_cliche_engine import AntiClicheEngine
            analysis = HitAnalyzer.analyze(lyrics, self.state_bpm)
            score = analysis.get("hit_score", 85)
            safety = analysis.get("safety_score", 100)
            nov = AntiClicheEngine.calculate_novelty_score(self.current_title or "", lyrics, self.state_language)
            cliche_cnt = len(nov.get("cliche_hits", []))
            cliche_msg = "No clichés found" if cliche_cnt == 0 else f"{cliche_cnt} AI cliché(s) found"
            self.lbl_w_hit_score.setText(
                f"Hit: {score}% | Vocal Safety: {safety}% | Novelty: {nov.get('score', 90)}%\n{cliche_msg}"
            )
            set_role(self.lbl_w_hit_score, "ok" if cliche_cnt == 0 else "warn")
        else:
            self.lbl_w_hit_score.setText("Write or generate lyrics to see a score")
            set_role(self.lbl_w_hit_score, "hint")

    def _open_hit_dialog(self):
        lyrics = self.txt_preview.toPlainText().strip()
        if not lyrics:
            QMessageBox.information(self, "No Lyrics", "Please generate or write lyrics before running hit inspection.")
            return
        dlg = HitAnalyzerDialog(lyrics, bpm=self.state_bpm, theme_or_dark=self.is_dark, parent=self)
        dlg.exec()

    def _humanize_wizard_lyrics(self):
        curr = self.txt_preview.toPlainText().strip()
        if not curr:
            return
        lang = "Khmer" if ("Khmer" in self.state_language or "ខ្មែរ" in self.state_language) else "English"
        h_lyrics = HumanizerEngine.humanize_lyrics_locally(curr, lang)
        self.txt_preview.setPlainText(h_lyrics)
        self.btn_wizard_humanize.setText("✓ Humanized")
        QTimer.singleShot(2500, lambda: self.btn_wizard_humanize.setText("Humanize") if hasattr(self, "btn_wizard_humanize") else None)

    def _trigger_generate(self):
        theme = self.input_theme.text().strip() or "A bittersweet love story"
        mood = self.combo_mood.currentText()
        structure = self.combo_w_structure.currentText() if hasattr(self, "combo_w_structure") else self.state_structure
        vocal = self.combo_w_vocal.currentText() if hasattr(self, "combo_w_vocal") else "Auto Vocal"
        pov = self.combo_w_pov.currentText() if hasattr(self, "combo_w_pov") else "1st Person (I / Me)"
        human_on = self.btn_w_human_mode.isChecked() if hasattr(self, "btn_w_human_mode") else True
        style_prompt = self._build_wizard_style_prompt()
        if hasattr(self, "txt_w_step3_style"):
            self.txt_w_step3_style.setText(style_prompt)

        human_rule = (
            " STRICT HUMAN SONGWRITING: Use concrete everyday sensory details, conversational phrasing, "
            "natural singer breath pauses, and ZERO generic AI clichés."
            if human_on else ""
        )

        params = {
            "genre": self.state_genre,
            "region": "Cambodia & Southeast Asia" if ("Khmer" in self.state_language or "ខ្មែរ" in self.state_language) else "Global Pop",
            "language": self.state_language,
            "mood": mood,
            "theme": theme,
            "structure": structure,
            "rhyme": self.state_rhyme,
            "bpm": f"{self.state_bpm} BPM",
            "style_prompt": style_prompt,
            "user_notes": (
                f"Vocal delivery: {vocal}. Perspective: {pov}. Chords: {self.state_chords}, tempo {self.state_bpm} BPM."
                f"{human_rule}"
            )
        }
        self.btn_wizard_generate.setText("Writing lyrics…")
        self.btn_wizard_generate.setEnabled(False)
        self.generate_requested.emit(params)

    def set_generated_lyrics(self, title: str, lyrics: str):
        self.btn_wizard_generate.setText("Generate again")
        self.btn_wizard_generate.setEnabled(True)
        self.current_title = title or "Untitled Song"
        self.current_lyrics = lyrics
        self.txt_preview.setPlainText(f"=== {title} ===\n\n{lyrics}")
        self._on_lyrics_edited()

    # --- Step 4: Audition, Teleprompter & Recording Booth ---
    def _create_step4_audition(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # Split: Left Lyrics Teleprompter / Right Recording Console
        split_row = QHBoxLayout()
        split_row.setSpacing(12)

        # Left Column: Lyrics Teleprompter
        left_prompter = QFrame()
        p_layout = QVBoxLayout(left_prompter)
        p_layout.setContentsMargins(0, 0, 0, 0)
        p_layout.setSpacing(4)

        lbl_pr_title = QLabel("Lyrics to sing")
        set_role(lbl_pr_title, "section")
        p_layout.addWidget(lbl_pr_title)

        self.txt_teleprompter = QTextEdit()
        self.txt_teleprompter.setReadOnly(True)
        self.txt_teleprompter.setFont(QFont("Segoe UI", 13))
        p_layout.addWidget(self.txt_teleprompter, stretch=1)
        split_row.addWidget(left_prompter, stretch=1)

        # Right Column: Vocal & Rhythm Studio Console (flexible 290..465px)
        right_console = QFrame()
        right_console.setMinimumWidth(290)
        right_console.setMaximumWidth(465)
        c_layout = QVBoxLayout(right_console)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(10)

        # 1. Metronome & Rhythm Loop
        self.metro_box = QGroupBox("Rhythm")
        m_layout = QVBoxLayout(self.metro_box)
        m_layout.setSpacing(6)

        self.lbl_m_info = QLabel("Sing over a groove or a click to check the flow")
        set_role(self.lbl_m_info, "hint")
        m_layout.addWidget(self.lbl_m_info)

        m_btn_row = QHBoxLayout()
        self.btn_w_metro = QPushButton("Metronome")
        self.btn_w_metro.setCursor(Qt.CursorShape.PointingHandCursor)
        m_btn_row.addWidget(self.btn_w_metro)

        self.btn_w_step4_groove = QPushButton("Play groove")
        self.btn_w_step4_groove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_step4_groove.clicked.connect(self._toggle_step4_groove)
        m_btn_row.addWidget(self.btn_w_step4_groove)
        m_layout.addLayout(m_btn_row)

        c_layout.addWidget(self.metro_box)

        # 2. Microphone Scratchpad
        self.voice_box = QGroupBox("Record an idea")
        v_layout = QVBoxLayout(self.voice_box)
        v_layout.setSpacing(6)

        self.v_desc = QLabel("Hum or sing a melody into your microphone")
        set_role(self.v_desc, "hint")
        v_layout.addWidget(self.v_desc)

        btn_row = QHBoxLayout()
        self.btn_w_record = QPushButton("Record a melody")
        self.btn_w_record.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_w_record, "danger")
        btn_row.addWidget(self.btn_w_record)

        self.btn_w_play_rec = QPushButton("Play recording")
        self.btn_w_play_rec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_play_rec.setEnabled(False)
        btn_row.addWidget(self.btn_w_play_rec)
        v_layout.addLayout(btn_row)

        self.lbl_w_rec_status = QLabel("Ready to record")
        set_role(self.lbl_w_rec_status, "hint")
        v_layout.addWidget(self.lbl_w_rec_status)
        c_layout.addWidget(self.voice_box)

        c_layout.addStretch()
        split_row.addWidget(right_console)

        layout.addLayout(split_row)
        return widget

    def _sync_teleprompter(self):
        curr = self.txt_preview.toPlainText().strip() if hasattr(self, "txt_preview") else ""
        if not curr:
            curr = "(No lyrics generated yet. Generate or write your lyrics in Step 3 first.)"
        self.txt_teleprompter.setPlainText(curr)

    def _toggle_step4_groove(self):
        grv = self.combo_w_groove.currentText() if hasattr(self, "combo_w_groove") else "🇰🇭 Romvong (74 BPM)"
        bpm = self.state_bpm
        RhythmEngine.play_groove(grv, bpm)
        self.btn_w_step4_groove.setText("Stop groove")
        self.btn_w_step4_groove.clicked.disconnect()
        self.btn_w_step4_groove.clicked.connect(self._stop_step4_groove)

    def _stop_step4_groove(self):
        RhythmEngine.stop_groove()
        self.btn_w_step4_groove.setText("Play groove")
        self.btn_w_step4_groove.clicked.disconnect()
        self.btn_w_step4_groove.clicked.connect(self._toggle_step4_groove)

    # --- Step 5: Publishing & Production Export ---
    def _create_step5_export(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # 1. Suno AI 1-Click Copy Station Card
        self.suno_card = QFrame()
        set_role(self.suno_card, "panel")
        s_layout = QVBoxLayout(self.suno_card)
        s_layout.setSpacing(6)

        lbl_suno_title = QLabel("Copy into Suno or Udio")
        set_role(lbl_suno_title, "section")
        s_layout.addWidget(lbl_suno_title)

        # Style prompt row
        sp_row = QHBoxLayout()
        sp_row.setSpacing(6)
        self.txt_suno_style = QLineEdit()
        self.txt_suno_style.setReadOnly(True)
        sp_row.addWidget(self.txt_suno_style, stretch=1)

        self.btn_copy_style = QPushButton("Copy style")
        self.btn_copy_style.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_style.clicked.connect(self._copy_style_prompt)
        sp_row.addWidget(self.btn_copy_style)

        self.btn_copy_suno_lyrics = QPushButton("Copy lyrics with tags")
        self.btn_copy_suno_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_suno_lyrics.clicked.connect(self._copy_lyrics)
        sp_row.addWidget(self.btn_copy_suno_lyrics)

        s_layout.addLayout(sp_row)
        layout.addWidget(self.suno_card)

        # 2. Master DAW Multi-Format Export Center
        self.bundle_card = QFrame()
        set_role(self.bundle_card, "panel")
        b_layout = QVBoxLayout(self.bundle_card)
        b_layout.setSpacing(8)

        self.lbl_b_title = QLabel("Export files")
        set_role(self.lbl_b_title, "section")
        b_layout.addWidget(self.lbl_b_title)

        # Clean 2-Button Exporter Row (Master Bundle + Single Format Menu)
        ex_row = QHBoxLayout()
        ex_row.setSpacing(8)

        self.btn_ex_zip = QPushButton("Export everything (.zip)")
        self.btn_ex_zip.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(self.btn_ex_zip, "soft")
        self.btn_ex_zip.clicked.connect(lambda: self.export_bundle_requested.emit())
        ex_row.addWidget(self.btn_ex_zip, stretch=2)

        self.btn_ex_format = QPushButton("One format ▾")
        self.btn_ex_format.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ex_format.setToolTip("Export Video Subtitles (.srt), Synced Karaoke (.lrc), Vocal Sheet (.txt), ChordPro (.cho), or Printable HTML")
        fmt_menu = QMenu(self)
        act_srt = QAction("Video Subtitles (.srt)", self)
        act_srt.triggered.connect(self._export_srt)
        act_lrc = QAction("Synced Karaoke (.lrc)", self)
        act_lrc.triggered.connect(self._export_lrc)
        act_txt = QAction("Clean Singer Sheet (.txt)", self)
        act_txt.triggered.connect(self._export_vocal_sheet)
        act_cho = QAction("ChordPro Lead Sheet (.cho)", self)
        act_cho.triggered.connect(self._export_chordpro)
        act_html = QAction("Printable HTML Sheet (.html)", self)
        act_html.triggered.connect(self._export_html_sheet)
        for act in (act_srt, act_lrc, act_txt, act_cho, act_html):
            fmt_menu.addAction(act)
        self.btn_ex_format.setMenu(fmt_menu)
        ex_row.addWidget(self.btn_ex_format, stretch=1)

        self.btn_ex_srt = None
        self.btn_ex_lrc = None
        self.btn_ex_txt = None
        self.btn_ex_cho = None
        self.btn_ex_html = None

        b_layout.addLayout(ex_row)
        layout.addWidget(self.bundle_card)

        # 3. Action to open in full editor or Batch Pro
        self.lbl_step5_more = QLabel("Keep working on this song")
        set_role(self.lbl_step5_more, "field")
        layout.addWidget(self.lbl_step5_more)

        w_actions = QHBoxLayout()
        w_actions.setSpacing(10)
        self.btn_open_full = QPushButton("Open in Editor")
        self.btn_open_full.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_full.clicked.connect(lambda: self.open_editor_requested.emit())
        w_actions.addWidget(self.btn_open_full)

        self.btn_w_batch = QPushButton("Make 20 variations in Batch")
        self.btn_w_batch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_w_batch.clicked.connect(self._emit_open_batch)
        w_actions.addWidget(self.btn_w_batch)

        layout.addLayout(w_actions)
        layout.addStretch()
        return widget

    def _sync_export_step(self):
        style = (
            self.txt_w_step3_style.text().strip()
            if hasattr(self, "txt_w_step3_style") and self.txt_w_step3_style.text().strip()
            else self._build_wizard_style_prompt()
        )
        self.txt_suno_style.setText(style)

    def _copy_style_prompt(self):
        style = self.txt_suno_style.text().strip()
        if style:
            QApplication.clipboard().setText(style)
            self.btn_copy_style.setText("✓ Copied")
            QTimer.singleShot(1500, lambda: self.btn_copy_style.setText("Copy style") if hasattr(self, "btn_copy_style") else None)

    def _export_srt(self):
        lyrics = self.txt_preview.toPlainText().strip() if hasattr(self, "txt_preview") else ""
        if not lyrics:
            QMessageBox.warning(self, "Missing Lyrics", "Please generate lyrics first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Video Subtitles (.srt)", f"{self.current_title}.srt", "Subtitle Files (*.srt)")
        if path:
            Exporter.export_srt(path, self.current_title, lyrics, f"{self.state_bpm} BPM")
            QMessageBox.information(self, "Exported", f"Successfully exported video subtitles to:\n{path}")

    def _export_lrc(self):
        lyrics = self.txt_preview.toPlainText().strip() if hasattr(self, "txt_preview") else ""
        if not lyrics:
            QMessageBox.warning(self, "Missing Lyrics", "Please generate lyrics first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Synced Karaoke (.lrc)", f"{self.current_title}.lrc", "Karaoke Files (*.lrc)")
        if path:
            Exporter.export_lrc(path, self.current_title, lyrics, f"{self.state_bpm} BPM")
            QMessageBox.information(self, "Exported", f"Successfully exported synced karaoke file to:\n{path}")

    def _export_vocal_sheet(self):
        lyrics = self.txt_preview.toPlainText().strip() if hasattr(self, "txt_preview") else ""
        if not lyrics:
            QMessageBox.warning(self, "Missing Lyrics", "Please generate lyrics first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Clean Singer Sheet (.txt)", f"{self.current_title}_vocals.txt", "Text Files (*.txt)")
        if path:
            Exporter.export_clean_vocal_sheet(path, self.current_title, lyrics)
            QMessageBox.information(self, "Exported", f"Successfully exported singer vocal sheet to:\n{path}")

    def _export_chordpro(self):
        lyrics = self.txt_preview.toPlainText().strip() if hasattr(self, "txt_preview") else ""
        if not lyrics:
            QMessageBox.warning(self, "Missing Lyrics", "Please generate lyrics first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save ChordPro Lead Sheet (.cho)", f"{self.current_title}.cho", "ChordPro Files (*.cho)")
        if path:
            Exporter.export_chordpro(path, self.current_title, lyrics, {"bpm": f"{self.state_bpm} BPM", "key": self.state_chords})
            QMessageBox.information(self, "Exported", f"Successfully exported ChordPro sheet to:\n{path}")

    def _export_html_sheet(self):
        lyrics = self.txt_preview.toPlainText().strip() if hasattr(self, "txt_preview") else ""
        if not lyrics:
            QMessageBox.warning(self, "Missing Lyrics", "Please generate lyrics first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Printable HTML Lead Sheet (.html)", f"{self.current_title}.html", "HTML Files (*.html)")
        if path:
            Exporter.export_html(path, self.current_title, lyrics, {"bpm": f"{self.state_bpm} BPM", "genre": self.state_genre})
            QMessageBox.information(self, "Exported", f"Successfully exported printable HTML sheet to:\n{path}")

    def get_wizard_parameters(self) -> dict:
        return {
            "genre": self.state_genre,
            "region": "Cambodia & Southeast Asia" if ("Khmer" in self.state_language or "ខ្មែរ" in self.state_language) else "Global Pop",
            "language": self.state_language,
            "mood": self.combo_mood.currentText() if hasattr(self, "combo_mood") else self.state_mood,
            "theme": self.input_theme.text().strip() if hasattr(self, "input_theme") else self.state_theme,
            "structure": self.combo_w_structure.currentText() if hasattr(self, "combo_w_structure") else self.state_structure,
            "rhyme": self.state_rhyme,
            "bpm": f"{self.state_bpm} BPM",
            "title": self.current_title or "Untitled Wizard Song",
            "lyrics": self.txt_preview.toPlainText() if hasattr(self, "txt_preview") else ""
        }

    def _emit_open_batch(self):
        params = self.get_wizard_parameters()
        self.open_batch_requested.emit(params)

    # --- Comprehensive Light & Dark Theming ---
    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.current_theme = t["id"]
        self.is_dark = t["is_dark"]
        for name, icon in self.BUTTON_ICONS.items():
            set_icon(getattr(self, name), icon, t)


    # --- Navigation Logic ---
    def _go_next(self):
        if self.current_step < 4:
            self._jump_to_step(self.current_step + 1)
        else:
            # Step 5 next goes to full editor workbench
            self.open_editor_requested.emit()

    def _go_prev(self):
        if self.current_step > 0:
            self._jump_to_step(self.current_step - 1)
