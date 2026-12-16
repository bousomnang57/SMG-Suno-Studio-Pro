import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf

from app.audio_mastering_engine import AudioMasteringEngine


def _make_voice_mix(
    f0_hz: float,
    sr: int = 44100,
    dur: float = 16.0,
    intro_sec: float = 0.0,
    bright_cymbals: bool = False,
    heavy_808: bool = False,
    formants=(600.0, 1400.0, 2600.0),
) -> np.ndarray:
    """Synthesizes a realistic vocal harmonic stack (with formants + vibrato) + stereo backing."""
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / float(sr)
    rng = np.random.default_rng(int(f0_hz * 10) + 7)

    # Center lead vocal with natural pitch vibrato (+/-1.2%), phrase envelope, and vowel formants
    vib = 1.0 + 0.012 * np.sin(2.0 * np.pi * 5.2 * t)
    phase = 2.0 * np.pi * np.cumsum(f0_hz * vib) / float(sr)
    voc = np.zeros(n, dtype=np.float32)
    f1, f2, f3 = formants
    for h in range(1, 16):
        fh = f0_hz * h
        if fh > 4500.0:
            break
        # Vocal-tract formant resonance weights
        w = (
            1.0 / (h ** 0.75)
            * (
                1.0
                + 1.6 * np.exp(-0.5 * ((fh - f1) / 180.0) ** 2)
                + 1.2 * np.exp(-0.5 * ((fh - f2) / 280.0) ** 2)
                + 0.7 * np.exp(-0.5 * ((fh - f3) / 420.0) ** 2)
            )
        )
        voc += (w * np.sin(h * phase)).astype(np.float32)
    voc /= max(1e-4, float(np.max(np.abs(voc))))
    # Phrase gating + intro mute
    phrase = (0.20 + 0.80 * np.maximum(0.0, np.sin(2.0 * np.pi * 0.45 * t)) ** 1.5).astype(np.float32)
    if intro_sec > 0.0:
        phrase[t < intro_sec] = 0.0
    voc = voc * phrase * 0.28

    # Wide stereo guitar/pad backing (decorrelated L/R)
    pad_l = (0.12 * np.sin(2.0 * np.pi * 330.0 * t) + 0.08 * np.sin(2.0 * np.pi * 660.0 * t)).astype(np.float32)
    pad_r = (0.12 * np.sin(2.0 * np.pi * 330.0 * t + 1.9) + 0.08 * np.sin(2.0 * np.pi * 660.0 * t + 2.3)).astype(np.float32)

    # Optional bright stereo hi-hats/cymbals (used to fool old spectral centroid detector!)
    if bright_cymbals:
        hh_env = (np.maximum(0.0, np.sin(2.0 * np.pi * 4.0 * t)) ** 6).astype(np.float32)
        n_l = rng.normal(0.0, 1.0, n).astype(np.float32)
        n_r = rng.normal(0.0, 1.0, n).astype(np.float32)
        # Crude high-pass via first difference
        hh_l = np.diff(n_l, prepend=0.0) * hh_env * 0.16
        hh_r = np.diff(n_r, prepend=0.0) * hh_env * 0.16
        pad_l += hh_l
        pad_r += hh_r

    # Optional heavy 808 sub-bass (52 Hz, used to fool old low-centroid detector!)
    bass = np.zeros(n, dtype=np.float32)
    if heavy_808:
        b_env = (0.4 + 0.6 * np.maximum(0.0, np.cos(2.0 * np.pi * 1.5 * t)) ** 3).astype(np.float32)
        bass = (0.38 * b_env * np.sin(2.0 * np.pi * 52.0 * t) + 0.12 * b_env * np.sin(2.0 * np.pi * 104.0 * t)).astype(np.float32)

    left = voc + pad_l + bass
    right = voc + pad_r + bass
    return np.clip(np.stack([left, right], axis=1), -0.95, 0.95).astype(np.float32)


