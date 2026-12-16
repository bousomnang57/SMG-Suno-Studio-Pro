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
import hashlib
import json
import math
import os
import random
import re
import shutil
import wave
import zipfile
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
    "J-Pop",
    "Latin",
    "Afrobeats",
    "Folk",
    "Blues",
    "Reggae",
    "Classical",
    "Christian/Gospel",
    "Soundtrack",
    "Instrumental / Lo-Fi",
    "Metal",
    "Jazz",
    "World",
    "Spoken Word",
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
    "Indie Pop": "Pop",
    "Instrumental / Lo-Fi": "Electronic",
    "R&B/Soul": "R&B/Soul",
    "Afrobeats": "Afrobeat",
}

_TUNECORE_GENRE_MAP: Dict[str, str] = {
    "Hip Hop/Rap": "Hip-Hop/Rap",
    "Indie Pop": "Pop",
    "Instrumental / Lo-Fi": "Electronic",
    "Christian/Gospel": "Christian & Gospel",
    "K-Pop": "Pop",
    "Afrobeats": "World",
}

_DISTROKID_GENRE_CANDIDATES: Dict[str, List[str]] = {
    "Pop": ["Pop"],
    "Hip Hop/Rap": ["Hip-Hop/Rap", "Hip Hop/Rap", "Rap"],
    "Electronic": ["Electronic"],
    "Dance": ["Dance", "Electronic"],
    "R&B/Soul": ["R&B/Soul", "R&B", "Soul"],
    "Rock": ["Rock"],
    "Alternative": ["Alternative", "Alternative Rock"],
    "Indie Pop": ["Indie Pop", "Pop", "Alternative"],
    "Country": ["Country"],
    "Singer/Songwriter": ["Singer/Songwriter"],
    "K-Pop": ["K-Pop", "Pop"],
    "J-Pop": ["J-Pop", "Pop"],
    "Latin": ["Latin"],
    "Afrobeats": ["Afrobeat", "Afrobeats", "Afro-Pop", "World", "Pop"],
    "Folk": ["Folk", "Singer/Songwriter"],
    "Blues": ["Blues"],
    "Reggae": ["Reggae"],
    "Classical": ["Classical"],
    "Christian/Gospel": ["Christian/Gospel", "Christian & Gospel"],
    "Soundtrack": ["Soundtrack"],
    "Instrumental / Lo-Fi": ["Electronic", "New Age", "Ambient"],
    "Metal": ["Metal", "Heavy Metal"],
    "Jazz": ["Jazz"],
    "World": ["World"],
    "Spoken Word": ["Spoken Word"],
}

_TUNECORE_GENRE_CANDIDATES: Dict[str, List[str]] = {
    "Pop": ["Pop"],
    "Hip Hop/Rap": ["Hip-Hop/Rap", "Hip Hop/Rap", "Rap"],
    "Electronic": ["Electronic"],
    "Dance": ["Dance", "Electronic"],
    "R&B/Soul": ["R&B/Soul", "R&B", "Soul"],
    "Rock": ["Rock"],
    "Alternative": ["Alternative"],
    "Indie Pop": ["Indie Pop", "Pop", "Alternative"],
    "Country": ["Country"],
    "Singer/Songwriter": ["Singer/Songwriter"],
    "K-Pop": ["K-Pop", "Pop"],
    "J-Pop": ["J-Pop", "Pop"],
    "Latin": ["Latin"],
    "Afrobeats": ["Afrobeat", "Afrobeats", "World", "Pop"],
    "Folk": ["Folk"],
    "Blues": ["Blues"],
    "Reggae": ["Reggae"],
    "Classical": ["Classical"],
    "Christian/Gospel": ["Christian & Gospel", "Christian/Gospel"],
    "Soundtrack": ["Soundtrack"],
    "Instrumental / Lo-Fi": ["Electronic", "New Age", "Easy Listening"],
    "Metal": ["Metal"],
    "Jazz": ["Jazz"],
    "World": ["World"],
    "Spoken Word": ["Spoken Word"],
}

_AI_LYRIC_CLICHES: Tuple[str, ...] = (
    "neon lights", "echoes in the", "shadows whisper", "crimson sky",
    "digital heart", "tapestry", "symphony of", "chasing ghosts",
    "canvas of", "whispering winds", "shattered glass", "dancing in the dark",
    "broken crown", "infinite sky", "electric veins", "fading starlight",
)


def scan_lyrics_and_catalog_ai_slop(project: Dict[str, object]) -> Dict[str, object]:
    """
    Scans lyrics, titles, and track runtimes for Spotify/Apple 'AI Slop' & structure tells:
    - Common LLM/AI cliché phrases
    - Excessive line repetition
    - Generator round-second endings (120s, 180s, 240s) or identical track durations across an album
    """
    tracks: List[Dict[str, object]] = list(project.get("tracks", []))
    cliche_hits: List[str] = []
    rep_hits: List[str] = []
    round_dur_hits: List[str] = []
    durations: List[float] = []

    for idx, tr in enumerate(tracks, 1):
        t_name = str(tr.get("title", "") or f"Track {idx}").strip()
        lyr = str(tr.get("lyrics", "") or "").strip()
        lyr_low = lyr.lower()
        for cl in _AI_LYRIC_CLICHES:
            if cl in lyr_low:
                cliche_hits.append(f"Track #{idx} ('{t_name}') lyric contains AI cliché '{cl}'")
        lines = [ln.strip().lower() for ln in lyr.splitlines() if len(ln.strip()) > 3]
        if len(lines) >= 8:
            uniq_ratio = len(set(lines)) / float(len(lines))
            if uniq_ratio < 0.38:
                rep_hits.append(f"Track #{idx} ('{t_name}') has very high lyric repetition ({int((1.0 - uniq_ratio) * 100)}%)")

        ap = str(tr.get("audio_path", "") or "").strip()
        if ap and Path(ap).exists():
            info = inspect_audio_file_quick(ap)
            dur = float(info.get("duration_sec", 0.0) or 0.0)
            if dur > 10.0:
                durations.append(dur)
                if abs(dur - round(dur / 30.0) * 30.0) <= 0.35 and dur >= 60.0:
                    round_dur_hits.append(
                        f"Track #{idx} ('{t_name}') ends at exact generator length ({dur:.1f}s) — enable Micro-Tempo Rubato"
                    )

    cluster_warn = ""
    if len(durations) >= 3:
        spread = max(durations) - min(durations)
        if spread <= 4.0:
            cluster_warn = (
                f"Album track durations cluster tightly within {spread:.1f}s — vary song lengths or enable Micro-Tempo Breathing."
            )

    warnings = cliche_hits[:4] + rep_hits[:2] + round_dur_hits[:3] + ([cluster_warn] if cluster_warn else [])
    slop_score = int(min(100, len(cliche_hits) * 14 + len(rep_hits) * 18 + len(round_dur_hits) * 15 + (16 if cluster_warn else 0)))
    return {
        "slop_score": slop_score,
        "cliche_hits": cliche_hits,
        "rep_hits": rep_hits,
        "round_dur_hits": round_dur_hits,
        "cluster_warn": cluster_warn,
        "warnings": warnings,
    }


def map_genre_for_platform(genre: str, platform: str) -> str:
    """Maps generic studio genre names to exact DistroKid / TuneCore dropdown labels."""
    g = (genre or "").strip()
    if not g or g.lower() == "none":
        return ""
    if "tunecore" in (platform or "").lower():
        return _TUNECORE_GENRE_MAP.get(g, g)
    return _DISTROKID_GENRE_MAP.get(g, g)


def get_platform_genre_candidates(genre: str, platform: str) -> List[str]:
    """Returns ordered store genre labels (primary + exact fallbacks) for DistroKid or TuneCore."""
    g = (genre or "").strip()
    if not g or g.lower().startswith("none"):
        return []
    is_tc = "tunecore" in (platform or "").lower()
    table = _TUNECORE_GENRE_CANDIDATES if is_tc else _DISTROKID_GENRE_CANDIDATES
    cands = list(table.get(g, [map_genre_for_platform(g, platform) or g]))
    mapped = map_genre_for_platform(g, platform)
    if mapped and mapped not in cands:
        cands.insert(0, mapped)
    return cands


