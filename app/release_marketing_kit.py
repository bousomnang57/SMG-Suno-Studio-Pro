"""
SMG Suno Studio Pro — 1-Click Release Marketing, Spotify Editorial Pitch & Split Sheet Kit.
Uses the active AI provider (Google Gemini or OpenAI GPT) when configured, with an instant
high-craft offline generator (English + Khmer) so it works 100% reliably everywhere.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Dict

from app.distro_packager import clean_lyrics_for_stores


class ReleaseMarketingKit:
    """Generates store-ready promotional packs, Spotify pitches, YouTube SEO, social captions & split sheets."""

    @staticmethod
    def _extract_hook_snippet(lyrics: str) -> str:
        cleaned = clean_lyrics_for_stores(lyrics or "")
        lines = [
            ln.strip()
            for ln in cleaned.splitlines()
            if ln.strip() and not (ln.strip().startswith("[") and ln.strip().endswith("]"))
        ]
        if not lines:
            return ""
        mid = min(len(lines) - 1, max(0, len(lines) // 3))
        return " / ".join(lines[mid:mid + 2])[:140]

    @staticmethod
    def _build_local_pack(
        title: str,
        artist: str,
        genre: str,
        mood: str,
        language: str,
        lyrics: str,
        bpm: str,
        key_sig: str,
        isrc: str,
        upc: str,
        distributor: str,
        account_label: str,
    ) -> Dict[str, str]:
        t = (title or "Untitled Track").strip()
        a = (artist or "SMG Studio").strip()
        g = (genre or "Modern Pop").strip()
        m = (mood or "Emotional & Cinematic").strip()
        lang = (language or "English").strip()
        is_kh = ("khmer" in lang.lower()) or ("ខ្មែរ" in lang) or any(0x1780 <= ord(c) <= 0x17FF for c in (t + lyrics))
        hook = ReleaseMarketingKit._extract_hook_snippet(lyrics)
        today = datetime.date.today().isoformat()
        clean_tag = re.sub(r"[^a-zA-Z0-9]", "", t)[:24] or "NewMusic"
        clean_art = re.sub(r"[^a-zA-Z0-9]", "", a)[:24] or "Artist"

        # 1. Spotify Editorial Pitch (strictly <= 500 chars)
        pitch = (
            f"'{t}' by {a} is a {m.lower()} {g} release ({bpm or '110 BPM'}, Key {key_sig or 'Am'}) "
            f"blending intimate studio-mastered vocals with lush organic instrumentation. "
            f"Crafted for late-night listening and curated {g} playlists"
            + (f", anchored by the chorus line \"{hook[:85]}\"." if hook else ".")
            + f" Mastered to -14 LUFS broadcast spec for seamless playlist flow."
        )
        pitch = pitch[:495]

        # 2. YouTube Official Video SEO Kit
        tags_list = [
            t, a, f"{a} {t}", f"{t} official audio", f"{t} lyrics",
            g, f"{g} 2026", m, "new music", "official audio", "lyric video",
            "indie pop", "chill vibes", "studio master",
        ]
        if is_kh:
            tags_list.extend(["Khmer song", "បទចម្រៀងថ្មី", "Khmer music 2026", "Cambodian music", "ភ្លេងខ្មែរ"])
        tags_csv = ", ".join(dict.fromkeys(x for x in tags_list if x))

        yt_seo = (
            f"TITLE:\n{a} - {t} (Official Audio / Lyric Video)\n\n"
            f"DESCRIPTION:\n"
            f"Listen to '{t}' by {a} — now streaming on Spotify, Apple Music, TikTok & all platforms.\n"
            + (f"🎵 បទចម្រៀងថ្មី «{t}» ដោយ {a} — ស្តាប់បាននៅលើ Spotify, Apple Music និង YouTube។\n" if is_kh else "")
            + f"\nGenre: {g} | Mood: {m} | Tempo: {bpm or '110 BPM'} | Key: {key_sig or 'Am'}\n"
            + (f"ISRC: {isrc}\n" if isrc else "")
            + "\nCHAPTERS:\n0:00 Intro\n0:22 Verse 1\n0:52 Chorus\n1:45 Bridge\n2:20 Final Chorus & Outro\n\n"
            + f"HASHTAGS:\n#{clean_art} #{clean_tag} #OfficialAudio #NewMusic #{re.sub(r'[^a-zA-Z0-9]', '', g)[:20] or 'Pop'}"
            + (" #KhmerMusic #បទថ្មី" if is_kh else "")
            + f"\n\nSEO TAGS (Copy into YouTube Studio):\n{tags_csv}"
        )

        # 3. TikTok / Reels / Facebook Captions (English + Khmer)
        hook_quote = f"\"{hook}\"\n\n" if hook else ""
        social = (
            f"=== 1. TIKTOK / REELS 30s HOOK CAPTION ===\n"
            f"{hook_quote}"
            f"POV: You put on '{t}' at midnight and everything hits differently 🎧✨\n"
            f"Out now on Spotify & Apple Music — save this sound!\n"
            f"#{clean_tag} #{clean_art} #NewMusic #MusicTok #FYP #MoodVibes\n\n"
            f"=== 2. FACEBOOK / INSTAGRAM LAUNCH POST ===\n"
            f"🚀 NEW RELEASE: '{t}' by {a} is officially LIVE!\n"
            f"Crafted with warm studio vocals & deep {g} energy ({m}). Drop a ❤️ if the chorus got you!\n"
            + (
                f"\n=== 3. KHMER SOCIAL CAPTION (សារផ្សព្វផ្សាយជាភាសាខ្មែរ) ===\n"
                f"🎵 បទចម្រៀងថ្មី «{t}» ដោយ {a} ចេញផ្សាយជាផ្លូវការហើយ!\n"
                f"សូមចូលរួមស្តាប់ និងចែករំលែកបន្តដើម្បីគាំទ្រស្នាដៃថ្មីនេះផងណា ❤️🎧\n"
                f"#{clean_tag} #KhmerMusic #បទថ្មី #SMGStudio"
                if is_kh else
                f"\n=== 3. SHORT TEASER CAPTION ===\n"
                f"Turn the volume up for the chorus of '{t}' 🔊🔥 Full track streaming everywhere!"
            )
        )

        # 4. Copyright & Royalty Split Sheet Summary
        split_sheet = (
            f"============================================================\n"
            f"  RELEASE METADATA & ROYALTY SPLIT SHEET SUMMARY\n"
            f"============================================================\n"
            f"Date Generated      : {today}\n"
            f"Track Title         : {t}\n"
            f"Primary Artist      : {a}\n"
            f"Genre / Mood        : {g} / {m}\n"
            f"Language            : {lang}\n"
            f"Tempo / Key         : {bpm or 'N/A'} / {key_sig or 'N/A'}\n"
            f"ISRC                : {isrc or 'Pending Assignment'}\n"
            f"UPC                 : {upc or 'Pending Assignment'}\n"
            f"Target Distributor  : {distributor or 'DistroKid / TuneCore'}\n"
            f"Distributor Account : {account_label or 'Default Profile'}\n"
            f"------------------------------------------------------------\n"
            f"RIGHTS & OWNERSHIP ALLOCATION:\n"
            f"  • Master Recording Owner : {a} (100%)\n"
            f"  • Songwriting / Lyrics   : {a} (100%)\n"
            f"  • Commercial Distribution: Cleared for Spotify, Apple Music,\n"
            f"                             YouTube Music, TikTok & Meta.\n"
            f"============================================================"
        )

        return {
            "title": t,
            "artist": a,
            "spotify_pitch": pitch,
            "youtube_seo": yt_seo,
            "social_captions": social,
            "split_sheet": split_sheet,
            "engine": "Built-In Promo Engine",
        }

    @classmethod
    def generate_promo_pack(
        cls,
        title: str,
        artist: str = "SMG Studio",
        genre: str = "Modern Pop",
        mood: str = "Emotional & Cinematic",
        language: str = "English",
        lyrics: str = "",
        bpm: str = "110 BPM",
        key_sig: str = "Am",
        isrc: str = "",
        upc: str = "",
        distributor: str = "DistroKid",
        account_label: str = "Default",
        use_ai: bool = True,
    ) -> Dict[str, str]:
        """Generates a complete 4-part Release Marketing & Spotify Pitch Pack (Gemini/OpenAI or offline)."""
        base = cls._build_local_pack(
            title=title, artist=artist, genre=genre, mood=mood, language=language,
            lyrics=lyrics, bpm=bpm, key_sig=key_sig, isrc=isrc, upc=upc,
            distributor=distributor, account_label=account_label,
        )

        if use_ai:
            try:
                from app.config import config_manager
                from app.gemini_client import generate_with_gemini, has_cloud_ai_for_model

                model_name = config_manager.get("gemini_model", "gemini-flash-lite-latest")
                has_cloud, prov_name, _ = has_cloud_ai_for_model(model_name)
                if has_cloud:
                    excerpt = clean_lyrics_for_stores(lyrics or "")[:650]
                    prompt = (
                        f"You are a Billboard music marketing director and Spotify editorial pitch writer.\n"
                        f"Create a concise JSON marketing pack for this release:\n"
                        f"- Title: {title}\n- Artist: {artist}\n- Genre: {genre}\n- Mood: {mood}\n"
                        f"- Language: {language}\n- BPM/Key: {bpm} / {key_sig}\n"
                        f"- Lyric Excerpt:\n{excerpt}\n\n"
                        f"Return ONLY valid JSON with exact keys:\n"
                        f'  "spotify_pitch": string strictly under 480 characters tailored for Spotify for Artists editors,\n'
                        f'  "youtube_seo": string with optimized Title, Description, Chapters, Hashtags, and 18 SEO tags,\n'
                        f'  "social_captions": string with 3 high-engagement TikTok/Reels/Facebook captions (include Khmer if Khmer language).\n'
                    )
                    raw = generate_with_gemini(prompt, model_name=model_name, temperature=0.75, timeout_ms=22000).strip()
                    if raw.startswith("```"):
                        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
                        raw = re.sub(r"\s*```$", "", raw).strip()
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        if parsed.get("spotify_pitch"):
                            base["spotify_pitch"] = str(parsed["spotify_pitch"]).strip()[:500]
                        if parsed.get("youtube_seo"):
                            base["youtube_seo"] = str(parsed["youtube_seo"]).strip()
                        if parsed.get("social_captions"):
                            base["social_captions"] = str(parsed["social_captions"]).strip()
                        base["engine"] = f"{prov_name} ({model_name})"
            except Exception:
                pass

        base["full_text"] = (
            f"=== SPOTIFY FOR ARTISTS EDITORIAL PITCH ({len(base['spotify_pitch'])}/500 chars) ===\n"
            f"{base['spotify_pitch']}\n\n"
            f"=== YOUTUBE OFFICIAL AUDIO / LYRIC VIDEO SEO ===\n"
            f"{base['youtube_seo']}\n\n"
            f"=== TIKTOK / REELS / FACEBOOK PROMO CAPTIONS ===\n"
            f"{base['social_captions']}\n\n"
            f"{base['split_sheet']}\n"
        )
        return base

    @staticmethod
    def save_promo_pack(pack: Dict[str, str], out_dir: str | Path) -> str:
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r'[\\/:*?"<>|]+', "", str(pack.get("title") or "Release")).strip().replace(" ", "_")[:48] or "Release"
        out_path = dest / f"{safe}_Promo_Marketing_Kit.txt"
        out_path.write_text(str(pack.get("full_text") or ""), encoding="utf-8")
        return str(out_path)
