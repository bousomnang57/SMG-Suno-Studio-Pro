"""
SMG Suno Studio Pro — Deep Studio Feature Suite:
1. StemProMixerEngine: Interactive 4-Stem Pro Mixer (Vocals / Drums / Bass / Other) with
   real constant-power panning, Mute/Solo, vocal pocket glue, and 24-bit WAV stem/acapella/karaoke bundle export.
2. CommercialReferenceLibrary: Built-in Commercial Genre Reference Mastering Curves + 7-band EQ,
   tilt & stereo-width transfer matching.
3. AlbumCohesionEngine: Multi-track EP/Album cohesion analyzer (LUFS spread, tonal brightness drift,
   bass balance, dynamic range, and per-track loudness/tilt alignment).
4. ReleaseVideoPackEngine: 1-Click Release Video Pack exporter generating both a 16:9 YouTube Official
   Lyric Video and a 9:16 30s TikTok/Reels/Shorts Chorus Hook MP4 directly from Mode 7 staged assets.
"""

from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from scipy.signal import butter, sosfiltfilt

from app.audio_mastering_engine import AudioMasteringEngine


# ── 1. Interactive 4-Stem Pro Mixer Engine ──

STEM_NAMES: Tuple[str, ...] = ("vocals", "drums", "bass", "other")


