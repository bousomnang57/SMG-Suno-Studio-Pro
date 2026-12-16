"""
SMG Suno Studio Pro — Music-Fed Background Studio & Single/Album Visual Feed Engine.
- Analyzes real song/album audio (.wav/.mp3/.flac) into Audio DNA (BPM, Energy,
  Bass/Mid/Treble spectral balance, 96-bar Waveform Contour, Mood Channel & AI Prompt Hints).
- Renders 8 genre/mood studio background feed channels 100% offline (NumPy + Pillow),
  with distinct Single (Macro Hero) vs. Album (Wide Cinematic World) composition modes
  and optional real-audio Sound-Ring / Horizon-Wave layers.
- Renders a 3x3 Spotify / Instagram Artist Discography Feed Grid Preview linking
  an Album Cover to its matching Single Covers.
- Exports 8-second looping 9:16 Spotify Canvas MP4 videos using bundled FFmpeg.
"""

from __future__ import annotations

import colorsys
import math
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from app.config import hidden_subprocess_kwargs
from app.cover_art_generator import CoverArtGenerator
from app.video_visualizer_engine import MusicVideoVisualizerEngine


BACKGROUND_FEED_CHANNELS: Dict[str, Dict[str, object]] = {
    "auto_music": {
        "name": "✨ Auto-Match From Music",
        "bg_top": (16, 22, 42),
        "bg_bottom": (42, 24, 72),
        "accent_1": (56, 189, 248),
        "accent_2": (168, 85, 247),
        "motif": "auto",
        "prompt": "cinematic atmospheric music cover art tailored to song mood and tempo",
    },
    "khmer_golden_hour": {
        "name": "🏛️ Khmer Golden Hour",
        "bg_top": (26, 16, 30),
        "bg_bottom": (108, 54, 22),
        "accent_1": (248, 200, 74),
        "accent_2": (217, 119, 44),
        "motif": "sunburst",
        "prompt": "majestic Angkor golden hour sunrise, warm amber volumetric rays, sacred lotus bokeh, rich gold heritage glow",
    },
    "rainy_midnight_lofi": {
        "name": "🌧️ Rainy Midnight Lo-Fi",
        "bg_top": (12, 18, 38),
        "bg_bottom": (46, 34, 78),
        "accent_1": (125, 211, 252),
        "accent_2": (244, 162, 198),
        "motif": "rain_bokeh",
        "prompt": "rainy midnight city window bokeh, dreamy indigo dusk, warm neon reflections in rain droplets, lo-fi nostalgia",
    },
    "neon_synthwave": {
        "name": "🌆 Neon Synthwave City",
        "bg_top": (12, 8, 34),
        "bg_bottom": (64, 14, 86),
        "accent_1": (0, 240, 255),
        "accent_2": (255, 42, 148),
        "motif": "synth_grid",
        "prompt": "retro-futuristic synthwave horizon, glowing neon cyan and magenta atmospheric skyline, cyberpunk twilight mist",
    },
    "acoustic_film_sunset": {
        "name": "🎸 Acoustic Film Sunset",
        "bg_top": (48, 28, 34),
        "bg_bottom": (168, 92, 62),
        "accent_1": (253, 212, 142),
        "accent_2": (235, 132, 98),
        "motif": "film_flare",
        "prompt": "analog 35mm golden sunset lens flare, warm organic amber and terracotta film haze, intimate acoustic ballad mood",
    },
    "dark_trap_chrome": {
        "name": "🖤 Dark Trap Chrome",
        "bg_top": (8, 10, 16),
        "bg_bottom": (28, 18, 42),
        "accent_1": (168, 85, 247),
        "accent_2": (244, 63, 94),
        "motif": "chrome_beams",
        "prompt": "dark obsidian studio lighting, dramatic diagonal chrome light shafts, electric violet and crimson rim glow, modern hip-hop",
    },
    "velvet_rnb_bokeh": {
        "name": "💜 Velvet R&B Bokeh",
        "bg_top": (28, 10, 34),
        "bg_bottom": (96, 28, 66),
        "accent_1": (249, 168, 212),
        "accent_2": (192, 132, 252),
        "motif": "velvet_bokeh",
        "prompt": "sensual velvet R&B studio lighting, lush rose-gold and deep plum bokeh orbs, silky atmospheric light leaks",
    },
    "coastal_dream_pop": {
        "name": "🌊 Coastal Dream Pop",
        "bg_top": (18, 44, 68),
        "bg_bottom": (146, 112, 128),
        "accent_1": (103, 232, 249),
        "accent_2": (253, 186, 116),
        "motif": "coastal_horizon",
        "prompt": "melancholic coastal dream pop dusk, shimmering ocean horizon mist, pastel teal and peach sky reflections, vintage Kodak",
    },
    "edm_festival_laser": {
        "name": "⚡ EDM Festival Laser",
        "bg_top": (6, 16, 32),
        "bg_bottom": (18, 46, 72),
        "accent_1": (34, 211, 238),
        "accent_2": (52, 211, 153),
        "motif": "laser_beams",
        "prompt": "high-energy festival stage atmosphere, crisp volumetric cyan and emerald laser beams cutting through luminous haze",
    },
}

