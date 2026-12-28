"""
Interactive Chord Progression Soundboard & Live Harmonizer Dialog.
Features high-fidelity multi-instrument auditioning (Piano, Rhodes, Guitar, Synth),
Diatonic Pad Matrix, Progression Looper, and Song Chord Ribbon.
"""

from PyQt6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QComboBox, QSlider, QScrollArea, QGridLayout,
    QGroupBox, QMessageBox
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from typing import List
from app.chord_soundboard import ChordSoundboardSynthesizer, SEMITONES_SHARP
from app.chord_engine import CHORD_PROGRESSIONS
from app.ui.styles import get_theme
from app.ui.ui_kit import PlainCombo, set_icon, set_kind, set_role


class ChordSoundboardDialog(QDialog):
    chord_inserted = pyqtSignal(str) # Chord token like '[Am]'

    BUTTON_ICONS = {
        "btn_play_loop": "play",
    }

    def __init__(self, parent=None, is_dark: bool = True, initial_lyrics: str = ""):
        super().__init__(parent)
        self.is_dark = is_dark
        self.initial_lyrics = initial_lyrics
        self.setWindowTitle("Interactive Chord Progression Player & Soundboard")
        self.resize(840, 680)
        self.setMinimumSize(780, 600)

        # Progression looper state
        self.loop_timer = QTimer(self)
        self.loop_timer.timeout.connect(self._on_loop_tick)
        self.loop_chords: List[str] = []
        self.loop_index = 0
        self.is_looping = False

        self._init_ui()
        self.apply_theme(self.is_dark)
        screen = self.screen().availableGeometry().height() - 60
        self.resize(900, min(max(self.height(), self.sizeHint().height()), screen))
        self._refresh_diatonic_pads()
        self._refresh_song_chords()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(14)

        # Header Title and Description
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        self.lbl_title = QLabel("Interactive Chord Soundboard & Progression Player")
        set_role(self.lbl_title, "title")
        self.lbl_subtitle = QLabel("Audition chords in real-time with studio instruments, build progressions, and insert into your lyrics.")
        set_role(self.lbl_subtitle, "hint")
        title_box.addWidget(self.lbl_title)
        title_box.addWidget(self.lbl_subtitle)
        header_row.addLayout(title_box)
        header_row.addStretch()
        main_layout.addLayout(header_row)

        # Controls Bar: Key, Scale, Instrument, Strum Style, Tempo
        controls_group = QGroupBox("Soundboard Configuration")
        c_layout = QHBoxLayout(controls_group)
        c_layout.setContentsMargins(12, 12, 12, 12)
        c_layout.setSpacing(14)

        # 1. Key
        key_box = QVBoxLayout()
        lbl_key = QLabel("Root Key:")
        set_role(lbl_key, "field")
        self.combo_key = PlainCombo()
        self.combo_key.addItems(SEMITONES_SHARP)
        self.combo_key.setCurrentText("C")
        self.combo_key.currentTextChanged.connect(self._refresh_diatonic_pads)
        key_box.addWidget(lbl_key)
        key_box.addWidget(self.combo_key)
        c_layout.addLayout(key_box)

        # 2. Scale
        scale_box = QVBoxLayout()
        lbl_scale = QLabel("Scale / Mode:")
        set_role(lbl_scale, "field")
        self.combo_scale = PlainCombo()
        self.combo_scale.addItems(["Major", "Natural Minor"])
        self.combo_scale.currentTextChanged.connect(self._refresh_diatonic_pads)
        scale_box.addWidget(lbl_scale)
        scale_box.addWidget(self.combo_scale)
        c_layout.addLayout(scale_box)

        # 3. Instrument
        inst_box = QVBoxLayout()
        lbl_inst = QLabel("Instrument:")
        set_role(lbl_inst, "field")
        self.combo_inst = PlainCombo()
        self.combo_inst.addItem("🎹 Acoustic Grand Piano", "acoustic_piano")
        self.combo_inst.addItem("⚡ Electric Rhodes", "electric_rhodes")
        self.combo_inst.addItem("🎸 Acoustic Guitar Strum", "acoustic_guitar")
        self.combo_inst.addItem("🌌 Lush Synth Pad", "synth_pad")
        inst_box.addWidget(lbl_inst)
        inst_box.addWidget(self.combo_inst)
        c_layout.addLayout(inst_box)

        # 4. Strum Style
        style_box = QVBoxLayout()
        lbl_style = QLabel("Strum Style:")
        set_role(lbl_style, "field")
        self.combo_style = PlainCombo()
        self.combo_style.addItem("Sustained Pad", "sustained")
        self.combo_style.addItem("Arpeggio Up", "arpeggio_up")
        self.combo_style.addItem("Down Strum", "strum_down")
        style_box.addWidget(lbl_style)
        style_box.addWidget(self.combo_style)
        c_layout.addLayout(style_box)

        main_layout.addWidget(controls_group)

        # Diatonic Pads Grid Group
        self.pads_group = QGroupBox("Diatonic Chord Matrix (Click to Audition, Right-Click to Insert)")
        self.pads_layout = QGridLayout(self.pads_group)
        self.pads_layout.setContentsMargins(14, 16, 14, 16)
        self.pads_layout.setSpacing(10)
        main_layout.addWidget(self.pads_group)

        # Song Chords Ribbon (extracted from current lyrics)
        self.song_chords_group = QGroupBox("Chords Found in Current Song Lyrics")
        sc_layout = QVBoxLayout(self.song_chords_group)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(8)

        self.ribbon_row = QHBoxLayout()
        self.ribbon_row.setSpacing(8)
        self.ribbon_container = QWidget()
        set_role(self.ribbon_container, "clear")
        self.ribbon_container.setLayout(self.ribbon_row)

        sc_scroll = QScrollArea()
        sc_scroll.setWidgetResizable(True)
        set_role(sc_scroll, "clear")
        sc_scroll.setWidget(self.ribbon_container)
        sc_scroll.setFixedHeight(64)
        sc_layout.addWidget(sc_scroll)
        main_layout.addWidget(self.song_chords_group)

        # Progression Looper & Presets Bar
        loop_group = QGroupBox("Progression Sequencer && Looper")
        l_layout = QHBoxLayout(loop_group)
        l_layout.setContentsMargins(12, 12, 12, 12)
        l_layout.setSpacing(12)

        # Preset progression dropdown
        p_box = QVBoxLayout()
        lbl_preset = QLabel("Formula Preset:")
        set_role(lbl_preset, "field")
        self.combo_presets = PlainCombo()
        self.combo_presets.addItems(list(CHORD_PROGRESSIONS.keys()))
        self.combo_presets.currentTextChanged.connect(self._on_preset_selected)
        p_box.addWidget(lbl_preset)
        p_box.addWidget(self.combo_presets)
        l_layout.addLayout(p_box, stretch=2)

        # BPM Slider
        bpm_box = QVBoxLayout()
        self.lbl_bpm = QLabel("Tempo: 120 BPM")
        set_role(self.lbl_bpm, "field")
        self.slider_bpm = QSlider(Qt.Orientation.Horizontal)
        self.slider_bpm.setRange(50, 180)
        self.slider_bpm.setValue(120)
        self.slider_bpm.valueChanged.connect(lambda v: self.lbl_bpm.setText(f"Tempo: {v} BPM"))
        bpm_box.addWidget(self.lbl_bpm)
        bpm_box.addWidget(self.slider_bpm)
        l_layout.addLayout(bpm_box, stretch=1)

        # Play / Stop Looper buttons
        btn_box = QHBoxLayout()
        btn_box.setSpacing(8)
        self.btn_play_loop = QPushButton("Play Loop")
        set_kind(self.btn_play_loop, "soft")
        self.btn_play_loop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_loop.setFixedHeight(36)
        set_kind(self.btn_play_loop, "soft")
        self.btn_play_loop.clicked.connect(self._toggle_loop)

        self.btn_insert_prog = QPushButton("Insert Chords")
        set_kind(self.btn_insert_prog, "primary")
        self.btn_insert_prog.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert_prog.setFixedHeight(36)
        self.btn_insert_prog.clicked.connect(self._insert_active_progression)

        btn_box.addWidget(self.btn_play_loop)
        btn_box.addWidget(self.btn_insert_prog)
        l_layout.addLayout(btn_box)

        main_layout.addWidget(loop_group)

        # Bottom Bar: Close button
        bottom_row = QHBoxLayout()
        bottom_row.addStretch()
        self.btn_close = QPushButton("Done")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setFixedWidth(100)
        self.btn_close.setFixedHeight(34)
        self.btn_close.clicked.connect(self.accept)
        bottom_row.addWidget(self.btn_close)
        main_layout.addLayout(bottom_row)

    def apply_theme(self, is_dark: bool):
        t = get_theme(is_dark)
        self.theme = t
        self.theme_key = t["id"]
        self.is_dark = t["is_dark"]
        for name, icon in self.BUTTON_ICONS.items():
            set_icon(getattr(self, name), icon, t)
        self._refresh_diatonic_pads()

    def _refresh_diatonic_pads(self):
        """Rebuild the interactive diatonic chord grid."""
        # Clear existing pads
        while self.pads_layout.count():
            item = self.pads_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()

        key = self.combo_key.currentText()
        scale = self.combo_scale.currentText()
        chords = ChordSoundboardSynthesizer.get_diatonic_chords(key, scale)

        col_count = 5
        for col in range(col_count):
            self.pads_layout.setColumnStretch(col, 1)
        for i, info in enumerate(chords):
            row = i // col_count
            col = i % col_count

            pad_btn = QPushButton()
            set_kind(pad_btn, "card")
            pad_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pad_btn.setFixedHeight(72)

            pad_btn.setText(f"{info['chord']}\n{info['roman']}\n{info['role']}")

            chord_symbol = info["chord"]
            pad_btn.clicked.connect(lambda _, c=chord_symbol: self._play_single_chord(c))

            # Context menu to insert
            pad_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            pad_btn.customContextMenuRequested.connect(lambda pos, c=chord_symbol: self.chord_inserted.emit(f"[{c}]"))

            self.pads_layout.addWidget(pad_btn, row, col)

    def _play_single_chord(self, chord_str: str):
        inst = self.combo_inst.currentData()
        strum = self.combo_style.currentData()
        ChordSoundboardSynthesizer.play_chord_async(chord_str, instrument=inst, duration=1.4, strum_style=strum)

    def _refresh_song_chords(self):
        """Populate the ribbon of chords found in the current lyrics."""
        while self.ribbon_row.count():
            item = self.ribbon_row.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()

        chords = ChordSoundboardSynthesizer.extract_chords_from_lyrics(self.initial_lyrics)
        if not chords:
            lbl_none = QLabel("No chords detected in lyrics yet (e.g. [Am], [F], [C], [G]). Add bracketed chords to audition them.")
            set_role(lbl_none, "hint")
            self.ribbon_row.addWidget(lbl_none)
            self.ribbon_row.addStretch()
            return

        for chord in chords:
            btn = QPushButton(f"{chord}")
            set_kind(btn, "small")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(34)
            btn.clicked.connect(lambda _, c=chord: self._play_single_chord(c))
            self.ribbon_row.addWidget(btn)

        self.ribbon_row.addStretch()

    def _on_preset_selected(self, preset_name: str):
        if preset_name in CHORD_PROGRESSIONS:
            self.loop_chords = CHORD_PROGRESSIONS[preset_name].get("chords_in_c", ["C", "G", "Am", "F"])
        else:
            self.loop_chords = ["C", "G", "Am", "F"]

    def _toggle_loop(self):
        if self.is_looping:
            self.loop_timer.stop()
            self.is_looping = False
            self.btn_play_loop.setText("Play Loop")
            set_kind(self.btn_play_loop, "soft")
            set_icon(self.btn_play_loop, "play", self.theme)
        else:
            preset = self.combo_presets.currentText()
            self._on_preset_selected(preset)
            if not self.loop_chords:
                return

            self.is_looping = True
            self.loop_index = 0
            bpm = self.slider_bpm.value()
            interval_ms = int((60.0 / bpm) * 2 * 1000) # 2 beats per chord
            self.loop_timer.start(interval_ms)
            self.btn_play_loop.setText("Stop Loop")
            set_kind(self.btn_play_loop, "stop")
            set_icon(self.btn_play_loop, "stop", self.theme)
            self._on_loop_tick()

    def _on_loop_tick(self):
        if not self.loop_chords:
            return
        chord = self.loop_chords[self.loop_index]
        self._play_single_chord(chord)
        self.loop_index = (self.loop_index + 1) % len(self.loop_chords)

    def _insert_active_progression(self):
        preset = self.combo_presets.currentText()
        chords = CHORD_PROGRESSIONS.get(preset, {}).get("chords_in_c", ["C", "G", "Am", "F"])
        chord_tags = " ".join(f"[{c}]" for c in chords)
        self.chord_inserted.emit(chord_tags)
        QMessageBox.information(self, "Chords Inserted", f"Appended {chord_tags} to your lyrics editor.")

    def closeEvent(self, event):
        if self.is_looping:
            self.loop_timer.stop()
        super().closeEvent(event)
