"""
Platform loudness preview: what each streaming platform does to a file's level.

Streaming services measure a song's integrated loudness (LUFS) and change its playback
gain so songs sit at a similar level. The rules differ:

- Spotify and Apple Music turn loud songs down, and turn quiet songs up only as far as the
  song's peaks allow (they don't clip or limit it in their default setting).
- YouTube, Amazon Music and Tidal only ever turn songs down.
- TikTok / Reels publish no normalization, so a clip plays roughly as uploaded.

Targets are the platforms' published / widely measured defaults. Listeners can switch
normalization off, and platforms change these values over time, so treat the numbers as
a guide, not a guarantee.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

DOWN_ONLY = "down_only"
PEAK_LIMITED = "peak_limited"
NONE = "none"


@dataclass(frozen=True)
class Platform:
    key: str
    name: str
    target_lufs: Optional[float]   # None: no normalization
    rule: str                      # DOWN_ONLY | PEAK_LIMITED | NONE
    codec_key: Optional[str]       # MasteringProSuite codec for listening; None = lossless
    codec_label: str
    monitor_mode: str              # matching item in the Master monitor dropdown
    peak_limit_dbtp: float = -1.0  # PEAK_LIMITED: positive gain stops here


PLATFORMS: Tuple[Platform, ...] = (
    Platform("spotify", "Spotify", -14.0, PEAK_LIMITED, "spotify_ogg", "Ogg Vorbis", "🟢 Spotify -14 Ogg"),
    Platform("apple", "Apple Music", -16.0, PEAK_LIMITED, "apple_aac", "AAC 256k", "🍎 Apple -16 AAC"),
    Platform("youtube", "YouTube", -14.0, DOWN_ONLY, "youtube_opus", "Opus", "🟥 YouTube -14 Opus"),
    Platform("amazon", "Amazon Music", -14.0, DOWN_ONLY, "apple_aac", "AAC 256k", "🟠 Amazon -14 AAC"),
    Platform("tidal", "Tidal", -14.0, DOWN_ONLY, None, "lossless", "🌊 Tidal -14 FLAC"),
    Platform("tiktok", "TikTok / Reels", None, NONE, "tiktok_aac", "AAC 128k", "📱 TikTok AAC (as uploaded)"),
)

PLATFORM_BY_KEY: Dict[str, Platform] = {p.key: p for p in PLATFORMS}

RULE_TEXT = {
    PEAK_LIMITED: "turns loud songs down; turns quiet songs up only as far as peaks allow",
    DOWN_ONLY: "only turns songs down, never up",
    NONE: "no published normalization: plays as uploaded",
}


def platform_for_monitor_mode(mode: str) -> Optional[Platform]:
    """The platform a Master monitor-dropdown item stands for, or None for studio modes."""
    m = str(mode or "").lower()
    for p in PLATFORMS:
        if p.monitor_mode.lower() == m:
            return p
    for p in PLATFORMS:  # tolerate older labels such as "📱 TikTok -11 AAC"
        first = p.name.split()[0].lower()
        if first in m:
            return p
    return None


def playback_gain(lufs: float, true_peak_dbtp: float, platform: Platform) -> float:
    """Gain in dB the platform applies to a file with this loudness and peak."""
    if platform.target_lufs is None or platform.rule == NONE:
        return 0.0
    wanted = float(platform.target_lufs) - float(lufs)
    if wanted <= 0.0:
        return wanted
    if platform.rule == DOWN_ONLY:
        return 0.0
    headroom = float(platform.peak_limit_dbtp) - float(true_peak_dbtp)
    return max(0.0, min(wanted, headroom))


def describe(lufs: float, true_peak_dbtp: float, platform: Platform) -> Dict:
    """What happens to one file on one platform, as numbers plus a plain-language verdict."""
    gain = playback_gain(lufs, true_peak_dbtp, platform)
    played = float(lufs) + gain
    if platform.target_lufs is None:
        short = vs_others = 0.0
        verdict = f"Plays as uploaded, at {played:.1f} LUFS."
        status = "info"
    else:
        vs_others = played - float(platform.target_lufs)
        short = -vs_others
        if gain < -0.3:
            verdict = f"Turned down {abs(gain):.1f} dB. The extra loudness is removed."
            status = "down"
        elif short > 0.5:
            if platform.rule == DOWN_ONLY:
                verdict = f"Never turned up: plays {short:.1f} dB quieter than other songs."
            elif gain > 0.3:
                verdict = f"Turned up {gain:.1f} dB, then peaks stop it: {short:.1f} dB quieter than other songs."
            else:
                verdict = f"Peaks leave no room to turn it up: {short:.1f} dB quieter than other songs."
            status = "quiet"
        else:
            verdict = "Plays at the platform level as it is." if abs(gain) <= 0.3 else f"Turned up {gain:.1f} dB to match."
            status = "ok"
    return {
        "platform": platform.key,
        "name": platform.name,
        "target_lufs": platform.target_lufs,
        "gain_db": round(gain, 2),
        "played_lufs": round(played, 2),
        "played_peak_dbtp": round(float(true_peak_dbtp) + gain, 2),
        "vs_other_songs_db": round(vs_others, 2),
        "status": status,
        "verdict": verdict,
    }


def measure_file(path: str | Path) -> Tuple[float, float]:
    """Integrated loudness (LUFS) and true peak (dBTP) of an audio file."""
    from app.audio_mastering_engine import AudioMasteringEngine

    buf, sr = AudioMasteringEngine.load_audio(path)
    return (
        float(AudioMasteringEngine.measure_lufs(buf, sr)),
        float(AudioMasteringEngine.measure_true_peak(buf)),
    )


def summarize(master: List[Dict], original: Optional[List[Dict]] = None) -> List[str]:
    """Short takeaways for the whole table (most useful first)."""
    notes: List[str] = []
    norm = [r for r in master if r["target_lufs"] is not None]
    downs = [r for r in norm if r["status"] == "down" and r["gain_db"] <= -2.0]
    quiet = [r for r in norm if r["status"] == "quiet" and r["vs_other_songs_db"] <= -1.0]
    if downs:
        worst = min(r["gain_db"] for r in downs)
        names = ", ".join(r["name"] for r in downs)
        notes.append(
            f"{names} turn this master down (up to {abs(worst):.1f} dB), so its extra loudness buys nothing there. "
            "A master near −14 LUFS would play just as loud with more punch left in."
        )
    if quiet:
        names = ", ".join(r["name"] for r in quiet)
        notes.append(f"On {names} it plays quieter than other songs. A master near −14 LUFS would fix that.")
    if original:
        by_key = {r["platform"]: r for r in original}
        diffs = [
            (r["name"], r["played_lufs"] - by_key[r["platform"]]["played_lufs"])
            for r in norm if r["platform"] in by_key
        ]
        if diffs and all(abs(d) < 0.5 for _, d in diffs):
            notes.append(
                "After normalization the master and the original play at about the same level everywhere, "
                "so compare them by tone and punch, not loudness."
            )
    if not notes:
        notes.append("This master sits at or near every platform's level: nothing is turned down much or left quiet.")
    return notes


def analyze(master_path: str | Path, original_path: Optional[str | Path] = None) -> Dict:
    """Per-platform playback for the master (and the original, when given)."""
    m_lufs, m_tp = measure_file(master_path)
    out: Dict = {
        "master": {"path": str(master_path), "lufs": round(m_lufs, 2), "true_peak_dbtp": round(m_tp, 2),
                   "platforms": [describe(m_lufs, m_tp, p) for p in PLATFORMS]},
        "original": None,
    }
    if original_path and Path(original_path).is_file() and str(original_path) != str(master_path):
        o_lufs, o_tp = measure_file(original_path)
        out["original"] = {"path": str(original_path), "lufs": round(o_lufs, 2), "true_peak_dbtp": round(o_tp, 2),
                           "platforms": [describe(o_lufs, o_tp, p) for p in PLATFORMS]}
    out["notes"] = summarize(out["master"]["platforms"],
                             out["original"]["platforms"] if out["original"] else None)
    return out


def render_preview(input_path: str | Path, platform: Platform, out_wav_path: str | Path) -> str:
    """Write a WAV that sounds like the file on this platform: its codec plus its playback gain."""
    import soundfile as sf

    from app.audio_mastering_engine import AudioMasteringEngine
    from app.mastering_pro_suite import MasteringProSuite

    src, src_sr = AudioMasteringEngine.load_audio(input_path)
    lufs = float(AudioMasteringEngine.measure_lufs(src, src_sr))
    tp = float(AudioMasteringEngine.measure_true_peak(src))
    gain = playback_gain(lufs, tp, platform)
    if platform.codec_key:
        arr, sr, _ = MasteringProSuite._roundtrip_codec_array(input_path, platform.codec_key, normalize_lufs=None)
    else:
        arr, sr = src, src_sr
    arr = np.asarray(arr, dtype=np.float32) * np.float32(10.0 ** (gain / 20.0))
    arr = np.clip(arr, -1.0, 1.0)  # a player's DAC clips the same way; the gain rules keep this rare
    out_p = Path(out_wav_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_p), arr, int(sr), subtype="PCM_24")
    return str(out_p)
