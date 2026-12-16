import csv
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
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QApplication

from app.audio_mastering_engine import AudioMasteringEngine
from app.ui.main_window import MainWindow


def _make_synth_vocal_wav(path: Path, sr: int = 44100, dur: float = 2.5):
    # Add realistic musical phrase dynamics (quiet verse -> chorus swell -> decay)
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    beat_env = (0.25 + 0.75 * np.maximum(0.0, np.sin(2.0 * np.pi * 1.6 * t)) ** 2) * (0.45 + 0.55 * np.sin(np.pi * t / dur))
    lead = beat_env * (
        0.24 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 440.0 * t)
        + 0.08 * np.sin(2.0 * np.pi * 880.0 * t)
        + 0.04 * np.sin(2.0 * np.pi * 6800.0 * t)
    )
    bass = (0.3 + 0.7 * np.maximum(0.0, np.cos(2.0 * np.pi * 2.0 * t)) ** 3) * 0.22 * np.sin(2.0 * np.pi * 55.0 * t)
    pad_l = 0.06 * beat_env * np.sin(2.0 * np.pi * 330.0 * t)
    pad_r = 0.06 * beat_env * np.sin(2.0 * np.pi * 331.2 * t)
    stereo = np.stack([lead + bass + pad_l, lead + bass + pad_r], axis=1)
    # Add short head/tail silence to test auto-trim
    sil = np.zeros((int(sr * 0.2), 2), dtype=np.float64)
    full = np.vstack([sil, stereo, sil])
    sf.write(str(path), full, sr, subtype="PCM_24")


