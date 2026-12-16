import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf
from PyQt6.QtWidgets import QApplication
try:
    from PyQt6 import QtWebEngineWidgets  # noqa: F401
except Exception:
    pass

from app.audio_mastering_engine import AudioMasteringEngine
from app.release_disclosure import ReleaseDisclosureManager
from app.ui.audio_mastering_view import AudioMasteringView
from app.ui.distro_upload_view import DistroUploadView
from app.ui.main_window import MainWindow


def _make_wav(path: Path, sr: int = 48000, secs: float = 0.5):
    t = np.linspace(0, secs, int(sr * secs), endpoint=False)
    sig = 0.25 * np.sin(2 * np.pi * 220.0 * t)
    stereo = np.stack([sig, sig], axis=1)
    sf.write(str(path), stereo, sr, subtype="PCM_24")


def main():
    app = QApplication.instance() or QApplication([])

    # 1. Engine decision matrix tests
    rec_tc = AudioMasteringEngine.recommend_best_distributor(
        analysis={"sample_rate": 48000, "artifacts": {"artifact_index": 30, "harsh_index": 25}, "dynamic_range": 9.2},
        title="Midnight City Lights",
        prefer_youtube_earning=True,
    )
    assert rec_tc["distributor"] == "TuneCore", rec_tc
    assert rec_tc["mode7_platform"] == "TuneCore", rec_tc
    assert rec_tc["fl_preset"] == "DistroKid + TuneCore + YouTube Earning Safe (48kHz)", rec_tc
    assert rec_tc["target_preset"] == "DistroKid + TuneCore + YouTube Safe (-14.0 LUFS / -1.2 dBTP)", rec_tc

    rec_dk = AudioMasteringEngine.recommend_best_distributor(
        analysis={"sample_rate": 44100, "artifacts": {"artifact_index": 64, "harsh_index": 60}, "dynamic_range": 7.8},
        title="Club EDM Drop",
        prefer_youtube_earning=True,
    )
    assert rec_dk["distributor"] == "DistroKid", rec_dk
    assert rec_dk["mode7_platform"] == "DistroKid", rec_dk

    rec_uni = AudioMasteringEngine.recommend_best_distributor(
        analysis={"sample_rate": 44100, "artifacts": {"artifact_index": 26, "harsh_index": 22}, "dynamic_range": 9.8, "genre": "Khmer Ballad"},
        title="ភ្លេងការស្នេហ៍",
        prefer_youtube_earning=True,
    )
    assert rec_uni["distributor"] == "All 25 Distributors (Universal Safe)", rec_uni

    # 1b. 11-Channel YouTube Monetization Matrix checks
    yt_hybrid = ReleaseDisclosureManager.evaluate_youtube_monetization_channels(
        disclosure_label="Human Vocal + AI Instrumental (Hybrid)",
        distributor="TuneCore",
        license_ref="Suno-Pro-2026",
    )
    assert yt_hybrid["total_count"] == 11 and yt_hybrid["eligible_count"] == 7, yt_hybrid
    assert yt_hybrid["youtube_content_id_recommended"] is False
    assert "YouTube (Audio)" in yt_hybrid["eligible_names"]
    assert "YouTube (Red)" in yt_hybrid["eligible_names"]
    assert "Youtube Shorts" in yt_hybrid["eligible_names"]
    assert "YouTube (ContentID)" in yt_hybrid["blocked_names"]

    yt_human = ReleaseDisclosureManager.evaluate_youtube_monetization_channels(
        disclosure_label="100% Human Recorded (Original Master)",
        distributor="DistroKid",
    )
    assert yt_human["eligible_count"] == 11 and yt_human["youtube_content_id_recommended"] is True, yt_human

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wav48 = Path(tmp) / "test_48k_youtube.wav"
        _make_wav(wav48, sr=48000)

        # 2. Mode 6 UI 1-Click Auto-Detect Distro + Live Sync
        mv = AudioMasteringView()
        assert hasattr(mv, "btn_auto_detect_distro")
        emitted = []
        mv.target_distributor_changed.connect(lambda d, m7: emitted.append((d, m7)))

        mv.tracks = [{
            "path": str(wav48),
            "title": "Test 48k YouTube Single",
            "status": "Ready",
            "checked": True,
            "analysis": {
                "sample_rate": 48000,
                "lufs": -14.8,
                "true_peak": -1.5,
                "bpm": 110,
                "key": "C Major",
                "dynamic_range": 9.5,
                "genre": "Pop",
                "mood": "Warm",
                "vocal_register": "Mid / Male Tenor",
                "vocal_gender": "Male",
                "artifacts": {"artifact_index": 32, "harsh_index": 24, "mud_index": 28, "air_missing_index": 20},
            },
        }]
        mv.current_track_idx = 0
        mv._on_1click_auto_detect_distro()

        assert mv.combo_auto_target_distro.currentText() == "TuneCore", mv.combo_auto_target_distro.currentText()
        assert emitted and emitted[-1] == ("TuneCore", "TuneCore"), emitted
        assert mv.combo_daw_chain_preset.currentText() == "DistroKid + TuneCore + YouTube Earning Safe (48kHz)"
        assert mv.combo_target_preset.currentText() == "DistroKid + TuneCore + YouTube Safe (-14.0 LUFS / -1.2 dBTP)"
        assert mv.slider_neural_disruptor.value() == 0

        # Switching distributor updates live + emits Mode 7 sync
        mv.combo_auto_target_distro.setCurrentText("DistroKid")
        assert emitted[-1] == ("DistroKid", "DistroKid"), emitted

        # 3. Mode 7 UI 1-Click Auto-Detect Platform + Content ID Safety Guard + 11-Channel QC Report
        dv = DistroUploadView()
        assert hasattr(dv, "btn_plat_auto")
        dv.set_platform("DistroKid")
        dv.chk_store_cid.setChecked(True)
        dv.combo_ai_disclosure.setCurrentText("Human Vocal + AI Instrumental (Hybrid)")
        dv.tracks = [{"title": "Test 48k YouTube Single", "audio_path": str(wav48)}]
        dv.selected_track_idx = 0
        dv.auto_detect_platform_for_tracks()
        assert dv.current_platform == "TuneCore", dv.current_platform
        assert dv.btn_plat_tunecore.isChecked()
        assert not dv.chk_store_cid.isChecked(), "Content ID must auto-disable for Hybrid tracks"
        qc_txt = dv.txt_qc_report.toPlainText()
        assert "YouTube (Audio)" in qc_txt and "Youtube Creator Music PUB" in qc_txt

        # 4. MainWindow bridge auto-sync (switching back to TuneCore with Hybrid Human Vocal upgrades disclosure safely)
        win = MainWindow()
        win.distro_view.set_platform("DistroKid")
        win.distro_view.chk_store_cid.setChecked(True)
        win.master_view.chk_auto_feed_distro_tab.setChecked(True)
        tr_hybrid = dict(mv.tracks[0])
        tr_hybrid["_batch_voice_replaced"] = True
        win.master_view.tracks = [tr_hybrid]
        win.master_view.current_track_idx = 0
        win.master_view._on_1click_auto_detect_distro()
        assert win.distro_view.current_platform == "TuneCore", win.distro_view.current_platform
        assert win.distro_view.combo_ai_disclosure.currentText() == "Human Vocal + AI Instrumental (Hybrid)"
        assert not win.distro_view.chk_store_cid.isChecked()

        try:
            dv.hook_player.stop()
            mv.player.stop()
            win.distro_view.hook_player.stop()
            win.master_view.player.stop()
            win.close()
        except Exception:
            pass

    print("AUTO_DETECT_DISTRO_SELECT=OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
