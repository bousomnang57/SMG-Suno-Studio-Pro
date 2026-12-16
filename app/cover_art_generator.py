"""
AI Album Cover & YouTube Thumbnail Generator Engine.
Provides dual-engine generation:
1. High-Resolution Studio Graphic Compositor (Pillow pure-Python)
2. AI Visual Prompt Builder (Imagen 3 / Gemini tailored prompts)
Supports 1:1 Square (Spotify/Suno) and 16:9 Landscape (YouTube MV),
typography overlays, and record label studio badges.
"""

import base64
import io
import math
import random
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from app.config import get_asset_path

GEMINI_IMAGE_MODELS: Tuple[str, ...] = (
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3-pro-image-preview",
    "gemini-3.1-flash-lite-image",
)

COVER_LAYOUT_MODES: Tuple[str, ...] = (
    "Clean Art Only (No Text)",
    "Classic Centered",
    "Editorial Modern",
)

DESIGNER_TEMPLATES: Tuple[str, ...] = (
    "Editorial Modern",
    "Classic Centered",
    "Minimalist Gallery Frame",
    "Bold Hip-Hop / Trap Poster",
    "Vintage 70s Vinyl Sleeve",
    "Cinematic Film Still",
    "Khmer Angkor Gold Heritage",
    "Clean Art Only (No Text)",
)

DESIGNER_FONTS: Dict[str, Tuple[str, str]] = {
    "Modern Sans (Segoe UI)": ("C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/segoeui.ttf"),
    "Classic Serif (Georgia)": ("C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/georgia.ttf"),
    "Bold Poster (Impact)": ("C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/impact.ttf"),
    "Clean Studio (Arial)": ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"),
    "Monospace Tech (Consolas)": ("C:/Windows/Fonts/consolab.ttf", "C:/Windows/Fonts/consola.ttf"),
    "Khmer OS Battambang": ("__ASSETS__/KhmerOSBattambang-Bold.ttf", "__ASSETS__/KhmerOSBattambang-Regular.ttf"),
    "Khmer OS Content": ("__ASSETS__/KhmerOSContent-Bold.ttf", "__ASSETS__/KhmerOSContent-Regular.ttf"),
    "Khmer OS Siemreap": ("__ASSETS__/KhmerOSsiemreap.ttf", "__ASSETS__/KhmerOSsiemreap.ttf"),
    "Noto Sans Khmer": ("__ASSETS__/NotoSansKhmer-Bold.ttf", "__ASSETS__/NotoSansKhmer-Regular.ttf"),
}

COLOR_GRADE_MODES: Tuple[str, ...] = (
    "Natural (None)",
    "Warm Vintage",
    "Cool Cyan Night",
    "Gold Duotone",
    "Noir B&W",
)

STYLE_PRESETS: Dict[str, Dict] = {
    "cyberpunk_neon": {
        "name": "🌌 Cyberpunk Neon City",
        "bg_top": (15, 10, 35),
        "bg_bottom": (35, 10, 70),
        "accent_1": (0, 240, 255),    # Cyan neon
        "accent_2": (255, 0, 128),    # Magenta neon
        "style_desc": "Futuristic cyberpunk skyline, holographic violet and neon cyan glow, glowing grid horizon, cinematic lighting, 8k render."
    },
    "cinematic_anime": {
        "name": "🌸 Cinematic Anime Twilight",
        "bg_top": (25, 20, 60),
        "bg_bottom": (230, 110, 130),
        "accent_1": (255, 220, 180),  # Soft golden aura
        "accent_2": (255, 160, 200),  # Sakura pink
        "style_desc": "Makoto Shinkai / Studio Ghibli style anime twilight sky, cumulus clouds illuminated by golden sunset, stars twinkling, emotional nostalgia."
    },
    "vintage_vinyl_70s": {
        "name": "📻 Vintage 70s Analog Vinyl",
        "bg_top": (30, 25, 22),
        "bg_bottom": (80, 50, 30),
        "accent_1": (245, 166, 35),   # Warm amber
        "accent_2": (210, 90, 40),    # Burnt orange
        "style_desc": "Vintage 1970s vinyl album cover, analog tape warmth, circular vinyl grooves, retro warm color bands, subtle grain."
    },
    "khmer_angkor_heritage": {
        "name": "🏛️ Angkor Golden Hour Heritage",
        "bg_top": (20, 15, 30),
        "bg_bottom": (75, 45, 20),
        "accent_1": (245, 195, 65),   # Imperial Gold
        "accent_2": (200, 120, 50),   # Terracotta bronze
        "style_desc": "Majestic silhouette of ancient Khmer Angkor temple spires against a blazing golden-hour sunrise, sacred lotus pond reflections, mystical epic atmosphere."
    },
    "lofi_chill_sunset": {
        "name": "☕ Lo-Fi Chill Pastel Sunset",
        "bg_top": (35, 30, 65),
        "bg_bottom": (160, 90, 140),
        "accent_1": (255, 200, 150),  # Peach pastel
        "accent_2": (140, 220, 240),  # Soft sky blue
        "style_desc": "Lo-fi hip hop chill beats album cover, cozy bedroom window, rain droplets, dreamy pastel dusk gradient, mellow nostalgia."
    },
    "dark_melancholic_3d": {
        "name": "🖤 Dark Melancholic 3D Studio",
        "bg_top": (10, 12, 18),
        "bg_bottom": (24, 28, 42),
        "accent_1": (139, 92, 246),   # Electric violet
        "accent_2": (100, 116, 139),  # Chrome slate
        "style_desc": "Moody cinematic 3D abstract sculpture, liquid chrome metals, dark studio lighting, subtle violet rim light, album art of the year."
    }
}


