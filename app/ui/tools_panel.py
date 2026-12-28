"""
Right Sidebar: Songwriter's Toolset.
Includes Rhyme & Flow Lab, Suno/Udio Music Prompt Generator,
Vocal Cadence Audio Player (TTS Auditioning), and Chord Studio & Transposer.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QTabWidget, QComboBox, QSlider,
    QProgressBar, QApplication, QGroupBox, QFileDialog, QMessageBox,
    QScrollArea, QGridLayout, QFrame
)
import re
from PyQt6.QtCore import Qt, pyqtSignal
from app.tts_player import VocalPlayer
from app.chord_engine import CHORD_PROGRESSIONS, VOCAL_RANGES
from app.midi_exporter import MidiExporter
from app.sensory_thesaurus import SENSORY_CATEGORIES
from app.melody_recorder import MelodyRecorder
from app.ui.styles import get_theme
from app.ui.ui_kit import PlainCombo, badge_qss, button_qss, field_qss, set_icon, text_qss, tone_colors

class ToolsPanel(QWidget):
    rhyme_requested = pyqtSignal(str) # word
    suno_prompt_requested = pyqtSignal()
    insert_text_requested = pyqtSignal(str)
    transpose_requested = pyqtSignal(int) # semitones

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = get_theme(True)
        self.is_dark = True
        self.vocal_player = VocalPlayer()
        self.melody_recorder = MelodyRecorder(self)
        self._init_ui()
        self._connect_signals()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 8, 10, 8)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)

        # Tab 1: Rhyme & Flow
        self.tab_rhymes = self._create_rhyme_tab()
        self.tabs.addTab(self.tab_rhymes, "Rhyme")

        # Tab 2: Suno / Udio Prompter
        self.tab_suno = self._create_suno_tab()
        self.tabs.addTab(self.tab_suno, "Suno")

        # Tab 3: Chords & Key Transposer
        self.tab_chords = self._scrollable(self._create_chord_tab())
        self.tabs.addTab(self.tab_chords, "Chords")

        # Tab 4: Sensory Imagery Thesaurus (MasterWriter)
        self.tab_sensory = self._create_sensory_tab()
        self.tabs.addTab(self.tab_sensory, "Words")

        # Tab 5: Vocal Cadence Preview
        self.tab_vocal = self._scrollable(self._create_vocal_tab())
        self.tabs.addTab(self.tab_vocal, "Voice")

        layout.addWidget(self.tabs)
        for cb in self.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            if cb.minimumContentsLength() == 0:
                cb.setMinimumContentsLength(10)

    @staticmethod
    def _heading(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("modernSection", True)
        return lbl

    @staticmethod
    def _scrollable(page: QWidget) -> QScrollArea:
        """Lets a tall tab scroll instead of forcing the window taller."""
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        page.setObjectName("toolTabPage")
        page.setStyleSheet("QWidget#toolTabPage { background: transparent; }")
        area.setWidget(page)
        return area

    def add_song_tab(self, panel: QWidget):
        """Places the song setup panel in front of the writing tools."""
        self.tabs.insertTab(0, panel, "Song")
        self.tabs.setCurrentIndex(0)

    def _create_chord_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Transpose Section
        trans_box = QGroupBox("Transpose")
        t_layout = QVBoxLayout(trans_box)
        t_layout.setContentsMargins(6, 8, 6, 6)
        t_layout.setSpacing(4)

        t_lbl = QLabel("Transpose embedded chord markers in lyrics:")
        t_lbl.setProperty("modernHint", True)
        t_lbl.setWordWrap(True)
        t_layout.addWidget(t_lbl)

        btn_row = QHBoxLayout()
        btn_down = QPushButton("Down 1")
        btn_down.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_down.clicked.connect(lambda: self.transpose_requested.emit(-1))

        btn_up = QPushButton("Up 1")
        btn_up.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_up.clicked.connect(lambda: self.transpose_requested.emit(1))

        btn_row.addWidget(btn_down)
        btn_row.addWidget(btn_up)
        t_layout.addLayout(btn_row)
        layout.addWidget(trans_box)

        # Progression Presets Section
        prog_box = QGroupBox("Progressions")
        p_layout = QVBoxLayout(prog_box)
        p_layout.setContentsMargins(6, 8, 6, 6)
        p_layout.setSpacing(4)

        self.prog_combo = PlainCombo()
        self.prog_combo.addItems(list(CHORD_PROGRESSIONS.keys()))
        self.prog_combo.currentTextChanged.connect(self._on_progression_changed)
        p_layout.addWidget(self.prog_combo)

        self.prog_desc = QLabel("Progression details will appear here.")
        self.prog_desc.setWordWrap(True)
        p_layout.addWidget(self.prog_desc)

        # Audio Synth Player controls
        audio_btn_row = QHBoxLayout()
        self.btn_play_synth = QPushButton("Play")
        self.btn_play_synth.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_synth.clicked.connect(self._play_current_progression)

        self.btn_stop_synth = QPushButton("Stop")
        self.btn_stop_synth.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_synth.clicked.connect(self._stop_current_progression)

        audio_btn_row.addWidget(self.btn_play_synth)
        audio_btn_row.addWidget(self.btn_stop_synth)
        p_layout.addLayout(audio_btn_row)

        # Clickable chord buttons row
        self.chord_buttons_container = QWidget()
        self.chord_buttons_layout = QHBoxLayout(self.chord_buttons_container)
        self.chord_buttons_layout.setContentsMargins(0, 4, 0, 4)
        self.chord_buttons_layout.setSpacing(6)
        p_layout.addWidget(self.chord_buttons_container)

        self.prog_chords = QLabel("Chords: [C] - [G] - [Am] - [F]")
        p_layout.addWidget(self.prog_chords)

        chord_act_row = QHBoxLayout()
        chord_act_row.setSpacing(5)
        btn_insert_prog = QPushButton("Insert chords")
        btn_insert_prog.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_insert_prog.setToolTip("Insert selected chord progression at cursor")
        btn_insert_prog.clicked.connect(self._insert_selected_chords)
        chord_act_row.addWidget(btn_insert_prog)

        self.btn_export_midi = QPushButton("Export MIDI")
        self.btn_export_midi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_midi.setToolTip("Export Progression as .MID (DAW Ready)")
        self.btn_export_midi.clicked.connect(self._on_export_midi)
        chord_act_row.addWidget(self.btn_export_midi)
        p_layout.addLayout(chord_act_row)

        self.btn_open_soundboard = QPushButton("Chord soundboard…")
        self.btn_open_soundboard.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_soundboard.clicked.connect(self._open_chord_soundboard_dialog)
        p_layout.addWidget(self.btn_open_soundboard)
        layout.addWidget(prog_box)

        # Vocal Range Recommender
        vocal_box = QGroupBox("Vocal range")
        v_layout = QVBoxLayout(vocal_box)
        v_layout.setContentsMargins(6, 8, 6, 6)
        v_layout.setSpacing(4)

        self.vocal_range_combo = PlainCombo()
        self.vocal_range_combo.addItems(list(VOCAL_RANGES.keys()))
        self.vocal_range_combo.currentTextChanged.connect(self._on_vocal_range_changed)
        v_layout.addWidget(self.vocal_range_combo)

        self.vocal_range_info = QLabel("Vocal range details will show here.")
        self.vocal_range_info.setWordWrap(True)
        v_layout.addWidget(self.vocal_range_info)

        layout.addWidget(vocal_box)

        layout.addStretch()

        # Trigger initial population
        self._on_progression_changed(self.prog_combo.currentText())
        self._on_vocal_range_changed(self.vocal_range_combo.currentText())
        return widget

    def _play_current_progression(self):
        from app.chord_engine import AudioChordSynthesizer
        name = self.prog_combo.currentText()
        info = CHORD_PROGRESSIONS.get(name)
        if info:
            chords = info.get("chords_in_c", ["C", "G", "Am", "F"])
            AudioChordSynthesizer.play_progression(chords, bpm=120)

    def _stop_current_progression(self):
        from app.chord_engine import AudioChordSynthesizer
        AudioChordSynthesizer.stop()

    def _on_export_midi(self):
        name = self.prog_combo.currentText()
        info = CHORD_PROGRESSIONS.get(name)
        if not info:
            return
        chords = info.get("chords_in_c", ["C", "G", "Am", "F"])
        clean_name = "".join(c for c in name if c.isalnum() or c in (" ", "_", "-")).strip().replace(" ", "_")
        default_file = f"{clean_name}.mid"

        filepath, _ = QFileDialog.getSaveFileName(
            self,
            "Export MIDI Chord Progression",
            default_file,
            "MIDI Files (*.mid)"
        )
        if filepath:
            try:
                MidiExporter.export_chord_progression(
                    filepath=filepath,
                    progression_name=name,
                    chords=chords,
                    bpm=120,
                    beats_per_chord=4
                )
                QMessageBox.information(
                    self,
                    "MIDI Exported Successfully",
                    f"MIDI Progression saved to:\n{filepath}\n\nYou can drag this file directly into FL Studio, Ableton Live, Logic Pro, or Cubase!"
                )
            except Exception as e:
                QMessageBox.warning(self, "Export Error", f"Failed to export MIDI: {e}")

    def _create_sensory_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(self._heading("Sensory words"))
        desc = QLabel("Click any sensory word or metaphor to drop it straight into your lyrics:")
        desc.setProperty("modernHint", True)
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self.sensory_category_combo = PlainCombo()
        self.sensory_category_combo.addItems(list(SENSORY_CATEGORIES.keys()))
        self.sensory_category_combo.currentTextChanged.connect(self._on_sensory_category_changed)
        layout.addWidget(self.sensory_category_combo)

        self.sensory_desc = QLabel()
        self.sensory_desc.setWordWrap(True)
        layout.addWidget(self.sensory_desc)

        self.sensory_scroll = QScrollArea()
        self.sensory_scroll.setWidgetResizable(True)

        self.sensory_content_widget = QWidget()
        self.sensory_content_layout = QVBoxLayout(self.sensory_content_widget)
        self.sensory_content_layout.setContentsMargins(8, 8, 8, 8)
        self.sensory_content_layout.setSpacing(10)
        self.sensory_scroll.setWidget(self.sensory_content_widget)
        layout.addWidget(self.sensory_scroll, stretch=1)

        self._on_sensory_category_changed(self.sensory_category_combo.currentText())
        return widget

    def _on_sensory_category_changed(self, name: str):
        while self.sensory_content_layout.count():
            item = self.sensory_content_layout.takeAt(0)
            stale = [item.widget()] if item.widget() else []
            while item.layout() and item.layout().count():
                stale.append(item.layout().takeAt(0).widget())
            for w in stale:
                w.hide()  # deletion is deferred; without this the old words flash over the new ones
                w.deleteLater()

        info = SENSORY_CATEGORIES.get(name)
        if not info:
            return

        self.sensory_desc.setText(info.get("description", ""))

        word_qss = button_qss(self.theme, font=12, pad="4px 8px", extra="text-align: left;")
        for heading, words in (("English", info.get("words_en", [])), ("Khmer", info.get("words_km", []))):
            lbl = QLabel(heading)
            lbl.setStyleSheet(text_qss(self.theme, "section"))
            self.sensory_content_layout.addWidget(lbl)
            grid = QGridLayout()
            grid.setSpacing(4)
            for i, word in enumerate(words):
                btn = QPushButton(word)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(word_qss)
                btn.clicked.connect(lambda _, w=word: self.insert_text_requested.emit(f" {w} "))
                grid.addWidget(btn, i // 2, i % 2)
            self.sensory_content_layout.addLayout(grid)
        self.sensory_content_layout.addStretch()

    def _on_progression_changed(self, name: str):
        from app.chord_engine import AudioChordSynthesizer
        info = CHORD_PROGRESSIONS.get(name)
        if info:
            self.prog_desc.setText(f"{info.get('description')} ({info.get('mood')})")
            chords = info.get("chords_in_c", [])
            chord_str = " - ".join(f"[{c}]" for c in chords)
            self.prog_chords.setText(f"Chords (in C): {chord_str}")

            # Rebuild clickable chord pills
            while self.chord_buttons_layout.count():
                item = self.chord_buttons_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

            chord_qss = button_qss(self.theme, font=12, pad="4px 6px")
            for chord in chords:
                c_btn = QPushButton(chord)
                c_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                c_btn.setToolTip(f"Click to audition chord {chord} on piano")
                c_btn.setStyleSheet(chord_qss)
                c_btn.clicked.connect(lambda _, ch=chord: AudioChordSynthesizer.play_chord(ch))
                self.chord_buttons_layout.addWidget(c_btn)

    def _insert_selected_chords(self):
        name = self.prog_combo.currentText()
        info = CHORD_PROGRESSIONS.get(name)
        if info:
            chord_str = " ".join(f"[{c}]" for c in info.get("chords_in_c", []))
            self.insert_text_requested.emit(f"\n{chord_str}\n")

    def _on_vocal_range_changed(self, name: str):
        info = VOCAL_RANGES.get(name)
        if info:
            keys = ", ".join(info.get("recommended_keys", []))
            artists = info.get("artists", "")
            self.vocal_range_info.setText(f"Range: {info.get('range')}\nRecommended Keys: {keys}\nNotable Artists: {artists}")

    def _create_rhyme_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(self._heading("Find rhymes"))
        input_row = QHBoxLayout()
        self.rhyme_input = QLineEdit()
        self.rhyme_input.setPlaceholderText("Enter word (e.g. night, ocean, fire)...")
        self.rhyme_input.returnPressed.connect(self._on_find_rhymes)
        input_row.addWidget(self.rhyme_input)

        self.btn_find_rhyme = QPushButton("Search")
        self.btn_find_rhyme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_find_rhyme.clicked.connect(self._on_find_rhymes)
        input_row.addWidget(self.btn_find_rhyme)
        layout.addLayout(input_row)

        # 1-Click English Songwriting Rhyme Families (Instant Offline + Studio Lookup)
        chips_row = QHBoxLayout()
        chips_row.setSpacing(4)
        self.rhyme_chip_btns = []
        for r_label, r_word in [("night", "night"), ("heart", "heart"), ("fire", "fire"), ("rain", "rain"), ("dream", "dream")]:
            c_btn = QPushButton(r_label)
            c_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            c_btn.setToolTip(f"Instant English perfect, slant & 2-syllable rhymes for '{r_word}'")
            c_btn.clicked.connect(lambda _, w=r_word: self._load_instant_english_rhyme(w))
            chips_row.addWidget(c_btn)
            self.rhyme_chip_btns.append(c_btn)
        layout.addLayout(chips_row)

        self.rhyme_output = QTextEdit()
        self.rhyme_output.setReadOnly(True)
        self.rhyme_output.setPlaceholderText("Rhyme results categorized into Perfect, Slant, and Multi-syllabic will appear here...")
        layout.addWidget(self.rhyme_output)
        self._load_instant_english_rhyme("night", set_input=False)

        rhyme_btn_row = QHBoxLayout()
        self.btn_insert_rhyme = QPushButton("Insert at cursor")
        self.btn_insert_rhyme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert_rhyme.setToolTip("Insert selected rhyme word directly at editor cursor")
        self.btn_insert_rhyme.clicked.connect(self._insert_rhyme_selection)
        rhyme_btn_row.addWidget(self.btn_insert_rhyme)

        self.btn_copy_rhyme = QPushButton("Copy")
        self.btn_copy_rhyme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_rhyme.setToolTip("Copy selected rhyme word to clipboard")
        self.btn_copy_rhyme.clicked.connect(self._copy_rhyme_selection)
        rhyme_btn_row.addWidget(self.btn_copy_rhyme)

        layout.addLayout(rhyme_btn_row)

        return widget

    def _create_suno_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(self._heading("Style prompt for Suno and Udio"))

        # Target Engine Mode Selector
        engine_row = QHBoxLayout()
        engine_row.addWidget(QLabel("Engine"))
        self.combo_suno_engine = PlainCombo()
        self.combo_suno_engine.addItems([
            "Suno AI v6 Pro (1000 Chars)",
            "Suno AI v5 / v4.5 (1000 Chars)",
            "Suno AI v4 / v3.5 (200 Chars)",
            "Suno AI v3 (120 Chars)",
            "Udio AI v1.5 / v2 (350 Chars)"
        ])
        self.combo_suno_engine.currentIndexChanged.connect(self._on_suno_engine_changed)
        engine_row.addWidget(self.combo_suno_engine)
        layout.addLayout(engine_row)

        desc = QLabel("Generates optimized style tags, BPM, and vocal cues formatted for Suno & Udio.")
        desc.setProperty("modernHint", True)
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self.btn_gen_suno = QPushButton("Generate style prompt")
        self.btn_gen_suno.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_gen_suno.clicked.connect(lambda: self.suno_prompt_requested.emit())
        layout.addWidget(self.btn_gen_suno)

        # Output Box with Live Character Gauge
        gauge_row = QHBoxLayout()
        gauge_row.addWidget(QLabel("Style prompt"))
        gauge_row.addStretch()
        self.lbl_suno_chars = QLabel("0 / 1000")
        gauge_row.addWidget(self.lbl_suno_chars)
        layout.addLayout(gauge_row)

        self.suno_output = QTextEdit()
        self.suno_output.setReadOnly(False) # Allow editing
        self.suno_output.textChanged.connect(self._update_suno_gauge)
        self.suno_output.setPlaceholderText("AI music prompt, style tags, and instrumental direction will generate here...")
        layout.addWidget(self.suno_output)

        self.btn_copy_suno = btn_copy_suno = QPushButton("Copy style")
        btn_copy_suno.clicked.connect(self._copy_suno_text)
        layout.addWidget(btn_copy_suno)

        return widget

    def _on_suno_engine_changed(self, idx: int):
        self._update_suno_gauge()

    def _update_suno_gauge(self):
        text = self.suno_output.toPlainText().strip()
        cnt = len(text)
        idx = getattr(self, "combo_suno_engine", None)
        limit = 1000
        if idx:
            engine_text = self.combo_suno_engine.currentText()
            m = re.search(r"(\d+)\s*(?:chars|c\b)", engine_text, re.IGNORECASE) or re.search(r"\((\d+)", engine_text)
            if m:
                limit = int(m.group(1))

        self.lbl_suno_chars.setText(f"{cnt} / {limit}")
        tone = "bad" if cnt > limit else "warn" if cnt > limit * 0.85 else "neutral"
        self.lbl_suno_chars.setStyleSheet(badge_qss(self.theme, tone))

    def _create_vocal_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        layout.addWidget(self._heading("Hear the cadence"))
        desc = QLabel("Audition lyrical cadence and syllable flow out loud to check rhythm before recording.")
        desc.setProperty("modernHint", True)
        desc.setWordWrap(True)
        layout.addWidget(desc)

        # Voice selection
        layout.addWidget(QLabel("Voice"))
        self.voice_combo = PlainCombo()
        voices = self.vocal_player.get_available_voices()
        self.voice_combo.addItems(voices)
        layout.addWidget(self.voice_combo)

        # Cadence Rate Slider
        layout.addWidget(QLabel("Speed"))
        rate_row = QHBoxLayout()
        self.rate_slider = QSlider(Qt.Orientation.Horizontal)
        self.rate_slider.setRange(-5, 5)
        self.rate_slider.setValue(0)
        self.rate_label = QLabel("Normal")
        self.rate_slider.valueChanged.connect(self._on_rate_slider_changed)
        rate_row.addWidget(self.rate_slider)
        rate_row.addWidget(self.rate_label)
        layout.addLayout(rate_row)

        # Playback controls
        btn_row = QHBoxLayout()
        self.btn_play = QPushButton("Read lyrics aloud")
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause = QPushButton("Pause")
        self.btn_stop = QPushButton("Stop")

        btn_row.addWidget(self.btn_play)
        btn_row.addWidget(self.btn_pause)
        btn_row.addWidget(self.btn_stop)
        layout.addLayout(btn_row)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        layout.addWidget(self.progress_bar)

        self.vocal_status = QLabel("Ready to audition")
        self.vocal_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.vocal_status)

        self.btn_open_scratch_vocal = QPushButton("Scratch vocal studio…")
        self.btn_open_scratch_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_scratch_vocal.clicked.connect(self._open_scratch_vocalist_dialog)
        layout.addWidget(self.btn_open_scratch_vocal)

        # In-App Microphone Melody Recorder Box
        rec_box = QGroupBox("Record a melody idea")
        rec_layout = QVBoxLayout(rec_box)
        rec_layout.setSpacing(6)

        rec_desc = QLabel("Sing or hum melody ideas directly into your mic:")
        rec_desc.setProperty("modernHint", True)
        rec_desc.setWordWrap(True)
        rec_layout.addWidget(rec_desc)

        rec_btn_row = QHBoxLayout()
        self.btn_mic_rec = QPushButton("Record")
        self.btn_mic_rec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mic_rec.clicked.connect(self._toggle_mic_recording)

        self.btn_play_take = QPushButton("Play take")
        self.btn_play_take.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_take.setEnabled(False)
        self.btn_play_take.clicked.connect(self._play_scratch_take)

        rec_btn_row.addWidget(self.btn_mic_rec)
        rec_btn_row.addWidget(self.btn_play_take)
        rec_layout.addLayout(rec_btn_row)

        self.lbl_rec_timer = QLabel("00:00")
        rec_layout.addWidget(self.lbl_rec_timer)

        self.lbl_rec_status = QLabel("Ready to record voice scratchpad")
        self.lbl_rec_status.setWordWrap(True)
        rec_layout.addWidget(self.lbl_rec_status)

        layout.addWidget(rec_box)

        layout.addStretch()
        return widget

    def _connect_signals(self):
        self.btn_play.clicked.connect(self._on_play_clicked)
        self.btn_pause.clicked.connect(self.vocal_player.pause)
        self.btn_stop.clicked.connect(self.vocal_player.stop)

        self.vocal_player.state_changed.connect(self._on_playback_state)
        self.vocal_player.progress_changed.connect(self._on_playback_progress)
        self.vocal_player.generation_finished.connect(lambda _: self.vocal_status.setText("Auditioning vocal cadence..."))
        self.vocal_player.error_occurred.connect(lambda err: self.vocal_status.setText(f"Vocal Error: {err}"))

        # Melody recorder signals
        self.melody_recorder.recording_tick.connect(self._on_rec_tick)
        self.melody_recorder.recording_stopped.connect(self._on_rec_stopped)
        self.melody_recorder.error_occurred.connect(lambda err: self.lbl_rec_status.setText(f"Mic Error: {err}"))

    def _toggle_mic_recording(self):
        if not self.melody_recorder.is_recording:
            started = self.melody_recorder.start_recording()
            if started:
                self.btn_mic_rec.setText("Stop recording")
                self._style_record_button()
                self.lbl_rec_status.setText("Recording from microphone... Sing or hum melody")
                self.btn_play_take.setEnabled(False)
        else:
            self.melody_recorder.stop_recording("LyricScratch")
            self.btn_mic_rec.setText("Record")
            self._style_record_button()
            self.btn_play_take.setEnabled(True)

    def _play_scratch_take(self):
        self.melody_recorder.play_last_take()
        self.lbl_rec_status.setText("Playing back recorded scratch take...")

    def _on_rec_tick(self, seconds: int):
        mins = seconds // 60
        secs = seconds % 60
        self.lbl_rec_timer.setText(f"Recording {mins:02d}:{secs:02d}")

    def _on_rec_stopped(self, path: str):
        from pathlib import Path
        self.lbl_rec_timer.setText("Take saved")
        self.lbl_rec_status.setText(f"Saved: {Path(path).name}")

    def _load_instant_english_rhyme(self, word: str, set_input: bool = True):
        w = word.strip().lower()
        if set_input and hasattr(self, "rhyme_input"):
            self.rhyme_input.setText(w)
        bank = {
            "night": (
                "Rhymes for 'NIGHT'\n\n"
                "• 1-Syllable Perfect:\n  light, bright, sight, flight, height, tight, white, fight, right\n\n"
                "• 2-Syllable & Compound:\n  midnight, spotlight, street-light, starlight, ignite, rewrite, satellite\n\n"
                "• Modern Pop Slant Rhymes:\n  time, mind, eyes, alive, drive, skyline,goodbye, high\n\n"
                "• Songwriting Line Ideas:\n  - 'Dancing in the dashboard light'\n  - 'Every satellite burning through the night'"
            ),
            "heart": (
                "Rhymes for 'HEART'\n\n"
                "• 1-Syllable Perfect:\n  start, part, art, chart, spark, dark, mark,jar\n\n"
                "• 2-Syllable & Compound:\n  apart, restart, depart, sweetheart, outsmart, landmark\n\n"
                "• Modern Pop Slant Rhymes:\n  hard, scars, stars, arms, guards, car, far,yards\n\n"
                "• Songwriting Line Ideas:\n  - 'Tearing all the paper maps apart'\n  - 'Waiting for a spark inside the dark'"
            ),
            "fire": (
                "Rhymes for 'FIRE'\n\n"
                "• 1-Syllable / 2-Syllable Perfect:\n  higher, wire, choir, liar, tire, flyer,spire\n\n"
                "• Multi-Syllabic:\n  desire, inspire, empire, entire, amplifier,live-wire\n\n"
                "• Modern Pop Slant Rhymes:\n  lighter, brighter, fighter, night-time,skyline,alive\n\n"
                "• Songwriting Line Ideas:\n  - 'Walking on a high-voltage wire'\n  - 'Building up a neon empire'"
            ),
            "rain": (
                "Rhymes for 'RAIN'\n\n"
                "• 1-Syllable Perfect:\n  pain, train, lane, chain, stain, glass-pane,vein, gain\n\n"
                "• 2-Syllable & Compound:\n  champagne, remain, explain, refrain,hurricane,windowpane\n\n"
                "• Modern Pop Slant Rhymes:\n  name, flame, game, late, fade, waves,change,stay\n\n"
                "• Songwriting Line Ideas:\n  - 'Tracing your name on the windowpane'\n  - 'Last night train out of the pouring rain'"
            ),
            "dream": (
                "Rhymes for 'DREAM'\n\n"
                "• 1-Syllable Perfect:\n  stream, beam, gleam, seam, team, scream,scheme,steam\n\n"
                "• 2-Syllable & Compound:\n  daydream, mainstream, extreme, redeem,high-beam,redeem\n\n"
                "• Modern Pop Slant Rhymes:\n  breathe,free,deep,sleep,street,believe,seen,green\n\n"
                "• Songwriting Line Ideas:\n  - 'Caught inside a silver headlight beam'\n  - 'Nothing is as quiet as it seems'"
            ),
        }
        if w in bank:
            self.rhyme_output.setPlainText(bank[w])
            return True
        return False

    def _on_find_rhymes(self):
        word = self.rhyme_input.text().strip()
        if word:
            if self._load_instant_english_rhyme(word, set_input=False):
                return
            self.rhyme_output.setText("Searching rhymes & cadences with Gemini...")
            self.rhyme_requested.emit(word)

    def set_rhyme_results(self, text: str):
        self.rhyme_output.setText(text)

    def set_suno_results(self, text: str):
        self.suno_output.setText(text)
        self._update_suno_gauge()

    def _insert_rhyme_selection(self):
        sel = self.rhyme_output.textCursor().selectedText()
        if not sel:
            sel = self.rhyme_output.toPlainText().strip()
        if sel:
            clean_word = sel.strip("•- \t\r\n:;,")
            if clean_word:
                self.insert_text_requested.emit(f" {clean_word} ")

    def _copy_rhyme_selection(self):
        sel = self.rhyme_output.textCursor().selectedText()
        if not sel:
            sel = self.rhyme_output.toPlainText()
        if sel:
            QApplication.clipboard().setText(sel)

    def _copy_suno_text(self):
        text = self.suno_output.toPlainText()
        if text:
            QApplication.clipboard().setText(text)

    def _on_rate_slider_changed(self, val: int):
        if val == 0:
            self.rate_label.setText("Normal")
        elif val > 0:
            self.rate_label.setText(f"+{val}")
        else:
            self.rate_label.setText(str(val))

    def _on_play_clicked(self):
        if hasattr(self, "get_lyrics_func") and self.get_lyrics_func:
            lyrics = self.get_lyrics_func()
            if not lyrics.strip():
                self.vocal_status.setText("No lyrics available to audition.")
                return
            self.vocal_status.setText("Synthesizing vocal cadence...")
            voice_idx = self.voice_combo.currentIndex()
            rate = self.rate_slider.value()
            self.vocal_player.synthesize_and_play(lyrics, voice_index=voice_idx, rate=rate)

    def _on_playback_state(self, is_playing: bool):
        if is_playing:
            self.btn_play.setText("Playing…")
            self.vocal_status.setText("Playing vocal audition...")
        else:
            self.btn_play.setText("Read lyrics aloud")
            self.vocal_status.setText("Ready to audition")

    def _on_playback_progress(self, pos: int, dur: int):
        if dur > 0:
            pct = int((pos / dur) * 100)
            self.progress_bar.setValue(pct)
        else:
            self.progress_bar.setValue(0)

    def _style_record_button(self):
        recording = self.btn_mic_rec.text() != "Record"
        self.btn_mic_rec.setStyleSheet(button_qss(self.theme, "stop" if recording else "danger"))

    def apply_theme(self, theme_or_dark=True):
        t = get_theme(theme_or_dark)
        self.theme = t
        self.is_dark = t["is_dark"]
        self.tabs.setStyleSheet(f"QTabWidget::pane {{ background: transparent; border: none; border-top: 1px solid {t['border']}; border-radius: 0; }}"
            "QTabBar::tab { padding: 7px 8px; margin: 0px; font-size: 13px; }")

        outline = button_qss(t)
        for btn in (self.btn_play_synth, self.btn_stop_synth, self.btn_export_midi, self.btn_open_soundboard,
                    self.btn_insert_rhyme, self.btn_copy_rhyme, self.btn_copy_suno, self.btn_pause, self.btn_stop,
                    self.btn_open_scratch_vocal, self.btn_play_take):
            btn.setStyleSheet(outline)
        for btn in (self.btn_gen_suno, self.btn_play, self.btn_find_rhyme):
            btn.setStyleSheet(button_qss(t, "primary"))
        for btn in self.rhyme_chip_btns:
            btn.setStyleSheet(button_qss(t, font=12, pad="3px 6px"))
        self._style_record_button()

        for combo in (self.prog_combo, self.vocal_range_combo, self.sensory_category_combo,
                      self.combo_suno_engine, self.voice_combo, self.rhyme_input):
            combo.setStyleSheet(field_qss(t, pad="4px 8px"))
        for lbl in (self.prog_desc, self.vocal_range_info, self.sensory_desc, self.vocal_status,
                    self.lbl_rec_timer, self.lbl_rec_status, self.rate_label):
            lbl.setStyleSheet(text_qss(t, "hint"))
        self.rate_label.setMinimumWidth(48)
        self.prog_chords.setStyleSheet(text_qss(t, "section"))
        self.sensory_scroll.setStyleSheet(
            f"QScrollArea {{ background: {t['bg_card_alt']}; border: 1px solid {t['border']}; border-radius: 6px; }}")
        self.sensory_content_widget.setStyleSheet("background: transparent;")

        self._update_suno_gauge()
        self._on_progression_changed(self.prog_combo.currentText())
        self._on_sensory_category_changed(self.sensory_category_combo.currentText())

    def _open_chord_soundboard_dialog(self):
        from app.ui.chord_soundboard_view import ChordSoundboardDialog
        lyrics = self.get_lyrics_func() if hasattr(self, "get_lyrics_func") and self.get_lyrics_func else ""
        dlg = ChordSoundboardDialog(self, is_dark=self.is_dark, initial_lyrics=lyrics)
        dlg.chord_inserted.connect(lambda c: self.insert_text_requested.emit(f" {c} "))
        dlg.exec()

    def _open_scratch_vocalist_dialog(self):
        from app.ui.scratch_vocalist_dialog import ScratchVocalistDialog
        lyrics = self.get_lyrics_func() if hasattr(self, "get_lyrics_func") and self.get_lyrics_func else ""
        dlg = ScratchVocalistDialog(self, is_dark=self.is_dark, lyrics=lyrics)
        dlg.exec()