RELEASE_MODES: Tuple[str, ...] = (
    "Single Cover (Macro Hero Focus)",
    "Album Cover (Wide Cinematic World)",
)

AUDIO_OVERLAY_MODES: Tuple[str, ...] = (
    "Auto (Single Ring / Album Wave)",
    "Circular Sound-Ring Halo",
    "Horizon Audio Waveform",
    "Clean Backdrop (No Wave)",
)


class MusicBackgroundFeedEngine:
    """Audio-DNA Analyzer, Procedural Music Background Feed, Feed Grid & Spotify Canvas Engine."""

    _DNA_CACHE: Dict[Tuple[str, int, int, bool], Dict[str, object]] = {}

    # ── 1. Audio DNA Extraction (Single Track or Whole Album) ──

    @staticmethod
    def _load_mono_audio(audio_path: str | Path, target_sr: int = 16000, max_sec: float = 45.0) -> Tuple[np.ndarray, int]:
        """Loads WAV/FLAC/OGG/MP3 into mono float32 array without external heavy dependencies."""
        p = Path(audio_path)
        if not p.exists():
            raise FileNotFoundError(f"Audio file not found: {p}")

        try:
            from app.audio_mastering_engine import AudioMasteringEngine
            audio, sr = AudioMasteringEngine.load_audio(str(p))
            mono = audio.mean(axis=1) if audio.ndim == 2 else audio
            mono = np.asarray(mono, dtype=np.float32)
        except Exception:
            import soundfile as sf
            data, sr = sf.read(str(p), dtype="float32", always_2d=True)
            mono = data.mean(axis=1)

        if len(mono) == 0 or sr <= 0:
            return np.zeros(target_sr, dtype=np.float32), target_sr

        # Focus on the middle/chorus window up to max_sec for fast, representative analysis
        max_samples = int(sr * max_sec)
        if len(mono) > max_samples:
            start = (len(mono) - max_samples) // 2
            mono = mono[start : start + max_samples]

        # Fast decimation to ~target_sr
        if sr > target_sr:
            step = max(1, int(round(sr / float(target_sr))))
            mono = mono[::step]
            sr = max(1, int(round(sr / float(step))))

        peak = float(np.max(np.abs(mono))) + 1e-8
        if peak > 1e-5:
            mono = mono / peak
        return mono, sr

    @classmethod
    def analyze_audio_dna(cls, audio_path: str | Path, lyrics: str = "") -> Dict[str, object]:
        """Extracts BPM, Energy, 3-band spectral balance, 96-bar contour, mood channel & palette (cached by stat + script)."""
        p = Path(audio_path)
        has_kh = any(0x1780 <= ord(c) <= 0x17FF for c in str(lyrics or ""))
        cache_key: Optional[Tuple[str, int, int, bool]] = None
        try:
            st = p.stat()
            cache_key = (str(p.resolve()).lower(), int(st.st_mtime_ns), int(st.st_size), has_kh)
            cached = cls._DNA_CACHE.get(cache_key)
            if cached is not None:
                out = dict(cached)
                if isinstance(out.get("waveform_bars"), list):
                    out["waveform_bars"] = list(out["waveform_bars"])
                return out
        except Exception:
            cache_key = None

        mono, sr = cls._load_mono_audio(p)
        n = len(mono)

        # Energy (normalized RMS calibrated for peak-normalized studio masters)
        rms = float(np.sqrt(np.mean(mono * mono)))
        energy = float(np.clip(rms * 2.1, 0.05, 1.0))

        # 96-bar waveform contour
        n_bars = 96
        chunk = max(1, n // n_bars)
        bars: List[float] = []
        for i in range(n_bars):
            seg = mono[i * chunk : min(n, (i + 1) * chunk)]
            val = float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0
            bars.append(val)
        b_max = max(bars) if bars else 1.0
        bars = [round(max(0.06, min(1.0, v / max(1e-6, b_max))), 4) for v in bars]

        # 3-band spectral balance via Hann-windowed FFT
        fft_len = min(n, 65536)
        win = np.hanning(fft_len).astype(np.float32)
        spec = np.abs(np.fft.rfft(mono[:fft_len] * win))
        freqs = np.fft.rfftfreq(fft_len, d=1.0 / float(sr))
        total_spec = float(np.sum(spec)) + 1e-8
        bass = float(np.sum(spec[(freqs >= 20) & (freqs < 250)])) / total_spec
        mid = float(np.sum(spec[(freqs >= 250) & (freqs < 2500)])) / total_spec
        treble = float(np.sum(spec[(freqs >= 2500) & (freqs <= 8000)])) / total_spec
        centroid = float(np.sum(freqs * spec) / total_spec)
        brightness = float(np.clip((centroid - 300.0) / 3200.0, 0.0, 1.0))

        # Lightweight onset-envelope autocorrelation BPM estimator (64–172 BPM)
        hop = max(1, int(sr * 0.02))  # 50 Hz envelope
        n_frames = max(4, n // hop)
        env = np.array(
            [float(np.mean(np.abs(mono[i * hop : min(n, (i + 1) * hop)]))) for i in range(n_frames)],
            dtype=np.float32,
        )
        onset = np.maximum(0.0, np.diff(env, prepend=env[0]))
        onset = onset - float(np.mean(onset))
        bpm = 104.0
        if len(onset) > 40 and float(np.std(onset)) > 1e-6:
            ac = np.correlate(onset, onset, mode="full")[len(onset) - 1 :]
            env_sr = float(sr) / float(hop)
            min_lag = max(1, int(round(env_sr * 60.0 / 172.0)))
            max_lag = min(len(ac) - 1, int(round(env_sr * 60.0 / 64.0)))
            if max_lag > min_lag:
                best_lag = min_lag + int(np.argmax(ac[min_lag : max_lag + 1]))
                bpm = float(np.clip(round(60.0 * env_sr / float(best_lag), 1), 64.0, 172.0))

        # Pick best matching studio background channel from audio + optional Khmer lyrics
        if has_kh and not (bpm >= 128 and treble >= 0.25):
            channel = "khmer_golden_hour"
        elif bpm >= 122 and energy >= 0.62 and treble >= 0.22:
            channel = "edm_festival_laser"
        elif bass >= 0.42 and brightness < 0.38:
            channel = "dark_trap_chrome"
        elif bpm >= 112 and brightness >= 0.45:
            channel = "neon_synthwave"
        elif energy < 0.42 and brightness < 0.40:
            channel = "rainy_midnight_lofi"
        elif mid >= 0.48 and energy < 0.65:
            channel = "acoustic_film_sunset"
        elif bass >= 0.34 and mid >= 0.36:
            channel = "velvet_rnb_bokeh"
        else:
            channel = "coastal_dream_pop"

        ch_info = BACKGROUND_FEED_CHANNELS[channel]
        acc_rgb = ch_info["accent_1"]
        accent_hex = f"#{acc_rgb[0]:02X}{acc_rgb[1]:02X}{acc_rgb[2]:02X}"

        energy_tag = "High-Energy" if energy >= 0.65 else ("Chill" if energy < 0.38 else "Mid-Tempo")
        tone_tag = "Bright" if brightness >= 0.55 else ("Deep Warm" if brightness < 0.35 else "Balanced")
        mood_label = f"{energy_tag} {tone_tag} • {int(round(bpm))} BPM • {ch_info['name']}"
        prompt_hint = (
            f"{ch_info['prompt']}, musically synchronized to {int(round(bpm))} BPM {energy_tag.lower()} "
            f"{tone_tag.lower()} atmosphere"
        )

        res_dna: Dict[str, object] = {
            "source_name": Path(audio_path).name,
            "bpm": round(bpm, 1),
            "energy": round(energy, 3),
            "bass_ratio": round(bass, 3),
            "mid_ratio": round(mid, 3),
            "treble_ratio": round(treble, 3),
            "brightness": round(brightness, 3),
            "waveform_bars": bars,
            "mood_channel": channel,
            "accent_hex": accent_hex,
            "mood_label": mood_label,
            "prompt_hint": prompt_hint,
        }
        if cache_key is not None:
            if len(cls._DNA_CACHE) >= 64:
                cls._DNA_CACHE.pop(next(iter(cls._DNA_CACHE)))
            stored = dict(res_dna)
            stored["waveform_bars"] = list(bars)
            cls._DNA_CACHE[cache_key] = stored
        return res_dna

    @classmethod
    def analyze_album_audio_dna(cls, audio_paths: List[str | Path], lyrics: str = "") -> Dict[str, object]:
        """Blends Audio DNA across multiple album tracks so the Album cover reflects the whole record."""
        valid = [Path(p) for p in audio_paths if p and Path(p).exists()]
        if not valid:
            raise FileNotFoundError("No valid audio files supplied for album DNA analysis.")
        if len(valid) == 1:
            return cls.analyze_audio_dna(valid[0], lyrics=lyrics)

        targets = valid[:12]
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(4, len(targets))) as ex:
                dnas = list(ex.map(lambda p: cls.analyze_audio_dna(p, lyrics=lyrics), targets))
        except Exception:
            dnas = [cls.analyze_audio_dna(p, lyrics=lyrics) for p in targets]
        avg_bpm = round(float(np.mean([float(d["bpm"]) for d in dnas])), 1)
        avg_energy = round(float(np.mean([float(d["energy"]) for d in dnas])), 3)
        avg_bass = round(float(np.mean([float(d["bass_ratio"]) for d in dnas])), 3)
        avg_mid = round(float(np.mean([float(d["mid_ratio"]) for d in dnas])), 3)
        avg_treble = round(float(np.mean([float(d["treble_ratio"]) for d in dnas])), 3)
        avg_bright = round(float(np.mean([float(d["brightness"]) for d in dnas])), 3)
        avg_bars = np.mean(np.array([d["waveform_bars"] for d in dnas], dtype=np.float32), axis=0)
        avg_bars = [round(float(v), 4) for v in avg_bars]

        # Most frequent channel across tracks
        counts: Dict[str, int] = {}
        for d in dnas:
            k = str(d["mood_channel"])
            counts[k] = counts.get(k, 0) + 1
        top_ch = max(counts.items(), key=lambda kv: kv[1])[0]
        ch_info = BACKGROUND_FEED_CHANNELS[top_ch]
        acc_rgb = ch_info["accent_1"]
        accent_hex = f"#{acc_rgb[0]:02X}{acc_rgb[1]:02X}{acc_rgb[2]:02X}"

        return {
            "source_name": f"{len(dnas)}-Track Album Blend",
            "track_count": len(dnas),
            "bpm": avg_bpm,
            "energy": avg_energy,
            "bass_ratio": avg_bass,
            "mid_ratio": avg_mid,
            "treble_ratio": avg_treble,
            "brightness": avg_bright,
            "waveform_bars": avg_bars,
            "mood_channel": top_ch,
            "accent_hex": accent_hex,
            "mood_label": f"Album Blend ({len(dnas)} tracks) • {int(round(avg_bpm))} BPM • {ch_info['name']}",
            "prompt_hint": f"{ch_info['prompt']}, cohesive wide cinematic album era world averaging {int(round(avg_bpm))} BPM",
        }

    # ── 2. Procedural Studio Background Feed Renderer (Single vs. Album Mode) ──

    @staticmethod
    def _shift_rgb(rgb: Tuple[int, int, int], hue_shift: float = 0.0, sat_scale: float = 1.0) -> Tuple[int, int, int]:
        h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
        r, g, b = colorsys.hsv_to_rgb((h + hue_shift) % 1.0, max(0.0, min(1.0, s * sat_scale)), v)
        return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))

    @classmethod
    def render_music_background(
        cls,
        channel_key: str = "auto_music",
        size: Tuple[int, int] = (1024, 1024),
        release_mode: str = "single",
        seed: int = 0,
        audio_dna: Optional[Dict[str, object]] = None,
        overlay_mode: str = "auto",
    ) -> Image.Image:
        """
        Renders a richly lit studio background fed by the music's Audio DNA & release mode:
        - release_mode='single': Macro hero focus, punchy center bloom & crisp thumbnail contrast
        - release_mode='album': Wide cinematic world with panoramic horizon depth & atmospheric mist
        """
        w, h = int(size[0]), int(size[1])
        is_album = "album" in str(release_mode).lower()

        resolved_key = channel_key
        if resolved_key == "auto_music" or resolved_key not in BACKGROUND_FEED_CHANNELS:
            resolved_key = str((audio_dna or {}).get("mood_channel") or "neon_synthwave")
        ch = BACKGROUND_FEED_CHANNELS.get(resolved_key, BACKGROUND_FEED_CHANNELS["neon_synthwave"])

        rng = np.random.default_rng(int(seed) * 7919 + sum(ord(c) for c in resolved_key) + (17 if is_album else 3))
        energy = float((audio_dna or {}).get("energy", 0.55))
        bass = float((audio_dna or {}).get("bass_ratio", 0.35))
        hue_jitter = float(rng.uniform(-0.035, 0.035)) if seed > 0 else 0.0

        c_top = cls._shift_rgb(ch["bg_top"], hue_jitter * 0.5)
        c_bot = cls._shift_rgb(ch["bg_bottom"], hue_jitter)
        acc1 = cls._shift_rgb(ch["accent_1"], hue_jitter, 1.0 + (energy - 0.5) * 0.25)
        acc2 = cls._shift_rgb(ch["accent_2"], -hue_jitter * 0.7, 1.0 + (bass - 0.3) * 0.2)

        # Vectorized base atmospheric gradient + dual radial lighting fields
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        grad = (1.0 - yy) * np.array(c_top, dtype=np.float32) + yy * np.array(c_bot, dtype=np.float32)

        # Primary light source (centered hero for Single, panoramic golden-ratio horizon for Album)
        cx1 = float(rng.uniform(0.42, 0.58)) if not is_album else float(rng.uniform(0.28, 0.72))
        cy1 = float(rng.uniform(0.36, 0.52)) if not is_album else float(rng.uniform(0.54, 0.72))
        rad1 = (0.42 if not is_album else 0.62) + energy * 0.14
        dist1 = np.sqrt((xx - cx1) ** 2 + ((yy - cy1) * (1.0 if not is_album else 1.35)) ** 2)
        glow1 = np.exp(-((dist1 / max(0.15, rad1)) ** 2))[:, :, None]

        cx2 = float(rng.uniform(0.18, 0.82))
        cy2 = float(rng.uniform(0.15, 0.45)) if is_album else float(rng.uniform(0.60, 0.85))
        dist2 = np.sqrt((xx - cx2) ** 2 + (yy - cy2) ** 2)
        glow2 = np.exp(-((dist2 / (0.48 + bass * 0.25)) ** 2))[:, :, None]

        img_arr = grad + glow1 * (0.42 + energy * 0.28) * np.array(acc1, dtype=np.float32)
        img_arr += glow2 * (0.28 + bass * 0.22) * np.array(acc2, dtype=np.float32)

        # Soft atmospheric cloud/mist band across horizon for Album depth
        if is_album:
            horizon_y = float(rng.uniform(0.56, 0.68))
            h_band = np.exp(-(((yy - horizon_y) / 0.14) ** 2)) * (0.55 + 0.45 * np.sin(xx * math.pi * 2.0 + float(seed)))
            img_arr += h_band[:, :, None] * 0.26 * np.array(acc1, dtype=np.float32)

        base = Image.fromarray(np.clip(img_arr, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
        fx = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(fx, "RGBA")
        motif = str(ch.get("motif", "velvet_bokeh"))

        # Genre-specific studio light motifs
        if motif == "sunburst":
            sun_x, sun_y = int(w * cx1), int(h * (0.44 if not is_album else 0.56))
            for i in range(14):
                ang = (i / 14.0) * math.pi * 2.0 + float(seed) * 0.2
                x2 = sun_x + int(math.cos(ang) * max(w, h))
                y2 = sun_y + int(math.sin(ang) * max(w, h))
                d.line([(sun_x, sun_y), (x2, y2)], fill=(*acc1, 32), width=max(4, w // 32))
            r_sun = int(min(w, h) * (0.19 if not is_album else 0.14))
            d.ellipse((sun_x - r_sun, sun_y - r_sun, sun_x + r_sun, sun_y + r_sun), fill=(*acc1, 120))
        elif motif == "synth_grid":
            hy = int(h * (0.58 if is_album else 0.54))
            for k in range(1, 11):
                yk = hy + int((h - hy) * ((k / 10.0) ** 1.75))
                d.line([(0, yk), (w, yk)], fill=(*acc1, 72), width=max(1, h // 420))
            for k in range(-7, 8):
                d.line([(w // 2 + int(k * w * 0.03), hy), (w // 2 + int(k * w * 0.22), h)], fill=(*acc2, 62), width=max(1, w // 420))
        elif motif == "rain_bokeh":
            for _ in range(26):
                rx = int(rng.integers(0, w))
                ry = int(rng.integers(0, h))
                rl = int(rng.integers(max(12, h // 18), max(24, h // 8)))
                d.line([(rx, ry), (rx - rl // 4, ry + rl)], fill=(210, 235, 255, 34), width=max(1, w // 500))
        elif motif in ("chrome_beams", "laser_beams"):
            n_beams = 9 if motif == "laser_beams" else 6
            for i in range(n_beams):
                bx = int(w * (0.1 + 0.8 * (i / max(1, n_beams - 1))))
                col = acc1 if i % 2 == 0 else acc2
                spread = int(w * float(rng.uniform(0.12, 0.30)))
                d.polygon([(bx, 0), (bx + spread, h), (bx - spread // 2, h)], fill=(*col, 28 + int(energy * 22)))
        elif motif == "coastal_horizon":
            hy = int(h * 0.60)
            for k in range(18):
                yk = hy + int((h - hy) * (k / 18.0))
                rw = int(w * (0.14 + 0.35 * (k / 18.0)))
                d.line([(w // 2 - rw, yk), (w // 2 + rw, yk)], fill=(*acc1, max(16, 78 - k * 3)), width=max(2, h // 220))

        # Cinematic bokeh orbs across all channels (stronger warmth for film/velvet/rain)
        n_bokeh = 16 if is_album else 22
        for i in range(n_bokeh):
            bx = int(rng.integers(int(w * 0.05), int(w * 0.95)))
            by = int(rng.integers(int(h * 0.08), int(h * 0.92)))
            br = int(rng.integers(max(8, min(w, h) // 36), max(22, min(w, h) // 10)))
            col = acc1 if i % 2 == 0 else acc2
            alpha = int(rng.integers(24, 66))
            d.ellipse((bx - br, by - br, bx + br, by + br), fill=(*col, alpha))

        fx = fx.filter(ImageFilter.GaussianBlur(radius=max(6, min(w, h) // 55)))
        base = Image.alpha_composite(base, fx)

        # Audio-Reactive Visual Overlay Layer (Sound-Ring for Single / Horizon Wave for Album)
        ov_key = str(overlay_mode or "auto").lower()
        if "clean" not in ov_key and "none" not in ov_key:
            bars = list((audio_dna or {}).get("waveform_bars") or [])
            if not bars:
                # Subtle synthetic harmonic contour when no audio file is loaded yet
                t_pts = np.linspace(0.0, math.pi * 4.0, 96)
                bars = [float(0.32 + 0.25 * abs(math.sin(t + seed)) + 0.18 * abs(math.cos(t * 2.3))) for t in t_pts]

            want_ring = ("ring" in ov_key) or ("auto" in ov_key and not is_album)
            want_wave = ("wave" in ov_key) or ("auto" in ov_key and is_album)

            ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov, "RGBA")
            if want_ring:
                cx, cy = w // 2, int(h * 0.44)
                base_r = int(min(w, h) * 0.21)
                max_spike = int(min(w, h) * (0.075 + energy * 0.045))
                od.ellipse((cx - base_r, cy - base_r, cx + base_r, cy + base_r), outline=(*acc1, 90), width=max(2, w // 320))
                for idx, val in enumerate(bars):
                    ang = (idx / float(len(bars))) * math.pi * 2.0 - math.pi / 2.0
                    r0 = base_r + max(2, w // 300)
                    r1 = r0 + int(max_spike * float(val))
                    x0, y0 = cx + int(math.cos(ang) * r0), cy + int(math.sin(ang) * r0)
                    x1, y1 = cx + int(math.cos(ang) * r1), cy + int(math.sin(ang) * r1)
                    col = acc1 if idx % 2 == 0 else acc2
                    od.line([(x0, y0), (x1, y1)], fill=(*col, 145), width=max(2, w // 280))
            elif want_wave:
                hy = int(h * 0.52)
                margin = int(w * 0.08)
                span = w - 2 * margin
                max_amp = int(h * (0.09 + energy * 0.06))
                bar_w = max(2, span // max(1, len(bars) * 2))
                for idx, val in enumerate(bars):
                    x = margin + int(span * (idx / max(1, len(bars) - 1)))
                    amp = int(max_amp * float(val))
                    col = acc1 if idx % 3 != 0 else acc2
                    od.rounded_rectangle(
                        (x - bar_w // 2, hy - amp, x + bar_w // 2, hy + amp),
                        radius=max(1, bar_w // 2),
                        fill=(*col, 118),
                    )
            # Soft bloom behind crisp waveform
            ov_glow = ov.filter(ImageFilter.GaussianBlur(radius=max(4, min(w, h) // 90)))
            base = Image.alpha_composite(base, ov_glow)
            base = Image.alpha_composite(base, ov)

        # Single mode punchier contrast for small playlist thumbnails
        out = base.convert("RGB")
        if not is_album:
            out = ImageEnhance.Contrast(out).enhance(1.09)
            out = ImageEnhance.Color(out).enhance(1.06)
        return out

    @classmethod
    def generate_background_feed(
        cls,
        channel_key: str = "auto_music",
        release_mode: str = "single",
        audio_dna: Optional[Dict[str, object]] = None,
        base_seed: int = 0,
        overlay_mode: str = "auto",
        thumb_size: Tuple[int, int] = (200, 200),
    ) -> List[Dict[str, object]]:
        """Generates 4 clickable music-matched studio background cards for the Feed Gallery."""
        all_keys = [k for k in BACKGROUND_FEED_CHANNELS.keys() if k != "auto_music"]
        items: List[Dict[str, object]] = []
        if channel_key == "auto_music":
            best = str((audio_dna or {}).get("mood_channel") or "neon_synthwave")
            ordered = [best] + [k for k in all_keys if k != best]
            # Rotate secondary picks slightly on refresh
            rot = int(base_seed) % max(1, len(ordered) - 1)
            picks = [ordered[0]] + ordered[1 + rot :] + ordered[1 : 1 + rot]
            picks = picks[:4]
            for i, ck in enumerate(picks):
                sd = int(base_seed) * 5 + i
                img = cls.render_music_background(
                    channel_key=ck,
                    size=thumb_size,
                    release_mode=release_mode,
                    seed=sd,
                    audio_dna=audio_dna,
                    overlay_mode=overlay_mode,
                )
                items.append({
                    "channel_key": ck,
                    "seed": sd,
                    "label": str(BACKGROUND_FEED_CHANNELS[ck]["name"]),
                    "image": img,
                })
        else:
            ch_name = str(BACKGROUND_FEED_CHANNELS.get(channel_key, {}).get("name", channel_key))
            for i in range(4):
                sd = int(base_seed) * 4 + i
                img = cls.render_music_background(
                    channel_key=channel_key,
                    size=thumb_size,
                    release_mode=release_mode,
                    seed=sd,
                    audio_dna=audio_dna,
                    overlay_mode=overlay_mode,
                )
                items.append({
                    "channel_key": channel_key,
                    "seed": sd,
                    "label": f"{ch_name.split(' ', 1)[-1]} #{sd + 1}",
                    "image": img,
                })
        return items

    # ── 3. Spotify / Social 3x3 Single + Album Discography Feed Grid Preview ──

    @classmethod
    def render_discography_feed_preview(
        cls,
        master_cfg: Dict,
        base_image: Optional[Image.Image] = None,
        tracks: Optional[List[Dict]] = None,
        tile_size: int = 240,
    ) -> Image.Image:
        """
        Renders a 3x3 Artist Discography Feed Preview showing the Master Album Cover
        alongside up to 8 linked Era Single Covers (zoomed focal crops + hue-shifted accents).
        """
        gap = 12
        pad = 20
        header_h = 56
        cols, rows = 3, 3
        total_w = pad * 2 + cols * tile_size + (cols - 1) * gap
        total_h = header_h + pad * 2 + rows * tile_size + (rows - 1) * gap
        sheet = Image.new("RGB", (total_w, total_h), (12, 16, 26))
        draw = ImageDraw.Draw(sheet)

        album_title = str(master_cfg.get("title") or "Album").strip()
        artist = str(master_cfg.get("artist") or "SMG Studio").strip()
        f_hdr = CoverArtGenerator.get_font(20, bold=True, sample_text=album_title)
        draw.text((pad, header_h // 2), f"📱 Artist Profile Feed Preview — {album_title} ({artist})", font=f_hdr, fill=(241, 245, 249), anchor="lm")

        # Prepare tile configs: Slot 0 = Master Album, Slots 1..8 = Linked Single Chapters
        track_titles = [str(t.get("title") or "").strip() for t in (tracks or []) if str(t.get("title") or "").strip()]
        while len(track_titles) < 8:
            track_titles.append(f"Single {len(track_titles) + 1}")

        pan_offsets = [
            (0.0, 0.0), (-0.22, -0.18), (0.22, -0.16),
            (-0.20, 0.16), (0.20, 0.18), (0.0, -0.22),
            (-0.24, 0.0), (0.24, 0.0), (0.0, 0.22),
        ]
        acc_hex = str(master_cfg.get("artist_color") or "#38BDF8")
        acc_rgb = CoverArtGenerator._parse_hex_rgb(acc_hex, (56, 189, 248))

        for slot in range(9):
            c_cfg = dict(master_cfg)
            c_cfg["aspect_ratio"] = "1:1"
            c_cfg["show_guides"] = False
            if slot > 0:
                c_cfg["title"] = track_titles[slot - 1]
                c_cfg["zoom"] = min(2.4, float(master_cfg.get("zoom", 1.0)) + 0.26)
                c_cfg["pan_x"], c_cfg["pan_y"] = pan_offsets[slot]
                shifted = cls._shift_rgb(acc_rgb, hue_shift=slot * 0.07)
                c_cfg["artist_color"] = f"#{shifted[0]:02X}{shifted[1]:02X}{shifted[2]:02X}"

            tile, _ = CoverArtGenerator.compose_designed_cover(c_cfg, base_image=base_image, preview_size=(tile_size, tile_size))
            r, c = divmod(slot, cols)
            x = pad + c * (tile_size + gap)
            y = header_h + pad + r * (tile_size + gap)
            sheet.paste(tile, (x, y))

            # Subtle badge tagging "ALBUM" vs "SINGLE 01..08"
            tag = "ALBUM" if slot == 0 else f"SINGLE {slot:02d}"
            badge_col = (124, 58, 237) if slot == 0 else (15, 23, 42)
            draw.rounded_rectangle((x + 8, y + 8, x + 84, y + 28), radius=4, fill=badge_col)
            f_tag = CoverArtGenerator.get_font(11, bold=True)
            draw.text((x + 46, y + 18), tag, font=f_tag, fill=(255, 255, 255), anchor="mm")

        return sheet

    # ── 4. 8-Second Looping 9:16 Spotify Canvas MP4 Export ──

    @classmethod
    def export_spotify_canvas_mp4(
        cls,
        front_cover: Image.Image,
        out_path: str | Path,
        audio_path: str = "",
        audio_dna: Optional[Dict[str, object]] = None,
        duration_sec: float = 8.0,
        fps: int = 24,
        size: Tuple[int, int] = (1080, 1920),
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> str:
        """
        Exports a seamless 8-second 9:16 looping Spotify Canvas MP4 (H.264 yuv420p)
        driven by gentle sinusoidal Ken Burns motion + music-synced bass pulse + bokeh particles.
        """
        ffmpeg_exe = MusicVideoVisualizerEngine.find_ffmpeg()
        if not ffmpeg_exe:
            raise RuntimeError("FFmpeg binary not found. Install imageio-ffmpeg or add ffmpeg to PATH.")

        out_p = Path(out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        w, h = int(size[0]), int(size[1])
        fps = max(12, min(30, int(fps)))
        total_frames = max(24, int(round(duration_sec * fps)))

        def _prog(p: int, msg: str):
            if callable(progress_callback):
                progress_callback(p, msg)

        _prog(5, "🎬 Preparing seamless Spotify Canvas canvas source...")

        # Per-frame music energy envelope (audio-reactive if audio_path supplied, else BPM-synced)
        bpm = float((audio_dna or {}).get("bpm", 112.0))
        pulses = np.zeros(total_frames, dtype=np.float32)
        if audio_path and Path(audio_path).exists():
            try:
                mono, sr = cls._load_mono_audio(audio_path, target_sr=8000, max_sec=duration_sec)
                seg_n = max(1, len(mono) // total_frames)
                for f_i in range(total_frames):
                    seg = mono[f_i * seg_n : min(len(mono), (f_i + 1) * seg_n)]
                    pulses[f_i] = float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0
                pmax = float(np.max(pulses)) + 1e-6
                pulses = np.clip(pulses / pmax, 0.0, 1.0)
                # Smooth envelope for cinematic breathing
                if total_frames >= 5:
                    k = np.array([0.15, 0.2, 0.3, 0.2, 0.15], dtype=np.float32)
                    pulses = np.convolve(np.pad(pulses, 2, mode="wrap"), k, mode="valid")[:total_frames]
            except Exception:
                pass
        if float(np.max(pulses)) < 1e-4:
            beats_per_loop = max(4.0, round((bpm / 60.0) * duration_sec))
            t_norm = np.linspace(0.0, 1.0, total_frames, endpoint=False, dtype=np.float32)
            pulses = 0.5 + 0.5 * np.sin(2.0 * math.pi * beats_per_loop * t_norm)

        # Pre-scale oversized source for smooth zoom & pan
        src = CoverArtGenerator._crop_zoom_pan(front_cover.convert("RGB"), int(w * 1.18), int(h * 1.18), zoom=1.02)
        src_w, src_h = src.size
        rng = np.random.default_rng(42)
        particles = [
            (float(rng.uniform(0.05, 0.95)), float(rng.uniform(0.05, 0.95)), int(rng.integers(max(4, w // 120), max(10, w // 45))), float(rng.uniform(0.6, 1.4)))
            for _ in range(18)
        ]

        cmd = [
            ffmpeg_exe,
            "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}",
            "-r", str(fps),
            "-i", "-",
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(out_p),
        ]

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            **hidden_subprocess_kwargs(),
        )
        try:
            assert proc.stdin is not None
            for fi in range(total_frames):
                phase = (fi / float(total_frames)) * 2.0 * math.pi  # Seamless loop 0..2pi
                pulse = float(pulses[fi])
                # Seamless Ken Burns breathing zoom + gentle figure-8 drift
                zoom = 1.04 + 0.045 * (0.5 - 0.5 * math.cos(phase)) + 0.018 * pulse
                cw = max(16, int(round(src_w / zoom)))
                ch = max(16, int(round(src_h / zoom)))
                # Maintain target aspect ratio
                if cw / float(ch) > w / float(h):
                    cw = int(round(ch * (w / float(h))))
                else:
                    ch = int(round(cw * (h / float(w))))
                max_dx = max(0, (src_w - cw) // 2)
                max_dy = max(0, (src_h - ch) // 2)
                cx = src_w // 2 + int(math.sin(phase) * max_dx * 0.65)
                cy = src_h // 2 + int(math.sin(phase * 2.0) * max_dy * 0.45)
                x0 = max(0, min(src_w - cw, cx - cw // 2))
                y0 = max(0, min(src_h - ch, cy - ch // 2))

                frame = src.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.Resampling.BILINEAR)
                if pulse > 0.05:
                    frame = ImageEnhance.Brightness(frame).enhance(1.0 + 0.08 * pulse)

                # Floating seamless bokeh dust particles
                overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                od = ImageDraw.Draw(overlay, "RGBA")
                for px, py, pr, spd in particles:
                    fx_p = (px + 0.04 * math.sin(phase * spd + py * 6.0)) % 1.0
                    fy_p = (py - (fi / float(total_frames)) * (0.18 if spd > 1.0 else 0.12)) % 1.0
                    ix, iy = int(fx_p * w), int(fy_p * h)
                    alpha = int(32 + 48 * pulse)
                    od.ellipse((ix - pr, iy - pr, ix + pr, iy + pr), fill=(255, 250, 238, alpha))
                frame = Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")
                proc.stdin.write(frame.tobytes())

                if fi % max(1, total_frames // 10) == 0:
                    pct = 10 + int(85.0 * fi / float(total_frames))
                    _prog(pct, f"🎬 Encoding Spotify Canvas frame {fi + 1}/{total_frames}...")

            proc.stdin.close()
            stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            rc = proc.wait(timeout=120)
            if rc != 0:
                raise RuntimeError(f"FFmpeg Spotify Canvas failed (code {rc}): {stderr_out[-400:]}")
        finally:
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass

        _prog(100, f"✅ Exported 8s Spotify Canvas MP4 → {out_p.name}")
        return str(out_p)
