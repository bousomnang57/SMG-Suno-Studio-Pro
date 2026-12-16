"""
1-Click Music Video & 30s TikTok/Reels Visualizer Studio Dialog.
Renders 16:9 YouTube Official Audio/Lyric Videos and 9:16 TikTok/Reels 30s Hook Clips
straight from mastered audio, 3000px cover artwork, and synced lyrics.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from app.ui.styles import get_theme
from app.video_visualizer_engine import (
    VIDEO_FORMAT_PRESETS,
    VISUALIZER_THEMES,
    MusicVideoVisualizerEngine,
)


class _MusicVideoRenderWorker(QThread):
    progress_updated = pyqtSignal(int, str)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._cancelled = False

    def request_cancel(self):
        self._cancelled = True

    def run(self):
        try:
            res = MusicVideoVisualizerEngine.render_music_video(
                audio_path=self.cfg["audio_path"],
                output_mp4_path=self.cfg["output_path"],
                title=self.cfg.get("title", "Untitled Track"),
                artist=self.cfg.get("artist", "SMG Studio"),
                cover_path=self.cfg.get("cover_path", ""),
                lyrics_text=self.cfg.get("lyrics_text", ""),
                format_preset=self.cfg.get("format_preset", ""),
                theme_name=self.cfg.get("theme_name", "Neon Cyan Glow"),
                show_captions=bool(self.cfg.get("show_captions", True)),
                progress_callback=lambda p, m: self.progress_updated.emit(int(p), str(m)),
                cancel_check=lambda: self._cancelled,
            )
            self.completed.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class MusicVideoDialog(QDialog):
    """Modal Studio Dialog to render YouTube 16:9 & TikTok/Reels 9:16 Visualizer Videos."""

    def __init__(
        self,
        parent=None,
        theme_key: str = "obsidian",
        audio_path: str = "",
        cover_path: str = "",
        title: str = "",
        artist: str = "",
        lyrics_text: str = "",
    ):
        super().__init__(parent)
        self.theme_key = theme_key
        self._worker: Optional[_MusicVideoRenderWorker] = None
        self._last_output_path: str = ""
        self.setWindowTitle("🎬 1-Click Music Video & 30s TikTok/Reels Maker")
        self.resize(680, 580)
        self.setMinimumSize(620, 520)

        self._init_ui(audio_path, cover_path, title, artist, lyrics_text)
        self._apply_theme(theme_key)

    def _init_ui(self, audio_path: str, cover_path: str, title: str, artist: str, lyrics_text: str):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        hdr = QLabel("🎬 1-Click Music Video & 30s TikTok / Reels Visualizer Studio")
        hdr.setStyleSheet("font-size: 14px; font-weight: 800;")
        root.addWidget(hdr)

        sub = QLabel(
            "Turns your mastered audio + cover artwork + lyrics into broadcast-ready MP4 videos "
            "(16:9 YouTube HD or 9:16 TikTok/Reels auto-detected 30s Chorus Hook)."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size: 10.5px;")
        root.addWidget(sub)

        grid = QGridLayout()
        grid.setSpacing(6)

        grid.addWidget(QLabel("Master Audio:"), 0, 0)
        self.txt_audio = QLineEdit(str(audio_path or ""))
        self.txt_audio.setPlaceholderText("Select mastered .wav / .mp3 / .flac track...")
        btn_aud = QPushButton("Browse...")
        btn_aud.setFixedWidth(88)
        btn_aud.clicked.connect(self._browse_audio)
        grid.addWidget(self.txt_audio, 0, 1)
        grid.addWidget(btn_aud, 0, 2)

        grid.addWidget(QLabel("Cover Artwork:"), 1, 0)
        self.txt_cover = QLineEdit(str(cover_path or ""))
        self.txt_cover.setPlaceholderText("Optional: 3000x3000 .jpg/.png (auto-generated if empty)")
        btn_cov = QPushButton("Browse...")
        btn_cov.setFixedWidth(88)
        btn_cov.clicked.connect(self._browse_cover)
        grid.addWidget(self.txt_cover, 1, 1)
        grid.addWidget(btn_cov, 1, 2)

        grid.addWidget(QLabel("Title / Artist:"), 2, 0)
        ta_row = QHBoxLayout()
        ta_row.setSpacing(6)
        self.txt_title = QLineEdit(str(title or (Path(audio_path).stem if audio_path else "")))
        self.txt_title.setPlaceholderText("Song Title")
        self.txt_artist = QLineEdit(str(artist or "SMG Studio"))
        self.txt_artist.setPlaceholderText("Artist Name")
        ta_row.addWidget(self.txt_title, stretch=3)
        ta_row.addWidget(self.txt_artist, stretch=2)
        grid.addLayout(ta_row, 2, 1, 1, 2)

        grid.addWidget(QLabel("Video Format:"), 3, 0)
        self.combo_format = QComboBox()
        self.combo_format.addItems(list(VIDEO_FORMAT_PRESETS.keys()))
        grid.addWidget(self.combo_format, 3, 1, 1, 2)

        grid.addWidget(QLabel("Visual Glow:"), 4, 0)
        th_row = QHBoxLayout()
        th_row.setSpacing(8)
        self.combo_theme = QComboBox()
        self.combo_theme.addItems(list(VISUALIZER_THEMES.keys()))
        th_row.addWidget(self.combo_theme, stretch=1)
        self.chk_captions = QCheckBox("📝 Synced Captions (KH/EN)")
        self.chk_captions.setChecked(True)
        th_row.addWidget(self.chk_captions)
        grid.addLayout(th_row, 4, 1, 1, 2)

        default_out = str(Path.home() / ".lyric_ai_writer" / "exports")
        grid.addWidget(QLabel("Output Folder:"), 5, 0)
        self.txt_out_dir = QLineEdit(default_out)
        btn_out = QPushButton("Folder...")
        btn_out.setFixedWidth(88)
        btn_out.clicked.connect(self._browse_out_dir)
        grid.addWidget(self.txt_out_dir, 5, 1)
        grid.addWidget(btn_out, 5, 2)

        root.addLayout(grid)

        root.addWidget(QLabel("Lyrics / .LRC Captions (Optional — supports [mm:ss.xx] timestamps or plain lyrics):"))
        self.txt_lyrics = QPlainTextEdit()
        self.txt_lyrics.setPlaceholderText("[Verse 1]\nPaste lyrics or [00:12.50] synced LRC lines here...")
        self.txt_lyrics.setPlainText(str(lyrics_text or ""))
        root.addWidget(self.txt_lyrics, stretch=1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(18)
        root.addWidget(self.progress_bar)

        self.lbl_status = QLabel("⚪ Ready — choose audio and format, then click Render MP4 Video.")
        self.lbl_status.setStyleSheet("font-size: 10.5px; font-weight: 700;")
        root.addWidget(self.lbl_status)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_open_folder = QPushButton("📂 Open Output Folder")
        self.btn_open_folder.setFixedHeight(32)
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self._open_output_folder)
        btns.addWidget(self.btn_open_folder)

        btns.addStretch(1)
        self.btn_cancel = QPushButton("Close")
        self.btn_cancel.setFixedHeight(32)
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        btns.addWidget(self.btn_cancel)

        self.btn_render = QPushButton("🎬 Render MP4 Video")
        self.btn_render.setFixedHeight(34)
        self.btn_render.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_render.clicked.connect(self._start_render)
        btns.addWidget(self.btn_render)
        root.addLayout(btns)

    def _apply_theme(self, theme_key: str):
        t = get_theme(theme_key)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {t['bg_window']}; color: {t['text_primary']}; }}
            QLabel {{ color: {t['text_primary']}; background: transparent; }}
            QLineEdit, QPlainTextEdit, QComboBox {{
                background-color: {t['bg_input']};
                color: {t['text_primary']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11px;
            }}
            QPushButton {{
                background-color: {t['bg_btn']};
                color: {t['text_primary']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                font-weight: 700;
                padding: 4px 12px;
            }}
            QPushButton:hover {{ border-color: {t['accent']}; }}
        """)
        self.btn_render.setStyleSheet(
            f"QPushButton {{ background: {t['accent_gradient']}; color: #ffffff; border: 1px solid {t['border_accent']}; "
            f"border-radius: 6px; font-weight: 800; padding: 5px 16px; }}"
        )

    def _browse_audio(self):
        fp, _ = QFileDialog.getOpenFileName(self, "Select Master Audio", "", "Audio Files (*.wav *.mp3 *.flac *.m4a)")
        if fp:
            self.txt_audio.setText(fp)
            if not self.txt_title.text().strip():
                self.txt_title.setText(Path(fp).stem.replace("_Mastered_Pro", "").replace("_", " "))

    def _browse_cover(self):
        fp, _ = QFileDialog.getOpenFileName(self, "Select Cover Artwork", "", "Images (*.jpg *.jpeg *.png *.webp)")
        if fp:
            self.txt_cover.setText(fp)

    def _browse_out_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Select Output Folder", self.txt_out_dir.text().strip())
        if d:
            self.txt_out_dir.setText(d)

    def _start_render(self):
        audio_p = self.txt_audio.text().strip()
        if not audio_p or not Path(audio_p).exists():
            QMessageBox.warning(self, "Missing Audio", "Please select a valid audio file first.")
            return
        if self._worker and self._worker.isRunning():
            return

        title = self.txt_title.text().strip() or Path(audio_p).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "MusicVideo"
        fmt = self.combo_format.currentText()
        suffix = "Reel_9x16_30s" if "9:16" in fmt else ("Square_1x1_30s" if "1:1" in fmt else "YouTube_16x9")
        out_dir = Path(self.txt_out_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "exports"))
        out_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = out_dir / f"{safe}_{suffix}.mp4"

        cfg = {
            "audio_path": audio_p,
            "output_path": str(out_mp4),
            "title": title,
            "artist": self.txt_artist.text().strip() or "SMG Studio",
            "cover_path": self.txt_cover.text().strip(),
            "lyrics_text": self.txt_lyrics.toPlainText().strip(),
            "format_preset": fmt,
            "theme_name": self.combo_theme.currentText(),
            "show_captions": self.chk_captions.isChecked(),
        }

        self.btn_render.setEnabled(False)
        self.btn_cancel.setText("Stop Render")
        self.progress_bar.setValue(3)
        self.lbl_status.setText("⏳ Starting FFmpeg visualizer render...")

        self._worker = _MusicVideoRenderWorker(cfg, parent=self)
        self._worker.progress_updated.connect(self._on_progress)
        self._worker.completed.connect(self._on_completed)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, pct: int, msg: str):
        self.progress_bar.setValue(pct)
        self.lbl_status.setText(msg)

    def _on_completed(self, res: dict):
        self.btn_render.setEnabled(True)
        self.btn_cancel.setText("Close")
        self._last_output_path = str(res.get("output_path", ""))
        self.btn_open_folder.setEnabled(bool(self._last_output_path))
        self.progress_bar.setValue(100)
        self.lbl_status.setText(
            f"✅ Rendered {res.get('width')}x{res.get('height')} ({res.get('duration_sec')}s • {res.get('size_mb')} MB): "
            f"{Path(self._last_output_path).name}"
        )

    def _on_failed(self, err: str):
        self.btn_render.setEnabled(True)
        self.btn_cancel.setText("Close")
        self.lbl_status.setText(f"⚠️ {err}")
        if "cancelled" not in err.lower():
            QMessageBox.critical(self, "Video Render Error", err)

    def _open_output_folder(self):
        target = Path(self._last_output_path).parent if self._last_output_path else Path(self.txt_out_dir.text().strip())
        if target.exists():
            try:
                os.startfile(str(target))
            except Exception:
                pass

    def _on_cancel_clicked(self):
        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()
            self.lbl_status.setText("⏹ Stopping video render...")
            return
        self.close()

    def closeEvent(self, event):
        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()
            self._worker.wait(1500)
        super().closeEvent(event)
