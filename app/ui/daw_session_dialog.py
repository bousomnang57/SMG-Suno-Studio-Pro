"""
Interactive Human Vocal Recording & DAW Session Pack Dialog.
Exports time-aligned 24-bit WAV Instrumental Backing, Isolated Guide Vocal,
optional 4-Stem DAW Pack, Tempo-Locked Click Track with Count-In, and a printable
Singer Lyric/BPM/Key Guide Sheet + Interactive Recording Checklist.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from app.daw_session_pack import DAW_TARGETS, DAWSessionPackExporter


class _DAWSessionExportWorker(QThread):
    progress_updated = pyqtSignal(int, str)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, kwargs: Dict):
        super().__init__()
        self.kwargs = dict(kwargs)

    def run(self):
        try:
            res = DAWSessionPackExporter.export_daw_session_pack(
                **self.kwargs,
                progress_callback=lambda p, m: self.progress_updated.emit(int(p), str(m)),
            )
            self.completed.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class DAWSessionPackDialog(QDialog):
    """Studio Dialog for Human Vocal Recording Checklist & 24-bit DAW Stem Session Export."""

    session_exported = pyqtSignal(dict)

    def __init__(
        self,
        parent=None,
        is_dark: bool = True,
        audio_path: str = "",
        title: str = "",
        artist: str = "SMG Studio",
        lyrics: str = "",
    ):
        super().__init__(parent)
        self.is_dark = is_dark
        self._audio_path = str(audio_path or "")
        self._last_session_dir = ""
        self._worker: Optional[_DAWSessionExportWorker] = None
        self._meta: Dict = {}

        self.setWindowTitle("🎤 Human Vocal Recording & DAW Session Pack Exporter")
        self.resize(1040, 670)
        self.setMinimumSize(900, 590)

        self._init_ui(title=title, artist=artist, lyrics=lyrics)
        self.apply_theme(self.is_dark)

        if self._audio_path and Path(self._audio_path).exists():
            self.load_audio_file(self._audio_path)

    def _init_ui(self, title: str, artist: str, lyrics: str):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header
        lbl_hdr = QLabel("🎤 Human Vocal Recording & DAW Session Pack")
        lbl_hdr.setStyleSheet("font-size: 16px; font-weight: 800;")
        lbl_sub = QLabel(
            "Turn any demo track into a real human-recorded studio session: exports 24-bit time-aligned "
            "Instrumental Backing, Guide Vocal, optional 4-Stems, BPM Click Track, and a Singer Guide Sheet."
        )
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 11px; color: #94a3b8;")
        root.addWidget(lbl_hdr)
        root.addWidget(lbl_sub)

        # Two-Column Body
        body = QHBoxLayout()
        body.setSpacing(14)

        # ── Left Column: Audio Source, Session Specs & Lyrics ──
        left = QVBoxLayout()
        left.setSpacing(7)

        src_row = QHBoxLayout()
        self.txt_audio = QLineEdit(self._audio_path)
        self.txt_audio.setPlaceholderText("Select demo audio (.wav / .mp3 / .flac)...")
        self.btn_browse_audio = QPushButton("📂 Audio...")
        self.btn_browse_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse_audio.clicked.connect(self._browse_audio)
        src_row.addWidget(self.txt_audio, stretch=1)
        src_row.addWidget(self.btn_browse_audio)
        left.addLayout(src_row)

        self.lbl_detected_meta = QLabel("🎧 Load an audio file to auto-detect BPM, Key, Sample Rate & Vocal Register.")
        self.lbl_detected_meta.setWordWrap(True)
        self.lbl_detected_meta.setStyleSheet(
            "font-size: 10.5px; font-weight: 700; color: #38bdf8; "
            "background: rgba(14, 116, 144, 0.22); border: 1px solid #0284c7; border-radius: 6px; padding: 6px 8px;"
        )
        left.addWidget(self.lbl_detected_meta)

        grid = QGridLayout()
        grid.setSpacing(6)
        grid.addWidget(QLabel("Song Title:"), 0, 0)
        self.txt_title = QLineEdit(title or (Path(self._audio_path).stem if self._audio_path else "Untitled Track"))
        grid.addWidget(self.txt_title, 0, 1, 1, 3)

        grid.addWidget(QLabel("Artist:"), 1, 0)
        self.txt_artist = QLineEdit(artist or "SMG Studio")
        grid.addWidget(self.txt_artist, 1, 1, 1, 3)

        grid.addWidget(QLabel("Target DAW:"), 2, 0)
        self.combo_daw = QComboBox()
        self.combo_daw.addItems(DAW_TARGETS)
        grid.addWidget(self.combo_daw, 2, 1, 1, 3)

        grid.addWidget(QLabel("BPM:"), 3, 0)
        self.spin_bpm = QSpinBox()
        self.spin_bpm.setRange(50, 200)
        self.spin_bpm.setValue(110)
        grid.addWidget(self.spin_bpm, 3, 1)

        grid.addWidget(QLabel("Key:"), 3, 2)
        self.txt_key = QLineEdit("C Major")
        grid.addWidget(self.txt_key, 3, 3)

        grid.addWidget(QLabel("Count-In:"), 4, 0)
        self.combo_count_in = QComboBox()
        self.combo_count_in.addItem("2-Bar Count-In (8 Beats — Aligned)", 2)
        self.combo_count_in.addItem("1-Bar Count-In (4 Beats — Aligned)", 1)
        self.combo_count_in.addItem("No Count-In (Start at Bar 1)", 0)
        grid.addWidget(self.combo_count_in, 4, 1, 1, 3)

        grid.addWidget(QLabel("Backing Vocal Cut:"), 5, 0)
        self.slider_vocal_cut = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_cut.setRange(65, 100)
        self.slider_vocal_cut.setValue(92)
        self.lbl_vocal_cut = QLabel("92%")
        self.slider_vocal_cut.valueChanged.connect(lambda v: self.lbl_vocal_cut.setText(f"{v}%"))
        grid.addWidget(self.slider_vocal_cut, 5, 1, 1, 2)
        grid.addWidget(self.lbl_vocal_cut, 5, 3)
        left.addLayout(grid)

        opt_row = QHBoxLayout()
        self.chk_click_track = QCheckBox("🥁 Export BPM Click Track")
        self.chk_click_track.setChecked(True)
        self.chk_4stems = QCheckBox("🎛️ Include 4-Stem Pack (Drums/Bass/Other/Vox)")
        self.chk_4stems.setChecked(True)
        opt_row.addWidget(self.chk_click_track)
        opt_row.addWidget(self.chk_4stems)
        left.addLayout(opt_row)

        left.addWidget(QLabel("📝 Singer Lyric & Cue Sheet (included in exported session guide):"))
        self.txt_lyrics = QPlainTextEdit()
        self.txt_lyrics.setPlaceholderText("[Verse 1]\nPaste your lyrics with [Verse] / [Chorus] markers here...")
        if lyrics:
            self.txt_lyrics.setPlainText(lyrics)
        left.addWidget(self.txt_lyrics, stretch=1)
        body.addLayout(left, stretch=6)

        # ── Right Column: Interactive Human Vocal Recording & DAW Checklist ──
        right_card = QFrame()
        right_card.setObjectName("checklistCard")
        right = QVBoxLayout(right_card)
        right.setContentsMargins(12, 10, 12, 10)
        right.setSpacing(6)

        lbl_ck_hdr = QLabel("✅ Interactive Studio Recording & Authorship Checklist")
        lbl_ck_hdr.setStyleSheet("font-size: 12.5px; font-weight: 800;")
        right.addWidget(lbl_ck_hdr)

        checklist_items = [
            "1. Match DAW tempo & sample rate to 24-bit WAV stems",
            "2. Drag Click + Backing + Guide Vocal onto Bar 1 Beat 1",
            "3. Use closed-back headphones (zero mic bleed)",
            "4. Set mic gain: -18 dBFS avg, under -6 dBFS peaks",
            "5. Record dry Lead Takes 1–3 (keep natural breaths)",
            "6. Record Chorus Doubles (L/R) + Harmonies & Ad-libs",
            "7. Mix: HPF 80 Hz, tame 300 Hz, light serial comp",
            "8. Optional: Overdub guitar/piano/bass/drums on stems",
            "9. Archive dry vocal WAVs, DAW session & lyrics",
        ]
        self.checklist_boxes: List[QCheckBox] = []
        for item_txt in checklist_items:
            cb = QCheckBox(item_txt)
            cb.stateChanged.connect(self._update_checklist_progress)
            right.addWidget(cb)
            self.checklist_boxes.append(cb)

        self.lbl_checklist_pct = QLabel("Session Readiness: 0 / 9 completed")
        self.lbl_checklist_pct.setStyleSheet("font-size: 11px; font-weight: 800; color: #34d399; padding-top: 4px;")
        right.addWidget(self.lbl_checklist_pct)
        right.addStretch(1)
        body.addWidget(right_card, stretch=5)
        root.addLayout(body, stretch=1)

        # Progress & Action Row
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(16)
        root.addWidget(self.progress_bar)

        self.lbl_status = QLabel("Ready to export 24-bit Human Vocal & DAW Session Pack.")
        self.lbl_status.setStyleSheet("font-size: 11px; font-weight: 700; color: #94a3b8;")
        root.addWidget(self.lbl_status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_export = QPushButton("📦 Export 24-bit DAW & Human Vocal Session Pack")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setFixedHeight(36)
        self.btn_export.clicked.connect(self._start_export)

        self.btn_open_folder = QPushButton("📂 Open Session Folder")
        self.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_folder.setFixedHeight(36)
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self._open_session_folder)

        self.btn_close = QPushButton("Close")
        self.btn_close.setFixedHeight(36)
        self.btn_close.setFixedWidth(80)
        self.btn_close.clicked.connect(self.accept)

        btn_row.addWidget(self.btn_export)
        btn_row.addWidget(self.btn_open_folder)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_close)
        root.addLayout(btn_row)

    def apply_theme(self, is_dark: bool):
        self.is_dark = is_dark
        bg = "#0f172a" if is_dark else "#f8fafc"
        card = "#1e293b" if is_dark else "#ffffff"
        txt = "#f8fafc" if is_dark else "#0f172a"
        border = "#334155" if is_dark else "#cbd5e1"
        self.setStyleSheet(f"""
            QDialog {{ background-color: {bg}; color: {txt}; }}
            QLabel, QCheckBox {{ color: {txt}; background: transparent; font-size: 11px; }}
            QFrame#checklistCard {{ background-color: {card}; border: 1px solid {border}; border-radius: 8px; }}
            QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{
                background-color: {bg}; color: {txt}; border: 1px solid {border};
                border-radius: 6px; padding: 4px 8px; font-size: 11px;
            }}
            QPushButton {{
                background-color: {card}; color: {txt}; border: 1px solid {border};
                border-radius: 6px; font-weight: 700; padding: 5px 12px; font-size: 11px;
            }}
            QPushButton:hover {{ border-color: #38bdf8; }}
        """)
        self.btn_export.setStyleSheet("background-color: #0284c7; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 16px;")
        self.btn_open_folder.setStyleSheet("background-color: #10b981; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 12px;")

    def _update_checklist_progress(self):
        done = sum(1 for cb in self.checklist_boxes if cb.isChecked())
        total = len(self.checklist_boxes)
        self.lbl_checklist_pct.setText(f"Session Readiness: {done} / {total} completed")

    def _browse_audio(self):
        fp, _ = QFileDialog.getOpenFileName(
            self, "Select Song Audio for DAW Vocal Session", "", "Audio Files (*.wav *.mp3 *.flac *.ogg *.m4a)"
        )
        if fp:
            self.load_audio_file(fp)

    def load_audio_file(self, audio_path: str) -> Dict:
        self._audio_path = str(audio_path)
        self.txt_audio.setText(self._audio_path)
        if not self.txt_title.text().strip() or self.txt_title.text().strip() == "Untitled Track":
            self.txt_title.setText(Path(self._audio_path).stem)
        try:
            self._meta = DAWSessionPackExporter.analyze_session_metadata(self._audio_path)
            self.spin_bpm.setValue(int(self._meta["bpm"]))
            self.txt_key.setText(str(self._meta["key"]))
            self.lbl_detected_meta.setText(
                f"🎧 {self._meta['bpm']} BPM • {self._meta['key']} • {self._meta['duration_str']} • "
                f"{self._meta['sample_rate']} Hz • Vocal: {self._meta['vocal_register']}"
            )
            return self._meta
        except Exception as exc:
            self.lbl_detected_meta.setText(f"⚠️ Could not analyze audio: {exc}")
            return {}

    def _start_export(self):
        if self._worker and self._worker.isRunning():
            return
        src = self.txt_audio.text().strip()
        if not src or not Path(src).exists():
            QMessageBox.warning(self, "No Audio Selected", "Please select a valid audio file first.")
            return
        default_out = str(Path.home() / ".lyric_ai_writer" / "exports")
        out_dir = QFileDialog.getExistingDirectory(self, "Select Output Folder for DAW Session Pack", default_out)
        if not out_dir:
            return

        self.btn_export.setEnabled(False)
        self.btn_export.setText("⏳ Exporting 24-bit DAW Session Pack...")
        self.progress_bar.setValue(5)

        kwargs = {
            "audio_path": src,
            "out_dir": out_dir,
            "title": self.txt_title.text().strip() or Path(src).stem,
            "artist": self.txt_artist.text().strip() or "SMG Studio",
            "lyrics": self.txt_lyrics.toPlainText(),
            "daw_target": self.combo_daw.currentText(),
            "vocal_suppress_pct": float(self.slider_vocal_cut.value()),
            "include_4stems": self.chk_4stems.isChecked(),
            "include_click_track": self.chk_click_track.isChecked(),
            "count_in_bars": int(self.combo_count_in.currentData() or 0),
            "bpm_override": int(self.spin_bpm.value()),
            "key_override": self.txt_key.text().strip(),
        }
        self._worker = _DAWSessionExportWorker(kwargs)
        self._worker.progress_updated.connect(self._on_progress)
        self._worker.completed.connect(self._on_completed)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, pct: int, msg: str):
        self.progress_bar.setValue(max(0, min(100, int(pct))))
        self.lbl_status.setText(msg)

    def _on_completed(self, res: dict):
        self.btn_export.setEnabled(True)
        self.btn_export.setText("📦 Export 24-bit DAW & Human Vocal Session Pack")
        self.progress_bar.setValue(100)
        self._last_session_dir = str(res.get("session_dir", ""))
        self.btn_open_folder.setEnabled(bool(self._last_session_dir and Path(self._last_session_dir).exists()))
        total = int(res.get("total_files", 0))
        self.lbl_status.setText(f"✅ Exported {total} files → {Path(self._last_session_dir).name}")
        self.session_exported.emit(res)
        self._open_session_folder()

    def _on_failed(self, err: str):
        self.btn_export.setEnabled(True)
        self.btn_export.setText("📦 Export 24-bit DAW & Human Vocal Session Pack")
        self.lbl_status.setText(f"❌ Export error: {err}")
        QMessageBox.critical(self, "DAW Session Export Error", err)

    def _open_session_folder(self):
        if self._last_session_dir and Path(self._last_session_dir).exists():
            try:
                os.startfile(self._last_session_dir)
            except Exception:
                pass

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            try:
                self._worker.requestInterruption()
                self._worker.wait(1500)
            except Exception:
                pass
        super().closeEvent(event)