class StemProMixerEngine:
    """Separates, caches, balances, and exports 4-stem 24-bit mixes (Vocals, Drums, Bass, Other)."""

    _cache: Dict[str, Tuple[float, int, Dict[str, np.ndarray]]] = {}

    @classmethod
    def separate_to_memory(cls, audio_path: str | Path, use_cache: bool = True) -> Tuple[Dict[str, np.ndarray], int]:
        p = Path(audio_path)
        if not p.exists():
            raise FileNotFoundError(f"Audio file not found: {p}")
        key = str(p.resolve())
        mtime = float(p.stat().st_mtime)
        if use_cache and key in cls._cache:
            c_mtime, c_sr, c_stems = cls._cache[key]
            if abs(c_mtime - mtime) < 1e-3:
                return c_stems, c_sr

        data, sr = AudioMasteringEngine.load_audio(p)
        if len(data) < 2048:
            raise ValueError("Audio clip too short for 4-stem separation.")
        stems_raw = AudioMasteringEngine.extract_vocal_and_backing_buffers(data, sr)
        stems: Dict[str, np.ndarray] = {}
        for name in STEM_NAMES:
            arr = np.asarray(stems_raw[name], dtype=np.float32)
            if arr.ndim == 1:
                arr = np.column_stack([arr, arr])
            elif arr.shape[1] > 2:
                arr = arr[:, :2]
            stems[name] = arr

        # Keep cache bounded to 3 most-recent tracks to stay light on RAM
        if len(cls._cache) >= 3:
            oldest_k = next(iter(cls._cache.keys()))
            cls._cache.pop(oldest_k, None)
        cls._cache[key] = (mtime, int(sr), stems)
        return stems, int(sr)

    @staticmethod
    def _apply_constant_power_pan(stereo: np.ndarray, pan_pct: float) -> np.ndarray:
        """Pan in [-100.0 (L), +100.0 (R)] preserving center loudness."""
        pan = max(-1.0, min(1.0, float(pan_pct) / 100.0))
        if abs(pan) < 0.01:
            return stereo
        # Angle in [0, pi/2], centered at pi/4 where cos=sin=0.7071 -> scale by sqrt(2) for unity center
        angle = (pan + 1.0) * (math.pi / 4.0)
        g_l = math.cos(angle) * math.sqrt(2.0)
        g_r = math.sin(angle) * math.sqrt(2.0)
        out = stereo.copy()
        out[:, 0] *= float(g_l)
        out[:, 1] *= float(g_r)
        return out

    @classmethod
    def render_stem_mix(
        cls,
        stems: Dict[str, np.ndarray],
        sr: int,
        gains_db: Optional[Dict[str, float]] = None,
        pans_pct: Optional[Dict[str, float]] = None,
        mutes: Optional[Dict[str, bool]] = None,
        solos: Optional[Dict[str, bool]] = None,
        vocal_pocket_glue_pct: float = 0.0,
    ) -> np.ndarray:
        gains = {k: float((gains_db or {}).get(k, 0.0)) for k in STEM_NAMES}
        pans = {k: float((pans_pct or {}).get(k, 0.0)) for k in STEM_NAMES}
        mute_map = {k: bool((mutes or {}).get(k, False)) for k in STEM_NAMES}
        solo_map = {k: bool((solos or {}).get(k, False)) for k in STEM_NAMES}
        any_solo = any(solo_map.values())

        ref_arr = stems["vocals"]
        n_samples = ref_arr.shape[0]
        backing_sum = np.zeros((n_samples, 2), dtype=np.float32)
        vocal_bus = np.zeros((n_samples, 2), dtype=np.float32)

        for name in STEM_NAMES:
            if any_solo:
                active = solo_map[name]
            else:
                active = not mute_map[name]
            if not active:
                continue
            g_db = max(-36.0, min(12.0, gains[name]))
            g_lin = 0.0 if g_db <= -35.5 else float(10.0 ** (g_db / 20.0))
            buf = stems[name] * g_lin
            buf = cls._apply_constant_power_pan(buf, pans[name])
            if name == "vocals":
                vocal_bus += buf
            else:
                backing_sum += buf

        # Optional Mid-Channel Vocal Pocket Glue (carves 650-3400Hz in backing when vocals sing)
        glue = max(0.0, min(1.0, float(vocal_pocket_glue_pct) / 100.0))
        if glue > 0.01 and float(np.max(np.abs(vocal_bus))) > 1e-4 and float(np.max(np.abs(backing_sum))) > 1e-4:
            try:
                v_env = np.abs(0.5 * (vocal_bus[:, 0] + vocal_bus[:, 1]))
                win = max(64, int(sr * 0.03))
                kernel = np.ones(win, dtype=np.float32) / float(win)
                v_smooth = np.convolve(v_env, kernel, mode="same")
                v_gate = np.clip((v_smooth - 0.015) / 0.14, 0.0, 1.0).astype(np.float32)
                nyq = max(1000.0, sr * 0.5)
                sos_pk = butter(2, [650.0 / nyq, min(3400.0 / nyq, 0.92)], btype="band", output="sos")
                b_mid = 0.5 * (backing_sum[:, 0] + backing_sum[:, 1])
                b_side = 0.5 * (backing_sum[:, 0] - backing_sum[:, 1])
                pk_band = sosfiltfilt(sos_pk, b_mid).astype(np.float32)
                b_mid_carved = b_mid - pk_band * (0.26 * glue * v_gate)
                backing_sum[:, 0] = b_mid_carved + b_side
                backing_sum[:, 1] = b_mid_carved - b_side
            except Exception:
                pass

        mix = (backing_sum + vocal_bus).astype(np.float32)
        peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
        if peak > 0.891:  # -1.0 dBFS safety headroom guard
            mix = (mix * (0.891 / peak)).astype(np.float32)
        return mix

    @classmethod
    def bounce_stem_mix_wav(
        cls,
        audio_path: str | Path,
        output_path: str | Path,
        gains_db: Optional[Dict[str, float]] = None,
        pans_pct: Optional[Dict[str, float]] = None,
        mutes: Optional[Dict[str, bool]] = None,
        solos: Optional[Dict[str, bool]] = None,
        vocal_pocket_glue_pct: float = 35.0,
    ) -> Dict[str, object]:
        stems, sr = cls.separate_to_memory(audio_path, use_cache=True)
        mix = cls.render_stem_mix(
            stems, sr,
            gains_db=gains_db, pans_pct=pans_pct, mutes=mutes, solos=solos,
            vocal_pocket_glue_pct=vocal_pocket_glue_pct,
        )
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        AudioMasteringEngine.export_master_wav(mix, sr, out_p, bit_depth="24-bit")
        lufs = AudioMasteringEngine.measure_lufs(mix, sr)
        tp = AudioMasteringEngine.measure_true_peak(mix)
        return {
            "output_path": str(out_p),
            "sample_rate": sr,
            "lufs": round(float(lufs), 2),
            "true_peak": round(float(tp), 2),
        }

    @classmethod
    def export_stem_bundle(
        cls,
        audio_path: str | Path,
        output_dir: str | Path,
        gains_db: Optional[Dict[str, float]] = None,
        pans_pct: Optional[Dict[str, float]] = None,
        mutes: Optional[Dict[str, bool]] = None,
        solos: Optional[Dict[str, bool]] = None,
        vocal_pocket_glue_pct: float = 35.0,
    ) -> Dict[str, str]:
        stems, sr = cls.separate_to_memory(audio_path, use_cache=True)
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        base = "".join(c if (c.isalnum() or c in " _-") else "_" for c in Path(audio_path).stem).strip() or "Track"

        balanced = cls.render_stem_mix(
            stems, sr,
            gains_db=gains_db, pans_pct=pans_pct, mutes=mutes, solos=solos,
            vocal_pocket_glue_pct=vocal_pocket_glue_pct,
        )
        karaoke = cls.render_stem_mix(
            stems, sr,
            gains_db=gains_db, pans_pct=pans_pct,
            mutes={**(mutes or {}), "vocals": True}, solos=None,
            vocal_pocket_glue_pct=0.0,
        )

        file_map = {
            "balanced_mix": (out_dir / f"{base}_00_Balanced_Stem_Mix_24bit.wav", balanced),
            "acapella": (out_dir / f"{base}_01_Vocals_Acapella_24bit.wav", stems["vocals"]),
            "drums": (out_dir / f"{base}_02_Drums_24bit.wav", stems["drums"]),
            "bass": (out_dir / f"{base}_03_Bass_24bit.wav", stems["bass"]),
            "other": (out_dir / f"{base}_04_Other_24bit.wav", stems["other"]),
            "karaoke_instrumental": (out_dir / f"{base}_05_Karaoke_Instrumental_24bit.wav", karaoke),
        }
        paths: Dict[str, str] = {"output_dir": str(out_dir), "sample_rate": str(sr)}
        for k, (fp, buf) in file_map.items():
            AudioMasteringEngine.export_master_wav(buf, sr, fp, bit_depth="24-bit")
            paths[k] = str(fp)
        return paths


