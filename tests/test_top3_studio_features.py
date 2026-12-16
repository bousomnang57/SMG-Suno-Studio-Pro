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
from PyQt6.QtWidgets import QApplication

from app.audio_mastering_engine import AudioMasteringEngine
from app.release_marketing_kit import ReleaseMarketingKit
from app.ui.main_window import MainWindow
from app.ui.music_video_dialog import MusicVideoDialog
from app.ui.promo_kit_dialog import PromoKitDialog
from app.upload_ready_vault import UploadReadyVault
from app.video_visualizer_engine import MusicVideoVisualizerEngine


def _make_test_wav(path: Path, sr: int = 44100, dur: float = 1.6):
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    voc = 0.25 * np.sin(2.0 * np.pi * 440.0 * t) + 0.14 * np.sin(2.0 * np.pi * 1320.0 * t)
    bass = 0.20 * np.sin(2.0 * np.pi * 65.0 * t)
    pad_l = 0.12 * np.sin(2.0 * np.pi * 310.0 * t)
    pad_r = 0.12 * np.sin(2.0 * np.pi * 390.0 * t + 0.8)
    st = np.stack([voc + bass + pad_l, voc + bass + pad_r], axis=1)
    sf.write(str(path), st, sr, subtype="PCM_24")


def test_top3_features():
    app = QApplication.instance() or QApplication(sys.argv)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        wav_p = tmp / "Midnight_Neon.wav"
        _make_test_wav(wav_p, dur=1.6)

        # ── 1. Music Video & 30s Vertical Reel Visualizer Engine ──
        mp4_yt = tmp / "Midnight_YT.mp4"
        res_yt = MusicVideoVisualizerEngine.render_music_video(
            audio_path=wav_p,
            output_mp4_path=mp4_yt,
            title="Midnight Neon",
            artist="SMG Studio",
            lyrics_text="[00:00.20] City lights reflect in rain\n[00:00.80] ភ្លៀងធ្លាក់កណ្តាលរាត្រី",
            format_preset="YouTube HD Official Audio / Lyric Video (16:9 • 1280x720)",
            theme_name="Neon Cyan Glow",
            show_captions=True,
            max_duration_sec=1.1,
        )
        assert mp4_yt.exists() and mp4_yt.stat().st_size > 10_000, res_yt
        assert res_yt["width"] == 1280 and res_yt["height"] == 720

        mp4_reel = tmp / "Midnight_Reel.mp4"
        res_reel = MusicVideoVisualizerEngine.render_music_video(
            audio_path=wav_p,
            output_mp4_path=mp4_reel,
            title="Midnight Neon",
            artist="SMG Studio",
            lyrics_text="[Verse 1]\nCity lights reflect tonight\nDancing under violet sky",
            format_preset="TikTok / Reels / Shorts 30s Chorus Hook (9:16 • 1080x1920)",
            theme_name="Warm Gold Studio",
            show_captions=True,
            max_duration_sec=0.8,
        )
        assert mp4_reel.exists() and mp4_reel.stat().st_size > 10_000, res_reel
        assert res_reel["width"] == 1080 and res_reel["height"] == 1920

        # ── 2. 4-Stem Balance Faders in AudioMasteringEngine ──
        m_flat = tmp / "master_flat.wav"
        m_vox_up = tmp / "master_vox_up.wav"
        AudioMasteringEngine.process_master(
            str(wav_p), str(m_flat),
            vocal_stem_isolate=True,
            stem_vocals_db=0.0, stem_drums_db=0.0, stem_bass_db=0.0, stem_other_db=0.0,
        )
        AudioMasteringEngine.process_master(
            str(wav_p), str(m_vox_up),
            vocal_stem_isolate=True,
            stem_vocals_db=4.5, stem_drums_db=-3.0, stem_bass_db=-2.0, stem_other_db=-3.0,
        )
        assert m_flat.exists() and m_vox_up.exists()
        a_flat, _ = sf.read(str(m_flat), always_2d=True)
        a_up, _ = sf.read(str(m_vox_up), always_2d=True)
        assert np.all(np.isfinite(a_up))
        assert float(np.mean(np.abs(a_up - a_flat))) > 1e-4, "4-Stem faders should measurably reshape balance"

        # ── 3. Release Marketing & Spotify Pitch Pack + Catalog Search / CSV Export ──
        pack_en = ReleaseMarketingKit.generate_promo_pack(
            title="Winter Boardwalk",
            artist="SMG Studio",
            genre="80s Synth Pop",
            mood="Melancholic Coastal",
            language="English",
            lyrics="[Verse 1]\nWalked down to the boardwalk where the salt air bites\n[Chorus]\nHold on to the neon tides",
            bpm="96 BPM",
            key_sig="Dm",
            isrc="US-SMG-26-00001",
            distributor="DistroKid",
            use_ai=False,
        )
        assert 40 < len(pack_en["spotify_pitch"]) <= 500
        assert "TITLE:" in pack_en["youtube_seo"] and "SEO TAGS" in pack_en["youtube_seo"]
        assert "TIKTOK" in pack_en["social_captions"]
        assert "US-SMG-26-00001" in pack_en["split_sheet"]
        saved_txt = Path(ReleaseMarketingKit.save_promo_pack(pack_en, tmp / "promo"))
        assert saved_txt.exists() and "SPOTIFY" in saved_txt.read_text(encoding="utf-8")

        pack_kh = ReleaseMarketingKit.generate_promo_pack(
            title="រាត្រីភ្លៀងធ្លាក់",
            artist="SMG Khmer",
            genre="Khmer Acoustic Ballad",
            language="Khmer",
            lyrics="[វគ្គ១]\nភ្លៀងធ្លាក់កណ្តាលរាត្រីនឹកដល់អនុស្សាវរីយ៍",
            use_ai=False,
        )
        assert "KHMER SOCIAL CAPTION" in pack_kh["social_captions"]

        vault = UploadReadyVault(base_dir=tmp / "vault_ut")
        vault.keep_master(
            title="Winter Boardwalk",
            artist="SMG Studio",
            master_path=str(m_flat),
            isrc="US-SMG-26-00001",
        )
        vault.keep_master(
            title="Neon Highway",
            artist="K-Star",
            master_path=str(m_vox_up),
            isrc="US-SMG-26-00002",
        )
        hits = vault.search_entries(query="boardwalk")
        assert len(hits) == 1 and hits[0]["title"] == "Winter Boardwalk"
        hits_isrc = vault.search_entries(query="00002")
        assert len(hits_isrc) == 1 and hits_isrc[0]["title"] == "Neon Highway"
        csv_p = Path(vault.export_catalog_csv(tmp / "catalog.csv"))
        assert csv_p.exists()
        with open(csv_p, "r", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 2

        # ── 4. UI Wiring Verification (Dialogs + Mode 6 + Mode 7 + Export Menu) ──
        mv_dlg = MusicVideoDialog(audio_path=str(wav_p), title="Winter Boardwalk", artist="SMG Studio")
        pk_dlg = PromoKitDialog(track_info={"title": "Winter Boardwalk", "artist": "SMG Studio"})
        assert mv_dlg.combo_format.count() == 4
        assert pk_dlg.tabs.count() == 4

        win = MainWindow()
        try:
            mv = win.master_view
            assert mv.tabs.count() == 6
            assert hasattr(mv, "spin_stem_vocals_db") and hasattr(mv, "btn_chorus_15s_preview")
            assert hasattr(mv, "btn_make_music_video")
            mv.spin_stem_vocals_db.setValue(2.5)
            mv.spin_stem_drums_db.setValue(-1.5)
            p = mv._collect_dsp_params()
            assert p["stem_vocals_db"] == 2.5 and p["stem_drums_db"] == -1.5
            mv._reset_4stem_faders()
            assert mv.spin_stem_vocals_db.value() == 0.0

            dv = win.distro_view
            assert hasattr(dv, "txt_vault_search")
            assert hasattr(dv, "btn_vault_make_video")
            assert hasattr(dv, "btn_vault_promo_kit")
            assert hasattr(dv, "btn_vault_export_csv")

            def _menu_texts(menu):
                texts = []
                for a in menu.actions():
                    texts.append(a.text().replace("&&", "&"))
                    if a.menu():
                        texts.extend(_menu_texts(a.menu()))
                return texts

            export_texts = _menu_texts(win.export_menu)
            assert any("Music Video" in t for t in export_texts)
            assert any("Promo & Spotify Pitch" in t for t in export_texts)
        finally:
            win.master_view.player.stop()
            win.distro_view.hook_player.stop()
            app.processEvents()

        return app, mv_dlg, pk_dlg, win


if __name__ == "__main__":
    _refs = test_top3_features()
    print("TOP3_STUDIO_FEATURES_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
