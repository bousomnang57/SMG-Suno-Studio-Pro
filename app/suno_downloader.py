"""
Suno Music Downloader & Local Conversion Engine:
Inspired by UseSuno (usesuno.com/tools/downloader).
Downloads any public Suno Song, Hook, or Playlist as MP3, Lossless Studio WAV,
Original raw audio stream, MP4 Video Visualizer, HD Cover Artwork, or Full Production ZIP.
All decryption, audio decoding, and format conversion completes 100% locally in-app.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.error
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QThread, pyqtSignal, Qt
from app.config import hidden_subprocess_kwargs

# Standard desktop User-Agent & Suno referer headers
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
SUNO_REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://suno.com/",
    "Origin": "https://suno.com",
}

# Primary & alternate Suno CDN domains
class SunoAudioConverter:
    """Handles local audio conversion (MP3 -> Lossless PCM WAV) and Production ZIP packaging."""

    _cached_ffmpeg: Optional[str] = None

    @classmethod
    def get_ffmpeg_path(cls) -> Optional[str]:
        if cls._cached_ffmpeg and os.path.exists(cls._cached_ffmpeg):
            return cls._cached_ffmpeg

        # 1. Try PyInstaller frozen bundle directory
        if getattr(sys, "frozen", False):
            try:
                from app.config import get_resource_dir
                for base in [Path(getattr(sys, "_MEIPASS", "")), get_resource_dir()]:
                    if not base or not base.exists():
                        continue
                    for cand in [
                        base / "imageio_ffmpeg" / "binaries" / "ffmpeg.exe",
                        base / "imageio_ffmpeg" / "binaries" / "ffmpeg-win-x86_64-v7.1.exe",
                        base / "ffmpeg.exe",
                    ]:
                        if cand.exists():
                            cls._cached_ffmpeg = str(cand)
                            return str(cand)
                    bins_dir = base / "imageio_ffmpeg" / "binaries"
                    if bins_dir.exists():
                        for cand in sorted(bins_dir.glob("ffmpeg*.exe")):
                            cls._cached_ffmpeg = str(cand)
                            return str(cand)
            except Exception:
                pass

        # 2. Try bundled imageio-ffmpeg
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.exists(exe):
                cls._cached_ffmpeg = exe
                return exe
        except Exception:
            pass

        # 3. Try system PATH
        sys_ffmpeg = shutil.which("ffmpeg")
        if sys_ffmpeg:
            cls._cached_ffmpeg = sys_ffmpeg
            return sys_ffmpeg

        return None

    @classmethod
    def convert_to_mp3(
        cls,
        source_audio_path: str,
        target_mp3_path: str,
        bitrate: str = "320k",
        sample_rate: int = 44100,
    ) -> bool:
        """Convert source audio stream (e.g. .m4a / .wav / .opus) locally to high-bitrate MP3 via FFmpeg."""
        src = Path(source_audio_path)
        dst = Path(target_mp3_path)
        if not src.exists() or src.stat().st_size == 0:
            return False
        ffmpeg = cls.get_ffmpeg_path()
        if not ffmpeg:
            return False
        try:
            cmd = [
                ffmpeg, "-y",
                "-i", str(src),
                "-vn",
                "-c:a", "libmp3lame",
                "-b:a", bitrate,
                "-ar", str(sample_rate),
                "-ac", "2",
                str(dst),
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=45, **hidden_subprocess_kwargs())
            return res.returncode == 0 and dst.exists() and dst.stat().st_size > 0
        except Exception:
            return False

    @classmethod
    def convert_to_wav(
        cls,
        source_audio_path: str,
        target_wav_path: str,
        sample_rate: int = 44100,
        bit_depth: int = 16,
    ) -> bool:
        """
        Convert source MP3/M4A/audio into lossless PCM WAV locally.
        Uses bundled FFmpeg with fallback to soundfile.
        """
        src = Path(source_audio_path)
        dst = Path(target_wav_path)
        if not src.exists() or src.stat().st_size == 0:
            return False

        ffmpeg = cls.get_ffmpeg_path()
        if ffmpeg:
            try:
                codec = "pcm_s16le" if bit_depth == 16 else "pcm_s24le"
                cmd = [
                    ffmpeg, "-y",
                    "-i", str(src),
                    "-map_metadata", "-1",
                    "-fflags", "+bitexact",
                    "-acodec", codec,
                    "-ar", str(sample_rate),
                    "-ac", "2",
                    str(dst)
                ]
                res = subprocess.run(cmd, capture_output=True, timeout=30, **hidden_subprocess_kwargs())
                if res.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
                    return True
            except Exception:
                pass

        # Fallback using soundfile if available
        try:
            import soundfile as sf
            data, sr = sf.read(str(src))
            subtype = "PCM_16" if bit_depth == 16 else "PCM_24"
            sf.write(str(dst), data, sr, subtype=subtype)
            return dst.exists() and dst.stat().st_size > 0
        except Exception:
            pass

        return False

    @classmethod
    def create_production_zip(
        cls,
        output_zip_path: str,
        assets: Dict[str, str],  # {"mp3": path, "wav": path, "mp4": path, "png": path, "txt": path, "lrc": path, "json": path}
        metadata: Dict,
    ) -> str:
        """Create a complete studio production bundle (.zip) with all generated assets."""
        zip_p = Path(output_zip_path)
        zip_p.parent.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(zip_p, "w", zipfile.ZIP_DEFLATED) as zf:
            for kind, f_path in assets.items():
                if f_path and os.path.exists(f_path):
                    p = Path(f_path)
                    zf.write(p, arcname=p.name)

            # Ensure metadata JSON is included
            meta_json = json.dumps(metadata, indent=2, ensure_ascii=False)
            zf.writestr("Track_Metadata.json", meta_json)

        return str(zip_p)

    @classmethod
    def detect_best_hook_start_sec(cls, audio_path: str, lyrics: str = "") -> float:
        """Detect chorus/hook start timestamp in seconds via RMS energy & lyric structure."""
        try:
            from app.distro_packager import detect_hook_start_timestamp
            mmss = detect_hook_start_timestamp(audio_path, lyrics)
            if ":" in str(mmss):
                parts = str(mmss).split(":")
                return max(0.0, float(int(parts[0]) * 60 + int(parts[1])))
        except Exception:
            pass
        return 35.0

    @classmethod
    def extract_hook_clip(
        cls,
        source_audio_path: str,
        target_path: str,
        hook_start_sec: float = 35.0,
        duration_sec: float = 30.0,
        to_wav: bool = False,
    ) -> bool:
        """Extracts a studio-faded 15-30s Chorus/Hook clip locally as 320k MP3 or 24-bit PCM WAV."""
        src = Path(source_audio_path)
        dst = Path(target_path)
        if not src.exists() or src.stat().st_size == 0:
            return False
        ffmpeg = cls.get_ffmpeg_path()
        if not ffmpeg:
            return False
        start_s = max(0.0, float(hook_start_sec))
        dur_s = max(5.0, float(duration_sec))
        fade_out_st = max(0.5, dur_s - 0.5)
        af = f"afade=t=in:st=0:d=0.02,afade=t=out:st={fade_out_st:.2f}:d=0.50"
        try:
            cmd = [
                ffmpeg, "-y",
                "-ss", f"{start_s:.2f}",
                "-t", f"{dur_s:.2f}",
                "-i", str(src),
                "-vn",
                "-af", af,
            ]
            if to_wav:
                cmd.extend(["-acodec", "pcm_s24le", "-ar", "44100", "-ac", "2", str(dst)])
            else:
                cmd.extend(["-c:a", "libmp3lame", "-b:a", "320k", "-ar", "44100", "-ac", "2", str(dst)])
            res = subprocess.run(cmd, capture_output=True, timeout=35, **hidden_subprocess_kwargs())
            if res.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
                return True
            # Fallback from start 0 if track was shorter than start_s
            if start_s > 0.0:
                cmd[cmd.index("-ss") + 1] = "0.00"
                res2 = subprocess.run(cmd, capture_output=True, timeout=35, **hidden_subprocess_kwargs())
                return res2.returncode == 0 and dst.exists() and dst.stat().st_size > 0
        except Exception:
            pass
        return False

    @classmethod
    def embed_mp3_tags_and_cover(cls, mp3_path: str, metadata: Dict, cover_path: str = "") -> bool:
        """Embeds ID3v2 title, artist, style, lyrics (USLT), and cover artwork (APIC) into MP3."""
        p = Path(mp3_path)
        if not p.exists() or p.suffix.lower() != ".mp3":
            return False
        try:
            from mutagen.id3 import APIC, ID3, TALB, TCON, TIT2, TPE1, USLT
            from mutagen.mp3 import MP3

            audio = MP3(str(p), ID3=ID3)
            if audio.tags is None:
                audio.add_tags()
            if metadata.get("title"):
                audio.tags.add(TIT2(encoding=3, text=str(metadata["title"])))
            if metadata.get("artist"):
                audio.tags.add(TPE1(encoding=3, text=str(metadata["artist"])))
                audio.tags.add(TALB(encoding=3, text=f"{metadata['artist']} (Suno Studio)"))
            if metadata.get("style"):
                audio.tags.add(TCON(encoding=3, text=str(metadata["style"])[:120]))
            if metadata.get("lyrics"):
                audio.tags.add(USLT(encoding=3, lang="eng", desc="Lyrics", text=str(metadata["lyrics"])))
            cp = Path(cover_path) if cover_path else None
            if cp and cp.exists():
                raw_cov = cp.read_bytes()
                mime = "image/png" if raw_cov.startswith(b"\x89PNG") else "image/jpeg"
                audio.tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=raw_cov))
            audio.save()
            return True
        except Exception:
            return False


class SunoLinkParser:
    """Extracts track UUID, CDN media endpoints, and metadata from arbitrary Suno links."""

    UUID_REGEX = re.compile(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")

    @classmethod
    def extract_uuid(cls, text: str) -> Optional[str]:
        if not text:
            return None
        m = cls.UUID_REGEX.search(text.strip())
        return m.group(1).lower() if m else None

    @classmethod
    def extract_all_uuids(cls, text: str, max_limit: Optional[int] = None) -> List[str]:
        """Extract multiple unique Suno UUIDs for bulk downloading (unlimited when max_limit is None)."""
        if not text:
            return []
        matches = cls.UUID_REGEX.findall(text)
        seen = set()
        result = []
        for uid in matches:
            u_clean = uid.lower()
            if u_clean not in seen:
                seen.add(u_clean)
                result.append(u_clean)
                if max_limit is not None and max_limit > 0 and len(result) >= max_limit:
                    break
        return result

    @classmethod
    def detect_track_type(cls, text: str) -> str:
        """Detect whether input is a Suno Song, Hook, Playlist, or Direct CDN link."""
        raw = text.lower()
        if "/hook/" in raw or "hook" in raw:
            return "Hook"
        if "/playlist/" in raw:
            return "Playlist"
        if "cdn1.suno.ai" in raw or "cdn2.suno.ai" in raw:
            return "Direct CDN"
        return "Song"

    @classmethod
    def resolve_short_url(cls, url: str) -> str:
        """Resolve short redirect links like https://suno.com/s/... to their canonical URL."""
        if not url:
            return ""
        clean_url = url.strip()
        if not (clean_url.startswith("http://") or clean_url.startswith("https://")):
            clean_url = "https://" + clean_url

        try:
            req = urllib.request.Request(clean_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=6) as resp:
                return resp.geturl()
        except Exception:
            return clean_url

    @classmethod
    def parse_input(cls, input_text: str) -> Dict:
        """
        Normalize input into structured media candidate URLs.
        Supports:
          - https://suno.com/song/<UUID>
          - https://suno.com/hook/<UUID>
          - https://suno.com/playlist/<UUID>
          - https://suno.com/s/<short-id>
          - https://cdn1.suno.ai/<UUID>.mp3 (or .mp4)
          - Raw UUID string
          - Direct MP3/WAV/MP4 URLs
        """
        raw = input_text.strip()
        track_type = cls.detect_track_type(raw)
        uuid = cls.extract_uuid(raw)

        # If it's a short URL without UUID, try resolving redirects
        if not uuid and ("suno.com/s/" in raw or "app.suno.ai/s/" in raw):
            resolved = cls.resolve_short_url(raw)
            uuid = cls.extract_uuid(resolved)
            track_type = cls.detect_track_type(resolved)

        if uuid:
            return {
                "is_suno": True,
                "track_type": track_type,
                "uuid": uuid,
                "audio_url": f"https://cdn1.suno.ai/{uuid}.mp3",
                "audio_url_alt": f"https://cdn2.suno.ai/{uuid}.mp3",
                "video_url": f"https://cdn1.suno.ai/{uuid}.mp4",
                "image_url": f"https://cdn1.suno.ai/image_{uuid}.png",
                "image_large_url": f"https://cdn1.suno.ai/image_large_{uuid}.png",
                "page_url": f"https://suno.com/{'hook' if track_type == 'Hook' else 'song'}/{uuid}",
            }

        # Direct media URL fallback (e.g. from Udio or generic audio link)
        if raw.startswith("http://") or raw.startswith("https://"):
            lower = raw.lower()
            return {
                "is_suno": False,
                "track_type": "Direct Media",
                "uuid": None,
                "audio_url": raw if not lower.endswith(".mp4") else "",
                "audio_url_alt": raw,
                "video_url": raw if lower.endswith(".mp4") else "",
                "image_url": "",
                "image_large_url": "",
                "page_url": raw,
            }

        return {}

    @classmethod
    def fetch_metadata(cls, input_text: str) -> Dict:
        """
        Fetch title, style prompt, lyrics, duration, and verified media URLs from Suno's page state.
        Falls back to direct CDN endpoints if page scraping is blocked.
        """
        info = cls.parse_input(input_text)
        if not info:
            return {
                "title": "Unknown Song",
                "artist": "Suno AI",
                "track_type": "Song",
                "style": "",
                "lyrics": "",
                "audio_url": "",
                "video_url": "",
                "image_url": "",
                "duration": 0,
                "duration_str": "0:00",
                "model_version": "v4",
            }

        meta = {
            "title": f"Suno {info.get('track_type', 'Song')} {info['uuid'][:8]}" if info.get("uuid") else "Suno Track",
            "artist": "Suno AI",
            "track_type": info.get("track_type", "Song"),
            "style": "",
            "lyrics": "",
            "audio_url": info.get("audio_url", ""),
            "audio_urls": [u for u in (info.get("audio_url"), info.get("audio_url_alt")) if u],
            "video_url": info.get("video_url", ""),
            "image_url": info.get("image_url", ""),
            "image_urls": [u for u in (info.get("image_large_url"), info.get("image_url")) if u],
            "duration": 0,
            "duration_str": "0:00",
            "created_at": "",
            "model_version": "v6",
            "uuid": info.get("uuid", ""),
            "page_url": info.get("page_url", ""),
        }

        uuid_val = info.get("uuid", "")
        # 1. Primary: Official public clip JSON API (works on Suno v4/v5/v6 + CloudFront m4a + CDN2 large JPEG)
        if uuid_val and info.get("is_suno"):
            try:
                api_url = f"https://studio-api.prod.suno.com/api/clip/{uuid_val}"
                req = urllib.request.Request(api_url, headers=SUNO_REQUEST_HEADERS)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    clip = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if isinstance(clip, dict):
                    if clip.get("title"):
                        meta["title"] = str(clip["title"]).strip()
                    creator = str(clip.get("display_name") or clip.get("handle") or "").strip()
                    if creator:
                        meta["artist"] = creator
                    if clip.get("major_model_version"):
                        meta["model_version"] = str(clip["major_model_version"]).strip()
                    if clip.get("created_at"):
                        meta["created_at"] = str(clip["created_at"])[:10]

                    aud_cands: List[str] = []
                    has_encrypted_stream = False
                    for m_item in (clip.get("media_urls") or []):
                        if isinstance(m_item, dict):
                            u = str(m_item.get("url") or "").strip()
                            if m_item.get("encoding"):
                                has_encrypted_stream = True
                                continue
                            if u and "/api/forbidden" not in u.lower() and u not in aud_cands:
                                aud_cands.append(u)
                    raw_wav = str(clip.get("wav_url") or "").strip()
                    if raw_wav and "/api/forbidden" not in raw_wav.lower() and raw_wav not in aud_cands:
                        aud_cands.append(raw_wav)
                    raw_aud = str(clip.get("audio_url") or "").strip()
                    aud_forbidden = "/api/forbidden" in raw_aud.lower()
                    if raw_aud and not aud_forbidden and raw_aud not in aud_cands:
                        aud_cands.append(raw_aud)
                    for fallback_u in (
                        f"https://cdn1.suno.ai/{uuid_val}.mp3",
                        f"https://cdn2.suno.ai/{uuid_val}.mp3",
                        f"https://cdn1.suno.ai/{uuid_val}.m4a",
                        f"https://cdn2.suno.ai/{uuid_val}.m4a",
                    ):
                        if fallback_u not in aud_cands:
                            aud_cands.append(fallback_u)
                    if aud_cands:
                        meta["audio_url"] = aud_cands[0]
                        meta["audio_urls"] = aud_cands
                    meta["audio_protected"] = bool(aud_forbidden or has_encrypted_stream)

                    raw_vid = str(clip.get("video_url") or "").strip()
                    if raw_vid and "/api/forbidden" not in raw_vid.lower():
                        meta["video_url"] = raw_vid

                    img_cands: List[str] = []
                    for ik in ("image_large_url", "image_url"):
                        iu = str(clip.get(ik) or "").strip()
                        if iu and "/api/forbidden" not in iu.lower() and iu not in img_cands:
                            img_cands.append(iu)
                    for fallback_img in (
                        f"https://cdn2.suno.ai/image_large_{uuid_val}.jpeg",
                        f"https://cdn2.suno.ai/image_{uuid_val}.jpeg",
                        f"https://cdn1.suno.ai/image_large_{uuid_val}.png",
                        f"https://cdn1.suno.ai/image_{uuid_val}.png",
                    ):
                        if fallback_img not in img_cands:
                            img_cands.append(fallback_img)
                    if img_cands:
                        meta["image_url"] = img_cands[0]
                        meta["image_urls"] = img_cands

                    clip_meta = clip.get("metadata") or {}
                    if isinstance(clip_meta, dict):
                        if clip_meta.get("tags"):
                            meta["style"] = str(clip_meta["tags"]).strip()
                        if clip_meta.get("prompt"):
                            meta["lyrics"] = str(clip_meta["prompt"]).strip()
                        if clip_meta.get("duration"):
                            dur = float(clip_meta["duration"])
                            meta["duration"] = int(dur)
                            meta["duration_str"] = f"{int(dur // 60)}:{int(dur % 60):02d}"
            except Exception:
                pass

        page_url = info.get("page_url")
        if page_url and info.get("is_suno") and (not meta["style"] or not meta["lyrics"] or meta["title"].startswith("Suno ")):
            try:
                req = urllib.request.Request(page_url, headers=SUNO_REQUEST_HEADERS)
                with urllib.request.urlopen(req, timeout=6) as resp:
                    html = resp.read().decode("utf-8", errors="ignore")

                # 2. Modern Next.js App Router (__next_f) & Legacy __NEXT_DATA__ JSON state fallback
                next_m = re.search(r'<script\s+id="__NEXT_DATA__"\s+type="application/json">([^<]+)</script>', html)
                if next_m:
                    try:
                        data = json.loads(next_m.group(1))

                        def _search_clip(node):
                            if isinstance(node, dict):
                                if "audio_url" in node or ("title" in node and "id" in node):
                                    return node
                                for v in node.values():
                                    res = _search_clip(v)
                                    if res:
                                        return res
                            elif isinstance(node, list):
                                for item in node:
                                    res = _search_clip(item)
                                    if res:
                                        return res
                            return None

                        clip = _search_clip(data)
                        if clip:
                            if clip.get("title") and meta["title"].startswith("Suno "):
                                meta["title"] = clip["title"].strip()
                            if clip.get("audio_url") and "/api/forbidden" not in str(clip["audio_url"]).lower():
                                meta["audio_url"] = clip["audio_url"]
                            if clip.get("video_url") and "/api/forbidden" not in str(clip["video_url"]).lower():
                                meta["video_url"] = clip["video_url"]
                            if clip.get("image_large_url") or clip.get("image_url"):
                                meta["image_url"] = clip.get("image_large_url") or clip["image_url"]
                            if clip.get("display_name") and meta["artist"] == "Suno AI":
                                meta["artist"] = clip["display_name"].strip()
                            if clip.get("major_model_version"):
                                meta["model_version"] = clip["major_model_version"]

                            clip_meta = clip.get("metadata", {})
                            if isinstance(clip_meta, dict):
                                if clip_meta.get("tags") and not meta["style"]:
                                    meta["style"] = clip_meta["tags"].strip()
                                if clip_meta.get("prompt") and not meta["lyrics"]:
                                    meta["lyrics"] = clip_meta["prompt"].strip()
                                if clip_meta.get("duration") and meta["duration"] == 0:
                                    dur = float(clip_meta["duration"])
                                    meta["duration"] = int(dur)
                                    meta["duration_str"] = f"{int(dur // 60)}:{int(dur % 60):02d}"
                    except Exception:
                        pass

                # 2b. App Router RSC (__next_f) direct CDN asset URLs & public /hook/ parent song linker
                rsc_plain = html.replace('\\"', '"').replace("\\n", "\n")
                linked_song_ids: List[str] = []
                for sm in re.findall(r'"(?:song_id|clip_id|original_song_id)"\s*:\s*"([0-9a-fA-F\-]{36})"', rsc_plain):
                    sid = sm.lower()
                    if sid != uuid_val and sid not in linked_song_ids:
                        linked_song_ids.append(sid)

                if linked_song_ids and (not meta["lyrics"] or meta["title"].startswith("Suno ")):
                    for pid in linked_song_ids[:2]:
                        try:
                            p_req = urllib.request.Request(f"https://studio-api.prod.suno.com/api/clip/{pid}", headers=SUNO_REQUEST_HEADERS)
                            with urllib.request.urlopen(p_req, timeout=6) as p_resp:
                                p_clip = json.loads(p_resp.read().decode("utf-8", errors="ignore"))
                            if isinstance(p_clip, dict):
                                if p_clip.get("title") and meta["title"].startswith("Suno "):
                                    meta["title"] = str(p_clip["title"]).strip()
                                p_cre = str(p_clip.get("display_name") or p_clip.get("handle") or "").strip()
                                if p_cre and meta["artist"] == "Suno AI":
                                    meta["artist"] = p_cre
                                p_meta = p_clip.get("metadata") or {}
                                if isinstance(p_meta, dict):
                                    if p_meta.get("tags") and not meta["style"]:
                                        meta["style"] = str(p_meta["tags"]).strip()
                                    if p_meta.get("prompt") and not meta["lyrics"]:
                                        meta["lyrics"] = str(p_meta["prompt"]).strip()
                                for iu_k in ("image_large_url", "image_url"):
                                    p_img = str(p_clip.get(iu_k) or "").strip()
                                    if p_img and "/api/forbidden" not in p_img.lower() and p_img not in meta["image_urls"]:
                                        meta["image_urls"].insert(0, p_img)
                                        meta["image_url"] = p_img
                                p_aud = str(p_clip.get("audio_url") or "").strip()
                                if p_aud and "/api/forbidden" not in p_aud.lower() and p_aud not in meta["audio_urls"]:
                                    meta["audio_urls"].append(p_aud)
                        except Exception:
                            pass

                if not meta.get("audio_url") or "/api/forbidden" in str(meta.get("audio_url", "")).lower():
                    for m_url in re.findall(r'https://cdn[12]\.suno\.ai/' + re.escape(uuid_val) + r'\.(?:mp3|m4a|wav)', rsc_plain):
                        if m_url not in meta["audio_urls"]:
                            meta["audio_urls"].insert(0, m_url)
                            meta["audio_url"] = meta["audio_urls"][0]

                # 3. OpenGraph Fallbacks (skip generic marketing og:description slogan)
                if meta["title"].startswith("Suno "):
                    og_title = re.search(r'<meta\s+(?:property|name)="og:title"\s+content="([^"]+)"', html, re.I)
                    if og_title:
                        raw_t = og_title.group(1).replace("| Suno", "").replace("- Suno", "").strip()
                        if raw_t:
                            meta["title"] = raw_t

                if not meta["lyrics"]:
                    og_desc = re.search(r'<meta\s+(?:property|name)="og:description"\s+content="([^"]+)"', html, re.I)
                    if og_desc:
                        desc_txt = og_desc.group(1).strip()
                        if (
                            "listen and make your own on suno" not in desc_txt.lower()
                            and ("[" in desc_txt or "\n" in desc_txt or len(desc_txt) > 40)
                        ):
                            meta["lyrics"] = desc_txt

                if not meta["image_url"]:
                    og_img = re.search(r'<meta\s+(?:property|name)="og:image"\s+content="([^"]+)"', html, re.I)
                    if og_img:
                        meta["image_url"] = og_img.group(1).strip()

            except Exception:
                pass

        return meta

    @classmethod
    def fetch_playlist_tracks(cls, playlist_url: str) -> List[Dict]:
        """Fetch all track clips from a Suno playlist or album URL (via public Playlist API + SSR fallback)."""
        uuid = cls.extract_uuid(playlist_url)
        clean_url = playlist_url if playlist_url.startswith("http") else (f"https://suno.com/playlist/{uuid}" if uuid else "")
        tracks: List[Dict] = []
        seen_ids = set()

        def _append_clip_dict(c: Dict):
            if not isinstance(c, dict):
                return
            c_id = str(c.get("id") or "").strip().lower()
            if not c_id or c_id in seen_ids:
                return
            seen_ids.add(c_id)
            c_meta = c.get("metadata") or {}
            if not isinstance(c_meta, dict):
                c_meta = {}
            dur = float(c_meta.get("duration") or 0)
            raw_aud = str(c.get("audio_url") or "").strip()
            aud_url = raw_aud if (raw_aud and "/api/forbidden" not in raw_aud.lower()) else f"https://cdn1.suno.ai/{c_id}.mp3"
            raw_vid = str(c.get("video_url") or "").strip()
            vid_url = raw_vid if (raw_vid and "/api/forbidden" not in raw_vid.lower()) else f"https://cdn1.suno.ai/{c_id}.mp4"
            tracks.append({
                "uuid": c_id,
                "title": str(c.get("title") or f"Track {len(tracks) + 1}").strip(),
                "artist": str(c.get("display_name") or c.get("handle") or "Suno AI").strip(),
                "style": str(c_meta.get("tags") or "").strip(),
                "lyrics": str(c_meta.get("prompt") or "").strip(),
                "audio_url": aud_url,
                "video_url": vid_url,
                "image_url": str(c.get("image_large_url") or c.get("image_url") or f"https://cdn2.suno.ai/image_large_{c_id}.jpeg").strip(),
                "duration_str": f"{int(dur // 60)}:{int(dur % 60):02d}",
            })

        # 1. Primary: Official Suno public playlist API (paginated JSON, works on modern suno.com playlists)
        if uuid:
            for page_no in range(1, 11):
                try:
                    api_pl = f"https://studio-api.prod.suno.com/api/playlist/{uuid}/?page={page_no}"
                    req = urllib.request.Request(api_pl, headers=SUNO_REQUEST_HEADERS)
                    with urllib.request.urlopen(req, timeout=8) as resp:
                        pl_data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    clips = pl_data.get("playlist_clips") or []
                    if not isinstance(clips, list) or not clips:
                        break
                    before_n = len(tracks)
                    for clip_wrap in clips:
                        c = clip_wrap.get("clip") if isinstance(clip_wrap, dict) and "clip" in clip_wrap else clip_wrap
                        _append_clip_dict(c)
                    total_res = int(pl_data.get("num_total_results") or pl_data.get("song_count") or 0)
                    if len(tracks) == before_n or (total_res > 0 and len(tracks) >= total_res):
                        break
                except Exception:
                    break

        # 2. HTML fallback (__NEXT_DATA__ or App Router /song/<uuid> links)
        if not tracks and clean_url:
            try:
                req = urllib.request.Request(clean_url, headers=SUNO_REQUEST_HEADERS)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    html = resp.read().decode("utf-8", errors="ignore")

                next_m = re.search(r'<script\s+id="__NEXT_DATA__"\s+type="application/json">([^<]+)</script>', html)
                if next_m:
                    d = json.loads(next_m.group(1))

                    def _find_playlist_clips(node):
                        if isinstance(node, dict):
                            if "playlist_clips" in node and isinstance(node["playlist_clips"], list):
                                return node["playlist_clips"]
                            for v in node.values():
                                res = _find_playlist_clips(v)
                                if res:
                                    return res
                        elif isinstance(node, list):
                            for item in node:
                                res = _find_playlist_clips(item)
                                if res:
                                    return res
                        return None

                    clips = _find_playlist_clips(d)
                    if clips:
                        for clip_wrap in clips:
                            c = clip_wrap.get("clip") if isinstance(clip_wrap, dict) and "clip" in clip_wrap else clip_wrap
                            _append_clip_dict(c)

                if not tracks:
                    page_song_uids = re.findall(
                        r'/song/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})',
                        html,
                    )
                    for suid in page_song_uids:
                        sl = suid.lower()
                        if sl != uuid and sl not in seen_ids:
                            seen_ids.add(sl)
                            tracks.append(cls.fetch_metadata(sl))
            except Exception:
                pass

        return tracks

    @classmethod
    def extract_creator_handle(cls, url_or_text: str) -> Optional[str]:
        """Extract @handle from a public Suno creator profile URL (suno.com/@handle)."""
        m = re.search(r"suno\.(?:com|ai)/@([A-Za-z0-9_.\-]+)", str(url_or_text or ""), re.IGNORECASE)
        return m.group(1) if m else None

    @classmethod
    def fetch_creator_tracks(cls, creator_url: str, max_pages: int = 3) -> List[Dict]:
        """Fetch public clip metadata from a Suno creator profile URL (suno.com/@handle)."""
        handle = cls.extract_creator_handle(creator_url)
        if not handle:
            return []
        tracks: List[Dict] = []
        seen_ids = set()

        def _append_clip(c: Dict):
            if not isinstance(c, dict):
                return
            c_id = str(c.get("id") or "").strip().lower()
            if not c_id or c_id in seen_ids:
                return
            seen_ids.add(c_id)
            c_meta = c.get("metadata") or {}
            if not isinstance(c_meta, dict):
                c_meta = {}
            dur = float(c_meta.get("duration") or 0)
            raw_aud = str(c.get("audio_url") or "").strip()
            aud_url = raw_aud if (raw_aud and "/api/forbidden" not in raw_aud.lower()) else f"https://cdn1.suno.ai/{c_id}.mp3"
            raw_vid = str(c.get("video_url") or "").strip()
            vid_url = raw_vid if (raw_vid and "/api/forbidden" not in raw_vid.lower()) else f"https://cdn1.suno.ai/{c_id}.mp4"
            tracks.append({
                "uuid": c_id,
                "title": str(c.get("title") or f"Track {len(tracks) + 1}").strip(),
                "artist": str(c.get("display_name") or c.get("handle") or handle).strip(),
                "style": str(c_meta.get("tags") or "").strip(),
                "lyrics": str(c_meta.get("prompt") or "").strip(),
                "audio_url": aud_url,
                "video_url": vid_url,
                "image_url": str(c.get("image_large_url") or c.get("image_url") or f"https://cdn2.suno.ai/image_large_{c_id}.jpeg").strip(),
                "duration_str": f"{int(dur // 60)}:{int(dur % 60):02d}",
            })

        # 1. Public profile feed API (official public endpoints only)
        for page_no in range(0, max(1, max_pages)):
            try:
                api_url = f"https://studio-api.prod.suno.com/api/profiles/{handle}/clips?page={page_no}"
                req = urllib.request.Request(api_url, headers=SUNO_REQUEST_HEADERS)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    pdata = json.loads(resp.read().decode("utf-8", errors="ignore"))
                clips = pdata.get("clips") if isinstance(pdata, dict) else (pdata if isinstance(pdata, list) else [])
                if not clips:
                    break
                before_n = len(tracks)
                for c in clips:
                    _append_clip(c)
                if len(tracks) == before_n:
                    break
            except Exception:
                break

        # 2. Public creator profile HTML fallback (/song/<uuid> extraction)
        if not tracks:
            clean_profile = creator_url.strip() if creator_url.strip().startswith("http") else f"https://suno.com/@{handle}"
            try:
                req = urllib.request.Request(clean_profile, headers=SUNO_REQUEST_HEADERS)
                with urllib.request.urlopen(req, timeout=8) as resp:
                    html = resp.read().decode("utf-8", errors="ignore")
                for suid in re.findall(
                    r'/song/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})',
                    html,
                ):
                    sl = suid.lower()
                    if sl not in seen_ids:
                        seen_ids.add(sl)
                        tracks.append(cls.fetch_metadata(sl))
            except Exception:
                pass
        return tracks

    @classmethod
    def expand_links_from_text(cls, text: str) -> List[str]:
        """Expand playlists, public creator profiles, short links, and UUIDs into deduplicated song URLs."""
        urls: List[str] = []
        seen_u = set()
        for line in str(text or "").splitlines():
            s = line.strip()
            if not s:
                continue
            if "/playlist/" in s:
                for t in cls.fetch_playlist_tracks(s):
                    uid = str(t.get("uuid") or "").strip().lower()
                    if uid and uid not in seen_u:
                        seen_u.add(uid)
                        urls.append(f"https://suno.com/song/{uid}")
            elif cls.extract_creator_handle(s):
                for t in cls.fetch_creator_tracks(s):
                    uid = str(t.get("uuid") or "").strip().lower()
                    if uid and uid not in seen_u:
                        seen_u.add(uid)
                        urls.append(f"https://suno.com/song/{uid}")
            elif "suno.com/s/" in s or "app.suno.ai/s/" in s:
                info = cls.parse_input(s)
                uid = str(info.get("uuid") or "").strip().lower()
                if uid and uid not in seen_u:
                    seen_u.add(uid)
                    urls.append(info.get("page_url") or f"https://suno.com/song/{uid}")
            else:
                for u in cls.extract_all_uuids(s, max_limit=None):
                    ul = u.lower()
                    if ul not in seen_u:
                        seen_u.add(ul)
                        urls.append(f"https://suno.com/song/{ul}")
        return urls


