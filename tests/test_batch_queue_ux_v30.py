import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QApplication

from app.ui.audio_mastering_view import AudioMasteringView


def _mk_track(idx: int, path: str, checked: bool = True, status: str = "✓ 7-Tab Ready", kept: str = ""):
    return {
        "title": f"Song {idx} Long Title Demo",
        "path": path,
        "bpm": 124,
        "key": "C Major",
        "lufs": -14.4,
        "target_lufs": -14.0,
        "score": 76,
        "status": status,
        "checked": checked,
        "kept_vault_id": kept,
    }


def test_batch_queue_select_all_and_bulk_remove():
    app = QApplication.instance() or QApplication(sys.argv)
    mv = AudioMasteringView()
    # Save original queue & prevent test from overwriting user's saved queue
    orig_save = mv.save_queue_state
    mv.save_queue_state = lambda: None
    try:
        mv.tracks = [
            _mk_track(1, "C:/fake/a.wav", checked=True, kept="v1"),
            _mk_track(2, "C:/fake/b.wav", checked=True),
            _mk_track(3, "C:/fake/b.wav", checked=True),  # duplicate path
            _mk_track(4, "C:/fake/c.wav", checked=True),
        ]
        mv._refresh_table()

        # 1. Dynamic labels & compact non-truncated cells + full tooltip
        assert mv.btn_q_check.text() == "☐ None (4)", mv.btn_q_check.text()
        assert mv.btn_q_remove.text() == "Remove (4)", mv.btn_q_remove.text()
        assert mv.table_queue.item(1, 3).text() == "-14.4→-14", mv.table_queue.item(1, 3).text()
        assert mv.table_queue.item(1, 5).text() == "✓ Ready", mv.table_queue.item(1, 5).text()
        assert "Song 2 Long Title Demo" in mv.table_queue.item(1, 1).toolTip()

        # 2. Remove duplicates
        rem_d = mv.remove_duplicate_tracks()
        assert rem_d == 1 and len(mv.tracks) == 3

        # 3. Move track up/down
        mv.move_queue_track(2, -1)
        assert mv.tracks[1]["path"] == "C:/fake/c.wav"

        # 4. Clear finished (Kept) only
        rem_f = mv.remove_finished_tracks()
        assert rem_f == 1 and len(mv.tracks) == 2

        # 5. Click 'Sel' column header -> toggles all off -> toggles all on
        mv._on_queue_header_clicked(0)
        assert mv.btn_q_remove.text() == "Remove"
        assert all(not t["checked"] for t in mv.tracks)
        mv._on_queue_header_clicked(0)
        assert mv.btn_q_remove.text() == "Remove (2)"
        assert all(t["checked"] for t in mv.tracks)

        # 6. Select all -> 1-click Remove deletes ALL checked tracks cleanly
        mv.btn_q_remove.click()
        assert len(mv.tracks) == 0
        assert mv.current_track_idx == -1
        assert mv.btn_q_remove.text() == "Remove"
        assert mv.btn_q_check.text() == "☑ All"
    finally:
        mv.save_queue_state = orig_save
        mv.player.stop()
        mv.player.setSource(QUrl())
        app.processEvents()

    return app, mv


if __name__ == "__main__":
    _app_ref, _mv_ref = test_batch_queue_select_all_and_bulk_remove()
    print("BATCH_QUEUE_UX_V30_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
