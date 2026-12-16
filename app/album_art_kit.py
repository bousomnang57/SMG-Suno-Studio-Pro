"""
SMG Suno Studio Pro — Complete Album Cover Art Kit & Artist Brand Preset Engine.
Generates coordinated multi-asset album visual kits from a single Cover Designer config:
  1. Clean 3000x3000 Store Front Cover (EXIF/XMP/C2PA stripped)
  2. Matching 3000x3000 Album Back Cover Tracklist (native English + Khmer fonts)
  3. 3D Vinyl LP Record Sleeve Promo Mockup (1920x1080)
  4. Platform Banners (Spotify 2660x1140, YouTube 2560x1440, TikTok/Reels 1080x1920)
  5. Batch Per-Track 3000x3000 Single Covers (locked album aesthetic, unique title & accent)
  6. 4-Concept Side-by-Side Contact Sheet Generator & Reusable Artist Brand Presets.
"""

from __future__ import annotations

import colorsys
import datetime
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from app.config import config_manager
from app.cover_art_generator import CoverArtGenerator


BRAND_PRESET_KEYS: Tuple[str, ...] = (
    "template",
    "style_key",
    "font_family",
    "title_size_pct",
    "artist_size_pct",
    "letter_spacing",
    "outline_px",
    "title_color",
    "artist_color",
    "title_x",
    "title_y",
    "artist_x",
    "artist_y",
    "uppercase",
    "text_shadow",
    "color_grade",
    "brightness",
    "contrast",
    "saturation",
    "scrim",
    "vignette",
    "blur",
    "grain",
    "border_pct",
    "store_safe",
    "artist",
)


