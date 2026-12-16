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

from app.voice_replacer_engine import VoiceReplacerEngine, NEW_VOICE_PROFILES
from app.ui.main_window import MainWindow


def _make_suno_stereo_test_wav(path: Path, sr: int = 44100, dur: float = 2.2):
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    # Center lead vocal (240 Hz fundamental + formants) + wide stereo synth/bass backing
    v_env = (0.2 + 0.8 * np.maximum(0.0, np.sin(2.0 * np.pi * 1.4 * t)) ** 2)
    voc = v_env * (
        0.24 * np.sin(2.0 * np.pi * 240.0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 480.0 * t)
        + 0.10 * np.sin(2.0 * np.pi * 1200.0 * t)
        + 0.06 * np.sin(2.0 * np.pi * 2600.0 * t)
    )
    bass = 0.18 * np.sin(2.0 * np.pi * 60.0 * t)
    pad_l = 0.10 * np.sin(2.0 * np.pi * 320.0 * t)
    pad_r = 0.10 * np.sin(2.0 * np.pi * 410.0 * t + 1.1)
    stereo = np.stack([voc + bass + pad_l, voc + bass + pad_r], axis=1)
    sf.write(str(path), stereo, sr, subtype="PCM_24")


def _spectral_centroid_hz(path: Path) -> float:
    x, sr = sf.read(str(path), always_2d=True)
    m = np.mean(x, axis=1)
    spec = np.abs(np.fft.rfft(m))
    freqs = np.fft.rfftfreq(len(m), 1.0 / sr)
    return float(np.sum(freqs * spec) / (np.sum(spec) + 1e-12))