# ── 2. Commercial Genre Reference Mastering Library ──

# Calibrated relative band energy offsets (dB relative to track mean) across
# FL Parametric EQ 2 centers: [30, 90, 250, 480, 1800, 4500, 12000] Hz
COMMERCIAL_REFERENCE_TARGETS: Dict[str, Dict[str, object]] = {
    "Spotify Modern Pop (Crisp & Wide)": {
        "band_target_rel_db": [3.5, 5.5, 1.5, -0.5, -1.5, -3.5, -5.0],
        "target_lufs": -14.0,
        "stereo_width": 122,
        "tilt_db": 0.4,
        "desc": "Tight punchy low-end, scooped low-mid mud, clear vocal presence, glossy 12kHz air.",
    },
    "Khmer Romantic Ballad (Silky Mid & Warm Bass)": {
        "band_target_rel_db": [1.5, 4.5, 2.0, 0.5, 0.0, -4.0, -4.5],
        "target_lufs": -14.0,
        "stereo_width": 114,
        "tilt_db": -0.2,
        "desc": "Warm acoustic cello/guitar foundation, silky emotional vocal core, zero harsh 4.5kHz edge.",
    },
    "Warm R&B / Neo-Soul (Velvet Chest & Sub)": {
        "band_target_rel_db": [5.5, 6.0, 1.8, -0.8, -1.8, -4.8, -5.8],
        "target_lufs": -14.0,
        "stereo_width": 118,
        "tilt_db": -0.4,
        "desc": "Deep round sub-bass, smooth analog chest warmth, relaxed non-fatiguing top-end.",
    },
    "EDM / Festival Club (Tight Sub & Bright Air)": {
        "band_target_rel_db": [6.0, 6.5, 0.0, -1.8, -1.2, -2.5, -3.8],
        "target_lufs": -11.5,
        "stereo_width": 128,
        "tilt_db": 0.6,
        "desc": "Massive controlled 30-90Hz weight, clean mid pocket, sparkling supersaw & hi-hat sheen.",
    },
    "Indie / Acoustic Vinyl (Natural Organic)": {
        "band_target_rel_db": [0.5, 3.5, 2.5, 1.0, -0.5, -4.2, -6.0],
        "target_lufs": -15.0,
        "stereo_width": 110,
        "tilt_db": -0.3,
        "desc": "Natural dynamic breathing room, woody acoustic body, warm vintage tape roll-off.",
    },
    "Hip-Hop / Modern Trap (Deep 808 & Dry Vocal)": {
        "band_target_rel_db": [7.0, 6.0, 0.5, -1.5, -1.0, -3.5, -4.8],
        "target_lufs": -13.5,
        "stereo_width": 115,
        "tilt_db": 0.2,
        "desc": "Heavy 30-90Hz 808 extension, tight 250-480Hz clarity, upfront dry rap vocal focus.",
    },
}