def classify_store_genres(raw_genre_text: str) -> Tuple[str, str]:
    """Maps free-form Suno style / studio genres into (primary, secondary) DISTRO_GENRES entries."""
    txt = str(raw_genre_text or "").strip()
    if not txt:
        return ("Pop", "")
    low = txt.lower()
    rules = [
        (("k-pop", "kpop", "korean pop"), ("K-Pop", "Pop")),
        (("j-pop", "jpop", "anime", "japanese pop"), ("J-Pop", "Pop")),
        (("afrobeat", "afropop", "amapiano"), ("Afrobeats", "Pop")),
        (("khmer", "cambodian", "thai", "molam", "luk thung", "bollywood", "celtic", "world", "traditional"), ("World", "Pop")),
        (("lo-fi", "lofi", "chillhop", "study beat", "ambient instrumental"), ("Instrumental / Lo-Fi", "Electronic")),
        (("synthwave", "retrowave", "vaporwave", "edm", "house", "techno", "trance", "dubstep", "electro"), ("Electronic", "Dance")),
        (("dance", "club", "disco"), ("Dance", "Pop")),
        (("hip hop", "hip-hop", "rap", "trap", "drill", "boom bap"), ("Hip Hop/Rap", "")),
        (("r&b", "rnb", "neo-soul", "neo soul", "soul"), ("R&B/Soul", "Pop")),
        (("heavy metal", "metalcore", "death metal", "thrash", "metal"), ("Metal", "Rock")),
        (("indie pop", "bedroom pop", "dream pop"), ("Indie Pop", "Pop")),
        (("indie", "alt rock", "grunge", "emo", "punk", "alternative"), ("Alternative", "Rock")),
        (("rock", "classic rock", "hard rock"), ("Rock", "")),
        (("country", "americana", "bluegrass"), ("Country", "Folk")),
        (("singer/songwriter", "singer-songwriter", "acoustic ballad"), ("Singer/Songwriter", "Folk")),
        (("folk",), ("Folk", "Singer/Songwriter")),
        (("reggae", "dancehall", "dub"), ("Reggae", "World")),
        (("latin", "reggaeton", "salsa", "bachata", "corrido"), ("Latin", "Pop")),
        (("jazz", "bebop", "bossa"), ("Jazz", "")),
        (("blues",), ("Blues", "Rock")),
        (("classical", "orchestral", "symphony", "piano solo"), ("Classical", "Soundtrack")),
        (("soundtrack", "cinematic", "film score"), ("Soundtrack", "Classical")),
        (("christian", "gospel", "worship"), ("Christian/Gospel", "")),
        (("spoken", "podcast", "poetry"), ("Spoken Word", "")),
        (("pop", "synthpop", "ballad"), ("Pop", "Singer/Songwriter")),
    ]
    for keys, res in rules:
        if any(k in low for k in keys):
            return res
    for g in DISTRO_GENRES:
        if g.lower() == low or g.lower() in low:
            return (g, "")
    return ("Pop", "")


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

    # Apply smart Music Title Case across ALL Latin words (also fixes mixed case like "Midnight IN the RAIN")
    _TITLE_ACRONYMS = {"DJ", "EDM", "USA", "UK", "LA", "NYC", "VIP", "TV", "II", "III", "IV", "II.", "III.", "AM", "FM"}
    words = t.split(" ")
    out_words: List[str] = []
    for idx, w in enumerate(words):
        if not w:
            continue
        low_clean = w.lower().strip("()[]")
        up_clean = w.upper().strip("()[].,!?")
        if low_clean == "feat.":
            out_words.append("(feat." if w.startswith("(") else "feat.")
            continue
        if up_clean in _TITLE_ACRONYMS:
            out_words.append(w.upper())
            continue
        w_alpha = "".join(ch for ch in w if ch.isalpha())
        has_latin = any("a" <= ch.lower() <= "z" for ch in w_alpha)
        if has_latin:
            is_minor = 0 < idx < len(words) - 1 and low_clean in _TITLE_MINOR_WORDS and not w.startswith("(")
            if is_minor:
                out_words.append(w.lower())
            elif w.startswith("(") and len(w) > 1:
                out_words.append("(" + w[1].upper() + w[2:].lower())
            elif w_alpha.isupper() or w_alpha.islower() or (len(w_alpha) >= 2 and w[0].islower()):
                out_words.append(w[0].upper() + w[1:].lower())
            else:
                out_words.append(w)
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
    layout_mode: str = "Clean Art Only (No Text)",
    audio_dna: Optional[Dict[str, object]] = None,
    base_artwork: Optional[Image.Image] = None,
) -> Image.Image:
    """
    Generate a strict 3000 x 3000 px RGB store-compliant album/single cover.
    Feeds all-track Audio-DNA palettes & harmonic rings when `audio_dna` is provided,
    supports custom AI `base_artwork`, and obeys 3 clean layout modes without forbidden badges.
    """
    eff_style = style_key or (str((audio_dna or {}).get("recommended_style_key") or "cyberpunk_neon"))
    style = STYLE_PRESETS.get(eff_style, STYLE_PRESETS["cyberpunk_neon"])
    dna_pal = (audio_dna or {}).get("palette") if isinstance(audio_dna, dict) else None
    pal = dna_pal if isinstance(dna_pal, dict) else style

    c_top = tuple(pal.get("bg_top", style["bg_top"]))
    c_bot = tuple(pal.get("bg_bottom", style["bg_bottom"]))
    acc1 = tuple(pal.get("accent_1", style["accent_1"]))
    acc2 = tuple(pal.get("accent_2", style["accent_2"]))

    target_size = 3000
    base_size = 1500

    if base_artwork is not None:
        rgb_src = base_artwork.convert("RGB")
        sw, sh = rgb_src.size
        side = min(sw, sh)
        left = (sw - side) // 2
        top = (sh - side) // 2
        img_3000 = rgb_src.crop((left, top, left + side, top + side)).resize(
            (target_size, target_size), Image.Resampling.LANCZOS
        )
    else:
        img = Image.new("RGB", (base_size, base_size))
        draw = ImageDraw.Draw(img)

        for y in range(base_size):
            ratio = y / float(base_size)
            r = int(c_top[0] * (1.0 - ratio) + c_bot[0] * ratio)
            g = int(c_top[1] * (1.0 - ratio) + c_bot[1] * ratio)
            b = int(c_top[2] * (1.0 - ratio) + c_bot[2] * ratio)
            draw.line([(0, y), (base_size, y)], fill=(r, g, b))

        orb_img = Image.new("RGBA", (base_size, base_size), (0, 0, 0, 0))
        orb_draw = ImageDraw.Draw(orb_img)
        cx, cy = base_size // 2, int(base_size * 0.43)
        max_r = int(base_size * 0.38)

        if eff_style == "vintage_vinyl_70s":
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

        # Audio-DNA Harmonic Track Rings: 1 subtle ring + radial pulses per song on the album
        dna_tracks = list((audio_dna or {}).get("tracks") or []) if isinstance(audio_dna, dict) else []
        if dna_tracks:
            ring_base = int(base_size * 0.20)
            ring_span = int(base_size * 0.22)
            cnt = min(16, len(dna_tracks))
            for idx_t, td in enumerate(dna_tracks[:cnt]):
                e_val = float(td.get("energy", 0.55) or 0.55)
                b_val = float(td.get("brightness", 0.5) or 0.5)
                rr = ring_base + int((idx_t + 1) * (ring_span / max(1, cnt)))
                mix_col = (
                    int(acc1[0] * b_val + acc2[0] * (1.0 - b_val)),
                    int(acc1[1] * b_val + acc2[1] * (1.0 - b_val)),
                    int(acc1[2] * b_val + acc2[2] * (1.0 - b_val)),
                    int(95 + 115 * e_val),
                )
                orb_draw.ellipse(
                    [(cx - rr, cy - rr), (cx + rr, cy + rr)],
                    outline=mix_col,
                    width=max(2, int(2 + e_val * 4)),
                )

        if "neon" in eff_style or "dark" in eff_style:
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

    if layout_mode != "Clean Art Only (No Text)":
        draw_3000 = ImageDraw.Draw(img_3000)
        clean_title = (title or "Untitled Release").strip()
        clean_artist = (artist or "Independent Artist").strip()
        title_pt = 176 if len(clean_title) <= 16 else (132 if len(clean_title) <= 26 else 98)
        artist_pt = 82 if len(clean_artist) <= 24 else 66
        f_title = CoverArtGenerator.get_font(title_pt, bold=True, sample_text=clean_title)
        f_artist = CoverArtGenerator.get_font(artist_pt, bold=False, sample_text=clean_artist)
        max_tw = int(target_size * 0.84)
        while clean_title and title_pt > 44 and draw_3000.textlength(clean_title, font=f_title) > max_tw:
            title_pt = int(title_pt * 0.88)
            f_title = CoverArtGenerator.get_font(title_pt, bold=True, sample_text=clean_title)
        while clean_artist and artist_pt > 34 and draw_3000.textlength(clean_artist, font=f_artist) > max_tw:
            artist_pt = int(artist_pt * 0.88)
            f_artist = CoverArtGenerator.get_font(artist_pt, bold=False, sample_text=clean_artist)

        if layout_mode == "Editorial Modern":
            # Crisp editorial top-left Artist + bottom-left Release Title framing (exact form spelling)
            frame_ov = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
            fd = ImageDraw.Draw(frame_ov)
            fd.rectangle([(0, int(target_size * 0.72)), (target_size, target_size)], fill=(8, 10, 20, 130))
            fd.rectangle([(140, 140), (target_size - 140, target_size - 140)], outline=(acc1[0], acc1[1], acc1[2], 145), width=6)
            img_3000 = Image.alpha_composite(img_3000.convert("RGBA"), frame_ov).convert("RGB")
            draw_3000 = ImageDraw.Draw(img_3000)
            draw_3000.text((200, 215), clean_artist, fill=(acc1[0], acc1[1], acc1[2]), font=f_artist, anchor="lm")
            for dx, dy in [(-4, -4), (4, 4), (0, 6)]:
                draw_3000.text((200 + dx, int(target_size * 0.84) + dy), clean_title, fill=(6, 8, 16), font=f_title, anchor="lm")
            draw_3000.text((200, int(target_size * 0.84)), clean_title, fill=(255, 255, 255), font=f_title, anchor="lm")
        else:
            ty = int(target_size * 0.79)
            ay = int(target_size * 0.88)
            for dx, dy in [(-6, -6), (6, 6), (-6, 6), (6, -6), (0, 9)]:
                draw_3000.text((target_size // 2 + dx, ty + dy), clean_title, fill=(8, 10, 20), font=f_title, anchor="mm")
            draw_3000.text((target_size // 2, ty), clean_title, fill=(255, 255, 255), font=f_title, anchor="mm")
            draw_3000.text(
                (target_size // 2, ay),
                clean_artist,
                fill=(acc1[0], acc1[1], acc1[2]),
                font=f_artist,
                anchor="mm",
            )

    if output_path:
        _save_clean_rgb_image(img_3000, output_path, quality=95)

    return img_3000


def generate_album_back_cover_3000(
    title: str,
    artist: str,
    tracks: List[Dict[str, object]],
    style_key: str = "cyberpunk_neon",
    output_path: Optional[str | Path] = None,
    audio_dna: Optional[Dict[str, object]] = None,
) -> Image.Image:
    """
    Generate a matching 3000 x 3000 px RGB Promo Back Cover featuring the album's Audio-DNA
    artwork and complete numbered tracklist + runtimes (kept in Promo_Assets so front cover stays store-safe).
    """
    base_bg = generate_store_cover_3000(
        title=title,
        artist=artist,
        style_key=style_key,
        layout_mode="Clean Art Only (No Text)",
        audio_dna=audio_dna,
    ).convert("RGBA")

    dim = Image.new("RGBA", (3000, 3000), (8, 10, 20, 155))
    img = Image.alpha_composite(base_bg, dim).convert("RGB")
    draw = ImageDraw.Draw(img)

    style = STYLE_PRESETS.get(style_key, STYLE_PRESETS["cyberpunk_neon"])
    acc1 = tuple(((audio_dna or {}).get("palette") or style).get("accent_1", style["accent_1"]))

    hdr_text = (title or "Album Tracklist").strip()
    sub_text = (artist or "Independent Artist").upper()
    row_size = 56 if len(tracks) <= 14 else 42
    f_hdr = CoverArtGenerator.get_font(120, bold=True, sample_text=hdr_text)
    f_sub = CoverArtGenerator.get_font(62, bold=False, sample_text=sub_text)
    f_dur = CoverArtGenerator.get_font(row_size, bold=True)

    draw.text((220, 240), hdr_text, fill=(255, 255, 255), font=f_hdr, anchor="lm")
    draw.text((220, 360), sub_text, fill=acc1, font=f_sub, anchor="lm")
    draw.line([(220, 440), (2780, 440)], fill=acc1, width=4)

    dna_map = {str(d.get("index")): d.get("duration_str", "") for d in ((audio_dna or {}).get("tracks") or [])}
    row_step = min(135, max(78, 2100 // max(1, len(tracks))))
    y_cur = 540
    for idx, tr in enumerate((tracks or [])[:24], 1):
        t_name = str(tr.get("title", "")).strip() or f"Track {idx}"
        dur_s = dna_map.get(str(idx), "")
        f_row = CoverArtGenerator.get_font(row_size, bold=True, sample_text=t_name)
        draw.text((220, y_cur), f"{idx:02d}.  {t_name}", fill=(242, 245, 252), font=f_row, anchor="lm")
        if dur_s:
            draw.text((2780, y_cur), dur_s, fill=acc1, font=f_dur, anchor="rm")
        y_cur += row_step

    if output_path:
        _save_clean_rgb_image(img, output_path, quality=94)
    return img


def generate_vertical_canvas_1080x1920(
    title: str,
    artist: str,
    style_key: str = "cyberpunk_neon",
    output_path: Optional[str | Path] = None,
    audio_dna: Optional[Dict[str, object]] = None,
) -> Image.Image:
    """
    Generate a 1080 x 1920 (9:16 vertical) visual asset for Spotify Canvas, TikTok,
    Instagram Reels & YouTube Shorts release promotion.
    """
    eff_style = style_key or (str((audio_dna or {}).get("recommended_style_key") or "cyberpunk_neon"))
    style = STYLE_PRESETS.get(eff_style, STYLE_PRESETS["cyberpunk_neon"])
    pal = ((audio_dna or {}).get("palette") if isinstance(audio_dna, dict) else None) or style
    w, h = 1080, 1920
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)

    c_top = tuple(pal.get("bg_top", style["bg_top"]))
    c_bot = tuple(pal.get("bg_bottom", style["bg_bottom"]))
    acc1 = tuple(pal.get("accent_1", style["accent_1"]))
    acc2 = tuple(pal.get("accent_2", style["accent_2"]))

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
        _save_clean_rgb_image(img, output_path, quality=93)
    return img


def _save_clean_rgb_image(img: Image.Image, out_path: str | Path, quality: int = 95) -> None:
    """
    Reconstructs a fresh pixel-only RGB image buffer before saving so ZERO EXIF,
    tEXt, iTXt, XMP, or C2PA AI-generator provenance chunks remain on disk.
    """
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    clean_arr = np.asarray(img.convert("RGB"), dtype=np.uint8)
    clean_im = Image.fromarray(clean_arr, mode="RGB")
    if out_p.suffix.lower() == ".png":
        clean_im.save(str(out_p), format="PNG", optimize=False)
    else:
        clean_im.save(str(out_p), format="JPEG", quality=quality, subsampling=0)


def normalize_image_to_store_3000(src_path: str | Path, dst_path: str | Path) -> Tuple[int, int]:
    """
    Center-crop any existing image to 1:1 square and export as exact 3000x3000 RGB JPG/PNG
    with all EXIF/C2PA/tEXt generator markers stripped cleanly.
    """
    with Image.open(str(src_path)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        cropped = rgb.crop((left, top, left + side, top + side))
        out_im = cropped if (side == 3000 and w == 3000 and h == 3000) else cropped.resize((3000, 3000), Image.Resampling.LANCZOS)

    _save_clean_rgb_image(out_im, dst_path, quality=95)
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


def find_sibling_cover_art(audio_path: str | Path) -> str:
    """
    Searches for companion Cover Art (.jpg/.jpeg/.png) next to a mastered or downloaded audio file
    so Suno covers, 3000px staged covers, and sibling artwork automatically feed into Mode 7 & TuneCore.
    """
    ap_str = str(audio_path or "").strip()
    if not ap_str:
        return ""
    p = Path(ap_str)
    if not p.exists():
        return ""
    parent = p.parent
    stem_clean = re.sub(
        r"(?:_?(?:Mastered|Pro|24bit|16bit|48kHz|44kHz|NewVoice|Original|Instrumental|Vocal))*$",
        "",
        p.stem,
        flags=re.IGNORECASE,
    ).strip(" _-")
    candidates: List[Path] = []
    for base_name in (
        f"{p.stem}_Cover",
        f"{stem_clean}_Cover" if stem_clean else "",
        "Cover_Art_3000x3000",
        "Store_Cover_3000x3000",
        "cover",
        "artwork",
        p.stem,
        stem_clean,
    ):
        if not base_name:
            continue
        for ext in (".jpg", ".jpeg", ".png"):
            candidates.append(parent / f"{base_name}{ext}")
    for c in candidates:
        if c.exists() and c.is_file():
            return str(c)
    for sub_dir in (parent, parent.parent / "Cover_Art", parent.parent / "Artwork"):
        if not sub_dir.exists() or not sub_dir.is_dir():
            continue
        for pat in ("*_Cover.jpg", "*_Cover.png", "Cover_Art_*.jpg", "Cover_Art_*.png", "*.jpg", "*.png"):
            hits = sorted(sub_dir.glob(pat))
            if hits:
                return str(hits[0])
    return ""


_EXPLICIT_LYRIC_RE = re.compile(
    r"\b(?:fuck(?:ing|ed|er|s)?|(?:bull)?shit(?:ty|s)?|bitch(?:es|ing)?|nigga(?:s)?|nigger(?:s)?|"
    r"asshole(?:s)?|motherfuck(?:er|ing|ers)?|pussy|cock(?:s)?|dick(?:s|head)?|whore(?:s)?|"
    r"slut(?:s)?|cunt(?:s)?|bastard(?:s)?)\b",
    re.IGNORECASE,
)


def detect_explicit_lyrics(text: str) -> bool:
    """Detect whether lyrics contain commercial explicit-advisory language."""
    return bool(_EXPLICIT_LYRIC_RE.search(str(text or "")))


def enrich_track_sidecar_metadata(track: Dict[str, object]) -> Dict[str, object]:
    """Reads adjacent Suno .json / .lrc sidecar files or WAV INFO tags to recover title, style & lyrics."""
    out = dict(track or {})
    ap = str(out.get("audio_path", "") or "").strip()
    if not ap:
        return out
    p = Path(ap)
    if not p.exists():
        return out

    cur_lyr = str(out.get("lyrics", "") or "").strip()
    cur_style = str(out.get("style", "") or "").strip()
    cur_title = str(out.get("title", "") or "").strip()
    stem_base = re.sub(r"(?:_24bit|_16bit|_master(?:ed)?|_dk_tc_yt)$", "", p.stem, flags=re.IGNORECASE)

    # 1. Adjacent Suno .json / _metadata.json sidecar
    json_cands = [
        p.with_suffix(".json"),
        p.with_name(f"{p.stem}_metadata.json"),
        p.with_name(f"{stem_base}.json"),
        p.with_name(f"{stem_base}_metadata.json"),
    ]
    for json_p in json_cands:
        if not json_p.exists():
            continue
        try:
            meta = json.loads(json_p.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(meta, dict):
                if not cur_style:
                    tags = str(meta.get("tags") or meta.get("style") or (meta.get("metadata") or {}).get("tags") or "").strip()
                    if tags:
                        out["style"] = tags
                        cur_style = tags
                if not cur_lyr:
                    lyr = str(meta.get("lyrics") or meta.get("prompt") or (meta.get("metadata") or {}).get("prompt") or "").strip()
                    if lyr:
                        out["lyrics"] = clean_lyrics_for_stores(lyr)
                        cur_lyr = str(out["lyrics"]).strip()
                if not cur_title or cur_title.lower().startswith(("song ", "track ", "untitled")):
                    jt = str(meta.get("title") or "").strip()
                    if jt:
                        out["title"] = format_store_compliant_title(jt, str(out.get("featured_artist", "")))
            break
        except Exception:
            pass

    # 2. Adjacent .lrc / _Lyrics.lrc lyrics sidecar
    if not cur_lyr:
        for lrc_p in (
            p.with_suffix(".lrc"),
            p.with_name(f"{p.stem}_Lyrics.lrc"),
            p.with_name(f"{stem_base}.lrc"),
            p.with_name(f"{stem_base}_Lyrics.lrc"),
        ):
            if not lrc_p.exists():
                continue
            try:
                raw_lrc = lrc_p.read_text(encoding="utf-8", errors="ignore")
                stripped = re.sub(r"\[\d{1,2}:\d{2}(?:\.\d{1,3})?\]", "", raw_lrc)
                cleaned = clean_lyrics_for_stores(stripped)
                if cleaned:
                    out["lyrics"] = cleaned
                    break
            except Exception:
                pass

    # 3. Embedded WAV RIFF/INFO genre tag fallback
    if not cur_style and p.suffix.lower() == ".wav":
        try:
            from app.audio_mastering_engine import AudioMasteringEngine
            tags = AudioMasteringEngine.read_wav_info_tags(p) or {}
            g_tag = str(tags.get("IGNR") or tags.get("genre") or "").strip()
            if g_tag:
                out["style"] = g_tag
        except Exception:
            pass

    return out


def auto_detect_release_metadata(
    tracks: List[Dict[str, object]],
    artist_name: str = "",
    release_title: str = "",
) -> Dict[str, object]:
    """
    Analyze attached tracks (sidecar tags + real Audio DNA + vocal activity + lyrics + title cues)
    to recommend store-compliant Primary/Secondary Genre, Language, Explicit flags, Instrumental
    flags, Performer Role, and Album Title for DistroKid & TuneCore.
    """
    tr_list = [enrich_track_sidecar_metadata(t) for t in (tracks or [])]
    all_lyrics = "\n".join(str(t.get("lyrics", "") or "") for t in tr_list)
    all_titles = " ".join(str(t.get("title", "") or "") for t in tr_list)
    all_styles = " ".join(str(t.get("style", "") or "") for t in tr_list)
    script_txt = f"{release_title} {all_titles} {all_lyrics}".strip()
    combined_txt = f"{release_title} {artist_name} {all_titles} {all_styles} {all_lyrics}".strip()

    track_explicit_flags: List[bool] = []
    track_instrumental_flags: List[bool] = []
    for t in tr_list:
        t_lyr = str(t.get("lyrics", "") or "").strip()
        t_ttl = str(t.get("title", "") or "").lower()
        t_ap = str(t.get("audio_path", "") or "").strip()
        is_exp = bool(t.get("explicit", False)) or detect_explicit_lyrics(f"{t.get('title', '')}\n{t_lyr}")
        is_inst = bool(t.get("instrumental", False)) or ("instrumental" in t_ttl) or (not t_lyr and "karaoke" in t_ttl)
        if not is_inst and not t_lyr and t_ap and Path(t_ap).exists():
            try:
                info_q = inspect_audio_file_quick(t_ap)
                if float(info_q.get("duration_sec", 0.0) or 0.0) >= 12.0:
                    from app.audio_mastering_engine import AudioMasteringEngine
                    an = AudioMasteringEngine.analyze_track_full(t_ap)
                    v_pct = float(an.get("vocal_activity_pct", 50.0) or 50.0)
                    if v_pct < 8.0 and float(an.get("lufs", -70.0)) > -45.0:
                        is_inst = True
            except Exception:
                pass
        track_explicit_flags.append(is_exp)
        track_instrumental_flags.append(is_inst)

    all_instrumental = bool(tr_list) and all(track_instrumental_flags)
    has_any_lyrics = any(bool(str(t.get("lyrics", "") or "").strip()) for t in tr_list)

    # 1. Language detection from Unicode scripts or Instrumental track state
    has_khmer = any("\u1780" <= ch <= "\u17ff" for ch in script_txt)
    has_hangul = any("\uac00" <= ch <= "\ud7af" for ch in script_txt)
    has_japanese = any(("\u3040" <= ch <= "\u30ff") for ch in script_txt)
    has_thai = any("\u0e00" <= ch <= "\u0e7f" for ch in script_txt)
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in script_txt)

    if all_instrumental and not has_any_lyrics and not (has_khmer or has_hangul or has_japanese or has_thai or has_cjk):
        lang = "Instrumental (No Lyrics)"
    elif has_khmer:
        lang = "Khmer"
    elif has_hangul:
        lang = "Korean"
    elif has_japanese:
        lang = "Japanese"
    elif has_thai:
        lang = "Thai"
    elif has_cjk:
        lang = "Chinese"
    else:
        lang = "English"
    if lang not in DISTRO_LANGUAGES:
        lang = "English"

    # 2. Real Audio DNA analysis (fix class name MusicBackgroundFeedEngine!)
    audio_dna: Optional[Dict[str, object]] = None
    valid_paths = [
        str(t.get("audio_path", "") or "").strip()
        for t in tr_list
        if t.get("audio_path") and Path(str(t.get("audio_path"))).exists()
    ]
    if valid_paths:
        try:
            from app.music_bg_feed import MusicBackgroundFeedEngine
            audio_dna = MusicBackgroundFeedEngine.analyze_album_audio_dna(valid_paths[:8], lyrics=all_lyrics)
        except Exception:
            audio_dna = None

    # 3. Genre + Secondary Genre detection (combines style tags, lyrics/title cues, and real Audio DNA)
    cue_low = f"{all_styles} {all_titles} {release_title}".lower()
    if any(k in cue_low for k in ("khmer", "kantrum", "romvong", "ខ្មែរ")) or has_khmer:
        raw_genre_hint = "Pop ballad" if any(k in cue_low for k in ("ballad", "sad", "love", "romantic")) else "World Pop"
    elif all_styles.strip():
        raw_genre_hint = all_styles.strip()
    elif audio_dna:
        bpm_v = float(audio_dna.get("bpm", 112.0) or 112.0)
        energy_v = float(audio_dna.get("energy", 0.45) or 0.45)
        bass_v = float(audio_dna.get("bass_ratio", 0.30) or 0.30)
        mid_v = float(audio_dna.get("mid_ratio", 0.35) or 0.35)
        bright_v = float(audio_dna.get("brightness", 0.42) or 0.42)
        if all_instrumental and bpm_v < 98:
            raw_genre_hint = "lofi ambient instrumental"
        elif bpm_v >= 122 and energy_v >= 0.58:
            raw_genre_hint = "edm dance electronic"
        elif bass_v >= 0.40 and bpm_v <= 105:
            raw_genre_hint = "trap hip-hop r&b"
        elif bass_v >= 0.33 and mid_v >= 0.36 and bright_v < 0.46:
            raw_genre_hint = "r&b soul pop"
        elif bpm_v < 96 and energy_v < 0.58:
            raw_genre_hint = "pop ballad acoustic"
        elif bright_v >= 0.48 and 102 <= bpm_v < 122:
            raw_genre_hint = "indie pop"
        else:
            raw_genre_hint = "pop ballad" if energy_v < 0.50 else "modern pop"
    else:
        raw_genre_hint = combined_txt or "Pop"

    pri_g, sec_g = classify_store_genres(raw_genre_hint)
    if pri_g not in DISTRO_GENRES:
        pri_g = "Pop"
    if sec_g not in DISTRO_GENRES or sec_g == pri_g:
        sec_g = ""

    # 4. Album Title suggestion
    clean_first = format_store_compliant_title(str(tr_list[0].get("title", "Midnight Horizon"))) if tr_list else "Midnight Horizon"
    if len(tr_list) >= 5:
        alb_title = format_store_compliant_title(f"{artist_name or clean_first} — {clean_first}") if artist_name else clean_first
    elif len(tr_list) >= 2:
        alb_title = format_store_compliant_title(f"{clean_first} (EP)")
    else:
        alb_title = clean_first

    summary_parts = [f"Genre: {pri_g}" + (f"/{sec_g}" if sec_g else ""), f"Lang: {lang}"]
    if any(track_explicit_flags):
        summary_parts.append("Explicit: Yes")
    if all_instrumental:
        summary_parts.append("Instrumental")
    if audio_dna:
        summary_parts.append(f"Audio ~{audio_dna.get('bpm', 115)} BPM")

    return {
        "primary_genre": pri_g,
        "secondary_genre": sec_g,
        "language": lang,
        "explicit": any(track_explicit_flags),
        "track_explicit_flags": track_explicit_flags,
        "instrumental": all_instrumental,
        "track_instrumental_flags": track_instrumental_flags,
        "performer_role": "Programming" if all_instrumental else "Vocals",
        "album_title_suggestion": alb_title,
        "audio_dna": audio_dna,
        "enriched_tracks": tr_list,
        "summary": " • ".join(summary_parts),
    }


def recommend_album_track_order(tracks: List[Dict[str, object]]) -> Dict[str, object]:
    """
    Order multi-track Album/EP songs by energy + BPM arc (Punchy Opener -> Rising Climax -> Warm Closer)
    using attached audio DNA with lightweight title/lyrics fallback when WAVs are not attached yet.
    """
    tr_list = [dict(t) for t in (tracks or [])]
    if len(tr_list) <= 1:
        return {"ordered_tracks": tr_list, "summary": "Single track — no reordering needed."}

    scored: List[Tuple[int, float, float, Dict[str, object]]] = []
    for idx, t in enumerate(tr_list):
        ap = str(t.get("audio_path", "") or "").strip()
        bpm_v = 112.0
        energy_v = 0.45
        if ap and Path(ap).exists():
            try:
                from app.music_bg_feed import MusicBackgroundFeed
                dna = MusicBackgroundFeed.analyze_audio_dna(ap, lyrics=str(t.get("lyrics", "") or ""))
                bpm_v = float(dna.get("bpm", 112.0) or 112.0)
                energy_v = float(dna.get("energy", 0.45) or 0.45)
            except Exception:
                pass
        else:
            cue = f"{t.get('title', '')} {t.get('lyrics', '')}".lower()
            if any(k in cue for k in ("club", "dance", "fire", "party", "drop", "trap", "fast", "electric")):
                bpm_v, energy_v = 126.0, 0.72
            elif any(k in cue for k in ("ballad", "acoustic", "sleep", "slow", "rain", "moon", "outro", "whisper")):
                bpm_v, energy_v = 78.0, 0.28
        # Normalized momentum score combining energy & tempo
        momentum = energy_v * 0.65 + min(1.0, max(0.0, (bpm_v - 65.0) / 85.0)) * 0.35
        scored.append((idx, momentum, bpm_v, t))

    # Sort ascending by momentum: lowest energy -> closer, highest -> climax, mid-high -> opener
    by_mom = sorted(scored, key=lambda x: x[1])
    if len(by_mom) == 2:
        # Higher energy track opens on 2-track single/EP
        ordered = [by_mom[1][3], by_mom[0][3]]
    else:
        closer = by_mom[0][3]
        rem = by_mom[1:]
        # Strong mid-high opener (2nd highest), then rising energy to highest climax
        opener = rem[-2][3]
        core = [x[3] for x in rem[:-2]] + [rem[-1][3]]
        ordered = [opener, *core, closer]

    titles_preview = " -> ".join(str(x.get("title", "Track")) for x in ordered[:4])
    return {
        "ordered_tracks": ordered,
        "summary": f"Sequenced {len(ordered)} tracks (Opener → Climax → Closer): {titles_preview}",
    }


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

        # 4. 3000x3000 RGB Cover Art + Artwork-Text Match (TuneCore/Apple Option A/B Prevention)
        cov_info = validate_cover_art(cover_path)
        cov_layout = str(project.get("cover_layout_mode", "Clean Art Only (No Text)")).strip()
        cov_name = Path(cover_path).name if cover_path else ""
        is_studio_cov = cov_name in ("Preview_Cover_3000x3000.jpg", "Album_DNA_Cover_3000x3000.jpg")
        cov_match_detail = ""
        if cov_info["ok"]:
            if cov_layout == "Clean Art Only (No Text)" and is_studio_cov:
                cov_match_detail = " | Clean Art Only (Zero text mismatch risk)"
            elif is_studio_cov:
                cov_match_detail = f" | Text locked to '{release_title}' / '{artist}'"
            else:
                cov_match_detail = f" | Verify external image has NO extra text or exact match for '{release_title}' / '{artist}'"
        checks.append({
            "label": "3000×3000 RGB Cover Artwork",
            "ok": bool(cov_info["ok"]),
            "detail": f"{cov_info['detail']}{cov_match_detail}",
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

        # 9. Cross-Distributor Content ID & Account-Ban Guard
        stores_opts = dict(project.get("stores_options") or {})
        cid_on = bool(stores_opts.get("youtube_content_id", stores_opts.get("content_id", False)))
        ai_disc = str(project.get("ai_disclosure", "") or "").lower()
        track_discs = " ".join(str(tr.get("ai_disclosure", "") or "").lower() for tr in active_tracks)
        comb_disc = f"{ai_disc} {track_discs}".strip()
        is_pure_human = ("100% human" in comb_disc) and ("ai" not in comb_disc)
        has_hybrid_ai = (not is_pure_human) and (bool(comb_disc) is False or "ai" in comb_disc or "suno" in comb_disc or "hybrid" in comb_disc)
        cid_ok = not (cid_on and has_hybrid_ai)
        checks.append({
            "label": "Content ID & Anti-Ban Policy Guard",
            "ok": cid_ok,
            "detail": (
                "SAFE: YouTube Content ID is disabled on hybrid/AI-assisted audio across all distributors"
                if (not cid_on) else (
                    "WARNING: Disable YouTube Content ID on AI-assisted/Hybrid releases to avoid distributor account bans!"
                    if has_hybrid_ai else "Content ID enabled (ensure 100% exclusive human composition)"
                )
            ),
        })

        # 10. Clean Audio Header Hygiene (Zero Raw Generator Chunks across All 25 Stores + YouTube)
        raw_chunk_hits: List[str] = []
        for tr in active_tracks:
            ap = str(tr.get("audio_path", "") or "").strip()
            if ap and Path(ap).exists() and ap.lower().endswith(".wav"):
                try:
                    raw_b = Path(ap).read_bytes()
                    hdr_clean = (raw_b[:4096] + raw_b[-4096:]).lower().replace(b"smg suno studio pro", b"")
                    hits = [w.decode("ascii") for w in (b"suno", b"udio", b"bext", b"ixml") if w in hdr_clean]
                    if hits:
                        raw_chunk_hits.append(f"{Path(ap).name} ({','.join(hits)})")
                except Exception:
                    pass
        hdr_ok = len(raw_chunk_hits) == 0
        checks.append({
            "label": "Clean WAV Headers (YouTube & 25-Distro Safe)",
            "ok": hdr_ok,
            "detail": (
                "Clean PCM headers (zero Suno/Udio/BEXT/iXML generator chunks)"
                if hdr_ok else f"Run Step 1 Build Pack to strip generator chunks: {', '.join(raw_chunk_hits[:2])}"
            ),
        })

        slop_scan = scan_lyrics_and_catalog_ai_slop(project)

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
            "ai_slop": slop_scan,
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

    @staticmethod
    def _is_already_mastered_store_wav(
        src_audio: str, info: Dict[str, object], tr: Optional[Dict[str, object]] = None
    ) -> bool:
        """Detects 24-bit stereo WAVs already mastered in Mode 6 to avoid redundant 7-stage re-mastering."""
        if not info.get("is_wav") or not info.get("store_ready"):
            return False
        if int(info.get("channels", 0) or 0) != 2 or int(info.get("bit_depth", 0) or 0) != 24:
            return False
        if int(info.get("sample_rate", 0) or 0) not in (44100, 48000, 88200, 96000):
            return False
        if tr and tr.get("already_mastered"):
            return True
        low = str(src_audio).replace("\\", "/").lower()
        return any(
            tok in low
            for tok in ("_mastered_pro", "_master_24bit", "_mastered", "/output_masters/", "/upload_ready/", "/audio_wav_24bit/")
        )

    @classmethod
    def build_staged_release(
        cls,
        project: Dict[str, object],
        output_root: Optional[str | Path] = None,
        auto_master_wav: bool = True,
        export_promo_canvas: bool = True,
    ) -> Dict[str, object]:
        from concurrent.futures import ThreadPoolExecutor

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

        # 1. Analyze All-Track Music DNA (only when needed) + Prepare 3000x3000 RGB Store-Compliant Cover Art
        cover_dst = stage_dir / "Cover_Art_3000x3000.jpg"
        src_cover = str(project.get("cover_path", "")).strip()
        cover_style = str(project.get("cover_style", "cyberpunk_neon"))
        cover_layout = str(project.get("cover_layout_mode", "Clean Art Only (No Text)"))
        src_cov_name = Path(src_cover).name if src_cover else ""
        is_stale_studio_cache = src_cov_name in ("Preview_Cover_3000x3000.jpg", "Album_DNA_Cover_3000x3000.jpg")
        fresh_verified = bool(project.get("fresh_cover_verified")) and bool(src_cover) and Path(src_cover).exists()

        need_dna = export_promo_canvas or (not fresh_verified and (not src_cover or not Path(src_cover).exists() or is_stale_studio_cache))
        if project.get("audio_dna"):
            album_dna = project["audio_dna"]
        elif need_dna:
            album_dna = CoverArtGenerator.analyze_album_music_dna(
                active_tracks,
                release_title=release_title,
                artist=artist,
                genre=str(project.get("primary_genre", "Pop")),
            )
        else:
            album_dna = {"summary": "Fast-Pack Mode (Verified Cover Reused)"}

        if fresh_verified:
            try:
                with Image.open(src_cover) as _im_chk:
                    if _im_chk.size == (3000, 3000) and _im_chk.mode == "RGB":
                        shutil.copy2(src_cover, cover_dst)
                    else:
                        normalize_image_to_store_3000(src_cover, cover_dst)
            except Exception:
                normalize_image_to_store_3000(src_cover, cover_dst)
        elif src_cover and Path(src_cover).exists() and not is_stale_studio_cache:
            # Always re-write via clean RGB pixels to strip EXIF/C2PA/tEXt AI generator markers
            normalize_image_to_store_3000(src_cover, cover_dst)
        else:
            generate_store_cover_3000(
                title=release_title,
                artist=artist,
                style_key=cover_style,
                output_path=cover_dst,
                layout_mode=cover_layout,
                audio_dna=album_dna,
            )

        # Optional 9:16 Vertical Canvas for Spotify Canvas / TikTok / Reels / Shorts + Promo Back Cover
        canvas_dst = promo_dir / "Spotify_Canvas_Vertical_1080x1920.jpg"
        back_cover_dst = promo_dir / "Album_Back_Cover_Tracklist_3000x3000.jpg"
        track_canvases: List[str] = []

        # 2. Export Numbered 24-bit WAV Masters + Clean Lyrics + Synced LRC + Hook Start Time (Parallel for 2+ tracks!)
        def _stage_single_track(idx_tr: Tuple[int, Dict[str, object]]) -> Dict[str, object]:
            idx, tr = idx_tr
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
                if auto_master_wav and not cls._is_already_mastered_store_wav(src_audio, info, tr):
                    res = AudioMasteringEngine.process_master(
                        input_path=src_audio,
                        output_path=str(wav_dst),
                        target_preset="All 25 Distributors Universal (-14.0 LUFS)",
                        auto_trim=True,
                        de_ai_filter=True,
                        de_harsh_amount=65.0,
                        de_box_amount=65.0,
                        de_esser_amount=55.0,
                        harmonic_exciter=25.0,
                        human_voice_warmth=50.0,
                        human_voice_de_metallic=55.0,
                        tube_mic_saturation=25.0,
                        linear_phase_eq=True,
                        bit_depth="24-bit",
                    )
                    dur_sec = float(res.get("duration", res.get("duration_sec", dur_sec)) or dur_sec)
                    audio_exported = str(wav_dst)
                else:
                    AudioMasteringEngine.sanitize_wav_clean_pcm(src_audio, wav_dst, bit_depth="24-bit")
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
            return {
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
            }

        indexed_tracks = list(enumerate(active_tracks, 1))
        if len(indexed_tracks) >= 2:
            workers = max(2, min(4, len(indexed_tracks), os.cpu_count() or 2))
            with ThreadPoolExecutor(max_workers=workers) as ex:
                exported_tracks = list(ex.map(_stage_single_track, indexed_tracks))
        else:
            exported_tracks = [_stage_single_track(indexed_tracks[0])]

        # 2b. Optional Promo Canvases & Album Tracklist Promo Back Cover (Parallel when enabled)
        if export_promo_canvas:
            promo_tasks = []
            promo_tasks.append((
                "main_canvas",
                lambda: generate_vertical_canvas_1080x1920(
                    title=release_title,
                    artist=artist,
                    style_key=cover_style,
                    output_path=canvas_dst,
                    audio_dna=album_dna,
                ),
            ))
            if len(exported_tracks) >= 2 or mode == "album":
                promo_tasks.append((
                    "back_cover",
                    lambda: generate_album_back_cover_3000(
                        title=release_title,
                        artist=artist,
                        tracks=exported_tracks,
                        style_key=cover_style,
                        output_path=back_cover_dst,
                        audio_dna=album_dna,
                    ),
                ))
            if len(exported_tracks) >= 2:
                tc_dir = promo_dir / "Track_Canvases"
                tc_dir.mkdir(parents=True, exist_ok=True)
                for et in exported_tracks:
                    safe_t = cls._safe_filename(str(et.get("title", "")), f"Track_{et['track_number']:02d}")
                    tc_path = tc_dir / f"{et['track_number']:02d} - {safe_t}_Canvas_1080x1920.jpg"
                    track_canvases.append(str(tc_path))
                    promo_tasks.append((
                        f"tc_{et['track_number']}",
                        lambda _t=str(et.get("title", "")), _p=tc_path: generate_vertical_canvas_1080x1920(
                            title=_t,
                            artist=artist,
                            style_key=cover_style,
                            output_path=_p,
                            audio_dna=album_dna,
                        ),
                    ))
            if len(promo_tasks) >= 2:
                p_workers = max(2, min(4, len(promo_tasks), os.cpu_count() or 2))
                with ThreadPoolExecutor(max_workers=p_workers) as p_ex:
                    list(p_ex.map(lambda fn: fn(), [fn for _, fn in promo_tasks]))
            else:
                promo_tasks[0][1]()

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
            "ai_disclosure": str(project.get("ai_disclosure") or "AI-Assisted (Paid Commercial License)").strip(),
            "commercial_license_ref": str(project.get("commercial_license_ref") or "").strip(),
            "human_contributions": list(project.get("human_contributions") or []),
            "stores_options": project.get("stores_options", {}),
            "splits": splits,
            "cover_path": str(cover_dst),
            "back_cover_path": str(back_cover_dst) if back_cover_dst.exists() else "",
            "canvas_vertical_path": str(canvas_dst) if canvas_dst.exists() else "",
            "track_canvases": track_canvases,
            "audio_dna_summary": str(album_dna.get("summary", "")),
            "tracks": exported_tracks,
        }
        from app.release_disclosure import ReleaseDisclosureManager
        disc_record = ReleaseDisclosureManager.build_disclosure_record(
            title=release_title,
            artist=artist,
            songwriter_legal=f"{project.get('songwriter_first', '')} {project.get('songwriter_last', '')}".strip(),
            distributor="TuneCore" if "tune" in platform.lower() else "DistroKid",
            ai_disclosure=str(manifest["ai_disclosure"]),
            ai_tools_used=str(
                project.get("ai_tools_used")
                or ("None" if ReleaseDisclosureManager.is_pure_human_disclosure(str(manifest["ai_disclosure"])) else "Suno / Studio AI Assistance")
            ),
            license_ref=str(manifest["commercial_license_ref"]),
            youtube_content_id=bool((project.get("stores_options") or {}).get("youtube_content_id", False)),
            lyrics="\n\n".join(str(t.get("clean_lyrics") or "") for t in exported_tracks),
            audio_path=str(exported_tracks[0].get("wav_path", "")) if exported_tracks else "",
            human_contributions=list(manifest["human_contributions"]),
        )
        disc_files = ReleaseDisclosureManager.export_disclosure_bundle(disc_record, stage_dir)
        manifest["disclosure_json_path"] = disc_files["json_path"]
        manifest["disclosure_txt_path"] = disc_files["txt_path"]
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
            "back_cover_path": str(back_cover_dst) if back_cover_dst.exists() else "",
            "canvas_path": str(canvas_dst) if canvas_dst.exists() else "",
            "track_canvases": track_canvases,
            "audio_dna": album_dna,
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

    @classmethod
    def build_stem_proof_appeal_pack(
        cls,
        project: Dict[str, object],
        output_dir: Optional[str | Path] = None,
        track_limit: int = 4,
    ) -> Dict[str, object]:
        """
        Exports a universal Distributor Review & Authenticity Appeal Bundle containing:
        - Separated 24-bit WAV stems (Vocals, Acoustic-Layered Drums, Re-Synth Bass, BBD Other, Backing)
        - SHA-256 PCM & Lyrics hashes + timestamped DSP transformation log
        - Compressed 'Distributor_Stem_Proof_Appeal_Pack.zip' ready for Believe, TuneCore, AWAL,
          UnitedMasters, CD Baby, and DistroKid support tickets.
        """
        artist = str(project.get("artist_name", "") or "Independent Artist").strip()
        release_title = format_store_compliant_title(str(project.get("release_title", "") or "Untitled Release").strip())
        platform = str(project.get("platform", "All Distributors") or "All Distributors")
        out_root = Path(output_dir) if output_dir else (
            Path.home() / ".lyric_ai_writer" / "distro_releases" / f"{cls._safe_filename(artist)} - {cls._safe_filename(release_title)}"
        )
        proof_dir = out_root / "Distributor_Stem_Proof_Appeal_Pack"
        stems_root = proof_dir / "Stems_24bit_WAV"
        stems_root.mkdir(parents=True, exist_ok=True)

        tracks: List[Dict[str, object]] = list(project.get("tracks", []) or [])[:max(1, int(track_limit))]
        proof_tracks: List[Dict[str, object]] = []
        for idx, tr in enumerate(tracks, 1):
            ap = str(tr.get("audio_path", "") or "").strip()
            t_title = cls._safe_filename(str(tr.get("title", "") or f"Track_{idx:02d}"), f"Track_{idx:02d}")
            tr_stem_dir = stems_root / f"{idx:02d}_{t_title}"
            tr_stem_dir.mkdir(parents=True, exist_ok=True)

            stem_files: Dict[str, str] = {}
            pcm_sha = ""
            if ap and Path(ap).exists():
                data, sr = AudioMasteringEngine.load_audio(ap)
                if data.ndim == 1:
                    data = np.column_stack([data, data]).astype(np.float32)
                stems = AudioMasteringEngine.extract_vocal_and_backing_buffers(data, sr)
                drums_l = AudioMasteringEngine.apply_acoustic_drum_layer(stems["drums"], sr, amount_pct=36.0)
                bass_l = AudioMasteringEngine.apply_bass_analog_resynth(stems["bass"], sr, amount_pct=45.0)
                other_l = AudioMasteringEngine.apply_other_bbd_amp_resynth(stems["other"], sr, amount_pct=42.0)
                backing_l = np.clip(drums_l + bass_l + other_l, -1.5, 1.5).astype(np.float32)

                to_write = {
                    "00_Backing_NoVocal.wav": backing_l,
                    "01_Lead_Vocals.wav": stems["vocals"],
                    "02_Drums_AcousticLayered.wav": drums_l,
                    "03_Bass_AnalogResynth.wav": bass_l,
                    "04_Instruments_BBD_Amped.wav": other_l,
                }
                for fname, buf in to_write.items():
                    dst = tr_stem_dir / fname
                    AudioMasteringEngine.export_master_wav(buf, sr, dst, bit_depth="24-bit", metadata=None)
                    stem_files[fname] = str(dst)
                pcm_sha = hashlib.sha256(Path(ap).read_bytes()).hexdigest()

            clean_lyr = clean_lyrics_for_stores(str(tr.get("lyrics", "") or ""))
            lyr_sha = hashlib.sha256(clean_lyr.encode("utf-8")).hexdigest() if clean_lyr else ""
            proof_tracks.append({
                "track_number": idx,
                "title": str(tr.get("title", "") or t_title),
                "source_audio": ap,
                "audio_sha256": pcm_sha,
                "lyrics_sha256": lyr_sha,
                "stems": stem_files,
            })

        proof_obj = {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "target_distributor": platform,
            "artist_name": artist,
            "release_title": release_title,
            "songwriter_legal": f"{project.get('songwriter_first', '')} {project.get('songwriter_last', '')}".strip(),
            "dsp_humanization_chain": [
                "Phase-preserving 4-Stem Isolation (Vocals, Drums, Bass, Other)",
                "Vocal Formant Glide & >3.5kHz Stochastic Breath Re-Synthesis",
                "Analog Moog/SVT Bass Sub-Harmonic Re-Synthesis",
                "Stereo BBD Analog Ensemble & Speaker Cabinet Re-Amping",
                "Acoustic Drum Kick/Snare Transient & Room Layering",
                "Conductor Micro-Tempo Breathing (Rubato) + Fractional Tape Drift + All-Pass Phase Dispersion",
                "Pure-PCM 24-bit/44.1kHz WAV Export & Pixel-Only 3000x3000 Cover Sanitization",
            ],
            "tracks": proof_tracks,
        }
        json_p = proof_dir / "Human_Creation_and_DSP_Proof.json"
        txt_p = proof_dir / "Human_Creation_and_DSP_Proof.txt"
        json_p.write_text(json.dumps(proof_obj, indent=2, ensure_ascii=False), encoding="utf-8")

        txt_lines = [
            "SMG SUNO STUDIO PRO — UNIVERSAL DISTRIBUTOR STEM PROOF & APPEAL PACK",
            "=" * 70,
            f"Release       : {release_title} — {artist}",
            f"Distributor   : {platform} (Valid across DistroKid, TuneCore, Believe, AWAL, CD Baby, UnitedMasters)",
            f"Songwriter    : {proof_obj['songwriter_legal'] or artist}",
            f"Generated At  : {proof_obj['generated_at']}",
            "",
            "PRODUCTION & HUMAN EDIT CHAIN LOG:",
            *[f"  * {step}" for step in proof_obj["dsp_humanization_chain"]],
            "",
            "INCLUDED 24-BIT MULTI-TRACK STEMS & CRYPTOGRAPHIC HASHES:",
        ]
        for pt in proof_tracks:
            txt_lines.append(f"  Track {pt['track_number']:02d}: {pt['title']}")
            txt_lines.append(f"    Audio SHA-256 : {pt['audio_sha256'] or 'N/A'}")
            txt_lines.append(f"    Lyrics SHA-256: {pt['lyrics_sha256'] or 'Instrumental'}")
            txt_lines.append(f"    Stem Files    : {', '.join(pt['stems'].keys()) if pt['stems'] else 'No audio attached'}")
        txt_p.write_text("\n".join(txt_lines) + "\n", encoding="utf-8")

        zip_path = out_root / "Distributor_Stem_Proof_Appeal_Pack.zip"
        with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in proof_dir.rglob("*"):
                if f.is_file():
                    zf.write(str(f), arcname=str(f.relative_to(proof_dir)))

        return {
            "proof_dir": str(proof_dir),
            "zip_path": str(zip_path),
            "json_path": str(json_p),
            "txt_path": str(txt_p),
            "tracks": proof_tracks,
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

        def _parse_credit_list(roles_raw: str, names_raw: str, fallback_role: str, fallback_name: str) -> List[Dict[str, str]]:
            r_parts = [r.strip() for r in str(roles_raw or "").split(",") if r.strip()]
            n_parts = [n.strip() for n in str(names_raw or "").split(",") if n.strip()]
            if not r_parts:
                r_parts = [fallback_role]
            if not n_parts:
                n_parts = [fallback_name]
            count = max(len(r_parts), len(n_parts))
            out_pairs: List[Dict[str, str]] = []
            for i in range(count):
                r_val = r_parts[i] if i < len(r_parts) else r_parts[-1]
                n_val = n_parts[i] if i < len(n_parts) else n_parts[-1]
                if r_val and n_val:
                    out_pairs.append({"role": r_val, "name": n_val})
            return out_pairs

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
            tr_perf_name = str(tr.get("performer_name", "") or perf_name).strip()
            tr_prod_role = str(tr.get("producer_role", "") or prod_role).strip()
            tr_prod_name = str(tr.get("producer_name", "") or prod_name).strip()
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
                "performerName": tr_perf_name,
                "producerRole": tr_prod_role,
                "producerName": tr_prod_name,
                "performerCredits": _parse_credit_list(tr_perf_role, tr_perf_name, tr_perf_role or "Vocals", tr_perf_name),
                "producerCredits": _parse_credit_list(tr_prod_role, tr_prod_name, tr_prod_role or "Producer", tr_prod_name),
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
            "primaryGenreCandidates": get_platform_genre_candidates(raw_genre, platform),
            "secondaryGenreCandidates": get_platform_genre_candidates(raw_sec_genre, platform),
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
        for (let d = 0; d < 6 && p; d++) {{
            const subCtrlCount = Array.from(p.querySelectorAll('input:not([type="hidden"]), textarea, select, [role="combobox"]'))
                .filter(isVisible).length;
            if (subCtrlCount > 1) break;
            const rowTxt = (p.innerText || p.textContent || '').replace(/\\s+/g, ' ').trim();
            if (rowTxt && rowTxt.length <= 420) {{
                nearLbl = rowTxt;
            }} else {{
                const lblNodes = Array.from(p.querySelectorAll('label, legend, h1, h2, h3, h4, h5, span, p, td, div, strong'))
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

    function findBestOptionMatch(options, candidates) {{
        const cList = (Array.isArray(candidates) ? candidates : [candidates])
            .map(c => String(c || '').toLowerCase().trim())
            .filter(Boolean);
        if (!cList.length || !options || !options.length) return null;
        const cleanOpts = Array.from(options).filter(o => {{
            const txt = String(o.text || o.innerText || o.textContent || '').toLowerCase().trim();
            const val = String(o.value || '').toLowerCase().trim();
            if (!txt && !val) return false;
            if (/^select\\b|^choose\\b|^--/.test(txt)) return false;
            return !o.disabled && o.getAttribute?.('aria-disabled') !== 'true';
        }});
        for (const needle of cList) {{
            // Pass 1: Exact text or value match (prevents 'Pop' matching 'Afropop' first!)
            const exact = cleanOpts.find(o => {{
                const ov = String(o.value || '').toLowerCase().trim();
                const ot = String(o.text || o.innerText || o.textContent || '').toLowerCase().trim();
                return ov === needle || ot === needle;
            }});
            if (exact) return exact;
        }}
        for (const needle of cList) {{
            // Pass 2: Word-boundary or prefix match
            const esc = needle.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&');
            const bnd = new RegExp(`(?:^|\\\\s|/|\\\\()${{esc}}(?:$|\\\\s|/|\\\\))`, 'i');
            const pfx = cleanOpts.find(o => {{
                const ot = String(o.text || o.innerText || o.textContent || '').toLowerCase().trim();
                return ot.startsWith(needle + ' ') || ot.startsWith(needle + '/') || ot.startsWith(needle + '-') || bnd.test(ot);
            }});
            if (pfx) return pfx;
        }}
        for (const needle of cList) {{
            // Pass 3: Substring fallback
            const sub = cleanOpts.find(o => {{
                const ot = String(o.text || o.innerText || o.textContent || '').toLowerCase().trim();
                return ot.includes(needle);
            }});
            if (sub) return sub;
        }}
        return null;
    }}

    function setSelectByTextOrValue(sel, targetOrCandidates) {{
        if (!sel || !targetOrCandidates) return false;
        const hitOpt = findBestOptionMatch(sel.options, targetOrCandidates);
        if (!hitOpt) return false;
        sel.value = hitOpt.value;
        sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
        sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
        if (sel.style) sel.style.outline = '2px solid #10b981';
        return true;
    }}

    function findInputsByHints(hints, exactWordHints, excludeHints) {{
        const matches = [];
        const nodes = document.querySelectorAll('input:not([type="hidden"]):not([type="password"]):not([type="file"]):not([type="radio"]):not([type="checkbox"]), textarea');
        for (const el of nodes) {{
            if (!isVisible(el)) continue;
            const hay = getElHintText(el);
            if (/\\bsearch\\b/i.test(hay) && !hints.includes('spotify') && !hints.includes('apple')) continue;
            if (excludeHints && excludeHints.some(ex => hay.includes(ex))) continue;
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

    function selectReactCombobox(labelHints, valueOrCandidates, excludeHints) {{
        const cands = (Array.isArray(valueOrCandidates) ? valueOrCandidates : [valueOrCandidates]).filter(Boolean);
        if (!cands.length) return false;
        const triggers = Array.from(document.querySelectorAll(
            '[role="combobox"], button[aria-haspopup="listbox"], [data-testid*="select"], [data-testid*="genre"], [class*="select__control"], [class*="-control"]'
        )).filter(isVisible);
        for (const tr of triggers) {{
            const hay = getElHintText(tr);
            if (!labelHints.some(h => hay.includes(h))) continue;
            if (excludeHints && excludeHints.some(ex => hay.includes(ex))) continue;
            const curTxt = (tr.innerText || tr.textContent || tr.value || '').toLowerCase().trim();
            if (cands.some(c => curTxt === String(c).toLowerCase().trim())) {{
                if (tr.style) tr.style.outline = '2px solid #10b981';
                return true;
            }}
            const PtrEv = typeof window.PointerEvent === 'function' ? window.PointerEvent : window.MouseEvent;
            tr.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
            tr.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
            if (typeof tr.click === 'function') tr.click();
            const searchInp = tr.tagName === 'INPUT' ? tr : tr.querySelector('input');
            if (searchInp) {{
                setReactValue(searchInp, cands[0]);
            }}
            const opts = Array.from(document.querySelectorAll(
                '[role="option"], [role="listbox"] li, [data-radix-collection-item], ul[role="menu"] li, [class*="select__option"], [class*="-option"]'
            )).filter(isVisible);
            const hit = findBestOptionMatch(opts, cands);
            if (hit) {{
                hit.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
                hit.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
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

        // Release / Album / Single Title (TuneCore Singles use 'Single Title' / 'Song Title'; Albums use 'Album Title')
        const releaseTitleHints = (DATA.releaseMode === 'single')
            ? ['single title', 'release title', 'song title', 'name of single', 'title of single', 'title of release', 'album title', 'release name', 'albumtitle']
            : ['album title', 'release title', 'album name', 'ep title', 'name of album', 'title of release', 'single title', 'albumtitle'];
        const albumEls = findInputsByHints(releaseTitleHints, null, ['title version', 'version', 'subtitle']);
        let usedAlbumEl = null;
        if (albumEls.length && setReactValue(albumEls[0], DATA.releaseTitle)) {{
            usedAlbumEl = albumEls[0];
            passFilled++;
        }}

        // Record Label & Mandatory Copyright (C) / (P) Lines (TuneCore + DistroKid)
        if (DATA.recordLabel) {{
            const labelEls = findInputsByHints(['record label', 'label name', 'custom label', 'recordlabel', 'label']);
            for (const el of labelEls.slice(0, 2)) {{
                if (setReactValue(el, DATA.recordLabel)) passFilled++;
            }}
        }}
        if (DATA.copyrightHolder) {{
            const copyOwnerEls = findInputsByHints([
                'copyright holder', 'copyright owner', 'p line', 'c line', 'phonogram', 'phonographic copyright',
                'sound recording copyright', 'composition copyright', 'c copyright', 'p copyright',
                '(c)', '(p)', 'rights holder', 'c_holder', 'p_holder'
            ]);
            copyOwnerEls.forEach(el => {{ if (setReactValue(el, DATA.copyrightHolder)) passFilled++; }});
        }}
        if (DATA.copyrightYear) {{
            const copyYearEls = findInputsByHints([
                'copyright year', 'p year', 'c year', 'copyrightyear', 'recording year', 'year of release'
            ]);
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

        // Genre, Secondary Genre & Language (Native <select> + DistroKid/TuneCore React Combobox with Exact->Fallback Priority)
        const selectsNow = Array.from(document.querySelectorAll('select')).filter(isVisible);
        const priCands = (DATA.primaryGenreCandidates && DATA.primaryGenreCandidates.length) ? DATA.primaryGenreCandidates : (DATA.primaryGenre ? [DATA.primaryGenre] : []);
        const secCands = (DATA.secondaryGenreCandidates && DATA.secondaryGenreCandidates.length) ? DATA.secondaryGenreCandidates : (DATA.secondaryGenre ? [DATA.secondaryGenre] : []);
        let priGenreDone = false;
        let secGenreDone = false;
        let langFilled = false;
        let matchedPriGenre = '';
        let matchedSecGenre = '';
        let matchedLang = '';
        const genreSelects = [];
        for (const sel of selectsNow) {{
            const meta = `${{sel.id}} ${{sel.name}} ${{sel.getAttribute('aria-label') || ''}} ${{getElHintText(sel)}}`.toLowerCase();
            if (meta.includes('language') || meta.includes('lang')) {{
                if (setSelectByTextOrValue(sel, DATA.language)) {{ passFilled++; langFilled = true; matchedLang = DATA.language; }}
            }} else if (meta.includes('genre')) {{
                genreSelects.push({{ sel, meta }});
            }}
        }}
        for (const item of genreSelects) {{
            const isSec = /secondary|subgenre|sub-genre|genre.?2|alternate genre|optional/i.test(item.meta);
            if (isSec) {{
                if (!secGenreDone && secCands.length && setSelectByTextOrValue(item.sel, secCands)) {{
                    secGenreDone = true;
                    matchedSecGenre = secCands[0];
                    passFilled++;
                }} else if (!secCands.length && item.sel.options && item.sel.options.length > 0) {{
                    // Reset leftover secondary genre cleanly when Secondary Genre is None (Optional)
                    const opt0Txt = String(item.sel.options[0].text || '').toLowerCase();
                    if (item.sel.selectedIndex > 0 && /select|optional|none|choose|--|^$/.test(opt0Txt)) {{
                        item.sel.selectedIndex = 0;
                        item.sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                }}
            }} else if (!priGenreDone && priCands.length && setSelectByTextOrValue(item.sel, priCands)) {{
                priGenreDone = true;
                matchedPriGenre = priCands[0];
                passFilled++;
            }} else if (!secGenreDone && secCands.length && genreSelects.length >= 2 && setSelectByTextOrValue(item.sel, secCands)) {{
                secGenreDone = true;
                matchedSecGenre = secCands[0];
                passFilled++;
            }}
        }}
        if (!priGenreDone && priCands.length && selectReactCombobox(['primary genre', 'main genre', 'genre'], priCands, ['secondary', 'subgenre', 'sub-genre', 'optional'])) {{
            priGenreDone = true;
            matchedPriGenre = priCands[0];
            passFilled++;
        }}
        if (!secGenreDone && secCands.length && selectReactCombobox(['secondary genre', 'sub-genre', 'subgenre', 'genre 2'], secCands)) {{
            secGenreDone = true;
            matchedSecGenre = secCands[0];
            passFilled++;
        }}
        if (!langFilled && DATA.language && selectReactCombobox(['language', 'audio language', 'track language', 'metadata language'], DATA.language)) {{
            langFilled = true;
            matchedLang = DATA.language;
            passFilled++;
        }}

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

        // Track Titles (1..N) — exclude Album Header & Version inputs so Single/Album titles never collide
        const rawTrackTitleEls = findInputsByHints(
            ['track title', 'song title', 'track name', 'title of song', 'title of track', 'name of song', 'songtitle'],
            ['title'],
            ['title version', 'version', 'subtitle']
        );
        const trackTitleEls = (usedAlbumEl && (DATA.releaseMode === 'album' || rawTrackTitleEls.length > DATA.tracks.length))
            ? rawTrackTitleEls.filter(el => el !== usedAlbumEl)
            : rawTrackTitleEls;
        if (trackTitleEls.length) {{
            DATA.tracks.forEach((tr, idx) => {{
                const trTitleVal = (DATA.releaseMode === 'single' && idx === 0)
                    ? (DATA.releaseTitle || tr.title)
                    : tr.title;
                if (idx < trackTitleEls.length && trTitleVal && setReactValue(trackTitleEls[idx], trTitleVal)) {{
                    passFilled++;
                }}
            }});
        }}

        // Track-level Explicit, Instrumental & Cover-Song radio controls (DistroKid & TuneCore)
        passFilled += clickRadioByPrompt(['cover song', 'original song', 'did you write'], ['no', 'original']);
        DATA.tracks.forEach((tr, idx) => {{
            passFilled += clickRadioByPrompt(['explicit'], tr.explicit ? ['yes', 'explicit'] : ['no', 'clean', 'not explicit'], idx);
            passFilled += clickRadioByPrompt(['instrumental', 'contain lyrics'], tr.instrumental ? ['instrumental', 'yes'] : ['lyrics', 'vocals', 'no'], idx);
        }});
        const featEls = findInputsByHints(['featured artist', 'featuring']);
        DATA.tracks.forEach((tr, idx) => {{
            if (tr.featured && idx < featEls.length && setReactValue(featEls[idx], tr.featured)) passFilled++;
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

        // Apple Music & DistroKid "Add credits for each song on this release" (Performer + Producer per song, multi-role + Selectize/React-Select aware)
        function isDropdownSearchInput(inp) {{
            if (!inp) return true;
            if (inp.getAttribute('aria-autocomplete') === 'list') return true;
            return Boolean(inp.closest('.selectize-control, .selectize-input, [class*="select__control"], [class*="-control"], [role="combobox"]'));
        }}

        function findNameInputsInBlock(blk) {{
            if (!blk) return [];
            return Array.from(
                blk.querySelectorAll('input:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]):not([type="file"]):not([type="button"]):not([type="submit"])')
            ).filter(inp => isVisible(inp) && !isDropdownSearchInput(inp));
        }}

        function findRoleControlInBlock(blk) {{
            if (!blk) return null;
            return (
                blk.querySelector('select')
                || blk.querySelector('.selectize-control, .selectize-input, [role="combobox"], button[aria-haspopup="listbox"], [class*="select__control"], [class*="-control"]')
            );
        }}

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
                for (let d = 0; d < 5 && blk; d++) {{
                    const bTxt = (blk.innerText || blk.textContent || '').toLowerCase();
                    if (new RegExp(`\\\\b${{excludeWord}}\\\\b`, 'i').test(bTxt)) break;
                    const roleCtrl = findRoleControlInBlock(blk);
                    const nameInps = findNameInputsInBlock(blk);
                    if (roleCtrl && nameInps.length > 0) {{
                        if (!blocks.includes(blk)) blocks.push(blk);
                        break;
                    }}
                    blk = blk.parentElement;
                }}
            }}
            return blocks;
        }}

        function collectCreditPairsInBlock(blk) {{
            // Supports both single-slot block and multi-slot block expanded via "+ Add another performer/producer"
            const pairs = [];
            const nameInps = findNameInputsInBlock(blk);
            if (!nameInps.length) return pairs;
            nameInps.forEach((inp) => {{
                let row = inp.parentElement;
                let roleCtrl = null;
                for (let d = 0; d < 4 && row && blk.contains(row); d++) {{
                    const cand = findRoleControlInBlock(row);
                    const subNames = findNameInputsInBlock(row);
                    if (cand && subNames.length === 1) {{
                        roleCtrl = cand;
                        break;
                    }}
                    row = row.parentElement;
                }}
                if (!roleCtrl) {{
                    const allCtrls = Array.from(
                        blk.querySelectorAll('select, .selectize-control, [role="combobox"], button[aria-haspopup="listbox"], [class*="select__control"], [class*="-control"]')
                    );
                    const idx = pairs.length;
                    roleCtrl = allCtrls[Math.min(idx, Math.max(0, allCtrls.length - 1))] || findRoleControlInBlock(blk);
                }}
                pairs.push({{ roleCtrl, nameInp: inp, scopeEl: row || blk }});
            }});
            return pairs;
        }}

        function selectRoleExactOrFallback(scopeEl, roleCtrl, priorityRoles) {{
            const root = scopeEl || (roleCtrl ? roleCtrl.parentElement : null);
            if (!root && !roleCtrl) return false;

            const sel = (roleCtrl && roleCtrl.tagName === 'SELECT') ? roleCtrl : (root ? root.querySelector('select') : null);
            if (sel && sel.options && sel.options.length) {{
                let matchedVal = null;
                for (const role of priorityRoles) {{
                    const needle = String(role || '').toLowerCase().trim();
                    if (!needle) continue;
                    for (const opt of Array.from(sel.options)) {{
                        const ov = String(opt.value || '').toLowerCase().trim();
                        const ot = String(opt.text || '').toLowerCase().trim();
                        if (ot === 'select a role' || ov === '') continue;
                        if (ov === needle || ot === needle) {{ matchedVal = opt.value; break; }}
                    }}
                    if (matchedVal !== null) break;
                }}
                if (matchedVal === null) {{
                    for (const role of priorityRoles) {{
                        const needle = String(role || '').toLowerCase().trim();
                        if (!needle) continue;
                        for (const opt of Array.from(sel.options)) {{
                            const ov = String(opt.value || '').toLowerCase().trim();
                            const ot = String(opt.text || '').toLowerCase().trim();
                            if (ot === 'select a role' || ov === '') continue;
                            if (ot.startsWith(needle) || ot.includes(needle)) {{ matchedVal = opt.value; break; }}
                        }}
                        if (matchedVal !== null) break;
                    }}
                }}
                if (matchedVal !== null) {{
                    // Handle Selectize.js attached directly to <select>
                    if (sel.selectize && typeof sel.selectize.setValue === 'function') {{
                        sel.selectize.setValue(matchedVal, false);
                    }}
                    sel.value = matchedVal;
                    sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    const visWrap = (root ? root.querySelector('.selectize-input, [class*="control"]') : null) || sel;
                    if (visWrap && visWrap.style) visWrap.style.outline = '2px solid #10b981';
                    return true;
                }}
            }}

            const combo = (roleCtrl && roleCtrl.tagName !== 'SELECT')
                ? roleCtrl
                : (root ? root.querySelector('.selectize-input, .selectize-control, [role="combobox"], button[aria-haspopup="listbox"], [class*="select__control"], [class*="-control"]') : null);

            if (combo && isVisible(combo)) {{
                const PtrEv = typeof window.PointerEvent === 'function' ? window.PointerEvent : window.MouseEvent;
                const clearBtn = combo.querySelector('.remove, [aria-label*="Remove"], [aria-label*="Clear"], [class*="clear-indicator"]');
                const curChip = (combo.innerText || combo.textContent || combo.value || '').replace(/[×x]\\s*$/i, '').toLowerCase().trim();

                for (const role of priorityRoles) {{
                    const needle = String(role || '').toLowerCase().trim();
                    if (!needle) continue;
                    if (curChip && curChip === needle) {{
                        if (combo.style) combo.style.outline = '2px solid #10b981';
                        return true;
                    }}
                    if (clearBtn && curChip && curChip !== 'select a role') {{
                        try {{ clearBtn.click(); }} catch (_e) {{}}
                    }}
                    combo.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
                    combo.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
                    if (typeof combo.click === 'function') combo.click();

                    const searchInp = combo.querySelector('input');
                    if (searchInp && isVisible(searchInp)) {{
                        setReactValue(searchInp, role);
                    }}

                    const opts = Array.from(
                        document.querySelectorAll(
                            '[role="option"], [role="listbox"] li, [data-radix-collection-item], ' +
                            '.selectize-dropdown-content .option, .selectize-dropdown .option, ' +
                            '[class*="select__option"], [class*="-option"]'
                        )
                    ).filter(isVisible);
                    const hit = opts.find(o => (o.innerText || o.textContent || '').toLowerCase().trim() === needle)
                        || opts.find(o => (o.innerText || o.textContent || '').toLowerCase().includes(needle));
                    if (hit) {{
                        hit.dispatchEvent(new PtrEv('pointerdown', {{ bubbles: true, cancelable: true, button: 0 }}));
                        hit.dispatchEvent(new MouseEvent('mousedown', {{ bubbles: true, cancelable: true, button: 0 }}));
                        hit.click();
                        if (combo.style) combo.style.outline = '2px solid #10b981';
                        return true;
                    }}
                }}
            }}
            return false;
        }}

        // Expand "Add credits for each song on this release" even if clickable div/span/label/button
        const creditHdrCandidates = Array.from(
            document.querySelectorAll('button, [role="button"], a, div, span, label, summary')
        ).filter(isVisible);
        for (const el of creditHdrCandidates) {{
            const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
            if (txt.length > 90) continue;
            if (/^[-+−🎵\\s]*add credits for each song/i.test(txt)) {{
                const exp = el.getAttribute('aria-expanded');
                if (exp === 'false' || (exp !== 'true' && findCreditBlocks('performer', 'producer').length === 0)) {{
                    el.click();
                }}
                break;
            }}
        }}

        function applyCreditsToBlocks(kindWord, excludeWord, addBtnRegex, trackCreditGetter, fallbackPriorityRoles, fallbackName) {{
            const blocks = findCreditBlocks(kindWord, excludeWord);
            blocks.forEach((blk, trackIdx) => {{
                const tr = DATA.tracks[Math.min(trackIdx, DATA.tracks.length - 1)] || {{}};
                const desiredList = trackCreditGetter(tr);
                let slots = collectCreditPairsInBlock(blk);

                // If track specifies multiple roles/names and extra slot isn't rendered yet, click "+ Add another performer/producer"
                if (desiredList.length > slots.length) {{
                    const addLink = Array.from(blk.querySelectorAll('a, button, span, [role="button"]'))
                        .find(n => isVisible(n) && addBtnRegex.test((n.innerText || n.textContent || '').trim()));
                    if (addLink) {{
                        for (let k = slots.length; k < Math.min(desiredList.length, 4); k++) {{
                            addLink.click();
                        }}
                        slots = collectCreditPairsInBlock(blk);
                    }}
                }}

                slots.forEach((slot, sIdx) => {{
                    const cred = desiredList[Math.min(sIdx, Math.max(0, desiredList.length - 1))] || {{}};
                    const rolesTry = cred.role ? [cred.role, ...fallbackPriorityRoles] : fallbackPriorityRoles;
                    if (selectRoleExactOrFallback(slot.scopeEl, slot.roleCtrl, rolesTry)) passFilled++;
                    const nm = cred.name || fallbackName;
                    if (slot.nameInp && nm && setReactValue(slot.nameInp, nm)) passFilled++;
                }});
            }});
        }}

        applyCreditsToBlocks(
            'performer',
            'producer',
            /\\+?\\s*add another performer/i,
            (tr) => (Array.isArray(tr.performerCredits) && tr.performerCredits.length)
                ? tr.performerCredits
                : [{{ role: tr.performerRole || (tr.instrumental ? 'Programming' : (DATA.performerRole || 'Vocals')), name: tr.performerName || DATA.performerName || DATA.artistName }}],
            [DATA.performerRole || 'Vocals', 'Vocals', 'Lead Vocals', 'Synthesizer', 'Keyboards', 'Programming', 'Primary Artist'],
            DATA.performerName || DATA.artistName
        );

        applyCreditsToBlocks(
            'producer',
            'performer',
            /\\+?\\s*add another producer/i,
            (tr) => (Array.isArray(tr.producerCredits) && tr.producerCredits.length)
                ? tr.producerCredits
                : [{{ role: tr.producerRole || DATA.producerRole || 'Producer', name: tr.producerName || DATA.producerName || `${{DATA.songwriterFirst}} ${{DATA.songwriterLast}}`.trim() || DATA.artistName }}],
            [DATA.producerRole || 'Producer', 'Producer', 'Executive Producer', 'Co-Producer'],
            DATA.producerName || `${{DATA.songwriterFirst}} ${{DATA.songwriterLast}}`.trim() || DATA.artistName
        );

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

        // Highlight File Upload Pickers + Repair missing image accept attrs on Artwork Inputs (TuneCore / DistroKid)
        let hasArtworkTarget = false;
        let hasArtworkPreview = false;
        const fileInputs = Array.from(document.querySelectorAll('input[type="file"]'));
        let audioIdx = 0;
        fileInputs.forEach((fIn) => {{
            const accept = (fIn.getAttribute('accept') || '').toLowerCase();
            const container = fIn.closest('div, label, section, form') || fIn.parentElement;
            const cText = (container ? (container.innerText || container.textContent || '') : '').toLowerCase();
            const fMeta = `${{fIn.id}} ${{fIn.name}} ${{fIn.className}} ${{accept}} ${{cText.slice(0, 260)}}`.toLowerCase();
            const isImgInput = (
                (fMeta.includes('image') || fMeta.includes('art') || fMeta.includes('cover') || fMeta.includes('jpg') || fMeta.includes('png'))
                && !accept.includes('audio')
            );
            if (isImgInput) {{
                hasArtworkTarget = true;
                if (!accept) {{
                    try {{ fIn.setAttribute('accept', 'image/jpeg,image/png,image/gif,image/*'); }} catch (_e) {{}}
                }}
                if (fIn.files && fIn.files.length > 0) hasArtworkPreview = true;
            }}
            if (!container) return;
            container.style.outline = '2px dashed #38bdf8';
            container.style.outlineOffset = '3px';
            if (!container.querySelector('.smg-distro-file-hint')) {{
                const badge = document.createElement('div');
                badge.className = 'smg-distro-file-hint';
                badge.style.cssText = 'margin-top:4px;padding:3px 8px;border-radius:5px;background:#0f172a;color:#38bdf8;font-size:11px;font-weight:700;display:inline-block;border:1px solid #0284c7;';
                if (isImgInput) {{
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

        // Also detect & outline TuneCore "Upload Artwork" button/dropzone when file input mounts lazily on click
        const artBtns = Array.from(document.querySelectorAll('button, a, [role="button"], label')).filter((b) => {{
            const t = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
            return (
                t === 'upload artwork file' || t === 'upload artwork' || t === 'replace artwork'
                || t === 'add artwork' || t.includes('upload artwork file') || t.includes('upload art')
                || t.includes('upload cover')
            );
        }});
        if (artBtns.length > 0) {{
            hasArtworkTarget = true;
            artBtns.forEach((b) => {{
                b.style.outline = '2px dashed #10b981';
                b.style.outlineOffset = '3px';
            }});
        }}
        const pageTxtLow = (document.body ? (document.body.innerText || '') : '').toLowerCase();
        if (
            urlLower.includes('artwork') || pageTxtLow.includes('upload artwork file')
            || pageTxtLow.includes('replace artwork') || pageTxtLow.includes('cover art creator')
        ) {{
            hasArtworkTarget = true;
        }}

        return {{ filled: passFilled, hasArtworkTarget, hasArtworkPreview, matchedPriGenre, matchedSecGenre, matchedLang }};
    }}

    const p0Res = populateFieldsPass();
    filledCount += p0Res.filled;
    let hasArtworkTarget = !!p0Res.hasArtworkTarget;

    // Deferred re-fill passes + short-lived DOM observer for multi-track AJAX expansion
    setTimeout(() => {{
        const extra1 = populateFieldsPass();
        if (extra1.hasArtworkTarget) hasArtworkTarget = true;
        const banner = document.getElementById('smg-distro-autofill-toast');
        if (banner && extra1.filled > 0) {{
            banner.textContent = `✅ Auto-Filled ${{DATA.platform}} (${{DATA.trackCount}} Track${{DATA.trackCount > 1 ? 's' : ''}} + Radios + Hook MM:SS) • Click Cover & WAV Pickers!`;
        }}
    }}, 450);
    setTimeout(() => {{ populateFieldsPass(); }}, 1200);

    // Detect multi-step stage name for TuneCore / DistroKid toast feedback
    let stageHint = DATA.platform;
    if (urlLower.includes('tunecore')) {{
        if (urlLower.includes('artwork') || hasArtworkTarget) stageHint = 'TuneCore Artwork Upload';
        else if (urlLower.includes('/singles/new') || urlLower.includes('/albums/new')) stageHint = 'TuneCore Upload Step';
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

    return {{ ok: true, platform: DATA.platform, stage: stageHint, filled: filledCount, trackCount: DATA.trackCount, hasArtworkTarget, priGenre: p0Res.matchedPriGenre || (DATA.primaryGenreCandidates || [DATA.primaryGenre])[0] || '', secGenre: p0Res.matchedSecGenre || '', language: p0Res.matchedLang || DATA.language || '' }};
}})();
"""

    @staticmethod
    def build_cover_upload_js(
        cover_path: str | Path,
        trigger_button: bool = True,
    ) -> str:
        """
        Directly uploads the staged 3000x3000px RGB Cover Art into TuneCore / DistroKid's
        Upload Artwork step via DataTransfer (input[type="file"] + DragEvent drop) and
        falls back to clicking 'UPLOAD ARTWORK FILE' (intercepted by DistroWebEnginePage.chooseFiles).
        """
        import base64
        cov_p = Path(cover_path)
        raw_bytes = cov_p.read_bytes() if cov_p.exists() else b""
        b64_data = base64.b64encode(raw_bytes).decode("ascii")
        ext = cov_p.suffix.lower()
        mime = "image/png" if ext == ".png" else "image/jpeg"
        fname = cov_p.name or "Cover_Art_3000x3000.jpg"
        payload_json = json.dumps(
            {
                "b64": b64_data,
                "filename": fname,
                "mime": mime,
                "triggerButton": bool(trigger_button),
            },
            ensure_ascii=False,
        )
        return f"""
(function() {{
    const CFG = {payload_json};
    if (!CFG.b64) return {{ ok: false, reason: 'missing_cover_bytes' }};

    function buildFileObj() {{
        const binStr = atob(CFG.b64);
        const len = binStr.length;
        const bytes = new Uint8Array(len);
        for (let i = 0; i < len; i++) bytes[i] = binStr.charCodeAt(i);
        const file = new File([bytes], CFG.filename, {{ type: CFG.mime, lastModified: Date.now() }});
        const dt = new DataTransfer();
        dt.items.add(file);
        return {{ file, dt }};
    }}

    function isAudioOnlyInput(fIn) {{
        const acc = (fIn.getAttribute('accept') || '').toLowerCase();
        const meta = `${{fIn.id}} ${{fIn.name}} ${{acc}}`.toLowerCase();
        if (acc && (acc.includes('audio') || acc.includes('.wav') || acc.includes('.mp3') || acc.includes('.flac')) && !acc.includes('image')) {{
            return true;
        }}
        if ((meta.includes('track') || meta.includes('audio')) && !meta.includes('art') && !meta.includes('cover')) {{
            return true;
        }}
        return false;
    }}

    function isArtworkInput(fIn) {{
        if (isAudioOnlyInput(fIn)) return false;
        const acc = (fIn.getAttribute('accept') || '').toLowerCase();
        const ctx = (fIn.closest('section, form, div, label') || fIn.parentElement);
        const cTxt = (ctx ? (ctx.innerText || ctx.textContent || '') : '').toLowerCase();
        const meta = `${{fIn.id}} ${{fIn.name}} ${{fIn.className}} ${{acc}} ${{cTxt.slice(0, 320)}}`.toLowerCase();
        return (
            meta.includes('image') || meta.includes('art') || meta.includes('cover')
            || meta.includes('jpg') || meta.includes('jpeg') || meta.includes('png')
            || window.location.href.toLowerCase().includes('artwork')
        );
    }}

    const {{ dt }} = buildFileObj();
    const allFileInputs = Array.from(document.querySelectorAll('input[type="file"]'));
    let targets = allFileInputs.filter(isArtworkInput);
    if (targets.length === 0 && allFileInputs.length > 0) {{
        // On a dedicated Artwork step, any non-audio file input is the artwork uploader
        targets = allFileInputs.filter((fIn) => !isAudioOnlyInput(fIn));
    }}

    let attachedInputs = 0;
    targets.forEach((fIn) => {{
        try {{
            if (!fIn.getAttribute('accept')) {{
                fIn.setAttribute('accept', 'image/jpeg,image/png,image/gif,image/*');
            }}
            if (fIn._valueTracker && typeof fIn._valueTracker.setValue === 'function') {{
                fIn._valueTracker.setValue('');
            }}
            fIn.files = dt.files;
            fIn.dispatchEvent(new Event('input', {{ bubbles: true }}));
            fIn.dispatchEvent(new Event('change', {{ bubbles: true }}));
            attachedInputs++;
        }} catch (_e) {{}}
    }});

    // Also dispatch drop event on TuneCore / DistroKid artwork dropzone container
    let droppedZone = false;
    const dropSelectors = [
        '[class*="dropzone"]',
        '[class*="artwork"]',
        '[class*="cover"]',
        '[role="presentation"]',
        '[data-testid*="artwork"]',
        '[data-testid*="cover"]',
    ];
    const dropCandidates = Array.from(document.querySelectorAll(dropSelectors.join(',')));
    if (targets.length > 0 && targets[0].parentElement) {{
        dropCandidates.unshift(targets[0].parentElement);
    }}
    // Also match dashed-border container near "Upload Artwork" or "Cover Art Templates"
    const allContainers = Array.from(document.querySelectorAll('section, div, label, form'));
    for (const el of allContainers) {{
        const t = (el.innerText || '').toLowerCase();
        if ((t.includes('upload artwork') || t.includes('cover art creator') || t.includes('cover art templates')) && el.children.length >= 1) {{
            if (!dropCandidates.includes(el)) dropCandidates.push(el);
        }}
    }}
    for (const dz of dropCandidates.slice(0, 6)) {{
        try {{
            for (const evType of ['dragenter', 'dragover', 'drop']) {{
                let ev;
                try {{
                    ev = new DragEvent(evType, {{ bubbles: true, cancelable: true, dataTransfer: dt }});
                }} catch (_de) {{
                    ev = new Event(evType, {{ bubbles: true, cancelable: true }});
                    try {{ Object.defineProperty(ev, 'dataTransfer', {{ value: dt }}); }} catch (_p) {{}}
                }}
                dz.dispatchEvent(ev);
            }}
            droppedZone = true;
        }} catch (_e) {{}}
    }}

    // Fallback: if React mounts <input type="file"> lazily on click (no file input attached yet),
    // click "UPLOAD ARTWORK FILE" so DistroWebEnginePage.chooseFiles() silently supplies Cover Art!
    let clickedButton = false;
    if (CFG.triggerButton && attachedInputs === 0) {{
        const isVis = (el) => {{
            if (!el) return false;
            const s = window.getComputedStyle(el);
            return s.display !== 'none' && s.visibility !== 'hidden';
        }};
        const btns = Array.from(document.querySelectorAll('button, a, [role="button"], label')).filter(isVis);
        const artBtn = btns.find((b) => {{
            const txt = (b.innerText || b.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
            return (
                txt === 'upload artwork file'
                || txt.includes('upload artwork file')
                || txt === 'upload artwork'
                || txt === 'replace artwork'
                || txt === 'add artwork'
                || txt.includes('upload art')
                || txt.includes('upload cover art')
                || txt.includes('upload image')
                || txt.includes('choose cover')
            );
        }});
        if (artBtn) {{
            try {{
                artBtn.click();
                clickedButton = true;
            }} catch (_e) {{}}
        }}
    }}

    return {{
        ok: attachedInputs > 0 || droppedZone || clickedButton,
        attachedInputs,
        droppedZone,
        clickedButton,
        filename: CFG.filename,
    }};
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
