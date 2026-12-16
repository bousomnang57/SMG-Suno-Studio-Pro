"""
1-Click Release Marketing, Spotify Editorial Pitch & Split Sheet Dialog.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
)

from app.release_marketing_kit import ReleaseMarketingKit
from app.ui.styles import get_theme


class _PromoAIWorker(QThread):
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, kwargs: dict, parent=None):
        super().__init__(parent)
        self.kwargs = kwargs

    def run(self):
        try:
            pack = ReleaseMarketingKit.generate_promo_pack(**self.kwargs)
            self.completed.emit(pack)
        except Exception as exc:
            self.failed.emit(str(exc))


class PromoKitDialog(QDialog):
    """4-Tab Release Promo Pack Viewer/Editor (Spotify Pitch, YouTube SEO, Social Captions, Split Sheet)."""

    def __init__(self, parent=None, theme_key: str = "obsidian", track_info: Optional[Dict[str, str]] = None):
        super().__init__(parent)
        self.theme_key = theme_key
        self.track_info = dict(track_info or {})
        self._worker: Optional[_PromoAIWorker] = None
        self._pack: Dict[str, str] = {}

        self.setWindowTitle("📣 1-Click Release Marketing & Spotify Pitch Pack")
        self.resize(700, 560)
        self.setMinimumSize(620, 480)

        self._init_ui()
        self._apply_theme(theme_key)
        self._populate(use_ai=False)

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        title = str(self.track_info.get("title") or "Untitled Track")
        artist = str(self.track_info.get("artist") or "SMG Studio")
        hdr = QLabel(f"📣 Release Marketing & Spotify Pitch Pack — {title} ({artist})")
        hdr.setStyleSheet("font-size: 13.5px; font-weight: 800;")
        root.addWidget(hdr)

        self.lbl_engine = QLabel("⚡ Ready — instant pack generated locally; click AI Enhance for Gemini/OpenAI polish.")
        self.lbl_engine.setStyleSheet("font-size: 10.5px; font-weight: 600;")
        root.addWidget(self.lbl_engine)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(False)
        self.txt_spotify = QPlainTextEdit()
        self.txt_youtube = QPlainTextEdit()
        self.txt_social = QPlainTextEdit()
        self.txt_split = QPlainTextEdit()

        self.tabs.addTab(self.txt_spotify, "1. Spotify Pitch (<=500)")
        self.tabs.addTab(self.txt_youtube, "2. YouTube SEO")
        self.tabs.addTab(self.txt_social, "3. TikTok / FB Captions")
        self.tabs.addTab(self.txt_split, "4. Split Sheet")
        root.addWidget(self.tabs, stretch=1)

        btns = QHBoxLayout()
        btns.setSpacing(8)

        self.btn_ai_enhance = QPushButton("✨ Enhance with AI")
        self.btn_ai_enhance.setFixedHeight(32)
        self.btn_ai_enhance.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_enhance.clicked.connect(lambda: self._populate(use_ai=True))
        btns.addWidget(self.btn_ai_enhance)

        self.btn_copy_tab = QPushButton("📋 Copy Tab")
        self.btn_copy_tab.setFixedHeight(32)
        self.btn_copy_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_tab.clicked.connect(self._copy_active_tab)
        btns.addWidget(self.btn_copy_tab)

        self.btn_save = QPushButton("💾 Save Promo Pack")
        self.btn_save.setFixedHeight(32)
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_pack)
        btns.addWidget(self.btn_save)

        btns.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setFixedHeight(32)
        btn_close.clicked.connect(self.close)
        btns.addWidget(btn_close)
        root.addLayout(btns)

    def _apply_theme(self, theme_key: str):
        t = get_theme(theme_key)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {t['bg_window']}; color: {t['text_primary']}; }}
            QLabel {{ color: {t['text_primary']}; background: transparent; }}
            QPlainTextEdit {{
                background-color: {t['bg_input']};
                color: {t['text_primary']};
                border: 1px solid {t['border']};
                border-radius: 6px;
                padding: 8px;
                font-family: Consolas, 'Segoe UI', monospace;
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
        self.btn_ai_enhance.setStyleSheet(
            f"QPushButton {{ background: {t['accent_gradient']}; color: #ffffff; border: 1px solid {t['border_accent']}; "
            f"border-radius: 6px; font-weight: 800; padding: 4px 14px; }}"
        )

    def _build_kwargs(self, use_ai: bool) -> dict:
        return {
            "title": str(self.track_info.get("title") or "Untitled Track"),
            "artist": str(self.track_info.get("artist") or "SMG Studio"),
            "genre": str(self.track_info.get("genre") or "Modern Pop"),
            "mood": str(self.track_info.get("mood") or "Emotional & Cinematic"),
            "language": str(self.track_info.get("language") or "English"),
            "lyrics": str(self.track_info.get("lyrics") or ""),
            "bpm": str(self.track_info.get("bpm") or "110 BPM"),
            "key_sig": str(self.track_info.get("key") or "Am"),
            "isrc": str(self.track_info.get("isrc") or ""),
            "upc": str(self.track_info.get("upc") or ""),
            "distributor": str(self.track_info.get("distributor") or "DistroKid"),
            "account_label": str(self.track_info.get("account_label") or "Default"),
            "use_ai": use_ai,
        }

    def _populate(self, use_ai: bool = False):
        if not use_ai:
            pack = ReleaseMarketingKit.generate_promo_pack(**self._build_kwargs(False))
            self._apply_pack(pack)
            return

        if self._worker and self._worker.isRunning():
            return
        self.btn_ai_enhance.setEnabled(False)
        self.lbl_engine.setText("⏳ Polishing Promo Pack with active AI engine (Gemini / OpenAI)...")
        self._worker = _PromoAIWorker(self._build_kwargs(True), parent=self)
        self._worker.completed.connect(self._on_ai_done)
        self._worker.failed.connect(self._on_ai_failed)
        self._worker.start()

    def _apply_pack(self, pack: Dict[str, str]):
        self._pack = dict(pack)
        self.txt_spotify.setPlainText(pack.get("spotify_pitch", ""))
        self.txt_youtube.setPlainText(pack.get("youtube_seo", ""))
        self.txt_social.setPlainText(pack.get("social_captions", ""))
        self.txt_split.setPlainText(pack.get("split_sheet", ""))
        p_len = len(pack.get("spotify_pitch", ""))
        self.lbl_engine.setText(f"✅ Generated via {pack.get('engine', 'Local')} | Spotify Pitch: {p_len}/500 chars")

    def _on_ai_done(self, pack: Dict[str, str]):
        self.btn_ai_enhance.setEnabled(True)
        self._apply_pack(pack)

    def _on_ai_failed(self, err: str):
        self.btn_ai_enhance.setEnabled(True)
        self.lbl_engine.setText(f"⚠️ AI fallback used: {err}")

    def _copy_active_tab(self):
        editors = [self.txt_spotify, self.txt_youtube, self.txt_social, self.txt_split]
        idx = self.tabs.currentIndex()
        if 0 <= idx < len(editors):
            QApplication.clipboard().setText(editors[idx].toPlainText())
            self.lbl_engine.setText(f"📋 Copied '{self.tabs.tabText(idx)}' to clipboard!")

    def _save_pack(self):
        out_dir = QFileDialog.getExistingDirectory(
            self, "Choose Folder for Promo Marketing Kit", str(Path.home() / ".lyric_ai_writer" / "exports")
        )
        if not out_dir:
            return
        pack = dict(self._pack)
        pack["spotify_pitch"] = self.txt_spotify.toPlainText().strip()
        pack["youtube_seo"] = self.txt_youtube.toPlainText().strip()
        pack["social_captions"] = self.txt_social.toPlainText().strip()
        pack["split_sheet"] = self.txt_split.toPlainText().strip()
        pack["full_text"] = (
            f"=== SPOTIFY FOR ARTISTS EDITORIAL PITCH ===\n{pack['spotify_pitch']}\n\n"
            f"=== YOUTUBE OFFICIAL AUDIO / LYRIC VIDEO SEO ===\n{pack['youtube_seo']}\n\n"
            f"=== TIKTOK / REELS / FACEBOOK PROMO CAPTIONS ===\n{pack['social_captions']}\n\n"
            f"{pack['split_sheet']}\n"
        )
        saved = ReleaseMarketingKit.save_promo_pack(pack, out_dir)
        self.lbl_engine.setText(f"💾 Saved: {Path(saved).name}")
        try:
            os.startfile(str(Path(saved).parent))
        except Exception:
            pass
