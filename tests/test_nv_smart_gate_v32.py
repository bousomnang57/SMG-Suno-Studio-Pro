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

from app.audio_mastering_engine import AudioMasteringEngine
from app.ui.main_window import MainWindow


def _make_instrumental_beat_wav(path: Path, sr: int = 44100, dur: float = 4.0):
    """Wide stereo synth pad + kick/percussion groove with near-zero tonal center lead vocal."""
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / float(sr)
    rng = np.random.default_rng(91)
    beat = (np.maximum(0.0, np.sin(2.0 * np.pi * 2.0 * t)) ** 8).astype(np.float32)
    # Anti-phase stereo synth chords (sit in Side channel, not center vocal) + transient noise hats
    pad_l = 0.16 * np.sin(2.0 * np.pi * 261.6 * t) + 0.10 * np.sin(2.0 * np.pi * 392.0 * t)
    pad_r = -0.15 * np.sin(2.0 * np.pi * 261.6 * t) - 0.10 * np.sin(2.0 * np.pi * 392.0 * t)
    hat = np.diff(rng.normal(0.0, 1.0, n).astype(np.float32), prepend=0.0) * 0.18 * (0.2 + 0.8 * beat)
    st = np.stack([pad_l + hat, pad_r + hat], axis=1).astype(np.float32)
    sf.write(str(path), st, sr, subtype="PCM_24")


def _make_solo_ai_vocal_wav(path: Path, sr: int = 44100, dur: float = 4.0, f0_hz: float = 225.0):
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / float(sr)
    env = (0.30 + 0.70 * np.maximum(0.0, np.sin(2.0 * np.pi * 1.5 * t)) ** 2).astype(np.float32)
    voc = env * (
        0.24 * np.sin(2.0 * np.pi * f0_hz * t)
        + 0.14 * np.sin(2.0 * np.pi * (f0_hz * 2.0) * t)
        + 0.08 * np.sin(2.0 * np.pi * (f0_hz * 3.0) * t)
        + 0.04 * np.sin(2.0 * np.pi * 6600.0 * t)
    )
    bass = 0.20 * np.sin(2.0 * np.pi * 55.0 * t)
    pad_l = 0.05 * np.sin(2.0 * np.pi * 330.0 * t)
    pad_r = 0.05 * np.sin(2.0 * np.pi * 331.4 * t)
    st = np.stack([voc + bass + pad_l, voc + bass + pad_r], axis=1).astype(np.float32)
    sf.write(str(path), st, sr, subtype="PCM_24")


def test_engine_smart_gate_rules():
    # 1. Instrumental
    dec_inst = AudioMasteringEngine.evaluate_new_voice_necessity(
        {"vocal_gender": "Instrumental", "vocal_register": "Instrumental / No Lead Vocal", "vocal_activity_pct": 2.0},
        file_path="City_Beat.wav",
    )
    assert not dec_inst["should_replace"] and dec_inst["decision"] == "SKIP_INSTRUMENTAL", dec_inst

    # 2. Clean human studio recording
    dec_hum = AudioMasteringEngine.evaluate_new_voice_necessity(
        {
            "vocal_gender": "Female",
            "vocal_register": "Warm / Female Alto",
            "vocal_activity_pct": 68.0,
            "vocal_confidence": 92,
            "ai_risk_before": {"ai_risk_score": 22},
            "artifacts": {"human_voice_score": 88, "artifact_index": 24},
        },
        file_path="Studio_Vocal_Take.wav",
    )
    assert not dec_hum["should_replace"] and dec_hum["decision"] == "SKIP_HUMAN", dec_hum

    # 3. Duet / overlapping harmonies
    dec_duet = AudioMasteringEngine.evaluate_new_voice_necessity(
        {
            "vocal_gender": "Male",
            "vocal_register": "Mid / Male Tenor",
            "vocal_activity_pct": 75.0,
            "vocal_confidence": 58,
            "f0_iqr_hz": 162.0,
            "ai_risk_before": {"ai_risk_score": 60},
            "artifacts": {"human_voice_score": 72, "artifact_index": 48},
        },
        file_path="Love_Duet.wav",
    )
    assert not dec_duet["should_replace"] and dec_duet["decision"] == "SKIP_DUET", dec_duet

    # 4. Already New Voice
    dec_done = AudioMasteringEngine.evaluate_new_voice_necessity({}, file_path="Song_NewVoice_24bit.wav")
    assert not dec_done["should_replace"] and dec_done["decision"] == "SKIP_ALREADY_REPLACED", dec_done

    # 5. Solo AI vocal needing replacement
    dec_ai = AudioMasteringEngine.evaluate_new_voice_necessity(
        {
            "vocal_gender": "Male",
            "vocal_register": "Low / Male Baritone",
            "vocal_f0_hz": 115.0,
            "vocal_activity_pct": 72.0,
            "vocal_confidence": 94,
            "f0_iqr_hz": 28.0,
            "ai_risk_before": {"ai_risk_score": 78},
            "artifacts": {"human_voice_score": 69, "artifact_index": 56},
        },
        file_path="AI_Track.wav",
    )
    assert dec_ai["should_replace"] and dec_ai["decision"] == "APPLY", dec_ai
    print("SMART_GATE_RULES=OK")