class SunoDownloadWorker(QThread):
    """
    Background threaded downloader with chunk streaming, percentage progress,
    speed measurement, automatic multi-CDN failover, and local WAV/ZIP conversions.
    """

    progress = pyqtSignal(int, int, int, float)  # (percent, downloaded_bytes, total_bytes, speed_kbps)
    status_message = pyqtSignal(str)
    finished = pyqtSignal(bool, str, dict, str)  # (success, file_path, metadata, error_message)

    def __init__(
        self,
        input_url_or_uuid: str,
        media_format: str = "mp3",  # "mp3", "wav", "bundle", "original", "mp4", "png", "lyrics", "pack", "zip"
        custom_destination_dir: Optional[str] = None,
        custom_filename: Optional[str] = None,
        wav_sample_rate: int = 44100,
        parent=None,
    ):
        super().__init__(parent)
        self.input_url = input_url_or_uuid
        self.media_format = media_format.lower()
        self.custom_dest_dir = custom_destination_dir
        self.custom_filename = custom_filename
        self.wav_sample_rate = 48000 if int(wav_sample_rate or 44100) == 48000 else 44100
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    @staticmethod
    def default_download_dir() -> Path:
        d = Path.home() / ".lyric_ai_writer" / "suno_downloads"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def sanitize_filename(name: str) -> str:
        safe = re.sub(r'[\\/*?:"<>|]', "", name).strip()
        safe = re.sub(r"\s+", " ", safe)
        return safe or "Suno_Song"

    @staticmethod
    def _detect_image_ext(img_bytes_head: bytes, url: str = "") -> str:
        if img_bytes_head.startswith(b"\xff\xd8\xff"):
            return ".jpg"
        if img_bytes_head.startswith(b"\x89PNG"):
            return ".png"
        if ".jpeg" in url.lower() or ".jpg" in url.lower():
            return ".jpg"
        return ".png"

    @staticmethod
    def _is_valid_audio_header(head: bytes) -> bool:
        if not head or len(head) < 4:
            return False
        if head.startswith((b"ID3", b"RIFF", b"OggS", b"fLaC")):
            return True
        if b"ftyp" in head[:16]:
            return True
        # MPEG ADTS / MP3 frame sync (11 bits set)
        if head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
            return True
        return False

    @staticmethod
    def _unique_path(base_dir: Path, base_stem: str, ext: str) -> Path:
        candidate = base_dir / f"{base_stem}{ext}"
        counter = 2
        while candidate.exists():
            candidate = base_dir / f"{base_stem}_{counter}{ext}"
            counter += 1
        return candidate

    def _download_from_candidates(self, urls: List[str], out_path: Path) -> Tuple[bool, str, str]:
        last_err = ""
        for idx, dl_url in enumerate(urls):
            if self._is_cancelled:
                return False, "", "Download cancelled"
            try:
                self.status_message.emit(f"⬇️ Streaming from Suno CDN ({idx + 1}/{len(urls)})...")
                ok = self._stream_download(dl_url, out_path)
                if ok:
                    return True, dl_url, ""
            except Exception as exc:
                last_err = str(exc)
                if out_path.exists():
                    try:
                        out_path.unlink()
                    except Exception:
                        pass
        return False, "", last_err or "Failed to stream from Suno CDN"

    @staticmethod
    def _write_clean_lyrics_txt(txt_path: Path, metadata: Dict, uuid: str) -> None:
        lyrics = str(metadata.get("lyrics", "") or "").strip() or "(No lyrics metadata found)"
        txt_content = (
            f"Title: {metadata.get('title')}\n"
            f"Artist: {metadata.get('artist')}\n"
            f"Duration: {metadata.get('duration_str', '0:00')}\n"
            f"Style Tags: {metadata.get('style')}\n"
            f"Suno ID: {uuid}\n"
            f"{'=' * 50}\n\n"
            f"{lyrics}\n"
        )
        txt_path.write_text(txt_content, encoding="utf-8")

    @staticmethod
    def _write_metadata_and_lrc_sidecars(out_dir: Path, base_stem: str, metadata: Dict, uuid: str) -> Dict[str, str]:
        """Save structured JSON provenance metadata and an optional .lrc sync template beside downloaded audio."""
        sidecars: Dict[str, str] = {}
        try:
            meta_p = SunoDownloadWorker._unique_path(out_dir, f"{base_stem}_metadata", ".json")
            meta_payload = {
                "title": metadata.get("title", ""),
                "artist": metadata.get("artist", ""),
                "track_type": metadata.get("track_type", "Song"),
                "style": metadata.get("style", ""),
                "duration": metadata.get("duration", 0),
                "duration_str": metadata.get("duration_str", "0:00"),
                "model_version": metadata.get("model_version", ""),
                "created_at": metadata.get("created_at", ""),
                "uuid": uuid,
                "page_url": metadata.get("page_url", ""),
                "lyrics": metadata.get("lyrics", ""),
            }
            meta_p.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")
            sidecars["metadata_json"] = str(meta_p)
        except Exception:
            pass

        raw_lyrics = str(metadata.get("lyrics", "") or "").strip()
        if raw_lyrics and "(no lyrics" not in raw_lyrics.lower():
            try:
                lrc_p = SunoDownloadWorker._unique_path(out_dir, f"{base_stem}_Lyrics", ".lrc")
                dur_total = max(30, int(metadata.get("duration") or 120))
                lines = [ln.strip() for ln in raw_lyrics.splitlines() if ln.strip() and not (ln.strip().startswith("[") and ln.strip().endswith("]"))]
                step = max(2.5, (dur_total - 10) / max(1, len(lines)))
                lrc_rows = [
                    f"[ti:{metadata.get('title', 'Suno Track')}]",
                    f"[ar:{metadata.get('artist', 'Suno AI')}]",
                ]
                t_cur = 8.0
                for ln in lines:
                    mm = int(t_cur // 60)
                    ss = t_cur % 60.0
                    lrc_rows.append(f"[{mm:02d}:{ss:05.2f}]{ln}")
                    t_cur += step
                lrc_p.write_text("\n".join(lrc_rows) + "\n", encoding="utf-8")
                sidecars["lrc"] = str(lrc_p)
            except Exception:
                pass
        return sidecars

    def _download_cover_file(self, metadata: Dict, uuid: str, out_dir: Path, base_stem: str) -> Optional[Path]:
        img_urls: List[str] = list(metadata.get("image_urls") or [])
        if metadata.get("image_url") and metadata["image_url"] not in img_urls:
            img_urls.insert(0, str(metadata["image_url"]))
        if uuid:
            for cand in (
                f"https://cdn2.suno.ai/image_large_{uuid}.jpeg",
                f"https://cdn2.suno.ai/image_{uuid}.jpeg",
                f"https://cdn1.suno.ai/image_large_{uuid}.png",
                f"https://cdn1.suno.ai/image_{uuid}.png",
            ):
                if cand not in img_urls:
                    img_urls.append(cand)
        if not img_urls:
            return None
        tmp_img = self._unique_path(out_dir, f"{base_stem}_cover_tmp", ".bin")
        ok, used_url, _ = self._download_from_candidates(img_urls, tmp_img)
        if not ok or not tmp_img.exists():
            return None
        head = tmp_img.read_bytes()[:12]
        real_ext = self._detect_image_ext(head, used_url)
        final_cover = self._unique_path(out_dir, f"{base_stem}_Cover", real_ext)
        tmp_img.replace(final_cover)
        return final_cover

    def _ensure_wav_output(
        self, raw_path: Path, src_ext: str, out_dir: Path, base_stem: str, bit_depth: int = 24, keep_source: bool = False
    ) -> str:
        """Convert downloaded source stream to lossless PCM Studio WAV (44.1kHz or 48kHz) unless already matching WAV."""
        target_sr = int(getattr(self, "wav_sample_rate", 44100) or 44100)
        if src_ext == ".wav" and target_sr == 44100:
            return str(raw_path)
        self.status_message.emit(f"🎚️ Converting Audio to Lossless Studio WAV ({bit_depth}-bit {target_sr / 1000:.1f}kHz)...")
        wav_path = self._unique_path(out_dir, base_stem, ".wav")
        if SunoAudioConverter.convert_to_wav(str(raw_path), str(wav_path), sample_rate=target_sr, bit_depth=bit_depth):
            if not keep_source:
                raw_path.unlink(missing_ok=True)
            return str(wav_path)
        self.status_message.emit("⚠️ WAV conversion unavailable; saved original stream.")
        return str(raw_path)

    def run(self):
        try:
            self.status_message.emit("🔍 Resolving Suno link & metadata...")
            metadata = SunoLinkParser.fetch_metadata(self.input_url)
            if self._is_cancelled:
                self.finished.emit(False, "", metadata, "Download cancelled")
                return

            dest_dir = Path(self.custom_dest_dir) if self.custom_dest_dir else self.default_download_dir()
            dest_dir.mkdir(parents=True, exist_ok=True)

            title_clean = self.sanitize_filename(metadata.get("title", "Suno_Song"))
            uuid = metadata.get("uuid", "")
            uuid_short = f"_{uuid[:8]}" if uuid else ""
            base_stem = Path(self.custom_filename).stem if self.custom_filename else f"{title_clean}{uuid_short}"

            # 1. Lyrics only export
            if self.media_format == "lyrics":
                txt_path = self._unique_path(dest_dir, base_stem, ".txt")
                self._write_clean_lyrics_txt(txt_path, metadata, uuid)
                metadata["downloaded_assets"] = {"lyrics": str(txt_path)}
                self.finished.emit(True, str(txt_path), metadata, "")
                return

            # 2. Cover Art only export (supports JPG & PNG with proper extension detection)
            if self.media_format in ("png", "jpg", "jpeg", "cover", "art"):
                cover_path = self._download_cover_file(metadata, uuid, dest_dir, base_stem)
                if not cover_path:
                    self.finished.emit(False, "", metadata, "Failed to download Suno cover artwork from CDN.")
                    return
                metadata["downloaded_assets"] = {"cover": str(cover_path)}
                self.status_message.emit(f"✅ Ready: {cover_path.name}")
                self.finished.emit(True, str(cover_path), metadata, "")
                return

            # 3. MP4 Video export
            if self.media_format == "mp4":
                urls_to_try: List[str] = []
                if metadata.get("video_url"):
                    urls_to_try.append(metadata["video_url"])
                if uuid:
                    urls_to_try.extend([f"https://cdn1.suno.ai/{uuid}.mp4", f"https://cdn2.suno.ai/{uuid}.mp4"])
                mp4_path = self._unique_path(dest_dir, base_stem, ".mp4")
                ok, _, err = self._download_from_candidates(urls_to_try, mp4_path)
                if not ok:
                    self.finished.emit(False, "", metadata, err or "MP4 video unavailable for this Suno song.")
                    return
                metadata["downloaded_assets"] = {"video": str(mp4_path)}
                self.status_message.emit(f"✅ Ready: {mp4_path.name}")
                self.finished.emit(True, str(mp4_path), metadata, "")
                return

            # 4. Audio candidate URLs (prefers working CloudFront .m4a stream from Suno API, then CDN fallbacks)
            audio_urls: List[str] = list(metadata.get("audio_urls") or [])
            if metadata.get("audio_url") and metadata["audio_url"] not in audio_urls:
                audio_urls.insert(0, str(metadata["audio_url"]))
            if uuid:
                for cand in (
                    f"https://cdn1.suno.ai/{uuid}.mp3",
                    f"https://cdn2.suno.ai/{uuid}.mp3",
                    f"https://cdn1.suno.ai/{uuid}.m4a",
                    f"https://cdn2.suno.ai/{uuid}.m4a",
                ):
                    if cand not in audio_urls:
                        audio_urls.append(cand)

            if not audio_urls:
                self.finished.emit(False, "", metadata, "Could not determine a valid audio stream URL for this link.")
                return

            # Download stream into temp raw file first, verify unencrypted playable container, then transcode cleanly
            bundle_dir = dest_dir / base_stem if self.media_format == "bundle" else dest_dir
            bundle_dir.mkdir(parents=True, exist_ok=True)
            tmp_raw = self._unique_path(bundle_dir, f".raw_{base_stem}", ".stream")
            ok, used_audio_url, last_err = self._download_from_candidates(audio_urls, tmp_raw)
            if self._is_cancelled:
                if tmp_raw.exists():
                    tmp_raw.unlink(missing_ok=True)
                self.finished.emit(False, "", metadata, "Download cancelled by user.")
                return

            audio_valid = False
            if ok and tmp_raw.exists() and tmp_raw.stat().st_size > 0:
                raw_head = tmp_raw.read_bytes()[:16]
                audio_valid = self._is_valid_audio_header(raw_head)
                if not audio_valid:
                    tmp_raw.unlink(missing_ok=True)

            if not audio_valid:
                auth_msg = (
                    "This Suno track's public CDN audio is access-protected (requires your signed-in Suno account). "
                    "Cover Art & Lyrics download directly; click '🌐 Open in Suno Browser' to download the official MP3/WAV."
                )
                if self.media_format == "bundle":
                    # Still save HD Cover Art + Clean Lyrics cleanly so user immediately has all open assets
                    self.status_message.emit("🖼️ Saving HD Cover Art & 📝 Clean Lyrics...")
                    txt_path = self._unique_path(bundle_dir, f"{base_stem}_Lyrics", ".txt")
                    self._write_clean_lyrics_txt(txt_path, metadata, uuid)
                    cover_path = self._download_cover_file(metadata, uuid, bundle_dir, base_stem)
                    metadata["audio_requires_login"] = True
                    metadata["downloaded_assets"] = {
                        "audio": "",
                        "lyrics": str(txt_path),
                        "cover": str(cover_path) if cover_path else "",
                        "folder": str(bundle_dir),
                    }
                    primary = str(cover_path) if cover_path else str(txt_path)
                    self.status_message.emit("✅ Saved Cover Art & Lyrics! (Use Suno Browser for official MP3/WAV audio)")
                    self.finished.emit(True, primary, metadata, "")
                    return
                self.finished.emit(False, "", metadata, auth_msg if (metadata.get("audio_protected") or "403" in last_err) else (last_err or auth_msg))
                return

            raw_head = tmp_raw.read_bytes()[:16]
            is_wav = raw_head.startswith(b"RIFF") or ".wav" in used_audio_url.lower()
            is_mp4_m4a = (not is_wav) and (b"ftyp" in raw_head or ".m4a" in used_audio_url.lower())
            src_ext = ".wav" if is_wav else (".m4a" if is_mp4_m4a else ".mp3")
            raw_path = self._unique_path(bundle_dir, base_stem, src_ext)
            tmp_raw.replace(raw_path)

            final_output_path = str(raw_path)
            assets: Dict[str, str] = {}

            # Target format handling
            if self.media_format == "original":
                assets["audio"] = str(raw_path)

            elif self.media_format == "wav":
                final_output_path = self._ensure_wav_output(raw_path, src_ext, bundle_dir, base_stem, bit_depth=24, keep_source=False)
                assets["audio"] = final_output_path

            elif self.media_format == "mp3":
                if src_ext != ".mp3":
                    self.status_message.emit("🎵 Transcoding stream to MP3 (320k)...")
                    mp3_path = self._unique_path(bundle_dir, base_stem, ".mp3")
                    if SunoAudioConverter.convert_to_mp3(str(raw_path), str(mp3_path)):
                        final_output_path = str(mp3_path)
                        raw_path.unlink(missing_ok=True)
                cover_tmp = self._download_cover_file(metadata, uuid, bundle_dir, f".tmp_{base_stem}")
                SunoAudioConverter.embed_mp3_tags_and_cover(final_output_path, metadata, str(cover_tmp) if cover_tmp else "")
                if cover_tmp and cover_tmp.exists():
                    cover_tmp.unlink(missing_ok=True)
                assets["audio"] = final_output_path

            elif self.media_format in ("hook", "hook_wav"):
                want_wav = self.media_format == "hook_wav"
                self.status_message.emit("✂️ Detecting chorus drop & extracting 30s Hook Clip...")
                h_start = SunoAudioConverter.detect_best_hook_start_sec(str(raw_path), str(metadata.get("lyrics", "") or ""))
                hook_path = self._unique_path(bundle_dir, f"{base_stem}_Hook30s", ".wav" if want_wav else ".mp3")
                if SunoAudioConverter.extract_hook_clip(str(raw_path), str(hook_path), hook_start_sec=h_start, duration_sec=30.0, to_wav=want_wav):
                    raw_path.unlink(missing_ok=True)
                    final_output_path = str(hook_path)
                if want_wav and self.wav_sample_rate == 48000 and Path(final_output_path).exists():
                    wav48 = self._unique_path(bundle_dir, f"{base_stem}_Hook30s_48k", ".wav")
                    if SunoAudioConverter.convert_to_wav(final_output_path, str(wav48), sample_rate=48000, bit_depth=24):
                        Path(final_output_path).unlink(missing_ok=True)
                        final_output_path = str(wav48)
                if not want_wav:
                    cover_tmp = self._download_cover_file(metadata, uuid, bundle_dir, f".tmp_{base_stem}")
                    SunoAudioConverter.embed_mp3_tags_and_cover(final_output_path, metadata, str(cover_tmp) if cover_tmp else "")
                    if cover_tmp and cover_tmp.exists():
                        cover_tmp.unlink(missing_ok=True)
                assets["audio"] = final_output_path
                assets["hook_clip"] = final_output_path

            elif self.media_format == "bundle":
                # Preserve Original stream alongside 24-bit WAV, 320k MP3, 30s Hook, Cover Art & Clean Lyrics
                orig_path = self._unique_path(bundle_dir, f"{base_stem}_Original", src_ext)
                if raw_path != orig_path:
                    raw_path.replace(orig_path)
                audio_out = self._ensure_wav_output(orig_path, src_ext, bundle_dir, f"{base_stem}_24bit", bit_depth=24, keep_source=True)
                mp3_path = str(orig_path)
                if src_ext != ".mp3":
                    conv_mp3 = self._unique_path(bundle_dir, f"{base_stem}_320k", ".mp3")
                    if SunoAudioConverter.convert_to_mp3(str(orig_path), str(conv_mp3)):
                        mp3_path = str(conv_mp3)
                hook_path = self._unique_path(bundle_dir, f"{base_stem}_Hook30s", ".mp3")
                h_start = SunoAudioConverter.detect_best_hook_start_sec(audio_out or str(orig_path), str(metadata.get("lyrics", "") or ""))
                hook_ok = SunoAudioConverter.extract_hook_clip(str(orig_path), str(hook_path), hook_start_sec=h_start, duration_sec=30.0, to_wav=False)
                self.status_message.emit("🖼️ Saving HD Cover Art & 📝 Clean Lyrics...")
                txt_path = self._unique_path(bundle_dir, f"{base_stem}_Lyrics", ".txt")
                self._write_clean_lyrics_txt(txt_path, metadata, uuid)
                cover_path = self._download_cover_file(metadata, uuid, bundle_dir, base_stem)
                if mp3_path and os.path.exists(mp3_path):
                    SunoAudioConverter.embed_mp3_tags_and_cover(mp3_path, metadata, str(cover_path) if cover_path else "")
                final_output_path = audio_out
                assets = {
                    "audio": audio_out,
                    "mp3": mp3_path if os.path.exists(mp3_path) else "",
                    "original": str(orig_path),
                    "hook_clip": str(hook_path) if hook_ok else "",
                    "lyrics": str(txt_path),
                    "cover": str(cover_path) if cover_path else "",
                    "folder": str(bundle_dir),
                }

            elif self.media_format in ("pack", "zip"):
                self.status_message.emit("📦 Compiling Full Production Bundle (ZIP)...")
                mp3_path = str(raw_path)
                if src_ext != ".mp3":
                    conv_mp3 = self._unique_path(bundle_dir, base_stem, ".mp3")
                    if SunoAudioConverter.convert_to_mp3(str(raw_path), str(conv_mp3)):
                        mp3_path = str(conv_mp3)
                wav_path = self._unique_path(bundle_dir, base_stem, ".wav")
                SunoAudioConverter.convert_to_wav(str(raw_path), str(wav_path), sample_rate=self.wav_sample_rate, bit_depth=24)
                hook_path = self._unique_path(bundle_dir, f"{base_stem}_Hook30s", ".mp3")
                h_start = SunoAudioConverter.detect_best_hook_start_sec(str(raw_path), str(metadata.get("lyrics", "") or ""))
                hook_ok = SunoAudioConverter.extract_hook_clip(str(raw_path), str(hook_path), hook_start_sec=h_start, duration_sec=30.0, to_wav=False)

                txt_path = self._unique_path(bundle_dir, f"{base_stem}_Lyrics", ".txt")
                self._write_clean_lyrics_txt(txt_path, metadata, uuid)
                cover_path = self._download_cover_file(metadata, uuid, bundle_dir, base_stem)
                if mp3_path and os.path.exists(mp3_path):
                    SunoAudioConverter.embed_mp3_tags_and_cover(mp3_path, metadata, str(cover_path) if cover_path else "")

                zip_out = self._unique_path(bundle_dir, f"{base_stem}_Pack", ".zip")
                assets = {
                    "original": str(raw_path) if (raw_path.exists() and str(raw_path) != mp3_path) else "",
                    "mp3": mp3_path if os.path.exists(mp3_path) else "",
                    "wav": str(wav_path) if wav_path.exists() else "",
                    "hook_clip": str(hook_path) if hook_ok else "",
                    "txt": str(txt_path) if txt_path.exists() else "",
                    "cover": str(cover_path) if (cover_path and cover_path.exists()) else "",
                }
                final_output_path = SunoAudioConverter.create_production_zip(str(zip_out), assets, metadata)
                assets["audio"] = mp3_path if os.path.exists(mp3_path) else str(raw_path)

            if self.media_format in ("wav", "mp3", "original", "bundle", "pack", "zip"):
                sidecars = self._write_metadata_and_lrc_sidecars(bundle_dir, base_stem, metadata, uuid)
                assets.update(sidecars)
            metadata["downloaded_assets"] = assets
            self.status_message.emit(f"✅ Ready: {Path(final_output_path).name}")
            self.finished.emit(True, final_output_path, metadata, "")

        except Exception as e:
            self.finished.emit(False, "", {}, f"Unexpected error: {e}")

    def _stream_download(self, url: str, output_path: Path) -> bool:
        """Download file in 64KB chunks, calculating real-time speed and progress."""
        req = urllib.request.Request(url, headers=SUNO_REQUEST_HEADERS)
        with urllib.request.urlopen(req, timeout=15) as response:
            total_size = int(response.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 64 * 1024

            start_time = time.time()
            last_speed_time = start_time
            last_speed_bytes = 0
            current_speed = 0.0

            with open(output_path, "wb") as f:
                while True:
                    if self._is_cancelled:
                        return False
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)

                    now = time.time()
                    dt = now - last_speed_time
                    if dt >= 0.35:
                        current_speed = ((downloaded - last_speed_bytes) / 1024.0) / dt
                        last_speed_time = now
                        last_speed_bytes = downloaded

                    percent = int((downloaded / total_size) * 100) if total_size > 0 else 50
                    self.progress.emit(percent, downloaded, total_size, current_speed)

        return output_path.exists() and output_path.stat().st_size > 0


class SunoWavConvertWorker(QThread):
    """Converts a browser-downloaded MP3/M4A file into Lossless Studio WAV & saves Cover Art + Lyrics sidecars."""

    finished = pyqtSignal(bool, str)  # (converted_ok, final_audio_path)
    assets_ready = pyqtSignal(dict)  # {"audio": path, "cover": path, "lyrics": path, "title": str}

    def __init__(self, src_path: str, remove_source: bool = True, song_uuid: str = "", parent=None):
        super().__init__(parent)
        self.src_path = Path(src_path)
        self.remove_source = remove_source
        self.song_uuid = str(song_uuid or "").strip()

    def _save_sidecars(self, audio_path: Path):
        bundle = {"audio": str(audio_path), "cover": "", "lyrics": "", "title": audio_path.stem}
        if not self.song_uuid:
            self.assets_ready.emit(bundle)
            return
        try:
            meta = SunoLinkParser.fetch_metadata(self.song_uuid)
            stem = audio_path.stem
            out_dir = audio_path.parent
            bundle["title"] = str(meta.get("title") or stem)

            txt_path = SunoDownloadWorker._unique_path(out_dir, f"{stem}_Lyrics", ".txt")
            SunoDownloadWorker._write_clean_lyrics_txt(txt_path, meta, self.song_uuid)
            bundle["lyrics"] = str(txt_path)

            img_urls = list(meta.get("image_urls") or [])
            if meta.get("image_url") and meta["image_url"] not in img_urls:
                img_urls.insert(0, str(meta["image_url"]))
            for iu in img_urls:
                try:
                    req = urllib.request.Request(iu, headers=SUNO_REQUEST_HEADERS)
                    with urllib.request.urlopen(req, timeout=8) as r:
                        raw_img = r.read()
                    if raw_img:
                        ext = SunoDownloadWorker._detect_image_ext(raw_img[:12], iu)
                        cov_path = SunoDownloadWorker._unique_path(out_dir, f"{stem}_Cover", ext)
                        cov_path.write_bytes(raw_img)
                        bundle["cover"] = str(cov_path)
                        break
                except Exception:
                    continue
        except Exception:
            pass
        self.assets_ready.emit(bundle)

    def run(self):
        src = self.src_path
        if not src.exists() or src.stat().st_size == 0:
            self.finished.emit(False, str(src))
            return
        if src.suffix.lower() == ".wav":
            self._save_sidecars(src)
            self.finished.emit(True, str(src))
            return
        wav_path = SunoDownloadWorker._unique_path(src.parent, src.stem, ".wav")
        if SunoAudioConverter.convert_to_wav(str(src), str(wav_path)):
            if self.remove_source:
                src.unlink(missing_ok=True)
            self._save_sidecars(wav_path)
            self.finished.emit(True, str(wav_path))
        else:
            self._save_sidecars(src)
            self.finished.emit(False, str(src))


class SunoBulkDownloadWorker(QThread):
    """Processes a batch queue of Suno links concurrently (parallel workers, unlimited tracks)."""

    track_started = pyqtSignal(int, int, str)  # (current_idx, total_count, url)
    track_progress = pyqtSignal(int, int, int, float)  # (track_idx, total_tracks, percent, speed_kbps)
    track_finished = pyqtSignal(int, bool, str, dict, str)  # (track_idx, success, path, metadata, err)
    batch_finished = pyqtSignal(int, int, list)  # (success_count, fail_count, saved_paths)

    def __init__(
        self,
        urls: List[str],
        media_format: str = "mp3",
        destination_dir: Optional[str] = None,
        wav_sample_rate: int = 44100,
        max_workers: int = 3,
        parent=None,
    ):
        super().__init__(parent)
        self.urls = list(urls)  # Unlimited track queue (no monthly download caps)
        self.media_format = media_format
        self.dest_dir = destination_dir or str(SunoDownloadWorker.default_download_dir())
        self.wav_sample_rate = 48000 if int(wav_sample_rate or 44100) == 48000 else 44100
        self.max_workers = max(1, min(4, int(max_workers or 3)))
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def _run_single_sync(self, idx: int, total: int, url: str) -> Tuple[int, bool, str, dict, str]:
        if self._is_cancelled:
            return idx, False, "", {}, "Download cancelled"
        self.track_started.emit(idx + 1, total, url)
        worker = SunoDownloadWorker(
            input_url_or_uuid=url,
            media_format=self.media_format,
            custom_destination_dir=self.dest_dir,
            wav_sample_rate=self.wav_sample_rate,
        )
        res = {"ok": False, "path": "", "meta": {}, "err": ""}
        worker.progress.connect(
            lambda pct, _c, _t, spd: self.track_progress.emit(idx + 1, total, pct, spd),
            Qt.ConnectionType.DirectConnection,
        )
        worker.finished.connect(
            lambda ok, p, m, e: res.update({"ok": ok, "path": p, "meta": m, "err": e}),
            Qt.ConnectionType.DirectConnection,
        )
        worker.run()
        return idx, bool(res["ok"]), str(res["path"]), dict(res["meta"]), str(res["err"])

    def run(self):
        from concurrent.futures import ThreadPoolExecutor, as_completed

        success_count = 0
        fail_count = 0
        total = len(self.urls)
        ordered_paths: Dict[int, str] = {}

        if total <= 1 or self.max_workers <= 1:
            for i, url in enumerate(self.urls):
                if self._is_cancelled:
                    break
                idx, ok, path, meta, err = self._run_single_sync(i, total, url)
                if ok and path:
                    success_count += 1
                    ordered_paths[idx] = path
                else:
                    fail_count += 1
                self.track_finished.emit(idx + 1, ok, path, meta, err)
        else:
            with ThreadPoolExecutor(max_workers=min(self.max_workers, total)) as pool:
                futs = [
                    pool.submit(self._run_single_sync, i, total, url)
                    for i, url in enumerate(self.urls)
                ]
                for fut in as_completed(futs):
                    try:
                        idx, ok, path, meta, err = fut.result()
                    except Exception as exc:
                        idx, ok, path, meta, err = 0, False, "", {}, str(exc)
                    if ok and path:
                        success_count += 1
                        ordered_paths[idx] = path
                    else:
                        fail_count += 1
                    self.track_finished.emit(idx + 1, ok, path, meta, err)

        saved_paths = [ordered_paths[k] for k in sorted(ordered_paths.keys())]
        self.batch_finished.emit(success_count, fail_count, saved_paths)