class CommercialReferenceLibrary:
    """Matches any track's 7-band EQ, tilt & stereo width to a built-in commercial studio target."""

    EQ_CENTERS_HZ: Tuple[float, ...] = (30.0, 90.0, 250.0, 480.0, 1800.0, 4500.0, 12000.0)

    @classmethod
    def match_track_to_target(cls, audio_path: str | Path, target_name: str) -> Dict[str, object]:
        key = target_name if target_name in COMMERCIAL_REFERENCE_TARGETS else next(iter(COMMERCIAL_REFERENCE_TARGETS))
        spec = COMMERCIAL_REFERENCE_TARGETS[key]
        sig, sr = AudioMasteringEngine.load_audio(audio_path)
        mono = np.mean(sig, axis=1) if sig.ndim == 2 else sig
        n_win = min(len(mono), int(sr * 24))
        fft_mag = np.abs(np.fft.rfft(mono[:n_win]))
        freqs = np.fft.rfftfreq(n_win, 1.0 / sr)

        src_db: List[float] = []
        for cf in cls.EQ_CENTERS_HZ:
            mask = (freqs >= cf * 0.72) & (freqs <= cf * 1.32)
            val = float(np.mean(fft_mag[mask])) if np.count_nonzero(mask) > 0 else 1e-6
            src_db.append(20.0 * math.log10(max(1e-7, val)))

        src_mean = sum(src_db) / len(src_db)
        src_rel = [v - src_mean for v in src_db]
        tgt_rel = list(spec["band_target_rel_db"])

        matched_gains = [
            int(round(max(-6.0, min(6.0, (t_v - s_v) * 0.42))))
            for s_v, t_v in zip(src_rel, tgt_rel)
        ]
        cur_lufs = AudioMasteringEngine.measure_lufs(sig, sr)
        return {
            "target_name": key,
            "description": str(spec["desc"]),
            "eq_gains": matched_gains,
            "stereo_width": int(spec["stereo_width"]),
            "tilt_db": float(spec["tilt_db"]),
            "target_lufs": float(spec["target_lufs"]),
            "source_lufs": round(float(cur_lufs), 2),
            "source_band_rel_db": [round(x, 1) for x in src_rel],
            "target_band_rel_db": tgt_rel,
            "summary": (
                f"Matched '{key}' -> EQ {matched_gains} dB | Width {spec['stereo_width']}% "
                f"| Tilt {spec['tilt_db']:+.1f} dB | Target {spec['target_lufs']:.1f} LUFS"
            ),
        }


# ── 3. Album Cohesion & Track-Transition Engine ──

