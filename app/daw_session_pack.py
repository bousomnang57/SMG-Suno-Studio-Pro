"""
SMG Suno Studio Pro — Human Vocal Recording & DAW Session Pack Exporter.
Creates a complete, time-aligned 24-bit WAV studio session bundle so a real human
singer and DAW producer (FL Studio, Ableton Live, Logic Pro, Reaper, Cubase) can
re-record authentic lead/backing vocals and replace instrumental layers cleanly:
- 24-bit Instrumental Backing (No Lead Vocal) + Isolated Guide Vocal Reference
- Optional 4-Stem Pack (Drums, Bass, Other, Vocals)
- Tempo-locked 24-bit Metronome Click Track with 2-Bar Count-In (all stems aligned)
- Printable Singer Lyric Sheet + BPM/Key/Vocal Register + Recording & Authorship Checklist
"""

from __future__ import annotations

import datetime
import json
import math
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from app.audio_mastering_engine import AudioMasteringEngine
from app.release_disclosure import AI_DISCLOSURE_LEVELS, ReleaseDisclosureManager


DAW_TARGETS: List[str] = [
    "FL Studio 2024 / 21",
    "Ableton Live 12 / 11",
    "Logic Pro",
    "Reaper",
    "Cubase / Studio One",
    "Universal (Any DAW • 24-bit WAV)",
]


