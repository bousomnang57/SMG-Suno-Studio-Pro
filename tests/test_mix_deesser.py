"""
Regression: the full-mix de-esser must engage in a bass-heavy mix (the stem de-esser never did),
cut short sibilant bursts, and leave steady hi-hat / air content essentially untouched.
"""
import os
import sys
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.audio_mastering_engine import AudioMasteringEngine as E, AudioBiquadFilter


def _band_rms_db(x, sr, lo, hi, mask=None):
    b = AudioBiquadFilter.cascade_process(x, [AudioBiquadFilter("high_pass", lo, float(sr), q=0.8),
                                              AudioBiquadFilter("low_pass", hi, float(sr), q=0.8)])
    m = b.mean(1)
    if mask is not None:
        m = m[mask]
    return 20 * np.log10(np.sqrt(np.mean(m ** 2)) + 1e-12)


def run():
    sr = 44100; n = sr * 8; t = np.arange(n) / sr
    rng = np.random.default_rng(11)
    bass = 0.45 * np.sin(2 * np.pi * 55 * t)
    voice = 0.12 * np.sin(2 * np.pi * 220 * t) * (1 + 0.5 * np.sin(2 * np.pi * 660 * t))  # vocal core 1-4 kHz harmonics
    voice += 0.05 * np.sin(2 * np.pi * 2200 * t)
    hats = AudioBiquadFilter("high_pass", 9000.0, float(sr), q=0.7).process(rng.normal(0, 0.03, n).astype(np.float32))
    sib = np.zeros(n, dtype=np.float32); burst = np.zeros(n, dtype=bool)
    noise = AudioBiquadFilter.cascade_process(rng.normal(0, 1, n).astype(np.float32),
                                              [AudioBiquadFilter("high_pass", 5500.0, float(sr), q=0.8),
                                               AudioBiquadFilter("low_pass", 8500.0, float(sr), q=0.8)])
    for s in np.arange(0.5, 8.0, 0.9):
        a, b = int(s * sr), int((s + 0.11) * sr)
        sib[a:b] = noise[a:b] * 0.35 * np.hanning(b - a); burst[a:b] = True
    mono = (bass + voice + hats + sib).astype(np.float32)
    x = np.stack([mono, mono], 1)

    old = E.apply_dynamic_deesser(x, sr, amount_pct=60.0)
    new = E.apply_mix_deesser(x, sr, amount_pct=60.0)

    sib_in = _band_rms_db(x, sr, 5200, 9000, burst)
    sib_old = _band_rms_db(old, sr, 5200, 9000, burst)
    sib_new = _band_rms_db(new, sr, 5200, 9000, burst)
    hats_in = _band_rms_db(x, sr, 10000, 16000, ~burst)
    hats_new = _band_rms_db(new, sr, 10000, 16000, ~burst)
    print(f"  sibilant bursts: in {sib_in:.1f} dB, stem de-esser {sib_old:.1f} dB, mix de-esser {sib_new:.1f} dB")
    print(f"  steady hats between bursts: in {hats_in:.1f} dB, mix de-esser {hats_new:.1f} dB")
    assert abs(sib_old - sib_in) < 0.3, "stem de-esser was expected to stay inactive on a full mix"
    assert sib_in - sib_new >= 2.0, f"mix de-esser should cut sibilant bursts by >= 2 dB, got {sib_in - sib_new:.2f}"
    assert abs(hats_in - hats_new) < 0.5, f"steady hats changed by {hats_in - hats_new:.2f} dB"
    assert np.all(np.isfinite(new))
    print("MIX_DEESSER_TEST=OK")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    run()
