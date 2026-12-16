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
from PyQt6.QtWidgets import QApplication

from app import dsp_fast_kernels as fk
from app.audio_mastering_engine import AudioBiquadFilter, AudioMasteringEngine
from app.ui.main_window import MainWindow


def _make_song_wav(path: Path, sr: int = 44100, dur: float = 12.0, freq_shift: float = 0.0):
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
    env = (0.28 + 0.72 * np.maximum(0.0, np.sin(2.0 * np.pi * 1.7 * t)) ** 2)
    f0 = 220.0 + freq_shift
    voc = env * (
        0.22 * np.sin(2 * np.pi * f0 * t)
        + 0.13 * np.sin(2 * np.pi * (f0 * 2.0) * t)
        + 0.08 * np.sin(2 * np.pi * 1450.0 * t)
        + 0.04 * np.sin(2 * np.pi * 6600.0 * t)
    )
    bass = 0.21 * np.sin(2 * np.pi * 56.0 * t)
    stereo = np.stack(
        [voc + bass + 0.06 * np.sin(2 * np.pi * 330.0 * t), voc + bass + 0.06 * np.sin(2 * np.pi * 331.4 * t)],
        axis=1,
    ).astype(np.float32)
    sf.write(str(path), stereo, sr, subtype="PCM_24")


def test_kernels_and_cascade_accuracy():
    fk.warmup_kernels()
    rng = np.random.default_rng(123)
    x = (rng.normal(0.0, 0.2, size=(44100 * 4, 2))).astype(np.float32)

    # 1. Cascade SOS vs sequential biquads (including <80 Hz sub-bass)
    filts = [
        AudioBiquadFilter("high_pass", 32.0, 44100.0, q=0.707),
        AudioBiquadFilter("low_shelf", 95.0, 44100.0, q=0.75, gain_db=1.2),
        AudioBiquadFilter("peaking", 310.0, 44100.0, q=1.6, gain_db=-2.0),
        AudioBiquadFilter("peaking", 2800.0, 44100.0, q=1.2, gain_db=1.0),
        AudioBiquadFilter("high_shelf", 11500.0, 44100.0, q=0.707, gain_db=1.5),
    ]
    y_seq = x.copy()
    for f in filts:
        y_seq = f.process(y_seq, linear_phase=False)
    y_cas = AudioBiquadFilter.cascade_process(x, filts, linear_phase=False)
    diff_min = float(np.max(np.abs(y_seq - y_cas)))
    assert diff_min < 2e-4, f"Min-phase cascade drift too high: {diff_min}"

    # Linear phase cascade
    y_lp_seq = x.copy()
    for f in filts[:3]:
        y_lp_seq = f.process(y_lp_seq, linear_phase=True)
    y_lp_cas = AudioBiquadFilter.cascade_process(x, filts[:3], linear_phase=True)
    diff_lp = float(np.max(np.abs(y_lp_seq - y_lp_cas)))
    assert diff_lp < 2e-4, f"Linear-phase cascade drift too high: {diff_lp}"

    # 2. Envelope & limiter kernel vs pure Python
    lv = rng.uniform(0.0, 1.0, size=10000).astype(np.float64)
    env_fast = fk.smooth_envelope_fast(lv, 0.002, 5.0, 60.0)
    assert np.all(np.isfinite(env_fast)) and env_fast.shape == lv.shape

    blk = np.linspace(0.2, 1.0, 500, dtype=np.float64)
    up_fast = fk.interp_blocks_f32(blk, 44100)
    up_ref = np.interp(np.linspace(0.0, 499.0, 44100), np.arange(500, dtype=np.float64), blk).astype(np.float32)
    assert float(np.max(np.abs(up_fast - up_ref))) < 1e-5

    print(f"KERNELS_ACCURACY=OK (HAS_NUMBA={fk.HAS_NUMBA}, diff_min={diff_min:.2e}, diff_lp={diff_lp:.2e})")


