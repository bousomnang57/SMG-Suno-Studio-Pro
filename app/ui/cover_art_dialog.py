"""
Interactive Album Cover Art & Thumbnail Designer Studio Dialog.
Canva-style album cover designer built for Spotify, Apple Music, DistroKid, TuneCore & YouTube:
- Import/drag-drop your own photo OR generate AI art via Gemini / OpenAI gpt-image-1 (editable prompt)
- 8 Record-Label Design Templates + Zoom & X/Y Pan
- Drag-to-Position English & Bundled Khmer Typography (font, size, color, auto-accent, spacing, outline, shadow)
- Real-Time Photo Grading (Brightness, Contrast, Saturation, Dark Scrim, Vignette, Blur, Film Grain, Color Grade)
- Parental Advisory Explicit Badge + Store Compliance Guard + 3000x3000 Store Export & 1-Click Send to Mode 7 Distro.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.album_art_kit import AlbumArtKit
from app.cover_art_generator import (
    COLOR_GRADE_MODES,
    DESIGNER_FONTS,
    DESIGNER_TEMPLATES,
    STYLE_PRESETS,
    CoverArtGenerator,
)
from app.music_bg_feed import (
    AUDIO_OVERLAY_MODES,
    BACKGROUND_FEED_CHANNELS,
    RELEASE_MODES,
    MusicBackgroundFeedEngine,
)


class _SpotifyCanvasWorker(QThread):
    progress_updated = pyqtSignal(int, str)
    completed = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, front_cover: Image.Image, out_path: str, audio_path: str, audio_dna: Optional[Dict]):
        super().__init__()
        self.front_cover = front_cover
        self.out_path = out_path
        self.audio_path = audio_path
        self.audio_dna = audio_dna

    def run(self):
        try:
            saved = MusicBackgroundFeedEngine.export_spotify_canvas_mp4(
                front_cover=self.front_cover,
                out_path=self.out_path,
                audio_path=self.audio_path,
                audio_dna=self.audio_dna,
                progress_callback=lambda p, m: self.progress_updated.emit(int(p), str(m)),
            )
            self.completed.emit(saved)
        except Exception as exc:
            self.failed.emit(str(exc))


class _AlbumKitExportWorker(QThread):
    progress_updated = pyqtSignal(int, str)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, cfg: dict, out_dir: str, base_image: Optional[Image.Image], tracks: List[Dict], gen_singles: bool):
        super().__init__()
        self.cfg = cfg
        self.out_dir = out_dir
        self.base_image = base_image
        self.tracks = tracks
        self.gen_singles = gen_singles

    def run(self):
        try:
            res = AlbumArtKit.export_complete_album_kit(
                cfg=self.cfg,
                out_dir=self.out_dir,
                base_image=self.base_image,
                tracks=self.tracks,
                generate_track_singles=self.gen_singles,
                progress_callback=lambda p, m: self.progress_updated.emit(int(p), str(m)),
            )
            self.completed.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class _DialogAICoverWorker(QThread):
    finished_img = pyqtSignal(object, str, str)

    def __init__(self, prompt: str, aspect: str):
        super().__init__()
        self.prompt = prompt
        self.aspect = aspect

    def run(self):
        img, info = CoverArtGenerator.generate_ai_image_with_info(self.prompt, aspect_ratio=self.aspect)
        self.finished_img.emit(img, info, self.aspect)


class _InteractiveCoverCanvas(QLabel):
    """Interactive drag-to-position cover canvas with magnetic center snap & photo drag-drop."""

    text_moved = pyqtSignal(str, float, float)  # target ('title'|'artist'), norm_x, norm_y
    image_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setMinimumSize(440, 440)
        self._img_w = 560
        self._img_h = 560
        self._hitboxes: Dict[str, Tuple[int, int, int, int]] = {}
        self._dragging: Optional[str] = None

    def set_preview_frame(self, pil_img: Image.Image, hitboxes: Dict[str, Tuple[int, int, int, int]]):
        self._img_w, self._img_h = pil_img.size
        self._hitboxes = dict(hitboxes or {})
        rgb = pil_img.convert("RGB")
        raw = rgb.tobytes("raw", "RGB")
        qimg = QImage(raw, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
        pix = QPixmap.fromImage(qimg)
        target_w = max(360, min(500, self.width() - 8))
        target_h = max(360, min(500, self.height() - 8))
        scaled = pix.scaled(target_w, target_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.setPixmap(scaled)

    def _widget_to_img_norm(self, pos) -> Optional[Tuple[float, float, float, float]]:
        pix = self.pixmap()
        if pix is None or pix.isNull():
            return None
        pw, ph = pix.width(), pix.height()
        ox = (self.width() - pw) * 0.5
        oy = (self.height() - ph) * 0.5
        nx = (pos.x() - ox) / max(1.0, float(pw))
        ny = (pos.y() - oy) / max(1.0, float(ph))
        ix = nx * self._img_w
        iy = ny * self._img_h
        return nx, ny, ix, iy

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            mapped = self._widget_to_img_norm(event.position())
            if mapped:
                _nx, _ny, ix, iy = mapped
                for key in ("title", "artist"):
                    bb = self._hitboxes.get(key)
                    if bb and (bb[0] - 18) <= ix <= (bb[2] + 18) and (bb[1] - 14) <= iy <= (bb[3] + 14):
                        self._dragging = key
                        self.setCursor(Qt.CursorShape.ClosedHandCursor)
                        return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        mapped = self._widget_to_img_norm(event.position())
        if self._dragging and mapped:
            nx, ny, _ix, _iy = mapped
            nx = max(0.06, min(0.94, nx))
            ny = max(0.06, min(0.94, ny))
            # Magnetic snap to horizontal/vertical center
            if abs(nx - 0.5) < 0.025:
                nx = 0.5
            if abs(ny - 0.5) < 0.020:
                ny = 0.5
            self.text_moved.emit(self._dragging, nx, ny)
            return
        if mapped:
            _nx, _ny, ix, iy = mapped
            over = any(
                bb and (bb[0] - 18) <= ix <= (bb[2] + 18) and (bb[1] - 14) <= iy <= (bb[3] + 14)
                for bb in self._hitboxes.values()
            )
            self.setCursor(Qt.CursorShape.OpenHandCursor if over else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._dragging = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for u in event.mimeData().urls():
            lp = u.toLocalFile()
            if lp and Path(lp).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                self.image_dropped.emit(lp)
                return


class CoverArtDialog(QDialog):
    """Full Interactive Album Cover Art Designer Studio (3000x3000 Store-Ready + 16:9 / 9:16)."""

    cover_generated = pyqtSignal(str)           # Emitted on Save to Project / Send to Distro
    send_to_distro_requested = pyqtSignal(str)  # Emitted on 1-Click Send to Mode 7 Distro

    def __init__(
        self,
        parent=None,
        is_dark: bool = True,
        title: str = "Untitled Track",
        artist: str = "SMG Studio",
        lyrics: str = "",
        initial_image_path: str = "",
        tracks: Optional[List[Dict]] = None,
        audio_path: str = "",
    ):
        super().__init__(parent)
        self.is_dark = is_dark
        self.song_title = title or "Untitled Track"
        self.artist_name = artist or "SMG Studio"
        self.lyrics = lyrics or ""
        self.album_tracks: List[Dict] = list(tracks or [])
        self._audio_path: str = str(audio_path or "")
        self._audio_dna: Optional[Dict] = None
        self._feed_seed: int = 0
        self._feed_items: List[Dict] = []
        self.base_image: Optional[Image.Image] = None
        self.current_image: Optional[Image.Image] = None
        self.temp_cover_path: Optional[str] = None
        self._ai_worker: Optional[_DialogAICoverWorker] = None
        self._kit_worker: Optional[_AlbumKitExportWorker] = None
        self._canvas_worker: Optional[_SpotifyCanvasWorker] = None
        self._concept_overrides: List[Dict] = []

        self._title_color = "#FFFFFF"
        self._artist_color = "#E2E8F0"
        self._title_pos = [0.50, 0.78]
        self._artist_pos = [0.50, 0.88]

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(35)
        self._render_timer.timeout.connect(self._generate_cover)

        self.setWindowTitle(f"🎨 Interactive Album Cover Art Designer — {self.song_title}")
        self.resize(1060, 730)
        self.setMinimumSize(940, 650)

        if initial_image_path and Path(initial_image_path).exists():
            try:
                self.base_image = Image.open(initial_image_path).convert("RGB")
            except Exception:
                self.base_image = None

        self._init_ui()
        self.apply_theme(self.is_dark)
        self._refresh_ai_prompt()
        self._generate_cover()

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header
        hdr_row = QHBoxLayout()
        hdr_box = QVBoxLayout()
        self.lbl_title = QLabel("🎨 Interactive Album Cover Art Designer Studio")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 800;")
        self.lbl_subtitle = QLabel(
            "Design 3000×3000 Spotify/DistroKid/TuneCore covers, 16:9 YouTube thumbnails & 9:16 TikTok art — "
            "drag text directly on the preview or drop any photo!"
        )
        self.lbl_subtitle.setStyleSheet("font-size: 11px; color: #94a3b8;")
        hdr_box.addWidget(self.lbl_title)
        hdr_box.addWidget(self.lbl_subtitle)
        hdr_row.addLayout(hdr_box, stretch=1)
        root.addLayout(hdr_row)

        # Body Split: Left 3-Tab Designer Controls | Right Live Interactive Canvas
        body = QHBoxLayout()
        body.setSpacing(14)

        self.designer_tabs = QTabWidget()
        self.designer_tabs.setUsesScrollButtons(False)
        self.designer_tabs.setFixedWidth(470)

        # ── Tab 1: Art, Photo & Template ──
        tab1 = QWidget()
        t1 = QVBoxLayout(tab1)
        t1.setContentsMargins(10, 10, 10, 10)
        t1.setSpacing(7)

        g1 = QGridLayout()
        g1.setSpacing(6)
        g1.addWidget(QLabel("Aspect Ratio:"), 0, 0)
        self.combo_aspect = QComboBox()
        self.combo_aspect.addItems([
            "1:1 Square — Store 3000×3000 (Spotify / DistroKid / TuneCore)",
            "16:9 Landscape — YouTube Thumbnail (1920×1080)",
            "9:16 Vertical — TikTok / Reels Cover (1080×1920)",
        ])
        self.combo_aspect.currentIndexChanged.connect(self._schedule_render)
        g1.addWidget(self.combo_aspect, 0, 1)

        g1.addWidget(QLabel("Design Template:"), 1, 0)
        self.combo_template = QComboBox()
        self.combo_template.addItems(list(DESIGNER_TEMPLATES))
        self.combo_template.currentTextChanged.connect(self._on_template_changed)
        g1.addWidget(self.combo_template, 1, 1)

        g1.addWidget(QLabel("Backdrop Style:"), 2, 0)
        self.combo_style = QComboBox()
        for k, v in STYLE_PRESETS.items():
            self.combo_style.addItem(v["name"], k)
        self.combo_style.currentIndexChanged.connect(self._on_style_changed)
        g1.addWidget(self.combo_style, 2, 1)
        t1.addLayout(g1)

        # Custom Photo Import + Zoom / Pan
        photo_row = QHBoxLayout()
        photo_row.setSpacing(6)
        self.btn_import_photo = QPushButton("📂 Import Photo / Art...")
        self.btn_import_photo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_photo.clicked.connect(self._browse_photo)
        self.btn_clear_photo = QPushButton("✕ Clear Photo")
        self.btn_clear_photo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_photo.clicked.connect(self._clear_photo)
        photo_row.addWidget(self.btn_import_photo, stretch=2)
        photo_row.addWidget(self.btn_clear_photo, stretch=1)
        t1.addLayout(photo_row)

        zp = QGridLayout()
        zp.setSpacing(4)
        self.slider_zoom = self._make_slider(100, 250, 100)
        self.slider_pan_x = self._make_slider(-100, 100, 0)
        self.slider_pan_y = self._make_slider(-100, 100, 0)
        zp.addWidget(QLabel("Zoom:"), 0, 0)
        zp.addWidget(self.slider_zoom, 0, 1)
        zp.addWidget(QLabel("Pan X:"), 1, 0)
        zp.addWidget(self.slider_pan_x, 1, 1)
        zp.addWidget(QLabel("Pan Y:"), 2, 0)
        zp.addWidget(self.slider_pan_y, 2, 1)
        t1.addLayout(zp)

        t1.addWidget(QLabel("🤖 Editable AI Art Prompt (Gemini Image / OpenAI gpt-image-1):"))
        self.txt_ai_prompt = QPlainTextEdit()
        self.txt_ai_prompt.setFixedHeight(78)
        self.txt_ai_prompt.setPlaceholderText("Describe your album cover scene (e.g. moody neon rain street, cinematic 35mm film)...")
        t1.addWidget(self.txt_ai_prompt)

        ai_btns = QHBoxLayout()
        ai_btns.setSpacing(6)
        self.btn_gen_ai_art = QPushButton("✨ Generate AI Art (Gemini / OpenAI)")
        self.btn_gen_ai_art.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_gen_ai_art.setFixedHeight(32)
        self.btn_gen_ai_art.clicked.connect(self._generate_real_ai_cover)
        self.btn_copy_prompt = QPushButton("📋 Copy")
        self.btn_copy_prompt.setFixedHeight(32)
        self.btn_copy_prompt.setFixedWidth(82)
        self.btn_copy_prompt.clicked.connect(self._copy_prompt)
        ai_btns.addWidget(self.btn_gen_ai_art, stretch=1)
        ai_btns.addWidget(self.btn_copy_prompt)
        t1.addLayout(ai_btns)
        t1.addStretch(1)

        # ── Tab 2: Typography & Drag Layout ──
        tab2 = QWidget()
        t2 = QVBoxLayout(tab2)
        t2.setContentsMargins(10, 10, 10, 10)
        t2.setSpacing(7)

        g2 = QGridLayout()
        g2.setSpacing(6)
        g2.addWidget(QLabel("Song Title:"), 0, 0)
        self.txt_title = QLineEdit(self.song_title)
        self.txt_title.textChanged.connect(self._schedule_render)
        g2.addWidget(self.txt_title, 0, 1)

        g2.addWidget(QLabel("Artist Name:"), 1, 0)
        self.txt_artist = QLineEdit(self.artist_name)
        self.txt_artist.textChanged.connect(self._schedule_render)
        g2.addWidget(self.txt_artist, 1, 1)

        g2.addWidget(QLabel("Subtitle:"), 2, 0)
        self.txt_sub = QLineEdit("")
        self.txt_sub.setPlaceholderText("Hidden automatically in Store-Safe Mode")
        self.txt_sub.textChanged.connect(self._schedule_render)
        g2.addWidget(self.txt_sub, 2, 1)

        g2.addWidget(QLabel("Font Family:"), 3, 0)
        self.combo_font = QComboBox()
        self.combo_font.addItems(list(DESIGNER_FONTS.keys()))
        if any(0x1780 <= ord(c) <= 0x17FF for c in (self.song_title + self.artist_name)):
            self.combo_font.setCurrentText("Khmer OS Battambang")
        self.combo_font.currentIndexChanged.connect(self._schedule_render)
        g2.addWidget(self.combo_font, 3, 1)

        self.slider_title_size = self._make_slider(35, 160, 85)
        self.slider_artist_size = self._make_slider(20, 90, 42)
        self.slider_spacing = self._make_slider(0, 18, 2)
        self.slider_outline = self._make_slider(0, 6, 0)
        g2.addWidget(QLabel("Title Size:"), 4, 0)
        g2.addWidget(self.slider_title_size, 4, 1)
        g2.addWidget(QLabel("Artist Size:"), 5, 0)
        g2.addWidget(self.slider_artist_size, 5, 1)
        g2.addWidget(QLabel("Letter Space:"), 6, 0)
        g2.addWidget(self.slider_spacing, 6, 1)
        g2.addWidget(QLabel("Text Outline:"), 7, 0)
        g2.addWidget(self.slider_outline, 7, 1)
        t2.addLayout(g2)

        col_row = QHBoxLayout()
        col_row.setSpacing(6)
        self.btn_title_color = QPushButton("🎨 Title Color")
        self.btn_title_color.clicked.connect(lambda: self._pick_color("title"))
        self.btn_artist_color = QPushButton("🎨 Artist Color")
        self.btn_artist_color.clicked.connect(lambda: self._pick_color("artist"))
        self.btn_auto_color = QPushButton("✨ Auto Accent")
        self.btn_auto_color.setToolTip("Sample high-contrast accent color directly from the artwork")
        self.btn_auto_color.clicked.connect(self._apply_auto_accent_color)
        col_row.addWidget(self.btn_title_color)
        col_row.addWidget(self.btn_artist_color)
        col_row.addWidget(self.btn_auto_color)
        t2.addLayout(col_row)

        chk_row = QHBoxLayout()
        self.chk_uppercase = QCheckBox("UPPERCASE")
        self.chk_uppercase.toggled.connect(self._schedule_render)
        self.chk_shadow = QCheckBox("Drop Shadow")
        self.chk_shadow.setChecked(True)
        self.chk_shadow.toggled.connect(self._schedule_render)
        self.btn_reset_pos = QPushButton("↺ Reset Position")
        self.btn_reset_pos.clicked.connect(self._reset_text_positions)
        chk_row.addWidget(self.chk_uppercase)
        chk_row.addWidget(self.chk_shadow)
        chk_row.addWidget(self.btn_reset_pos)
        t2.addLayout(chk_row)

        tip_drag = QLabel("💡 Tip: Click and drag Title or Artist directly on the preview canvas! Center lines snap magnetically.")
        tip_drag.setWordWrap(True)
        tip_drag.setStyleSheet("font-size: 10.5px; color: #38bdf8; font-weight: 600;")
        t2.addWidget(tip_drag)
        t2.addStretch(1)

        # ── Tab 3: Photo Grading FX & Store Compliance ──
        tab3 = QWidget()
        t3 = QVBoxLayout(tab3)
        t3.setContentsMargins(10, 10, 10, 10)
        t3.setSpacing(6)

        g3 = QGridLayout()
        g3.setSpacing(5)
        g3.addWidget(QLabel("Color Grade:"), 0, 0)
        self.combo_grade = QComboBox()
        self.combo_grade.addItems(list(COLOR_GRADE_MODES))
        self.combo_grade.currentIndexChanged.connect(self._schedule_render)
        g3.addWidget(self.combo_grade, 0, 1)

        self.slider_brightness = self._make_slider(50, 160, 100)
        self.slider_contrast = self._make_slider(55, 165, 105)
        self.slider_saturation = self._make_slider(0, 190, 105)
        self.slider_scrim = self._make_slider(0, 100, 42)
        self.slider_vignette = self._make_slider(0, 100, 28)
        self.slider_blur = self._make_slider(0, 20, 0)
        self.slider_grain = self._make_slider(0, 100, 10)
        self.slider_border = self._make_slider(0, 100, 0)

        for r_i, (lbl_txt, sl) in enumerate([
            ("Brightness:", self.slider_brightness),
            ("Contrast:", self.slider_contrast),
            ("Saturation:", self.slider_saturation),
            ("Dark Scrim:", self.slider_scrim),
            ("Vignette:", self.slider_vignette),
            ("Photo Blur:", self.slider_blur),
            ("Film Grain:", self.slider_grain),
            ("Accent Border:", self.slider_border),
        ], start=1):
            g3.addWidget(QLabel(lbl_txt), r_i, 0)
            g3.addWidget(sl, r_i, 1)
        t3.addLayout(g3)

        self.chk_store_safe = QCheckBox("🛡️ Store-Safe Mode (Hide subtitle & extra text)")
        self.chk_store_safe.setChecked(True)
        self.chk_store_safe.toggled.connect(self._schedule_render)
        t3.addWidget(self.chk_store_safe)

        fx_toggles = QHBoxLayout()
        self.chk_explicit = QCheckBox("🔞 Explicit Badge")
        self.chk_explicit.toggled.connect(self._schedule_render)
        self.chk_guides = QCheckBox("📐 Safe-Zone Guides")
        self.chk_guides.toggled.connect(self._schedule_render)
        fx_toggles.addWidget(self.chk_explicit)
        fx_toggles.addWidget(self.chk_guides)
        t3.addLayout(fx_toggles)
        t3.addStretch(1)

        # ── Tab 4: Album Art Kit, 4-Concept Contact Sheet & Artist Brand Presets ──
        tab4 = QWidget()
        t4 = QVBoxLayout(tab4)
        t4.setContentsMargins(10, 8, 10, 8)
        t4.setSpacing(6)

        t4.addWidget(QLabel("🏷️ Artist Brand Kit Presets (Save / Reuse Signature Look):"))
        br_row = QHBoxLayout()
        br_row.setSpacing(4)
        self.combo_brand_preset = QComboBox()
        br_row.addWidget(self.combo_brand_preset, stretch=1)
        self.btn_brand_apply = QPushButton("Apply")
        self.btn_brand_apply.setFixedWidth(68)
        self.btn_brand_apply.setStyleSheet("padding: 3px 6px;")
        self.btn_brand_apply.clicked.connect(self._apply_brand_preset)
        self.btn_brand_save = QPushButton("Save")
        self.btn_brand_save.setFixedWidth(64)
        self.btn_brand_save.setStyleSheet("padding: 3px 6px;")
        self.btn_brand_save.clicked.connect(self._save_brand_preset)
        self.btn_brand_del = QPushButton("🗑️")
        self.btn_brand_del.setFixedWidth(34)
        self.btn_brand_del.setStyleSheet("padding: 2px 4px;")
        self.btn_brand_del.clicked.connect(self._delete_brand_preset)
        br_row.addWidget(self.btn_brand_apply)
        br_row.addWidget(self.btn_brand_save)
        br_row.addWidget(self.btn_brand_del)
        t4.addLayout(br_row)

        cs_hdr = QHBoxLayout()
        cs_hdr.addWidget(QLabel("✨ 4-Concept Contact Sheet (Click to Apply):"), stretch=1)
        self.btn_gen_4concepts = QPushButton("✨ Generate 4 Looks")
        self.btn_gen_4concepts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_gen_4concepts.clicked.connect(self._refresh_4_concepts)
        cs_hdr.addWidget(self.btn_gen_4concepts)
        t4.addLayout(cs_hdr)

        cs_grid = QGridLayout()
        cs_grid.setSpacing(6)
        self.concept_buttons: List[QPushButton] = []
        for ci in range(4):
            cb = QPushButton(f"Look {ci + 1}")
            cb.setFixedHeight(88)
            cb.setIconSize(QSize(72, 72))
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.clicked.connect(lambda _c=False, idx=ci: self._apply_concept_index(idx))
            cs_grid.addWidget(cb, ci // 2, ci % 2)
            self.concept_buttons.append(cb)
        t4.addLayout(cs_grid)

        t4.addWidget(QLabel("💿 Album Tracklist (1 per line — for Back Cover & Batch Single Covers):"))
        self.txt_album_tracks = QPlainTextEdit()
        self.txt_album_tracks.setFixedHeight(84)
        self.txt_album_tracks.setPlaceholderText("01. Track One | 03:18\n02. Track Two | 02:55\n03. Track Three | 03:40")
        if self.album_tracks:
            lines = []
            for tr in self.album_tracks:
                tn = str(tr.get("title") or "").strip()
                dur = str(tr.get("duration") or tr.get("duration_str") or "").strip()
                if tn:
                    lines.append(f"{tn} | {dur}" if dur else tn)
            self.txt_album_tracks.setPlainText("\n".join(lines))
        t4.addWidget(self.txt_album_tracks)

        self.chk_batch_singles = QCheckBox("🎵 Also generate matching 3000×3000 Single Covers for every track")
        self.chk_batch_singles.setChecked(True)
        t4.addWidget(self.chk_batch_singles)

        self.btn_export_album_kit = QPushButton("📦 Export Complete Album Art Kit (Front + Back + 3D Vinyl + Banners + Singles)")
        self.btn_export_album_kit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_album_kit.setFixedHeight(34)
        self.btn_export_album_kit.clicked.connect(self._export_complete_album_kit)
        t4.addWidget(self.btn_export_album_kit)
        t4.addStretch(1)

        # ── Tab 5: Music-Fed Background Studio (Single / Album + Spotify Canvas) ──
        tab5 = QWidget()
        t5 = QVBoxLayout(tab5)
        t5.setContentsMargins(10, 10, 10, 10)
        t5.setSpacing(7)

        g5 = QGridLayout()
        g5.setSpacing(6)
        g5.addWidget(QLabel("Release Mode:"), 0, 0)
        self.combo_release_mode = QComboBox()
        self.combo_release_mode.addItems(list(RELEASE_MODES))
        if len(self.album_tracks) > 1:
            self.combo_release_mode.setCurrentIndex(1)
        self.combo_release_mode.currentIndexChanged.connect(lambda _i: self._refresh_music_feed(auto_apply=False))
        g5.addWidget(self.combo_release_mode, 0, 1)

        g5.addWidget(QLabel("Feed Channel:"), 1, 0)
        self.combo_feed_channel = QComboBox()
        for ck, cv in BACKGROUND_FEED_CHANNELS.items():
            self.combo_feed_channel.addItem(str(cv["name"]), ck)
        self.combo_feed_channel.currentIndexChanged.connect(lambda _i: self._refresh_music_feed(auto_apply=False))
        g5.addWidget(self.combo_feed_channel, 1, 1)

        g5.addWidget(QLabel("Audio Visual:"), 2, 0)
        self.combo_audio_overlay = QComboBox()
        self.combo_audio_overlay.addItems(list(AUDIO_OVERLAY_MODES))
        self.combo_audio_overlay.currentIndexChanged.connect(lambda _i: self._refresh_music_feed(auto_apply=False))
        g5.addWidget(self.combo_audio_overlay, 2, 1)
        t5.addLayout(g5)

        audio_btn_row = QHBoxLayout()
        audio_btn_row.setSpacing(6)
        self.btn_feed_audio = QPushButton("🎵 Feed Song Audio...")
        self.btn_feed_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_feed_audio.clicked.connect(self._feed_single_audio_dialog)
        self.btn_feed_album_audio = QPushButton("💿 Feed Album Tracks")
        self.btn_feed_album_audio.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_feed_album_audio.clicked.connect(self._feed_album_audio_tracks)
        audio_btn_row.addWidget(self.btn_feed_audio, stretch=1)
        audio_btn_row.addWidget(self.btn_feed_album_audio, stretch=1)
        t5.addLayout(audio_btn_row)

        self.lbl_audio_dna = QLabel("🎧 Load a song or album audio to sync BPM, palette & wave art to your cover.")
        self.lbl_audio_dna.setWordWrap(True)
        self.lbl_audio_dna.setStyleSheet(
            "font-size: 10px; font-weight: 700; color: #38bdf8; "
            "background: rgba(14, 116, 144, 0.20); border: 1px solid #0284c7; border-radius: 6px; padding: 5px 8px;"
        )
        t5.addWidget(self.lbl_audio_dna)

        feed_hdr = QHBoxLayout()
        feed_hdr.addWidget(QLabel("🖼️ Music Background Feed (Click to Apply):"), stretch=1)
        self.btn_refresh_feed = QPushButton("🔄 Shuffle Feed")
        self.btn_refresh_feed.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_feed.clicked.connect(self._shuffle_music_feed)
        feed_hdr.addWidget(self.btn_refresh_feed)
        t5.addLayout(feed_hdr)

        feed_grid = QGridLayout()
        feed_grid.setSpacing(6)
        self.feed_buttons: List[QPushButton] = []
        for fi in range(4):
            fb = QPushButton(f"Feed {fi + 1}")
            fb.setFixedHeight(84)
            fb.setIconSize(QSize(68, 68))
            fb.setCursor(Qt.CursorShape.PointingHandCursor)
            fb.clicked.connect(lambda _c=False, idx=fi: self._apply_feed_card(idx))
            feed_grid.addWidget(fb, fi // 2, fi % 2)
            self.feed_buttons.append(fb)
        t5.addLayout(feed_grid)

        feed_act = QHBoxLayout()
        feed_act.setSpacing(6)
        self.btn_feed_grid_preview = QPushButton("📱 3×3 Single+Album Feed")
        self.btn_feed_grid_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_feed_grid_preview.setFixedHeight(32)
        self.btn_feed_grid_preview.clicked.connect(self._show_discography_feed_preview)
        self.btn_export_canvas = QPushButton("🎬 8s Spotify Canvas MP4")
        self.btn_export_canvas.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_canvas.setFixedHeight(32)
        self.btn_export_canvas.clicked.connect(self._export_spotify_canvas)
        feed_act.addWidget(self.btn_feed_grid_preview, stretch=1)
        feed_act.addWidget(self.btn_export_canvas, stretch=1)
        t5.addLayout(feed_act)
        t5.addStretch(1)

        self.designer_tabs.addTab(tab1, "1. Art")
        self.designer_tabs.addTab(tab2, "2. Text")
        self.designer_tabs.addTab(tab3, "3. FX")
        self.designer_tabs.addTab(tab4, "4. Album")
        self.designer_tabs.addTab(tab5, "5. Music")
        self.designer_tabs.currentChanged.connect(self._on_tab_changed)
        for cb in self.designer_tabs.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
        self._reload_brand_presets_combo()
        if self._audio_path and Path(self._audio_path).exists():
            try:
                self.load_audio_feed(self._audio_path, auto_apply=False)
            except Exception:
                pass
        body.addWidget(self.designer_tabs)

        # Right Column: Live Interactive Canvas & Store Compliance Pill
        right_col = QVBoxLayout()
        right_col.setSpacing(8)
        self.preview_canvas = _InteractiveCoverCanvas()
        self.preview_canvas.text_moved.connect(self._on_canvas_text_moved)
        self.preview_canvas.image_dropped.connect(self._load_photo_path)
        right_col.addWidget(self.preview_canvas, stretch=1)

        self.lbl_compliance = QLabel("✅ Store-Ready 3000×3000 px RGB (Spotify / Apple / DistroKid / TuneCore)")
        self.lbl_compliance.setWordWrap(True)
        self.lbl_compliance.setStyleSheet(
            "font-size: 10.5px; font-weight: 700; color: #34d399; "
            "background: rgba(6, 78, 59, 0.40); border: 1px solid #059669; border-radius: 6px; padding: 6px 10px;"
        )
        right_col.addWidget(self.lbl_compliance)
        body.addLayout(right_col, stretch=1)
        root.addLayout(body, stretch=1)

        # Bottom Action Row
        bottom = QHBoxLayout()
        bottom.setSpacing(8)

        self.btn_export_png = QPushButton("💾 Export 3000px JPG / PNG")
        self.btn_export_png.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_png.setFixedHeight(36)
        self.btn_export_png.clicked.connect(self._export_high_res)

        self.btn_send_distro = QPushButton("🚀 Send Cover → Mode 7 Distro")
        self.btn_send_distro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_distro.setFixedHeight(36)
        self.btn_send_distro.clicked.connect(self._send_to_mode7_distro)

        self.btn_save_project = QPushButton("📦 Save to Project")
        self.btn_save_project.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_project.setFixedHeight(36)
        self.btn_save_project.clicked.connect(self._save_to_project)

        self.btn_close = QPushButton("Close")
        self.btn_close.setFixedHeight(36)
        self.btn_close.setFixedWidth(76)
        self.btn_close.clicked.connect(self.accept)

        bottom.addWidget(self.btn_export_png)
        bottom.addWidget(self.btn_send_distro)
        bottom.addWidget(self.btn_save_project)
        bottom.addStretch(1)
        bottom.addWidget(self.btn_close)
        root.addLayout(bottom)

    def _make_slider(self, lo: int, hi: int, val: int) -> QSlider:
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        s.setValue(val)
        s.valueChanged.connect(self._schedule_render)
        return s

    def apply_theme(self, is_dark: bool):
        self.is_dark = is_dark
        bg = "#0f172a" if is_dark else "#f8fafc"
        card = "#1e293b" if is_dark else "#ffffff"
        txt = "#f8fafc" if is_dark else "#0f172a"
        border = "#334155" if is_dark else "#cbd5e1"
        self.setStyleSheet(f"""
            QDialog {{ background-color: {bg}; color: {txt}; }}
            QLabel {{ color: {txt}; background: transparent; }}
            QLineEdit, QPlainTextEdit, QComboBox {{
                background-color: {bg};
                color: {txt};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11px;
            }}
            QPushButton {{
                background-color: {card};
                color: {txt};
                border: 1px solid {border};
                border-radius: 6px;
                font-weight: 700;
                padding: 5px 10px;
                font-size: 11px;
            }}
            QPushButton:hover {{ border-color: #8b5cf6; }}
            QTabWidget::pane {{ border: 1px solid {border}; border-radius: 8px; background: {card}; }}
            QTabBar::tab {{ padding: 6px 8px; font-weight: 700; font-size: 10px; color: {txt}; }}
            QTabBar::tab:selected {{ color: #8b5cf6; border-bottom: 2px solid #8b5cf6; }}
        """)
        self.preview_canvas.setStyleSheet(f"background-color: #090d16; border-radius: 8px; border: 1px solid {border};")
        self.btn_gen_ai_art.setStyleSheet("background-color: #7c3aed; color: #ffffff; border-radius: 6px; font-weight: 800;")
        self.btn_export_album_kit.setStyleSheet("background-color: #d97706; color: #ffffff; border-radius: 6px; font-weight: 800;")
        self.btn_feed_audio.setStyleSheet("background-color: #0284c7; color: #ffffff; border-radius: 6px; font-weight: 800;")
        self.btn_export_canvas.setStyleSheet("background-color: #16a34a; color: #ffffff; border-radius: 6px; font-weight: 800;")
        self.btn_export_png.setStyleSheet("background-color: #8b5cf6; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 14px;")
        self.btn_send_distro.setStyleSheet("background-color: #0284c7; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 14px;")
        self.btn_save_project.setStyleSheet("background-color: #10b981; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 14px;")

    def _aspect_key(self) -> str:
        idx = self.combo_aspect.currentIndex()
        return "16:9" if idx == 1 else ("9:16" if idx == 2 else "1:1")

    def _collect_design_config(self) -> Dict:
        return {
            "aspect_ratio": self._aspect_key(),
            "template": self.combo_template.currentText(),
            "style_key": self.combo_style.currentData() or "cyberpunk_neon",
            "zoom": self.slider_zoom.value() / 100.0,
            "pan_x": self.slider_pan_x.value() / 100.0,
            "pan_y": self.slider_pan_y.value() / 100.0,
            "title": self.txt_title.text().strip() or "Untitled Track",
            "artist": self.txt_artist.text().strip(),
            "subtitle": self.txt_sub.text().strip(),
            "font_family": self.combo_font.currentText(),
            "title_size_pct": self.slider_title_size.value() / 10.0,
            "artist_size_pct": self.slider_artist_size.value() / 10.0,
            "letter_spacing": self.slider_spacing.value(),
            "outline_px": self.slider_outline.value(),
            "title_color": self._title_color,
            "artist_color": self._artist_color,
            "title_x": self._title_pos[0],
            "title_y": self._title_pos[1],
            "artist_x": self._artist_pos[0],
            "artist_y": self._artist_pos[1],
            "uppercase": self.chk_uppercase.isChecked(),
            "text_shadow": self.chk_shadow.isChecked(),
            "color_grade": self.combo_grade.currentText(),
            "brightness": self.slider_brightness.value() / 100.0,
            "contrast": self.slider_contrast.value() / 100.0,
            "saturation": self.slider_saturation.value() / 100.0,
            "scrim": float(self.slider_scrim.value()),
            "vignette": float(self.slider_vignette.value()),
            "blur": float(self.slider_blur.value()),
            "grain": float(self.slider_grain.value()),
            "border_pct": float(self.slider_border.value()),
            "store_safe": self.chk_store_safe.isChecked(),
            "explicit_badge": self.chk_explicit.isChecked(),
            "show_guides": self.chk_guides.isChecked(),
        }

    def _schedule_render(self, *_args):
        self._render_timer.start()

    def _on_template_changed(self, tpl: str):
        defaults = {
            "Editorial Modern": ([0.50, 0.78], [0.50, 0.88]),
            "Classic Centered": ([0.50, 0.48], [0.50, 0.60]),
            "Minimalist Gallery Frame": ([0.50, 0.85], [0.50, 0.92]),
            "Bold Hip-Hop / Trap Poster": ([0.50, 0.16], [0.50, 0.88]),
            "Vintage 70s Vinyl Sleeve": ([0.50, 0.17], [0.50, 0.88]),
            "Cinematic Film Still": ([0.50, 0.78], [0.50, 0.86]),
            "Khmer Angkor Gold Heritage": ([0.50, 0.76], [0.50, 0.87]),
        }
        if tpl in defaults:
            self._title_pos = list(defaults[tpl][0])
            self._artist_pos = list(defaults[tpl][1])
        self._schedule_render()

    def _on_style_changed(self):
        self._refresh_ai_prompt()
        self._schedule_render()

    def _refresh_ai_prompt(self):
        title = self.txt_title.text().strip() or self.song_title
        style_key = self.combo_style.currentData() or "cyberpunk_neon"
        prompt = CoverArtGenerator.craft_ai_prompt(title, style_key, self.lyrics)
        if self._audio_dna and self._audio_dna.get("prompt_hint"):
            rel_hint = "wide cinematic album cover world" if "album" in self._release_mode_key() else "punchy macro single cover focal subject"
            prompt = f"{prompt} Music-synced direction: {self._audio_dna['prompt_hint']}, {rel_hint}."
        self.txt_ai_prompt.setPlainText(prompt)

    def _on_canvas_text_moved(self, target: str, nx: float, ny: float):
        if target == "title":
            self._title_pos = [nx, ny]
        else:
            self._artist_pos = [nx, ny]
        self._generate_cover()

    def _reset_text_positions(self):
        self._on_template_changed(self.combo_template.currentText())

    def _browse_photo(self):
        fp, _ = QFileDialog.getOpenFileName(self, "Import Cover Photo / Artwork", "", "Images (*.jpg *.jpeg *.png *.webp *.bmp)")
        if fp:
            self._load_photo_path(fp)

    def _load_photo_path(self, fp: str):
        try:
            self.base_image = Image.open(fp).convert("RGB")
            self.slider_zoom.setValue(100)
            self.slider_pan_x.setValue(0)
            self.slider_pan_y.setValue(0)
            self._generate_cover()
        except Exception as exc:
            QMessageBox.warning(self, "Image Error", f"Could not load image:\n{exc}")

    def _clear_photo(self):
        self.base_image = None
        self._generate_cover()

    def _pick_color(self, target: str):
        cur = QColor(self._title_color if target == "title" else self._artist_color)
        chosen = QColorDialog.getColor(cur, self, f"Pick {target.title()} Text Color")
        if chosen.isValid():
            if target == "title":
                self._title_color = chosen.name()
            else:
                self._artist_color = chosen.name()
            self._generate_cover()

    def _apply_auto_accent_color(self):
        src = self.base_image or self.current_image
        if src is not None:
            self._title_color = "#FFFFFF"
            self._artist_color = CoverArtGenerator.sample_accent_color(src)
            self._generate_cover()

    def _generate_cover(self):
        cfg = self._collect_design_config()
        aspect = cfg["aspect_ratio"]
        p_size = (640, 360) if aspect == "16:9" else ((360, 640) if aspect == "9:16" else (540, 540))
        img, hitboxes = CoverArtGenerator.compose_designed_cover(cfg, base_image=self.base_image, preview_size=p_size)
        self.current_image = img
        self.preview_canvas.set_preview_frame(img, hitboxes)

        ok, warns = CoverArtGenerator.check_store_compliance(cfg, aspect_ratio=aspect)
        if ok:
            self.lbl_compliance.setText("✅ Store-Ready 3000×3000 px RGB (Spotify / Apple Music / DistroKid / TuneCore)")
            self.lbl_compliance.setStyleSheet(
                "font-size: 10.5px; font-weight: 700; color: #34d399; "
                "background: rgba(6, 78, 59, 0.40); border: 1px solid #059669; border-radius: 6px; padding: 6px 10px;"
            )
        else:
            self.lbl_compliance.setText("⚠️ Store Check: " + " | ".join(warns))
            self.lbl_compliance.setStyleSheet(
                "font-size: 10.5px; font-weight: 700; color: #fbbf24; "
                "background: rgba(120, 53, 15, 0.40); border: 1px solid #d97706; border-radius: 6px; padding: 6px 10px;"
            )

    def _render_full_res(self) -> Image.Image:
        cfg = self._collect_design_config()
        cfg["show_guides"] = False
        full_img, _ = CoverArtGenerator.compose_designed_cover(cfg, base_image=self.base_image, preview_size=None)
        return full_img

    def _generate_real_ai_cover(self):
        if self._ai_worker is not None and self._ai_worker.isRunning():
            return
        aspect = self._aspect_key()
        prompt = self.txt_ai_prompt.toPlainText().strip()
        if not prompt:
            self._refresh_ai_prompt()
            prompt = self.txt_ai_prompt.toPlainText().strip()
        self.btn_gen_ai_art.setEnabled(False)
        self.btn_gen_ai_art.setText("⏳ Generating AI Art...")
        self._ai_worker = _DialogAICoverWorker(prompt, aspect)
        self._ai_worker.finished_img.connect(self._on_ai_cover_ready)
        self._ai_worker.start()

    def _on_ai_cover_ready(self, img, info: str, _aspect: str):
        self.btn_gen_ai_art.setEnabled(True)
        self.btn_gen_ai_art.setText("✨ Generate Real AI Art (Gemini / OpenAI)")
        if img is None:
            QMessageBox.warning(self, "AI Cover Art", f"Could not generate AI cover image:\n{info}")
            return
        self.base_image = img.convert("RGB")
        self.slider_zoom.setValue(100)
        self.slider_pan_x.setValue(0)
        self.slider_pan_y.setValue(0)
        self._generate_cover()
        self.setWindowTitle(f"🎨 Album Cover Designer ({info}) — {self.txt_title.text().strip()}")

    def _copy_prompt(self):
        QApplication.clipboard().setText(self.txt_ai_prompt.toPlainText().strip())
        self.lbl_compliance.setText("📋 AI Cover Prompt copied to clipboard!")

    def _save_temp_full_res(self, ext: str = ".jpg") -> str:
        full_img = self._render_full_res()
        out_dir = Path.home() / ".lyric_ai_writer" / "distro_covers"
        out_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c for c in self.txt_title.text() if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_") or "AlbumCover"
        aspect_tag = self._aspect_key().replace(":", "x")
        dest = out_dir / f"{safe}_Designed_{aspect_tag}{ext}"
        AlbumArtKit.save_clean_rgb(full_img, dest, quality=96)
        self.temp_cover_path = str(dest)
        return str(dest)

    def _export_high_res(self):
        aspect_tag = self._aspect_key().replace(":", "x")
        safe = "".join(c for c in self.txt_title.text() if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_") or "AlbumCover"
        default_name = f"{safe}_Cover_{aspect_tag}_3000px.jpg" if aspect_tag == "1x1" else f"{safe}_Cover_{aspect_tag}.png"
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Export High-Res Cover Artwork",
            default_name,
            "Store JPEG (*.jpg);;High-Res PNG (*.png);;All Files (*.*)",
        )
        if not dest:
            return
        try:
            full_img = self._render_full_res()
            AlbumArtKit.save_clean_rgb(full_img, dest, quality=96)
            self.temp_cover_path = dest
            QMessageBox.information(self, "Cover Exported", f"Saved clean {full_img.width}×{full_img.height} RGB cover artwork (EXIF/C2PA stripped) to:\n{dest}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", f"Failed to save cover image:\n{exc}")

    # ── Tab 4: Artist Brand Presets, 4-Concept Contact Sheet & Complete Album Art Kit ──

    def _reload_brand_presets_combo(self):
        if not hasattr(self, "combo_brand_preset"):
            return
        cur = self.combo_brand_preset.currentText()
        self.combo_brand_preset.clear()
        presets = AlbumArtKit.load_brand_presets()
        if presets:
            self.combo_brand_preset.addItems(list(presets.keys()))
            idx = self.combo_brand_preset.findText(cur)
            if idx >= 0:
                self.combo_brand_preset.setCurrentIndex(idx)
        else:
            self.combo_brand_preset.addItem("(No saved brand presets yet)")

    def _save_brand_preset(self):
        default_name = (self.txt_artist.text().strip() or "My Artist") + " Brand"
        name, ok = QInputDialog.getText(self, "Save Artist Brand Preset", "Brand Preset Name:", text=default_name)
        if not ok or not str(name).strip():
            return
        AlbumArtKit.save_brand_preset(name.strip(), self._collect_design_config())
        self._reload_brand_presets_combo()
        idx = self.combo_brand_preset.findText(name.strip())
        if idx >= 0:
            self.combo_brand_preset.setCurrentIndex(idx)
        self.lbl_compliance.setText(f"🏷️ Saved Artist Brand Preset: '{name.strip()}'")

    def _apply_brand_preset(self):
        name = self.combo_brand_preset.currentText()
        presets = AlbumArtKit.load_brand_presets()
        p = presets.get(name)
        if not p:
            return
        self._apply_config_overrides(p)
        self.lbl_compliance.setText(f"🏷️ Applied Artist Brand Preset: '{name}'")

    def _delete_brand_preset(self):
        name = self.combo_brand_preset.currentText()
        presets = AlbumArtKit.load_brand_presets()
        if name not in presets:
            return
        AlbumArtKit.delete_brand_preset(name)
        self._reload_brand_presets_combo()
        self.lbl_compliance.setText(f"🗑️ Deleted Brand Preset: '{name}'")

    def _apply_config_overrides(self, ov: Dict):
        if "template" in ov:
            self.combo_template.setCurrentText(str(ov["template"]))
        if "style_key" in ov:
            for i in range(self.combo_style.count()):
                if self.combo_style.itemData(i) == ov["style_key"]:
                    self.combo_style.setCurrentIndex(i)
                    break
        if "font_family" in ov:
            self.combo_font.setCurrentText(str(ov["font_family"]))
        if "color_grade" in ov:
            self.combo_grade.setCurrentText(str(ov["color_grade"]))
        if "title_color" in ov:
            self._title_color = str(ov["title_color"])
        if "artist_color" in ov:
            self._artist_color = str(ov["artist_color"])
        if "title_x" in ov and "title_y" in ov:
            self._title_pos = [float(ov["title_x"]), float(ov["title_y"])]
        if "artist_x" in ov and "artist_y" in ov:
            self._artist_pos = [float(ov["artist_x"]), float(ov["artist_y"])]
        if "uppercase" in ov:
            self.chk_uppercase.setChecked(bool(ov["uppercase"]))
        if "text_shadow" in ov:
            self.chk_shadow.setChecked(bool(ov["text_shadow"]))
        if "scrim" in ov:
            self.slider_scrim.setValue(int(round(float(ov["scrim"]))))
        if "vignette" in ov:
            self.slider_vignette.setValue(int(round(float(ov["vignette"]))))
        if "grain" in ov:
            self.slider_grain.setValue(int(round(float(ov["grain"]))))
        if "border_pct" in ov:
            self.slider_border.setValue(int(round(float(ov["border_pct"]))))
        if "brightness" in ov:
            self.slider_brightness.setValue(int(round(float(ov["brightness"]) * 100)))
        if "contrast" in ov:
            self.slider_contrast.setValue(int(round(float(ov["contrast"]) * 100)))
        if "saturation" in ov:
            self.slider_saturation.setValue(int(round(float(ov["saturation"]) * 100)))
        if "title_size_pct" in ov:
            self.slider_title_size.setValue(int(round(float(ov["title_size_pct"]) * 10)))
        if "artist_size_pct" in ov:
            self.slider_artist_size.setValue(int(round(float(ov["artist_size_pct"]) * 10)))
        self._generate_cover()

    def _refresh_4_concepts(self):
        cfg = self._collect_design_config()
        concepts = AlbumArtKit.generate_4_concepts(cfg, base_image=self.base_image, thumb_size=(160, 160))
        self._concept_overrides = []
        for idx, c in enumerate(concepts[:4]):
            self._concept_overrides.append(dict(c["overrides"]))
            rgb = c["image"].convert("RGB")
            qimg = QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
            pix = QPixmap.fromImage(qimg)
            btn = self.concept_buttons[idx]
            btn.setIcon(QIcon(pix))
            btn.setText(str(c["label"]))
        self.lbl_compliance.setText("✨ Generated 4 Album Concepts — click any look to apply to live canvas!")

    def _apply_concept_index(self, idx: int):
        if 0 <= idx < len(self._concept_overrides):
            self._apply_config_overrides(self._concept_overrides[idx])

    def _parse_album_tracklist_input(self) -> List[Dict]:
        tracks: List[Dict] = []
        for raw_ln in self.txt_album_tracks.toPlainText().splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            # Strip optional leading "01. " numbering
            ln = ln.lstrip("0123456789.-) ").strip() or ln
            if "|" in ln:
                t_part, d_part = ln.split("|", 1)
                tracks.append({"title": t_part.strip(), "duration": d_part.strip()})
            else:
                tracks.append({"title": ln, "duration": ""})
        return tracks

    def _export_complete_album_kit(self):
        if self._kit_worker and self._kit_worker.isRunning():
            return
        out_dir = QFileDialog.getExistingDirectory(
            self, "Select Output Folder for Complete Album Art Kit", str(Path.home() / ".lyric_ai_writer" / "exports")
        )
        if not out_dir:
            return
        cfg = self._collect_design_config()
        tracks = self._parse_album_tracklist_input()
        self.btn_export_album_kit.setEnabled(False)
        self.btn_export_album_kit.setText("⏳ Exporting Complete Album Art Kit...")
        self._kit_worker = _AlbumKitExportWorker(
            cfg=cfg,
            out_dir=out_dir,
            base_image=self.base_image,
            tracks=tracks,
            gen_singles=self.chk_batch_singles.isChecked(),
        )
        self._kit_worker.progress_updated.connect(lambda _p, m: self.lbl_compliance.setText(m))
        self._kit_worker.completed.connect(self._on_album_kit_done)
        self._kit_worker.failed.connect(self._on_album_kit_failed)
        self._kit_worker.start()

    def _on_album_kit_done(self, res: dict):
        self.btn_export_album_kit.setEnabled(True)
        self.btn_export_album_kit.setText("📦 Export Complete Album Art Kit (Front + Back + 3D Vinyl + Banners + Singles)")
        kit_dir = str(res.get("kit_dir", ""))
        total_n = int(res.get("total_files", 6))
        self.lbl_compliance.setText(f"✅ Exported Complete Album Art Kit ({total_n} files) → {Path(kit_dir).name}")
        try:
            if kit_dir and Path(kit_dir).exists():
                os.startfile(kit_dir)
        except Exception:
            pass

    def _on_album_kit_failed(self, err: str):
        self.btn_export_album_kit.setEnabled(True)
        self.btn_export_album_kit.setText("📦 Export Complete Album Art Kit (Front + Back + 3D Vinyl + Banners + Singles)")
        QMessageBox.critical(self, "Album Kit Export Error", err)

    def _send_to_mode7_distro(self):
        # Always export 3000x3000 store-compliant RGB JPEG for Mode 7 Distro
        prev_idx = self.combo_aspect.currentIndex()
        if prev_idx != 0:
            self.combo_aspect.setCurrentIndex(0)
        saved_path = self._save_temp_full_res(ext=".jpg")
        self.cover_generated.emit(saved_path)
        self.send_to_distro_requested.emit(saved_path)

        # Also route straight into MainWindow.distro_view if opened from inside MainWindow
        p = self.parent()
        win = p.window() if p is not None else None
        if win is not None and hasattr(win, "distro_view"):
            setter = getattr(win.distro_view, "_set_cover_file", None) or getattr(win.distro_view, "set_cover_image", None)
            if callable(setter):
                try:
                    setter(saved_path)
                    if hasattr(win, "_set_studio_mode"):
                        win._set_studio_mode(7)
                except Exception:
                    pass
        self.accept()

    def _save_to_project(self):
        saved_path = self._save_temp_full_res(ext=".png")
        self.cover_generated.emit(saved_path)
        QMessageBox.information(
            self,
            "Cover Saved",
            f"High-resolution cover saved to active project!\n{saved_path}",
        )

    def _on_tab_changed(self, idx: int):
        if idx == 4 and not self._feed_items:
            self._refresh_music_feed(auto_apply=False)

    # ── Tab 5: Music-Fed Background Studio, Single/Album Feed & Spotify Canvas ──

    def _release_mode_key(self) -> str:
        return "album" if self.combo_release_mode.currentIndex() == 1 else "single"

    def _overlay_mode_key(self) -> str:
        idx = self.combo_audio_overlay.currentIndex()
        return ("auto", "ring", "wave", "clean")[idx if 0 <= idx <= 3 else 0]

    def _feed_single_audio_dialog(self):
        fp, _ = QFileDialog.getOpenFileName(
            self,
            "Select Song Audio to Feed Cover Art Background",
            "",
            "Audio Files (*.wav *.mp3 *.flac *.ogg *.m4a)",
        )
        if fp:
            self.load_audio_feed(fp, auto_apply=True)

    def _feed_album_audio_tracks(self):
        paths = [str(tr.get("audio_path") or "") for tr in self.album_tracks if tr.get("audio_path") and Path(str(tr.get("audio_path"))).exists()]
        if not paths:
            fps, _ = QFileDialog.getOpenFileNames(
                self,
                "Select Album Track Audio Files (2+ tracks)",
                "",
                "Audio Files (*.wav *.mp3 *.flac *.ogg *.m4a)",
            )
            paths = list(fps or [])
        if not paths:
            return
        try:
            self.combo_release_mode.setCurrentIndex(1)  # Switch to Album Cover mode
            self._audio_path = paths[0]
            self._audio_dna = MusicBackgroundFeedEngine.analyze_album_audio_dna(paths, lyrics=self.lyrics)
            self._on_audio_dna_loaded(auto_apply=True)
        except Exception as exc:
            QMessageBox.warning(self, "Album Audio DNA Error", f"Could not analyze album tracks:\n{exc}")

    def load_audio_feed(self, audio_path: str, auto_apply: bool = True) -> Dict:
        self._audio_path = str(audio_path)
        self._audio_dna = MusicBackgroundFeedEngine.analyze_audio_dna(audio_path, lyrics=self.lyrics)
        self._on_audio_dna_loaded(auto_apply=auto_apply)
        return self._audio_dna

    def _on_audio_dna_loaded(self, auto_apply: bool = True):
        dna = self._audio_dna or {}
        self.lbl_audio_dna.setText(
            f"🎧 {dna.get('mood_label', 'Audio Synced')}  •  Energy {int(round(float(dna.get('energy', 0.5)) * 100))}%"
        )
        self._refresh_ai_prompt()
        self.combo_feed_channel.blockSignals(True)
        self.combo_feed_channel.setCurrentIndex(0)  # ✨ Auto-Match From Music
        self.combo_feed_channel.blockSignals(False)
        self._refresh_music_feed(auto_apply=auto_apply)

    def _shuffle_music_feed(self):
        self._feed_seed += 1
        self._refresh_music_feed(auto_apply=False)

    def _refresh_music_feed(self, auto_apply: bool = False):
        ch_key = str(self.combo_feed_channel.currentData() or "auto_music")
        items = MusicBackgroundFeedEngine.generate_background_feed(
            channel_key=ch_key,
            release_mode=self._release_mode_key(),
            audio_dna=self._audio_dna,
            base_seed=self._feed_seed,
            overlay_mode=self._overlay_mode_key(),
            thumb_size=(150, 150),
        )
        self._feed_items = items
        for idx, it in enumerate(items[:4]):
            rgb = it["image"].convert("RGB")
            qimg = QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
            btn = self.feed_buttons[idx]
            btn.setIcon(QIcon(QPixmap.fromImage(qimg)))
            lbl = str(it["label"])
            btn.setText(lbl if len(lbl) <= 18 else lbl[:17] + "…")
        if auto_apply and self._feed_items:
            self._apply_feed_card(0)

    def _apply_feed_card(self, idx: int):
        if not self._feed_items:
            self._refresh_music_feed(auto_apply=False)
        if not (0 <= idx < len(self._feed_items)):
            return
        chosen = self._feed_items[idx]
        hi_res = MusicBackgroundFeedEngine.render_music_background(
            channel_key=str(chosen["channel_key"]),
            size=(1500, 1500),
            release_mode=self._release_mode_key(),
            seed=int(chosen["seed"]),
            audio_dna=self._audio_dna,
            overlay_mode=self._overlay_mode_key(),
        )
        self.base_image = hi_res
        self.slider_zoom.setValue(100)
        self.slider_pan_x.setValue(0)
        self.slider_pan_y.setValue(0)
        self._artist_color = CoverArtGenerator.sample_accent_color(hi_res)
        self._generate_cover()
        mode_tag = "Album World" if self._release_mode_key() == "album" else "Single Hero"
        self.lbl_compliance.setText(f"🎵 Applied Music-Fed Background ({mode_tag}): {chosen['label']}")

    def _show_discography_feed_preview(self):
        cfg = self._collect_design_config()
        tracks = self._parse_album_tracklist_input()
        sheet = MusicBackgroundFeedEngine.render_discography_feed_preview(
            master_cfg=cfg, base_image=self.base_image, tracks=tracks, tile_size=220
        )
        pop = QDialog(self)
        pop.setWindowTitle("📱 3×3 Single + Album Artist Feed Preview")
        pop.resize(760, 820)
        lay = QVBoxLayout(pop)
        lbl = QLabel()
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        rgb = sheet.convert("RGB")
        qimg = QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
        lbl.setPixmap(QPixmap.fromImage(qimg).scaled(720, 740, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(lbl, stretch=1)
        row = QHBoxLayout()
        btn_save = QPushButton("💾 Save 3×3 Feed Sheet PNG")
        def _save_sheet():
            safe = "".join(c for c in cfg["title"] if c.isalnum() or c in (" ", "_", "-")).strip() or "Album"
            fp, _ = QFileDialog.getSaveFileName(pop, "Save 3×3 Feed Preview", f"{safe}_Feed_Grid.png", "PNG (*.png)")
            if fp:
                AlbumArtKit.save_clean_rgb(sheet, fp)
                QMessageBox.information(pop, "Saved", f"Saved 3×3 Artist Feed Grid:\n{fp}")
        btn_save.clicked.connect(_save_sheet)
        btn_ok = QPushButton("Close")
        btn_ok.clicked.connect(pop.accept)
        row.addWidget(btn_save)
        row.addStretch(1)
        row.addWidget(btn_ok)
        lay.addLayout(row)
        pop.exec()

    def _export_spotify_canvas(self):
        if self._canvas_worker and self._canvas_worker.isRunning():
            return
        cfg = self._collect_design_config()
        safe = "".join(c for c in cfg["title"] if c.isalnum() or c in (" ", "_", "-")).strip() or "Release"
        out_fp, _ = QFileDialog.getSaveFileName(
            self,
            "Export 8s Looping 9:16 Spotify Canvas MP4",
            f"{safe}_Spotify_Canvas_8s.mp4",
            "MP4 Video (*.mp4)",
        )
        if not out_fp:
            return
        # Spotify Canvas best practice: clean artwork without heavy text overlay
        canvas_cfg = dict(cfg)
        canvas_cfg["aspect_ratio"] = "1:1"
        canvas_cfg["template"] = "Clean Art Only (No Text)"
        canvas_cfg["show_guides"] = False
        clean_src, _ = CoverArtGenerator.compose_designed_cover(canvas_cfg, base_image=self.base_image, preview_size=(1440, 1440))
        self.btn_export_canvas.setEnabled(False)
        self.btn_export_canvas.setText("⏳ Rendering 8s Canvas...")
        self._canvas_worker = _SpotifyCanvasWorker(
            front_cover=clean_src,
            out_path=out_fp,
            audio_path=self._audio_path,
            audio_dna=self._audio_dna,
        )
        self._canvas_worker.progress_updated.connect(lambda _p, m: self.lbl_compliance.setText(m))
        self._canvas_worker.completed.connect(self._on_canvas_done)
        self._canvas_worker.failed.connect(self._on_canvas_failed)
        self._canvas_worker.start()

    def _on_canvas_done(self, saved_path: str):
        self.btn_export_canvas.setEnabled(True)
        self.btn_export_canvas.setText("🎬 8s Spotify Canvas MP4")
        self.lbl_compliance.setText(f"✅ Exported 8s 9:16 Spotify Canvas → {Path(saved_path).name}")
        QMessageBox.information(self, "Spotify Canvas Ready", f"Exported seamless 8-second Spotify Canvas MP4:\n{saved_path}")

    def _on_canvas_failed(self, err: str):
        self.btn_export_canvas.setEnabled(True)
        self.btn_export_canvas.setText("🎬 8s Spotify Canvas MP4")
        QMessageBox.critical(self, "Spotify Canvas Error", err)

    def closeEvent(self, event):
        for w in (self._ai_worker, self._kit_worker, self._canvas_worker):
            try:
                if w is not None and w.isRunning():
                    w.requestInterruption()
                    w.wait(1500)
            except Exception:
                pass
        super().closeEvent(event)
