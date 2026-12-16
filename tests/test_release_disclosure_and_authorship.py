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

from app.audio_mastering_engine import AudioMasteringEngine, DETECTION_EVASION_PARAM_KEYS
from app.daw_session_pack import DAWSessionPackExporter
from app.release_disclosure import (
    AI_DISCLOSURE_LEVELS,
    DISTRIBUTOR_DISCLOSURE_POLICIES,
    ReleaseDisclosureManager,
)
from app.ui.audio_mastering_view import BatchMasterPoolWorker
from app.ui.main_window import MainWindow
from app.ui.release_disclosure_dialog import ReleaseDisclosureDialog


def test_release_disclosure_and_authorship():
    app = QApplication.instance() or QApplication(sys.argv)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. Verify detection-evasion processing is stripped from rescue & Auto-All merge
        dirty_params = {
            "neural_disruptor_pct": 85.0,
            "vocal_resynth_pct": 75.0,
            "spectral_inpaint_pct": 70.0,
            "magnetic_hysteresis_pct": 80.0,
            "vocal_breath_fry_pct": 65.0,
            "vocal_jitter_shimmer_pct": 60.0,
            "voice_character": "Warm Baritone",
            "de_harsh_amount": 60.0,
        }
        rescue = AudioMasteringEngine.build_deep_rescue_params(dirty_params)
        for k in DETECTION_EVASION_PARAM_KEYS:
            if k in rescue:
                assert rescue[k] in (0.0, "Natural (No Shift)"), (k, rescue[k])
        assert rescue["de_harsh_amount"] == 60.0

        merged = BatchMasterPoolWorker._merge_rec_into_params(
            dirty_params,
            {"anti_ai_params": {"neural_disruptor_pct": 90.0, "de_harsh_amount": 68.0}},
            already_new_voice=False,
            orig_lufs=-15.0,
            album_consistency=True,
            strict_ai=True,
        )
        assert merged.get("neural_disruptor_pct", 0.0) == 0.0
        assert merged.get("de_harsh_amount") == 68.0

        # 2. Verify AI Disclosure & Per-Distributor Policy Compliance Engine
        bad_cid = ReleaseDisclosureManager.evaluate_distributor_compliance(
            disclosure_label="AI-Assisted (Paid Commercial License)",
            distributor="DistroKid",
            youtube_content_id=True,
            license_ref="",
            human_contributions=[],
        )
        assert not bad_cid["passed"] and len(bad_cid["warnings"]) >= 2

        proof_wav = tmp / "lead_vocal_take1.wav"
        sr = 44100
        t = np.linspace(0.0, 1.5, int(sr * 1.5), endpoint=False, dtype=np.float32)
        sig = 0.3 * np.sin(2.0 * np.pi * 220.0 * t)
        sf.write(str(proof_wav), np.column_stack([sig, sig]), sr, subtype="PCM_24")

        entry = ReleaseDisclosureManager.create_contribution_entry(
            role="Lead Vocal Recorded (Human Microphone Take)",
            contributor="Alex Rivers",
            notes="Recorded dry on SM7B",
            evidence_path=str(proof_wav),
        )
        assert entry["timestamp"] and len(entry["evidence_sha256"]) == 64

        good_hybrid = ReleaseDisclosureManager.evaluate_distributor_compliance(
            disclosure_label="Human Vocal + AI Instrumental (Hybrid)",
            distributor="TuneCore",
            youtube_content_id=False,
            license_ref="Suno-Pro-2026-8841",
            human_contributions=[entry],
        )
        assert good_hybrid["passed"] and good_hybrid["score"] == 100

        rec = ReleaseDisclosureManager.build_disclosure_record(
            title="Winter Boardwalk",
            artist="SMG Studio",
            songwriter_legal="Alex Rivers",
            distributor="DistroKid",
            ai_disclosure="Human Vocal + AI Instrumental (Hybrid)",
            ai_tools_used="Suno Pro (Backing Sketch)",
            license_ref="Suno-Pro-2026-8841",
            youtube_content_id=False,
            lyrics="[Verse 1]\nWalked down to the boardwalk",
            audio_path=str(proof_wav),
            human_contributions=[entry],
        )
        bundle = ReleaseDisclosureManager.export_disclosure_bundle(rec, tmp)
        assert Path(bundle["json_path"]).exists() and Path(bundle["txt_path"]).exists()
        txt_content = Path(bundle["txt_path"]).read_text(encoding="utf-8")
        assert "Lead Vocal Recorded (Human Microphone Take)" in txt_content
        assert "Suno-Pro-2026-8841" in txt_content

        # 3. Verify DAW Session Manifest includes Timestamped Human Authorship Log
        daw_res = DAWSessionPackExporter.export_daw_session_pack(
            audio_path=proof_wav,
            out_dir=tmp,
            title="Winter Boardwalk",
            artist="SMG Studio",
            lyrics="[Verse 1]\nOriginal human lyrics",
            include_4stems=False,
            include_click_track=False,
            ai_disclosure="Human Vocal + AI Instrumental (Hybrid)",
        )
        man = json.loads(Path(daw_res["files"]["manifest_json"]).read_text(encoding="utf-8"))
        auth_log = man["human_authorship_log"]
        assert auth_log["ai_disclosure"] == "Human Vocal + AI Instrumental (Hybrid)"
        assert len(auth_log["source_audio_sha256"]) == 64
        assert len(auth_log["human_contributions"]) == 1

        # 4. Interactive ReleaseDisclosureDialog + Mode 7 / Mode 6 UI checks
        dlg = ReleaseDisclosureDialog(
            is_dark=True,
            title="Winter Boardwalk",
            artist="SMG Studio",
            distributor="TuneCore",
            ai_disclosure=AI_DISCLOSURE_LEVELS[1],
            license_ref="Suno-Pro-2026-8841",
            human_contributions=[entry],
        )
        assert dlg.combo_distributor.count() == len(DISTRIBUTOR_DISCLOSURE_POLICIES)
        assert dlg.table_contribs.rowCount() == 1
        dlg.txt_notes.setText("Chorus doubles L/R")
        dlg._add_contribution()
        assert dlg.table_contribs.rowCount() == 2

        win = MainWindow()
        try:
            assert "Bypass AI Tag" not in win.master_view.btn_1click_big.text()
            assert hasattr(win.distro_view, "combo_ai_disclosure")
            assert hasattr(win.distro_view, "btn_ai_policy_log")
            proj = win.distro_view.build_project_dict()
            assert proj["ai_disclosure"] in AI_DISCLOSURE_LEVELS
        finally:
            win.master_view.player.stop()
            win.distro_view.hook_player.stop()
            app.processEvents()

        return app, dlg, win


if __name__ == "__main__":
    _refs = test_release_disclosure_and_authorship()
    print("RELEASE_DISCLOSURE_AND_AUTHORSHIP_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
