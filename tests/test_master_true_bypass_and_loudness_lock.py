"""
Regression: Mode 6 Bypass All is a true bypass, and the post-limiter loudness lock never overshoots.
- Bypass All: output has the same length as the input and differs only by a loudness-match gain,
  capped so the true peak stays under the ceiling.
- Loudness lock: chains whose pre-clip drive overshoots (e.g. FL Studio 2026.2 Emphasis Pro)
  are trimmed back to the target LUFS.
"""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import soundfile as sf
from app.audio_mastering_engine import AudioMasteringEngine as E


def _make_song(path: Path, sr: int = 44100, secs: int = 10):
    t = np.arange(sr * secs) / sr
    rng = np.random.default_rng(3)
    kick = np.zeros_like(t)
    for b in np.arange(0, secs, 0.5):
        i = int(b * sr); n = int(0.2 * sr); tt = np.arange(n) / sr
        kick[i:i + n] += np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
    mix = 0.5 * kick + 0.3 * np.sin(2 * np.pi * 55 * t) + sum(0.08 * np.sin(2 * np.pi * f * t) for f in (220, 277.2, 329.6))
    mix += rng.normal(0, 0.02, len(t))
    stereo = np.stack([mix, 0.95 * mix], 1)
    sf.write(path, stereo / np.max(np.abs(stereo)) * 0.5, sr, subtype="PCM_16")


def run():
    tmp = Path(tempfile.mkdtemp())
    src = tmp / "song.wav"
    _make_song(src)
    x, sr = sf.read(src, always_2d=True)

    out = tmp / "bypass.wav"
    res = E.process_master(src, out, target_preset="Spotify & YouTube (-14.0 LUFS)", bypass_all=True,
                           micro_tempo_pct=40.0, tape_warmth=0.5, reverb_mix=0.2, add_room_depth=True)
    y, _ = sf.read(out, always_2d=True)
    assert len(y) == len(x), (len(y), len(x))
    g = res["limiter_telemetry"]["match_gain_db"]
    resid = np.max(np.abs(y / 10 ** (g / 20) - x))
    assert resid < 10 ** (-60 / 20), f"bypass residual {20 * np.log10(resid):.1f} dB"
    assert abs(res["final_lufs"] - (-14.0)) < 0.2 or res["final_tp"] <= res["max_tp_dbtp"] + 0.05
    print(f"  ✓ Bypass All: same length, residual {20 * np.log10(resid + 1e-12):.0f} dB after {g:+.2f} dB match")

    loud = tmp / "loud.wav"
    sf.write(loud, np.clip(x * 3.5, -0.999, 0.999), sr, subtype="PCM_24")
    res = E.process_master(loud, tmp / "loud_out.wav", target_preset="CD / Broadcast (-9.0 LUFS)",
                           bypass_all=True, custom_ceiling_dbtp=-1.2)
    assert res["final_tp"] <= -1.2 + 0.05, res["final_tp"]
    print(f"  ✓ Bypass All gain capped at ceiling (TP {res['final_tp']:.2f} dBTP)")

    res = E.process_master(src, tmp / "emph.wav", target_preset="Spotify & YouTube (-14.0 LUFS)",
                           emphasis_limiter_mode="Modern Loud (EDM/Club)", emphasis_pre_clip_db=4.0)
    assert res["final_lufs"] <= -14.0 + 0.35, res["final_lufs"]
    assert res["final_tp"] <= res["max_tp_dbtp"] + 0.1, res["final_tp"]
    print(f"  ✓ Loudness lock: pre-clip drive lands at {res['final_lufs']:.2f} LUFS (target -14)")

    print("TRUE_BYPASS_AND_LOUDNESS_LOCK_TEST=OK")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    run()
