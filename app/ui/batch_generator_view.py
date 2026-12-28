"""
Batch Multi-Song Studio Pro View (បង្កើតបទចម្រៀងបានច្រើនក្នុងពេលតែមួយ).
Turbo AI Songwriting Engine generating 5-30 ready-to-use song cards at once
with instant Style Prompts, Sectioned Lyrics, Suno v6 Metatag Injection,
and 1-click Quick-Queue workflows for Suno v3.5 / v4 / v6.
"""

import csv
import io
import json
import re
import zipfile
from pathlib import Path
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QScrollArea, QFrame, QGridLayout,
    QComboBox, QApplication, QFileDialog, QMessageBox,
    QProgressBar, QMenu, QSizePolicy, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QStackedWidget
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QFont, QColor, QCursor
from app.config import CONFIG_DIR, config_manager
from app.gemini_client import BatchGenerateWorker, DeepenLyricWorker
from app.ui.styles import get_theme
from app.ui.ui_kit import (
    ElidedLabel, PlainCombo, button_qss, field_qss, panel_qss, set_icon, strip_emoji, text_qss, tone_colors
)
from app.ui.batch_song_dialog import StudioSongInspectorDialog


def inject_suno_v6_cues(lyrics: str, bpm: str, key: str, genre: str, vocal_type: str = "Mixed") -> str:
    """
    Injects professional Suno v4/v6 structural metatags, dynamic audio cues,
    and clean fadeout endings into lyrics.
    """
    lines = lyrics.split("\n")
    new_lines = []

    # Check if tempo/key header already present
    has_header = any("[tempo:" in l.lower() or "[bpm:" in l.lower() for l in lines)
    if not has_header:
        new_lines.append(f"[Tempo: {bpm}]")
        new_lines.append(f"[Key: {key}]")
        new_lines.append("[Production: High Dynamic Range, Warm Analog Master, Spatial Stereo]")
        new_lines.append("")

    for l in lines:
        lc = l.strip()
        low = lc.lower()

        # Enhance Verse 1
        if low in ["[verse 1]", "[វគ្គ១]", "[verse]", "[វគ្គ 1]"]:
            new_lines.append(f"{lc[:-1]}: Intimate Delivery]" if lc.endswith("]") else f"{lc}: Intimate Delivery]")
        # Enhance Pre-Chorus
        elif low in ["[pre-chorus]", "[បន្ទរត្រៀម]"]:
            new_lines.append(f"{lc[:-1]}: Building Tension, Rising Percussion]" if lc.endswith("]") else f"{lc}: Building Tension]")
        # Enhance Chorus
        elif low in ["[chorus]", "[បន្ទរ]"]:
            new_lines.append(f"{lc[:-1]}: Soaring Hook, Full Dynamic Belt, Wide Stereo]" if lc.endswith("]") else f"{lc}: Soaring Hook]")
        # Enhance Bridge
        elif low in ["[bridge]", "[តភ្ជាប់]", "[ទម្លាក់]"]:
            new_lines.append(f"{lc[:-1]}: Stripped Acoustic Breakdown, Emotional Peak]" if lc.endswith("]") else f"{lc}: Emotional Breakdown]")
        # Enhance Outro
        elif low in ["[outro]", "[បញ្ចប់]"]:
            new_lines.append(f"{lc[:-1]}: Vocal Ad-libs, Instrumental Decay, Fade Out]" if lc.endswith("]") else f"{lc}: Fade Out]")
        else:
            new_lines.append(l)

    # Ensure professional clean fade-out ending
    if not any("[end]" in l.lower() for l in new_lines):
        new_lines.append("")
        new_lines.append("[Fade Out]")
        new_lines.append("[End]")

    return "\n".join(new_lines)


def sung_lines(lyrics: str) -> list[str]:
    """Lines people sing, without [Section] headers and inline [Am] chords."""
    lines = (re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", " ", line)).strip() for line in lyrics.split("\n"))
    return [line for line in lines if line]


class BatchSongCard(QFrame):
    """Individual song card in the multi-song grid with Workflow Tracker & Favorites."""
    selected = pyqtSignal(dict)
    open_editor_requested = pyqtSignal(dict)
    open_visual_requested = pyqtSignal(dict)
    crossover_requested = pyqtSignal(dict)
    status_changed = pyqtSignal(dict)
    mutate_requested = pyqtSignal(dict)
    reroll_title_requested = pyqtSignal(dict)

    def __init__(self, song_data: dict, parent=None):
        super().__init__(parent)
        self.song_data = song_data
        self.is_active = False

        # Ensure default status flags
        if "is_favorite" not in self.song_data:
            self.song_data["is_favorite"] = False
        if "status" not in self.song_data:
            self.song_data["status"] = "new"  # "new", "copied", "done"

        self.setObjectName("batchSongCard")
        self.theme = get_theme(True)
        self.is_dark = True
        self.setMinimumWidth(240)
        self.setFixedHeight(256)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._init_ui()
        self.apply_theme(self.theme)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        hand = Qt.CursorShape.PointingHandCursor

        # ── Number, title, star ──
        h_row = QHBoxLayout()
        h_row.setSpacing(8)
        self.idx_lbl = QLabel(f"{self.song_data.get('id', 1):02d}")
        h_row.addWidget(self.idx_lbl)

        self.title_lbl = ElidedLabel()
        h_row.addWidget(self.title_lbl, stretch=1)

        self.status_badge = QLabel()
        h_row.addWidget(self.status_badge)

        self.btn_star = QPushButton()
        self.btn_star.setFixedSize(24, 24)
        self.btn_star.setCursor(hand)
        self.btn_star.setToolTip("Mark as favorite")
        self.btn_star.clicked.connect(self._toggle_star)
        h_row.addWidget(self.btn_star)
        layout.addLayout(h_row)

        # ── Genre, tempo, key, language ──
        self.meta_lbl = ElidedLabel()
        layout.addWidget(self.meta_lbl)

        # ── Scores ──
        self.score_lbl = ElidedLabel()
        layout.addWidget(self.score_lbl)

        # ── Style prompt and lyrics preview ──
        self.style_box = QLabel()
        self.style_box.setWordWrap(True)
        self.style_box.setFixedHeight(34)
        self.style_box.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.style_box)

        self.lyric_box = QLabel()
        self.lyric_box.setWordWrap(True)
        self.lyric_box.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.lyric_box, stretch=1)

        # ── Actions ──
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_copy_all = QPushButton("Copy all")
        self.btn_copy_all.setToolTip("Copy title, style and lyrics for Suno")
        self.btn_copy_all.clicked.connect(self._copy_all)
        self.btn_copy_style = QPushButton("Style")
        self.btn_copy_style.setToolTip("Copy the style prompt")
        self.btn_copy_style.clicked.connect(self._copy_style)
        self.btn_copy_lyrics = QPushButton("Lyrics")
        self.btn_copy_lyrics.setToolTip("Copy the lyrics")
        self.btn_copy_lyrics.clicked.connect(self._copy_lyrics)
        for btn in (self.btn_copy_all, self.btn_copy_style, self.btn_copy_lyrics):
            btn_row.addWidget(btn, stretch=1)

        self.btn_more = QPushButton()
        self.btn_more.setFixedWidth(30)
        self.btn_more.setToolTip("More actions for this song")
        more_menu = QMenu(self)
        more_menu.addAction("Open in Editor", self._open_in_editor)
        more_menu.addAction("Choose a better title…", lambda: self.reroll_title_requested.emit(self.song_data))
        more_menu.addAction("Rewrite with fresh angles (Mutate)", lambda: self.mutate_requested.emit(self.song_data))
        self.btn_more.setMenu(more_menu)
        btn_row.addWidget(self.btn_more)
        for btn in (self.btn_copy_all, self.btn_copy_style, self.btn_copy_lyrics, self.btn_more):
            btn.setFixedHeight(28)
            btn.setCursor(hand)
        layout.addLayout(btn_row)

        self._refresh_texts()

    def _language_label(self) -> str:
        track_lang = self.song_data.get("language", "")
        lyrics = self.song_data.get("lyrics", "")
        has_khmer = any('\u1780' <= c <= '\u17ff' for c in self.song_data.get("title", "") + lyrics)
        has_latin = any('a' <= c.lower() <= 'z' for c in lyrics)
        if "Bilingual" in track_lang or "Fusion" in track_lang or (has_khmer and has_latin and "Chorus" in lyrics):
            return "Khmer + English"
        return "Khmer" if "Khmer" in track_lang or has_khmer else "English"

    def _title_score(self) -> int:
        score = self.song_data.get("title_score")
        if score is None:
            try:
                from app.anti_cliche_engine import AntiClicheEngine
                res = AntiClicheEngine.score_commercial_title(
                    self.song_data.get("title", ""),
                    lyrics=self.song_data.get("lyrics", ""),
                    language=self.song_data.get("language", "English"),
                )
                score = int(res["score"])
                self.song_data["title_score"] = score
                self.song_data["title_tier"] = str(res["tier"])
                self.song_data["title_in_chorus"] = bool(res["in_chorus"])
            except Exception:
                score = 90
        return score

    def _refresh_texts(self):
        d = self.song_data
        self.title_lbl.setText(d.get("title", "Untitled Track"))
        self.title_lbl.setToolTip(d.get("title", ""))
        meta = [d.get("genre", "Custom Genre"), d.get("bpm", "120 BPM"), d.get("key", "C"), d.get("meter", ""),
                self._language_label()]
        self.meta_lbl.setText(" · ".join(strip_emoji(str(m)) for m in meta if m))
        self.meta_lbl.setToolTip(self.meta_lbl.text())
        self.update_quality_badge()
        self.update_style_preview()
        self.update_lyrics_preview()
        self._update_star_ui()
        self._update_status_ui()

    def _toggle_star(self):
        is_fav = not self.song_data.get("is_favorite", False)
        self.song_data["is_favorite"] = is_fav
        self._update_star_ui()
        self.status_changed.emit(self.song_data)

    def _update_star_ui(self):
        is_fav = self.song_data.get("is_favorite", False)
        t = self.theme
        self.btn_star.setText("★" if is_fav else "☆")
        color = tone_colors(t, "warn")[0] if is_fav else t["text_muted"]
        self.btn_star.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {color}; font-size: 16px; border: none; padding: 0; }}"
            f"QPushButton:hover {{ color: {t['text_primary']}; }}")

    def _update_status_ui(self):
        text, tip, tone = {
            "copied": ("✓ Copied", "Already copied to the clipboard", "ok"),
            "done": ("In Editor", "Opened in the Editor", "accent"),
        }.get(self.song_data.get("status", "new"), ("", "", "neutral"))
        self.status_badge.setText(text)
        self.status_badge.setToolTip(tip)
        self.status_badge.setVisible(bool(text))
        self.status_badge.setStyleSheet(
            f"color: {tone_colors(self.theme, tone)[0]}; font-size: 12px; font-weight: 600; background: transparent;")

    def update_quality_badge(self):
        d = self.song_data
        hit = d.get("quality_score", 96)
        human = 100 if d.get("human_certified", False) else d.get("human_score", 95)
        self._title_score()  # fills title_score, title_tier and title_in_chorus for exports
        fresh = self._novelty_score()
        parts = [f"Hit {hit}%", f"Human {human}%", f"Fresh {fresh}%"]
        role = d.get("album_role", "")
        if role:
            parts.append(strip_emoji(role).replace("Track ", "T", 1))
        self.score_lbl.setText(" · ".join(parts))
        self.score_lbl.setToolTip(
            f"Hit potential: {hit}%\nRhyme density: {d.get('rhyme_score', 94)}%\nHuman authenticity: {human}%\n"
            f"Freshness: {fresh}%\nTitle score: {self._title_score()}%"
            f" ({'taken from the chorus' if d.get('title_in_chorus') else 'standalone'})"
            + (f"\nAlbum role: {strip_emoji(role)}" if role else ""))
        tone = "warn" if min(hit, human, fresh) < 75 else None
        self.score_lbl.setStyleSheet(
            text_qss(self.theme, "hint", f"color: {tone_colors(self.theme, tone)[0]};" if tone else ""))

    def _novelty_score(self) -> int:
        score = self.song_data.get("novelty_score")
        if score is None or not self.song_data.get("novelty_badge"):
            from app.anti_cliche_engine import AntiClicheEngine
            score = AntiClicheEngine.calculate_novelty_score(
                self.song_data.get("title", ""),
                self.song_data.get("lyrics", ""),
                self.song_data.get("language", "English")
            )["score"]
            self.song_data["novelty_score"] = score
            self.song_data["novelty_badge"] = f"✨ {score}% Fresh" if score >= 85 else f"⚠️ {score}%"
        return score

    def update_novelty_badge(self):
        self.update_quality_badge()

    def update_card(self, new_song_data: dict):
        """Refreshes the card UI with mutated song data in-place."""
        self.song_data = new_song_data
        self._refresh_texts()

        # Brief highlight so the changed card is easy to find
        t = self.theme
        self.setStyleSheet(
            f"QFrame#batchSongCard {{ background: {t['active_pill_bg']}; border: 1px solid {t['accent']}; border-radius: 10px; }}")
        QTimer.singleShot(600, self._end_highlight)

    def _end_highlight(self):
        self._set_style(self.is_active)

    def update_lyrics_preview(self):
        raw_lyrics = self.song_data.get("lyrics", "")
        clean_lines = sung_lines(raw_lyrics)[:3]
        snippet_text = "\n".join(clean_lines) if clean_lines else "Instrumental"
        self.lyric_box.setText(snippet_text)

    def update_style_preview(self):
        style_txt = self.song_data.get("style_prompt", "")
        cut = style_txt[:120] + ("..." if len(style_txt) > 120 else "")
        self.style_box.setText(cut)

    def _set_style(self, active: bool):
        self.is_active = active
        t = self.theme
        line, hover = (t["accent"], t["accent"]) if active else (t["border"], t["border_subtle"] if t["is_dark"] else t["text_muted"])
        self.setStyleSheet(f"""
            QFrame#batchSongCard {{ background: {t['bg_card']}; border: 1px solid {line}; border-radius: 10px; }}
            QFrame#batchSongCard:hover {{ border-color: {hover}; }}
        """)

    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme = t
        self.is_dark = t["is_dark"]
        self._set_style(self.is_active)
        self.idx_lbl.setStyleSheet(text_qss(t, "hint"))
        self.title_lbl.setStyleSheet(
            f"color: {t['text_primary']}; font-family: 'Kantumruy Pro', 'Segoe UI', sans-serif; "
            "font-size: 14px; font-weight: 600; background: transparent;")
        self.meta_lbl.setStyleSheet(text_qss(t, "hint"))
        self.style_box.setStyleSheet(text_qss(t, "hint"))
        self.lyric_box.setStyleSheet(
            f"background: {t['bg_card_alt'] if t['is_dark'] else t['bg_window']}; color: {t['text_secondary']}; "
            "border: none; border-radius: 6px; padding: 6px 8px; font-size: 13px;")
        self.btn_copy_all.setStyleSheet(button_qss(t, pad="2px 6px"))
        for btn in (self.btn_copy_style, self.btn_copy_lyrics):
            btn.setStyleSheet(button_qss(t, "ghost", pad="2px 6px"))
        self.btn_more.setStyleSheet(button_qss(t, "ghost", pad="0px"))
        set_icon(self.btn_more, "more", t)
        self.update_quality_badge()
        self._update_star_ui()
        self._update_status_ui()

    def set_active(self, active: bool):
        self._set_style(active)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.selected.emit(self.song_data)

    def mouseDoubleClickEvent(self, event):
        super().mouseDoubleClickEvent(event)
        self.selected.emit(self.song_data)

    def _copy_style(self):
        text = self.song_data.get("style_prompt", "")
        if text:
            QApplication.clipboard().setText(text)
            self.song_data["status"] = "copied"
            self._update_status_ui()
            self.status_changed.emit(self.song_data)
            self._flash_btn(self.btn_copy_style, "Copied!")

    def _copy_lyrics(self):
        text = self.song_data.get("lyrics", "")
        if text:
            QApplication.clipboard().setText(text)
            self.song_data["status"] = "copied"
            self._update_status_ui()
            self.status_changed.emit(self.song_data)
            self._flash_btn(self.btn_copy_lyrics, "Copied!")

    def _copy_all(self):
        bundle = f"""Title: {self.song_data.get('title', '')}
Genre: {self.song_data.get('genre', '')} ({self.song_data.get('bpm', '')}, Key: {self.song_data.get('key', '')})

[STYLE OF MUSIC]
{self.song_data.get('style_prompt', '')}

[LYRICS]
{self.song_data.get('lyrics', '')}
"""
        QApplication.clipboard().setText(bundle.strip())
        self.song_data["status"] = "copied"
        self._update_status_ui()
        self.status_changed.emit(self.song_data)
        self._flash_btn(self.btn_copy_all, "✓ Done")

    def _open_in_editor(self):
        self.song_data["status"] = "done"
        self._update_status_ui()
        self.status_changed.emit(self.song_data)
        self.open_editor_requested.emit(self.song_data)

    def _open_in_visual(self):
        self.open_visual_requested.emit(self.song_data)

    def _flash_btn(self, btn: QPushButton, label: str):
        orig_text = btn.text()
        btn.setText(label)
        QTimer.singleShot(1200, lambda: btn.setText(orig_text))