class AlbumArtKit:
    """Multi-asset Album Cover Art production engine & Artist Brand Kit store."""

    @staticmethod
    def save_clean_rgb(img: Image.Image, out_path: str | Path, quality: int = 95) -> str:
        """Saves pixel-only RGB image with ZERO EXIF, XMP, tEXt, or C2PA provenance metadata."""
        out_p = Path(out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        arr = np.asarray(img.convert("RGB"), dtype=np.uint8)
        clean = Image.fromarray(arr, mode="RGB")
        if out_p.suffix.lower() == ".png":
            clean.save(str(out_p), format="PNG", optimize=False)
        else:
            clean.save(str(out_p), format="JPEG", quality=int(quality), subsampling=0)
        return str(out_p)

    @staticmethod
    def _safe_name(text: str, fallback: str = "Track") -> str:
        s = re.sub(r'[\\/:*?"<>|]+', "", str(text or "")).strip()
        s = re.sub(r"\s+", "_", s).strip("._")
        return s[:48] or fallback

    @staticmethod
    def _shift_hex_hue(hex_col: str, hue_delta: float) -> str:
        s = str(hex_col or "#38bdf8").strip().lstrip("#")
        if len(s) != 6:
            return "#38bdf8"
        try:
            r, g, b = int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0
            h, l, sat = colorsys.rgb_to_hls(r, g, b)
            nr, ng, nb = colorsys.hls_to_rgb((h + hue_delta) % 1.0, max(0.52, min(0.82, l)), max(0.45, sat))
            return f"#{int(nr * 255):02x}{int(ng * 255):02x}{int(nb * 255):02x}"
        except Exception:
            return "#38bdf8"

    # ── 1. Matching Album Back Cover Tracklist (3000x3000) ──

    @classmethod
    def render_album_back_cover(
        cls,
        cfg: Dict,
        tracks: List[Dict],
        base_image: Optional[Image.Image] = None,
        size: int = 3000,
    ) -> Image.Image:
        """
        Renders a matching Album Back Cover Tracklist using the exact front-cover photo/style,
        color grade, font family (English & Khmer), numbered tracks, durations, and copyright line.
        """
        bg_cfg = dict(cfg)
        bg_cfg["aspect_ratio"] = "1:1"
        bg_cfg["template"] = "Clean Art Only (No Text)"
        bg_cfg["explicit_badge"] = False
        bg_cfg["show_guides"] = False
        bg_cfg["blur"] = max(float(cfg.get("blur", 0.0)), 6.0)
        bg_img, _ = CoverArtGenerator.compose_designed_cover(bg_cfg, base_image=base_image, preview_size=(size, size))

        rgba = Image.alpha_composite(bg_img.convert("RGBA"), Image.new("RGBA", (size, size), (8, 11, 20, 172)))
        draw = ImageDraw.Draw(rgba, "RGBA")

        title = str(cfg.get("title") or "Album Tracklist").strip()
        artist = str(cfg.get("artist") or "SMG Studio").strip()
        font_fam = str(cfg.get("font_family") or "Modern Sans (Segoe UI)")
        acc_rgb = CoverArtGenerator._parse_hex_rgb(
            str(cfg.get("artist_color") or CoverArtGenerator.sample_accent_color(bg_img)),
            (56, 189, 248),
        )
        t_rgb = (248, 250, 252)

        m_x = int(size * 0.085)
        f_hdr = CoverArtGenerator.get_font(int(size * 0.042), bold=True, font_family=font_fam, sample_text=title)
        f_art = CoverArtGenerator.get_font(int(size * 0.022), bold=False, font_family=font_fam, sample_text=artist)

        draw.text((m_x, int(size * 0.095)), title, font=f_hdr, fill=(*t_rgb, 255), anchor="lm")
        draw.text((m_x, int(size * 0.140)), artist.upper(), font=f_art, fill=(*acc_rgb, 245), anchor="lm")
        draw.line([(m_x, int(size * 0.172)), (size - m_x, int(size * 0.172))], fill=(*acc_rgb, 200), width=max(2, size // 600))

        track_list = [tr for tr in (tracks or []) if str(tr.get("title") or "").strip()]
        if not track_list:
            track_list = [{"title": title, "duration": ""}]

        count = min(24, len(track_list))
        two_col = count > 12
        row_sz = int(size * (0.0195 if count <= 10 else (0.0165 if not two_col else 0.0155)))
        y_start = int(size * 0.220)
        y_end = int(size * 0.865)

        if not two_col:
            step = min(int(size * 0.062), max(int(size * 0.036), (y_end - y_start) // max(1, count)))
            for idx, tr in enumerate(track_list[:count], 1):
                t_name = str(tr.get("title") or f"Track {idx}").strip()
                dur = str(tr.get("duration") or tr.get("duration_str") or "").strip()
                f_row = CoverArtGenerator.get_font(row_sz, bold=True, font_family=font_fam, sample_text=t_name)
                yc = y_start + (idx - 1) * step
                draw.text((m_x, yc), f"{idx:02d}.   {t_name}", font=f_row, fill=(242, 246, 252, 250), anchor="lm")
                if dur:
                    draw.text((size - m_x, yc), dur, font=f_row, fill=(*acc_rgb, 235), anchor="rm")
        else:
            half = (count + 1) // 2
            step = min(int(size * 0.055), max(int(size * 0.032), (y_end - y_start) // max(1, half)))
            col_gap = int(size * 0.04)
            col_w = (size - 2 * m_x - col_gap) // 2
            for idx, tr in enumerate(track_list[:count], 1):
                col = 0 if idx <= half else 1
                row_i = (idx - 1) if col == 0 else (idx - 1 - half)
                x0 = m_x + col * (col_w + col_gap)
                yc = y_start + row_i * step
                t_name = str(tr.get("title") or f"Track {idx}").strip()[:30]
                dur = str(tr.get("duration") or tr.get("duration_str") or "").strip()
                f_row = CoverArtGenerator.get_font(row_sz, bold=True, font_family=font_fam, sample_text=t_name)
                draw.text((x0, yc), f"{idx:02d}. {t_name}", font=f_row, fill=(242, 246, 252, 250), anchor="lm")
                if dur:
                    draw.text((x0 + col_w, yc), dur, font=f_row, fill=(*acc_rgb, 235), anchor="rm")

        # Copyright footer
        year = datetime.date.today().year
        f_foot = CoverArtGenerator.get_font(int(size * 0.0135), bold=False, font_family=font_fam, sample_text=artist)
        draw.line([(m_x, int(size * 0.905)), (size - m_x, int(size * 0.905))], fill=(255, 255, 255, 65), width=max(1, size // 1200))
        draw.text(
            (size // 2, int(size * 0.935)),
            f"℗ & © {year} {artist}  •  ALL RIGHTS RESERVED  •  {count} TRACK{'S' if count != 1 else ''}",
            font=f_foot,
            fill=(203, 213, 225, 210),
            anchor="mm",
        )
        return rgba.convert("RGB")

    # ── 2. 3D Vinyl LP Record Sleeve Promo Mockup (1920x1080) ──

    @classmethod
    def render_vinyl_3d_mockup(
        cls,
        front_cover: Image.Image,
        title: str = "",
        artist: str = "",
        size: Tuple[int, int] = (1920, 1080),
        accent_hex: str = "#38bdf8",
    ) -> Image.Image:
        """Renders a realistic 3D Vinyl LP jacket + sliding grooved record disc promo mockup."""
        w, h = int(size[0]), int(size[1])
        # Ambient dark blurred studio background
        bg = CoverArtGenerator._crop_zoom_pan(front_cover, w, h, zoom=1.15)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=max(24, min(w, h) // 22)))
        canvas = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (w, h), (9, 12, 20, 188)))

        sleeve_sz = int(h * 0.68)
        disc_r = int(sleeve_sz * 0.475)
        sleeve_x = int(w * 0.20)
        sleeve_y = (h - sleeve_sz) // 2
        disc_cx = sleeve_x + sleeve_sz + int(disc_r * 0.14)
        disc_cy = sleeve_y + sleeve_sz // 2

        # Soft ground shadow behind sleeve & vinyl
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.ellipse((disc_cx - disc_r + 12, disc_cy - disc_r + 18, disc_cx + disc_r + 12, disc_cy + disc_r + 18), fill=(0, 0, 0, 155))
        sd.rectangle((sleeve_x + 14, sleeve_y + 20, sleeve_x + sleeve_sz + 14, sleeve_y + sleeve_sz + 20), fill=(0, 0, 0, 180))
        sh = sh.filter(ImageFilter.GaussianBlur(radius=max(14, h // 42)))
        canvas = Image.alpha_composite(canvas, sh)

        # Grooved Black 12-inch Vinyl LP Disc
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.ellipse((disc_cx - disc_r, disc_cy - disc_r, disc_cx + disc_r, disc_cy + disc_r), fill=(14, 15, 19, 255), outline=(48, 52, 62, 255), width=2)
        for frac in np.linspace(0.38, 0.96, 26):
            rr = int(disc_r * float(frac))
            alpha = 36 if int(frac * 100) % 2 == 0 else 18
            draw.ellipse((disc_cx - rr, disc_cy - rr, disc_cx + rr, disc_cy + rr), outline=(185, 195, 210, alpha), width=1)
        # Subtle specular sheen wedge on vinyl
        sheen = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        shd = ImageDraw.Draw(sheen)
        shd.pieslice((disc_cx - disc_r, disc_cy - disc_r, disc_cx + disc_r, disc_cy + disc_r), start=310, end=345, fill=(255, 255, 255, 26))
        shd.pieslice((disc_cx - disc_r, disc_cy - disc_r, disc_cx + disc_r, disc_cy + disc_r), start=130, end=165, fill=(255, 255, 255, 22))
        sheen = sheen.filter(ImageFilter.GaussianBlur(radius=8))
        canvas = Image.alpha_composite(canvas, sheen)

        # Center Vinyl Label sampled from Front Cover
        lbl_r = int(disc_r * 0.34)
        lbl_art = front_cover.convert("RGB").resize((lbl_r * 2, lbl_r * 2), Image.Resampling.LANCZOS)
        lbl_mask = Image.new("L", (lbl_r * 2, lbl_r * 2), 0)
        ImageDraw.Draw(lbl_mask).ellipse((0, 0, lbl_r * 2 - 1, lbl_r * 2 - 1), fill=255)
        canvas.paste(lbl_art, (disc_cx - lbl_r, disc_cy - lbl_r), lbl_mask)
        draw = ImageDraw.Draw(canvas, "RGBA")
        hole_r = max(5, int(disc_r * 0.045))
        draw.ellipse((disc_cx - hole_r, disc_cy - hole_r, disc_cx + hole_r, disc_cy + hole_r), fill=(12, 14, 18, 255), outline=(220, 225, 235, 160), width=1)

        # Square Album Jacket + Spine Crease + Subtle Sheen
        jacket = front_cover.convert("RGB").resize((sleeve_sz, sleeve_sz), Image.Resampling.LANCZOS).convert("RGBA")
        jd = ImageDraw.Draw(jacket, "RGBA")
        # Left spine fold line
        jd.line([(int(sleeve_sz * 0.022), 0), (int(sleeve_sz * 0.022), sleeve_sz)], fill=(255, 255, 255, 42), width=2)
        jd.line([(int(sleeve_sz * 0.026), 0), (int(sleeve_sz * 0.026), sleeve_sz)], fill=(0, 0, 0, 70), width=2)
        jd.rectangle((0, 0, sleeve_sz - 1, sleeve_sz - 1), outline=(255, 255, 255, 45), width=2)
        canvas.alpha_composite(jacket, (sleeve_x, sleeve_y))

        # Promo Caption Footer
        acc_rgb = CoverArtGenerator._parse_hex_rgb(accent_hex, (56, 189, 248))
        draw = ImageDraw.Draw(canvas, "RGBA")
        clean_t = (title or "New Album").strip()[:48]
        clean_a = (artist or "SMG Studio").strip()[:40]
        f_tag = CoverArtGenerator.get_font(max(14, int(h * 0.022)), bold=True)
        f_meta = CoverArtGenerator.get_font(max(16, int(h * 0.028)), bold=True, sample_text=clean_t)
        draw.text((w // 2, int(h * 0.90)), "OUT NOW ON ALL STREAMING PLATFORMS", font=f_tag, fill=(*acc_rgb, 240), anchor="mm")
        draw.text((w // 2, int(h * 0.945)), f"{clean_t}  —  {clean_a}", font=f_meta, fill=(248, 250, 252, 245), anchor="mm")
        return canvas.convert("RGB")

    # ── 3. Multi-Platform Album Banner Set ──

    @classmethod
    def render_platform_banner(
        cls,
        front_cover: Image.Image,
        cfg: Dict,
        platform: str = "spotify_banner",
    ) -> Image.Image:
        """Renders Spotify Header (2660x1140), YouTube Banner (2560x1440), or 9:16 Story Card (1080x1920)."""
        dims = {
            "spotify_banner": (2660, 1140),
            "youtube_banner": (2560, 1440),
            "story_9x16": (1080, 1920),
        }
        w, h = dims.get(platform, (2660, 1140))
        bg = CoverArtGenerator._crop_zoom_pan(front_cover, w, h, zoom=1.18)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=max(26, min(w, h) // 20)))
        canvas = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (w, h), (8, 12, 22, 168)))
        draw = ImageDraw.Draw(canvas, "RGBA")

        title = str(cfg.get("title") or "New Album").strip()[:46]
        artist = str(cfg.get("artist") or "SMG Studio").strip()[:40]
        font_fam = str(cfg.get("font_family") or "Modern Sans (Segoe UI)")
        acc_rgb = CoverArtGenerator._parse_hex_rgb(str(cfg.get("artist_color") or "#38bdf8"), (56, 189, 248))

        if platform == "story_9x16":
            art_sz = int(w * 0.72)
            ax, ay = (w - art_sz) // 2, int(h * 0.16)
            art = front_cover.convert("RGB").resize((art_sz, art_sz), Image.Resampling.LANCZOS)
            canvas.paste(art, (ax, ay))
            draw.rectangle((ax - 3, ay - 3, ax + art_sz + 3, ay + art_sz + 3), outline=(*acc_rgb, 215), width=4)
            f_tag = CoverArtGenerator.get_font(34, bold=True)
            f_t = CoverArtGenerator.get_font(62, bold=True, font_family=font_fam, sample_text=title)
            f_a = CoverArtGenerator.get_font(40, bold=False, font_family=font_fam, sample_text=artist)
            draw.text((w // 2, ay + art_sz + 115), "NEW ALBUM OUT NOW", font=f_tag, fill=(*acc_rgb, 245), anchor="mm")
            draw.text((w // 2, ay + art_sz + 195), title, font=f_t, fill=(255, 255, 255, 255), anchor="mm")
            draw.text((w // 2, ay + art_sz + 265), artist.upper(), font=f_a, fill=(226, 232, 240, 235), anchor="mm")
        else:
            # Safe-zone centered layout for Spotify (2660x1140) & YouTube (2560x1440)
            art_sz = int(h * (0.58 if platform == "spotify_banner" else 0.34))
            ax = int(w * (0.14 if platform == "spotify_banner" else 0.24))
            ay = (h - art_sz) // 2
            art = front_cover.convert("RGB").resize((art_sz, art_sz), Image.Resampling.LANCZOS)
            canvas.paste(art, (ax, ay))
            draw.rectangle((ax - 3, ay - 3, ax + art_sz + 3, ay + art_sz + 3), outline=(*acc_rgb, 200), width=3)

            tx = ax + art_sz + int(w * 0.035)
            f_tag = CoverArtGenerator.get_font(int(art_sz * 0.07), bold=True)
            f_t = CoverArtGenerator.get_font(int(art_sz * 0.16), bold=True, font_family=font_fam, sample_text=title)
            f_a = CoverArtGenerator.get_font(int(art_sz * 0.095), bold=False, font_family=font_fam, sample_text=artist)
            draw.text((tx, ay + int(art_sz * 0.26)), "OFFICIAL ALBUM RELEASE", font=f_tag, fill=(*acc_rgb, 240), anchor="lm")
            draw.text((tx, ay + int(art_sz * 0.48)), title, font=f_t, fill=(255, 255, 255, 255), anchor="lm")
            draw.text((tx, ay + int(art_sz * 0.68)), artist.upper(), font=f_a, fill=(226, 232, 240, 235), anchor="lm")

        return canvas.convert("RGB")

    # ── 4. Complete 1-Click Album Art Kit + Batch Per-Track Single Covers ──

    @classmethod
    def export_complete_album_kit(
        cls,
        cfg: Dict,
        out_dir: str | Path,
        base_image: Optional[Image.Image] = None,
        tracks: Optional[List[Dict]] = None,
        generate_track_singles: bool = True,
        front_size: int = 3000,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, object]:
        """Exports complete coordinated Album Visual Package + optional per-track single covers."""
        title = str(cfg.get("title") or "Album").strip()
        artist = str(cfg.get("artist") or "SMG Studio").strip()
        kit_dir = Path(out_dir) / f"{cls._safe_name(title, 'Album')}_Album_Art_Kit"
        kit_dir.mkdir(parents=True, exist_ok=True)

        def _prog(p: int, msg: str):
            if callable(progress_callback):
                progress_callback(p, msg)

        _prog(10, "🎨 Rendering clean 3000×3000 Store Front Cover...")
        front_cfg = dict(cfg)
        front_cfg["aspect_ratio"] = "1:1"
        front_cfg["show_guides"] = False
        front_img, _ = CoverArtGenerator.compose_designed_cover(
            front_cfg, base_image=base_image, preview_size=(front_size, front_size)
        )
        front_path = cls.save_clean_rgb(front_img, kit_dir / "01_Front_Cover_Store_3000x3000.jpg", quality=96)

        _prog(28, "📜 Rendering matching Album Back Cover Tracklist...")
        back_img = cls.render_album_back_cover(front_cfg, tracks=tracks or [], base_image=base_image, size=front_size)
        back_path = cls.save_clean_rgb(back_img, kit_dir / "02_Back_Cover_Tracklist_3000x3000.jpg", quality=95)

        _prog(45, "💿 Rendering 3D Vinyl LP Sleeve Promo Mockup...")
        acc_hex = str(cfg.get("artist_color") or CoverArtGenerator.sample_accent_color(front_img))
        vinyl_img = cls.render_vinyl_3d_mockup(front_img, title=title, artist=artist, accent_hex=acc_hex)
        vinyl_path = cls.save_clean_rgb(vinyl_img, kit_dir / "03_3D_Vinyl_Promo_1920x1080.jpg", quality=94)

        _prog(60, "🖼️ Rendering Spotify, YouTube & TikTok 9:16 Banners...")
        sp_path = cls.save_clean_rgb(cls.render_platform_banner(front_img, front_cfg, "spotify_banner"), kit_dir / "04_Spotify_Header_2660x1140.jpg", quality=94)
        yt_path = cls.save_clean_rgb(cls.render_platform_banner(front_img, front_cfg, "youtube_banner"), kit_dir / "05_YouTube_Banner_2560x1440.jpg", quality=94)
        st_path = cls.save_clean_rgb(cls.render_platform_banner(front_img, front_cfg, "story_9x16"), kit_dir / "06_TikTok_Reels_Story_1080x1920.jpg", quality=94)

        single_paths: List[str] = []
        valid_tracks = [tr for tr in (tracks or []) if str(tr.get("title") or "").strip()]
        if generate_track_singles and valid_tracks:
            singles_dir = kit_dir / "Track_Single_Covers"
            singles_dir.mkdir(parents=True, exist_ok=True)
            total_t = len(valid_tracks)
            for idx, tr in enumerate(valid_tracks, 1):
                t_name = str(tr.get("title") or f"Track {idx}").strip()
                pct = 65 + int(32.0 * idx / max(1, total_t))
                _prog(min(97, pct), f"🎵 Rendering Single Cover {idx}/{total_t}: {t_name}...")
                s_cfg = dict(front_cfg)
                s_cfg["title"] = t_name
                s_cfg["artist_color"] = cls._shift_hex_hue(acc_hex, (idx - 1) * 0.08)
                s_img, _ = CoverArtGenerator.compose_designed_cover(
                    s_cfg, base_image=base_image, preview_size=(front_size, front_size)
                )
                s_out = singles_dir / f"{idx:02d}_{cls._safe_name(t_name, f'Track_{idx}')}.jpg"
                single_paths.append(cls.save_clean_rgb(s_img, s_out, quality=95))

        _prog(100, f"✅ Complete Album Art Kit exported ({6 + len(single_paths)} files)!")
        return {
            "kit_dir": str(kit_dir),
            "front_cover": front_path,
            "back_cover": back_path,
            "vinyl_mockup": vinyl_path,
            "spotify_banner": sp_path,
            "youtube_banner": yt_path,
            "story_card": st_path,
            "single_covers": single_paths,
            "total_files": 6 + len(single_paths),
        }

    # ── 5. 4-Concept Side-by-Side Contact Sheet Generator ──

    @classmethod
    def generate_4_concepts(
        cls,
        cfg: Dict,
        base_image: Optional[Image.Image] = None,
        thumb_size: Tuple[int, int] = (240, 240),
    ) -> List[Dict[str, object]]:
        """Generates 4 distinct album visual directions so the artist can click their favorite."""
        has_kh = any(0x1780 <= ord(c) <= 0x17FF for c in str(cfg.get("title", "") + cfg.get("artist", "")))
        variants = [
            {
                "label": "1. Editorial Modern",
                "overrides": {
                    "template": "Editorial Modern",
                    "color_grade": "Natural (None)",
                    "title_x": 0.50, "title_y": 0.78, "artist_x": 0.50, "artist_y": 0.88,
                    "scrim": 48.0, "vignette": 26.0, "grain": 10.0, "border_pct": 0.0,
                    "uppercase": False,
                },
            },
            {
                "label": "2. Bold Poster",
                "overrides": {
                    "template": "Bold Hip-Hop / Trap Poster",
                    "color_grade": "Cool Cyan Night",
                    "title_x": 0.50, "title_y": 0.16, "artist_x": 0.50, "artist_y": 0.88,
                    "scrim": 52.0, "vignette": 38.0, "grain": 24.0, "border_pct": 18.0,
                    "uppercase": True,
                },
            },
            {
                "label": "3. Vintage 70s Vinyl",
                "overrides": {
                    "template": "Vintage 70s Vinyl Sleeve",
                    "color_grade": "Warm Vintage",
                    "title_x": 0.50, "title_y": 0.17, "artist_x": 0.50, "artist_y": 0.88,
                    "scrim": 36.0, "vignette": 45.0, "grain": 32.0, "border_pct": 0.0,
                    "uppercase": False,
                },
            },
            {
                "label": "4. Angkor Gold" if has_kh else "4. Gallery Frame",
                "overrides": (
                    {
                        "template": "Khmer Angkor Gold Heritage",
                        "color_grade": "Gold Duotone",
                        "font_family": "Khmer OS Battambang",
                        "title_x": 0.50, "title_y": 0.76, "artist_x": 0.50, "artist_y": 0.87,
                        "scrim": 45.0, "vignette": 32.0, "grain": 12.0, "border_pct": 0.0,
                    }
                    if has_kh else
                    {
                        "template": "Minimalist Gallery Frame",
                        "color_grade": "Noir B&W",
                        "title_x": 0.50, "title_y": 0.85, "artist_x": 0.50, "artist_y": 0.92,
                        "scrim": 10.0, "vignette": 18.0, "grain": 14.0, "border_pct": 0.0,
                        "uppercase": True,
                    }
                ),
            },
        ]
        results: List[Dict[str, object]] = []
        for var in variants:
            v_cfg = dict(cfg)
            v_cfg.update(var["overrides"])
            v_cfg["aspect_ratio"] = "1:1"
            v_cfg["show_guides"] = False
            img, _ = CoverArtGenerator.compose_designed_cover(v_cfg, base_image=base_image, preview_size=thumb_size)
            results.append({"label": var["label"], "overrides": var["overrides"], "image": img})
        return results

    # ── 6. Reusable Artist Brand Presets (Persisted in config_manager) ──

    @staticmethod
    def load_brand_presets() -> Dict[str, Dict]:
        raw = config_manager.get("cover_brand_presets", {})
        return dict(raw) if isinstance(raw, dict) else {}

    @classmethod
    def save_brand_preset(cls, name: str, cfg: Dict) -> Dict[str, Dict]:
        clean = str(name or "").strip()[:40]
        if not clean:
            return cls.load_brand_presets()
        presets = cls.load_brand_presets()
        presets[clean] = {k: cfg[k] for k in BRAND_PRESET_KEYS if k in cfg}
        config_manager.set("cover_brand_presets", presets)
        return presets

    @classmethod
    def delete_brand_preset(cls, name: str) -> Dict[str, Dict]:
        presets = cls.load_brand_presets()
        if name in presets:
            del presets[name]
            config_manager.set("cover_brand_presets", presets)
        return presets
