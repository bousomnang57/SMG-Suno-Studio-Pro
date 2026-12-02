"""
DistroKid & TuneCore Single & Album Release Engine + Assisted Auto-Fill Builder.

Provides:
1. Store-compliant Title Case & Rejection Shield (Apple Music / Spotify / DistroKid / TuneCore rules).
2. Store-compliant plain-text lyric cleaner & LRC synced lyric generator.
3. Smart Chorus / TikTok 15s-30s Preview Hook Start-Time Detector (RMS audio energy + lyric structure).
4. Store-compliant 3000x3000 px RGB Cover Art + 1080x1920 (9:16) Spotify Canvas / Reels promo visual.
5. Pre-flight QC validator for Single Song (1 Track), EP (2-6 Tracks), Album (7-30 Tracks), & 100% Splits.
6. Staged Release Folder packager (numbered 24-bit WAV masters, 3000px Cover, 9:16 Canvas, Splits CSV, Social Copy).
7. Transparent client-side React/DOM form Auto-Fill JavaScript builders for DistroKid & TuneCore
   (operates strictly on the upload form opened by the signed-in user; never touches auth or anti-bot gates).
"""

from __future__ import annotations

import csv
import datetime
import json
import math
import os
import random
import re
import shutil
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from app.audio_mastering_engine import AudioMasteringEngine
from app.cover_art_generator import CoverArtGenerator, STYLE_PRESETS


DISTRO_PLATFORMS: Dict[str, Dict[str, object]] = {
    "DistroKid": {
        "name": "DistroKid",
        "new_upload_url": "https://distrokid.com/new/",
        "single_upload_url": "https://distrokid.com/new/",
        "album_upload_url": "https://distrokid.com/new/",
        "dashboard_url": "https://distrokid.com/mymusic/",
        "releases_url": "https://distrokid.com/mymusic/",
        "lyrics_url": "https://distrokid.com/lyrics/",
        "splits_url": "https://distrokid.com/teams/",
        "royalties_url": "https://distrokid.com/bank/",
        "spotify_artists_url": "https://distrokid.com/spotify/",
        "apple_artists_url": "https://artists.apple.com/",
        "accent": "#0284c7",
        "badge": "🟦 DistroKid",
    },
    "TuneCore": {
        "name": "TuneCore",
        "new_upload_url": "https://web.tunecore.com/dashboard",
        "single_upload_url": "https://web.tunecore.com/singles/new",
        "album_upload_url": "https://web.tunecore.com/albums/new",
        "dashboard_url": "https://web.tunecore.com/dashboard",
        "releases_url": "https://web.tunecore.com/discography",
        "lyrics_url": "https://web.tunecore.com/discography",
        "splits_url": "https://web.tunecore.com/splits",
        "royalties_url": "https://web.tunecore.com/sales",
        "spotify_artists_url": "https://artists.spotify.com/",
        "apple_artists_url": "https://artists.apple.com/",
        "accent": "#7c3aed",
        "badge": "🟪 TuneCore",
    },
}

DISTRO_GENRES: List[str] = [
    "Pop",
    "Hip Hop/Rap",
    "Electronic",
    "Dance",
    "R&B/Soul",
    "Rock",
    "Alternative",
    "Indie Pop",
    "Country",
    "Singer/Songwriter",
    "K-Pop",
    "Latin",
    "Afrobeats",
    "Soundtrack",
    "Instrumental / Lo-Fi",
    "Metal",
    "Jazz",
    "World",
]

DISTRO_LANGUAGES: List[str] = [
    "English",
    "Spanish",
    "Korean",
    "Japanese",
    "French",
    "German",
    "Portuguese",
    "Khmer",
    "Chinese",
    "Thai",
    "Vietnamese",
    "Instrumental (No Lyrics)",
]

DISTRO_PERFORMER_ROLES: List[str] = [
    "Vocals",
    "Lead Vocals",
    "Programming",
    "Synthesizer",
    "Keyboards",
    "Piano",
    "Acoustic Guitar",
    "Electric Guitar",
    "Bass",
    "Drums",
    "Strings",
    "Arranger",
]

DISTRO_PRODUCER_ROLES: List[str] = [
    "Producer",
    "Executive Producer",
    "Co-Producer",
    "Recording Engineer",
    "Mixing Engineer",
    "Mastering Engineer",
]

_DISTROKID_GENRE_MAP: Dict[str, str] = {
    "Hip Hop/Rap": "Hip-Hop/Rap",
    "Instrumental / Lo-Fi": "Electronic",
    "R&B/Soul": "R&B/Soul",
}

_TUNECORE_GENRE_MAP: Dict[str, str] = {
    "Hip Hop/Rap": "Hip-Hop/Rap",
    "Indie Pop": "Pop",
    "Instrumental / Lo-Fi": "Electronic",
}


def map_genre_for_platform(genre: str, platform: str) -> str:
    """Maps generic studio genre names to exact DistroKid / TuneCore dropdown labels."""
    g = (genre or "").strip()
    if not g or g.lower() == "none":
        return ""
    if "tunecore" in (platform or "").lower():
        return _TUNECORE_GENRE_MAP.get(g, g)
    return _DISTROKID_GENRE_MAP.get(g, g)


def map_language_for_platform(language: str, platform: str) -> str:
    """Maps studio language selection to store dropdown labels."""
    lang = (language or "").strip() or "English"
    if "instrumental" in lang.lower():
        return "Instrumental" if "distrokid" in (platform or "").lower() else "No linguistic content"
    return lang

# Minor words kept lowercase in English Title Case (except first/last word)
_TITLE_MINOR_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in",
    "into", "nor", "of", "on", "onto", "or", "per", "so", "the",
    "to", "up", "via", "with", "yet",
}

# Forbidden mastering/file suffixes rejected by Apple Music, Spotify, DistroKid & TuneCore
_FORBIDDEN_TITLE_SUFFIX_RE = re.compile(
    r"(?:[\s_-]*\b(?:mastered(?:\s+pro)?|final\s+mix|unmastered|suno\s+ai|ai\s+version|24-?bit|44\.1khz|mp3|wav)\b)+",
    re.IGNORECASE,
)
_LEADING_TRACK_NUM_RE = re.compile(r"^(?:track\s*)?\d{1,2}[\s._-]+", re.IGNORECASE)
_EMOJI_STRIP_RE = re.compile(r"[\U00010000-\U0010ffff\u2600-\u27bf]+")

# Inline chord pattern e.g. [Am], [F#m7], [Cmaj7/G]
_CHORD_TAG_RE = re.compile(
    r"\[([A-G][#b]?(?:m|maj|min|dim|aug|sus[24]?|add[0-9]+|[0-9])*(?:/[A-G][#b]?)?)\]"
)
# Structural section / Suno cue tags e.g. [Verse 1], [Chorus: Anthemic], [Intro], [End]
_SECTION_TAG_RE = re.compile(r"\[[^\]]*\]")
# Pure stage/instrumental cue lines inside parentheses e.g. (Guitar Solo), (Instrumental Break)
_STAGE_DIRECTION_RE = re.compile(
    r"^\((?:instrumental(?:\s+\w+)*|[\w\s]*\bsolo|drum break|beat drop|fade out|end|music|ad-?libs?)\)$",
    re.IGNORECASE,
)


def format_store_compliant_title(raw_title: str, featured_artist: str = "") -> str:
    """
    Auto-fix song/album titles to pass strict Apple Music, Spotify, DistroKid & TuneCore
    editorial style guidelines:
    - Strips leading track numbers ('01 - '), emojis, and forbidden engineering tags ('_Mastered_Pro', 'Final Mix')
    - Converts SHOUTING ALL-CAPS or all-lowercase titles into proper English Music Title Case
    - Normalizes featuring credits to '(feat. Artist)'
    """
    if not raw_title or not raw_title.strip():
        return "Untitled Song"

    t = _EMOJI_STRIP_RE.sub("", raw_title)
    t = t.replace("_", " ").strip()
    t = _LEADING_TRACK_NUM_RE.sub("", t)
    t = _FORBIDDEN_TITLE_SUFFIX_RE.sub("", t)
    # Remove empty parentheses left behind after stripping '(Mastered)'
    t = re.sub(r"\(\s*\)|\[\s*\]", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" -–—.,")
    if not t:
        return "Untitled Song"

    # Normalize existing ft./featuring variants to 'feat.'
    t = re.sub(r"\(\s*(?:ft\.?|featuring)\s+", "(feat. ", t, flags=re.IGNORECASE)

    # Apply smart Title Case if ALL CAPS or all lowercase or mixed filename casing
    alpha_chars = [ch for ch in t if ch.isalpha()]
    needs_recase = (
        len(alpha_chars) > 0
        and (all(ch.isupper() for ch in alpha_chars) or all(ch.islower() for ch in alpha_chars))
    )
    words = t.split(" ")
    out_words: List[str] = []
    for idx, w in enumerate(words):
        if not w:
            continue
        low_clean = w.lower().strip("()[]")
        if low_clean == "feat.":
            out_words.append("(feat." if w.startswith("(") else "feat.")
            continue
        if needs_recase:
            if 0 < idx < len(words) - 1 and low_clean in _TITLE_MINOR_WORDS and not w.startswith("("):
                out_words.append(w.lower())
            elif w.startswith("(") and len(w) > 1:
                out_words.append("(" + w[1].upper() + w[2:].lower())
            else:
                out_words.append(w[0].upper() + w[1:].lower())
        else:
            # Ensure at least first word starts uppercase
            if idx == 0 and w[0].islower():
                out_words.append(w[0].upper() + w[1:])
            else:
                out_words.append(w)

    final_title = " ".join(out_words).strip()
    feat_clean = (featured_artist or "").strip()
    if feat_clean and "(feat." not in final_title.lower():
        final_title = f"{final_title} (feat. {feat_clean})"
    return final_title


def has_store_title_warning(title: str) -> Optional[str]:
    """Return a concise warning string if a title violates Apple Music / DistroKid / TuneCore rules."""
    t = (title or "").strip()
    if not t:
        return "Empty title"
    alpha = [c for c in t if c.isalpha()]
    if len(alpha) >= 4 and all(c.isupper() for c in alpha):
        return "ALL-CAPS title (Apple Music rejects ALL CAPS — click '✨ Auto-Fix Titles')"
    if _FORBIDDEN_TITLE_SUFFIX_RE.search(t):
        return "Contains studio tag ('Mastered'/'Mix'/'WAV') — click '✨ Auto-Fix Titles'"
    if _LEADING_TRACK_NUM_RE.match(t):
        return "Starts with track number ('01 - ') — stores add track numbers automatically"
    return None