class CoverArtGenerator:
    """
    Studio Graphic Compositor for high-resolution album covers & YouTube thumbnails.
    """

    @classmethod
    def get_font(
        cls,
        size: int,
        bold: bool = True,
        font_family: str = "",
        sample_text: str = "",
    ) -> ImageFont.ImageFont:
        """Load selected English or bundled Khmer font with graceful fallback."""
        fonts_dir = get_asset_path("fonts")
        has_khmer = any(0x1780 <= ord(c) <= 0x17FF for c in str(sample_text or ""))
        candidates: List[Path] = []

        if font_family and font_family in DESIGNER_FONTS:
            b_path, r_path = DESIGNER_FONTS[font_family]
            raw = b_path if bold else r_path
            if raw.startswith("__ASSETS__/"):
                candidates.append(fonts_dir / raw.replace("__ASSETS__/", ""))
            else:
                candidates.append(Path(raw))

        if has_khmer:
            candidates.extend([
                fonts_dir / ("KhmerOSBattambang-Bold.ttf" if bold else "KhmerOSBattambang-Regular.ttf"),
                fonts_dir / ("NotoSansKhmer-Bold.ttf" if bold else "NotoSansKhmer-Regular.ttf"),
                fonts_dir / ("KhmerOSContent-Bold.ttf" if bold else "KhmerOSContent-Regular.ttf"),
            ])

        candidates.extend([
            Path("C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
            Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
            Path("C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf"),
            fonts_dir / ("NotoSansKhmer-Bold.ttf" if bold else "NotoSansKhmer-Regular.ttf"),
        ])

        sz = max(10, int(size))
        for fp in candidates:
            if fp.exists():
                try:
                    return ImageFont.truetype(str(fp), sz)
                except Exception:
                    continue
        return ImageFont.load_default()

    @classmethod
    def generate_cover_art(
        cls,
        title: str,
        artist: str = "Lyric AI Writer",
        style_key: str = "cyberpunk_neon",
        aspect_ratio: str = "1:1", # "1:1" or "16:9"
        subtitle: str = "ORIGINAL SOUNDTRACK",
        badge: str = "STEREO · 96kHz / 24-bit",
        store_safe: bool = True,
    ) -> Image.Image:
        """
        Synthesizes a full studio-grade album cover or YouTube thumbnail using PIL.
        """
        style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["cyberpunk_neon"])

        # Determine canvas dimensions
        if aspect_ratio == "16:9":
            width, height = 1920, 1080
        else: # 1:1 Square
            width, height = 1200, 1200

        # Layer 1: High-res background gradient
        img = Image.new("RGB", (width, height))
        draw = ImageDraw.Draw(img)

        c_top = style["bg_top"]
        c_bot = style["bg_bottom"]

        for y in range(height):
            ratio = y / float(height)
            r = int(c_top[0] * (1.0 - ratio) + c_bot[0] * ratio)
            g = int(c_top[1] * (1.0 - ratio) + c_bot[1] * ratio)
            b = int(c_top[2] * (1.0 - ratio) + c_bot[2] * ratio)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # Layer 2: Atmospheric Art & Geometry based on style
        acc1 = style["accent_1"]
        acc2 = style["accent_2"]

        # Central glowing ambient orb / horizon
        orb_img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        orb_draw = ImageDraw.Draw(orb_img)

        cx, cy = width // 2, int(height * 0.45)
        max_r = int(min(width, height) * 0.40)

        # Concentric rings / vinyl grooves or neon glow
        if style_key == "vintage_vinyl_70s":
            # Vinyl record grooves
            for r in range(max_r, 40, -18):
                alpha = int(45 + 30 * math.sin(r * 0.1))
                orb_draw.ellipse(
                    [(cx - r, cy - r), (cx + r, cy + r)],
                    outline=(acc1[0], acc1[1], acc1[2], alpha),
                    width=2
                )
            # Center spindle label
            label_r = 70
            orb_draw.ellipse([(cx - label_r, cy - label_r), (cx + label_r, cy + label_r)], fill=(acc2[0], acc2[1], acc2[2], 220))
            orb_draw.ellipse([(cx - 15, cy - 15), (cx + 15, cy + 15)], fill=(20, 15, 10, 255))
        else:
            # Celestial / Neon Glowing Sphere
            for r in range(max_r, 0, -12):
                alpha = int(120 * (1.0 - (r / max_r) ** 1.8))
                col = acc1 if (r % 24 == 0) else acc2
                orb_draw.ellipse(
                    [(cx - r, cy - r), (cx + r, cy + r)],
                    fill=(col[0], col[1], col[2], alpha)
                )

        # Perspective Grid Horizon for Cyberpunk / Neon
        if "neon" in style_key or "dark" in style_key:
            horizon_y = int(height * 0.65)
            # Radiating grid lines to vanish point (cx, horizon_y)
            for x in range(0, width + 100, 120):
                orb_draw.line([(cx, horizon_y), (x, height)], fill=(acc1[0], acc1[1], acc1[2], 65), width=2)
            # Horizontal lines
            for i in range(1, 10):
                gy = horizon_y + int((height - horizon_y) * (i / 10.0) ** 1.8)
                orb_draw.line([(0, gy), (width, gy)], fill=(acc2[0], acc2[1], acc2[2], 75), width=2)

        # Star / particle field
        random.seed(abs(hash(title)) % 10000)
        for _ in range(120):
            sx = random.randint(0, width)
            sy = random.randint(0, int(height * 0.7))
            s_rad = random.randint(1, 3)
            s_alpha = random.randint(80, 240)
            orb_draw.ellipse([(sx - s_rad, sy - s_rad), (sx + s_rad, sy + s_rad)], fill=(255, 255, 255, s_alpha))

        # Composite artwork layers
        img = Image.alpha_composite(img.convert("RGBA"), orb_img).convert("RGB")

        # Layer 3: Subtle Vignette / Edge Shading
        vignette = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        v_draw = ImageDraw.Draw(vignette)
        margin = int(min(width, height) * 0.12)
        v_draw.rectangle([(0, 0), (width, height)], outline=(0, 0, 0, 160), width=margin)
        vignette = vignette.filter(ImageFilter.GaussianBlur(margin // 2))
        img = Image.alpha_composite(img.convert("RGBA"), vignette).convert("RGB")

        # Layer 4: Store-Safe Typography (zero promo badges/dashes that trigger TuneCore unfinalization)
        draw_text = ImageDraw.Draw(img)
        clean_title = (title or "Untitled Release").strip()
        clean_artist = (artist or "").strip()

        if subtitle and not store_safe:
            f_sub = cls.get_font(26, bold=True, sample_text=subtitle)
            draw_text.text((width // 2, int(height * 0.72)), subtitle.upper(), fill=(200, 210, 230), font=f_sub, anchor="mm")

        title_font_size = 72 if len(clean_title) <= 18 else (54 if len(clean_title) <= 28 else 42)
        f_title = cls.get_font(title_font_size, bold=True, sample_text=clean_title)
        max_tw = int(width * 0.86)
        while clean_title and title_font_size > 18 and draw_text.textlength(clean_title, font=f_title) > max_tw:
            title_font_size = int(title_font_size * 0.90)
            f_title = cls.get_font(title_font_size, bold=True, sample_text=clean_title)
        ty = int(height * 0.80)

        for dx, dy in [(-3, -3), (3, 3), (-3, 3), (3, -3), (0, 4)]:
            draw_text.text((width // 2 + dx, ty + dy), clean_title, fill=(10, 10, 20), font=f_title, anchor="mm")
        draw_text.text((width // 2, ty), clean_title, fill=(255, 255, 255), font=f_title, anchor="mm")

        if clean_artist:
            a_pt = 32
            f_artist = cls.get_font(a_pt, bold=False, sample_text=clean_artist)
            while a_pt > 16 and draw_text.textlength(clean_artist, font=f_artist) > max_tw:
                a_pt = int(a_pt * 0.90)
                f_artist = cls.get_font(a_pt, bold=False, sample_text=clean_artist)
            ay = int(height * 0.88)
            draw_text.text((width // 2, ay), clean_artist, fill=(acc1[0], acc1[1], acc1[2]), font=f_artist, anchor="mm")

        if not store_safe:
            f_badge = cls.get_font(20, bold=True)
            draw_text.text((60, height - 50), badge, fill=(160, 175, 195), font=f_badge, anchor="lm")
            draw_text.text((width - 60, height - 50), "SMG SUNO MASTER", fill=(acc1[0], acc1[1], acc1[2]), font=f_badge, anchor="rm")
            f_corner = cls.get_font(18, bold=True)
            draw_text.text((60, 45), f"OFFICIAL {aspect_ratio} RELEASE", fill=(140, 150, 170), font=f_corner, anchor="lm")

        return img

    @classmethod
    def craft_ai_prompt(cls, title: str, style_key: str, lyrics: str = "", genre: str = "Pop") -> str:
        """
        Creates an evocative, studio-grade Imagen 3 / Gemini image generation prompt.
        """
        style_desc = STYLE_PRESETS.get(style_key, STYLE_PRESETS["cyberpunk_neon"])["style_desc"]

        # Extract mood keywords from lyrics if present
        mood_snippet = ""
        if lyrics:
            clean_lines = [l.strip() for l in lyrics.split("\n") if l.strip() and not l.startswith("[")]
            if clean_lines:
                mood_snippet = f"Themes: '{clean_lines[0]}', '{clean_lines[-1]}'. "

        prompt = (
            f"Square 1:1 album cover art for the {genre} song '{title}'. {mood_snippet}"
            f"Visual style: {style_desc} "
            f"Cinematic 35mm editorial album photography / studio illustration with a clear iconic focal subject "
            f"centered inside the safe 80% inner frame so square cards and circular crops look balanced. "
            f"CRITICAL RULES: pure artwork only, NO text, NO words, NO letters, NO typography, NO borders, NO watermarks, NO explicit badges."
        )
        return prompt

    @classmethod
    def analyze_album_music_dna(
        cls,
        tracks: List[Dict[str, object]],
        release_title: str = "",
        artist: str = "",
        genre: str = "Pop",
    ) -> Dict[str, object]:
        """
        Inspects all audio files and lyric themes across an entire release (1..30 tracks) to compute
        an album-wide Audio-DNA profile: average BPM, brightness/warmth balance, per-track radial ring metrics,
        best matching visual preset, custom audio-modulated palette, and lyric mood motifs.
        """
        track_dna: List[Dict[str, object]] = []
        all_text_chunks: List[str] = [str(release_title or ""), str(genre or "")]
        bpms: List[float] = []
        energies: List[float] = []
        brightnesses: List[float] = []
        minor_votes = 0

        try:
            from app.audio_mastering_engine import AudioMasteringEngine
        except Exception:
            AudioMasteringEngine = None

        for idx, tr in enumerate((tracks or [])[:30], 1):
            t_title = str(tr.get("title", "")).strip() or f"Track {idx}"
            lyr = str(tr.get("lyrics", "") or "").strip()
            all_text_chunks.append(t_title)
            if lyr:
                clean_lines = [ln.strip() for ln in lyr.splitlines() if ln.strip() and not ln.strip().startswith("[")]
                all_text_chunks.extend(clean_lines[:8])

            ap = str(tr.get("audio_path", "") or tr.get("master_path", "") or tr.get("path", "")).strip()
            energy_val = 0.55
            bright_val = 0.50
            dur_sec = 180.0
            bpm_val = 120
            key_str = "C Major"

            if ap and Path(ap).exists() and AudioMasteringEngine is not None:
                try:
                    data, sr = AudioMasteringEngine.load_audio(ap)
                    if sr > 0 and len(data) > 1024:
                        dur_sec = len(data) / float(sr)
                        mono = np.mean(data[:, :2], axis=1) if data.ndim == 2 else data.reshape(-1)
                        # Sample evenly up to 12 seconds for fast album-wide scan
                        step = max(1, len(mono) // min(len(mono), sr * 12))
                        samp = mono[::step]
                        rms = float(np.sqrt(np.mean(samp ** 2))) + 1e-8
                        energy_val = float(np.clip(rms * 2.8, 0.18, 1.0))

                        mag = np.abs(np.fft.rfft(samp[:min(len(samp), 65536)])) + 1e-8
                        freqs = np.fft.rfftfreq(len(samp[:min(len(samp), 65536)]), 1.0 / max(8000, sr / step))
                        low_e = float(np.mean(mag[(freqs >= 60.0) & (freqs <= 400.0)])) if np.any((freqs >= 60.0) & (freqs <= 400.0)) else 1.0
                        hi_e = float(np.mean(mag[(freqs >= 2200.0) & (freqs <= 12000.0)])) if np.any((freqs >= 2200.0) & (freqs <= 12000.0)) else 0.5
                        bright_val = float(np.clip((hi_e / max(1e-6, low_e)) * 1.4, 0.12, 1.0))

                        bpm_val, key_str = AudioMasteringEngine.estimate_bpm_and_key(data[:min(len(data), sr * 25)], sr)
                        if str(key_str).endswith("m"):
                            minor_votes += 1
                except Exception:
                    pass

            bpms.append(float(bpm_val))
            energies.append(energy_val)
            brightnesses.append(bright_val)
            mm = int(dur_sec // 60)
            ss = int(round(dur_sec % 60))
            track_dna.append({
                "index": idx,
                "title": t_title,
                "energy": round(energy_val, 3),
                "brightness": round(bright_val, 3),
                "bpm": int(bpm_val),
                "key": key_str,
                "duration_sec": round(dur_sec, 1),
                "duration_str": f"{mm}:{ss:02d}",
            })

        corpus = " ".join(all_text_chunks).lower()
        avg_bpm = round(sum(bpms) / max(1, len(bpms)), 1) if bpms else 120.0
        avg_energy = sum(energies) / max(1, len(energies)) if energies else 0.55
        avg_bright = sum(brightnesses) / max(1, len(brightnesses)) if brightnesses else 0.50
        mostly_minor = minor_votes > (max(1, len(track_dna)) / 2.0)

        # Match best style from combined audio DNA + album lyrics
        kw_map = {
            "khmer_angkor_heritage": ("khmer", "angkor", "lotus", "gold", "temple", "heritage", "មាស", "ខ្មែរ", "អង្គរ"),
            "vintage_vinyl_70s": ("vinyl", "retro", "70s", "soul", "analog", "jazz", "acoustic", "cassette"),
            "lofi_chill_sunset": ("lofi", "lo-fi", "chill", "coffee", "rain", "sunset", "window", "study"),
            "cinematic_anime": ("sky", "clouds", "sakura", "twilight", "dreams", "stars", "horizon", "wings"),
            "dark_melancholic_3d": ("shadow", "tears", "chrome", "void", "broken", "melancholy", "dark", "cold"),
            "cyberpunk_neon": ("neon", "cyber", "midnight", "city", "synth", "electric", "laser", "future", "pulse"),
        }
        best_style = None
        best_hits = 0
        for sk, words in kw_map.items():
            hits = sum(1 for w in words if w in corpus)
            if hits > best_hits:
                best_hits = hits
                best_style = sk

        if not best_style:
            g_low = str(genre or "").lower()
            if any(k in g_low for k in ("world", "folk", "khmer")):
                best_style = "khmer_angkor_heritage"
            elif any(k in g_low for k in ("lo-fi", "lofi", "r&b", "jazz")):
                best_style = "lofi_chill_sunset" if avg_bpm < 102 else "vintage_vinyl_70s"
            elif avg_bpm >= 122 and avg_bright >= 0.45:
                best_style = "cyberpunk_neon"
            elif mostly_minor or avg_energy < 0.45:
                best_style = "dark_melancholic_3d"
            elif avg_bpm < 100:
                best_style = "cinematic_anime"
            else:
                best_style = "vintage_vinyl_70s"

        base_preset = STYLE_PRESETS.get(best_style, STYLE_PRESETS["cyberpunk_neon"])

        def _shift_rgb(rgb: Tuple[int, int, int], dr: float, dg: float, db: float) -> Tuple[int, int, int]:
            return (
                int(max(6, min(252, rgb[0] + dr))),
                int(max(6, min(252, rgb[1] + dg))),
                int(max(6, min(252, rgb[2] + db))),
            )

        # Modulate palette subtly with album brightness vs warmth
        warm_bias = (0.5 - avg_bright) * 34.0
        ener_boost = (avg_energy - 0.5) * 28.0
        palette = {
            "bg_top": _shift_rgb(base_preset["bg_top"], warm_bias * 0.4, 0.0, -warm_bias * 0.4),
            "bg_bottom": _shift_rgb(base_preset["bg_bottom"], warm_bias * 0.7, ener_boost * 0.3, -warm_bias * 0.5),
            "accent_1": _shift_rgb(base_preset["accent_1"], warm_bias * 0.5 + ener_boost, ener_boost * 0.6, -warm_bias * 0.6),
            "accent_2": _shift_rgb(base_preset["accent_2"], ener_boost * 0.5, -warm_bias * 0.3, -warm_bias * 0.4 + ener_boost),
        }

        raw_words = re.findall(r"[a-zA-Z]{4,}", " ".join(all_text_chunks))
        stop = {"with", "that", "this", "from", "your", "into", "when", "they", "what", "will", "just", "have", "like", "track", "song", "feat"}
        freq_map: Dict[str, int] = {}
        for rw in raw_words:
            lw = rw.lower()
            if lw in stop:
                continue
            freq_map[lw] = freq_map.get(lw, 0) + 1
        top_themes = [w for w, _ in sorted(freq_map.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]

        return {
            "track_count": len(track_dna),
            "avg_bpm": avg_bpm,
            "avg_energy": round(avg_energy, 3),
            "avg_brightness": round(avg_bright, 3),
            "mostly_minor": mostly_minor,
            "recommended_style_key": best_style,
            "palette": palette,
            "themes": top_themes,
            "tracks": track_dna,
            "summary": (
                f"{len(track_dna)} track(s) • {avg_bpm:.0f} BPM avg • "
                f"{'Moody/Minor' if mostly_minor else 'Uplifting/Major'} • Style: {base_preset['name']}"
            ),
        }

    @classmethod
    def craft_album_ai_prompt(
        cls,
        tracks: List[Dict[str, object]],
        release_title: str,
        artist: str = "",
        style_key: str = "cyberpunk_neon",
        genre: str = "Pop",
        audio_dna: Optional[Dict[str, object]] = None,
    ) -> str:
        """Creates a unified Imagen/Gemini album-cover prompt fusing every track's sound and lyric imagery."""
        dna = audio_dna or cls.analyze_album_music_dna(tracks, release_title=release_title, artist=artist, genre=genre)
        eff_style = style_key or str(dna.get("recommended_style_key") or "cyberpunk_neon")
        style_desc = STYLE_PRESETS.get(eff_style, STYLE_PRESETS["cyberpunk_neon"])["style_desc"]
        titles_list = [str(t.get("title", "")).strip() for t in (dna.get("tracks") or [])[:8] if t.get("title")]
        themes = list(dna.get("themes") or [])
        mood_str = "melancholic, deep, nocturnal" if dna.get("mostly_minor") else "euphoric, radiant, uplifting"

        return (
            f"Square 1:1 commercial album cover illustration for '{release_title}' ({genre}, ~{int(round(float(dna.get('avg_bpm', 120))))} BPM, {mood_str}). "
            f"Inspired cohesively by all album tracks: {', '.join(titles_list) if titles_list else release_title}. "
            f"Visual motifs: {', '.join(themes[:6]) if themes else 'atmospheric light and horizon'}. "
            f"Aesthetic: {style_desc} "
            f"Cinematic editorial composition with focal subject anchored inside the safe 80% center zone for Spotify/TuneCore/Suno displays. "
            f"CRITICAL RULES: pure iconic artwork only, NO text, NO words, NO tracklist, NO watermarks, NO store logos, NO typography, NO frames."
        )

    @classmethod
    def generate_ai_image_with_info(
        cls,
        prompt: str,
        aspect_ratio: str = "1:1",
        timeout_ms: int = 45000,
    ) -> Tuple[Optional[Image.Image], str]:
        """
        Generates AI cover art via configured API keys:
        1. Google Gemini Native Image models (gemini-2.5-flash-image, gemini-3.1-flash-image-preview, gemini-3-pro-image-preview)
        2. Optional OpenAI Images API (OPENAI_API_KEY / openai_api_key) -> gpt-image-1
        3. Optional Hugging Face Inference API (HF_TOKEN / huggingface_api_key) -> FLUX.1-schnell
        Returns (PIL.Image | None, concise_status_or_error_message).
        """
        eff_ratio = aspect_ratio if aspect_ratio in ("1:1", "16:9", "9:16", "4:3", "3:4") else "1:1"
        gemini_err = ""
        has_gemini_key = False
        try:
            from app.config import config_manager
            keys = [
                k for k in config_manager.get_api_keys()
                if k and not any(d in k.lower() for d in ("demo", "sample", "xyz123"))
            ]
            has_gemini_key = bool(keys)
            if keys:
                from google import genai
                from google.genai import types

                for api_key in keys:
                    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_ms))
                    for model_name in GEMINI_IMAGE_MODELS:
                        try:
                            resp = client.models.generate_content(
                                model=model_name,
                                contents=prompt,
                                config=types.GenerateContentConfig(
                                    response_modalities=["IMAGE"],
                                    image_config=types.ImageConfig(aspect_ratio=eff_ratio),
                                ),
                            )
                            candidates = getattr(resp, "candidates", None) or []
                            for cand in candidates:
                                content = getattr(cand, "content", None)
                                for part in (getattr(content, "parts", None) or []):
                                    inl = getattr(part, "inline_data", None)
                                    raw = getattr(inl, "data", None) if inl is not None else None
                                    if raw:
                                        raw_bytes = base64.b64decode(raw) if isinstance(raw, str) else bytes(raw)
                                        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
                                        return img, f"AI Art ({model_name})"
                        except Exception as exc:
                            gemini_err = str(exc)
                            continue
        except Exception as exc:
            gemini_err = str(exc)

        # Optional OpenAI / Hugging Face key fallback if configured in environment or config.json
        try:
            import json
            import os
            import urllib.request
            from app.config import config_manager

            cfg = getattr(config_manager, "config", {}) if hasattr(config_manager, "config") else {}
            oai_keys = config_manager.get_openai_api_keys() if hasattr(config_manager, "get_openai_api_keys") else []
            openai_key = (oai_keys[0] if oai_keys else str(cfg.get("openai_api_key") or os.environ.get("OPENAI_API_KEY") or "").strip())
            oai_base = config_manager.get_openai_base_url() if hasattr(config_manager, "get_openai_base_url") else "https://api.openai.com/v1"
            hf_key = str(cfg.get("huggingface_api_key") or os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACEHUB_API_TOKEN") or "").strip()

            if openai_key and ("api.openai.com" in oai_base.lower() or "openai" in oai_base.lower()):
                try:
                    sz = "1536x1024" if eff_ratio == "16:9" else "1024x1024"
                    body = json.dumps({"model": "gpt-image-1", "prompt": prompt[:3800], "size": sz, "n": 1}).encode("utf-8")
                    req = urllib.request.Request(
                        f"{oai_base}/images/generations",
                        data=body,
                        headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=max(20, int(timeout_ms / 1000))) as r:
                        payload = json.loads(r.read().decode("utf-8", errors="ignore"))
                    d0 = (payload.get("data") or [{}])[0]
                    if d0.get("b64_json"):
                        img = Image.open(io.BytesIO(base64.b64decode(d0["b64_json"]))).convert("RGB")
                        return img, "AI Art (OpenAI gpt-image-1)"
                    if d0.get("url"):
                        with urllib.request.urlopen(d0["url"], timeout=20) as ir:
                            img = Image.open(io.BytesIO(ir.read())).convert("RGB")
                            return img, "AI Art (OpenAI gpt-image-1)"
                except Exception as oai_img_err:
                    if not gemini_err:
                        gemini_err = str(oai_img_err)

            if hf_key:
                w, h = (1024, 576) if eff_ratio == "16:9" else (1024, 1024)
                body = json.dumps({"inputs": prompt[:1000], "parameters": {"width": w, "height": h}}).encode("utf-8")
                req = urllib.request.Request(
                    "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                    data=body,
                    headers={"Authorization": f"Bearer {hf_key}", "Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=max(20, int(timeout_ms / 1000))) as r:
                    img = Image.open(io.BytesIO(r.read())).convert("RGB")
                    return img, "AI Art (HF FLUX.1-schnell)"
        except Exception as alt_exc:
            if not gemini_err:
                gemini_err = str(alt_exc)

        if "429" in gemini_err or "RESOURCE_EXHAUSTED" in gemini_err:
            return None, "Gemini Image quota=0 on Free Tier (enable AI Studio Billing or set HF_TOKEN/OPENAI_API_KEY)"
        if not has_gemini_key:
            return None, "No Gemini/OpenAI/HF image API key configured"
        short_err = re.sub(r"\s+", " ", gemini_err or "Unavailable").strip()[:115]
        return None, f"Gemini AI Image unavailable ({short_err})"

    @classmethod
    def generate_ai_image_pil(
        cls,
        prompt: str,
        timeout_ms: int = 45000,
        aspect_ratio: str = "1:1",
    ) -> Optional[Image.Image]:
        """
        Attempts Gemini / Imagen AI cover generation using configured API keys.
        Returns a PIL RGB Image on success or None cleanly offline / without keys.
        """
        img, _info = cls.generate_ai_image_with_info(prompt, aspect_ratio=aspect_ratio, timeout_ms=timeout_ms)
        return img

    # ── Interactive Album Cover Art Designer Compositor ──

    @staticmethod
    def _parse_hex_rgb(color_hex: str, fallback: Tuple[int, int, int] = (255, 255, 255)) -> Tuple[int, int, int]:
        s = str(color_hex or "").strip().lstrip("#")
        if len(s) == 6:
            try:
                return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
            except Exception:
                pass
        return fallback

    @classmethod
    def sample_accent_color(cls, img: Image.Image) -> str:
        """Samples a vibrant, high-contrast accent hex color from a cover image."""
        small = img.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
        arr = np.asarray(small, dtype=np.float32).reshape(-1, 3)
        mx = np.max(arr, axis=1)
        mn = np.min(arr, axis=1)
        sat = (mx - mn) / np.maximum(1.0, mx)
        lum = 0.299 * arr[:, 0] + 0.587 * arr[:, 1] + 0.114 * arr[:, 2]
        score = sat * np.clip(lum / 180.0, 0.2, 1.2)
        best = arr[int(np.argmax(score))]
        # Lift luminance cleanly so text stays legible against dark scrims
        b_lum = 0.299 * best[0] + 0.587 * best[1] + 0.114 * best[2]
        if b_lum < 155.0:
            boost = min(2.2, 175.0 / max(20.0, b_lum))
            best = np.clip(best * boost, 0, 255)
        return f"#{int(best[0]):02x}{int(best[1]):02x}{int(best[2]):02x}"

    @staticmethod
    def _crop_zoom_pan(img: Image.Image, target_w: int, target_h: int, zoom: float = 1.0, pan_x: float = 0.0, pan_y: float = 0.0) -> Image.Image:
        src = img.convert("RGB")
        z = max(1.0, min(2.5, float(zoom)))
        base_scale = max(target_w / max(1, src.width), target_h / max(1, src.height)) * z
        nw = max(target_w, int(math.ceil(src.width * base_scale)))
        nh = max(target_h, int(math.ceil(src.height * base_scale)))
        resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
        max_ox = max(0, nw - target_w)
        max_oy = max(0, nh - target_h)
        px = max(-1.0, min(1.0, float(pan_x)))
        py = max(-1.0, min(1.0, float(pan_y)))
        ox = int(round((max_ox * 0.5) * (1.0 + px)))
        oy = int(round((max_oy * 0.5) * (1.0 + py)))
        return resized.crop((ox, oy, ox + target_w, oy + target_h))

    @staticmethod
    def _draw_spaced_text(
        draw: ImageDraw.ImageDraw,
        cx: int,
        cy: int,
        text: str,
        font: ImageFont.ImageFont,
        fill: Tuple[int, int, int, int],
        letter_spacing: int = 0,
        outline_px: int = 0,
        shadow: bool = True,
    ) -> Tuple[int, int, int, int]:
        """Draws centered text with optional letter spacing, drop shadow, and outline; returns bbox."""
        txt = str(text or "")
        if not txt:
            return (cx, cy, cx, cy)
        has_khmer = any(0x1780 <= ord(c) <= 0x17FF for c in txt)
        # Never split Khmer grapheme clusters with per-char spacing
        use_spacing = int(letter_spacing) if (letter_spacing > 0 and not has_khmer) else 0

        if use_spacing <= 0:
            bbox = draw.textbbox((cx, cy), txt, font=font, anchor="mm", stroke_width=outline_px)
            if shadow:
                off = max(2, int((bbox[3] - bbox[1]) * 0.055))
                draw.text((cx + off, cy + off), txt, font=font, fill=(0, 0, 0, 175), anchor="mm", stroke_width=outline_px, stroke_fill=(0, 0, 0, 160))
            draw.text(
                (cx, cy),
                txt,
                font=font,
                fill=fill,
                anchor="mm",
                stroke_width=outline_px,
                stroke_fill=(0, 0, 0, 225) if outline_px > 0 else None,
            )
            return bbox

        widths = [draw.textlength(ch, font=font) for ch in txt]
        total_w = sum(widths) + use_spacing * max(0, len(txt) - 1)
        x_cur = cx - total_w * 0.5
        sample_bb = draw.textbbox((0, 0), txt, font=font)
        h_est = max(12, sample_bb[3] - sample_bb[1])
        off = max(2, int(h_est * 0.055))
        for idx, ch in enumerate(txt):
            ch_cx = int(round(x_cur + widths[idx] * 0.5))
            if shadow:
                draw.text((ch_cx + off, cy + off), ch, font=font, fill=(0, 0, 0, 175), anchor="mm", stroke_width=outline_px, stroke_fill=(0, 0, 0, 160))
            draw.text(
                (ch_cx, cy),
                ch,
                font=font,
                fill=fill,
                anchor="mm",
                stroke_width=outline_px,
                stroke_fill=(0, 0, 0, 225) if outline_px > 0 else None,
            )
            x_cur += widths[idx] + use_spacing
        return (int(cx - total_w * 0.5), int(cy - h_est * 0.6), int(cx + total_w * 0.5), int(cy + h_est * 0.6))

    @classmethod
    def _draw_explicit_badge(cls, canvas: Image.Image, w: int, h: int) -> None:
        """Draws a crisp Parental Advisory Explicit Content stamp in bottom-right safe area."""
        bw = max(90, int(min(w, h) * 0.165))
        bh = int(bw * 0.62)
        margin = int(min(w, h) * 0.06)
        x1 = w - margin
        y1 = h - margin
        x0 = x1 - bw
        y0 = y1 - bh
        draw = ImageDraw.Draw(canvas, "RGBA")
        # Outer white border + black box
        draw.rectangle((x0 - 3, y0 - 3, x1 + 3, y1 + 3), fill=(255, 255, 255, 245))
        draw.rectangle((x0, y0, x1, y1), fill=(12, 12, 14, 255))
        mid_y0 = y0 + int(bh * 0.30)
        mid_y1 = y0 + int(bh * 0.72)
        draw.rectangle((x0 + 3, mid_y0, x1 - 3, mid_y1), fill=(255, 255, 255, 255))

        f_top = cls.get_font(max(9, int(bh * 0.19)), bold=True, font_family="Clean Studio (Arial)")
        f_mid = cls.get_font(max(12, int(bh * 0.31)), bold=True, font_family="Bold Poster (Impact)")
        f_bot = cls.get_font(max(8, int(bh * 0.17)), bold=True, font_family="Clean Studio (Arial)")
        cx = (x0 + x1) // 2
        draw.text((cx, y0 + int(bh * 0.15)), "PARENTAL", font=f_top, fill=(255, 255, 255, 255), anchor="mm")
        draw.text((cx, (mid_y0 + mid_y1) // 2), "ADVISORY", font=f_mid, fill=(10, 10, 12, 255), anchor="mm")
        draw.text((cx, y0 + int(bh * 0.86)), "EXPLICIT CONTENT", font=f_bot, fill=(255, 255, 255, 255), anchor="mm")

    @classmethod
    def check_store_compliance(cls, cfg: Dict, aspect_ratio: str = "1:1") -> Tuple[bool, List[str]]:
        """Validates cover design against DistroKid / TuneCore / Apple Music / Spotify artwork rules."""
        warnings: List[str] = []
        template = str(cfg.get("template", "Editorial Modern"))
        if template != "Clean Art Only (No Text)":
            title = str(cfg.get("title", "") or "")
            artist = str(cfg.get("artist", "") or "")
            sub = "" if cfg.get("store_safe", True) else str(cfg.get("subtitle", "") or "")
            all_txt = f"{title} {artist} {sub}".lower()
            for bad in ("http", "www.", ".com", "spotify", "apple music", "itunes", "96khz", "24-bit", "exclusive", "@"):
                if bad in all_txt:
                    warnings.append(f"Avoid '{bad}' text on store artwork (stores may reject promo/tech tags).")
                    break
            for lbl, kx, ky in (("Title", "title_x", "title_y"), ("Artist", "artist_x", "artist_y")):
                xv = float(cfg.get(kx, 0.5))
                yv = float(cfg.get(ky, 0.5))
                if xv < 0.08 or xv > 0.92 or yv < 0.07 or yv > 0.93:
                    warnings.append(f"{lbl} is close to trim edge — keep inside 8% safe zone.")
        if aspect_ratio != "1:1":
            warnings.append("1:1 Square (3000×3000) is required for Spotify / Apple Music / DistroKid / TuneCore.")
        return (len(warnings) == 0), warnings

    @classmethod
    def compose_designed_cover(
        cls,
        cfg: Dict,
        base_image: Optional[Image.Image] = None,
        preview_size: Optional[Tuple[int, int]] = None,
    ) -> Tuple[Image.Image, Dict[str, Tuple[int, int, int, int]]]:
        """
        Full interactive album cover art compositor supporting:
        - Imported user photos / AI artwork with Zoom & X/Y Pan OR procedural style backdrop
        - Brightness, Contrast, Saturation, Blur, Color Grading, Vignette, Film Grain & Dark Scrim
        - 8 Pro Record-Label Templates (Editorial, Centered, Gallery Frame, Poster, Vinyl, Film, Angkor Gold, Clean)
        - Draggable English/Khmer Typography with font/size/color/spacing/outline/shadow controls
        - Optional Parental Advisory Explicit badge & Safe-Zone Guides (preview only)
        Returns (RGB PIL Image, hitboxes dict {'title': bbox, 'artist': bbox}).
        """
        aspect = str(cfg.get("aspect_ratio", "1:1"))
        if preview_size:
            w, h = int(preview_size[0]), int(preview_size[1])
        else:
            if aspect == "16:9":
                w, h = 1920, 1080
            elif aspect == "9:16":
                w, h = 1080, 1920
            else:
                w, h = 3000, 3000

        style_key = str(cfg.get("style_key", "cyberpunk_neon"))
        style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["cyberpunk_neon"])
        template = str(cfg.get("template", "Editorial Modern"))

        # 1. Base Backdrop (User Photo / AI Art OR Clean Procedural Art)
        if base_image is not None:
            canvas = cls._crop_zoom_pan(
                base_image, w, h,
                zoom=float(cfg.get("zoom", 1.0)),
                pan_x=float(cfg.get("pan_x", 0.0)),
                pan_y=float(cfg.get("pan_y", 0.0)),
            )
        else:
            # Synthesize rich procedural gradient + atmospheric orbs (text-free base)
            top_c = np.array(style["bg_top"], dtype=np.float32)
            bot_c = np.array(style["bg_bottom"], dtype=np.float32)
            acc1 = style["accent_1"]
            acc2 = style["accent_2"]
            t_grid = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
            grad = (top_c[None, None, :] * (1.0 - t_grid) + bot_c[None, None, :] * t_grid).astype(np.uint8)
            grad = np.broadcast_to(grad, (h, w, 3)).copy()
            canvas = Image.fromarray(grad, mode="RGB")

            glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow)
            r1 = int(min(w, h) * 0.44)
            r2 = int(min(w, h) * 0.36)
            gd.ellipse((int(w * 0.14) - r1, int(h * 0.22) - r1, int(w * 0.14) + r1, int(h * 0.22) + r1), fill=(*acc1, 105))
            gd.ellipse((int(w * 0.84) - r2, int(h * 0.78) - r2, int(w * 0.84) + r2, int(h * 0.78) + r2), fill=(*acc2, 115))
            glow = glow.filter(ImageFilter.GaussianBlur(radius=max(18, min(w, h) // 10)))
            canvas = Image.alpha_composite(canvas.convert("RGBA"), glow).convert("RGB")

        # 2. Photo Grading & Blur
        blur_amt = float(cfg.get("blur", 0.0))
        if blur_amt > 0.2:
            canvas = canvas.filter(ImageFilter.GaussianBlur(radius=blur_amt * (min(w, h) / 600.0)))

        bright = float(cfg.get("brightness", 1.0))
        if abs(bright - 1.0) > 0.01:
            canvas = ImageEnhance.Brightness(canvas).enhance(bright)

        contrast = float(cfg.get("contrast", 1.0))
        if abs(contrast - 1.0) > 0.01:
            canvas = ImageEnhance.Contrast(canvas).enhance(contrast)

        sat = float(cfg.get("saturation", 1.0))
        if abs(sat - 1.0) > 0.01:
            canvas = ImageEnhance.Color(canvas).enhance(sat)

        # Color Grade Tint
        grade = str(cfg.get("color_grade", "Natural (None)"))
        if grade == "Noir B&W":
            canvas = ImageEnhance.Color(canvas).enhance(0.0)
            canvas = ImageEnhance.Contrast(canvas).enhance(1.18)
        elif grade in ("Warm Vintage", "Cool Cyan Night", "Gold Duotone"):
            arr = np.asarray(canvas, dtype=np.float32)
            if grade == "Warm Vintage":
                arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.12 + 10.0, 0, 255)
                arr[:, :, 1] = np.clip(arr[:, :, 1] * 1.02 + 4.0, 0, 255)
                arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.86, 0, 255)
            elif grade == "Cool Cyan Night":
                arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.85, 0, 255)
                arr[:, :, 1] = np.clip(arr[:, :, 1] * 1.04 + 5.0, 0, 255)
                arr[:, :, 2] = np.clip(arr[:, :, 2] * 1.16 + 12.0, 0, 255)
            elif grade == "Gold Duotone":
                lum = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]) / 255.0
                dark_rgb = np.array([18.0, 14.0, 26.0], dtype=np.float32)
                gold_rgb = np.array([250.0, 200.0, 88.0], dtype=np.float32)
                arr = dark_rgb[None, None, :] * (1.0 - lum[:, :, None]) + gold_rgb[None, None, :] * lum[:, :, None]
            canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

        # 3. Vignette, Scrim & Analog Film Grain
        vig_pct = max(0.0, min(100.0, float(cfg.get("vignette", 28.0))))
        scrim_pct = max(0.0, min(100.0, float(cfg.get("scrim", 42.0))))
        grain_pct = max(0.0, min(100.0, float(cfg.get("grain", 12.0))))
        if template == "Vintage 70s Vinyl Sleeve":
            grain_pct = max(grain_pct, 26.0)
        elif template == "Bold Hip-Hop / Trap Poster":
            grain_pct = max(grain_pct, 20.0)

        if vig_pct > 1.0 or scrim_pct > 1.0 or grain_pct > 1.0:
            arr = np.asarray(canvas, dtype=np.float32)
            if vig_pct > 1.0:
                yy, xx = np.ogrid[-1.0:1.0:complex(0, h), -1.0:1.0:complex(0, w)]
                r2 = np.clip((xx * xx + yy * yy) * 0.58, 0.0, 1.35)
                mask_v = np.clip(1.0 - (vig_pct / 100.0) * 0.72 * (r2 ** 1.35), 0.18, 1.0)
                arr *= mask_v[:, :, None]
            if scrim_pct > 1.0:
                y_norm = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
                bot_fade = np.clip((y_norm - 0.35) / 0.65, 0.0, 1.0) ** 1.5
                top_fade = np.clip((0.28 - y_norm) / 0.28, 0.0, 1.0) ** 1.6 * 0.45
                dark_fac = 1.0 - (scrim_pct / 100.0) * 0.78 * np.maximum(bot_fade, top_fade)
                arr *= dark_fac[:, :, None]
            if grain_pct > 1.0:
                rng = np.random.default_rng(1337)
                noise = rng.normal(0.0, (grain_pct / 100.0) * 24.0, size=(h, w, 1)).astype(np.float32)
                arr = np.clip(arr + noise, 0.0, 255.0)
            canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

        # 4. Record-Label Template Frames & Textures
        rgba = canvas.convert("RGBA")
        draw = ImageDraw.Draw(rgba, "RGBA")
        acc1 = style["accent_1"]
        border_pct = max(0.0, min(100.0, float(cfg.get("border_pct", 0.0))))

        if template == "Minimalist Gallery Frame":
            matte = Image.new("RGBA", (w, h), (246, 245, 241, 255))
            pad = int(min(w, h) * 0.095)
            bot_extra = int(min(w, h) * 0.14)
            inner_w = max(32, w - 2 * pad)
            inner_h = max(32, h - 2 * pad - bot_extra)
            cropped_inner = rgba.resize((inner_w, inner_h), Image.Resampling.LANCZOS)
            matte.paste(cropped_inner, (pad, pad))
            rgba = matte
            draw = ImageDraw.Draw(rgba, "RGBA")
        elif template == "Cinematic Film Still":
            bar_h = int(h * 0.105)
            draw.rectangle((0, 0, w, bar_h), fill=(6, 8, 12, 242))
            draw.rectangle((0, h - bar_h, w, h), fill=(6, 8, 12, 242))
        elif template == "Vintage 70s Vinyl Sleeve":
            # Subtle circular vinyl ring wear
            ring_r = int(min(w, h) * 0.465)
            cx0, cy0 = w // 2, h // 2
            draw.ellipse(
                (cx0 - ring_r, cy0 - ring_r, cx0 + ring_r, cy0 + ring_r),
                outline=(255, 242, 218, 42),
                width=max(2, int(min(w, h) * 0.008)),
            )
            draw.ellipse(
                (cx0 - ring_r + 6, cy0 - ring_r + 6, cx0 + ring_r - 6, cy0 + ring_r - 6),
                outline=(255, 242, 218, 22),
                width=max(1, int(min(w, h) * 0.004)),
            )
        elif template == "Khmer Angkor Gold Heritage":
            m1 = int(min(w, h) * 0.042)
            m2 = int(min(w, h) * 0.056)
            bw1 = max(2, int(min(w, h) * 0.0045))
            bw2 = max(1, int(min(w, h) * 0.002))
            draw.rectangle((m1, m1, w - m1, h - m1), outline=(245, 200, 82, 220), width=bw1)
            draw.rectangle((m2, m2, w - m2, h - m2), outline=(245, 200, 82, 130), width=bw2)

        if border_pct > 2.0:
            m_b = int(min(w, h) * (0.02 + 0.04 * (border_pct / 100.0)))
            bw = max(2, int(min(w, h) * 0.004 * (0.5 + border_pct / 100.0)))
            draw.rectangle((m_b, m_b, w - m_b, h - m_b), outline=(*acc1, 215), width=bw)

        # 5. Typography Layer (with Normalized Draggable Coordinates)
        hitboxes: Dict[str, Tuple[int, int, int, int]] = {}
        if template != "Clean Art Only (No Text)":
            raw_title = str(cfg.get("title", "Untitled Track") or "").strip()
            raw_artist = str(cfg.get("artist", "") or "").strip()
            raw_sub = "" if cfg.get("store_safe", True) else str(cfg.get("subtitle", "") or "").strip()
            if cfg.get("uppercase", False):
                raw_title = raw_title.upper()
                raw_artist = raw_artist.upper()
                raw_sub = raw_sub.upper()

            font_fam = str(cfg.get("font_family", "Modern Sans (Segoe UI)"))
            if template == "Khmer Angkor Gold Heritage" and font_fam == "Modern Sans (Segoe UI)":
                font_fam = "Khmer OS Battambang"
            elif template == "Bold Hip-Hop / Trap Poster" and font_fam == "Modern Sans (Segoe UI)":
                font_fam = "Bold Poster (Impact)"
            elif template == "Vintage 70s Vinyl Sleeve" and font_fam == "Modern Sans (Segoe UI)":
                font_fam = "Classic Serif (Georgia)"

            t_sz_pct = float(cfg.get("title_size_pct", 8.5))
            a_sz_pct = float(cfg.get("artist_size_pct", 4.2))
            t_px = max(16, int(min(w, h) * (t_sz_pct / 100.0)))
            a_px = max(12, int(min(w, h) * (a_sz_pct / 100.0)))
            s_px = max(10, int(a_px * 0.68))

            t_rgb = cls._parse_hex_rgb(cfg.get("title_color", "#FFFFFF"), (255, 255, 255))
            a_rgb = cls._parse_hex_rgb(cfg.get("artist_color", "#E2E8F0"), (226, 232, 240))
            if template == "Minimalist Gallery Frame" and cfg.get("title_color", "#FFFFFF").upper() == "#FFFFFF":
                t_rgb = (18, 20, 26)
                a_rgb = (71, 85, 105)

            f_title = cls.get_font(t_px, bold=True, font_family=font_fam, sample_text=raw_title)
            f_artist = cls.get_font(a_px, bold=False, font_family=font_fam, sample_text=raw_artist)
            # Auto-fit title width smoothly within 86% of canvas width
            max_tw = int(w * 0.86)
            while raw_title and t_px > 18 and draw.textlength(raw_title, font=f_title) > max_tw:
                t_px = int(t_px * 0.90)
                f_title = cls.get_font(t_px, bold=True, font_family=font_fam, sample_text=raw_title)

            tx = int(w * float(cfg.get("title_x", 0.50)))
            ty = int(h * float(cfg.get("title_y", 0.78)))
            ax = int(w * float(cfg.get("artist_x", 0.50)))
            ay = int(h * float(cfg.get("artist_y", 0.88)))
            spacing = int(round(float(cfg.get("letter_spacing", 0)) * (min(w, h) / 600.0)))
            outline_px = max(0, int(round(float(cfg.get("outline_px", 0)) * (min(w, h) / 600.0))))
            use_shadow = bool(cfg.get("text_shadow", True)) and template != "Minimalist Gallery Frame"

            if raw_title:
                hitboxes["title"] = cls._draw_spaced_text(
                    draw, tx, ty, raw_title, f_title, (*t_rgb, 255),
                    letter_spacing=spacing, outline_px=outline_px, shadow=use_shadow,
                )
            if raw_artist:
                hitboxes["artist"] = cls._draw_spaced_text(
                    draw, ax, ay, raw_artist, f_artist, (*a_rgb, 240),
                    letter_spacing=max(0, spacing // 2), outline_px=max(0, outline_px // 2), shadow=use_shadow,
                )
            if raw_sub:
                f_sub = cls.get_font(s_px, bold=True, font_family=font_fam, sample_text=raw_sub)
                cls._draw_spaced_text(
                    draw, w // 2, int(h * 0.08), raw_sub, f_sub, (*acc1, 225),
                    letter_spacing=max(2, spacing), outline_px=0, shadow=use_shadow,
                )

        # 6. Optional Parental Advisory Explicit Content Stamp
        if cfg.get("explicit_badge", False):
            cls._draw_explicit_badge(rgba, w, h)

        # 7. Optional Preview-Only Safe-Zone & Center Snap Guides
        if preview_size and cfg.get("show_guides", False):
            mg_x, mg_y = int(w * 0.08), int(h * 0.08)
            draw.rectangle((mg_x, mg_y, w - mg_x, h - mg_y), outline=(56, 189, 248, 130), width=1)
            draw.line((w // 2, mg_y, w // 2, h - mg_y), fill=(251, 191, 36, 95), width=1)
            draw.line((mg_x, h // 2, w - mg_x, h // 2), fill=(251, 191, 36, 95), width=1)

        return rgba.convert("RGB"), hitboxes

