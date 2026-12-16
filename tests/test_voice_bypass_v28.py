import sys
import tempfile
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.audio_mastering_engine import (
    AudioMasteringEngine,
    FL_EDITION_PROFILES,
    VOICE_BYPASS_PROFILES,
)


def _make_synthetic_vocal_mix(sr: int = 44100, dur_s: float = 5.0):
    n = int(sr * dur_s)
    t = np.arange(n, dtype=np.float32) / float(sr)
    # Build two distinct sung phrases separated by a quiet breath window (0.9s..1.45s and 2.8s..3.25s)
    env = np.zeros(n, dtype=np.float32)
    env[int(sr * 1.45):int(sr * 2.75)] = 0.55
    env[int(sr * 3.25):int(sr * 4.65)] = 0.62
    f0 = 220.0
    voc = env * (
        0.55 * np.sin(2.0 * np.pi * f0 * t)
        + 0.25 * np.sin(2.0 * np.pi * (f0 * 2.0) * t)
        + 0.12 * np.sin(2.0 * np.pi * 2400.0 * t)
    )
    bed = 0.15 * np.sin(2.0 * np.pi * 65.0 * t) + 0.08 * np.sin(2.0 * np.pi * 520.0 * t)
    left = (voc + bed * 0.9).astype(np.float32)
    right = (voc + bed * 1.1).astype(np.float32)
    return np.column_stack([left, right]).astype(np.float32), voc.astype(np.float32)


def test_voice_bypass_modules_and_master():
    sr = 44100
    stereo, voc_1d = _make_synthetic_vocal_mix(sr=sr, dur_s=5.0)

    # 1. Pre-Phrase Human Breath & Glottal Fry (1D & 2D)
    pre_gap_rms_before = float(np.sqrt(np.mean(voc_1d[int(sr * 1.05):int(sr * 1.42)] ** 2)))
    b_out_1d = AudioMasteringEngine.apply_vocal_breath_and_fry(voc_1d, sr, amount_pct=75.0)
    b_out_2d = AudioMasteringEngine.apply_vocal_breath_and_fry(stereo, sr, amount_pct=75.0)
    assert b_out_1d.shape == voc_1d.shape
    assert b_out_2d.shape == stereo.shape
    assert np.isfinite(b_out_1d).all() and np.isfinite(b_out_2d).all()
    pre_gap_rms_after = float(np.sqrt(np.mean(b_out_1d[int(sr * 1.05):int(sr * 1.42)] ** 2)))
    assert pre_gap_rms_after > pre_gap_rms_before + 1e-4, "Breath inserter should inject pre-phrase inhale energy"

    # 2. Asymmetric Organic Double-Tracker
    d_out_2d = AudioMasteringEngine.apply_vocal_organic_double_track(stereo, sr, amount_pct=55.0)
    d_out_1d = AudioMasteringEngine.apply_vocal_organic_double_track(voc_1d, sr, amount_pct=55.0)
    assert d_out_2d.shape == stereo.shape and d_out_1d.shape == voc_1d.shape
    assert np.isfinite(d_out_2d).all()
    assert float(np.max(np.abs(d_out_2d[:, 0] - stereo[:, 0]))) > 1e-3

    # 3. Glottal Jitter, Shimmer & Aspiration
    j_out = AudioMasteringEngine.apply_vocal_glottal_jitter_shimmer(stereo, sr, amount_pct=70.0)
    assert j_out.shape == stereo.shape and np.isfinite(j_out).all()
    assert float(np.max(np.abs(j_out - stereo))) > 1e-3

    # 4. Vocal-Tract Formant Sculpt + Human Guide WAV Blend
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        in_wav = td_p / "in.wav"
        guide_wav = td_p / "human_guide.wav"
        out_wav = td_p / "master.wav"
        prev_wav = td_p / "prev.wav"

        AudioMasteringEngine.export_master_wav(stereo, sr, in_wav, bit_depth="24-bit")
        AudioMasteringEngine.export_master_wav(np.column_stack([voc_1d, voc_1d]).astype(np.float32), sr, guide_wav, bit_depth="24-bit")

        for persona in VOICE_BYPASS_PROFILES:
            f_out = AudioMasteringEngine.apply_vocal_tract_formant_sculpt(
                stereo, sr,
                voice_character=persona,
                formant_shift_pct=-12.0,
                human_guide_path=str(guide_wav),
                guide_blend_pct=40.0,
            )
            assert f_out.shape == stereo.shape and np.isfinite(f_out).all()

        # 5. Full process_master & process_snippet_preview with Deep Human Bypass Master preset
        prof = FL_EDITION_PROFILES["Deep Human Bypass Master (Anti-ACRCloud)"]
        res = AudioMasteringEngine.process_master(
            in_wav,
            out_wav,
            target_preset=str(prof["target_preset"]),
            mic_profile=str(prof["mic_profile"]),
            vocal_resynth_pct=float(prof["vocal_resynth"]),
            vocal_pitch_scoop_pct=float(prof["vocal_pitch_scoop"]),
            per_stem_rooms=bool(prof["per_stem_rooms"]),
            vocal_breath_fry_pct=float(prof["vocal_breath_fry"]),
            vocal_double_track_pct=float(prof["vocal_double_track"]),
            vocal_jitter_shimmer_pct=float(prof["vocal_jitter_shimmer"]),
            voice_character=str(prof["voice_character"]),
            vocal_formant_shift_pct=float(prof["vocal_formant_shift"]),
            human_voice_guide_path=str(guide_wav),
            human_voice_guide_blend_pct=35.0,
            neural_disruptor_pct=float(prof["neural_disruptor"]),
            magnetic_hysteresis_pct=float(prof["magnetic_hysteresis"]),
            spectral_inpaint_pct=float(prof["spectral_inpaint"]),
        )
        assert out_wav.exists() and res["final_lufs"] <= -10.0
        assert "ai_risk_after" in res

        s_res = AudioMasteringEngine.process_snippet_preview(
            in_wav,
            prev_wav,
            duration_sec=4.0,
            vocal_breath_fry_pct=60.0,
            vocal_double_track_pct=38.0,
            vocal_jitter_shimmer_pct=62.0,
            voice_character="Organic Booth Realism (Universal)",
            vocal_formant_shift_pct=-6.0,
        )
        assert prev_wav.exists() and s_res["snippet_duration_sec"] >= 3.5