class AlbumCohesionEngine:
    """Analyzes multi-track EP/Album queues for loudness, tonal brightness & bass balance consistency."""

    @staticmethod
    def _scan_one_track(item: Tuple[int, str, str]) -> Dict[str, object]:
        idx, title, path_str = item
        sig, sr = AudioMasteringEngine.load_audio(path_str)
        lufs = float(AudioMasteringEngine.measure_lufs(sig, sr))
        tp = float(AudioMasteringEngine.measure_true_peak(sig))
        dr = float(AudioMasteringEngine.measure_dynamic_range(sig))
        head_s, tail_s = AudioMasteringEngine.detect_silence(sig, sr)

        mono = np.mean(sig, axis=1) if sig.ndim == 2 else sig
        n_win = min(len(mono), int(sr * 20))
        mag = np.abs(np.fft.rfft(mono[:n_win])) + 1e-9
        freqs = np.fft.rfftfreq(n_win, 1.0 / sr)
        centroid_hz = float(np.sum(freqs * mag) / np.sum(mag))
        low_mask = (freqs >= 30.0) & (freqs < 200.0)
        full_mask = (freqs >= 30.0) & (freqs < 16000.0)
        bass_ratio = float(np.sum(mag[low_mask]) / max(1e-9, np.sum(mag[full_mask])))

        return {
            "index": idx,
            "title": title,
            "path": path_str,
            "lufs": round(lufs, 2),
            "true_peak": round(tp, 2),
            "dr_db": round(dr, 1),
            "centroid_hz": round(centroid_hz, 1),
            "bass_ratio": round(bass_ratio, 4),
            "head_silence": round(float(head_s), 2),
            "tail_silence": round(float(tail_s), 2),
        }

    @classmethod
    def analyze_album_cohesion(
        cls,
        tracks: List[Dict[str, object]],
        album_target_lufs: float = -14.0,
    ) -> Dict[str, object]:
        valid_items: List[Tuple[int, str, str]] = []
        for idx, tr in enumerate(tracks):
            p = str(tr.get("master_path") or tr.get("path") or "").strip()
            if p and Path(p).exists():
                valid_items.append((idx, str(tr.get("title") or Path(p).stem), p))

        if not valid_items:
            return {
                "track_count": 0,
                "cohesion_score": 0,
                "album_target_lufs": album_target_lufs,
                "lufs_spread": 0.0,
                "centroid_spread_hz": 0.0,
                "tracks": [],
                "summary": "No valid audio tracks in queue to analyze for Album Cohesion.",
            }

        if len(valid_items) >= 2:
            workers = max(2, min(4, len(valid_items), os.cpu_count() or 2))
            with ThreadPoolExecutor(max_workers=workers) as ex:
                scanned = list(ex.map(cls._scan_one_track, valid_items))
        else:
            scanned = [cls._scan_one_track(valid_items[0])]

        lufs_vals = [float(x["lufs"]) for x in scanned]
        cent_vals = [float(x["centroid_hz"]) for x in scanned]
        bass_vals = [float(x["bass_ratio"]) for x in scanned]

        med_lufs = float(np.median(lufs_vals))
        med_cent = float(np.median(cent_vals))
        med_bass = float(np.median(bass_vals))

        lufs_spread = round(max(lufs_vals) - min(lufs_vals), 2)
        cent_spread = round(max(cent_vals) - min(cent_vals), 1)
        bass_spread = round((max(bass_vals) - min(bass_vals)) * 100.0, 2)

        # Compute per-track gentle cohesion alignment targets
        for row in scanned:
            # Keep every track within +/-0.3 LUFS of album_target_lufs
            row["recommended_target_lufs"] = round(float(album_target_lufs), 1)
            row["lufs_delta_db"] = round(float(album_target_lufs) - float(row["lufs"]), 2)
            # Gentle tonal tilt correction (-1.5..+1.5 dB) toward album median spectral centroid
            cent_ratio = (med_cent - float(row["centroid_hz"])) / max(400.0, med_cent)
            row["recommended_tilt_db"] = round(max(-1.5, min(1.5, cent_ratio * 2.2)), 2)
            # Track transition gap recommendation (ballads/high DR -> 1.8s, upbeat -> 0.8s)
            row["recommended_gap_sec"] = 1.8 if float(row["dr_db"]) >= 9.5 else 0.9

        pen_lufs = min(35.0, max(0.0, (lufs_spread - 0.6) * 8.0))
        pen_cent = min(30.0, max(0.0, (cent_spread - 450.0) / 45.0))
        pen_bass = min(20.0, max(0.0, (bass_spread - 4.0) * 1.5))
        score = int(round(max(25.0, min(100.0, 100.0 - pen_lufs - pen_cent - pen_bass))))

        grade = "MASTER ALBUM COHESION" if score >= 88 else ("GOOD COHESION" if score >= 74 else "NEEDS ALBUM ALIGNMENT")
        summary_lines = [
            f"💿 Album Cohesion Score: {score}/100 ({grade}) across {len(scanned)} track(s)",
            f"   • Loudness Spread: {lufs_spread:.2f} LUFS (Median {med_lufs:.1f} → Album Target {album_target_lufs:.1f} LUFS)",
            f"   • Brightness Drift: {cent_spread:.0f} Hz (Median Centroid {med_cent:.0f} Hz) | Bass Variance: {bass_spread:.1f}%",
        ]
        for row in scanned:
            summary_lines.append(
                f"   • #{row['index']+1:02d} {row['title']}: {row['lufs']:.1f} LUFS (Δ{row['lufs_delta_db']:+.1f} dB) "
                f"| Tilt {row['recommended_tilt_db']:+.1f} dB | Gap {row['recommended_gap_sec']:.1f}s"
            )

        return {
            "track_count": len(scanned),
            "cohesion_score": score,
            "grade": grade,
            "album_target_lufs": float(album_target_lufs),
            "median_lufs": round(med_lufs, 2),
            "median_centroid_hz": round(med_cent, 1),
            "median_bass_ratio": round(med_bass, 4),
            "lufs_spread": lufs_spread,
            "centroid_spread_hz": cent_spread,
            "tracks": scanned,
            "summary": "\n".join(summary_lines),
        }


