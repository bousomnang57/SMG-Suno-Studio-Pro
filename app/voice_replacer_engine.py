"""
SMG Suno Studio Pro — 1-Click New Voice Replacer Engine (v2.8.0)
Replaces Suno's vocal stem with a brand-new, human-sounding voice identity:
  1. Vocal / Instrumental Stem Separation (Demucs if installed, else STFT Center-Harmonic HPSS)
  2. New Voice Conversion (3 backends + custom take):
     - Built-In Offline Cepstral Vocal-Tract Formant & Pitch Resynthesizer + Organic Throat Physics
     - Local RVC v2 / Applio CLI Bridge (.pth model)
     - Cloud ElevenLabs Speech-to-Speech API (optional API key)
     - Custom Recorded / External Vocal Stem (.wav/.mp3)
  3. Backing De-Fingerprint & Studio Room Glue Re-Mix (24-bit WAV, clean RIFF chunks)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

import numpy as np
import soundfile as sf
from app.config import hidden_subprocess_kwargs
from scipy.ndimage import gaussian_filter, gaussian_filter1d, uniform_filter1d
from scipy.signal import butter, sosfiltfilt, stft, istft

from app.audio_mastering_engine import (
    AudioBiquadFilter,
    AudioMasteringEngine,
    MIC_VOICE_PROFILES,
    VOICE_BYPASS_PROFILES,
)


NEW_VOICE_PROFILES: Dict[str, Dict[str, object]] = {
    "✨ Silky Velvet Pop Male (LA-2A Smooth)": {
        "formant_pct": -4,
        "pitch_semitones": 0,
        "breath_fry": 24,
        "jitter_shimmer": 22,
        "double_track": 18,
        "human_depth": 52,
        "smoothness": 88,
        "voice_blend": 86,
        "voice_character": "Organic Booth Realism (Universal)",
        "mic_profile": "Neumann U47 (Warm Chest)",
        "grit": 0.06,
        "air_db": 1.6,
        "chest_db": 1.4,
    },
    "✨ Smooth Studio R&B / Ballad Female (Neumann Silk)": {
        "formant_pct": 5,
        "pitch_semitones": 0,
        "breath_fry": 26,
        "jitter_shimmer": 20,
        "double_track": 20,
        "human_depth": 50,
        "smoothness": 92,
        "voice_blend": 86,
        "voice_character": "Intimate Breathy / Whisper",
        "mic_profile": "Neumann U87 (Balanced Radio)",
        "grit": 0.05,
        "air_db": 2.0,
        "chest_db": 0.8,
    },
    "✨ Warm Acoustic Khmer Velvet (Natural Smooth)": {
        "formant_pct": 2,
        "pitch_semitones": 0,
        "breath_fry": 22,
        "jitter_shimmer": 20,
        "double_track": 14,
        "human_depth": 48,
        "smoothness": 90,
        "voice_blend": 82,
        "voice_character": "Rich Alto / Velvet Mid",
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "grit": 0.06,
        "air_db": 1.2,
        "chest_db": 1.6,
    },
    "✨ Romantic Khmer Acoustic Male (Warm Tenor)": {
        "formant_pct": -5,
        "pitch_semitones": 0,
        "breath_fry": 24,
        "jitter_shimmer": 22,
        "double_track": 14,
        "human_depth": 50,
        "smoothness": 90,
        "voice_blend": 84,
        "voice_character": "Organic Booth Realism (Universal)",
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "grit": 0.06,
        "air_db": 1.3,
        "chest_db": 1.8,
    },
    "✨ Silky Female Indie / Whisper Studio (U47 Velvet)": {
        "formant_pct": 4,
        "pitch_semitones": 0,
        "breath_fry": 40,
        "jitter_shimmer": 30,
        "double_track": 20,
        "human_depth": 56,
        "smoothness": 88,
        "voice_blend": 86,
        "voice_character": "Intimate Breathy / Whisper",
        "mic_profile": "Neumann U47 (Warm Chest)",
        "grit": 0.07,
        "air_db": 1.9,
        "chest_db": 1.0,
    },
    "⚡ Female Rock / Alt Studio Grit (SM7B Dynamic)": {
        "formant_pct": 3,
        "pitch_semitones": 0,
        "breath_fry": 48,
        "jitter_shimmer": 44,
        "double_track": 30,
        "human_depth": 68,
        "smoothness": 74,
        "voice_blend": 90,
        "voice_character": "Gritty Rock / Live Rasp",
        "mic_profile": "Shure SM7B (Intimate Dry Booth)",
        "grit": 0.24,
        "air_db": 1.7,
        "chest_db": 1.2,
    },
    "✨ Intimate Radio Crooner (Zero-Harsh Ribbon)": {
        "formant_pct": -6,
        "pitch_semitones": 0,
        "breath_fry": 28,
        "jitter_shimmer": 24,
        "double_track": 16,
        "human_depth": 55,
        "smoothness": 88,
        "voice_blend": 85,
        "voice_character": "Warm Baritone / Chest Crooner",
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "grit": 0.08,
        "air_db": 1.1,
        "chest_db": 1.9,
    },
    "Warm Male Baritone (Acoustic Crooner)": {
        "formant_pct": -10,
        "pitch_semitones": 0,
        "breath_fry": 42,
        "jitter_shimmer": 38,
        "double_track": 24,
        "human_depth": 65,
        "smoothness": 80,
        "voice_blend": 92,
        "voice_character": "Warm Baritone / Chest Crooner",
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "grit": 0.16,
        "air_db": 1.0,
        "chest_db": 2.2,
    },
    "Deep Soulful Male (R&B / Pop Tenor)": {
        "formant_pct": -6,
        "pitch_semitones": 0,
        "breath_fry": 38,
        "jitter_shimmer": 36,
        "double_track": 26,
        "human_depth": 64,
        "smoothness": 82,
        "voice_blend": 90,
        "voice_character": "Organic Booth Realism (Universal)",
        "mic_profile": "Shure SM7B (Intimate Dry Booth)",
        "grit": 0.14,
        "air_db": 1.3,
        "chest_db": 1.8,
    },
    "Silky Female Pop / Indie Soprano": {
        "formant_pct": 9,
        "pitch_semitones": 0,
        "breath_fry": 36,
        "jitter_shimmer": 32,
        "double_track": 24,
        "human_depth": 60,
        "smoothness": 86,
        "voice_blend": 92,
        "voice_character": "Intimate Breathy / Whisper",
        "mic_profile": "Neumann U47 (Warm Chest)",
        "grit": 0.09,
        "air_db": 2.1,
        "chest_db": 0.7,
    },
    "Rich Female Alto / Khmer Classic": {
        "formant_pct": 4,
        "pitch_semitones": 0,
        "breath_fry": 36,
        "jitter_shimmer": 34,
        "double_track": 20,
        "human_depth": 60,
        "smoothness": 86,
        "voice_blend": 88,
        "voice_character": "Rich Alto / Velvet Mid",
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "grit": 0.11,
        "air_db": 1.2,
        "chest_db": 1.6,
    },
    "Raspy Rock / Grunge Singer": {
        "formant_pct": -8,
        "pitch_semitones": 0,
        "breath_fry": 62,
        "jitter_shimmer": 58,
        "double_track": 38,
        "human_depth": 80,
        "smoothness": 58,
        "voice_blend": 95,
        "voice_character": "Gritty Rock / Live Rasp",
        "mic_profile": "Shure SM7B (Intimate Dry Booth)",
        "grit": 0.36,
        "air_db": 1.4,
        "chest_db": 2.0,
    },
    "Intimate Whisper / Lo-Fi Vocalist": {
        "formant_pct": 3,
        "pitch_semitones": 0,
        "breath_fry": 52,
        "jitter_shimmer": 38,
        "double_track": 22,
        "human_depth": 62,
        "smoothness": 84,
        "voice_blend": 86,
        "voice_character": "Intimate Breathy / Whisper",
        "mic_profile": "Neumann U47 (Warm Chest)",
        "grit": 0.09,
        "air_db": 1.9,
        "chest_db": 1.4,
    },
    "Male -> Female Voice Swap (+12 st / Bright Formant)": {
        "formant_pct": 14,
        "pitch_semitones": 12,
        "breath_fry": 38,
        "jitter_shimmer": 34,
        "double_track": 24,
        "human_depth": 62,
        "smoothness": 84,
        "voice_blend": 100,
        "voice_character": "Intimate Breathy / Whisper",
        "mic_profile": "Neumann U87 (Balanced Radio)",
        "grit": 0.09,
        "air_db": 1.9,
        "chest_db": 0.6,
    },
    "Female -> Male Voice Swap (-12 st / Deep Formant)": {
        "formant_pct": -14,
        "pitch_semitones": -12,
        "breath_fry": 42,
        "jitter_shimmer": 38,
        "double_track": 24,
        "human_depth": 65,
        "smoothness": 82,
        "voice_blend": 100,
        "voice_character": "Warm Baritone / Chest Crooner",
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "grit": 0.18,
        "air_db": 0.8,
        "chest_db": 2.4,
    },
}


class VoiceReplacerEngine:
    """Separates vocals from Suno mixes, synthesizes/converts a new human voice, and re-mixes cleanly."""

    @staticmethod
    def _ensure_stereo(data: np.ndarray) -> np.ndarray:
        arr = np.asarray(data, dtype=np.float64)
        if arr.ndim == 1:
            return np.stack([arr, arr], axis=1)
        if arr.shape[1] == 1:
            return np.repeat(arr, 2, axis=1)
        return arr[:, :2]

    @staticmethod
    def _source_file_sig(in_p: Path) -> Dict[str, object]:
        try:
            st = in_p.stat()
            return {"name": in_p.name, "size": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}
        except Exception:
            return {"name": in_p.name, "size": 0, "mtime_ns": 0}

    @staticmethod
    def separate_vocals_and_instrumental(
        input_path: str | Path,
        out_dir: str | Path,
        prefer_demucs: bool = True,
        use_cache: bool = True,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, str]:
        """
        Splits a stereo song into isolated lead vocals (vocals.wav) and backing instrumental
        (instrumental.wav). Reuses cached stems when the source file signature matches (3x-5x faster
        re-morphing). Uses Demucs htdemucs when installed, otherwise built-in STFT Center-Harmonic + HPSS.
        """
        in_p = Path(input_path)
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        voc_out = dest / f"{in_p.stem}_vocals.wav"
        inst_out = dest / f"{in_p.stem}_instrumental.wav"
        cache_meta_p = dest / f"{in_p.stem}_stem_cache.json"
        cur_sig = VoiceReplacerEngine._source_file_sig(in_p)

        # Tier 0: Smart Stem Cache Reuse (skip re-splitting when tweaking singer/sliders on same track)
        if use_cache and voc_out.exists() and inst_out.exists() and cache_meta_p.exists():
            try:
                meta = json.loads(cache_meta_p.read_text(encoding="utf-8"))
                if meta.get("sig") == cur_sig and voc_out.stat().st_size > 1024 and inst_out.stat().st_size > 1024:
                    if progress_callback:
                        progress_callback(35, "⚡ Reused cached Vocal + Instrumental stems (instant skip!)")
                    return {
                        "method": str(meta.get("method") or "cached_stems"),
                        "vocals_path": str(voc_out),
                        "instrumental_path": str(inst_out),
                        "cached": True,
                    }
            except Exception:
                pass

        if progress_callback:
            progress_callback(10, "✂️ Separating lead vocal stem from instrumental backing...")

        # Tier A: Demucs neural 2-stem separation (if installed locally)
        if prefer_demucs:
            demucs_exe = shutil.which("demucs")
            if demucs_exe:
                try:
                    if progress_callback:
                        progress_callback(20, "🧠 Running Demucs htdemucs 2-stem vocal separator...")
                    dm_out = dest / "_demucs_tmp"
                    proc = subprocess.run(
                        [demucs_exe, "--two-stems=vocals", "-n", "htdemucs", "-o", str(dm_out), str(in_p)],
                        capture_output=True,
                        text=True,
                        timeout=300,
                        **hidden_subprocess_kwargs(),
                    )
                    cand_v = dm_out / "htdemucs" / in_p.stem / "vocals.wav"
                    cand_i = dm_out / "htdemucs" / in_p.stem / "no_vocals.wav"
                    if proc.returncode == 0 and cand_v.exists() and cand_i.exists():
                        shutil.copy2(cand_v, voc_out)
                        shutil.copy2(cand_i, inst_out)
                        shutil.rmtree(dm_out, ignore_errors=True)
                        try:
                            cache_meta_p.write_text(json.dumps({"sig": cur_sig, "method": "demucs_htdemucs"}), encoding="utf-8")
                        except Exception:
                            pass
                        return {
                            "method": "demucs_htdemucs",
                            "vocals_path": str(voc_out),
                            "instrumental_path": str(inst_out),
                            "cached": False,
                        }
                except Exception:
                    pass

        # Tier B: Built-in STFT Center-Harmonic + HPSS Vocal Extractor (Zero Extra Deps)
        raw, sr = AudioMasteringEngine.load_audio(in_p)
        stereo = VoiceReplacerEngine._ensure_stereo(raw)
        n_samples = stereo.shape[0]
        mid = 0.5 * (stereo[:, 0] + stereo[:, 1])
        side = 0.5 * (stereo[:, 0] - stereo[:, 1])

        nperseg = 2048
        noverlap = 1536
        freqs, _, Zm = stft(mid, fs=sr, nperseg=nperseg, noverlap=noverlap)
        _, _, Zs = stft(side, fs=sr, nperseg=nperseg, noverlap=noverlap)

        mag_m = np.abs(Zm)
        mag_s = np.abs(Zs)

        # Center-dominance Wiener mask (lead vocals sit strongly in Mid vs Side)
        eps = 1e-10
        center_ratio = (mag_m ** 2) / (mag_m ** 2 + 2.8 * (mag_s ** 2) + eps)

        # Harmonic vs percussive separation on Mid magnitude to keep kick/snare/hats in backing
        try:
            import librosa
            H_mag, P_mag = librosa.decompose.hpss(mag_m, margin=1.8)
            harm_ratio = (H_mag ** 2) / (H_mag ** 2 + P_mag ** 2 + eps)
        except Exception:
            harm_ratio = np.ones_like(mag_m)

        # Vocal frequency envelope (clean taper 110 Hz -> 8.8 kHz; keeps cymbals/hi-hats cleanly in backing)
        f_lo = np.clip((freqs - 108.0) / 85.0, 0.0, 1.0)
        f_hi = np.clip((8800.0 - freqs) / 2600.0, 0.0, 1.0)
        f_band = (f_lo * f_hi)[:, None]

        # 2D Time-Frequency Gaussian smoothing eliminates watery/metallic STFT bin-flicker ("musical noise")
        raw_mask = np.clip(center_ratio * (0.32 + 0.68 * harm_ratio) * f_band, 0.0, 1.0)
        smooth_mask = gaussian_filter(raw_mask, sigma=(1.1, 1.8))
        vocal_mask = np.clip(np.power(np.clip(smooth_mask, 0.0, 1.0), 1.15) * 0.96, 0.0, 0.96)
        Z_voc = Zm * vocal_mask
        _, voc_mono = istft(Z_voc, fs=sr, nperseg=nperseg, noverlap=noverlap)
        if len(voc_mono) < n_samples:
            voc_mono = np.pad(voc_mono, (0, n_samples - len(voc_mono)))
        else:
            voc_mono = voc_mono[:n_samples]

        # High-pass vocal cleanly at 98 Hz so sub-bass stays 100% in backing
        sos_hp = butter(4, min(98.0 / (0.5 * sr), 0.45), btype="highpass", output="sos")
        voc_mono = sosfiltfilt(sos_hp, voc_mono)

        # Adaptive breath-preserving downward expander: silences instrumental-only gaps down to -34 dB
        # while keeping real singer inhales intact (prevents backing bleed from getting morphed out-of-phase)
        win_env = max(64, int(sr * 0.032))
        rms_env = np.sqrt(
            gaussian_filter1d(voc_mono ** 2, sigma=max(8.0, float(win_env) * 0.55)) + 1e-12
        )
        env_db = 20.0 * np.log10(rms_env + 1e-12)
        active_vals = env_db[env_db > -65.0]
        ref_db = float(np.percentile(active_vals, 85)) if active_vals.size > 16 else -20.0
        floor_db = ref_db - 36.0
        gate_gain = np.clip((env_db - floor_db) / 14.0, 0.02, 1.0)
        gate_gain = gaussian_filter1d(gate_gain, sigma=max(8.0, float(sr) * 0.025))
        voc_mono = voc_mono * gate_gain

        voc_stereo = np.stack([voc_mono, voc_mono], axis=1)
        inst_stereo = stereo - voc_stereo

        # Normalize safety clip protection
        for arr in (voc_stereo, inst_stereo):
            pk = float(np.max(np.abs(arr))) if arr.size else 0.0
            if pk > 0.98:
                arr *= (0.98 / pk)

        sf.write(str(voc_out), voc_stereo, sr, subtype="PCM_24")
        sf.write(str(inst_out), inst_stereo, sr, subtype="PCM_24")
        try:
            cache_meta_p.write_text(json.dumps({"sig": cur_sig, "method": "stft_center_hpss"}), encoding="utf-8")
        except Exception:
            pass

        if progress_callback:
            progress_callback(35, "✓ Extracted isolated vocal stem & clean instrumental backing")
        return {
            "method": "stft_center_hpss",
            "vocals_path": str(voc_out),
            "instrumental_path": str(inst_out),
            "cached": False,
        }

    @staticmethod
    def _warp_vocal_tract_formants(
        mono: np.ndarray,
        sr: int,
        formant_ratio: float = 1.0,
        phase_humanize: float = 0.0,
    ) -> np.ndarray:
        """
        Voicing-gated, frequency-tapered cepstral vocal-tract formant morph:
        - Isolates smooth vocal-tract envelope via tapered real cepstrum liftering.
        - Warps ONLY voiced vowel formants (140 Hz - 5.8 kHz) weighted by per-frame harmonic
          voicing confidence so unvoiced consonants ('s','t','sh','k','f') and singer breaths stay
          100% crisp, natural, and lisp-free.
        - Preserves per-frame vocal energy balance and coherent harmonic phase (zero metallic artifacts
          or pitch warble).
        """
        x = np.asarray(mono, dtype=np.float64)
        n_orig = len(x)
        if n_orig < 512 or abs(float(formant_ratio) - 1.0) < 0.004:
            return x

        nperseg = 2048
        noverlap = 1536
        freqs, _, Z = stft(x, fs=sr, nperseg=nperseg, noverlap=noverlap)
        mag = np.maximum(np.abs(Z), 1e-8)
        phase = np.angle(Z)

        # Real cepstrum liftering to isolate smooth vocal-tract envelope
        log_mag = np.log(mag)
        ceps = np.fft.irfft(log_mag, axis=0)
        lifter_bins = max(16, min(44, int(round(sr / 1150.0))))
        win = np.zeros(ceps.shape[0], dtype=np.float64)
        win[0] = 1.0
        win[1:lifter_bins] = 1.0
        win[-lifter_bins + 1:] = 1.0
        taper = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, 6)))
        if lifter_bins > 8:
            win[lifter_bins - 6:lifter_bins] = taper
            win[-lifter_bins:-lifter_bins + 6] = taper[::-1]

        env_log = np.fft.rfft(ceps * win[:, None], axis=0).real[:mag.shape[0], :]
        exc_log = log_mag - env_log

        # Frame-by-frame voicing confidence (0.15 for unvoiced fricatives/breaths .. 1.0 for vowels)
        q_lo = max(2, int(round(sr / 720.0)))
        q_hi = min(ceps.shape[0] // 2 - 1, int(round(sr / 65.0)))
        if q_hi > q_lo:
            pitch_pk = np.max(ceps[q_lo:q_hi, :], axis=0)
            ceps_rms = np.sqrt(np.mean(ceps[2:q_hi, :] ** 2, axis=0)) + 1e-9
            harm_salience = np.clip((pitch_pk / ceps_rms - 1.2) / 3.2, 0.0, 1.0)
        else:
            harm_salience = np.ones(mag.shape[1], dtype=np.float64)

        m_lo = np.sum(mag[(freqs >= 110.0) & (freqs <= 2800.0), :], axis=0)
        m_hi = np.sum(mag[(freqs >= 4200.0) & (freqs <= 9500.0), :], axis=0) + 1e-9
        voiced_ratio = np.clip((m_lo / m_hi - 0.65) / 2.2, 0.0, 1.0)
        voiced_w = np.clip(0.18 + 0.82 * np.maximum(harm_salience, voiced_ratio), 0.18, 1.0)
        if len(voiced_w) >= 5:
            voiced_w = gaussian_filter1d(voiced_w, sigma=1.4)

        # Frequency taper: keep sub-130 Hz fundamental and >6.2 kHz crisp consonants/air unwarped
        w_f_lo = np.clip((freqs - 120.0) / 180.0, 0.0, 1.0)
        w_f_hi = np.clip((6400.0 - freqs) / 2000.0, 0.0, 1.0)
        band_w = (w_f_lo * w_f_hi)[:, None]

        # Smooth Catmull-Rom cubic interpolation along frequency axis for silky formant glide
        ratio = max(0.68, min(1.42, float(formant_ratio)))
        n_bins = mag.shape[0]
        src_bins = np.arange(n_bins, dtype=np.float64)
        query_bins = np.clip(src_bins / ratio, 0.0, float(n_bins - 1))
        i1 = np.floor(query_bins).astype(np.int64)
        i0 = np.maximum(i1 - 1, 0)
        i2 = np.minimum(i1 + 1, n_bins - 1)
        i3 = np.minimum(i1 + 2, n_bins - 1)
        u = (query_bins - i1)[:, None]
        u2 = u * u
        u3 = u2 * u
        p0 = env_log[i0, :]
        p1 = env_log[i1, :]
        p2 = env_log[i2, :]
        p3 = env_log[i3, :]
        warped_env_log = 0.5 * (
            (2.0 * p1)
            + (-p0 + p2) * u
            + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * u2
            + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * u3
        )
        # Preserve per-frame formant envelope brightness energy so shifting never hollows/thins voice
        f_core = (freqs >= 180.0) & (freqs <= 4200.0)
        if np.any(f_core):
            mean_orig = np.mean(env_log[f_core, :], axis=0, keepdims=True)
            mean_warp = np.mean(warped_env_log[f_core, :], axis=0, keepdims=True)
            delta_e = np.clip(mean_orig - mean_warp, -2.5, 2.5) * 0.55
            warped_env_log = warped_env_log + delta_e * band_w

        if warped_env_log.shape[1] >= 4:
            warped_env_log = gaussian_filter1d(warped_env_log, sigma=0.75, axis=1)

        blend_tf = band_w * voiced_w[None, :]
        eff_env_log = (1.0 - blend_tf) * env_log + blend_tf * warped_env_log

        # Recombine original harmonic pitch excitation + COHERENT STFT phase (zero metallic phase noise)
        new_mag = np.exp(np.clip(exc_log + eff_env_log, -18.0, 6.0))
        Z_new = new_mag * np.exp(1j * phase)
        _, y = istft(Z_new, fs=sr, nperseg=nperseg, noverlap=noverlap)
        if len(y) < n_orig:
            y = np.pad(y, (0, n_orig - len(y)))
        else:
            y = y[:n_orig]

        # Match RMS energy of original vocal stem
        _ = phase_humanize
        rms_in = float(np.sqrt(np.mean(x ** 2))) + 1e-9
        rms_out = float(np.sqrt(np.mean(y ** 2))) + 1e-9
        y = y * (rms_in / rms_out)
        return np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)

    @staticmethod
    def apply_studio_vocal_silk_chain(
        voc_stereo: np.ndarray,
        sr: int,
        smoothness_pct: float = 85.0,
        chest_db: float = 1.2,
        air_db: float = 1.6,
        room_halo_pct: float = 22.0,
    ) -> np.ndarray:
        """
        Studio Vocal Silk Strip applied directly on the isolated vocal stem before re-mixing:
        1. Clean 88 Hz HPF + 310 Hz boxiness scoop
        2. Velvet De-Harsh (2.8-4.8 kHz dynamic nasal/digital edge softening)
        3. Dynamic Studio De-Esser (5.5-9.2 kHz smooth sibilance tamer)
        4. LA-2A Slow Optical Leveler (smooth 2-3.5 dB gain reduction so phrases glide evenly)
        5. Warm Chest Presence (155-260 Hz) + Silky Neumann Air Shelf (10.5-15 kHz)
        6. Subtle warm low-passed Stereo Plate Halo (natural 3D vocal depth)
        """
        x = VoiceReplacerEngine._ensure_stereo(voc_stereo)
        n = x.shape[0]
        if n < 512 or smoothness_pct <= 1.0:
            return x

        s = float(np.clip(smoothness_pct / 100.0, 0.0, 1.0))
        nyq = 0.5 * float(sr)
        out = x.copy()

        # 1. Clean 88 Hz HPF
        sos_hp = butter(2, min(88.0 / nyq, 0.45), btype="highpass", output="sos")
        out = sosfiltfilt(sos_hp, out, axis=0)

        # 2. Boxiness scoop around 260-400 Hz (removes hollow/cardboard resonance)
        if nyq > 600.0:
            sos_box = butter(2, [240.0 / nyq, 420.0 / nyq], btype="bandpass", output="sos")
            box_band = sosfiltfilt(sos_box, out, axis=0)
            box_cut = 0.16 * s  # up to ~ -1.5 dB smooth scoop
            out = out - (box_cut * box_band)

        # 3. Velvet De-Harsh (dynamic 2.8-4.8 kHz digital bite softening)
        if nyq > 5400.0:
            sos_h = butter(2, [2800.0 / nyq, 4800.0 / nyq], btype="bandpass", output="sos")
            harsh_band = sosfiltfilt(sos_h, out, axis=0)
            h_mono = 0.5 * (harsh_band[:, 0] + harsh_band[:, 1])
            tot_rms = float(np.sqrt(np.mean(out ** 2))) + 1e-8
            h_env = np.sqrt(gaussian_filter1d(h_mono ** 2, sigma=max(8.0, sr * 0.012)) + 1e-12)
            thresh_h = tot_rms * 0.22
            over_h = np.maximum(0.0, (h_env - thresh_h) / (h_env + 1e-9))
            att_h = np.clip(over_h * (0.52 * s), 0.0, 0.45)[:, None]
            out = out - (harsh_band * att_h)

        # 4. Dynamic Studio De-Esser (5.5-9.2 kHz smooth sibilance tamer)
        if nyq > 9800.0:
            sos_s = butter(2, [5500.0 / nyq, min(9200.0, nyq * 0.90) / nyq], btype="bandpass", output="sos")
            sib_band = sosfiltfilt(sos_s, out, axis=0)
            s_mono = 0.5 * (sib_band[:, 0] + sib_band[:, 1])
            tot_rms = float(np.sqrt(np.mean(out ** 2))) + 1e-8
            s_env = np.sqrt(gaussian_filter1d(s_mono ** 2, sigma=max(6.0, sr * 0.006)) + 1e-12)
            thresh_s = tot_rms * 0.14
            over_s = np.maximum(0.0, (s_env - thresh_s) / (s_env + 1e-9))
            att_s = np.clip(over_s * (0.68 * s), 0.0, 0.58)[:, None]
            out = out - (sib_band * att_s)

        # 5. LA-2A Slow Optical Leveler (smooth, transparent phrase leveling)
        rms_pre = float(np.sqrt(np.mean(out ** 2))) + 1e-9
        mono_det = 0.5 * (out[:, 0] + out[:, 1])
        # Optical RMS detector (~60 ms smooth window)
        opto_env = np.sqrt(gaussian_filter1d(mono_det ** 2, sigma=max(16.0, sr * 0.048)) + 1e-12)
        opto_db = 20.0 * np.log10(opto_env + 1e-12)
        ref_db = float(np.percentile(opto_db[opto_db > -55.0], 72)) if np.any(opto_db > -55.0) else -20.0
        thresh_db = ref_db - (3.5 * s)
        ratio = 1.0 + (1.6 * s)  # up to ~2.6:1 soft opto ratio
        knee = 5.0
        diff_db = opto_db - thresh_db
        # Soft-knee gain reduction curve
        gr_db = np.where(
            diff_db <= -knee * 0.5,
            0.0,
            np.where(
                diff_db >= knee * 0.5,
                diff_db * (1.0 - 1.0 / ratio),
                ((diff_db + knee * 0.5) ** 2) / (2.0 * knee) * (1.0 - 1.0 / ratio),
            ),
        )
        gr_db = np.clip(gr_db, 0.0, 4.5 * s)
        gr_lin = 10.0 ** (-gr_db / 20.0)
        gr_lin = gaussian_filter1d(gr_lin, sigma=max(12.0, sr * 0.030))
        out = out * gr_lin[:, None]
        # Auto-makeup to preserve exact vocal loudness
        rms_post = float(np.sqrt(np.mean(out ** 2))) + 1e-9
        out = out * (rms_pre / rms_post)

        # 6. Warm Chest Presence (155-260 Hz) + Silky Neumann Air Shelf (10.5-15 kHz)
        if nyq > 400.0 and abs(float(chest_db)) > 0.05:
            sos_ch = butter(2, [150.0 / nyq, 265.0 / nyq], btype="bandpass", output="sos")
            chest_band = sosfiltfilt(sos_ch, out, axis=0)
            ch_gain = (10.0 ** ((float(chest_db) * 0.55 * s) / 20.0)) - 1.0
            out = out + (ch_gain * chest_band)

        if nyq > 11500.0 and abs(float(air_db)) > 0.05:
            sos_air = butter(2, [10500.0 / nyq, min(15500.0, nyq * 0.92) / nyq], btype="bandpass", output="sos")
            air_band = sosfiltfilt(sos_air, out, axis=0)
            air_gain = (10.0 ** ((float(air_db) * 0.55 * s) / 20.0)) - 1.0
            out = out + (air_gain * air_band)

        # 7. Subtle Warm Stereo Studio Plate Halo (damped early reflections for silky intimate intimacy)
        halo = float(np.clip(room_halo_pct / 100.0, 0.0, 1.0)) * s
        if halo > 0.02 and n > int(sr * 0.08):
            sos_damp = butter(2, [280.0 / nyq, min(4200.0, nyq * 0.85) / nyq], btype="bandpass", output="sos")
            damped = sosfiltfilt(sos_damp, out, axis=0)
            wet = np.zeros_like(out)
            taps = [
                (int(sr * 0.017), 0.42, 0, 1),
                (int(sr * 0.029), 0.30, 1, 0),
                (int(sr * 0.043), 0.20, 0, 1),
                (int(sr * 0.059), 0.14, 1, 0),
            ]
            for d_s, amp, src_ch, dst_ch in taps:
                if 0 < d_s < n:
                    wet[d_s:, dst_ch] += damped[:-d_s, src_ch] * amp
            out = out + (wet * (0.058 * halo))

        return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)

    @staticmethod
    def _shape_human_vocal_tone(
        voc_mono: np.ndarray,
        sr: int,
        voice_character: str = "Organic Booth Realism (Universal)",
        mic_profile: str = "Neumann U47 (Warm Chest)",
        human_depth_pct: float = 60.0,
        grit: float = 0.06,
    ) -> np.ndarray:
        """
        Clean studio human vocal tone shaper (ZERO synthetic white-noise hiss, ZERO 72Hz buzz,
        ZERO comb-filtering double-track phasing):
        - Sculpted vocal-tract resonance from VOICE_BYPASS_PROFILES (pure biquad EQ)
        - Classic studio mic chest/presence/air coloration & transformer slew smoothing
        - Subtle warm even-order tube triode richness (zero fizz/harshness)
        - Human chest proximity body (155 Hz warm lift proportional to human_depth_pct)
        """
        if len(voc_mono) < 256 or sr <= 0:
            return voc_mono
        x = np.asarray(voc_mono, dtype=np.float32)
        h_amt = max(0.15, min(1.15, float(human_depth_pct) / 70.0))

        v_prof = VOICE_BYPASS_PROFILES.get(voice_character, VOICE_BYPASS_PROFILES.get("Organic Booth Realism (Universal)", {}))
        eq_list = []
        for ftype, key_hz, q_val, key_db in (
            ("peaking", "chest_hz", 1.10, "chest_db"),
            ("peaking", "throat_hz", 1.25, "throat_db"),
            ("peaking", "presence_hz", 1.15, "presence_db"),
            ("high_shelf", "air_hz", 0.75, "air_db"),
        ):
            hz = float(v_prof.get(key_hz, 1000.0))
            db = float(v_prof.get(key_db, 0.0))
            if key_db == "chest_db":
                db = db * (0.70 + 0.35 * h_amt) + 0.65 * h_amt
            if abs(db) > 0.06:
                eq_list.append(AudioBiquadFilter(ftype, max(60.0, min(sr * 0.44, hz)), float(sr), q=q_val, gain_db=db))

        out = AudioBiquadFilter.cascade_process(x, eq_list) if eq_list else x

        # Classic studio mic EQ & transformer slew-rate softening WITHOUT synthetic noise (breath_air_pct=0.0)
        if mic_profile in MIC_VOICE_PROFILES:
            out = AudioMasteringEngine.apply_mic_profile_and_breath_air(
                out,
                sr,
                mic_profile=mic_profile,
                breath_air_pct=0.0,
                warmth_pct=min(85.0, 58.0 * h_amt),
            )

        # Clean gentle analog tube warmth (2nd-order warm saturation only, high-passed gently to keep low end tight)
        clean_grit = max(0.0, min(0.30, float(grit)))
        if clean_grit > 0.015:
            drive = np.float32(1.0 + 1.05 * clean_grit)
            sat = np.tanh(out * drive) / np.float32(np.tanh(float(drive)))
            blend_sat = np.float32(0.16 * (clean_grit / 0.15))
            blend_sat = np.float32(min(0.24, float(blend_sat)))
            out = (np.float32(1.0) - blend_sat) * out + blend_sat * sat

        return np.nan_to_num(out.astype(np.float64), nan=0.0, posinf=0.0, neginf=0.0)

    @staticmethod
    def resynthesize_new_voice_offline(
        vocals_path: str | Path,
        out_voice_path: str | Path,
        profile_name: str = "✨ Silky Velvet Pop Male (LA-2A Smooth)",
        formant_pct: Optional[int] = None,
        pitch_semitones: Optional[int] = None,
        human_depth_pct: int = 62,
        smoothness_pct: Optional[float] = None,
        voice_blend_pct: Optional[float] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> str:
        """
        Creates a smooth, natural studio singer voice offline from an isolated vocal stem:
        optional pitch shift -> phase-coherent cepstral vocal-tract formant morph ->
        smooth organic human voice physics (no double formant shift) ->
        Studio Vocal Silk Chain (LA-2A Opto Leveler + Dynamic De-Esser + Velvet De-Harsh + Air Halo) ->
        optional Natural Dry/Wet Voice Blend.
        """
        prof = NEW_VOICE_PROFILES.get(
            profile_name,
            NEW_VOICE_PROFILES["✨ Silky Velvet Pop Male (LA-2A Smooth)"],
        )
        eff_fmt = int(prof["formant_pct"] if formant_pct is None else formant_pct)
        eff_pitch = int(prof["pitch_semitones"] if pitch_semitones is None else pitch_semitones)
        eff_smooth = float(prof.get("smoothness", 85) if smoothness_pct is None else smoothness_pct)
        eff_blend = float(prof.get("voice_blend", 88) if voice_blend_pct is None else voice_blend_pct)
        h_scale = max(0.2, min(1.25, float(human_depth_pct) / 70.0))
        # High smoothness gently tames raw fry/jitter so silky vocals stay velvety rather than raspy
        smooth_damp = 1.0 - 0.50 * np.clip(eff_smooth / 100.0, 0.0, 1.0)

        if progress_callback:
            progress_callback(45, f"🎙️ Morphing vocal tract into '{profile_name}' (Silk {int(round(eff_smooth))}%)...")

        raw, sr = AudioMasteringEngine.load_audio(vocals_path)
        stereo = VoiceReplacerEngine._ensure_stereo(raw)
        mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
        orig_mono = mono.copy()

        # 1. Optional semitone pitch shift (e.g. gender swap or key shift)
        if eff_pitch != 0:
            try:
                import librosa
                try:
                    mono = librosa.effects.pitch_shift(
                        mono.astype(np.float32), sr=sr, n_steps=float(eff_pitch), res_type="soxr_hq"
                    ).astype(np.float64)
                except Exception:
                    mono = librosa.effects.pitch_shift(
                        mono.astype(np.float32), sr=sr, n_steps=float(eff_pitch)
                    ).astype(np.float64)
            except Exception:
                pass

        # 2. Pitch-compensated voicing-gated cepstral vocal-tract formant warp
        # Scaling formant shift depth by voice_blend keeps ONE phase-coherent vocal tract
        # (never mixes two out-of-phase formant-shifted copies!)
        blend = float(np.clip(eff_blend / 100.0, 0.30, 1.0))
        eff_fmt_scaled = float(eff_fmt) * blend if eff_pitch == 0 else float(eff_fmt)
        desired_ratio = 1.0 + (eff_fmt_scaled / 100.0)
        pitch_scale = (2.0 ** (float(eff_pitch) / 12.0)) if eff_pitch != 0 else 1.0
        comp_ratio = max(0.55, min(1.55, desired_ratio / pitch_scale))
        if abs(comp_ratio - 1.0) <= 0.005:
            morphed = mono
        elif comp_ratio > 1.32 or comp_ratio < 0.72:
            half_r = comp_ratio ** 0.5
            morphed = VoiceReplacerEngine._warp_vocal_tract_formants(mono, sr=sr, formant_ratio=half_r)
            morphed = VoiceReplacerEngine._warp_vocal_tract_formants(morphed, sr=sr, formant_ratio=half_r)
        else:
            morphed = VoiceReplacerEngine._warp_vocal_tract_formants(mono, sr=sr, formant_ratio=comp_ratio)

        # 3. Clean Human Singer Vocal-Tract & Studio Mic Shaping (scaled by blend, zero synthetic static/buzz/comb)
        if progress_callback:
            progress_callback(60, "🧬 Shaping clear human vocal tone, studio mic warmth & LA-2A silk...")
        grit = float(prof.get("grit", 0.10)) * h_scale * (0.60 + 0.40 * smooth_damp) * (0.55 + 0.45 * blend)
        shaped = VoiceReplacerEngine._shape_human_vocal_tone(
            morphed,
            sr=sr,
            voice_character=str(prof.get("voice_character", "Organic Booth Realism (Universal)")),
            mic_profile=str(prof.get("mic_profile", "Neumann U47 (Warm Chest)")),
            human_depth_pct=float(human_depth_pct) * (0.55 + 0.45 * blend),
            grit=grit,
        )
        voc_st = np.stack([shaped, shaped], axis=1)

        # 4. Built-In Studio Vocal Silk Chain (LA-2A Opto Leveler + Dynamic De-Esser + Velvet De-Harsh + Intimate Halo)
        voc_st = VoiceReplacerEngine.apply_studio_vocal_silk_chain(
            voc_st,
            sr=sr,
            smoothness_pct=eff_smooth,
            chest_db=float(prof.get("chest_db", 1.2)) * 0.55,
            air_db=float(prof.get("air_db", 1.6)) * 0.65,
            room_halo_pct=14.0,
        )

        # Safety peak limit
        pk = float(np.max(np.abs(voc_st))) if voc_st.size else 0.0
        if pk > 0.95:
            voc_st = voc_st * (0.95 / pk)

        out_p = Path(out_voice_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_p), voc_st, sr, subtype="PCM_24")
        return str(out_p)

    @staticmethod
    def convert_voice_rvc_cli(
        vocals_path: str | Path,
        out_voice_path: str | Path,
        model_path: str | Path,
        rvc_python_or_cli: str = "",
        pitch_semitones: int = 0,
        f0_method: str = "rmvpe",
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> str:
        """
        Invokes a local RVC v2 / Applio CLI tool (if configured by user) to convert vocals.wav
        into any custom .pth singer model. Raises clear RuntimeError if binary/model is missing.
        """
        m_p = Path(str(model_path or "").strip())
        if not m_p.exists():
            raise RuntimeError("Select a valid local RVC .pth voice model file first.")

        out_p = Path(out_voice_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        cli = str(rvc_python_or_cli or "").strip() or shutil.which("rvc-cli") or shutil.which("applio")
        if not cli:
            raise RuntimeError(
                "Local RVC/Applio CLI not found on PATH. Set your RVC/Applio executable/script path "
                "or switch backend to 'Offline Studio Voice Morph (Built-In)'."
            )

        if progress_callback:
            progress_callback(52, f"🤖 Converting vocal via local RVC model ({m_p.name})...")

        cmd = [
            cli, "infer",
            "--pth_path", str(m_p),
            "--input_path", str(vocals_path),
            "--output_path", str(out_p),
            "--pitch", str(int(pitch_semitones)),
            "--f0_method", str(f0_method or "rmvpe"),
        ]
        if cli.lower().endswith(".py"):
            cmd = [sys.executable] + cmd
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **hidden_subprocess_kwargs())
        if proc.returncode != 0 or not out_p.exists():
            err_tail = (proc.stderr or proc.stdout or "Unknown RVC error")[-260:]
            raise RuntimeError(f"RVC conversion failed: {err_tail}")
        return str(out_p)

    @staticmethod
    def convert_voice_elevenlabs_sts(
        vocals_path: str | Path,
        out_voice_path: str | Path,
        api_key: str,
        voice_id: str,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> str:
        """
        Converts an isolated vocal stem via ElevenLabs Speech-to-Speech Voice Changer API.
        Requires a user-supplied ELEVENLABS_API_KEY and target Voice ID.
        """
        key = str(api_key or os.environ.get("ELEVENLABS_API_KEY", "")).strip()
        vid = str(voice_id or "").strip()
        if not key:
            raise RuntimeError("Enter your ElevenLabs API Key (or set ELEVENLABS_API_KEY).")
        if not vid:
            raise RuntimeError("Enter a valid ElevenLabs target Voice ID.")

        import requests

        if progress_callback:
            progress_callback(55, f"☁️ Converting vocal stem via ElevenLabs Voice Changer ({vid[:10]}...)...")

        url = f"https://api.elevenlabs.io/v1/speech-to-speech/{vid}"
        headers = {"xi-api-key": key, "Accept": "audio/mpeg"}
        with open(str(vocals_path), "rb") as af:
            files = {"audio": (Path(vocals_path).name, af, "audio/wav")}
            data = {"model_id": "eleven_multilingual_sts_v2", "remove_background_noise": "true"}
            resp = requests.post(url, headers=headers, files=files, data=data, timeout=180)
        if resp.status_code >= 400:
            raise RuntimeError(f"ElevenLabs API error ({resp.status_code}): {resp.text[:220]}")

        out_p = Path(out_voice_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp_mp3 = out_p.with_suffix(".mp3")
        tmp_mp3.write_bytes(resp.content)
        # Decode back to clean 24-bit WAV for phase-aligned re-mixing
        samples, sr = AudioMasteringEngine.load_audio(tmp_mp3)
        sf.write(str(out_p), VoiceReplacerEngine._ensure_stereo(samples), sr, subtype="PCM_24")
        try:
            tmp_mp3.unlink(missing_ok=True)
        except Exception:
            pass
        return str(out_p)

    @staticmethod
    def apply_chorus_harmony_stack(
        voc_stereo: np.ndarray,
        sr: int,
        chorus_harmony_pct: float = 35.0,
    ) -> np.ndarray:
        """
        Adds a de-essed, phase-safe wide stereo vocal stack (14ms L / 23ms R micro-double
        with subtle LFO shimmer + warm sub-chest reinforcement) gated strictly to high-energy
        chorus phrases so verses stay intimate and choruses bloom wide.
        """
        amt = max(0.0, min(1.0, float(chorus_harmony_pct) / 100.0))
        voc = VoiceReplacerEngine._ensure_stereo(voc_stereo)
        n = len(voc)
        if amt <= 0.02 or n < int(sr * 0.25):
            return voc

        mono = 0.5 * (voc[:, 0] + voc[:, 1])
        nyq = 0.5 * float(sr)
        if nyq <= 6500.0:
            return voc

        # Slow ~0.65s O(N) energy gate activates mainly on loud chorus phrases (top ~42% vocal energy)
        slow_rms = np.sqrt(np.maximum(0.0, uniform_filter1d(mono ** 2, size=max(64, int(sr * 0.65)))) + 1e-12)
        active = slow_rms[slow_rms > 1e-4]
        if active.size < 32:
            return voc
        p_lo = float(np.percentile(active, 52))
        p_hi = float(np.percentile(active, 88))
        chorus_gate = np.clip((slow_rms - p_lo) / max(1e-6, p_hi - p_lo), 0.0, 1.0)
        chorus_gate = uniform_filter1d(chorus_gate, size=max(32, int(sr * 0.25)))

        # Band-limit stereo backing double (260 Hz - 5.8 kHz) to keep sub-bass & sibilance clean
        sos_bp = butter(2, [260.0 / nyq, min(5800.0, nyq * 0.85) / nyq], btype="bandpass", output="sos")
        dbl_src = sosfiltfilt(sos_bp, mono)

        # Subtle L/R Haas micro-delay + micro-LFO chorusing (no comb cancellation in mono)
        t = np.arange(n, dtype=np.float64) / float(sr)
        idx_base = np.arange(n, dtype=np.float64)
        d_l = (0.014 + 0.0014 * np.sin(2.0 * np.pi * 0.42 * t)) * sr
        d_r = (0.023 + 0.0017 * np.cos(2.0 * np.pi * 0.57 * t)) * sr
        left_dbl = np.interp(np.clip(idx_base - d_l, 0.0, n - 1.0), idx_base, dbl_src)
        right_dbl = np.interp(np.clip(idx_base - d_r, 0.0, n - 1.0), idx_base, dbl_src)

        # Gentle warm chest reinforcement on chorus peaks (140 - 420 Hz soft even-harmonic body)
        sos_ch = butter(2, [140.0 / nyq, 420.0 / nyq], btype="bandpass", output="sos")
        chest = np.tanh(sosfiltfilt(sos_ch, mono) * 1.8) * 0.10

        stack = np.stack([
            (left_dbl * 0.24 + chest) * chorus_gate * amt,
            (right_dbl * 0.24 + chest) * chorus_gate * amt,
        ], axis=1)
        return voc + stack

    @staticmethod
    def detect_chorus_window(input_path: str | Path, window_sec: float = 10.0) -> Tuple[float, float]:
        """
        Finds the loudest vocal-band (300-3400 Hz) window of length window_sec in the song
        for instant 10-second A/B Voice Preview or Chorus-Only Selective Replace.
        """
        raw, sr = AudioMasteringEngine.load_audio(input_path)
        st = VoiceReplacerEngine._ensure_stereo(raw)
        n = len(st)
        dur = n / float(max(1, sr))
        win_s = min(float(window_sec), dur)
        if dur <= win_s + 0.5:
            return 0.0, round(dur, 2)

        mid = 0.5 * (st[:, 0] + st[:, 1])
        nyq = 0.5 * float(sr)
        if nyq > 3800.0:
            sos = butter(2, [300.0 / nyq, 3400.0 / nyq], btype="bandpass", output="sos")
            vband = sosfiltfilt(sos, mid)
        else:
            vband = mid

        # Compute 0.25s hop energy curve for fast peak-window lookup
        hop = max(256, int(sr * 0.25))
        n_frames = max(1, len(vband) // hop)
        trimmed = vband[:n_frames * hop].reshape(n_frames, hop)
        e = np.mean(trimmed ** 2, axis=1)
        win_frames = max(1, int(round(win_s / 0.25)))
        if win_frames >= len(e):
            return 0.0, round(dur, 2)

        cs = np.concatenate(([0.0], np.cumsum(e)))
        win_e = cs[win_frames:] - cs[:-win_frames]
        # Skip initial 12% intro when track >= 24s so preview lands on a singing chorus
        start_min = int(len(win_e) * 0.12) if dur >= 24.0 else 0
        end_max = max(start_min + 1, int(len(win_e) * 0.90))
        best_f = start_min + int(np.argmax(win_e[start_min:end_max]))
        t0 = round(best_f * 0.25, 2)
        t1 = round(min(dur, t0 + win_s), 2)
        return t0, t1

    @staticmethod
    def analyze_reference_singer_timbre(ref_vocal_path: str | Path) -> Dict[str, object]:
        """
        Measures a 6-band spectral timbre profile (140, 350, 900, 2200, 4800, 9500 Hz),
        spectral centroid, and estimated vocal register from any reference singer clip.
        """
        raw, sr = AudioMasteringEngine.load_audio(ref_vocal_path)
        st = VoiceReplacerEngine._ensure_stereo(raw)
        mono = 0.5 * (st[:, 0] + st[:, 1])
        # Cap analysis to first 35s of active vocal energy for speed
        max_n = min(len(mono), int(sr * 35))
        mono = mono[:max_n]
        if len(mono) < 512:
            raise RuntimeError("Reference vocal clip is too short to analyze.")

        freqs, _, Z = stft(mono, fs=sr, nperseg=2048, noverlap=1024)
        mag = np.abs(Z) + 1e-10
        frame_e = np.mean(mag ** 2, axis=0)
        thr = float(np.percentile(frame_e, 55))
        active = mag[:, frame_e >= thr] if np.any(frame_e >= thr) else mag
        avg_spec = np.mean(active, axis=1)

        band_centers = (140.0, 350.0, 900.0, 2200.0, 4800.0, 9500.0)
        band_edges = ((95.0, 220.0), (220.0, 560.0), (560.0, 1450.0), (1450.0, 3300.0), (3300.0, 6800.0), (6800.0, 13500.0))
        band_db = []
        for lo, hi in band_edges:
            m = (freqs >= lo) & (freqs <= min(hi, sr * 0.48))
            val = float(np.mean(avg_spec[m])) if np.any(m) else 1e-6
            band_db.append(20.0 * np.log10(max(val, 1e-9)))
        mean_db = float(np.mean(band_db))
        rel_db = [round(v - mean_db, 2) for v in band_db]

        v_mask = (freqs >= 140.0) & (freqs <= min(5500.0, sr * 0.45))
        centroid_hz = float(np.sum(freqs[v_mask] * avg_spec[v_mask]) / max(1e-9, np.sum(avg_spec[v_mask])))
        return {
            "ref_path": str(ref_vocal_path),
            "ref_name": Path(ref_vocal_path).name,
            "band_centers_hz": list(band_centers),
            "rel_band_db": rel_db,
            "centroid_hz": round(centroid_hz, 1),
        }

    @staticmethod
    def compute_recommended_formant_pct(src_voc_path: str | Path, ref_profile: Dict[str, object]) -> int:
        """Computes a smooth vocal-tract formant shift (%) aligning source centroid toward reference singer."""
        try:
            src_prof = VoiceReplacerEngine.analyze_reference_singer_timbre(src_voc_path)
            src_c = float(src_prof.get("centroid_hz", 1200.0))
            ref_c = float(ref_profile.get("centroid_hz", 1200.0))
            ratio = ref_c / max(200.0, src_c)
            pct = int(round((ratio - 1.0) * 42.0))
            return max(-16, min(16, pct))
        except Exception:
            return 0

    @staticmethod
    def apply_reference_timbre_transfer(
        voc_stereo: np.ndarray,
        sr: int,
        ref_profile: Dict[str, object],
        amount_pct: float = 65.0,
    ) -> np.ndarray:
        """
        Applies bounded (+/-4.5 dB) 6-band spectral timbre matching so the replaced vocal
        adopts the tonal warmth, mid presence, and air sheen of a reference singer clip.
        """
        amt = max(0.0, min(1.0, float(amount_pct) / 100.0))
        voc = VoiceReplacerEngine._ensure_stereo(voc_stereo)
        if amt <= 0.02 or len(voc) < 512:
            return voc
        ref_rel = list(ref_profile.get("rel_band_db") or [])
        centers = list(ref_profile.get("band_centers_hz") or (140.0, 350.0, 900.0, 2200.0, 4800.0, 9500.0))
        if len(ref_rel) != len(centers):
            return voc

        mono = 0.5 * (voc[:, 0] + voc[:, 1])
        freqs, _, Z = stft(mono[:min(len(mono), int(sr * 30))], fs=sr, nperseg=2048, noverlap=1024)
        avg_spec = np.mean(np.abs(Z), axis=1) + 1e-10
        band_edges = ((95.0, 220.0), (220.0, 560.0), (560.0, 1450.0), (1450.0, 3300.0), (3300.0, 6800.0), (6800.0, 13500.0))
        cur_db = []
        for lo, hi in band_edges:
            m = (freqs >= lo) & (freqs <= min(hi, sr * 0.48))
            cur_db.append(20.0 * np.log10(max(float(np.mean(avg_spec[m])) if np.any(m) else 1e-6, 1e-9)))
        cur_mean = float(np.mean(cur_db))
        cur_rel = [v - cur_mean for v in cur_db]

        out = voc.astype(np.float32)
        for fc, r_db, c_db in zip(centers, ref_rel, cur_rel):
            if fc >= sr * 0.44:
                continue
            delta = float(np.clip((float(r_db) - float(c_db)) * 0.55 * amt, -4.5, 4.5))
            if abs(delta) >= 0.25:
                out = AudioBiquadFilter("peaking", float(fc), float(sr), q=1.1, gain_db=delta).process(out)
        return out.astype(np.float64)

    @staticmethod
    def splice_replaced_region(
        orig_stereo: np.ndarray,
        replaced_stereo: np.ndarray,
        sr: int,
        start_sec: float,
        end_sec: float,
        xfade_ms: float = 80.0,
    ) -> np.ndarray:
        """
        Splices replaced_stereo into orig_stereo strictly between [start_sec, end_sec]
        with smooth equal-power cosine crossfades at both edges.
        """
        orig = VoiceReplacerEngine._ensure_stereo(orig_stereo)
        rep = VoiceReplacerEngine._ensure_stereo(replaced_stereo)
        n = min(len(orig), len(rep))
        if n <= 0:
            return orig
        out = orig[:n].copy()
        s_idx = max(0, min(n, int(round(float(start_sec) * sr))))
        e_idx = max(s_idx, min(n, int(round(float(end_sec) * sr))))
        if e_idx <= s_idx:
            return out

        xf = min(max(16, int(round((float(xfade_ms) / 1000.0) * sr))), max(1, (e_idx - s_idx) // 3))
        mask = np.zeros(n, dtype=np.float64)
        mask[s_idx:e_idx] = 1.0
        if xf > 1:
            ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, xf)))
            mask[s_idx:s_idx + xf] = ramp
            mask[e_idx - xf:e_idx] = ramp[::-1]
        return out * (1.0 - mask[:, None]) + rep[:n] * mask[:, None]

    @staticmethod
    def remix_new_voice_with_backing(
        new_voice_path: str | Path,
        instrumental_path: str | Path,
        output_mix_path: str | Path,
        vocal_gain_db: float = 0.5,
        backing_gain_db: float = -1.0,
        de_fingerprint_backing: bool = True,
        room_glue_pct: float = 24.0,
        chorus_harmony_pct: float = 0.0,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict:
        """
        Re-mixes the newly generated/converted voice cleanly over the instrumental backing:
        - Aligns sample rates & lengths automatically
        - Lightly de-fingerprints backing (subtle tape hysteresis + vocal pocket carve)
        - Applies studio room glue & -1.0 dBTP safety ceiling, strips WAV metadata chunks
        - Returns before/after human voice & AI-risk diagnostics.
        """
        if progress_callback:
            progress_callback(78, "🎛️ Glueing new voice over backing with studio room acoustics...")

        v_raw, v_sr = AudioMasteringEngine.load_audio(new_voice_path)
        b_raw, b_sr = AudioMasteringEngine.load_audio(instrumental_path)
        voc = VoiceReplacerEngine._ensure_stereo(v_raw)
        bak = VoiceReplacerEngine._ensure_stereo(b_raw)

        # Resample vocal to backing SR if needed (librosa if present, else native scipy.signal.resample_poly)
        if v_sr != b_sr:
            try:
                import librosa
                v_l = librosa.resample(voc[:, 0].astype(np.float32), orig_sr=v_sr, target_sr=b_sr)
                v_r = librosa.resample(voc[:, 1].astype(np.float32), orig_sr=v_sr, target_sr=b_sr)
                voc = np.stack([v_l, v_r], axis=1).astype(np.float64)
            except Exception:
                try:
                    import math
                    from scipy.signal import resample_poly
                    g = math.gcd(int(b_sr), int(v_sr))
                    up, down = int(b_sr) // g, int(v_sr) // g
                    v_l = resample_poly(voc[:, 0], up, down)
                    v_r = resample_poly(voc[:, 1], up, down)
                    voc = np.stack([v_l, v_r], axis=1).astype(np.float64)
                except Exception:
                    pass
        sr = b_sr

        n = max(len(voc), len(bak))
        if len(voc) < n:
            voc = np.pad(voc, ((0, n - len(voc)), (0, 0)))
        if len(bak) < n:
            bak = np.pad(bak, ((0, n - len(bak)), (0, 0)))

        # Subtle analog warmth + Dynamic Mid-Channel Vocal Pocket Carve on Suno instrumental backing
        if de_fingerprint_backing:
            bak_drive = 1.12
            bak = 0.94 * bak + 0.06 * (np.tanh(bak * bak_drive) / np.tanh(bak_drive))

            # Dynamic Mid-Channel Vocal Pocket Carve (1.1 - 3.4 kHz ducks up to ~1.9 dB ONLY when singing)
            nyq = 0.5 * float(sr)
            if nyq > 4000.0 and n > int(sr * 0.1):
                v_mono = 0.5 * (voc[:, 0] + voc[:, 1])
                v_env = np.sqrt(gaussian_filter1d(v_mono ** 2, sigma=max(8.0, sr * 0.028)) + 1e-12)
                v_pk = float(np.percentile(v_env, 92)) + 1e-9
                v_gate = np.clip((v_env - v_pk * 0.12) / max(1e-6, v_pk * 0.65), 0.0, 1.0)
                mid_b = 0.5 * (bak[:, 0] + bak[:, 1])
                side_b = 0.5 * (bak[:, 0] - bak[:, 1])
                sos_pkt = butter(2, [650.0 / nyq, min(3400.0, nyq * 0.85) / nyq], btype="bandpass", output="sos")
                mid_pkt = sosfiltfilt(sos_pkt, mid_b)
                mid_carved = mid_b - (0.22 * v_gate) * mid_pkt
                bak = np.stack([mid_carved + side_b, mid_carved - side_b], axis=1)

            # Gentle damped early room reflection on backing to match vocal studio space
            if room_glue_pct > 2.0 and n > int(sr * 0.05) and nyq > 4800.0:
                sos_r = butter(2, [260.0 / nyq, 4200.0 / nyq], btype="bandpass", output="sos")
                bak_r = sosfiltfilt(sos_r, bak, axis=0)
                d1 = int(sr * 0.014)
                d2 = int(sr * 0.029)
                wet_g = 0.038 * (float(room_glue_pct) / 100.0)
                wet = np.zeros_like(bak)
                wet[d1:, 0] += bak_r[:-d1, 1] * wet_g
                wet[d2:, 1] += bak_r[:-d2, 0] * wet_g
                bak = bak + wet

        if chorus_harmony_pct > 2.0:
            voc = VoiceReplacerEngine.apply_chorus_harmony_stack(voc, sr, chorus_harmony_pct=chorus_harmony_pct)

        v_lin = 10.0 ** (float(vocal_gain_db) / 20.0)
        b_lin = 10.0 ** (float(backing_gain_db) / 20.0)
        mix = (voc * v_lin) + (bak * b_lin)

        # Soft-knee analog bus glue & -1.0 dBTP headroom ceiling
        mix = np.tanh(mix * 1.05) / np.tanh(1.05)
        pk = float(np.max(np.abs(mix))) if mix.size else 0.0
        ceil_lin = 10.0 ** (-1.0 / 20.0)
        if pk > ceil_lin:
            mix = mix * (ceil_lin / pk)

        out_p = Path(output_mix_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out_p), mix, sr, subtype="PCM_24")

        scan = AudioMasteringEngine.scan_suno_artifacts(mix, sr)
        ai_diag = AudioMasteringEngine.scan_ai_distribution_risk(mix, sr, file_path=str(out_p))

        if progress_callback:
            progress_callback(100, f"✅ New Voice Mix Ready: {out_p.name}")

        return {
            "output_path": str(out_p),
            "sample_rate": sr,
            "human_voice_score": int(scan.get("human_voice_score", 86)),
            "ai_risk_score": int(ai_diag.get("ai_risk_score", 24)),
            "lufs": float(AudioMasteringEngine.measure_lufs(mix, sr)),
            "true_peak": float(AudioMasteringEngine.measure_true_peak(mix)),
        }

    @staticmethod
    def run_full_voice_replacement(
        input_path: str | Path,
        out_dir: str | Path,
        backend: str = "offline",
        profile_name: str = "✨ Silky Velvet Pop Male (LA-2A Smooth)",
        formant_pct: Optional[int] = None,
        pitch_semitones: Optional[int] = None,
        human_depth_pct: int = 62,
        smoothness_pct: Optional[float] = None,
        voice_blend_pct: Optional[float] = None,
        vocal_gain_db: float = 0.5,
        backing_gain_db: float = -1.0,
        room_glue_pct: float = 24.0,
        rvc_model_path: str = "",
        rvc_cli_path: str = "",
        eleven_api_key: str = "",
        eleven_voice_id: str = "",
        custom_vocal_path: str = "",
        chorus_harmony_pct: float = 0.0,
        ref_timbre_path: str = "",
        ref_timbre_pct: float = 65.0,
        replace_range_mode: str = "full",
        region_start_sec: float = 0.0,
        region_end_sec: float = 0.0,
        use_stem_cache: bool = True,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict:
        """End-to-end 1-Click pipeline: Cached Split -> Replace/Timbre-Match -> Chorus Harmony -> Region Splice -> Studio Re-Mix."""
        in_p = Path(input_path)
        work_dir = Path(out_dir) / f"{in_p.stem}_VoiceStudio"
        work_dir.mkdir(parents=True, exist_ok=True)

        stems = VoiceReplacerEngine.separate_vocals_and_instrumental(
            in_p, work_dir, prefer_demucs=True, use_cache=use_stem_cache, progress_callback=progress_callback
        )
        voc_in = stems["vocals_path"]
        inst_in = stems["instrumental_path"]
        new_voc_path = work_dir / f"{in_p.stem}_new_voice.wav"

        # Optional Reference Singer Timbre-Match analysis
        ref_profile: Optional[Dict[str, object]] = None
        if ref_timbre_path and Path(ref_timbre_path).exists():
            try:
                if progress_callback:
                    progress_callback(40, f"🎯 Matching reference singer timbre: {Path(ref_timbre_path).name}...")
                ref_profile = VoiceReplacerEngine.analyze_reference_singer_timbre(ref_timbre_path)
                if formant_pct is None:
                    formant_pct = VoiceReplacerEngine.compute_recommended_formant_pct(voc_in, ref_profile)
            except Exception:
                ref_profile = None

        b_key = str(backend or "offline").lower()
        if "rvc" in b_key:
            converted_voc = VoiceReplacerEngine.convert_voice_rvc_cli(
                voc_in,
                new_voc_path,
                model_path=rvc_model_path,
                rvc_python_or_cli=rvc_cli_path,
                pitch_semitones=int(pitch_semitones or 0),
                progress_callback=progress_callback,
            )
        elif "eleven" in b_key:
            converted_voc = VoiceReplacerEngine.convert_voice_elevenlabs_sts(
                voc_in,
                new_voc_path,
                api_key=eleven_api_key,
                voice_id=eleven_voice_id,
                progress_callback=progress_callback,
            )
        elif "custom" in b_key:
            cp = Path(str(custom_vocal_path or "").strip())
            if not cp.exists():
                raise RuntimeError("Select a valid custom vocal .wav/.mp3 file first.")
            converted_voc = str(cp)
        else:
            converted_voc = VoiceReplacerEngine.resynthesize_new_voice_offline(
                voc_in,
                new_voc_path,
                profile_name=profile_name,
                formant_pct=formant_pct,
                pitch_semitones=pitch_semitones,
                human_depth_pct=human_depth_pct,
                smoothness_pct=smoothness_pct,
                voice_blend_pct=voice_blend_pct,
                progress_callback=progress_callback,
            )

        # Apply Reference Singer 6-band spectral timbre transfer when provided
        if ref_profile and float(ref_timbre_pct) > 2.0 and Path(converted_voc).exists():
            try:
                cv_raw, cv_sr = AudioMasteringEngine.load_audio(converted_voc)
                cv_matched = VoiceReplacerEngine.apply_reference_timbre_transfer(
                    cv_raw, cv_sr, ref_profile, amount_pct=float(ref_timbre_pct)
                )
                ref_out_p = work_dir / f"{in_p.stem}_new_voice_refmatch.wav"
                sf.write(str(ref_out_p), cv_matched, cv_sr, subtype="PCM_24")
                converted_voc = str(ref_out_p)
            except Exception:
                pass

        # For RVC / ElevenLabs / Custom vocals, apply gentle studio silk polish if requested
        eff_sm = float(85.0 if smoothness_pct is None else smoothness_pct)
        if b_key != "offline" and eff_sm > 5.0 and Path(converted_voc).exists():
            try:
                cv_raw, cv_sr = AudioMasteringEngine.load_audio(converted_voc)
                cv_silk = VoiceReplacerEngine.apply_studio_vocal_silk_chain(
                    cv_raw,
                    sr=cv_sr,
                    smoothness_pct=eff_sm * 0.65,
                    chest_db=0.8,
                    air_db=1.0,
                    room_halo_pct=max(10.0, float(room_glue_pct) * 0.7),
                )
                silk_p = work_dir / f"{in_p.stem}_new_voice_silk.wav"
                sf.write(str(silk_p), cv_silk, cv_sr, subtype="PCM_24")
                converted_voc = str(silk_p)
            except Exception:
                pass

        final_mix_path = Path(out_dir) / f"{in_p.stem}_NewVoice_24bit.wav"
        mix_res = VoiceReplacerEngine.remix_new_voice_with_backing(
            new_voice_path=converted_voc,
            instrumental_path=inst_in,
            output_mix_path=final_mix_path,
            vocal_gain_db=vocal_gain_db,
            backing_gain_db=backing_gain_db,
            de_fingerprint_backing=True,
            room_glue_pct=room_glue_pct,
            chorus_harmony_pct=chorus_harmony_pct,
            progress_callback=progress_callback,
        )

        # Optional Section-Only Selective Replace (Chorus-Only or Waveform IN-OUT Region)
        rmode = str(replace_range_mode or "full").strip().lower()
        applied_region: Optional[Tuple[float, float]] = None
        if rmode in ("chorus", "inout", "region"):
            try:
                orig_raw, orig_sr = AudioMasteringEngine.load_audio(in_p)
                rep_raw, rep_sr = AudioMasteringEngine.load_audio(final_mix_path)
                if orig_sr == rep_sr:
                    if rmode == "chorus":
                        t0, t1 = VoiceReplacerEngine.detect_chorus_window(in_p, window_sec=20.0)
                    else:
                        t0, t1 = float(region_start_sec), float(region_end_sec)
                    if t1 > t0 + 0.5:
                        spliced = VoiceReplacerEngine.splice_replaced_region(
                            orig_raw, rep_raw, orig_sr, start_sec=t0, end_sec=t1, xfade_ms=80.0
                        )
                        sf.write(str(final_mix_path), spliced, orig_sr, subtype="PCM_24")
                        applied_region = (round(t0, 2), round(t1, 2))
            except Exception:
                pass

        return {
            **mix_res,
            "sep_method": stems["method"],
            "stem_cached": bool(stems.get("cached", False)),
            "vocals_path": voc_in,
            "instrumental_path": inst_in,
            "new_voice_path": converted_voc,
            "backend": backend,
            "profile_name": profile_name,
            "smoothness_pct": eff_sm,
            "voice_blend_pct": float(88.0 if voice_blend_pct is None else voice_blend_pct),
            "chorus_harmony_pct": float(chorus_harmony_pct),
            "ref_timbre_name": str(ref_profile.get("ref_name", "")) if ref_profile else "",
            "replace_region": applied_region,
        }

    @staticmethod
    def render_10s_chorus_preview(
        input_path: str | Path,
        out_dir: str | Path,
        cfg: Optional[Dict] = None,
        window_sec: float = 10.0,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict:
        """
        Instant ~1-2s A/B Voice Preview: slices the loudest 10s vocal chorus window,
        runs the configured voice replace + timbre match + chorus harmony on that clip only,
        and loudness-matches A (Original) vs B (New Voice) for immediate audition.
        """
        c = dict(cfg or {})
        in_p = Path(input_path)
        prev_dir = Path(out_dir) / "_preview_10s"
        prev_dir.mkdir(parents=True, exist_ok=True)

        if progress_callback:
            progress_callback(12, "🎯 Locating 10s loudest chorus hook window...")

        raw, sr = AudioMasteringEngine.load_audio(in_p)
        st = VoiceReplacerEngine._ensure_stereo(raw)
        t0, t1 = VoiceReplacerEngine.detect_chorus_window(in_p, window_sec=window_sec)
        s0 = max(0, int(round(t0 * sr)))
        s1 = min(len(st), max(s0 + int(sr * 1.0), int(round(t1 * sr))))
        clip = st[s0:s1]

        orig_clip_p = prev_dir / f"{in_p.stem}_preview_A_orig.wav"
        sf.write(str(orig_clip_p), clip, sr, subtype="PCM_24")

        res = VoiceReplacerEngine.run_full_voice_replacement(
            input_path=orig_clip_p,
            out_dir=prev_dir,
            backend=str(c.get("backend", "offline")),
            profile_name=str(c.get("profile_name", "✨ Silky Velvet Pop Male (LA-2A Smooth)")),
            formant_pct=c.get("formant_pct"),
            pitch_semitones=c.get("pitch_semitones"),
            human_depth_pct=int(c.get("human_depth_pct", 62)),
            smoothness_pct=c.get("smoothness_pct"),
            voice_blend_pct=c.get("voice_blend_pct"),
            vocal_gain_db=float(c.get("vocal_gain_db", 0.5)),
            backing_gain_db=float(c.get("backing_gain_db", -1.0)),
            room_glue_pct=float(c.get("room_glue_pct", 24.0)),
            rvc_model_path=str(c.get("rvc_model_path", "")),
            rvc_cli_path=str(c.get("rvc_cli_path", "")),
            eleven_api_key=str(c.get("eleven_api_key", "")),
            eleven_voice_id=str(c.get("eleven_voice_id", "")),
            custom_vocal_path=str(c.get("custom_vocal_path", "")),
            chorus_harmony_pct=float(c.get("chorus_harmony_pct", 0.0)),
            ref_timbre_path=str(c.get("ref_timbre_path", "")),
            ref_timbre_pct=float(c.get("ref_timbre_pct", 65.0)),
            replace_range_mode="full",
            use_stem_cache=True,
            progress_callback=progress_callback,
        )

        # Loudness-match Original A clip to B New Voice preview so A/B comparison is fair
        rep_clip_p = Path(res["output_path"])
        try:
            a_raw, _ = AudioMasteringEngine.load_audio(orig_clip_p)
            b_raw, _ = AudioMasteringEngine.load_audio(rep_clip_p)
            a_rms = float(np.sqrt(np.mean(a_raw ** 2) + 1e-12))
            b_rms = float(np.sqrt(np.mean(b_raw ** 2) + 1e-12))
            if a_rms > 1e-6 and b_rms > 1e-6:
                gain = float(np.clip(b_rms / a_rms, 0.35, 2.8))
                a_matched = np.clip(a_raw * gain, -0.96, 0.96)
                sf.write(str(orig_clip_p), a_matched, sr, subtype="PCM_24")
        except Exception:
            pass

        return {
            "preview_only": True,
            "preview_orig_path": str(orig_clip_p),
            "preview_new_path": str(rep_clip_p),
            "window_start_sec": t0,
            "window_end_sec": t1,
            "human_voice_score": int(res.get("human_voice_score", 86)),
            "ai_risk_score": int(res.get("ai_risk_score", 24)),
            "profile_name": str(res.get("profile_name", "")),
            "stem_cached": bool(res.get("stem_cached", False)),
            "ref_timbre_name": str(res.get("ref_timbre_name", "")),
        }
