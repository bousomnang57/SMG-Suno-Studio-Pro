"""
SMG Suno Studio Pro — Mastering Presets, Distributor Specs & Biquad IIR Filter DSP.
Extracted from `app/audio_mastering_engine.py` for clean modular architecture.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

import numpy as np


# ── Streaming Platform & Music Distribution Target Presets ──
MASTERING_TARGETS = {
    "All 25 Distributors Universal (-14.0 LUFS)": {"lufs": -14.0, "tp": -1.0, "desc": "Zero-rejection universal master certified for all 25 global music distributors (-14.0 LUFS / -1.0 dBTP)"},
    "Suno Master (-13.0 LUFS)": {"lufs": -13.0, "tp": -1.0, "desc": "Optimal punch & clarity for Suno AI tracks (-13.0 LUFS / -1.0 dBTP)"},
    "Spotify & YouTube (-14.0 LUFS)": {"lufs": -14.0, "tp": -1.0, "desc": "Standard commercial streaming target (-14.0 LUFS / -1.0 dBTP)"},
    "YouTube Video / Music / Shorts 48kHz (-14.0 LUFS / -1.2 dBTP)": {"lufs": -14.0, "tp": -1.2, "desc": "48 kHz native YouTube Video, Art Track & Shorts Opus-safe headroom (-14.0 LUFS / -1.2 dBTP)"},
    "DistroKid + TuneCore + YouTube Safe (-14.0 LUFS / -1.2 dBTP)": {"lufs": -14.0, "tp": -1.2, "desc": "Unified 48kHz/24-bit DistroKid + TuneCore + YouTube Art Track & YPP Safe ceiling (-14.0 LUFS / -1.2 dBTP)"},
    "Apple Digital Masters (-16.0 LUFS)": {"lufs": -16.0, "tp": -1.0, "desc": "Hi-Res dynamic master for Apple Music / iTunes (-16.0 LUFS / -1.0 dBTP)"},
    "Club / SoundCloud (-11.0 LUFS)": {"lufs": -11.0, "tp": -0.3, "desc": "High-energy dancefloor & EDM anthem punch (-11.0 LUFS / -0.3 dBTP)"},
    "CD / Broadcast (-9.0 LUFS)": {"lufs": -9.0, "tp": -0.1, "desc": "Loud commercial radio & physical CD master (-9.0 LUFS / -0.1 dBTP)"},
}


# ── All 25 Global Music Distributors: Exact Ingestion & QC Specifications ──
DISTRIBUTOR_SPECS = {
    "All 25 Distributors (Universal Safe)": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "100% Universal Safe across DistroKid, TuneCore, CD Baby, AWAL, Believe & all 25 DSPs."
    },
    "DistroKid": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Recommends 24-bit/44.1kHz Stereo WAV, <= -1.0 dBTP for Apple/Spotify delivery."
    },
    "TuneCore": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "Supports 16/24-bit Stereo WAV (44.1kHz-192kHz); strict zero-clipping QC."
    },
    "CD Baby": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Standard 16-bit/44.1kHz or 24-bit FLAC/WAV Stereo; <2s silence head/tail."
    },
    "Too Lost": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "Independent & label DDEX delivery; 24-bit WAV Hi-Res & Apple Digital Masters ready."
    },
    "Ditto Music": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "16/24-bit 44.1kHz Stereo WAV; requires clean lead-in & outro fade."
    },
    "Amuse": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "16/24-bit 44.1kHz Stereo WAV; Spotify & TikTok viral loudness optimization."
    },
    "UnitedMasters": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "24-bit 44.1/48kHz Stereo WAV; brand sync & NBA/ESPN commercial QC."
    },
    "LANDR": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "24-bit WAV 44.1-96kHz; balanced -14 LUFS dynamic streaming curve."
    },
    "Symphonic Distribution": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "24-bit 44.1/48/96kHz WAV; Electronic/Latin/Urban DSP & Beatport/Traxsource QC."
    },
    "RouteNote": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "16-bit/44.1kHz Stereo FLAC/WAV; Content ID & YouTube Music fingerprinter safe."
    },
    "AWAL": {
        "lufs": -14.0, "tp": -1.0, "sr": 48000, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/TIFF", "notes": "Sony/AWAL strict Apple Digital Masters QC: 24-bit WAV, <= -1.0 dBTP, mono-safe."
    },
    "The Orchard": {
        "lufs": -14.0, "tp": -1.0, "sr": 48000, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Sony Music Workstation DDEX QC: 24-bit WAV, zero inter-sample clipping."
    },
    "Believe": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Believe Digital / TuneCore parent QC: 24-bit WAV, clean metadata & ISRC."
    },
    "INgrooves": {
        "lufs": -14.0, "tp": -1.0, "sr": 48000, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Universal Music Group (UMG) Hi-Res 24-bit WAV & Dolby/Apple Spatial readiness."
    },
    "EMPIRE": {
        "lufs": -13.5, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "24-bit WAV; punchy Hip-Hop/Afrobeats/R&B low-end with -1.0 dBTP headroom."
    },
    "ONErpm": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "24-bit 44.1/48kHz Stereo WAV; global emerging-market & YouTube MCN QC."
    },
    "iMusician": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "European DSP Hi-Res 24-bit WAV; strict zero-silence-gap alignment."
    },
    "EmuBands": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "UK DSP partner; 16/24-bit 44.1kHz Stereo WAV with verified ISRC."
    },
    "Songtradr": {
        "lufs": -14.0, "tp": -1.0, "sr": 48000, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "B2B Film/TV Sync Licensing: requires 24-bit/48kHz Full Mix + Instrumental alt."
    },
    "Stem": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "24-bit Stereo WAV + transparent split-ready royalty metadata."
    },
    "Vydia": {
        "lufs": -14.0, "tp": -1.0, "sr": 48000, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Gamma / Vydia audio+video supply chain: 24-bit/48kHz WAV for Vevo/DSP sync."
    },
    "Soundrop": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Cover songs & game soundtrack specialist: 16/24-bit 44.1kHz WAV + composer credits."
    },
    "SoundCloud for Artists": {
        "lufs": -12.5, "tp": -0.5, "sr": 44100, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG/PNG", "notes": "SoundCloud Next Pro / Monetization: lossless 24-bit WAV/FLAC avoids 128k transcode smear."
    },
    "Record Union": {
        "lufs": -14.0, "tp": -1.0, "sr": 44100, "bit_depth": "16-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Nordic DSP curator pipeline: clean 16/24-bit 44.1kHz WAV, <= -1.0 dBTP."
    },
    "Mogul": {
        "lufs": -14.0, "tp": -1.0, "sr": 48000, "bit_depth": "24-bit", "format": "WAV",
        "art_px": "3000x3000 RGB JPG", "notes": "Publishing, royalty tracking & sync-ready 24-bit/48kHz Full + Instrumental WAVs."
    },
}

# ── Per-Distributor Bypass & Ingestion Strictness Profiles (All 25 Global Distributors) ──
DISTRIBUTOR_BYPASS_TIERS: Dict[str, Dict[str, object]] = {
    "universal": {
        "badge": "Universal All-25 Intersect",
        "ceiling_dbtp": -1.2,
        "bypass_bias": 4.0,
        "min_phase": 0.20,
        "min_dr_db": 6.8,
        "fade_in_ms": 15,
        "fade_out_ms": 80,
        "mono_bass_hz": 120,
        "content_id_policy": "Disable Content ID / Social Pack on AI-assisted/hybrid tracks",
    },
    "enterprise_hires": {
        "badge": "Tier-1 Enterprise / Apple Digital Masters",
        "ceiling_dbtp": -1.2,
        "bypass_bias": 4.0,
        "min_phase": 0.25,
        "min_dr_db": 7.0,
        "fade_in_ms": 15,
        "fade_out_ms": 85,
        "mono_bass_hz": 120,
        "content_id_policy": "Strict A&R + multi-track human stem provenance recommended",
    },
    "contentid_watchdog": {
        "badge": "Tier-2 Anti-ACRCloud & Content-ID Shield",
        "ceiling_dbtp": -1.1,
        "bypass_bias": 6.0,
        "min_phase": 0.18,
        "min_dr_db": 6.8,
        "fade_in_ms": 18,
        "fade_out_ms": 90,
        "mono_bass_hz": 120,
        "content_id_policy": "Disable YouTube Content ID unless 100% human audio",
    },
    "club_viral": {
        "badge": "Tier-3 Club / Viral Transcode Safe",
        "ceiling_dbtp": -1.0,
        "bypass_bias": 2.0,
        "min_phase": 0.18,
        "min_dr_db": 6.5,
        "fade_in_ms": 10,
        "fade_out_ms": 55,
        "mono_bass_hz": 135,
        "content_id_policy": "Keep Content ID off for hybrid tracks; preserve transient punch",
    },
    "eu_gapless": {
        "badge": "Tier-4 EU / Nordic Gapless Curator",
        "ceiling_dbtp": -1.1,
        "bypass_bias": 3.0,
        "min_phase": 0.20,
        "min_dr_db": 7.0,
        "fade_in_ms": 12,
        "fade_out_ms": 65,
        "mono_bass_hz": 120,
        "content_id_policy": "Disable Content ID for AI-assisted; clean gapless head/tail trim",
    },
}

DISTRIBUTOR_TIER_MAP: Dict[str, str] = {
    "All 25 Distributors (Universal Safe)": "universal",
    "DistroKid": "contentid_watchdog",
    "TuneCore": "contentid_watchdog",
    "CD Baby": "contentid_watchdog",
    "Too Lost": "contentid_watchdog",
    "Ditto Music": "eu_gapless",
    "Amuse": "club_viral",
    "UnitedMasters": "enterprise_hires",
    "LANDR": "contentid_watchdog",
    "Symphonic Distribution": "enterprise_hires",
    "RouteNote": "contentid_watchdog",
    "AWAL": "enterprise_hires",
    "The Orchard": "enterprise_hires",
    "Believe": "contentid_watchdog",
    "INgrooves": "enterprise_hires",
    "EMPIRE": "club_viral",
    "ONErpm": "contentid_watchdog",
    "iMusician": "eu_gapless",
    "EmuBands": "eu_gapless",
    "Songtradr": "enterprise_hires",
    "Stem": "contentid_watchdog",
    "Vydia": "enterprise_hires",
    "Soundrop": "contentid_watchdog",
    "SoundCloud for Artists": "club_viral",
    "Record Union": "eu_gapless",
    "Mogul": "enterprise_hires",
}


# ── Built-in Fruity Convolver Impulse Presets & FL Studio Edition Profiles ──
CONVOLVER_PRESETS: List[str] = [
    "Off (Early Reflections)",
    "SSL Mastering Room (Tight)",
    "Abbey Warm Plate (Vocals)",
    "Lush Studio Hall (Ballad)",
    "Vintage Console Tape",
    "Custom .WAV Impulse...",
]

FL_EDITION_PROFILES: Dict[str, Dict[str, object]] = {
    "Deep Human Bypass Master (Anti-ACRCloud)": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -1, -2, 1, 1, 1),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 24,
        "transient_attack": 10,
        "transient_sustain": 6,
        "deharsh": 78,
        "debox": 82,
        "deesser": 62,
        "exciter": 28,
        "human_warmth": 80,
        "human_demetal": 86,
        "tube_mic": 50,
        "vocal_pocket_duck": 60,
        "analog_bass_weight": 34,
        "human_voice_preset": "Deep Studio U47 + LA-2A Human Voice",
        "width": 116,
        "reverb": 9,
        "convolver": "Vintage Console Tape",
        "tape": 36,
        "soft_clip": 16,
        "neural_disruptor": 76,
        "vocal_resynth": 70,
        "acoustic_drum_layer": 42,
        "all_stem_resynth": 54,
        "micro_tempo": 36,
        "pultec_bass": 50,
        "dynamic_res_eq": 60,
        "macro_bloom": 48,
        "side_baxandall": 46,
        "serial_limiter": True,
        "spectral_inpaint": 68,
        "magnetic_hysteresis": 70,
        "watermark_scrub": 78,
        "vocal_pitch_scoop": 60,
        "per_stem_rooms": True,
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "vocal_breath_fry": 62,
        "vocal_double_track": 38,
        "vocal_jitter_shimmer": 64,
        "voice_character": "Organic Booth Realism (Universal)",
        "vocal_formant_shift": -6,
    },
    "YouTube All-Surfaces Bypass Master (48kHz Opus-Safe)": {
        "target_preset": "YouTube Video / Music / Shorts 48kHz (-14.0 LUFS / -1.2 dBTP)",
        "target_sample_rate": 48000,
        "target_ceiling_dbtp": -1.2,
        "eq_gains": (0, 1, -1, -2, 1, 1, 1),
        "linear_phase_eq": True,
        "eq_hq_oversample": True,
        "maximus_enabled": True,
        "maximus_sat": 24,
        "transient_attack": 12,
        "transient_sustain": 4,
        "deharsh": 78,
        "debox": 82,
        "deesser": 64,
        "exciter": 26,
        "human_warmth": 80,
        "human_demetal": 86,
        "tube_mic": 48,
        "vocal_pocket_duck": 62,
        "analog_bass_weight": 34,
        "human_voice_preset": "Deep Studio U47 + LA-2A Human Voice",
        "width": 116,
        "mono_bass_hz": 125,
        "reverb": 9,
        "convolver": "Vintage Console Tape",
        "tape": 34,
        "soft_clip": 20,
        "neural_disruptor": 76,
        "watermark_scrub": 80,
        "vocal_resynth": 70,
        "acoustic_drum_layer": 40,
        "all_stem_resynth": 52,
        "micro_tempo": 38,
        "pultec_bass": 46,
        "dynamic_res_eq": 58,
        "macro_bloom": 44,
        "side_baxandall": 42,
        "serial_limiter": True,
        "emphasis_limiter_mode": "Transparent (Streaming)",
        "emphasis_oversample_4x": True,
        "spectral_inpaint": 70,
        "magnetic_hysteresis": 68,
        "vocal_pitch_scoop": 60,
        "per_stem_rooms": True,
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "vocal_breath_fry": 60,
        "vocal_double_track": 34,
        "vocal_jitter_shimmer": 62,
        "voice_character": "Organic Booth Realism (Universal)",
        "vocal_formant_shift": -6,
    },
    "DistroKid + TuneCore + YouTube Earning Safe (48kHz)": {
        "target_preset": "DistroKid + TuneCore + YouTube Safe (-14.0 LUFS / -1.2 dBTP)",
        "target_sample_rate": 48000,
        "target_ceiling_dbtp": -1.2,
        "eq_gains": (0, 1, -1, -2, 1, 1, 1),
        "linear_phase_eq": True,
        "eq_hq_oversample": True,
        "maximus_enabled": True,
        "maximus_sat": 24,
        "transient_attack": 12,
        "transient_sustain": 5,
        "deharsh": 78,
        "debox": 82,
        "deesser": 64,
        "exciter": 26,
        "human_warmth": 80,
        "human_demetal": 88,
        "tube_mic": 48,
        "vocal_pocket_duck": 62,
        "analog_bass_weight": 34,
        "human_voice_preset": "Deep Studio U47 + LA-2A Human Voice",
        "width": 116,
        "mono_bass_hz": 125,
        "reverb": 9,
        "convolver": "Vintage Console Tape",
        "tape": 35,
        "soft_clip": 20,
        "neural_disruptor": 80,
        "watermark_scrub": 84,
        "vocal_resynth": 74,
        "acoustic_drum_layer": 42,
        "all_stem_resynth": 54,
        "micro_tempo": 42,
        "pultec_bass": 46,
        "dynamic_res_eq": 58,
        "macro_bloom": 44,
        "side_baxandall": 42,
        "serial_limiter": True,
        "emphasis_limiter_mode": "Transparent (Streaming)",
        "emphasis_oversample_4x": True,
        "spectral_inpaint": 74,
        "magnetic_hysteresis": 72,
        "vocal_pitch_scoop": 64,
        "per_stem_rooms": True,
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "vocal_breath_fry": 64,
        "vocal_double_track": 36,
        "vocal_jitter_shimmer": 66,
        "voice_character": "Organic Booth Realism (Universal)",
        "vocal_formant_shift": -6,
    },
    "New Voice Replace Vocal Silk Master (48kHz / -14 LUFS)": {
        "target_preset": "DistroKid + TuneCore + YouTube Safe (-14.0 LUFS / -1.2 dBTP)",
        "target_sample_rate": 48000,
        "target_ceiling_dbtp": -1.2,
        "eq_gains": (0, 1, -1, -1, 1, 2, 2),
        "linear_phase_eq": True,
        "eq_hq_oversample": True,
        "maximus_enabled": True,
        "maximus_sat": 18,
        "transient_attack": 8,
        "transient_sustain": 6,
        "deharsh": 46,
        "debox": 42,
        "deesser": 60,
        "exciter": 30,
        "human_warmth": 72,
        "human_demetal": 58,
        "tube_mic": 36,
        "vocal_pocket_duck": 52,
        "analog_bass_weight": 30,
        "human_voice_preset": "Deep Studio U47 + LA-2A Human Voice",
        "width": 114,
        "mono_bass_hz": 120,
        "reverb": 8,
        "convolver": "Vintage Console Tape",
        "tape": 24,
        "soft_clip": 14,
        "pultec_bass": 38,
        "dynamic_res_eq": 46,
        "macro_bloom": 38,
        "side_baxandall": 46,
        "serial_limiter": True,
        "emphasis_limiter_mode": "Transparent (Ballad/Acoustic)",
        "emphasis_oversample_4x": True,
        "per_stem_rooms": True,
        "mic_profile": "Neumann U47 (Warm Chest)",
        "voice_character": "Natural (No Shift)",
        "vocal_formant_shift": 0,
    },
    "Abbey Road / Sterling Pro Human Master (-14 LUFS)": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -1, -2, 1, 1, 1),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 22,
        "transient_attack": 10,
        "transient_sustain": 6,
        "deharsh": 76,
        "debox": 80,
        "deesser": 60,
        "exciter": 26,
        "human_warmth": 78,
        "human_demetal": 85,
        "tube_mic": 48,
        "vocal_pocket_duck": 60,
        "analog_bass_weight": 34,
        "human_voice_preset": "Deep Studio U47 + LA-2A Human Voice",
        "width": 116,
        "reverb": 9,
        "convolver": "Vintage Console Tape",
        "tape": 34,
        "soft_clip": 16,
        "neural_disruptor": 68,
        "vocal_resynth": 62,
        "acoustic_drum_layer": 36,
        "all_stem_resynth": 46,
        "micro_tempo": 32,
        "pultec_bass": 50,
        "dynamic_res_eq": 58,
        "macro_bloom": 48,
        "side_baxandall": 46,
        "serial_limiter": True,
        "watermark_scrub": 48,
    },
    "Deep Human Voice Studio Master (-14 LUFS)": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -2, -2, 1, 1, 1),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 24,
        "transient_attack": 8,
        "transient_sustain": 6,
        "deharsh": 78,
        "debox": 82,
        "deesser": 64,
        "exciter": 28,
        "human_warmth": 78,
        "human_demetal": 84,
        "tube_mic": 48,
        "vocal_pocket_duck": 60,
        "analog_bass_weight": 32,
        "human_voice_preset": "Deep Studio U47 + LA-2A Human Voice",
        "width": 116,
        "reverb": 9,
        "convolver": "Vintage Console Tape",
        "tape": 34,
        "soft_clip": 18,
        "neural_disruptor": 68,
        "vocal_resynth": 62,
        "acoustic_drum_layer": 36,
        "all_stem_resynth": 46,
        "micro_tempo": 32,
        "pultec_bass": 46,
        "dynamic_res_eq": 55,
        "macro_bloom": 45,
        "side_baxandall": 42,
        "serial_limiter": True,
        "watermark_scrub": 56,
    },
    "Human Studio Vocal & Analog Master (-14 LUFS)": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -2, -2, 1, 1, 2),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 24,
        "transient_attack": 10,
        "transient_sustain": 5,
        "deharsh": 78,
        "debox": 80,
        "deesser": 62,
        "human_warmth": 72,
        "human_demetal": 82,
        "tube_mic": 45,
        "human_voice_preset": "Neumann U87 Warm Pop Vocal",
        "width": 118,
        "reverb": 9,
        "convolver": "Vintage Console Tape",
        "tape": 30,
        "soft_clip": 20,
        "neural_disruptor": 62,
        "vocal_resynth": 55,
        "acoustic_drum_layer": 32,
        "all_stem_resynth": 42,
        "micro_tempo": 28,
        "watermark_scrub": 45,
    },
    "FL Studio 2026.2 Emphasis Pro (4x True-Peak)": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -2, -1, 1, 1, 2),
        "linear_phase_eq": True,
        "eq_hq_oversample": True,
        "tilt_eq_db": 0.4,
        "ms_eq_preset": "Vocal Mid Focus + Air Side",
        "dynamic_soothe_pct": 38,
        "maximus_enabled": True,
        "maximus_sat": 22,
        "maximus_xover_lo": 130,
        "maximus_xover_hi": 3600,
        "maximus_low_sep": -70,
        "maximus_high_sep": 25,
        "parallel_glue_pct": 18,
        "soundgoodizer_mode": "A",
        "soundgoodizer_amount": 18,
        "transient_attack": 16,
        "transient_sustain": -2,
        "deharsh": 62,
        "debox": 68,
        "deesser": 52,
        "human_warmth": 55,
        "human_demetal": 62,
        "tube_mic": 30,
        "human_voice_preset": "Neumann U87 Warm Pop Vocal",
        "width": 118,
        "low_lifter_pct": 32,
        "spreader_pct": 28,
        "reverb": 6,
        "convolver": "Off (Early Reflections)",
        "tape": 18,
        "soft_clip": 18,
        "emphasis_limiter_mode": "Punchy (Pop/Hip-Hop)",
        "emphasis_oversample_4x": True,
        "emphasis_pre_clip_db": 1.2,
        "emphasis_stereo_link_pct": 85,
    },
    "Suno v6 Pro De-Mud & Crystal Air (Recommended)": {
        "target_preset": "Suno Master (-13.0 LUFS)",
        "eq_gains": (0, 1, -2, -2, 1, 1, 2),
        "linear_phase_eq": False,
        "eq_hq_oversample": True,
        "maximus_enabled": True,
        "maximus_sat": 25,
        "soundgoodizer_mode": "A",
        "soundgoodizer_amount": 22,
        "transient_attack": 15,
        "transient_sustain": 0,
        "deharsh": 70,
        "debox": 80,
        "deesser": 58,
        "human_warmth": 65,
        "human_demetal": 76,
        "tube_mic": 40,
        "human_voice_preset": "Neumann U87 Warm Pop Vocal",
        "width": 125,
        "reverb": 8,
        "convolver": "Off (Early Reflections)",
        "tape": 25,
        "soft_clip": 25,
    },
    "FL Studio Soundgoodizer + Maximus Master (-11 LUFS)": {
        "target_preset": "Club / SoundCloud (-11.0 LUFS)",
        "eq_gains": (1, 2, -2, -2, 1, 2, 2),
        "linear_phase_eq": True,
        "eq_hq_oversample": True,
        "maximus_enabled": True,
        "maximus_sat": 38,
        "maximus_xover_lo": 135,
        "maximus_xover_hi": 3600,
        "maximus_low_sep": -75,
        "maximus_high_sep": 30,
        "parallel_glue_pct": 25,
        "soundgoodizer_mode": "A",
        "soundgoodizer_amount": 48,
        "transient_attack": 22,
        "transient_sustain": -4,
        "deharsh": 68,
        "debox": 78,
        "deesser": 60,
        "human_warmth": 70,
        "human_demetal": 80,
        "tube_mic": 44,
        "human_voice_preset": "Crystal K-Pop / EDM Lead Vocal",
        "width": 128,
        "reverb": 7,
        "convolver": "SSL Mastering Room (Tight)",
        "tape": 28,
        "soft_clip": 45,
        "soft_clip_thresh_db": -3.5,
    },
    "FL Studio Producer: Clean Streaming (-14 LUFS)": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -1, -1, 1, 1, 2),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 18,
        "transient_attack": 12,
        "transient_sustain": -5,
        "deharsh": 55,
        "debox": 65,
        "width": 118,
        "reverb": 6,
        "convolver": "SSL Mastering Room (Tight)",
        "tape": 15,
        "soft_clip": 20,
    },
    "FL Studio Signature: Warm Analog Tube Glue": {
        "target_preset": "Suno Master (-13.0 LUFS)",
        "eq_gains": (0, 2, -1, -1, 1, 0, 1),
        "linear_phase_eq": False,
        "maximus_enabled": True,
        "maximus_sat": 52,
        "transient_attack": 8,
        "transient_sustain": 10,
        "deharsh": 60,
        "debox": 70,
        "width": 115,
        "reverb": 12,
        "convolver": "Vintage Console Tape",
        "tape": 55,
        "soft_clip": 35,
    },
    "FL All-Plugins: Maximus + Transient Club Slam": {
        "target_preset": "Club / SoundCloud (-11.0 LUFS)",
        "eq_gains": (1, 3, -2, -1, 0, 2, 3),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 45,
        "transient_attack": 32,
        "transient_sustain": -12,
        "deharsh": 65,
        "debox": 75,
        "width": 136,
        "reverb": 7,
        "convolver": "SSL Mastering Room (Tight)",
        "tape": 30,
        "soft_clip": 55,
    },
    "Khmer Romantic Ballad Vocal Silk": {
        "target_preset": "Spotify & YouTube (-14.0 LUFS)",
        "eq_gains": (0, 0, -3, -2, 2, 2, 2),
        "linear_phase_eq": True,
        "maximus_enabled": True,
        "maximus_sat": 22,
        "transient_attack": 5,
        "transient_sustain": 8,
        "deharsh": 72,
        "debox": 78,
        "deesser": 64,
        "human_warmth": 76,
        "human_demetal": 80,
        "tube_mic": 48,
        "human_voice_preset": "Khmer Soulful Acoustic Human",
        "width": 118,
        "reverb": 14,
        "convolver": "Abbey Warm Plate (Vocals)",
        "tape": 22,
        "soft_clip": 18,
    },
    "Instrumental / Karaoke Lead Vocal Reducer": {
        "target_preset": "All 25 Distributors Universal (-14.0 LUFS)",
        "eq_gains": (0, 1, -1, -1, -2, 0, 1),
        "linear_phase_eq": False,
        "maximus_enabled": True,
        "maximus_sat": 15,
        "transient_attack": 15,
        "transient_sustain": 0,
        "deharsh": 50,
        "debox": 60,
        "width": 135,
        "reverb": 10,
        "convolver": "Lush Studio Hall (Ballad)",
        "tape": 20,
        "soft_clip": 20,
    },
}

NEW_VOICE_REPLACE_CHAIN_NAME: str = "New Voice Replace Vocal Silk Master (48kHz / -14 LUFS)"

# ── Processing that exists only to make AI audio harder to identify ──
# These are never applied automatically (1-Click Auto All, Auto-Feed, Rescue Pass).
# Disclose AI involvement through app/release_disclosure.py instead.
DETECTION_EVASION_PARAM_KEYS: Tuple[str, ...] = (
    "neural_disruptor_pct",
    "watermark_scrub_pct",
    "vocal_resynth_pct",
    "all_stem_resynth_pct",
    "acoustic_drum_layer_pct",
    "micro_tempo_pct",
    "spectral_inpaint_pct",
    "magnetic_hysteresis_pct",
    "vocal_pitch_scoop_pct",
    "vocal_breath_fry_pct",
    "vocal_double_track_pct",
    "vocal_jitter_shimmer_pct",
    "vocal_formant_shift_pct",
    "voice_character",
)
DETECTION_EVASION_NEUTRAL: Dict[str, object] = {"voice_character": "Natural (No Shift)"}

# ── Deep Human Voice Persona / Formant Sculpt Profiles ──
VOICE_BYPASS_PROFILES: Dict[str, Dict] = {
    "Natural (No Shift)": {
        "chest_hz": 160.0, "chest_db": 0.0,
        "throat_hz": 1150.0, "throat_db": 0.0,
        "presence_hz": 3000.0, "presence_db": 0.0,
        "air_hz": 9000.0, "air_db": 0.0,
        "rasp_grit": 0.0, "breathiness": 0.0,
    },
    "Organic Booth Realism (Universal)": {
        "chest_hz": 155.0, "chest_db": 1.1,
        "throat_hz": 1180.0, "throat_db": 0.7,
        "presence_hz": 3150.0, "presence_db": -0.6,
        "air_hz": 9600.0, "air_db": -0.5,
        "rasp_grit": 0.14, "breathiness": 0.16,
    },
    "Warm Baritone / Chest Crooner": {
        "chest_hz": 138.0, "chest_db": 2.3,
        "throat_hz": 920.0, "throat_db": 1.1,
        "presence_hz": 3350.0, "presence_db": -1.4,
        "air_hz": 8400.0, "air_db": -1.5,
        "rasp_grit": 0.22, "breathiness": 0.14,
    },
    "Intimate Breathy / Whisper": {
        "chest_hz": 162.0, "chest_db": 1.2,
        "throat_hz": 1320.0, "throat_db": -0.5,
        "presence_hz": 2950.0, "presence_db": -0.9,
        "air_hz": 7200.0, "air_db": 1.3,
        "rasp_grit": 0.08, "breathiness": 0.34,
    },
    "Raspy Indie / Soul Grit": {
        "chest_hz": 150.0, "chest_db": 1.5,
        "throat_hz": 1480.0, "throat_db": 1.4,
        "presence_hz": 2450.0, "presence_db": 0.9,
        "air_hz": 8800.0, "air_db": -0.9,
        "rasp_grit": 0.38, "breathiness": 0.18,
    },
    "Rich Alto / Velvet Mid": {
        "chest_hz": 195.0, "chest_db": 1.6,
        "throat_hz": 1120.0, "throat_db": 1.2,
        "presence_hz": 2750.0, "presence_db": 0.5,
        "air_hz": 9800.0, "air_db": -0.7,
        "rasp_grit": 0.16, "breathiness": 0.22,
    },
}

# ── 1-Click Complete Human Voice Bypass Presets (Mic + Persona + Physics + De-AI) ──
HUMAN_VOICE_BYPASS_PRESETS: Dict[str, Dict[str, object]] = {
    "Deep Studio U47 + LA-2A Human Voice": {
        "warmth": 80, "demetal": 86, "tube": 50, "deharsh": 78, "debox": 82, "deesser": 64, "exciter": 28,
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "voice_character": "Organic Booth Realism (Universal)",
        "formant_shift": -6, "breath_fry": 62, "double_track": 38, "jitter_shimmer": 64,
        "pitch_scoop": 60, "vocal_resynth": 70, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Deep Male / Ballad / Folk (Anti-AI Ribbon)": {
        "warmth": 84, "demetal": 86, "tube": 52, "deharsh": 78, "debox": 82, "deesser": 62, "exciter": 22,
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "voice_character": "Warm Baritone / Chest Crooner",
        "formant_shift": -12, "breath_fry": 65, "double_track": 32, "jitter_shimmer": 62,
        "pitch_scoop": 60, "vocal_resynth": 70, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Modern Pop / R&B / Rap (SM7B Dry Booth)": {
        "warmth": 74, "demetal": 84, "tube": 44, "deharsh": 76, "debox": 80, "deesser": 64, "exciter": 28,
        "mic_profile": "Shure SM7B (Intimate Dry Booth)",
        "voice_character": "Organic Booth Realism (Universal)",
        "formant_shift": -4, "breath_fry": 55, "double_track": 40, "jitter_shimmer": 60,
        "pitch_scoop": 55, "vocal_resynth": 68, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Soft Female / Whisper / Indie (U47 Velvet)": {
        "warmth": 76, "demetal": 82, "tube": 46, "deharsh": 76, "debox": 80, "deesser": 62, "exciter": 30,
        "mic_profile": "Neumann U47 (Warm Chest)",
        "voice_character": "Intimate Breathy / Whisper",
        "formant_shift": -2, "breath_fry": 68, "double_track": 35, "jitter_shimmer": 64,
        "pitch_scoop": 62, "vocal_resynth": 68, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Khmer Soulful Acoustic Human": {
        "warmth": 82, "demetal": 80, "tube": 55, "deharsh": 74, "debox": 78, "deesser": 62, "exciter": 26,
        "reverb": 12,
        "mic_profile": "RCA 44 Ribbon (Vintage Soul)",
        "voice_character": "Rich Alto / Velvet Mid",
        "formant_shift": -6, "breath_fry": 64, "double_track": 30, "jitter_shimmer": 62,
        "pitch_scoop": 65, "vocal_resynth": 66, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Neumann U87 Warm Pop Vocal": {
        "warmth": 72, "demetal": 80, "tube": 48, "deharsh": 75, "debox": 82, "deesser": 60, "exciter": 32,
        "mic_profile": "Neumann U87 (Balanced Radio)",
        "voice_character": "Organic Booth Realism (Universal)",
        "formant_shift": 0, "breath_fry": 50, "double_track": 32, "jitter_shimmer": 54,
        "pitch_scoop": 52, "vocal_resynth": 58, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Crystal K-Pop / EDM Lead Vocal": {
        "warmth": 55, "demetal": 85, "tube": 35, "deharsh": 72, "debox": 78, "deesser": 65, "exciter": 50,
        "mic_profile": "Shure SM7B (Intimate Dry Booth)",
        "voice_character": "Natural (No Shift)",
        "formant_shift": 0, "breath_fry": 42, "double_track": 36, "jitter_shimmer": 48,
        "pitch_scoop": 46, "vocal_resynth": 56, "stem_isolate": True, "per_stem_rooms": True,
    },
    "Clean Studio Natural (Subtle)": {
        "warmth": 50, "demetal": 55, "tube": 25, "deharsh": 60, "debox": 68, "deesser": 52, "exciter": 30,
        "mic_profile": "Neumann U47 (Warm Chest)",
        "voice_character": "Natural (No Shift)",
        "formant_shift": 0, "breath_fry": 25, "double_track": 15, "jitter_shimmer": 28,
        "pitch_scoop": 25, "vocal_resynth": 30, "stem_isolate": True, "per_stem_rooms": False,
    },
    # Sound-quality repair only: tames harshness, metallic ringing, boxiness and sibilance, keeps the
    # performance intact. No injected jitter, pitch scoops, re-synthesis, doubling, fake breaths or formant shift.
    "Natural Studio Vocal (Clean Repair)": {
        "warmth": 60, "demetal": 85, "tube": 30, "deharsh": 80, "debox": 75, "deesser": 60, "exciter": 25,
        "mic_profile": "Neumann U47 (Warm Chest)",
        "voice_character": "Natural (No Shift)",
        "formant_shift": 0, "breath_fry": 0, "double_track": 0, "jitter_shimmer": 0,
        "pitch_scoop": 0, "vocal_resynth": 0, "stem_isolate": True, "per_stem_rooms": False,
    },
}

# ── Classic Studio Microphone & Preamp Coloration Profiles ──
MIC_VOICE_PROFILES: Dict[str, Dict] = {
    "Neumann U47 (Warm Chest)": {
        "chest_hz": 155.0, "chest_db": 2.0,
        "box_hz": 360.0, "box_db": -1.4,
        "presence_hz": 2650.0, "presence_db": 0.9,
        "air_hz": 9000.0, "air_db": 1.3,
        "tube_drive": 0.35, "slew_soften": 0.25,
    },
    "Neumann U87 (Balanced Radio)": {
        "chest_hz": 185.0, "chest_db": 1.1,
        "box_hz": 330.0, "box_db": -1.1,
        "presence_hz": 2850.0, "presence_db": 1.6,
        "air_hz": 10500.0, "air_db": 1.6,
        "tube_drive": 0.22, "slew_soften": 0.18,
    },
    "Sony C-800G (Silky Pop Air)": {
        "chest_hz": 170.0, "chest_db": 0.8,
        "box_hz": 380.0, "box_db": -1.2,
        "presence_hz": 3200.0, "presence_db": 1.2,
        "air_hz": 12200.0, "air_db": 2.4,
        "tube_drive": 0.25, "slew_soften": 0.20,
    },
    "Shure SM7B (Intimate Dry Booth)": {
        "chest_hz": 140.0, "chest_db": 2.2,
        "box_hz": 410.0, "box_db": -1.6,
        "presence_hz": 3100.0, "presence_db": 1.5,
        "air_hz": 8500.0, "air_db": -0.6,
        "tube_drive": 0.30, "slew_soften": 0.32,
    },
    "RCA 44 Ribbon (Vintage Soul)": {
        "chest_hz": 148.0, "chest_db": 2.4,
        "box_hz": 350.0, "box_db": -1.0,
        "presence_hz": 1850.0, "presence_db": 0.8,
        "air_hz": 8200.0, "air_db": -2.0,
        "tube_drive": 0.42, "slew_soften": 0.40,
    },
}


# ── Default 7-Band FL Studio Parametric EQ 2 Configuration ──
class AudioBiquadFilter:
    """Standard Audio EQ Cookbook 2nd-order IIR Biquad Filter."""

    def __init__(self, filter_type: str, f0: float, fs: float, q: float = 1.0, gain_db: float = 0.0):
        self.filter_type = filter_type
        self.f0 = f0
        self.fs = fs
        self.q = max(0.1, q)
        self.gain_db = gain_db
        self.b0, self.b1, self.b2 = 1.0, 0.0, 0.0
        self.a1, self.a2 = 0.0, 0.0
        self._calculate_coefficients(filter_type, f0, fs, self.q, gain_db)

    def _calculate_coefficients(self, filter_type: str, f0: float, fs: float, q: float, gain_db: float):
        f0 = max(10.0, min(f0, (fs / 2.0) - 100.0))
        w0 = 2.0 * math.pi * f0 / fs
        cos_w0 = math.cos(w0)
        sin_w0 = math.sin(w0)
        alpha = sin_w0 / (2.0 * max(0.05, q))
        A = 10.0 ** (gain_db / 40.0)

        if filter_type == "peaking":
            b0 = 1.0 + alpha * A
            b1 = -2.0 * cos_w0
            b2 = 1.0 - alpha * A
            a0 = 1.0 + alpha / A
            a1 = -2.0 * cos_w0
            a2 = 1.0 - alpha / A
        elif filter_type == "low_shelf":
            sqA = 2.0 * math.sqrt(A) * alpha
            b0 = A * ((A + 1.0) - (A - 1.0) * cos_w0 + sqA)
            b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cos_w0)
            b2 = A * ((A + 1.0) - (A - 1.0) * cos_w0 - sqA)
            a0 = (A + 1.0) + (A - 1.0) * cos_w0 + sqA
            a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cos_w0)
            a2 = (A + 1.0) + (A - 1.0) * cos_w0 - sqA
        elif filter_type == "high_shelf":
            sqA = 2.0 * math.sqrt(A) * alpha
            b0 = A * ((A + 1.0) + (A - 1.0) * cos_w0 + sqA)
            b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * cos_w0)
            b2 = A * ((A + 1.0) + (A - 1.0) * cos_w0 - sqA)
            a0 = (A + 1.0) - (A - 1.0) * cos_w0 + sqA
            a1 = 2.0 * ((A - 1.0) - (A + 1.0) * cos_w0)
            a2 = (A + 1.0) - (A - 1.0) * cos_w0 - sqA
        elif filter_type == "high_pass":
            b0 = (1.0 + cos_w0) / 2.0
            b1 = -(1.0 + cos_w0)
            b2 = (1.0 + cos_w0) / 2.0
            a0 = 1.0 + alpha
            a1 = -2.0 * cos_w0
            a2 = 1.0 - alpha
        elif filter_type == "low_pass":
            b0 = (1.0 - cos_w0) / 2.0
            b1 = 1.0 - cos_w0
            b2 = (1.0 - cos_w0) / 2.0
            a0 = 1.0 + alpha
            a1 = -2.0 * cos_w0
            a2 = 1.0 - alpha
        elif filter_type == "notch":
            b0 = 1.0
            b1 = -2.0 * cos_w0
            b2 = 1.0
            a0 = 1.0 + alpha
            a1 = -2.0 * cos_w0
            a2 = 1.0 - alpha
        elif filter_type == "all_pass":
            b0 = 1.0 - alpha
            b1 = -2.0 * cos_w0
            b2 = 1.0 + alpha
            a0 = 1.0 + alpha
            a1 = -2.0 * cos_w0
            a2 = 1.0 - alpha
        else:
            b0, b1, b2, a0, a1, a2 = 1.0, 0.0, 0.0, 1.0, 0.0, 0.0

        self.b0 = b0 / a0
        self.b1 = b1 / a0
        self.b2 = b2 / a0
        self.a1 = a1 / a0
        self.a2 = a2 / a0

    def magnitude_response_db(self, freqs: np.ndarray) -> np.ndarray:
        """Computes exact magnitude response in dB across an array of frequencies (Hz)."""
        w = 2.0 * np.pi * np.clip(freqs, 10.0, self.fs * 0.49) / self.fs
        ejw = np.exp(-1j * w)
        ej2w = ejw * ejw
        num = self.b0 + self.b1 * ejw + self.b2 * ej2w
        den = 1.0 + self.a1 * ejw + self.a2 * ej2w
        mag = np.abs(num / np.where(np.abs(den) < 1e-12, 1e-12, den))
        return 20.0 * np.log10(np.maximum(1e-6, mag))

    def to_sos_row(self) -> List[float]:
        """Returns a single SciPy Second-Order Section row [b0, b1, b2, 1.0, a1, a2]."""
        return [self.b0, self.b1, self.b2, 1.0, self.a1, self.a2]

    @staticmethod
    def cascade_process(
        signal: np.ndarray,
        filters: List["AudioBiquadFilter"],
        linear_phase: bool = False,
    ) -> np.ndarray:
        """
        Applies a cascade of AudioBiquadFilters in ONE fused pass:
        - Minimum-phase: single C-compiled `scipy.signal.sosfilt` call (uses float32 zero-copy
          when all filters are >= 80 Hz, or 64-bit internal precision for sub-bass < 80 Hz).
        - Linear/zero-phase: single multithreaded `scipy.fft` pass multiplying all |H_k(w)| together.
        """
        if len(signal) == 0 or not filters:
            return signal
        if len(filters) == 1:
            return filters[0].process(signal, linear_phase=linear_phase)

        n = len(signal)
        if signal.ndim == 1:
            signal_2d = signal[:, np.newaxis]
            was_1d = True
        else:
            signal_2d = signal
            was_1d = False

        if not linear_phase:
            try:
                from scipy.signal import sosfilt
                need_f64 = any(float(getattr(f, "f0", 100.0)) < 80.0 for f in filters)
                if need_f64:
                    sos = np.asarray([f.to_sos_row() for f in filters], dtype=np.float64)
                    out = sosfilt(sos, signal_2d.astype(np.float64, copy=False), axis=0)
                    res = out[:, 0] if was_1d else out
                    return res.astype(np.float32)
                sos32 = np.asarray([f.to_sos_row() for f in filters], dtype=np.float32)
                sig32 = np.ascontiguousarray(signal_2d, dtype=np.float32)
                out = sosfilt(sos32, sig32, axis=0)
                return out[:, 0] if was_1d else out
            except Exception:
                out = signal
                for f in filters:
                    out = f.process(out, linear_phase=False)
                return out

        try:
            from scipy.fft import rfft as _rfft, irfft as _irfft, next_fast_len as _next_fast_len
            n_fft = _next_fast_len(n)
            use_scipy_fft = True
        except Exception:
            n_fft = 1 << (n - 1).bit_length()
            use_scipy_fft = False

        freqs = np.fft.rfftfreq(n_fft, d=1.0 / (2.0 * math.pi))
        z_inv = np.exp(-1j * freqs)
        z_inv2 = z_inv * z_inv
        H_tot = np.ones(len(freqs), dtype=np.float64)
        for f in filters:
            Hk = (f.b0 + f.b1 * z_inv + f.b2 * z_inv2) / (1.0 + f.a1 * z_inv + f.a2 * z_inv2)
            H_tot *= np.abs(Hk)

        out = np.empty_like(signal_2d, dtype=np.float32)
        for ch in range(signal_2d.shape[1]):
            if use_scipy_fft:
                spec = _rfft(signal_2d[:, ch], n=n_fft, workers=-1)
                filtered = _irfft(spec * H_tot, n=n_fft, workers=-1)
            else:
                spec = np.fft.rfft(signal_2d[:, ch], n=n_fft)
                filtered = np.fft.irfft(spec * H_tot, n=n_fft)
            out[:, ch] = filtered[:n].astype(np.float32)
        return out[:, 0] if was_1d else out

    def process(self, signal: np.ndarray, linear_phase: bool = False) -> np.ndarray:
        """
        Applies biquad filter:
        - Minimum-phase (`linear_phase=False`): C-compiled `scipy.signal.sosfilt` (float32 zero-copy
          for >= 80 Hz, 64-bit precision for sub-bass < 80 Hz).
        - Linear/zero-phase (`linear_phase=True`): multithreaded `scipy.fft.rfft/irfft` with `next_fast_len`.
        """
        if len(signal) == 0:
            return signal

        n = len(signal)
        if signal.ndim == 1:
            signal_2d = signal[:, np.newaxis]
            was_1d = True
        else:
            signal_2d = signal
            was_1d = False

        if not linear_phase:
            try:
                from scipy.signal import sosfilt
                if float(getattr(self, "f0", 100.0)) < 80.0:
                    sos64 = np.array([[self.b0, self.b1, self.b2, 1.0, self.a1, self.a2]], dtype=np.float64)
                    out = sosfilt(sos64, signal_2d.astype(np.float64, copy=False), axis=0)
                    res = out[:, 0] if was_1d else out
                    return res.astype(np.float32)
                sos32 = np.array([[self.b0, self.b1, self.b2, 1.0, self.a1, self.a2]], dtype=np.float32)
                sig32 = np.ascontiguousarray(signal_2d, dtype=np.float32)
                out = sosfilt(sos32, sig32, axis=0)
                return out[:, 0] if was_1d else out
            except Exception:
                pass

        try:
            from scipy.fft import rfft as _rfft, irfft as _irfft, next_fast_len as _next_fast_len
            n_fft = _next_fast_len(n)
            use_scipy_fft = True
        except Exception:
            n_fft = 1 << (n - 1).bit_length()
            use_scipy_fft = False

        freqs = np.fft.rfftfreq(n_fft, d=1.0 / (2.0 * math.pi))
        z_inv = np.exp(-1j * freqs)
        z_inv2 = z_inv * z_inv

        H = (self.b0 + self.b1 * z_inv + self.b2 * z_inv2) / (1.0 + self.a1 * z_inv + self.a2 * z_inv2)
        if linear_phase:
            H = np.abs(H)

        out = np.zeros_like(signal_2d, dtype=np.float64)
        for ch in range(signal_2d.shape[1]):
            if use_scipy_fft:
                spec = _rfft(signal_2d[:, ch], n=n_fft, workers=-1)
                filtered = _irfft(spec * H, n=n_fft, workers=-1)
            else:
                spec = np.fft.rfft(signal_2d[:, ch], n=n_fft)
                filtered = np.fft.irfft(spec * H, n=n_fft)
            out[:, ch] = filtered[:n]

        res = out[:, 0] if was_1d else out
        return res.astype(np.float32)
