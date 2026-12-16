"""
End-to-End Verification Suite for Deep Studio Features (v33):
1. StemProMixerEngine (4-Stem Mixer, Constant-Power Pan, Mute/Solo, 6x 24-bit WAV Bundle)
2. CommercialReferenceLibrary (6 Built-In Commercial Genre Mastering Targets)
3. AlbumCohesionEngine (Multi-Track EP/Album Loudness, Brightness & Gap Cohesion)
4. ReleaseVideoPackEngine (1-Click 16:9 YouTube + 9:16 TikTok/Reels/Shorts MP4s)
5. Mode 6 & Mode 7 UI Wiring (keeps mv.tabs.count() == 6; Release lives in Mode 8)
"""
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

from app.distro_packager import generate_store_cover_3000
from app.studio_deep_features import (
    AlbumCohesionEngine,
    COMMERCIAL_REFERENCE_TARGETS,
    CommercialReferenceLibrary,
    ReleaseVideoPackEngine,
    STEM_NAMES,
    StemProMixerEngine,
)
from app.ui.audio_mastering_view import AudioMasteringView
from app.ui.distro_upload_view import DistroUploadView


def _make_demo_wav(path: Path, dur: float = 2.5, sr: int = 44100, gain: float = 0.25, bright: float = 0.08):
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
    # Center vocal + low bass + bright side shimmer
    vocal = gain * 0.5 * (np.sin(2.0 * np.pi * 240.0 * t) + 0.4 * np.sin(2.0 * np.pi * 720.0 * t))
    bass = gain * 0.6 * np.sin(2.0 * np.pi * 75.0 * t)
    hi_l = bright * np.sin(2.0 * np.pi * 4200.0 * t)
    hi_r = bright * np.sin(2.0 * np.pi * 4200.0 * t + 1.1)
    stereo = np.column_stack([vocal + bass + hi_l, vocal + bass + hi_r]).astype(np.float32)
    sf.write(str(path), stereo, sr, subtype="PCM_24")
    return path