def test_target_distro_auto_all_and_genai_bypass():
    # 1. Pure engine recommendation matrix checks
    rec_awal = AudioMasteringEngine.recommend_distro_bypass_profile(
        {"genre": "Pop / R&B", "mood": "Smooth", "artifacts": {"artifact_index": 64, "harsh_index": 58, "mud_index": 48, "air_missing_index": 35}},
        distributor="AWAL",
        title="Midnight Coffee",
        strict_gen_ai_bypass=True,
    )
    assert rec_awal["sample_rate"] == 48000
    assert rec_awal["bit_depth"] == "24-bit"
    assert rec_awal["voice_preset"] == "Modern Pop / R&B / Rap (SM7B Dry Booth)"
    assert rec_awal["anti_ai_params"]["neural_disruptor_pct"] >= 70
    assert rec_awal["deep_check_max_ai_risk"] == 45

    rec_kh = AudioMasteringEngine.recommend_distro_bypass_profile(
        {"genre": "Acoustic", "mood": "Warm", "artifacts": {"artifact_index": 50}},
        distributor="TuneCore",
        title="ភ្លៀងធ្លាក់រាត្រី",
        strict_gen_ai_bypass=True,
    )
    assert rec_kh["voice_preset"] == "Khmer Soulful Acoustic Human"
    assert rec_kh["mode7_platform"] == "TuneCore"

    # 2. Full UI + 1-CLICK AUTO ALL -> Analyze -> Auto-Feed Gen-AI Bypass -> Master + QC -> Mode 7 Distro Feed
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.resize(1380, 840)
    mv = win.master_view

    with tempfile.TemporaryDirectory() as td:
        try:
            tmp_dir = Path(td)
            in_wav = tmp_dir / "Suno_Demo_Vocal_Test.wav"
            in_wav2 = tmp_dir / "Acoustic_Night_Ballad.wav"
            out_dir = tmp_dir / "out"
            _make_synth_vocal_wav(in_wav)
            _make_synth_vocal_wav(in_wav2, dur=2.0)

            mv.tracks.clear()
            mv.chk_auto_detect_all_7_on_add.setChecked(True)
            mv.add_track_file(str(in_wav), auto_select=True)

            # Verify INSTANT 7-Tab detection immediately upon Add Music (BEFORE clicking 1-CLICK AUTO ALL!)
            tr0 = mv.tracks[0]
            assert tr0.get("tabs_auto_fed") == 7, "All 7 tabs must auto-detect immediately on add_track_file"
            assert tr0.get("status") == "✓ 7-Tab Ready"
            assert mv.slider_vocal_breath_fry.value() >= 45
            assert mv.slider_vocal_jitter.value() >= 45
            for ti in range(mv.tabs.count()):
                assert "✓" in mv.tabs.tabText(ti), f"Tab {ti} missing checkmark: {mv.tabs.tabText(ti)}"
            assert "PRE-MASTER SCAN" in mv.txt_distro_qc.toPlainText()
            assert "AUTO-DETECTED VOCAL PROFILE" in mv.txt_nv_log.toPlainText()
            assert "[✓ Tab 7 NewVoice]" in mv.txt_critique.toPlainText()

            # Verify background multi-file queue scan populates Track 2 automatically
            mv.add_track_file(str(in_wav2), auto_select=False)
            mv._start_background_queue_scan()
            for _ in range(100):
                app.processEvents()
                if not (mv.queue_analyze_worker and mv.queue_analyze_worker.isRunning()):
                    break
                mv.queue_analyze_worker.wait(50)
            app.processEvents()
            assert mv.tracks[1].get("analysis") is not None
            assert mv.tracks[1].get("status") == "✓ 7-Tab Ready"
            # Uncheck Track 2 so 1-Click Auto-All test focuses on Track 1 cleanly
            mv.tracks[1]["checked"] = False
            mv._select_track(0)

            mv.txt_output_dir.setText(str(out_dir))
            mv.chk_auto_keep_master.setChecked(False)
            mv.chk_deep_check_auto_all.setChecked(True)
            mv.chk_bypass_gen_ai_auto.setChecked(True)
            mv.chk_auto_replace_voice_auto_all.setChecked(True)
            mv.chk_auto_feed_distro_tab.setChecked(True)

            # Select Target Distribution = TuneCore & verify two-way sync
            mv.combo_auto_target_distro.setCurrentText("TuneCore")
            assert mv.combo_distributor.currentText() == "TuneCore"
            assert "TuneCore" in mv.lbl_auto_distro_spec.text()

            # Verify CD Baby switches format to 16-bit and AWAL switches SR to 48kHz, then back to TuneCore
            mv.combo_auto_target_distro.setCurrentText("AWAL")
            assert "48,000" in mv.combo_sample_rate.currentText()
            mv.combo_auto_target_distro.setCurrentText("CD Baby")
            assert "16-bit" in mv.combo_format.currentText()
            mv.combo_auto_target_distro.setCurrentText("TuneCore")
            assert "24-bit" in mv.combo_format.currentText()
            assert "44,100" in mv.combo_sample_rate.currentText()

            # Engage bypass_all beforehand to verify pre-batch safety un-bypass
            mv._suppress_auto_render = True
            mv.btn_bypass_all.setChecked(True)
            mv._suppress_auto_render = False

            # Trigger 1-CLICK AUTO ALL (runs all 6 steps: Target -> New Voice -> Analyze -> Bypass Feed -> Master+QC -> Mode 7)
            mv._start_1click_auto_all()
            for _ in range(600):
                app.processEvents()
                vr_run = bool(mv.voice_replace_worker and mv.voice_replace_worker.isRunning())
                m_run = bool(mv.worker and mv.worker.isRunning())
                if not mv.batch_running and not vr_run and not m_run:
                    break
                if vr_run:
                    mv.voice_replace_worker.wait(50)
                elif m_run:
                    mv.worker.wait(50)
            app.processEvents()

            assert not mv.batch_running
            assert not mv.btn_bypass_all.isChecked()

            # Verify ALL 7 TABS detected & auto-fed!
            tr = mv.tracks[0]
            assert tr.get("tabs_auto_fed") == 7
            # Tab 1: Analysis & 7-Tab Deep Detection Matrix
            an = tr.get("analysis") or {}
            assert "vocal_register" in an and "ai_risk_before" in an
            crit = mv.txt_critique.toPlainText()
            for tab_lbl in ("[✓ Tab 1 Analysis]", "[✓ Tab 2 EQ 2]", "[✓ Tab 3 De-AI]", "[✓ Tab 4 Stereo]", "[✓ Tab 5 Limiter]", "[✓ Tab 6 Distro]", "[✓ Tab 7 NewVoice]"):
                assert tab_lbl in crit, f"Missing {tab_lbl} in critique"
            # Tab 2: EQ 2 + HQ + Pultec + DynRes + Side Baxandall
            assert mv.chk_eq_hq.isChecked()
            assert mv.slider_pultec_bass.value() >= 15
            assert mv.slider_dyn_res_eq.value() >= 28
            assert mv.slider_side_baxandall.value() >= 18
            # Tab 3: Maximus + Neural + Drums + Anti-Double-Vocal Guard on _NewVoice_24bit.wav
            assert mv.slider_neural_disruptor.value() >= 60
            assert mv.slider_acoustic_drum.value() >= 26
            assert mv.slider_vocal_breath_fry.value() <= 30
            assert mv.slider_vocal_jitter.value() <= 30
            assert mv.slider_vocal_formant.value() == 0
            assert mv.slider_spectral_inpaint.value() >= 48
            # Tab 4: Phase-Safe Stereo Width + Convolver Studio Room IR + Tape + Auto-Trim
            assert 100 <= mv.slider_width.value() <= 130
            assert mv.combo_convolver_preset.currentText() != "Off (Early Reflections)"
            assert mv.slider_tape.value() >= 22
            # Tab 5: Limiter + Transients + Soft Clip + TPDF + Serial
            assert mv.chk_dither_tpdf.isChecked()
            assert mv.chk_serial_limiter.isChecked()
            assert mv.slider_soft_clip.value() >= 12
            # Tab 6 & Tab 7: New Voice Replaced + Mastered + TuneCore Distro QC
            assert mv.chk_strip_wav_chunks.isChecked()
            assert tr.get("path", "").endswith("_NewVoice_24bit.wav"), tr.get("path")
            assert tr.get("master_path") and Path(tr["master_path"]).exists()
            assert tr.get("target_distributor") == "TuneCore"
            assert int(tr.get("distro_qc_score", 0)) >= 90, f"QC too low: {tr.get('distro_qc_score')}"
            assert tr.get("deep_verdict") in ("PASS", "RESCUED", "REVIEW"), tr.get("deep_verdict")

            # Verify expanded Quality Report CSV
            csv_p = out_dir / "SMG_Mastering_Quality_Report.csv"
            assert csv_p.exists()
            with open(csv_p, "r", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            assert "Target Distro" in rows[0] and "Distro QC" in rows[0]
            assert "TuneCore" in rows[1]

            # Verify Step 5/5 Auto-Feed straight into Mode 7 Distro Tab with TuneCore selected!
            assert win.stack.currentIndex() == 7
            assert win.distro_view.current_platform == "TuneCore"
            assert win.distro_view.btn_plat_tunecore.isChecked()
            assert len(win.distro_view.tracks) >= 1
        finally:
            win.distro_view.hook_player.stop()
            win.distro_view.hook_player.setSource(QUrl())
            win.master_view.player.stop()
            win.master_view.player.setSource(QUrl())
            app.processEvents()

    return app, win


if __name__ == "__main__":
    _app_ref, _win_ref = test_target_distro_auto_all_and_genai_bypass()
    print("AUTO_ALL_DISTRO_BYPASS_V28_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
