"""
Synced Lyrics dialog: time the lyrics to a real audio file and save .lrc / .srt.

Listens to the track (Whisper for English and most languages; sung-phrase timing for Khmer),
shows each line's time and how well it matched, lets the user fix any line by typing a time,
nudge everything with an offset, audition from a line, and save standard or word-level LRC
or SRT subtitles.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, QUrl, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QSplitter,
    QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from app import lyric_sync_engine as LS
from app.config import config_manager

_TIME_RE = re.compile(r"^\s*(?:(\d+):)?(\d+(?:\.\d+)?)\s*$")


def _fmt_time(t: float) -> str:
    m = int(max(0.0, t) // 60)
    return f"{m:02d}:{max(0.0, t) - 60 * m:05.2f}"


def _parse_time(text: str) -> Optional[float]:
    m = _TIME_RE.match(text or "")
    if not m:
        return None
    return int(m.group(1) or 0) * 60 + float(m.group(2))


class _SyncWorker(QThread):
    progress = pyqtSignal(float, str)
    finished_ok = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, audio_path: str, lyrics: str, language: Optional[str], model: str):
        super().__init__()
        self.audio_path, self.lyrics, self.language, self.model = audio_path, lyrics, language, model
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            res = LS.sync_lyrics(
                self.audio_path, self.lyrics, language=self.language, model_size=self.model,
                progress=lambda f, msg: self.progress.emit(float(f), str(msg)),
                cancelled=lambda: self._cancel,
            )
            self.finished_ok.emit(res)
        except Exception as exc:  # shown to the user in the dialog
            self.failed.emit(str(exc))


class LyricSyncDialog(QDialog):
    COL_TIME, COL_LINE, COL_MATCH, COL_HEARD = range(4)

    synced_file_saved = pyqtSignal(str)   # path of a saved .lrc

    def __init__(self, parent=None, audio_path: str = "", lyrics: str = "", title: str = "", artist: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Synced Lyrics: time your lyrics to the audio")
        self.resize(1080, 720)
        self.title = title or (Path(audio_path).stem.replace("_", " ") if audio_path else "")
        self.artist = artist
        self.result: Optional[LS.SyncResult] = None
        self.worker: Optional[_SyncWorker] = None
        self._filling = False

        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_out)

        root = QVBoxLayout(self)
        root.setSpacing(8)

        # Audio + options
        row = QHBoxLayout()
        row.addWidget(QLabel("Audio:"))
        self.txt_audio = QLineEdit(audio_path)
        self.txt_audio.setPlaceholderText("Choose the song's audio file (.wav / .mp3 / .flac)")
        row.addWidget(self.txt_audio, stretch=1)
        btn_browse = QPushButton("Browse…")
        btn_browse.clicked.connect(self._browse_audio)
        row.addWidget(btn_browse)
        root.addLayout(row)

        opt = QHBoxLayout()
        opt.addWidget(QLabel("Language:"))
        self.combo_lang = QComboBox()
        self.combo_lang.addItems(list(LS.LANGUAGE_CHOICES.keys()))
        self.combo_lang.setToolTip(
            "Auto-detect picks Khmer from the lyrics' script. Khmer is timed from the sung phrases\n"
            "(speech recognition cannot read sung Khmer), so check its lines by ear."
        )
        opt.addWidget(self.combo_lang)
        opt.addSpacing(10)
        opt.addWidget(QLabel("Accuracy:"))
        self.combo_model = QComboBox()
        self.combo_model.addItems(list(LS.MODEL_CHOICES.keys()))
        saved = str(config_manager.get("lyric_sync_model", "") or "")
        if saved in LS.MODEL_CHOICES:
            self.combo_model.setCurrentText(saved)
        self.combo_model.setToolTip("The speech model downloads once on first use (base ≈ 150 MB, small ≈ 480 MB).")
        opt.addWidget(self.combo_model)
        opt.addStretch(1)
        self.btn_sync = QPushButton("🎯 Sync to Audio")
        self.btn_sync.setObjectName("accentButton")
        self.btn_sync.setMinimumHeight(30)
        self.btn_sync.clicked.connect(self._start_sync)
        opt.addWidget(self.btn_sync)
        root.addLayout(opt)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        root.addWidget(self.progress)
        self.lbl_status = QLabel(self._idle_hint())
        self.lbl_status.setWordWrap(True)
        root.addWidget(self.lbl_status)

        # Lyrics (left) and timed result (right)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Lyrics (section tags like [Chorus] are skipped):"))
        self.txt_lyrics = QTextEdit()
        self.txt_lyrics.setPlainText(lyrics)
        self.txt_lyrics.setAcceptRichText(False)
        ll.addWidget(self.txt_lyrics)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("Timed lines (type a time to correct a line; amber = check by ear):"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Time", "Line", "Match", "Heard"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(self.COL_TIME, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(self.COL_LINE, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(self.COL_MATCH, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(self.COL_HEARD, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        hh.setStyleSheet("QHeaderView::section { font-weight: 600; font-size: 12px; }")
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(lambda r, c: self._play_from_row(r) if c != self.COL_TIME else None)
        rl.addWidget(self.table)
        split.addWidget(right)
        split.setSizes([330, 750])
        root.addWidget(split, stretch=1)

        # Offset, audition and save
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Offset:"))
        self.spin_offset = QDoubleSpinBox()
        self.spin_offset.setRange(-3.0, 3.0)
        self.spin_offset.setSingleStep(0.05)
        self.spin_offset.setDecimals(2)
        self.spin_offset.setSuffix(" s")
        self.spin_offset.setToolTip("Shift every line earlier (−) or later (+), e.g. if the audio will get a lead-in")
        self.spin_offset.valueChanged.connect(lambda _v: self._fill_table())
        bottom.addWidget(self.spin_offset)
        self.btn_play = QPushButton("▶ Play from line")
        self.btn_play.setToolTip("Play the audio from the selected line (or double-click a line)")
        self.btn_play.clicked.connect(lambda: self._play_from_row(self.table.currentRow()))
        bottom.addWidget(self.btn_play)
        btn_stop = QPushButton("■")
        btn_stop.setFixedWidth(32)
        btn_stop.clicked.connect(self.player.stop)
        bottom.addWidget(btn_stop)
        bottom.addStretch(1)
        self.chk_word_level = QCheckBox("Word-level LRC")
        self.chk_word_level.setToolTip("Adds <mm:ss.xx> word times for karaoke players that support enhanced LRC")
        bottom.addWidget(self.chk_word_level)
        self.btn_save_lrc = QPushButton("💾 Save .lrc")
        self.btn_save_lrc.clicked.connect(lambda: self._save("lrc"))
        bottom.addWidget(self.btn_save_lrc)
        self.btn_save_srt = QPushButton("💾 Save .srt")
        self.btn_save_srt.clicked.connect(lambda: self._save("srt"))
        bottom.addWidget(self.btn_save_srt)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)
        self._set_result_actions_enabled(False)

    # ── helpers ──
    @staticmethod
    def _idle_hint() -> str:
        if LS.is_asr_available():
            return "Choose the audio and press Sync. English and most languages are timed word by word; Khmer from the sung phrases."
        return ("Speech recognition is not installed, so timing comes from the sung phrases only (less exact). "
                "For word-accurate timing run: pip install faster-whisper")

    def _set_result_actions_enabled(self, on: bool):
        for w in (self.btn_save_lrc, self.btn_save_srt, self.btn_play, self.spin_offset, self.chk_word_level):
            w.setEnabled(on)
        if on and self.result is not None:
            self.chk_word_level.setEnabled(self.result.mode == "word")

    def _browse_audio(self):
        start = self.txt_audio.text().strip() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Choose audio", start, "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff);;All files (*.*)")
        if path:
            self.txt_audio.setText(path)

    # ── sync ──
    def _start_sync(self):
        if self.worker is not None:
            self.worker.cancel()
            self.lbl_status.setText("Cancelling…")
            return
        audio = self.txt_audio.text().strip()
        if not audio or not Path(audio).is_file():
            QMessageBox.warning(self, "Synced Lyrics", "Choose an existing audio file first.")
            return
        lyrics = self.txt_lyrics.toPlainText()
        if not LS.lyric_lines(lyrics):
            QMessageBox.warning(self, "Synced Lyrics", "Add the lyrics first (one sung line per line).")
            return
        config_manager.set("lyric_sync_model", self.combo_model.currentText())
        self.worker = _SyncWorker(
            audio, lyrics, LS.LANGUAGE_CHOICES[self.combo_lang.currentText()],
            LS.MODEL_CHOICES[self.combo_model.currentText()],
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._on_worker_finished)
        self.btn_sync.setText("✖ Cancel")
        self.progress.setValue(0)
        self._set_result_actions_enabled(False)
        self.worker.start()

    def _on_progress(self, frac: float, msg: str):
        self.progress.setValue(int(frac * 1000))
        self.lbl_status.setText(msg)

    def _on_worker_finished(self):
        self.worker = None
        self.btn_sync.setText("🎯 Sync to Audio")

    def _on_failed(self, msg: str):
        self.progress.setValue(0)
        self.lbl_status.setText("Cancelled." if msg == "Cancelled" else f"⚠ {msg}")

    def _on_done(self, res: LS.SyncResult):
        self.result = res
        self.progress.setValue(1000)
        n = len(res.lines)
        how = {"word": "word by word from what was sung",
               "char": "letter by letter from what was sung",
               "phrases": "from the sung phrases (estimated)"}.get(res.mode, res.mode)
        msg = f"✅ Timed {n} lines {how}. {res.review_count} line(s) to check by ear (amber)."
        if res.mode == "phrases" and res.language != "km" and not LS.is_asr_available():
            msg += " Install faster-whisper for word-accurate timing."
        self.lbl_status.setText(msg)
        self._fill_table()
        self._set_result_actions_enabled(True)

    # ── table ──
    def _fill_table(self):
        if self.result is None:
            return
        self._filling = True
        off = self.spin_offset.value()
        self.table.setRowCount(len(self.result.lines))
        amber = QColor(245, 158, 11, 70)
        for r, sl in enumerate(self.result.lines):
            items = [
                QTableWidgetItem(_fmt_time(sl.start + off)),
                QTableWidgetItem(sl.text),
                QTableWidgetItem("manual" if sl.confidence >= 1.01 else ("—" if sl.interpolated else f"{int(round(sl.confidence * 100))}%")),
                QTableWidgetItem(sl.heard),
            ]
            for c, it in enumerate(items):
                if c != self.COL_TIME:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if sl.needs_review:
                    it.setBackground(amber)
            items[self.COL_TIME].setToolTip("Type mm:ss.xx to correct this line")
            if sl.needs_review:
                items[self.COL_LINE].setToolTip("Low match: listen from this line and correct the time if needed")
            for c, it in enumerate(items):
                self.table.setItem(r, c, it)
        self._filling = False

    def _on_item_changed(self, item: QTableWidgetItem):
        if self._filling or self.result is None or item.column() != self.COL_TIME:
            return
        r = item.row()
        t = _parse_time(item.text())
        if t is None:
            self._fill_table()
            return
        sl = self.result.lines[r]
        new_start = max(0.0, t - self.spin_offset.value())
        shift = new_start - sl.start
        sl.start = new_start
        sl.end = max(sl.end + shift, new_start)
        sl.words = [(a + shift, b + shift, w) for a, b, w in sl.words]
        sl.confidence = 1.02            # user-confirmed
        sl.interpolated = False
        self._fill_table()

    # ── audition ──
    def _play_from_row(self, row: int):
        if self.result is None or row < 0 or row >= len(self.result.lines):
            return
        path = self.txt_audio.text().strip()
        if not path:
            return
        if self.player.source() != QUrl.fromLocalFile(path):
            self.player.setSource(QUrl.fromLocalFile(path))
        start = max(0.0, self.result.lines[row].start + self.spin_offset.value() - 0.5)
        self.player.setPosition(int(start * 1000))
        self.player.play()

    # ── save ──
    def _save(self, kind: str):
        if self.result is None:
            return
        base = self.title or "lyrics"
        safe = "".join(c for c in base if c.isalnum() or c in " _-").strip() or "lyrics"
        audio = self.txt_audio.text().strip()
        folder = Path(audio).parent if audio else Path.home()
        default = str(folder / f"{safe}.{kind}")
        filt = "Synced lyrics (*.lrc)" if kind == "lrc" else "Subtitles (*.srt)"
        path, _ = QFileDialog.getSaveFileName(self, f"Save .{kind}", default, filt)
        if not path:
            return
        off = self.spin_offset.value()
        if kind == "lrc":
            text = LS.to_lrc(self.result, self.title, self.artist, offset=off, word_level=self.chk_word_level.isChecked())
        else:
            text = LS.to_srt(self.result, offset=off)
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.lbl_status.setText(f"💾 Saved {Path(path).name}")
        if kind == "lrc":
            self.synced_file_saved.emit(path)

    def closeEvent(self, event):
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(3000)
        self.player.stop()
        super().closeEvent(event)
