"""Vocal bypass must hold even when a 4-stem fader is moved.

Moving any stem fader routes audio through the stem path. Before the fix, the stem
path ran the full Human Voice chain (booth, mic, formant, jitter, breath, double-track)
even with Vocal switched off in the Signal strip.
"""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import soundfile as sf
from app.audio_mastering_engine import AudioMasteringEngine as E


def _make_song(path: Path, sr: int = 44100, secs: int = 8):
    t = np.arange(sr * secs) / sr
    rng = np.random.default_rng(5)
    voice = np.sin(2 * np.pi * 220 * t + 3 * np.sin(2 * np.pi * 5 * t)) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.5 * t))
    bed = 0.25 * np.sin(2 * np.pi * 55 * t) + 0.02 * rng.standard_normal(len(t))
    stereo = np.stack([voice + bed + 0.1 * np.sin(2 * np.pi * 330 * t), voice + bed - 0.1 * np.sin(2 * np.pi * 330 * t)], 1)
    sf.write(path, stereo / np.max(np.abs(stereo)) * 0.5, sr, subtype="PCM_24")


def _render(src: Path, out: Path, jitter: float) -> np.ndarray:
    E.process_master(
        str(src), str(out),
        target_preset="Spotify & YouTube (-14.0 LUFS)",
        bypass_human_vocal=True, stem_vocals_db=1.5,
        vocal_jitter_shimmer_pct=jitter, vocal_breath_fry_pct=jitter, vocal_double_track_pct=jitter,
        dither_tpdf=False,
    )
    y, _ = sf.read(str(out), dtype="float64")
    return y


def run():
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / "song.wav"
        _make_song(src)
        a = _render(src, Path(td) / "a.wav", 0.0)
        b = _render(src, Path(td) / "b.wav", 85.0)
        n = min(len(a), len(b))
        diff_db = 20 * np.log10(np.max(np.abs(a[:n] - b[:n])) + 1e-12)
        print(f"Vocal bypassed + stem fader: texture 0% vs 85% max difference = {diff_db:.1f} dBFS")
        assert len(a) == len(b), "texture stages must not run (double-track/breath change length or content)"
        assert diff_db < -90.0, "vocal texture stages still ran with Vocal bypassed"
    print("OK: vocal bypass holds with stem faders")


if __name__ == "__main__":
    run()
    sys.stdout.flush()
    os._exit(0)