def test_mode6_ui_voice_bypass_wiring():
    from PyQt6.QtWidgets import QApplication
    from app.ui.audio_mastering_view import AudioMasteringView

    app = QApplication.instance() or QApplication(sys.argv)
    view = AudioMasteringView()
    assert hasattr(view, "slider_vocal_breath_fry")
    assert hasattr(view, "slider_vocal_double_track")
    assert hasattr(view, "slider_vocal_jitter")
    assert hasattr(view, "combo_voice_character")
    assert hasattr(view, "slider_vocal_formant")
    assert hasattr(view, "btn_voice_guide")
    assert hasattr(view, "slider_voice_guide_blend")

    # Startup loads the app's default vocal preset (Natural Studio Vocal) on top of chain 0,
    # so select another chain first: picking this chain must then apply its own vocal values.
    view.combo_daw_chain_preset.setCurrentIndex(1)
    view.combo_daw_chain_preset.setCurrentText("Deep Human Bypass Master (Anti-ACRCloud)")
    p = view._collect_dsp_params()
    assert p["vocal_breath_fry_pct"] == 62.0
    assert p["vocal_double_track_pct"] == 38.0
    assert p["vocal_jitter_shimmer_pct"] == 64.0
    assert p["voice_character"] == "Organic Booth Realism (Universal)"
    assert p["vocal_formant_shift_pct"] == -6.0
    assert p["mic_profile"] == "RCA 44 Ribbon (Vintage Soul)"

    # Verify 1-Click Human Voice Bypass Presets configure all v2.8.0 vocal controls
    view.combo_human_voice_preset.setCurrentText("Deep Male / Ballad / Folk (Anti-AI Ribbon)")
    p2 = view._collect_dsp_params()
    assert p2["voice_character"] == "Warm Baritone / Chest Crooner"
    assert p2["vocal_formant_shift_pct"] == -12.0
    assert p2["vocal_breath_fry_pct"] == 65.0
    assert p2["mic_profile"] == "RCA 44 Ribbon (Vintage Soul)"

    view.combo_human_voice_preset.setCurrentText("Modern Pop / R&B / Rap (SM7B Dry Booth)")
    p3 = view._collect_dsp_params()
    assert p3["mic_profile"] == "Shure SM7B (Intimate Dry Booth)"
    assert p3["vocal_double_track_pct"] == 40.0

    from app.humanizer_engine import HumanizerEngine
    hp = HumanizerEngine.humanize_style_prompt_locally("Dark pop, auto-tune, robotic vocals", "English")
    assert "robotic" not in hp.lower() and "close-mic dry vocal" in hp.lower()

    view.deleteLater()
    app.processEvents()


if __name__ == "__main__":
    test_voice_bypass_modules_and_master()
    test_mode6_ui_voice_bypass_wiring()
    print("VOICE_BYPASS_V28_TEST=OK")