def test_parallel_batch_and_zero_reload_qc():
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    mv = win.master_view

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        try:
            tmp = Path(td)
            out_dir = tmp / "masters"
            wavs = []
            for i in range(4):
                p = tmp / f"Track_{i + 1:02d}_Suno.wav"
                _make_song_wav(p, sr=44100, dur=10.0, freq_shift=i * 18.0)
                wavs.append(p)

            # Verify precomputed_res QC reuse matches full disk QC
            single_out = out_dir / "qc_check.wav"
            res1 = AudioMasteringEngine.process_master(wavs[0], single_out, target_preset="All 25 Distributors Universal (-14.0 LUFS)")
            t0 = time.perf_counter()
            qc_fast = AudioMasteringEngine.validate_distribution_qc(single_out, "DistroKid", precomputed_res=res1)
            t_fast = time.perf_counter() - t0
            t0 = time.perf_counter()
            qc_disk = AudioMasteringEngine.validate_distribution_qc(single_out, "DistroKid")
            t_disk = time.perf_counter() - t0
            assert qc_fast["qc_passed"] == qc_disk["qc_passed"]
            assert abs(qc_fast["qc_score"] - qc_disk["qc_score"]) <= 5
            assert abs(qc_fast["lufs"] - qc_disk["lufs"]) < 0.05
            print(f"QC_REUSE=OK (fast={t_fast*1000:.1f}ms vs disk={t_disk*1000:.1f}ms, score={qc_fast['qc_score']})")

            # Full UI 4-Track Parallel Batch via 1-CLICK AUTO ALL!
            mv.tracks.clear()
            mv.chk_auto_detect_all_7_on_add.setChecked(False)
            for i, p in enumerate(wavs):
                mv.add_track_file(str(p), auto_select=(i == 0))
                mv.tracks[i]["checked"] = True
            mv.txt_output_dir.setText(str(out_dir))
            mv.chk_auto_keep_master.setChecked(False)
            mv.chk_deep_check_auto_all.setChecked(True)
            mv.chk_bypass_gen_ai_auto.setChecked(True)
            mv.chk_auto_replace_voice_auto_all.setChecked(False)
            mv.chk_auto_feed_distro_tab.setChecked(True)
            mv.combo_auto_target_distro.setCurrentText("DistroKid")

            t_b0 = time.perf_counter()
            mv._start_1click_auto_all()
            assert mv.batch_pool_worker is not None and mv.batch_pool_worker.max_workers >= 2
            n_workers = mv.batch_pool_worker.max_workers
            for _ in range(1200):
                app.processEvents()
                if not mv.batch_running and not mv.batch_pool_worker.isRunning():
                    break
                mv.batch_pool_worker.wait(50)
            app.processEvents()
            t_batch = time.perf_counter() - t_b0

            assert not mv.batch_running
            assert len(mv._batch_deep_results) == 4, f"Expected 4 results, got {len(mv._batch_deep_results)}"
            for i in range(4):
                tr = mv.tracks[i]
                mp = tr.get("master_path")
                assert mp and Path(mp).exists(), f"Track {i} missing master output"
                assert "suno" not in Path(mp).name.lower(), f"Strict bypass should strip Suno from output name: {mp}"
                assert tr.get("deep_verdict") in ("PASS", "RESCUED", "REVIEW"), tr.get("deep_verdict")
                assert int(tr.get("distro_qc_score", 0)) >= 85, f"Track {i} QC low: {tr.get('distro_qc_score')}"
                out_arr, _ = sf.read(mp, always_2d=True)
                assert np.all(np.isfinite(out_arr))

            csv_p = out_dir / "SMG_Mastering_Quality_Report.csv"
            assert csv_p.exists()
            assert win.stack.currentIndex() == 7  # Auto-fed to Mode 7 Distro Tab
            print(f"PARALLEL_BATCH_4x10s=OK (workers={n_workers}, wall={t_batch:.2f}s, avg={t_batch/4:.2f}s/track)")
        finally:
            try:
                win.distro_view.hook_player.stop()
                mv._release_player_source()
            except Exception:
                pass
            app.processEvents()
    return app, win


if __name__ == "__main__":
    test_kernels_and_cascade_accuracy()
    _app_ref, _win_ref = test_parallel_batch_and_zero_reload_qc()
    print("FAST_MASTER_PARALLEL_V31_TEST=OK", flush=True)
    os._exit(0)
