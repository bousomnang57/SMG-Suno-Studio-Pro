import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QApplication
from app.ui.main_window import MainWindow


def test_batch_deep_upgrades_and_bridges():
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.resize(1380, 840)
    win.show()
    bv = win.batch_view

    sample_songs = [
        {"id": 1, "title": "Midnight Rain", "bpm": "120 BPM", "key": "Am", "genre": "Synthwave / Retro Pop", "language": "English",
         "style_prompt": "synthwave pop, auto-tune, robotic vocals", "lyrics": "[Verse 1]\nNeon lights under the rain\nShadows whisper my name", "status": "new", "is_favorite": True},
        {"id": 2, "title": "Midnight Rain", "bpm": "120 BPM", "key": "Am", "genre": "Pop", "language": "English",
         "style_prompt": "modern pop", "lyrics": "[Verse 1]\nWalking down the empty street\nShoes soaked by cold concrete", "status": "new", "is_favorite": False},
        {"id": 3, "title": "Quiet Harbor", "bpm": "120 BPM", "key": "Am", "genre": "Folk", "language": "English",
         "style_prompt": "acoustic folk", "lyrics": "[Verse 1]\nSalt air rusts the iron dock\nMorning coffee cools at six o'clock", "status": "new", "is_favorite": True},
        {"id": 4, "title": "Velvet Echo", "bpm": "74 BPM", "key": "Dm", "genre": "Ballad", "language": "English",
         "style_prompt": "piano ballad", "lyrics": "[Verse 1]\nDust settles on the cedar shelf\nFolding winter coats by myself", "status": "new", "is_favorite": False},
        {"id": 5, "title": "Runway Pulse", "bpm": "134 BPM", "key": "Em", "genre": "Dance", "language": "English",
         "style_prompt": "club dance", "lyrics": "[Verse 1]\nSubway doors slide open wide\nSneakers hitting tempo outside", "status": "new", "is_favorite": False},
    ]
    bv.all_songs = [dict(s) for s in sample_songs]
    bv._populate_grid(bv.all_songs)

    # 1. Deep Batch Anti-AI-Slop & Clone Audit + Auto-Fix
    audit = bv.audit_and_fix_batch_slop(auto_fix=True)
    assert audit["total"] == 5 and audit["fixed"] >= 2
    titles = [s["title"] for s in bv.all_songs]
    assert len(set(titles)) == 5, f"Duplicate title should be resolved: {titles}"
    assert "robotic" not in bv.all_songs[0]["style_prompt"].lower()
    assert "close-mic dry vocal" in bv.all_songs[0]["style_prompt"].lower()

    # 2. Harmonic & Energy Album Sequencer
    ordered = bv.sequence_album_harmonic_flow()
    assert len(ordered) == 5
    assert [s["id"] for s in ordered] == [1, 2, 3, 4, 5]
    # Slowest ballad (74 BPM) placed as album closer
    assert "74" in str(ordered[-1]["bpm"])

    # 3. 1-Click Send Starred Favorites -> Mode 7 Distro Tab
    bv.send_batch_to_distro(favorites_only=True)
    assert win.stack.currentIndex() == 7
    assert len(win.distro_view.tracks) == 2

    # 4. 1-Click Send Next Uncopied -> Mode 5 Suno Browser
    bv.send_next_uncopied_to_suno_browser()
    assert win.stack.currentIndex() == 5
    assert bv.all_songs[0]["status"] == "copied"

    # 5. Batch Deepen Weak Tracks offline fallback path (queue + local humanizer fallback)
    bv._batch_deepen_queue = [bv.all_songs[1]]
    bv._batch_deepen_active_song = bv.all_songs[0]
    bv._batch_deepen_queue.clear()
    bv._on_batch_deepen_one_error("offline test fallback")
    assert int(bv.all_songs[0].get("human_score", 0)) >= 90

    # 6. Count Dropdown -> Generate Button Sync, Non-Destructive Count Change & Click Generation
    from PyQt6.QtCore import QTimer
    from app.config import config_manager
    orig_model = config_manager.get("gemini_model", "gemini-flash-lite-latest")
    orig_songs_before_count = list(bv.all_songs)

    bv.combo_count.setCurrentText("5 Songs")
    assert bv.current_count == 5
    assert "Generate 5 Songs" in bv.btn_generate_batch.text(), bv.btn_generate_batch.text()
    assert bv.btn_append.text() == "+ Add 5", bv.btn_append.text()
    assert len(bv.all_songs) == len(orig_songs_before_count), "Changing count must not wipe existing tracks"
    assert bv._parse_count_text("១៥ បទ") == 15

    # Click Generate 5 Songs using offline local engine and verify exact 5 tracks returned & numbered 1..5
    config_manager.set("gemini_model", "local-code-engine")
    try:
        bv.txt_theme.setPlainText("midnight ocean drive")
        bv.btn_generate_batch.click()
        assert bv._is_worker_running()
        assert "0/5" in bv.btn_generate_batch.text() or "Generating" in bv.btn_generate_batch.text()

        for _ in range(80):
            app.processEvents()
            if not bv._is_worker_running():
                break
            bv.worker.wait(50)
        app.processEvents()

        assert not bv._is_worker_running()
        assert len(bv.all_songs) == 5, f"Expected 5 tracks, got {len(bv.all_songs)}"
        assert [s["id"] for s in bv.all_songs] == [1, 2, 3, 4, 5]
        assert bv.lbl_grid_badge.text() == "5 Tracks"
        assert "Generate 5 Songs" in bv.btn_generate_batch.text()
    finally:
        config_manager.set("gemini_model", orig_model)

    win.distro_view.hook_player.stop()
    win.distro_view.hook_player.setSource(QUrl())
    win.master_view.player.stop()
    win.master_view.player.setSource(QUrl())
    return app, win


if __name__ == "__main__":
    _app_ref, _win_ref = test_batch_deep_upgrades_and_bridges()
    print("BATCH_DEEP_V28_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
