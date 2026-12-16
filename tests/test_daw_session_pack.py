import json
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

from app.daw_session_pack import DAWSessionPackExporter
from app.ui.daw_session_dialog import DAWSessionPackDialog
from app.ui.main_window import MainWindow


def test_daw_session_pack():
    app = QApplication.instance() or QApplication(sys.argv)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        sr = 44100
        dur = 3.0
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        env = 0.55 + 0.45 * np.sin(2.0 * np.pi * 2.0 * t)
        left = (0.35 * np.sin(2.0 * np.pi * 220.0 * t) + 0.20 * np.sin(2.0 * np.pi * 440.0 * t)) * env
        right = (0.35 * np.sin(2.0 * np.pi * 220.0 * t) + 0.15 * np.sin(2.0 * np.pi * 660.0 * t)) * env
        src_wav = tmp / "winter_demo.wav"
        sf.write(str(src_wav), np.column_stack([left, right]), sr, subtype="PCM_24")

        # 1. Analyze Metadata
        meta = DAWSessionPackExporter.analyze_session_metadata(src_wav)
        assert 50 <= int(meta["bpm"]) <= 200
        assert meta["sample_rate"] == sr
        assert meta["key"]

        # 2. Export Full 24-bit DAW & Human Vocal Session Pack (with 2-bar count-in + 4-Stems)
        res = DAWSessionPackExporter.export_daw_session_pack(
            audio_path=src_wav,
            out_dir=tmp,
            title="Winter Boardwalk",
            artist="SMG Studio",
            lyrics="[Verse 1]\nរាត្រីភ្លៀងធ្លាក់\nWalked down to the boardwalk",
            daw_target="FL Studio 2024 / 21",
            vocal_suppress_pct=92.0,
            include_4stems=True,
            include_click_track=True,
            count_in_bars=2,
            bpm_override=120,
            key_override="A Minor",
        )
        assert res["total_files"] == 11, res["total_files"]
        for k in ("click_track", "reference_mix", "instrumental_backing", "guide_vocal", "guide_sheet", "checklist_md", "manifest_json"):
            assert Path(res["files"][k]).exists(), k
        for sk in ("drums", "bass", "other", "vocals"):
            assert Path(res["stems_4track"][sk]).exists(), sk

        # Verify exact sample alignment across stems with 2-bar count-in at 120 BPM (4.0s pad + 3.0s audio = 7.0s)
        info_bak = sf.info(res["files"]["instrumental_backing"])
        info_vox = sf.info(res["files"]["guide_vocal"])
        info_drm = sf.info(res["stems_4track"]["drums"])
        info_clk = sf.info(res["files"]["click_track"])
        assert info_bak.frames == info_vox.frames == info_drm.frames
        assert abs(info_bak.frames - info_clk.frames) <= 8
        assert info_bak.subtype == "PCM_24"

        # Verify Khmer + English lyrics & manifest
        guide_txt = Path(res["files"]["guide_sheet"]).read_text(encoding="utf-8")
        assert "រាត្រីភ្លៀងធ្លាក់" in guide_txt and "120 BPM" in guide_txt and "A Minor" in guide_txt
        man = json.loads(Path(res["files"]["manifest_json"]).read_text(encoding="utf-8"))
        assert man["count_in_bars"] == 2 and abs(man["count_in_offset_sec"] - 4.0) < 1e-3

        # 3. Interactive Dialog + MainWindow Button Wiring
        dlg = DAWSessionPackDialog(
            is_dark=True,
            audio_path=str(src_wav),
            title="Winter Boardwalk",
            artist="SMG Studio",
            lyrics="[Chorus]\nSing it loud",
        )
        assert len(dlg.checklist_boxes) == 9
        dlg.checklist_boxes[0].setChecked(True)
        dlg.checklist_boxes[1].setChecked(True)
        assert "2 / 9" in dlg.lbl_checklist_pct.text()

        win = MainWindow()
        try:
            assert hasattr(win.master_view, "btn_ribbon_daw_session")
            assert hasattr(win.distro_view, "btn_vault_daw_session")
        finally:
            win.master_view.player.stop()
            win.distro_view.hook_player.stop()
            app.processEvents()

        return app, dlg, win


if __name__ == "__main__":
    _refs = test_daw_session_pack()
    print("DAW_SESSION_PACK_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
