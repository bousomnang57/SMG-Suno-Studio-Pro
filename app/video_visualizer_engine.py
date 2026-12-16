"""
SMG Suno Studio Pro — 1-Click Music Video & 30s TikTok/Reels Visualizer Engine.
Generates broadcast-ready MP4 videos (H.264 + 192k AAC) directly from mastered audio,
3000x3000 cover artwork, and optional synced Khmer/English lyrics using Pillow, NumPy,
SoundFile, and bundled imageio-ffmpeg (zero extra dependencies, 100% PyInstaller-safe).
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.audio_mastering_engine import AudioMasteringEngine
from app.config import get_asset_path
from app.distro_packager import clean_lyrics_for_stores, generate_store_cover_3000
from app.mastering_pro_suite import MasteringProSuite


VIDEO_FORMAT_PRESETS: Dict[str, Dict[str, object]] = {
    "YouTube HD Official Audio / Lyric Video (16:9 • 1280x720)": {
        "width": 1280,
        "height": 720,
        "fps": 24,
        "hook_only_sec": 0.0,
        "layout": "landscape",
    },
    "YouTube Full HD 1080p (16:9 • 1920x1080)": {
        "width": 1920,
        "height": 1080,
        "fps": 24,
        "hook_only_sec": 0.0,
        "layout": "landscape",
    },
    "TikTok / Reels / Shorts 30s Chorus Hook (9:16 • 1080x1920)": {
        "width": 1080,
        "height": 1920,
        "fps": 24,
        "hook_only_sec": 30.0,
        "layout": "vertical",
    },
    "Instagram Square 30s Promo Clip (1:1 • 1080x1080)": {
        "width": 1080,
        "height": 1080,
        "fps": 24,
        "hook_only_sec": 30.0,
        "layout": "square",
    },
}

VISUALIZER_THEMES: Dict[str, Dict[str, Tuple[int, int, int]]] = {
    "Neon Cyan Glow": {"primary": (56, 189, 248), "secondary": (168, 85, 247), "text": (248, 250, 252)},
    "Warm Gold Studio": {"primary": (251, 191, 36), "secondary": (249, 115, 22), "text": (255, 251, 235)},
    "Emerald Pulse": {"primary": (52, 211, 153), "secondary": (14, 165, 233), "text": (236, 253, 245)},
    "Crimson Neon": {"primary": (244, 63, 94), "secondary": (236, 72, 153), "text": (255, 241, 242)},
}

_LRC_LINE_RE = re.compile(r"^\s*\[(\d{1,2}):(\d{2}(?:\.\d{1,3})?)\]\s*(.*)$")


class MusicVideoVisualizerEngine:
    """Renders audio-reactive MP4 music videos and 30-second vertical hook reels."""

    @staticmethod
    def find_ffmpeg() -> str:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).exists():
                return str(exe)
        except Exception:
            pass
        found = shutil.which("ffmpeg")
        return str(found) if found else ""

    @staticmethod
    def _load_font(size: int, bold: bool = False, prefer_khmer: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        fonts_dir = get_asset_path("fonts")
        candidates: List[Path] = []
        if prefer_khmer:
            candidates.extend([
                fonts_dir / ("KhmerOSBattambang-Bold.ttf" if bold else "KhmerOSBattambang-Regular.ttf"),
                fonts_dir / ("NotoSansKhmer-Bold.ttf" if bold else "NotoSansKhmer-Regular.ttf"),
            ])
        candidates.extend([
            Path(r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"),
            fonts_dir / ("NotoSansKhmer-Bold.ttf" if bold else "NotoSansKhmer-Regular.ttf"),
            fonts_dir / ("KhmerOSBattambang-Bold.ttf" if bold else "KhmerOSBattambang-Regular.ttf"),
        ])
        for fp in candidates:
            if fp.exists():
                try:
                    return ImageFont.truetype(str(fp), max(12, int(size)))
                except Exception:
                    continue
        return ImageFont.load_default()

    @staticmethod
    def _has_khmer(text: str) -> bool:
        return any(0x1780 <= ord(ch) <= 0x17FF for ch in str(text or ""))

    @staticmethod
    def parse_caption_timeline(
        lyrics_text: str,
        duration_sec: float,
        start_offset_sec: float = 0.0,
    ) -> List[Tuple[float, float, str]]:
        """
        Builds a (start_sec, end_sec, line) caption timeline relative to the rendered clip.
        Supports both [mm:ss.xx] LRC lines and plain lyrics (evenly paced across sung span).
        """
        raw = str(lyrics_text or "").strip()
        if not raw or duration_sec <= 0.5:
            return []

        lrc_entries: List[Tuple[float, str]] = []
        for ln in raw.splitlines():
            m = _LRC_LINE_RE.match(ln)
            if m:
                t_s = int(m.group(1)) * 60.0 + float(m.group(2))
                txt = m.group(3).strip()
                if txt and not (txt.startswith("[") and txt.endswith("]")):
                    lrc_entries.append((t_s, txt))

        if len(lrc_entries) >= 2:
            lrc_entries.sort(key=lambda item: item[0])
            out: List[Tuple[float, float, str]] = []
            for idx, (t0, txt) in enumerate(lrc_entries):
                t1 = lrc_entries[idx + 1][0] if idx + 1 < len(lrc_entries) else (t0 + 4.0)
                rel0 = t0 - start_offset_sec
                rel1 = min(duration_sec, t1 - start_offset_sec)
                if rel1 > 0.0 and rel0 < duration_sec:
                    out.append((max(0.0, rel0), rel1, txt))
            if out:
                return out

        cleaned = clean_lyrics_for_stores(raw)
        lines = [
            ln.strip()
            for ln in cleaned.splitlines()
            if ln.strip() and not (ln.strip().startswith("[") and ln.strip().endswith("]"))
        ]
        if not lines:
            return []

        # Distribute plain lyrics smoothly across 8%..94% of the clip
        lead = min(2.0, duration_sec * 0.06)
        usable = max(1.0, duration_sec - lead - min(1.5, duration_sec * 0.05))
        if start_offset_sec > 1.0 and len(lines) > 8:
            # For 30s chorus hook clips, pull middle/chorus lines for high relevance
            mid_idx = max(0, int(len(lines) * 0.30))
            max_lines = max(4, int(usable / 3.0))
            lines = lines[mid_idx:mid_idx + max_lines]
        step = usable / max(1, len(lines))
        return [(lead + i * step, min(duration_sec, lead + (i + 1) * step), ln) for i, ln in enumerate(lines)]

    @staticmethod
    def compute_spectrum_frames(
        audio_mono: np.ndarray,
        sr: int,
        fps: int,
        n_bars: int = 36,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Computes smooth per-frame (bars[n_frames, n_bars], energy[n_frames]) in [0.0, 1.0]
        using log-spaced FFT bands (45 Hz -> 12 kHz) with fast attack and smooth visual decay.
        """
        n_samples = len(audio_mono)
        n_frames = max(1, int(math.ceil((n_samples / float(sr)) * fps)))
        hop = max(1, int(round(sr / float(fps))))
        win_n = 2048
        hann = np.hanning(win_n).astype(np.float32)
        freqs = np.fft.rfftfreq(win_n, d=1.0 / float(sr))
        edges = np.geomspace(45.0, min(12000.0, sr * 0.45), n_bars + 1)
        band_slices = []
        for b in range(n_bars):
            idx = np.where((freqs >= edges[b]) & (freqs < edges[b + 1]))[0]
            if len(idx) == 0:
                idx = np.array([int(np.argmin(np.abs(freqs - edges[b])))])
            band_slices.append(idx)

        bars = np.zeros((n_frames, n_bars), dtype=np.float32)
        energy = np.zeros(n_frames, dtype=np.float32)
        padded = np.pad(audio_mono.astype(np.float32, copy=False), (0, win_n), mode="constant")

        for fi in range(n_frames):
            s = min(fi * hop, max(0, len(padded) - win_n))
            seg = padded[s:s + win_n]
            energy[fi] = float(np.sqrt(np.mean(seg * seg) + 1e-10))
            spec = np.abs(np.fft.rfft(seg * hann))
            for b, idxs in enumerate(band_slices):
                bars[fi, b] = float(np.mean(spec[idxs]))

        # Log compression & percentile normalization for punchy studio spectrum look
        bars = np.log1p(bars * 6.5)
        p98 = float(np.percentile(bars, 98)) + 1e-6
        bars = np.clip(bars / p98, 0.0, 1.0)

        e98 = float(np.percentile(energy, 98)) + 1e-6
        energy = np.clip(energy / e98, 0.0, 1.0)

        # Temporal visual smoothing (snappy rise, silky decay)
        for fi in range(1, n_frames):
            rise = bars[fi] >= bars[fi - 1]
            bars[fi] = np.where(rise, 0.65 * bars[fi] + 0.35 * bars[fi - 1], 0.28 * bars[fi] + 0.72 * bars[fi - 1])
            energy[fi] = 0.55 * energy[fi] + 0.45 * energy[fi - 1]
        return bars, energy

    @staticmethod
    def _rounded_cover(img: Image.Image, size: int, radius: int) -> Image.Image:
        sq = img.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(sq, (0, 0), mask)
        return out

    @staticmethod
    def _build_base_canvas(
        cover_img: Image.Image,
        width: int,
        height: int,
        layout: str,
        title: str,
        artist: str,
        theme_colors: Dict[str, Tuple[int, int, int]],
    ) -> Tuple[Image.Image, Tuple[int, int, int, int], Tuple[int, int, int]]:
        """
        Builds the high-res ambient background + rounded cover + title/artist header.
        Returns (base_rgb_image, spectrum_rect (x0, y0, x1, y1), caption_center_y_and_width).
        """
        # 1. Blurred ambient cover backdrop
        bg_scale = max(width / max(1, cover_img.width), height / max(1, cover_img.height))
        bw, bh = int(math.ceil(cover_img.width * bg_scale)), int(math.ceil(cover_img.height * bg_scale))
        bg = cover_img.convert("RGB").resize((bw, bh), Image.Resampling.BILINEAR)
        left = max(0, (bw - width) // 2)
        top = max(0, (bh - height) // 2)
        bg = bg.crop((left, top, left + width, top + height))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=max(24, min(width, height) // 24)))

        # Dark cinematic overlay for high text & spectrum contrast
        overlay = Image.new("RGBA", (width, height), (8, 12, 22, 178))
        canvas = Image.alpha_composite(bg.convert("RGBA"), overlay)
        draw = ImageDraw.Draw(canvas)

        pri = theme_colors["primary"]
        sec = theme_colors["secondary"]
        txt_c = theme_colors["text"]

        clean_title = (title or "Untitled Track").strip()[:56]
        clean_artist = (artist or "SMG Studio").strip()[:48]
        kh_t = MusicVideoVisualizerEngine._has_khmer(clean_title)
        kh_a = MusicVideoVisualizerEngine._has_khmer(clean_artist)

        if layout == "vertical":
            art_size = int(width * 0.66)
            art_x = (width - art_size) // 2
            art_y = int(height * 0.14)
            # Accent glow border behind cover art
            draw.rounded_rectangle(
                (art_x - 5, art_y - 5, art_x + art_size + 5, art_y + art_size + 5),
                radius=34, outline=(*pri, 195), width=4,
            )
            art = MusicVideoVisualizerEngine._rounded_cover(cover_img, art_size, radius=30)
            canvas.alpha_composite(art, (art_x, art_y))

            f_title = MusicVideoVisualizerEngine._load_font(int(width * 0.052), bold=True, prefer_khmer=kh_t)
            f_artist = MusicVideoVisualizerEngine._load_font(int(width * 0.032), bold=False, prefer_khmer=kh_a)
            ty = art_y + art_size + int(height * 0.045)
            draw.text((width // 2, ty), clean_title, font=f_title, fill=(*txt_c, 255), anchor="mm")
            draw.text((width // 2, ty + int(height * 0.042)), clean_artist, font=f_artist, fill=(*pri, 235), anchor="mm")

            spec_rect = (int(width * 0.09), int(height * 0.66), int(width * 0.91), int(height * 0.80))
            cap_info = (width // 2, int(height * 0.87), int(width * 0.86))
        elif layout == "square":
            art_size = int(width * 0.44)
            art_x = (width - art_size) // 2
            art_y = int(height * 0.10)
            draw.rounded_rectangle(
                (art_x - 4, art_y - 4, art_x + art_size + 4, art_y + art_size + 4),
                radius=26, outline=(*pri, 195), width=3,
            )
            art = MusicVideoVisualizerEngine._rounded_cover(cover_img, art_size, radius=24)
            canvas.alpha_composite(art, (art_x, art_y))

            f_title = MusicVideoVisualizerEngine._load_font(int(width * 0.046), bold=True, prefer_khmer=kh_t)
            f_artist = MusicVideoVisualizerEngine._load_font(int(width * 0.028), bold=False, prefer_khmer=kh_a)
            ty = art_y + art_size + int(height * 0.055)
            draw.text((width // 2, ty), clean_title, font=f_title, fill=(*txt_c, 255), anchor="mm")
            draw.text((width // 2, ty + int(height * 0.045)), clean_artist, font=f_artist, fill=(*pri, 235), anchor="mm")

            spec_rect = (int(width * 0.10), int(height * 0.70), int(width * 0.90), int(height * 0.84))
            cap_info = (width // 2, int(height * 0.91), int(width * 0.88))
        else:
            # Landscape 16:9 YouTube Official Audio / Lyric Video
            art_size = int(height * 0.56)
            art_x = int(width * 0.07)
            art_y = int(height * 0.16)
            draw.rounded_rectangle(
                (art_x - 4, art_y - 4, art_x + art_size + 4, art_y + art_size + 4),
                radius=24, outline=(*pri, 200), width=3,
            )
            art = MusicVideoVisualizerEngine._rounded_cover(cover_img, art_size, radius=22)
            canvas.alpha_composite(art, (art_x, art_y))

            tx = art_x + art_size + int(width * 0.045)
            f_badge = MusicVideoVisualizerEngine._load_font(int(height * 0.024), bold=True)
            f_title = MusicVideoVisualizerEngine._load_font(int(height * 0.058), bold=True, prefer_khmer=kh_t)
            f_artist = MusicVideoVisualizerEngine._load_font(int(height * 0.036), bold=False, prefer_khmer=kh_a)
            draw.text((tx, art_y + int(height * 0.05)), "OFFICIAL AUDIO • STUDIO MASTER", font=f_badge, fill=(*sec, 235))
            draw.text((tx, art_y + int(height * 0.11)), clean_title, font=f_title, fill=(*txt_c, 255))
            draw.text((tx, art_y + int(height * 0.20)), clean_artist, font=f_artist, fill=(*pri, 240))

            spec_rect = (tx, art_y + int(art_size * 0.56), int(width * 0.93), art_y + art_size)
            cap_info = (width // 2, int(height * 0.86), int(width * 0.84))

        return canvas.convert("RGB"), spec_rect, cap_info

    @staticmethod
    def render_music_video(
        audio_path: str | Path,
        output_mp4_path: str | Path,
        title: str = "Untitled Track",
        artist: str = "SMG Studio",
        cover_path: str | Path = "",
        lyrics_text: str = "",
        format_preset: str = "YouTube HD Official Audio / Lyric Video (16:9 • 1280x720)",
        theme_name: str = "Neon Cyan Glow",
        show_captions: bool = True,
        max_duration_sec: float = 0.0,
        progress_callback: Optional[Callable[[int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, object]:
        """
        Renders a full-length or 30s-hook MP4 video with synced audio spectrum & captions.
        """
        ffmpeg = MusicVideoVisualizerEngine.find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError("Bundled FFmpeg binary not found. Please ensure imageio-ffmpeg is installed.")

        in_audio = Path(audio_path)
        if not in_audio.exists():
            raise FileNotFoundError(f"Audio file not found: {in_audio}")

        spec = VIDEO_FORMAT_PRESETS.get(
            format_preset,
            VIDEO_FORMAT_PRESETS["YouTube HD Official Audio / Lyric Video (16:9 • 1280x720)"],
        )
        width = int(spec["width"])
        height = int(spec["height"])
        fps = int(spec["fps"])
        layout = str(spec["layout"])
        hook_sec = float(spec.get("hook_only_sec", 0.0) or 0.0)
        theme_colors = VISUALIZER_THEMES.get(theme_name, VISUALIZER_THEMES["Neon Cyan Glow"])

        if progress_callback:
            progress_callback(5, "Loading audio & detecting best chorus hook window...")

        audio_data, sr = AudioMasteringEngine.load_audio(in_audio)
        arr = np.asarray(audio_data, dtype=np.float32)
        mono = arr if arr.ndim == 1 else np.mean(arr[:, :2], axis=1)
        total_dur = len(mono) / float(sr)

        start_sec = 0.0
        clip_dur = total_dur
        if hook_sec > 1.0 and total_dur > hook_sec + 1.0:
            curve = MasteringProSuite.compute_short_term_lufs_curve(arr, sr)
            start_sec = max(0.0, min(total_dur - hook_sec, float(curve.get("chorus_start_sec", 0.0))))
            clip_dur = hook_sec
        if max_duration_sec > 0.5:
            clip_dur = min(clip_dur, float(max_duration_sec))

        s_idx = int(round(start_sec * sr))
        e_idx = min(len(mono), int(round((start_sec + clip_dur) * sr)))
        mono_clip = mono[s_idx:e_idx]
        if len(mono_clip) < 256:
            raise ValueError("Audio clip is too short to render a video.")

        if progress_callback:
            progress_callback(14, "Computing audio-reactive FFT frequency spectrum...")

        n_bars = 36 if layout == "landscape" else 28
        bars, energy = MusicVideoVisualizerEngine.compute_spectrum_frames(mono_clip, sr, fps=fps, n_bars=n_bars)
        n_frames = bars.shape[0]

        # Cover artwork (load existing or generate clean studio cover automatically in memory)
        c_path = Path(str(cover_path or "").strip())
        if c_path.exists() and c_path.is_file():
            cover_img = Image.open(c_path).convert("RGB")
        else:
            cover_img = generate_store_cover_3000(title=title, artist=artist).convert("RGB")

        if progress_callback:
            progress_callback(22, f"Building {width}x{height} studio canvas & caption timeline...")

        base_rgb, spec_rect, cap_info = MusicVideoVisualizerEngine._build_base_canvas(
            cover_img=cover_img,
            width=width,
            height=height,
            layout=layout,
            title=title,
            artist=artist,
            theme_colors=theme_colors,
        )
        captions = (
            MusicVideoVisualizerEngine.parse_caption_timeline(lyrics_text, clip_dur, start_offset_sec=start_sec)
            if show_captions else []
        )
        has_kh_cap = any(MusicVideoVisualizerEngine._has_khmer(c[2]) for c in captions)
        cap_font = MusicVideoVisualizerEngine._load_font(
            max(20, int(min(width, height) * (0.040 if layout != "landscape" else 0.044))),
            bold=True,
            prefer_khmer=has_kh_cap,
        )

        out_p = Path(output_mp4_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)

        fade_in_s = min(0.6, clip_dur * 0.15)
        fade_out_s = min(1.0, clip_dur * 0.20)
        af_str = f"afade=t=in:st=0:d={fade_in_s:.2f},afade=t=out:st={max(0.0, clip_dur - fade_out_s):.2f}:d={fade_out_s:.2f}"

        cmd = [
            ffmpeg, "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{width}x{height}",
            "-r", str(fps),
            "-i", "pipe:0",
            "-ss", f"{start_sec:.3f}",
            "-t", f"{clip_dur:.3f}",
            "-i", str(in_audio),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-af", af_str,
            "-ar", "48000",
            "-c:a", "aac",
            "-b:a", "320k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_p),
        ]

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
        )

        x0, y0, x1, y1 = spec_rect
        spec_w = max(20, x1 - x0)
        spec_h = max(20, y1 - y0)
        gap = max(3, int(spec_w * 0.008))
        bar_w = max(4, (spec_w - gap * (n_bars - 1)) // n_bars)
        pri = theme_colors["primary"]
        sec = theme_colors["secondary"]
        txt_c = theme_colors["text"]
        cap_cx, cap_cy, cap_max_w = cap_info

        # Precompute gradient bar RGB colors across spectrum
        bar_colors: List[Tuple[int, int, int]] = []
        for b in range(n_bars):
            frac = b / max(1, n_bars - 1)
            bar_colors.append((
                int(pri[0] + (sec[0] - pri[0]) * frac),
                int(pri[1] + (sec[1] - pri[1]) * frac),
                int(pri[2] + (sec[2] - pri[2]) * frac),
            ))

        cap_idx = 0
        cancelled = False
        try:
            for fi in range(n_frames):
                if cancel_check and cancel_check():
                    cancelled = True
                    break
                t_now = fi / float(fps)
                frame = base_rgb.copy()
                draw = ImageDraw.Draw(frame, "RGBA")

                # Draw audio-reactive spectrum bars + progress line
                cur_bars = bars[fi]
                for b in range(n_bars):
                    bh = max(6, int(cur_bars[b] * spec_h))
                    bx = x0 + b * (bar_w + gap)
                    by = y1 - bh
                    draw.rounded_rectangle(
                        (bx, by, bx + bar_w, y1),
                        radius=max(2, bar_w // 3),
                        fill=(*bar_colors[b], 235),
                    )

                # Sleek progress bar underneath spectrum
                prog_y = y1 + 12
                prog_frac = min(1.0, max(0.0, t_now / max(0.1, clip_dur)))
                draw.rounded_rectangle((x0, prog_y, x1, prog_y + 5), radius=2, fill=(255, 255, 255, 55))
                draw.rounded_rectangle((x0, prog_y, x0 + int(spec_w * prog_frac), prog_y + 5), radius=2, fill=(*pri, 240))

                # Draw active synced lyric caption pill
                if captions:
                    while cap_idx + 1 < len(captions) and t_now >= captions[cap_idx][1]:
                        cap_idx += 1
                    c0, c1, c_txt = captions[cap_idx]
                    if c0 <= t_now <= c1:
                        disp = c_txt[:68]
                        bbox = draw.textbbox((cap_cx, cap_cy), disp, font=cap_font, anchor="mm")
                        pad_x, pad_y = 22, 12
                        pill = (
                            max(16, bbox[0] - pad_x),
                            max(16, bbox[1] - pad_y),
                            min(width - 16, bbox[2] + pad_x),
                            min(height - 16, bbox[3] + pad_y),
                        )
                        draw.rounded_rectangle(pill, radius=14, fill=(8, 12, 22, 185), outline=(*pri, 130), width=2)
                        draw.text((cap_cx, cap_cy), disp, font=cap_font, fill=(*txt_c, 255), anchor="mm")

                # Smooth visual fade-in / fade-out
                alpha_fade = 1.0
                if fade_in_s > 0.05 and t_now < fade_in_s:
                    alpha_fade = max(0.0, min(1.0, t_now / fade_in_s))
                elif fade_out_s > 0.05 and t_now > (clip_dur - fade_out_s):
                    alpha_fade = max(0.0, min(1.0, (clip_dur - t_now) / fade_out_s))
                if alpha_fade < 0.995:
                    arr_f = (np.asarray(frame, dtype=np.float32) * alpha_fade).astype(np.uint8)
                    raw_bytes = arr_f.tobytes()
                else:
                    raw_bytes = frame.tobytes()

                assert proc.stdin is not None
                proc.stdin.write(raw_bytes)

                if progress_callback and (fi % max(1, fps) == 0 or fi == n_frames - 1):
                    pct = 24 + int(72.0 * (fi + 1) / max(1, n_frames))
                    progress_callback(min(96, pct), f"🎬 Rendering video frame {fi + 1}/{n_frames} ({t_now:.1f}s / {clip_dur:.1f}s)...")
        finally:
            if proc.stdin:
                try:
                    proc.stdin.close()
                except Exception:
                    pass

        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        rc = proc.wait(timeout=120)
        if cancelled:
            try:
                out_p.unlink(missing_ok=True)
            except Exception:
                pass
            raise RuntimeError("Video render cancelled by user.")
        if rc != 0 or not out_p.exists() or out_p.stat().st_size < 1024:
            err_tail = stderr_bytes.decode("utf-8", errors="ignore")[-320:]
            raise RuntimeError(f"FFmpeg video render failed (rc={rc}): {err_tail}")

        if progress_callback:
            progress_callback(100, f"✅ Music Video Ready: {out_p.name}")

        return {
            "output_path": str(out_p),
            "width": width,
            "height": height,
            "fps": fps,
            "duration_sec": round(clip_dur, 2),
            "start_sec": round(start_sec, 2),
            "size_mb": round(out_p.stat().st_size / (1024.0 * 1024.0), 2),
            "format_preset": format_preset,
        }
