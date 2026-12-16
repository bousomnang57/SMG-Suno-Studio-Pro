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
from app.mastering_pro_suite import MasteringProSuite
from app.ui.main_window import MainWindow


def _make_verse_chorus_wav(path: Path, sr: int = 44100, dur: float = 4.5, wide: bool = True):
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    # First half quieter verse (0.18), second half louder chorus (0.45)
    sec_env = np.where(t < dur * 0.5, 0.18, 0.45)
    beat = 0.5 + 0.5 * np.maximum(0.0, np.sin(2.0 * np.pi * 2.0 * t)) ** 2
    sig_l = sec_env * beat * (
        0.55 * np.sin(2.0 * np.pi * 110.0 * t)
        + 0.30 * np.sin(2.0 * np.pi * 440.0 * t)
        + 0.15 * np.sin(2.0 * np.pi * 3200.0 * t)
    )
    if wide:
        sig_r = sec_env * beat * (
            0.55 * np.sin(2.0 * np.pi * 110.0 * t)
            + 0.30 * np.sin(2.0 * np.pi * 442.0 * t + 0.6)
            + 0.15 * np.sin(2.0 * np.pi * 3210.0 * t + 0.8)
        )
    else:
        sig_r = sig_l.copy()
    stereo = np.stack([sig_l, sig_r], axis=1)
    sf.write(str(path), stereo, sr, subtype="PCM_24")


def test_mastering_pro_suite_v29():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        song1 = tmp / "Song_Verse_Chorus.wav"
        ref_song = tmp / "Commercial_Hit_Ref.wav"
        _make_verse_chorus_wav(song1, dur=4.5, wide=False)
        _make_verse_chorus_wav(ref_song, dur=3.0, wide=True)

        # 1. Dynamic Chorus Lift & Short-Term 3s LUFS Timeline
        raw, sr = AudioMasteringEngine.load_audio(song1)
        tl = MasteringProSuite.compute_short_term_lufs_curve(raw, sr)
        assert len(tl["lufs_curve"]) >= 2
        assert tl["plr_db"] >= 0.0
        lifted = MasteringProSuite.apply_dynamic_chorus_lift(raw, sr, lift_pct=65.0)
        assert lifted.shape == raw.shape
        assert not np.any(np.isnan(lifted))
        # Verify chorus half gained relative to verse half
        half = len(raw) // 2
        r_before = float(np.sqrt(np.mean(raw[half:] ** 2)) / (np.sqrt(np.mean(raw[:half] ** 2)) + 1e-9))
        r_after = float(np.sqrt(np.mean(lifted[half:] ** 2)) / (np.sqrt(np.mean(lifted[:half] ** 2)) + 1e-9))
        assert r_after > r_before, f"Chorus lift should increase chorus/verse contrast ({r_after:.3f} vs {r_before:.3f})"

        # 2. Streaming Codec Stress Test + Codec Audition WAV
        stress = MasteringProSuite.run_streaming_codec_stress_test(song1)
        assert len(stress["codecs"]) == 3
        aud_wav = Path(MasteringProSuite.render_codec_audition_wav(song1, "🟢 Spotify -14 Ogg", tmp / "aud_spotify.wav"))
        assert aud_wav.exists() and aud_wav.stat().st_size > 2048

        # 3. Album Continuity Plan & 30s Social Hook Export
        plan = MasteringProSuite.compute_album_continuity_plan(
            [
                {"title": "Slow Piano Ballad", "bpm": 72, "analysis": {"bpm": 72, "genre": "Acoustic Ballad", "dynamic_range": 11.5, "artifacts": {"mud_index": 25, "harsh_index": 20, "air_missing_index": 20}}},
                {"title": "Peak Club Anthem", "bpm": 132, "analysis": {"bpm": 132, "genre": "EDM Dance", "dynamic_range": 7.5, "artifacts": {"mud_index": 55, "harsh_index": 50, "air_missing_index": 40}}},
            ],
            base_target_lufs=-14.0,
        )
        assert plan["tracks"][0]["perceived_target_lufs"] < plan["tracks"][1]["perceived_target_lufs"]
        assert len(plan["tracks"][0]["tonal_glue_db"]) == 5

        hook_res = MasteringProSuite.export_30s_chorus_hook_clip(song1, tmp / "hook_30s.wav", duration_sec=3.0)
        assert Path(hook_res["hook_path"]).exists()

        # 4. 4-Axis Commercial Reference Clone
        clone = MasteringProSuite.compute_4axis_reference_clone(song1, ref_song)
        assert len(clone["eq_gains"]) == 7
        assert 100 <= clone["recommended_width_pct"] <= 142
        assert "4-Axis Clone" in clone["clone_summary"]

        # 5. Visual HTML Mastering QC Certificate + Full Mode 6 UI Integration
        app = QApplication.instance() or QApplication(sys.argv)
        win = MainWindow()
        mv = win.master_view
        try:
            mv.tracks.clear()
            mv.txt_output_dir.setText(str(tmp / "out"))
            mv.add_track_file(str(song1), auto_select=True)
            mv.add_track_file(str(ref_song), auto_select=False)

            assert mv.slider_chorus_lift.value() >= 30
            assert mv.combo_monitor_mode.findText("🟢 Spotify -14 Ogg") >= 0
            assert mv.combo_monitor_mode.findText("🍎 Apple -16 AAC") >= 0
            assert mv.combo_monitor_mode.findText("📱 TikTok AAC (as uploaded)") >= 0

            # Test UI button actions directly
            mv._match_reference_track(str(ref_song))
            assert "4-Axis Clone" in mv.lbl_status.text()

            rep_ui = mv._run_streaming_codec_stress_test()
            assert rep_ui and len(rep_ui["codecs"]) == 3

            plan_ui = mv._apply_album_continuity_plan()
            assert plan_ui and len(plan_ui["tracks"]) == 2

            hk_ui = mv._export_30s_social_hook_clip()
            assert hk_ui and Path(hk_ui["hook_path"]).exists()

            cert_path = mv._export_mastering_qc_certificate()
            assert cert_path and Path(cert_path).exists()
            html_txt = Path(cert_path).read_text(encoding="utf-8")
            assert "Commercial Mastering QC Certificate" in html_txt
            assert "Streaming Lossy Codec Stress Verification" in html_txt
        finally:
            if mv.queue_analyze_worker and mv.queue_analyze_worker.isRunning():
                mv.queue_analyze_worker.stop()
                mv.queue_analyze_worker.wait(500)
            win.distro_view.hook_player.stop()
            win.distro_view.hook_player.setSource(QUrl())
            win.master_view.player.stop()
            win.master_view.player.setSource(QUrl())
            app.processEvents()

    return app, win


if __name__ == "__main__":
    _app_ref, _win_ref = test_mastering_pro_suite_v29()
    print("MASTERING_PRO_SUITE_V29_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