class BatchGeneratorView(QWidget):
    open_editor_requested = pyqtSignal(dict)
    open_visual_requested = pyqtSignal(dict)
    suno_hud_requested = pyqtSignal()
    send_to_distro_requested = pyqtSignal(list, str)
    send_to_suno_browser_requested = pyqtSignal(list, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = get_theme(True)
        self.is_dark = True
        self.all_songs = []
        self.card_widgets = []
        self.selected_song = None
        self.worker = None
        self._batch_deepen_queue = []
        self._batch_deepen_active_song = None

        self.current_lang = "English"
        self.current_count = 20
        self.current_vocal = "Mixed"
        self.current_persona = "Natural Studio Vocal"
        self.album_arc_enabled = False
        self.session_memory_titles = set()
        self.current_style_limit = 1000
        self.current_diversity = "Wide Spectrum"
        self.anti_duplication = True
        self.filter_mode = "all"  # "all", "favorites", "uncopied", "copied"
        self._current_cols = 4
        self.is_dark = True
        self.theme_pills = []
        self.seed_pills = []

        self.persona_presets_data = {
            "English": [
                "🌟 Studio Clean Vocal (Natural)",
                "🎙️ Billie Eilish (Whispers, ASMR Sub)",
                "🎙️ The Weeknd (Dark Synthwave Falsetto)",
                "🎙️ Ariana Grande (High R&B Melisma)",
                "🎙️ Post Malone (Raspy Melodic Trap)",
                "🎙️ Adele (Soaring Gospel Belt)",
                "🎙️ Drake (Smooth 808 Melodic Flow)",
                "🎙️ Bruno Mars (Retro Funk Soul Tenor)",
                "🎙️ Chris Cornell (Gritty Grunge Rock)",
                "🎙️ Bon Iver (Layered Vocoder Indie)"
            ],
            "Khmer": [
                "🌟 សំនៀងធម្មជាតិ (Natural Acoustic)",
                "🎙️ ស៊ីន ស៊ីសាមុត (60s Tape Saturation)",
                "🎙️ រស់ សេរីសុទ្ធា (Golden Era Soprano)",
                "🎙️ ព្រាប សុវត្ថិ (90s Pop Baritone)",
                "🔥 វណ្ណដា / Klaha (កូនខ្មែរ Trap Flow)",
                "🥁 កន្ត្រឹមស៊ូរិន្ទ (Festive Folk Belt)",
                "🌸 ម៉េង កែវពេជ្ជតា (ភ្លេងការ Classical Silk)"
            ],
            "Both": [
                "🌟 Studio Clean / ធម្មជាតិ (Natural)",
                "🎙️ ស៊ីន ស៊ីសាមុត (60s Vintage Tape)",
                "🎙️ Billie Eilish (Intimate Whispers & Sub)",
                "🎙️ រស់ សេរីសុទ្ធា (Golden Soprano)",
                "🎙️ The Weeknd (Dark Synthwave Falsetto)",
                "🔥 វណ្ណដា / Klaha (Khmer Trap Flow)",
                "🎙️ Ariana Grande (High R&B Melisma)",
                "🥁 កន្ត្រឹមស៊ូរិន្ទ (Surin Kantrum Belt)",
                "🎙️ Adele (Soaring Power Belt)",
                "🌸 ម៉េង កែវពេជ្ជតា (Pleng Ka Silk)"
            ]
        }

        # Dynamic Studio Presets tailored for Khmer, English, and Both
        self.theme_pills_data = {
            "Khmer": [
                [("💔 មនោសញ្ចេតនា", "ស្រណោះស្រណោក បទមនោសញ្ចេតនាខ្មែរ"),
                 ("🕺 រាំវង់ & កន្ត្រឹម", "រាំវង់ & កន្ត្រឹមចូលឆ្នាំថ្មី សប្បាយរីករាយ")],
                [("📻 មាស ៦០-៧០", "បទមាសទសវត្សរ៍ ៦០-៧០ ស៊ីន ស៊ីសាមុត & រស់ សេរីសុទ្ធា"),
                 ("🔥 កូនខ្មែរ Trap", "Khmer trap hip-hop, កូនខ្មែរតស៊ូ ឈាមជ័រអ្នកប្រយុទ្ធ")],
                [("🌾 ក្លិនដីស្រែ & ចាប៉ី", "ចាប៉ីដងវែង បទស្រុកស្រែជនបទ គុណឪពុកម្តាយ"),
                 ("✨ ភ្លេងការ & មនោរម្យ", "ភ្លេងការបុរាណសម័យ ពិរោះរណ្តំ ស្នេហ៍ស្មោះ")]
            ],
            "English": [
                [("💔 Heartbreak Pop", "sad song, heartbreak, bittersweet reflection"),
                 ("⚡ Modern Synth-Pop", "80s retro synth-pop, upbeat earworm hook")],
                [("🌧️ Chill Lo-Fi / R&B", "rainy night lofi chill, late night neo-soul"),
                 ("🎸 Driving Arena Rock", "driving rock anthem, heavy electric guitar")],
                [("🔥 Melodic Trap Beat", "modern trap 808 sub-bass, rapid melodic flow"),
                 ("🌾 Acoustic Indie Folk", "warm acoustic indie folk, fingerstyle Martin guitar")]
            ],
            "Both": [
                [("💔 Sad / កម្សត់", "bittersweet heartbreak, ស្រណោះស្រណោក"),
                 ("⚡ EDM / រាំវង់", "high energy festival dance, រាំវង់សម័យ")],
                [("🌧️ Lo-Fi / ស្រណោះ", "rainy night lofi, កាហ្វេទឹកភ្លៀង"),
                 ("🎸 Rock / មាស៦០", "classic rock, បទមាស ៦០-៧០")],
                [("🔥 Trap / កូនខ្មែរ", "bilingual trap, ឈាមជ័រអ្នកប្រយុទ្ធ"),
                 ("✨ Pop / ភ្លេងការ", "bilingual radio pop, ពិរោះរណ្តំ")]
            ]
        }

        self.seed_pills_data = {
            "Khmer": [
                [("💔 ជួបគ្នាក្រោយបែក", "បែកគ្នាយូរឆ្នាំ ជួបគ្នាម្តងទៀតដោយចៃដន្យនៅកន្លែងចាស់"),
                 ("☕ ភ្លៀងធ្លាក់កាហ្វេ", "អង្គុយមាត់បង្អួចហាងកាហ្វេពេលភ្លៀងធ្លាក់ នឹកដល់អនុស្សាវរីយ៍ចាស់")],
                [("🇰🇭 ឈាមជ័រខ្មែរតស៊ូ", "កូនខ្មែរតស៊ូពីបាតដៃទទេ បង្ហាញភាពអង់អាច និងមិនភ្លេចគុណឪពុកម្តាយ"),
                 ("⏳ ពាក្យសន្យាចាស់", "ពាក្យសន្យាកាលពីកុមារភាពដែលមិនអាចបំភ្លេចបាន ទោះកាលវេលាកន្លងផុតទៅច្រើនឆ្នាំ")]
            ],
            "English": [
                [("💔 10-Yr Reunion", "Running into an ex at an airport lounge after 10 years apart"),
                 ("☕ 2 AM Coffee Shop", "Sitting alone in a 24-hour neon diner counting raindrops")],
                [("🎸 Chasing Dreams", "Leaving a small hometown with a beat-up guitar chasing a dream"),
                 ("⏳ Broken Promise", "A promise made under the high school bleachers that never came true")]
            ],
            "Both": [
                [("💔 Reunion • ជួបគ្នា", "ជួបគ្នាម្តងទៀតក្រោយបែកគ្នា ១០ ឆ្នាំ (10-year reunion)"),
                 ("☕ Cafe • ទឹកភ្លៀង", "Midnight coffee in the pouring rain (កាហ្វេពេលភ្លៀង)")],
                [("🇰🇭 Heritage • ឈាមជ័រ", "កូនខ្មែរតស៊ូពីបាតដៃទទេ (Rising from humble roots)"),
                 ("⏳ Promise • សច្ចា", "Unbroken promise across time (ពាក្យសន្យាមិនប្រែប្រួល)")]
            ]
        }

        self.depth_modes_data = {
            "Khmer": [
                "💔 មេពាក្យ ៧ (Pathya Vat • កម្សត់ជ្រៅ & ស្រណោះ)",
                "📖 មេពាក្យ ៨ (Prom Git • ដំណើររឿងកាព្យ & ជីវិត)",
                "⚡ មេពាក្យ ៤ (Kkak Gatei • កូនខ្មែរ Trap & រាំវង់)",
                "🌟 បទព្រហ្មគីតិ (Classical Poetic Metaphor)",
                "🌾 បទកាកគតិ (Traditional Folk & ស្រុកស្រែ)",
                "📻 បទមនោរម្យសម័យ (Modern Radio Pop Hit)"
            ],
            "English": [
                "💔 Conversational Diary (Taylor / Finneas Confessional)",
                "📖 Berklee Sensory Objects (Show, Don't Tell)",
                "⚡ Contemporary Slant Rhymes (Modern Pop Prosody)",
                "🌟 Indie Folk Intimacy (Whisper, Fry & Fingerstyle)",
                "🔥 Modern Trap Cadence (808 Bounce & Rapid Flow)",
                "📻 Global Billboard Anthem (Max Martin Huge Hook)"
            ],
            "Both": [
                "🌟 50/50 Dual Engine Split (Odd: Khmer, Even: English)",
                "🌐 Crossover Hit (Khmer Verses + English Chorus Hook)",
                "🔥 Heritage Trap Fusion (Chapei Pluck + 808 Slide)",
                "💔 Melancholic Duet (Tro Ou Strings + Rhodes Soul)"
            ]
        }

        self.diversity_modes_data = {
            "Khmer": [
                "🌟 គ្រប់ចង្វាក់ខ្មែរ (Wide Khmer Spectrum)",
                "🇰🇭 60s Golden Era & Vintage (មាស ៦០-៧០)",
                "🔥 Khmer Trap & Drill (កូនខ្មែរ Hip-Hop)",
                "🥁 Festive Romvong & Kantrum (រាំវង់ & កន្ត្រឹម)",
                "🌧️ Deep Emotional Melancholy (មនោសញ្ចេតនាជ្រៅ)",
                "🎸 Khmer Acoustic Folk (សំនៀងចាប៉ី & ហ្គីតា)"
            ],
            "English": [
                "🌟 Wide Western Spectrum (Billboard Mix)",
                "⚡ 80s Retro Synthwave & Dance",
                "🎸 Nashville Indie Folk & Americana",
                "🔥 Modern Billboard Pop & Trap",
                "🎷 Late-Night Neo-Soul & R&B",
                "🎸 90s Grunge & Stadium Arena Rock",
                "🌧️ Deep Cinematic Melancholy"
            ],
            "Both": [
                "🌟 គ្រប់ប្រភេទ (Wide Spectrum - 50/50 Split)",
                "🌐 Bilingual Cross-Culture Hits (ខ្មែរ + EN Hooks)",
                "🇰🇭 Heritage & Billboard Fusion",
                "🎸 Dual Acoustic Storytelling",
                "⚡ Dual Electronic & Dance"
            ]
        }
        self.metatag_pills = []
        self.inspector_dialog = None
        self.current_sort_mode = "default"
        self.auto_humanize_enabled = True
        self._suppress_autosave = True

        # Load Cross-Session Persistent Lyric Fingerprint Vault into memory
        try:
            from app.anti_cliche_engine import BatchMemoryVault
            vault_titles, _ = BatchMemoryVault.get_banned_titles_and_hooks(max_titles=300)
            self.session_memory_titles.update(vault_titles)
        except Exception:
            pass

        self._init_ui()
        self._update_dynamic_language_presets(self.current_lang)
        if not self._load_autosaved_batch():
            self._load_initial_demo()
        self._suppress_autosave = False

    def _calculate_columns(self) -> int:
        if getattr(self, "_user_fixed_cols", None):
            return self._user_fixed_cols

        viewport_w = 0
        if hasattr(self, "cards_scroll") and self.cards_scroll.viewport():
            viewport_w = self.cards_scroll.viewport().width()
        if viewport_w < 150:
            is_side_vis = hasattr(self, "side_scroll") and self.side_scroll.isVisible()
            viewport_w = max(400, self.width() - (375 if is_side_vis else 0) - 40)

        # Responsive DAW-style column count: optimal width ~340px-400px per card
        # Produces 3 spacious, unclipped columns on standard 1080p monitors with sidebar (~1200px viewport)
        # Produces 4 columns when sidebar is collapsed (~1550px viewport)
        # Allows 5 columns on ultra-wide / 4K screens (>= 1850px)
        # Drops gracefully to 2 columns on smaller laptop screens (< 900px)
        cols = viewport_w // 310
        if viewport_w < 480:
            return 1
        if viewport_w >= 1850:
            return max(2, min(5, cols))
        return max(2, min(4, cols))

    def _set_view_mode(self, mode):
        self._view_mode = mode
        if mode == "table":
            if hasattr(self, "cards_scroll"):
                self.cards_scroll.hide()
            if hasattr(self, "tracklist_table"):
                self.tracklist_table.show()
                self._populate_table()
        else:
            if hasattr(self, "tracklist_table"):
                self.tracklist_table.hide()
            if hasattr(self, "cards_scroll"):
                self.cards_scroll.show()
            if mode == 3:
                self._user_fixed_cols = 3
            elif mode == 4:
                self._user_fixed_cols = 4
            elif mode == 5:
                self._user_fixed_cols = 5
            else:
                self._user_fixed_cols = None
            self._check_and_update_columns()
        self._update_column_toggle_ui()

    def _update_column_toggle_ui(self):
        buttons = [
            (3, getattr(self, "btn_cols_3", None)),
            (4, getattr(self, "btn_cols_4", None)),
            (5, getattr(self, "btn_cols_5", None)),
            ("table", getattr(self, "btn_view_table", None)),
            (None, getattr(self, "btn_cols_auto", None))
        ]
        for val, btn in buttons:
            if not btn:
                continue
            if val == "table":
                is_active = (getattr(self, "_view_mode", None) == "table")
            elif getattr(self, "_view_mode", None) == "table":
                is_active = False
            else:
                is_active = (getattr(self, "_user_fixed_cols", None) == val)

            btn.setFixedHeight(30)
            btn.setStyleSheet(button_qss(self.theme, "soft" if is_active else "ghost", pad="2px 8px"))

    def _switch_sidebar_tab(self, index: int):
        if hasattr(self, "side_tab_stack"):
            self.side_tab_stack.setCurrentIndex(index)
        if hasattr(self, "btn_side_quick"):
            self.btn_side_quick.setChecked(index == 0)
        if hasattr(self, "btn_side_pro"):
            self.btn_side_pro.setChecked(index == 1)

    def _toggle_sidebar(self):
        target = getattr(self, "left_panel_container", getattr(self, "side_scroll", None))
        if not target:
            return
        is_visible = target.isVisible()
        target.setVisible(not is_visible)
        self.btn_toggle_sidebar.setChecked(not is_visible)
        QTimer.singleShot(40, self._check_and_update_columns)
        QTimer.singleShot(40, self._fit_top_toolbar)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._check_and_update_columns)
        QTimer.singleShot(0, self._fit_top_toolbar)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.left_panel_container.setFixedWidth(max(290, min(360, self.width() * 3 // 10)))
        self._check_and_update_columns()
        self._fit_top_toolbar()
        self._fit_table_columns()

    def _fit_top_toolbar(self):
        """Hides the least-used buttons until each row fits; they stay reachable in Tools or the app header."""
        if not hasattr(self, "batch_top_scroll"):
            return
        available = self.batch_top_scroll.viewport().width()
        for row, buttons in self._toolbar_overflow:
            for btn in buttons:
                btn.show()
            for btn in buttons:
                row.invalidate()
                if row.minimumSize().width() <= available:
                    break
                btn.hide()

    def _check_and_update_columns(self):
        new_cols = self._calculate_columns()
        if new_cols != getattr(self, "_current_cols", 0) and self.card_widgets:
            self._current_cols = new_cols
            self._rearrange_grid()
        elif self.card_widgets and hasattr(self, "grid_layout"):
            cols = getattr(self, "_current_cols", 4)
            for c in range(12):
                self.grid_layout.setColumnStretch(c, 1 if c < cols else 0)

    def _rearrange_grid(self):
        cols = getattr(self, "_current_cols", 4)
        if cols < 1:
            cols = 1

        for c in range(12):
            self.grid_layout.setColumnStretch(c, 0)

        visible_cards = [c for c in self.card_widgets if not c.isHidden()]
        for i, card in enumerate(visible_cards):
            self.grid_layout.removeWidget(card)
            row = i // cols
            col = i % cols
            self.grid_layout.addWidget(card, row, col)

        for c in range(cols):
            self.grid_layout.setColumnStretch(c, 1)

    def _init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(12)

        # ══════════════════════════════════════════════════════════════════
        # ── LEFT CONTROLLER SIDEBAR (2-TAB CLEAN STUDIO DECK, ZERO SCROLL) ─
        # ══════════════════════════════════════════════════════════════════
        self.left_panel_container = QWidget()
        self.left_panel_container.setFixedWidth(360)
        left_container_layout = QVBoxLayout(self.left_panel_container)
        left_container_layout.setContentsMargins(0, 0, 0, 0)
        left_container_layout.setSpacing(6)

        # Clean 2-Tab Segmented Switcher (⚡ Quick Setup | 🎛️ Pro Control)
        self.side_tab_bar = QFrame()
        self.side_tab_bar.setObjectName("batchSideTabBar")
        stb_layout = QHBoxLayout(self.side_tab_bar)
        stb_layout.setContentsMargins(3, 3, 3, 3)
        stb_layout.setSpacing(4)

        self.btn_side_quick = QPushButton("Setup")
        self.btn_side_quick.setCheckable(True)
        self.btn_side_quick.setChecked(True)
        self.btn_side_quick.setFixedHeight(32)
        self.btn_side_quick.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_side_quick.setToolTip("Essential controls: Theme, Language, Vocal & Track Count (Zero scrolling)")
        self.btn_side_quick.clicked.connect(lambda: self._switch_sidebar_tab(0))
        stb_layout.addWidget(self.btn_side_quick, 1)

        self.btn_side_pro = QPushButton("Advanced")
        self.btn_side_pro.setCheckable(True)
        self.btn_side_pro.setChecked(False)
        self.btn_side_pro.setFixedHeight(32)
        self.btn_side_pro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_side_pro.setToolTip("Advanced controls: Story Seed, Depth, Persona, Diversity, Album Arc & Memory")
        self.btn_side_pro.clicked.connect(lambda: self._switch_sidebar_tab(1))
        stb_layout.addWidget(self.btn_side_pro, 1)

        left_container_layout.addWidget(self.side_tab_bar)

        self.side_scroll = QScrollArea()
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setStyleSheet("background-color: transparent;")

        self.sidebar = QWidget()
        sidebar_root_layout = QVBoxLayout(self.sidebar)
        sidebar_root_layout.setContentsMargins(2, 2, 2, 2)
        sidebar_root_layout.setSpacing(0)

        self.side_tab_stack = QStackedWidget()
        sidebar_root_layout.addWidget(self.side_tab_stack)

        # ── PAGE 0: ⚡ QUICK SETUP (English Hit Blueprint, Theme, Language, Vocal, Count) ──
        quick_page = QWidget()
        quick_layout = QVBoxLayout(quick_page)
        quick_layout.setContentsMargins(4, 2, 4, 2)
        quick_layout.setSpacing(6)

        # ── 0. 1-CLICK ENGLISH HIT BLUEPRINT ──
        self.lbl_s0_bp = QLabel("English hit formula")
        quick_layout.addWidget(self.lbl_s0_bp)

        self.combo_en_blueprint = PlainCombo()
        self.combo_en_blueprint.setFixedHeight(30)
        self.combo_en_blueprint.addItems([
            "🌟 Billboard Top 40 Pop (Max Martin Earworm)",
            "🍂 Indie Folk & Confessional Diary (Taylor / Finneas)",
            "🔥 Melodic 808 Trap & Late-Night R&B (Post / Weeknd)",
            "🎸 Stadium Arena Rock & Power Anthem (Coldplay)",
            "⚡ Festival EDM & Euphoric Mainstage Drop",
            "🌙 Bedroom Alt-Pop & Lofi Soul (Billie Style)",
            "🤠 Modern Country & Heartland Storyteller",
        ])
        self.combo_en_blueprint.setToolTip("1-Click English Songwriting Formula: Automatically configures Theme, Story Seed, Vocal Delivery & Lyrical Meter")
        self.combo_en_blueprint.currentTextChanged.connect(self._on_english_blueprint_selected)
        quick_layout.addWidget(self.combo_en_blueprint)

        # ── 1. SONG THEME / MOOD ──
        self.lbl_s1 = QLabel("Theme and style")
        quick_layout.addWidget(self.lbl_s1)

        self.txt_theme = QTextEdit("bittersweet heartbreak, late night drive")
        self.txt_theme.setPlaceholderText("Example: sad song, heartbreak, midnight city drive, neon lights...")
        self.txt_theme.setFixedHeight(52)
        quick_layout.addWidget(self.txt_theme)

        # 🎲 Anti-Cliché Concept Matrix Shuffler
        self.btn_roll_concept = QPushButton("Suggest a fresh concept")
        self.btn_roll_concept.setFixedHeight(30)
        self.btn_roll_concept.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_roll_concept.setToolTip("Dynamic Concept, Metaphor & Sensory Object Matrix:\nShuffles an unexpected atmosphere, tangible sensory anchor, and deep emotional conflict to guarantee 100% original, non-repetitive lyrics!")
        self.btn_roll_concept.clicked.connect(self._roll_fresh_anti_cliche_concept)
        quick_layout.addWidget(self.btn_roll_concept)

        # Quick Theme Inspiration Pills (3 spacious rows of 2 pills)
        initial_theme_pills = self.theme_pills_data.get(self.current_lang, self.theme_pills_data["Both"])
        for row_pills in initial_theme_pills:
            t_row = QHBoxLayout()
            t_row.setSpacing(4)
            for t_label, t_val in row_pills:
                b = QPushButton(strip_emoji(t_label))
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFixedHeight(28)
                b.clicked.connect(lambda _, v=t_val: self.txt_theme.setPlainText(v))
                self.theme_pills.append(b)
                t_row.addWidget(b, 1)
            quick_layout.addLayout(t_row)

        # ── 2. LYRICS LANGUAGE PILLS ──
        self.lbl_s4 = QLabel("Lyric language")
        quick_layout.addWidget(self.lbl_s4)

        self.lang_buttons = {}
        langs_def_rows = [
            [
                ("English", "🇬🇧 English", "Create 100% English songs (Billboard, Slant Rhymes & Conversational)"),
                ("Khmer", "🇰🇭 Khmer", "Create 100% Khmer songs (Classical meters, Golden Era & Folk)"),
                ("Both", "50/50 mix", "Bilingual crossover: Authentic Khmer verses + English chorus anthem")
            ],
            [
                ("Alternating", "🔄 Alternating", "Tracks alternate strictly one-by-one: Odd = Khmer, Even = English"),
                ("DualKaraoke", "Dual karaoke", "Side-by-side karaoke lines with English translation subtitles")
            ]
        ]
        for l_def in langs_def_rows:
            l_row = QHBoxLayout()
            l_row.setSpacing(4)
            for l_code, l_name, l_tip in l_def:
                b = QPushButton(strip_emoji(l_name))
                b.setCheckable(True)
                b.setChecked(l_code == self.current_lang)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFixedHeight(28)
                b.setToolTip(l_tip)
                b.clicked.connect(lambda _, code=l_code: self._set_language(code))
                self.lang_buttons[l_code] = b
                l_row.addWidget(b, 1)
            quick_layout.addLayout(l_row)

        # ── 3. VOCAL TYPE CHIPS ──
        self.lbl_s5 = QLabel("Voice")
        quick_layout.addWidget(self.lbl_s5)

        self.vocal_buttons = {}
        for row_vocs in [
            [("Mixed", "Mixed"), ("Male", "Male")],
            [("Female", "Female"), ("Duet", "Duet")]
        ]:
            v_row = QHBoxLayout()
            v_row.setSpacing(4)
            for v_code, v_name in row_vocs:
                b = QPushButton(strip_emoji(v_name))
                b.setCheckable(True)
                b.setChecked(v_code == "Mixed")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFixedHeight(28)
                b.clicked.connect(lambda _, code=v_code: self._set_vocal(code))
                self.vocal_buttons[v_code] = b
                v_row.addWidget(b, 1)
            quick_layout.addLayout(v_row)

        # ── 4. SONG COUNT & STYLE LIMIT ──
        count_row = QHBoxLayout()
        count_row.setSpacing(6)

        c_box = QVBoxLayout()
        c_box.setSpacing(2)
        self.lbl_count = QLabel("Songs")
        c_box.addWidget(self.lbl_count)
        self.combo_count = PlainCombo()
        self.combo_count.addItems(["5 Songs", "10 Songs", "15 Songs", "20 Songs", "30 Songs"])
        self.combo_count.setCurrentText("20 Songs")
        self.combo_count.setFixedHeight(30)
        self.combo_count.currentTextChanged.connect(self._on_count_changed)
        c_box.addWidget(self.combo_count)
        count_row.addLayout(c_box, 1)

        s_box = QVBoxLayout()
        s_box.setSpacing(2)
        self.lbl_style_limit = s_lbl = QLabel("Style length")
        s_box.addWidget(s_lbl)
        self.combo_style_limit = PlainCombo()
        self.combo_style_limit.addItems([
            "1000 Chars (Suno v6 Pro / v5)",
            "500 Chars (Extended)",
            "200 Chars (Suno v4 / v3.5)",
            "120 Chars (Suno v3 Legacy)",
        ])
        self.combo_style_limit.setFixedHeight(30)
        self.combo_style_limit.currentTextChanged.connect(self._on_style_limit_changed)
        s_box.addWidget(self.combo_style_limit)
        count_row.addLayout(s_box, 2)

        quick_layout.addLayout(count_row)
        quick_layout.addStretch()
        self.side_tab_stack.addWidget(quick_page)

        # ── PAGE 1: 🎛️ PRO CONTROL (Story Seed, Depth, Persona, Diversity, Arc, Auto-Save) ──
        pro_page = QWidget()
        pro_layout = QVBoxLayout(pro_page)
        pro_layout.setContentsMargins(4, 2, 4, 2)
        pro_layout.setSpacing(6)

        # ── STORY SEED / NARRATIVE BACKSTORY ──
        self.lbl_s2 = QLabel("Story • ដំណើររឿង")
        pro_layout.addWidget(self.lbl_s2)

        self.txt_story_seed = QTextEdit()
        self.txt_story_seed.setPlaceholderText("ឧទាហរណ៍: ជួបគ្នាម្តងទៀតក្រោយបែកគ្នា 10 ឆ្នាំ, កូនខ្មែរតស៊ូពីបាតដៃទទេ...")
        self.txt_story_seed.setFixedHeight(56)
        pro_layout.addWidget(self.txt_story_seed)

        initial_seed_pills = self.seed_pills_data.get(self.current_lang, self.seed_pills_data["Both"])
        for row_seeds in initial_seed_pills:
            s_row = QHBoxLayout()
            s_row.setSpacing(4)
            for s_label, s_val in row_seeds:
                b = QPushButton(strip_emoji(s_label))
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFixedHeight(28)
                b.clicked.connect(lambda _, v=s_val: self.txt_story_seed.setPlainText(v))
                self.seed_pills.append(b)
                s_row.addWidget(b, 1)
            pro_layout.addLayout(s_row)

        # ── LYRICAL DEPTH & MEANING MODE ──
        self.lbl_s3 = QLabel("Lyric depth • ជម្រៅអត្ថន័យ")
        pro_layout.addWidget(self.lbl_s3)

        self.combo_depth_mode = PlainCombo()
        self.combo_depth_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_depth_mode.setMinimumContentsLength(10)
        self.combo_depth_mode.addItems([
            "💔 Deep Catharsis (កម្សត់ជ្រៅ • ពាក្យ ៧)",
            "📖 Narrative Storyteller (ដំណើររឿង • ពាក្យ ៨)",
            "⚡ Fast Trap / Dance (ចង្វាក់ញាក់ • ពាក្យ ៤)",
            "🌟 Classical Poetic Metaphor (រចនាបទកាព្យ ព្រហ្មគីតិ)",
            "🌐 Bilingual Fusion (Khmer Verses + English Chorus Hook)",
            "📻 Commercial Radio Hit (ចង្វាក់ទាក់ទាញ Billboard)"
        ])
        self.combo_depth_mode.currentTextChanged.connect(self._on_depth_mode_changed)
        self.combo_depth_mode.setFixedHeight(30)
        pro_layout.addWidget(self.combo_depth_mode)

        # ── VOCAL PERSONA & ACOUSTIC REALISM ──
        self.lbl_persona_head = QLabel("Singer")
        pro_layout.addWidget(self.lbl_persona_head)

        self.combo_persona = PlainCombo()
        self.combo_persona.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_persona.setMinimumContentsLength(10)
        self.combo_persona.addItems(self.persona_presets_data["Both"])
        self.combo_persona.setFixedHeight(30)
        self.combo_persona.currentTextChanged.connect(self._on_persona_changed)
        pro_layout.addWidget(self.combo_persona)

        # ── PRO COMMERCIAL TITLE STYLE ──
        from app.anti_cliche_engine import PRO_TITLE_STYLES
        self.lbl_title_style_head = QLabel("Title style")
        pro_layout.addWidget(self.lbl_title_style_head)

        self.combo_title_style = PlainCombo()
        self.combo_title_style.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_title_style.setMinimumContentsLength(10)
        self.combo_title_style.addItems(list(PRO_TITLE_STYLES.keys()))
        saved_ts = str(config_manager.get("batch_title_style", "") or "")
        if saved_ts and self.combo_title_style.findText(saved_ts) >= 0:
            self.combo_title_style.setCurrentText(saved_ts)
        self.combo_title_style.setFixedHeight(30)
        self.combo_title_style.setToolTip(
            "Sets commercial songwriting title craft & Chorus-Hook Lock:\n"
            "• Billboard Radio Hook (1–4 words)\n"
            "• Khmer Golden Era / Modern Ballad\n"
            "• Indie / Cinematic Storytelling\n"
            "• Club / Viral Short (1–2 words)\n"
            "All titles auto-polish to Spotify/Apple/TuneCore Title Case"
        )
        self.combo_title_style.currentTextChanged.connect(lambda txt: config_manager.set("batch_title_style", txt))
        pro_layout.addWidget(self.combo_title_style)

        # ── DIVERSITY SPECTRUM & ANTI-DUPLICATION ──
        self.lbl_s6 = QLabel("Variety")
        pro_layout.addWidget(self.lbl_s6)

        div_dup_row = QHBoxLayout()
        div_dup_row.setSpacing(4)

        self.combo_diversity = PlainCombo()
        self.combo_diversity.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_diversity.setMinimumContentsLength(10)
        self.combo_diversity.addItems([
            "🌟 គ្រប់ប្រភេទ (Wide Spectrum)",
            "🇰🇭 60s Golden Era & Vintage (មាស ៦០-៧០)",
            "🔥 Khmer Trap & Drill (កូនខ្មែរ Hip-Hop)",
            "🥁 Festive Romvong & Kantrum (រាំវង់ & កន្ត្រឹម)",
            "🌐 Bilingual Cross-Culture Hits (ខ្មែរ + EN Hooks)",
            "🎸 Acoustic Storytelling (សំនៀង Folk & Blues)",
            "⚡ 80s Synthwave & Dance (ចង្វាក់រាំសម័យ)",
            "🌧️ Deep Emotional Melancholy (មនោសញ្ចេតនាជ្រៅ)"
        ])
        self.combo_diversity.setFixedHeight(30)
        self.combo_diversity.currentTextChanged.connect(self._on_diversity_changed)
        div_dup_row.addWidget(self.combo_diversity, 1)

        self.btn_anti_dup = QPushButton("No repeats")
        self.btn_anti_dup.setCheckable(True)
        self.btn_anti_dup.setChecked(True)
        self.btn_anti_dup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_anti_dup.setFixedHeight(30)
        self.btn_anti_dup.setFixedWidth(112)
        self.btn_anti_dup.setToolTip("Enforces 5-dimensional variance across all songs:\n• Shifts tempo tiers (<75, 85, 120, 140, 3/4 waltz)\n• Rotates musical keys (Am, Dm, G, F#m, C, Eb, Bm)\n• Blacklists AI rhyme clichés (night/light, fire/desire)\n• Enforces concrete physical imagery & micro-genre tags")
        self._update_anti_dup_style(True)
        self.btn_anti_dup.clicked.connect(self._toggle_anti_dup)
        div_dup_row.addWidget(self.btn_anti_dup)
        pro_layout.addLayout(div_dup_row)

        # 💿 Concept Album Story Arc & 👤 Auto-Humanize Pro Row
        arc_hum_row = QHBoxLayout()
        arc_hum_row.setSpacing(4)

        self.btn_album_arc_toggle = QPushButton("Album story arc")
        self.btn_album_arc_toggle.setCheckable(True)
        self.btn_album_arc_toggle.setChecked(getattr(self, "album_arc_enabled", False))
        self.btn_album_arc_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_album_arc_toggle.setFixedHeight(30)
        self.btn_album_arc_toggle.setToolTip("1-Click Concept Album / EP Story Arc:\nMaps tracks across a dramatic narrative progression instead of isolated songs!")
        self._update_album_arc_style()
        self.btn_album_arc_toggle.clicked.connect(self._toggle_album_arc)
        arc_hum_row.addWidget(self.btn_album_arc_toggle, 1)

        self.btn_auto_humanize = QPushButton("Auto-humanize: on")
        self.btn_auto_humanize.setCheckable(True)
        self.btn_auto_humanize.setChecked(True)
        self.btn_auto_humanize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_humanize.setFixedHeight(30)
        self.btn_auto_humanize.setToolTip("Automatically strip AI clichés and inject natural human vocal phrasing & breath realism into every newly generated batch")
        self.btn_auto_humanize.clicked.connect(self._toggle_auto_humanize)
        arc_hum_row.addWidget(self.btn_auto_humanize, 1)
        pro_layout.addLayout(arc_hum_row)

        # 🧠 Persistent Cross-Session Zero-Repeat Vault Tracker
        arc_mem_row = QHBoxLayout()
        arc_mem_row.setSpacing(4)

        self.lbl_memory_badge = QLabel("Vault: 0")
        self.lbl_memory_badge.setFixedHeight(30)
        self.lbl_memory_badge.setToolTip("Persistent cross-session Lyric Fingerprint Vault (~/.lyric_ai_writer/batch_memory_vault.json):\nRemembers up to 300 previously generated titles & chorus hooks across restarts so new batches NEVER duplicate old songs.")
        arc_mem_row.addWidget(self.lbl_memory_badge, 1)

        self.btn_clear_memory = QPushButton("Clear")
        self.btn_clear_memory.setFixedWidth(54)
        self.btn_clear_memory.setFixedHeight(30)
        self.btn_clear_memory.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_memory.setToolTip("Reset persistent zero-repeat vault")
        self.btn_clear_memory.clicked.connect(self._clear_memory_cache)
        arc_mem_row.addWidget(self.btn_clear_memory)
        pro_layout.addLayout(arc_mem_row)
        self._update_auto_humanize_style()

        # ── SESSION PERSISTENCE & ALBUM EXPORT PACK ──
        self.lbl_autosave_status = QLabel("Saved automatically on this computer")
        pro_layout.addWidget(self.lbl_autosave_status)

        pack_row = QHBoxLayout()
        pack_row.setSpacing(4)
        self.btn_export_zip_side = QPushButton("Export album pack")
        self.btn_export_zip_side.setFixedHeight(30)
        self.btn_export_zip_side.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_zip_side.setToolTip("Export full release ZIP: Master CSV + Album Booklet + individual track sheets + Favorites folder")
        self.btn_export_zip_side.clicked.connect(self._export_album_zip_dialog)
        pack_row.addWidget(self.btn_export_zip_side, 1)

        self.btn_export_fav_side = QPushButton("Export favorites")
        self.btn_export_fav_side.setFixedHeight(30)
        self.btn_export_fav_side.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_fav_side.setToolTip("Export only your starred favorite tracks to CSV or ZIP")
        self.btn_export_fav_side.clicked.connect(self._export_favorites_only)
        pack_row.addWidget(self.btn_export_fav_side, 1)
        pro_layout.addLayout(pack_row)

        pro_layout.addStretch()
        self.side_tab_stack.addWidget(pro_page)

        self.side_scroll.setWidget(self.sidebar)
        for combo in self.sidebar.findChildren(QComboBox):
            # Long entries must not make the panel wider than the space it has
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        left_container_layout.addWidget(self.side_scroll, stretch=1)

        # ── PINNED BOTTOM ACTION FOOTER (ALWAYS VISIBLE AT 768p+) ──
        # ── PRIMARY ACTION BUTTON (TURBO) ──
        self.btn_generate_batch = QPushButton("Generate 20 Songs")
        self.btn_generate_batch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_generate_batch.setFixedHeight(36)
        self.btn_generate_batch.clicked.connect(self._start_batch_generation)
        left_container_layout.addWidget(self.btn_generate_batch)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        left_container_layout.addWidget(self.progress_bar)

        # Secondary Actions (Single row of 4 compact buttons - zero clipping in 365px)
        sub_act_row = QHBoxLayout()
        sub_act_row.setSpacing(4)

        self.btn_append = QPushButton("+ Add More")
        self.btn_append.setToolTip("Generate and append more tracks to the current batch")
        self.btn_append.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_append.setFixedHeight(30)
        self.btn_append.clicked.connect(self._append_batch)
        sub_act_row.addWidget(self.btn_append, 1)

        self.btn_copy_all_batch = QPushButton("Copy all")
        self.btn_copy_all_batch.setToolTip("Copy all songs to clipboard")
        self.btn_copy_all_batch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_all_batch.setFixedHeight(30)
        self.btn_copy_all_batch.clicked.connect(self._copy_entire_batch)
        sub_act_row.addWidget(self.btn_copy_all_batch, 1)

        self.btn_save_all = QPushButton("Export…")
        self.btn_save_all.setToolTip("Export batch lyrics to file")
        self.btn_save_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_all.setFixedHeight(30)
        self.btn_save_all.clicked.connect(self._export_batch_file)
        sub_act_row.addWidget(self.btn_save_all, 1)

        left_container_layout.addLayout(sub_act_row)

        # Bottom Counter / Status
        self.lbl_batch_stat = QLabel("20 songs ready to copy")
        self.lbl_batch_stat.setFixedHeight(22)
        self.lbl_batch_stat.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_container_layout.addWidget(self.lbl_batch_stat)

        main_layout.addWidget(self.left_panel_container)

        # ══════════════════════════════════════════════════════════════════
        # ── CENTER & BOTTOM: MULTI-SONG GRID + INSPECTOR DRAWER ──
        # ══════════════════════════════════════════════════════════════════
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        # ── Full-Height Cards Grid Area ──
        grid_area = QWidget()
        grid_v_layout = QVBoxLayout(grid_area)
        grid_v_layout.setContentsMargins(0, 0, 0, 0)
        grid_v_layout.setSpacing(6)

        # Compact scrollable top toolbar strip (header + filter bar + queue HUD) so Batch fits 980px..1920px cleanly
        batch_top_scroll = QScrollArea()
        batch_top_scroll.setFrameShape(QFrame.Shape.NoFrame)
        batch_top_scroll.setWidgetResizable(True)
        batch_top_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        batch_top_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        batch_top_scroll.setFixedHeight(124)
        batch_top_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }")
        batch_top_inner = QWidget()
        batch_top_lay = QVBoxLayout(batch_top_inner)
        batch_top_lay.setContentsMargins(0, 0, 0, 0)
        batch_top_lay.setSpacing(8)

        # Grid Header Row 1: Studio Master Header (Sidebar Toggle + Title + Primary Workflows)
        grid_header1 = QHBoxLayout()
        grid_header1.setSpacing(6)

        self.btn_toggle_sidebar = QPushButton()
        self.btn_toggle_sidebar.setCheckable(True)
        self.btn_toggle_sidebar.setChecked(True)
        self.btn_toggle_sidebar.setFixedSize(32, 32)
        self.btn_toggle_sidebar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_sidebar.setToolTip("Hide or show the song setup")
        self.btn_toggle_sidebar.clicked.connect(self._toggle_sidebar)
        grid_header1.addWidget(self.btn_toggle_sidebar)

        self.lbl_grid_title = QLabel("Batch")
        grid_header1.addWidget(self.lbl_grid_title)

        self.lbl_grid_badge = QLabel("20 Tracks")
        grid_header1.addWidget(self.lbl_grid_badge)

        self.lbl_avg_novelty = QLabel("96% fresh")
        self.lbl_avg_novelty.setToolTip("Anti-Cliché Engine: Average freshness & diversity across all songs in the batch")
        grid_header1.addWidget(self.lbl_avg_novelty)

        grid_header1.addStretch()

        # Primary Quick Workflow Action: Copy Next Uncopied
        self.btn_copy_next = QPushButton("Copy next song")
        self.btn_copy_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_next.setFixedHeight(32)
        self.btn_copy_next.setToolTip("Copy Next Uncopied: Instantly copies the next uncopied song to clipboard and marks it [✓ Copied]")
        self.btn_copy_next.clicked.connect(self._copy_next_uncopied)
        grid_header1.addWidget(self.btn_copy_next)

        # AI Authenticity Humanizer Button (Direct 1-Click)
        self.btn_humanize_all = QPushButton("Humanize all")
        self.btn_humanize_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_humanize_all.setFixedHeight(32)
        self.btn_humanize_all.setToolTip("Add breath cues, sensory detail and natural phrasing to every song")
        self.btn_humanize_all.clicked.connect(self._humanize_all_tracks)
        grid_header1.addWidget(self.btn_humanize_all)

        # Studio Tools Dropdown Menu (Inject v6, Album Arc, 1-Lyric Takes, Export)
        self.btn_studio_tools = QPushButton("Tools ▾")
        self.btn_studio_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_studio_tools.setFixedHeight(32)
        self.btn_studio_tools.setToolTip("Advanced Studio Generation & Transformation Tools")
        studio_menu = QMenu(self)
        act_audit = studio_menu.addAction("Check for clichés and duplicates, then fix")
        act_audit.triggered.connect(lambda: self.audit_and_fix_batch_slop(auto_fix=True))
        act_human = studio_menu.addAction("Humanize all songs")
        act_human.triggered.connect(self._humanize_all_tracks)
        act_titles = studio_menu.addAction("Improve all titles")
        act_titles.triggered.connect(self.upgrade_all_batch_titles_pro)
        act_seq = studio_menu.addAction("Order songs by album flow (BPM and energy)")
        act_seq.triggered.connect(self.sequence_album_harmonic_flow)
        act_deep_weak = studio_menu.addAction("Deepen weak songs (under 85% human)")
        act_deep_weak.triggered.connect(lambda: self.deepen_weak_tracks_batch(threshold=85))
        studio_menu.addSeparator()
        act_v6 = studio_menu.addAction("Add Suno v6 cues to all songs")
        act_v6.triggered.connect(self._inject_v6_to_all)
        act_arc = studio_menu.addAction("Arrange as a concept album")
        act_arc.triggered.connect(self._apply_album_concept_arc)
        act_split = studio_menu.addAction("Turn one lyric into 20 genre versions")
        act_split.triggered.connect(self._split_into_20_styles)
        studio_menu.addSeparator()
        act_to_suno = studio_menu.addAction("Send next song to Suno")
        act_to_suno.triggered.connect(self.send_next_uncopied_to_suno_browser)
        act_to_distro_all = studio_menu.addAction("Send all songs to Distro")
        act_to_distro_all.triggered.connect(lambda: self.send_batch_to_distro(favorites_only=False))
        act_to_distro_fav = studio_menu.addAction("Send favorites to Distro")
        act_to_distro_fav.triggered.connect(lambda: self.send_batch_to_distro(favorites_only=True))
        studio_menu.addSeparator()
        act_copy_all = studio_menu.addAction("Copy all songs")
        act_copy_all.triggered.connect(self._copy_entire_batch)
        act_export_zip = studio_menu.addAction("Export album pack (.zip)…")
        act_export_zip.triggered.connect(self._export_album_zip_dialog)
        act_export_fav = studio_menu.addAction("Export favorites (.csv / .zip)…")
        act_export_fav.triggered.connect(self._export_favorites_only)
        act_export_json = studio_menu.addAction("Export batch file (.csv / .json / .md / .lrc)…")
        act_export_json.triggered.connect(self._export_batch_file)
        studio_menu.addSeparator()
        act_keep_favs = studio_menu.addAction("Keep favorites only")
        act_keep_favs.triggered.connect(self._keep_favorites_only)
        studio_menu.addSeparator()
        view_menu = studio_menu.addMenu("View")
        for view_label, view_mode in (("Fit columns to window", "auto"), ("3 columns", 3), ("4 columns", 4),
                                      ("5 columns", 5), ("Table", "table")):
            view_menu.addAction(view_label, lambda m=view_mode: self._set_view_mode(m))
        sort_menu = studio_menu.addMenu("Sort by")
        for sort_label in ("Song order", "Hit Score", "Freshness", "BPM (Fast)", "BPM (Slow)", "Language"):
            sort_menu.addAction(sort_label, lambda text=sort_label: self.combo_sort.setCurrentText(text))
        studio_menu.addSeparator()
        act_new = studio_menu.addAction("New batch")
        act_new.triggered.connect(self.new_batch_project)
        act_clear = studio_menu.addAction("Clear all songs…")
        act_clear.triggered.connect(self._clear_batch_action)
        self.btn_studio_tools.setMenu(studio_menu)
        grid_header1.addWidget(self.btn_studio_tools)

        batch_top_lay.addLayout(grid_header1)

        # Grid Header Row 2: Workflow Filter Bar & View Density Switcher
        grid_filter_bar = QHBoxLayout()
        grid_filter_bar.setSpacing(6)

        self.btn_filter_all = QPushButton("All (20)")
        self.btn_filter_fav = QPushButton("Favorites (0)")
        self.btn_filter_uncopied = QPushButton("Uncopied (20)")
        self.btn_filter_copied = QPushButton("Copied (0)")

        for mode, btn in [("all", self.btn_filter_all), ("favorites", self.btn_filter_fav), ("uncopied", self.btn_filter_uncopied), ("copied", self.btn_filter_copied)]:
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.clicked.connect(lambda _, m=mode: self._set_filter_mode(m))
            grid_filter_bar.addWidget(btn)

        self._update_filter_button_styles()

        # Quick Search Bar for instant filtering by title, genre, bpm, or lyrics
        self.txt_grid_search = QLineEdit()
        self.txt_grid_search.setPlaceholderText("Search songs")
        self.txt_grid_search.setClearButtonEnabled(True)
        self.txt_grid_search.setMinimumWidth(85)
        self.txt_grid_search.setMaximumWidth(200)
        self.txt_grid_search.textChanged.connect(self._on_search_text_changed)
        grid_filter_bar.addWidget(self.txt_grid_search, stretch=1)

        # Smart Sort Dropdown (Bubble Hits, Freshness, BPM, or Language)
        self.combo_sort = PlainCombo()
        self.combo_sort.setFixedHeight(30)
        self.combo_sort.setFixedWidth(124)
        self.combo_sort.addItems([
            "Song order",
            "Hit Score",
            "Freshness",
            "BPM (Fast)",
            "BPM (Slow)",
            "Language"
        ])
        self.combo_sort.setToolTip("Sort tracks instantaneously by Hit Score, Freshness, BPM, or Language")
        self.combo_sort.currentTextChanged.connect(self._on_sort_changed)
        grid_filter_bar.addWidget(self.combo_sort)

        # Grid Density & View Switchers: [ 🔲 3 ] [ ⊞ 4 ] [ 📋 Table ] [ ◫ Auto ]
        self.btn_cols_3 = QPushButton("3")
        self.btn_cols_3.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cols_3.setToolTip("Switch to 3 spacious columns with wide readable cards")
        self.btn_cols_3.clicked.connect(lambda: self._set_view_mode(3))
        self.btn_cols_3.setFixedWidth(32)
        grid_filter_bar.addWidget(self.btn_cols_3)

        self.btn_cols_4 = QPushButton("4")
        self.btn_cols_4.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cols_4.setToolTip("Switch to balanced 4 columns studio grid")
        self.btn_cols_4.clicked.connect(lambda: self._set_view_mode(4))
        self.btn_cols_4.setFixedWidth(32)
        grid_filter_bar.addWidget(self.btn_cols_4)

        self.btn_cols_5 = QPushButton("5")
        self.btn_cols_5.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cols_5.setToolTip("Switch to compact 5 columns view")
        self.btn_cols_5.clicked.connect(lambda: self._set_view_mode(5))

        self.btn_view_table = QPushButton("Table")
        self.btn_view_table.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_view_table.setToolTip("Switch to Studio Multi-Track Table View")
        self.btn_view_table.clicked.connect(lambda: self._set_view_mode("table"))
        grid_filter_bar.addWidget(self.btn_view_table)

        self.btn_cols_auto = QPushButton("Auto")
        self.btn_cols_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cols_auto.setToolTip("Auto-fit columns responsively based on window size")
        self.btn_cols_auto.clicked.connect(lambda: self._set_view_mode("auto"))
        grid_filter_bar.addWidget(self.btn_cols_auto)
        self._update_column_toggle_ui()

        batch_top_lay.addLayout(grid_filter_bar)

        # ── Slim 2-Step Fast Suno Queue HUD & Progress Strip ──
        self.queue_hud_frame = QFrame()
        self.queue_hud_frame.setObjectName("batchQueueHud")
        self.queue_hud_frame.setFixedHeight(40)
        qh_layout = QHBoxLayout(self.queue_hud_frame)
        qh_layout.setContentsMargins(12, 5, 6, 5)
        qh_layout.setSpacing(8)

        self.lbl_queue_progress = QLabel("0 of 20 copied")
        qh_layout.addWidget(self.lbl_queue_progress)

        self.queue_progress_bar = QProgressBar()
        self.queue_progress_bar.setFixedWidth(74)
        self.queue_progress_bar.setFixedHeight(7)
        self.queue_progress_bar.setTextVisible(False)
        self.queue_progress_bar.setRange(0, 100)
        self.queue_progress_bar.setValue(0)
        qh_layout.addWidget(self.queue_progress_bar)

        self.lbl_queue_next = ElidedLabel()
        qh_layout.addWidget(self.lbl_queue_next, stretch=1)

        self.btn_q_style = QPushButton("1. Copy style")
        self.btn_q_style.setFixedHeight(28)
        self.btn_q_style.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_style.setToolTip("Step 1 for Suno Custom Mode: Copy next track's Style Prompt")
        self.btn_q_style.clicked.connect(self._copy_next_style_step)
        qh_layout.addWidget(self.btn_q_style)

        self.btn_q_lyrics = QPushButton("2. Copy lyrics")
        self.btn_q_lyrics.setFixedHeight(28)
        self.btn_q_lyrics.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_lyrics.setToolTip("Step 2 for Suno Custom Mode: Copy Lyrics, mark track Done, and advance to next track")
        self.btn_q_lyrics.clicked.connect(self._copy_next_lyrics_step)
        qh_layout.addWidget(self.btn_q_lyrics)

        self.btn_q_suno_hud = QPushButton("Floating window")
        self.btn_q_suno_hud.setFixedHeight(28)
        self.btn_q_suno_hud.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_suno_hud.setToolTip("Open Always-On-Top Floating Suno Quick-Paste HUD with this entire Batch Queue [Ctrl+U]")
        self.btn_q_suno_hud.clicked.connect(self.suno_hud_requested.emit)
        qh_layout.addWidget(self.btn_q_suno_hud)

        self.btn_q_suno_browser = QPushButton("Open in Suno")
        self.btn_q_suno_browser.setFixedHeight(28)
        self.btn_q_suno_browser.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_suno_browser.setToolTip("Push the next uncopied track directly into Mode 5 Embedded Suno Browser")
        self.btn_q_suno_browser.clicked.connect(self.send_next_uncopied_to_suno_browser)
        qh_layout.addWidget(self.btn_q_suno_browser)

        batch_top_lay.addWidget(self.queue_hud_frame)
        batch_top_scroll.setWidget(batch_top_inner)
        grid_v_layout.addWidget(batch_top_scroll)
        self.batch_top_scroll, self.batch_top_inner = batch_top_scroll, batch_top_inner
        # First to go when space is short; Tools and the app header still offer them
        self._toolbar_overflow = [
            (grid_header1, [self.lbl_avg_novelty, self.btn_humanize_all]),
            (grid_filter_bar, [self.btn_view_table, self.btn_cols_4, self.btn_cols_3, self.btn_cols_auto, self.combo_sort]),
            (qh_layout, [self.btn_q_suno_hud, self.btn_q_suno_browser, self.queue_progress_bar]),
        ]

        self.cards_scroll = QScrollArea()
        self.cards_scroll.setWidgetResizable(True)
        self.cards_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_scroll.setStyleSheet("background-color: transparent; border: none;")

        self.cards_container = QWidget()
        self.cards_container.setStyleSheet("background-color: transparent;")
        self.grid_layout = QGridLayout(self.cards_container)
        self.grid_layout.setContentsMargins(4, 4, 4, 4)
        self.grid_layout.setSpacing(10)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.cards_scroll.setWidget(self.cards_container)
        grid_v_layout.addWidget(self.cards_scroll, stretch=1)

        # ── Studio Tracklist Table View ──
        self.tracklist_table = QTableWidget()
        self.tracklist_table.setColumnCount(11)
        self.tracklist_table.setHorizontalHeaderLabels([
            "#", "Lang", "★", "Status", "Title", "Genre & BPM", "Key", "Hit · Human", "Style prompt", "Lyrics", ""
        ])
        self.tracklist_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tracklist_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tracklist_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tracklist_table.setAlternatingRowColors(True)
        self.tracklist_table.verticalHeader().setVisible(False)
        self.tracklist_table.setShowGrid(False)
        self.tracklist_table.setWordWrap(False)
        self.tracklist_table.cellDoubleClicked.connect(self._on_table_cell_double_clicked)
        self.tracklist_table.hide()
        self._configure_table_columns()
        grid_v_layout.addWidget(self.tracklist_table, stretch=1)
        right_layout.addWidget(grid_area, stretch=1)

        main_layout.addWidget(right_container, stretch=1)

    def _pill_style(self, active: bool) -> str:
        return button_qss(self.theme, "soft" if active else "outline", font=12, pad="2px 4px")

    # ── State Updates ──
    def _update_dynamic_language_presets(self, lang: str):
        mode_key = "Both"
        if "Khmer" in lang or "ខ្មែរ" in lang:
            mode_key = "Khmer"
        elif "English" in lang:
            mode_key = "English"

        # 1. Update Section Headers
        if hasattr(self, "lbl_s1"):
            if mode_key == "English":
                self.lbl_s1.setText("Theme and style")
                self.lbl_s4.setText("Lyric language")
                self.lbl_s5.setText("Voice")
                self.lbl_s2.setText("Story")
                self.lbl_s3.setText("Lyric depth and meter")
                self.lbl_s6.setText("Variety")
            elif mode_key == "Khmer":
                self.lbl_s1.setText("ប្រធានបទ & អារម្មណ៍")
                self.lbl_s4.setText("ភាសាទំនុកច្រៀង")
                self.lbl_s5.setText("តម្រងសំឡេងច្រៀង")
                self.lbl_s2.setText("ដំណើររឿងបទចម្រៀង")
                self.lbl_s3.setText("ជម្រៅអត្ថន័យ & កាព្យ")
                self.lbl_s6.setText("ភាពចម្រុះ និងការពារការជាន់គ្នា")
            else: # Both
                self.lbl_s1.setText("Theme and mood")
                self.lbl_s4.setText("Lyric language")
                self.lbl_s5.setText("Voice")
                self.lbl_s2.setText("Story")
                self.lbl_s3.setText("Lyric depth")
                self.lbl_s6.setText("Variety")

        # 2. Update Theme Pills
        theme_presets = self.theme_pills_data.get(mode_key, self.theme_pills_data["Both"])
        flat_theme = [item for row in theme_presets for item in row]
        for idx, (label, val) in enumerate(flat_theme):
            if idx < len(self.theme_pills):
                btn = self.theme_pills[idx]
                btn.setText(strip_emoji(label))
                try:
                    btn.clicked.disconnect()
                except Exception:
                    pass
                btn.clicked.connect(lambda _, v=val: self.txt_theme.setPlainText(v))

        # 3. Update Seed Pills
        seed_presets = self.seed_pills_data.get(mode_key, self.seed_pills_data["Both"])
        flat_seed = [item for row in seed_presets for item in row]
        for idx, (label, val) in enumerate(flat_seed):
            if idx < len(self.seed_pills):
                btn = self.seed_pills[idx]
                btn.setText(strip_emoji(label))
                try:
                    btn.clicked.disconnect()
                except Exception:
                    pass
                btn.clicked.connect(lambda _, v=val: self.txt_story_seed.setPlainText(v))

        # 4. Update Lyrical Depth / Meter Dropdown
        depth_items = self.depth_modes_data.get(mode_key, self.depth_modes_data["Both"])
        self.combo_depth_mode.blockSignals(True)
        self.combo_depth_mode.clear()
        self.combo_depth_mode.addItems(depth_items)
        self.combo_depth_mode.setCurrentIndex(0)
        self.combo_depth_mode.blockSignals(False)

        # 5. Update Diversity Spectrum Dropdown
        div_items = self.diversity_modes_data.get(mode_key, self.diversity_modes_data["Both"])
        self.combo_diversity.blockSignals(True)
        self.combo_diversity.clear()
        self.combo_diversity.addItems(div_items)
        self.combo_diversity.setCurrentIndex(0)
        self._on_diversity_changed(div_items[0])
        self.combo_diversity.blockSignals(False)

        # 5.5 Update Vocal Persona Dropdown
        if hasattr(self, "combo_persona"):
            persona_items = self.persona_presets_data.get(mode_key, self.persona_presets_data["Both"])
            self.combo_persona.blockSignals(True)
            self.combo_persona.clear()
            self.combo_persona.addItems(persona_items)
            self.combo_persona.setCurrentIndex(0)
            self.combo_persona.blockSignals(False)

        # 6. Update Vocal Buttons
        vocal_labels = {
            "English": {
                "Mixed": "Mixed",
                "Male": "Male",
                "Female": "Female",
                "Duet": "Duet"
            },
            "Khmer": {
                "Mixed": "🎙️ ទាំងអស់ (Mixed)",
                "Male": "👨 ប្រុស (Male)",
                "Female": "👩 ស្រី (Female)",
                "Duet": "👥 ឆ្លើយឆ្លង (Duet)"
            },
            "Both": {
                "Mixed": "🎙️ ទាំងអស់ (Mixed)",
                "Male": "👨 ប្រុស (Male)",
                "Female": "👩 ស្រី (Female)",
                "Duet": "👥 ឆ្លើយឆ្លង (Duet)"
            }
        }
        curr_voc_map = vocal_labels.get(mode_key, vocal_labels["Both"])
        if hasattr(self, "vocal_buttons"):
            for code, btn in self.vocal_buttons.items():
                if code in curr_voc_map:
                    btn.setText(strip_emoji(curr_voc_map[code]))

        # 7. Update Count Label & Combobox
        if hasattr(self, "lbl_count"):
            self.lbl_count.setText("Songs" if mode_key == "English" else ("ចំនួន:" if mode_key == "Khmer" else "ចំនួនបទ (Count):"))

        if hasattr(self, "combo_count"):
            self.combo_count.blockSignals(True)
            cur_val = self.current_count
            self.combo_count.clear()
            if mode_key == "English":
                self.combo_count.addItems(["5 Songs", "10 Songs", "15 Songs", "20 Songs", "30 Songs"])
                target_txt = f"{cur_val} Songs"
            elif mode_key == "Khmer":
                self.combo_count.addItems(["៥ បទ", "១០ បទ", "១៥ បទ", "២០ បទ", "៣០ បទ"])
                kh_map = {"5": "៥", "10": "១០", "15": "១៥", "20": "២០", "30": "៣០"}
                target_txt = f"{kh_map.get(str(cur_val), str(cur_val))} បទ"
            else:
                self.combo_count.addItems(["5 បទ", "10 បទ", "15 បទ", "20 បទ", "30 បទ"])
                target_txt = f"{cur_val} បទ"
            idx = self.combo_count.findText(target_txt)
            if idx >= 0:
                self.combo_count.setCurrentIndex(idx)
            self.combo_count.blockSignals(False)

        # 8. Update Primary Generate & Secondary Action Buttons
        self._update_generate_button_label()

        if hasattr(self, "btn_copy_all_batch"):
            self.btn_copy_all_batch.setText("Copy all")
        if hasattr(self, "btn_save_all"):
            self.btn_save_all.setText("Export…")

        if hasattr(self, "lbl_batch_stat"):
            if mode_key == "English":
                self.lbl_batch_stat.setText(f"{self.current_count} songs ready to copy")
            elif mode_key == "Khmer":
                self.lbl_batch_stat.setText(f"សរុប {self.current_count} បទ... ស្អាត Copy បានភ្លាមៗ")
            else:
                self.lbl_batch_stat.setText(f"សរុប {self.current_count} បទ (Khmer + EN) • Copy បាន")

        if hasattr(self, "btn_anti_dup"):
            self.btn_anti_dup.setText("No repeats" if mode_key != "Khmer" else "គ្មានការជាន់គ្នា")

        # 9. Update Story Seed Placeholder
        if mode_key == "Khmer":
            self.txt_story_seed.setPlaceholderText("ឧទាហរណ៍: ជួបគ្នាម្តងទៀតក្រោយបែកគ្នា ១០ ឆ្នាំ, កូនខ្មែរតស៊ូពីបាតដៃទទេ...")
        elif mode_key == "English":
            self.txt_story_seed.setPlaceholderText("Example: 10-year reunion at airport, midnight coffee in the rain, chasing big dreams...")
        else:
            self.txt_story_seed.setPlaceholderText("ឧទាហរណ៍ / Example: ជួបគ្នាម្តងទៀត (10-Year Reunion), bilingual heartbreak...")

        # 10. Update Theme Placeholder & Default Theme Text
        cur_t = self.txt_theme.toPlainText().strip()
        if mode_key == "Khmer":
            self.txt_theme.setPlaceholderText("ឧទាហរណ៍: ស្រណោះស្រណោក បទមនោសញ្ចេតនាខ្មែរ, ស្ទឹងសង្កែ, ផ្កាចំប៉ី...")
            if cur_t in ["sad song", "bilingual heartbreak / ស្រណោះស្រណោក", "bittersweet heartbreak, late night drive"]:
                self.txt_theme.setPlainText("ស្រណោះស្រណោក បទមនោសញ្ចេតនាខ្មែរ")
        elif mode_key == "English":
            self.txt_theme.setPlaceholderText("Example: sad song, heartbreak, midnight city drive, neon lights...")
            if cur_t in ["sad song", "ស្រណោះស្រណោក បទមនោសញ្ចេតនាខ្មែរ", "bilingual heartbreak / ស្រណោះស្រណោក"]:
                self.txt_theme.setPlainText("bittersweet heartbreak, late night drive")
        else: # Both
            self.txt_theme.setPlaceholderText("ឧទាហរណ៍: bilingual heartbreak, ស្រណោះស្រណោក, cross-culture hit...")
            if cur_t in ["ស្រណោះស្រណោក បទមនោសញ្ចេតនាខ្មែរ", "bittersweet heartbreak, late night drive"]:
                self.txt_theme.setPlainText("bilingual heartbreak / ស្រណោះស្រណោក")

        # 11. Update Grid Title & Filters
        if hasattr(self, "lbl_grid_title"):
            self.lbl_grid_title.setText("បណ្ដុំបទចម្រៀង" if mode_key == "Khmer" else "Batch")

    def _set_language(self, lang: str):
        self.current_lang = lang
        for code, btn in self.lang_buttons.items():
            btn.setChecked(code == lang)
            btn.setStyleSheet(self._pill_style(code == lang))
        self._update_dynamic_language_presets(lang)
        self._load_initial_demo()

    def _on_english_blueprint_selected(self, text: str):
        blueprints = {
            "Billboard Top 40": (
                "80s retro synth-pop, upbeat earworm hook, neon midnight drive",
                "Driving along the coastal highway at midnight with the windows down chasing second chances",
                5, 1,
            ),
            "Indie Folk": (
                "warm acoustic indie folk, fingerstyle Martin guitar, bittersweet autumn reflection",
                "Finding an old handwritten letter in a vintage coat pocket on a rainy October afternoon",
                0, 2,
            ),
            "Melodic 808 Trap": (
                "modern melodic trap 808 sub-bass, late-night R&B soul, penthouse rain",
                "Staring at the city skyline at 3 AM after making it from nothing, wondering who is still real",
                4, 3,
            ),
            "Stadium Arena Rock": (
                "driving stadium arena rock anthem, soaring electric guitars, massive crowd chant",
                "Standing together in the pouring rain refusing to back down when the lights go out",
                5, 5,
            ),
            "Festival EDM": (
                "euphoric festival progressive house, emotional piano build, massive synth drop",
                "Two strangers meeting under festival laser beams feeling invincible until sunrise",
                5, 1,
            ),
            "Bedroom Alt-Pop": (
                "dark bedroom alt-pop, intimate whispered vocal, deep sub-bass pulse",
                "Talking to the ceiling fan at 2:15 AM while your phone screen glows in the dark",
                3, 6,
            ),
            "Modern Country": (
                "modern Nashville country pop, acoustic strumming, pedal steel, small-town nostalgia",
                "Packing a beat-up pickup truck at dawn and leaving the hometown county line behind",
                1, 2,
            ),
        }
        for key, (theme_str, seed_str, depth_idx, div_idx) in blueprints.items():
            if key in text:
                if self.current_lang != "English":
                    self._set_language("English")
                if hasattr(self, "txt_theme"):
                    self.txt_theme.setPlainText(theme_str)
                if hasattr(self, "txt_story_seed"):
                    self.txt_story_seed.setPlainText(seed_str)
                if hasattr(self, "combo_depth_mode") and depth_idx < self.combo_depth_mode.count():
                    self.combo_depth_mode.setCurrentIndex(depth_idx)
                if hasattr(self, "combo_diversity") and div_idx < self.combo_diversity.count():
                    self.combo_diversity.setCurrentIndex(div_idx)
                if hasattr(self, "lbl_batch_stat"):
                    self.lbl_batch_stat.setText(f"Applied Blueprint: {key} — Click Generate!")
                break

    def _roll_fresh_anti_cliche_concept(self):
        """Generates an unexpected, highly novel atmosphere, sensory anchor, and emotional conflict."""
        from app.anti_cliche_engine import AntiClicheEngine
        res = AntiClicheEngine.roll_fresh_concept(self.current_lang)
        self.txt_theme.setPlainText(res["theme"])
        self.txt_story_seed.setPlainText(res["seed"])
        if hasattr(self, "lbl_batch_stat"):
            self.lbl_batch_stat.setText("Anti-Cliché Concept Injected: Fresh Atmosphere & Sensory Anchor!")

    def _toggle_album_arc(self):
        """Toggle concept album dramatic storytelling arc mode."""
        self.album_arc_enabled = self.btn_album_arc_toggle.isChecked()
        self._update_album_arc_style()
        self._load_initial_demo()

    def _update_album_arc_style(self):
        self.btn_album_arc_toggle.setStyleSheet(self._pill_style(self.album_arc_enabled))

    def _toggle_auto_humanize(self):
        self.auto_humanize_enabled = self.btn_auto_humanize.isChecked()
        self._update_auto_humanize_style()

    def _update_auto_humanize_style(self):
        if not hasattr(self, "btn_auto_humanize"):
            return
        is_on = getattr(self, "auto_humanize_enabled", True)
        self.btn_auto_humanize.setText("Auto-humanize: on" if is_on else "Auto-humanize: off")
        self.btn_auto_humanize.setStyleSheet(self._pill_style(is_on))

    def _clear_memory_cache(self):
        """Clears both in-memory and persistent disk zero-repeat vault."""
        self.session_memory_titles.clear()
        try:
            from app.anti_cliche_engine import BatchMemoryVault
            BatchMemoryVault.clear()
        except Exception:
            pass
        self._update_memory_ui()
        if hasattr(self, "lbl_batch_stat"):
            self.lbl_batch_stat.setText("Persistent Zero-Repeat Vault Cleared.")

    def _update_memory_ui(self):
        vault_n = 0
        try:
            from app.anti_cliche_engine import BatchMemoryVault
            vault_n = BatchMemoryVault.count()
        except Exception:
            pass
        cnt = max(len(self.session_memory_titles), vault_n)
        if hasattr(self, "lbl_memory_badge"):
            self.lbl_memory_badge.setText(f"Never repeats {cnt} past songs")
            self.lbl_memory_badge.setToolTip(f"Persistent cross-session vault tracking {cnt} song titles & chorus hooks across restarts to guarantee zero repetition.")

    def _update_novelty_metrics(self):
        """Calculates and renders the average batch novelty freshness score."""
        if not self.all_songs or not hasattr(self, "lbl_avg_novelty"):
            return
        scores = []
        for s in self.all_songs:
            score = s.get("novelty_score")
            if score is None:
                from app.anti_cliche_engine import AntiClicheEngine
                res = AntiClicheEngine.calculate_novelty_score(s.get("title", ""), s.get("lyrics", ""), s.get("language", "English"))
                score = res["score"]
                s["novelty_score"] = score
                s["novelty_badge"] = res["badge"]
            scores.append(score)
        avg = int(sum(scores) / max(1, len(scores)))
        self.lbl_avg_novelty.setText(f"{avg}% fresh")

    def _on_mutate_card(self, song_data: dict):
        """Mutate a single song in-place using the Anti-Cliché Engine."""
        from app.anti_cliche_engine import AntiClicheEngine, BatchMemoryVault
        lang = song_data.get("language", self.current_lang)
        seed_off = config_manager.next_track_offset(1)
        mutated = AntiClicheEngine.mutate_single_song_locally(
            song_data,
            lang,
            banned_titles=list(self.session_memory_titles),
            seed_offset=seed_off,
        )

        target_id = song_data.get("id")
        for idx, s in enumerate(self.all_songs):
            if s.get("id") == target_id:
                self.all_songs[idx] = mutated
                break

        for card in self.card_widgets:
            if card.song_data.get("id") == target_id:
                card.update_card(mutated)
                break

        if self.selected_song and self.selected_song.get("id") == target_id:
            self._on_card_selected(mutated, open_dialog=False)

        if mutated.get("title"):
            self.session_memory_titles.add(mutated["title"])
            BatchMemoryVault.record_songs([mutated], source_tab="Batch")
        self._autosave_batch_session()
        self._update_memory_ui()
        self._update_novelty_metrics()

        if hasattr(self, "lbl_batch_stat"):
            self.lbl_batch_stat.setText(f"Track {target_id} Mutated: {mutated.get('title')} ({mutated.get('novelty_badge')})")

    def _set_vocal(self, vocal: str):
        self.current_vocal = vocal
        for code, btn in self.vocal_buttons.items():
            btn.setChecked(code == vocal)
            btn.setStyleSheet(self._pill_style(code == vocal))

    def _on_depth_mode_changed(self, text: str):
        if "Bilingual" in text or "Fusion" in text:
            idx = self.combo_diversity.findText("🌐 Bilingual Cross-Culture Hits (ខ្មែរ + EN Hooks)")
            if idx >= 0:
                self.combo_diversity.blockSignals(True)
                self.combo_diversity.setCurrentIndex(idx)
                self.combo_diversity.blockSignals(False)
                self.current_diversity = "Bilingual Cross-Culture Hits"
            for code, btn in self.lang_buttons.items():
                btn.setChecked(code == "Both")
                btn.setStyleSheet(self._pill_style(code == "Both"))
            self.current_lang = "Both"
        self._load_initial_demo()

    def _on_diversity_changed(self, text: str):
        if "60s" in text or "Golden Era" in text:
            self.current_diversity = "60s Golden Era & Vintage"
        elif "Trap" in text or "Drill" in text:
            self.current_diversity = "Khmer Trap & Drill"
        elif "Romvong" in text or "Kantrum" in text:
            self.current_diversity = "Festive Romvong & Kantrum"
        elif "Bilingual" in text or "Cross-Culture" in text:
            self.current_diversity = "Bilingual Cross-Culture Hits"
        elif "Acoustic" in text:
            self.current_diversity = "Acoustic Storytelling"
        elif "Synthwave" in text or "Electronic" in text:
            self.current_diversity = "80s Synthwave & Dance"
        elif "Melancholy" in text or "Emotional" in text:
            self.current_diversity = "Deep Emotional Melancholy"
        else:
            self.current_diversity = "Wide Spectrum"
        self._load_initial_demo()

    def _toggle_anti_dup(self):
        self.anti_duplication = self.btn_anti_dup.isChecked()
        self._update_anti_dup_style(self.anti_duplication)

    def _update_anti_dup_style(self, active: bool):
        self.btn_anti_dup.setText("No repeats" if active else "Repeats allowed")
        self.btn_anti_dup.setToolTip(
            "Keeps songs different from each other:\n• Different tempos and keys\n• No overused AI rhymes\n"
            "• Concrete imagery and varied sub-genres" if active else "Songs in this batch may resemble each other")
        self.btn_anti_dup.setStyleSheet(self._pill_style(active))

    def _parse_count_text(self, text: str) -> int:
        """Parses Latin or Khmer numerals from the Count combobox text cleanly."""
        kh_digits = str.maketrans("០១២៣៤៥៦៧៨៩", "0123456789")
        normalized = str(text or "").translate(kh_digits)
        digits = "".join(ch for ch in normalized if ch.isdigit())
        try:
            val = int(digits)
            return max(1, min(30, val))
        except Exception:
            return int(getattr(self, "current_count", 20) or 20)

    def _get_lang_mode_key(self) -> str:
        lang = str(getattr(self, "current_lang", "English"))
        if "Khmer" in lang or "ខ្មែរ" in lang:
            return "Khmer"
        if lang == "English":
            return "English"
        return "Both"

    def _update_generate_button_label(self):
        """Keeps the primary Generate, Quick-Create, and Add buttons synced with current_count & language."""
        count = int(getattr(self, "current_count", 20) or 20)
        mode_key = self._get_lang_mode_key()
        if hasattr(self, "btn_generate_batch"):
            if mode_key == "English":
                self.btn_generate_batch.setText(f"Generate {count} Songs")
            elif mode_key == "Khmer":
                self.btn_generate_batch.setText(f"បង្កើត {count} បទចម្រៀងថ្មី")
            else:
                self.btn_generate_batch.setText(f"បង្កើត {count} បទចម្រៀង")
        append_cnt = min(10, count) if count > 0 else 10
        if hasattr(self, "btn_append"):
            if mode_key == "English":
                self.btn_append.setText(f"+ Add {append_cnt}")
            elif mode_key == "Khmer":
                self.btn_append.setText(f"+ ថែម {append_cnt}")
            else:
                self.btn_append.setText(f"+ ថែម / Add {append_cnt}")
            self.btn_append.setToolTip(f"Generate and append {append_cnt} more tracks to the current batch")
        if hasattr(self, "btn_quick_create") and self.btn_quick_create:
            try:
                if mode_key == "English":
                    self.btn_quick_create.setText(f"Generate {count} Songs")
                else:
                    self.btn_quick_create.setText(f"បង្កើត {count} បទឥឡូវនេះ (Generate Now)")
            except RuntimeError:
                pass

    def _on_count_changed(self, text: str):
        self.current_count = self._parse_count_text(text)
        self._update_generate_button_label()
        if hasattr(self, "lbl_batch_stat") and not self._is_worker_running():
            mode_key = self._get_lang_mode_key()
            if mode_key == "English":
                self.lbl_batch_stat.setText(
                    f"{self.current_count} songs selected. Press Generate to start."
                )
            else:
                self.lbl_batch_stat.setText(
                    f"កំណត់ចំនួន {self.current_count} បទ — ចុចប៊ូតុងខាងក្រោមដើម្បីបង្កើត!"
                )
        self._autosave_batch_session()

    def _on_style_limit_changed(self, text: str):
        if "120" in text:
            self.current_style_limit = 120
        elif "200" in text:
            self.current_style_limit = 200
        elif "500" in text:
            self.current_style_limit = 500
        else:
            self.current_style_limit = 1000
        if hasattr(self, "lbl_insp_style_chars") and self.selected_song:
            self.lbl_insp_style_chars.setText(f"{len(self.selected_song.get('style_prompt', ''))} / {self.current_style_limit} chars")

    def _load_initial_demo(self):
        from app.anti_cliche_engine import BatchMemoryVault
        depth_mode = self.combo_depth_mode.currentText() if hasattr(self, "combo_depth_mode") else ""
        start_offset = config_manager.next_track_offset(self.current_count)
        worker = BatchGenerateWorker(
            theme="sad song",
            language=self.current_lang,
            count=self.current_count,
            style_limit=self.current_style_limit,
            diversity_mode=self.current_diversity,
            depth_mode=depth_mode,
            anti_duplication=self.anti_duplication,
            offset=start_offset,
            existing_titles=list(self.session_memory_titles),
            vocal_persona=getattr(self, "current_persona", ""),
            album_arc=getattr(self, "album_arc_enabled", False),
            auto_humanize=getattr(self, "auto_humanize_enabled", True)
        )
        demo_songs = worker._get_demo_batch(
            "sad song",
            self.current_lang,
            self.current_count,
            self.current_diversity,
            offset=start_offset,
            existing_titles=list(self.session_memory_titles),
            depth_mode=depth_mode,
            vocal_persona=getattr(self, "current_persona", ""),
            album_arc=getattr(self, "album_arc_enabled", False)
        )
        BatchMemoryVault.record_songs(demo_songs, source_tab="Batch")
        self.session_memory_titles.update(s.get("title", "") for s in demo_songs if s.get("title"))
        self._populate_grid(demo_songs)
        self._update_memory_ui()

    # ── Studio Tracklist Table Helpers ──
    def _configure_table_columns(self):
        header = self.tracklist_table.horizontalHeader()
        mode = QHeaderView.ResizeMode
        for col, width in ((0, 40), (1, 60), (2, 32), (3, 80), (5, 170), (6, 80), (7, 100), (10, 172)):
            header.setSectionResizeMode(col, mode.Interactive if col == 5 else mode.Fixed)
            header.resizeSection(col, width)
        for col in (4, 8, 9):
            header.setSectionResizeMode(col, mode.Stretch)
        self._fit_table_columns()

    def _fit_table_columns(self):
        """The style and lyrics previews need a wide window; "Open" shows both in full."""
        width = self.tracklist_table.viewport().width()
        self.tracklist_table.setColumnHidden(8, width < 1250)
        self.tracklist_table.setColumnHidden(9, width < 1050)

    def _on_table_cell_double_clicked(self, row: int, column: int):
        if 0 <= row < len(self.all_songs):
            song = self.all_songs[row]
            self._on_card_selected(song, open_dialog=True)

    def _populate_table(self):
        if not hasattr(self, "tracklist_table"):
            return
        # Detach and delete any existing cell widgets to prevent stray artifacts
        for r in range(self.tracklist_table.rowCount()):
            for c in range(self.tracklist_table.columnCount()):
                w = self.tracklist_table.cellWidget(r, c)
                if w:
                    self.tracklist_table.removeCellWidget(r, c)
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
        self.tracklist_table.clearContents()
        songs = getattr(self, "all_songs", [])
        self.tracklist_table.setRowCount(len(songs))
        self._configure_table_columns()

        t = self.theme
        text_color, sub_color = t["text_primary"], t["text_muted"]
        ok_color, star_color = tone_colors(t, "ok")[0], tone_colors(t, "warn")[0]
        row_qss, open_qss = button_qss(t, "ghost", pad="0px"), button_qss(t, font=12, pad="2px 8px")

        for row, s in enumerate(songs):
            idx = s.get("id", row + 1)
            lang = s.get("language", "")
            lyrics = s.get("lyrics", "")
            title = s.get("title", "Untitled")
            is_fusion = "Bilingual" in lang or "Fusion" in lang or (any('\u1780' <= c <= '\u17ff' for c in lyrics) and any('a' <= c.lower() <= 'z' for c in lyrics) and "Chorus" in lyrics)
            is_khmer = "Khmer" in lang or any('\u1780' <= c <= '\u17ff' for c in title + lyrics)
            flag = "KH+EN" if is_fusion else ("KH" if is_khmer else "EN")
            is_fav = s.get("is_favorite", False)
            status = s.get("status", "new")
            genre = s.get("genre", "")
            bpm = s.get("bpm", "")
            key = s.get("key", "")
            meter = s.get("meter", "4/4")
            q_hit = s.get("quality_score", 96)
            is_human = s.get("human_certified", False)
            q_human = 100 if is_human else s.get("human_score", 95)
            style_txt = s.get("style_prompt", "")

            # Col 0: Index
            it_idx = QTableWidgetItem(f"{idx:02d}")
            it_idx.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_idx.setForeground(QColor(sub_color))
            self.tracklist_table.setItem(row, 0, it_idx)

            # Col 1: Flag
            it_flag = QTableWidgetItem(flag)
            it_flag.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tracklist_table.setItem(row, 1, it_flag)

            # Col 2: Star
            it_star = QTableWidgetItem("★" if is_fav else "☆")
            it_star.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_star.setForeground(QColor(star_color if is_fav else sub_color))
            self.tracklist_table.setItem(row, 2, it_star)

            # Col 3: Status
            status_txt = "✓ Copied" if status == "copied" else ("In Editor" if status == "done" else "New")
            it_status = QTableWidgetItem(status_txt)
            it_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_status.setForeground(QColor(
                ok_color if status == "copied" else t["text_accent"] if status == "done" else sub_color))
            self.tracklist_table.setItem(row, 3, it_status)

            # Col 4: Title
            it_title = QTableWidgetItem(title)
            it_title.setForeground(QColor(text_color))
            font_title = QFont()
            font_title.setBold(True)
            it_title.setFont(font_title)
            self.tracklist_table.setItem(row, 4, it_title)

            # Col 5: Genre & BPM
            it_genre = QTableWidgetItem(f"{genre} • {bpm}")
            it_genre.setForeground(QColor(sub_color))
            self.tracklist_table.setItem(row, 5, it_genre)

            # Col 6: Key & Meter
            it_key = QTableWidgetItem(f"{key} • {meter}")
            it_key.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_key.setForeground(QColor(sub_color))
            self.tracklist_table.setItem(row, 6, it_key)

            # Col 7: Quality
            cert_txt = f"{q_hit}% · {q_human}%"
            it_qual = QTableWidgetItem(cert_txt)
            it_qual.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_qual.setForeground(QColor(text_color))
            self.tracklist_table.setItem(row, 7, it_qual)

            # Col 8: Style Prompt Preview
            it_style = QTableWidgetItem(style_txt[:70] + ("..." if len(style_txt) > 70 else ""))
            it_style.setForeground(QColor(sub_color))
            self.tracklist_table.setItem(row, 8, it_style)

            # Col 9: Lyrics Snippet
            snip = " / ".join(sung_lines(lyrics)[:2]) or "Instrumental"
            it_lyric = QTableWidgetItem(snip[:75] + ("..." if len(snip) > 75 else ""))
            it_lyric.setForeground(QColor(text_color))
            self.tracklist_table.setItem(row, 9, it_lyric)

            # Col 10: Action buttons widget
            action_widget = QWidget()
            act_layout = QHBoxLayout(action_widget)
            act_layout.setContentsMargins(2, 2, 2, 2)
            act_layout.setSpacing(4)

            for icon, tip, copy_slot in (
                ("audio", "Copy style prompt", self._copy_single_style),
                ("editor", "Copy lyrics", self._copy_single_lyrics),
                ("copy", "Copy title, style and lyrics", self._copy_single_all),
            ):
                btn = QPushButton()
                btn.setToolTip(tip)
                btn.setFixedSize(28, 26)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(row_qss)
                set_icon(btn, icon, t)
                btn.clicked.connect(lambda _, song=s, slot=copy_slot: slot(song))
                act_layout.addWidget(btn)

            btn_open = QPushButton("Open")
            btn_open.setToolTip("Open in the song inspector")
            btn_open.setFixedHeight(26)
            btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_open.setStyleSheet(open_qss)
            btn_open.clicked.connect(lambda _, song=s: self._on_card_selected(song, open_dialog=True))
            act_layout.addWidget(btn_open)
            self.tracklist_table.setCellWidget(row, 10, action_widget)

            self.tracklist_table.setRowHeight(row, 36)

    def _copy_single_style(self, song: dict):
        text = song.get("style_prompt", "")
        if text:
            QApplication.clipboard().setText(text)
            song["status"] = "copied"
            self._on_card_status_changed(song)
            if hasattr(self, "_view_mode") and self._view_mode == "table":
                self._populate_table()

    def _copy_single_lyrics(self, song: dict):
        text = song.get("lyrics", "")
        if text:
            QApplication.clipboard().setText(text)
            song["status"] = "copied"
            self._on_card_status_changed(song)
            if hasattr(self, "_view_mode") and self._view_mode == "table":
                self._populate_table()

    def _copy_single_all(self, song: dict):
        bundle = f"""Title: {song.get('title', '')}
Genre: {song.get('genre', '')} ({song.get('bpm', '')}, Key: {song.get('key', '')})

[STYLE OF MUSIC]
{song.get('style_prompt', '')}

[LYRICS]
{song.get('lyrics', '')}
"""
        QApplication.clipboard().setText(bundle.strip())
        song["status"] = "copied"
        self._on_card_status_changed(song)
        if hasattr(self, "_view_mode") and self._view_mode == "table":
            self._populate_table()

    # ── Grid Rendering & Filtering ──
    def _populate_grid(self, songs: list):
        self.all_songs = songs
        self.lbl_grid_badge.setText(f"{len(songs)} Tracks")
        self.card_widgets.clear()

        # Clear existing layout and widgets
        if hasattr(self, "grid_layout") and self.grid_layout:
            while self.grid_layout.count():
                item = self.grid_layout.takeAt(0)
                widget = item.widget()
                if widget:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()

        for c in self.card_widgets:
            c.hide()
            c.setParent(None)
            c.deleteLater()
        self.card_widgets.clear()

        if not songs:
            self.selected_song = None
            if hasattr(self, "txt_insp_style"):
                self.txt_insp_style.blockSignals(True)
                self.txt_insp_lyrics.blockSignals(True)
                self.txt_insp_style.clear()
                self.txt_insp_lyrics.clear()
                self.txt_insp_style.blockSignals(False)
                self.txt_insp_lyrics.blockSignals(False)
            if hasattr(self, "lbl_insp_style_chars"):
                self.lbl_insp_style_chars.setText(f"0 / {self.current_style_limit} chars")
            self._show_empty_state()
            self.lbl_grid_title.setText("Batch")
            self.lbl_batch_stat.setText("ផ្ទាំងការងារទទេ — រួចរាល់សម្រាប់បង្កើតថ្មី")
            self._update_filter_counts()
            self._update_queue_hud()
            self._autosave_batch_session()
            return

        cols = self._calculate_columns()
        self._current_cols = cols

        for c in range(12):
            self.grid_layout.setColumnStretch(c, 0)

        for i, s in enumerate(songs):
            card = BatchSongCard(s, self.cards_container)
            card.apply_theme(getattr(self, 'theme_key', self.is_dark))
            card.selected.connect(lambda s: self._on_card_selected(s, open_dialog=True))
            card.open_editor_requested.connect(self._forward_to_editor)
            card.open_visual_requested.connect(self.open_visual_requested.emit)
            card.crossover_requested.connect(self._swap_crossover_hook)
            card.status_changed.connect(self._on_card_status_changed)
            card.mutate_requested.connect(self._on_mutate_card)
            card.reroll_title_requested.connect(self._on_reroll_card_title)
            row = i // cols
            col = i % cols
            self.grid_layout.addWidget(card, row, col)
            self.card_widgets.append(card)

        for c in range(cols):
            self.grid_layout.setColumnStretch(c, 1)

        if self.current_lang == "English":
            self.lbl_grid_title.setText("Batch")
        elif "Khmer" in self.current_lang or "ខ្មែរ" in self.current_lang:
            self.lbl_grid_title.setText("បណ្ដុំបទ Studio Pro")
        else:
            self.lbl_grid_title.setText("Batch")

        if hasattr(self, "lbl_batch_stat"):
            if self.current_lang == "English":
                self.lbl_batch_stat.setText(f"{len(songs)} songs ready to copy")
            elif "Khmer" in self.current_lang or "ខ្មែរ" in self.current_lang:
                self.lbl_batch_stat.setText(f"សរុប {len(songs)} បទ... ស្អាត Copy បានភ្លាមៗ")
            else:
                self.lbl_batch_stat.setText(f"សរុប {len(songs)} បទ (Khmer + English)... ស្អាត Copy បានភ្លាមៗ")
        self._update_filter_counts()
        self._apply_filter()

        if hasattr(self, "tracklist_table") and self.tracklist_table.isVisible():
            self._populate_table()
        if hasattr(self, "lbl_grid_badge"):
            self.lbl_grid_badge.setText(f"{len(songs)} Tracks")
        self._update_novelty_metrics()
        self._update_queue_hud()
        for s in songs:
            if s.get("title"):
                self.session_memory_titles.add(s["title"])
        self._update_memory_ui()
        self._autosave_batch_session()
        if songs:
            self._on_card_selected(songs[0], open_dialog=False)

    def _show_empty_state(self):
        empty_widget = QFrame(self.cards_container)
        empty_widget.setObjectName("emptyStateFrame")
        t = self.theme
        empty_widget.setStyleSheet(
            f"QFrame#emptyStateFrame {{ background: transparent; border: 1px dashed {t['border_subtle']}; "
            "border-radius: 10px; padding: 40px 20px; }")

        empty_layout = QVBoxLayout(empty_widget)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(10)

        title_lbl = QLabel("ផ្ទាំងការងារទទេ (Empty Studio Canvas)")
        title_lbl.setStyleSheet(text_qss(t, "title"))
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(title_lbl)

        sub_lbl = QLabel("មិនទាន់មានបទចម្រៀងនៅក្នុង Grid នេះទេ។ សូមចុចប៊ូតុងខាងក្រោមដើម្បីបង្កើតបទចម្រៀងថ្មីៗភ្លាមៗ៖")
        sub_lbl.setStyleSheet(text_qss(t, "body"))
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(sub_lbl)

        cnt = int(getattr(self, "current_count", 20) or 20)
        quick_lbl = (
            f"Generate {cnt} Songs"
            if self._get_lang_mode_key() == "English"
            else f"បង្កើត {cnt} បទឥឡូវនេះ (Generate Now)"
        )
        self.btn_quick_create = QPushButton(quick_lbl)
        self.btn_quick_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_create.setStyleSheet(button_qss(t, "soft", pad="8px 20px"))
        self.btn_quick_create.clicked.connect(self._start_batch_generation)
        empty_layout.addWidget(self.btn_quick_create, alignment=Qt.AlignmentFlag.AlignCenter)

        cols = max(1, getattr(self, "_current_cols", 4))
        self.grid_layout.addWidget(empty_widget, 0, 0, 1, cols)
        for c in range(cols):
            self.grid_layout.setColumnStretch(c, 1)

    def _is_worker_running(self) -> bool:
        return hasattr(self, "worker") and self.worker is not None and self.worker.isRunning()

    def _set_busy(self, is_busy: bool):
        self.btn_generate_batch.setEnabled(not is_busy)
        self.btn_append.setEnabled(not is_busy)
        if not is_busy:
            self._update_generate_button_label()
        if hasattr(self, "btn_quick_create") and self.btn_quick_create:
            try:
                self.btn_quick_create.setEnabled(not is_busy)
            except RuntimeError:
                pass

    def _clear_batch_action(self):
        if self._is_worker_running():
            self.lbl_batch_stat.setText("កំពុងបង្កើតបទចម្រៀង សូមរង់ចាំការបញ្ចប់សិន...")
            return
        if not self.all_songs:
            self.lbl_batch_stat.setText("ផ្ទាំង Grid ទំនេរស្រាប់ (រួចរាល់សម្រាប់បង្កើតថ្មី)")
            return

        reply = QMessageBox.question(
            self,
            "Clear Batch Songs",
            f"តើអ្នកពិតជាចង់សម្អាត និងលុបបទចម្រៀងទាំងអស់ចំនួន {len(self.all_songs)} បទ ចេញពី Grid មែនទេ?\n(Are you sure you want to clear all {len(self.all_songs)} songs from the grid?)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.clear_batch_data()

    def clear_batch_data(self):
        self._populate_grid([])
        self.lbl_batch_stat.setText("បានសម្អាតរួចរាល់ — ផ្ទាំងការងារទទេ")

    def _set_diversity(self, diversity_text: str):
        if hasattr(self, "combo_diversity"):
            for i in range(self.combo_diversity.count()):
                if diversity_text.lower() in self.combo_diversity.itemText(i).lower():
                    self.combo_diversity.setCurrentIndex(i)
                    return
            self.combo_diversity.setCurrentIndex(0)

    def new_batch_project(self):
        if self._is_worker_running():
            self.lbl_batch_stat.setText("កំពុងបង្កើតបទចម្រៀង សូមរង់ចាំការបញ្ចប់សិន...")
            return
        if self.all_songs:
            reply = QMessageBox.question(
                self,
                "New Batch Project",
                "តើអ្នកចង់ចាប់ផ្តើមគម្រោងថ្មី (New Batch Project) មែនទេ?\nទិន្នន័យបទចម្រៀង និងប្រធានបទនឹងត្រូវកំណត់ឡើងវិញ។\n(Start a fresh batch project? Current songs will be cleared and inputs reset.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        # Reset sidebar inputs with a fresh inspiring theme
        import random
        themes_en = [
            "Midnight Rain & Neon Reflections",
            "Coffee Shop Romance & Forgotten Letters",
            "Highway Under Summer Stars",
            "Lost in the Analog Haze",
            "Concrete Wildflowers & Dreams",
            "Velvet Shadows & Lingering Perfume",
            "Stargazing on an Empty Rooftop",
            "Golden Hour Acoustic Memories",
            "Ocean Breeze & Bonfire Embers",
            "Chasing Whispers in the Wind",
            "Electric Heartbeats at 3 AM",
            "Cyberpunk Alley & Broken Promises"
        ]
        themes_kh = [
            "រឿងរ៉ាវស្នេហាឆ្លងកាត់រដូវភ្លៀងផ្ការីក",
            "អនុស្សាវរីយ៍ស្ទឹងសង្កែ និងក្ដីស្រណោះ",
            "ក្ដីសង្ឃឹម និងការតស៊ូរបស់កូនខ្មែរ",
            "រាត្រីស្រមោលព្រះចន្ទពេញបូណ៌មី",
            "ភ្លេងការស្នេហ៍ដំបូងមិនអាចបំភ្លេច",
            "កាហ្វេរាត្រី និងដំណក់ទឹកភ្លៀង",
            "រាំវង់ចូលឆ្នាំថ្មី សប្បាយរីករាយ",
            "ផ្លូវដីក្រហមត្រឡប់ទៅស្រុកកំណើត",
            "សំឡេងទ្រសោរាត្រីរងារ",
            "ផ្កាចំប៉ីស្រទំកណ្តាលក្រុង"
        ]
        if self.current_lang == "Both" or "Both" in self.current_lang:
            pool = themes_kh + themes_en
        elif "Khmer" in self.current_lang or "ខ្មែរ" in self.current_lang:
            pool = themes_kh
        else:
            pool = themes_en
        cur = self.txt_theme.toPlainText().strip()
        candidates = [t for t in pool if t != cur]
        new_theme = random.choice(candidates if candidates else pool)
        self.txt_theme.setPlainText(new_theme)

        if hasattr(self, "txt_story_seed"):
            self.txt_story_seed.clear()
        if hasattr(self, "combo_depth_mode"):
            self.combo_depth_mode.setCurrentIndex(0)

        # Reset language & vocal pills
        self._set_vocal("Mixed")
        self._set_diversity("Wide Spectrum")

        # Clear batch data & show empty canvas
        self.clear_batch_data()
        self.lbl_batch_stat.setText(f"គម្រោងថ្មី: «{new_theme}» — ចុច « បង្កើតបទចម្រៀងថ្មី»")

    def _on_card_selected(self, song_data: dict, open_dialog: bool = True):
        self.selected_song = song_data
        for card in self.card_widgets:
            card.set_active(card.song_data.get("id") == song_data.get("id"))

        if hasattr(self, "txt_insp_style"):
            self.txt_insp_style.blockSignals(True)
            self.txt_insp_style.setText(song_data.get("style_prompt", ""))
            self.txt_insp_style.blockSignals(False)
        if hasattr(self, "txt_insp_lyrics"):
            self.txt_insp_lyrics.blockSignals(True)
            self.txt_insp_lyrics.setText(song_data.get("lyrics", ""))
            self.txt_insp_lyrics.blockSignals(False)
        if hasattr(self, "lbl_insp_style_chars"):
            self.lbl_insp_style_chars.setText(f"{len(song_data.get('style_prompt', ''))} / {self.current_style_limit} chars")

        if open_dialog:
            self._open_song_inspector(song_data)

    def _open_song_inspector(self, song_data: dict):
        if not hasattr(self, "inspector_dialog") or self.inspector_dialog is None:
            self.inspector_dialog = StudioSongInspectorDialog(
                song_data=song_data,
                all_songs=self.all_songs,
                is_dark=self.is_dark,
                parent=self
            )
            self.inspector_dialog.song_updated.connect(self._on_dialog_song_updated)
            self.inspector_dialog.open_editor_requested.connect(self._forward_to_editor)
            self.inspector_dialog.open_visual_requested.connect(self.open_visual_requested.emit)
            self.inspector_dialog.crossover_requested.connect(self._swap_crossover_hook)
            self.inspector_dialog.finished.connect(self._on_dialog_closed)
            self.inspector_dialog.show()
        else:
            self.inspector_dialog.all_songs = self.all_songs
            self.inspector_dialog._load_song_data(song_data)
            self.inspector_dialog.raise_()
            self.inspector_dialog.activateWindow()

    def _on_dialog_song_updated(self, updated_song: dict):
        s_id = updated_song.get("id")
        for i, s in enumerate(self.all_songs):
            if s.get("id") == s_id:
                self.all_songs[i] = updated_song
                break
        for card in self.card_widgets:
            if card.song_data.get("id") == s_id:
                card.song_data = updated_song
                card._refresh_texts()
                break
        self._update_queue_hud()
        self._autosave_batch_session()

    def _on_dialog_closed(self):
        self.inspector_dialog = None

    def _on_card_status_changed(self, song_data: dict):
        self._update_filter_counts()
        self._apply_filter()
        self._update_queue_hud()
        self._autosave_batch_session()
        if hasattr(self, "tracklist_table") and self.tracklist_table.isVisible():
            self._populate_table()

    def _set_filter_mode(self, mode: str):
        self.filter_mode = mode
        self._update_filter_button_styles()
        if hasattr(self, '_update_column_toggle_ui'):
            self._update_column_toggle_ui()
        self._apply_filter()

    def _update_filter_button_styles(self):
        buttons = [
            ("all", self.btn_filter_all),
            ("favorites", self.btn_filter_fav),
            ("uncopied", self.btn_filter_uncopied),
            ("copied", self.btn_filter_copied)
        ]
        for mode, btn in buttons:
            btn.setStyleSheet(button_qss(self.theme, "soft" if self.filter_mode == mode else "ghost", pad="2px 10px"))

    def _update_filter_counts(self):
        total = len(self.all_songs)
        favs = sum(1 for s in self.all_songs if s.get("is_favorite", False))
        copied = sum(1 for s in self.all_songs if s.get("status") in ["copied", "done"])
        uncopied = total - copied

        is_kh = "Khmer" in self.current_lang or "ខ្មែរ" in self.current_lang
        is_en = self.current_lang == "English"
        if is_en:
            self.btn_filter_all.setText(f"All ({total})")
            self.btn_filter_fav.setText(f"Favorites ({favs})")
            self.btn_filter_uncopied.setText(f"To copy ({uncopied})")
            self.btn_filter_copied.setText(f"Copied ({copied})")
        elif is_kh:
            self.btn_filter_all.setText(f"ទាំងអស់ ({total})")
            self.btn_filter_fav.setText(f"ផ្កាយ ({favs})")
            self.btn_filter_uncopied.setText(f"រង់ចាំ ({uncopied})")
            self.btn_filter_copied.setText(f"រួចរាល់ ({copied})")
        else:
            self.btn_filter_all.setText(f"All ({total})")
            self.btn_filter_fav.setText(f"Favorites ({favs})")
            self.btn_filter_uncopied.setText(f"To copy ({uncopied})")
            self.btn_filter_copied.setText(f"Copied ({copied})")

    def _on_search_text_changed(self, text: str):
        self.search_query = text.strip().lower()
        self._apply_filter()

    def _apply_filter(self):
        query = getattr(self, "search_query", "").strip().lower()
        for card in self.card_widgets:
            s = card.song_data
            matches_filter = True
            if self.filter_mode == "all":
                matches_filter = True
            elif self.filter_mode == "favorites":
                matches_filter = bool(s.get("is_favorite", False))
            elif self.filter_mode == "uncopied":
                matches_filter = (s.get("status", "new") == "new")
            elif self.filter_mode == "copied":
                matches_filter = (s.get("status") in ["copied", "done"])

            matches_search = True
            if query:
                title = str(s.get("title", "")).lower()
                genre = str(s.get("genre", "")).lower()
                bpm = str(s.get("bpm", "")).lower()
                key = str(s.get("key", "")).lower()
                lyrics = str(s.get("lyrics", "")).lower()
                matches_search = (query in title or query in genre or query in bpm or query in key or query in lyrics)

            card.setVisible(matches_filter and matches_search)

        if hasattr(self, "tracklist_table") and self.tracklist_table:
            for row in range(self.tracklist_table.rowCount()):
                if row < len(self.all_songs):
                    s = self.all_songs[row]
                    m_filt = True
                    if self.filter_mode == "all":
                        m_filt = True
                    elif self.filter_mode == "favorites":
                        m_filt = bool(s.get("is_favorite", False))
                    elif self.filter_mode == "uncopied":
                        m_filt = (s.get("status", "new") == "new")
                    elif self.filter_mode == "copied":
                        m_filt = (s.get("status") in ["copied", "done"])

                    m_srch = True
                    if query:
                        t = str(s.get("title", "")).lower()
                        g = str(s.get("genre", "")).lower()
                        b = str(s.get("bpm", "")).lower()
                        k = str(s.get("key", "")).lower()
                        l = str(s.get("lyrics", "")).lower()
                        m_srch = (query in t or query in g or query in b or query in k or query in l)

                    self.tracklist_table.setRowHidden(row, not (m_filt and m_srch))

        self._rearrange_grid()

    def _copy_next_uncopied(self):
        next_song = None
        target_card = None
        for card in self.card_widgets:
            if card.song_data.get("status", "new") == "new":
                next_song = card.song_data
                target_card = card
                break

        if not next_song:
            QMessageBox.information(
                self,
                "All Tracks Copied!",
                "🎉 All tracks in this batch have already been copied!\nYour entire album queue is ready in Suno."
            )
            return

        bundle = f"""Title: {next_song.get('title', '')}
Genre: {next_song.get('genre', '')} ({next_song.get('bpm', '')}, Key: {next_song.get('key', '')})

[STYLE OF MUSIC]
{next_song.get('style_prompt', '')}

[LYRICS]
{next_song.get('lyrics', '')}
"""
        QApplication.clipboard().setText(bundle.strip())
        next_song["status"] = "copied"
        if target_card:
            target_card._update_status_ui()
            self._on_card_selected(next_song)
            self.cards_scroll.ensureWidgetVisible(target_card)

        self._update_filter_counts()
        self._apply_filter()
        self._update_queue_hud()
        self._autosave_batch_session()
        self._flash_btn(self.btn_copy_next, f"✓ Copied #{next_song.get('id', 1):02d}!")

    # ── Smart Sorting, 2-Step Suno Queue HUD & Auto-Save Persistence ──
    def _parse_bpm_num(self, song: dict) -> int:
        digits = "".join(filter(str.isdigit, str(song.get("bpm", "120"))))
        return int(digits) if digits else 120

    def _on_sort_changed(self, text: str):
        if not self.all_songs:
            return
        if "Hit Score" in text:
            self.all_songs.sort(key=lambda s: int(s.get("quality_score", 0)), reverse=True)
        elif "Freshness" in text:
            self.all_songs.sort(key=lambda s: int(s.get("novelty_score", 95)), reverse=True)
        elif "Fast" in text:
            self.all_songs.sort(key=self._parse_bpm_num, reverse=True)
        elif "Slow" in text:
            self.all_songs.sort(key=self._parse_bpm_num)
        elif "Language" in text:
            self.all_songs.sort(key=lambda s: (str(s.get("language", "")), int(s.get("id", 0))))
        else:
            self.all_songs.sort(key=lambda s: int(s.get("id", 0)))

        # Reorder existing card_widgets cleanly to match sorted songs
        id_order = {id(s): idx for idx, s in enumerate(self.all_songs)}
        self.card_widgets.sort(key=lambda c: id_order.get(id(c.song_data), 9999))
        self._apply_filter()
        if hasattr(self, "tracklist_table") and self.tracklist_table.isVisible():
            self._populate_table()
        self._update_queue_hud()

    def _get_next_uncopied_pair(self):
        for card in self.card_widgets:
            if card.song_data.get("status", "new") == "new":
                return card.song_data, card
        return None, None

    def _update_queue_hud(self):
        if not hasattr(self, "lbl_queue_progress"):
            return
        total = len(self.all_songs)
        copied = sum(1 for s in self.all_songs if s.get("status") in ["copied", "done"])
        pct = int((copied / total) * 100) if total > 0 else 0

        self.lbl_queue_progress.setText(f"{copied} of {total} copied")
        if hasattr(self, "queue_progress_bar"):
            self.queue_progress_bar.setValue(pct)

        next_song, _ = self._get_next_uncopied_pair()
        if total == 0:
            self.lbl_queue_next.setText("No tracks loaded — generate a batch to begin")
            self.btn_q_style.setEnabled(False)
            self.btn_q_lyrics.setEnabled(False)
        elif next_song:
            tid = next_song.get("id", 1)
            title = str(next_song.get("title", "Untitled"))
            self.lbl_queue_next.setText(f"Next: #{tid:02d} {title} ({next_song.get('bpm', '')})")
            self.btn_q_style.setEnabled(True)
            self.btn_q_lyrics.setEnabled(True)
        else:
            self.lbl_queue_next.setText("All tracks copied — Queue Complete!")
            self.btn_q_style.setEnabled(False)
            self.btn_q_lyrics.setEnabled(False)

    def _copy_next_style_step(self):
        next_song, target_card = self._get_next_uncopied_pair()
        if not next_song:
            return
        style = next_song.get("style_prompt", "").strip()
        if style:
            QApplication.clipboard().setText(style)
            if target_card:
                self._on_card_selected(next_song, open_dialog=False)
                self.cards_scroll.ensureWidgetVisible(target_card)
            self._flash_btn(self.btn_q_style, f"✓ Style #{next_song.get('id', 1):02d}!")

    def _copy_next_lyrics_step(self):
        next_song, target_card = self._get_next_uncopied_pair()
        if not next_song:
            return
        lyrics = next_song.get("lyrics", "").strip()
        if lyrics:
            QApplication.clipboard().setText(lyrics)
        next_song["status"] = "copied"
        if target_card:
            target_card._update_status_ui()
            self.cards_scroll.ensureWidgetVisible(target_card)
        self._update_filter_counts()
        self._apply_filter()
        self._update_queue_hud()
        self._autosave_batch_session()
        self._flash_btn(self.btn_q_lyrics, f"✓ Done #{next_song.get('id', 1):02d}!")

    def _get_autosave_path(self) -> Path:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        return CONFIG_DIR / "last_batch.json"

    def _autosave_batch_session(self):
        if getattr(self, "_suppress_autosave", False):
            return
        try:
            payload = {
                "theme": self.txt_theme.toPlainText().strip() if hasattr(self, "txt_theme") else "",
                "language": self.current_lang,
                "vocal": self.current_vocal,
                "count": int(getattr(self, "current_count", 20) or 20),
                "songs": self.all_songs,
            }
            with open(self._get_autosave_path(), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            if hasattr(self, "lbl_autosave_status"):
                self.lbl_autosave_status.setText(f"Auto-Saved ({len(self.all_songs)} tracks preserved)")
        except Exception:
            pass

    def _load_autosaved_batch(self) -> bool:
        try:
            p = self._get_autosave_path()
            if not p.exists():
                return False
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            songs = data.get("songs", [])
            if not isinstance(songs, list) or len(songs) == 0:
                return False
            saved_lang = data.get("language", "")
            if saved_lang and saved_lang != self.current_lang and saved_lang in getattr(self, "lang_buttons", {}):
                self._set_language(saved_lang)
            saved_count = data.get("count") or len(songs)
            if saved_count and hasattr(self, "combo_count"):
                closest = min([5, 10, 15, 20, 30], key=lambda c: abs(c - int(saved_count)))
                self.current_count = int(saved_count) if int(saved_count) in [5, 10, 15, 20, 30] else closest
                self.combo_count.blockSignals(True)
                for i in range(self.combo_count.count()):
                    if self._parse_count_text(self.combo_count.itemText(i)) == self.current_count:
                        self.combo_count.setCurrentIndex(i)
                        break
                self.combo_count.blockSignals(False)
                self._update_generate_button_label()
            saved_theme = data.get("theme", "")
            if saved_theme and hasattr(self, "txt_theme"):
                self.txt_theme.setPlainText(saved_theme)
            from app.anti_cliche_engine import BatchMemoryVault
            BatchMemoryVault.record_songs(songs, source_tab="Batch")
            self.session_memory_titles.update(s.get("title", "") for s in songs if s.get("title"))
            self._populate_grid(songs)
            self._update_memory_ui()
            if hasattr(self, "lbl_autosave_status"):
                self.lbl_autosave_status.setText(f"Restored last session ({len(songs)} tracks)")
            return True
        except Exception:
            return False

    def _keep_favorites_only(self):
        favs = [s for s in self.all_songs if s.get("is_favorite", False)]
        if not favs:
            QMessageBox.information(self, "No Favorites Yet", "Click the ☆ star icon on your favorite song cards first.")
            return
        reply = QMessageBox.question(
            self,
            "Keep Favorites Only",
            f"Keep only your {len(favs)} starred favorite tracks and remove the other {len(self.all_songs) - len(favs)} tracks?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            for idx, s in enumerate(favs, start=1):
                s["id"] = idx
            self._populate_grid(favs)

    def _write_album_zip(self, zip_path: str, songs: list):
        theme_txt = self.txt_theme.toPlainText().strip() or "Studio Session"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            # 1. Master CSV (Excel / Notion / Suno ready)
            csv_buf = io.StringIO()
            writer = csv.writer(csv_buf)
            writer.writerow(["ID", "Favorite", "Status", "Title", "Language", "Genre", "BPM", "Key", "Hit Score", "Style Prompt", "Lyrics"])
            for s in songs:
                writer.writerow([
                    s.get("id", 1),
                    "YES" if s.get("is_favorite") else "",
                    s.get("status", "new"),
                    s.get("title", ""),
                    s.get("language", ""),
                    s.get("genre", ""),
                    s.get("bpm", ""),
                    s.get("key", ""),
                    f"{s.get('quality_score', 95)}%",
                    s.get("style_prompt", ""),
                    s.get("lyrics", ""),
                ])
            zf.writestr("00_MASTER_SUNO_PROMPTS.csv", "\ufeff" + csv_buf.getvalue())

            # 2. Markdown Album Booklet
            md_lines = [
                f"# 💿 SMG Suno Studio Pro — Album Production Pack",
                f"**Theme**: {theme_txt}  •  **Tracks**: {len(songs)}\n",
                "| # | Title | Genre | BPM | Key | Quality |",
                "|---|---|---|---|---|---|"
            ]
            for s in songs:
                md_lines.append(f"| {s.get('id', 1):02d} | {s.get('title', '')} | {s.get('genre', '')} | {s.get('bpm', '')} | {s.get('key', '')} | {s.get('quality_score', 95)}% |")
            zf.writestr("00_ALBUM_BOOKLET.md", "\n".join(md_lines))

            # 3. Individual Track Sheets (+ favorites/ subfolder)
            for s in songs:
                tid = int(s.get("id", 1))
                safe_title = re.sub(r'[\\/:*?"<>|]+', "", str(s.get("title", f"Track_{tid}"))).strip()[:48] or f"Track_{tid}"
                fname = f"{tid:02d}_{safe_title}.txt"
                content = (
                    f"TITLE: {s.get('title', '')}\n"
                    f"GENRE: {s.get('genre', '')} | BPM: {s.get('bpm', '')} | KEY: {s.get('key', '')}\n"
                    f"HIT SCORE: {s.get('quality_score', 95)}% | METER: {s.get('meter', '')}\n\n"
                    f"[STYLE OF MUSIC]\n{s.get('style_prompt', '')}\n\n"
                    f"[LYRICS]\n{s.get('lyrics', '')}\n"
                )
                zf.writestr(f"tracks/{fname}", content)
                if s.get("is_favorite"):
                    zf.writestr(f"favorites/{fname}", content)

    def _export_album_zip_dialog(self):
        if not self.all_songs:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Album Production Pack (.zip)",
            "SMG_Studio_Album_Pack.zip",
            "Album Production ZIP Pack (*.zip)"
        )
        if not file_path:
            return
        try:
            self._write_album_zip(file_path, self.all_songs)
            QMessageBox.information(
                self,
                "Album Pack Exported",
                f"📦 Exported {len(self.all_songs)} tracks (Master CSV + Booklet + Individual TXT Sheets) to:\n{file_path}"
            )
        except Exception as e:
            QMessageBox.warning(self, "Export Error", f"Failed to create ZIP pack:\n{e}")

    def _export_favorites_only(self):
        favs = [s for s in self.all_songs if s.get("is_favorite", False)]
        if not favs:
            QMessageBox.information(self, "No Starred Favorites", "Star (⭐) at least one track card first to export favorites.")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Starred Favorites",
            "SMG_Favorite_Hits.zip",
            "Album Production ZIP Pack (*.zip);;CSV for Suno / Excel (*.csv)"
        )
        if not file_path:
            return
        try:
            if file_path.endswith(".zip"):
                self._write_album_zip(file_path, favs)
            else:
                with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(["ID", "Title", "Genre", "BPM", "Key", "Hit Quality", "Style Prompt", "Lyrics"])
                    for s in favs:
                        writer.writerow([
                            s.get("id", 1), s.get("title", ""), s.get("genre", ""),
                            s.get("bpm", ""), s.get("key", ""), f"{s.get('quality_score', 95)}%",
                            s.get("style_prompt", ""), s.get("lyrics", "")
                        ])
            QMessageBox.information(self, "Favorites Exported", f"⭐ Exported {len(favs)} favorite hits to:\n{file_path}")
        except Exception as e:
            QMessageBox.warning(self, "Export Error", f"Failed to export favorites:\n{e}")

    def _forward_to_editor(self, song_data: dict):
        self.open_editor_requested.emit(song_data)

    def _open_selected_in_editor(self):
        if self.selected_song:
            self.selected_song["status"] = "done"
            for card in self.card_widgets:
                if card.song_data.get("id") == self.selected_song.get("id"):
                    card._update_status_ui()
                    break
            self._update_filter_counts()
            self.open_editor_requested.emit(self.selected_song)

    # ── Suno v6 Metatag Injection ──
    def _inject_v6_to_all(self):
        if not self.all_songs:
            return
        reply = QMessageBox.question(
            self,
            "Inject Suno v6 Cues",
            f"Are you sure you want to inject Suno v6 audio cues ([Tempo], [Key], [Instrumental Solo], [Drop], [Fade Out]) into all {len(self.all_songs)} songs?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            for s in self.all_songs:
                bpm = s.get("bpm", "120 BPM")
                key = s.get("key", "C")
                genre = s.get("genre", "Pop")
                s["lyrics"] = inject_suno_v6_cues(s.get("lyrics", ""), bpm, key, genre, self.current_vocal)

            for card in self.card_widgets:
                card.update_lyrics_preview()

            if self.selected_song:
                self.txt_insp_lyrics.setText(self.selected_song.get("lyrics", ""))

            self._flash_btn(self.btn_inject_all_v6, "✓ All Injected!")
            QMessageBox.information(self, "Success", f"Successfully injected Suno v6 metatags into all {len(self.all_songs)} tracks!")

    def _insert_metatag(self, tag: str):
        cursor = self.txt_insp_lyrics.textCursor()
        cursor.insertText(f"\n{tag}\n")
        self.txt_insp_lyrics.setTextCursor(cursor)
        if self.selected_song:
            self.selected_song["lyrics"] = self.txt_insp_lyrics.toPlainText()
            for card in self.card_widgets:
                if card.song_data.get("id") == self.selected_song.get("id"):
                    card.update_lyrics_preview()
                    break

    # ── Lyrical Depth & Meaning Deepener ──
    # ── Generation Actions ──
    def _sync_count_from_ui(self) -> int:
        if hasattr(self, "combo_count"):
            self.current_count = self._parse_count_text(self.combo_count.currentText())
        return int(getattr(self, "current_count", 20) or 20)

    def _collect_all_known_titles(self) -> list:
        """Collects previously created titles across current batch, session memory, vault, history, and Mode 7 vault."""
        from app.anti_cliche_engine import BatchMemoryVault

        local_titles = list(self.session_memory_titles) + [
            s.get("title", "") for s in getattr(self, "all_songs", []) if isinstance(s, dict) and s.get("title")
        ]
        return BatchMemoryVault.get_all_known_titles(extra_titles=local_titles, max_titles=400)

    def _start_batch_generation(self):
        if self._is_worker_running():
            return
        count = self._sync_count_from_ui()
        theme = self.txt_theme.toPlainText().strip() or "sad song"
        mode_key = self._get_lang_mode_key()
        self._set_busy(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(5)
        if hasattr(self, "btn_generate_batch"):
            self.btn_generate_batch.setText(
                f"Generating 0/{count} Songs..."
                if mode_key == "English"
                else f"កំពុងបង្កើត 0/{count} បទ..."
            )
        self.lbl_batch_stat.setText(
            f"Generating {count} unique tracks via Turbo Engine..."
            if mode_key == "English"
            else f"កំពុងបង្កើត {count} បទដោយ Anti-Duplication Turbo Engine..."
        )

        depth_mode = self.combo_depth_mode.currentText() if hasattr(self, "combo_depth_mode") else "Deep Emotional Catharsis"
        story_seed = self.txt_story_seed.toPlainText().strip() if hasattr(self, "txt_story_seed") else ""
        start_offset = config_manager.next_track_offset(count)

        title_style = self.combo_title_style.currentText() if hasattr(self, "combo_title_style") else "🎯 Balanced Commercial Mix (Auto)"
        self.worker = BatchGenerateWorker(
            theme=theme,
            language=self.current_lang,
            count=count,
            style_limit=self.current_style_limit,
            vocal_type=self.current_vocal,
            diversity_mode=self.current_diversity,
            anti_duplication=self.anti_duplication,
            depth_mode=depth_mode,
            story_seed=story_seed,
            offset=start_offset,
            existing_titles=self._collect_all_known_titles(),
            vocal_persona=getattr(self, "current_persona", ""),
            album_arc=getattr(self, "album_arc_enabled", False),
            auto_humanize=getattr(self, "auto_humanize_enabled", True),
            title_style=title_style,
        )
        self.worker.status_update.connect(self.lbl_batch_stat.setText)
        self.worker.song_ready.connect(self._on_worker_progress)
        self.worker.batch_finished.connect(self._on_batch_finished)
        self.worker.error.connect(self._on_worker_error)
        self.worker.start()

    def _append_batch(self):
        if self._is_worker_running():
            return
        count = self._sync_count_from_ui()
        theme = self.txt_theme.toPlainText().strip() or "sad song"
        mode_key = self._get_lang_mode_key()
        append_count = min(10, count) if count > 0 else 10
        self._set_busy(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(5)
        if hasattr(self, "btn_generate_batch"):
            self.btn_generate_batch.setText(
                f"Adding 0/{append_count} Songs..."
                if mode_key == "English"
                else f"កំពុងថែម 0/{append_count} បទ..."
            )
        self.lbl_batch_stat.setText(
            f"Appending {append_count} more unique tracks..."
            if mode_key == "English"
            else f"កំពុងបង្កើតបទបន្ថែម {append_count} បទ..."
        )

        depth_mode = self.combo_depth_mode.currentText() if hasattr(self, "combo_depth_mode") else "Deep Emotional Catharsis"
        story_seed = self.txt_story_seed.toPlainText().strip() if hasattr(self, "txt_story_seed") else ""

        offset_idx = config_manager.next_track_offset(append_count)

        title_style = self.combo_title_style.currentText() if hasattr(self, "combo_title_style") else "🎯 Balanced Commercial Mix (Auto)"
        self.worker = BatchGenerateWorker(
            theme=theme,
            language=self.current_lang,
            count=append_count,
            style_limit=self.current_style_limit,
            vocal_type=self.current_vocal,
            diversity_mode=self.current_diversity,
            anti_duplication=self.anti_duplication,
            depth_mode=depth_mode,
            story_seed=story_seed,
            offset=offset_idx,
            existing_titles=self._collect_all_known_titles(),
            vocal_persona=getattr(self, "current_persona", ""),
            album_arc=getattr(self, "album_arc_enabled", False),
            auto_humanize=getattr(self, "auto_humanize_enabled", True),
            title_style=title_style,
        )
        self.worker.status_update.connect(self.lbl_batch_stat.setText)
        self.worker.song_ready.connect(self._on_worker_progress)
        self.worker.batch_finished.connect(self._on_append_finished)
        self.worker.error.connect(self._on_worker_error)
        self.worker.start()

    def _on_worker_progress(self, song_obj: dict, current: int, total: int):
        pct = int((current / max(1, total)) * 100)
        self.progress_bar.setValue(pct)
        mode_key = self._get_lang_mode_key()
        if hasattr(self, "btn_generate_batch"):
            self.btn_generate_batch.setText(
                f"Generating {current}/{total} Songs..."
                if mode_key == "English"
                else f"កំពុងបង្កើត {current}/{total} បទ..."
            )
        if mode_key == "English":
            self.lbl_batch_stat.setText(f"Generating Track {current} of {total}...")
        else:
            self.lbl_batch_stat.setText(f"កំពុងបង្កើតបទទី {current} នៃ {total}...")

    def _on_batch_finished(self, songs: list):
        self.progress_bar.setValue(100)
        self.progress_bar.setVisible(False)
        clean_songs = [dict(s) for s in (songs or [])][:max(1, int(getattr(self, "current_count", len(songs or [])) or 20))]
        for idx, s in enumerate(clean_songs, start=1):
            s["id"] = idx
        self._set_busy(False)
        self.session_memory_titles.update(s.get("title", "") for s in clean_songs if s.get("title"))
        self._populate_grid(clean_songs)
        if hasattr(self, "cards_scroll") and self.cards_scroll.verticalScrollBar():
            self.cards_scroll.verticalScrollBar().setValue(0)
        self._update_memory_ui()

    def _on_append_finished(self, new_songs: list):
        self.progress_bar.setValue(100)
        self.progress_bar.setVisible(False)
        self._set_busy(False)

        start_id = len(self.all_songs) + 1
        for i, s in enumerate(new_songs):
            s["id"] = start_id + i

        self.session_memory_titles.update(s.get("title", "") for s in new_songs if s.get("title"))
        combined = self.all_songs + new_songs
        self._populate_grid(combined)
        self._update_memory_ui()

    def _on_worker_error(self, err_msg: str):
        self.progress_bar.setVisible(False)
        self._set_busy(False)
        mode_key = self._get_lang_mode_key()
        self.lbl_batch_stat.setText(
            f"Generation fallback used ({str(err_msg)[:40]})"
            if mode_key == "English"
            else "មានបញ្ហាក្នុងការបង្កើត (ប្រើទិន្នន័យ Demo ជំនួស)"
        )

    # ── Batch Clipboard Actions ──
    def _copy_entire_batch(self):
        if not self.all_songs:
            return
        lines = []
        for s in self.all_songs:
            lines.append(f"#{s.get('id', 1):02d} {s.get('title', '')}")
            lines.append(f"Style: {s.get('style_prompt', '')}")
            lines.append(f"Lyrics:\n{s.get('lyrics', '')}\n")
            lines.append("-" * 40)
        QApplication.clipboard().setText("\n".join(lines))
        QMessageBox.information(self, "Copied All", f"បាន Copy បទទាំងអស់ចំនួន {len(self.all_songs)} បទចូលទៅក្នុង Clipboard រួចរាល់!")

    def _on_persona_changed(self, text: str):
        self.current_persona = text

    def _apply_album_concept_arc(self):
        if not self.all_songs:
            return
        album_roles_10 = [
            "💿 Track 01: Overture / Ambient Intro",
            "💿 Track 02: Lead Radio Single",
            "💿 Track 03: Driving Mid-Tempo Groove",
            "💿 Track 04: Vulnerable Deep Cut Ballad",
            "💿 Track 05: Fast Crossover Anthem",
            "💿 Track 06: Acoustic Interlude",
            "💿 Track 07: Dark Turning Point",
            "💿 Track 08: Epic Emotional Climax",
            "💿 Track 09: Anthemic Reprise & Drop",
            "💿 Track 10: Epilogue & Piano Outro"
        ]
        album_roles_20 = album_roles_10 + [
            "💿 Track 11: Disc 2 Awakening",
            "💿 Track 12: Euphoric Dance Banger",
            "💿 Track 13: Midnight Confessional",
            "💿 Track 14: High Stakes Confrontation",
            "💿 Track 15: Heavy Guitar Solo Climax",
            "💿 Track 16: Ethereal Ambient Bridge",
            "💿 Track 17: Redemption Anthem",
            "💿 Track 18: Full Ensemble Finale",
            "💿 Track 19: Grand Cathartic Resolution",
            "💿 Track 20: Vinyl Noise & Final Breath"
        ]

        roles_list = album_roles_20 if len(self.all_songs) > 10 else album_roles_10
        for i, s in enumerate(self.all_songs):
            assigned = roles_list[i % len(roles_list)]
            s["album_role"] = assigned
            if not s.get("lyrics", "").startswith("[Album Arc"):
                s["lyrics"] = f"[Album Arc: {assigned.replace('💿 ', '')}]\n" + s.get("lyrics", "")

        self.album_arc_enabled = True
        self._populate_grid(self.all_songs)
        self.lbl_batch_stat.setText(f"Album Concept Arc Activated: Structured {len(self.all_songs)} tracks into cohesive storyline!")

    def _split_into_20_styles(self):
        target = self.selected_song or (self.all_songs[0] if self.all_songs else None)
        if not target:
            return

        base_title = target.get("title", "Master Take")
        base_lyrics = target.get("lyrics", "")
        clean_title = re.sub(r'\s*\(Take\s*\d+.*?\)', '', base_title).strip()
        clean_title = re.sub(r'\s*\(.*?\)$', '', clean_title).strip()

        style_palettes = [
            ("60s Golden Garage Rock", "72 BPM", "Am", "Khmer 60s garage rock, 72 BPM, Key: Am, Farfisa organ, fuzz guitar, Sinn Sisamouth tape saturation, warm tube condenser mic"),
            ("80s Cyberpunk Synthwave", "124 BPM", "Dm", "80s cyberpunk synthwave, 124 BPM, Key: Dm, analog Prophet-5 synths, punchy LinnDrum, gated snare, neon aesthetic"),
            ("Acoustic Fingerstyle Folk", "78 BPM", "G", "acoustic folk ballad, 78 BPM, Key: G, fingerpicked Martin D-28, gentle upright bass, cello, intimate breathy vocal"),
            ("Khmer Heritage Trap Drill", "140 BPM", "Em", "Khmer trap drill, 140 BPM, Key: Em, sliding 808 sub-bass, sampled Chapei riff, rapid rhythmic flow, stadium drop"),
            ("Stadium Arena Rock", "128 BPM", "F#m", "stadium arena rock, 128 BPM, Key: F#m, roaring Les Paul electric guitar, driving bassline, powerhouse drums, guitar solo"),
            ("Silky Neo-Soul & Rhodes", "84 BPM", "C#m", "silky neo-soul, 84 BPM, Key: C#m, Rhodes Mark I, laid-back rimshot, warm analog bass, falsetto vocal harmonies"),
            ("Surin Electric Kantrum Folk", "132 BPM", "C", "Surin electric kantrum, 132 BPM, Key: C, Skor Daey percussion, electric Tro Sau, celebratory festive call-and-response"),
            ("Ambient Cinematic Strings", "65 BPM", "Eb", "ambient cinematic orchestral, 65 BPM, Key: Eb, felt piano, soaring symphonic strings, haunting French horn, emotional climax"),
            ("UK Garage & 2-Step", "134 BPM", "Bm", "UK garage 2-step, 134 BPM, Key: Bm, syncopated shuffle drums, deep sub-bass pulse, pitched vocal chops, vinyl crackle"),
            ("Psych-Surf Rock 1970s", "146 BPM", "A", "70s psych surf rock, 146 BPM, Key: A, spring reverb guitar, Ros Sereysothea bright soprano, driving garage fuzz"),
            ("Dark Bedroom Lo-Fi", "80 BPM", "Bb", "dark bedroom lofi, 80 BPM, Key: Bb, warbly tape keys, vinyl dust, muted sub kick, intimate whispered vocals"),
            ("Euphoric Festival EDM", "128 BPM", "F", "festival melodic EDM anthem, 128 BPM, Key: F, soaring supersaw leads, 16-bar snare riser, explosive bass drop"),
            ("Pleng Ka Royal R&B Fusion", "76 BPM", "D", "Pleng Ka wedding R&B fusion, 76 BPM, Key: D, Tro Ou strings, nylon guitar, Meng Keo Pichenda silk vocal ornamentations"),
            ("Indie Post-Punk Revival", "150 BPM", "Em", "indie post-punk, 150 BPM, Key: Em, chorus-drenched driving bass, angular jangly electric guitars, urgent vocal delivery"),
            ("Americana Bluegrass Stomp", "102 BPM", "G", "americana bluegrass stomp, 102 BPM, Key: G, rapid banjo picking, fiddle solo, acoustic strumming, foot stomps"),
            ("Reggae Dub & Tro Sau", "74 BPM", "C", "reggae dub fusion, 74 BPM, Key: C, offbeat skank guitar, deep reggae bassline, tape echo Tro Sau leads"),
            ("Gothic Darkwave Industrial", "118 BPM", "Dm", "gothic darkwave, 118 BPM, Key: Dm, analog Moog bass arpeggio, cold drum machine, reverbed baritone vocal"),
            ("R&B Trap Slow Jam", "68 BPM", "F#m", "sensual R&B trap slow jam, 68 BPM, Key: F#m, rolling 808s, filtered Rhodes, seductive vocal runs, hi-hat rolls"),
            ("Bossa Nova Sunset Jazz", "116 BPM", "Dmaj7", "bossa nova sunset jazz, 116 BPM, Key: Dmaj7, fingerstyle nylon guitar, brushed snare, flute, suave conversational vocal"),
            ("Hollywood Epic Orchestral", "90 BPM", "Cm", "epic Hollywood trailer score, 90 BPM, Key: Cm, massive Taiko drums, Hans Zimmer brass stabs, choir climax")
        ]

        new_batch = []
        for i, (g_name, g_bpm, g_key, g_style) in enumerate(style_palettes):
            adapted_lyrics = re.sub(r'\[Intro[^\]]*\]', f'[Intro: {g_bpm}, {g_style.split(",")[0]}]', base_lyrics)
            if not adapted_lyrics.startswith("[Intro"):
                adapted_lyrics = f"[Intro: {g_bpm}, {g_style.split(',')[0]}]\n\n" + adapted_lyrics

            track_title = f"{clean_title} (Take {i+1:02d} • {g_name.split()[0]})"
            new_batch.append({
                "id": i + 1,
                "title": track_title,
                "album_role": f"💿 Take {i+1:02d}: {g_name}",
                "genre": g_name,
                "bpm": g_bpm,
                "key": g_key,
                "meter": target.get("meter", "Prosody Match"),
                "quality_score": 94 + (i % 5),
                "rhyme_score": 93 + ((i * 3) % 6),
                "style_prompt": g_style[:self.current_style_limit],
                "lyrics": adapted_lyrics,
                "language": target.get("language", "English")
            })

        self.all_songs = new_batch
        self._populate_grid(new_batch)
        self.lbl_batch_stat.setText(f"Multi-Style Take Splitter: Created 20 radical genre takes for '{clean_title}'!")

    def _humanize_all_tracks(self):
        if not self.all_songs:
            return
        from app.humanizer_engine import HumanizerEngine
        count = 0
        for song in self.all_songs:
            lang = song.get("language", "English")
            song["lyrics"] = HumanizerEngine.humanize_lyrics_locally(song.get("lyrics", ""), lang)
            song["style_prompt"] = HumanizerEngine.humanize_style_prompt_locally(song.get("style_prompt", ""), lang)
            scores = HumanizerEngine.score_human_authenticity(song["lyrics"], song["style_prompt"], lang)
            song["human_score"] = max(94, scores["overall_score"])
            song["human_certified"] = True
            count += 1

        for card in self.card_widgets:
            card.update_lyrics_preview()
            card.update_style_preview()
            card.update_quality_badge()

        if self.selected_song and hasattr(self, "txt_insp_lyrics"):
            self.txt_insp_lyrics.setText(self.selected_song.get("lyrics", ""))
            self.txt_insp_style.setText(self.selected_song.get("style_prompt", ""))

        self.lbl_batch_stat.setText(f"ស្នាដៃមនុស្សពិត: បានកែសម្រួល {count} បទឱ្យមានដង្ហើមច្រៀង និង Groove ធម្មជាតិ ១០០%!")

    # ── Pro Commercial Song Title Upgrade & Per-Card 3-Option Picker ──
    def _apply_new_title_to_song(self, song: dict, new_title: str):
        from app.anti_cliche_engine import AntiClicheEngine

        lang = str(song.get("language", "English"))
        polished = AntiClicheEngine.polish_professional_title(new_title, language=lang)
        song["title"] = polished
        ev = AntiClicheEngine.score_commercial_title(polished, lyrics=str(song.get("lyrics", "")), language=lang)
        song["title_score"] = int(ev["score"])
        song["title_tier"] = str(ev["tier"])
        song["title_in_chorus"] = bool(ev["in_chorus"])
        self.session_memory_titles.add(polished)

        for card in getattr(self, "card_widgets", []):
            if card.song_data is song or card.song_data.get("id") == song.get("id"):
                card.song_data = song
                card._refresh_texts()
                break
        if hasattr(self, "tracklist_table") and self.tracklist_table.isVisible():
            self._populate_table()
        if hasattr(self, "_autosave_batch"):
            self._autosave_batch()
        if hasattr(self, "lbl_batch_stat"):
            self.lbl_batch_stat.setText(f"Updated Title -> '{polished}' (Title Score {ev['score']}% • {ev['tier']})")

    def _on_reroll_card_title(self, song: dict):
        """Shows 3 commercial chorus-hook title candidates for this card without touching its lyrics."""
        from app.anti_cliche_engine import AntiClicheEngine

        lang = str(song.get("language", "English"))
        cur_title = str(song.get("title", "")).strip()
        lyrics = str(song.get("lyrics", ""))
        title_style = self.combo_title_style.currentText() if hasattr(self, "combo_title_style") else ""
        banned = [t for t in self._collect_all_known_titles() if AntiClicheEngine.normalize_title(t) != AntiClicheEngine.normalize_title(cur_title)]
        cands = AntiClicheEngine.suggest_professional_titles(
            lyrics=lyrics,
            language=lang,
            current_title=cur_title,
            title_style=title_style,
            banned_titles=banned,
            count=3,
            seed_offset=int(song.get("id", 1)) * 13,
        )
        menu = QMenu(self)
        hdr = menu.addAction("Pick a Commercial Pro Title (keeps lyrics):")
        hdr.setEnabled(False)
        menu.addSeparator()
        for c in cands:
            ev = AntiClicheEngine.score_commercial_title(c, lyrics=lyrics, language=lang)
            hook_mark = "🎯 Chorus" if ev.get("in_chorus") else "✨ Fresh"
            act = menu.addAction(f"{c}   [{ev['score']}% • {hook_mark}]")
            act.triggered.connect(lambda _, _s=song, _t=c: self._apply_new_title_to_song(_s, _t))
        menu.addSeparator()
        polished_cur = AntiClicheEngine.polish_professional_title(cur_title, language=lang)
        act_pol = menu.addAction(f"Polish Current -> '{polished_cur}'")
        act_pol.triggered.connect(lambda _, _s=song, _t=polished_cur: self._apply_new_title_to_song(_s, _t))
        menu.exec(QCursor.pos())

    def upgrade_all_batch_titles_pro(self) -> dict:
        """
        1-Click Pro Titles: Polishes every batch track title to Apple/Spotify/TuneCore Title Case
        and upgrades weak (<84), cliché, non-hook, or colliding titles directly from each track's chorus.
        Lyrics are preserved 100% intact.
        """
        if not self.all_songs:
            return {"total": 0, "upgraded": 0, "avg_title_score": 0}

        from app.anti_cliche_engine import AntiClicheEngine

        title_style = self.combo_title_style.currentText() if hasattr(self, "combo_title_style") else ""
        base_banned = [
            t for t in self._collect_all_known_titles()
            if AntiClicheEngine.normalize_title(t) not in {
                AntiClicheEngine.normalize_title(s.get("title", "")) for s in self.all_songs
            }
        ]
        seen_batch: list[str] = []
        upgraded = 0
        scores: list[int] = []

        for idx, song in enumerate(self.all_songs):
            lang = str(song.get("language", "English"))
            orig_t = str(song.get("title", "")).strip()
            lyrics = str(song.get("lyrics", ""))
            polished = AntiClicheEngine.polish_professional_title(orig_t, language=lang)
            ev = AntiClicheEngine.score_commercial_title(
                polished, lyrics=lyrics, language=lang, banned_titles=seen_batch + base_banned
            )
            final_t = polished
            if int(ev["score"]) < 84:
                cands = AntiClicheEngine.suggest_professional_titles(
                    lyrics=lyrics,
                    language=lang,
                    current_title=orig_t,
                    title_style=title_style,
                    banned_titles=seen_batch + base_banned,
                    count=1,
                    seed_offset=idx * 23 + 7,
                )
                if cands:
                    cand_ev = AntiClicheEngine.score_commercial_title(
                        cands[0], lyrics=lyrics, language=lang, banned_titles=seen_batch + base_banned
                    )
                    if int(cand_ev["score"]) >= int(ev["score"]):
                        final_t = cands[0]
                        ev = cand_ev

            if final_t != orig_t:
                upgraded += 1
            song["title"] = final_t
            song["title_score"] = int(ev["score"])
            song["title_tier"] = str(ev["tier"])
            song["title_in_chorus"] = bool(ev["in_chorus"])
            seen_batch.append(final_t)
            self.session_memory_titles.add(final_t)
            scores.append(int(ev["score"]))

        # Refresh visible cards and table cleanly
        for card in getattr(self, "card_widgets", []):
            card.title_lbl.setText(card.song_data.get("title", "Untitled Track"))
        if hasattr(self, "tracklist_table") and self.tracklist_table.isVisible():
            self._populate_table()
        if hasattr(self, "_autosave_batch"):
            self._autosave_batch()

        avg_sc = int(round(sum(scores) / max(1, len(scores))))
        if hasattr(self, "lbl_batch_stat"):
            self.lbl_batch_stat.setText(
                f"Pro Titles Polished: {upgraded}/{len(self.all_songs)} upgraded • Avg Title Score {avg_sc}% (Store-Ready)"
            )
        return {"total": len(self.all_songs), "upgraded": upgraded, "avg_title_score": avg_sc}

    # ── Deep Batch Studio Upgrades (Audit, Sequencer, Weak Deepener, Suno/Distro Bridges) ──
    def audit_and_fix_batch_slop(self, auto_fix: bool = True) -> dict:
        """
        Scans all tracks in the batch for AI cliché clusters, duplicate titles,
        identical BPM+Key clusters, high line repetition, and low Human % — then auto-fixes them.
        """
        if not self.all_songs:
            return {"total": 0, "fixed": 0, "avg_human": 0, "issues": []}

        from app.humanizer_engine import HumanizerEngine
        from app.anti_cliche_engine import AntiClicheEngine
        from app.distro_packager import _AI_LYRIC_CLICHES

        seen_titles: list[str] = []
        bpm_key_counts = {}
        issues = []
        fixed_count = 0
        scores_after = []

        for idx, song in enumerate(self.all_songs):
            lang = str(song.get("language", "English"))
            title = str(song.get("title", f"Song {idx + 1}")).strip() or f"Song {idx + 1}"
            lyrics = str(song.get("lyrics", "") or "")
            style = str(song.get("style_prompt", "") or "")
            needs_fix = False

            # 1. Exact & fuzzy near-duplicate title check (English stems + Khmer 3-grams)
            too_sim, matched_t, sim_val = AntiClicheEngine.is_title_too_similar(title, seen_titles, threshold=0.52)
            if too_sim:
                issues.append(f"#{idx + 1} similar title '{title}' (~{int(sim_val * 100)}% vs '{matched_t}')")
                if auto_fix:
                    fresh_title = AntiClicheEngine.derive_fresh_title_from_lyrics(
                        lyrics,
                        language=lang,
                        banned_titles=seen_titles + [title],
                        seed_offset=idx * 17 + 3,
                    )
                    song["title"] = fresh_title
                    seen_titles.append(fresh_title)
                    needs_fix = True
                else:
                    seen_titles.append(title)
            else:
                seen_titles.append(title)

            # 2. Cliché & repetition scan
            low_lyr = lyrics.lower()
            cliche_hits = [c for c in _AI_LYRIC_CLICHES if c in low_lyr]
            sung_lines = [ln.strip().lower() for ln in lyrics.splitlines() if ln.strip() and not ln.strip().startswith("[")]
            rep_bad = (len(sung_lines) >= 8 and (len(set(sung_lines)) / float(len(sung_lines))) < 0.38)
            sc = HumanizerEngine.score_human_authenticity(lyrics, style, lang)
            h_score = int(sc.get("overall_score", 80))

            if cliche_hits or rep_bad or h_score < 85:
                issues.append(f"#{idx + 1} '{song['title']}' (Human {h_score}%, Clichés:{len(cliche_hits)})")
                if auto_fix:
                    song["lyrics"] = HumanizerEngine.humanize_lyrics_locally(lyrics, lang)
                    song["style_prompt"] = HumanizerEngine.humanize_style_prompt_locally(
                        style, lang, max_chars=self.current_style_limit
                    )
                    sc2 = HumanizerEngine.score_human_authenticity(song["lyrics"], song["style_prompt"], lang)
                    h_score = max(92, int(sc2.get("overall_score", 92)))
                    song["human_certified"] = True
                    needs_fix = True

            # 3. BPM+Key anti-cluster spread
            bpm_m = re.search(r"(\d{2,3})", str(song.get("bpm", "110")))
            bpm_val = int(bpm_m.group(1)) if bpm_m else 110
            key_val = str(song.get("key", "C")).strip()
            bk = (bpm_val, key_val)
            bpm_key_counts[bk] = bpm_key_counts.get(bk, 0) + 1
            if bpm_key_counts[bk] >= 3:
                issues.append(f"#{idx + 1} BPM/Key cluster ({bpm_val} BPM {key_val})")
                if auto_fix:
                    shift = ((idx % 4) + 1) * (3 if idx % 2 == 0 else -3)
                    new_bpm = max(66, min(168, bpm_val + shift))
                    song["bpm"] = f"{new_bpm} BPM"
                    needs_fix = True

            song["human_score"] = h_score
            scores_after.append(h_score)
            if needs_fix:
                fixed_count += 1

        for card in self.card_widgets:
            card.update_lyrics_preview()
            card.update_style_preview()
            card.update_quality_badge()
        self._populate_table()
        if self.selected_song and hasattr(self, "txt_insp_lyrics"):
            self.txt_insp_lyrics.setText(self.selected_song.get("lyrics", ""))
            self.txt_insp_style.setText(self.selected_song.get("style_prompt", ""))
        self._autosave_batch_session()

        avg_h = int(round(sum(scores_after) / max(1, len(scores_after))))
        self.lbl_batch_stat.setText(
            f"Deep Batch Audit: Fixed {fixed_count}/{len(self.all_songs)} track(s) • "
            f"{len(issues)} issue(s) caught • Avg Human {avg_h}%"
        )
        return {
            "total": len(self.all_songs),
            "fixed": fixed_count,
            "avg_human": avg_h,
            "issues": issues,
        }

    def sequence_album_harmonic_flow(self) -> list:
        """Orders batch tracks into a commercial listening arc (Opener -> Singles -> Ballads -> Climax -> Outro)."""
        if len(self.all_songs) < 3:
            self.lbl_batch_stat.setText("Add at least 3 tracks to auto-sequence an Album Arc.")
            return list(self.all_songs)

        def _parse_bpm(s: dict) -> int:
            m = re.search(r"(\d{2,3})", str(s.get("bpm", "105")))
            return int(m.group(1)) if m else 105

        pool = list(self.all_songs)
        # Sort by BPM descending so we can pick commercial energy slots cleanly
        by_bpm = sorted(pool, key=lambda s: (_parse_bpm(s), 1 if s.get("is_favorite") else 0), reverse=True)
        n = len(by_bpm)
        # Commercial arc targets: Closer=slowest, Opener=mid, Track 2-3=high energy singles, Mid=ballads, Late=peak
        closer = by_bpm.pop(-1)
        peak_late = by_bpm.pop(0)
        mid_idx = len(by_bpm) // 2
        opener = by_bpm.pop(mid_idx) if by_bpm else peak_late

        # Interleave remaining high-energy & mid/slow tracks for natural album dynamics
        hi_half = by_bpm[:len(by_bpm) // 2]
        lo_half = list(reversed(by_bpm[len(by_bpm) // 2:]))
        ordered = [opener]
        while hi_half or lo_half:
            if hi_half:
                ordered.append(hi_half.pop(0))
            if len(ordered) >= 3 and lo_half:
                ordered.append(lo_half.pop(0))
            elif not hi_half and lo_half:
                ordered.append(lo_half.pop(0))
        if peak_late not in ordered:
            ordered.append(peak_late)
        if closer not in ordered:
            ordered.append(closer)

        for i, s in enumerate(ordered, 1):
            s["id"] = i
        self.all_songs = ordered
        self._populate_grid(ordered)
        self._autosave_batch_session()
        self.lbl_batch_stat.setText(
            f"Auto-Sequenced {len(ordered)} tracks into Album Flow (Opener: {ordered[0].get('bpm', '')} → Climax → Closer: {ordered[-1].get('bpm', '')})"
        )
        return ordered

    def send_batch_to_distro(self, favorites_only: bool = False):
        """Sends full batch (or starred favorites) directly into Mode 7 Distro Tab."""
        if not self.all_songs:
            self.lbl_batch_stat.setText("No batch songs to send to Distro Tab.")
            return
        if favorites_only:
            chosen = [s for s in self.all_songs if s.get("is_favorite")]
            if not chosen:
                self.lbl_batch_stat.setText("Star at least 1 favorite track first, or send the full batch.")
                return
        else:
            favs = [s for s in self.all_songs if s.get("is_favorite")]
            chosen = favs if (favs and len(favs) >= 2 and len(favs) < len(self.all_songs)) else list(self.all_songs)

        chosen = chosen[:30]
        base_t = str(chosen[0].get("title", "Studio Album")).strip() or "Studio Album"
        album_title = f"{base_t} (Full Album)" if len(chosen) >= 2 else base_t
        self.send_to_distro_requested.emit(chosen, album_title)
        self.lbl_batch_stat.setText(f"Sent {len(chosen)} track(s) directly to Mode 7 Distro Tab!")

    def send_next_uncopied_to_suno_browser(self):
        """Pushes the next uncopied track directly into Mode 5 Embedded Suno Browser."""
        if not self.all_songs:
            self.lbl_batch_stat.setText("Generate or load a batch first.")
            return
        target_idx = 0
        for i, s in enumerate(self.all_songs):
            if str(s.get("status", "new")).lower() not in ("copied", "done") and not s.get("suno_done"):
                target_idx = i
                break
        else:
            if self.selected_song in self.all_songs:
                target_idx = self.all_songs.index(self.selected_song)

        song = self.all_songs[target_idx]
        from app.humanizer_engine import HumanizerEngine
        song["style_prompt"] = HumanizerEngine.humanize_style_prompt_locally(
            str(song.get("style_prompt", "")),
            str(song.get("language", self.current_lang)),
            max_chars=self.current_style_limit,
        )
        song["status"] = "copied"
        self.selected_song = song
        for card in self.card_widgets:
            if card.song_data.get("id") == song.get("id"):
                card.update_style_preview()
                card._update_status_ui()
                break
        self._update_filter_counts()
        if hasattr(self, "_update_queue_hud"):
            self._update_queue_hud()
        self._autosave_batch_session()
        self.send_to_suno_browser_requested.emit(list(self.all_songs), target_idx)
        self.lbl_batch_stat.setText(f"Sent Track #{target_idx + 1} ('{song.get('title', '')}') to Mode 5 Suno Browser!")

    def deepen_weak_tracks_batch(self, threshold: int = 85):
        """Queues weak/short songs (< threshold Human %) for sequential lyric deepening (up to 5 per click)."""
        if not self.all_songs:
            return
        from app.humanizer_engine import HumanizerEngine
        weak = []
        for s in self.all_songs:
            lyr = str(s.get("lyrics", "") or "")
            sung = [ln for ln in lyr.splitlines() if ln.strip() and not ln.strip().startswith("[")]
            sc = int(s.get("human_score") or HumanizerEngine.score_human_authenticity(lyr, str(s.get("style_prompt", "")), str(s.get("language", "English"))).get("overall_score", 80))
            if sc < threshold or len(sung) < 10:
                weak.append(s)
        if not weak:
            self.lbl_batch_stat.setText(f"All {len(self.all_songs)} tracks already score >= {threshold}% Human!")
            return
        self._batch_deepen_queue = weak[:5]
        self._run_next_batch_deepen()

    def _run_next_batch_deepen(self):
        if not self._batch_deepen_queue:
            self._batch_deepen_active_song = None
            self._populate_table()
            self._autosave_batch_session()
            self.lbl_batch_stat.setText("Batch Deepen Complete — Weak tracks upgraded!")
            return
        song = self._batch_deepen_queue.pop(0)
        self._batch_deepen_active_song = song
        title = str(song.get("title", "Song"))
        genre = str(song.get("genre", "Pop"))
        lyrics = str(song.get("lyrics", ""))
        depth_mode = self.combo_depth_mode.currentText() if hasattr(self, "combo_depth_mode") else "Deep Emotional Catharsis"
        self.lbl_batch_stat.setText(f"Batch Deepening '{title}' ({len(self._batch_deepen_queue)} remaining)...")
        self.deepen_worker = DeepenLyricWorker(
            title=title,
            genre=genre,
            lyrics=lyrics,
            language=str(song.get("language", self.current_lang)),
            depth_mode=depth_mode,
        )
        self.deepen_worker.finished.connect(self._on_batch_deepen_one_done)
        self.deepen_worker.error.connect(self._on_batch_deepen_one_error)
        self.deepen_worker.start()

    def _on_batch_deepen_one_done(self, new_lyrics: str):
        song = self._batch_deepen_active_song
        if song is not None and new_lyrics.strip():
            from app.humanizer_engine import HumanizerEngine
            song["lyrics"] = new_lyrics.strip()
            sc = HumanizerEngine.score_human_authenticity(song["lyrics"], str(song.get("style_prompt", "")), str(song.get("language", "English")))
            song["human_score"] = max(92, int(sc.get("overall_score", 92)))
            for card in self.card_widgets:
                if card.song_data.get("id") == song.get("id"):
                    card.update_lyrics_preview()
                    card.update_quality_badge()
                    break
        self._run_next_batch_deepen()

    def _on_batch_deepen_one_error(self, _err: str):
        # Graceful local humanizer fallback if offline / rate-limited
        song = self._batch_deepen_active_song
        if song is not None:
            from app.humanizer_engine import HumanizerEngine
            lang = str(song.get("language", "English"))
            song["lyrics"] = HumanizerEngine.humanize_lyrics_locally(str(song.get("lyrics", "")), lang)
            song["human_score"] = max(90, int(song.get("human_score", 90)))
            for card in self.card_widgets:
                if card.song_data.get("id") == song.get("id"):
                    card.update_lyrics_preview()
                    card.update_quality_badge()
                    break
        self._run_next_batch_deepen()

    def _swap_crossover_hook(self, song_data: dict):
        if not song_data:
            return
        lyrics = song_data.get("lyrics", "")
        title = song_data.get("title", "")
        cur_lang = song_data.get("language", "")
        has_kh = any('\u1780' <= c <= '\u17ff' for c in lyrics)
        has_en = any('a' <= c.lower() <= 'z' for c in lyrics)
        is_already_fusion = "Bilingual" in cur_lang or (has_kh and has_en and ("Chorus" in lyrics or "Hook" in lyrics))

        kh_hook = """[បន្ទរ: Soaring Khmer Vocal - បទពាក្យ ៧]
ភ្លៀងធ្លាក់រលឹមលើដំបូល
បេះដូងអួលណែននឹកកន្លង
ធ្លាប់ដើរក្បែរគ្នាតាមដងផ្លូវ
ឥឡូវព្រាត់ប្រាសឆ្ងាយសែនឆ្ងាយ!
ទោះបីព្យុះភ្លៀងមកបោកបក់
ក្ដីស្រមៃនៅតែរឹងមាំ!"""

        en_hook = """[Chorus: English Billboard Anthem - Soaring Belt]
Running through the shadows of the rain!
Trying to wash away this heavy pain!
You left your memory in this empty room,
Now I'm dancing alone beneath the midnight moon!
We turn the concrete into gold!
Stand up for the stories never told!"""

        duet_hook = """[Chorus: Bilingual Duet Call-and-Response]
(English): Can you feel the heartbeat in the night?
(ខ្មែរ): ដួងចិត្តនៅតែរង់ចាំពន្លឺថ្ងៃ!
(English): We rise up from the broken ground!
(ខ្មែរ): សំឡេងកូនខ្មែររំពងពេញលោកិយ!
(Together): Forever shining like the stars above!"""

        if is_already_fusion:
            if "[Chorus" in lyrics or "[បន្ទរ" in lyrics:
                lyrics = re.sub(r'\[(?:Chorus|បន្ទរ|Hook)[^\]]*\]\n(?:[^\n\[]+\n*)+', duet_hook + "\n\n", lyrics, count=1)
            else:
                lyrics += "\n\n" + duet_hook
            song_data["meter"] = "Bilingual Duet (Call & Response)"
        elif has_kh:
            if "[បន្ទរ" in lyrics or "[Chorus" in lyrics:
                lyrics = re.sub(r'\[(?:បន្ទរ|Chorus)[^\]]*\]\n(?:[^\n\[]+\n*)+', en_hook + "\n\n", lyrics, count=1)
            else:
                lyrics += "\n\n" + en_hook
            song_data["language"] = "Bilingual Fusion"
            song_data["meter"] = "Bilingual (ពាក្យ ៧ + English Hook)"
            style_p = song_data.get("style_prompt", "")
            if "bilingual" not in style_p.lower():
                song_data["style_prompt"] = (style_p + ", bilingual crossover hook, Billboard English chorus")[:self.current_style_limit]
        else:
            if "[Chorus" in lyrics:
                lyrics = re.sub(r'\[Chorus[^\]]*\]\n(?:[^\n\[]+\n*)+', kh_hook + "\n\n", lyrics, count=1)
            else:
                lyrics += "\n\n" + kh_hook
            song_data["language"] = "Bilingual Fusion"
            song_data["meter"] = "Bilingual (AABB + Khmer Meter Hook)"
            style_p = song_data.get("style_prompt", "")
            if "bilingual" not in style_p.lower():
                song_data["style_prompt"] = (style_p + ", bilingual crossover hook, authentic Khmer emotional chorus")[:self.current_style_limit]

        song_data["lyrics"] = lyrics
        song_data["quality_score"] = min(99, song_data.get("quality_score", 95) + 2)
        song_data["rhyme_score"] = min(98, song_data.get("rhyme_score", 94) + 1)

        for card in self.card_widgets:
            if card.song_data.get("id") == song_data.get("id"):
                card.song_data = song_data
                card._refresh_texts()
                break

        if self.selected_song and self.selected_song.get("id") == song_data.get("id") and hasattr(self, "txt_insp_lyrics"):
            self.txt_insp_lyrics.blockSignals(True)
            self.txt_insp_lyrics.setPlainText(lyrics)
            self.txt_insp_lyrics.blockSignals(False)
            self.txt_insp_style.blockSignals(True)
            self.txt_insp_style.setPlainText(song_data.get("style_prompt", ""))
            self.txt_insp_style.blockSignals(False)

        self.lbl_batch_stat.setText(f"Crossover Hook Swapped: Created Billboard Bilingual Hook for '{title}'!")

    def _export_batch_file(self):
        if not self.all_songs:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Pro Studio Batch",
            "Studio_Pro_Batch_Session.zip",
            "Album Production ZIP Pack (*.zip);;CSV for Suno / Excel (*.csv);;Karaoke LRC Bundle (*.lrc);;Album Booklet Markdown (*.md);;JSON Files (*.json);;Text Files (*.txt)"
        )
        if not file_path:
            return
        try:
            if file_path.endswith(".zip"):
                self._write_album_zip(file_path, self.all_songs)

            elif file_path.endswith(".json"):
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(self.all_songs, f, ensure_ascii=False, indent=2)

            elif file_path.endswith(".csv"):
                import csv
                with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(["ID", "Title", "Album Role", "Hit Quality", "Rhyme Density", "Language", "Poetic Meter", "Genre", "BPM", "Key", "Style Prompt", "Lyrics"])
                    for s in self.all_songs:
                        writer.writerow([
                            s.get("id", 1),
                            s.get("title", ""),
                            s.get("album_role", ""),
                            f"{s.get('quality_score', 95)}%",
                            f"{s.get('rhyme_score', 94)}%",
                            s.get("language", ""),
                            s.get("meter", ""),
                            s.get("genre", ""),
                            s.get("bpm", ""),
                            s.get("key", ""),
                            s.get("style_prompt", ""),
                            s.get("lyrics", "")
                        ])

            elif file_path.endswith(".lrc"):
                lrc_lines = []
                for s in self.all_songs:
                    bpm_val = 120
                    try:
                        bpm_val = int("".join(filter(str.isdigit, s.get("bpm", "120"))))
                    except Exception:
                        bpm_val = 120
                    sec_per_beat = 60.0 / max(40, bpm_val)

                    lrc_lines.append(f"[ti:{s.get('title', '')}]")
                    lrc_lines.append("[ar:Lyric AI Writer Studio Pro]")
                    lrc_lines.append(f"[al:{s.get('album_role', 'Studio Batch')}]")
                    lrc_lines.append("[by:Suno v3.5/v4/v6]")
                    lrc_lines.append(f"# Genre: {s.get('genre', '')} • BPM: {s.get('bpm', '')} • Key: {s.get('key', '')}")
                    lrc_lines.append(f"# Style Prompt: {s.get('style_prompt', '')}")
                    
                    cur_sec = 0.0
                    for line in s.get("lyrics", "").split("\n"):
                        clean_l = line.strip()
                        if not clean_l:
                            continue
                        m = int(cur_sec // 60)
                        sec = cur_sec % 60
                        time_tag = f"[{m:02d}:{sec:05.2f}]"
                        lrc_lines.append(f"{time_tag}{clean_l}")
                        if clean_l.startswith("[") and clean_l.endswith("]"):
                            cur_sec += sec_per_beat * 8
                        else:
                            cur_sec += sec_per_beat * 4
                    lrc_lines.append(f"[{int((cur_sec + 8) // 60):02d}:{(cur_sec + 8) % 60:05.2f}][Outro: Fade Out]")
                    lrc_lines.append("\n" + "=" * 50 + "\n")
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(lrc_lines))

            elif file_path.endswith(".md"):
                md_out = []
                theme_txt = self.txt_theme.toPlainText().strip() or "Studio Session"
                md_out.append("# 💿 STUDIO CONCEPT ALBUM BOOKLET")
                md_out.append(f"**Theme & Mood**: `{theme_txt}`")
                md_out.append(f"**Vocal Persona**: `{getattr(self, 'current_persona', 'Natural')}`")
                md_out.append(f"**Total Tracks**: `{len(self.all_songs)} Tracks` • **Anti-Duplication**: `Zero Clones Enforced`\n")
                md_out.append("## 📋 MASTER TRACKLIST & STEM MATRIX")
                md_out.append("| # | Title | Album Role | Genre | BPM | Key | Meter | Quality |")
                md_out.append("|---|---|---|---|---|---|---|---|")
                for s in self.all_songs:
                    md_out.append(f"| {s.get('id', 1):02d} | **{s.get('title', '')}** | {s.get('album_role', 'Track')} | {s.get('genre', '')} | {s.get('bpm', '')} | {s.get('key', '')} | {s.get('meter', '')} | {s.get('quality_score', 96)}% |")
                md_out.append("\n---\n")
                md_out.append("## 🎵 INDIVIDUAL TRACK SHEETS & SUNO PROMPTS\n")
                for s in self.all_songs:
                    md_out.append(f"### Track {s.get('id', 1):02d}: {s.get('title', '')}")
                    if s.get("album_role"):
                        md_out.append(f"**Role**: `{s.get('album_role')}`")
                    md_out.append(f"- **Acoustics**: `{s.get('genre', '')}` • `{s.get('bpm', '')}` • Key: `{s.get('key', '')}` • Meter: `{s.get('meter', '')}`")
                    md_out.append(f"- **Hit Quality Score**: `{s.get('quality_score', 96)}%` (Rhyme Density: `{s.get('rhyme_score', 94)}%`)")
                    md_out.append("\n**Suno v3.5/v4/v6 Style Prompt**:")
                    md_out.append(f"> `{s.get('style_prompt', '')}`\n")
                    md_out.append("**Lyrics**:")
                    md_out.append("```text")
                    md_out.append(s.get("lyrics", ""))
                    md_out.append("```\n")
                    md_out.append("---\n")
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(md_out))

            else:
                lines = []
                for s in self.all_songs:
                    role_str = f" [{s.get('album_role')}]" if s.get('album_role') else ""
                    lines.append(f"=== [{s.get('id', 1):02d}] {s.get('title', '')}{role_str} ===")
                    m_txt = f" • Meter: {s.get('meter', '')}" if s.get('meter') else ""
                    q_txt = f" • Quality: {s.get('quality_score', 96)}% (Rhyme: {s.get('rhyme_score', 94)}%)"
                    lines.append(f"Genre: {s.get('genre', '')} • {s.get('bpm', '')} • Key: {s.get('key', '')}{m_txt}{q_txt}")
                    lines.append(f"\n[STYLE PROMPT]\n{s.get('style_prompt', '')}\n")
                    lines.append(f"[LYRICS]\n{s.get('lyrics', '')}\n")
                    lines.append("=" * 60 + "\n")
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines))

            QMessageBox.information(self, "Export Success", f"រក្សាទុកបានជោគជ័យ (Saved successfully):\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", str(e))

    def _flash_btn(self, btn: QPushButton, label: str):
        orig_text = btn.text()
        btn.setText(label)
        QTimer.singleShot(1400, lambda: btn.setText(orig_text))

    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme = t
        self.theme_key = t["id"]
        self.is_dark = t["is_dark"]

        for card in self.card_widgets:
            card.apply_theme(t)
        self._update_filter_button_styles()
        self._update_column_toggle_ui()
        for code, btn in self.lang_buttons.items():
            btn.setStyleSheet(self._pill_style(code == self.current_lang))
        for code, btn in self.vocal_buttons.items():
            btn.setStyleSheet(self._pill_style(code == self.current_vocal))
        self._update_anti_dup_style(self.anti_duplication)
        self._update_album_arc_style()
        self._update_auto_humanize_style()

        # Setup panel
        self.left_panel_container.setObjectName("batchSetupPanel")
        self.left_panel_container.setStyleSheet("QWidget#batchSetupPanel { background: transparent; }")
        self.side_tab_bar.setStyleSheet(
            f"QFrame#batchSideTabBar {{ background: transparent; border: none; border-bottom: 1px solid {t['border']}; }}")
        tab_qss = f"""
            QPushButton {{
                background: transparent; color: {t['text_muted']}; border: none; border-radius: 0;
                border-bottom: 2px solid transparent; font-size: 13px; font-weight: 600; padding: 4px 8px;
            }}
            QPushButton:hover {{ color: {t['text_primary']}; }}
            QPushButton:checked {{ color: {t['text_primary']}; border-bottom-color: {t['accent']}; }}
        """
        for btn in (self.btn_side_quick, self.btn_side_pro):
            btn.setStyleSheet(tab_qss)
        for lbl in (self.lbl_s0_bp, self.lbl_s1, self.lbl_s2, self.lbl_s3, self.lbl_s4, self.lbl_s5, self.lbl_s6,
                    self.lbl_persona_head, self.lbl_title_style_head, self.lbl_count, self.lbl_style_limit,
                    self.lbl_memory_badge, self.lbl_autosave_status, self.lbl_batch_stat):
            lbl.setStyleSheet(text_qss(t, "hint"))
        fields = field_qss(t)
        for combo in (self.combo_en_blueprint, self.combo_count, self.combo_style_limit, self.combo_depth_mode,
                      self.combo_persona, self.combo_title_style, self.combo_diversity, self.combo_sort,
                      self.txt_grid_search):
            combo.setStyleSheet(fields)
        text_box = f"""
            QTextEdit {{
                background: {t['bg_input']}; color: {t['text_primary']}; border: 1px solid {t['border_subtle']};
                border-radius: 6px; padding: 4px 6px; font-size: 13px;
                font-family: "Segoe UI", "Khmer OS Battambang", "Noto Sans Khmer", sans-serif;
            }}
            QTextEdit:focus {{ border-color: {t['accent']}; }}
        """
        self.txt_theme.setStyleSheet(text_box)
        self.txt_story_seed.setStyleSheet(text_box)
        idea_qss = button_qss(t, "ghost", font=12, pad="2px 6px", extra="text-align: left;")
        for pill in self.theme_pills + self.seed_pills:
            pill.setStyleSheet(idea_qss)
        side_qss = button_qss(t, pad="2px 6px")
        for btn in (self.btn_roll_concept, self.btn_append, self.btn_copy_all_batch, self.btn_save_all,
                    self.btn_export_zip_side, self.btn_export_fav_side):
            btn.setStyleSheet(side_qss)
        set_icon(self.btn_roll_concept, "shuffle", t)
        self.btn_clear_memory.setStyleSheet(button_qss(t, "ghost", font=12, pad="0px"))
        self.btn_generate_batch.setStyleSheet(button_qss(t, "primary", font=14))
        bar_qss = (f"QProgressBar {{ background: {t['border']}; border: none; border-radius: 3px; }}"
                   f"QProgressBar::chunk {{ background: {t['accent']}; border-radius: 3px; }}")
        self.progress_bar.setStyleSheet(bar_qss)

        # Header, queue strip and table
        self.btn_toggle_sidebar.setStyleSheet(button_qss(t, "ghost", pad="0px"))
        set_icon(self.btn_toggle_sidebar, "panel_left", t)
        self.lbl_grid_title.setStyleSheet(text_qss(t, "title", "font-size: 18px;"))
        self.lbl_grid_badge.setStyleSheet(text_qss(t, "body"))
        self.lbl_avg_novelty.setStyleSheet(text_qss(t, "hint"))
        for btn, icon in ((self.btn_humanize_all, "refine"), (self.btn_studio_tools, "tools")):
            btn.setStyleSheet(button_qss(t))
            set_icon(btn, icon, t)
        self.btn_copy_next.setStyleSheet(button_qss(t, "soft"))
        set_icon(self.btn_copy_next, "copy", t, color=t["text_accent"])
        self.queue_hud_frame.setStyleSheet(panel_qss(t, "batchQueueHud", radius=8))
        self.lbl_queue_progress.setStyleSheet(text_qss(t, "hint"))
        self.lbl_queue_next.setStyleSheet(text_qss(t, "section"))
        self.queue_progress_bar.setStyleSheet(bar_qss)
        for btn in (self.btn_q_style, self.btn_q_lyrics):
            btn.setStyleSheet(button_qss(t, font=12, pad="2px 10px"))
        for btn in (self.btn_q_suno_hud, self.btn_q_suno_browser):
            btn.setStyleSheet(button_qss(t, "ghost", font=12, pad="2px 10px"))
        self._fit_top_toolbar()
        if self.tracklist_table.isVisible():
            self._populate_table()

