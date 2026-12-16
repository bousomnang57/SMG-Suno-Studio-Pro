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
from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


def _make_wav(path: Path, sr: int = 44100, dur: float = 1.6):
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    sig = 0.28 * np.sin(2.0 * np.pi * 220.0 * t) + 0.14 * np.sin(2.0 * np.pi * 440.0 * t)
    stereo = np.stack([sig, sig * 0.94], axis=1)
    sf.write(str(path), stereo, sr, subtype="PCM_24")


def test_suno_official_download_bridges_and_watch():
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    mv = win.master_view
    sb = win.suno_browser_view

    # Pause watcher on real user directory during deterministic test assertions
    orig_watch = mv.chk_watch_suno_downloads.isChecked()
    mv.chk_watch_suno_downloads.setChecked(False)

    try:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            suno_dl_dir = tmp / "suno_dl"
            suno_dl_dir.mkdir(parents=True, exist_ok=True)

            wav1 = suno_dl_dir / "Neon_Highway_24bit.wav"
            wav2 = suno_dl_dir / "Midnight_Coffee.wav"
            _make_wav(wav1)
            _make_wav(wav2)

            # Companion lyrics file + junk temp/hook files that MUST be skipped
            (suno_dl_dir / "Neon_Highway_Lyrics.txt").write_text(
                "Title: Neon Highway\n==================================================\n\n[Verse 1]\nNeon lights under the rain\n",
                encoding="utf-8",
            )
            (suno_dl_dir / ".raw_temp.wav").write_bytes(b"RIFF0000WAVE")
            _make_wav(suno_dl_dir / "Neon_Highway_Hook30s.wav", dur=0.5)
            # Duplicate _Original.mp3 alongside _24bit.wav should be skipped cleanly
            (suno_dl_dir / "Neon_Highway_Original.mp3").write_bytes(b"ID3test")

            mv.tracks.clear()
            mv.current_track_idx = -1

            # 1. Import Official Suno Downloads
            imported = mv.import_official_suno_downloads(source_dir=suno_dl_dir)
            assert imported == 2, f"Expected 2 imported tracks, got {imported}"
            assert len(mv.tracks) == 2
            assert "Neon lights under the rain" in mv.tracks[0].get("lyrics", "")
            assert mv.tracks[0].get("tabs_auto_fed") == 7

            # Wait for background QueueAnalyzeWorker on Track 2
            for _ in range(120):
                app.processEvents()
                if not (mv.queue_analyze_worker and mv.queue_analyze_worker.isRunning()):
                    break
                mv.queue_analyze_worker.wait(50)
            app.processEvents()
            assert mv.tracks[1].get("analysis") is not None
            assert mv.tracks[1].get("status") == "✓ 7-Tab Ready"

            # 2. Recent (24h) System Downloads Importer (keeps fresh, skips 48h old)
            sys_dl_dir = tmp / "sys_dl"
            sys_dl_dir.mkdir(parents=True, exist_ok=True)
            fresh_wav = sys_dl_dir / "Fresh_Browser_Download.wav"
            old_wav = sys_dl_dir / "Old_Download_48h.wav"
            _make_wav(fresh_wav)
            _make_wav(old_wav)
            old_ts = time.time() - (48.0 * 3600.0)
            os.utime(old_wav, (old_ts, old_ts))

            imp_recent = mv.import_recent_browser_downloads(source_dir=sys_dl_dir, max_age_hours=24.0)
            assert imp_recent == 1, f"Expected 1 recent download imported, got {imp_recent}"
            assert any("Fresh_Browser_Download.wav" in tr["path"] for tr in mv.tracks)
            assert not any("Old_Download_48h.wav" in tr["path"] for tr in mv.tracks)

            # 3. Mode 5 Quiet Auto-Queue signal must NOT steal focus away from Mode 5 (index 5)
            wav3 = tmp / "Quiet_Suno_Official.wav"
            _make_wav(wav3)
            win._set_studio_mode(5)
            assert win.stack.currentIndex() == 5
            sb.auto_queue_master_requested.emit(str(wav3))
            app.processEvents()
            assert win.stack.currentIndex() == 5, "Quiet auto-queue must keep user in Mode 5 Suno Browser"
            assert any("Quiet_Suno_Official.wav" in tr["path"] for tr in mv.tracks)

            # Wait for any background scan triggered by quiet queue before exiting
            for _ in range(120):
                app.processEvents()
                if not (mv.queue_analyze_worker and mv.queue_analyze_worker.isRunning()):
                    break
                mv.queue_analyze_worker.wait(50)

            # 4. Mode 5 '🚀 All -> Master' signal switches cleanly to Mode 6 (index 6)
            assert hasattr(sb, "chk_auto_queue_dl_to_master")
            assert hasattr(sb, "btn_send_all_dl_to_master")
            sb.import_all_suno_downloads_requested.emit()
            app.processEvents()
            assert win.stack.currentIndex() == 6

            for _ in range(120):
                app.processEvents()
                if not (mv.queue_analyze_worker and mv.queue_analyze_worker.isRunning()):
                    break
                mv.queue_analyze_worker.wait(50)

            win.distro_view.hook_player.stop()
            win.distro_view.hook_player.setSource(QUrl())
            win.master_view.player.stop()
            win.master_view.player.setSource(QUrl())
            app.processEvents()
    finally:
        mv.chk_watch_suno_downloads.setChecked(orig_watch)
        if mv.queue_analyze_worker and mv.queue_analyze_worker.isRunning():
            mv.queue_analyze_worker.stop()
            mv.queue_analyze_worker.wait(500)
        win.distro_view.hook_player.stop()
        win.distro_view.hook_player.setSource(QUrl())
        win.master_view.player.stop()
        win.master_view.player.setSource(QUrl())

    return app, win


if __name__ == "__main__":
    _app_ref, _win_ref = test_suno_official_download_bridges_and_watch()
    print("SUNO_OFFICIAL_WATCH_V29_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