def test_new_voice_replacer_engine_and_ui():
    assert len(NEW_VOICE_PROFILES) == 15
    assert "✨ Silky Velvet Pop Male (LA-2A Smooth)" in NEW_VOICE_PROFILES
    assert "✨ Smooth Studio R&B / Ballad Female (Neumann Silk)" in NEW_VOICE_PROFILES
    assert "✨ Warm Acoustic Khmer Velvet (Natural Smooth)" in NEW_VOICE_PROFILES
    assert "✨ Romantic Khmer Acoustic Male (Warm Tenor)" in NEW_VOICE_PROFILES
    assert "✨ Silky Female Indie / Whisper Studio (U47 Velvet)" in NEW_VOICE_PROFILES
    assert "⚡ Female Rock / Alt Studio Grit (SM7B Dynamic)" in NEW_VOICE_PROFILES
    assert "✨ Intimate Radio Crooner (Zero-Harsh Ribbon)" in NEW_VOICE_PROFILES

    # Gender-aware routing regression check (Rock/Indie/Khmer Male vs Female)
    from app.audio_mastering_engine import AudioMasteringEngine
    fem_rock = AudioMasteringEngine.recommend_distro_bypass_profile(
        analysis={"vocal_gender": "Female", "vocal_register": "Warm / Female Alto", "genre": "Alternative Rock"},
        title="Electric Fire",
    )
    assert fem_rock["new_voice_profile"] == "⚡ Female Rock / Alt Studio Grit (SM7B Dynamic)", fem_rock
    fem_indie = AudioMasteringEngine.recommend_distro_bypass_profile(
        analysis={"vocal_gender": "Female", "vocal_register": "Warm / Female Alto", "genre": "Indie Whisper Ballad", "bpm": 84},
        title="Rain Window",
    )
    assert fem_indie["new_voice_profile"] == "✨ Silky Female Indie / Whisper Studio (U47 Velvet)", fem_indie
    kh_male = AudioMasteringEngine.recommend_distro_bypass_profile(
        analysis={"vocal_gender": "Male", "vocal_register": "Mid / Male Tenor", "genre": "Khmer Romantic Pop"},
        title="រាត្រីស្នេហ៍",
    )
    assert kh_male["new_voice_profile"] == "✨ Romantic Khmer Acoustic Male (Warm Tenor)", kh_male

    # 0. Direct Studio Vocal Silk Chain verification (de-esser + LA-2A leveler + zero NaN/clip)
    sr_t = 44100
    t_s = np.linspace(0.0, 1.5, int(sr_t * 1.5), endpoint=False, dtype=np.float64)
    # Harsh sibilant vocal signal (260 Hz voice + loud 7.2 kHz harsh 'S' burst)
    s_burst = np.where((t_s > 0.5) & (t_s < 0.8), 1.0, 0.0)
    raw_voc = 0.25 * np.sin(2.0 * np.pi * 260.0 * t_s) + (0.28 * s_burst * np.sin(2.0 * np.pi * 7200.0 * t_s))
    raw_st = np.stack([raw_voc, raw_voc], axis=1)
    silk_st = VoiceReplacerEngine.apply_studio_vocal_silk_chain(raw_st, sr=sr_t, smoothness_pct=92.0, chest_db=1.2, air_db=1.4, room_halo_pct=22.0)
    assert silk_st.shape == raw_st.shape
    assert np.all(np.isfinite(silk_st))
    # Verify 7.2 kHz sibilance peak energy is reduced relative to 260 Hz fundamental
    def _band_ratio(arr):
        m = 0.5 * (arr[:, 0] + arr[:, 1])
        sp = np.abs(np.fft.rfft(m))
        fr = np.fft.rfftfreq(len(m), 1.0 / sr_t)
        f_body = np.mean(sp[(fr >= 200) & (fr <= 400)]) + 1e-9
        f_sib = np.mean(sp[(fr >= 6000) & (fr <= 8500)]) + 1e-9
        return f_sib / f_body
    assert _band_ratio(silk_st) < _band_ratio(raw_st) * 0.88, "Expected Studio Vocal Silk Chain to tame 6-8.5 kHz sibilance"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        src_wav = tmp / "Suno_Pop_Lead.wav"
        _make_suno_stereo_test_wav(src_wav)

        # 1. Pure engine separation & phase-coherent vocal-tract morphing check
        stems = VoiceReplacerEngine.separate_vocals_and_instrumental(src_wav, tmp / "stems", prefer_demucs=False)
        vp = Path(stems["vocals_path"])
        ip = Path(stems["instrumental_path"])
        assert vp.exists() and ip.exists()

        male_out = Path(VoiceReplacerEngine.resynthesize_new_voice_offline(
            vp, tmp / "male.wav", profile_name="Warm Male Baritone (Acoustic Crooner)", formant_pct=-12, pitch_semitones=0, voice_blend_pct=100.0
        ))
        fem_out = Path(VoiceReplacerEngine.resynthesize_new_voice_offline(
            vp, tmp / "female.wav", profile_name="Silky Female Pop / Indie Soprano", formant_pct=12, pitch_semitones=0, voice_blend_pct=100.0
        ))
        assert male_out.exists() and fem_out.exists()
        c_male = _spectral_centroid_hz(male_out)
        c_fem = _spectral_centroid_hz(fem_out)
        assert c_fem > c_male + 80.0, f"Expected brighter formant centroid for female ({c_fem:.1f}) vs male ({c_male:.1f})"

        # 2. Full UI Tab 7 (New Voice Studio) + 1-Click Replace -> Auto-Master -> Mode 7 Distro chain
        app = QApplication.instance() or QApplication(sys.argv)
        win = MainWindow()
        win.resize(1380, 840)
        mv = win.master_view

        try:
            assert mv.tabs.count() == 6
            assert win.distro_view.dock_tabs.tabText(win.distro_view.master_release_tab_index) == "6.Master"
            mv._open_new_voice_window()
            assert mv.new_voice_window.isVisible()

            # Verify profile, Velvet Smoothness / Blend sliders & backend UI binding
            mv.combo_nv_profile.setCurrentText("✨ Smooth Studio R&B / Ballad Female (Neumann Silk)")
            assert mv.slider_nv_formant.value() == 5
            assert mv.slider_nv_smoothness.value() == 92
            assert mv.slider_nv_blend.value() == 86
            mv.combo_nv_profile.setCurrentText("Male -> Female Voice Swap (+12 st / Bright Formant)")
            assert mv.slider_nv_formant.value() == 14
            assert mv.spin_nv_pitch.value() == 12
            mv.combo_nv_profile.setCurrentText("Deep Soulful Male (R&B / Pop Tenor)")
            assert mv.slider_nv_formant.value() == -6
            assert mv.spin_nv_pitch.value() == 0

            mv.combo_nv_backend.setCurrentText("ElevenLabs Speech-to-Speech API")
            assert "ElevenLabs" in mv.lbl_nv_ext1.text()
            mv.combo_nv_backend.setCurrentText("Offline Studio Voice Morph (Built-In • Free)")

            out_dir = tmp / "out"
            mv.tracks.clear()
            mv.add_track_file(str(src_wav), auto_select=True)
            mv.txt_output_dir.setText(str(out_dir))
            mv.chk_auto_keep_master.setChecked(False)
            mv.chk_deep_check_auto_all.setChecked(True)
            mv.chk_bypass_gen_ai_auto.setChecked(True)
            mv.chk_auto_feed_distro_tab.setChecked(True)
            mv.combo_auto_target_distro.setCurrentText("DistroKid")

            # Click Button 3: Replace Voice -> 1-Click Auto-All Master -> Mode 7 Distro!
            mv.btn_nv_replace_and_distro.click()
            from PyQt6.QtCore import QThread
            for _ in range(1200):
                app.processEvents()
                vr_run = bool(mv.voice_replace_worker and mv.voice_replace_worker.isRunning())
                m_run = bool(mv.worker and mv.worker.isRunning())
                bp_run = bool(mv.batch_pool_worker and mv.batch_pool_worker.isRunning())
                if (not vr_run) and (not m_run) and (not bp_run) and (not mv.batch_running):
                    break
                if vr_run:
                    mv.voice_replace_worker.wait(50)
                elif m_run:
                    mv.worker.wait(50)
                elif bp_run:
                    mv.batch_pool_worker.wait(50)
                else:
                    QThread.msleep(25)
            app.processEvents()

            res_nv = mv._last_voice_replace_res
            assert res_nv and Path(res_nv["output_path"]).exists()
            assert "NEW VOICE REPLACEMENT COMPLETE" in mv.txt_nv_log.toPlainText()
            assert "Silk" in mv.txt_nv_log.toPlainText()
            assert mv.tracks[0]["path"].endswith("_NewVoice_24bit.wav")
            assert mv.tracks[0].get("master_path") and Path(mv.tracks[0]["master_path"]).exists()
            # Anti-Double-Processing Guard must zero redundant Tab 3 formant shift on _NewVoice_24bit.wav
            assert mv.slider_vocal_formant.value() == 0
            assert mv.slider_vocal_breath_fry.value() <= 30
            assert win.stack.currentIndex() == 7
            assert win.distro_view.current_platform == "DistroKid"
            assert len(win.distro_view.tracks) >= 1

            # 3. Verify Human Singing Purity (low synthetic hiss & compensated +12st gender swap)
            clean_voc_in = tmp / "clean_sung.wav"
            t_c = np.linspace(0.0, 1.5, int(sr_t * 1.5), endpoint=False, dtype=np.float64)
            sung = (
                0.28 * np.sin(2.0 * np.pi * 220.0 * t_c)
                + 0.16 * np.sin(2.0 * np.pi * 440.0 * t_c)
                + 0.09 * np.sin(2.0 * np.pi * 660.0 * t_c)
            )
            sf.write(str(clean_voc_in), np.stack([sung, sung], axis=1), sr_t, subtype="PCM_24")
            clean_voc_out = Path(VoiceReplacerEngine.resynthesize_new_voice_offline(
                clean_voc_in,
                tmp / "clean_sung_nv.wav",
                profile_name="✨ Smooth Studio R&B / Ballad Female (Neumann Silk)",
                voice_blend_pct=100.0,
            ))
            nv_sig, _ = sf.read(str(clean_voc_out), always_2d=True)
            nv_m = np.mean(nv_sig, axis=1)
            sp_nv = np.abs(np.fft.rfft(nv_m))
            fr_nv = np.fft.rfftfreq(len(nv_m), 1.0 / sr_t)
            # Non-harmonic white-noise region 2.0-5.2 kHz must stay ultra-quiet (no synthetic hiss)
            noise_band_rms = float(np.sqrt(np.mean(sp_nv[(fr_nv >= 2000) & (fr_nv <= 5200)] ** 2)))
            harm_pk = float(np.max(sp_nv[(fr_nv >= 200) & (fr_nv <= 460)]))
            assert noise_band_rms < harm_pk * 0.008, f"Synthetic hiss too high on sung note: {noise_band_rms} vs {harm_pk}"

            swap_out = Path(VoiceReplacerEngine.resynthesize_new_voice_offline(
                clean_voc_in,
                tmp / "swap_mf.wav",
                profile_name="Male -> Female Voice Swap (+12 st / Bright Formant)",
                voice_blend_pct=100.0,
            ))
            assert swap_out.exists()
            c_swap = _spectral_centroid_hz(swap_out)
            assert 300.0 <= c_swap <= 1400.0, f"Unexpected +12st centroid (chipmunk regression?): {c_swap:.1f} Hz"
        finally:
            win.distro_view.hook_player.stop()
            win.distro_view.hook_player.setSource(QUrl())
            win.master_view.player.stop()
            win.master_view.player.setSource(QUrl())
            app.processEvents()

    return app, win


if __name__ == "__main__":
    _app_ref, _win_ref = test_new_voice_replacer_engine_and_ui()
    print("NEW_VOICE_REPLACER_V28_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
