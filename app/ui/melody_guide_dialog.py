"""
AI Vocal Melody & Topline Pitch Guide Dialog.
Visual pitch roll and exporter for Standard Type 1 MIDI and MusicXML sheet music.
"""

import tempfile
from pathlib import Path
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QSlider, QGroupBox, QMessageBox, QFileDialog,
    QTableWidget, QTableWidgetItem, QHeaderView
)
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from app.vocal_melody_generator import (
    VocalToplineGenerator, SCALES, ROOT_TO_MIDI, MIDI_TO_NOTE_NAME
)
from app.ui.styles import get_theme
from app.ui.ui_kit import PlainCombo, set_icon, set_kind, set_role


class MelodyGuideDialog(QDialog):
    BUTTON_ICONS = {
        "btn_play_audio": "play", "btn_stop_audio": "stop", "btn_export_midi": "download", "btn_export_xml":
        "download",
    }

    def __init__(self, parent=None, is_dark: bool = True, lyrics: str = "", title: str = "Untitled Track", bpm: int = 120):
        super().__init__(parent)
        self.is_dark = is_dark
        self.lyrics = lyrics
        self.title = title
        self.bpm = bpm
        self.events = []
        self.temp_wav_path = None

        self.setWindowTitle(f"AI Vocal Melody & Topline Pitch Guide — {self.title}")
        self.resize(860, 680)
        self.setMinimumSize(800, 600)

        # Audio Player
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(0.85)

        self._init_ui()
        self.apply_theme(self.is_dark)
        self._generate_melody()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(14)

        # Header Title
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        self.lbl_title = QLabel("AI Vocal Melody & Topline Pitch Guide")
        set_role(self.lbl_title, "title")
        self.lbl_subtitle = QLabel(f"Generate vocal melodic contours matching syllable cadence for '{self.title}'. Export MIDI & MusicXML.")
        set_role(self.lbl_subtitle, "hint")
        title_box.addWidget(self.lbl_title)
        title_box.addWidget(self.lbl_subtitle)
        header_row.addLayout(title_box)
        header_row.addStretch()
        main_layout.addLayout(header_row)

        # Controls Bar: Key, Scale, Tempo
        ctrl_group = QGroupBox("Melody && Scale Settings")
        c_layout = QHBoxLayout(ctrl_group)
        c_layout.setContentsMargins(12, 12, 12, 12)
        c_layout.setSpacing(14)

        # Key
        key_box = QVBoxLayout()
        lbl_k = QLabel("Key:")
        set_role(lbl_k, "field")
        self.combo_key = PlainCombo()
        self.combo_key.addItems(list(ROOT_TO_MIDI.keys()))
        self.combo_key.setCurrentText("C")
        self.combo_key.currentTextChanged.connect(self._generate_melody)
        key_box.addWidget(lbl_k)
        key_box.addWidget(self.combo_key)
        c_layout.addLayout(key_box)

        # Scale
        scale_box = QVBoxLayout()
        lbl_s = QLabel("Musical Scale / Mode:")
        set_role(lbl_s, "field")
        self.combo_scale = PlainCombo()
        self.combo_scale.addItems(list(SCALES.keys()))
        self.combo_scale.setCurrentText("Major")
        self.combo_scale.currentTextChanged.connect(self._generate_melody)
        scale_box.addWidget(lbl_s)
        scale_box.addWidget(self.combo_scale)
        c_layout.addLayout(scale_box, stretch=1)

        # BPM Slider
        bpm_box = QVBoxLayout()
        self.lbl_bpm = QLabel(f"Tempo: {self.bpm} BPM")
        set_role(self.lbl_bpm, "field")
        self.slider_bpm = QSlider(Qt.Orientation.Horizontal)
        self.slider_bpm.setRange(60, 180)
        self.slider_bpm.setValue(self.bpm)
        self.slider_bpm.valueChanged.connect(self._on_bpm_changed)
        bpm_box.addWidget(self.lbl_bpm)
        bpm_box.addWidget(self.slider_bpm)
        c_layout.addLayout(bpm_box, stretch=1)

        main_layout.addWidget(ctrl_group)

        # Note Events Table / Visual Score
        table_group = QGroupBox("Syllable-to-Pitch Topline Score")
        t_layout = QVBoxLayout(table_group)
        t_layout.setContentsMargins(10, 10, 10, 10)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Section", "Syllable / Word", "Pitch Note", "Beat Position", "Duration"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        t_layout.addWidget(self.table)
        main_layout.addWidget(table_group, stretch=1)

        # Audio Player Bar
        audio_group = QGroupBox("Topline Melodic Audio Audition")
        a_layout = QHBoxLayout(audio_group)
        a_layout.setContentsMargins(12, 10, 12, 10)
        a_layout.setSpacing(12)

        self.btn_play_audio = QPushButton("Audition Melody")
        set_kind(self.btn_play_audio, "soft")
        self.btn_play_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_audio.setFixedHeight(36)
        self.btn_play_audio.clicked.connect(self._toggle_audio)

        self.btn_stop_audio = QPushButton("Stop")
        self.btn_stop_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_audio.setFixedHeight(36)
        self.btn_stop_audio.clicked.connect(self._stop_audio)

        self.lbl_audio_status = QLabel("Ready to audition")
        set_role(self.lbl_audio_status, "hint")

        a_layout.addWidget(self.btn_play_audio)
        a_layout.addWidget(self.btn_stop_audio)
        a_layout.addWidget(self.lbl_audio_status)
        a_layout.addStretch()
        main_layout.addWidget(audio_group)

        # Bottom Bar: DAW & Sheet Music Exports
        export_row = QHBoxLayout()
        export_row.setSpacing(10)

        self.btn_export_midi = QPushButton("Export MIDI (.mid)")
        set_kind(self.btn_export_midi, "primary")
        self.btn_export_midi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_midi.setFixedHeight(38)
        self.btn_export_midi.clicked.connect(self._export_midi_file)

        self.btn_export_xml = QPushButton("Export MusicXML Sheet (.musicxml)")
        self.btn_export_xml.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_xml.setFixedHeight(38)
        self.btn_export_xml.clicked.connect(self._export_musicxml_file)

        self.btn_close = QPushButton("Close")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setFixedHeight(38)
        self.btn_close.setFixedWidth(80)
        self.btn_close.clicked.connect(self.accept)

        export_row.addWidget(self.btn_export_midi)
        export_row.addWidget(self.btn_export_xml)
        export_row.addStretch()
        export_row.addWidget(self.btn_close)
        main_layout.addLayout(export_row)

    def apply_theme(self, is_dark: bool):
        t = get_theme(is_dark)
        self.theme = t
        self.theme_key = t["id"]
        self.is_dark = t["is_dark"]
        for name, icon in self.BUTTON_ICONS.items():
            set_icon(getattr(self, name), icon, t)

    def _on_bpm_changed(self, v: int):
        self.bpm = v
        self.lbl_bpm.setText(f"Tempo: {v} BPM")

    def _generate_melody(self):
        key = self.combo_key.currentText()
        scale = self.combo_scale.currentText()
        self.events = VocalToplineGenerator.generate_melody_events(self.lyrics, key=key, scale=scale, bpm=self.bpm)

        # Update table
        self.table.setRowCount(len(self.events))
        for row, ev in enumerate(self.events):
            semi = ev["midi"] % 12
            octave = (ev["midi"] // 12) - 1
            note_name = f"{MIDI_TO_NOTE_NAME[semi]}{octave}"

            self.table.setItem(row, 0, QTableWidgetItem(ev["section"]))
            self.table.setItem(row, 1, QTableWidgetItem(ev["syllable"]))
            self.table.setItem(row, 2, QTableWidgetItem(f"{note_name} (MIDI {ev['midi']})"))
            self.table.setItem(row, 3, QTableWidgetItem(f"Beat {ev['beat']:.1f}"))
            self.table.setItem(row, 4, QTableWidgetItem(f"{ev['duration_beats']} beats"))

        self.lbl_audio_status.setText(f"Generated {len(self.events)} topline notes.")

    def _toggle_audio(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.btn_play_audio.setText("Audition Melody")
            set_icon(self.btn_play_audio, "play", self.theme)
            return

        # Synthesize preview WAV
        if not self.temp_wav_path:
            out_dir = Path(tempfile.gettempdir()) / "worldlyric_topline"
            out_dir.mkdir(parents=True, exist_ok=True)
            self.temp_wav_path = str(out_dir / f"melody_preview_{abs(hash(self.title)) % 100000}.wav")

        VocalToplineGenerator.synthesize_preview_audio(self.events, self.temp_wav_path, bpm=self.bpm)
        self.player.setSource(QUrl.fromLocalFile(self.temp_wav_path))
        self.player.play()
        self.btn_play_audio.setText("Pause")
        set_icon(self.btn_play_audio, "pause", self.theme)
        self.lbl_audio_status.setText("Playing vocal topline guide...")

    def _stop_audio(self):
        self.player.stop()
        self.btn_play_audio.setText("Audition Melody")
        set_icon(self.btn_play_audio, "play", self.theme)
        self.lbl_audio_status.setText("Stopped")

    def _export_midi_file(self):
        if not self.events:
            QMessageBox.warning(self, "No Notes", "No vocal notes generated.")
            return

        safe_title = "".join(c for c in self.title if c.isalnum() or c in (" ", "-", "_")).strip()
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Export Standard MIDI Topline Guide",
            f"{safe_title}_Vocal_Topline.mid",
            "MIDI Files (*.mid);;All Files (*.*)"
        )
        if dest:
            try:
                VocalToplineGenerator.export_midi(self.events, dest, bpm=self.bpm, title=self.title)
                QMessageBox.information(self, "MIDI Exported", f"Successfully exported Type 1 MIDI with lyric events to:\n{dest}")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export MIDI: {e}")

    def _export_musicxml_file(self):
        if not self.events:
            QMessageBox.warning(self, "No Notes", "No vocal notes generated.")
            return

        safe_title = "".join(c for c in self.title if c.isalnum() or c in (" ", "-", "_")).strip()
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Export MusicXML Sheet Music",
            f"{safe_title}_Sheet_Music.musicxml",
            "MusicXML Files (*.musicxml *.xml);;All Files (*.*)"
        )
        if dest:
            try:
                VocalToplineGenerator.export_musicxml(self.events, dest, title=self.title, bpm=self.bpm)
                QMessageBox.information(self, "MusicXML Exported", f"Successfully exported sheet music to:\n{dest}\n\nOpen in MuseScore, Sibelius, or Dorico.")
            except Exception as e:
                QMessageBox.critical(self, "Export Error", f"Failed to export MusicXML: {e}")

    def closeEvent(self, event):
        self.player.stop()
        super().closeEvent(event)

