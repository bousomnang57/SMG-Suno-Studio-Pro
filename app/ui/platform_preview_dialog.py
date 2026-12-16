"""Platform Loudness Preview window: how the master (and the original) play on each platform."""
from __future__ import annotations

from typing import Callable, Dict, Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from app import platform_preview as pp

STATUS_COLORS = {
    "down": QColor(245, 158, 11, 60),    # amber: loudness thrown away
    "quiet": QColor(59, 130, 246, 55),   # blue: plays quieter than other songs
    "ok": QColor(16, 185, 129, 45),      # green
    "info": QColor(0, 0, 0, 0),
}


class _AnalyzeWorker(QThread):
    done = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, master_path: str, original_path: Optional[str]):
        super().__init__()
        self.master_path = master_path
        self.original_path = original_path

    def run(self):
        try:
            self.done.emit(pp.analyze(self.master_path, self.original_path))
        except Exception as exc:  # unreadable file and similar
            self.failed.emit(str(exc) or exc.__class__.__name__)


class PlatformPreviewDialog(QDialog):
    """Table of what each platform does to the file, plus buttons to listen through it."""

    COLS = ("Platform", "Master plays at", "Platform change", "What happens", "Original plays at")

    def __init__(self, parent, master_path: str, original_path: Optional[str] = None,
                 listen: Optional[Callable[[str, bool], None]] = None, track_title: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Platform Loudness Preview" + (f": {track_title}" if track_title else ""))
        self.resize(940, 470)
        self.master_path = master_path
        self.original_path = original_path
        self._listen = listen
        self.result: Optional[Dict] = None
        self.worker: Optional[_AnalyzeWorker] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        title = QLabel("How this master plays on each platform")
        title.setStyleSheet("font-size: 15px; font-weight: 700;")
        lay.addWidget(title)
        self.lbl_files = QLabel("Measuring loudness…")
        self.lbl_files.setWordWrap(True)
        lay.addWidget(self.lbl_files)

        self.table = QTableWidget(len(pp.PLATFORMS), len(self.COLS))
        self.table.setHorizontalHeaderLabels(list(self.COLS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setStyleSheet("QHeaderView::section { font-weight: 600; font-size: 12px; }")
        for c in range(len(self.COLS)):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for r, p in enumerate(pp.PLATFORMS):
            it = QTableWidgetItem(p.name)
            target = "no normalization" if p.target_lufs is None else f"{p.target_lufs:.0f} LUFS"
            it.setToolTip(f"{p.name}: {target}; {pp.RULE_TEXT[p.rule]}. Listening uses {p.codec_label}.")
            self.table.setItem(r, 0, it)
        self.table.selectRow(0)
        self.table.itemSelectionChanged.connect(self._update_listen_buttons)
        lay.addWidget(self.table)

        self.lbl_notes = QLabel("")
        self.lbl_notes.setWordWrap(True)
        self.lbl_notes.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.lbl_notes)

        foot = QLabel(
            "Colours: amber = turned down (extra loudness removed) · blue = plays quieter than other songs · "
            "green = plays at the platform level. Targets are the platforms' default settings; listeners can turn "
            "normalization off and platforms change them over time."
        )
        foot.setWordWrap(True)
        foot.setStyleSheet("font-size: 11px;")
        lay.addWidget(foot)

        row = QHBoxLayout()
        self.btn_listen_master = QPushButton("🎧 Listen: Master")
        self.btn_listen_master.clicked.connect(lambda: self._do_listen(True))
        self.btn_listen_original = QPushButton("🎧 Listen: Original")
        self.btn_listen_original.clicked.connect(lambda: self._do_listen(False))
        for b in (self.btn_listen_master, self.btn_listen_original):
            b.setFixedHeight(30)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setEnabled(False)
            row.addWidget(b)
        row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setFixedHeight(30)
        btn_close.clicked.connect(self.close)
        row.addWidget(btn_close)
        lay.addStretch(1)
        lay.addLayout(row)

        self._start()

    # ── analysis ──
    def _start(self):
        self.worker = _AnalyzeWorker(self.master_path, self.original_path)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _on_worker_finished(self):
        self.worker = None

    def _on_failed(self, err: str):
        self.lbl_files.setText(f"⚠ Couldn't measure the file: {err}")

    def _on_done(self, res: Dict):
        self.result = res
        m = res["master"]
        o = res.get("original")
        txt = f"<b>Master</b>: {m['lufs']:.1f} LUFS, peak {m['true_peak_dbtp']:.1f} dBTP"
        if o:
            txt += f" &nbsp;·&nbsp; <b>Original</b>: {o['lufs']:.1f} LUFS, peak {o['true_peak_dbtp']:.1f} dBTP"
        self.lbl_files.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_files.setText(txt)

        o_rows = {r["platform"]: r for r in (o["platforms"] if o else [])}
        for r, row in enumerate(m["platforms"]):
            color = STATUS_COLORS.get(row["status"], STATUS_COLORS["info"])
            vals = [
                f"{row['played_lufs']:.1f} LUFS",
                "none" if abs(row["gain_db"]) < 0.05 else f"{row['gain_db']:+.1f} dB",
                row["verdict"],
                (f"{o_rows[row['platform']]['played_lufs']:.1f} LUFS" if row["platform"] in o_rows else "—"),
            ]
            for c, v in enumerate(vals, start=1):
                it = QTableWidgetItem(v)
                if c in (1, 2, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 4 and row["platform"] in o_rows:
                    it.setToolTip(o_rows[row["platform"]]["verdict"])
                self.table.setItem(r, c, it)
            for c in range(len(self.COLS)):
                self.table.item(r, c).setBackground(color)
        self.table.resizeRowsToContents()
        rows_h = sum(self.table.rowHeight(i) for i in range(self.table.rowCount()))
        self.table.setFixedHeight(rows_h + self.table.horizontalHeader().height() + 2 * self.table.frameWidth() + 2)
        self.lbl_notes.setText("".join(f"<p style='margin:2px 0'>• {n}</p>" for n in res.get("notes", [])))
        self._update_listen_buttons()

    # ── listening ──
    def _selected_platform(self) -> pp.Platform:
        r = self.table.currentRow()
        return pp.PLATFORMS[r if 0 <= r < len(pp.PLATFORMS) else 0]

    def _update_listen_buttons(self):
        p = self._selected_platform()
        ready = self.result is not None and self._listen is not None
        self.btn_listen_master.setText(f"🎧 Master on {p.name}")
        self.btn_listen_original.setText(f"🎧 Original on {p.name}")
        self.btn_listen_master.setEnabled(ready)
        self.btn_listen_original.setEnabled(ready and bool(self.result and self.result.get("original")))

    def _do_listen(self, mastered: bool):
        if self._listen:
            self._listen(self._selected_platform().key, mastered)

    def closeEvent(self, ev):
        if self.worker is not None:
            self.worker.wait(15000)
        super().closeEvent(ev)