class DAWSessionPackExporter:
    """Exports time-aligned 24-bit DAW stems, click track, and singer recording sheets."""

    @staticmethod
    def _safe_name(text: str, fallback: str = "Session") -> str:
        clean = "".join(c if (c.isalnum() or c in (" ", "_", "-")) else "_" for c in str(text or ""))
        clean = "_".join(clean.strip().split())
        return clean[:48] or fallback

    @staticmethod
    def _fmt_duration(seconds: float) -> str:
        total = max(0, int(round(float(seconds))))
        return f"{total // 60:02d}:{total % 60:02d}"

    @classmethod
    def analyze_session_metadata(cls, audio_path: str | Path) -> Dict[str, object]:
        """Extracts BPM, Musical Key, Vocal Register/F0, Duration, and Peak/RMS headroom."""
        data, sr = AudioMasteringEngine.load_audio(audio_path)
        if len(data) < 1024:
            raise ValueError("Audio file is too short to analyze.")

        bpm, key = AudioMasteringEngine.estimate_bpm_and_key(data, sr)
        try:
            vox_prof = AudioMasteringEngine.detect_vocal_profile(data, sr)
        except Exception:
            vox_prof = {}

        dur_sec = float(len(data)) / float(max(1, sr))
        peak = float(np.max(np.abs(data))) + 1e-9
        rms = float(np.sqrt(np.mean(data * data))) + 1e-9
        peak_db = round(20.0 * math.log10(peak), 2)
        rms_db = round(20.0 * math.log10(rms), 2)

        return {
            "source_file": str(Path(audio_path).name),
            "sample_rate": int(sr),
            "channels": int(data.shape[1]) if data.ndim == 2 else 1,
            "duration_sec": round(dur_sec, 2),
            "duration_str": cls._fmt_duration(dur_sec),
            "bpm": int(max(50, min(200, int(round(float(bpm or 110)))))),
            "key": str(key or "C Major"),
            "peak_db": peak_db,
            "rms_db": rms_db,
            "vocal_register": str(vox_prof.get("register") or vox_prof.get("voice_type") or "Balanced Mid"),
            "vocal_f0_hz": round(float(vox_prof.get("median_f0_hz") or vox_prof.get("f0_hz") or 0.0), 1),
        }

    @staticmethod
    def generate_click_track_buffer(
        bpm: float,
        song_duration_sec: float,
        sr: int = 44100,
        count_in_bars: int = 2,
        beats_per_bar: int = 4,
    ) -> np.ndarray:
        """Synthesizes a crisp studio woodblock click track (stereo float32) with optional count-in."""
        bpm_val = max(50.0, min(200.0, float(bpm or 110.0)))
        beat_sec = 60.0 / bpm_val
        count_in_sec = max(0, int(count_in_bars)) * int(beats_per_bar) * beat_sec
        total_sec = count_in_sec + max(1.0, float(song_duration_sec))
        total_samples = int(round(total_sec * sr))
        mono = np.zeros(total_samples, dtype=np.float32)

        click_len = max(64, int(round(0.022 * sr)))
        t_c = np.arange(click_len, dtype=np.float32) / float(sr)
        env = np.exp(-t_c * 145.0).astype(np.float32)
        hi_click = (0.52 * np.sin(2.0 * math.pi * 1650.0 * t_c) + 0.18 * np.sin(2.0 * math.pi * 3300.0 * t_c)) * env
        lo_click = (0.38 * np.sin(2.0 * math.pi * 1050.0 * t_c) + 0.12 * np.sin(2.0 * math.pi * 2100.0 * t_c)) * env

        beat_idx = 0
        while True:
            pos_sec = beat_idx * beat_sec
            if pos_sec >= total_sec - 0.025:
                break
            idx0 = int(round(pos_sec * sr))
            idx1 = min(total_samples, idx0 + click_len)
            seg_n = idx1 - idx0
            if seg_n > 0:
                pulse = hi_click[:seg_n] if (beat_idx % beats_per_bar == 0) else lo_click[:seg_n]
                mono[idx0:idx1] += pulse
            beat_idx += 1

        mono = np.clip(mono, -0.95, 0.95)
        return np.column_stack([mono, mono]).astype(np.float32)

    @staticmethod
    def _pad_leading_silence(buf: np.ndarray, pad_samples: int) -> np.ndarray:
        if pad_samples <= 0:
            return buf
        if buf.ndim == 1:
            return np.concatenate([np.zeros(pad_samples, dtype=np.float32), buf.astype(np.float32)])
        pad = np.zeros((pad_samples, buf.shape[1]), dtype=np.float32)
        return np.vstack([pad, buf.astype(np.float32)])

    @classmethod
    def build_singer_guide_text(
        cls,
        title: str,
        artist: str,
        meta: Dict[str, object],
        lyrics: str = "",
        daw_target: str = "FL Studio 2024 / 21",
        count_in_bars: int = 2,
    ) -> Tuple[str, str]:
        """Builds both plain-text Singer Lyric/Cue Sheet and Markdown Recording Checklist."""
        bpm = int(meta.get("bpm", 110))
        key = str(meta.get("key", "C Major"))
        sr = int(meta.get("sample_rate", 44100))
        dur = str(meta.get("duration_str", "03:00"))
        reg = str(meta.get("vocal_register", "Balanced Mid"))
        f0 = float(meta.get("vocal_f0_hz", 0.0))
        today = datetime.date.today().isoformat()
        clean_lyr = str(lyrics or "").strip() or "(Paste or add your song lyrics here before the vocal session.)"

        guide_txt = (
            f"======================================================================\n"
            f"  HUMAN VOCAL RECORDING & DAW SESSION GUIDE SHEET\n"
            f"======================================================================\n"
            f"  Song Title     : {title}\n"
            f"  Artist         : {artist}\n"
            f"  Target DAW     : {daw_target}\n"
            f"  Session Date   : {today}\n"
            f"  Tempo (BPM)    : {bpm} BPM (4/4 Time)\n"
            f"  Estimated Key  : {key}\n"
            f"  Duration       : {dur}\n"
            f"  Audio Format   : {sr} Hz / 24-bit Stereo WAV\n"
            f"  Count-In Bars  : {count_in_bars} bars ({count_in_bars * 4} beats aligned at Bar 1)\n"
            f"  Vocal Register : {reg}" + (f" (~{f0:.0f} Hz avg F0)\n" if f0 > 40 else "\n") +
            f"======================================================================\n\n"
            f"[1] QUICK DAW IMPORT INSTRUCTIONS ({daw_target})\n"
            f"  1. Set DAW Project Tempo to {bpm} BPM and Sample Rate to {sr} Hz.\n"
            f"  2. Drag all exported 24-bit WAV files onto Bar 1, Beat 1 — they are\n"
            f"     time-aligned (including the {count_in_bars}-bar count-in if enabled).\n"
            f"  3. Mute or lower '04_Guide_Vocal_Reference' once the singer learns\n"
            f"     the melody/phrasing, keeping '03_Instrumental_Backing_NoVocal'\n"
            f"     active in closed-back studio headphones.\n\n"
            f"[2] PERFORMANCE LYRICS & SECTION CUES\n"
            f"----------------------------------------------------------------------\n"
            f"{clean_lyr}\n"
            f"----------------------------------------------------------------------\n"
        )

        checklist_md = (
            f"# 🎤 Human Vocal Recording & DAW Session Checklist — {title}\n\n"
            f"- **Artist:** {artist}\n"
            f"- **Target DAW:** {daw_target}\n"
            f"- **Tempo / Key:** `{bpm} BPM` • `{key}` • `{sr} Hz / 24-bit WAV`\n"
            f"- **Count-In Alignment:** `{count_in_bars} bars` before Song Start\n\n"
            f"## 1. Pre-Recording Mic & Headphone Setup\n"
            f"- [ ] Set DAW project tempo to **{bpm} BPM** and sample rate to **{sr} Hz**.\n"
            f"- [ ] Use **closed-back headphones** so backing/click does not bleed into the mic.\n"
            f"- [ ] Place pop filter **15–20 cm** from condenser/dynamic microphone.\n"
            f"- [ ] Set preamp gain so singing averages **-18 dBFS** with loud chorus peaks under **-6 dBFS**.\n"
            f"- [ ] Record **dry (unprocessed)** 24-bit WAV takes (monitor with light reverb send only).\n\n"
            f"## 2. Human Vocal Take Tracker\n"
            f"- [ ] **Lead Vocal — Take 1 (Full Emotion Pass)**\n"
            f"- [ ] **Lead Vocal — Take 2 (Pitch & Timing Tight Pass)**\n"
            f"- [ ] **Lead Vocal — Take 3 (Safety / Chorus Punch-Ins)**\n"
            f"- [ ] **Chorus Double Left (Pan ~35–50% L, tucked -8 to -12 dB)**\n"
            f"- [ ] **Chorus Double Right (Pan ~35–50% R, tucked -8 to -12 dB)**\n"
            f"- [ ] **Chorus Harmonies (3rd / 5th / Octave) & Natural Ad-Libs**\n\n"
            f"## 3. Natural Vocal Mixing Chain (Recommended)\n"
            f"- [ ] Comp best phrases from Takes 1–3; keep natural breaths (clip-gain down 4–6 dB, don't hard-mute).\n"
            f"- [ ] High-pass filter at **75–95 Hz**; gentle subtractive EQ around **250–400 Hz** (boxiness).\n"
            f"- [ ] Gentle De-Esser at **5–8 kHz** + serial compression (2–3 dB opto + 2–3 dB FET).\n"
            f"- [ ] Moderate pitch polish only where needed (preserve natural human vibrato).\n"
            f"- [ ] Short room ambience + subtle plate/hall reverb send to glue vocal to backing.\n\n"
            f"## 4. Optional Instrument Overdubs & Authorship Archive\n"
            f"- [ ] Replace exposed bass/drums/guitar/piano parts using `Stems_4Track/` + real instruments or DAW VSTs.\n"
            f"- [ ] Archive raw dry vocal WAV takes, DAW project file, MIDI files, and lyric sheets as proof of human production.\n"
        )
        return guide_txt, checklist_md

    @classmethod
    def export_daw_session_pack(
        cls,
        audio_path: str | Path,
        out_dir: str | Path,
        title: str = "",
        artist: str = "SMG Studio",
        lyrics: str = "",
        daw_target: str = "FL Studio 2024 / 21",
        vocal_suppress_pct: float = 92.0,
        include_4stems: bool = True,
        include_click_track: bool = True,
        count_in_bars: int = 2,
        bpm_override: Optional[int] = None,
        key_override: str = "",
        ai_disclosure: str = "Human Vocal + AI Instrumental (Hybrid)",
        human_contributions: Optional[List[Dict[str, str]]] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> Dict[str, object]:
        """Exports a complete, time-aligned 24-bit DAW & Human Vocal Recording Session folder."""
        src = Path(audio_path)
        if not src.exists():
            raise FileNotFoundError(f"Source audio not found: {src}")

        def _prog(p: int, msg: str):
            if callable(progress_callback):
                progress_callback(p, msg)

        _prog(8, "🎧 Loading audio & analyzing BPM, Key & Vocal Register...")
        data, sr = AudioMasteringEngine.load_audio(src)
        meta = cls.analyze_session_metadata(src)
        if bpm_override and 50 <= int(bpm_override) <= 200:
            meta["bpm"] = int(bpm_override)
        if str(key_override or "").strip():
            meta["key"] = str(key_override).strip()

        clean_title = str(title or src.stem).strip() or "Untitled_Session"
        clean_artist = str(artist or "SMG Studio").strip() or "SMG Studio"
        session_dir = Path(out_dir) / f"{cls._safe_name(clean_title, 'Track')}_DAW_Vocal_Session"
        session_dir.mkdir(parents=True, exist_ok=True)

        bpm = int(meta["bpm"])
        bars = max(0, int(count_in_bars)) if include_click_track else 0
        pad_sec = bars * 4.0 * (60.0 / float(bpm))
        pad_samples = int(round(pad_sec * sr))

        _prog(24, "🎚️ Separating clean Instrumental Backing, Guide Vocal & 4-Stems...")
        stems_buf = AudioMasteringEngine.extract_vocal_and_backing_buffers(data, sr)
        vocals = stems_buf["vocals"]
        drums = stems_buf["drums"]
        bass = stems_buf["bass"]
        other = stems_buf["other"]
        sup = max(0.0, min(1.0, float(vocal_suppress_pct) / 100.0))
        backing = np.clip(bass + drums + other + vocals * (1.0 - sup), -1.0, 1.0).astype(np.float32)

        files: Dict[str, str] = {}

        if include_click_track:
            _prog(45, f"🥁 Rendering {bpm} BPM Click Track ({bars}-bar count-in)...")
            click_buf = cls.generate_click_track_buffer(
                bpm=bpm, song_duration_sec=float(meta["duration_sec"]), sr=sr, count_in_bars=bars
            )
            p_click = session_dir / f"01_Click_Track_{bpm}BPM_24bit.wav"
            AudioMasteringEngine.export_master_wav(click_buf, sr, p_click, bit_depth="24-bit")
            files["click_track"] = str(p_click)

        _prog(58, "💾 Writing 24-bit Reference Mix, Instrumental Backing & Guide Vocal...")
        p_ref = session_dir / "02_Reference_Full_Mix_24bit.wav"
        p_bak = session_dir / "03_Instrumental_Backing_NoVocal_24bit.wav"
        p_vox = session_dir / "04_Guide_Vocal_Reference_24bit.wav"
        AudioMasteringEngine.export_master_wav(cls._pad_leading_silence(data, pad_samples), sr, p_ref, bit_depth="24-bit")
        AudioMasteringEngine.export_master_wav(cls._pad_leading_silence(backing, pad_samples), sr, p_bak, bit_depth="24-bit")
        AudioMasteringEngine.export_master_wav(cls._pad_leading_silence(vocals, pad_samples), sr, p_vox, bit_depth="24-bit")
        files["reference_mix"] = str(p_ref)
        files["instrumental_backing"] = str(p_bak)
        files["guide_vocal"] = str(p_vox)

        stem_files: Dict[str, str] = {}
        if include_4stems:
            _prog(74, "🎛️ Writing aligned 4-Stem DAW Pack (Drums, Bass, Other, Vocals)...")
            s4_dir = session_dir / "Stems_4Track"
            s4_dir.mkdir(parents=True, exist_ok=True)
            for s_key, fname, s_buf in (
                ("drums", "01_Drums_24bit.wav", drums),
                ("bass", "02_Bass_24bit.wav", bass),
                ("other", "03_Other_Instruments_24bit.wav", other),
                ("vocals", "04_Guide_Vocals_24bit.wav", vocals),
            ):
                sp = s4_dir / fname
                AudioMasteringEngine.export_master_wav(cls._pad_leading_silence(s_buf, pad_samples), sr, sp, bit_depth="24-bit")
                stem_files[s_key] = str(sp)

        _prog(90, "📝 Writing Singer Lyric Guide Sheet & DAW Recording Checklist...")
        guide_txt, checklist_md = cls.build_singer_guide_text(
            title=clean_title,
            artist=clean_artist,
            meta=meta,
            lyrics=lyrics,
            daw_target=daw_target,
            count_in_bars=bars,
        )
        p_guide = session_dir / "00_Singer_DAW_Guide_Sheet.txt"
        p_check = session_dir / "00_Recording_Checklist.md"
        p_guide.write_text(guide_txt, encoding="utf-8")
        p_check.write_text(checklist_md, encoding="utf-8")
        files["guide_sheet"] = str(p_guide)
        files["checklist_md"] = str(p_check)

        contribs = list(human_contributions or [])
        if not contribs and str(lyrics or "").strip():
            contribs.append(
                ReleaseDisclosureManager.create_contribution_entry(
                    role="Original Lyrics Authored",
                    contributor=clean_artist,
                    notes=f"Lyrics attached to {daw_target} human vocal recording session ({bpm} BPM, {meta['key']}).",
                )
            )
        authorship_log = {
            "ai_disclosure": str(ai_disclosure or AI_DISCLOSURE_LEVELS[1]),
            "source_audio_sha256": ReleaseDisclosureManager.file_sha256(src),
            "lyrics_sha256": ReleaseDisclosureManager.text_sha256(lyrics),
            "recorded_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "human_contributions": contribs,
        }
        manifest = {
            "title": clean_title,
            "artist": clean_artist,
            "daw_target": daw_target,
            "metadata": meta,
            "count_in_bars": bars,
            "count_in_offset_sec": round(pad_sec, 4),
            "files": files,
            "stems_4track": stem_files,
            "human_authorship_log": authorship_log,
            "exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        p_man = session_dir / "session_manifest.json"
        p_man.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        files["manifest_json"] = str(p_man)

        total_files = len(files) + len(stem_files)
        _prog(100, f"✅ Exported DAW & Human Vocal Session Pack ({total_files} files)!")
        return {
            "session_dir": str(session_dir),
            "metadata": meta,
            "files": files,
            "stems_4track": stem_files,
            "human_authorship_log": authorship_log,
            "total_files": total_files,
        }