def detect_hook_start_timestamp(
    audio_path: str | Path = "",
    raw_lyrics: str = "",
    default_sec: int = 42,
) -> str:
    """
    Auto-detect the best 15s-30s Chorus / TikTok / Apple Music Preview Clip start time ('MM:SS').
    1. If an audio file exists, computes 1-second RMS energy windows across 18%..68% of the song
       and finds the strongest sustained 15-second chorus/hook lift.
    2. Otherwise, estimates chorus entry time from [Chorus] line position in raw lyrics.
    """
    if audio_path and Path(audio_path).exists():
        try:
            audio, sr = AudioMasteringEngine.load_audio(str(audio_path))
            total_samples = audio.shape[0]
            dur_sec = total_samples / float(max(1, sr))
            if dur_sec >= 25.0:
                mono = np.mean(audio, axis=1)
                win_samples = max(1, sr)  # 1.0s hop
                n_secs = int(total_samples // win_samples)
                rms_per_sec = np.array([
                    float(np.sqrt(np.mean(mono[i * win_samples:(i + 1) * win_samples] ** 2)))
                    for i in range(n_secs)
                ])
                start_idx = max(5, int(n_secs * 0.18))
                end_idx = max(start_idx + 2, min(n_secs - 15, int(n_secs * 0.68)))
                if end_idx > start_idx and len(rms_per_sec) >= 16:
                    best_sec = start_idx
                    best_energy = -1.0
                    for s in range(start_idx, end_idx):
                        span_end = min(len(rms_per_sec), s + 15)
                        avg_e = float(np.mean(rms_per_sec[s:span_end]))
                        if avg_e > best_energy:
                            best_energy = avg_e
                            best_sec = s
                    return f"{best_sec // 60:02d}:{best_sec % 60:02d}"
                mid_sec = max(0, int(dur_sec * 0.25))
                return f"{mid_sec // 60:02d}:{mid_sec % 60:02d}"
        except Exception:
            pass

    if raw_lyrics and raw_lyrics.strip():
        lines = [ln.strip() for ln in raw_lyrics.splitlines() if ln.strip()]
        for idx, ln in enumerate(lines):
            if "chorus" in ln.lower() and ln.startswith("["):
                ratio = min(0.55, max(0.18, idx / float(max(1, len(lines)))))
                est_sec = int(round(180 * ratio))
                return f"{est_sec // 60:02d}:{est_sec % 60:02d}"

    return f"{default_sec // 60:02d}:{default_sec % 60:02d}"


def parse_mmss_to_ms(mmss: str) -> int:
    """Convert 'MM:SS' timestamp string to milliseconds for audio preview seek."""
    try:
        parts = (mmss or "00:42").strip().split(":")
        if len(parts) == 2:
            return max(0, (int(parts[0]) * 60 + int(parts[1])) * 1000)
    except Exception:
        pass
    return 42000


def clean_lyrics_for_stores(raw_lyrics: str) -> str:
    """
    Convert Suno / Studio chord-and-tag lyrics into strict Apple Music, Spotify,
    DistroKid & TuneCore store-compliant plain text:
    - Strips all [Verse], [Chorus], [Intro] structural tags and [Am] chord brackets
    - Removes pure instrumental cue lines like (Guitar Solo) or (Instrumental Break)
    - Trims trailing punctuation (. , ; !) per Apple Music lyric formatting guidelines
    - Preserves clean stanza spacing between sections
    """
    if not raw_lyrics or not raw_lyrics.strip():
        return ""

    lines_out: List[str] = []
    prev_blank = True

    for raw_line in raw_lyrics.splitlines():
        line = raw_line.strip()
        if not line:
            if not prev_blank:
                lines_out.append("")
                prev_blank = True
            continue

        stripped_brackets = _SECTION_TAG_RE.sub("", line).strip()
        if not stripped_brackets:
            if not prev_blank:
                lines_out.append("")
                prev_blank = True
            continue

        cleaned = _CHORD_TAG_RE.sub("", line)
        cleaned = _SECTION_TAG_RE.sub("", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

        if not cleaned or _STAGE_DIRECTION_RE.match(cleaned):
            continue

        if cleaned.startswith("(") and cleaned.endswith(")") and len(cleaned) > 2:
            cleaned = cleaned[1:-1].strip()

        cleaned = re.sub(r"[.,;:!]+$", "", cleaned).strip()
        cleaned = cleaned.replace("...", "").strip()
        if not cleaned:
            continue

        first_alpha = re.search(r"[a-zA-Z]", cleaned)
        if first_alpha and first_alpha.start() == 0:
            cleaned = cleaned[0].upper() + cleaned[1:]

        lines_out.append(cleaned)
        prev_blank = False

    while lines_out and lines_out[-1] == "":
        lines_out.pop()

    return "\n".join(lines_out)


def generate_synced_lrc(
    clean_lyrics: str,
    duration_sec: float = 180.0,
    title: str = "",
    artist: str = "",
) -> str:
    """Generate a clean .lrc karaoke timestamp file for DistroKid Lyric Blaster / synced stores."""
    clean = clean_lyrics_for_stores(clean_lyrics)
    sung_lines = [ln for ln in clean.splitlines() if ln.strip()]
    header = []
    if title:
        header.append(f"[ti:{title}]")
    if artist:
        header.append(f"[ar:{artist}]")
    header.append("[by:SMG Suno Studio Pro]")

    if not sung_lines:
        return "\n".join(header) + "\n"

    usable_start = min(8.0, max(2.0, duration_sec * 0.05))
    usable_span = max(15.0, duration_sec - usable_start - 5.0)
    step = usable_span / max(1, len(sung_lines))

    body = []
    for idx, line in enumerate(sung_lines):
        t_sec = usable_start + idx * step
        mm = int(t_sec // 60)
        ss = t_sec % 60
        body.append(f"[{mm:02d}:{ss:05.2f}]{line}")

    return "\n".join(header + body) + "\n"


def generate_store_cover_3000(
    title: str,
    artist: str,
    style_key: str = "cyberpunk_neon",
    output_path: Optional[str | Path] = None,
) -> Image.Image:
    """
    Generate a strict 3000 x 3000 px RGB store-compliant album/single cover.
    Contains ZERO technical specs, store names, URLs, or AI badges.
    """
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["cyberpunk_neon"])
    base_size = 1500
    target_size = 3000

    img = Image.new("RGB", (base_size, base_size))
    draw = ImageDraw.Draw(img)

    c_top = style["bg_top"]
    c_bot = style["bg_bottom"]
    acc1 = style["accent_1"]
    acc2 = style["accent_2"]

    for y in range(base_size):
        ratio = y / float(base_size)
        r = int(c_top[0] * (1.0 - ratio) + c_bot[0] * ratio)
        g = int(c_top[1] * (1.0 - ratio) + c_bot[1] * ratio)
        b = int(c_top[2] * (1.0 - ratio) + c_bot[2] * ratio)
        draw.line([(0, y), (base_size, y)], fill=(r, g, b))

    orb_img = Image.new("RGBA", (base_size, base_size), (0, 0, 0, 0))
    orb_draw = ImageDraw.Draw(orb_img)
    cx, cy = base_size // 2, int(base_size * 0.44)
    max_r = int(base_size * 0.38)

    if style_key == "vintage_vinyl_70s":
        for r in range(max_r, 45, -18):
            alpha = int(50 + 30 * math.sin(r * 0.1))
            orb_draw.ellipse(
                [(cx - r, cy - r), (cx + r, cy + r)],
                outline=(acc1[0], acc1[1], acc1[2], alpha),
                width=3,
            )
        label_r = 90
        orb_draw.ellipse(
            [(cx - label_r, cy - label_r), (cx + label_r, cy + label_r)],
            fill=(acc2[0], acc2[1], acc2[2], 225),
        )
        orb_draw.ellipse([(cx - 18, cy - 18), (cx + 18, cy + 18)], fill=(20, 15, 10, 255))
    else:
        for r in range(max_r, 0, -14):
            alpha = int(125 * (1.0 - (r / max_r) ** 1.8))
            col = acc1 if (r % 28 == 0) else acc2
            orb_draw.ellipse(
                [(cx - r, cy - r), (cx + r, cy + r)],
                fill=(col[0], col[1], col[2], alpha),
            )

    if "neon" in style_key or "dark" in style_key:
        horizon_y = int(base_size * 0.66)
        for x in range(0, base_size + 120, 130):
            orb_draw.line([(cx, horizon_y), (x, base_size)], fill=(acc1[0], acc1[1], acc1[2], 70), width=2)
        for i in range(1, 10):
            gy = horizon_y + int((base_size - horizon_y) * (i / 10.0) ** 1.8)
            orb_draw.line([(0, gy), (base_size, gy)], fill=(acc2[0], acc2[1], acc2[2], 80), width=2)

    random.seed(abs(hash(f"{artist}:{title}")) % 10000)
    for _ in range(140):
        sx = random.randint(0, base_size)
        sy = random.randint(0, int(base_size * 0.72))
        s_rad = random.randint(1, 3)
        s_alpha = random.randint(80, 235)
        orb_draw.ellipse([(sx - s_rad, sy - s_rad), (sx + s_rad, sy + s_rad)], fill=(255, 255, 255, s_alpha))

    img = Image.alpha_composite(img.convert("RGBA"), orb_img).convert("RGB")

    vignette = Image.new("RGBA", (base_size, base_size), (0, 0, 0, 0))
    v_draw = ImageDraw.Draw(vignette)
    margin = int(base_size * 0.11)
    v_draw.rectangle([(0, 0), (base_size, base_size)], outline=(0, 0, 0, 155), width=margin)
    vignette = vignette.filter(ImageFilter.GaussianBlur(margin // 2))
    img = Image.alpha_composite(img.convert("RGBA"), vignette).convert("RGB")

    img_3000 = img.resize((target_size, target_size), Image.Resampling.LANCZOS).convert("RGB")
    draw_3000 = ImageDraw.Draw(img_3000)

    clean_title = (title or "Untitled Release").strip()
    clean_artist = (artist or "Independent Artist").strip()

    title_pt = 176 if len(clean_title) <= 16 else (132 if len(clean_title) <= 26 else 98)
    f_title = CoverArtGenerator.get_font(title_pt, bold=True)
    f_artist = CoverArtGenerator.get_font(82, bold=False)

    ty = int(target_size * 0.79)
    ay = int(target_size * 0.88)

    for dx, dy in [(-6, -6), (6, 6), (-6, 6), (6, -6), (0, 9)]:
        draw_3000.text((target_size // 2 + dx, ty + dy), clean_title, fill=(8, 10, 20), font=f_title, anchor="mm")
    draw_3000.text((target_size // 2, ty), clean_title, fill=(255, 255, 255), font=f_title, anchor="mm")
    draw_3000.text(
        (target_size // 2, ay),
        clean_artist.upper(),
        fill=(acc1[0], acc1[1], acc1[2]),
        font=f_artist,
        anchor="mm",
    )

    if output_path:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        if out_p.suffix.lower() == ".png":
            img_3000.save(str(out_p), format="PNG")
        else:
            img_3000.save(str(out_p), format="JPEG", quality=95, subsampling=0)

    return img_3000


def generate_vertical_canvas_1080x1920(
    title: str,
    artist: str,
    style_key: str = "cyberpunk_neon",
    output_path: Optional[str | Path] = None,
) -> Image.Image:
    """
    Generate a 1080 x 1920 (9:16 vertical) visual asset for Spotify Canvas, TikTok,
    Instagram Reels & YouTube Shorts release promotion.
    """
    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["cyberpunk_neon"])
    w, h = 1080, 1920
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)

    c_top = style["bg_top"]
    c_bot = style["bg_bottom"]
    acc1 = style["accent_1"]
    acc2 = style["accent_2"]

    for y in range(h):
        ratio = y / float(h)
        r = int(c_top[0] * (1.0 - ratio) + c_bot[0] * ratio)
        g = int(c_top[1] * (1.0 - ratio) + c_bot[1] * ratio)
        b = int(c_top[2] * (1.0 - ratio) + c_bot[2] * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    orb = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    cx, cy = w // 2, int(h * 0.43)
    max_r = int(w * 0.44)
    for rad in range(max_r, 0, -14):
        alpha = int(125 * (1.0 - (rad / max_r) ** 1.8))
        col = acc1 if (rad % 28 == 0) else acc2
        od.ellipse([(cx - rad, cy - rad), (cx + rad, cy + rad)], fill=(col[0], col[1], col[2], alpha))

    img = Image.alpha_composite(img.convert("RGBA"), orb).convert("RGB")
    dt = ImageDraw.Draw(img)
    f_badge = CoverArtGenerator.get_font(34, bold=True)
    f_title = CoverArtGenerator.get_font(68 if len(title) <= 20 else 50, bold=True)
    f_artist = CoverArtGenerator.get_font(40, bold=False)

    dt.text((w // 2, int(h * 0.69)), "OUT NOW ON ALL PLATFORMS", fill=(210, 225, 245), font=f_badge, anchor="mm")
    dt.text((w // 2, int(h * 0.75)), title or "New Release", fill=(255, 255, 255), font=f_title, anchor="mm")
    dt.text((w // 2, int(h * 0.81)), (artist or "Artist").upper(), fill=acc1, font=f_artist, anchor="mm")

    if output_path:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_p), format="JPEG", quality=93)
    return img


def normalize_image_to_store_3000(src_path: str | Path, dst_path: str | Path) -> Tuple[int, int]:
    """
    Center-crop any existing image to 1:1 square and export as exact 3000x3000 RGB JPG/PNG
    compliant with DistroKid & TuneCore artwork rules.
    """
    with Image.open(str(src_path)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        cropped = rgb.crop((left, top, left + side, top + side))
        out_im = cropped.resize((3000, 3000), Image.Resampling.LANCZOS)

    dst = Path(dst_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix.lower() == ".png":
        out_im.save(str(dst), format="PNG")
    else:
        out_im.save(str(dst), format="JPEG", quality=95, subsampling=0)
    return out_im.size


def validate_cover_art(image_path: str | Path) -> Dict[str, object]:
    """Inspect cover image file against DistroKid & TuneCore 3000x3000 RGB requirements."""
    if not image_path or not Path(image_path).exists():
        return {
            "ok": False,
            "width": 0,
            "height": 0,
            "mode": "",
            "detail": "Missing cover art (3000×3000 RGB JPG/PNG required)",
        }
    p = Path(image_path)
    ext = p.suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png"):
        return {
            "ok": False,
            "width": 0,
            "height": 0,
            "mode": "",
            "detail": f"Unsupported format '{ext}' (use .jpg or .png)",
        }
    try:
        with Image.open(str(p)) as im:
            w, h = im.size
            mode = im.mode
        is_square = w == h
        size_ok = w >= 3000 and h >= 3000
        rgb_ok = mode == "RGB"
        ok = is_square and size_ok and rgb_ok
        if ok:
            detail = f"Verified {w}×{h} px RGB ({p.name})"
        else:
            reasons = []
            if not is_square:
                reasons.append(f"non-square {w}×{h}")
            if not size_ok:
                reasons.append(f"{w}×{h} < 3000×3000 px")
            if not rgb_ok:
                reasons.append(f"color mode {mode} (must be RGB)")
            detail = "Needs resize/fix: " + ", ".join(reasons)
        return {"ok": ok, "width": w, "height": h, "mode": mode, "detail": detail}
    except Exception as exc:
        return {"ok": False, "width": 0, "height": 0, "mode": "", "detail": f"Unreadable image: {exc}"}


def inspect_audio_file_quick(audio_path: str | Path) -> Dict[str, object]:
    """Fast header check for WAV/FLAC/MP3 track attachment."""
    if not audio_path or not Path(audio_path).exists():
        return {"exists": False, "is_wav": False, "detail": "No audio file attached"}
    p = Path(audio_path)
    ext = p.suffix.lower()
    if ext == ".wav":
        try:
            with wave.open(str(p), "rb") as wf:
                ch = wf.getnchannels()
                sw = wf.getsampwidth() * 8
                sr = wf.getframerate()
                frames = wf.getnframes()
                dur = frames / float(max(1, sr))
            ok = ch == 2 and sr in (44100, 48000, 88200, 96000) and sw in (16, 24)
            return {
                "exists": True,
                "is_wav": True,
                "store_ready": ok,
                "channels": ch,
                "bit_depth": sw,
                "sample_rate": sr,
                "duration_sec": dur,
                "detail": f"{sw}-bit {sr/1000:.1f}kHz {'Stereo' if ch == 2 else 'Mono'} WAV ({dur:.1f}s)",
            }
        except Exception:
            pass
    size_mb = p.stat().st_size / (1024 * 1024)
    return {
        "exists": True,
        "is_wav": ext == ".wav",
        "store_ready": ext in (".wav", ".flac"),
        "duration_sec": 180.0,
        "detail": f"{ext.upper().lstrip('.')} ({size_mb:.1f} MB) — Auto-Master converts to 24-bit WAV",
    }


class DistroPreflightValidator:
    """Validates Single & Album release metadata, formatting, audio, cover art, lyrics, and 100% splits."""

    @staticmethod
    def classify_release_format(track_count: int, mode: str = "single") -> str:
        if mode == "single" or track_count <= 1:
            return "Single (1 Track)"
        if track_count <= 6:
            return f"EP ({track_count} Tracks)"
        return f"Full Album ({track_count} Tracks)"

    @classmethod
    def validate_release(cls, project: Dict[str, object]) -> Dict[str, object]:
        mode = str(project.get("release_mode", "single")).lower()
        platform = str(project.get("platform", "DistroKid"))
        artist = str(project.get("artist_name", "")).strip()
        release_title = str(project.get("release_title", "")).strip()
        legal_first = str(project.get("songwriter_first", "")).strip()
        legal_last = str(project.get("songwriter_last", "")).strip()
        genre = str(project.get("primary_genre", "")).strip()
        cover_path = str(project.get("cover_path", "")).strip()
        tracks: List[Dict[str, object]] = list(project.get("tracks", []))
        splits: List[Dict[str, object]] = list(project.get("splits", []))

        active_tracks = tracks[:1] if (mode == "single" and len(tracks) > 1) else tracks
        checks: List[Dict[str, object]] = []

        # 1. Release Format & Track Count
        if mode == "single":
            t_ok = len(active_tracks) == 1
            checks.append({
                "label": "Release Format (Single Song)",
                "ok": t_ok,
                "detail": "1 Track configured for Single release" if t_ok else "Add 1 song to release as a Single",
            })
        else:
            t_ok = 2 <= len(active_tracks) <= 30
            fmt_label = cls.classify_release_format(len(active_tracks), "album")
            checks.append({
                "label": f"Release Format ({fmt_label})",
                "ok": t_ok,
                "detail": f"{len(active_tracks)} tracks queued for {platform} multi-track upload"
                if t_ok else f"Album/EP requires 2–30 tracks (currently {len(active_tracks)})",
            })

        # 2. Store-Compliant Artist & Title Formatting (No ALL CAPS or 'Mastered' suffixes)
        rel_warn = has_store_title_warning(release_title)
        tr_warns = [
            f"#{i}: {has_store_title_warning(str(tr.get('title', '')))}"
            for i, tr in enumerate(active_tracks, 1)
            if has_store_title_warning(str(tr.get("title", "")))
        ]
        title_ok = (
            bool(artist)
            and bool(release_title)
            and release_title.lower() not in ("untitled", "track 1", "song 1")
            and rel_warn is None
            and len(tr_warns) == 0
        )
        if title_ok:
            t_detail = f"{artist} — {release_title} (Apple/Spotify Title Case OK)"
        elif rel_warn:
            t_detail = rel_warn
        elif tr_warns:
            t_detail = tr_warns[0]
        else:
            t_detail = "Enter Primary Artist and valid Release/Album Title"
        checks.append({
            "label": "Store Title Formatting Shield",
            "ok": title_ok,
            "detail": t_detail,
        })

        # 3. Real Legal Songwriter Name
        sw_ok = len(legal_first) >= 2 and len(legal_last) >= 2
        checks.append({
            "label": "Legal Songwriter Name (First + Last)",
            "ok": sw_ok,
            "detail": f"{legal_first} {legal_last} (Store Verified)"
            if sw_ok else f"{platform} requires real legal First & Last Name for Songwriter (no stage names)",
        })

        # 4. 3000x3000 RGB Cover Art
        cov_info = validate_cover_art(cover_path)
        checks.append({
            "label": "3000×3000 RGB Cover Artwork",
            "ok": bool(cov_info["ok"]),
            "detail": str(cov_info["detail"]),
        })

        # 5. Audio Files Attached & WAV Ready
        if active_tracks:
            attached_count = sum(1 for tr in active_tracks if tr.get("audio_path") and Path(str(tr["audio_path"])).exists())
            wav_ready_count = sum(
                1 for tr in active_tracks
                if inspect_audio_file_quick(str(tr.get("audio_path", ""))).get("store_ready", False)
            )
            audio_ok = attached_count == len(active_tracks) and len(active_tracks) > 0
            if audio_ok and wav_ready_count == len(active_tracks):
                aud_detail = f"All {len(active_tracks)}/{len(active_tracks)} tracks attached as lossless Stereo WAV/FLAC"
            elif audio_ok:
                aud_detail = f"{attached_count}/{len(active_tracks)} audio files attached (Staging converts all to 24-bit WAV)"
            else:
                aud_detail = f"{attached_count}/{len(active_tracks)} tracks have audio files attached"
            checks.append({
                "label": "Track Audio Masters (24-bit WAV)",
                "ok": audio_ok,
                "detail": aud_detail,
            })
        else:
            checks.append({
                "label": "Track Audio Masters (24-bit WAV)",
                "ok": False,
                "detail": "No tracks in tracklist yet",
            })

        # 6. Clean Store Lyrics Check
        raw_bracket_tracks = []
        for idx, tr in enumerate(active_tracks, 1):
            lyr = str(tr.get("lyrics", "")).strip()
            if lyr and ("[" in lyr or "]" in lyr):
                raw_bracket_tracks.append(idx)
        lyrics_ok = len(raw_bracket_tracks) == 0
        checks.append({
            "label": "Apple Music / Spotify Clean Lyrics",
            "ok": lyrics_ok,
            "detail": "Zero forbidden [Section] or [Chord] tags in track lyrics"
            if lyrics_ok else f"Track(s) {raw_bracket_tracks} contain [Tags] — click 'Clean Lyrics' or Step 1",
        })

        # 7. Royalty Splits Total = 100% (if splits provided) & Genre
        if splits:
            total_pct = round(sum(float(s.get("share_pct", 0.0) or 0.0) for s in splits), 2)
            splits_ok = abs(total_pct - 100.0) < 0.05 and bool(genre)
            sp_detail = (
                f"Genre: {genre} | Royalty Splits: {total_pct:.0f}% across {len(splits)} collaborator(s)"
                if splits_ok
                else f"Royalty Splits total {total_pct:.1f}% (must equal 100%)"
            )
        else:
            splits_ok = bool(genre)
            sp_detail = f"Genre: {genre} | Language: {project.get('language', 'English')} | 100% Primary Artist"

        upc_val = re.sub(r"\D", "", str(project.get("upc", "") or "").strip())
        if upc_val and len(upc_val) not in (12, 13):
            splits_ok = False
            sp_detail = f"UPC/EAN '{upc_val}' must be 12 or 13 digits (or leave blank for free store UPC)"

        checks.append({
            "label": "Genre, UPC & Royalty Splits (100%)",
            "ok": splits_ok,
            "detail": sp_detail,
        })

        # 8. Apple Music Mandatory Performer & Producer Credits (DistroKid Requirement)
        perf_role = str(project.get("performer_role", "Vocals") or "Vocals").strip()
        perf_name = str(project.get("performer_name", "") or artist or f"{legal_first} {legal_last}".strip()).strip()
        prod_role = str(project.get("producer_role", "Producer") or "Producer").strip()
        prod_name = str(project.get("producer_name", "") or f"{legal_first} {legal_last}".strip() or artist).strip()
        am_ok = bool(perf_role and perf_name and prod_role and prod_name)
        checks.append({
            "label": "Apple Music Credits (Performer + Producer)",
            "ok": am_ok,
            "detail": f"Performer: {perf_name} ({perf_role}) | Producer: {prod_name} ({prod_role})"
            if am_ok else "Enter Performer & Producer credit names/roles for Apple Music delivery",
        })

        passed_count = sum(1 for c in checks if c["ok"])
        score = int(round((passed_count / max(1, len(checks))) * 100))
        all_passed = passed_count == len(checks)

        lines = [
            f"=== {platform.upper()} PRE-FLIGHT QC ({cls.classify_release_format(len(active_tracks), mode)}) — {score}/100 ==="
        ]
        for c in checks:
            mark = "✅ PASS" if c["ok"] else "⚠️ FIX "
            lines.append(f"{mark} | {c['label']}: {c['detail']}")

        return {
            "score": score,
            "passed": all_passed,
            "checks": checks,
            "summary_text": "\n".join(lines),
            "format_label": cls.classify_release_format(len(active_tracks), mode),
        }


class DistroStagePackager:
    """
    Exports a complete, organized Single or Album upload staging folder:
    - Exact 3000x3000 RGB Cover_Art_3000x3000.jpg
    - Promo_Assets/Spotify_Canvas_Vertical_1080x1920.jpg + Social_Launch_Copy.txt
    - Sequentially numbered 24-bit 44.1kHz -14 LUFS Stereo WAV masters (01 - Title.wav ...)
    - Clean plain-text Store Lyrics (.txt) + Synced Karaoke (.lrc)
    - Royalty_Splits_Sheet.csv + TuneCore_and_DistroKid_Tracklist.csv + Release_Manifest.json
    """

    @staticmethod
    def _safe_filename(text: str, fallback: str = "Untitled") -> str:
        cleaned = re.sub(r'[<>:"/\\|?*]+', "", (text or "").strip())
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" .")
        return cleaned[:80] if cleaned else fallback

    @classmethod
    def build_staged_release(
        cls,
        project: Dict[str, object],
        output_root: Optional[str | Path] = None,
        auto_master_wav: bool = True,
        export_promo_canvas: bool = True,
    ) -> Dict[str, object]:
        root = Path(output_root) if output_root else (Path.home() / ".lyric_ai_writer" / "distro_releases")
        root.mkdir(parents=True, exist_ok=True)

        mode = str(project.get("release_mode", "single")).lower()
        platform = str(project.get("platform", "DistroKid"))
        artist = str(project.get("artist_name", "")).strip() or "Independent Artist"
        release_title = format_store_compliant_title(str(project.get("release_title", "")).strip() or "Untitled Release")
        tracks_raw: List[Dict[str, object]] = list(project.get("tracks", []))
        active_tracks = tracks_raw[:1] if (mode == "single" and len(tracks_raw) >= 1) else tracks_raw

        if not active_tracks:
            active_tracks = [{
                "title": release_title,
                "audio_path": "",
                "lyrics": "",
                "hook_start": "00:42",
                "explicit": bool(project.get("explicit", False)),
                "instrumental": False,
                "isrc": "",
            }]

        folder_slug = f"{cls._safe_filename(artist)} - {cls._safe_filename(release_title)}"
        stage_dir = root / folder_slug
        audio_dir = stage_dir / "Audio_WAV_24bit"
        lyrics_dir = stage_dir / "Store_Lyrics_Clean"
        lrc_dir = stage_dir / "Synced_Karaoke_LRC"
        promo_dir = stage_dir / "Promo_Assets"
        for d in (stage_dir, audio_dir, lyrics_dir, lrc_dir, promo_dir):
            d.mkdir(parents=True, exist_ok=True)

        # 1. Prepare 3000x3000 RGB Store-Compliant Cover Art
        cover_dst = stage_dir / "Cover_Art_3000x3000.jpg"
        src_cover = str(project.get("cover_path", "")).strip()
        cover_style = str(project.get("cover_style", "cyberpunk_neon"))
        if src_cover and Path(src_cover).exists():
            cov_check = validate_cover_art(src_cover)
            if cov_check["ok"] and Path(src_cover).suffix.lower() in (".jpg", ".jpeg"):
                if Path(src_cover).resolve() != cover_dst.resolve():
                    shutil.copy2(src_cover, cover_dst)
            else:
                normalize_image_to_store_3000(src_cover, cover_dst)
        else:
            generate_store_cover_3000(
                title=release_title,
                artist=artist,
                style_key=cover_style,
                output_path=cover_dst,
            )

        # Optional 9:16 Vertical Canvas for Spotify Canvas / TikTok / Reels / Shorts
        canvas_dst = promo_dir / "Spotify_Canvas_Vertical_1080x1920.jpg"
        if export_promo_canvas:
            generate_vertical_canvas_1080x1920(
                title=release_title,
                artist=artist,
                style_key=cover_style,
                output_path=canvas_dst,
            )

        # 2. Export Numbered 24-bit WAV Masters + Clean Lyrics + Synced LRC + Hook Start Time
        exported_tracks: List[Dict[str, object]] = []
        for idx, tr in enumerate(active_tracks, 1):
            raw_tr_title = str(tr.get("title", "")).strip() or (release_title if len(active_tracks) == 1 else f"Song {idx}")
            tr_title = format_store_compliant_title(raw_tr_title, str(tr.get("featured_artist", "")))
            safe_tr = cls._safe_filename(tr_title, f"Song_{idx:02d}")
            wav_name = f"{idx:02d} - {safe_tr}.wav"
            wav_dst = audio_dir / wav_name

            src_audio = str(tr.get("audio_path", "")).strip()
            dur_sec = 180.0
            audio_exported = ""
            if src_audio and Path(src_audio).exists():
                info = inspect_audio_file_quick(src_audio)
                dur_sec = float(info.get("duration_sec", 180.0) or 180.0)
                if auto_master_wav:
                    res = AudioMasteringEngine.process_master(
                        input_path=src_audio,
                        output_path=str(wav_dst),
                        target_preset="All 25 Distributors Universal (-14.0 LUFS)",
                        auto_trim=True,
                        de_ai_filter=True,
                        de_harsh_amount=78.0,
                        de_box_amount=80.0,
                        de_esser_amount=62.0,
                        harmonic_exciter=40.0,
                        human_voice_warmth=72.0,
                        human_voice_de_metallic=82.0,
                        tube_mic_saturation=42.0,
                        linear_phase_eq=True,
                        bit_depth="24-bit",
                    )
                    dur_sec = float(res.get("duration", res.get("duration_sec", dur_sec)) or dur_sec)
                    audio_exported = str(wav_dst)
                else:
                    shutil.copy2(src_audio, wav_dst)
                    audio_exported = str(wav_dst)

            hook_mmss = str(tr.get("hook_start", "")).strip() or detect_hook_start_timestamp(
                audio_exported or src_audio,
                str(tr.get("lyrics", "")),
            )
            clean_lyr = clean_lyrics_for_stores(str(tr.get("lyrics", "")))
            lyr_path = lyrics_dir / f"{idx:02d} - {safe_tr}.txt"
            lrc_path = lrc_dir / f"{idx:02d} - {safe_tr}.lrc"
            lyr_path.write_text(clean_lyr, encoding="utf-8")
            lrc_path.write_text(
                generate_synced_lrc(clean_lyr, duration_sec=dur_sec, title=tr_title, artist=artist),
                encoding="utf-8",
            )

            exported_tracks.append({
                "track_number": idx,
                "title": tr_title,
                "featured_artist": str(tr.get("featured_artist", "")).strip(),
                "hook_start": hook_mmss,
                "wav_path": audio_exported,
                "clean_lyrics_path": str(lyr_path),
                "lrc_path": str(lrc_path),
                "clean_lyrics": clean_lyr,
                "explicit": bool(tr.get("explicit", project.get("explicit", False))),
                "instrumental": bool(tr.get("instrumental", False)),
                "isrc": str(tr.get("isrc", "")).strip(),
            })

        # 3. Write TuneCore / DistroKid Tracklist CSV Sheet (with Hook Start Time!)
        csv_path = stage_dir / "TuneCore_and_DistroKid_Tracklist.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as cf:
            writer = csv.writer(cf)
            writer.writerow([
                "Release_Format",
                "Platform",
                "Release_Title",
                "Primary_Artist",
                "Track_Number",
                "Track_Title",
                "TikTok_Preview_Hook_Start",
                "Featured_Artist",
                "Songwriter_Legal_First",
                "Songwriter_Legal_Last",
                "Primary_Genre",
                "Language",
                "Release_Date",
                "Record_Label",
                "Explicit",
                "Instrumental",
                "ISRC",
                "Staged_24bit_WAV",
                "Cover_Art_3000x3000",
            ])
            fmt_name = DistroPreflightValidator.classify_release_format(len(exported_tracks), mode)
            for et in exported_tracks:
                writer.writerow([
                    fmt_name,
                    platform,
                    release_title,
                    artist,
                    et["track_number"],
                    et["title"],
                    et["hook_start"],
                    et["featured_artist"],
                    project.get("songwriter_first", ""),
                    project.get("songwriter_last", ""),
                    project.get("primary_genre", "Pop"),
                    project.get("language", "English"),
                    project.get("release_date", datetime.date.today().isoformat()),
                    project.get("record_label", artist),
                    "Yes" if et["explicit"] else "No",
                    "Yes" if et["instrumental"] else "No",
                    et["isrc"],
                    et["wav_path"],
                    str(cover_dst),
                ])

        # 4. Write Collaborator Royalty Splits CSV (DistroKid Teams / TuneCore Splits)
        splits = list(project.get("splits", []))
        if not splits:
            splits = [{
                "name": f"{project.get('songwriter_first', '')} {project.get('songwriter_last', '')}".strip() or artist,
                "role": "Primary Artist & Songwriter",
                "email": "",
                "share_pct": 100.0,
            }]
        splits_csv_path = stage_dir / "Royalty_Splits_Sheet.csv"
        with open(splits_csv_path, "w", newline="", encoding="utf-8") as sf:
            sw = csv.writer(sf)
            sw.writerow(["Release_Title", "Collaborator_Name", "Role", "Email", "Royalty_Share_Percent"])
            for sp in splits:
                sw.writerow([
                    release_title,
                    sp.get("name", ""),
                    sp.get("role", "Collaborator"),
                    sp.get("email", ""),
                    sp.get("share_pct", 100.0),
                ])

        # 5. Social Pre-Save / Release Day Launch Copy
        social_path = promo_dir / "Social_Launch_Copy.txt"
        genre_tag = re.sub(r"[^a-zA-Z0-9]", "", str(project.get("primary_genre", "NewMusic")))
        social_lines = [
            f"🚀 NEW {'SINGLE' if len(exported_tracks) == 1 else 'ALBUM'} RELEASE COPY — {release_title} by {artist}",
            "=" * 64,
            f"Caption Idea 1 (Release Day):",
            f"'{release_title}' by {artist} is officially streaming everywhere! 🎧✨",
            f"Skip to {exported_tracks[0]['hook_start']} for my favorite chorus drop — save it to your playlist!",
            "",
            f"Hashtags: #NewMusic #{genre_tag} #Spotify #AppleMusic #IndependentArtist",
        ]
        social_path.write_text("\n".join(social_lines) + "\n", encoding="utf-8")

        # 6. Structured JSON Manifest & Upload Checklist
        json_path = stage_dir / "Release_Manifest.json"
        c_year = str(project.get("copyright_year", datetime.date.today().year))
        c_holder = str(project.get("copyright_holder", "")).strip() or str(project.get("record_label", artist)).strip() or artist
        manifest = {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "platform": platform,
            "release_mode": mode,
            "format_label": DistroPreflightValidator.classify_release_format(len(exported_tracks), mode),
            "artist_name": artist,
            "release_title": release_title,
            "songwriter_first": project.get("songwriter_first", ""),
            "songwriter_middle": project.get("songwriter_middle", ""),
            "songwriter_last": project.get("songwriter_last", ""),
            "songwriter_role": project.get("songwriter_role", "Music & lyrics"),
            "primary_genre": project.get("primary_genre", "Pop"),
            "secondary_genre": project.get("secondary_genre", ""),
            "language": project.get("language", "English"),
            "release_date": project.get("release_date", datetime.date.today().isoformat()),
            "previously_released": bool(project.get("previously_released", False)),
            "original_release_date": str(project.get("original_release_date", "")).strip(),
            "record_label": project.get("record_label", artist),
            "copyright_year": c_year,
            "copyright_holder": c_holder,
            "upc": str(project.get("upc", "")).strip(),
            "explicit": bool(project.get("explicit", False)),
            "stores_options": project.get("stores_options", {}),
            "splits": splits,
            "cover_path": str(cover_dst),
            "canvas_vertical_path": str(canvas_dst) if canvas_dst.exists() else "",
            "tracks": exported_tracks,
        }
        json_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

        guide_path = stage_dir / "README_Quick_Upload_Steps.txt"
        guide_lines = [
            f"SMG SUNO STUDIO PRO — {platform.upper()} STAGED RELEASE PACK",
            "=" * 64,
            f"Release Format : {manifest['format_label']}",
            f"Artist Name    : {artist}",
            f"Release Title  : {release_title}",
            f"Songwriter     : {project.get('songwriter_first', '')} {project.get('songwriter_last', '')}",
            f"Cover Art      : {cover_dst.name} (Verified 3000x3000 px RGB)",
            f"Vertical Promo : Promo_Assets/{canvas_dst.name} (1080x1920 Spotify Canvas / Reels)",
            f"Audio Folder   : {audio_dir}",
            "",
            "FAST UPLOAD STEPS IN DISTRO TAB:",
            f"1. Sign into your {platform} account in the right browser pane.",
            "2. Click '⚡ Step 2: Auto-Fill Upload Form' to populate Artist, Title, Genre,",
            "   Release Date, Legal Songwriter, Track Titles & TikTok Preview Hook timestamps.",
            "3. Attach 'Cover_Art_3000x3000.jpg' and numbered WAVs from 'Audio_WAV_24bit'.",
            "4. Review all store checkboxes and click Upload / Publish on the website.",
        ]
        guide_path.write_text("\n".join(guide_lines) + "\n", encoding="utf-8")

        return {
            "stage_dir": str(stage_dir),
            "cover_path": str(cover_dst),
            "canvas_path": str(canvas_dst) if canvas_dst.exists() else "",
            "audio_dir": str(audio_dir),
            "lyrics_dir": str(lyrics_dir),
            "lrc_dir": str(lrc_dir),
            "promo_dir": str(promo_dir),
            "csv_path": str(csv_path),
            "splits_csv_path": str(splits_csv_path),
            "social_path": str(social_path),
            "json_path": str(json_path),
            "guide_path": str(guide_path),
            "tracks": exported_tracks,
            "manifest": manifest,
        }


class DistroAutoFillBuilder:
    """
    Builds transparent React/DOM native-setter JavaScript to assist filling
    DistroKid and TuneCore Single & Album release upload forms in the embedded QWebEngineView.
    Supports native selects, React listboxes, radio groups, store checkboxes, split MM/SS
    preview clips, P/C copyright lines, UPC, and dynamic multi-track album expansion.
    Never interacts with login, password, 2FA, CAPTCHA, or anti-bot elements.
    """

    @staticmethod
    def build_autofill_js(platform: str, project: Dict[str, object]) -> str:
        mode = str(project.get("release_mode", "single")).lower()
        tracks_all = list(project.get("tracks", []))
        tracks = tracks_all[:1] if (mode == "single" and len(tracks_all) >= 1) else tracks_all

        raw_genre = str(project.get("primary_genre", "Pop")).strip()
        raw_sec_genre = str(project.get("secondary_genre", "")).strip()
        raw_lang = str(project.get("language", "English")).strip()
        artist = str(project.get("artist_name", "")).strip()
        sw_first = str(project.get("songwriter_first", "")).strip()
        sw_last = str(project.get("songwriter_last", "")).strip()
        legal_full = f"{sw_first} {sw_last}".strip()
        perf_role = str(project.get("performer_role", "") or "Vocals").strip()
        perf_name = str(project.get("performer_name", "") or artist or legal_full).strip()
        prod_role = str(project.get("producer_role", "") or "Producer").strip()
        prod_name = str(project.get("producer_name", "") or legal_full or artist).strip()
        record_label = str(project.get("record_label", "")).strip() or artist
        c_holder = str(project.get("copyright_holder", "")).strip() or record_label or artist

        track_payload = []
        for idx, tr in enumerate(tracks, 1):
            hk = str(tr.get("hook_start", "00:42")).strip() or "00:42"
            parts = hk.split(":")
            hk_min = str(int(parts[0])) if len(parts) == 2 and parts[0].isdigit() else "0"
            hk_sec = str(int(parts[1])) if len(parts) == 2 and parts[1].isdigit() else "42"
            is_inst = bool(tr.get("instrumental", False))
            tr_perf_role = str(tr.get("performer_role", "") or perf_role).strip()
            if is_inst and tr_perf_role.lower() in ("vocals", "lead vocals", "backing vocals", ""):
                tr_perf_role = "Programming"
            track_payload.append({
                "index": idx,
                "title": str(tr.get("title", "")).strip() or f"Song {idx}",
                "hookStart": hk,
                "hookMin": hk_min,
                "hookSec": hk_sec,
                "featured": str(tr.get("featured_artist", "")).strip(),
                "explicit": bool(tr.get("explicit", project.get("explicit", False))),
                "instrumental": is_inst,
                "isrc": str(tr.get("isrc", "")).strip(),
                "performerRole": tr_perf_role,
                "performerName": str(tr.get("performer_name", "") or perf_name).strip(),
                "producerRole": str(tr.get("producer_role", "") or prod_role).strip(),
                "producerName": str(tr.get("producer_name", "") or prod_name).strip(),
                "lyrics": clean_lyrics_for_stores(str(tr.get("lyrics", ""))),
            })

        payload = {
            "platform": platform,
            "releaseMode": mode,
            "trackCount": max(1, len(tracks)),
            "artistName": artist,
            "releaseTitle": str(project.get("release_title", "")).strip(),
            "songwriterFirst": sw_first,
            "songwriterMiddle": str(project.get("songwriter_middle", "")).strip(),
            "songwriterLast": sw_last,
            "songwriterRole": str(project.get("songwriter_role", "Music & lyrics")).strip(),
            "performerRole": perf_role,
            "performerName": perf_name,
            "producerRole": prod_role,
            "producerName": prod_name,
            "primaryGenre": map_genre_for_platform(raw_genre, platform) or raw_genre,
            "secondaryGenre": map_genre_for_platform(raw_sec_genre, platform),
            "language": map_language_for_platform(raw_lang, platform),
            "releaseDate": str(project.get("release_date", "")).strip(),
            "previouslyReleased": bool(project.get("previously_released", False)),
            "originalReleaseDate": str(project.get("original_release_date", "")).strip(),
            "recordLabel": record_label,
            "upc": str(project.get("upc", "")).strip(),
            "spotifyUri": str(project.get("spotify_uri", "")).strip(),
            "appleUrl": str(project.get("apple_url", "")).strip(),
            "copyrightYear": str(project.get("copyright_year", datetime.date.today().year)).strip(),
            "copyrightHolder": c_holder,
            "explicit": bool(project.get("explicit", False)),
            "storesOptions": project.get("stores_options", {}),
            "splits": list(project.get("splits", [])),
            "stageDir": str(project.get("stage_dir", "")).strip(),
            "tracks": track_payload,
        }
        payload_json = json.dumps(payload, ensure_ascii=False)

        return f"""
(function() {{
    const DATA = {payload_json};

    // Safety guard: never run on login / sign-in / verification gates
    const urlLower = (window.location.href || '').toLowerCase();
    if (urlLower.includes('/signin') || urlLower.includes('/sign-in') || urlLower.includes('/login') || urlLower.includes('challenge') || urlLower.includes('sso.')) {{
        return {{ ok: false, reason: 'auth_page', filled: 0 }};
    }}

    function isVisible(el) {{
        if (!el) return false;
        const style = window.getComputedStyle ? window.getComputedStyle(el) : null;
        if (style && (style.visibility === 'hidden' || style.display === 'none' || style.opacity === '0')) return false;
        if (el.offsetParent !== null) return true;
        const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : null;
        return Boolean(rect && (rect.width > 0 || rect.height > 0));
    }}

    function getElHintText(el) {{
        if (!el) return '';
        const labelEl = el.id ? document.querySelector(`label[for="${{CSS.escape(el.id)}}"]`) : null;
        const aria = el.getAttribute('aria-label') || '';
        const ph = el.getAttribute('placeholder') || '';
        const nm = el.getAttribute('name') || '';
        const id = el.id || '';
        const dt = el.getAttribute('data-testid') || '';
        const wrapLbl = el.closest('label') ? (el.closest('label').innerText || el.closest('label').textContent || '') : '';
        let nearLbl = '';
        let p = el.parentElement;
        for (let d = 0; d < 4 && p; d++) {{
            const subCtrlCount = Array.from(p.querySelectorAll('input:not([type="hidden"]), textarea, select, [role="combobox"]'))
                .filter(isVisible).length;
            if (subCtrlCount > 1) break;
            const rowTxt = (p.innerText || p.textContent || '').replace(/\\s+/g, ' ').trim();
            if (rowTxt && rowTxt.length <= 420) {{
                nearLbl = rowTxt;
            }} else {{
                const lblNodes = Array.from(p.querySelectorAll('label, legend, h1, h2, h3, h4, span, p, td, div'))
                    .filter(n => n !== el && !n.contains(el) && n.children.length <= 3);
                const parts = [];
                for (const n of lblNodes) {{
                    const t = (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim();
                    if (t && t.length <= 360) parts.push(t);
                }}
                if (parts.length) nearLbl = parts.slice(0, 4).join(' ');
            }}
            p = p.parentElement;
        }}
        const lbl = labelEl ? (labelEl.innerText || labelEl.textContent || '') : wrapLbl;
        return `${{id}} ${{nm}} ${{dt}} ${{ph}} ${{aria}} ${{lbl}} ${{nearLbl}}`.toLowerCase();
    }}

    function setReactValue(el, val) {{
        if (!el || val === undefined || val === null || val === '') return false;
        if (el.type === 'password' || el.type === 'file' || el.disabled || el.readOnly) return false;
        let finalVal = String(val);
        // Adapt date format when target is <input type="text"> vs <input type="date">
        if (el.type === 'date' && /^\\d{{2}}\\/\\d{{2}}\\/\\d{{4}}$/.test(finalVal)) {{
            const [m, d, y] = finalVal.split('/');
            finalVal = `${{y}}-${{m}}-${{d}}`;
        }} else if (el.type === 'text' && /^\\d{{4}}-\\d{{2}}-\\d{{2}}$/.test(finalVal)) {{
            const ph = (el.getAttribute('placeholder') || '').toLowerCase();
            if (ph.includes('mm/dd/yyyy')) {{
                const [y, m, d] = finalVal.split('-');
                finalVal = `${{m}}/${{d}}/${{y}}`;
            }}
        }}
        try {{
            if (typeof el.focus === 'function') el.focus();
            const proto = el.tagName === 'TEXTAREA'
                ? window.HTMLTextAreaElement.prototype
                : window.HTMLInputElement.prototype;
            const desc = Object.getOwnPropertyDescriptor(proto, 'value');
            if (el._valueTracker && typeof el._valueTracker.setValue === 'function') {{
                el._valueTracker.setValue('');
            }}
            if (desc && desc.set) {{
                desc.set.call(el, finalVal);
            }} else {{
                el.value = finalVal;
            }}
            try {{
                el.dispatchEvent(new InputEvent('input', {{ bubbles: true, inputType: 'insertText', data: finalVal }}));
            }} catch (_e) {{
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
            }}
            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
            el.dispatchEvent(new Event('blur', {{ bubbles: true }}));
            if (el.style) {{
                el.style.outline = '2px solid #10b981';
                el.style.outlineOffset = '1px';
            }}
            return true;
        }} catch (err) {{
            return false;
        }}
    }}

    function setSelectByTextOrValue(sel, targetText) {{
        if (!sel || !targetText) return false;
        const needle = String(targetText).toLowerCase().trim();
        let matched = false;
        for (const opt of Array.from(sel.options || [])) {{
            const ov = String(opt.value || '').toLowerCase().trim();
            const ot = String(opt.text || '').toLowerCase().trim();
            if (ov === needle || ot === needle || ot.startsWith(needle) || ot.includes(needle)) {{
                sel.value = opt.value;
                sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                if (sel.style) sel.style.outline = '2px solid #10b981';
                matched = true;
                break;
            }}
        }}
        return matched;
    }}

    function findInputsByHints(hints, exactWordHints) {{
        const matches = [];
        const nodes = document.querySelectorAll('input:not([type="hidden"]):not([type="password"]):not([type="file"]):not([type="radio"]):not([type="checkbox"]), textarea');
        for (const el of nodes) {{
            if (!isVisible(el)) continue;
            const hay = getElHintText(el);
            if (/\\bsearch\\b/i.test(hay) && !hints.includes('spotify') && !hints.includes('apple')) continue;
            if (hints.some(h => hay.includes(h))) {{
                matches.push(el);
            }} else if (exactWordHints && exactWordHints.some(w => new RegExp(`\\\\b${{w}}\\\\b`, 'i').test(hay))) {{
                matches.push(el);
            }}
        }}
        return matches;
    }}

    function findRadioGroupContainers(groupKeywords) {{
        const radios = Array.from(document.querySelectorAll('input[type="radio"], [role="radio"]')).filter(r => !r.disabled && isVisible(r));
        const seen = [];
        for (const r of radios) {{
            let container = r.parentElement;
            let matchedContainer = null;
            for (let d = 0; d < 5 && container; d++) {{
                const innerRadios = Array.from(container.querySelectorAll('input[type="radio"], [role="radio"]'));
                const otherCtrls = container.querySelectorAll('input:not([type="radio"]):not([type="checkbox"]):not([type="hidden"]), select, textarea');
                const txt = (container.innerText || container.textContent || '').trim().toLowerCase();
                if (otherCtrls.length > 3 || innerRadios.length > 6 || txt.length > 360) break;
                const sameNameCount = r.name ? innerRadios.filter(ir => ir.name === r.name).length : innerRadios.length;
                if (innerRadios.length >= 2 && sameNameCount === innerRadios.length && groupKeywords.some(k => txt.includes(k))) {{
                    matchedContainer = container;
                    break;
                }}
                container = container.parentElement;
            }}
            if (matchedContainer && !seen.includes(matchedContainer)) {{
                seen.push(matchedContainer);
            }}
        }}
        return seen;
    }}

    function clickRadioInContainer(container, answerKeywords) {{
        if (!container) return 0;
        const radios = Array.from(container.querySelectorAll('input[type="radio"], [role="radio"]')).filter(r => !r.disabled);
        let clicked = 0;
        for (const r of radios) {{
            const wrap = r.closest('label');
            const rLbl = (wrap ? (wrap.innerText || wrap.textContent || '') : getElHintText(r)).toLowerCase();
            const rVal = String(r.value || '').toLowerCase();
            const ariaChk = r.getAttribute('aria-checked') === 'true';
            if (answerKeywords.some(a => rLbl.includes(a) || rVal === a)) {{
                if (!r.checked && !ariaChk) {{
                    r.click();
                    r.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    clicked++;
                }}
                break;
            }}
        }}
        return clicked;
    }}

    function clickRadioByPrompt(groupKeywords, answerKeywords, groupIndex) {{
        const groups = findRadioGroupContainers(groupKeywords);
        if (typeof groupIndex === 'number') {{
            return groups[groupIndex] ? clickRadioInContainer(groups[groupIndex], answerKeywords) : 0;
        }}
        let clicked = 0;
        for (const g of groups) clicked += clickRadioInContainer(g, answerKeywords);
        return clicked;
    }}

    function toggleCheckboxEl(cb, wantChecked) {{
        if (!cb || cb.disabled) return false;
        const isChk = cb.tagName === 'INPUT' ? Boolean(cb.checked) : cb.getAttribute('aria-checked') === 'true';
        if (isChk === Boolean(wantChecked)) {{
            if (cb.style && wantChecked) cb.style.outline = '2px solid #10b981';
            return false;
        }}
        cb.click();
        if (cb.tagName === 'INPUT' && Boolean(cb.checked) !== Boolean(wantChecked)) {{
            cb.checked = Boolean(wantChecked);
        }}
        cb.dispatchEvent(new Event('input', {{ bubbles: true }}));
        cb.dispatchEvent(new Event('change', {{ bubbles: true }}));
        if (cb.style) cb.style.outline = '2px solid #10b981';
        return true;
    }}

    function setCheckboxByHints(hints, wantChecked, skipPaidUpsells) {{
        const boxes = Array.from(document.querySelectorAll('input[type="checkbox"], [role="checkbox"]')).filter(isVisible);
        let changed = 0;
        for (const cb of boxes) {{
            const hay = getElHintText(cb);
            if (skipPaidUpsells && (/\\$\\s*\\d|\\/yr|per year|maximizer|legacy|shazam|siri|loudness|social pack/i.test(hay) || /promo services|fake stream|why'd you upload|recorded this music|other artist|distribution agreement|important checkboxes/i.test(hay))) {{
                continue;
            }}
            if (hints.some(h => hay.includes(h))) {{
                if (toggleCheckboxEl(cb, wantChecked)) changed++;
            }}
        }}
        return changed;
    }}

    function checkMandatoryDistroCheckboxes() {{
        let changed = 0;
        // 1. Explicit matches for all 5 DistroKid 'Important checkboxes (mandatory)' & TuneCore terms
        const mandatoryClauses = [
            ['youtube music', "why'd you upload", 'mkay', 'uploaded my music to youtube'],
            ['promo services', 'guarantee streams', 'fake stream', 'put your music at risk'],
            ['recorded this music', 'authorized to sell', 'collect all royalties'],
            ["other artist's name", 'other artist', 'without their approval', 'not using any other'],
            ['distribution agreement', 'agree to the terms', 'read and agree', 'terms of service'],
        ];
        for (const clauseHints of mandatoryClauses) {{
            changed += setCheckboxByHints(clauseHints, true);
        }}
        // 2. Also scan any dedicated 'Important checkboxes (mandatory)' section block directly
        const hdrNodes = Array.from(document.querySelectorAll('h1, h2, h3, h4, h5, legend, div, span, p, b, strong'))
            .filter(el => {{
                const t = (el.innerText || el.textContent || '').trim().toLowerCase();
                return el.children.length <= 2 && t.length <= 90 && (t.includes('important checkboxes') || t.includes('mandatory checkboxes'));
            }});
        for (const hdr of hdrNodes) {{
            let sec = hdr.parentElement;
            for (let up = 0; up < 3 && sec; up++) {{
                const cbs = Array.from(sec.querySelectorAll('input[type="checkbox"], [role="checkbox"]')).filter(isVisible);
                if (cbs.length >= 2 && cbs.length <= 10) {{
                    for (const cb of cbs) {{
                        if (toggleCheckboxEl(cb, true)) changed++;
                    }}
                    break;
                }}
                sec = sec.parentElement;
            }}
        }}
        return changed;
    }}

    function selectReactCombobox(labelHints, valueText) {{
        if (!valueText) return false;
        const needle = String(valueText).toLowerCase().trim();
        const triggers = Array.from(document.querySelectorAll('[role="combobox"], button[aria-haspopup="listbox"], [data-testid*="select"]')).filter(isVisible);
        for (const tr of triggers) {{
            const hay = getElHintText(tr);
            if (!labelHints.some(h => hay.includes(h))) continue;
            const curTxt = (tr.innerText || tr.textContent || tr.value || '').toLowerCase().trim();
            if (curTxt === needle || curTxt.includes(needle)) {{
                if (tr.style) tr.style.outline = '2px solid #10b981';
                return true;
            }}
            const PtrEv = typeof window.PointerEvent === 'function' ? window.PointerEvent : window.MouseEvent;
            tr.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
            tr.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
            if (typeof tr.click === 'function') tr.click();
            if (tr.tagName === 'INPUT') {{
                setReactValue(tr, valueText);
            }}
            const opts = Array.from(document.querySelectorAll('[role="option"], [role="listbox"] li, [data-radix-collection-item], ul[role="menu"] li')).filter(isVisible);
            const hit = opts.find(o => {{
                const ot = (o.innerText || o.textContent || '').toLowerCase().trim();
                return ot === needle || ot.startsWith(needle) || ot.includes(needle);
            }});
            if (hit) {{
                hit.click();
                if (tr.style) tr.style.outline = '2px solid #10b981';
                return true;
            }}
        }}
        return false;
    }}

    let filledCount = 0;

    // 1. DistroKid Song Count Selector (#howManySongs or select with '1 song', '2 songs'...)
    const allSelects = Array.from(document.querySelectorAll('select')).filter(isVisible);
    for (const sel of allSelects) {{
        const idNm = `${{sel.id}} ${{sel.name}}`.toLowerCase();
        const firstOptText = sel.options && sel.options.length ? sel.options[0].text.toLowerCase() : '';
        if (idNm.includes('howmany') || idNm.includes('numsongs') || idNm.includes('song_count') || firstOptText.includes('song')) {{
            if (setSelectByTextOrValue(sel, String(DATA.trackCount))) {{
                filledCount++;
                break;
            }}
        }}
    }}

    function populateFieldsPass() {{
        let passFilled = 0;

        // Primary Artist / Band Name
        const artistEls = findInputsByHints(['artist/band', 'artist name', 'primary artist', 'band name', 'artistname']);
        if (artistEls.length && setReactValue(artistEls[0], DATA.artistName)) passFilled++;

        // Release / Album / Single Title
        const albumEls = findInputsByHints(['album title', 'release title', 'album name', 'ep title', 'single title', 'albumtitle']);
        let usedAlbumEl = null;
        if (albumEls.length && setReactValue(albumEls[0], DATA.releaseTitle)) {{
            usedAlbumEl = albumEls[0];
            passFilled++;
        }}

        // Record Label & Mandatory Copyright (C) / (P) Lines (TuneCore + DistroKid)
        if (DATA.recordLabel) {{
            const labelEls = findInputsByHints(['record label', 'label name', 'custom label', 'recordlabel']);
            for (const el of labelEls.slice(0, 2)) {{
                if (setReactValue(el, DATA.recordLabel)) passFilled++;
            }}
        }}
        if (DATA.copyrightHolder) {{
            const copyOwnerEls = findInputsByHints(['copyright holder', 'copyright owner', 'p line', 'c line', 'phonogram', 'rights holder', 'c_holder', 'p_holder']);
            copyOwnerEls.forEach(el => {{ if (setReactValue(el, DATA.copyrightHolder)) passFilled++; }});
        }}
        if (DATA.copyrightYear) {{
            const copyYearEls = findInputsByHints(['copyright year', 'p year', 'c year', 'copyrightyear']);
            copyYearEls.forEach(el => {{ if (setReactValue(el, DATA.copyrightYear)) passFilled++; }});
        }}

        // Optional UPC / EAN (leave empty when blank for free store assignment!)
        if (DATA.upc) {{
            const upcEls = findInputsByHints(['upc', 'ean', 'barcode']);
            if (upcEls.length && setReactValue(upcEls[0], DATA.upc)) passFilled++;
        }}

        // Previously Released? + Original Release Date
        passFilled += clickRadioByPrompt(
            ['previously released', 'released before'],
            DATA.previouslyReleased ? ['yes'] : ['no']
        );
        if (DATA.previouslyReleased && DATA.originalReleaseDate) {{
            const origDtEls = findInputsByHints(['original release', 'original date']);
            if (origDtEls.length && setReactValue(origDtEls[0], DATA.originalReleaseDate)) passFilled++;
        }}

        // Release Date
        if (DATA.releaseDate) {{
            const dateEls = findInputsByHints(['release date', 'releasedate', 'sales start']);
            if (dateEls.length && setReactValue(dateEls[0], DATA.releaseDate)) passFilled++;
        }}

        // Optional Spotify URI / Apple Music Artist URL
        if (DATA.spotifyUri) {{
            const spEls = findInputsByHints(['spotify', 'artist uri']);
            if (spEls.length && setReactValue(spEls[0], DATA.spotifyUri)) passFilled++;
        }}
        if (DATA.appleUrl) {{
            const apEls = findInputsByHints(['apple music', 'itunes']);
            if (apEls.length && setReactValue(apEls[0], DATA.appleUrl)) passFilled++;
        }}

        // Genre, Secondary Genre & Language (Native <select> + TuneCore React Combobox)
        const selectsNow = Array.from(document.querySelectorAll('select')).filter(isVisible);
        let genreFilled = 0;
        let langFilled = false;
        for (const sel of selectsNow) {{
            const meta = `${{sel.id}} ${{sel.name}} ${{sel.getAttribute('aria-label') || ''}}`.toLowerCase();
            if (meta.includes('language') || meta.includes('lang')) {{
                if (setSelectByTextOrValue(sel, DATA.language)) {{ passFilled++; langFilled = true; }}
            }} else if (meta.includes('genre')) {{
                if (genreFilled === 0 && DATA.primaryGenre && setSelectByTextOrValue(sel, DATA.primaryGenre)) {{
                    genreFilled++;
                    passFilled++;
                }} else if (genreFilled === 1 && DATA.secondaryGenre && setSelectByTextOrValue(sel, DATA.secondaryGenre)) {{
                    genreFilled++;
                    passFilled++;
                }}
            }}
        }}
        if (genreFilled === 0 && DATA.primaryGenre && selectReactCombobox(['primary genre', 'genre'], DATA.primaryGenre)) passFilled++;
        if (DATA.secondaryGenre && selectReactCombobox(['secondary genre', 'subgenre'], DATA.secondaryGenre)) passFilled++;
        if (!langFilled && DATA.language && selectReactCombobox(['language'], DATA.language)) passFilled++;

        // Store Options Checkboxes (Stores / TikTok / YouTube Content ID / Mandatory Agreements)
        if (DATA.storesOptions) {{
            if (DATA.storesOptions.all_streaming_stores) {{
                passFilled += setCheckboxByHints(['spotify', 'apple music', 'youtube music', 'amazon music', 'tidal', 'deezer', 'itunes'], true, true);
            }}
            if (DATA.storesOptions.social_viral_pack !== undefined) {{
                passFilled += setCheckboxByHints(['tiktok', 'snapchat', 'instagram', 'reels', 'social'], DATA.storesOptions.social_viral_pack);
            }}
            if (DATA.storesOptions.youtube_content_id !== undefined) {{
                passFilled += setCheckboxByHints(['content id', 'youtube money', 'social video'], DATA.storesOptions.youtube_content_id);
            }}
            if (DATA.storesOptions.accept_mandatory_terms !== false) {{
                passFilled += checkMandatoryDistroCheckboxes();
            }}
        }}

        // Track Titles (1..N) — exclude Album/Release Title element so Track 1 isn't conflated with Album Title
        const rawTrackTitleEls = findInputsByHints(['track title', 'song title', 'track name', 'title of song', 'songtitle'], ['title']);
        const trackTitleEls = (usedAlbumEl && (DATA.releaseMode === 'album' || rawTrackTitleEls.length > DATA.tracks.length))
            ? rawTrackTitleEls.filter(el => el !== usedAlbumEl)
            : rawTrackTitleEls;
        if (trackTitleEls.length) {{
            DATA.tracks.forEach((tr, idx) => {{
                if (idx < trackTitleEls.length && setReactValue(trackTitleEls[idx], tr.title)) {{
                    passFilled++;
                }}
            }});
        }}

        // Track-level Explicit & Instrumental radio controls (Single & all Album tracks)
        DATA.tracks.forEach((tr, idx) => {{
            passFilled += clickRadioByPrompt(['explicit'], tr.explicit ? ['yes'] : ['no'], idx);
            passFilled += clickRadioByPrompt(['instrumental', 'contain lyrics'], tr.instrumental ? ['instrumental', 'yes'] : ['lyrics', 'no'], idx);
        }});

        // DistroKid Preview Clip Radio + Split MM / SS Dropdowns + Text Fallback
        passFilled += clickRadioByPrompt(['good part', 'preview clip'], ['specify', 'let me choose', 'yes']);
        const hookEls = findInputsByHints(['preview', 'clip start', 'tiktok', 'start time', 'previewstart']);
        const minSelects = selectsNow.filter(s => (`${{s.id}} ${{s.name}} ${{getElHintText(s)}}`).includes('min'));
        const secSelects = selectsNow.filter(s => (`${{s.id}} ${{s.name}} ${{getElHintText(s)}}`).includes('sec'));
        DATA.tracks.forEach((tr, idx) => {{
            if (idx < minSelects.length && setSelectByTextOrValue(minSelects[idx], tr.hookMin)) passFilled++;
            if (idx < secSelects.length && setSelectByTextOrValue(secSelects[idx], tr.hookSec)) passFilled++;
            if (tr.hookStart && idx < hookEls.length && setReactValue(hookEls[idx], tr.hookStart)) passFilled++;
        }});

        // Songwriter Role & Real Legal First / Middle / Last Name (all tracks; skip Performer/Producer credit selects)
        passFilled += clickRadioByPrompt(['songwriter', 'wrote this song'], ['music & lyrics', 'music and lyrics', 'both']);
        selectsNow.forEach(sel => {{
            const meta = `${{sel.id}} ${{sel.name}} ${{getElHintText(sel)}}`;
            if ((meta.includes('songwriter') || meta.includes('role')) && !/performer|producer|select a role/i.test(meta)) {{
                if (setSelectByTextOrValue(sel, DATA.songwriterRole || 'Music & lyrics')) passFilled++;
            }}
        }});
        if (DATA.songwriterFirst) {{
            const firstEls = findInputsByHints(['first name', 'firstname', 'songwriter_first', 'legal first']);
            firstEls.forEach(el => {{ if (setReactValue(el, DATA.songwriterFirst)) passFilled++; }});
        }}
        if (DATA.songwriterMiddle) {{
            const midEls = findInputsByHints(['middle name', 'middlename', 'songwriter_middle']);
            midEls.forEach(el => {{ if (setReactValue(el, DATA.songwriterMiddle)) passFilled++; }});
        }}
        if (DATA.songwriterLast) {{
            const lastEls = findInputsByHints(['last name', 'lastname', 'surname', 'songwriter_last', 'legal last']);
            lastEls.forEach(el => {{ if (setReactValue(el, DATA.songwriterLast)) passFilled++; }});
        }}

        // Apple Music Additional Requirements: Performer & Producer Credits per song (DistroKid)
        function findCreditBlocks(kindWord, excludeWord) {{
            const titleRegex = new RegExp(`^\\\\s*${{kindWord}}s?\\\\s*$`, 'i');
            const reqRegex = new RegExp(`\\\\b${{kindWord}}\\\\s+(?:role|name)\\\\s+required\\\\b`, 'i');
            const hdrNodes = Array.from(document.querySelectorAll('label, h1, h2, h3, h4, h5, span, p, div, strong'))
                .filter(el => isVisible(el) && el.children.length <= 2);
            const blocks = [];
            for (const n of hdrNodes) {{
                const t = (n.innerText || n.textContent || '').replace(/\\s+/g, ' ').trim();
                if (!t || t.length > 60) continue;
                if (!titleRegex.test(t) && !reqRegex.test(t)) continue;
                let blk = n.parentElement;
                for (let d = 0; d < 4 && blk; d++) {{
                    const bTxt = (blk.innerText || blk.textContent || '').toLowerCase();
                    if (new RegExp(`\\\\b${{excludeWord}}\\\\b`, 'i').test(bTxt)) break;
                    const roleCtrl = blk.querySelector('select, [role="combobox"], button[aria-haspopup="listbox"]');
                    const nameInp = Array.from(blk.querySelectorAll('input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="file"])'))
                        .find(inp => isVisible(inp));
                    if (roleCtrl && nameInp) {{
                        if (!blocks.includes(blk)) blocks.push(blk);
                        break;
                    }}
                    blk = blk.parentElement;
                }}
            }}
            return blocks;
        }}

        function selectRoleExactOrFallback(blk, priorityRoles) {{
            if (!blk) return false;
            const sel = blk.querySelector('select');
            if (sel && sel.options && sel.options.length) {{
                // First pass: exact option text/value match across priority list (avoids Executive Producer matching Producer first)
                for (const role of priorityRoles) {{
                    const needle = String(role || '').toLowerCase().trim();
                    if (!needle) continue;
                    for (const opt of Array.from(sel.options)) {{
                        const ov = String(opt.value || '').toLowerCase().trim();
                        const ot = String(opt.text || '').toLowerCase().trim();
                        if (ot === 'select a role' || ov === '') continue;
                        if (ov === needle || ot === needle) {{
                            sel.value = opt.value;
                            sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                            if (sel.style) sel.style.outline = '2px solid #10b981';
                            return true;
                        }}
                    }}
                }}
                // Second pass: substring match excluding placeholder
                for (const role of priorityRoles) {{
                    const needle = String(role || '').toLowerCase().trim();
                    if (!needle) continue;
                    for (const opt of Array.from(sel.options)) {{
                        const ov = String(opt.value || '').toLowerCase().trim();
                        const ot = String(opt.text || '').toLowerCase().trim();
                        if (ot === 'select a role' || ov === '') continue;
                        if (ot.startsWith(needle) || ot.includes(needle)) {{
                            sel.value = opt.value;
                            sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                            if (sel.style) sel.style.outline = '2px solid #10b981';
                            return true;
                        }}
                    }}
                }}
            }}
            const combo = blk.querySelector('[role="combobox"], button[aria-haspopup="listbox"]');
            if (combo && isVisible(combo)) {{
                for (const role of priorityRoles) {{
                    const needle = String(role || '').toLowerCase().trim();
                    if (!needle) continue;
                    const curTxt = (combo.innerText || combo.textContent || combo.value || '').toLowerCase().trim();
                    if (curTxt === needle) return true;
                    const PtrEv = typeof window.PointerEvent === 'function' ? window.PointerEvent : window.MouseEvent;
                    combo.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
                    combo.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
                    if (typeof combo.click === 'function') combo.click();
                    const opts = Array.from(document.querySelectorAll('[role="option"], [role="listbox"] li, [data-radix-collection-item]')).filter(isVisible);
                    const hit = opts.find(o => (o.innerText || o.textContent || '').toLowerCase().trim() === needle)
                        || opts.find(o => (o.innerText || o.textContent || '').toLowerCase().includes(needle));
                    if (hit) {{
                        hit.click();
                        if (combo.style) combo.style.outline = '2px solid #10b981';
                        return true;
                    }}
                }}
            }}
            return false;
        }}

        // Expand "Add credits for each song on this release" if collapsed
        const creditHdrBtns = Array.from(document.querySelectorAll('button, [role="button"], a')).filter(isVisible);
        for (const b of creditHdrBtns) {{
            const bt = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim();
            if (/add credits for each song/i.test(bt)) {{
                const exp = b.getAttribute('aria-expanded');
                if (exp === 'false' || (exp !== 'true' && findCreditBlocks('performer', 'producer').length === 0 && bt.startsWith('+'))) {{
                    b.click();
                }}
                break;
            }}
        }}

        const perfBlocks = findCreditBlocks('performer', 'producer');
        perfBlocks.forEach((blk, idx) => {{
            const tr = DATA.tracks[Math.min(idx, DATA.tracks.length - 1)] || {{}};
            const baseRoles = tr.instrumental
                ? [tr.performerRole || 'Programming', 'Programming', 'Synthesizer', 'Keyboards', 'Piano', 'Acoustic Guitar', 'Instrumentalist']
                : [tr.performerRole || DATA.performerRole || 'Vocals', 'Vocals', 'Lead Vocals', 'Main Vocal', 'Synthesizer', 'Keyboards', 'Programming', 'Primary Artist'];
            if (selectRoleExactOrFallback(blk, baseRoles)) passFilled++;
            const nameInp = Array.from(blk.querySelectorAll('input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="file"])'))
                .find(inp => isVisible(inp));
            const perfName = tr.performerName || DATA.performerName || DATA.artistName;
            if (nameInp && perfName && setReactValue(nameInp, perfName)) passFilled++;
        }});

        const prodBlocks = findCreditBlocks('producer', 'performer');
        prodBlocks.forEach((blk, idx) => {{
            const tr = DATA.tracks[Math.min(idx, DATA.tracks.length - 1)] || {{}};
            const prodRoles = [tr.producerRole || DATA.producerRole || 'Producer', 'Producer', 'Executive Producer', 'Co-Producer'];
            if (selectRoleExactOrFallback(blk, prodRoles)) passFilled++;
            const nameInp = Array.from(blk.querySelectorAll('input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="file"])'))
                .find(inp => isVisible(inp));
            const prodName = tr.producerName || DATA.producerName || `${{DATA.songwriterFirst}} ${{DATA.songwriterLast}}`.trim() || DATA.artistName;
            if (nameInp && prodName && setReactValue(nameInp, prodName)) passFilled++;
        }});

        // Optional ISRC codes per track
        const isrcEls = findInputsByHints(['isrc']);
        DATA.tracks.forEach((tr, idx) => {{
            if (tr.isrc && idx < isrcEls.length && setReactValue(isrcEls[idx], tr.isrc)) {{
                passFilled++;
            }}
        }});

        // Collaborator Royalty Splits (on Teams / Splits pages)
        if (DATA.splits && DATA.splits.length > 0) {{
            const emailEls = findInputsByHints(['email', 'collaborator']);
            const pctEls = findInputsByHints(['percent', 'share', 'split']);
            DATA.splits.forEach((sp, idx) => {{
                if (sp.email && idx < emailEls.length && setReactValue(emailEls[idx], sp.email)) passFilled++;
                if (sp.share_pct !== undefined && idx < pctEls.length && setReactValue(pctEls[idx], String(sp.share_pct))) passFilled++;
            }});
        }}

        // Highlight File Upload Pickers (Auto-Attach Armed via DistroWebEnginePage!)
        const fileInputs = Array.from(document.querySelectorAll('input[type="file"]'));
        let audioIdx = 0;
        fileInputs.forEach((fIn) => {{
            const accept = (fIn.getAttribute('accept') || '').toLowerCase();
            const fMeta = `${{fIn.id}} ${{fIn.name}} ${{accept}}`.toLowerCase();
            const container = fIn.closest('div, label, section') || fIn.parentElement;
            if (!container) return;
            container.style.outline = '2px dashed #38bdf8';
            container.style.outlineOffset = '3px';
            if (!container.querySelector('.smg-distro-file-hint')) {{
                const badge = document.createElement('div');
                badge.className = 'smg-distro-file-hint';
                badge.style.cssText = 'margin-top:4px;padding:3px 8px;border-radius:5px;background:#0f172a;color:#38bdf8;font-size:11px;font-weight:700;display:inline-block;border:1px solid #0284c7;';
                if (fMeta.includes('image') || fMeta.includes('art') || fMeta.includes('cover') || fMeta.includes('jpg')) {{
                    badge.textContent = '📎 Click Picker → Auto-Attaches Cover_Art_3000x3000.jpg!';
                }} else {{
                    audioIdx++;
                    const trObj = DATA.tracks[Math.min(audioIdx - 1, DATA.tracks.length - 1)];
                    const numStr = String(audioIdx).padStart(2, '0');
                    badge.textContent = `📎 Click Picker → Auto-Attaches ${{numStr}} - ${{trObj ? trObj.title : 'Track'}}.wav (Hook @ ${{trObj ? trObj.hookStart : '00:42'}})`;
                }}
                container.appendChild(badge);
            }}
        }});

        return passFilled;
    }}

    filledCount += populateFieldsPass();

    // Deferred re-fill passes + short-lived DOM observer for multi-track AJAX expansion
    setTimeout(() => {{
        const extra1 = populateFieldsPass();
        const banner = document.getElementById('smg-distro-autofill-toast');
        if (banner && extra1 > 0) {{
            banner.textContent = `✅ Auto-Filled ${{DATA.platform}} (${{DATA.trackCount}} Track${{DATA.trackCount > 1 ? 's' : ''}} + Radios + Hook MM:SS) • Click Cover & WAV Pickers!`;
        }}
    }}, 450);
    setTimeout(() => {{ populateFieldsPass(); }}, 1200);

    // Detect multi-step stage name for TuneCore / DistroKid toast feedback
    let stageHint = DATA.platform;
    if (urlLower.includes('tunecore')) {{
        if (urlLower.includes('/singles/new') || urlLower.includes('/albums/new')) stageHint = 'TuneCore Upload Step';
        else if (urlLower.includes('/splits')) stageHint = 'TuneCore Royalty Splits';
        else if (urlLower.includes('/discography')) stageHint = 'TuneCore Discography / Lyrics';
    }} else if (urlLower.includes('distrokid.com/new')) {{
        stageHint = 'DistroKid Release Form';
    }}

    const oldToast = document.getElementById('smg-distro-autofill-toast');
    if (oldToast) oldToast.remove();
    const toast = document.createElement('div');
    toast.id = 'smg-distro-autofill-toast';
    toast.style.cssText = 'position:fixed;top:14px;right:14px;z-index:2147483647;background:linear-gradient(90deg,#0284c7,#10b981);color:#fff;padding:10px 16px;border-radius:8px;font-family:Segoe UI,sans-serif;font-size:12px;font-weight:700;box-shadow:0 8px 24px rgba(0,0,0,0.45);';
    toast.textContent = `⚡ [${{stageHint}}] Auto-Filled ${{filledCount}} field(s) for ${{DATA.releaseTitle || 'Release'}} (${{DATA.trackCount}} Track${{DATA.trackCount > 1 ? 's' : ''}}) • File Pickers Armed!`;
    document.body.appendChild(toast);
    setTimeout(() => {{ if (toast.parentNode) toast.remove(); }}, 8500);

    return {{ ok: true, platform: DATA.platform, stage: stageHint, filled: filledCount, trackCount: DATA.trackCount }};
}})();
"""

    @staticmethod
    def build_lyrics_autofill_js(clean_lyrics: str, track_title: str = "") -> str:
        """Injects store-compliant plain-text lyrics into DistroKid / TuneCore lyrics textarea."""
        data_json = json.dumps({"lyrics": clean_lyrics, "title": track_title}, ensure_ascii=False)
        return f"""
(function() {{
    const PAYLOAD = {data_json};
    function setTextarea(el, val) {{
        const desc = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value');
        if (desc && desc.set) desc.set.call(el, val);
        else el.value = val;
        el.dispatchEvent(new Event('input', {{ bubbles: true }}));
        el.dispatchEvent(new Event('change', {{ bubbles: true }}));
        el.style.outline = '2px solid #10b981';
    }}
    const active = document.activeElement;
    if (active && active.tagName === 'TEXTAREA') {{
        setTextarea(active, PAYLOAD.lyrics);
        return {{ ok: true, mode: 'focused' }};
    }}
    const areas = Array.from(document.querySelectorAll('textarea')).filter(a => a.offsetWidth > 0 && a.offsetHeight > 0);
    if (areas.length > 0) {{
        const lyricBox = areas.find(a => (`${{a.id}} ${{a.name}} ${{a.placeholder}}`).toLowerCase().includes('lyric')) || areas[0];
        setTextarea(lyricBox, PAYLOAD.lyrics);
        return {{ ok: true, mode: 'detected' }};
    }}
    return {{ ok: false, mode: 'none' }};
}})();
"""