# ── 4. 1-Click Release Video Pack (YouTube 16:9 + TikTok/Shorts 9:16) ──

class ReleaseVideoPackEngine:
    """Exports both a 16:9 YouTube Official Lyric Video and a 9:16 30s Hook Shorts/Reels MP4."""

    @staticmethod
    def build_release_video_pack(
        audio_path: str | Path,
        output_dir: str | Path,
        title: str = "Untitled Track",
        artist: str = "SMG Studio",
        cover_path: str | Path = "",
        lyrics_text: str = "",
        theme_name: str = "Neon Cyan Glow",
        make_youtube_16_9: bool = True,
        make_shorts_9_16: bool = True,
        max_duration_sec: float = 0.0,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, object]:
        from app.video_visualizer_engine import MusicVideoVisualizerEngine

        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Release_Track"

        result: Dict[str, object] = {
            "output_dir": str(out_dir),
            "youtube_mp4": "",
            "shorts_mp4": "",
        }
        total_jobs = int(bool(make_youtube_16_9)) + int(bool(make_shorts_9_16))
        done_jobs = 0

        if make_youtube_16_9:
            yt_mp4 = out_dir / f"{safe}_YouTube_Official_Lyric_16x9.mp4"
            if progress_callback:
                progress_callback(10, "Rendering 16:9 YouTube Official Lyric Video...")
            yt_res = MusicVideoVisualizerEngine.render_music_video(
                audio_path=audio_path,
                output_mp4_path=yt_mp4,
                title=title,
                artist=artist,
                cover_path=cover_path,
                lyrics_text=lyrics_text,
                format_preset="YouTube HD Official Audio / Lyric Video (16:9 • 1280x720)",
                theme_name=theme_name,
                show_captions=True,
                max_duration_sec=max_duration_sec,
            )
            result["youtube_mp4"] = str(yt_res.get("output_path") or yt_mp4)
            done_jobs += 1
            if progress_callback:
                progress_callback(int(100 * done_jobs / max(1, total_jobs)), "16:9 YouTube Official Video ready!")

        if make_shorts_9_16:
            sh_mp4 = out_dir / f"{safe}_Shorts_TikTok_Reels_9x16.mp4"
            if progress_callback:
                progress_callback(55 if make_youtube_16_9 else 15, "Rendering 9:16 TikTok / Reels / Shorts Chorus Hook...")
            sh_res = MusicVideoVisualizerEngine.render_music_video(
                audio_path=audio_path,
                output_mp4_path=sh_mp4,
                title=title,
                artist=artist,
                cover_path=cover_path,
                lyrics_text=lyrics_text,
                format_preset="TikTok / Reels / Shorts 30s Chorus Hook (9:16 • 1080x1920)",
                theme_name=theme_name,
                show_captions=True,
                max_duration_sec=max_duration_sec,
            )
            result["shorts_mp4"] = str(sh_res.get("output_path") or sh_mp4)
            done_jobs += 1
            if progress_callback:
                progress_callback(100, "Release Video Pack complete!")

        return result
