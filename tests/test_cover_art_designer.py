import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf
from PIL import Image
from PyQt6.QtWidgets import QApplication

from app.album_art_kit import AlbumArtKit
from app.config import config_manager
from app.cover_art_generator import (
    COLOR_GRADE_MODES,
    DESIGNER_FONTS,
    DESIGNER_TEMPLATES,
    CoverArtGenerator,
)
from app.distro_packager import generate_album_back_cover_3000
from app.music_bg_feed import BACKGROUND_FEED_CHANNELS, MusicBackgroundFeedEngine
from app.ui.cover_art_dialog import CoverArtDialog
from app.ui.main_window import MainWindow


def test_cover_art_designer():
    app = QApplication.instance() or QApplication(sys.argv)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # Create a sample photo for import + zoom/pan test
        sample_photo = Image.new("RGB", (1200, 900), (42, 88, 165))
        photo_p = tmp / "sample_photo.jpg"
        sample_photo.save(photo_p, format="JPEG", quality=92)

        # 1. Verify all 8 Designer Templates + Khmer Unicode + Explicit Badge + Color Grades
        for tpl in DESIGNER_TEMPLATES:
            cfg = {
                "aspect_ratio": "1:1",
                "template": tpl,
                "style_key": "khmer_angkor_heritage" if "Khmer" in tpl else "cyberpunk_neon",
                "title": "រាត្រីភ្លៀងធ្លាក់" if "Khmer" in tpl else "Winter Boardwalk",
                "artist": "SMG Studio",
                "font_family": "Khmer OS Battambang" if "Khmer" in tpl else "Modern Sans (Segoe UI)",
                "zoom": 1.25,
                "pan_x": 0.15,
                "pan_y": -0.10,
                "brightness": 1.08,
                "contrast": 1.12,
                "saturation": 1.15,
                "scrim": 48.0,
                "vignette": 30.0,
                "grain": 15.0,
                "border_pct": 25.0,
                "color_grade": "Warm Vintage" if "Vinyl" in tpl else "Natural (None)",
                "explicit_badge": True,
                "store_safe": True,
                "show_guides": True,
            }
            img, hitboxes = CoverArtGenerator.compose_designed_cover(cfg, base_image=sample_photo, preview_size=(480, 480))
            assert img.size == (480, 480) and img.mode == "RGB"
            if tpl != "Clean Art Only (No Text)":
                assert "title" in hitboxes and "artist" in hitboxes

        # 2. Verify Full 3000x3000 Store RGB + 16:9 + 9:16 Export Resolutions
        for ar, expected_sz in (("1:1", (3000, 3000)), ("16:9", (1920, 1080)), ("9:16", (1080, 1920))):
            img_full, _ = CoverArtGenerator.compose_designed_cover(
                {"aspect_ratio": ar, "template": "Editorial Modern", "title": "Neon Drive", "artist": "SMG"},
                base_image=sample_photo,
                preview_size=None,
            )
            assert img_full.size == expected_sz and img_full.mode == "RGB", (ar, img_full.size)

        # 3. Verify Accent Color Sampler & Store Compliance Checker
        acc = CoverArtGenerator.sample_accent_color(sample_photo)
        assert acc.startswith("#") and len(acc) == 7, acc

        ok_clean, warns_clean = CoverArtGenerator.check_store_compliance(
            {"template": "Editorial Modern", "title": "Winter Boardwalk", "artist": "SMG", "store_safe": True, "title_x": 0.5, "title_y": 0.78, "artist_x": 0.5, "artist_y": 0.88},
            aspect_ratio="1:1",
        )
        assert ok_clean and not warns_clean, warns_clean

        ok_bad, warns_bad = CoverArtGenerator.check_store_compliance(
            {"template": "Editorial Modern", "title": "Winter Boardwalk", "artist": "SMG", "subtitle": "STEREO 96kHz", "store_safe": False, "title_x": 0.02, "title_y": 0.78},
            aspect_ratio="16:9",
        )
        assert not ok_bad and len(warns_bad) >= 2, warns_bad

        # 4. Interactive CoverArtDialog + Drag Positioning + Tab 4 Album Kit + 4-Concept + Brand Presets
        sample_tracks = [
            {"title": "Winter Boardwalk", "duration": "3:24"},
            {"title": "រាត្រីភ្លៀងធ្លាក់", "duration": "4:02"},
            {"title": "Neon Horizon", "duration": "3:45"},
        ]
        dlg = CoverArtDialog(
            is_dark=True,
            title="Winter Boardwalk LP",
            artist="SMG Studio",
            lyrics="[Verse 1]\nWalked down to the boardwalk",
            initial_image_path=str(photo_p),
            tracks=sample_tracks,
        )
        assert dlg.designer_tabs.count() == 5
        assert dlg.combo_template.count() == len(DESIGNER_TEMPLATES)
        assert dlg.combo_font.count() == len(DESIGNER_FONTS)
        assert dlg.combo_grade.count() == len(COLOR_GRADE_MODES)

        # Simulate drag-to-position on canvas & auto-accent color
        dlg._on_canvas_text_moved("title", 0.50, 0.35)
        assert abs(dlg._title_pos[1] - 0.35) < 1e-6
        dlg._apply_auto_accent_color()
        assert dlg._artist_color.startswith("#")

        # 5. 4-Concept Contact Sheet & Click-to-Apply
        dlg._refresh_4_concepts()
        assert len(dlg._concept_overrides) == 4
        dlg._apply_concept_index(1)
        assert dlg.combo_template.currentText() == "Bold Hip-Hop / Trap Poster"

        # 6. Reusable Artist Brand Presets (backup & restore user config cleanly)
        orig_presets = dict(AlbumArtKit.load_brand_presets())
        test_preset_name = "__TEST_SMG_BRAND__"
        try:
            AlbumArtKit.save_brand_preset(test_preset_name, dlg._collect_design_config())
            loaded = AlbumArtKit.load_brand_presets()
            assert test_preset_name in loaded
            dlg._reload_brand_presets_combo()
            idx = dlg.combo_brand_preset.findText(test_preset_name)
            assert idx >= 0
            dlg.combo_brand_preset.setCurrentIndex(idx)
            dlg._apply_brand_preset()
            AlbumArtKit.delete_brand_preset(test_preset_name)
            assert test_preset_name not in AlbumArtKit.load_brand_presets()
        finally:
            config_manager.set("cover_brand_presets", orig_presets)

        # 7. Complete 1-Click Album Art Kit Export (Front + Back + 3D Vinyl + 3 Banners + 3 Batch Singles)
        parsed_tracks = dlg._parse_album_tracklist_input()
        assert len(parsed_tracks) == 3 and parsed_tracks[1]["title"] == "រាត្រីភ្លៀងធ្លាក់"
        kit_res = AlbumArtKit.export_complete_album_kit(
            cfg=dlg._collect_design_config(),
            out_dir=tmp,
            base_image=sample_photo,
            tracks=parsed_tracks,
            generate_track_singles=True,
            front_size=600,
        )
        assert kit_res["total_files"] == 9
        for key, expected_dim in (
            ("front_cover", (600, 600)),
            ("back_cover", (600, 600)),
            ("vinyl_mockup", (1920, 1080)),
            ("spotify_banner", (2660, 1140)),
            ("youtube_banner", (2560, 1440)),
            ("story_card", (1080, 1920)),
        ):
            p = Path(kit_res[key])
            assert p.exists(), key
            with Image.open(p) as im:
                assert im.size == expected_dim and im.mode == "RGB", (key, im.size, im.mode)
                assert not im.info.get("exif"), f"EXIF not stripped on {key}"
        assert len(kit_res["single_covers"]) == 3
        for sp in kit_res["single_covers"]:
            assert Path(sp).exists()

        # 8. Verify Distro Packager Khmer Back Cover fallback
        back_kh = generate_album_back_cover_3000(
            title="រាត្រីភ្លៀងធ្លាក់",
            artist="SMG Studio",
            tracks=sample_tracks,
        )
        assert back_kh.size == (3000, 3000) and back_kh.mode == "RGB"

        # 9. Music-Fed Background Studio: Single & Album Audio DNA, 8 Channels, 3x3 Feed Grid & Spotify Canvas MP4
        sr = 22050
        t = np.linspace(0.0, 2.5, int(sr * 2.5), endpoint=False, dtype=np.float32)
        beat_env = 0.5 + 0.5 * np.sin(2.0 * np.pi * 2.0 * t)  # 120 BPM pulse
        sig1 = (0.45 * np.sin(2.0 * np.pi * 110.0 * t) + 0.25 * np.sin(2.0 * np.pi * 440.0 * t)) * beat_env
        sig2 = (0.35 * np.sin(2.0 * np.pi * 82.0 * t) + 0.30 * np.sin(2.0 * np.pi * 880.0 * t)) * beat_env
        wav1 = tmp / "track_single.wav"
        wav2 = tmp / "track_album2.wav"
        sf.write(str(wav1), np.column_stack([sig1, sig1]), sr)
        sf.write(str(wav2), np.column_stack([sig2, sig2]), sr)

        dna_single = dlg.load_audio_feed(str(wav1), auto_apply=True)
        assert 60.0 <= float(dna_single["bpm"]) <= 175.0
        assert len(dna_single["waveform_bars"]) == 96
        assert len(dlg._feed_items) == 4
        assert "Music-synced direction:" in dlg.txt_ai_prompt.toPlainText()

        dna_album = MusicBackgroundFeedEngine.analyze_album_audio_dna([wav1, wav2], lyrics="រាត្រីភ្លៀងធ្លាក់")
        assert dna_album["track_count"] == 2 and dna_album["mood_channel"] == "khmer_golden_hour"

        for ch_key in BACKGROUND_FEED_CHANNELS:
            bg_s = MusicBackgroundFeedEngine.render_music_background(ch_key, size=(240, 240), release_mode="single", audio_dna=dna_single)
            bg_a = MusicBackgroundFeedEngine.render_music_background(ch_key, size=(240, 240), release_mode="album", audio_dna=dna_album)
            assert bg_s.size == (240, 240) and bg_s.mode == "RGB"
            assert bg_a.size == (240, 240) and bg_a.mode == "RGB"

        feed_sheet = MusicBackgroundFeedEngine.render_discography_feed_preview(
            dlg._collect_design_config(), base_image=dlg.base_image, tracks=sample_tracks, tile_size=140
        )
        assert feed_sheet.width > 420 and feed_sheet.height > 420 and feed_sheet.mode == "RGB"

        canvas_mp4 = tmp / "test_spotify_canvas.mp4"
        out_mp4 = MusicBackgroundFeedEngine.export_spotify_canvas_mp4(
            front_cover=dlg.base_image or sample_photo,
            out_path=canvas_mp4,
            audio_path=str(wav1),
            audio_dna=dna_single,
            duration_sec=2.0,
            fps=12,
            size=(270, 480),
        )
        assert Path(out_mp4).exists() and Path(out_mp4).stat().st_size > 4000

        saved_jpg = Path(dlg._save_temp_full_res(ext=".jpg"))
        assert saved_jpg.exists()
        with Image.open(saved_jpg) as chk_im:
            assert chk_im.size == (3000, 3000) and chk_im.mode == "RGB"
            assert not chk_im.info.get("exif")
        try:
            saved_jpg.unlink(missing_ok=True)
        except Exception:
            pass

        win = MainWindow()
        try:
            assert hasattr(win.distro_view, "btn_design_cover")
        finally:
            win.master_view.player.stop()
            win.distro_view.hook_player.stop()
            app.processEvents()

        return app, dlg, win


if __name__ == "__main__":
    _refs = test_cover_art_designer()
    print("COVER_ART_DESIGNER_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