def test_deep_studio_features():
    app = QApplication.instance() or QApplication(sys.argv)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        tr1 = _make_demo_wav(tmp / "Track_01_Pop.wav", dur=2.5, gain=0.22, bright=0.05)
        tr2 = _make_demo_wav(tmp / "Track_02_Ballad.wav", dur=2.5, gain=0.40, bright=0.18)

        # 1. StemProMixerEngine: separate, pan, mute/solo, bounce & 6-WAV bundle export
        stems, sr = StemProMixerEngine.separate_to_memory(tr1)
        assert sr == 44100 and all(k in stems for k in STEM_NAMES)
        mix_solo_v = StemProMixerEngine.render_stem_mix(stems, sr, solos={"vocals": True})
        mix_mute_v = StemProMixerEngine.render_stem_mix(stems, sr, mutes={"vocals": True})
        assert np.all(np.isfinite(mix_solo_v)) and np.all(np.isfinite(mix_mute_v))
        assert float(np.max(np.abs(mix_solo_v))) > 1e-4

        panned_r = StemProMixerEngine._apply_constant_power_pan(stems["other"], 100.0)
        assert float(np.mean(np.abs(panned_r[:, 1]))) > float(np.mean(np.abs(panned_r[:, 0]))) * 10.0

        bounced = StemProMixerEngine.bounce_stem_mix_wav(
            tr1, tmp / "bounced_mix.wav",
            gains_db={"vocals": 2.0, "drums": 1.0, "bass": 0.5, "other": -1.5},
            vocal_pocket_glue_pct=45.0,
        )
        assert Path(bounced["output_path"]).exists()

        bundle = StemProMixerEngine.export_stem_bundle(tr1, tmp / "stem_pack")
        for k in ("balanced_mix", "acapella", "drums", "bass", "other", "karaoke_instrumental"):
            assert Path(bundle[k]).exists(), f"Missing exported stem: {k}"
        print("STEM_PRO_MIXER=OK")

        # 2. CommercialReferenceLibrary (all 6 genre targets)
        assert len(COMMERCIAL_REFERENCE_TARGETS) == 6
        for target_name in COMMERCIAL_REFERENCE_TARGETS:
            m = CommercialReferenceLibrary.match_track_to_target(tr1, target_name)
            assert len(m["eq_gains"]) == 7
            assert all(-6 <= g <= 6 for g in m["eq_gains"])
            assert 100 <= int(m["stereo_width"]) <= 140
        print("COMMERCIAL_REF_LIBRARY=OK")

        # 3. AlbumCohesionEngine
        coh = AlbumCohesionEngine.analyze_album_cohesion(
            [
                {"title": "Midnight Pop", "path": str(tr1)},
                {"title": "Velvet Rain", "path": str(tr2)},
            ],
            album_target_lufs=-14.0,
        )
        assert coh["track_count"] == 2
        assert coh["lufs_spread"] > 1.0
        assert 25 <= coh["cohesion_score"] <= 100
        assert len(coh["tracks"]) == 2
        print(f"ALBUM_COHESION=OK (score={coh['cohesion_score']}, spread={coh['lufs_spread']} LUFS)")

        # 4. ReleaseVideoPackEngine (16:9 YouTube + 9:16 Shorts MP4s)
        cov = tmp / "cover_3000.jpg"
        generate_store_cover_3000("Midnight Neon", "SMG Studio", "cyberpunk_neon", cov)
        vpack = ReleaseVideoPackEngine.build_release_video_pack(
            audio_path=tr1,
            output_dir=tmp / "videos",
            title="Midnight Neon",
            artist="SMG Studio",
            cover_path=cov,
            lyrics_text="[00:00.00] Dancing in the neon rain\n[00:01.00] Midnight echoes call your name",
            make_youtube_16_9=True,
            make_shorts_9_16=True,
            max_duration_sec=1.5,
        )
        assert Path(vpack["youtube_mp4"]).exists() and Path(vpack["youtube_mp4"]).stat().st_size > 5000
        assert Path(vpack["shorts_mp4"]).exists() and Path(vpack["shorts_mp4"]).stat().st_size > 5000
        print("RELEASE_VIDEO_PACK=OK")

        # 5. Mode 6 & Mode 7 UI Integration
        mv = AudioMasteringView()
        assert mv.tabs.count() == 6
        assert hasattr(mv, "nv_left_tabs") and mv.nv_left_tabs.count() == 3
        mv.txt_output_dir.setText(str(tmp / "ui_out"))
        mv.current_input_path = str(tr1)
        mv.tracks = [
            {"title": "Midnight Pop", "path": str(tr1), "checked": True},
            {"title": "Velvet Rain", "path": str(tr2), "checked": True},
        ]
        mv.current_track_idx = 0

        ref_ui = mv._match_commercial_genre_reference()
        assert ref_ui is not None and len(ref_ui["eq_gains"]) == 7

        coh_ui = mv._run_album_cohesion_check()
        assert coh_ui is not None and coh_ui["track_count"] == 2
        assert "album_target_lufs" in mv.tracks[0]

        mv._stem_gain_sliders["vocals"].setValue(2)
        b_ui = mv._bounce_4stem_mix_to_master()
        assert b_ui is not None and Path(b_ui["output_path"]).exists()

        dv = DistroUploadView()
        assert hasattr(dv, "btn_turbo_stage_fill")
        assert hasattr(dv, "chk_fast_pack")
        assert hasattr(dv, "_start_export_release_video_pack")
        mv._release_player_source()
        dv.hook_player.stop()
        app.processEvents()
        print("UI_DEEP_FEATURES_INTEGRATION=OK")


if __name__ == "__main__":
    test_deep_studio_features()
    print("STUDIO_DEEP_FEATURES_V33_TEST=OK", flush=True)
