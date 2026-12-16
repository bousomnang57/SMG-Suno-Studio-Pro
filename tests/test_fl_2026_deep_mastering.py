import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf
from PyQt6.QtWidgets import QApplication

from app.audio_mastering_engine import AudioMasteringEngine, FL_EDITION_PROFILES
from app.fl_deep_mastering_dsp import EMPHASIS_LIMITER_MODES, MS_EQ_PRESETS, FLDeepMasteringDSP
from app.ui.main_window import MainWindow


def test_fl_2026_deep_mastering():
    app = QApplication.instance() or QApplication(sys.argv)
    sr = 44100
    t = np.linspace(0.0, 2.0, int(sr * 2.0), endpoint=False, dtype=np.float32)

    # 1. Emphasis 4x Oversampled True-Peak Limiter (all 4 modes + ISP ceiling guarantee)
    hot_l = 1.6 * np.sin(2.0 * np.pi * 110.0 * t) + 0.9 * np.sin(2.0 * np.pi * 6000.0 * t)
    hot_r = 1.4 * np.sin(2.0 * np.pi * 110.0 * t) + 0.8 * np.sin(2.0 * np.pi * 5500.0 * t)
    hot = np.column_stack([hot_l, hot_r]).astype(np.float32)
    for mode in EMPHASIS_LIMITER_MODES:
        lim, tel = FLDeepMasteringDSP.apply_emphasis_limiter(
            hot, sr, ceiling_dbtp=-1.0, mode=mode, oversample_4x=True, pre_clip_db=1.5, stereo_link_pct=85.0
        )
        tp = AudioMasteringEngine.measure_true_peak(lim)
        assert tp <= -0.90, f"{mode}: true peak {tp:.2f} dBTP exceeded ceiling"
        assert len(tel["gr_curve"]) == 64 and tel["max_gr_db"] > 1.0, (mode, tel["max_gr_db"])

    # 2. Per-Band Mid/Side EQ + 1-Knob Tilt EQ
    for preset in MS_EQ_PRESETS:
        out_eq = FLDeepMasteringDSP.apply_tilt_and_ms_eq(hot * 0.25, sr, tilt_eq_db=1.5, ms_eq_preset=preset)
        assert out_eq.shape == hot.shape and np.all(np.isfinite(out_eq))

    # 3. Dynamic Resonance Suppressor (Soothe) reduces a harsh 4400 Hz spike
    harsh_spike = 0.20 * np.sin(2.0 * np.pi * 220.0 * t) + 0.35 * np.sin(2.0 * np.pi * 4400.0 * t) * (t > 1.0)
    harsh_st = np.column_stack([harsh_spike, harsh_spike]).astype(np.float32)
    soothed = FLDeepMasteringDSP.apply_dynamic_soothe(harsh_st, sr, amount_pct=85.0)
    rms_before = float(np.sqrt(np.mean(harsh_st[sr:] ** 2)))
    rms_after = float(np.sqrt(np.mean(soothed[sr:] ** 2)))
    assert rms_after < rms_before, (rms_before, rms_after)

    # 4. FL Low Lifter generates audible 75-185 Hz harmonics from a 55 Hz sub-bass tone
    sub_only = 0.45 * np.sin(2.0 * np.pi * 55.0 * t)
    sub_st = np.column_stack([sub_only, sub_only]).astype(np.float32)
    lifted = FLDeepMasteringDSP.apply_low_lifter(sub_st, sr, amount_pct=75.0)
    spec_in = np.abs(np.fft.rfft(sub_st[:, 0]))
    spec_out = np.abs(np.fft.rfft(lifted[:, 0]))
    freqs = np.fft.rfftfreq(len(t), d=1.0 / sr)
    band = (freqs >= 95.0) & (freqs <= 180.0)
    assert float(np.sum(spec_out[band])) > float(np.sum(spec_in[band])) * 3.0

    # 5. Phase-Safe Stereo Spreader preserves L/R correlation >= +0.70
    wide_l = 0.25 * np.sin(2.0 * np.pi * 80.0 * t) + 0.18 * np.sin(2.0 * np.pi * 1800.0 * t)
    wide_r = 0.25 * np.sin(2.0 * np.pi * 80.0 * t) + 0.16 * np.sin(2.0 * np.pi * 1800.0 * t + 0.35)
    wide_in = np.column_stack([wide_l, wide_r]).astype(np.float32)
    spread = FLDeepMasteringDSP.apply_phase_safe_spreader(wide_in, sr, amount_pct=80.0, mono_below_hz=120.0)
    corr = float(np.corrcoef(spread[:, 0], spread[:, 1])[0, 1])
    assert corr >= 0.70, f"Mono correlation dropped too low: {corr:.3f}"

    # 6. Full End-to-End process_master with FL 2026.2 Emphasis Pro + Loudness-Matched A/B
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        in_wav = tmp / "raw_mix.wav"
        out_wav = tmp / "fl2026_master.wav"
        match_wav = tmp / "orig_matched.wav"
        sf.write(str(in_wav), wide_in * 0.45, sr, subtype="PCM_24")

        res = AudioMasteringEngine.process_master(
            input_path=str(in_wav),
            output_path=str(out_wav),
            target_preset="All 25 Distributors Universal (-14.0 LUFS)",
            tilt_eq_db=0.6,
            ms_eq_preset="Vocal Mid Focus + Air Side",
            dynamic_soothe_pct=40.0,
            low_lifter_pct=35.0,
            spreader_pct=30.0,
            emphasis_limiter_mode="Punchy (Pop/Hip-Hop)",
            emphasis_oversample_4x=True,
            emphasis_pre_clip_db=1.2,
            emphasis_stereo_link_pct=85.0,
        )
        assert out_wav.exists() and float(res["final_tp"]) <= -0.90

        lm = FLDeepMasteringDSP.render_loudness_matched_input(in_wav, out_wav, match_wav)
        assert Path(lm["output_path"]).exists()
        m_data, m_sr = AudioMasteringEngine.load_audio(match_wav)
        matched_lufs = AudioMasteringEngine.measure_lufs(m_data, m_sr)
        assert abs(matched_lufs - float(lm["target_lufs"])) <= 1.2, (matched_lufs, lm["target_lufs"])

    # 7. Mode 6 UI Integration: Preset, Controls, Params Collection & A/B/C/D Snapshots
    win = MainWindow()
    try:
        mv = win.master_view
        assert "FL Studio 2026.2 Emphasis Pro (4x True-Peak)" in FL_EDITION_PROFILES
        idx = mv.combo_daw_chain_preset.findText("FL Studio 2026.2 Emphasis Pro (4x True-Peak)")
        assert idx >= 0
        mv.combo_daw_chain_preset.setCurrentIndex(idx)
        assert mv.combo_emphasis_mode.currentText() == "Punchy (Pop/Hip-Hop)"
        assert mv.slider_low_lifter.value() == 32
        assert mv.slider_spreader.value() == 28

        # Snapshot A -> tweak -> Snapshot B -> recall Snapshot A
        mv._on_snapshot_clicked("A")
        mv.slider_low_lifter.setValue(77)
        mv.combo_emphasis_mode.setCurrentText("Modern Loud (EDM/Club)")
        mv._on_snapshot_clicked("B")
        mv._on_snapshot_clicked("A")
        assert mv.slider_low_lifter.value() == 32
        assert mv.combo_emphasis_mode.currentText() == "Punchy (Pop/Hip-Hop)"

        params = mv._collect_dsp_params()
        assert params["emphasis_limiter_mode"] == "Punchy (Pop/Hip-Hop)"
        assert params["emphasis_oversample_4x"] is True
        assert abs(params["tilt_eq_db"] - 0.4) < 1e-6

        # 8. Verify 1-CLICK AUTO ALL honors EVERY FL Edition Chain preset in the dropdown
        from app.ui.audio_mastering_view import BatchMasterPoolWorker
        for chain_name in FL_EDITION_PROFILES:
            merged = BatchMasterPoolWorker._merge_rec_into_params(
                params,
                {"distributor": "All 25 Distributors (Universal Safe)", "target_preset": "All 25 Distributors Universal (-14.0 LUFS)"},
                already_new_voice=False,
                orig_lufs=-16.0,
                album_consistency=True,
                strict_ai=True,
                fl_chain_name=chain_name,
            )
            assert merged["emphasis_limiter_mode"] in EMPHASIS_LIMITER_MODES, (chain_name, merged["emphasis_limiter_mode"])
            assert merged["emphasis_oversample_4x"] is True
            if chain_name == "FL Studio 2026.2 Emphasis Pro (4x True-Peak)":
                assert merged["low_lifter_pct"] == 32 and merged["spreader_pct"] == 28
                assert merged["ms_eq_preset"] == "Vocal Mid Focus + Air Side"
    finally:
        win.master_view.player.stop()
        win.distro_view.hook_player.stop()
        app.processEvents()

    return app, win


if __name__ == "__main__":
    _refs = test_fl_2026_deep_mastering()
    print("FL_2026_DEEP_MASTERING_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