def test_parallel_batch_smart_gate_mixed_queue():
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    mv = win.master_view

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        try:
            tmp = Path(td)
            out_dir = tmp / "out"
            inst_p = tmp / "Night_Instrumental.wav"
            voc_p = tmp / "Solo_Vocal_Suno.wav"
            _make_instrumental_beat_wav(inst_p)
            _make_solo_ai_vocal_wav(voc_p)

            mv.tracks.clear()
            mv.chk_auto_detect_all_7_on_add.setChecked(True)
            mv.add_track_file(str(inst_p), auto_select=True)
            badge_inst = mv.lbl_nv_recommend_badge.text()
            assert "SKIP" in badge_inst, f"Expected SKIP badge for instrumental, got: {badge_inst}"

            mv.add_track_file(str(voc_p), auto_select=True)
            badge_voc = mv.lbl_nv_recommend_badge.text()
            assert "YES" in badge_voc, f"Expected YES badge for solo vocal, got: {badge_voc}"

            mv.tracks[0]["checked"] = True
            mv.tracks[1]["checked"] = True
            mv.txt_output_dir.setText(str(out_dir))
            mv.chk_auto_keep_master.setChecked(False)
            mv.chk_auto_feed_distro_tab.setChecked(False)
            mv.chk_auto_replace_voice_auto_all.setChecked(True)
            mv.combo_nv_auto_gate.setCurrentIndex(0)  # Smart Auto-Decide

            mv._start_1click_auto_all()
            assert mv.batch_pool_worker is not None
            for _ in range(800):
                app.processEvents()
                if not mv.batch_running and not mv.batch_pool_worker.isRunning():
                    break
                mv.batch_pool_worker.wait(50)
            app.processEvents()

            assert not mv.batch_running
            # Track 0 (Instrumental) MUST skip New Voice replacement!
            assert mv.tracks[0].get("nv_skipped") is True, mv.tracks[0].get("nv_decision")
            assert not str(mv.tracks[0].get("path", "")).endswith("_NewVoice_24bit.wav")
            assert mv.tracks[0].get("master_path") and Path(mv.tracks[0]["master_path"]).exists()

            # Track 1 (Solo AI Vocal) MUST apply New Voice replacement!
            assert mv.tracks[1].get("nv_skipped") is False
            assert str(mv.tracks[1].get("path", "")).endswith("_NewVoice_24bit.wav"), mv.tracks[1].get("path")
            assert mv.tracks[1].get("master_path") and Path(mv.tracks[1]["master_path"]).exists()

            print(
                f"MIXED_QUEUE_SMART_GATE=OK | T0={mv.tracks[0]['nv_decision']['decision']} "
                f"| T1={mv.tracks[1]['nv_decision']['decision']}"
            )
        finally:
            try:
                win.distro_view.hook_player.stop()
                mv._release_player_source()
            except Exception:
                pass
            app.processEvents()
    return app, win


if __name__ == "__main__":
    test_engine_smart_gate_rules()
    _app_ref, _win_ref = test_parallel_batch_smart_gate_mixed_queue()
    print("NV_SMART_GATE_V32_TEST=OK", flush=True)
    os._exit(0)
