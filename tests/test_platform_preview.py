"""Platform loudness preview: playback rules, verdicts, and rendered previews."""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import platform_preview as pp  # noqa: E402
from app.audio_mastering_engine import AudioMasteringEngine as E  # noqa: E402

P = pp.PLATFORM_BY_KEY


def test_loud_master_is_turned_down_everywhere_normalized():
    lufs, tp = -9.0, -0.5
    assert abs(pp.playback_gain(lufs, tp, P["spotify"]) - (-5.0)) < 1e-9
    assert abs(pp.playback_gain(lufs, tp, P["apple"]) - (-7.0)) < 1e-9
    for k in ("youtube", "amazon", "tidal"):
        assert abs(pp.playback_gain(lufs, tp, P[k]) - (-5.0)) < 1e-9
    assert pp.playback_gain(lufs, tp, P["tiktok"]) == 0.0
    row = pp.describe(lufs, tp, P["youtube"])
    assert row["status"] == "down" and "Turned down 5.0 dB" in row["verdict"]
    assert row["played_lufs"] == -14.0 and row["played_peak_dbtp"] == -5.5


def test_quiet_master_down_only_vs_peak_limited():
    # plenty of headroom: Spotify/Apple bring it up fully, down-only platforms leave it quiet
    lufs, tp = -18.0, -6.0
    assert abs(pp.playback_gain(lufs, tp, P["spotify"]) - 4.0) < 1e-9
    assert abs(pp.playback_gain(lufs, tp, P["apple"]) - 2.0) < 1e-9
    assert pp.playback_gain(lufs, tp, P["youtube"]) == 0.0
    yt = pp.describe(lufs, tp, P["youtube"])
    assert yt["status"] == "quiet" and "4.0 dB quieter" in yt["verdict"]
    assert pp.describe(lufs, tp, P["spotify"])["status"] == "ok"
    # peaks near the top: Spotify can only add 1 dB (peak limit -1 dBTP)
    sp = pp.describe(-18.0, -2.0, P["spotify"])
    assert sp["gain_db"] == 1.0 and sp["played_peak_dbtp"] == -1.0
    assert sp["status"] == "quiet" and "peaks stop it" in sp["verdict"]
    # no headroom at all: never a negative "boost"
    assert pp.playback_gain(-18.0, 0.0, P["spotify"]) == 0.0


def test_monitor_mode_lookup_including_old_label():
    for p in pp.PLATFORMS:
        assert pp.platform_for_monitor_mode(p.monitor_mode) is p
    assert pp.platform_for_monitor_mode("📱 TikTok -11 AAC") is P["tiktok"]
    assert pp.platform_for_monitor_mode("Stereo") is None
    assert pp.platform_for_monitor_mode("📱 Phone / NS-10") is None


def test_summary_notes():
    loud = [pp.describe(-8.0, -0.3, p) for p in pp.PLATFORMS]
    notes = pp.summarize(loud)
    assert "turn this master down" in notes[0] and "Spotify" in notes[0] and "TikTok" not in notes[0]
    quiet = [pp.describe(-19.0, -8.0, p) for p in pp.PLATFORMS]
    assert any("quieter than other songs" in n and "YouTube" in n for n in pp.summarize(quiet))
    level = [pp.describe(-14.0, -1.0, p) for p in pp.PLATFORMS]
    same = pp.summarize(level, [pp.describe(-12.0, -1.0, p) for p in pp.PLATFORMS])
    assert any("about the same level" in n for n in same)


def _song(path: Path, target_lufs: float, sr: int = 44100, sec: float = 8.0):
    t = np.arange(int(sr * sec)) / sr
    rng = np.random.default_rng(3)
    sig = 0.4 * np.sin(2 * np.pi * 220 * t) + 0.2 * np.sin(2 * np.pi * 660 * t) + 0.05 * rng.standard_normal(len(t))
    sig *= 0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t) ** 2
    st = np.column_stack([sig, sig * 0.95]).astype(np.float32)
    cur = E.measure_lufs(st, sr)
    st = st * np.float32(10 ** ((target_lufs - cur) / 20))
    sf.write(str(path), st, sr, subtype="FLOAT")
    return path


def test_rendered_previews_follow_the_rules():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        loud = _song(td / "loud.wav", -10.0)
        quiet = _song(td / "quiet.wav", -20.0)

        def lufs_of(p):
            buf, sr = E.load_audio(p)
            return E.measure_lufs(buf, sr), np.max(np.abs(buf))

        # lossless (Tidal): loud file turned down to -14, quiet file left alone
        l_out, _ = lufs_of(pp.render_preview(loud, P["tidal"], td / "t_loud.wav"))
        q_out, _ = lufs_of(pp.render_preview(quiet, P["tidal"], td / "t_quiet.wav"))
        assert abs(l_out - (-14.0)) < 0.3, l_out
        assert abs(q_out - (-20.0)) < 0.3, q_out
        # Spotify through its codec: quiet file raised toward -14 but never clipped
        s_out, s_peak = lufs_of(pp.render_preview(quiet, P["spotify"], td / "s_quiet.wav"))
        assert s_out > -20.0 + 1.0 and s_out < -13.5, s_out
        assert s_peak <= 1.0
        # the old audition entry point uses the same rule (no more push-to-target + clip)
        from app.mastering_pro_suite import MasteringProSuite
        y = MasteringProSuite.render_codec_audition_wav(quiet, "🟥 YouTube -14 Opus", td / "y_quiet.wav")
        y_out, _ = lufs_of(y)
        assert abs(y_out - (-20.0)) < 0.8, y_out

        res = pp.analyze(loud, quiet)
        assert res["master"]["lufs"] > res["original"]["lufs"]
        assert len(res["master"]["platforms"]) == len(pp.PLATFORMS) and res["notes"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("PLATFORM_PREVIEW_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
