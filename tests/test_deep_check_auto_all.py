import csv
import os
import sys
import tempfile
from pathlib import Path
import numpy as np

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtWidgets import QApplication
from app.audio_mastering_engine import AudioMasteringEngine, FL_EDITION_PROFILES
from app.ui.audio_mastering_view import AudioMasteringView, MasterWorker


def test_deep_check_evaluator_and_rescue():
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        in_wav = td_p / "in.wav"
        out_wav = td_p / "out.wav"

        sr = 44100
        t = np.linspace(0.0, 4.0, int(sr * 4.0), endpoint=False, dtype=np.float32)
        voc = 0.45 * np.sin(2.0 * np.pi * 210.0 * t) + 0.15 * np.sin(2.0 * np.pi * 1650.0 * t)
        bed = 0.25 * np.sin(2.0 * np.pi * 65.0 * t) + 0.10 * np.sin(2.0 * np.pi * 480.0 * t)
        stereo = np.column_stack([voc + bed * 0.9, voc + bed * 1.1]).astype(np.float32)
        AudioMasteringEngine.export_master_wav(stereo, sr, in_wav, bit_depth="24-bit")

        prof = FL_EDITION_PROFILES["Deep Human Bypass Master (Anti-ACRCloud)"]
        res = AudioMasteringEngine.process_master(
            in_wav,
            out_wav,
            target_preset=str(prof["target_preset"]),
            neural_disruptor_pct=float(prof["neural_disruptor"]),
            vocal_resynth_pct=float(prof["vocal_resynth"]),
            spectral_inpaint_pct=float(prof["spectral_inpaint"]),
            magnetic_hysteresis_pct=float(prof["magnetic_hysteresis"]),
            vocal_pitch_scoop_pct=float(prof["vocal_pitch_scoop"]),
            per_stem_rooms=True,
            vocal_breath_fry_pct=float(prof["vocal_breath_fry"]),
            vocal_jitter_shimmer_pct=float(prof["vocal_jitter_shimmer"]),
            voice_character=str(prof["voice_character"]),
            strip_wav_chunks=True,
        )
        dc = res.get("deep_check") or {}
        assert dc.get("deep_score", 0) >= 65
        assert "verdict" in dc and "ai_risk_score" in dc and "phase_corr" in dc

        # Verify evaluator triggers RESCUE_NEEDED when True-Peak or AI Risk exceeds limits
        bad_mock = {
            "output_path": str(out_wav),
            "target_lufs": -14.0,
            "final_lufs": -14.0,
            "max_tp_dbtp": -1.0,
            "final_tp": -0.2,
            "final_dr": 8.0,
            "clipped_samples": 3,
            "human_voice_score": 60,
            "translation_grade": "PASS",
            "wave_candy": {"phase_corr": 0.9},
            "ai_risk_after": {"ai_risk_score": 66},
        }
        bad_eval = AudioMasteringEngine.evaluate_deep_check_master(bad_mock)
        assert bad_eval["verdict"] == "RESCUE_NEEDED"
        assert bad_eval["rescue_recommended"] is True

        rescue_p = AudioMasteringEngine.build_deep_rescue_params({"bypass_human_vocal": True, "neural_disruptor_pct": 10.0})
        assert rescue_p["custom_ceiling_dbtp"] <= -1.25
        assert rescue_p["bypass_human_vocal"] is False
        assert rescue_p["neural_disruptor_pct"] >= 76.0
        assert rescue_p["vocal_breath_fry_pct"] >= 62.0
        assert rescue_p["strip_wav_chunks"] is True


def test_1click_auto_all_deep_gate_ui():
    app = QApplication.instance() or QApplication(sys.argv)
    view = AudioMasteringView()
    assert hasattr(view, "chk_deep_check_auto_all")
    view.chk_deep_check_auto_all.setChecked(True)

    # Verify Pre-Batch gate disables Bypass All safely
    view.btn_bypass_all.setChecked(True)
    view.tracks = [
        {"title": "Test Song 1", "bpm": 120, "key": "C", "lufs": -16.0, "target_lufs": -14.0,
         "final_lufs": -14.0, "final_tp": -1.1, "final_dr": 9.2, "phase_corr": 0.88,
         "human_voice_score": 86, "ai_risk_score": 24, "translation_grade": "PASS",
         "score": 96, "deep_verdict": "PASS", "status": "🛡️ PASS", "checked": True, "path": ""}
    ]
    view._start_1click_auto_all()
    assert view.btn_bypass_all.isChecked() is False
    view.batch_running = False
    view._batch_deep_results = [
        {"title": "Test Song 1", "final_lufs": -14.0, "final_tp": -1.1, "sample_rate": 44100, "ai_risk": 24, "deep_score": 96, "verdict": "PASS", "issues": []},
        {"title": "Test Song 2", "final_lufs": -13.8, "final_tp": -1.2, "sample_rate": 44100, "ai_risk": 28, "deep_score": 94, "verdict": "RESCUED", "issues": []},
    ]
    summary = view._summarize_batch_deep_check()
    assert "2/2 PASSED" in summary and "(1 rescued)" in summary and "SR OK" in summary

    with tempfile.TemporaryDirectory() as td:
        view.txt_output_dir.setText(td)
        view._export_batch_quality_report()
        csv_p = Path(td) / "SMG_Mastering_Quality_Report.csv"
        assert csv_p.exists()
        with open(csv_p, "r", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        assert "Deep Verdict" in rows[0] and "AI Risk Score" in rows[0] and "PASS" in rows[1][12]

    view.deleteLater()
    app.processEvents()


if __name__ == "__main__":
    test_deep_check_evaluator_and_rescue()
    test_1click_auto_all_deep_gate_ui()
    print("DEEP_CHECK_AUTO_ALL_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