def test_vocal_profile_detection_and_new_voice_matching():
    sr = 44100

    # 1. Male Baritone (112 Hz) + BRIGHT CYMBALS (used to be mislabeled Bright/Female!)
    buf_m_bar = _make_voice_mix(112.0, sr=sr, dur=14.0, bright_cymbals=True, formants=(480.0, 1100.0, 2350.0))
    vp1 = AudioMasteringEngine.detect_vocal_profile(buf_m_bar, sr)
    print("CASE 1 Male Baritone + Cymbals:", vp1)
    assert vp1["vocal_gender"] == "Male", vp1
    assert "Baritone" in vp1["vocal_register"] and abs(vp1["vocal_f0_hz"] - 112.0) <= 12.0, vp1
    rec1 = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp1, "genre": "Pop", "mood": "Energetic", "artifacts": {"artifact_index": 50}},
        title="Neon Highway",
    )
    assert "Female" not in rec1["new_voice_profile"], rec1["new_voice_profile"]
    assert "Crooner" in rec1["new_voice_profile"] or "Male" in rec1["new_voice_profile"], rec1["new_voice_profile"]

    # 2. Male Tenor (158 Hz) AFTER 16-SECOND INSTRUMENTAL INTRO (40s track — old code only read 0..15s!)
    buf_m_ten = _make_voice_mix(158.0, sr=sr, dur=40.0, intro_sec=16.0, bright_cymbals=True, formants=(560.0, 1300.0, 2500.0))
    t0 = time.perf_counter()
    vp2 = AudioMasteringEngine.detect_vocal_profile(buf_m_ten, sr)
    dt2 = time.perf_counter() - t0
    print(f"CASE 2 Male Tenor after 16s Intro ({dt2*1000:.0f}ms):", vp2)
    assert dt2 < 0.8, f"detect_vocal_profile too slow: {dt2:.2f}s"
    assert vp2["vocal_gender"] == "Male", vp2
    assert "Tenor" in vp2["vocal_register"] and abs(vp2["vocal_f0_hz"] - 158.0) <= 14.0, vp2
    rec2 = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp2, "genre": "Pop", "mood": "Upbeat", "artifacts": {"artifact_index": 50}},
        title="City Lights",
    )
    assert rec2["new_voice_profile"] == "✨ Silky Velvet Pop Male (LA-2A Smooth)", rec2["new_voice_profile"]

    # 3. Female Alto (228 Hz) + HEAVY 808 SUB-BASS (used to be mislabeled Male!)
    buf_f_alt = _make_voice_mix(228.0, sr=sr, dur=14.0, heavy_808=True, formants=(680.0, 1650.0, 2850.0))
    vp3 = AudioMasteringEngine.detect_vocal_profile(buf_f_alt, sr)
    print("CASE 3 Female Alto + 808 Bass:", vp3)
    assert vp3["vocal_gender"] == "Female", vp3
    assert "Female" in vp3["vocal_register"] and abs(vp3["vocal_f0_hz"] - 228.0) <= 18.0, vp3
    rec3 = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp3, "genre": "R&B", "mood": "Smooth", "artifacts": {"artifact_index": 50}},
        title="Midnight Velvet",
    )
    assert "Female" in rec3["new_voice_profile"], rec3["new_voice_profile"]

    # 4. Female Soprano (310 Hz) Slow Ballad (old code forced Ballad -> Male Crooner!)
    buf_f_sop = _make_voice_mix(310.0, sr=sr, dur=14.0, heavy_808=False, formants=(750.0, 1850.0, 3100.0))
    vp4 = AudioMasteringEngine.detect_vocal_profile(buf_f_sop, sr)
    print("CASE 4 Female Soprano Ballad:", vp4)
    assert vp4["vocal_gender"] == "Female", vp4
    assert "Soprano" in vp4["vocal_register"] and abs(vp4["vocal_f0_hz"] - 310.0) <= 22.0, vp4
    rec4 = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp4, "genre": "Acoustic Ballad", "mood": "Emotional", "artifacts": {"artifact_index": 45}},
        title="Quiet Rain",
    )
    assert rec4["new_voice_profile"] == "✨ Smooth Studio R&B / Ballad Female (Neumann Silk)", rec4["new_voice_profile"]

    # 5. Khmer Female Alto vs Khmer Male Baritone vs Khmer Male Tenor
    rec_kh_f = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp3, "genre": "Acoustic", "mood": "Warm", "artifacts": {"artifact_index": 48}},
        title="ភ្លៀងធ្លាក់រាត្រី",
    )
    assert rec_kh_f["new_voice_profile"] == "✨ Warm Acoustic Khmer Velvet (Natural Smooth)", rec_kh_f["new_voice_profile"]

    rec_kh_mb = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp1, "genre": "Acoustic", "mood": "Warm", "artifacts": {"artifact_index": 48}},
        title="នឹកអូនរាល់យប់",
    )
    assert rec_kh_mb["new_voice_profile"] == "✨ Intimate Radio Crooner (Zero-Harsh Ribbon)", rec_kh_mb["new_voice_profile"]

    rec_kh_mt = AudioMasteringEngine.recommend_distro_bypass_profile(
        {**vp2, "genre": "Pop", "mood": "Warm", "artifacts": {"artifact_index": 48}},
        title="ស្នេហ៍ក្នុងក្តីសុបិន្ត",
    )
    assert rec_kh_mt["new_voice_profile"] == "✨ Romantic Khmer Acoustic Male (Warm Tenor)", rec_kh_mt["new_voice_profile"]

    # 6. Full analyze_track_full integration on WAV file
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "male_baritone_cymbals.wav"
        sf.write(str(p), buf_m_bar, sr, subtype="PCM_24")
        an = AudioMasteringEngine.analyze_track_full(p, use_cache=False)
        assert an["vocal_gender"] == "Male"
        assert "Baritone" in an["vocal_register"]
        assert 95.0 <= an["vocal_f0_hz"] <= 130.0
        assert an["vocal_confidence"] >= 70

    print("VOCAL_DETECT_V31_TEST=OK")


if __name__ == "__main__":
    test_vocal_profile_detection_and_new_voice_matching()
