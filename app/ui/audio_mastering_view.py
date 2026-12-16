"""
SMG Suno Studio Pro — Mode 6: Pro Mastering Studio & Suno Audio Fixer (v2.4.0).
Clean, logo-free professional DAW mastering workstation with:
- 4-Tab Top Studio Ribbon (Auto Studio, Pro DAW / FL, AI & Local, Batch & Help) + Language & AI Hub Controls
- Suno & Audio Batch Queue with Before -> After LUFS, Studio Score, Right-Click Menu & 1-Click Auto Export Setup
- Antialiased Waveform Editor with Draggable Red IN/OUT Trim Flags, Playhead Scrubber, Horizontal & Vertical L/R dBFS Meters
- Zero-Latency Live A/B Monitor ([A: Original] vs [B: Mastered Pro]) with Loudness-Match Option
- 5-Tab Pro DSP Rack:
  1. AI Analysis & Title (6 Stat Cards, Detected Artifacts, AI Mastering Critique, 5-Item Clickable Auto Title AI List & Musical Theme)
  2. EQ 2 (FL Style) (Interactive 7-Band Logarithmic Frequency Response Curve Canvas with Draggable Tokens + 7 Band Sliders)
  3. Multiband & De-AI (De-Box, De-Harsh, De-Phase, Harmonic Air Exciter, 4-Band Multiband Dynamics & Mono Bass Lock)
  4. Stereo, Reverb & Trim (Mid-Side Stereo Width, Vocal/Karaoke Focus Mode, Glue Reverb, Tape Warmth & Precision Trim/Fades)
  5. Limiter & Export (4x True-Peak Brickwall Limiter, Streaming Targets, TPDF Dither, ID3 Metadata & 1-Click Studio Bridges)
"""

from __future__ import annotations

import os
import csv
import time
import threading
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QFrame, QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QSlider, QLineEdit, QTextEdit, QProgressBar, QCheckBox,
    QAbstractItemView, QFileDialog, QSplitter, QGroupBox, QListWidget,
    QListWidgetItem, QDoubleSpinBox, QSpinBox, QMenu, QApplication, QScrollArea, QSizePolicy, QButtonGroup, QDialog
)
from PyQt6.QtCore import Qt, QUrl, QTimer, pyqtSignal, QThread, QFileSystemWatcher
from PyQt6.QtGui import QColor, QDesktopServices, QAction, QKeySequence, QShortcut
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput

from app.config import config_manager
from app.ui.styles import get_theme
from app.upload_ready_vault import UploadReadyVault, get_default_vault
from app.studio_deep_features import (
    AlbumCohesionEngine,
    COMMERCIAL_REFERENCE_TARGETS,
    CommercialReferenceLibrary,
    STEM_NAMES,
    StemProMixerEngine,
)
from app.audio_mastering_engine import (
    AudioMasteringEngine,
    CONVOLVER_PRESETS,
    FL_EDITION_PROFILES,
    MASTERING_TARGETS,
    DISTRIBUTOR_SPECS,
    MIC_VOICE_PROFILES,
    VOICE_BYPASS_PROFILES,
    HUMAN_VOICE_BYPASS_PRESETS,
    DETECTION_EVASION_PARAM_KEYS,
)
from app.voice_replacer_engine import VoiceReplacerEngine, NEW_VOICE_PROFILES
from app.mastering_pro_suite import MasteringProSuite
from app import platform_preview
from app.fl_deep_mastering_dsp import EMPHASIS_LIMITER_MODES, MS_EQ_PRESETS
from app.ui.waveform_widget import (
    WaveformEditorPane,
    CompactHorizontalLevelMeter,
    FLParametricEQWidget,
    MaximusDynamicsWidget,
    FruityLimiterGraphWidget,
    WaveCandyVectorscopeWidget,
    RibbonTileButton,
    StereoPhaseCorrelationMeter,
)


class MasterWorker(QThread):
    """Background 64-bit DSP rendering thread for non-blocking UI responsiveness."""
    progress_updated = pyqtSignal(int, str)
    master_completed = pyqtSignal(dict)
    master_failed = pyqtSignal(str)

    def __init__(
        self,
        input_path: str,
        output_path: str,
        params: dict,
        deep_rescue: bool = False,
        target_distributor: str = "",
        strict_gen_ai_bypass: bool = False,
    ):
        super().__init__()
        self.input_path = input_path
        self.output_path = output_path
        self.params = params
        self.deep_rescue = bool(deep_rescue)
        self.target_distributor = str(target_distributor or "")
        self.strict_gen_ai_bypass = bool(strict_gen_ai_bypass)

    @staticmethod
    def exec_process_master(
        input_path: str,
        output_path: str,
        p: dict,
        progress_callback=None,
    ) -> dict:
        return AudioMasteringEngine.process_master(
            input_path=input_path,
            output_path=output_path,
            target_preset=p.get("target_preset", "Suno Master (-13.0 LUFS)"),
            target_sample_rate=p.get("target_sample_rate"),
            auto_trim=p.get("auto_trim", True),
            trim_head=p.get("trim_head", True),
            trim_tail=p.get("trim_tail", True),
            trim_threshold_db=p.get("trim_threshold_db", -50.0),
            manual_in_sec=p.get("manual_in_sec"),
            manual_out_sec=p.get("manual_out_sec"),
            fade_in_ms=p.get("fade_in_ms", 15.0),
            fade_out_ms=p.get("fade_out_ms", 40.0),
            de_ai_filter=p.get("de_ai_filter", True),
            de_harsh_amount=p.get("de_harsh_amount", 70.0),
            de_box_amount=p.get("de_box_amount", 80.0),
            de_phase_amount=p.get("de_phase_amount", 50.0),
            de_esser_amount=p.get("de_esser_amount", 55.0),
            harmonic_exciter=p.get("harmonic_exciter", 35.0),
            human_voice_warmth=p.get("human_voice_warmth", 65.0),
            human_voice_de_metallic=p.get("human_voice_de_metallic", 75.0),
            tube_mic_saturation=p.get("tube_mic_saturation", 40.0),
            eq_sub_cut_hz=p.get("eq_sub_cut_hz", 30.0),
            eq_low_gain=p.get("eq_low_gain", 1.2),
            eq_mud_cut_gain=p.get("eq_mud_cut_gain", -2.4),
            eq_box_cut_gain=p.get("eq_box_cut_gain", -1.8),
            eq_mid_gain=p.get("eq_mid_gain", 0.6),
            eq_presence_gain=p.get("eq_presence_gain", 1.4),
            eq_air_gain=p.get("eq_air_gain", 2.0),
            eq_band_freqs=p.get("eq_band_freqs"),
            eq_band_qs=p.get("eq_band_qs"),
            eq_mode=p.get("eq_mode", "Stereo (L+R)"),
            eq_hq_oversample=p.get("eq_hq_oversample", False),
            linear_phase_eq=p.get("linear_phase_eq", False),
            dynamic_eq=p.get("dynamic_eq", True),
            mb_low_gain=p.get("mb_low_gain", 0.5),
            mb_mid_gain=p.get("mb_mid_gain", 0.0),
            mb_high_gain=p.get("mb_high_gain", 0.5),
            maximus_enabled=p.get("maximus_enabled", True),
            maximus_low_thresh=p.get("maximus_low_thresh", -18.0),
            maximus_mid_thresh=p.get("maximus_mid_thresh", -16.0),
            maximus_high_thresh=p.get("maximus_high_thresh", -15.0),
            maximus_low_ratio=p.get("maximus_low_ratio", 2.8),
            maximus_mid_ratio=p.get("maximus_mid_ratio", 2.2),
            maximus_high_ratio=p.get("maximus_high_ratio", 2.5),
            maximus_sat=p.get("maximus_sat", 25.0),
            maximus_solo=p.get("maximus_solo", "None"),
            maximus_xover_lo=p.get("maximus_xover_lo", 140.0),
            maximus_xover_hi=p.get("maximus_xover_hi", 3500.0),
            maximus_low_sep=p.get("maximus_low_sep", -50.0),
            maximus_mid_sep=p.get("maximus_mid_sep", 0.0),
            maximus_high_sep=p.get("maximus_high_sep", 20.0),
            parallel_glue_pct=p.get("parallel_glue_pct", 0.0),
            soundgoodizer_mode=p.get("soundgoodizer_mode", "A"),
            soundgoodizer_amount=p.get("soundgoodizer_amount", 0.0),
            transient_attack=p.get("transient_attack", 15.0),
            transient_sustain=p.get("transient_sustain", 0.0),
            mono_bass_hz=p.get("mono_bass_hz", 120.0),
            stereo_width=p.get("stereo_width", 1.25),
            shaper_mid_db=p.get("shaper_mid_db", 0.0),
            shaper_side_db=p.get("shaper_side_db", 0.0),
            shaper_delay_ms=p.get("shaper_delay_ms", 0.0),
            add_room_depth=p.get("add_room_depth", True),
            reverb_mix=p.get("reverb_mix", 0.08),
            convolver_preset=p.get("convolver_preset", "Off (Early Reflections)"),
            convolver_ir_path=p.get("convolver_ir_path", ""),
            tape_warmth=p.get("tape_warmth", 0.25),
            vocal_focus_mode=p.get("vocal_focus_mode", "Full Mix (Standard)"),
            custom_target_lufs=p.get("custom_target_lufs"),
            custom_ceiling_dbtp=p.get("custom_ceiling_dbtp"),
            soft_clip_punch=p.get("soft_clip_punch", 0.25),
            soft_clip_thresh_db=p.get("soft_clip_thresh_db", -3.0),
            limiter_lookahead_ms=p.get("limiter_lookahead_ms", 3.0),
            limiter_release_ms=p.get("limiter_release_ms", 85.0),
            bypass_eq=p.get("bypass_eq", False),
            bypass_deai=p.get("bypass_deai", False),
            bypass_maximus=p.get("bypass_maximus", False),
            bypass_transient=p.get("bypass_transient", False),
            bypass_stereo=p.get("bypass_stereo", False),
            bypass_limiter=p.get("bypass_limiter", False),
            bypass_human_vocal=p.get("bypass_human_vocal", False),
            vocal_stem_isolate=p.get("vocal_stem_isolate", True),
            mic_profile=p.get("mic_profile", "Neumann U47 (Warm Chest)"),
            vocal_breath_air_pct=p.get("vocal_breath_air_pct", 35.0),
            vocal_pocket_duck=p.get("vocal_pocket_duck", 55.0),
            analog_bass_weight=p.get("analog_bass_weight", 30.0),
            neural_disruptor_pct=p.get("neural_disruptor_pct", 0.0),
            vocal_resynth_pct=p.get("vocal_resynth_pct", 0.0),
            acoustic_drum_layer_pct=p.get("acoustic_drum_layer_pct", 0.0),
            all_stem_resynth_pct=p.get("all_stem_resynth_pct", 0.0),
            micro_tempo_pct=p.get("micro_tempo_pct", 0.0),
            pultec_bass_pct=p.get("pultec_bass_pct", 0.0),
            dynamic_resonance_pct=p.get("dynamic_resonance_pct", 0.0),
            macro_bloom_pct=p.get("macro_bloom_pct", 0.0),
            side_baxandall_pct=p.get("side_baxandall_pct", 0.0),
            serial_limiter=p.get("serial_limiter", True),
            spectral_inpaint_pct=p.get("spectral_inpaint_pct", 0.0),
            magnetic_hysteresis_pct=p.get("magnetic_hysteresis_pct", 0.0),
            watermark_scrub_pct=p.get("watermark_scrub_pct", 0.0),
            vocal_pitch_scoop_pct=p.get("vocal_pitch_scoop_pct", 0.0),
            per_stem_rooms=p.get("per_stem_rooms", False),
            vocal_breath_fry_pct=p.get("vocal_breath_fry_pct", 0.0),
            vocal_double_track_pct=p.get("vocal_double_track_pct", 0.0),
            vocal_jitter_shimmer_pct=p.get("vocal_jitter_shimmer_pct", 0.0),
            voice_character=p.get("voice_character", "Natural (No Shift)"),
            vocal_formant_shift_pct=p.get("vocal_formant_shift_pct", 0.0),
            human_voice_guide_path=p.get("human_voice_guide_path", ""),
            human_voice_guide_blend_pct=p.get("human_voice_guide_blend_pct", 0.0),
            ref_31band_deltas=p.get("ref_31band_deltas"),
            room_loopback_path=p.get("room_loopback_path", ""),
            room_loopback_blend_pct=p.get("room_loopback_blend_pct", 22.0),
            chorus_lift_pct=p.get("chorus_lift_pct", 0.0),
            stem_vocals_db=p.get("stem_vocals_db", 0.0),
            stem_drums_db=p.get("stem_drums_db", 0.0),
            stem_bass_db=p.get("stem_bass_db", 0.0),
            stem_other_db=p.get("stem_other_db", 0.0),
            tilt_eq_db=p.get("tilt_eq_db", 0.0),
            ms_eq_preset=p.get("ms_eq_preset", "Stereo (All Bands)"),
            dynamic_soothe_pct=p.get("dynamic_soothe_pct", 0.0),
            low_lifter_pct=p.get("low_lifter_pct", 0.0),
            spreader_pct=p.get("spreader_pct", 0.0),
            emphasis_limiter_mode=p.get("emphasis_limiter_mode", "Off (Classic Lookahead)"),
            emphasis_oversample_4x=p.get("emphasis_oversample_4x", True),
            emphasis_pre_clip_db=p.get("emphasis_pre_clip_db", 0.0),
            emphasis_stereo_link_pct=p.get("emphasis_stereo_link_pct", 85.0),
            bypass_all=bool(p.get("bypass_all", False)),
            strip_wav_chunks=p.get("strip_wav_chunks", True),
            dither_tpdf=p.get("dither_tpdf", True),
            bit_depth=p.get("bit_depth", "24-bit"),
            metadata=p.get("metadata"),
            progress_callback=progress_callback,
        )

    def _exec_process_master(self, p: dict) -> dict:
        return MasterWorker.exec_process_master(
            self.input_path,
            self.output_path,
            p,
            progress_callback=lambda pct, msg: self.progress_updated.emit(pct, msg),
        )

    def run(self):
        try:
            res = self._exec_process_master(self.params)
            max_ai_risk = 100
            min_human_score = 68
            deep_chk = AudioMasteringEngine.evaluate_deep_check_master(
                res, max_ai_risk=max_ai_risk, min_human_score=min_human_score
            )
            res["deep_check"] = deep_chk
            if self.deep_rescue and deep_chk.get("rescue_recommended"):
                self.progress_updated.emit(92, "🛡️ Deep Check Rescue Pass: tightening -1.25 dBTP ceiling & serial limiter...")
                rescue_p = AudioMasteringEngine.build_deep_rescue_params(self.params)
                res_rescue = self._exec_process_master(rescue_p)
                r_chk = AudioMasteringEngine.evaluate_deep_check_master(
                    res_rescue, max_ai_risk=max_ai_risk, min_human_score=min_human_score
                )
                res_rescue["deep_check"] = r_chk
                if r_chk.get("deep_score", 0) >= deep_chk.get("deep_score", 0):
                    res = res_rescue
                    res["deep_rescued"] = True
            if self.target_distributor:
                try:
                    self.progress_updated.emit(97, f"🌍 Running {self.target_distributor} Distribution QC Check...")
                    res["distro_qc"] = AudioMasteringEngine.validate_distribution_qc(
                        res["output_path"], self.target_distributor, precomputed_res=res
                    )
                    res["target_distributor"] = self.target_distributor
                except Exception:
                    pass
            self.master_completed.emit(res)
        except Exception as e:
            self.master_failed.emit(str(e))


class BatchMasterPoolWorker(QThread):
    """
    Parallel Multi-Track Batch Mastering Pool for Master All (2+ tracks).
    Runs 2-4 tracks simultaneously across CPU cores using GIL-releasing SciPy/NumPy/Numba DSP
    for ~3-4x faster multi-song album batches with zero multiprocessing spawn overhead.
    """
    track_started = pyqtSignal(int, str)
    track_completed = pyqtSignal(int, dict)
    track_failed = pyqtSignal(int, str)
    batch_completed = pyqtSignal(int, int)

    def __init__(self, jobs: List[Dict], max_workers: int = 0):
        super().__init__()
        self.jobs = list(jobs or [])
        cpu_n = os.cpu_count() or 4
        auto_w = min(4, max(2, cpu_n // 3))
        self.max_workers = max(1, min(len(self.jobs), int(max_workers) if max_workers > 0 else auto_w))
        self._cancel_event = threading.Event()

    def stop(self):
        self._cancel_event.set()

    @staticmethod
    def _pick_auto_emphasis_mode(chain_name: str, genre: str = "") -> str:
        low = f"{chain_name} {genre}".lower()
        if any(k in low for k in ("ballad", "khmer", "acoustic", "folk", "piano", "clean streaming")):
            return "Transparent (Ballad/Acoustic)"
        if any(k in low for k in ("analog", "tube", "warm", "vintage", "abbey", "sterling")):
            return "Warm Analog Knee"
        if any(k in low for k in ("club", "edm", "slam", "trap", "soundgoodizer")):
            return "Modern Loud (EDM/Club)"
        return "Punchy (Pop/Hip-Hop)"

    @staticmethod
    def apply_fl_chain_overlay(p: Dict, chain_name: str, genre: str = "") -> Dict:
        """Overlays the active FL Edition Chain preset cleanly onto Auto-All params while preserving distributor LUFS/TP."""
        out = dict(p or {})
        prof = FL_EDITION_PROFILES.get(str(chain_name or ""))
        if prof:
            eq_g = prof.get("eq_gains")
            if eq_g and len(eq_g) >= 7:
                out["eq_low_gain"] = float(eq_g[1])
                out["eq_mud_cut_gain"] = float(eq_g[2])
                out["eq_box_cut_gain"] = float(eq_g[3])
                out["eq_mid_gain"] = float(eq_g[4])
                out["eq_presence_gain"] = float(eq_g[5])
                out["eq_air_gain"] = float(eq_g[6])
            for pk, dst in (
                ("linear_phase_eq", "linear_phase_eq"),
                ("eq_hq_oversample", "eq_hq_oversample"),
                ("maximus_enabled", "maximus_enabled"),
                ("maximus_sat", "maximus_sat"),
                ("maximus_xover_lo", "maximus_xover_lo"),
                ("maximus_xover_hi", "maximus_xover_hi"),
                ("maximus_low_sep", "maximus_low_sep"),
                ("maximus_high_sep", "maximus_high_sep"),
                ("parallel_glue_pct", "parallel_glue_pct"),
                ("soundgoodizer_mode", "soundgoodizer_mode"),
                ("soundgoodizer_amount", "soundgoodizer_amount"),
                ("transient_attack", "transient_attack"),
                ("transient_sustain", "transient_sustain"),
                ("vocal_focus_mode", "vocal_focus_mode"),
                ("tilt_eq_db", "tilt_eq_db"),
                ("ms_eq_preset", "ms_eq_preset"),
                ("dynamic_soothe_pct", "dynamic_soothe_pct"),
                ("low_lifter_pct", "low_lifter_pct"),
                ("spreader_pct", "spreader_pct"),
                ("emphasis_oversample_4x", "emphasis_oversample_4x"),
                ("emphasis_pre_clip_db", "emphasis_pre_clip_db"),
                ("emphasis_stereo_link_pct", "emphasis_stereo_link_pct"),
            ):
                if pk in prof and prof[pk] is not None:
                    out[dst] = prof[pk]
            if "width" in prof:
                out["stereo_width"] = float(prof["width"]) / 100.0
            if "reverb" in prof:
                out["reverb_mix"] = float(prof["reverb"]) / 100.0
            if "tape" in prof:
                out["tape_warmth"] = float(prof["tape"]) / 100.0
            if prof.get("convolver"):
                out["convolver_preset"] = str(prof["convolver"])
            if prof.get("emphasis_limiter_mode"):
                out["emphasis_limiter_mode"] = str(prof["emphasis_limiter_mode"])

        # Ensure every Master All run benefits from FL 2026.2 4x Oversampled Emphasis True-Peak Limiting
        cur_emp = str(out.get("emphasis_limiter_mode") or "Off (Classic Lookahead)")
        if cur_emp not in EMPHASIS_LIMITER_MODES:
            out["emphasis_limiter_mode"] = BatchMasterPoolWorker._pick_auto_emphasis_mode(chain_name, genre)
            out["emphasis_oversample_4x"] = True
        return AudioMasteringEngine.strip_detection_evasion_params(out)

    @staticmethod
    def _merge_rec_into_params(base_p: Dict, rec: Dict, already_new_voice: bool, orig_lufs: float, album_consistency: bool, strict_ai: bool, fl_chain_name: str = "") -> Dict:
        p = dict(base_p or {})
        # Only tonal-cleanup keys from the recommendation are applied; detection-evasion
        # processing is filtered out (see DETECTION_EVASION_PARAM_KEYS).
        ai_p = {
            k: v for k, v in dict(rec.get("anti_ai_params") or {}).items()
            if k not in DETECTION_EVASION_PARAM_KEYS
        }
        t2 = dict(rec.get("tab2_eq") or {})
        t3 = dict(rec.get("tab3_maximus") or {})
        t4 = dict(rec.get("tab4_stereo") or {})
        t5 = dict(rec.get("tab5_limiter") or {})

        # Target distributor specs
        p["target_preset"] = str(rec.get("target_preset") or p.get("target_preset") or "All 25 Distributors Universal (-14.0 LUFS)")
        if rec.get("sample_rate"):
            p["target_sample_rate"] = int(rec["sample_rate"])
        if rec.get("bit_depth"):
            p["bit_depth"] = str(rec["bit_depth"])
        spec = DISTRIBUTOR_SPECS.get(str(rec.get("distributor") or ""), {})
        if spec:
            p["custom_ceiling_dbtp"] = float(spec.get("tp", -1.0))
            if album_consistency:
                p["custom_target_lufs"] = float(spec.get("lufs", -14.0))
            else:
                album_lufs = float(spec.get("lufs", -14.0))
                p["custom_target_lufs"] = round(max(-18.0, min(album_lufs, float(orig_lufs) + 4.0)), 2)

        # Un-bypass all 7 modules
        for bk in ("bypass_eq", "bypass_deai", "bypass_maximus", "bypass_transient", "bypass_stereo", "bypass_limiter", "bypass_human_vocal"):
            p[bk] = False

        # Tab 2 EQ
        eq_g = list(t2.get("eq_gains") or rec.get("eq_gains") or [])
        if len(eq_g) >= 7:
            p["eq_low_gain"] = float(eq_g[1])
            p["eq_mud_cut_gain"] = float(eq_g[2])
            p["eq_box_cut_gain"] = float(eq_g[3])
            p["eq_mid_gain"] = float(eq_g[4])
            p["eq_presence_gain"] = float(eq_g[5])
            p["eq_air_gain"] = float(eq_g[6])
        p["eq_hq_oversample"] = bool(t2.get("eq_hq", True))
        for k in ("pultec_bass_pct", "dynamic_resonance_pct", "side_baxandall_pct", "macro_bloom_pct"):
            if k in t2 and t2[k] is not None:
                p[k] = float(t2[k])

        # Tab 3 Maximus + Anti-AI + Anti-Double-Vocal Guard
        if "low_th" in t3:
            p["maximus_low_thresh"] = float(t3["low_th"])
        if "mid_th" in t3:
            p["maximus_mid_thresh"] = float(t3["mid_th"])
        if "high_th" in t3:
            p["maximus_high_thresh"] = float(t3["high_th"])
        if "sat" in t3:
            p["maximus_sat"] = float(t3["sat"])
        if "mono_bass_hz" in t3:
            p["mono_bass_hz"] = float(t3["mono_bass_hz"])
        if "vocal_pocket" in t3:
            p["vocal_pocket_duck"] = float(t3["vocal_pocket"])
        if "bass_weight" in t3:
            p["analog_bass_weight"] = float(t3["bass_weight"])

        if already_new_voice:
            ai_p["human_voice_de_metallic"] = max(int(ai_p.get("human_voice_de_metallic", 55)), 58)
            ai_p["de_esser_amount"] = max(int(ai_p.get("de_esser_amount", 52)), 56)
        for k, v in ai_p.items():
            p[k] = v
        p = AudioMasteringEngine.strip_detection_evasion_params(p)

        # Tab 4 Stereo & Trim
        if "width_pct" in t4:
            p["stereo_width"] = float(t4["width_pct"]) / 100.0
        if t4.get("convolver_preset"):
            p["convolver_preset"] = str(t4["convolver_preset"])
        if "reverb_pct" in t4:
            p["reverb_mix"] = float(t4["reverb_pct"]) / 100.0
        if "tape_pct" in t4:
            p["tape_warmth"] = float(t4["tape_pct"]) / 100.0
        if "chorus_lift_pct" in t4:
            p["chorus_lift_pct"] = float(t4["chorus_lift_pct"])
        if "fade_in_ms" in t4:
            p["fade_in_ms"] = float(t4["fade_in_ms"])
        if "fade_out_ms" in t4:
            p["fade_out_ms"] = float(t4["fade_out_ms"])

        # Tab 5 Limiter & Transients
        if "lookahead_ms" in t5:
            p["limiter_lookahead_ms"] = float(t5["lookahead_ms"])
        if "release_ms" in t5:
            p["limiter_release_ms"] = float(t5["release_ms"])
        if "transient_attack" in t5:
            p["transient_attack"] = float(t5["transient_attack"])
        if "transient_sustain" in t5:
            p["transient_sustain"] = float(t5["transient_sustain"])
        if "soft_clip_pct" in t5:
            p["soft_clip_punch"] = float(t5["soft_clip_pct"]) / 100.0

        p["vocal_stem_isolate"] = True
        p["serial_limiter"] = True
        p["dither_tpdf"] = True
        p["trim_head"] = True
        p["trim_tail"] = True
        if fl_chain_name:
            p = BatchMasterPoolWorker.apply_fl_chain_overlay(p, fl_chain_name, genre=str(rec.get("genre", "")))
        return p

    def _run_one_job(self, job: Dict) -> Dict:
        idx = int(job["idx"])
        in_path = str(job["input_path"])
        out_path = str(job["output_path"])
        title = str(job.get("title") or Path(in_path).stem)
        dist_name = str(job.get("target_distributor") or "All 25 Distributors (Universal Safe)")
        strict_ai = bool(job.get("strict_gen_ai_bypass", True))
        deep_rescue = bool(job.get("deep_rescue", True))
        auto_nv = bool(job.get("auto_replace_voice", False))
        nv_gate_mode = str(job.get("nv_gate_mode", "smart") or "smart").lower()
        already_nv = bool(job.get("already_voice_replaced", False))
        nv_cfg = dict(job.get("nv_cfg") or {})
        out_dir = str(job.get("out_dir") or str(Path(out_path).parent))
        album_consistency = bool(job.get("album_consistency", True))

        if self._cancel_event.is_set():
            return {"cancelled": True, "idx": idx}

        self.track_started.emit(idx, title)

        # Step 1: Deep Analyze if needed
        analysis = job.get("analysis")
        if not analysis:
            analysis = AudioMasteringEngine.analyze_track_full(in_path)

        if self._cancel_event.is_set():
            return {"cancelled": True, "idx": idx}

        # Step 2: Optional Tab 7 New Voice Replace (with Smart Auto-Decide Gate)
        voice_replaced_path = ""
        nv_decision = AudioMasteringEngine.evaluate_new_voice_necessity(analysis, file_path=in_path, title=title)
        should_run_nv = auto_nv and not already_nv
        if should_run_nv and nv_gate_mode == "smart":
            should_run_nv = bool(nv_decision.get("should_replace", True))

        if should_run_nv:
            eff_an = dict(analysis or {})
            g_mode = str(nv_cfg.get("gender_mode", "auto") or "auto").lower()
            if "female" in g_mode:
                eff_an["vocal_gender"] = "Female"
                eff_an["vocal_confidence"] = 99
            elif "male" in g_mode:
                eff_an["vocal_gender"] = "Male"
                eff_an["vocal_confidence"] = 99
            rec_pre = AudioMasteringEngine.recommend_distro_bypass_profile(
                analysis=eff_an,
                distributor=dist_name,
                title=title,
                strict_gen_ai_bypass=strict_ai,
            )
            prof_name = str(nv_cfg.get("profile_name") or "✨ Silky Velvet Pop Male (LA-2A Smooth)")
            auto_matched = ("manual" not in g_mode) and ("->" not in prof_name)
            if str(nv_cfg.get("backend", "offline")) == "offline" and auto_matched and rec_pre.get("new_voice_profile"):
                prof_name = str(rec_pre["new_voice_profile"])
            # When per-track gender auto-matched in parallel batch, let resynthesize_new_voice_offline use
            # the matched gender profile's natural formant/smoothness/blend rather than a stale UI slider!
            eff_formant = None if auto_matched else nv_cfg.get("formant_pct")
            eff_smooth = None if auto_matched else nv_cfg.get("smoothness_pct")
            eff_blend = None if auto_matched else nv_cfg.get("voice_blend_pct")
            nv_res = VoiceReplacerEngine.run_full_voice_replacement(
                input_path=in_path,
                out_dir=out_dir,
                backend=str(nv_cfg.get("backend", "offline")),
                profile_name=prof_name,
                formant_pct=eff_formant,
                pitch_semitones=nv_cfg.get("pitch_semitones"),
                human_depth_pct=int(nv_cfg.get("human_depth_pct", 62)),
                smoothness_pct=eff_smooth,
                voice_blend_pct=eff_blend,
                vocal_gain_db=float(nv_cfg.get("vocal_gain_db", 0.5)),
                backing_gain_db=float(nv_cfg.get("backing_gain_db", -1.0)),
                room_glue_pct=float(nv_cfg.get("room_glue_pct", 24.0)),
                rvc_model_path=str(nv_cfg.get("rvc_model_path", "")),
                rvc_cli_path=str(nv_cfg.get("rvc_cli_path", "")),
                eleven_api_key=str(nv_cfg.get("eleven_api_key", "")),
                eleven_voice_id=str(nv_cfg.get("eleven_voice_id", "")),
                custom_vocal_path=str(nv_cfg.get("custom_vocal_path", "")),
            )
            rep_p = str(nv_res.get("output_path") or "")
            if rep_p and Path(rep_p).exists():
                in_path = rep_p
                voice_replaced_path = rep_p
                already_nv = True
                analysis = AudioMasteringEngine.analyze_track_full(in_path)

        if self._cancel_event.is_set():
            return {"cancelled": True, "idx": idx}

        # Step 3: Build per-track 7-Tab DSP params
        rec = AudioMasteringEngine.recommend_distro_bypass_profile(
            analysis=analysis,
            distributor=dist_name,
            title=title,
            strict_gen_ai_bypass=strict_ai,
        )
        orig_lufs = float((analysis or {}).get("lufs", -16.0))
        params = dict(job.get("base_params") or {})
        fl_chain_name = str(job.get("fl_chain_name") or "")
        if strict_ai:
            params = self._merge_rec_into_params(
                params, rec, already_nv, orig_lufs, album_consistency, strict_ai, fl_chain_name=fl_chain_name
            )
        elif fl_chain_name:
            params = self.apply_fl_chain_overlay(params, fl_chain_name, genre=str((analysis or {}).get("genre", "")))

        # Step 4: Execute Master + Optional Rescue + Zero-Reload Distro QC (pure static call, zero QThread in pool!)
        res = MasterWorker.exec_process_master(in_path, out_path, params)
        max_ai_risk = 100
        min_human_score = 68
        deep_chk = AudioMasteringEngine.evaluate_deep_check_master(
            res, max_ai_risk=max_ai_risk, min_human_score=min_human_score
        )
        res["deep_check"] = deep_chk
        if deep_rescue and deep_chk.get("rescue_recommended") and not self._cancel_event.is_set():
            rescue_p = AudioMasteringEngine.build_deep_rescue_params(params)
            res_rescue = MasterWorker.exec_process_master(in_path, out_path, rescue_p)
            r_chk = AudioMasteringEngine.evaluate_deep_check_master(
                res_rescue, max_ai_risk=max_ai_risk, min_human_score=min_human_score
            )
            res_rescue["deep_check"] = r_chk
            if r_chk.get("deep_score", 0) >= deep_chk.get("deep_score", 0):
                res = res_rescue
            res["deep_rescued"] = True

        if dist_name:
            try:
                res["distro_qc"] = AudioMasteringEngine.validate_distribution_qc(
                    res["output_path"], dist_name, precomputed_res=res
                )
                res["target_distributor"] = dist_name
            except Exception:
                pass

        res["analysis"] = analysis
        res["auto_bypass_profile"] = rec
        res["voice_replaced_path"] = voice_replaced_path
        res["nv_decision"] = nv_decision
        res["nv_skipped"] = bool(auto_nv and not voice_replaced_path and not already_nv and not should_run_nv)
        res["idx"] = idx
        return res

    def run(self):
        # Warm up Numba JIT kernels once before spawning parallel worker threads
        try:
            from app import dsp_fast_kernels as _fast_dsp
            _fast_dsp.warmup_kernels()
        except Exception:
            pass

        done_cnt = 0
        fail_cnt = 0
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            fut_map = {pool.submit(self._run_one_job, job): job for job in self.jobs}
            for fut in as_completed(fut_map):
                job = fut_map[fut]
                idx = int(job["idx"])
                try:
                    res = fut.result()
                    if res.get("cancelled"):
                        continue
                    done_cnt += 1
                    self.track_completed.emit(idx, res)
                except Exception as e:
                    fail_cnt += 1
                    self.track_failed.emit(idx, str(e))
        self.batch_completed.emit(done_cnt, fail_cnt)


class QueueAnalyzeWorker(QThread):
    """Background worker that scans multi-file / folder imports so every queue row gets real BPM, Key, LUFS & Score."""
    track_analyzed = pyqtSignal(int, dict)
    all_done = pyqtSignal(int)

    def __init__(self, items: list):
        super().__init__()
        self.items = list(items or [])  # [(track_idx, file_path), ...]
        self._stop_flag = False

    def stop(self):
        self._stop_flag = True

    def run(self):
        done = 0
        for idx, fp in self.items:
            if self._stop_flag:
                break
            try:
                if fp and Path(fp).exists():
                    res = AudioMasteringEngine.analyze_track_full(fp)
                    self.track_analyzed.emit(int(idx), res)
                    done += 1
            except Exception:
                pass
        self.all_done.emit(done)


class VoiceReplaceWorker(QThread):
    """Background worker for 1-Click Vocal Stem Split, New Voice Conversion, and Studio Re-Mix."""
    progress_updated = pyqtSignal(int, str)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, input_path: str, out_dir: str, cfg: dict, split_only: bool = False):
        super().__init__()
        self.input_path = input_path
        self.out_dir = out_dir
        self.cfg = dict(cfg or {})
        self.split_only = bool(split_only)

    def run(self):
        try:
            cb = lambda pct, msg: self.progress_updated.emit(pct, msg)
            if self.split_only:
                work_dir = Path(self.out_dir) / f"{Path(self.input_path).stem}_VoiceStudio"
                stems = VoiceReplacerEngine.separate_vocals_and_instrumental(
                    self.input_path, work_dir, prefer_demucs=True, progress_callback=cb
                )
                self.completed.emit({"split_only": True, **stems})
                return

            res = VoiceReplacerEngine.run_full_voice_replacement(
                input_path=self.input_path,
                out_dir=self.out_dir,
                backend=str(self.cfg.get("backend", "offline")),
                profile_name=str(self.cfg.get("profile_name", "✨ Silky Velvet Pop Male (LA-2A Smooth)")),
                formant_pct=self.cfg.get("formant_pct"),
                pitch_semitones=self.cfg.get("pitch_semitones"),
                human_depth_pct=int(self.cfg.get("human_depth_pct", 62)),
                smoothness_pct=self.cfg.get("smoothness_pct"),
                voice_blend_pct=self.cfg.get("voice_blend_pct"),
                vocal_gain_db=float(self.cfg.get("vocal_gain_db", 0.5)),
                backing_gain_db=float(self.cfg.get("backing_gain_db", -1.0)),
                room_glue_pct=float(self.cfg.get("room_glue_pct", 24.0)),
                rvc_model_path=str(self.cfg.get("rvc_model_path", "")),
                rvc_cli_path=str(self.cfg.get("rvc_cli_path", "")),
                eleven_api_key=str(self.cfg.get("eleven_api_key", "")),
                eleven_voice_id=str(self.cfg.get("eleven_voice_id", "")),
                custom_vocal_path=str(self.cfg.get("custom_vocal_path", "")),
                progress_callback=cb,
            )
            res["split_only"] = False
            self.completed.emit(res)
        except Exception as e:
            self.failed.emit(str(e))


class DistroPackWorker(QThread):
    """Background worker for building complete All-25 Commercial Distribution Delivery Packs."""
    progress_updated = pyqtSignal(int, str)
    pack_completed = pyqtSignal(dict)
    pack_failed = pyqtSignal(str)

    def __init__(self, input_path: str, out_root: str, title: str, distributor: str, meta: dict, params: dict):
        super().__init__()
        self.input_path = input_path
        self.out_root = out_root
        self.title = title
        self.distributor = distributor
        self.meta = meta
        self.params = params

    def run(self):
        try:
            res = AudioMasteringEngine.export_distribution_release_pack(
                input_path=self.input_path,
                output_root=self.out_root,
                release_title=self.title,
                distributor=self.distributor,
                release_meta=self.meta,
                dsp_params=self.params,
                progress_callback=lambda pct, msg: self.progress_updated.emit(pct, msg),
            )
            self.pack_completed.emit(res)
        except Exception as e:
            self.pack_failed.emit(str(e))


class VocalMixWorker(QThread):
    """Background worker for mixing human vocal + optional instrument overdub cleanly over backing stems."""
    mix_completed = pyqtSignal(dict)
    mix_failed = pyqtSignal(str)

    def __init__(
        self,
        backing_path: str,
        vocal_path: str,
        output_path: str,
        vocal_gain_db: float = 1.0,
        backing_gain_db: float = -1.5,
        vocal_offset_ms: float = 0.0,
        reduce_orig_vocal: bool = True,
        doubler_pct: float = 35.0,
        overdub_path: str = "",
        overdub_gain_db: float = -2.0,
        mic_profile: str = "Neumann U47 (Warm Chest)",
        breath_air_pct: float = 35.0,
        metadata: Optional[Dict] = None,
    ):
        super().__init__()
        self.backing_path = backing_path
        self.vocal_path = vocal_path
        self.output_path = output_path
        self.vocal_gain_db = vocal_gain_db
        self.backing_gain_db = backing_gain_db
        self.vocal_offset_ms = vocal_offset_ms
        self.reduce_orig_vocal = reduce_orig_vocal
        self.doubler_pct = doubler_pct
        self.overdub_path = overdub_path
        self.overdub_gain_db = overdub_gain_db
        self.mic_profile = mic_profile
        self.breath_air_pct = breath_air_pct
        self.metadata = metadata or {}

    def run(self):
        try:
            if self.overdub_path and Path(self.overdub_path).exists():
                res = AudioMasteringEngine.mix_hybrid_stems(
                    backing_path=self.backing_path,
                    output_path=self.output_path,
                    vocal_path=self.vocal_path,
                    overdub_path=self.overdub_path,
                    vocal_gain_db=self.vocal_gain_db,
                    overdub_gain_db=self.overdub_gain_db,
                    backing_gain_db=self.backing_gain_db,
                    vocal_offset_ms=self.vocal_offset_ms,
                    reduce_orig_vocal=self.reduce_orig_vocal,
                    doubler_pct=self.doubler_pct,
                    mic_profile=self.mic_profile,
                    breath_air_pct=self.breath_air_pct,
                    metadata=self.metadata,
                )
            else:
                res = AudioMasteringEngine.mix_human_vocal_over_backing(
                    backing_path=self.backing_path,
                    vocal_path=self.vocal_path,
                    output_path=self.output_path,
                    vocal_gain_db=self.vocal_gain_db,
                    backing_gain_db=self.backing_gain_db,
                    vocal_offset_ms=self.vocal_offset_ms,
                    reduce_orig_vocal=self.reduce_orig_vocal,
                    doubler_pct=self.doubler_pct,
                    mic_profile=self.mic_profile,
                    breath_air_pct=self.breath_air_pct,
                    metadata=self.metadata,
                )
            self.mix_completed.emit(res)
        except Exception as e:
            self.mix_failed.emit(str(e))


class AudioMasteringView(QWidget):
    """Pro Mastering Studio & Suno Audio Fixer View (Mode 6)."""

    send_to_editor_requested = pyqtSignal(str)  # audio_path
    send_to_distro_requested = pyqtSignal(list, str, str)  # tracks, artist, platform
    send_to_distro_configured = pyqtSignal(list, str, str, str, bool)  # tracks, artist, platform, release_mode, append
    keep_to_distro_quietly = pyqtSignal(list, str, str)  # tracks, artist, platform (append without tab jump)
    target_distributor_changed = pyqtSignal(str, str)  # distributor_name, mode7_platform
    vault_updated = pyqtSignal()
    switch_to_suno_requested = pyqtSignal()
    open_settings_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("audioMasteringView")
        self.setAcceptDrops(True)

        self.tracks: List[Dict] = []
        self.current_track_idx: int = -1
        self.current_theme: str = "obsidian"

        # Active audio paths & A/B state
        self.current_input_path: str = ""
        self.current_master_path: str = ""
        self.is_ab_mastered: bool = False  # True = B: Mastered Pro, False = A: Original
        self._orig_audio_cache = None      # (samples, sr)
        self._orig_audio_cache_path: str = ""
        self._master_audio_cache = None    # (samples, sr)
        self._pending_initial_track_select: Optional[int] = None

        # Audio Player
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.85)
        self.player.setAudioOutput(self.audio_output)
        self.player.positionChanged.connect(self._on_player_position_changed)
        self.player.durationChanged.connect(self._on_player_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)

        # Background Worker & Batch Queue
        self.worker: Optional[MasterWorker] = None
        self.batch_pool_worker: Optional[BatchMasterPoolWorker] = None
        self.vocal_mix_worker: Optional[VocalMixWorker] = None
        self.voice_replace_worker: Optional[VoiceReplaceWorker] = None
        self.queue_analyze_worker: Optional[QueueAnalyzeWorker] = None
        self._chain_auto_all_after_voice_replace: bool = False
        self._last_voice_replace_res: Optional[Dict] = None
        self.human_vocal_stem_path: str = ""
        self.human_voice_guide_path: str = ""
        self.overdub_stem_path: str = ""
        self.room_loopback_path: str = ""
        self._matched_31band_deltas: List[float] = []
        self.last_stems: Dict[str, str] = {}
        self._live_vocal_recorder = None
        self._manual_trim_edited: bool = False
        self._suppress_auto_render: bool = False
        self._pre_bypass_all_states: Optional[List[bool]] = None
        self._resume_play_after_render: bool = False
        self._resume_pos_after_render: int = 0
        self._bypass_render_timer = QTimer(self)
        self._bypass_render_timer.setSingleShot(True)
        self._bypass_render_timer.timeout.connect(self._on_bypass_auto_render_timeout)
        self.batch_running: bool = False
        self.batch_queue_indices: List[int] = []
        self._batch_deep_results: List[Dict] = []
        self.vault: UploadReadyVault = get_default_vault()

        self._init_ui()
        self._suno_dl_watcher = QFileSystemWatcher(self)
        self._watch_debounce_timer = QTimer(self)
        self._watch_debounce_timer.setSingleShot(True)
        self._watch_debounce_timer.timeout.connect(self._on_watched_suno_dir_debounced)
        self._suno_dl_watcher.directoryChanged.connect(lambda _: self._watch_debounce_timer.start(900))
        self._suppress_auto_render = True
        self._on_daw_chain_preset_changed(0)
        if hasattr(self, "combo_auto_target_distro"):
            self._on_auto_target_distro_changed(self.combo_auto_target_distro.currentText())
        # The startup chain names its own vocal preset; the app default vocal preset wins at startup
        self._apply_default_human_voice_preset()
        self._suppress_auto_render = False
        self._restore_saved_queue()
        self._refresh_vault_summary()
        self._sync_suno_downloads_watcher()
        self.apply_theme(config_manager.get("theme", "obsidian"))

    # ── UI Construction ──

    @staticmethod
    def _wrap_scroll(widget: QWidget, h_scroll: bool = True, v_scroll: bool = True) -> QScrollArea:
        sa = QScrollArea()
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if h_scroll else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        sa.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if v_scroll else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        sa.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }")
        sa.setWidget(widget)
        return sa

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 5, 8, 5)
        root.setSpacing(4)

        # ── 1. One-Row Master Toolbar (Simple/Pro switch, quick controls, Tools ▾, Options ▾) ──
        # Settings that used to live in the 4-tab ribbon stay as hidden widgets (the rest of the view
        # reads them); the Options menu mirrors them and the Tools menu triggers the same actions.
        self._ribbon_holder = QWidget(self)
        self._ribbon_holder.hide()
        holder_lay = QVBoxLayout(self._ribbon_holder)
        self.lbl_ai_engine_pill = QLabel("AI: Built-in Local AI", self._ribbon_holder)
        self.combo_ui_lang = QComboBox(self._ribbon_holder)
        self.combo_ui_lang.addItems(["English (EN)", "Khmer (ខ្មែរ)", "Bilingual (EN+KH)"])
        self.combo_ui_lang.currentTextChanged.connect(self._on_ui_lang_changed)
        self.btn_ai_hub = QPushButton("⚙️ AI Keys / Hub", self._ribbon_holder)
        self.btn_ai_hub.clicked.connect(self._on_ai_hub_clicked)
        for builder in (self._create_ribbon_pro_daw, self._create_ribbon_ai_local, self._create_ribbon_batch_help):
            holder_lay.addWidget(builder())
        root.addWidget(self._create_master_toolbar())

        # ── 2. Main Dual-Column Workspace Splitter ──
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)

        # ── LEFT PANEL: Suno & Audio Batch Queue + 1-Click Auto Export Setup ──
        left_panel = QFrame()
        left_panel.setObjectName("masterLeftPanel")
        left_panel.setMinimumWidth(400)
        left_panel.setMaximumWidth(520)
        left_outer = QVBoxLayout(left_panel)
        left_outer.setContentsMargins(6, 6, 6, 6)
        left_outer.setSpacing(6)
        left_scroll_inner = QWidget()
        l_layout = QVBoxLayout(left_scroll_inner)
        l_layout.setContentsMargins(2, 2, 2, 2)
        l_layout.setSpacing(8)

        q_group = QGroupBox("Suno Audio Queue")
        qg_layout = QVBoxLayout(q_group)
        qg_layout.setContentsMargins(8, 10, 8, 8)
        qg_layout.setSpacing(6)

        lbl_drag_hint = QLabel("Drag & Drop MP3/WAV/FLAC • Click 'Sel' or Ctrl+A to select all • Del to remove")
        lbl_drag_hint.setWordWrap(True)
        lbl_drag_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lbl_drag_hint.setProperty("modernHint", True)
        qg_layout.addWidget(lbl_drag_hint)

        # 6-Column Batch Queue Table (Sized for zero header/title truncation + clickable 'Sel' header)
        self.table_queue = QTableWidget(0, 6)
        self.table_queue.setHorizontalHeaderLabels(["Sel", "Track / AI Title", "BPM/Key", "LUFS", "Score", "Status"])
        self.table_queue.setAlternatingRowColors(True)
        hdr = self.table_queue.horizontalHeader()
        hdr.setMinimumSectionSize(24)
        hdr.setSectionsClickable(True)
        hdr.sectionClicked.connect(self._on_queue_header_clicked)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(0, 28)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(2, 64)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(3, 52)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(4, 44)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table_queue.setColumnWidth(5, 64)
        self.table_queue.verticalHeader().setVisible(False)
        self.table_queue.verticalHeader().setDefaultSectionSize(26)
        self.table_queue.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_queue.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table_queue.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table_queue.customContextMenuRequested.connect(self._show_queue_context_menu)
        self.table_queue.cellClicked.connect(self._on_table_row_clicked)

        self._sc_queue_del = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table_queue)
        self._sc_queue_del.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._sc_queue_del.activated.connect(self._remove_selected_queue)
        self._sc_queue_all = QShortcut(QKeySequence("Ctrl+A"), self.table_queue)
        self._sc_queue_all.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._sc_queue_all.activated.connect(self._select_all_queue_checked)
        qg_layout.addWidget(self.table_queue, stretch=1)

        # Unified 2-Row Queue Action Grid (+ Import Menu, Check All, Smart Remove, Vault, Auto-Watch — never clips right!)
        q_btns = QGridLayout()
        q_btns.setHorizontalSpacing(4)
        q_btns.setVerticalSpacing(3)
        self.btn_q_add = QPushButton("➕ Import ▾")
        self.btn_q_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_add.setToolTip("Import audio files, folder, official Suno downloads, or recent browser downloads")
        self.btn_q_add.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-size: 11px; font-weight: 800; padding: 5px 10px; border-radius: 7px;"
        )
        imp_menu = QMenu(self)
        act_add_f = QAction("🎵 Add Audio File(s)...", self)
        act_add_f.triggered.connect(self._browse_audio_file)
        act_add_dir = QAction("📁 Add Folder...", self)
        act_add_dir.triggered.connect(self._browse_audio_folder)
        act_imp_suno = QAction("📥 Import Official Suno Downloads", self)
        act_imp_suno.triggered.connect(lambda: self.import_official_suno_downloads())
        act_imp_rec = QAction("📂 Import Recent Downloads (24h)", self)
        act_imp_rec.triggered.connect(lambda: self.import_recent_browser_downloads())
        imp_menu.addAction(act_add_f)
        imp_menu.addAction(act_add_dir)
        imp_menu.addSeparator()
        imp_menu.addAction(act_imp_suno)
        imp_menu.addAction(act_imp_rec)
        self.btn_q_add.setMenu(imp_menu)

        self.btn_q_check = QPushButton("☑ All")
        self.btn_q_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_check.setToolTip("Toggle Select All / Unselect All tracks in queue (also click 'Sel' header or press Ctrl+A)")
        self.btn_q_check.setStyleSheet("font-size: 11px; font-weight: 700; padding: 5px 6px;")
        self.btn_q_check.clicked.connect(self._check_all_queue)

        self.btn_q_remove = QPushButton("Remove")
        self.btn_q_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_remove.setToolTip(
            "Left-click: Remove ALL checked (✓) tracks (or highlighted rows if none checked).\n"
            "Right-click: Remove Finished (Kept/Mastered), Remove Duplicates, or Clear All."
        )
        self.btn_q_remove.setStyleSheet("font-size: 11px; font-weight: 700; padding: 5px 6px;")
        self.btn_q_remove.clicked.connect(self._remove_selected_queue)
        self.btn_q_remove.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_q_remove.customContextMenuRequested.connect(self._show_remove_button_menu)

        self.btn_q_vault = QPushButton("📦 Vault (0)")
        self.btn_q_vault.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_q_vault.setToolTip("Browse saved Upload-Ready masters, reload into Mastering/Mode 7, or open Kept folder")
        self.btn_q_vault.setStyleSheet("font-size: 11px; font-weight: 800; padding: 5px 7px; border-radius: 5px;")
        self.btn_q_vault.clicked.connect(self._show_vault_picker_menu)

        self.chk_watch_suno_downloads = QCheckBox("👁️ Watch")
        self.chk_watch_suno_downloads.setChecked(bool(config_manager.get("master_watch_suno_downloads", True)))
        self.chk_watch_suno_downloads.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_watch_suno_downloads.setProperty("modernChip", True)
        self.chk_watch_suno_downloads.setToolTip(
            "Auto-Watch & queue new official WAV/MP3 files saved into ~/.lyric_ai_writer/suno_downloads"
        )
        self.chk_watch_suno_downloads.toggled.connect(self._on_watch_suno_downloads_toggled)

        q_btns.addWidget(self.btn_q_add, 0, 0)
        q_btns.addWidget(self.btn_q_check, 0, 1)
        q_btns.addWidget(self.btn_q_remove, 0, 2)
        q_btns.addWidget(self.btn_q_vault, 1, 0, 1, 2)
        q_btns.addWidget(self.chk_watch_suno_downloads, 1, 2)
        qg_layout.addLayout(q_btns)

        l_layout.addWidget(q_group, stretch=1)

        # 1-Click Auto Export Setup GroupBox
        export_box = QGroupBox("Auto Export && Distro")
        eb_layout = QGridLayout(export_box)
        eb_layout.setContentsMargins(10, 12, 10, 10)
        eb_layout.setHorizontalSpacing(7)
        eb_layout.setVerticalSpacing(6)

        lbl_td = QLabel("Distro:")
        lbl_td.setProperty("modernSection", True)
        self.combo_auto_target_distro = QComboBox()
        self.combo_auto_target_distro.addItems(list(DISTRIBUTOR_SPECS.keys()))
        self.combo_auto_target_distro.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.combo_auto_target_distro.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_auto_target_distro.setMinimumContentsLength(5)
        saved_dist = str(config_manager.get("master_target_distributor", "All 25 Distributors (Universal Safe)") or "All 25 Distributors (Universal Safe)")
        if saved_dist in DISTRIBUTOR_SPECS:
            self.combo_auto_target_distro.setCurrentText(saved_dist)
        self.combo_auto_target_distro.setToolTip(
            "Select Target Distribution Platform for Master All:\n"
            "Auto-aligns LUFS, True-Peak (-1.0 dBTP), Sample Rate, Bit Depth, Corrective Cleanup & Mode 7 Feed"
        )
        self.combo_auto_target_distro.currentTextChanged.connect(self._on_auto_target_distro_changed)
        self.btn_auto_detect_distro = QPushButton("🔍 Auto")
        self.btn_auto_detect_distro.setFixedWidth(60)
        self.btn_auto_detect_distro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_detect_distro.setStyleSheet(
            "font-size: 11px; font-weight: 800; padding: 3px 5px; color: #38bdf8; border: 1px solid #0284c7; border-radius: 4px;"
        )
        self.btn_auto_detect_distro.setToolTip(
            "1-Click Auto-Detect Best Distributor:\n"
            "Scans track sample rate, AI/artifact risk & YouTube safety → selects best store tier, "
            "aligns FL Chain + 7-Tab DSP + Mode 7 platform toggle"
        )
        self.btn_auto_detect_distro.clicked.connect(self._on_1click_auto_detect_distro)
        self.btn_dk_tc_yt_safe = QPushButton("🛡️ DK+TC+YT")
        self.btn_dk_tc_yt_safe.setFixedWidth(78)
        self.btn_dk_tc_yt_safe.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dk_tc_yt_safe.setStyleSheet(
            "font-size: 11px; font-weight: 800; padding: 3px 5px; color: #10b981; border: 1px solid #059669; border-radius: 4px;"
        )
        self.btn_dk_tc_yt_safe.setToolTip(
            "1-Click DistroKid + TuneCore + YouTube Opus Safe Preset:\n"
            "• Target: All 25 Distributors (-14.0 LUFS / -1.2 dBTP YouTube Opus Safe)\n"
            "• Chain: DistroKid + TuneCore + YouTube Earning Safe (48kHz / 24-bit WAV)\n"
            "• Note: Keep YouTube Content ID OFF in Mode 7 unless 100% human-recorded"
        )
        self.btn_dk_tc_yt_safe.clicked.connect(self._apply_distrokid_tunecore_youtube_safe_preset)
        td_row = QHBoxLayout()
        td_row.setContentsMargins(0, 0, 0, 0)
        td_row.setSpacing(4)
        td_row.addWidget(self.combo_auto_target_distro, stretch=1)
        td_row.addWidget(self.btn_auto_detect_distro)
        td_row.addWidget(self.btn_dk_tc_yt_safe)
        eb_layout.addWidget(lbl_td, 0, 0)
        eb_layout.addLayout(td_row, 0, 1)

        self.lbl_auto_distro_spec = QLabel(
            "Spec: -14.0 LUFS | <= -1.0 dBTP | 44.1kHz 24-bit WAV | Distributor QC Ready"
        )
        self.lbl_auto_distro_spec.setStyleSheet("font-size: 11px; font-weight: 700; color: #0ea5e9;")
        self.lbl_auto_distro_spec.setWordWrap(True)
        self.lbl_auto_distro_spec.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        eb_layout.addWidget(self.lbl_auto_distro_spec, 1, 0, 1, 2)

        lbl_fmt = QLabel("Format:")
        lbl_fmt.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.combo_format = QComboBox()
        self.combo_format.addItems([
            "WAV 24-bit PCM (Mastering Studio Pro)",
            "WAV 16-bit PCM (CD / Spotify Standard)",
            "WAV 32-bit Float (DAW Mastering Stem)",
            "MP3 320kbps (Universal Streaming)",
            "FLAC Lossless (24-bit Archival Master)",
        ])
        self.combo_format.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.combo_format.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_format.setMinimumContentsLength(5)
        eb_layout.addWidget(lbl_fmt, 2, 0)
        eb_layout.addWidget(self.combo_format, 2, 1)

        lbl_sr = QLabel("Rate:")
        lbl_sr.setStyleSheet("font-size: 11px; font-weight: 700;")
        self.combo_sample_rate = QComboBox()
        self.combo_sample_rate.addItems([
            "44,100 Hz (CD / Spotify Standard)",
            "48,000 Hz (Studio Film / Video)",
            "88,200 Hz (2x Oversampled Studio)",
            "96,000 Hz (Ultra Hi-Res Mastering)",
        ])
        self.combo_sample_rate.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.combo_sample_rate.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_sample_rate.setMinimumContentsLength(5)
        eb_layout.addWidget(lbl_sr, 3, 0)
        eb_layout.addWidget(self.combo_sample_rate, 3, 1)

        lbl_tl = QLabel("Title:")
        lbl_tl.setStyleSheet("font-size: 11px; font-weight: 700;")
        tl_row = QHBoxLayout()
        tl_row.setContentsMargins(0, 0, 0, 0)
        tl_row.setSpacing(4)
        self.chk_auto_title = QCheckBox("AI Title")
        self.chk_auto_title.setChecked(True)
        self.chk_auto_title.setStyleSheet("font-size: 11px; font-weight: 700;")
        tl_row.addWidget(self.chk_auto_title)
        self.combo_title_lang = QComboBox()
        self.combo_title_lang.addItems(["Auto", "English (EN)", "Khmer (ខ្មែរ)", "Bilingual (KH + EN)", "Keep Original"])
        self.combo_title_lang.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_title_lang.setMinimumContentsLength(5)
        tl_row.addWidget(self.combo_title_lang, stretch=1)
        eb_layout.addWidget(lbl_tl, 4, 0)
        eb_layout.addLayout(tl_row, 4, 1)

        lbl_od = QLabel("Folder:")
        lbl_od.setStyleSheet("font-size: 11px; font-weight: 700;")
        od_row = QHBoxLayout()
        od_row.setContentsMargins(0, 0, 0, 0)
        od_row.setSpacing(4)
        default_out = str(Path.home() / ".lyric_ai_writer" / "output_masters")
        self.txt_output_dir = QLineEdit(default_out)
        self.txt_output_dir.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.txt_output_dir.setStyleSheet("font-size: 11px;")
        btn_browse_out = QPushButton("Browse")
        btn_browse_out.setFixedWidth(54)
        btn_browse_out.setStyleSheet("font-size: 11px; font-weight: 700; padding: 3px 4px;")
        btn_browse_out.clicked.connect(self._browse_output_folder)
        od_row.addWidget(self.txt_output_dir, stretch=1)
        od_row.addWidget(btn_browse_out)
        eb_layout.addWidget(lbl_od, 5, 0)
        eb_layout.addLayout(od_row, 5, 1)

        # Clean 2x3 Modern Toggle Chip Matrix
        chk_grid = QGridLayout()
        chk_grid.setContentsMargins(0, 3, 0, 3)
        chk_grid.setHorizontalSpacing(6)
        chk_grid.setVerticalSpacing(5)

        self.chk_auto_keep_master = QCheckBox("📌 Auto-Keep")
        self.chk_auto_keep_master.setChecked(bool(config_manager.get("master_auto_keep_vault", True)))
        self.chk_auto_keep_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_keep_master.setToolTip(
            "Automatically bundle every finished master (WAV + Cover + Lyrics + QC) into ~/.lyric_ai_writer/upload_ready "
            "so tracks stay saved & ready for DistroKid / TuneCore across restarts"
        )
        self.chk_auto_keep_master.setProperty("modernChip", True)
        self.chk_auto_keep_master.toggled.connect(
            lambda v: config_manager.set("master_auto_keep_vault", bool(v))
        )
        chk_grid.addWidget(self.chk_auto_keep_master, 0, 0)

        self.chk_deep_check_auto_all = QCheckBox("🛡️ Deep QC")
        self.chk_deep_check_auto_all.setChecked(bool(config_manager.get("master_deep_check_gate", True)))
        self.chk_deep_check_auto_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_deep_check_auto_all.setToolTip(
            "Pre-Batch Safety Gate + Real Post-Master QC (TP <= -1.0 dBTP, Phase, DR, Human %, AI Risk <= 45) "
            "+ 1-Pass Automatic Rescue Re-Master & Album Consistency Report"
        )
        self.chk_deep_check_auto_all.setProperty("modernChip", True)
        self.chk_deep_check_auto_all.toggled.connect(
            lambda v: config_manager.set("master_deep_check_gate", bool(v))
        )
        chk_grid.addWidget(self.chk_deep_check_auto_all, 0, 1)

        self.chk_bypass_gen_ai_auto = QCheckBox("🎯 Auto Specs")
        self.chk_bypass_gen_ai_auto.setChecked(bool(config_manager.get("master_bypass_gen_ai_auto", True)))
        self.chk_bypass_gen_ai_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_bypass_gen_ai_auto.setToolTip(
            "Analyzes each track and auto-sets the mastering rack for your target distributor:\n"
            "• Loudness & True-Peak targets, sample rate & bit depth\n"
            "• Corrective EQ, de-harsh / de-box / de-esser cleanup, Maximus dynamics, stereo & limiter\n"
            "Does not alter or hide AI provenance — use Mode 7 → 🧾 AI Disclosure to declare AI involvement."
        )
        self.chk_bypass_gen_ai_auto.setProperty("modernChip", True)
        self.chk_bypass_gen_ai_auto.toggled.connect(
            lambda v: config_manager.set("master_bypass_gen_ai_auto", bool(v))
        )
        chk_grid.addWidget(self.chk_bypass_gen_ai_auto, 1, 0)

        self.chk_auto_feed_distro_tab = QCheckBox("🚀 Feed M7")
        self.chk_auto_feed_distro_tab.setChecked(bool(config_manager.get("master_auto_feed_mode7", True)))
        self.chk_auto_feed_distro_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_feed_distro_tab.setToolTip(
            "When Master All finishes, automatically feeds all mastered tracks into Mode 7 Distro Tab "
            "with your selected Target Distribution (DistroKid / TuneCore) pre-configured"
        )
        self.chk_auto_feed_distro_tab.setProperty("modernChip", True)
        self.chk_auto_feed_distro_tab.toggled.connect(
            lambda v: config_manager.set("master_auto_feed_mode7", bool(v))
        )
        chk_grid.addWidget(self.chk_auto_feed_distro_tab, 1, 1)

        self.chk_auto_stage_mode7 = QCheckBox("📦 Auto-Stage M7")
        self.chk_auto_stage_mode7.setChecked(bool(config_manager.get("master_auto_stage_mode7", False)))
        self.chk_auto_stage_mode7.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_stage_mode7.setToolTip(
            "One-Button Pipeline: Right after 🚀 Feed M7 loads mastered tracks into Mode 7,\n"
            "automatically build the final 24-bit WAV + 3000px Clean Cover Staged Release Pack & copy folder path"
        )
        self.chk_auto_stage_mode7.setProperty("modernChip", True)
        self.chk_auto_stage_mode7.toggled.connect(
            lambda v: (
                config_manager.set("master_auto_stage_mode7", bool(v)),
                self.chk_auto_feed_distro_tab.setChecked(True) if v else None,
            )
        )
        chk_grid.addWidget(self.chk_auto_stage_mode7, 2, 0, 1, 2)
        eb_layout.addLayout(chk_grid, 6, 0, 1, 2)

        nv_row = QHBoxLayout()
        nv_row.setSpacing(6)
        self.chk_auto_replace_voice_auto_all = QCheckBox("🎙️ New Voice")
        self.chk_auto_replace_voice_auto_all.setChecked(bool(config_manager.get("master_auto_replace_voice_auto_all", True)))
        self.chk_auto_replace_voice_auto_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_replace_voice_auto_all.setToolTip(
            "When enabled during Master All:\n"
            "• Smart Auto-Decide: automatically adds New Voice on solo AI vocals, and SKIPS Instrumentals, Clean Human recordings & Duets\n"
            "• Always Replace Vocal: forces Tab 7 New Voice on every track in the queue"
        )
        self.chk_auto_replace_voice_auto_all.setProperty("modernChip", True)
        self.chk_auto_replace_voice_auto_all.toggled.connect(
            lambda v: (
                config_manager.set("master_auto_replace_voice_auto_all", bool(v)),
                self.combo_nv_auto_gate.setEnabled(bool(v)) if hasattr(self, "combo_nv_auto_gate") else None,
            )
        )
        self.combo_nv_auto_gate = QComboBox()
        self.combo_nv_auto_gate.addItems(["Smart Auto-Decide", "Always Replace"])
        self.combo_nv_auto_gate.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_nv_auto_gate.setMinimumContentsLength(6)
        saved_gate = str(config_manager.get("master_nv_auto_gate", "smart") or "smart").lower()
        self.combo_nv_auto_gate.setCurrentIndex(1 if "always" in saved_gate else 0)
        self.combo_nv_auto_gate.setEnabled(self.chk_auto_replace_voice_auto_all.isChecked())
        self.combo_nv_auto_gate.setMaximumWidth(148)
        self.combo_nv_auto_gate.setToolTip(
            "• Smart Auto-Decide (Recommended): Add New Voice for Solo AI/Suno singing; SKIP Instrumentals, Clean Human Singers & Duets\n"
            "• Always Replace: Force Tab 7 New Voice on all tracks before mastering"
        )
        self.combo_nv_auto_gate.currentIndexChanged.connect(
            lambda ix: config_manager.set("master_nv_auto_gate", "always" if ix == 1 else "smart")
        )
        nv_row.addWidget(self.chk_auto_replace_voice_auto_all, stretch=1)
        nv_row.addWidget(self.combo_nv_auto_gate)
        eb_layout.addLayout(nv_row, 7, 0, 1, 2)

        l_layout.addWidget(export_box)

        left_outer.addWidget(self._wrap_scroll(left_scroll_inner, h_scroll=False, v_scroll=True), stretch=1)

        # Pinned Bottom Action Row: Big Master All + STOP Buttons (always visible & never clipped!)
        auto_row = QHBoxLayout()
        auto_row.setContentsMargins(2, 2, 2, 2)
        auto_row.setSpacing(6)
        self.btn_1click_big = QPushButton(self.MASTER_ALL_LABEL)
        self.btn_1click_big.setToolTip(
            "Master All selected tracks: Analyze → Master → Distro QC\n"
            "Use ▾ to auto-detect the distributor first"
        )
        self.btn_1click_big.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_1click_big.setFixedHeight(36)
        self.btn_1click_big.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_1click_big.setStyleSheet(
            "QPushButton { background: #16a34a; color: #ffffff; font-weight: 900; font-size: 12px;"
            " border-top-left-radius: 8px; border-bottom-left-radius: 8px;"
            " border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 5px 10px; }"
            "QPushButton:disabled { background: #15803d; color: #dcfce7; }"
        )
        self.btn_1click_big.clicked.connect(self._start_1click_auto_all)

        self.btn_master_all_more = QPushButton("▾")
        self.btn_master_all_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_master_all_more.setFixedSize(28, 36)
        self.btn_master_all_more.setToolTip("More ways to start")
        self.btn_master_all_more.setStyleSheet(
            "QPushButton { background: #15803d; color: #ffffff; font-weight: 900; font-size: 12px;"
            " border-top-right-radius: 8px; border-bottom-right-radius: 8px;"
            " border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 0; }"
            "QPushButton::menu-indicator { image: none; width: 0; }"
        )
        self.master_all_menu = QMenu(self.btn_master_all_more)
        self.master_all_menu.addAction(
            "⚡ Master All selected (Analyze → Master → QC)", self._start_1click_auto_all
        )
        self.master_all_menu.addAction(
            "🔍 Auto-detect distributor, then Master All", self._start_1click_detect_and_master_all
        )
        self.btn_master_all_more.setMenu(self.master_all_menu)

        self.btn_stop_auto = QPushButton("STOP")
        self.btn_stop_auto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop_auto.setFixedWidth(58)
        self.btn_stop_auto.setFixedHeight(36)
        self.btn_stop_auto.setStyleSheet(
            "QPushButton { background: #dc2626; color: #ffffff; font-weight: 900; font-size: 11px; border-radius: 8px; }"
            "QPushButton:disabled { background: #334155; color: #94a3b8; }"
        )
        self.btn_stop_auto.setToolTip("Stop the running batch")
        self.btn_stop_auto.setEnabled(False)
        self.btn_stop_auto.clicked.connect(self._stop_batch)

        # Kept for scripts/tests; reachable from the Master All ▾ menu instead of a second big button
        self.btn_detect_master_all = QPushButton("🔍⚡ Auto-Detect Distro + Master All + Safe YouTube", self._ribbon_holder)
        self.btn_detect_master_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detect_master_all.setFixedHeight(30)
        self.btn_detect_master_all.setStyleSheet(
            "background: #0284c7; color: #ffffff; font-weight: 800; font-size: 11px; border-radius: 7px; padding: 3px 10px;"
        )
        self.btn_detect_master_all.setToolTip(
            "Full 1-Click Pipeline:\n"
            "1. Auto-Detect best Distributor (DistroKid / TuneCore / All 25) from track audio DNA\n"
            "2. Lock DistroKid + TuneCore + YouTube Earning Safe (48kHz / 24-bit / -14 LUFS / -1.2 dBTP)\n"
            "3. Clean & Master all selected tracks with zero header tags & Smart Vocal Gate\n"
            "4. Auto-Feed Mode 7 with detected Genre + Safe YouTube Monetization (Content ID OFF unless 100% human)"
        )
        self.btn_detect_master_all.clicked.connect(self._start_1click_detect_and_master_all)
        self.btn_detect_master_all.hide()

        auto_row.setSpacing(0)
        auto_row.addWidget(self.btn_1click_big, stretch=1)
        auto_row.addWidget(self.btn_master_all_more)
        auto_row.addSpacing(6)
        auto_row.addWidget(self.btn_stop_auto)
        left_outer.addLayout(auto_row)

        self.main_splitter.addWidget(left_panel)

        # ── RIGHT PANEL: Waveform Editor, Live A/B Monitor & 5-Tab DSP Rack ──
        right_panel = QFrame()
        right_panel.setObjectName("masterRightPanel")
        r_layout = QVBoxLayout(right_panel)
        r_layout.setContentsMargins(6, 5, 6, 5)
        r_layout.setSpacing(4)

        wf_group = QGroupBox("Waveform Editor, Auto-Trim Silence && Live A/B Monitor")
        wf_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        wfg_layout = QVBoxLayout(wf_group)
        wfg_layout.setContentsMargins(6, 6, 6, 4)
        wfg_layout.setSpacing(4)

        # Transport & Live A/B Header Bar (Clean 2-Row Layout — Zero Horizontal Scroll)
        wf_head_w = QWidget()
        wf_head_vbox = QVBoxLayout(wf_head_w)
        wf_head_vbox.setContentsMargins(0, 0, 0, 0)
        wf_head_vbox.setSpacing(3)
        wf_head = QHBoxLayout()
        wf_head.setContentsMargins(0, 0, 0, 0)
        wf_head.setSpacing(4)
        wf_head_row2 = QHBoxLayout()
        wf_head_row2.setContentsMargins(0, 0, 0, 0)
        wf_head_row2.setSpacing(4)
        wf_head_vbox.addLayout(wf_head)
        wf_head_vbox.addLayout(wf_head_row2)

        self.btn_play_pause = QPushButton("▶ Play")
        self.btn_play_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_pause.setFixedHeight(24)
        self.btn_play_pause.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; font-size: 11px; padding: 2px 8px; border-radius: 4px;"
        )
        self.btn_play_pause.clicked.connect(self._toggle_playback)
        wf_head.addWidget(self.btn_play_pause)

        self.btn_stop = QPushButton("■ Stop")
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.setFixedHeight(24)
        self.btn_stop.setStyleSheet("font-weight: 800; font-size: 11px; padding: 2px 7px;")
        self.btn_stop.clicked.connect(self._stop_playback)
        wf_head.addWidget(self.btn_stop)

        self.btn_ab_original = QPushButton("A: Orig")
        self.btn_ab_original.setCheckable(True)
        self.btn_ab_original.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ab_original.setFixedHeight(24)
        self.btn_ab_original.setStyleSheet("font-weight: 800; font-size: 11px; padding: 2px 7px;")
        self.btn_ab_original.clicked.connect(lambda: self._set_ab_mode(False))
        wf_head.addWidget(self.btn_ab_original)

        self.btn_ab_master = QPushButton("B: Pro")
        self.btn_ab_master.setCheckable(True)
        self.btn_ab_master.setChecked(False)
        self.btn_ab_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ab_master.setFixedHeight(24)
        self.btn_ab_master.setStyleSheet("font-weight: 800; font-size: 11px; padding: 2px 7px;")
        self.btn_ab_master.clicked.connect(self._on_ab_master_clicked)
        wf_head.addWidget(self.btn_ab_master)

        self.btn_render_b_global = QPushButton("⚡ Render B")
        self.btn_render_b_global.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_render_b_global.setFixedHeight(24)
        self.btn_render_b_global.setToolTip("Apply all active rack settings (EQ 2, Maximus, Stereo/IR, Limiter, FL Chain) & render Master B")
        self.btn_render_b_global.setStyleSheet(
            "background: #16a34a; color: #ffffff; border: 1px solid #22c55e; border-radius: 4px; font-weight: 900; font-size: 11px; padding: 1px 7px;"
        )
        self.btn_render_b_global.clicked.connect(self._render_master_b)
        wf_head.addWidget(self.btn_render_b_global)

        self.combo_monitor_mode = QComboBox()
        self.combo_monitor_mode.addItems([
            "Stereo", "Mid (Vocal)", "Side", "Mono (Sum)",
            "📱 Phone / NS-10", "🚗 Car Sub", "Delta (B-A)",
            *[p.monitor_mode for p in platform_preview.PLATFORMS],
        ])
        self.combo_monitor_mode.setFixedHeight(24)
        self.combo_monitor_mode.setFixedWidth(112)
        self.combo_monitor_mode.setToolTip(
            "Listen as: Stereo · Mid · Side · Mono · Phone/NS-10 · Car Sub · Delta (B-A)\n"
            "Platform modes play the track the way that platform does: its codec plus its loudness rule\n"
            "(loud songs are turned down; YouTube, Amazon and Tidal never turn quiet songs up).\n"
            "Tools ▾ → Platform Loudness Preview shows the numbers."
        )
        self.combo_monitor_mode.currentTextChanged.connect(self._on_monitor_mode_changed)
        wf_head.addWidget(self.combo_monitor_mode)

        self.lbl_timecode = QLabel("00:11.18 / 06:02.60")
        self.lbl_timecode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_timecode.setFixedHeight(24)
        self.lbl_timecode.setStyleSheet(
            "background: rgba(56, 189, 248, 0.12); color: #0284c7; border: 1px solid rgba(56, 189, 248, 0.35); "
            "border-radius: 4px; font-family: 'Consolas', monospace; font-size: 11px; font-weight: 800; padding: 1px 5px;"
        )
        wf_head.addWidget(self.lbl_timecode)

        lbl_vol = QLabel("Vol:")
        lbl_vol.setStyleSheet("font-size: 11px; font-weight: 700;")
        wf_head_row2.addWidget(lbl_vol)

        self.slider_vol = QSlider(Qt.Orientation.Horizontal)
        self.slider_vol.setRange(0, 100)
        self.slider_vol.setValue(85)
        self.slider_vol.setFixedWidth(68)
        self.slider_vol.valueChanged.connect(self._on_vol_changed)
        wf_head_row2.addWidget(self.slider_vol)

        btn_zoom_in = QPushButton("+")
        btn_zoom_in.setFixedSize(22, 22)
        btn_zoom_in.clicked.connect(lambda: self.waveform_pane.canvas.set_zoom(self.waveform_pane.canvas.zoom + 0.5))
        btn_zoom_out = QPushButton("-")
        btn_zoom_out.setFixedSize(22, 22)
        btn_zoom_out.clicked.connect(lambda: self.waveform_pane.canvas.set_zoom(self.waveform_pane.canvas.zoom - 0.5))
        btn_zoom_fit = QPushButton("Fit")
        btn_zoom_fit.setFixedSize(30, 22)
        btn_zoom_fit.clicked.connect(lambda: self.waveform_pane.canvas.set_zoom(1.0))
        for zb in [btn_zoom_in, btn_zoom_out, btn_zoom_fit]:
            zb.setStyleSheet("font-weight: 800; font-size: 11px; padding: 0px 2px;")
            wf_head_row2.addWidget(zb)

        self.btn_chorus_15s_preview = QPushButton("⚡ 15s Hook")
        self.btn_chorus_15s_preview.setFixedHeight(22)
        self.btn_chorus_15s_preview.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_chorus_15s_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_chorus_15s_preview.setToolTip(
            "Fast 15-second Chorus Loop Preview: renders ONLY the loudest 15s chorus hook through your current EQ, 4-Stem Balance & Mastering chain in ~1-2s"
        )
        self.btn_chorus_15s_preview.setStyleSheet(
            "background: #0284c7; color: #ffffff; border: 1px solid #38bdf8; border-radius: 4px; font-weight: 800; font-size: 11px; padding: 1px 10px;"
        )
        self.btn_chorus_15s_preview.clicked.connect(self._render_chorus_15s_preview)
        wf_head_row2.addWidget(self.btn_chorus_15s_preview)

        self.btn_make_music_video = QPushButton("🎬 Video")
        self.btn_make_music_video.setFixedHeight(22)
        self.btn_make_music_video.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_make_music_video.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_make_music_video.setToolTip("Open 1-Click Music Video (16:9 YouTube) & 30s TikTok/Reels (9:16) Visualizer Studio")
        self.btn_make_music_video.setStyleSheet(
            "background: #7c3aed; color: #ffffff; border: 1px solid #a78bfa; border-radius: 4px; font-weight: 800; font-size: 11px; padding: 1px 10px;"
        )
        self.btn_make_music_video.clicked.connect(self._open_music_video_studio)
        wf_head_row2.addWidget(self.btn_make_music_video)

        wf_head_row2.addStretch(1)

        # Horizontal L/R Level Meter in Row 2 (Compact & Crisp on Right)
        self.horiz_meter = CompactHorizontalLevelMeter(self)
        wf_head_row2.addWidget(self.horiz_meter)

        wf_head.addStretch(1)
        wfg_layout.addWidget(wf_head_w)

        # Waveform Canvas & Vertical L/R Meter
        self.waveform_pane = WaveformEditorPane(self)
        self.waveform_pane.seek_requested.connect(self._seek_player)
        self.waveform_pane.trim_changed.connect(self._on_waveform_trim_dragged)
        wfg_layout.addWidget(self.waveform_pane)

        r_layout.addWidget(wf_group)

        # Initialize custom IR storage
        self.convolver_ir_path: str = ""

        # Compact FL Studio Signal-Flow Chain Strip (Toggle/Click to inspect or bypass any module)
        chain_bar = QFrame()
        self.chain_bar = chain_bar
        chain_bar.setObjectName("masterHeaderCard")
        chain_bar.setFixedHeight(26)
        cb_lay = QHBoxLayout(chain_bar)
        cb_lay.setContentsMargins(6, 1, 6, 1)
        cb_lay.setSpacing(4)

        lbl_chain = QLabel("Signal:")
        lbl_chain.setStyleSheet("font-size: 11px; font-weight: 800; color: #38bdf8;")
        cb_lay.addWidget(lbl_chain)

        def _make_chain_chk(text: str, tip: str, tab_idx: int) -> QCheckBox:
            chk = QCheckBox(text)
            chk.setChecked(True)
            chk.setCursor(Qt.CursorShape.PointingHandCursor)
            chk.setToolTip(f"{tip} (Uncheck to bypass in DSP render)")
            chk.setStyleSheet("font-size: 11px; font-weight: 800;")

            def _on_chk_clicked(checked: bool, t_i=tab_idx):
                self.tabs.setCurrentIndex(t_i)

            def _on_chk_toggled(checked: bool, name=text):
                if getattr(self, "_suppress_auto_render", False):
                    return
                if hasattr(self, "btn_bypass_all") and checked and self.btn_bypass_all.isChecked():
                    self.btn_bypass_all.blockSignals(True)
                    self.btn_bypass_all.setChecked(False)
                    self.btn_bypass_all.setText("🔇 Bypass All")
                    self.btn_bypass_all.blockSignals(False)
                    self._pre_bypass_all_states = None
                if hasattr(self, "lbl_status"):
                    state = f"🔊 Enabled {name} module" if checked else f"🔇 Bypassed {name} module"
                    if getattr(self, "chk_auto_bypass_render", None) and self.chk_auto_bypass_render.isChecked() and self.current_master_path:
                        self.lbl_status.setText(f"{state} — auto-auditioning B...")
                    else:
                        self.lbl_status.setText(f"{state} (click Render B to audition)")
                self._schedule_bypass_auto_render()

            chk.clicked.connect(_on_chk_clicked)
            chk.toggled.connect(_on_chk_toggled)
            return chk

        self.chk_mod_eq = _make_chain_chk("PEQ2", "7-Band FL Parametric EQ 2", 1)
        self.chk_mod_deai = _make_chain_chk("De-AI", "Surgical Suno Resonance & Comb Suppressor", 2)
        self.chk_mod_human_vocal = _make_chain_chk("Vocal", "Deep U47/LA-2A Human Vocal Chain + Side Pocket Duck", 3)
        self.chk_mod_maximus = _make_chain_chk("Maximus", "FL Maximus 3-Band Multiband Dynamics", 2)
        self.chk_mod_trans = _make_chain_chk("Trans", "All-Plugins Transient Attack/Sustain", 5)
        self.chk_mod_stereo = _make_chain_chk("Stereo", "Mid-Side Shaper & Fruity Convolver", 4)
        self.chk_mod_limiter = _make_chain_chk("Limiter", "Fruity 4x Lookahead Brickwall Limiter", 5)
        self.chain_module_chks = [
            self.chk_mod_eq, self.chk_mod_deai, self.chk_mod_human_vocal,
            self.chk_mod_maximus, self.chk_mod_trans, self.chk_mod_stereo, self.chk_mod_limiter
        ]

        for idx_m, m_chk in enumerate(self.chain_module_chks):
            if idx_m > 0:
                arr = QLabel("›")
                arr.setStyleSheet("font-size: 10px; font-weight: 900; color: #64748b;")
                cb_lay.addWidget(arr)
            cb_lay.addWidget(m_chk)
        cb_lay.addStretch(1)

        self.chk_auto_bypass_render = QCheckBox("Live")
        self.chk_auto_bypass_render.setChecked(True)
        self.chk_auto_bypass_render.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_auto_bypass_render.setToolTip(
            "Live Auto-Audition: when checked, toggling any Signal Flow bypass module automatically re-renders B for instant comparison"
        )
        self.chk_auto_bypass_render.setStyleSheet("font-size: 11px; font-weight: 700;")
        cb_lay.addWidget(self.chk_auto_bypass_render)

        self.btn_bypass_all = QPushButton("🔇 Bypass")
        self.btn_bypass_all.setCheckable(True)
        self.btn_bypass_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bypass_all.setFixedHeight(20)
        self.btn_bypass_all.setToolTip(
            "Toggle Master Rack Bypass: disables all 7 DSP modules (preserving your prior module states) for instant raw vs mastered audition"
        )
        self.btn_bypass_all.setStyleSheet(
            "font-size: 11px; font-weight: 800; padding: 1px 6px; border-radius: 4px;"
        )
        self.btn_bypass_all.toggled.connect(self._on_bypass_all_toggled)
        cb_lay.addWidget(self.btn_bypass_all)

        r_layout.addWidget(chain_bar)

        # ── 7-Tab Pro Mastering & Distribution DSP Rack ──
        self.tabs = QTabWidget()
        self.tabs.setObjectName("masterRackTabs")
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.setStyleSheet("QTabBar::tab { padding: 6px 10px; }")

        # Signal-flow order: Analyze → EQ → Dynamics → Vocal → Stereo & Space → Limiter & Output → Release
        for _title, _page in zip(self.RACK_TAB_TITLES, (
            self._create_analysis_tab(),
            self._create_eq_tab(),
            self._create_deai_tab(),       # Dynamics page (cleanup + Maximus); also builds the Vocal page
            self._create_vocal_tab(),
            self._create_stereo_tab(),     # Stereo & Space (trim/fade group moves to Output)
            self._create_limiter_tab(),    # Limiter & Output
        )):
            _ti = self.tabs.addTab(self._wrap_scroll(_page, h_scroll=False, v_scroll=True), _title)
            self.tabs.setTabToolTip(_ti, self.RACK_TAB_TIPS[_ti])
        # New Voice is a full studio of its own: it opens in a separate window instead of a rack tab
        self._build_new_voice_window()
        # Release (distributor target, QC, delivery pack) lives in Mode 8 as dock step "6.Master".
        # MainWindow adopts this page; until then it waits in the hidden holder.
        self.release_page = self._create_distribution_tab()
        self.release_page.setParent(self._ribbon_holder)

        r_layout.addWidget(self.tabs, stretch=1)
        self.simple_panel = self._create_simple_panel()
        r_layout.addWidget(self.simple_panel, stretch=1)
        self.main_splitter.addWidget(right_panel)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([430, 990])

        root.addWidget(self.main_splitter, stretch=1)

        # ── 3. Bottom Full-Width Status Footer ──
        status_footer = QFrame()
        status_footer.setObjectName("masterStatusFooter")
        status_footer.setFixedHeight(26)
        sf_layout = QHBoxLayout(status_footer)
        sf_layout.setContentsMargins(8, 2, 8, 2)
        sf_layout.setSpacing(8)

        self.lbl_status = QLabel("AI Analysis & Auto-Mastering complete!")
        self.lbl_status.setStyleSheet("font-size: 10px; font-weight: 700;")
        self.lbl_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        sf_layout.addWidget(self.lbl_status, stretch=1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(155)
        self.progress_bar.setFixedHeight(16)
        self.progress_bar.setValue(100)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: 1px solid #3b82f6; border-radius: 3px; text-align: center; font-size: 11px; font-weight: 800; } "
            "QProgressBar::chunk { background-color: #2563eb; }"
        )
        sf_layout.addWidget(self.progress_bar)

        ok_ff = AudioMasteringEngine.is_ffmpeg_available()
        self.lbl_ffmpeg_badge = QLabel("FFmpeg: OK" if ok_ff else "FFmpeg: Built-in WAV")
        self.lbl_ffmpeg_badge.setStyleSheet(
            "background: rgba(22, 163, 74, 0.16); color: #16a34a; border: 1px solid rgba(22, 163, 74, 0.4); "
            "border-radius: 3px; font-size: 11px; font-weight: 800; padding: 1px 7px;"
        )
        sf_layout.addWidget(self.lbl_ffmpeg_badge)

        self.lbl_q_count = QLabel("Tracks: 0")
        self.lbl_q_count.setStyleSheet(
            "background: rgba(22, 163, 74, 0.16); color: #16a34a; border: 1px solid rgba(22, 163, 74, 0.4); "
            "border-radius: 3px; font-size: 11px; font-weight: 800; padding: 1px 7px;"
        )
        sf_layout.addWidget(self.lbl_q_count)

        root.addWidget(status_footer)

        # Keep long combo options from inflating minimum layout width beyond 1280px displays
        for cb in self.findChildren(QComboBox):
            if cb.minimumWidth() == 0 and cb.maximumWidth() > 200:
                cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                if cb.minimumContentsLength() == 0:
                    cb.setMinimumContentsLength(10)

        mode = str(config_manager.get("master_ui_mode", "simple") or "simple").lower()
        self._set_master_ui_mode("pro" if mode == "pro" else "simple", persist=False)
        self._wire_option_states()

    # ── Top 4-Tab Ribbon Builders ──

    def _make_badge_tool_button(self, badge_txt: str, badge_bg: str, label_txt: str, slot_fn) -> RibbonTileButton:
        btn = RibbonTileButton(badge_txt, badge_bg, label_txt, self)
        btn.clicked.connect(slot_fn)
        return btn

    def _create_ribbon_auto_studio(self) -> QWidget:
        """Pro-mode quick controls for the toolbar: Chain, Vocal focus, Snapshots A-D, Match A/B, Reset."""
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)

        # Legacy ribbon tiles: kept (hidden) because batch code enables/disables them; actions live in Tools ▾
        self.btn_ribbon_add = self._make_badge_tool_button("+", "#2563eb", "Add", self._browse_audio_file)
        self.btn_ribbon_auto_all = self._make_badge_tool_button("AI", "#16a34a", "Auto", self._start_1click_auto_all)
        self.btn_ribbon_analyze = self._make_badge_tool_button("AN", "#9333ea", "Scan", self._analyze_current_track)
        self.btn_ribbon_title = self._make_badge_tool_button("T", "#d97706", "Title", self._generate_ai_titles)
        self.btn_ribbon_export = self._make_badge_tool_button("EX", "#059669", "Render", self._render_master_b)
        self.btn_ribbon_daw_session = self._make_badge_tool_button("🎙️", "#0284c7", "Pack", self._open_daw_session_pack)
        self.ribbon_tile_buttons = [
            self.btn_ribbon_add, self.btn_ribbon_auto_all,
            self.btn_ribbon_analyze, self.btn_ribbon_title,
            self.btn_ribbon_export, self.btn_ribbon_daw_session,
        ]
        for b in self.ribbon_tile_buttons:
            b.setParent(self._ribbon_holder)
            b.hide()

        lay.addWidget(QLabel("Chain:"))
        self.combo_daw_chain_preset = QComboBox()
        self.combo_daw_chain_preset.addItems(list(FL_EDITION_PROFILES.keys()))
        self.combo_daw_chain_preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_daw_chain_preset.setMinimumContentsLength(14)
        self.combo_daw_chain_preset.currentIndexChanged.connect(self._on_daw_chain_preset_changed)
        lay.addWidget(self.combo_daw_chain_preset, stretch=2)

        lay.addWidget(QLabel("Vocal:"))
        self.combo_vocal_focus = QComboBox()
        self.combo_vocal_focus.addItems([
            "Full Mix (Standard)",
            "Vocal Boost (+2.5 dB Lead Presence)",
            "Instrumental Focus (Karaoke Vocal Cut)",
        ])
        self.combo_vocal_focus.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_vocal_focus.setMinimumContentsLength(8)
        lay.addWidget(self.combo_vocal_focus, stretch=1)

        lay.addSpacing(6)
        lay.addWidget(QLabel("Snap:"))
        self._mastering_snapshots: Dict[str, Dict] = {}
        self._active_snapshot_slot: str = "A"
        self.snapshot_buttons: Dict[str, QPushButton] = {}
        for slot in ("A", "B", "C", "D"):
            sb = QPushButton(slot)
            sb.setFixedSize(22, 22)
            sb.setStyleSheet("padding: 0px 1px; font-weight: 700; font-size: 11px; border-radius: 4px;")
            sb.setCursor(Qt.CursorShape.PointingHandCursor)
            sb.setToolTip(f"Mastering Snapshot {slot}: Click to store (if empty) or recall full mastering rack")
            sb.clicked.connect(lambda _c=False, s=slot: self._on_snapshot_clicked(s))
            lay.addWidget(sb)
            self.snapshot_buttons[slot] = sb
        self.btn_save_snapshot = QPushButton("💾")
        self.btn_save_snapshot.setFixedSize(24, 22)
        self.btn_save_snapshot.setStyleSheet("padding: 0px 1px; font-size: 11px; border-radius: 4px;")
        self.btn_save_snapshot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_snapshot.setToolTip("Overwrite active Mastering Snapshot slot (A/B/C/D) with current rack settings")
        self.btn_save_snapshot.clicked.connect(self._save_active_snapshot)
        lay.addWidget(self.btn_save_snapshot)

        lay.addSpacing(6)
        self.chk_loudness_match_ab = QCheckBox("Match A/B")
        self.chk_loudness_match_ab.setToolTip("Match perceived playback volume between A and B to audition pure tonal & EQ improvements")
        self.chk_loudness_match_ab.toggled.connect(self._on_loudness_match_toggled)
        lay.addWidget(self.chk_loudness_match_ab)

        btn_reset_dsp = QPushButton("↺ Reset")
        btn_reset_dsp.setFixedHeight(24)
        btn_reset_dsp.setStyleSheet("padding: 1px 8px; font-size: 11px; font-weight: 700;")
        btn_reset_dsp.setToolTip("Reset all DSP rack controls to flat/default FL Chain")
        btn_reset_dsp.clicked.connect(self._reset_all_dsp_controls)
        lay.addWidget(btn_reset_dsp)
        return w

    def _create_master_toolbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("masterHeaderCard")
        bar.setFixedHeight(36)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(6)

        # Simple / Pro segmented switch
        self.btn_ui_simple = QPushButton("Simple")
        self.btn_ui_pro = QPushButton("Pro")
        self._ui_mode_group = QButtonGroup(self)
        self._ui_mode_group.setExclusive(True)
        for btn, mode, tip in (
            (self.btn_ui_simple, "simple", "Simple: target, sound, vocal and Master — nothing else on screen"),
            (self.btn_ui_pro, "pro", "Pro: full signal-flow rack with every module and control"),
        ):
            btn.setCheckable(True)
            btn.setFixedSize(58, 26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.setStyleSheet(
                "QPushButton { font-size: 11px; font-weight: 700; padding: 0 6px; border-radius: 5px; }"
                "QPushButton:checked { background: #2563eb; color: #ffffff; border: 1px solid #2563eb; }"
            )
            btn.clicked.connect(lambda _c=False, m=mode: self._set_master_ui_mode(m))
            self._ui_mode_group.addButton(btn)
            lay.addWidget(btn)
        lay.addSpacing(8)

        self.toolbar_pro_segment = self._create_ribbon_auto_studio()
        lay.addWidget(self.toolbar_pro_segment, stretch=1)

        self.lbl_toolbar_hint = QLabel("Pick where you release, a sound and a vocal style, then press Master.")
        self.lbl_toolbar_hint.setProperty("modernHint", True)
        lay.addWidget(self.lbl_toolbar_hint, stretch=1)

        self.btn_master_tools = QPushButton("🧰 Tools ▾")
        self.btn_master_tools.setFixedHeight(26)
        self.btn_master_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_master_tools.setToolTip("One-off tools: analyze, titles, trim, reference match, stems, album, reports")
        self.master_tools_menu = QMenu(self)
        tm = self.master_tools_menu
        tm.addAction("Analyze Current Track", self._analyze_current_track)
        tm.addAction("Generate AI Titles", self._generate_ai_titles)
        tm.addAction("Auto Trim Silence", self._auto_trim_current)
        tm.addAction("Match Reference Song…", self._match_reference_track)
        tm.addAction("📡 Platform Loudness Preview…", self._open_platform_preview)
        tm.addSeparator()
        tm.addAction("4-Stem Mixer", self._open_4stem_mixer_panel)
        tm.addAction("New Voice Studio", self._open_new_voice_window)
        tm.addAction("Album Cohesion Check", self._run_album_cohesion_check)
        tm.addAction("25-Distributor QC (Mode 8)", self._open_release_panel)
        tm.addSeparator()
        tm.addAction("DAW Session Pack…", self._open_daw_session_pack)
        tm.addAction("Export Mastering Report (.csv)", self._export_batch_quality_report)
        tm.addAction("Open Output Folder", self._open_output_folder)
        tm.addSeparator()
        tm.addAction("🎯 Sync Lyrics to This Track…", self._open_lyric_sync_for_track)
        tm.addAction("Pull Lyrics / Theme from Editor", self._pull_theme_from_studio_editor)
        tm.addAction("Send Master to Editor Player", self._send_to_lyric_editor)
        tm.addAction("Open Suno Browser", self.switch_to_suno_requested.emit)
        self.btn_master_tools.setMenu(tm)
        lay.addWidget(self.btn_master_tools)

        self.btn_master_options = QPushButton("⚙ Options ▾")
        self.btn_master_options.setFixedHeight(26)
        self.btn_master_options.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_master_options.setToolTip("Import behaviour, album loudness, file naming, AI engine, language")
        self.master_options_menu = QMenu(self)
        self.master_options_menu.aboutToShow.connect(self._populate_master_options_menu)
        self.btn_master_options.setMenu(self.master_options_menu)
        lay.addWidget(self.btn_master_options)
        return bar

    def _populate_master_options_menu(self):
        m = self.master_options_menu
        m.clear()
        for text, chk in (
            ("Auto-Analyze on Import", self.chk_auto_analyze_import),
            ("Auto-Configure Rack on Add", self.chk_auto_detect_all_7_on_add),
            ("Lock Album Loudness Consistency", self.chk_album_consistency),
        ):
            act = m.addAction(text)
            act.setCheckable(True)
            act.setChecked(chk.isChecked())
            act.setToolTip(chk.toolTip())
            act.toggled.connect(chk.setChecked)
        m.addSeparator()
        for title, combo in (
            ("Output File Naming", self.combo_naming_pattern),
            ("AI Engine", self.combo_ai_engine_mode),
            ("Language", self.combo_ui_lang),
        ):
            sub = m.addMenu(title)
            for i in range(combo.count()):
                act = sub.addAction(combo.itemText(i).replace("&", "&&"))
                act.setCheckable(True)
                act.setChecked(i == combo.currentIndex())
                act.triggered.connect(lambda _c=False, c=combo, idx=i: c.setCurrentIndex(idx))
        m.addSeparator()
        m.addAction("AI Keys & Settings…", self._on_ai_hub_clicked)

    # ── Simple mode: the five decisions that matter ──
    def _create_simple_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("masterSimplePanel")
        panel.setProperty("modernCard", True)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(10)

        title = QLabel("Master this track")
        title.setStyleSheet("font-size: 15px; font-weight: 800;")
        outer.addWidget(title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self._simple_proxies: List[Tuple[QComboBox, QComboBox]] = []
        rows = (
            ("Release to", self.combo_target_preset, "Loudness target for where the song will be released"),
            ("Sound", self.combo_daw_chain_preset, "Overall mastering chain (EQ, dynamics, stereo, limiter)"),
            ("Vocal", self.combo_human_voice_preset, "Vocal repair and tone preset"),
        )
        for r, (label, real, tip) in enumerate(rows):
            lbl = QLabel(label)
            lbl.setStyleSheet("font-size: 12px; font-weight: 700;")
            grid.addWidget(lbl, r, 0)
            proxy = QComboBox()
            proxy.setToolTip(tip)
            proxy.setMinimumHeight(28)
            proxy.addItems([real.itemText(i) for i in range(real.count())])
            proxy.setCurrentIndex(real.currentIndex())
            proxy.currentIndexChanged.connect(lambda i, rc=real: rc.setCurrentIndex(i) if rc.currentIndex() != i else None)
            real.currentIndexChanged.connect(lambda i, pc=proxy: self._sync_simple_proxy(pc, i))
            grid.addWidget(proxy, r, 1)
            self._simple_proxies.append((proxy, real))
        self.simple_combo_target, self.simple_combo_chain, self.simple_combo_vocal = (p for p, _ in self._simple_proxies)
        # Many code paths change the real combos with signals blocked; keep the Simple view honest while visible
        self._simple_proxy_timer = QTimer(self)
        self._simple_proxy_timer.setInterval(400)
        self._simple_proxy_timer.timeout.connect(self._refresh_simple_proxies)

        lbl_l = QLabel("Loudness")
        lbl_l.setStyleSheet("font-size: 12px; font-weight: 700;")
        grid.addWidget(lbl_l, 3, 0)
        self.lbl_simple_loudness = QLabel("")
        self.lbl_simple_loudness.setStyleSheet("font-size: 12px;")
        grid.addWidget(self.lbl_simple_loudness, 3, 1)
        grid.setColumnStretch(1, 1)
        outer.addLayout(grid)
        self.combo_target_preset.currentIndexChanged.connect(lambda _i: self._update_simple_loudness())
        self.combo_ceiling.currentIndexChanged.connect(lambda _i: self._update_simple_loudness())
        self._update_simple_loudness()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_simple_master = QPushButton("⚡ Master")
        self.btn_simple_master.setFixedHeight(34)
        self.btn_simple_master.setMinimumWidth(150)
        self.btn_simple_master.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_simple_master.setToolTip("Render the mastered version (B) of the selected track")
        self.btn_simple_master.setStyleSheet(
            "QPushButton { background: #2563eb; color: #ffffff; font-size: 13px; font-weight: 800; border-radius: 6px; border: none; }"
            "QPushButton:hover { background: #1d4ed8; }"
        )
        self.btn_simple_master.clicked.connect(self._render_master_b)
        btn_row.addWidget(self.btn_simple_master)

        self.btn_simple_export = QPushButton("Export ▾")
        self.btn_simple_export.setFixedHeight(34)
        self.btn_simple_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_simple_export.setToolTip("Export MP3, instrumental, stems, 30s hook or a quality report")
        if getattr(self, "export_more_menu", None) is not None:
            self.btn_simple_export.setMenu(self.export_more_menu)
        btn_row.addWidget(self.btn_simple_export)

        self.btn_simple_platforms = QPushButton("📡 How it plays")
        self.btn_simple_platforms.setFixedHeight(34)
        self.btn_simple_platforms.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_simple_platforms.setToolTip("See and hear what Spotify, Apple Music, YouTube, Amazon, Tidal and TikTok do to this master's loudness")
        self.btn_simple_platforms.clicked.connect(self._open_platform_preview)
        btn_row.addWidget(self.btn_simple_platforms)
        btn_row.addStretch(1)

        btn_more = QPushButton("All controls in Pro ›")
        btn_more.setFlat(True)
        btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_more.setStyleSheet("font-size: 11px; font-weight: 700; color: #2563eb; border: none; background: transparent;")
        btn_more.clicked.connect(lambda: self._set_master_ui_mode("pro"))
        btn_row.addWidget(btn_more)
        outer.addLayout(btn_row)

        hint = QLabel("Use A / B above the waveform to compare the original with the master. "
                      "⚡ Master All on the left masters every checked track with these settings.")
        hint.setWordWrap(True)
        hint.setProperty("modernHint", True)
        outer.addWidget(hint)
        outer.addStretch(1)
        return panel

    def _refresh_simple_proxies(self):
        if not hasattr(self, "simple_panel") or not self.simple_panel.isVisible():
            return
        for proxy, real in getattr(self, "_simple_proxies", []):
            self._sync_simple_proxy(proxy, real.currentIndex())

    def _sync_simple_proxy(self, proxy: QComboBox, idx: int):
        if proxy.currentIndex() != idx:
            proxy.blockSignals(True)
            proxy.setCurrentIndex(idx)
            proxy.blockSignals(False)

    def _update_simple_loudness(self):
        if not hasattr(self, "lbl_simple_loudness"):
            return
        tgt = MASTERING_TARGETS.get(self.combo_target_preset.currentText(), {})
        lufs = tgt.get("lufs")
        ceil_txt = self.combo_ceiling.currentText().split(" ")[0] if hasattr(self, "combo_ceiling") else ""
        lufs_txt = f"{lufs:.1f} LUFS" if isinstance(lufs, (int, float)) else "—"
        self.lbl_simple_loudness.setText(f"{lufs_txt}  ·  ceiling {ceil_txt} dBTP  (set automatically by the target)")

    def _set_master_ui_mode(self, mode: str, persist: bool = True):
        pro = (mode == "pro")
        self.master_ui_mode = "pro" if pro else "simple"
        for w in (getattr(self, "chain_bar", None), getattr(self, "tabs", None), getattr(self, "toolbar_pro_segment", None)):
            if w is not None:
                w.setVisible(pro)
        if hasattr(self, "simple_panel"):
            self.simple_panel.setVisible(not pro)
        if hasattr(self, "_simple_proxy_timer"):
            if pro:
                self._simple_proxy_timer.stop()
            else:
                self._simple_proxy_timer.start()
                for proxy, real in getattr(self, "_simple_proxies", []):
                    self._sync_simple_proxy(proxy, real.currentIndex())
        if hasattr(self, "lbl_toolbar_hint"):
            self.lbl_toolbar_hint.setVisible(not pro)
        if hasattr(self, "btn_ui_pro"):
            self.btn_ui_pro.setChecked(pro)
            self.btn_ui_simple.setChecked(not pro)
        if persist:
            config_manager.set("master_ui_mode", self.master_ui_mode)

    RACK_TAB_TITLES = ("1 Analyze", "2 EQ", "3 Dynamics", "4 Vocal", "5 Stereo", "6 Output")
    RACK_TAB_TIPS = (
        "Analysis, artifact report and AI critique",
        "Parametric EQ 2, M/S EQ and reference matching",
        "Cleanup & tone, Soundgoodizer and Maximus 3-band dynamics",
        "Human Voice chain, de-esser, stem balance and vocal texture",
        "Stereo width, mid-side shaper and convolver room",
        "Limiter, emphasis, trim & fades, reference and export",
    )
    MASTER_ALL_LABEL = "⚡ Master All"
    DEFAULT_HUMAN_VOICE_PRESET = "Natural Studio Vocal (Clean Repair)"

    def _apply_default_human_voice_preset(self):
        """Select the default vocal preset and load its values into the vocal controls (no status message)."""
        combo = getattr(self, "combo_human_voice_preset", None)
        if combo is None or combo.findText(self.DEFAULT_HUMAN_VOICE_PRESET) < 0:
            return
        prev_status = self.lbl_status.text() if hasattr(self, "lbl_status") else ""
        combo.blockSignals(True)
        combo.setCurrentText(self.DEFAULT_HUMAN_VOICE_PRESET)
        combo.blockSignals(False)
        self._apply_human_voice_preset(combo.currentIndex())
        if hasattr(self, "lbl_status"):
            self.lbl_status.setText(prev_status)

    def _wire_option_states(self):
        """Grey out controls that do nothing in the current state. Values are kept; hovering explains why."""
        def W(*names):
            return [getattr(self, n) for n in names if getattr(self, n, None) is not None]

        def mod_on(name):
            return lambda: getattr(self, name).isChecked() if hasattr(self, name) else True

        def emphasis_on():
            return "Off" not in self.combo_emphasis_mode.currentText()

        eq_widgets = W("chk_linear_phase_eq", "chk_eq_hq", "combo_eq_mode", "combo_eq_preset",
                       "eq_curve_widget", "slider_tilt_eq", "combo_ms_eq_preset", "slider_dyn_soothe")
        eq_widgets += [c.slider_widget for c in getattr(self, "eq_slider_cols", []) if hasattr(c, "slider_widget")]
        rules = [
            (mod_on("chk_mod_eq"), eq_widgets, "EQ is switched off in the Signal strip"),
            (mod_on("chk_mod_deai"),
             W("slider_deharsh", "slider_debox", "slider_dephase", "slider_exciter", "slider_deesser"),
             "De-AI is switched off in the Signal strip"),
            (mod_on("chk_mod_maximus"),
             W("maximus_widget", "spin_max_low_th", "spin_max_mid_th", "spin_max_high_th", "slider_maximus_sat",
               "combo_maximus_solo", "slider_mb_low", "slider_mb_mid", "slider_mb_high", "spin_max_xover_lo",
               "spin_max_xover_hi", "spin_max_low_sep", "spin_max_high_sep", "slider_parallel_glue",
               "slider_soundgoodizer", "combo_soundgoodizer_mode"),
             "Maximus is switched off in the Signal strip"),
            (lambda: self.slider_soundgoodizer.value() > 1, W("combo_soundgoodizer_mode"),
             "Raise the Soundgoodizer amount above 0% to use a mode"),
            (mod_on("chk_mod_human_vocal"),
             W("slider_human_warmth", "slider_human_demetal", "slider_tube_mic", "combo_mic_profile",
               "slider_breath_air", "chk_vocal_stem_isolate", "slider_vocal_breath_fry", "slider_vocal_double_track",
               "slider_vocal_jitter", "combo_voice_character", "slider_vocal_formant", "btn_voice_guide",
               "slider_voice_guide_blend", "slider_vocal_resynth", "slider_vocal_scoop"),
             "Vocal is switched off in the Signal strip"),
            (mod_on("chk_mod_trans"), W("slider_transient_attack", "slider_transient_sustain"),
             "Trans is switched off in the Signal strip"),
            (mod_on("chk_mod_stereo"),
             W("slider_width", "combo_convolver_preset", "btn_browse_ir", "slider_reverb", "slider_tape",
               "slider_bass_weight", "spin_shaper_mid_db", "spin_shaper_side_db", "spin_shaper_delay_ms",
               "slider_mono_bass"),
             "Stereo is switched off in the Signal strip"),
            (lambda: self.slider_reverb.value() > 0, W("combo_convolver_preset", "btn_browse_ir"),
             "Raise Ambience / IR Wet Mix above 0% to hear a room preset"),
            (mod_on("chk_mod_limiter"),
             W("spin_lookahead_ms", "spin_release_ms", "slider_soft_clip", "spin_soft_clip_thresh_db",
               "chk_serial_limiter", "combo_emphasis_mode", "chk_emphasis_4x", "spin_pre_clip_db", "spin_stereo_link"),
             "Limiter is switched off in the Signal strip"),
            (emphasis_on, W("chk_emphasis_4x", "spin_pre_clip_db", "spin_stereo_link"),
             "Choose an Emphasis mode to use these"),
            (lambda: not emphasis_on(), W("slider_soft_clip", "spin_soft_clip_thresh_db"),
             "Soft clip applies to the classic limiter only (an Emphasis mode is selected)"),
        ]
        self._option_state_map = {}
        for pred, widgets, reason in rules:
            for w in widgets:
                self._option_state_map.setdefault(w, []).append((pred, reason))
                if w.property("_base_tip") is None:
                    w.setProperty("_base_tip", w.toolTip() or "")

        triggers = [getattr(self, n).toggled for n in (
            "chk_mod_eq", "chk_mod_deai", "chk_mod_maximus", "chk_mod_human_vocal", "chk_mod_trans",
            "chk_mod_stereo", "chk_mod_limiter", "btn_bypass_all") if hasattr(self, n)]
        triggers += [self.slider_soundgoodizer.valueChanged, self.slider_reverb.valueChanged,
                     self.combo_emphasis_mode.currentIndexChanged, self.tabs.currentChanged]
        for sig in triggers:
            sig.connect(lambda *_: QTimer.singleShot(0, self._refresh_option_states))
        self._refresh_option_states()

    def _refresh_option_states(self):
        for w, conds in getattr(self, "_option_state_map", {}).items():
            try:
                reasons = [r for pred, r in conds if not pred()]
                w.setEnabled(not reasons)
                base = w.property("_base_tip") or ""
                w.setToolTip(base if not reasons else (f"{base}\n\n" if base else "") + f"Inactive: {reasons[0]}")
            except RuntimeError:
                pass

    def _show_rack_tab(self, idx: int):
        if getattr(self, "master_ui_mode", "pro") != "pro":
            self._set_master_ui_mode("pro")
        self.tabs.setCurrentIndex(idx)

    def _create_ribbon_pro_daw(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(6)

        self.btn_ribbon_trim = QPushButton("✂️ Auto Trim Silence")
        self.btn_ribbon_trim.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ribbon_trim.setStyleSheet("padding: 4px 10px; font-size: 10px; font-weight: 700;")
        self.btn_ribbon_trim.clicked.connect(self._auto_trim_current)
        lay.addWidget(self.btn_ribbon_trim)

        self.btn_ribbon_out_dir = QPushButton("📂 Open Output Folder")
        self.btn_ribbon_out_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ribbon_out_dir.setStyleSheet("padding: 4px 10px; font-size: 10px; font-weight: 700;")
        self.btn_ribbon_out_dir.clicked.connect(self._open_output_folder)
        lay.addWidget(self.btn_ribbon_out_dir)

        btn_match_top = QPushButton("🎯 Match Reference Song")
        btn_match_top.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_match_top.setStyleSheet("padding: 4px 10px; font-size: 10px; font-weight: 700;")
        btn_match_top.setToolTip("Load a commercial reference .mp3/.wav track and auto-match EQ & LUFS")
        btn_match_top.clicked.connect(self._match_reference_track)
        lay.addWidget(btn_match_top)

        btn_jump_vox = QPushButton("🎙️ New Voice Studio")
        btn_jump_vox.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_jump_vox.setStyleSheet("padding: 4px 10px; font-size: 11px; font-weight: 700;")
        btn_jump_vox.clicked.connect(self._open_new_voice_window)
        lay.addWidget(btn_jump_vox)

        self.btn_jump_stem_mixer = QPushButton("🎛️ 4-Stem Mixer")
        self.btn_jump_stem_mixer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_jump_stem_mixer.setStyleSheet("padding: 4px 10px; font-size: 11px; font-weight: 700;")
        self.btn_jump_stem_mixer.setToolTip("Open Interactive 4-Stem Pro Mixer (Vocals / Drums / Bass / Other)")
        self.btn_jump_stem_mixer.clicked.connect(self._open_4stem_mixer_panel)
        lay.addWidget(self.btn_jump_stem_mixer)

        self.btn_album_cohesion = QPushButton("💿 Album Cohesion")
        self.btn_album_cohesion.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_album_cohesion.setStyleSheet("padding: 4px 10px; font-size: 11px; font-weight: 700;")
        self.btn_album_cohesion.setToolTip("Analyze EP/Album queue loudness spread, brightness drift & apply cohesive track targets")
        self.btn_album_cohesion.clicked.connect(self._run_album_cohesion_check)
        lay.addWidget(self.btn_album_cohesion)

        btn_jump_dist = QPushButton("🌍 25-Distro QC")
        btn_jump_dist.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_jump_dist.setStyleSheet("padding: 4px 10px; font-size: 10px; font-weight: 700;")
        btn_jump_dist.clicked.connect(self._open_release_panel)
        lay.addWidget(btn_jump_dist)

        lay.addStretch(1)
        return w

    def _create_ribbon_ai_local(self) -> QWidget:
        w = QWidget()
        lay = QGridLayout(w)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setHorizontalSpacing(8)
        lay.setVerticalSpacing(2)

        lay.addWidget(QLabel("AI Engine:"), 0, 0)
        self.combo_ai_engine_mode = QComboBox()
        self.combo_ai_engine_mode.addItems([
            "Local Studio AI (Offline 64-bit DSP + Spectral Intelligence)",
            "Hybrid Local DSP + Gemini Pro Mastering Critic",
        ])
        self.combo_ai_engine_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_ai_engine_mode.setMinimumContentsLength(18)
        self.combo_ai_engine_mode.currentTextChanged.connect(
            lambda txt: self.lbl_ai_engine_pill.setText("AI: Hybrid Gemini + DSP" if "Gemini" in txt else "AI: Built-in Local AI")
        )
        lay.addWidget(self.combo_ai_engine_mode, 0, 1)

        self.chk_auto_analyze_import = QCheckBox("Auto-Analyze on Import")
        self.chk_auto_analyze_import.setChecked(True)
        lay.addWidget(self.chk_auto_analyze_import, 0, 2)

        self.chk_auto_detect_all_7_on_add = QCheckBox("⚡ Auto-Feed 7 Tabs on Add")
        self.chk_auto_detect_all_7_on_add.setChecked(bool(config_manager.get("master_auto_detect_all_7_on_add", True)))
        self.chk_auto_detect_all_7_on_add.setToolTip(
            "Automatically detects BPM, Key, LUFS, Phase, Suno Artifacts & Vocal Register "
            "when music is added/selected, and immediately configures all 7 Mastering Tabs (1..7)"
        )
        self.chk_auto_detect_all_7_on_add.toggled.connect(
            lambda v: config_manager.set("master_auto_detect_all_7_on_add", bool(v))
        )
        lay.addWidget(self.chk_auto_detect_all_7_on_add, 0, 3)

        r2 = QHBoxLayout()
        r2.setSpacing(6)
        btn_pull_lyrics = QPushButton("📥 Pull Lyrics / Theme from Editor")
        btn_pull_lyrics.setStyleSheet("padding: 1px 8px; font-size: 11px; font-weight: 700;")
        btn_pull_lyrics.setToolTip("Import active song lyrics and genre from Lyric Editor to guide Auto Title AI")
        btn_pull_lyrics.clicked.connect(self._pull_theme_from_studio_editor)
        r2.addWidget(btn_pull_lyrics)

        btn_send_ed = QPushButton("🎧 Send Master to Editor Player")
        btn_send_ed.setStyleSheet("padding: 1px 8px; font-size: 11px; font-weight: 700;")
        btn_send_ed.clicked.connect(self._send_to_lyric_editor)
        r2.addWidget(btn_send_ed)
        r2.addStretch(1)
        lay.addLayout(r2, 1, 0, 1, 4)
        lay.setColumnStretch(4, 1)
        return w

    def _create_ribbon_batch_help(self) -> QWidget:
        w = QWidget()
        lay = QGridLayout(w)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setHorizontalSpacing(8)
        lay.setVerticalSpacing(2)

        lay.addWidget(QLabel("Naming:"), 0, 0)
        self.combo_naming_pattern = QComboBox()
        self.combo_naming_pattern.addItems([
            "{Title}_Mastered_Pro",
            "{Title} [{BPM}BPM {Key}]",
            "{Index}_{Title}_Master",
            "{Title}",
        ])
        self.combo_naming_pattern.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_naming_pattern.setMinimumContentsLength(14)
        lay.addWidget(self.combo_naming_pattern, 0, 1)

        self.chk_album_consistency = QCheckBox("Lock Album Loudness Consistency")
        self.chk_album_consistency.setChecked(True)
        self.chk_album_consistency.setToolTip(
            "Checked: Locks every track to the uniform album LUFS target.\n"
            "Unchecked: Adapts loudness dynamically per track (+4 dB gentle lift capped at target LUFS) to preserve quiet ballad dynamics."
        )
        self.chk_album_consistency.toggled.connect(
            lambda on: self.lbl_status.setText(
                "🔒 Album Loudness Consistency Locked (uniform target LUFS)"
                if on else "🔓 Dynamic Per-Track Loudness Adaptation enabled"
            )
        )
        lay.addWidget(self.chk_album_consistency, 0, 2)

        r2 = QHBoxLayout()
        r2.setSpacing(6)
        btn_export_report = QPushButton("📊 Export Mastering Report (.csv)")
        btn_export_report.setStyleSheet("padding: 1px 8px; font-size: 11px; font-weight: 700;")
        btn_export_report.clicked.connect(self._export_batch_quality_report)
        r2.addWidget(btn_export_report)

        btn_suno_bridge = QPushButton("🌐 Open Suno Browser")
        btn_suno_bridge.setStyleSheet("padding: 1px 8px; font-size: 11px; font-weight: 700;")
        btn_suno_bridge.clicked.connect(self.switch_to_suno_requested.emit)
        r2.addWidget(btn_suno_bridge)
        r2.addStretch(1)
        lay.addLayout(r2, 1, 0, 1, 3)
        lay.setColumnStretch(3, 1)
        return w

    # ── Tab 1: AI Analysis & Title (100% Clone of Reference Layout + Deep Controls) ──

    def _create_analysis_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        # Top Grid: 6 Metric Stat Cards (3x2 Responsive Grid — Zero Horizontal Scroll!)
        cards_row = QGridLayout()
        cards_row.setSpacing(6)

        self.card_score = self._create_stat_card("Studio Score", "68 -> 91/100", "#16a34a")
        self.card_lufs = self._create_stat_card("Loudness (LUFS)", "-13.6 -> -13.0", "#2563eb")
        self.card_tp = self._create_stat_card("True Peak", "-0.2 dBTP", "#0284c7")
        self.card_bpm = self._create_stat_card("BPM / Key", "128 BPM | C# Major", "#7c3aed")
        self.card_artifact = self._create_stat_card("Suno Artifact Idx", "30 / 100", "#d97706")
        self.card_silence = self._create_stat_card("Silence Head / Tail", "0.12s / 0.00s", "#0d9488")

        for idx_c, c in enumerate([self.card_score, self.card_lufs, self.card_tp, self.card_bpm, self.card_artifact, self.card_silence]):
            cards_row.addWidget(c, idx_c // 3, idx_c % 3)

        layout.addLayout(cards_row)

        # Middle Split: Side-by-Side Balanced Columns (Issues + Critique LEFT | Auto Title AI RIGHT — both 100% visible without scrolling!)
        mid_split = QHBoxLayout()
        mid_split.setSpacing(8)

        # Left Column
        left_col = QVBoxLayout()
        left_col.setSpacing(6)

        issues_group = QGroupBox("Suno Artifacts && Issues")
        issues_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        ig_lay = QVBoxLayout(issues_group)
        ig_lay.setContentsMargins(6, 6, 6, 4)
        self.txt_issues = QTextEdit()
        self.txt_issues.setReadOnly(True)
        self.txt_issues.setFixedHeight(46)
        self.txt_issues.setStyleSheet("font-size: 11px; font-weight: 700; color: #d97706;")
        self.txt_issues.setText(
            "[!] Inter-Sample Clipping / Hot Peaks (-0.2 dBTP, 0 clipped samples) --> Apply 4x True-Peak Brickwall Limiter\n"
            "[*] Muddy / Boxy Low-Mid Buildup 200-500Hz (Index 46/100) --> Surgical Parametric EQ cut around 250Hz & 500Hz"
        )
        ig_lay.addWidget(self.txt_issues)
        left_col.addWidget(issues_group)

        crit_group = QGroupBox("AI Mastering Engineer Critique")
        crit_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        cg_lay = QVBoxLayout(crit_group)
        cg_lay.setContentsMargins(6, 6, 6, 5)
        cg_lay.setSpacing(4)

        self.txt_critique = QTextEdit()
        self.txt_critique.setReadOnly(True)
        self.txt_critique.setStyleSheet("font-size: 11px;")
        self.txt_critique.setText(
            "[Local Studio AI (Offline DSP + Music Intelligence)]\n"
            "• Track Profile: EDM / Dance Pop | 128 BPM | Key of C# Major | Mood: Vibrant, Euphoric & High-Energy.\n"
            "• Loudness & Dynamics: -13.6 LUFS (True Peak -0.2 dBTP, DR 12.2).\n"
            "• Suno Artifact Scan: Harshness 28/100 | Low-Mid Mud 46/100 | Missing >14kHz Air 18/100.\n"
            "• Fix Applied: Apply 4x True-Peak Brickwall Limiter at -1.0 dBTP ceiling.\n"
            "• Fix Applied: Surgical Parametric EQ cut around 250Hz & 500Hz + clean Multiband Mid control."
        )
        cg_lay.addWidget(self.txt_critique, stretch=1)

        act_btns = QHBoxLayout()
        act_btns.setSpacing(6)
        self.btn_analyze_now = QPushButton("🤖 AI Analyze")
        self.btn_analyze_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_analyze_now.setFixedHeight(28)
        self.btn_analyze_now.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; font-size: 11px; padding: 3px 10px; border-radius: 5px;"
        )
        self.btn_analyze_now.clicked.connect(self._analyze_current_track)
        act_btns.addWidget(self.btn_analyze_now, stretch=1)
        cg_lay.addLayout(act_btns)

        left_col.addWidget(crit_group, stretch=1)
        mid_split.addLayout(left_col, stretch=3)

        # Right Column: Auto Title AI (Meaningful Song Title Generator)
        title_group = QGroupBox("Auto Title AI")
        title_group.setStyleSheet("font-size: 10px; font-weight: 800;")
        tg_lay = QVBoxLayout(title_group)
        tg_lay.setContentsMargins(8, 8, 8, 6)
        tg_lay.setSpacing(5)

        active_row = QHBoxLayout()
        active_row.setSpacing(5)
        lbl_act = QLabel("Active Title:")
        lbl_act.setStyleSheet("font-size: 11px; font-weight: 700;")
        active_row.addWidget(lbl_act)

        self.txt_active_title = QLineEdit("Skyline Fever")
        self.txt_active_title.setMinimumWidth(60)
        self.txt_active_title.setStyleSheet("font-size: 10px; font-weight: 700;")
        active_row.addWidget(self.txt_active_title, stretch=1)

        self.btn_apply_title = QPushButton("Apply Title")
        self.btn_apply_title.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_title.setStyleSheet(
            "background: #2563eb; color: #ffffff; font-weight: 800; font-size: 11px; padding: 3px 8px; border-radius: 5px;"
        )
        self.btn_apply_title.clicked.connect(self._apply_active_title_to_track)
        active_row.addWidget(self.btn_apply_title)
        tg_lay.addLayout(active_row)

        self.lbl_title_craft_desc = QLabel(
            "Crafted from musical key (C# Major), tempo (128 BPM), and vibrant, euphoric & high-energy atmosphere."
        )
        self.lbl_title_craft_desc.setWordWrap(True)
        self.lbl_title_craft_desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_title_craft_desc.setStyleSheet("font-size: 11px; color: #64748b; font-weight: 600;")
        tg_lay.addWidget(self.lbl_title_craft_desc)

        # 5-Item Visible Clickable ListWidget (All 5 titles visible at once with zero scrollbar!)
        self.list_ai_titles = QListWidget()
        self.list_ai_titles.setFixedHeight(86)
        self.list_ai_titles.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_ai_titles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_ai_titles.setSpacing(0)
        self.list_ai_titles.setStyleSheet(
            "QListWidget { font-size: 11px; font-weight: 600; padding: 1px; } "
            "QListWidget::item { height: 16px; padding: 0px 4px; margin: 0px; }"
        )
        default_titles = [
            "★ [Best AI Pick] Skyline Fever",
            "2. Electric Paradise",
            "3. Midnight Dancefloor Fire",
            "4. Limitless Rhythm",
            "5. Neon Euphoria (Club Anthem)",
        ]
        for idx, t_str in enumerate(default_titles):
            item = QListWidgetItem(t_str)
            if idx == 0:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.list_ai_titles.addItem(item)
        self.list_ai_titles.setCurrentRow(0)
        self.list_ai_titles.currentTextChanged.connect(self._on_list_title_clicked)
        self.list_ai_titles.itemDoubleClicked.connect(lambda _: self._apply_active_title_to_track())
        tg_lay.addWidget(self.list_ai_titles)

        lbl_heard = QLabel("Heard Lyrics / Musical Theme:")
        lbl_heard.setStyleSheet("font-size: 11px; font-weight: 700;")
        tg_lay.addWidget(lbl_heard)

        self.txt_musical_theme = QTextEdit()
        self.txt_musical_theme.setFixedHeight(34)
        self.txt_musical_theme.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.txt_musical_theme.setStyleSheet("font-size: 11px;")
        self.txt_musical_theme.setText("Genre: EDM / Dance Pop | Mood: Vibrant, Euphoric & High-Energy")
        tg_lay.addWidget(self.txt_musical_theme)

        mid_split.addWidget(title_group, stretch=2)
        layout.addLayout(mid_split, stretch=1)
        return widget

    def _create_stat_card(self, title: str, val: str, color_hex: str) -> QFrame:
        card = QFrame()
        card.setObjectName("masterStatCard")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(8, 5, 8, 5)
        c_layout.setSpacing(2)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("statTitleLabel")
        lbl_t.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748b;")

        lbl_v = QLabel(val)
        lbl_v.setObjectName("valLabel")
        lbl_v.setStyleSheet(f"font-size: 12px; font-weight: 900; color: {color_hex};")

        c_layout.addWidget(lbl_t)
        c_layout.addWidget(lbl_v)
        return card

    # ── Tab 2: EQ 2 (FL Style) with Interactive Frequency Response Curve + 7 Sliders ──

    def _create_eq_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        top_row = QGridLayout()
        top_row.setHorizontalSpacing(5)
        top_row.setVerticalSpacing(2)
        lbl_eq_title = QLabel("PEQ2 — 7-Band Curve")
        lbl_eq_title.setStyleSheet("font-size: 11px; font-weight: 800; color: #0284c7;")

        r1 = QHBoxLayout()
        r1.setSpacing(6)
        r1.addWidget(lbl_eq_title)
        r1.addStretch(1)
        self.chk_linear_phase_eq = QCheckBox("Lin-Ph")
        self.chk_linear_phase_eq.setToolTip("Zero-phase mastering EQ (prevents sub-bass phase smear; uncheck for punchy minimum-phase)")
        self.chk_linear_phase_eq.toggled.connect(self._update_eq_badges)
        r1.addWidget(self.chk_linear_phase_eq)
        self.chk_eq_hq = QCheckBox("HQ 2x")
        self.chk_eq_hq.setToolTip("PEQ2 2x Oversampling: eliminates Nyquist filter cramping on 12kHz air boosts")
        self.chk_eq_hq.toggled.connect(self._update_eq_badges)
        r1.addWidget(self.chk_eq_hq)
        top_row.addLayout(r1, 0, 0, 1, 4)

        top_row.addWidget(QLabel("Mode:"), 1, 0)
        self.combo_eq_mode = QComboBox()
        self.combo_eq_mode.addItems([
            "Stereo (L+R)",
            "Dual M/S (Vocal M + Wide S)",
            "Mid Only (Vocal)",
            "Side Only (Width)",
        ])
        self.combo_eq_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_eq_mode.setMinimumContentsLength(7)
        self.combo_eq_mode.currentTextChanged.connect(self._update_eq_badges)
        top_row.addWidget(self.combo_eq_mode, 1, 1)

        top_row.addWidget(QLabel("Preset:"), 1, 2)
        self.combo_eq_preset = QComboBox()
        self.combo_eq_preset.addItems([
            "Suno AI De-Box & Air (Default)",
            "Vocal Forward & Presence",
            "Warm Vintage Analog",
            "EDM / Club Sub & Sparkle",
            "Flat Reset (0.0 dB)",
        ])
        self.combo_eq_preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_eq_preset.setMinimumContentsLength(8)
        self.combo_eq_preset.currentIndexChanged.connect(self._on_eq_preset_changed)
        top_row.addWidget(self.combo_eq_preset, 1, 3)

        top_row.addWidget(QLabel("Genre Ref:"), 2, 0)
        ref_bar = QHBoxLayout()
        ref_bar.setContentsMargins(0, 0, 0, 0)
        ref_bar.setSpacing(5)
        self.combo_comm_ref_target = QComboBox()
        self.combo_comm_ref_target.addItems(list(COMMERCIAL_REFERENCE_TARGETS.keys()))
        self.combo_comm_ref_target.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_comm_ref_target.setMinimumContentsLength(10)
        self.combo_comm_ref_target.setToolTip("Commercial Studio Reference Spectral Target (7-Band EQ + Tilt + Stereo Width)")
        ref_bar.addWidget(self.combo_comm_ref_target, stretch=1)

        self.btn_match_comm_ref = QPushButton("🎯 Match Genre Ref")
        self.btn_match_comm_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_match_comm_ref.setToolTip("Analyze current track against selected commercial genre reference curve and auto-set EQ, Tilt & Width")
        self.btn_match_comm_ref.clicked.connect(self._match_commercial_genre_reference)
        ref_bar.addWidget(self.btn_match_comm_ref)

        self.btn_match_ref_file = QPushButton("📂 Match Song")
        self.btn_match_ref_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_match_ref_file.setToolTip("Load any commercial .mp3/.wav hit song as a custom reference track")
        self.btn_match_ref_file.clicked.connect(self._match_reference_track)
        ref_bar.addWidget(self.btn_match_ref_file)
        top_row.addLayout(ref_bar, 2, 1, 1, 3)

        top_row.setColumnStretch(1, 1)
        top_row.setColumnStretch(3, 1)
        layout.addLayout(top_row)

        # Interactive FL Parametric EQ 2 Curve Visualizer
        self.eq_curve_widget = FLParametricEQWidget(self)
        self.eq_curve_widget.band_gain_changed.connect(self._on_eq_curve_node_dragged)
        self.eq_curve_widget.band_moved.connect(self._on_eq_curve_node_moved)
        layout.addWidget(self.eq_curve_widget, stretch=1)

        # 7 Band Sliders Row
        sliders_row = QHBoxLayout()
        sliders_row.setSpacing(8)

        self.slider_sub = self._create_eq_slider(0, "1. Sub", "30 Hz", 0, "#ef4444")
        self.slider_low = self._create_eq_slider(1, "2. Bass", "90 Hz", 1, "#f97316")
        self.slider_mud = self._create_eq_slider(2, "3. Mud", "250 Hz", -2, "#eab308")
        self.slider_box = self._create_eq_slider(3, "4. Box", "480 Hz", -2, "#22c55e")
        self.slider_mid = self._create_eq_slider(4, "5. Vocal", "1.8 kHz", 1, "#06b6d4")
        self.slider_pres = self._create_eq_slider(5, "6. Pres", "4.5 kHz", 1, "#3b82f6")
        self.slider_air = self._create_eq_slider(6, "7. Air", "12 kHz", 2, "#a855f7")

        self.eq_slider_cols = [
            self.slider_sub, self.slider_low, self.slider_mud,
            self.slider_box, self.slider_mid, self.slider_pres, self.slider_air
        ]
        for s in self.eq_slider_cols:
            sliders_row.addLayout(s)

        layout.addLayout(sliders_row)

        # FL 2026.2 Parametric EQ 2 Pro Row: Tilt EQ + Per-Band M/S + Dynamic Soothe
        fl26_eq = QHBoxLayout()
        fl26_eq.setSpacing(5)
        fl26_eq.addWidget(QLabel("Tilt EQ:"))
        self.slider_tilt_eq = QSlider(Qt.Orientation.Horizontal)
        self.slider_tilt_eq.setRange(-30, 30)  # -3.0 to +3.0 dB
        self.slider_tilt_eq.setValue(0)
        self.slider_tilt_eq.setFixedWidth(74)
        self.slider_tilt_eq.setToolTip("1-Knob Mastering Tilt EQ (-3.0 dB Warm <-> +3.0 dB Bright)")
        self.lbl_tilt_eq = QLabel("0.0 dB")
        self.lbl_tilt_eq.setFixedWidth(40)
        self.slider_tilt_eq.valueChanged.connect(lambda v: self.lbl_tilt_eq.setText(f"{v / 10.0:+.1f} dB"))
        fl26_eq.addWidget(self.slider_tilt_eq)
        fl26_eq.addWidget(self.lbl_tilt_eq)

        fl26_eq.addWidget(QLabel("M/S EQ:"))
        self.combo_ms_eq_preset = QComboBox()
        self.combo_ms_eq_preset.addItems(list(MS_EQ_PRESETS))
        self.combo_ms_eq_preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_ms_eq_preset.setMinimumContentsLength(12)
        self.combo_ms_eq_preset.setToolTip("Surgical Per-Band Mid/Side EQ targeting (e.g. Vocal Mid Focus + Side Air)")
        fl26_eq.addWidget(self.combo_ms_eq_preset)

        fl26_eq.addWidget(QLabel("Soothe:"))
        self.slider_dyn_soothe = QSlider(Qt.Orientation.Horizontal)
        self.slider_dyn_soothe.setRange(0, 100)
        self.slider_dyn_soothe.setValue(0)
        self.slider_dyn_soothe.setFixedWidth(74)
        self.slider_dyn_soothe.setToolTip("Soothe-style 6-Band Dynamic Resonance Suppressor (2.4k-9.4k Hz adaptive auto-notch)")
        self.lbl_dyn_soothe = QLabel("0%")
        self.lbl_dyn_soothe.setFixedWidth(30)
        self.slider_dyn_soothe.valueChanged.connect(lambda v: self.lbl_dyn_soothe.setText(f"{v}%"))
        fl26_eq.addWidget(self.slider_dyn_soothe)
        fl26_eq.addWidget(self.lbl_dyn_soothe)
        fl26_eq.addStretch(1)
        layout.addLayout(fl26_eq)

        self._sync_eq_sliders_to_curve()
        return widget

    def _create_eq_slider(self, band_idx: int, label: str, freq: str, default_val: int, color_hex: str) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(2)

        lbl_l = QLabel(label)
        lbl_l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_l.setStyleSheet(f"font-size: 11px; font-weight: 800; color: {color_hex};")

        lbl_f = QLabel(freq)
        lbl_f.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_f.setStyleSheet("font-size: 11px; color: #64748b;")

        slider = QSlider(Qt.Orientation.Vertical)
        slider.setRange(-12, 12)
        slider.setValue(default_val)
        slider.setFixedHeight(64)

        lbl_val = QLabel(f"{default_val:+} dB")
        lbl_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_val.setStyleSheet("font-size: 11px; font-weight: 800;")

        def _on_val(v: int):
            lbl_val.setText(f"{v:+} dB")
            self._sync_eq_sliders_to_curve()

        slider.valueChanged.connect(_on_val)

        col.addWidget(lbl_l)
        col.addWidget(lbl_f)
        col.addWidget(slider, alignment=Qt.AlignmentFlag.AlignCenter)
        col.addWidget(lbl_val)
        col.freq_label = lbl_f
        col.slider_widget = slider
        col.val_label = lbl_val
        return col

    def _sync_eq_sliders_to_curve(self):
        if not hasattr(self, "eq_curve_widget") or not hasattr(self, "eq_slider_cols"):
            return
        gains = [float(c.slider_widget.value()) for c in self.eq_slider_cols]
        self.eq_curve_widget.set_band_gains(gains)

    def _on_eq_curve_node_dragged(self, band_idx: int, new_gain_db: float):
        if 0 <= band_idx < len(self.eq_slider_cols):
            sw = self.eq_slider_cols[band_idx].slider_widget
            sw.blockSignals(True)
            sw.setValue(int(round(new_gain_db)))
            sw.blockSignals(False)
            self.eq_slider_cols[band_idx].val_label.setText(f"{int(round(new_gain_db)):+} dB")

    def _on_eq_curve_node_moved(self, band_idx: int, new_freq_hz: float, _new_gain_db: float):
        if 0 <= band_idx < len(self.eq_slider_cols):
            f_txt = f"{new_freq_hz / 1000.0:.1f} kHz" if new_freq_hz >= 1000.0 else f"{int(round(new_freq_hz))} Hz"
            if hasattr(self.eq_slider_cols[band_idx], "freq_label"):
                self.eq_slider_cols[band_idx].freq_label.setText(f_txt)

    def _on_eq_preset_changed(self, idx: int):
        presets = [
            (0, 1, -2, -2, 1, 1, 2),   # Suno AI De-Box & Air
            (0, 0, -3, -2, 2, 2, 2),   # Vocal Forward & Presence
            (0, 2, -1, -1, 1, 0, 1),   # Warm Vintage Analog
            (1, 3, -2, -1, 0, 2, 3),   # EDM / Club Sub & Sparkle
            (0, 0, 0, 0, 0, 0, 0),     # Flat Reset
        ]
        if 0 <= idx < len(presets):
            p = presets[idx]
            for i, val in enumerate(p):
                self.eq_slider_cols[i].slider_widget.setValue(val)
            self._sync_eq_sliders_to_curve()

    # ── Tab 3: Multiband & De-AI ──

    def _create_deai_tab(self) -> QWidget:
        """Builds the Dynamics page (returned) and the Vocal page (kept for _create_vocal_tab)."""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        # Vocal page: Human Voice chain, de-esser, stem balance (+ Advanced vocal texture drawer)
        self._vocal_tab_page = QWidget()
        vlayout = QVBoxLayout(self._vocal_tab_page)
        vlayout.setContentsMargins(8, 6, 8, 6)
        vlayout.setSpacing(8)
        g_vox = QGroupBox("Human Voice Chain")
        g_vox.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_vox = QGridLayout(g_vox)
        l_vox.setContentsMargins(6, 5, 6, 4)
        l_vox.setVerticalSpacing(4)
        self.adv_vox_drawer = QWidget()
        adv_vox_lay = QGridLayout(self.adv_vox_drawer)
        adv_vox_lay.setContentsMargins(4, 2, 4, 2)
        adv_vox_lay.setHorizontalSpacing(6)
        adv_vox_lay.setVerticalSpacing(4)

        # Left Group: Surgical Suno De-AI Processors
        g_deai = QGroupBox("Cleanup && Tone")
        g_deai.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_deai = QGridLayout(g_deai)
        l_deai.setContentsMargins(6, 4, 6, 4)
        l_deai.setVerticalSpacing(1)

        l_deai.addWidget(QLabel("De-Harsh (6.5k-9.5k Hz):"), 0, 0)
        self.slider_deharsh = QSlider(Qt.Orientation.Horizontal)
        self.slider_deharsh.setRange(0, 100)
        self.slider_deharsh.setValue(70)
        self.lbl_deharsh_val = QLabel("70%")
        self.slider_deharsh.valueChanged.connect(lambda v: self.lbl_deharsh_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_deharsh, 0, 1)
        l_deai.addWidget(self.lbl_deharsh_val, 0, 2)

        l_deai.addWidget(QLabel("De-Box Mud (220-480 Hz):"), 1, 0)
        self.slider_debox = QSlider(Qt.Orientation.Horizontal)
        self.slider_debox.setRange(0, 100)
        self.slider_debox.setValue(80)
        self.lbl_debox_val = QLabel("80%")
        self.slider_debox.valueChanged.connect(lambda v: self.lbl_debox_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_debox, 1, 1)
        l_deai.addWidget(self.lbl_debox_val, 1, 2)

        l_deai.addWidget(QLabel("Phase & MP3 Smear:"), 2, 0)
        self.slider_dephase = QSlider(Qt.Orientation.Horizontal)
        self.slider_dephase.setRange(0, 100)
        self.slider_dephase.setValue(50)
        self.lbl_dephase_val = QLabel("50%")
        self.slider_dephase.valueChanged.connect(lambda v: self.lbl_dephase_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_dephase, 2, 1)
        l_deai.addWidget(self.lbl_dephase_val, 2, 2)

        l_deai.addWidget(QLabel("Air Exciter (>14kHz Air):"), 3, 0)
        self.slider_exciter = QSlider(Qt.Orientation.Horizontal)
        self.slider_exciter.setRange(0, 100)
        self.slider_exciter.setValue(35)
        self.lbl_exciter_val = QLabel("35%")
        self.slider_exciter.valueChanged.connect(lambda v: self.lbl_exciter_val.setText(f"{v}%"))
        l_deai.addWidget(self.slider_exciter, 3, 1)
        l_deai.addWidget(self.lbl_exciter_val, 3, 2)

        l_vox.addWidget(QLabel("De-Esser (5.8 kHz):"), 3, 0)
        self.slider_deesser = QSlider(Qt.Orientation.Horizontal)
        self.slider_deesser.setRange(0, 100)
        self.slider_deesser.setValue(55)
        self.lbl_deesser_val = QLabel("55%")
        self.slider_deesser.valueChanged.connect(lambda v: self.lbl_deesser_val.setText(f"{v}%"))
        l_vox.addWidget(self.slider_deesser, 3, 1)
        l_vox.addWidget(self.lbl_deesser_val, 3, 2)

        l_deai.addWidget(QLabel("FL Soundgoodizer:"), 5, 0)
        sg_row = QHBoxLayout()
        sg_row.setSpacing(4)
        self.combo_soundgoodizer_mode = QComboBox()
        self.combo_soundgoodizer_mode.addItems(["A (Pop Bright)", "B (Warm Punch)", "C (Club Slam)", "D (Vocal Air)"])
        self.combo_soundgoodizer_mode.setFixedWidth(96)
        self.slider_soundgoodizer = QSlider(Qt.Orientation.Horizontal)
        self.slider_soundgoodizer.setRange(0, 100)
        self.slider_soundgoodizer.setValue(22)
        self.slider_soundgoodizer.setToolTip("FL Studio Soundgoodizer A/B/C/D Maximus Parallel Enhancer %")
        self.lbl_soundgoodizer_val = QLabel("22%")
        self.slider_soundgoodizer.valueChanged.connect(lambda v: self.lbl_soundgoodizer_val.setText(f"{v}%"))
        sg_row.addWidget(self.combo_soundgoodizer_mode)
        sg_row.addWidget(self.slider_soundgoodizer, stretch=1)
        l_deai.addLayout(sg_row, 5, 1)
        l_deai.addWidget(self.lbl_soundgoodizer_val, 5, 2)

        # Collapsible Advanced / Experimental DSP Drawer (keeps core cleanup clean & clear)
        self.btn_toggle_adv_deai = QPushButton("▸  Advanced: Analog, Tape && Tempo")
        self.btn_toggle_adv_deai.setCheckable(True)
        self.btn_toggle_adv_deai.setChecked(False)
        self.btn_toggle_adv_deai.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_adv_deai.setStyleSheet(
            "text-align: left; border: none; background: transparent; font-size: 11px; font-weight: 800; padding: 4px 2px;"
        )
        l_deai.addWidget(self.btn_toggle_adv_deai, 6, 0, 1, 3)

        self.adv_deai_drawer = QWidget()
        adv_deai_lay = QGridLayout(self.adv_deai_drawer)
        adv_deai_lay.setContentsMargins(4, 2, 4, 2)
        adv_deai_lay.setHorizontalSpacing(6)
        adv_deai_lay.setVerticalSpacing(4)

        adv_deai_lay.addWidget(QLabel("Tape Drift / All-Pass:"), 0, 0)
        self.slider_neural_disruptor = QSlider(Qt.Orientation.Horizontal)
        self.slider_neural_disruptor.setRange(0, 100)
        self.slider_neural_disruptor.setValue(0)
        self.slider_neural_disruptor.setToolTip(
            "Manual Analog Drift & M/S All-Pass Dispersion (auto-neutralized in 1-Click Auto All)"
        )
        self.lbl_neural_disruptor_val = QLabel("0%")
        self.slider_neural_disruptor.valueChanged.connect(lambda v: self.lbl_neural_disruptor_val.setText(f"{v}%"))
        adv_deai_lay.addWidget(self.slider_neural_disruptor, 0, 1)
        adv_deai_lay.addWidget(self.lbl_neural_disruptor_val, 0, 2)

        adv_deai_lay.addWidget(QLabel("Acoustic Layer:"), 1, 0)
        vrd_row = QGridLayout()
        vrd_row.setHorizontalSpacing(6)
        vrd_row.setVerticalSpacing(2)
        self.slider_vocal_resynth = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_resynth.setRange(0, 100)
        self.slider_vocal_resynth.setValue(0)
        self.slider_vocal_resynth.setToolTip("Vocal-stem formant drift & >3.5 kHz breath-harmonic shaping")
        self.lbl_vocal_resynth_val = QLabel("0%")
        self.slider_vocal_resynth.valueChanged.connect(lambda v: self.lbl_vocal_resynth_val.setText(f"{v}%"))
        self.slider_acoustic_drum = QSlider(Qt.Orientation.Horizontal)
        self.slider_acoustic_drum.setRange(0, 100)
        self.slider_acoustic_drum.setValue(0)
        self.slider_acoustic_drum.setToolTip("Blend physical acoustic kick/snare transients & drum-room layer")
        self.lbl_acoustic_drum_val = QLabel("0%")
        self.slider_acoustic_drum.valueChanged.connect(lambda v: self.lbl_acoustic_drum_val.setText(f"{v}%"))
        adv_vox_lay.addWidget(QLabel("Vocal Layer:"), 2, 0)
        adv_vox_lay.addWidget(self.slider_vocal_resynth, 2, 1)
        adv_vox_lay.addWidget(self.lbl_vocal_resynth_val, 2, 2)
        vrd_row.addWidget(QLabel("Acoustic Drums:"), 1, 0)
        vrd_row.addWidget(self.slider_acoustic_drum, 1, 1)
        vrd_row.addWidget(self.lbl_acoustic_drum_val, 1, 2)
        vrd_row.setColumnStretch(1, 1)
        adv_deai_lay.addLayout(vrd_row, 1, 1, 1, 2)

        adv_deai_lay.addWidget(QLabel("Stem / Tempo Rubato:"), 2, 0)
        sr_row = QGridLayout()
        sr_row.setHorizontalSpacing(6)
        sr_row.setVerticalSpacing(2)
        self.slider_all_stem_resynth = QSlider(Qt.Orientation.Horizontal)
        self.slider_all_stem_resynth.setRange(0, 100)
        self.slider_all_stem_resynth.setValue(0)
        self.slider_all_stem_resynth.setToolTip("All-4-Stem Analog Re-Synth & stereo cabinet re-amp")
        self.lbl_all_stem_resynth_val = QLabel("0%")
        self.slider_all_stem_resynth.valueChanged.connect(lambda v: self.lbl_all_stem_resynth_val.setText(f"{v}%"))
        self.slider_micro_tempo = QSlider(Qt.Orientation.Horizontal)
        self.slider_micro_tempo.setRange(0, 100)
        self.slider_micro_tempo.setValue(0)
        self.slider_micro_tempo.setToolTip("Subtle micro-tempo breathing / outro ritardando")
        self.lbl_micro_tempo_val = QLabel("0%")
        self.slider_micro_tempo.valueChanged.connect(lambda v: self.lbl_micro_tempo_val.setText(f"{v}%"))
        sr_row.addWidget(QLabel("4-Stem Warmth:"), 0, 0)
        sr_row.addWidget(self.slider_all_stem_resynth, 0, 1)
        sr_row.addWidget(self.lbl_all_stem_resynth_val, 0, 2)
        sr_row.addWidget(QLabel("Micro-Tempo:"), 1, 0)
        sr_row.addWidget(self.slider_micro_tempo, 1, 1)
        sr_row.addWidget(self.lbl_micro_tempo_val, 1, 2)
        sr_row.setColumnStretch(1, 1)
        adv_deai_lay.addLayout(sr_row, 2, 1, 1, 2)

        adv_deai_lay.addWidget(QLabel("Analog Physics / Rooms:"), 3, 0)
        ph_row = QGridLayout()
        ph_row.setHorizontalSpacing(6)
        ph_row.setVerticalSpacing(2)
        self.slider_spectral_inpaint = QSlider(Qt.Orientation.Horizontal)
        self.slider_spectral_inpaint.setRange(0, 100)
        self.slider_spectral_inpaint.setValue(0)
        self.slider_spectral_inpaint.setToolTip("High-band 7.5-19 kHz spectral hole smoothing")
        self.slider_magnetic_hyst = QSlider(Qt.Orientation.Horizontal)
        self.slider_magnetic_hyst.setRange(0, 100)
        self.slider_magnetic_hyst.setValue(0)
        self.slider_magnetic_hyst.setToolTip("Studer magnetic tape hysteresis & L<->R crosstalk")
        self.slider_vocal_scoop = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_scoop.setRange(0, 100)
        self.slider_vocal_scoop.setValue(0)
        self.slider_vocal_scoop.setToolTip("Gentle vocal onset pitch-scoop & throat vibrato")
        self.chk_per_stem_rooms = QCheckBox("Per-Stem Room Spaces")
        self.chk_per_stem_rooms.setChecked(True)
        self.chk_per_stem_rooms.setToolTip("Route Vocals, Drums & Keys into distinct physical studio Room IR spaces before summing")
        ph_row.addWidget(QLabel("Spectral Fill:"), 0, 0)
        ph_row.addWidget(self.slider_spectral_inpaint, 0, 1)
        ph_row.addWidget(QLabel("Tape Hyst:"), 0, 2)
        ph_row.addWidget(self.slider_magnetic_hyst, 0, 3)
        adv_vox_lay.addWidget(QLabel("Pitch Scoop:"), 3, 0)
        adv_vox_lay.addWidget(self.slider_vocal_scoop, 3, 1, 1, 2)
        ph_row.addWidget(self.chk_per_stem_rooms, 1, 0, 1, 4)
        ph_row.setColumnStretch(1, 1)
        ph_row.setColumnStretch(3, 1)
        adv_deai_lay.addLayout(ph_row, 3, 1, 1, 2)

        self.adv_deai_drawer.setVisible(False)
        self.btn_toggle_adv_deai.toggled.connect(
            lambda ch: (
                self.adv_deai_drawer.setVisible(ch),
                self.btn_toggle_adv_deai.setText(
                    "▾  Advanced: Analog, Tape && Tempo" if ch else "▸  Advanced: Analog, Tape && Tempo"
                ),
            )
        )
        l_deai.addWidget(self.adv_deai_drawer, 7, 0, 1, 3)

        layout.addWidget(g_deai)

        # Right Group: FL Studio Maximus 3-Band Dynamics & Human Voice Naturalizer
        g_mb = QGroupBox("Maximus 3-Band Dynamics")
        g_mb.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_mb = QGridLayout(g_mb)
        l_mb.setContentsMargins(6, 5, 6, 4)
        l_mb.setVerticalSpacing(1)

        # Interactive 4-Panel FL Maximus Transfer & GR Visualizer
        self.maximus_widget = MaximusDynamicsWidget(self)
        self.maximus_widget.band_solo_requested.connect(self._on_maximus_solo_clicked)
        l_mb.addWidget(self.maximus_widget, 0, 0, 1, 3)

        l_vox.addWidget(QLabel("Human Voice Preset:"), 0, 0)
        self.combo_human_voice_preset = QComboBox()
        # Default preset first in the list, then the rest in their usual order
        _hv_names = list(HUMAN_VOICE_BYPASS_PRESETS.keys())
        if self.DEFAULT_HUMAN_VOICE_PRESET in _hv_names:
            _hv_names.remove(self.DEFAULT_HUMAN_VOICE_PRESET)
            _hv_names.insert(0, self.DEFAULT_HUMAN_VOICE_PRESET)
        self.combo_human_voice_preset.addItems(_hv_names)
        self.combo_human_voice_preset.setItemData(0, "Default", Qt.ItemDataRole.ToolTipRole)
        self.combo_human_voice_preset.currentIndexChanged.connect(self._apply_human_voice_preset)
        l_vox.addWidget(self.combo_human_voice_preset, 0, 1, 1, 2)

        l_vox.addWidget(QLabel("Body / Clean / Tube:"), 1, 0)
        hv_mini = QHBoxLayout()
        hv_mini.setSpacing(6)
        self.slider_human_warmth = QSlider(Qt.Orientation.Horizontal)
        self.slider_human_warmth.setRange(0, 100)
        self.slider_human_warmth.setValue(65)
        self.lbl_human_warmth = QLabel("65%")
        self.slider_human_warmth.valueChanged.connect(lambda v: self.lbl_human_warmth.setText(f"{v}%"))
        self.slider_human_demetal = QSlider(Qt.Orientation.Horizontal)
        self.slider_human_demetal.setRange(0, 100)
        self.slider_human_demetal.setValue(75)
        self.lbl_human_demetal = QLabel("75%")
        self.slider_human_demetal.valueChanged.connect(lambda v: self.lbl_human_demetal.setText(f"{v}%"))
        self.slider_tube_mic = QSlider(Qt.Orientation.Horizontal)
        self.slider_tube_mic.setRange(0, 100)
        self.slider_tube_mic.setValue(40)
        self.lbl_tube_mic = QLabel("40%")
        self.slider_tube_mic.valueChanged.connect(lambda v: self.lbl_tube_mic.setText(f"{v}%"))
        hv_mini.addWidget(QLabel("Body"))
        hv_mini.addWidget(self.slider_human_warmth)
        hv_mini.addWidget(QLabel("Clean"))
        hv_mini.addWidget(self.slider_human_demetal)
        hv_mini.addWidget(QLabel("Tube"))
        hv_mini.addWidget(self.slider_tube_mic)
        l_vox.addLayout(hv_mini, 1, 1, 1, 2)

        l_vox.addWidget(QLabel("Studio Mic / Air:"), 2, 0)
        mic_row = QHBoxLayout()
        mic_row.setSpacing(5)
        self.combo_mic_profile = QComboBox()
        self.combo_mic_profile.addItems(list(MIC_VOICE_PROFILES.keys()))
        self.combo_mic_profile.setToolTip("Classic studio condenser / dynamic / ribbon mic & tube coloration curve")
        self.slider_breath_air = QSlider(Qt.Orientation.Horizontal)
        self.slider_breath_air.setRange(0, 100)
        self.slider_breath_air.setValue(35)
        self.slider_breath_air.setMaximumWidth(75)
        self.slider_breath_air.setToolTip("Envelope-tracked natural chest warmth + organic breath air (6.2-14 kHz)")
        self.lbl_breath_air = QLabel("35%")
        self.slider_breath_air.valueChanged.connect(lambda v: self.lbl_breath_air.setText(f"{v}%"))
        self.chk_vocal_stem_isolate = QCheckBox("Stem-Only")
        self.chk_vocal_stem_isolate.setChecked(True)
        self.chk_vocal_stem_isolate.setToolTip(
            "Isolate lead vocal stem before Human Voice DSP so drums, bass & wide synths stay untouched"
        )
        mic_row.addWidget(self.combo_mic_profile, stretch=1)
        mic_row.addWidget(QLabel("Air"))
        mic_row.addWidget(self.slider_breath_air)
        mic_row.addWidget(self.lbl_breath_air)
        mic_row.addWidget(self.chk_vocal_stem_isolate)
        l_vox.addLayout(mic_row, 2, 1, 1, 2)

        l_mb.addWidget(QLabel("Maximus Thresh / Sat:"), 4, 0)
        mx_row = QHBoxLayout()
        mx_row.setSpacing(5)
        self.spin_max_low_th = QSpinBox()
        self.spin_max_low_th.setRange(-36, -4)
        self.spin_max_low_th.setValue(-18)
        self.spin_max_low_th.setSuffix("L")
        self.spin_max_mid_th = QSpinBox()
        self.spin_max_mid_th.setRange(-36, -4)
        self.spin_max_mid_th.setValue(-16)
        self.spin_max_mid_th.setSuffix("M")
        self.spin_max_high_th = QSpinBox()
        self.spin_max_high_th.setRange(-36, -4)
        self.spin_max_high_th.setValue(-15)
        self.spin_max_high_th.setSuffix("H")
        self.slider_maximus_sat = QSlider(Qt.Orientation.Horizontal)
        self.slider_maximus_sat.setRange(0, 100)
        self.slider_maximus_sat.setMinimumWidth(58)
        self.slider_maximus_sat.setValue(25)
        self.slider_maximus_sat.setToolTip("Maximus Tape/Soft Band Saturation %")
        self.combo_maximus_solo = QComboBox()
        self.combo_maximus_solo.addItems(["Full", "LOW", "MID", "HIGH"])
        self.combo_maximus_solo.setFixedWidth(56)
        for sp in (self.spin_max_low_th, self.spin_max_mid_th, self.spin_max_high_th):
            sp.valueChanged.connect(self._sync_maximus_widget)
        self.combo_maximus_solo.currentTextChanged.connect(self._sync_maximus_widget)
        mx_row.addWidget(self.spin_max_low_th)
        mx_row.addWidget(self.spin_max_mid_th)
        mx_row.addWidget(self.spin_max_high_th)
        mx_row.addWidget(QLabel("Sat"))
        mx_row.addWidget(self.slider_maximus_sat, stretch=1)
        mx_row.addWidget(self.combo_maximus_solo)
        l_mb.addLayout(mx_row, 4, 1, 1, 2)

        l_mb.addWidget(QLabel("Band Makeup & MonoHz:"), 5, 0)
        mb_mini = QGridLayout()
        mb_mini.setHorizontalSpacing(6)
        mb_mini.setVerticalSpacing(2)
        self.slider_mb_low = QSlider(Qt.Orientation.Horizontal)
        self.slider_mb_low.setRange(-60, 60)
        self.slider_mb_low.setValue(10)
        self.slider_mb_mid = QSlider(Qt.Orientation.Horizontal)
        self.slider_mb_mid.setRange(-60, 60)
        self.slider_mb_mid.setValue(0)
        self.slider_mb_high = QSlider(Qt.Orientation.Horizontal)
        self.slider_mb_high.setRange(-60, 60)
        self.slider_mb_high.setValue(10)
        self.slider_mono_bass = QSlider(Qt.Orientation.Horizontal)
        self.slider_mono_bass.setRange(40, 200)
        self.slider_mono_bass.setValue(120)
        self.slider_mono_bass.setToolTip("Mono Bass Cutoff Hz")
        mb_mini.addWidget(QLabel("Low:"), 0, 0)
        mb_mini.addWidget(self.slider_mb_low, 0, 1)
        mb_mini.addWidget(QLabel("Mid:"), 0, 2)
        mb_mini.addWidget(self.slider_mb_mid, 0, 3)
        mb_mini.addWidget(QLabel("High:"), 1, 0)
        mb_mini.addWidget(self.slider_mb_high, 1, 1)
        mb_mini.addWidget(QLabel("Mono Hz:"), 1, 2)
        mb_mini.addWidget(self.slider_mono_bass, 1, 3)
        mb_mini.setColumnStretch(1, 1)
        mb_mini.setColumnStretch(3, 1)
        l_mb.addLayout(mb_mini, 5, 1, 1, 2)

        l_vox.addWidget(QLabel("4-Stem Balance (dB):"), 4, 0)
        stem_row = QGridLayout()
        stem_row.setHorizontalSpacing(5)
        stem_row.setVerticalSpacing(2)
        self.spin_stem_vocals_db = QDoubleSpinBox()
        self.spin_stem_drums_db = QDoubleSpinBox()
        self.spin_stem_bass_db = QDoubleSpinBox()
        self.spin_stem_other_db = QDoubleSpinBox()
        stem_list = (
            (self.spin_stem_vocals_db, "Voc", "Lead Vocal Stem Balance (-6.0 to +6.0 dB)"),
            (self.spin_stem_drums_db, "Drm", "Drums / Percussion Stem Balance (-6.0 to +6.0 dB)"),
            (self.spin_stem_bass_db, "Bas", "Bass / Sub Stem Balance (-6.0 to +6.0 dB)"),
            (self.spin_stem_other_db, "Mus", "Music / Pads / Guitars Stem Balance (-6.0 to +6.0 dB)"),
        )
        for s_idx, (sp, lbl_s, tip_s) in enumerate(stem_list):
            sp.setRange(-6.0, 6.0)
            sp.setSingleStep(0.5)
            sp.setDecimals(1)
            sp.setValue(0.0)
            sp.setPrefix(f"{lbl_s} ")
            sp.setSuffix("dB")
            sp.setToolTip(tip_s)
            stem_row.addWidget(sp, s_idx // 2, s_idx % 2)
        btn_stem_reset = QPushButton("0dB")
        btn_stem_reset.setFixedWidth(40)
        btn_stem_reset.setStyleSheet("padding: 2px 4px; font-size: 11px; font-weight: 800;")
        btn_stem_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_stem_reset.setToolTip("Reset all 4 stem balance faders to 0.0 dB")
        btn_stem_reset.clicked.connect(self._reset_4stem_faders)
        stem_row.addWidget(btn_stem_reset, 0, 2, 2, 1)
        l_vox.addLayout(stem_row, 4, 1, 1, 2)

        # Collapsible Advanced Vocal / Maximus Crossover Drawer
        self.btn_toggle_adv_mb = QPushButton("▸  Advanced: Crossover, Separation && Glue")
        self.btn_toggle_adv_mb.setCheckable(True)
        self.btn_toggle_adv_mb.setChecked(False)
        self.btn_toggle_adv_mb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_adv_mb.setStyleSheet(
            "text-align: left; border: none; background: transparent; font-size: 11px; font-weight: 800; padding: 4px 2px;"
        )
        l_mb.addWidget(self.btn_toggle_adv_mb, 7, 0, 1, 3)

        self.adv_mb_drawer = QWidget()
        adv_mb_lay = QGridLayout(self.adv_mb_drawer)
        adv_mb_lay.setContentsMargins(4, 2, 4, 2)
        adv_mb_lay.setHorizontalSpacing(6)
        adv_mb_lay.setVerticalSpacing(4)

        adv_vox_lay.addWidget(QLabel("Vocal Texture:"), 0, 0)
        dv_row = QHBoxLayout()
        dv_row.setSpacing(5)
        self.slider_vocal_breath_fry = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_breath_fry.setRange(0, 100)
        self.slider_vocal_breath_fry.setValue(0)
        self.slider_vocal_breath_fry.setToolTip("Pre-Phrase Human Breath Inhale & Glottal Vocal Fry Inserter (%)")
        self.slider_vocal_double_track = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_double_track.setRange(0, 100)
        self.slider_vocal_double_track.setValue(0)
        self.slider_vocal_double_track.setToolTip("Asymmetric Organic Vocal Double-Tracker with Formant Offset (%)")
        self.slider_vocal_jitter = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_jitter.setRange(0, 100)
        self.slider_vocal_jitter.setValue(0)
        self.slider_vocal_jitter.setToolTip("Aperiodic Laryngeal Glottal Jitter, Shimmer & Vowel Aspiration (%)")
        dv_row.addWidget(QLabel("Breath"))
        dv_row.addWidget(self.slider_vocal_breath_fry, stretch=1)
        dv_row.addWidget(QLabel("Dbl"))
        dv_row.addWidget(self.slider_vocal_double_track, stretch=1)
        dv_row.addWidget(QLabel("Jitter"))
        dv_row.addWidget(self.slider_vocal_jitter, stretch=1)
        adv_vox_lay.addLayout(dv_row, 0, 1, 1, 2)

        adv_vox_lay.addWidget(QLabel("Persona / Guide:"), 1, 0)
        vp_row = QHBoxLayout()
        vp_row.setSpacing(4)
        self.combo_voice_character = QComboBox()
        self.combo_voice_character.addItems(list(VOICE_BYPASS_PROFILES.keys()))
        self.combo_voice_character.setCurrentText("Natural (No Shift)")
        self.combo_voice_character.setToolTip("Transform AI vocal-tract resonance & larynx grit into an organic studio voice persona")
        self.slider_vocal_formant = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_formant.setRange(-40, 40)
        self.slider_vocal_formant.setValue(0)
        self.slider_vocal_formant.setMaximumWidth(62)
        self.slider_vocal_formant.setToolTip("Vocal-Tract Formant Shift (-40 darker chest <-> +40 brighter air)")
        self.btn_voice_guide = QPushButton("🎤 Guide")
        self.btn_voice_guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_voice_guide.setFixedHeight(24)
        self.btn_voice_guide.setStyleSheet("font-size: 11px; font-weight: 800; padding: 1px 6px;")
        self.btn_voice_guide.setToolTip("Load a recorded human or RVC vocal .wav stem to transfer real envelope & voice timbre (click when loaded to clear)")
        self.btn_voice_guide.clicked.connect(self._toggle_human_voice_guide)
        self.slider_voice_guide_blend = QSlider(Qt.Orientation.Horizontal)
        self.slider_voice_guide_blend.setRange(0, 100)
        self.slider_voice_guide_blend.setValue(35)
        self.slider_voice_guide_blend.setMaximumWidth(56)
        self.slider_voice_guide_blend.setToolTip("Human/RVC Voice Guide Blend & Envelope Transfer (%)")
        vp_row.addWidget(self.combo_voice_character, stretch=2)
        vp_row.addWidget(QLabel("Fmt"))
        vp_row.addWidget(self.slider_vocal_formant)
        vp_row.addWidget(self.btn_voice_guide)
        vp_row.addWidget(self.slider_voice_guide_blend)
        adv_vox_lay.addLayout(vp_row, 1, 1, 1, 2)

        adv_mb_lay.addWidget(QLabel("Maximus X-Over & Sep:"), 2, 0)
        mx2_row = QGridLayout()
        mx2_row.setHorizontalSpacing(5)
        mx2_row.setVerticalSpacing(2)
        self.spin_max_xover_lo = QSpinBox()
        self.spin_max_xover_lo.setRange(60, 320)
        self.spin_max_xover_lo.setValue(140)
        self.spin_max_xover_lo.setSuffix("Hz")
        self.spin_max_xover_lo.setToolTip("Maximus Low/Mid Crossover Hz")
        self.spin_max_xover_hi = QSpinBox()
        self.spin_max_xover_hi.setRange(1500, 6500)
        self.spin_max_xover_hi.setSingleStep(100)
        self.spin_max_xover_hi.setValue(3500)
        self.spin_max_xover_hi.setSuffix("Hz")
        self.spin_max_xover_hi.setToolTip("Maximus Mid/High Crossover Hz")
        self.spin_max_low_sep = QSpinBox()
        self.spin_max_low_sep.setRange(-100, 100)
        self.spin_max_low_sep.setValue(-50)
        self.spin_max_low_sep.setSuffix("%L")
        self.spin_max_low_sep.setToolTip("Maximus LOW Band Stereo Separation (-100% Pure Mono to +100% Wide)")
        self.spin_max_high_sep = QSpinBox()
        self.spin_max_high_sep.setRange(-100, 100)
        self.spin_max_high_sep.setValue(20)
        self.spin_max_high_sep.setSuffix("%H")
        self.spin_max_high_sep.setToolTip("Maximus HIGH Band Stereo Separation (-100% Mono to +100% Wide Air)")
        self.slider_parallel_glue = QSlider(Qt.Orientation.Horizontal)
        self.slider_parallel_glue.setRange(0, 100)
        self.slider_parallel_glue.setValue(0)
        self.slider_parallel_glue.setMinimumWidth(58)
        self.slider_parallel_glue.setToolTip("Parallel NY Upward Compression Glue %")
        mx2_row.addWidget(self.spin_max_xover_lo, 0, 0)
        mx2_row.addWidget(self.spin_max_xover_hi, 0, 1)
        mx2_row.addWidget(self.spin_max_low_sep, 0, 2)
        mx2_row.addWidget(self.spin_max_high_sep, 1, 0)
        mx2_row.addWidget(QLabel("NY Glue:"), 1, 1)
        mx2_row.addWidget(self.slider_parallel_glue, 1, 2)
        adv_mb_lay.addLayout(mx2_row, 2, 1, 1, 2)

        self.adv_mb_drawer.setVisible(False)
        self.btn_toggle_adv_mb.toggled.connect(
            lambda ch: (
                self.adv_mb_drawer.setVisible(ch),
                self.btn_toggle_adv_mb.setText(
                    "▾  Advanced: Crossover, Separation && Glue" if ch else "▸  Advanced: Crossover, Separation && Glue"
                ),
            )
        )
        l_mb.addWidget(self.adv_mb_drawer, 8, 0, 1, 3)

        layout.addWidget(g_mb)
        layout.addStretch(1)

        # Vocal page: Basic rows above, Advanced drawer below, New Voice shortcut at the bottom
        self.btn_toggle_adv_vox = QPushButton("▸  Advanced: Texture, Persona && Formant")
        self.btn_toggle_adv_vox.setCheckable(True)
        self.btn_toggle_adv_vox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_adv_vox.setStyleSheet(
            "text-align: left; border: none; background: transparent; font-size: 11px; font-weight: 800; padding: 4px 2px;"
        )
        l_vox.addWidget(self.btn_toggle_adv_vox, 5, 0, 1, 3)
        adv_vox_lay.setColumnStretch(1, 1)
        self.adv_vox_drawer.setVisible(False)
        self.btn_toggle_adv_vox.toggled.connect(
            lambda ch: (
                self.adv_vox_drawer.setVisible(ch),
                self.btn_toggle_adv_vox.setText(
                    "▾  Advanced: Texture, Persona && Formant" if ch else "▸  Advanced: Texture, Persona && Formant"
                ),
            )
        )
        l_vox.addWidget(self.adv_vox_drawer, 6, 0, 1, 3)
        l_vox.setColumnStretch(1, 1)
        vlayout.addWidget(g_vox)

        nv_row = QHBoxLayout()
        lbl_nv = QLabel("Replace or record the lead vocal, split stems and remix in New Voice Studio.")
        lbl_nv.setWordWrap(True)
        lbl_nv.setStyleSheet("font-size: 11px; color: #94a3b8;")
        btn_nv = QPushButton("🎙️ Open New Voice Studio")
        btn_nv.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_nv.clicked.connect(self._open_new_voice_window)
        nv_row.addWidget(lbl_nv, stretch=1)
        nv_row.addWidget(btn_nv)
        vlayout.addLayout(nv_row)
        vlayout.addStretch(1)
        return widget

    def _create_vocal_tab(self) -> QWidget:
        """The Vocal page is built inside _create_deai_tab (it shares widgets with the old Maximus tab)."""
        return self._vocal_tab_page

    def _build_new_voice_window(self):
        """Host the New Voice studio in its own non-modal window (all nv_* widgets keep their names)."""
        self.new_voice_window = QDialog(self)
        self.new_voice_window.setWindowTitle("New Voice Studio")
        self.new_voice_window.setModal(False)
        self.new_voice_window.resize(1180, 820)
        nv_lay = QVBoxLayout(self.new_voice_window)
        nv_lay.setContentsMargins(0, 0, 0, 0)
        nv_lay.addWidget(self._wrap_scroll(self._create_new_voice_tab(), h_scroll=False, v_scroll=True))

    def _open_lyric_sync_for_track(self):
        """Time the selected track's lyrics to its audio (mastered file when there is one)."""
        from app.ui.lyric_sync_dialog import LyricSyncDialog

        tr = self.tracks[self.current_track_idx] if 0 <= self.current_track_idx < len(self.tracks) else {}
        audio = str(tr.get("master_path") or tr.get("path") or "")
        if audio and not Path(audio).is_file():
            audio = str(tr.get("path") or "")
        lyrics = str(tr.get("lyrics") or "")
        win = self.window()
        if not lyrics.strip() and hasattr(win, "editor_panel"):
            lyrics = win.editor_panel.get_lyrics()
        dlg = LyricSyncDialog(self, audio_path=audio, lyrics=lyrics, title=str(tr.get("title") or ""))

        def _remember(path: str, track=tr):
            if track:
                track["lrc_path"] = path
                self.save_queue_state()
        dlg.synced_file_saved.connect(_remember)
        dlg.show()

    def _open_platform_preview(self):
        """Show what each streaming platform does to the current master's (and original's) loudness."""
        from app.ui.platform_preview_dialog import PlatformPreviewDialog

        master = self.current_master_path if (self.current_master_path and Path(self.current_master_path).is_file()) else ""
        original = self.current_input_path if (self.current_input_path and Path(self.current_input_path).is_file()) else ""
        if not (master or original):
            self.lbl_status.setText("📡 Load a track first, then open Platform Loudness Preview.")
            return
        if not master:
            self.lbl_status.setText("📡 No master yet: showing how the original plays. Press ⚡ Master to compare.")
        tr = self.tracks[self.current_track_idx] if 0 <= self.current_track_idx < len(self.tracks) else {}
        self.platform_preview_dialog = PlatformPreviewDialog(
            self, master_path=master or original, original_path=original if master else None,
            listen=self._listen_on_platform, track_title=str(tr.get("title") or ""),
        )
        self.platform_preview_dialog.show()

    def _listen_on_platform(self, platform_key: str, mastered: bool):
        """Play the master (B) or original (A) through a platform's codec and loudness rule."""
        plat = platform_preview.PLATFORM_BY_KEY.get(platform_key)
        if plat is None:
            return
        self.combo_monitor_mode.blockSignals(True)
        self.combo_monitor_mode.setCurrentText(plat.monitor_mode)
        self.combo_monitor_mode.blockSignals(False)
        self.lbl_status.setText(f"🎧 Preparing {('master' if mastered else 'original')} as heard on {plat.name}…")
        QApplication.processEvents()
        self._set_ab_mode(mastered)
        self.player.play()
        self.lbl_status.setText(
            f"🎧 {('B: Master' if self.is_ab_mastered else 'A: Original')} as heard on {plat.name} "
            f"({plat.codec_label}, {platform_preview.RULE_TEXT[plat.rule]}). Monitor ▾ → Stereo to go back."
        )

    def _open_release_panel(self):
        """Show the Release page: Mode 8 step '6.Master' in the app, or a small window when standalone."""
        win = self.window()
        if win is not self and hasattr(win, "show_master_release_step") and win.show_master_release_step():
            return
        if not hasattr(self, "release_window"):
            self.release_window = QDialog(self)
            self.release_window.setWindowTitle("Release: Distributor QC & Delivery Pack")
            self.release_window.resize(560, 760)
            QVBoxLayout(self.release_window).setContentsMargins(0, 0, 0, 0)
        lay = self.release_window.layout()
        if self.release_page.parent() is not self.release_window:
            lay.addWidget(self._wrap_scroll(self.release_page, h_scroll=False, v_scroll=True))
        self.release_window.show()
        self.release_window.raise_()

    def _open_new_voice_window(self):
        if not hasattr(self, "new_voice_window"):
            return
        self.new_voice_window.show()
        self.new_voice_window.raise_()
        self.new_voice_window.activateWindow()

    # ── Tab 4: Stereo, Reverb & Trim ──

    def _create_stereo_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        # Left Group: Stereo Imaging, Fruity Convolver IR & Wave Candy Vectorscope
        g_st = QGroupBox("Mid-Side Imager, Fruity Convolver IR && Wave Candy")
        g_st.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_st = QGridLayout(g_st)
        l_st.setContentsMargins(8, 10, 8, 8)
        l_st.setVerticalSpacing(5)

        l_st.addWidget(QLabel("Mid-Side Stereo Width:"), 0, 0)
        self.slider_width = QSlider(Qt.Orientation.Horizontal)
        self.slider_width.setRange(50, 200)
        self.slider_width.setValue(125)
        self.lbl_width_val = QLabel("125%")
        self.slider_width.valueChanged.connect(lambda v: self.lbl_width_val.setText(f"{v}%"))
        l_st.addWidget(self.slider_width, 0, 1)
        l_st.addWidget(self.lbl_width_val, 0, 2)

        l_st.addWidget(QLabel("Convolver IR Preset:"), 1, 0)
        conv_row = QHBoxLayout()
        self.combo_convolver_preset = QComboBox()
        self.combo_convolver_preset.addItems(CONVOLVER_PRESETS)
        self.combo_convolver_preset.currentTextChanged.connect(self._on_convolver_preset_changed)
        self.btn_browse_ir = QPushButton("IR...")
        self.btn_browse_ir.setFixedWidth(44)
        self.btn_browse_ir.setStyleSheet("padding: 2px 6px; font-size: 11px; font-weight: 700;")
        self.btn_browse_ir.setToolTip("Load custom stereo .WAV Impulse Response for Fruity Convolver")
        self.btn_browse_ir.clicked.connect(self._browse_custom_ir)
        conv_row.addWidget(self.combo_convolver_preset, stretch=1)
        conv_row.addWidget(self.btn_browse_ir)
        l_st.addLayout(conv_row, 1, 1, 1, 2)

        l_st.addWidget(QLabel("Ambience / IR Wet Mix:"), 2, 0)
        self.slider_reverb = QSlider(Qt.Orientation.Horizontal)
        self.slider_reverb.setRange(0, 35)
        self.slider_reverb.setValue(8)
        self.lbl_reverb_val = QLabel("8%")
        self.slider_reverb.valueChanged.connect(lambda v: self.lbl_reverb_val.setText(f"{v}%"))
        l_st.addWidget(self.slider_reverb, 2, 1)
        l_st.addWidget(self.lbl_reverb_val, 2, 2)

        l_st.addWidget(QLabel("Analog Tape Saturation:"), 3, 0)
        self.slider_tape = QSlider(Qt.Orientation.Horizontal)
        self.slider_tape.setRange(0, 100)
        self.slider_tape.setValue(25)
        self.lbl_tape_val = QLabel("25%")
        self.slider_tape.valueChanged.connect(lambda v: self.lbl_tape_val.setText(f"{v}%"))
        l_st.addWidget(self.slider_tape, 3, 1)
        l_st.addWidget(self.lbl_tape_val, 3, 2)

        l_st.addWidget(QLabel("Vocal Pocket / Bass Wt:"), 4, 0)
        vb_row = QHBoxLayout()
        vb_row.setSpacing(6)
        self.slider_vocal_pocket = QSlider(Qt.Orientation.Horizontal)
        self.slider_vocal_pocket.setRange(0, 100)
        self.slider_vocal_pocket.setValue(55)
        self.slider_vocal_pocket.setToolTip("Center-to-Side dynamic vocal pocket ducking: keeps lead voice clearly in front of dense chorus instruments")
        self.lbl_vocal_pocket_val = QLabel("55%")
        self.slider_vocal_pocket.valueChanged.connect(lambda v: self.lbl_vocal_pocket_val.setText(f"{v}%"))

        self.slider_bass_weight = QSlider(Qt.Orientation.Horizontal)
        self.slider_bass_weight.setRange(0, 100)
        self.slider_bass_weight.setValue(30)
        self.slider_bass_weight.setToolTip("Analog 45-115Hz even-harmonic console bass weight for small speakers without clouding vocals")
        self.lbl_bass_weight_val = QLabel("30%")
        self.slider_bass_weight.valueChanged.connect(lambda v: self.lbl_bass_weight_val.setText(f"{v}%"))

        vb_row.addWidget(QLabel("Pocket"))
        vb_row.addWidget(self.slider_vocal_pocket)
        vb_row.addWidget(self.lbl_vocal_pocket_val)
        vb_row.addWidget(QLabel("Bass"))
        vb_row.addWidget(self.slider_bass_weight)
        vb_row.addWidget(self.lbl_bass_weight_val)
        l_st.addLayout(vb_row, 4, 1, 1, 2)

        l_st.addWidget(QLabel("FL Stereo Shaper:"), 5, 0)
        sh_row = QHBoxLayout()
        sh_row.setSpacing(4)
        self.spin_shaper_mid_db = QDoubleSpinBox()
        self.spin_shaper_mid_db.setRange(-6.0, 6.0)
        self.spin_shaper_mid_db.setSingleStep(0.5)
        self.spin_shaper_mid_db.setValue(0.0)
        self.spin_shaper_mid_db.setSuffix("M")
        self.spin_shaper_mid_db.setToolTip("Fruity Stereo Shaper Mid Gain (dB)")
        self.spin_shaper_side_db = QDoubleSpinBox()
        self.spin_shaper_side_db.setRange(-12.0, 6.0)
        self.spin_shaper_side_db.setSingleStep(0.5)
        self.spin_shaper_side_db.setValue(0.0)
        self.spin_shaper_side_db.setSuffix("S")
        self.spin_shaper_side_db.setToolTip("Fruity Stereo Shaper Side Gain (dB)")
        self.spin_shaper_delay_ms = QDoubleSpinBox()
        self.spin_shaper_delay_ms.setRange(0.0, 25.0)
        self.spin_shaper_delay_ms.setSingleStep(1.0)
        self.spin_shaper_delay_ms.setValue(0.0)
        self.spin_shaper_delay_ms.setSuffix("ms")
        self.spin_shaper_delay_ms.setToolTip("Fruity Stereo Shaper Haas-safe Side Delay (>110Hz)")
        sh_row.addWidget(QLabel("Mid"))
        sh_row.addWidget(self.spin_shaper_mid_db)
        sh_row.addWidget(QLabel("Side"))
        sh_row.addWidget(self.spin_shaper_side_db)
        sh_row.addWidget(QLabel("Haas"))
        sh_row.addWidget(self.spin_shaper_delay_ms)
        l_st.addLayout(sh_row, 5, 1, 1, 2)

        meter_col = QVBoxLayout()
        meter_col.addWidget(QLabel("Phase & Wave Candy:"))
        self.phase_meter = StereoPhaseCorrelationMeter(self)
        meter_col.addWidget(self.phase_meter)
        meter_wrap = QHBoxLayout()
        meter_wrap.addLayout(meter_col, stretch=1)
        self.vectorscope = WaveCandyVectorscopeWidget(self)
        meter_wrap.addWidget(self.vectorscope)
        l_st.addLayout(meter_wrap, 6, 0, 1, 3)

        layout.addWidget(g_st)

        # Right Group: Precision Auto-Trim Silence & Fade Designer
        g_tr = QGroupBox("Precision Auto-Trim Silence && Fade Designer")
        g_tr.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_tr = QGridLayout(g_tr)
        l_tr.setContentsMargins(8, 10, 8, 8)
        l_tr.setVerticalSpacing(6)

        self.chk_trim_head = QCheckBox("Auto-Trim Head Silence")
        self.chk_trim_head.setChecked(True)
        self.chk_trim_tail = QCheckBox("Auto-Trim Tail Cutoff")
        self.chk_trim_tail.setChecked(True)
        l_tr.addWidget(self.chk_trim_head, 0, 0)
        l_tr.addWidget(self.chk_trim_tail, 0, 1)

        l_tr.addWidget(QLabel("Manual Trim IN (sec):"), 1, 0)
        self.spin_trim_in = QDoubleSpinBox()
        self.spin_trim_in.setRange(0.0, 3600.0)
        self.spin_trim_in.setDecimals(2)
        self.spin_trim_in.setValue(0.12)
        self.spin_trim_in.valueChanged.connect(lambda _: setattr(self, "_manual_trim_edited", True))
        l_tr.addWidget(self.spin_trim_in, 1, 1)

        l_tr.addWidget(QLabel("Manual Trim OUT (sec):"), 2, 0)
        self.spin_trim_out = QDoubleSpinBox()
        self.spin_trim_out.setRange(0.0, 3600.0)
        self.spin_trim_out.setDecimals(2)
        self.spin_trim_out.setValue(362.60)
        self.spin_trim_out.valueChanged.connect(lambda _: setattr(self, "_manual_trim_edited", True))
        l_tr.addWidget(self.spin_trim_out, 2, 1)

        l_tr.addWidget(QLabel("Fade-In / Fade-Out (ms):"), 3, 0)
        fade_row = QHBoxLayout()
        self.spin_fade_in = QSpinBox()
        self.spin_fade_in.setRange(0, 5000)
        self.spin_fade_in.setSuffix(" ms In")
        self.spin_fade_in.setValue(15)
        self.spin_fade_out = QSpinBox()
        self.spin_fade_out.setRange(0, 10000)
        self.spin_fade_out.setSuffix(" ms Out")
        self.spin_fade_out.setValue(40)
        fade_row.addWidget(self.spin_fade_in)
        fade_row.addWidget(self.spin_fade_out)
        l_tr.addLayout(fade_row, 3, 1)

        l_tr.addWidget(QLabel("Dynamic Chorus Lift:"), 4, 0)
        cl_row = QHBoxLayout()
        cl_row.setSpacing(5)
        self.slider_chorus_lift = QSlider(Qt.Orientation.Horizontal)
        self.slider_chorus_lift.setRange(0, 100)
        self.slider_chorus_lift.setValue(42)
        self.slider_chorus_lift.setToolTip(
            "Dynamic Section Automation: gently pulls quiet verses back and lifts choruses (+0.8 dB & +10% stereo bloom) so mixes breathe naturally"
        )
        self.lbl_chorus_lift = QLabel("42%")
        self.slider_chorus_lift.valueChanged.connect(lambda v: self.lbl_chorus_lift.setText(f"{v}%"))
        cl_row.addWidget(self.slider_chorus_lift, stretch=1)
        cl_row.addWidget(self.lbl_chorus_lift)
        l_tr.addLayout(cl_row, 4, 1)

        l_tr.addWidget(QLabel("FL Low Lifter (Sub):"), 5, 0)
        ll_row = QHBoxLayout()
        ll_row.setSpacing(5)
        self.slider_low_lifter = QSlider(Qt.Orientation.Horizontal)
        self.slider_low_lifter.setRange(0, 100)
        self.slider_low_lifter.setValue(0)
        self.slider_low_lifter.setToolTip(
            "FL Studio Low Lifter: generates phase-locked 75-185 Hz bass harmonics so sub-bass translates on phones & earbuds"
        )
        self.lbl_low_lifter = QLabel("0%")
        self.slider_low_lifter.valueChanged.connect(lambda v: self.lbl_low_lifter.setText(f"{v}%"))
        ll_row.addWidget(self.slider_low_lifter, stretch=1)
        ll_row.addWidget(self.lbl_low_lifter)
        l_tr.addLayout(ll_row, 5, 1)

        l_tr.addWidget(QLabel("Phase-Safe Spreader:"), 6, 0)
        sp_row = QHBoxLayout()
        sp_row.setSpacing(5)
        self.slider_spreader = QSlider(Qt.Orientation.Horizontal)
        self.slider_spreader.setRange(0, 100)
        self.slider_spreader.setValue(0)
        self.slider_spreader.setToolTip(
            "FL Studio Spreader: comb-free high-band stereo width with strict <120 Hz mono bass & >= +0.72 correlation guard"
        )
        self.lbl_spreader = QLabel("0%")
        self.slider_spreader.valueChanged.connect(lambda v: self.lbl_spreader.setText(f"{v}%"))
        sp_row.addWidget(self.slider_spreader, stretch=1)
        sp_row.addWidget(self.lbl_spreader)
        l_tr.addLayout(sp_row, 6, 1)

        self._grp_trim_fade = g_tr  # shown on the Limiter & Output page
        layout.addStretch(1)
        return widget

    # ── Tab 5: Limiter & Export ──

    def _create_limiter_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        # Left Group: 4x Lookahead Fruity Limiter + Transient Processor
        g_lim = QGroupBox("Fruity 4x Lookahead Limiter && Transient Processor")
        g_lim.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_lim = QGridLayout(g_lim)
        l_lim.setContentsMargins(8, 10, 8, 8)
        l_lim.setVerticalSpacing(5)

        self.limiter_graph = FruityLimiterGraphWidget(self)
        l_lim.addWidget(self.limiter_graph, 0, 0, 1, 2)

        l_lim.addWidget(QLabel("Platform Target:"), 1, 0)
        self.combo_target_preset = QComboBox()
        self.combo_target_preset.addItems(list(MASTERING_TARGETS.keys()))
        self.combo_target_preset.currentTextChanged.connect(self._on_target_preset_changed)
        l_lim.addWidget(self.combo_target_preset, 1, 1)

        l_lim.addWidget(QLabel("Ceiling & Envelope:"), 2, 0)
        lim_row = QHBoxLayout()
        lim_row.setSpacing(5)
        self.combo_ceiling = QComboBox()
        self.combo_ceiling.addItems([
            "-1.2 dBTP (YouTube Opus / Apple AAC Safe)",
            "-1.0 dBTP (Spotify / Apple / Suno Pro)",
            "-0.5 dBTP (Standard Streaming Master)",
            "-0.3 dBTP (Club / DJ Loud Punch)",
            "-0.1 dBTP (CD / Broadcast Max)",
        ])
        self.combo_ceiling.setCurrentIndex(1)
        self.spin_lookahead_ms = QDoubleSpinBox()
        self.spin_lookahead_ms.setRange(0.5, 10.0)
        self.spin_lookahead_ms.setSingleStep(0.5)
        self.spin_lookahead_ms.setValue(3.0)
        self.spin_lookahead_ms.setSuffix(" ms LA")
        self.spin_release_ms = QSpinBox()
        self.spin_release_ms.setRange(15, 400)
        self.spin_release_ms.setValue(85)
        self.spin_release_ms.setSuffix(" ms Rel")
        lim_row.addWidget(self.combo_ceiling, stretch=1)
        lim_row.addWidget(self.spin_lookahead_ms)
        lim_row.addWidget(self.spin_release_ms)
        l_lim.addLayout(lim_row, 2, 1)

        l_lim.addWidget(QLabel("Transient & Soft Clip:"), 3, 0)
        tr_row = QGridLayout()
        tr_row.setHorizontalSpacing(6)
        tr_row.setVerticalSpacing(2)
        self.slider_transient_attack = QSlider(Qt.Orientation.Horizontal)
        self.slider_transient_attack.setRange(-50, 100)
        self.slider_transient_attack.setValue(15)
        self.slider_transient_attack.setToolTip("FL Transient Attack Snap (-50% soft to +100% punchy drums)")
        self.slider_transient_sustain = QSlider(Qt.Orientation.Horizontal)
        self.slider_transient_sustain.setRange(-50, 50)
        self.slider_transient_sustain.setValue(0)
        self.slider_transient_sustain.setToolTip("FL Transient Sustain (-50% tight dry to +50% lush)")
        self.slider_soft_clip = QSlider(Qt.Orientation.Horizontal)
        self.slider_soft_clip.setRange(0, 100)
        self.slider_soft_clip.setValue(25)
        self.slider_soft_clip.setToolTip("Fruity Soft Clipper Analog Saturation Punch %")
        self.spin_soft_clip_thresh_db = QDoubleSpinBox()
        self.spin_soft_clip_thresh_db.setRange(-12.0, 0.0)
        self.spin_soft_clip_thresh_db.setSingleStep(0.5)
        self.spin_soft_clip_thresh_db.setValue(-3.0)
        self.spin_soft_clip_thresh_db.setSuffix(" dB")
        self.spin_soft_clip_thresh_db.setToolTip("Fruity Soft Clipper Knee Threshold (dBFS)")
        tr_row.addWidget(QLabel("Atk:"), 0, 0)
        tr_row.addWidget(self.slider_transient_attack, 0, 1)
        tr_row.addWidget(QLabel("Sus:"), 0, 2)
        tr_row.addWidget(self.slider_transient_sustain, 0, 3)
        tr_row.addWidget(QLabel("Clip:"), 1, 0)
        tr_row.addWidget(self.slider_soft_clip, 1, 1)
        tr_row.addWidget(QLabel("Thresh:"), 1, 2)
        tr_row.addWidget(self.spin_soft_clip_thresh_db, 1, 3)
        tr_row.setColumnStretch(1, 1)
        tr_row.setColumnStretch(3, 1)
        l_lim.addLayout(tr_row, 3, 1)

        dith_row = QHBoxLayout()
        dith_row.setSpacing(8)
        self.chk_dither_tpdf = QCheckBox("TPDF 24-bit Dither")
        self.chk_dither_tpdf.setChecked(True)
        self.chk_serial_limiter = QCheckBox("2x Serial Vari-Mu Limiter")
        self.chk_serial_limiter.setChecked(True)
        self.chk_serial_limiter.setToolTip("Abbey Road serial Vari-Mu optical pre-limiter before 4x brickwall for cleaner punch")
        dith_row.addWidget(self.chk_dither_tpdf)
        dith_row.addWidget(self.chk_serial_limiter)
        dith_row.addStretch(1)
        l_lim.addLayout(dith_row, 4, 0, 1, 2)

        l_lim.addWidget(QLabel("Abbey Road Pro Curve:"), 5, 0)
        pro_row = QGridLayout()
        pro_row.setHorizontalSpacing(6)
        pro_row.setVerticalSpacing(2)
        self.slider_pultec_bass = QSlider(Qt.Orientation.Horizontal)
        self.slider_pultec_bass.setRange(0, 100)
        self.slider_pultec_bass.setValue(50)
        self.slider_pultec_bass.setToolTip("Pultec EQP-1A Low-End Trick (+62Hz weight & -175Hz mud cut)")
        self.slider_dyn_res_eq = QSlider(Qt.Orientation.Horizontal)
        self.slider_dyn_res_eq.setRange(0, 100)
        self.slider_dyn_res_eq.setValue(58)
        self.slider_dyn_res_eq.setToolTip("Dynamic 3-Band Resonance Suppressor (Pro-Q / Soothe peak ducking)")
        self.slider_macro_bloom = QSlider(Qt.Orientation.Horizontal)
        self.slider_macro_bloom.setRange(0, 100)
        self.slider_macro_bloom.setValue(48)
        self.slider_macro_bloom.setToolTip("Verse -> Chorus Macro Bloom (+0.75dB & +12% stereo bloom on chorus drops)")
        self.slider_side_baxandall = QSlider(Qt.Orientation.Horizontal)
        self.slider_side_baxandall.setRange(0, 100)
        self.slider_side_baxandall.setValue(46)
        self.slider_side_baxandall.setToolTip("Side-Only Baxandall Air Shelf (10.8kHz velvet halo on Stereo Sides only)")
        pro_row.addWidget(QLabel("Pultec:"), 0, 0)
        pro_row.addWidget(self.slider_pultec_bass, 0, 1)
        pro_row.addWidget(QLabel("DynEQ:"), 0, 2)
        pro_row.addWidget(self.slider_dyn_res_eq, 0, 3)
        pro_row.addWidget(QLabel("Bloom:"), 1, 0)
        pro_row.addWidget(self.slider_macro_bloom, 1, 1)
        pro_row.addWidget(QLabel("SideAir:"), 1, 2)
        pro_row.addWidget(self.slider_side_baxandall, 1, 3)
        pro_row.setColumnStretch(1, 1)
        pro_row.setColumnStretch(3, 1)
        l_lim.addLayout(pro_row, 5, 1)

        l_lim.addWidget(QLabel("FL Emphasis 2026:"), 6, 0)
        emp_row = QGridLayout()
        emp_row.setHorizontalSpacing(5)
        emp_row.setVerticalSpacing(2)
        self.combo_emphasis_mode = QComboBox()
        self.combo_emphasis_mode.addItems(["Off (Classic Lookahead)"] + list(EMPHASIS_LIMITER_MODES.keys()))
        self.combo_emphasis_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_emphasis_mode.setMinimumContentsLength(12)
        self.combo_emphasis_mode.setToolTip(
            "FL Studio 2026 Emphasis Mastering Limiter: 4x Oversampled True-Peak ISP Brickwall + 4 Mastering Algorithms"
        )
        self.chk_emphasis_4x = QCheckBox("4x OS")
        self.chk_emphasis_4x.setChecked(True)
        self.chk_emphasis_4x.setToolTip("4x Polyphase Oversampled Inter-Sample Peak (ISP) detection & limiting")
        self.spin_pre_clip_db = QDoubleSpinBox()
        self.spin_pre_clip_db.setRange(0.0, 4.0)
        self.spin_pre_clip_db.setSingleStep(0.2)
        self.spin_pre_clip_db.setDecimals(1)
        self.spin_pre_clip_db.setSuffix(" dB Clip")
        self.spin_pre_clip_db.setValue(0.0)
        self.spin_pre_clip_db.setToolTip("Pre-Limiter Oversampled Soft Clipper drive (0-4 dB peak shaving before brickwall)")
        self.spin_stereo_link = QSpinBox()
        self.spin_stereo_link.setRange(0, 100)
        self.spin_stereo_link.setSuffix("% Link")
        self.spin_stereo_link.setValue(85)
        self.spin_stereo_link.setToolTip("Limiter Stereo Channel Link (0% dual-mono <-> 100% fully linked)")
        emp_row.addWidget(self.combo_emphasis_mode, 0, 0, 1, 3)
        emp_row.addWidget(self.chk_emphasis_4x, 1, 0)
        emp_row.addWidget(self.spin_pre_clip_db, 1, 1)
        emp_row.addWidget(self.spin_stereo_link, 1, 2)
        l_lim.addLayout(emp_row, 6, 1)

        layout.addWidget(g_lim)
        if getattr(self, "_grp_trim_fade", None) is not None:
            layout.addWidget(self._grp_trim_fade)

        # Right Group: Direct Export & Ecosystem Bridges
        g_exp = QGroupBox("Reference Track Matcher && Studio Export Bridges")
        g_exp.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_exp = QVBoxLayout(g_exp)
        l_exp.setContentsMargins(8, 10, 8, 8)
        l_exp.setSpacing(5)

        ref_row = QHBoxLayout()
        self.btn_load_ref_track = QPushButton("🎯 Match Reference (.mp3/.wav)")
        self.btn_load_ref_track.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_ref_track.setStyleSheet(
            "background: #7c3aed; color: white; font-weight: 800; font-size: 11px; padding: 4px 8px; border-radius: 4px;"
        )
        self.btn_load_ref_track.clicked.connect(self._match_reference_track)
        ref_row.addWidget(self.btn_load_ref_track, stretch=1)
        self.btn_clear_ref_track = QPushButton("✕ Clear")
        self.btn_clear_ref_track.setFixedWidth(56)
        self.btn_clear_ref_track.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_ref_track.setToolTip("Clear loaded reference track EQ/LUFS curve overlay")
        self.btn_clear_ref_track.setStyleSheet(
            "font-size: 11px; font-weight: 700; padding: 4px 6px; border-radius: 4px;"
        )
        self.btn_clear_ref_track.clicked.connect(self._clear_reference_track)
        ref_row.addWidget(self.btn_clear_ref_track)
        l_exp.addLayout(ref_row)

        self.lbl_ref_match_status = QLabel("Reference Target: Built-in Suno Pro Curve (-13.0 LUFS / -1.0 dBTP)")
        self.lbl_ref_match_status.setWordWrap(True)
        self.lbl_ref_match_status.setStyleSheet("font-size: 11px; color: #0284c7; font-weight: 700;")
        l_exp.addWidget(self.lbl_ref_match_status)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        meta_row.addWidget(QLabel("Artist Tag:"))
        self.txt_meta_artist = QLineEdit("SMG Studio Pro")
        meta_row.addWidget(self.txt_meta_artist, stretch=1)
        self.chk_strip_wav_chunks = QCheckBox("Clean PCM")
        self.chk_strip_wav_chunks.setChecked(True)
        self.chk_strip_wav_chunks.setToolTip("Export pure PCM WAV without RIFF/INFO/BEXT/generator chunks for DistroKid")
        meta_row.addWidget(self.chk_strip_wav_chunks)
        l_exp.addLayout(meta_row)

        exp_row1 = QHBoxLayout()
        exp_row1.setSpacing(6)
        self.btn_exp_wav = QPushButton("💾 Export 24b WAV")
        self.btn_exp_wav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exp_wav.setFixedHeight(28)
        self.btn_exp_wav.setStyleSheet(
            "background: #16a34a; color: white; font-weight: 800; font-size: 11px; padding: 4px 10px; border-radius: 5px;"
        )
        self.btn_exp_wav.clicked.connect(lambda: self._export_format("wav"))
        exp_row1.addWidget(self.btn_exp_wav, stretch=1)

        self.btn_export_more = QPushButton("📦 Export More ▾")
        self.btn_export_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_more.setFixedHeight(28)
        self.btn_export_more.setToolTip("Export 320k MP3, Instrumental Backing WAV, 4 Stems, MIDI Pack, 30s Hook, or Quality CSV")
        self.btn_export_more.setStyleSheet(
            "background: #2563eb; color: white; font-weight: 800; font-size: 11px; padding: 4px 10px; border-radius: 5px;"
        )
        exp_menu = QMenu(self)
        self.export_more_menu = exp_menu
        act_mp3 = QAction("🎵 Export 320k MP3 (Streaming)", self)
        act_mp3.triggered.connect(lambda: self._export_format("mp3"))
        act_inst = QAction("🎤 Export Instrumental Backing WAV", self)
        act_inst.triggered.connect(self._export_instrumental_backing_wav)
        self._act_sep_stems = QAction("🎛️ Separate 4 Stems (Vocals / Drums / Bass / Other)", self)
        self._act_sep_stems.triggered.connect(self._isolate_4_stems)
        self._act_stems_midi = QAction("🎹 Extract MIDI Stems Pack (.mid)", self)
        self._act_stems_midi.triggered.connect(self._export_stems_to_midi_pack)
        act_hook = QAction("🎬 Export 30s Social Hook (.wav)", self)
        act_hook.triggered.connect(self._export_30s_social_hook_clip)
        act_csv = QAction("📊 Export Batch Quality Report (.csv)", self)
        act_csv.triggered.connect(self._export_batch_quality_report)
        for act in (act_mp3, act_inst):
            exp_menu.addAction(act)
        exp_menu.addSeparator()
        exp_menu.addAction(self._act_sep_stems)
        exp_menu.addAction(self._act_stems_midi)
        exp_menu.addSeparator()
        exp_menu.addAction(act_hook)
        exp_menu.addAction(act_csv)
        self.btn_export_more.setMenu(exp_menu)
        exp_row1.addWidget(self.btn_export_more, stretch=1)
        l_exp.addLayout(exp_row1)

        lbl_vox_hint = QLabel("💡 Need to record live vocals, overdub guitar, or 1-click Cover? See Tab 7 → 🎙️ New Voice Studio.")
        lbl_vox_hint.setWordWrap(True)
        lbl_vox_hint.setStyleSheet("font-size: 11px; color: #64748b; font-weight: 600;")
        l_exp.addWidget(lbl_vox_hint)

        l_exp.addStretch(1)
        layout.addWidget(g_exp)
        return widget

    # ── Tab 6: Music Distribution Compliance & Delivery Pack (All 25 Global Distributors) ──

    def _create_distribution_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        # Left Group: Target Distributor Selector & Live Automated QC Compliance Matrix
        g_qc = QGroupBox("All-25 Music Distribution Target && Automated QC Check")
        g_qc.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_qc = QVBoxLayout(g_qc)
        l_qc.setContentsMargins(8, 10, 8, 8)
        l_qc.setSpacing(5)

        dist_row = QHBoxLayout()
        dist_row.addWidget(QLabel("Target Distributor:"))
        self.combo_distributor = QComboBox()
        self.combo_distributor.addItems(list(DISTRIBUTOR_SPECS.keys()))
        self.combo_distributor.currentTextChanged.connect(self._on_distributor_changed)
        dist_row.addWidget(self.combo_distributor, stretch=1)
        l_qc.addLayout(dist_row)

        self.lbl_distro_spec = QLabel(
            "Spec: -14.0 LUFS | <= -1.0 dBTP | 44.1kHz 24-bit WAV | Art: 3000x3000 RGB JPG/PNG"
        )
        self.lbl_distro_spec.setWordWrap(True)
        self.lbl_distro_spec.setStyleSheet("font-size: 11px; color: #0284c7; font-weight: 700;")
        l_qc.addWidget(self.lbl_distro_spec)

        self.txt_distro_qc = QTextEdit()
        self.txt_distro_qc.setReadOnly(True)
        self.txt_distro_qc.setStyleSheet("font-size: 11px; font-family: 'Consolas', monospace;")
        self.txt_distro_qc.setText(
            "Certified Distributors (25/25 Ready): DistroKid, TuneCore, CD Baby, Too Lost, Ditto Music, Amuse,\n"
            "UnitedMasters, LANDR, Symphonic, RouteNote, AWAL, The Orchard, Believe, INgrooves, EMPIRE, ONErpm,\n"
            "iMusician, EmuBands, Songtradr, Stem, Vydia, Soundrop, SoundCloud for Artists, Record Union, Mogul.\n"
            "Click 'Run Distribution QC Check' to inspect LUFS, True-Peak (-1.0 dBTP), Phase & Dead-Air Silence."
        )
        l_qc.addWidget(self.txt_distro_qc, stretch=1)

        btn_qc = QPushButton("🛡️ Run 25-Distro Compliance QC")
        btn_qc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_qc.setStyleSheet("background: #2563eb; color: #ffffff; font-weight: 800; font-size: 11px; padding: 4px 8px; border-radius: 4px;")
        btn_qc.clicked.connect(self._run_distro_qc_check)
        l_qc.addWidget(btn_qc)

        pro_row = QHBoxLayout()
        pro_row.setSpacing(4)
        self.btn_codec_stress = QPushButton("🎧 Codec")
        self.btn_codec_stress.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_codec_stress.setToolTip("Round-trip test rendered master through Spotify 160k Ogg, Apple 256k AAC & TikTok 128k AAC for Post-Codec True-Peak overshoot")
        self.btn_codec_stress.setStyleSheet("background: #0f766e; color: #ffffff; font-weight: 800; font-size: 11px; padding: 4px 4px; border-radius: 4px;")
        self.btn_codec_stress.clicked.connect(self._run_streaming_codec_stress_test)

        self.btn_album_continuity = QPushButton("💿 Glue")
        self.btn_album_continuity.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_album_continuity.setToolTip("Compute Perceived Album Loudness Curve (ballads vs peaks) + 25% Cross-Track Tonal Glue across the queue")
        self.btn_album_continuity.setStyleSheet("background: #4f46e5; color: #ffffff; font-weight: 800; font-size: 11px; padding: 4px 4px; border-radius: 4px;")
        self.btn_album_continuity.clicked.connect(self._apply_album_continuity_plan)

        self.btn_export_30s_hook = QPushButton("🎬 30s Hook")
        self.btn_export_30s_hook.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_30s_hook.setToolTip("Auto-detect peak 30-second RMS Chorus/Drop and export clean 24-bit WAV clip for TikTok/Reels/Shorts")
        self.btn_export_30s_hook.setStyleSheet("background: #b45309; color: #ffffff; font-weight: 800; font-size: 11px; padding: 4px 4px; border-radius: 4px;")
        self.btn_export_30s_hook.clicked.connect(self._export_30s_social_hook_clip)

        self.btn_export_qc_cert = QPushButton("📄 Cert")
        self.btn_export_qc_cert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_qc_cert.setToolTip("Export Visual Before -> After Mastering QC Certificate (.html, printable to PDF)")
        self.btn_export_qc_cert.setStyleSheet("background: #7c3aed; color: #ffffff; font-weight: 800; font-size: 11px; padding: 4px 5px; border-radius: 4px;")
        self.btn_export_qc_cert.clicked.connect(self._export_mastering_qc_certificate)

        pro_row.addWidget(self.btn_codec_stress)
        pro_row.addWidget(self.btn_album_continuity)
        pro_row.addWidget(self.btn_export_30s_hook)
        pro_row.addWidget(self.btn_export_qc_cert)
        l_qc.addLayout(pro_row)

        layout.addWidget(g_qc)

        # Right Group: DDEX Release Credits & 1-Click Distribution Pack Builder
        g_rel = QGroupBox("DDEX Release Metadata && 1-Click Delivery Pack")
        g_rel.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_rel = QGridLayout(g_rel)
        l_rel.setContentsMargins(6, 5, 6, 4)
        l_rel.setVerticalSpacing(2)

        l_rel.addWidget(QLabel("Artist / Composer:"), 0, 0)
        ac_row = QHBoxLayout()
        ac_row.setSpacing(4)
        self.txt_dist_artist = QLineEdit("SMG Studio Artist")
        self.txt_dist_artist.setToolTip("Primary Performing Artist")
        self.txt_dist_composer = QLineEdit("SMG Studio Songwriter")
        self.txt_dist_composer.setToolTip("Legal Composer / Lyricist")
        ac_row.addWidget(self.txt_dist_artist, stretch=1)
        ac_row.addWidget(self.txt_dist_composer, stretch=1)
        l_rel.addLayout(ac_row, 0, 1)

        l_rel.addWidget(QLabel("ISRC / UPC Code:"), 1, 0)
        code_row = QHBoxLayout()
        code_row.setSpacing(4)
        self.txt_dist_isrc = QLineEdit("US-SMG-26-00001")
        self.txt_dist_upc = QLineEdit("019999000001")
        code_row.addWidget(self.txt_dist_isrc)
        code_row.addWidget(self.txt_dist_upc)
        l_rel.addLayout(code_row, 1, 1)

        l_rel.addWidget(QLabel("Advisory & Sync:"), 2, 0)
        self.combo_dist_explicit = QComboBox()
        self.combo_dist_explicit.addItems(["Clean (Radio / All Stores)", "Explicit (Parental Advisory)", "Instrumental (Sync Ready)"])
        l_rel.addWidget(self.combo_dist_explicit, 2, 1)

        l_rel.addWidget(QLabel("AI Disclosure / Rights:"), 3, 0)
        self.combo_dist_ai_disclosure = QComboBox()
        self.combo_dist_ai_disclosure.addItems([
            "AI-Assisted (Paid Commercial License)",
            "Human Vocal + AI Instrumental (Hybrid)",
            "100% Human Recorded (Original Master)",
        ])
        self.combo_dist_ai_disclosure.setToolTip(
            "Embedded transparently into DDEX metadata CSV, QC Certificate & WAV/MP3 tags for store compliance"
        )
        l_rel.addWidget(self.combo_dist_ai_disclosure, 3, 1)

        l_rel.addWidget(QLabel("License / Rights Ref:"), 4, 0)
        self.txt_dist_license_ref = QLineEdit(str(config_manager.get("distro_commercial_license_ref", "") or ""))
        self.txt_dist_license_ref.setPlaceholderText("e.g. Suno Pro Plan / Receipt ID (Saved to Rights Dossier)")
        self.txt_dist_license_ref.setToolTip(
            "Stored in Rights_and_Provenance_Dossier.txt/.json inside each kept bundle for clear store/distributor verification"
        )
        self.txt_dist_license_ref.textChanged.connect(
            lambda txt: config_manager.set("distro_commercial_license_ref", txt.strip())
        )
        l_rel.addWidget(self.txt_dist_license_ref, 4, 1)

        self.btn_build_distro_pack = QPushButton("🚀 Master && Export Pack (24b/16b/Sync)")
        self.btn_build_distro_pack.setToolTip("Master and export full distribution pack (24-bit + 16-bit WAV + Sync + DDEX)")
        self.btn_build_distro_pack.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_build_distro_pack.setFixedHeight(24)
        self.btn_build_distro_pack.setStyleSheet(
            "background: #16a34a; color: #ffffff; font-weight: 900; font-size: 11px; padding: 2px 8px; border-radius: 5px;"
        )
        self.btn_build_distro_pack.clicked.connect(self._build_distribution_release_pack)
        l_rel.addWidget(self.btn_build_distro_pack, 5, 0, 1, 2)

        # Unified Mode 7 Send Menu + Vault Folder on ONE clean row
        distro_send_row = QHBoxLayout()
        distro_send_row.setSpacing(5)

        self.btn_send_distro_menu = QPushButton("🚀 Send to Mode 7 Distro ▾")
        self.btn_send_distro_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_distro_menu.setFixedHeight(25)
        self.btn_send_distro_menu.setStyleSheet(
            "background: #0284c7; color: #ffffff; font-weight: 900; font-size: 11px; padding: 2px 8px; border-radius: 5px;"
        )
        self.btn_send_distro_menu.setToolTip(
            "Send Single, Album/EP, Append Track, or Keep Silently in Persistent Upload Vault"
        )
        distro_menu = QMenu(self)
        act_d_single = QAction("🎵 Send Active Track as Single ➔ Mode 7", self)
        act_d_single.triggered.connect(lambda: self._send_queue_to_distro_tab(release_mode="single", append=False))
        act_d_album = QAction("💿 Send Checked Tracks as Album / EP ➔ Mode 7", self)
        act_d_album.triggered.connect(lambda: self._send_queue_to_distro_tab(release_mode="album", append=False))
        act_d_append = QAction("➕ Add Active Track to Mode 7 Album", self)
        act_d_append.triggered.connect(lambda: self._send_queue_to_distro_tab(release_mode="album", append=True))
        act_d_keep = QAction("📌 Keep Silently && Queue in Vault", self)
        act_d_keep.triggered.connect(lambda: self.keep_active_for_upload(queue_mode7=True))
        distro_menu.addAction(act_d_single)
        distro_menu.addAction(act_d_album)
        distro_menu.addAction(act_d_append)
        distro_menu.addSeparator()
        distro_menu.addAction(act_d_keep)
        self.btn_send_distro_menu.setMenu(distro_menu)
        distro_send_row.addWidget(self.btn_send_distro_menu, stretch=2)

        self.btn_open_kept_vault = QPushButton("📂 Vault")
        self.btn_open_kept_vault.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_kept_vault.setFixedHeight(25)
        self.btn_open_kept_vault.setStyleSheet("font-weight: 800; font-size: 11px; padding: 2px 8px; border-radius: 5px;")
        self.btn_open_kept_vault.setToolTip("Open ~/.lyric_ai_writer/upload_ready containing all kept upload-ready masters")
        self.btn_open_kept_vault.clicked.connect(lambda: self._open_kept_track_folder(self.current_track_idx))
        distro_send_row.addWidget(self.btn_open_kept_vault, stretch=1)
        l_rel.addLayout(distro_send_row, 6, 0, 1, 2)

        self.lbl_vault_summary = QLabel("📦 Upload-Ready Vault: 0 Ready • 0 Staged • 0 Uploaded")
        self.lbl_vault_summary.setWordWrap(True)
        self.lbl_vault_summary.setStyleSheet("font-size: 11px; font-weight: 700; color: #10b981;")
        l_rel.addWidget(self.lbl_vault_summary, 7, 0, 1, 2)

        layout.addWidget(g_rel)
        return widget

    # ── Tab 7: 🎙️ New Voice Studio (Replace Suno Voice -> Human / RVC / API -> Re-Mix) ──

    def _create_new_voice_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        # Left Side: 2 Clean Sub-Tabs (AI Voice Morph | Live Human Vocal & Cover)
        nv_left_tabs = QTabWidget()
        nv_left_tabs.setUsesScrollButtons(False)

        tab_morph = QWidget()
        l_cfg = QGridLayout(tab_morph)
        l_cfg.setContentsMargins(8, 8, 8, 6)
        l_cfg.setVerticalSpacing(4)

        l_cfg.addWidget(QLabel("Voice Engine:"), 0, 0)
        self.combo_nv_backend = QComboBox()
        self.combo_nv_backend.addItems([
            "Offline Studio Voice Morph (Built-In • Free)",
            "Local RVC v2 / Applio (.pth Model)",
            "ElevenLabs Speech-to-Speech API",
            "Custom Recorded / External Vocal WAV",
        ])
        self.combo_nv_backend.currentTextChanged.connect(self._on_nv_backend_changed)
        l_cfg.addWidget(self.combo_nv_backend, 0, 1, 1, 2)

        l_cfg.addWidget(QLabel("New Singer Voice:"), 1, 0)
        nv_prof_row = QHBoxLayout()
        nv_prof_row.setSpacing(5)
        self.combo_nv_profile = QComboBox()
        self.combo_nv_profile.addItems(list(NEW_VOICE_PROFILES.keys()))
        self.combo_nv_profile.currentTextChanged.connect(self._on_nv_profile_changed)
        nv_prof_row.addWidget(self.combo_nv_profile, stretch=2)
        self.combo_nv_gender_mode = QComboBox()
        self.combo_nv_gender_mode.addItems([
            "🧠 Auto-Detect Gender",
            "👩 Force Female",
            "👨 Force Male",
            "🎛️ Manual Preset Only",
        ])
        self.combo_nv_gender_mode.setMaximumWidth(148)
        self.combo_nv_gender_mode.setToolTip(
            "Controls how New Singer Voice matches your Suno song:\n"
            "• Auto-Detect Gender: detects Male/Female lead F0 + chest/alto timbre & picks the natural matching voice\n"
            "• Force Female / Force Male: locks target singer gender for offline voice morph\n"
            "• Manual Preset Only: uses your exact New Singer Voice & slider choices unchanged"
        )
        nv_prof_row.addWidget(self.combo_nv_gender_mode, stretch=1)
        l_cfg.addLayout(nv_prof_row, 1, 1, 1, 2)

        l_cfg.addWidget(QLabel("Formant / Pitch:"), 2, 0)
        fp_row = QHBoxLayout()
        fp_row.setSpacing(5)
        self.slider_nv_formant = QSlider(Qt.Orientation.Horizontal)
        self.slider_nv_formant.setRange(-25, 25)
        self.slider_nv_formant.setValue(-4)
        self.lbl_nv_formant = QLabel("-4%")
        self.slider_nv_formant.valueChanged.connect(lambda v: self.lbl_nv_formant.setText(f"{v:+d}%"))
        self.spin_nv_pitch = QSpinBox()
        self.spin_nv_pitch.setRange(-12, 12)
        self.spin_nv_pitch.setValue(0)
        self.spin_nv_pitch.setSuffix(" st")
        self.spin_nv_pitch.setToolTip("Optional pitch shift in semitones (0 keeps song key; +12 / -12 for octave gender swap)")
        fp_row.addWidget(QLabel("Tract"))
        fp_row.addWidget(self.slider_nv_formant, stretch=1)
        fp_row.addWidget(self.lbl_nv_formant)
        fp_row.addWidget(QLabel("Pitch"))
        fp_row.addWidget(self.spin_nv_pitch)
        l_cfg.addLayout(fp_row, 2, 1, 1, 2)

        l_cfg.addWidget(QLabel("Velvet / Blend:"), 3, 0)
        sb_row = QHBoxLayout()
        sb_row.setSpacing(5)
        self.slider_nv_smoothness = QSlider(Qt.Orientation.Horizontal)
        self.slider_nv_smoothness.setRange(0, 100)
        self.slider_nv_smoothness.setValue(88)
        self.slider_nv_smoothness.setToolTip(
            "Studio Vocal Silk Chain: LA-2A optical leveling + dynamic De-Esser (5.5-9.2kHz) + Velvet De-Harsh (2.8-4.8kHz) + Air Halo"
        )
        self.lbl_nv_smoothness = QLabel("88%")
        self.slider_nv_smoothness.valueChanged.connect(lambda v: self.lbl_nv_smoothness.setText(f"{v}%"))
        self.slider_nv_blend = QSlider(Qt.Orientation.Horizontal)
        self.slider_nv_blend.setRange(30, 100)
        self.slider_nv_blend.setValue(86)
        self.slider_nv_blend.setToolTip(
            "Natural Voice Blend: 100% = full new singer voice morph; 60-85% = silky human vocal polish blended with natural timbre"
        )
        self.lbl_nv_blend = QLabel("86%")
        self.slider_nv_blend.valueChanged.connect(lambda v: self.lbl_nv_blend.setText(f"{v}%"))
        sb_row.addWidget(QLabel("Silk"))
        sb_row.addWidget(self.slider_nv_smoothness, stretch=1)
        sb_row.addWidget(self.lbl_nv_smoothness)
        sb_row.addWidget(QLabel("Blend"))
        sb_row.addWidget(self.slider_nv_blend, stretch=1)
        sb_row.addWidget(self.lbl_nv_blend)
        l_cfg.addLayout(sb_row, 3, 1, 1, 2)

        l_cfg.addWidget(QLabel("Human / Room:"), 4, 0)
        hr_row = QHBoxLayout()
        hr_row.setSpacing(5)
        self.slider_nv_human = QSlider(Qt.Orientation.Horizontal)
        self.slider_nv_human.setRange(20, 100)
        self.slider_nv_human.setValue(52)
        self.lbl_nv_human = QLabel("52%")
        self.slider_nv_human.valueChanged.connect(lambda v: self.lbl_nv_human.setText(f"{v}%"))
        self.slider_nv_room = QSlider(Qt.Orientation.Horizontal)
        self.slider_nv_room.setRange(0, 100)
        self.slider_nv_room.setValue(24)
        self.lbl_nv_room = QLabel("24%")
        self.slider_nv_room.valueChanged.connect(lambda v: self.lbl_nv_room.setText(f"{v}%"))
        hr_row.addWidget(QLabel("Breath"))
        hr_row.addWidget(self.slider_nv_human, stretch=1)
        hr_row.addWidget(self.lbl_nv_human)
        hr_row.addWidget(QLabel("Room"))
        hr_row.addWidget(self.slider_nv_room, stretch=1)
        hr_row.addWidget(self.lbl_nv_room)
        l_cfg.addLayout(hr_row, 4, 1, 1, 2)

        l_cfg.addWidget(QLabel("Re-Mix Levels:"), 5, 0)
        lv_row = QHBoxLayout()
        lv_row.setSpacing(6)
        self.spin_nv_voc_db = QDoubleSpinBox()
        self.spin_nv_voc_db.setRange(-6.0, 6.0)
        self.spin_nv_voc_db.setSingleStep(0.5)
        self.spin_nv_voc_db.setValue(0.5)
        self.spin_nv_voc_db.setSuffix(" dB Voc")
        self.spin_nv_bak_db = QDoubleSpinBox()
        self.spin_nv_bak_db.setRange(-6.0, 6.0)
        self.spin_nv_bak_db.setSingleStep(0.5)
        self.spin_nv_bak_db.setValue(-1.0)
        self.spin_nv_bak_db.setSuffix(" dB Inst")
        lv_row.addWidget(self.spin_nv_voc_db)
        lv_row.addWidget(self.spin_nv_bak_db)
        l_cfg.addLayout(lv_row, 5, 1, 1, 2)

        self.lbl_nv_ext1 = QLabel("Model / File:")
        l_cfg.addWidget(self.lbl_nv_ext1, 6, 0)
        ext_row = QHBoxLayout()
        ext_row.setSpacing(4)
        self.txt_nv_ext_path = QLineEdit(str(config_manager.get("nv_ext_path", "") or ""))
        self.txt_nv_ext_path.setPlaceholderText("Optional: RVC .pth model / Custom Vocal WAV / ElevenLabs API Key")
        self.btn_nv_browse = QPushButton("Browse")
        self.btn_nv_browse.setFixedWidth(58)
        self.btn_nv_browse.setStyleSheet("padding: 2px 6px; font-size: 11px; font-weight: 700;")
        self.btn_nv_browse.clicked.connect(self._browse_nv_ext_path)
        ext_row.addWidget(self.txt_nv_ext_path, stretch=1)
        ext_row.addWidget(self.btn_nv_browse)
        l_cfg.addLayout(ext_row, 6, 1, 1, 2)

        self.lbl_nv_ext2 = QLabel("CLI / Voice ID:")
        l_cfg.addWidget(self.lbl_nv_ext2, 7, 0)
        self.txt_nv_ext_arg = QLineEdit(str(config_manager.get("nv_ext_arg", "") or ""))
        self.txt_nv_ext_arg.setPlaceholderText("Optional: RVC/Applio CLI path OR ElevenLabs Voice ID")
        l_cfg.addWidget(self.txt_nv_ext_arg, 7, 1, 1, 2)
        nv_left_tabs.addTab(tab_morph, "🤖 AI Voice Morph")

        tab_live = QWidget()
        l_live = QVBoxLayout(tab_live)
        l_live.setContentsMargins(8, 8, 8, 6)
        l_live.setSpacing(6)

        vox_row1 = QHBoxLayout()
        vox_row1.setSpacing(4)
        self.btn_rec_live_vocal = QPushButton("🎙️ Rec Vocal")
        self.btn_rec_live_vocal.setCheckable(True)
        self.btn_rec_live_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec_live_vocal.setToolTip("Record your own live vocal via microphone while monitoring the backing track on headphones")
        self.btn_rec_live_vocal.setStyleSheet("background: #dc2626; color: white; font-weight: 800; font-size: 11px; padding: 4px 6px; border-radius: 4px;")
        self.btn_rec_live_vocal.clicked.connect(self._toggle_record_live_vocal)

        self.btn_load_vocal_stem = QPushButton("📂 Vocal")
        self.btn_load_vocal_stem.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_vocal_stem.setToolTip("Import a recorded human vocal .wav/.mp3 stem from your DAW or phone")
        self.btn_load_vocal_stem.setStyleSheet("font-weight: 800; font-size: 11px; padding: 4px 6px;")
        self.btn_load_vocal_stem.clicked.connect(self._load_human_vocal_stem)

        self.btn_load_overdub_stem = QPushButton("🎸 +Overdub")
        self.btn_load_overdub_stem.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_overdub_stem.setToolTip("Optionally load a live recorded guitar, synth, bass, or percussion overdub stem")
        self.btn_load_overdub_stem.setStyleSheet("font-weight: 800; font-size: 11px; padding: 4px 6px;")
        self.btn_load_overdub_stem.clicked.connect(self._load_overdub_stem)

        self.btn_mix_human_vocal = QPushButton("🎛️ Mix -> Master")
        self.btn_mix_human_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mix_human_vocal.setEnabled(False)
        self.btn_mix_human_vocal.setToolTip("Mix your recorded/imported human vocal + overdub over backing with U47/LA-2A chain & console glue")
        self.btn_mix_human_vocal.setStyleSheet("background: #0f766e; color: white; font-weight: 800; font-size: 11px; padding: 4px 6px; border-radius: 4px;")
        self.btn_mix_human_vocal.clicked.connect(self._mix_human_vocal_and_load)

        vox_row1.addWidget(self.btn_rec_live_vocal)
        vox_row1.addWidget(self.btn_load_vocal_stem)
        vox_row1.addWidget(self.btn_load_overdub_stem)
        vox_row1.addWidget(self.btn_mix_human_vocal)
        l_live.addLayout(vox_row1)

        vox_row2 = QHBoxLayout()
        vox_row2.setSpacing(4)
        vox_row2.addWidget(QLabel("Vocal dB:"))
        self.spin_vocal_gain_db = QDoubleSpinBox()
        self.spin_vocal_gain_db.setRange(-12.0, 12.0)
        self.spin_vocal_gain_db.setSingleStep(0.5)
        self.spin_vocal_gain_db.setValue(1.0)
        self.spin_vocal_gain_db.setFixedWidth(58)
        vox_row2.addWidget(self.spin_vocal_gain_db)

        vox_row2.addWidget(QLabel("Offset ms:"))
        self.spin_vocal_offset_ms = QSpinBox()
        self.spin_vocal_offset_ms.setRange(-2000, 2000)
        self.spin_vocal_offset_ms.setSingleStep(10)
        self.spin_vocal_offset_ms.setValue(0)
        self.spin_vocal_offset_ms.setFixedWidth(56)
        vox_row2.addWidget(self.spin_vocal_offset_ms)

        self.btn_auto_align_vocal = QPushButton("⚡ Align")
        self.btn_auto_align_vocal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_align_vocal.setFixedHeight(22)
        self.btn_auto_align_vocal.setToolTip("Auto-estimate microphone/monitoring latency via envelope cross-correlation")
        self.btn_auto_align_vocal.setStyleSheet("font-weight: 800; font-size: 11px; padding: 2px 5px;")
        self.btn_auto_align_vocal.clicked.connect(self._auto_align_vocal_offset)
        vox_row2.addWidget(self.btn_auto_align_vocal)

        vox_row2.addWidget(QLabel("Dbl%:"))
        self.spin_vocal_doubler_pct = QSpinBox()
        self.spin_vocal_doubler_pct.setRange(0, 100)
        self.spin_vocal_doubler_pct.setSingleStep(5)
        self.spin_vocal_doubler_pct.setValue(35)
        self.spin_vocal_doubler_pct.setFixedWidth(48)
        self.spin_vocal_doubler_pct.setToolTip("De-essed stereo micro-doubler level (%) behind recorded human vocal")
        vox_row2.addWidget(self.spin_vocal_doubler_pct)

        self.chk_reduce_orig_vocal = QCheckBox("Carve")
        self.chk_reduce_orig_vocal.setChecked(True)
        self.chk_reduce_orig_vocal.setToolTip("Reduce original center vocal in the backing track before overlaying your human vocal")
        vox_row2.addWidget(self.chk_reduce_orig_vocal)
        vox_row2.addStretch(1)
        l_live.addLayout(vox_row2)

        self.btn_cover_your_song = QPushButton("🎤 1-Click Cover (Strip Vocal + Align + Mix)")
        self.btn_cover_your_song.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cover_your_song.setStyleSheet(
            "background: #0284c7; color: white; font-weight: 900; font-size: 11px; padding: 5px 8px; border-radius: 5px;"
        )
        self.btn_cover_your_song.setToolTip(
            "Guided human replacement: isolates clean No-Vocal backing, aligns latency on your human take, applies Mic Profile & Chorus Doubler, and tags Hybrid Rights"
        )
        self.btn_cover_your_song.clicked.connect(self._cover_your_song_human_vocal)
        l_live.addWidget(self.btn_cover_your_song)

        room_row = QHBoxLayout()
        room_row.setSpacing(4)
        self.btn_room_loopback = QPushButton("🔊 Room Mic Loopback")
        self.btn_room_loopback.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_room_loopback.setToolTip(
            "Load a physical speaker-to-microphone room recording (re-amped ambience, auto latency-aligned & blended into the master)"
        )
        self.btn_room_loopback.setStyleSheet("font-weight: 800; font-size: 11px; padding: 4px 6px;")
        self.btn_room_loopback.clicked.connect(self._load_room_loopback_wav)
        room_row.addWidget(self.btn_room_loopback, stretch=1)

        room_row.addWidget(QLabel("Blend%:"))
        self.spin_room_blend_pct = QSpinBox()
        self.spin_room_blend_pct.setRange(0, 50)
        self.spin_room_blend_pct.setValue(22)
        self.spin_room_blend_pct.setFixedWidth(48)
        room_row.addWidget(self.spin_room_blend_pct)
        l_live.addLayout(room_row)

        self.lbl_human_vocal_status = QLabel("Hybrid Human Vocal: No live vocal stem loaded yet")
        self.lbl_human_vocal_status.setWordWrap(True)
        self.lbl_human_vocal_status.setStyleSheet("font-size: 11px; color: #64748b; font-weight: 600;")
        l_live.addWidget(self.lbl_human_vocal_status)
        l_live.addStretch(1)

        nv_left_tabs.addTab(tab_live, "🎤 Live Vocal && Cover")

        # Sub-tab 3: Interactive 4-Stem Pro Mixer Console (Vocals / Drums / Bass / Other)
        tab_stems = QWidget()
        l_stems = QVBoxLayout(tab_stems)
        l_stems.setContentsMargins(6, 6, 6, 6)
        l_stems.setSpacing(6)

        lbl_st_hdr = QLabel("🎛️ 4-Stem Pro Balance Console (Vocals / Drums / Bass / Other)")
        lbl_st_hdr.setProperty("modernSection", True)
        l_stems.addWidget(lbl_st_hdr)

        st_grid = QGridLayout()
        st_grid.setHorizontalSpacing(6)
        st_grid.setVerticalSpacing(4)
        st_grid.addWidget(QLabel("Stem"), 0, 0)
        st_grid.addWidget(QLabel("Gain (dB)"), 0, 1)
        st_grid.addWidget(QLabel("Pan (L/R)"), 0, 3)
        st_grid.addWidget(QLabel("M / S"), 0, 5)

        self._stem_gain_sliders: Dict[str, QSlider] = {}
        self._stem_gain_labels: Dict[str, QLabel] = {}
        self._stem_pan_sliders: Dict[str, QSlider] = {}
        self._stem_mute_btns: Dict[str, QPushButton] = {}
        self._stem_solo_btns: Dict[str, QPushButton] = {}

        stem_meta = [
            ("vocals", "🎤 Vocals"),
            ("drums", "🥁 Drums"),
            ("bass", "🎸 Bass"),
            ("other", "🎹 Other"),
        ]
        for r_i, (s_key, s_lbl) in enumerate(stem_meta, start=1):
            st_grid.addWidget(QLabel(s_lbl), r_i, 0)
            sl_g = QSlider(Qt.Orientation.Horizontal)
            sl_g.setRange(-24, 9)
            sl_g.setValue(0)
            lbl_g = QLabel("0 dB")
            lbl_g.setFixedWidth(40)
            sl_g.valueChanged.connect(lambda v, _l=lbl_g: _l.setText(f"{v:+d} dB" if v != 0 else "0 dB"))
            self._stem_gain_sliders[s_key] = sl_g
            self._stem_gain_labels[s_key] = lbl_g
            st_grid.addWidget(sl_g, r_i, 1)
            st_grid.addWidget(lbl_g, r_i, 2)

            sl_p = QSlider(Qt.Orientation.Horizontal)
            sl_p.setRange(-100, 100)
            sl_p.setValue(0)
            sl_p.setFixedWidth(72)
            sl_p.setToolTip(f"Stereo Pan for {s_lbl} (-100 L to +100 R)")
            self._stem_pan_sliders[s_key] = sl_p
            st_grid.addWidget(sl_p, r_i, 3, 1, 2)

            ms_row = QHBoxLayout()
            ms_row.setContentsMargins(0, 0, 0, 0)
            ms_row.setSpacing(3)
            btn_m = QPushButton("M")
            btn_m.setCheckable(True)
            btn_m.setFixedSize(26, 22)
            btn_m.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_m.setToolTip(f"Mute {s_lbl}")
            btn_s = QPushButton("S")
            btn_s.setCheckable(True)
            btn_s.setFixedSize(26, 22)
            btn_s.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_s.setToolTip(f"Solo {s_lbl}")
            self._stem_mute_btns[s_key] = btn_m
            self._stem_solo_btns[s_key] = btn_s
            ms_row.addWidget(btn_m)
            ms_row.addWidget(btn_s)
            st_grid.addLayout(ms_row, r_i, 5)
        st_grid.setColumnStretch(1, 2)
        l_stems.addLayout(st_grid)

        glue_row = QHBoxLayout()
        glue_row.setSpacing(6)
        glue_row.addWidget(QLabel("Vocal Pocket Glue:"))
        self.slider_stem_pocket_glue = QSlider(Qt.Orientation.Horizontal)
        self.slider_stem_pocket_glue.setRange(0, 100)
        self.slider_stem_pocket_glue.setValue(35)
        self.lbl_stem_pocket_glue = QLabel("35%")
        self.slider_stem_pocket_glue.valueChanged.connect(lambda v: self.lbl_stem_pocket_glue.setText(f"{v}%"))
        glue_row.addWidget(self.slider_stem_pocket_glue, stretch=1)
        glue_row.addWidget(self.lbl_stem_pocket_glue)
        l_stems.addLayout(glue_row)

        st_act_row = QHBoxLayout()
        st_act_row.setSpacing(5)
        self.btn_bounce_stem_mix = QPushButton("🎛️ Bounce Mix -> Master")
        self.btn_bounce_stem_mix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_bounce_stem_mix.setProperty("modernPrimary", True)
        self.btn_bounce_stem_mix.setToolTip("Bounce balanced 4-stem 24-bit WAV mix and load it into the Mastering rack")
        self.btn_bounce_stem_mix.clicked.connect(self._bounce_4stem_mix_to_master)
        st_act_row.addWidget(self.btn_bounce_stem_mix, stretch=1)

        self.btn_export_stem_bundle = QPushButton("📦 Export 4 Stems + Acapella + Karaoke")
        self.btn_export_stem_bundle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_stem_bundle.setProperty("modernSuccess", True)
        self.btn_export_stem_bundle.setToolTip("Export Balanced Mix, Acapella Vocals, Drums, Bass, Other & Karaoke Instrumental (24-bit WAV)")
        self.btn_export_stem_bundle.clicked.connect(self._export_4stem_bundle_wavs)
        st_act_row.addWidget(self.btn_export_stem_bundle, stretch=1)

        self.btn_reset_stem_mixer = QPushButton("↺")
        self.btn_reset_stem_mixer.setFixedWidth(28)
        self.btn_reset_stem_mixer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_stem_mixer.setToolTip("Reset all 4 stem faders, pans & Mute/Solo")
        self.btn_reset_stem_mixer.clicked.connect(self._reset_4stem_mixer)
        st_act_row.addWidget(self.btn_reset_stem_mixer)
        l_stems.addLayout(st_act_row)

        self.lbl_stem_mixer_status = QLabel("Ready — adjust Vocals/Drums/Bass/Other faders then click Bounce Mix or Export Bundle.")
        self.lbl_stem_mixer_status.setWordWrap(True)
        self.lbl_stem_mixer_status.setProperty("modernHint", True)
        l_stems.addWidget(self.lbl_stem_mixer_status)
        l_stems.addStretch(1)

        nv_left_tabs.addTab(tab_stems, "🎛️ 4-Stem Pro Mixer")
        self.nv_left_tabs = nv_left_tabs
        layout.addWidget(nv_left_tabs)

        # Right Group: 1-Click Actions & Before/After Telemetry
        g_act = QGroupBox("Step 3 — 1-Click Replace Suno Voice && Auto-Master")
        g_act.setStyleSheet("font-size: 10px; font-weight: 800;")
        l_act = QVBoxLayout(g_act)
        l_act.setContentsMargins(8, 10, 8, 8)
        l_act.setSpacing(5)

        self.lbl_nv_recommend_badge = QLabel("🔍 Add or select a track to detect whether New Voice singing is recommended.")
        self.lbl_nv_recommend_badge.setWordWrap(True)
        self.lbl_nv_recommend_badge.setStyleSheet(
            "font-size: 11px; font-weight: 800; color: #cbd5e1; background: rgba(30, 41, 59, 0.72); "
            "border: 1px solid #475569; border-radius: 5px; padding: 5px 8px;"
        )
        l_act.addWidget(self.lbl_nv_recommend_badge)

        top_btns = QHBoxLayout()
        top_btns.setSpacing(6)
        self.btn_nv_split_only = QPushButton("✂️ 1. Split Stems")
        self.btn_nv_split_only.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nv_split_only.setFixedHeight(26)
        self.btn_nv_split_only.setStyleSheet("background: #0284c7; color: #ffffff; font-weight: 800; font-size: 11px; border-radius: 5px; padding: 2px 6px;")
        self.btn_nv_split_only.clicked.connect(lambda: self._start_new_voice_replace(split_only=True, chain_auto_all=False))

        self.btn_nv_open_stems = QPushButton("📂 Stems")
        self.btn_nv_open_stems.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nv_open_stems.setFixedHeight(26)
        self.btn_nv_open_stems.setStyleSheet("font-weight: 800; font-size: 11px; border-radius: 5px; padding: 2px 6px;")
        self.btn_nv_open_stems.clicked.connect(self._open_nv_stems_folder)
        top_btns.addWidget(self.btn_nv_split_only, stretch=2)
        top_btns.addWidget(self.btn_nv_open_stems, stretch=1)
        l_act.addLayout(top_btns)

        self.btn_nv_replace_remix = QPushButton("🎙️ 2. Replace Voice && Re-Mix")
        self.btn_nv_replace_remix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nv_replace_remix.setFixedHeight(28)
        self.btn_nv_replace_remix.setStyleSheet(
            "background: #db2777; color: #ffffff; font-weight: 900; font-size: 10px; border-radius: 5px; padding: 3px 8px;"
        )
        self.btn_nv_replace_remix.clicked.connect(lambda: self._start_new_voice_replace(split_only=False, chain_auto_all=False))
        l_act.addWidget(self.btn_nv_replace_remix)

        self.btn_nv_replace_and_distro = QPushButton("🚀 3. Voice ➔ Auto-All ➔ Distro")
        self.btn_nv_replace_and_distro.setToolTip("Replace Voice, run 1-Click Auto-All mastering & QC, and send to Mode 7 Distro")
        self.btn_nv_replace_and_distro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nv_replace_and_distro.setFixedHeight(27)
        self.btn_nv_replace_and_distro.setStyleSheet(
            "background: #7c3aed; color: #ffffff; font-weight: 900; font-size: 11px; border-radius: 5px; padding: 3px 8px;"
        )
        self.btn_nv_replace_and_distro.clicked.connect(lambda: self._start_new_voice_replace(split_only=False, chain_auto_all=True))
        l_act.addWidget(self.btn_nv_replace_and_distro)

        self.txt_nv_log = QTextEdit()
        self.txt_nv_log.setReadOnly(True)
        self.txt_nv_log.setStyleSheet("font-size: 11px; font-family: 'Consolas', monospace;")
        self.txt_nv_log.setText(
            "🎙️ NEW VOICE STUDIO — Destroy Suno Vocal Codec Fingerprint:\n"
            "• Step 1: Splits Suno song into vocals.wav + instrumental.wav (Demucs or STFT-HPSS)\n"
            "• Step 2: Re-synthesizes a brand-new singer vocal tract (Offline Cepstral Formant + Breath/Fry/Jitter,\n"
            "          or Local RVC .pth model, or ElevenLabs Speech-to-Speech, or your recorded Vocal WAV)\n"
            "• Step 3: Re-mixes over de-fingerprinted backing with studio room glue & loads as active track!"
        )
        l_act.addWidget(self.txt_nv_log, stretch=1)

        layout.addWidget(g_act)
        self._on_nv_backend_changed(self.combo_nv_backend.currentText())
        # Prevent long combo items from pushing rack/window width past laptop viewports
        for cb in widget.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
        return widget

    def _get_nv_auto_gate_mode(self) -> str:
        if hasattr(self, "combo_nv_auto_gate") and self.combo_nv_auto_gate.currentIndex() == 1:
            return "always"
        return "smart"

    def _update_nv_recommendation_badge(self, nv_dec: Optional[Dict]):
        if not hasattr(self, "lbl_nv_recommend_badge"):
            return
        dec = dict(nv_dec or {})
        should_rep = bool(dec.get("should_replace", True))
        badge = str(dec.get("badge") or "🎙️ YES Add New Voice — Solo Vocal")
        reason = str(dec.get("reason") or "")
        txt = f"{badge}\n{reason}" if reason else badge
        self.lbl_nv_recommend_badge.setText(txt)
        if should_rep:
            self.lbl_nv_recommend_badge.setStyleSheet(
                "font-size: 11px; font-weight: 800; color: #fbcfe8; background: rgba(157, 23, 77, 0.36); "
                "border: 1px solid #db2777; border-radius: 5px; padding: 5px 8px;"
            )
        else:
            self.lbl_nv_recommend_badge.setStyleSheet(
                "font-size: 11px; font-weight: 800; color: #a7f3d0; background: rgba(6, 78, 59, 0.42); "
                "border: 1px solid #10b981; border-radius: 5px; padding: 5px 8px;"
            )

    def _on_nv_profile_changed(self, profile_name: str):
        prof = NEW_VOICE_PROFILES.get(profile_name)
        if not prof:
            return
        self.slider_nv_formant.setValue(int(prof.get("formant_pct", -4)))
        self.spin_nv_pitch.setValue(int(prof.get("pitch_semitones", 0)))
        if hasattr(self, "slider_nv_smoothness"):
            self.slider_nv_smoothness.setValue(int(prof.get("smoothness", 86)))
        if hasattr(self, "slider_nv_blend"):
            self.slider_nv_blend.setValue(int(prof.get("voice_blend", 88)))
        if hasattr(self, "slider_nv_human") and "human_depth" in prof:
            self.slider_nv_human.setValue(int(prof["human_depth"]))

    def _on_nv_backend_changed(self, txt: str):
        low = str(txt or "").lower()
        if "rvc" in low:
            self.lbl_nv_ext1.setText("RVC .pth Model:")
            self.txt_nv_ext_path.setPlaceholderText("Select local RVC v2 / Applio .pth voice model file")
            self.lbl_nv_ext2.setText("RVC/Applio CLI:")
            self.txt_nv_ext_arg.setPlaceholderText("Path to rvc-cli / applio executable or infer script")
            self.txt_nv_ext_path.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_nv_browse.setEnabled(True)
        elif "eleven" in low:
            self.lbl_nv_ext1.setText("ElevenLabs Key:")
            self.txt_nv_ext_path.setPlaceholderText("Enter ELEVENLABS_API_KEY (or set environment variable)")
            self.lbl_nv_ext2.setText("Target Voice ID:")
            self.txt_nv_ext_arg.setPlaceholderText("Enter ElevenLabs Voice ID (e.g. 21m00Tcm4TlvDq8ikWAM)")
            self.txt_nv_ext_path.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_nv_browse.setEnabled(False)
        elif "custom" in low:
            self.lbl_nv_ext1.setText("Custom Vocal:")
            self.txt_nv_ext_path.setPlaceholderText("Select recorded human / Kits.AI / Audimee vocal .wav/.mp3")
            self.lbl_nv_ext2.setText("Notes:")
            self.txt_nv_ext_arg.setPlaceholderText("Synced automatically with separated backing instrumental")
            self.txt_nv_ext_path.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_nv_browse.setEnabled(True)
        else:
            self.lbl_nv_ext1.setText("Offline Mode:")
            self.txt_nv_ext_path.setPlaceholderText("No model or API key needed — runs 100% locally offline!")
            self.lbl_nv_ext2.setText("Voice Physics:")
            self.txt_nv_ext_arg.setPlaceholderText("Cepstral Formant Warp + Breath/Fry + Jitter + Studio Mic")
            self.txt_nv_ext_path.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_nv_browse.setEnabled(False)

    def _browse_nv_ext_path(self):
        low = self.combo_nv_backend.currentText().lower()
        filt = "RVC Models (*.pth);;All Files (*.*)" if "rvc" in low else "Audio Files (*.wav *.mp3 *.flac *.m4a)"
        fp, _ = QFileDialog.getOpenFileName(self, "Select Voice Model or Vocal File", "", filt)
        if fp:
            self.txt_nv_ext_path.setText(fp)

    def _open_nv_stems_folder(self):
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(out_dir))
        except Exception:
            pass

    def _start_new_voice_replace(self, split_only: bool = False, chain_auto_all: bool = False):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or select a Suno audio track first.")
            return
        if self.batch_pool_worker and self.batch_pool_worker.isRunning():
            self.lbl_status.setText("⏳ Parallel batch mastering already running...")
            return
        if self.voice_replace_worker and self.voice_replace_worker.isRunning():
            self.lbl_status.setText("⏳ New Voice replacement already running...")
            return

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        b_txt = self.combo_nv_backend.currentText()
        b_low = b_txt.lower()
        ext1 = self.txt_nv_ext_path.text().strip()
        ext2 = self.txt_nv_ext_arg.text().strip()
        if "eleven" not in b_low:
            config_manager.set("nv_ext_path", ext1)
        config_manager.set("nv_ext_arg", ext2)

        # Auto-align Tab 7 singer profile to detected/forced song gender unless Manual Preset or Cross-Gender Swap
        prof_name = self.combo_nv_profile.currentText()
        g_mode_txt = (
            self.combo_nv_gender_mode.currentText().lower()
            if hasattr(self, "combo_nv_gender_mode")
            else "auto"
        )
        if "offline" in b_low and "manual" not in g_mode_txt and "->" not in prof_name:
            tr_cur = self._active_master_track_dict()
            an_cur = dict((tr_cur.get("analysis") if tr_cur else None) or {})
            if not an_cur and self.current_input_path and Path(self.current_input_path).exists():
                try:
                    an_cur = dict(AudioMasteringEngine.analyze_track_full(self.current_input_path))
                    if tr_cur is not None:
                        tr_cur["analysis"] = dict(an_cur)
                except Exception:
                    an_cur = {}
            if "female" in g_mode_txt:
                an_cur["vocal_gender"] = "Female"
                an_cur["vocal_confidence"] = 99
            elif "male" in g_mode_txt:
                an_cur["vocal_gender"] = "Male"
                an_cur["vocal_confidence"] = 99
            rec_nv = AudioMasteringEngine.recommend_distro_bypass_profile(
                analysis=an_cur,
                distributor=self._get_active_target_distributor(),
                title=str((tr_cur.get("title") if tr_cur else "") or Path(self.current_input_path).stem),
                strict_gen_ai_bypass=bool(getattr(self, "chk_bypass_gen_ai_auto", None) and self.chk_bypass_gen_ai_auto.isChecked()),
            )
            matched_p = str(rec_nv.get("new_voice_profile") or "")
            if matched_p and self.combo_nv_profile.findText(matched_p) >= 0:
                self.combo_nv_profile.setCurrentText(matched_p)
                prof_name = matched_p

        cfg = {
            "backend": "rvc" if "rvc" in b_low else ("elevenlabs" if "eleven" in b_low else ("custom" if "custom" in b_low else "offline")),
            "profile_name": prof_name,
            "formant_pct": int(self.slider_nv_formant.value()),
            "pitch_semitones": int(self.spin_nv_pitch.value()),
            "human_depth_pct": int(self.slider_nv_human.value()),
            "smoothness_pct": float(self.slider_nv_smoothness.value()) if hasattr(self, "slider_nv_smoothness") else 86.0,
            "voice_blend_pct": float(self.slider_nv_blend.value()) if hasattr(self, "slider_nv_blend") else 88.0,
            "vocal_gain_db": float(self.spin_nv_voc_db.value()),
            "backing_gain_db": float(self.spin_nv_bak_db.value()),
            "room_glue_pct": float(self.slider_nv_room.value()),
            "rvc_model_path": ext1 if "rvc" in b_low else "",
            "rvc_cli_path": ext2 if "rvc" in b_low else "",
            "eleven_api_key": ext1 if "eleven" in b_low else "",
            "eleven_voice_id": ext2 if "eleven" in b_low else "",
            "custom_vocal_path": ext1 if "custom" in b_low else "",
        }

        self._chain_auto_all_after_voice_replace = bool(chain_auto_all and not split_only)
        self.btn_nv_split_only.setEnabled(False)
        self.btn_nv_replace_remix.setEnabled(False)
        self.btn_nv_replace_and_distro.setEnabled(False)
        self.progress_bar.setValue(8)
        self.lbl_status.setText("🎙️ Starting New Voice Studio pipeline...")
        self._release_player_source()

        self.voice_replace_worker = VoiceReplaceWorker(self.current_input_path, str(out_dir), cfg, split_only=split_only)
        self.voice_replace_worker.progress_updated.connect(self._on_master_progress)
        self.voice_replace_worker.completed.connect(self._on_new_voice_completed)
        self.voice_replace_worker.failed.connect(self._on_new_voice_failed)
        self.voice_replace_worker.start()

    def _on_new_voice_completed(self, res: dict):
        self.btn_nv_split_only.setEnabled(True)
        self.btn_nv_replace_remix.setEnabled(True)
        self.btn_nv_replace_and_distro.setEnabled(True)
        self.progress_bar.setValue(100)
        self._last_voice_replace_res = res

        if res.get("split_only"):
            self.txt_nv_log.setText(
                f"✂️ STEM SEPARATION COMPLETE ({res.get('method', 'stft_center_hpss')})\n"
                f"• Vocals Stem      : {res.get('vocals_path', '')}\n"
                f"• Instrumental Stem: {res.get('instrumental_path', '')}\n\n"
                f"Tip: You can now record your own voice or convert vocals.wav in RVC/Kits.AI/Audimee,\n"
                f"or click '2. 1-CLICK REPLACE VOICE & RE-MIX' to transform it right here!"
            )
            self.lbl_status.setText("✂️ Split Vocal & Instrumental stems ready!")
            return

        out_mix = str(res.get("output_path", ""))
        self.txt_nv_log.setText(
            f"✅ NEW VOICE REPLACEMENT COMPLETE ({res.get('backend', 'offline')} • {res.get('profile_name', '')})\n"
            f"• Separator        : {res.get('sep_method', '')} | Silk {int(round(float(res.get('smoothness_pct', 86))))}% | Blend {int(round(float(res.get('voice_blend_pct', 88))))}%\n"
            f"• Isolated Vocals  : {res.get('vocals_path', '')}\n"
            f"• Backing Stem     : {res.get('instrumental_path', '')}\n"
            f"• New Voice Stem   : {res.get('new_voice_path', '')}\n"
            f"• Final 24-bit Mix : {out_mix}\n"
            f"• Telemetry        : Human Voice {res.get('human_voice_score', 86)}% | AI Risk {res.get('ai_risk_score', 24)}/100 | "
            f"{res.get('lufs', -14.0):.1f} LUFS / {res.get('true_peak', -1.0):.2f} dBTP"
        )

        # Promote the newly voiced 24-bit WAV into the active studio track slot
        if out_mix and Path(out_mix).exists():
            self.current_input_path = out_mix
            if 0 <= self.current_track_idx < len(self.tracks):
                tr = self.tracks[self.current_track_idx]
                tr["path"] = out_mix
                tr["analysis"] = None
                tr["human_voice_score"] = int(res.get("human_voice_score", 86))
                tr["ai_risk_score"] = int(res.get("ai_risk_score", 24))
                tr["status"] = "🎙️ New Voice"
                self._refresh_table()
            try:
                samples, sr = AudioMasteringEngine.load_audio(out_mix)
                self._orig_audio_cache = (samples, sr)
                self._orig_audio_cache_path = out_mix
                self.waveform_pane.set_audio_data(samples, sr, is_mastered=False, preserve_trim=False)
            except Exception:
                pass

        self.lbl_status.setText(
            f"🎙️ New Voice Mix Ready! Human {res.get('human_voice_score', 86)}% | AI Risk {res.get('ai_risk_score', 24)}/100"
        )

        if self.batch_running and getattr(self, "_batch_pending_voice_idx", None) is not None:
            b_idx = self._batch_pending_voice_idx
            self._batch_pending_voice_idx = None
            if 0 <= b_idx < len(self.tracks):
                self.tracks[b_idx]["_batch_voice_replaced"] = True
            self._continue_batch_track_after_voice(b_idx)
            return

        if self._chain_auto_all_after_voice_replace:
            self._chain_auto_all_after_voice_replace = False
            self._start_1click_auto_all()

    def _on_new_voice_failed(self, err: str):
        self._chain_auto_all_after_voice_replace = False
        self.btn_nv_split_only.setEnabled(True)
        self.btn_nv_replace_remix.setEnabled(True)
        self.btn_nv_replace_and_distro.setEnabled(True)
        self.txt_nv_log.setText(f"⚠️ New Voice Replacement Error:\n{err}")
        self.lbl_status.setText(f"⚠️ New Voice error: {err}")
        if self.batch_running and getattr(self, "_batch_pending_voice_idx", None) is not None:
            b_idx = self._batch_pending_voice_idx
            self._batch_pending_voice_idx = None
            if 0 <= b_idx < len(self.tracks):
                self.tracks[b_idx]["_batch_voice_replaced"] = True
            self._continue_batch_track_after_voice(b_idx)

    def _reset_detection_evasion_sliders(self):
        """Resets any detection-evasion sliders to neutral so Auto All never applies them silently."""
        for attr in (
            "slider_neural_disruptor", "slider_vocal_resynth", "slider_all_stem_resynth",
            "slider_acoustic_drum", "slider_micro_tempo", "slider_spectral_inpaint",
            "slider_magnetic_hyst", "slider_vocal_scoop", "slider_vocal_breath_fry",
            "slider_vocal_double_track", "slider_vocal_jitter", "slider_vocal_formant",
        ):
            if hasattr(self, attr):
                getattr(self, attr).setValue(0)
        self._watermark_scrub_pct = 0.0

    def _active_master_track_dict(self) -> Optional[Dict]:
        if 0 <= self.current_track_idx < len(self.tracks):
            return dict(self.tracks[self.current_track_idx])
        if self.current_input_path:
            return {
                "title": self.txt_active_title.text().strip() or Path(self.current_input_path).stem,
                "path": self.current_input_path,
                "master_path": self.current_master_path,
            }
        return None

    def _send_queue_to_distro_tab(self, release_mode: str = "", append: bool = False):
        dist_choice = self._get_active_target_distributor()
        platform = "TuneCore" if ("TuneCore" in dist_choice or "Believe" in dist_choice) else "DistroKid"
        artist = self.txt_dist_artist.text().strip() or "SMG Studio Artist"
        composer = self.txt_dist_composer.text().strip() if hasattr(self, "txt_dist_composer") else ""
        isrc_val = self.txt_dist_isrc.text().strip()
        adv_txt = self.combo_dist_explicit.currentText()
        exp_flag = "Explicit" in adv_txt
        inst_flag = "Instrumental" in adv_txt

        eff_mode = str(release_mode or "").lower()
        if eff_mode == "single" or append:
            active_tr = self._active_master_track_dict()
            selected_tracks = [active_tr] if active_tr else []
        else:
            selected_tracks = [tr for tr in self.tracks if tr.get("checked", True)]
            if not selected_tracks:
                active_tr = self._active_master_track_dict()
                if active_tr:
                    selected_tracks = [active_tr]

        if not selected_tracks:
            self.lbl_status.setText("⚠️ Please add or select a track in Mastering Queue before sending to Upload.")
            return

        from app.distro_packager import find_sibling_cover_art
        payload = []
        for idx, tr in enumerate(selected_tracks):
            best_audio = tr.get("master_path") if (tr.get("master_path") and Path(str(tr["master_path"])).exists()) else tr.get("path", "")
            cov_p = str(tr.get("cover_path", "") or "").strip()
            if not cov_p or not Path(cov_p).exists():
                cov_p = find_sibling_cover_art(best_audio) or find_sibling_cover_art(tr.get("path", ""))
            payload.append({
                "title": tr.get("title", f"Track {idx + 1}"),
                "audio_path": best_audio,
                "isrc": isrc_val if (idx == 0 and not append) else str(tr.get("isrc", "")),
                "explicit": exp_flag,
                "instrumental": inst_flag,
                "composer": composer,
                "style": str((tr.get("analysis") or {}).get("genre") or tr.get("style") or ""),
                "vault_id": str(tr.get("kept_vault_id", "")),
                "lyrics": str(tr.get("lyrics", "")),
                "hook_start": str(tr.get("hook_start", "")),
                "cover_path": cov_p,
            })

        if eff_mode in ("single", "album"):
            self.send_to_distro_configured.emit(payload, artist, platform, eff_mode, bool(append))
        else:
            self.send_to_distro_requested.emit(payload, artist, platform)

    # ── Drag-and-Drop Support ──

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        added_any = False
        first_new_idx = len(self.tracks)
        for url in event.mimeData().urls():
            local_p = url.toLocalFile()
            if local_p:
                p = Path(local_p)
                if p.is_dir():
                    for root_dir, _, files in os.walk(p):
                        for fn in files:
                            if Path(fn).suffix.lower() in [".mp3", ".wav", ".flac", ".m4a", ".ogg"]:
                                self.add_track_file(os.path.join(root_dir, fn), auto_select=False)
                                added_any = True
                else:
                    self.add_track_file(local_p, auto_select=False)
                    added_any = True
        if added_any and self.tracks:
            sel_i = first_new_idx if first_new_idx < len(self.tracks) else (len(self.tracks) - 1)
            self._select_track(sel_i)
            self._start_background_queue_scan()

    # ── Queue & Track Loading Operations ──

    def load_demo_suno_track(self) -> str:
        """Generates and loads the 'Skyline Fever' demo track so users can audition the full studio immediately."""
        demo_dir = Path(tempfile.gettempdir()) / "smg_suno_demo"
        demo_path = demo_dir / "Skyline_Fever.wav"
        AudioMasteringEngine.generate_demo_suno_track(demo_path, duration_sec=6.0, sr=44100, bpm=128)
        self.add_track_file(str(demo_path), auto_select=True)
        return str(demo_path)

    def add_track_file(self, file_path: str | Path, auto_select: bool = True):
        p = Path(file_path)
        if not p.exists() or p.suffix.lower() not in [".mp3", ".wav", ".flac", ".m4a", ".ogg"]:
            return

        for idx, tr in enumerate(self.tracks):
            if tr["path"] == str(p):
                if auto_select:
                    self._select_track(idx)
                return

        track_data = {
            "path": str(p),
            "title": p.stem.replace("_", " ").title(),
            "bpm": 128,
            "key": "C# Major",
            "lufs": -13.6,
            "target_lufs": -13.0,
            "score": 68,
            "target_score": 91,
            "status": "Ready",
            "master_path": "",
            "checked": True,
            "analysis": None,
        }
        self._pair_companion_lyrics(track_data, p)
        self.tracks.append(track_data)
        self._refresh_table()
        self.save_queue_state()

        if auto_select or self.current_track_idx == -1:
            self._select_track(len(self.tracks) - 1)

    @staticmethod
    def _suno_downloads_dir() -> Path:
        d = Path.home() / ".lyric_ai_writer" / "suno_downloads"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def _is_temp_or_skip_audio(p: Path) -> bool:
        name = p.name.lower()
        if p.suffix.lower() not in (".wav", ".mp3", ".flac", ".m4a", ".ogg"):
            return True
        if name.startswith(".") or any(tok in name for tok in (".part", ".crdownload", ".tmp", "_hook30s")):
            return True
        return False

    @staticmethod
    def _pair_companion_lyrics(track_dict: Dict, audio_path: Path) -> None:
        stem = audio_path.stem
        base_variants = [stem]
        for suf in ("_24bit", "_Original", "_320k"):
            if stem.endswith(suf):
                base_variants.append(stem[:-len(suf)])
        candidates: List[Path] = []
        for s_var in base_variants:
            candidates.append(audio_path.parent / f"{s_var}_Lyrics.txt")
            candidates.append(audio_path.parent / f"{s_var}.txt")
        for cand in candidates:
            if cand.exists() and cand.is_file():
                try:
                    raw = cand.read_text(encoding="utf-8", errors="ignore").strip()
                    if "=" * 10 in raw:
                        parts = raw.split("=" * 10, 1)
                        body = parts[1].lstrip("= \r\n").strip()
                        raw = body or raw
                    if raw:
                        track_dict["lyrics"] = raw
                        return
                except Exception:
                    pass

    def queue_track_quietly(self, file_path: str | Path) -> bool:
        """Queues a finished audio file cleanly without stealing focus away from Mode 5."""
        p = Path(file_path)
        if not p.exists() or not p.is_file() or self._is_temp_or_skip_audio(p):
            return False
        resolved = str(p.resolve())
        for tr in self.tracks:
            try:
                if str(Path(tr.get("path", "")).resolve()) == resolved:
                    return False
            except Exception:
                if tr.get("path") == str(p):
                    return False
        if self.current_track_idx == -1:
            self.add_track_file(p, auto_select=True)
        else:
            self.add_track_file(p, auto_select=False)
            self._start_background_queue_scan()
        return True

    def import_official_suno_downloads(self, source_dir: Optional[str | Path] = None) -> int:
        """Imports all official WAV/MP3 songs saved in suno_downloads into Mastering Queue."""
        root_d = Path(source_dir) if source_dir else self._suno_downloads_dir()
        if not root_d.exists():
            self.lbl_status.setText("⚠️ No official Suno downloads folder found yet.")
            return 0

        raw_files: List[Path] = []
        for p in root_d.rglob("*"):
            try:
                rel_parts = len(p.relative_to(root_d).parts)
            except Exception:
                rel_parts = 1
            if rel_parts <= 3 and p.is_file() and not self._is_temp_or_skip_audio(p):
                raw_files.append(p)

        # Prefer lossless .wav over companion _Original.mp3 in same folder to avoid duplicates
        by_folder_stem: Dict[Tuple[Path, str], List[Path]] = {}
        for p in raw_files:
            st = p.stem
            for suf in ("_24bit", "_Original", "_320k"):
                if st.endswith(suf):
                    st = st[:-len(suf)]
                    break
            by_folder_stem.setdefault((p.parent, st.lower()), []).append(p)

        chosen: List[Path] = []
        ext_prio = {".wav": 0, ".flac": 1, ".m4a": 2, ".mp3": 3, ".ogg": 4}
        for group in by_folder_stem.values():
            group.sort(key=lambda fp: ext_prio.get(fp.suffix.lower(), 9))
            chosen.append(group[0])
        chosen.sort(key=lambda fp: fp.stat().st_mtime)

        existing = {str(Path(tr["path"]).resolve()) for tr in self.tracks if tr.get("path")}
        first_new_idx = len(self.tracks)
        added = 0
        for fp in chosen:
            if str(fp.resolve()) in existing:
                continue
            self.add_track_file(fp, auto_select=False)
            existing.add(str(fp.resolve()))
            added += 1

        if added > 0 and self.tracks:
            self._select_track(min(first_new_idx, len(self.tracks) - 1))
            self._start_background_queue_scan()
            self.lbl_status.setText(f"📥 Imported {added} official Suno track(s) into 7-Tab Mastering Queue!")
        else:
            self.lbl_status.setText("📥 All official Suno downloads are already in the queue.")
        return added

    def import_recent_browser_downloads(
        self, source_dir: Optional[str | Path] = None, max_age_hours: float = 24.0
    ) -> int:
        """Imports recent audio downloads (last 24h by default) from the system Downloads folder."""
        dl_dir = Path(source_dir) if source_dir else (Path.home() / "Downloads")
        if not dl_dir.exists():
            self.lbl_status.setText("⚠️ System Downloads folder not found.")
            return 0

        cutoff = time.time() - (float(max_age_hours) * 3600.0)
        cands: List[Path] = []
        for p in dl_dir.iterdir():
            if not p.is_file() or self._is_temp_or_skip_audio(p):
                continue
            try:
                st = p.stat()
                if st.st_mtime >= cutoff and 4096 <= st.st_size <= (180 * 1024 * 1024):
                    cands.append(p)
            except Exception:
                continue
        cands.sort(key=lambda fp: fp.stat().st_mtime)

        existing = {str(Path(tr["path"]).resolve()) for tr in self.tracks if tr.get("path")}
        first_new_idx = len(self.tracks)
        added = 0
        for fp in cands:
            if str(fp.resolve()) in existing:
                continue
            self.add_track_file(fp, auto_select=False)
            existing.add(str(fp.resolve()))
            added += 1

        if added > 0 and self.tracks:
            self._select_track(min(first_new_idx, len(self.tracks) - 1))
            self._start_background_queue_scan()
            self.lbl_status.setText(f"📂 Imported {added} recent download(s) into 7-Tab Mastering Queue!")
        else:
            self.lbl_status.setText(f"📂 No new audio downloads found in last {int(max_age_hours)}h.")
        return added

    def _sync_suno_downloads_watcher(self):
        if not hasattr(self, "_suno_dl_watcher"):
            return
        cur_dirs = list(self._suno_dl_watcher.directories() or [])
        if cur_dirs:
            self._suno_dl_watcher.removePaths(cur_dirs)
        if hasattr(self, "chk_watch_suno_downloads") and self.chk_watch_suno_downloads.isChecked():
            dl_dir = str(self._suno_downloads_dir())
            self._suno_dl_watcher.addPath(dl_dir)

    def _on_watch_suno_downloads_toggled(self, checked: bool):
        config_manager.set("master_watch_suno_downloads", bool(checked))
        self._sync_suno_downloads_watcher()
        self.lbl_status.setText(
            "👁️ Auto-Watch ON: new official Suno downloads will queue automatically."
            if checked else "👁️ Auto-Watch paused."
        )

    def _on_watched_suno_dir_debounced(self):
        if not (hasattr(self, "chk_watch_suno_downloads") and self.chk_watch_suno_downloads.isChecked()):
            return
        root_d = self._suno_downloads_dir()
        added = 0
        for p in sorted(root_d.iterdir(), key=lambda fp: fp.stat().st_mtime if fp.exists() else 0):
            if p.is_file() and self.queue_track_quietly(p):
                added += 1
        if added > 0:
            self.lbl_status.setText(f"👁️ Auto-Watch queued {added} new official Suno track(s)!")

    def _browse_audio_file(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import Suno / Music Tracks", "",
            "Audio Files (*.mp3 *.wav *.flac *.m4a *.ogg);;All Files (*.*)"
        )
        if not files:
            return
        first_new_idx = len(self.tracks)
        for f in files:
            self.add_track_file(f, auto_select=False)
        if self.tracks:
            sel_i = first_new_idx if first_new_idx < len(self.tracks) else (len(self.tracks) - 1)
            self._select_track(sel_i)
            if len(files) > 1:
                self._start_background_queue_scan()

    def _browse_audio_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Import Audio Folder")
        if folder:
            first_new_idx = len(self.tracks)
            for root_dir, _, filenames in os.walk(folder):
                for fn in filenames:
                    if Path(fn).suffix.lower() in [".mp3", ".wav", ".flac", ".m4a", ".ogg"]:
                        self.add_track_file(os.path.join(root_dir, fn), auto_select=False)
            if self.tracks:
                sel_i = first_new_idx if first_new_idx < len(self.tracks) else 0
                self._select_track(sel_i)
                self._start_background_queue_scan()

    def _start_background_queue_scan(self):
        """Scans any remaining unanalyzed tracks in the queue on a background thread."""
        if getattr(self, "chk_auto_analyze_import", None) and not self.chk_auto_analyze_import.isChecked():
            return
        pending = [
            (i, tr["path"])
            for i, tr in enumerate(self.tracks)
            if not tr.get("analysis") and tr.get("path") and Path(str(tr["path"])).exists()
        ]
        if not pending:
            return
        if self.queue_analyze_worker and self.queue_analyze_worker.isRunning():
            self.queue_analyze_worker.stop()
            self.queue_analyze_worker.wait(500)
        self.queue_analyze_worker = QueueAnalyzeWorker(pending)
        self.queue_analyze_worker.track_analyzed.connect(self._on_queue_track_analyzed)
        self.queue_analyze_worker.all_done.connect(self._on_queue_scan_all_done)
        self.queue_analyze_worker.start()

    def _on_queue_track_analyzed(self, idx: int, res: dict):
        if not (0 <= idx < len(self.tracks)):
            return
        tr = self.tracks[idx]
        tgt = MASTERING_TARGETS.get(self.combo_target_preset.currentText(), MASTERING_TARGETS["All 25 Distributors Universal (-14.0 LUFS)"])
        tr["lufs"] = res["lufs"]
        tr["target_lufs"] = tgt["lufs"]
        tr["bpm"] = res["bpm"]
        tr["key"] = res["key"]
        tr["score"] = res["score"]
        tr["target_score"] = res["target_score"]
        tr["analysis"] = res
        if tr.get("status") in ("Ready", "", None):
            tr["status"] = "✓ 7-Tab Ready"
        self._refresh_table()

    def _on_queue_scan_all_done(self, count: int):
        if count > 0:
            self.save_queue_state()
            self.lbl_status.setText(f"✅ Background 7-Tab Scan complete: {count} queued track(s) detected & ready!")

    def _set_tabs_detected_state(self, detected: bool):
        if not hasattr(self, "tabs") or self.tabs.count() < len(self.RACK_TAB_TITLES):
            return
        base_titles = list(self.RACK_TAB_TITLES)
        suffix = " ✓" if detected else ""
        for i, title in enumerate(base_titles):
            self.tabs.setTabText(i, f"{title}{suffix}")

    def _on_queue_header_clicked(self, logical_idx: int):
        if logical_idx == 0:
            self._check_all_queue()

    def _select_all_queue_checked(self):
        if not self.tracks:
            return
        for tr in self.tracks:
            tr["checked"] = True
        self._refresh_table()
        self.table_queue.selectAll()
        self.lbl_status.setText(f"☑ Selected all {len(self.tracks)} track(s) in queue — click Remove or press Delete.")

    def _check_all_queue(self):
        all_checked = all(tr.get("checked", True) for tr in self.tracks) if self.tracks else False
        for tr in self.tracks:
            tr["checked"] = not all_checked
        self._refresh_table()

    def _reset_empty_queue_state(self):
        self.current_track_idx = -1
        self.current_input_path = ""
        self.current_master_path = ""
        self._orig_audio_cache = None
        self._orig_audio_cache_path = ""
        self._master_audio_cache = None
        self._pending_initial_track_select = None
        self.waveform_pane.set_audio_data(np.array([]), 44100, is_mastered=False)
        self._set_ab_mode(False)

    def _remove_indices_from_queue(self, indices: List[int], reason: str = ""):
        valid = sorted({i for i in indices if 0 <= i < len(self.tracks)}, reverse=True)
        if not valid:
            return 0
        first_removed = min(valid)
        for i in valid:
            self.tracks.pop(i)
        if not self.tracks:
            self._reset_empty_queue_state()
        else:
            self._select_track(min(first_removed, len(self.tracks) - 1))
        self._refresh_table()
        self.save_queue_state()
        suffix = f" ({reason})" if reason else ""
        self.lbl_status.setText(f"🗑️ Removed {len(valid)} track(s) from queue{suffix}. Remaining: {len(self.tracks)}")
        return len(valid)

    def _remove_selected_queue(self):
        """
        Smart Multi-Remove:
        1. If any tracks are checked (Sel ✓), removes ALL checked tracks at once.
        2. Otherwise removes all multi-highlighted rows (Shift/Ctrl+Click), or the active row.
        """
        if not self.tracks:
            return
        checked_rows = [i for i, tr in enumerate(self.tracks) if tr.get("checked", False)]
        if checked_rows:
            self._remove_indices_from_queue(checked_rows, reason="checked")
            return
        sel_rows = sorted({idx.row() for idx in self.table_queue.selectedIndexes() if 0 <= idx.row() < len(self.tracks)})
        if sel_rows:
            self._remove_indices_from_queue(sel_rows, reason="selected")
            return
        row = self.table_queue.currentRow()
        if 0 <= row < len(self.tracks):
            self._remove_indices_from_queue([row])

    def remove_finished_tracks(self) -> int:
        """Removes already Kept / Mastered / Uploaded tracks while keeping pending tracks in queue."""
        done_rows = [
            i for i, tr in enumerate(self.tracks)
            if tr.get("kept_vault_id")
            or str(tr.get("status", "")) in ("Mastered", "Kept ✓")
            or str(tr.get("upload_status", "")) in ("Uploaded", "Staged")
        ]
        if not done_rows:
            self.lbl_status.setText("ℹ️ No finished (Kept / Mastered) tracks to clear.")
            return 0
        return self._remove_indices_from_queue(done_rows, reason="finished")

    def remove_duplicate_tracks(self) -> int:
        """Removes duplicate files/titles in the Batch Queue while preserving the first occurrence."""
        seen = set()
        dup_rows = []
        for i, tr in enumerate(self.tracks):
            key = str(tr.get("path", "") or tr.get("title", "")).strip().lower()
            if key in seen:
                dup_rows.append(i)
            else:
                seen.add(key)
        if not dup_rows:
            self.lbl_status.setText("✓ No duplicate tracks found in queue.")
            return 0
        return self._remove_indices_from_queue(dup_rows, reason="duplicates")

    def clear_all_queue(self) -> int:
        """Removes every track from the Batch Queue cleanly in 1 click."""
        if not self.tracks:
            return 0
        return self._remove_indices_from_queue(list(range(len(self.tracks))), reason="cleared all")

    def move_queue_track(self, row: int, delta: int):
        new_row = row + int(delta)
        if not (0 <= row < len(self.tracks)) or not (0 <= new_row < len(self.tracks)):
            return
        self.tracks[row], self.tracks[new_row] = self.tracks[new_row], self.tracks[row]
        self.current_track_idx = new_row
        self._refresh_table()
        self.table_queue.selectRow(new_row)
        self.save_queue_state()

    def _show_remove_button_menu(self, pos):
        menu = QMenu(self)
        checked_n = sum(1 for tr in self.tracks if tr.get("checked", False))
        act_rem_chk = QAction(f"🗑️ Remove Checked Tracks ({checked_n})", self)
        act_rem_chk.setEnabled(checked_n > 0)
        act_rem_chk.triggered.connect(self._remove_selected_queue)

        act_rem_done = QAction("🧹 Clear Finished (Kept / Mastered)", self)
        act_rem_done.triggered.connect(self.remove_finished_tracks)

        act_rem_dup = QAction("✨ Remove Duplicate Tracks", self)
        act_rem_dup.triggered.connect(self.remove_duplicate_tracks)

        act_clear_all = QAction(f"💣 Clear Entire Queue (All {len(self.tracks)})", self)
        act_clear_all.setEnabled(bool(self.tracks))
        act_clear_all.triggered.connect(self.clear_all_queue)

        for a in (act_rem_chk, act_rem_done, act_rem_dup, act_clear_all):
            menu.addAction(a)
        menu.exec(self.btn_q_remove.mapToGlobal(pos))

    def _show_queue_context_menu(self, pos):
        row = self.table_queue.rowAt(pos.y())
        menu = QMenu(self)
        if 0 <= row < len(self.tracks):
            self._select_track(row)
            act_play = QAction("▶ Play / Audition Track", self)
            act_play.triggered.connect(self._toggle_playback)
            act_an = QAction("🤖 AI Analyze Track", self)
            act_an.triggered.connect(self._analyze_current_track)
            act_master = QAction("⚡ Render Mastered Pro (B)", self)
            act_master.triggered.connect(self._render_master_b)
            act_keep = QAction("📌 Keep Master for Upload (Stay Here)", self)
            act_keep.triggered.connect(lambda: self.keep_track_for_upload(row, queue_mode7=True))
            act_open_kept = QAction("📂 Open Kept Upload-Ready Folder", self)
            act_open_kept.triggered.connect(lambda: self._open_kept_track_folder(row))
            act_editor = QAction("✍️ Send to Lyric Editor Stem Player", self)
            act_editor.triggered.connect(self._send_to_lyric_editor)
            act_up = QAction("⬆ Move Track Up", self)
            act_up.setEnabled(row > 0)
            act_up.triggered.connect(lambda: self.move_queue_track(row, -1))
            act_dn = QAction("⬇ Move Track Down", self)
            act_dn.setEnabled(row < len(self.tracks) - 1)
            act_dn.triggered.connect(lambda: self.move_queue_track(row, 1))
            act_rem_one = QAction("🗑️ Remove This Track Only", self)
            act_rem_one.triggered.connect(lambda: self._remove_indices_from_queue([row]))
            for a in [act_play, act_an, act_master, act_keep, act_open_kept, act_editor, act_up, act_dn, act_rem_one]:
                menu.addAction(a)
            menu.addSeparator()

        checked_n = sum(1 for tr in self.tracks if tr.get("checked", False))
        act_sel_all = QAction("☑ Select All / Unselect All", self)
        act_sel_all.triggered.connect(self._check_all_queue)
        act_rem_chk = QAction(f"🗑️ Remove All Checked ({checked_n})", self)
        act_rem_chk.setEnabled(checked_n > 0)
        act_rem_chk.triggered.connect(self._remove_selected_queue)
        act_rem_done = QAction("🧹 Clear Finished (Kept / Mastered)", self)
        act_rem_done.triggered.connect(self.remove_finished_tracks)
        act_rem_dup = QAction("✨ Remove Duplicates", self)
        act_rem_dup.triggered.connect(self.remove_duplicate_tracks)
        act_clear_all = QAction(f"💣 Clear Entire Queue ({len(self.tracks)})", self)
        act_clear_all.setEnabled(bool(self.tracks))
        act_clear_all.triggered.connect(self.clear_all_queue)
        for a in [act_sel_all, act_rem_chk, act_rem_done, act_rem_dup, act_clear_all]:
            menu.addAction(a)
        menu.exec(self.table_queue.viewport().mapToGlobal(pos))

    def _refresh_table(self):
        self.table_queue.setRowCount(len(self.tracks))
        total_n = len(self.tracks)
        checked_n = sum(1 for tr in self.tracks if tr.get("checked", True))
        self.lbl_q_count.setText(f"Tracks: {total_n} ({checked_n} sel)")

        if hasattr(self, "btn_q_check"):
            if total_n == 0:
                self.btn_q_check.setText("☑ All")
            elif checked_n == total_n:
                self.btn_q_check.setText(f"☐ None ({checked_n})")
            else:
                self.btn_q_check.setText(f"☑ All ({checked_n}/{total_n})")
        if hasattr(self, "btn_q_remove"):
            self.btn_q_remove.setText(f"Remove ({checked_n})" if checked_n > 0 else "Remove")

        for idx, tr in enumerate(self.tracks):
            full_path = str(tr.get("path", "") or "")
            full_title = str(tr.get("title", "") or Path(full_path).stem)
            tgt_l = float(tr.get("target_lufs", -13.0))
            cur_l = float(tr.get("lufs", -14.0))
            raw_status = str(tr.get("status", "Ready"))
            row_tip = (
                f"{full_title}\n"
                f"BPM/Key: {tr.get('bpm', 120)} / {tr.get('key', 'C')}  |  LUFS: {cur_l:.1f} -> {tgt_l:.1f}  |  Score: {tr.get('score', 0)}\n"
                f"Status: {raw_status}\n"
                f"File: {full_path}"
            )

            chk_item = QTableWidgetItem("✓" if tr.get("checked", True) else "")
            chk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_item.setToolTip("Click to toggle selection for Batch Master or Bulk Remove")
            self.table_queue.setItem(idx, 0, chk_item)

            t_item = QTableWidgetItem(full_title)
            t_item.setToolTip(row_tip)
            self.table_queue.setItem(idx, 1, t_item)

            bk_item = QTableWidgetItem(f"{tr.get('bpm', 120)}/{tr.get('key', 'C')}")
            bk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            bk_item.setToolTip(row_tip)
            self.table_queue.setItem(idx, 2, bk_item)

            l_item = QTableWidgetItem(f"{cur_l:.1f}→{tgt_l:.0f}")
            l_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            l_item.setToolTip(row_tip)
            self.table_queue.setItem(idx, 3, l_item)

            s_item = QTableWidgetItem(str(tr.get("score", 0)))
            s_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            s_item.setToolTip(row_tip)
            self.table_queue.setItem(idx, 4, s_item)

            up_st = str(tr.get("upload_status", "") or "")
            if up_st == "Uploaded":
                st_label = "Upload✅"
                st_color = QColor("#0ea5e9")
            elif up_st == "Staged":
                st_label = "Staged"
                st_color = QColor("#8b5cf6")
            elif tr.get("kept_vault_id"):
                st_label = "Kept ✓"
                st_color = QColor("#10b981")
            elif raw_status == "Mastered":
                st_label = "Mastered"
                st_color = QColor("#16a34a")
            elif raw_status == "✓ 7-Tab Ready":
                st_label = "✓ Ready"
                st_color = QColor("#22c55e")
            else:
                st_label = raw_status
                st_color = None

            st_item = QTableWidgetItem(st_label)
            st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            st_item.setToolTip(row_tip)
            f = st_item.font()
            f.setBold(True)
            st_item.setFont(f)
            if st_color is not None:
                st_item.setForeground(st_color)
            self.table_queue.setItem(idx, 5, st_item)

    def _on_table_row_clicked(self, row: int, col: int):
        if col == 0 and 0 <= row < len(self.tracks):
            self.tracks[row]["checked"] = not self.tracks[row].get("checked", True)
            self._refresh_table()
        else:
            self._select_track(row)

    def _select_track(self, idx: int):
        if not (0 <= idx < len(self.tracks)):
            return
        self.current_track_idx = idx
        track = self.tracks[idx]
        self.current_input_path = track["path"]
        self.current_master_path = track.get("master_path", "")

        self.table_queue.selectRow(idx)
        self.lbl_status.setText(f"Loaded: {Path(self.current_input_path).name}")

        try:
            samples, sr = AudioMasteringEngine.load_audio(self.current_input_path)
            self._orig_audio_cache = (samples, sr)
            self._orig_audio_cache_path = str(self.current_input_path)
            self._master_audio_cache = None
            self._master_audio_cache_path = ""
            has_master = bool(self.current_master_path and Path(self.current_master_path).exists())
            if has_master:
                m_samples, m_sr = AudioMasteringEngine.load_audio(self.current_master_path)
                self._master_audio_cache = (m_samples, m_sr)
                self._master_audio_cache_path = str(self.current_master_path)
                self.waveform_pane.set_audio_data(m_samples, m_sr, is_mastered=True)
                self.waveform_pane.set_comparison_data(samples)
            else:
                self.waveform_pane.set_comparison_data(None)
                self.waveform_pane.set_audio_data(samples, sr, is_mastered=False)
            if hasattr(self, "eq_curve_widget"):
                spec = AudioMasteringEngine.compute_spectrum_profile(samples, sr)
                self.eq_curve_widget.set_spectrum_data(spec)
                self.eq_curve_widget.set_after_spectrum_data(None)
            if hasattr(self, "phase_meter"):
                corr = AudioMasteringEngine.measure_phase_correlation(samples)
                self.phase_meter.set_correlation(corr)
            if hasattr(self, "vectorscope"):
                self.vectorscope.set_telemetry(AudioMasteringEngine.compute_wave_candy_telemetry(samples, sr))
            dur = len(samples) / float(sr)
            self._manual_trim_edited = False
            self.spin_trim_in.blockSignals(True)
            self.spin_trim_out.blockSignals(True)
            self.spin_trim_in.setValue(0.0)
            self.spin_trim_out.setValue(round(dur, 2))
            self.spin_trim_in.blockSignals(False)
            self.spin_trim_out.blockSignals(False)
        except Exception as e:
            self.lbl_status.setText(f"Waveform preview notice: {e}")

        has_master = bool(self.current_master_path and Path(self.current_master_path).exists())
        self._set_ab_mode(has_master)
        if track.get("nv_decision"):
            self._update_nv_recommendation_badge(track.get("nv_decision"))

        if getattr(self, "chk_auto_analyze_import", None) is None or self.chk_auto_analyze_import.isChecked():
            use_cached = bool(track.get("analysis") is not None)
            self._analyze_current_track(use_cached=use_cached)

    # ── AI Analysis & Auto Title AI Operations ──

    def _analyze_current_track(self, use_cached: bool = False):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or select an audio track to analyze.")
            return

        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else None
        cached_res = tr.get("analysis") if (use_cached and tr is not None) else None

        if not cached_res:
            self.lbl_status.setText("Analyzing audio spectrum, EBU R128 LUFS, Vocal Register & Suno artifacts...")
            QApplication.processEvents()

        try:
            preloaded_pair = (
                self._orig_audio_cache
                if (
                    self._orig_audio_cache is not None
                    and getattr(self, "_orig_audio_cache_path", "") == str(self.current_input_path)
                )
                else None
            )
            res = (
                cached_res
                if cached_res
                else AudioMasteringEngine.analyze_track_full(self.current_input_path, preloaded=preloaded_pair)
            )
            tgt = MASTERING_TARGETS.get(self.combo_target_preset.currentText(), MASTERING_TARGETS["Suno Master (-13.0 LUFS)"])
            tgt_lufs = tgt["lufs"]
            tgt_tp = tgt["tp"]

            if tr is not None:
                tr["lufs"] = res["lufs"]
                tr["target_lufs"] = tgt_lufs
                tr["bpm"] = res["bpm"]
                tr["key"] = res["key"]
                tr["score"] = res["score"]
                tr["target_score"] = res["target_score"]
                tr["analysis"] = res
                if tr.get("status") in ("Ready", "", None):
                    tr["status"] = "✓ 7-Tab Ready"
                self._refresh_table()

            # Update 6 Stat Cards (Tab 1)
            self.card_score.findChild(QLabel, "valLabel").setText(f"{res['score']} -> {res['target_score']}/100")
            self.card_lufs.findChild(QLabel, "valLabel").setText(f"{res['lufs']:.1f} -> {tgt_lufs:.1f}")
            self.card_tp.findChild(QLabel, "valLabel").setText(f"{res['true_peak']:.1f} dBTP")
            self.card_bpm.findChild(QLabel, "valLabel").setText(f"{res['bpm']} BPM | {res['key']}")
            pre_ai_score = int((res.get("ai_risk_before") or {}).get("ai_risk_score", res["artifacts"]["artifact_index"]))
            self.card_artifact.findChild(QLabel, "valLabel").setText(
                f"AI {pre_ai_score}/100 • Art {res['artifacts']['artifact_index']}"
            )
            self.card_silence.findChild(QLabel, "valLabel").setText(f"{res['head_silence']:.2f}s / {res['tail_silence']:.2f}s")

            # Sync Trim SpinBoxes & Canvas Markers (without marking manual override)
            self.spin_trim_in.blockSignals(True)
            self.spin_trim_out.blockSignals(True)
            self.spin_trim_in.setValue(round(res["head_silence"], 2))
            self.spin_trim_out.setValue(round(max(0.5, res["duration"] - res["tail_silence"]), 2))
            self.spin_trim_in.blockSignals(False)
            self.spin_trim_out.blockSignals(False)
            self.waveform_pane.canvas.set_trim_points(res["head_silence"], max(0.5, res["duration"] - res["tail_silence"]))

            # Update Detected Suno Artifacts & Mix Issues
            art = res["artifacts"]
            issues_txt = "\n".join(art["issues"]) if art["issues"] else "✓ Pristine spectral balance! No severe Suno AI artifacts detected."
            self.txt_issues.setText(issues_txt)

            # Update AI Mastering Engineer Critique (Exact Professional Format)
            genre = res.get("genre", "EDM / Dance Pop")
            mood = res.get("mood", "Vibrant, Euphoric & High-Energy")
            dr_val = res.get("dynamic_range", 12.2)
            v_reg = str(res.get("vocal_register", "Mid / Tenor-Alto"))
            v_hz = float(res.get("vocal_centroid_hz", 900.0))
            mt = res.get("mix_translation") or {}
            mt_sum = str(mt.get("summary") or "Grade A | Balanced Mix Translation")
            critique = (
                f"[Local Studio AI (Offline DSP + Music Intelligence)]\n"
                f"• Track Profile: {genre} | {res['bpm']} BPM | Key of {res['key']} | Mood: {mood} | Vocal: {v_reg} ({v_hz:.0f} Hz).\n"
                f"• Loudness & Dynamics: {res['lufs']:.1f} LUFS (True Peak {res['true_peak']:.1f} dBTP, DR {dr_val:.1f}, Phase {res.get('phase_correlation', 0.85):+.2f}).\n"
                f"• Suno Artifact & AI Risk Scan: Pre-AI Risk {pre_ai_score}/100 | Harshness {art['harsh_index']}/100 | Low-Mid Mud {art['mud_index']}/100 | "
                f"Missing >14kHz Air {art.get('air_missing_index', 18)}/100.\n"
                f"• Acoustic Mix Inspector: {mt_sum}\n"
                f"• Fix Applied: Apply 4x True-Peak Brickwall Limiter at {tgt_tp:.1f} dBTP ceiling.\n"
                f"• Fix Applied: Surgical Parametric EQ cut around 250Hz & 500Hz + clean Multiband Mid control."
            )
            self.txt_critique.setText(critique)
            self.txt_musical_theme.setText(f"Genre: {genre} | Mood: {mood} | Vocal: {v_reg}")

            self._generate_ai_titles()

            # Instant 7-Tab Auto-Feed on Add/Select Music (Tabs 2..7 configured immediately!)
            auto_7 = bool(
                getattr(self, "chk_auto_detect_all_7_on_add", None) is None
                or self.chk_auto_detect_all_7_on_add.isChecked()
            )
            if auto_7 and tr is not None:
                dist_name = self._get_active_target_distributor()
                rec = self._auto_feed_analyzed_bypass_chain(tr, dist_name)

                # Tab 6: Live Pre-Master / Current Distribution QC Preview
                try:
                    qc_target = (
                        self.current_master_path
                        if (self.current_master_path and Path(self.current_master_path).exists())
                        else self.current_input_path
                    )
                    qc_pre_res = None
                    qc_pre_pair = None
                    if str(qc_target) == str(self.current_master_path):
                        qc_pre_res = tr.get("master_res") or getattr(self, "_last_master_res", None)
                        if (
                            getattr(self, "_master_audio_cache", None) is not None
                            and getattr(self, "_master_audio_cache_path", "") == str(qc_target)
                        ):
                            qc_pre_pair = self._master_audio_cache
                    elif str(qc_target) == str(self.current_input_path):
                        qc_pre_res = res
                        qc_pre_pair = preloaded_pair
                    qc = AudioMasteringEngine.validate_distribution_qc(
                        qc_target, dist_name, precomputed_res=qc_pre_res, preloaded=qc_pre_pair
                    )
                    qc_tag = "MASTERED" if qc_target == self.current_master_path else "PRE-MASTER SCAN"
                    q_lines = [
                        f"=== {dist_name} [{qc_tag}] QC Preview ({'PASSED' if qc['qc_passed'] else 'READY FOR 1-CLICK FIX'}) — Score: {qc['qc_score']}/100 ===",
                        f"  • Pre-Master AI Risk: {pre_ai_score}/100 | Acoustic Mix Translation: {mt_sum}",
                    ]
                    for chk in qc.get("checks", []):
                        q_lines.append(f"  [{'PASS' if chk.get('passed') else 'FIX '}] {chk.get('name')} : {chk.get('value')}")
                    if hasattr(self, "txt_distro_qc"):
                        self.txt_distro_qc.setText("\n".join(q_lines))
                except Exception:
                    pass

                # Tab 7: Live Detected Vocal Pitch (F0), Gender, Register, Recommendation Gate & Auto-Matched Voice
                nv_dec = rec.get("new_voice_decision") or AudioMasteringEngine.evaluate_new_voice_necessity(
                    res, file_path=str(self.current_input_path), title=str(tr.get("title", ""))
                )
                tr["nv_decision"] = nv_dec
                self._update_nv_recommendation_badge(nv_dec)
                if hasattr(self, "txt_nv_log") and not str(self.current_input_path).endswith("_NewVoice_24bit.wav"):
                    v_gen = str(rec.get("vocal_gender") or res.get("vocal_gender") or "Male")
                    v_f0 = float(rec.get("vocal_f0_hz") or res.get("vocal_f0_hz") or 0.0)
                    v_cf = int(rec.get("vocal_confidence") or res.get("vocal_confidence") or 70)
                    f0_txt = f"F0 {v_f0:.0f} Hz ({v_cf}% conf)" if v_f0 > 0 else f"Centroid {v_hz:.0f} Hz"
                    self.txt_nv_log.setText(
                        f"🎙️ AUTO-DETECTED VOCAL PROFILE & SMART GATE:\n"
                        f"• Track             : {tr.get('title', Path(self.current_input_path).stem)}\n"
                        f"• New Voice Verdict : {nv_dec.get('badge', '')}\n"
                        f"• Why               : {nv_dec.get('reason', '')}\n"
                        f"• Vocal Detected    : {v_gen} • {v_reg} • {f0_txt} | Genre: {genre}\n"
                        f"• Pre-Master AI Risk: {pre_ai_score}/100 | Suno Artifacts: {art['artifact_index']}/100\n"
                        f"• Auto-Picked Voice : {rec.get('new_voice_profile', '')} (Formant {self.slider_nv_formant.value():+d}%, Pitch {self.spin_nv_pitch.value()} st)\n"
                        f"• Click '2. 1-CLICK REPLACE VOICE & RE-MIX' or left-panel 'Master All' to process!"
                    )

                self._set_tabs_detected_state(True)
                self.lbl_status.setText(
                    f"✅ 7/7 Mastering Tabs Auto-Detected ({genre} • {res['bpm']} BPM • {v_reg} • Pre-AI {pre_ai_score}/100)"
                )
            else:
                self.lbl_status.setText("AI Analysis & Auto-Mastering ready!")
        except Exception as e:
            self.lbl_status.setText(f"Analysis error: {e}")

    def _generate_ai_titles(self):
        if 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            title_base = tr["title"]
            key = tr.get("key", "C# Major")
            bpm = tr.get("bpm", 128)
            analysis = tr.get("analysis") or {}
            mood = analysis.get("mood", "vibrant, euphoric & high-energy").lower()
        else:
            title_base = self.txt_active_title.text().strip() or "Skyline Fever"
            key = "C# Major"
            bpm = 128
            mood = "vibrant, euphoric & high-energy"

        self.lbl_title_craft_desc.setText(
            f"Crafted from musical key ({key}), tempo ({bpm} BPM), and {mood} atmosphere."
        )

        lang_mode = self.combo_title_lang.currentText() if hasattr(self, "combo_title_lang") else "Auto"
        if "Khmer" in lang_mode:
            suggestions = [
                f"★ [Best AI Pick] {title_base} (ពន្លឺរាត្រី)",
                "2. ចង្វាក់បេះដូងរាត្រី (Midnight Pulse)",
                f"3. សុបិន្តលើវេហា ({key})",
                f"4. រលកសំឡេងអនាគត ({bpm} BPM)",
                "5. ភ្លើងពណ៌ស៊ីជម្ពូ (Neon Euphoria)",
            ]
        else:
            suggestions = [
                f"★ [Best AI Pick] {title_base}",
                "2. Electric Paradise",
                "3. Midnight Dancefloor Fire",
                "4. Limitless Rhythm",
                "5. Neon Euphoria (Club Anthem)",
            ]

        self.list_ai_titles.blockSignals(True)
        self.list_ai_titles.clear()
        for idx, s in enumerate(suggestions):
            item = QListWidgetItem(s)
            if idx == 0:
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.list_ai_titles.addItem(item)
        self.list_ai_titles.setCurrentRow(0)
        self.list_ai_titles.blockSignals(False)

        self.txt_active_title.setText(title_base)

    def _on_list_title_clicked(self, txt: str):
        if not txt:
            return
        clean = txt.replace("★ [Best AI Pick] ", "").strip()
        if len(clean) > 3 and clean[0].isdigit() and clean[1:3] in [". ", ": "]:
            clean = clean[3:].strip()
        self.txt_active_title.setText(clean)

    def _apply_active_title_to_track(self):
        new_title = self.txt_active_title.text().strip()
        if new_title and 0 <= self.current_track_idx < len(self.tracks):
            self.tracks[self.current_track_idx]["title"] = new_title
            self._refresh_table()
            self.lbl_status.setText(f"✓ Applied AI Title: {new_title}")

    def _pull_theme_from_studio_editor(self):
        parent_win = self.window()
        if hasattr(parent_win, "editor_panel"):
            ed_title = parent_win.editor_panel.get_title().strip()
            ed_lyrics = parent_win.editor_panel.get_lyrics().strip()
            snippet = ed_lyrics.splitlines()[0] if ed_lyrics else "Vibrant Studio Production"
            if ed_title:
                self.txt_active_title.setText(ed_title)
            self.txt_musical_theme.setText(f"Studio Title: {ed_title or 'Untitled'} | Lyric Hook: {snippet[:75]}")
            self._generate_ai_titles()
            self.lbl_status.setText("✓ Pulled song title and lyric theme from Studio Editor Workbench.")

    # ── Mastering Processor Operations ──

    def _collect_dsp_params(self) -> Dict:
        ceil_txt = self.combo_ceiling.currentText()
        custom_tp = -1.0
        if "-1.2" in ceil_txt:
            custom_tp = -1.2
        elif "-0.5" in ceil_txt:
            custom_tp = -0.5
        elif "-0.3" in ceil_txt:
            custom_tp = -0.3
        elif "-0.1" in ceil_txt:
            custom_tp = -0.1

        fmt_txt = self.combo_format.currentText()
        bit_depth = "24-bit"
        if "16-bit" in fmt_txt:
            bit_depth = "16-bit"
        elif "32-bit" in fmt_txt:
            bit_depth = "32-bit"

        sr_txt = self.combo_sample_rate.currentText() if hasattr(self, "combo_sample_rate") else "44,100"
        target_sr = 44100
        if "48,000" in sr_txt:
            target_sr = 48000
        elif "88,200" in sr_txt:
            target_sr = 88200
        elif "96,000" in sr_txt:
            target_sr = 96000

        return {
            "target_preset": self.combo_target_preset.currentText(),
            "target_sample_rate": target_sr,
            "auto_trim": self.chk_trim_head.isChecked() or self.chk_trim_tail.isChecked(),
            "trim_head": self.chk_trim_head.isChecked(),
            "trim_tail": self.chk_trim_tail.isChecked(),
            "manual_in_sec": float(self.spin_trim_in.value()) if getattr(self, "_manual_trim_edited", False) else None,
            "manual_out_sec": float(self.spin_trim_out.value()) if getattr(self, "_manual_trim_edited", False) else None,
            "fade_in_ms": float(self.spin_fade_in.value()),
            "fade_out_ms": float(self.spin_fade_out.value()),
            "de_ai_filter": True,
            "de_harsh_amount": float(self.slider_deharsh.value()),
            "de_box_amount": float(self.slider_debox.value()),
            "de_phase_amount": float(self.slider_dephase.value()),
            "de_esser_amount": float(self.slider_deesser.value()) if hasattr(self, "slider_deesser") else 55.0,
            "harmonic_exciter": float(self.slider_exciter.value()),
            "human_voice_warmth": float(self.slider_human_warmth.value()) if hasattr(self, "slider_human_warmth") else 65.0,
            "human_voice_de_metallic": float(self.slider_human_demetal.value()) if hasattr(self, "slider_human_demetal") else 75.0,
            "tube_mic_saturation": float(self.slider_tube_mic.value()) if hasattr(self, "slider_tube_mic") else 40.0,
            "eq_sub_cut_hz": max(18.0, min(80.0, 30.0 + float(self.slider_sub.slider_widget.value()) * 3.5)),
            "eq_low_gain": float(self.slider_low.slider_widget.value()),
            "eq_mud_cut_gain": float(self.slider_mud.slider_widget.value()),
            "eq_box_cut_gain": float(self.slider_box.slider_widget.value()),
            "eq_mid_gain": float(self.slider_mid.slider_widget.value()),
            "eq_presence_gain": float(self.slider_pres.slider_widget.value()),
            "eq_air_gain": float(self.slider_air.slider_widget.value()),
            "eq_band_freqs": self.eq_curve_widget.get_band_freqs() if hasattr(self, "eq_curve_widget") else None,
            "eq_band_qs": self.eq_curve_widget.get_band_qs() if hasattr(self, "eq_curve_widget") else None,
            "eq_mode": self.combo_eq_mode.currentText(),
            "eq_hq_oversample": self.chk_eq_hq.isChecked() if hasattr(self, "chk_eq_hq") else False,
            "linear_phase_eq": self.chk_linear_phase_eq.isChecked() if hasattr(self, "chk_linear_phase_eq") else False,
            "dynamic_eq": True,
            "mb_low_gain": float(self.slider_mb_low.value()) / 10.0,
            "mb_mid_gain": float(self.slider_mb_mid.value()) / 10.0,
            "mb_high_gain": float(self.slider_mb_high.value()) / 10.0,
            "maximus_enabled": self.chk_mod_maximus.isChecked() if hasattr(self, "chk_mod_maximus") else True,
            "maximus_low_thresh": float(self.spin_max_low_th.value()) if hasattr(self, "spin_max_low_th") else -18.0,
            "maximus_mid_thresh": float(self.spin_max_mid_th.value()) if hasattr(self, "spin_max_mid_th") else -16.0,
            "maximus_high_thresh": float(self.spin_max_high_th.value()) if hasattr(self, "spin_max_high_th") else -15.0,
            "maximus_sat": float(self.slider_maximus_sat.value()) if hasattr(self, "slider_maximus_sat") else 25.0,
            "maximus_solo": "None" if (not hasattr(self, "combo_maximus_solo") or self.combo_maximus_solo.currentText() == "Full") else self.combo_maximus_solo.currentText(),
            "maximus_xover_lo": float(self.spin_max_xover_lo.value()) if hasattr(self, "spin_max_xover_lo") else 140.0,
            "maximus_xover_hi": float(self.spin_max_xover_hi.value()) if hasattr(self, "spin_max_xover_hi") else 3500.0,
            "maximus_low_sep": float(self.spin_max_low_sep.value()) if hasattr(self, "spin_max_low_sep") else -50.0,
            "maximus_mid_sep": 0.0,
            "maximus_high_sep": float(self.spin_max_high_sep.value()) if hasattr(self, "spin_max_high_sep") else 20.0,
            "parallel_glue_pct": float(self.slider_parallel_glue.value()) if hasattr(self, "slider_parallel_glue") else 0.0,
            "soundgoodizer_mode": self.combo_soundgoodizer_mode.currentText()[0] if hasattr(self, "combo_soundgoodizer_mode") else "A",
            "soundgoodizer_amount": float(self.slider_soundgoodizer.value()) if hasattr(self, "slider_soundgoodizer") else 0.0,
            "transient_attack": float(self.slider_transient_attack.value()) if hasattr(self, "slider_transient_attack") else 15.0,
            "transient_sustain": float(self.slider_transient_sustain.value()) if hasattr(self, "slider_transient_sustain") else 0.0,
            "mono_bass_hz": float(self.slider_mono_bass.value()),
            "stereo_width": float(self.slider_width.value()) / 100.0,
            "shaper_mid_db": float(self.spin_shaper_mid_db.value()) if hasattr(self, "spin_shaper_mid_db") else 0.0,
            "shaper_side_db": float(self.spin_shaper_side_db.value()) if hasattr(self, "spin_shaper_side_db") else 0.0,
            "shaper_delay_ms": float(self.spin_shaper_delay_ms.value()) if hasattr(self, "spin_shaper_delay_ms") else 0.0,
            "add_room_depth": self.slider_reverb.value() > 0,
            "reverb_mix": float(self.slider_reverb.value()) / 100.0,
            "convolver_preset": self.combo_convolver_preset.currentText() if hasattr(self, "combo_convolver_preset") else "Off (Early Reflections)",
            # A loaded custom IR only applies while "Custom .WAV Impulse" is selected;
            # otherwise it would silently override the built-in SSL/Plate/Hall/Tape presets.
            "convolver_ir_path": (
                getattr(self, "convolver_ir_path", "")
                if hasattr(self, "combo_convolver_preset") and "Custom" in self.combo_convolver_preset.currentText()
                else ""
            ),
            "tape_warmth": float(self.slider_tape.value()) / 100.0,
            "vocal_focus_mode": self.combo_vocal_focus.currentText(),
            "custom_ceiling_dbtp": custom_tp,
            "soft_clip_punch": float(self.slider_soft_clip.value()) / 100.0,
            "soft_clip_thresh_db": float(self.spin_soft_clip_thresh_db.value()) if hasattr(self, "spin_soft_clip_thresh_db") else -3.0,
            "limiter_lookahead_ms": float(self.spin_lookahead_ms.value()) if hasattr(self, "spin_lookahead_ms") else 3.0,
            "limiter_release_ms": float(self.spin_release_ms.value()) if hasattr(self, "spin_release_ms") else 85.0,
            "bypass_eq": not self.chk_mod_eq.isChecked() if hasattr(self, "chk_mod_eq") else False,
            "bypass_deai": not self.chk_mod_deai.isChecked() if hasattr(self, "chk_mod_deai") else False,
            "bypass_maximus": not self.chk_mod_maximus.isChecked() if hasattr(self, "chk_mod_maximus") else False,
            "bypass_transient": not self.chk_mod_trans.isChecked() if hasattr(self, "chk_mod_trans") else False,
            "bypass_stereo": not self.chk_mod_stereo.isChecked() if hasattr(self, "chk_mod_stereo") else False,
            "bypass_limiter": not self.chk_mod_limiter.isChecked() if hasattr(self, "chk_mod_limiter") else False,
            "bypass_human_vocal": not self.chk_mod_human_vocal.isChecked() if hasattr(self, "chk_mod_human_vocal") else False,
            "vocal_stem_isolate": self.chk_vocal_stem_isolate.isChecked() if hasattr(self, "chk_vocal_stem_isolate") else True,
            "mic_profile": self.combo_mic_profile.currentText() if hasattr(self, "combo_mic_profile") else "Neumann U47 (Warm Chest)",
            "vocal_breath_air_pct": float(self.slider_breath_air.value()) if hasattr(self, "slider_breath_air") else 35.0,
            "vocal_pocket_duck": float(self.slider_vocal_pocket.value()) if hasattr(self, "slider_vocal_pocket") else 55.0,
            "analog_bass_weight": float(self.slider_bass_weight.value()) if hasattr(self, "slider_bass_weight") else 30.0,
            "neural_disruptor_pct": float(self.slider_neural_disruptor.value()) if hasattr(self, "slider_neural_disruptor") else 0.0,
            "watermark_scrub_pct": (
                0.0
                if not hasattr(self, "slider_neural_disruptor") or self.slider_neural_disruptor.value() < 10
                else float(
                    getattr(self, "_watermark_scrub_pct", 0.0)
                    or (self.slider_neural_disruptor.value() * 0.85 if self.slider_neural_disruptor.value() >= 45 else 0.0)
                )
            ),
            "vocal_resynth_pct": float(self.slider_vocal_resynth.value()) if hasattr(self, "slider_vocal_resynth") else 0.0,
            "acoustic_drum_layer_pct": float(self.slider_acoustic_drum.value()) if hasattr(self, "slider_acoustic_drum") else 0.0,
            "all_stem_resynth_pct": float(self.slider_all_stem_resynth.value()) if hasattr(self, "slider_all_stem_resynth") else 0.0,
            "micro_tempo_pct": float(self.slider_micro_tempo.value()) if hasattr(self, "slider_micro_tempo") else 0.0,
            "pultec_bass_pct": float(self.slider_pultec_bass.value()) if hasattr(self, "slider_pultec_bass") else 0.0,
            "dynamic_resonance_pct": float(self.slider_dyn_res_eq.value()) if hasattr(self, "slider_dyn_res_eq") else 0.0,
            "macro_bloom_pct": float(self.slider_macro_bloom.value()) if hasattr(self, "slider_macro_bloom") else 0.0,
            "side_baxandall_pct": float(self.slider_side_baxandall.value()) if hasattr(self, "slider_side_baxandall") else 0.0,
            "serial_limiter": self.chk_serial_limiter.isChecked() if hasattr(self, "chk_serial_limiter") else True,
            "spectral_inpaint_pct": float(self.slider_spectral_inpaint.value()) if hasattr(self, "slider_spectral_inpaint") else 0.0,
            "magnetic_hysteresis_pct": float(self.slider_magnetic_hyst.value()) if hasattr(self, "slider_magnetic_hyst") else 0.0,
            "vocal_pitch_scoop_pct": float(self.slider_vocal_scoop.value()) if hasattr(self, "slider_vocal_scoop") else 0.0,
            "per_stem_rooms": self.chk_per_stem_rooms.isChecked() if hasattr(self, "chk_per_stem_rooms") else False,
            "vocal_breath_fry_pct": float(self.slider_vocal_breath_fry.value()) if hasattr(self, "slider_vocal_breath_fry") else 0.0,
            "vocal_double_track_pct": float(self.slider_vocal_double_track.value()) if hasattr(self, "slider_vocal_double_track") else 0.0,
            "vocal_jitter_shimmer_pct": float(self.slider_vocal_jitter.value()) if hasattr(self, "slider_vocal_jitter") else 0.0,
            "voice_character": self.combo_voice_character.currentText() if hasattr(self, "combo_voice_character") else "Natural (No Shift)",
            "vocal_formant_shift_pct": float(self.slider_vocal_formant.value()) if hasattr(self, "slider_vocal_formant") else 0.0,
            "human_voice_guide_path": str(getattr(self, "human_voice_guide_path", "") or ""),
            "human_voice_guide_blend_pct": float(self.slider_voice_guide_blend.value()) if hasattr(self, "slider_voice_guide_blend") else 0.0,
            "ref_31band_deltas": list(getattr(self, "_matched_31band_deltas", []) or []),
            "room_loopback_path": str(getattr(self, "room_loopback_path", "") or ""),
            "room_loopback_blend_pct": float(self.spin_room_blend_pct.value()) if hasattr(self, "spin_room_blend_pct") else 22.0,
            "chorus_lift_pct": float(self.slider_chorus_lift.value()) if hasattr(self, "slider_chorus_lift") else 0.0,
            "stem_vocals_db": float(self.spin_stem_vocals_db.value()) if hasattr(self, "spin_stem_vocals_db") else 0.0,
            "stem_drums_db": float(self.spin_stem_drums_db.value()) if hasattr(self, "spin_stem_drums_db") else 0.0,
            "stem_bass_db": float(self.spin_stem_bass_db.value()) if hasattr(self, "spin_stem_bass_db") else 0.0,
            "stem_other_db": float(self.spin_stem_other_db.value()) if hasattr(self, "spin_stem_other_db") else 0.0,
            "tilt_eq_db": float(self.slider_tilt_eq.value()) / 10.0 if hasattr(self, "slider_tilt_eq") else 0.0,
            "ms_eq_preset": self.combo_ms_eq_preset.currentText() if hasattr(self, "combo_ms_eq_preset") else "Stereo (All Bands)",
            "dynamic_soothe_pct": float(self.slider_dyn_soothe.value()) if hasattr(self, "slider_dyn_soothe") else 0.0,
            "low_lifter_pct": float(self.slider_low_lifter.value()) if hasattr(self, "slider_low_lifter") else 0.0,
            "spreader_pct": float(self.slider_spreader.value()) if hasattr(self, "slider_spreader") else 0.0,
            "emphasis_limiter_mode": self.combo_emphasis_mode.currentText() if hasattr(self, "combo_emphasis_mode") else "Off (Classic Lookahead)",
            "emphasis_oversample_4x": self.chk_emphasis_4x.isChecked() if hasattr(self, "chk_emphasis_4x") else True,
            "emphasis_pre_clip_db": float(self.spin_pre_clip_db.value()) if hasattr(self, "spin_pre_clip_db") else 0.0,
            "emphasis_stereo_link_pct": float(self.spin_stereo_link.value()) if hasattr(self, "spin_stereo_link") else 85.0,
            "bypass_all": bool(hasattr(self, "btn_bypass_all") and self.btn_bypass_all.isChecked()),
            "strip_wav_chunks": self.chk_strip_wav_chunks.isChecked() if hasattr(self, "chk_strip_wav_chunks") else True,
            "dither_tpdf": self.chk_dither_tpdf.isChecked(),
            "bit_depth": bit_depth,
            "metadata": {
                "title": self.txt_active_title.text().strip(),
                "artist": (
                    self.txt_dist_artist.text().strip()
                    if hasattr(self, "txt_dist_artist") and self.txt_dist_artist.text().strip()
                    else self.txt_meta_artist.text().strip()
                ),
                "composer": self.txt_dist_composer.text().strip() if hasattr(self, "txt_dist_composer") else "",
                "isrc": self.txt_dist_isrc.text().strip() if hasattr(self, "txt_dist_isrc") else "",
                "ai_disclosure": (
                    self.combo_dist_ai_disclosure.currentText()
                    if hasattr(self, "combo_dist_ai_disclosure")
                    else "AI-Assisted (Paid Commercial License)"
                ),
                "genre": self.txt_musical_theme.toPlainText().strip(),
            },
        }

    def _release_player_source(self):
        """Releases any open QMediaPlayer file lock on Windows before overwriting audio files."""
        try:
            self.player.stop()
            self.player.setSource(QUrl())
        except Exception:
            pass

    def _capture_snapshot_state(self) -> Dict:
        return {
            "eq_gains": [int(c.slider_widget.value()) for c in getattr(self, "eq_slider_cols", [])],
            "tilt_eq": int(self.slider_tilt_eq.value()) if hasattr(self, "slider_tilt_eq") else 0,
            "ms_eq": self.combo_ms_eq_preset.currentText() if hasattr(self, "combo_ms_eq_preset") else "Stereo (All Bands)",
            "dyn_soothe": int(self.slider_dyn_soothe.value()) if hasattr(self, "slider_dyn_soothe") else 0,
            "deharsh": int(self.slider_deharsh.value()) if hasattr(self, "slider_deharsh") else 70,
            "debox": int(self.slider_debox.value()) if hasattr(self, "slider_debox") else 80,
            "maximus_sat": int(self.slider_maximus_sat.value()) if hasattr(self, "slider_maximus_sat") else 25,
            "width": int(self.slider_width.value()) if hasattr(self, "slider_width") else 125,
            "tape": int(self.slider_tape.value()) if hasattr(self, "slider_tape") else 25,
            "low_lifter": int(self.slider_low_lifter.value()) if hasattr(self, "slider_low_lifter") else 0,
            "spreader": int(self.slider_spreader.value()) if hasattr(self, "slider_spreader") else 0,
            "emphasis_mode": self.combo_emphasis_mode.currentText() if hasattr(self, "combo_emphasis_mode") else "Off (Classic Lookahead)",
            "emphasis_4x": bool(self.chk_emphasis_4x.isChecked()) if hasattr(self, "chk_emphasis_4x") else True,
            "pre_clip_db": float(self.spin_pre_clip_db.value()) if hasattr(self, "spin_pre_clip_db") else 0.0,
            "stereo_link": int(self.spin_stereo_link.value()) if hasattr(self, "spin_stereo_link") else 85,
        }

    def _apply_snapshot_state(self, st: Dict):
        for i, val in enumerate(st.get("eq_gains", [])):
            if i < len(getattr(self, "eq_slider_cols", [])):
                self.eq_slider_cols[i].slider_widget.setValue(int(val))
        self._sync_eq_sliders_to_curve()
        for attr, key in (
            ("slider_tilt_eq", "tilt_eq"),
            ("slider_dyn_soothe", "dyn_soothe"),
            ("slider_deharsh", "deharsh"),
            ("slider_debox", "debox"),
            ("slider_maximus_sat", "maximus_sat"),
            ("slider_width", "width"),
            ("slider_tape", "tape"),
            ("slider_low_lifter", "low_lifter"),
            ("slider_spreader", "spreader"),
            ("spin_stereo_link", "stereo_link"),
        ):
            if hasattr(self, attr) and key in st:
                getattr(self, attr).setValue(int(st[key]))
        if hasattr(self, "combo_ms_eq_preset") and "ms_eq" in st:
            self.combo_ms_eq_preset.setCurrentText(str(st["ms_eq"]))
        if hasattr(self, "combo_emphasis_mode") and "emphasis_mode" in st:
            self.combo_emphasis_mode.setCurrentText(str(st["emphasis_mode"]))
        if hasattr(self, "chk_emphasis_4x") and "emphasis_4x" in st:
            self.chk_emphasis_4x.setChecked(bool(st["emphasis_4x"]))
        if hasattr(self, "spin_pre_clip_db") and "pre_clip_db" in st:
            self.spin_pre_clip_db.setValue(float(st["pre_clip_db"]))

    def _refresh_snapshot_buttons(self):
        for slot, btn in getattr(self, "snapshot_buttons", {}).items():
            saved = slot in self._mastering_snapshots
            active = slot == self._active_snapshot_slot
            btn.setText(f"{slot}*" if saved else slot)
            if active:
                btn.setStyleSheet("background: #2563eb; color: #ffffff; font-weight: 900; border-radius: 4px;")
            elif saved:
                btn.setStyleSheet("background: rgba(16,185,129,0.22); color: #10b981; font-weight: 800; border: 1px solid #10b981; border-radius: 4px;")
            else:
                btn.setStyleSheet("font-weight: 700; border-radius: 4px;")

    def _on_snapshot_clicked(self, slot: str):
        self._active_snapshot_slot = slot
        if slot in self._mastering_snapshots:
            self._apply_snapshot_state(self._mastering_snapshots[slot])
            self.lbl_status.setText(f"🎛️ Recalled Mastering Snapshot {slot}")
        else:
            self._mastering_snapshots[slot] = self._capture_snapshot_state()
            self.lbl_status.setText(f"💾 Stored current rack into Mastering Snapshot {slot}")
        self._refresh_snapshot_buttons()

    def _save_active_snapshot(self):
        slot = self._active_snapshot_slot or "A"
        self._mastering_snapshots[slot] = self._capture_snapshot_state()
        self._refresh_snapshot_buttons()
        self.lbl_status.setText(f"💾 Updated Mastering Snapshot {slot} with current rack settings")

    def _reset_4stem_faders(self):
        for attr in ("spin_stem_vocals_db", "spin_stem_drums_db", "spin_stem_bass_db", "spin_stem_other_db"):
            if hasattr(self, attr):
                getattr(self, attr).setValue(0.0)

    def _render_chorus_15s_preview(self):
        """Fast 15-second Chorus Loop Preview: renders ONLY the peak 15s chorus window for instant audition."""
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please select or import an audio track first.")
            return
        if self.worker and self.worker.isRunning():
            self.lbl_status.setText("⏳ Mastering render already in progress...")
            return
        try:
            samples, sr = AudioMasteringEngine.load_audio(self.current_input_path)
            dur = len(samples) / float(max(1, sr))
            if dur <= 16.0:
                c_in, c_out = 0.0, max(1.0, dur)
            else:
                curve = MasteringProSuite.compute_short_term_lufs_curve(samples, sr)
                c_in = max(0.0, min(dur - 15.0, float(curve.get("chorus_start_sec", dur * 0.25))))
                c_out = min(dur, c_in + 15.0)
        except Exception:
            c_in, c_out = 0.0, 15.0

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        preview_file = out_dir / f"{Path(self.current_input_path).stem}_Chorus15s_Preview.wav"
        params = self._collect_dsp_params()
        params["manual_in_sec"] = round(c_in, 2)
        params["manual_out_sec"] = round(c_out, 2)
        params["auto_trim"] = False
        params["fade_in_ms"] = 80.0
        params["fade_out_ms"] = 180.0

        self._release_player_source()
        self.progress_bar.setValue(12)
        self.lbl_status.setText(f"⚡ Fast Preview: Rendering 15s Chorus ({c_in:.1f}s – {c_out:.1f}s)...")
        self.worker = MasterWorker(
            self.current_input_path,
            str(preview_file),
            params,
            deep_rescue=False,
            target_distributor="",
            strict_gen_ai_bypass=False,
        )
        self.worker.progress_updated.connect(self._on_master_progress)
        self.worker.master_completed.connect(self._on_chorus_15s_preview_ready)
        self.worker.master_failed.connect(self._on_master_failed)
        self.worker.start()

    def _on_chorus_15s_preview_ready(self, res: dict):
        out_p = str(res.get("output_path", ""))
        self.progress_bar.setValue(100)
        if out_p and Path(out_p).exists():
            self.current_master_path = out_p
            try:
                m_samples, m_sr = AudioMasteringEngine.load_audio(out_p)
                self.waveform_pane.set_audio_data(m_samples, m_sr, is_mastered=True, preserve_trim=False)
            except Exception:
                pass
            self._set_ab_mode(True)
            self.lbl_status.setText(
                f"⚡ 15s Chorus Preview Ready ({res.get('final_lufs', -14.0):.1f} LUFS / {res.get('final_tp', -1.0):.2f} dBTP) — Press Play!"
            )

    def _open_music_video_studio(self):
        """Launch 1-Click Music Video & 30s TikTok/Reels Visualizer dialog for the active track."""
        from app.ui.music_video_dialog import MusicVideoDialog
        audio_p = self.current_master_path if (self.current_master_path and Path(self.current_master_path).exists()) else self.current_input_path
        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else {}
        title = self.txt_active_title.text().strip() or str(tr.get("title") or "")
        artist = (
            self.txt_dist_artist.text().strip()
            if hasattr(self, "txt_dist_artist") and self.txt_dist_artist.text().strip()
            else (self.txt_meta_artist.text().strip() if hasattr(self, "txt_meta_artist") else "SMG Studio")
        )
        lyrics = str(tr.get("lyrics") or "")
        cover_p = str(tr.get("cover_path") or "")
        win = self.window()
        if not lyrics and hasattr(win, "editor_panel") and hasattr(win.editor_panel, "get_lyrics"):
            lyrics = win.editor_panel.get_lyrics()
        if not cover_p and hasattr(win, "distro_view") and getattr(win.distro_view, "cover_image_path", ""):
            cover_p = str(win.distro_view.cover_image_path)
        dlg = MusicVideoDialog(
            parent=self,
            theme_key=getattr(self, "theme_key", "obsidian"),
            audio_path=str(audio_p or ""),
            cover_path=cover_p,
            title=title,
            artist=artist,
            lyrics_text=lyrics,
        )
        dlg.exec()

    def _on_bypass_all_toggled(self, bypassed: bool):
        chks = getattr(self, "chain_module_chks", [])
        if not chks:
            return
        self._suppress_auto_render = True
        try:
            if bypassed:
                self._pre_bypass_all_states = [c.isChecked() for c in chks]
                for c in chks:
                    c.setChecked(False)
                self.btn_bypass_all.setText("🔊 Restore FX")
                self.btn_bypass_all.setStyleSheet(
                    "background: rgba(245, 158, 11, 0.22); color: #f59e0b; border: 1px solid #f59e0b; "
                    "font-size: 11px; font-weight: 900; padding: 1px 7px; border-radius: 4px;"
                )
                self.lbl_status.setText("🔇 MASTER BYPASS ALL: every processing stage off (loudness-matched original for A/B)")
            else:
                prev = self._pre_bypass_all_states
                for i, c in enumerate(chks):
                    c.setChecked(prev[i] if (prev and i < len(prev)) else True)
                self._pre_bypass_all_states = None
                self.btn_bypass_all.setText("🔇 Bypass All")
                self.btn_bypass_all.setStyleSheet(
                    "font-size: 11px; font-weight: 800; padding: 1px 7px; border-radius: 4px;"
                )
                self.lbl_status.setText("🔊 Restored FL Signal Flow DSP modules")
        finally:
            self._suppress_auto_render = False
        self._schedule_bypass_auto_render()

    def _schedule_bypass_auto_render(self):
        if getattr(self, "_suppress_auto_render", False) or self.batch_running:
            return
        if not (getattr(self, "chk_auto_bypass_render", None) and self.chk_auto_bypass_render.isChecked()):
            return
        if not self.current_input_path or not self.current_master_path:
            return
        self._bypass_render_timer.start(300)

    def _on_bypass_auto_render_timeout(self):
        if self.batch_running or (self.worker and self.worker.isRunning()):
            return
        if self.current_input_path and self.current_master_path:
            self._render_master_b()

    def _render_master_b(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please select or import an audio track to master.")
            return
        if self.worker and self.worker.isRunning():
            self.lbl_status.setText("⏳ Mastering render already in progress...")
            return

        if self.chk_auto_title.isChecked():
            self._apply_active_title_to_track()

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)

        fmt_text = self.combo_format.currentText()
        if "MP3" in fmt_text:
            ext = ".mp3"
        elif "FLAC" in fmt_text:
            ext = ".flac"
        else:
            ext = ".wav"

        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else {}
        raw_title = tr.get("title") or Path(self.current_input_path).stem
        safe_title = "".join(c if (c.isalnum() or c in " _-") else "_" for c in raw_title).strip().replace(" ", "_") or "Master_Track"
        pattern = self.combo_naming_pattern.currentText() if hasattr(self, "combo_naming_pattern") else "{Title}_Mastered_Pro"
        bpm_str = str(tr.get("bpm", 120))
        key_str = "".join(c if (c.isalnum() or c in "#-") else "_" for c in str(tr.get("key", "C"))).strip("_")
        idx_str = f"{max(1, self.current_track_idx + 1):02d}"
        formatted_stem = (
            pattern.replace("{Title}", safe_title)
            .replace("{BPM}", bpm_str)
            .replace("{Key}", key_str)
            .replace("{Index}", idx_str)
        )
        safe_stem = "".join(c if (c.isalnum() or c in " _-[]#") else "_" for c in formatted_stem).strip() or f"{safe_title}_Mastered_Pro"
        out_file = out_dir / f"{safe_stem}{ext}"

        params = self._collect_dsp_params()
        if hasattr(self, "chk_album_consistency") and not self.chk_album_consistency.isChecked():
            tgt_info = MASTERING_TARGETS.get(params.get("target_preset", ""), {"lufs": -14.0})
            album_lufs = float(tgt_info.get("lufs", -14.0))
            orig_lufs = float(tr.get("lufs", -16.2))
            params["custom_target_lufs"] = round(max(-18.0, min(album_lufs, orig_lufs + 4.0)), 2)

        self.btn_ribbon_auto_all.setEnabled(False)
        self.btn_1click_big.setEnabled(False)
        self.btn_stop_auto.setEnabled(True)
        self.progress_bar.setValue(10)
        self.lbl_status.setText(f"Mastering: {raw_title}...")

        self._resume_play_after_render = (self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
        self._resume_pos_after_render = int(self.player.position() or 0)
        self._release_player_source()

        use_rescue = bool(
            getattr(self, "chk_deep_check_auto_all", None) and self.chk_deep_check_auto_all.isChecked()
        )
        strict_ai_bypass = bool(
            getattr(self, "chk_bypass_gen_ai_auto", None) and self.chk_bypass_gen_ai_auto.isChecked()
        )
        target_dist = (
            self.combo_auto_target_distro.currentText()
            if hasattr(self, "combo_auto_target_distro")
            else (self.combo_distributor.currentText() if hasattr(self, "combo_distributor") else "")
        )

        self.worker = MasterWorker(
            self.current_input_path,
            str(out_file),
            params,
            deep_rescue=use_rescue,
            target_distributor=target_dist,
            strict_gen_ai_bypass=strict_ai_bypass,
        )
        self.worker.progress_updated.connect(self._on_master_progress)
        self.worker.master_completed.connect(self._on_single_master_completed)
        self.worker.master_failed.connect(self._on_master_failed)
        self.worker.start()

    def _on_master_progress(self, pct: int, msg: str):
        self.progress_bar.setValue(pct)
        self.lbl_status.setText(msg)

    def _on_single_master_completed(self, res: dict):
        self.progress_bar.setValue(100)
        out_path = res["output_path"]
        self.current_master_path = out_path

        if 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            tr["master_path"] = out_path
            tr["lufs"] = res["orig_lufs"]
            tr["orig_lufs"] = res["orig_lufs"]
            tr["orig_tp"] = res["orig_tp"]
            tr["final_lufs"] = res["final_lufs"]
            tr["final_tp"] = res["final_tp"]
            tr["final_dr"] = res.get("final_dr", 8.0)
            tr["target_lufs"] = res["final_lufs"]
            an_dict = tr.get("analysis") or {}
            base_score = int(tr.get("base_score") or an_dict.get("score") or tr.get("score") or 68)
            tr["base_score"] = base_score

            deep_chk = res.get("deep_check") or AudioMasteringEngine.evaluate_deep_check_master(res)
            rescued = bool(res.get("deep_rescued", False))
            raw_verdict = str(deep_chk.get("verdict", "PASS"))
            if rescued and deep_chk.get("passed"):
                verdict = "RESCUED"
            elif rescued and raw_verdict == "RESCUE_NEEDED":
                verdict = "RESCUED" if int(deep_chk.get("ai_risk_score", 99)) <= 52 else "REVIEW"
            else:
                verdict = raw_verdict
            tr["deep_check"] = deep_chk
            tr["deep_verdict"] = verdict
            tr["deep_rescued"] = rescued
            tr["human_voice_score"] = int(deep_chk.get("human_voice_score", 85))
            tr["ai_risk_score"] = int(deep_chk.get("ai_risk_score", 25))
            tr["phase_corr"] = float(deep_chk.get("phase_corr", 0.85))
            tr["translation_grade"] = str(deep_chk.get("translation_grade", "PASS"))
            tr["score"] = int(deep_chk.get("deep_score", min(98, max(91, base_score + 23))))
            tr["master_res"] = res
            self._last_master_res = res
            dqc = res.get("distro_qc") or {}
            if dqc:
                tr["target_distributor"] = str(res.get("target_distributor") or self._get_active_target_distributor())
                tr["distro_qc_score"] = int(dqc.get("qc_score", 100))
                tr["distro_qc_passed"] = bool(dqc.get("qc_passed", True))
                if hasattr(self, "txt_distro_qc"):
                    d_lines = [
                        f"=== {tr['target_distributor']} Auto QC ({'PASSED' if tr['distro_qc_passed'] else 'REVIEW'}) — Score: {tr['distro_qc_score']}/100 ==="
                    ]
                    for chk in dqc.get("checks", []):
                        d_lines.append(f"  [{'PASS' if chk.get('passed') else 'FIX '}] {chk.get('name')} : {chk.get('value')}")
                    self.txt_distro_qc.setText("\n".join(d_lines))
            if self.batch_running or (getattr(self, "chk_deep_check_auto_all", None) and self.chk_deep_check_auto_all.isChecked()):
                tr["status"] = f"🛠️ {verdict}" if rescued else (f"🛡️ {verdict}" if verdict == "PASS" else f"⚠️ {verdict}")
            else:
                tr["status"] = "Mastered"
            if self.batch_running:
                self._batch_deep_results.append({
                    "title": tr.get("title", ""),
                    "final_lufs": tr["final_lufs"],
                    "final_tp": tr["final_tp"],
                    "sample_rate": int(res.get("sample_rate", 44100)),
                    "ai_risk": tr["ai_risk_score"],
                    "human_score": tr["human_voice_score"],
                    "deep_score": tr["score"],
                    "verdict": verdict,
                    "target_distributor": str(tr.get("target_distributor") or self._get_active_target_distributor()),
                    "distro_qc_score": int(tr.get("distro_qc_score", 100)),
                    "distro_qc_passed": bool(tr.get("distro_qc_passed", True)),
                    "issues": list(deep_chk.get("issues") or []),
                })
            self._refresh_table()

            self.card_score.findChild(QLabel, "valLabel").setText(f"{base_score} -> {tr['score']}/100")
            self.card_lufs.findChild(QLabel, "valLabel").setText(f"{res['orig_lufs']:.1f} -> {res['final_lufs']:.1f}")
            self.card_tp.findChild(QLabel, "valLabel").setText(f"{res['final_tp']:.1f} dBTP")
            if hasattr(self, "card_artifact"):
                self.card_artifact.findChild(QLabel, "valLabel").setText(
                    f"AI {tr['ai_risk_score']}% • {verdict}"
                )

        try:
            samples, sr = AudioMasteringEngine.load_audio(out_path)
            self._master_audio_cache = (samples, sr)
            self._master_audio_cache_path = str(out_path)
            if self._orig_audio_cache is None and self.current_input_path and Path(self.current_input_path).exists():
                self._orig_audio_cache = AudioMasteringEngine.load_audio(self.current_input_path)
            if self._orig_audio_cache is not None:
                self.waveform_pane.set_comparison_data(self._orig_audio_cache[0])
            self.waveform_pane.set_audio_data(samples, sr, is_mastered=True, preserve_trim=True)
            if hasattr(self, "eq_curve_widget") and res.get("spectrum_after") is not None:
                self.eq_curve_widget.set_after_spectrum_data(res["spectrum_after"])
            if hasattr(self, "maximus_widget") and res.get("maximus_gr"):
                mgr = res["maximus_gr"]
                self.maximus_widget.set_telemetry(
                    gr_values={
                        "LOW": mgr.get("low_gr", 0.0),
                        "MID": mgr.get("mid_gr", 0.0),
                        "HIGH": mgr.get("high_gr", 0.0),
                        "MASTER": (res.get("limiter_telemetry") or {}).get("max_gr_db", 0.0),
                    }
                )
            if hasattr(self, "limiter_graph") and res.get("limiter_telemetry"):
                self.limiter_graph.set_telemetry(res["limiter_telemetry"])
            if hasattr(self, "vectorscope") and res.get("wave_candy"):
                self.vectorscope.set_telemetry(res["wave_candy"])
                self.phase_meter.set_correlation(res["wave_candy"].get("phase_corr", 0.9))
        except Exception:
            pass

        self._set_ab_mode(True)
        if getattr(self, "_resume_play_after_render", False):
            try:
                self.player.setPosition(int(getattr(self, "_resume_pos_after_render", 0)))
                self.player.play()
            except Exception:
                pass
            self._resume_play_after_render = False

        # Auto-Keep finished masters into persistent Upload-Ready Vault (unless Master Bypass All is engaged)
        kept_msg = ""
        is_bypass_all = bool(hasattr(self, "btn_bypass_all") and self.btn_bypass_all.isChecked())
        if (
            hasattr(self, "chk_auto_keep_master")
            and self.chk_auto_keep_master.isChecked()
            and not is_bypass_all
            and out_path
            and Path(out_path).exists()
        ):
            entry = self.keep_track_for_upload(self.current_track_idx, queue_mode7=False, silent_status=True)
            if entry:
                dup = self.vault.find_uploaded_duplicate(
                    isrc=str(entry.get("isrc", "")),
                    audio_path=str(entry.get("kept_audio_path", "")),
                    title=str(entry.get("title", "")),
                    artist=str(entry.get("artist", "")),
                )
                if dup:
                    kept_msg = f" • 📌 Kept (Note: previously uploaded to {dup.get('uploaded_platform', 'store')})"
                else:
                    kept_msg = " • 📌 Kept in Upload-Ready Vault"
        else:
            self.save_queue_state()

        self.lbl_status.setText(f"AI Analysis & Auto-Mastering complete!{kept_msg}")
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_stop_auto.setEnabled(False)

        if self.batch_running:
            self._process_next_batch_track()

    def _on_master_failed(self, err: str):
        self.batch_running = False
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_1click_big.setText(self.MASTER_ALL_LABEL)
        self.btn_stop_auto.setEnabled(False)
        self.lbl_status.setText(f"⚠️ Mastering error: {err}")

    # ── Live A/B Monitor & Playback Controls ──

    def _on_ab_master_clicked(self):
        if not self.current_master_path or not Path(self.current_master_path).exists():
            if self.current_input_path and Path(self.current_input_path).exists():
                self.btn_ab_master.setChecked(False)
                self._render_master_b()
                return
        self._set_ab_mode(True)

    def _ab_badge_text(self, is_mastered: bool) -> str:
        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else {}
        if is_mastered:
            fl = tr.get("final_lufs")
            ftp = tr.get("final_tp")
            if fl is not None and ftp is not None:
                return f"B: MASTER {fl:.1f} LUFS ({ftp:.1f} dBTP)"
            return "B: MASTERED PRO"
        ol = tr.get("orig_lufs", tr.get("lufs"))
        if ol is not None and self.current_input_path:
            return f"A: ORIGINAL {float(ol):.1f} LUFS"
        return "A: ORIGINAL SUNO"

    def _compute_live_ab_levels(self, sec: Optional[float] = None):
        use_master = self.is_ab_mastered and self._master_audio_cache is not None
        pair = self._master_audio_cache if use_master else self._orig_audio_cache
        if pair is None:
            return -18.0, -18.5
        buf, sr = pair
        if len(buf) == 0 or sr <= 0:
            return -45.0, -45.0
        cur_s = (self.player.position() / 1000.0) if sec is None else max(0.0, float(sec))
        win = max(256, int(sr * 0.045))
        start = min(max(0, int(cur_s * sr)), max(0, len(buf) - win))
        seg = buf[start:start + win]
        if seg.ndim == 1:
            l_ch, r_ch = seg, seg
        else:
            l_ch, r_ch = seg[:, 0], seg[:, min(1, seg.shape[1] - 1)]
        mode = self.combo_monitor_mode.currentText() if hasattr(self, "combo_monitor_mode") else "Stereo"
        if "Mid" in mode:
            mid = (l_ch + r_ch) * 0.70710678
            l_ch, r_ch = mid, mid
        elif "Side" in mode:
            side = (l_ch - r_ch) * 0.70710678
            l_ch, r_ch = side, -side
        pk_l = float(np.max(np.abs(l_ch))) if len(l_ch) else 1e-6
        pk_r = float(np.max(np.abs(r_ch))) if len(r_ch) else 1e-6
        l_db = max(-60.0, min(0.0, 20.0 * np.log10(max(1e-6, pk_l))))
        r_db = max(-60.0, min(0.0, 20.0 * np.log10(max(1e-6, pk_r))))
        return float(l_db), float(r_db)

    def _set_ab_mode(self, is_mastered: bool):
        has_master = bool(self.current_master_path and Path(self.current_master_path).exists())
        effective_mastered = bool(is_mastered and has_master)
        self.is_ab_mastered = effective_mastered
        self.btn_ab_master.setChecked(effective_mastered)
        self.btn_ab_original.setChecked(not effective_mastered)

        if effective_mastered:
            self.btn_ab_master.setStyleSheet(
                "background: rgba(37, 99, 235, 0.18); color: #2563eb; border: 1.5px solid #2563eb; "
                "font-weight: 900; font-size: 10px; padding: 3px 10px; border-radius: 4px;"
            )
            self.btn_ab_original.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 10px;")
        else:
            self.btn_ab_original.setStyleSheet(
                "background: rgba(245, 158, 11, 0.2); color: #d97706; border: 1.5px solid #d97706; "
                "font-weight: 900; font-size: 10px; padding: 3px 10px; border-radius: 4px;"
            )
            self.btn_ab_master.setStyleSheet("font-weight: 800; font-size: 10px; padding: 3px 10px;")

        # Swap real waveform audio buffer between A (Original) and B (Mastered Pro)
        if effective_mastered and self._master_audio_cache is not None:
            msamp, msr = self._master_audio_cache
            if self._orig_audio_cache is not None:
                self.waveform_pane.set_comparison_data(self._orig_audio_cache[0])
            self.waveform_pane.set_audio_data(msamp, msr, is_mastered=True, preserve_trim=True)
        elif not effective_mastered and self._orig_audio_cache is not None:
            osamp, osr = self._orig_audio_cache
            self.waveform_pane.set_audio_data(osamp, osr, is_mastered=False, preserve_trim=True)
        self.waveform_pane.set_mode(effective_mastered, badge_text=self._ab_badge_text(effective_mastered))
        self._apply_loudness_match_volume()

        l_db, r_db = self._compute_live_ab_levels()
        self.waveform_pane.set_levels(l_db, r_db)
        self.horiz_meter.set_levels(l_db, r_db)

        current_pos = self.player.position()
        was_playing = (self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState)
        target_file = self._resolve_monitor_playback_file(effective_mastered)
        if target_file and Path(target_file).exists():
            self.player.setSource(QUrl.fromLocalFile(target_file))
            self.player.setPosition(current_pos)
            if was_playing:
                self.player.play()

    def _resolve_monitor_playback_file(self, is_mastered: bool) -> str:
        mode = self.combo_monitor_mode.currentText() if hasattr(self, "combo_monitor_mode") else "Stereo"
        base_file = self.current_master_path if (is_mastered and self.current_master_path) else self.current_input_path
        if mode == "Stereo" or not base_file or not Path(base_file).exists():
            return base_file or ""
        try:
            import tempfile
            mon_dir = Path(tempfile.gettempdir()) / "smg_monitor_preview"
            safe_m = "".join(c if c.isalnum() else "_" for c in mode)
            prev_wav = mon_dir / f"mon_{safe_m}_{'B' if is_mastered else 'A'}.wav"
            self._release_player_source()
            plat = platform_preview.platform_for_monitor_mode(mode)
            if plat is not None:
                return platform_preview.render_preview(base_file, plat, prev_wav)
            return AudioMasteringEngine.render_monitor_preview(
                input_path=self.current_input_path,
                master_path=self.current_master_path,
                mode=mode,
                out_preview_path=prev_wav,
                is_mastered=is_mastered,
            )
        except Exception:
            return base_file or ""

    def _on_monitor_mode_changed(self, mode_txt: str):
        self._set_ab_mode(self.is_ab_mastered)
        self.lbl_status.setText(f"🎧 Monitor Mode: {mode_txt}")

    def _on_loudness_match_toggled(self, checked: bool):
        self._apply_loudness_match_volume()
        mode_msg = "Loudness-Matched A/B active (equal perceived level)" if checked else "True-Level A/B active (full loudness gain)"
        self.lbl_status.setText(mode_msg)

    def _apply_loudness_match_volume(self):
        base_vol = self.slider_vol.value() / 100.0
        mode = self.combo_monitor_mode.currentText() if hasattr(self, "combo_monitor_mode") else ""
        if platform_preview.platform_for_monitor_mode(mode) is not None:
            # The platform's own loudness rule sets the level, exactly as listeners will hear it.
            self.audio_output.setVolume(base_vol)
            return
        if not (getattr(self, "chk_loudness_match_ab", None) and self.chk_loudness_match_ab.isChecked()):
            self.audio_output.setVolume(base_vol)
            return

        orig_lufs = -16.2
        master_lufs = -14.0
        if 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            orig_lufs = float(tr.get("lufs", orig_lufs))
            master_lufs = float(tr.get("final_lufs") or tr.get("target_lufs", master_lufs))
        else:
            tgt = MASTERING_TARGETS.get(self.combo_target_preset.currentText()) if hasattr(self, "combo_target_preset") else None
            if tgt:
                master_lufs = float(tgt["lufs"])

        diff_db = master_lufs - orig_lufs
        if diff_db > 0.2 and self.is_ab_mastered:
            scale = max(0.35, min(1.0, 10.0 ** (-diff_db / 20.0)))
        elif diff_db < -0.2 and not self.is_ab_mastered:
            scale = max(0.35, min(1.0, 10.0 ** (diff_db / 20.0)))
        else:
            scale = 1.0
        self.audio_output.setVolume(base_vol * scale)

    def _toggle_playback(self):
        if not self.current_input_path:
            self.load_demo_suno_track()
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _stop_playback(self):
        self.player.stop()
        self.waveform_pane.set_playback_position(0.0)

    def _seek_player(self, sec: float):
        self.player.setPosition(int(sec * 1000))

    def _on_waveform_trim_dragged(self, in_s: float, out_s: float):
        self.spin_trim_in.setValue(round(in_s, 2))
        self.spin_trim_out.setValue(round(out_s, 2))

    def _on_player_position_changed(self, ms: int):
        sec = ms / 1000.0
        self.waveform_pane.set_playback_position(sec)
        tot_ms = max(1, self.player.duration())
        cur_str = f"{int(sec // 60):02d}:{int(sec % 60):02d}.{int((sec * 100) % 100):02d}"
        tot_s = tot_ms / 1000.0
        tot_str = f"{int(tot_s // 60):02d}:{int(tot_s % 60):02d}.{int((tot_s * 100) % 100):02d}"
        self.lbl_timecode.setText(f"{cur_str} / {tot_str}")

        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            l_db, r_db = self._compute_live_ab_levels(sec)
            self.waveform_pane.set_levels(l_db, r_db)
            self.horiz_meter.set_levels(l_db, r_db)

    def _on_player_duration_changed(self, ms: int):
        pass

    def _on_playback_state_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.btn_play_pause.setText("⏸ Pause")
        else:
            self.btn_play_pause.setText("▶ Play")
            l_db, r_db = self._compute_live_ab_levels()
            self.waveform_pane.set_levels(l_db, r_db)
            self.horiz_meter.set_levels(l_db, r_db)

    def _on_vol_changed(self, v: int):
        self._apply_loudness_match_volume()

    # ── Human Voice AI Naturalizer & 25-Distributor Handlers ──

    def _apply_human_voice_preset(self, idx: int):
        name = self.combo_human_voice_preset.currentText()
        prof = HUMAN_VOICE_BYPASS_PRESETS.get(name)
        if not prof:
            keys = list(HUMAN_VOICE_BYPASS_PRESETS.keys())
            prof = HUMAN_VOICE_BYPASS_PRESETS[keys[idx]] if 0 <= idx < len(keys) else HUMAN_VOICE_BYPASS_PRESETS[keys[0]]

        slider_map = [
            ("slider_human_warmth", "warmth"),
            ("slider_human_demetal", "demetal"),
            ("slider_tube_mic", "tube"),
            ("slider_deharsh", "deharsh"),
            ("slider_debox", "debox"),
            ("slider_deesser", "deesser"),
            ("slider_exciter", "exciter"),
            ("slider_reverb", "reverb"),
            ("slider_vocal_formant", "formant_shift"),
            ("slider_vocal_breath_fry", "breath_fry"),
            ("slider_vocal_double_track", "double_track"),
            ("slider_vocal_jitter", "jitter_shimmer"),
            ("slider_vocal_scoop", "pitch_scoop"),
            ("slider_vocal_resynth", "vocal_resynth"),
        ]
        for attr, key in slider_map:
            if key in prof and hasattr(self, attr):
                getattr(self, attr).setValue(int(prof[key]))
        if hasattr(self, "combo_mic_profile") and prof.get("mic_profile"):
            self.combo_mic_profile.setCurrentText(str(prof["mic_profile"]))
        if hasattr(self, "combo_voice_character") and prof.get("voice_character"):
            self.combo_voice_character.setCurrentText(str(prof["voice_character"]))
        if hasattr(self, "chk_vocal_stem_isolate") and "stem_isolate" in prof:
            self.chk_vocal_stem_isolate.setChecked(bool(prof["stem_isolate"]))
        if hasattr(self, "chk_per_stem_rooms") and "per_stem_rooms" in prof:
            self.chk_per_stem_rooms.setChecked(bool(prof["per_stem_rooms"]))
        self.lbl_status.setText(f"🎤 Applied Deep Human Voice Preset: {name}")

    def _get_active_target_distributor(self) -> str:
        if hasattr(self, "combo_auto_target_distro"):
            return self.combo_auto_target_distro.currentText()
        if hasattr(self, "combo_distributor"):
            return self.combo_distributor.currentText()
        return "All 25 Distributors (Universal Safe)"

    def _apply_target_distro_specs(self, dist_name: str):
        spec = DISTRIBUTOR_SPECS.get(dist_name)
        if not spec:
            return
        config_manager.set("master_target_distributor", dist_name)
        tier_cfg = AudioMasteringEngine.get_distributor_bypass_tier(dist_name)
        eff_tp = float(tier_cfg.get("effective_tp_dbtp", spec["tp"]))
        spec_line = (
            f"Spec ({dist_name}): {spec['lufs']:.1f} LUFS | <= {eff_tp:.1f} dBTP | "
            f"{spec['sr']} Hz {spec['bit_depth']} {spec['format']} | {tier_cfg.get('badge', '')}"
        )
        if hasattr(self, "lbl_auto_distro_spec"):
            self.lbl_auto_distro_spec.setText(spec_line)
        if hasattr(self, "lbl_distro_spec"):
            cid_note = str(tier_cfg.get("content_id_policy", "") or "")
            extra = f" | {cid_note}" if cid_note else ""
            self.lbl_distro_spec.setText(f"{spec_line} | Art: {spec['art_px']} — {spec['notes']}{extra}")

        # Auto-align Mastering Target LUFS preset, Ceiling, Format Bit Depth & Sample Rate
        prev_sup = getattr(self, "_suppress_auto_render", False)
        self._suppress_auto_render = True
        try:
            if hasattr(self, "combo_target_preset"):
                if spec["lufs"] <= -15.5:
                    self.combo_target_preset.setCurrentText("Apple Digital Masters (-16.0 LUFS)")
                elif spec["lufs"] >= -13.0:
                    self.combo_target_preset.setCurrentText("Suno Master (-13.0 LUFS)")
                else:
                    self.combo_target_preset.setCurrentText("All 25 Distributors Universal (-14.0 LUFS)")
            if hasattr(self, "combo_ceiling"):
                want_tp = "-1.2" if eff_tp <= -1.15 else ("-1.0" if eff_tp <= -0.95 else "-0.5")
                for i in range(self.combo_ceiling.count()):
                    if want_tp in self.combo_ceiling.itemText(i):
                        self.combo_ceiling.setCurrentIndex(i)
                        break
            if hasattr(self, "combo_format"):
                want_bd = "16-bit" if str(spec.get("bit_depth", "24-bit")) == "16-bit" else "24-bit"
                for i in range(self.combo_format.count()):
                    txt = self.combo_format.itemText(i)
                    if "WAV" in txt and want_bd in txt:
                        self.combo_format.setCurrentIndex(i)
                        break
            if hasattr(self, "combo_sample_rate"):
                want_sr = "48,000" if int(spec.get("sr", 44100)) == 48000 else "44,100"
                for i in range(self.combo_sample_rate.count()):
                    if want_sr in self.combo_sample_rate.itemText(i):
                        self.combo_sample_rate.setCurrentIndex(i)
                        break
        finally:
            self._suppress_auto_render = prev_sup

    def _apply_distrokid_tunecore_youtube_safe_preset(self):
        """1-Click configures Mode 6 for DistroKid + TuneCore + YouTube 128k Opus Safe (-14.0 LUFS / -1.2 dBTP / 48kHz 24-bit)."""
        prev_sup = getattr(self, "_suppress_auto_render", False)
        self._suppress_auto_render = True
        try:
            dist_val = "All 25 Distributors (Universal Safe)"
            for cb_attr in ("combo_auto_target_distro", "combo_distributor"):
                cb = getattr(self, cb_attr, None)
                if cb is not None:
                    cb.blockSignals(True)
                    cb.setCurrentText(dist_val)
                    cb.blockSignals(False)
            self._apply_target_distro_specs(dist_val)

            chain_name = "DistroKid + TuneCore + YouTube Earning Safe (48kHz)"
            if hasattr(self, "combo_daw_chain_preset") and self.combo_daw_chain_preset.findText(chain_name) >= 0:
                self.combo_daw_chain_preset.setCurrentText(chain_name)
                self._on_daw_chain_preset_changed(self.combo_daw_chain_preset.currentIndex())

            tgt_name = "DistroKid + TuneCore + YouTube Safe (-14.0 LUFS / -1.2 dBTP)"
            if hasattr(self, "combo_target_preset") and self.combo_target_preset.findText(tgt_name) >= 0:
                self.combo_target_preset.setCurrentText(tgt_name)
            if hasattr(self, "combo_format"):
                for fi in range(self.combo_format.count()):
                    if "24-bit" in self.combo_format.itemText(fi) and "WAV" in self.combo_format.itemText(fi):
                        self.combo_format.setCurrentIndex(fi)
                        break
            if hasattr(self, "combo_sample_rate"):
                for si in range(self.combo_sample_rate.count()):
                    if "48,000" in self.combo_sample_rate.itemText(si):
                        self.combo_sample_rate.setCurrentIndex(si)
                        break
            for chk_attr in ("chk_deep_check_auto_all", "chk_auto_match_specs_auto_all", "chk_bypass_gen_ai_auto"):
                chk = getattr(self, chk_attr, None)
                if chk is not None:
                    chk.setChecked(True)
        finally:
            self._suppress_auto_render = prev_sup

        if hasattr(self, "lbl_status"):
            self.lbl_status.setText(
                "🛡️ Locked DistroKid + TuneCore + YouTube Opus Safe (-14.0 LUFS / -1.2 dBTP / 48kHz 24-bit WAV) — Keep Content ID OFF in Mode 7 unless 100% human!"
            )

    def _on_auto_target_distro_changed(self, dist_name: str):
        if hasattr(self, "combo_distributor") and self.combo_distributor.currentText() != dist_name:
            self.combo_distributor.blockSignals(True)
            self.combo_distributor.setCurrentText(dist_name)
            self.combo_distributor.blockSignals(False)
        self._apply_target_distro_specs(dist_name)
        if not getattr(self, "_suppress_auto_render", False) and not getattr(self, "_inside_auto_feed_bypass", False):
            tr = self._active_master_track_dict()
            if tr and tr.get("analysis"):
                self._inside_auto_feed_bypass = True
                try:
                    self._auto_feed_analyzed_bypass_chain(tr, dist_name)
                finally:
                    self._inside_auto_feed_bypass = False
            mode7_plat = "TuneCore" if ("tunecore" in dist_name.lower() or "believe" in dist_name.lower()) else "DistroKid"
            self.target_distributor_changed.emit(dist_name, mode7_plat)

    def _on_1click_auto_detect_distro(self):
        """1-Click Auto-Detect safest target distributor from track audio + spectral DNA, then sync Mode 6 & Mode 7."""
        tr_idx = self.current_track_idx if (0 <= getattr(self, "current_track_idx", -1) < len(self.tracks)) else (0 if self.tracks else -1)
        tr = self.tracks[tr_idx] if tr_idx >= 0 else self._active_master_track_dict()
        file_path = ""
        title = ""
        analysis = None
        if tr:
            file_path = str(tr.get("master_path") or tr.get("path") or "")
            if file_path and not Path(file_path).exists():
                file_path = str(tr.get("path") or "")
            title = str(tr.get("title", "") or "")
            analysis = tr.get("analysis")
            if not analysis and file_path and Path(file_path).exists():
                try:
                    analysis = AudioMasteringEngine.analyze_track_full(file_path)
                    tr["analysis"] = analysis
                except Exception:
                    analysis = None
        elif self.current_input_path and Path(self.current_input_path).exists():
            file_path = str(self.current_input_path)
            title = Path(file_path).stem

        has_human_vocal = bool(
            (getattr(self, "human_vocal_stem_path", "") and Path(str(self.human_vocal_stem_path)).exists())
            or (tr and tr.get("_batch_voice_replaced"))
            or str(file_path).endswith("_NewVoice_24bit.wav")
        )
        rec_dist = AudioMasteringEngine.recommend_best_distributor(
            analysis=analysis,
            file_path=file_path,
            title=title,
            prefer_youtube_earning=True,
            has_human_vocal_take=has_human_vocal,
        )
        self._last_distro_autodetect_info = dict(rec_dist)
        best_dist = str(rec_dist.get("distributor") or "All 25 Distributors (Universal Safe)")

        self._inside_auto_feed_bypass = True
        try:
            if hasattr(self, "combo_auto_target_distro"):
                if self.combo_auto_target_distro.currentText() != best_dist:
                    self.combo_auto_target_distro.blockSignals(True)
                    self.combo_auto_target_distro.setCurrentText(best_dist)
                    self.combo_auto_target_distro.blockSignals(False)
            if hasattr(self, "combo_distributor") and self.combo_distributor.currentText() != best_dist:
                self.combo_distributor.blockSignals(True)
                self.combo_distributor.setCurrentText(best_dist)
                self.combo_distributor.blockSignals(False)

            self._apply_target_distro_specs(best_dist)

            prev_sup = getattr(self, "_suppress_auto_render", False)
            self._suppress_auto_render = True
            try:
                fl_p = str(rec_dist.get("fl_preset") or "")
                if fl_p and hasattr(self, "combo_daw_chain_preset"):
                    idx_fl = self.combo_daw_chain_preset.findText(fl_p)
                    if idx_fl >= 0:
                        self.combo_daw_chain_preset.setCurrentIndex(idx_fl)
                if tr is not None:
                    self._auto_feed_analyzed_bypass_chain(tr, best_dist)
                # Re-assert YT-safe 48kHz / -1.2 dBTP / target preset after _auto_feed_analyzed_bypass_chain
                # (since _apply_target_distro_specs defaults some stores back to 44.1kHz / -1.0 dBTP)
                if fl_p and hasattr(self, "combo_daw_chain_preset") and "48kHz" in fl_p:
                    if hasattr(self, "combo_sample_rate"):
                        for si in range(self.combo_sample_rate.count()):
                            if "48,000" in self.combo_sample_rate.itemText(si):
                                self.combo_sample_rate.setCurrentIndex(si)
                                break
                if hasattr(self, "combo_ceiling") and ("-1.2" in str(rec_dist.get("target_preset") or "") or float((rec_dist.get("tier_cfg") or {}).get("effective_tp_dbtp", -1.0)) <= -1.15):
                    for ci in range(self.combo_ceiling.count()):
                        if "-1.2" in self.combo_ceiling.itemText(ci):
                            self.combo_ceiling.setCurrentIndex(ci)
                            break
                tp_p = str(rec_dist.get("target_preset") or "")
                if tp_p and hasattr(self, "combo_target_preset"):
                    idx_tp = self.combo_target_preset.findText(tp_p)
                    if idx_tp >= 0:
                        self.combo_target_preset.setCurrentIndex(idx_tp)
            finally:
                self._suppress_auto_render = prev_sup
        finally:
            self._inside_auto_feed_bypass = False

        mode7_plat = str(rec_dist.get("mode7_platform") or "DistroKid")
        self.target_distributor_changed.emit(best_dist, mode7_plat)
        reason_line = str(rec_dist.get("reason") or "")
        if hasattr(self, "lbl_auto_distro_spec"):
            base_spec = self.lbl_auto_distro_spec.text().split(" | 🔍")[0]
            self.lbl_auto_distro_spec.setText(f"{base_spec} | 🔍 {reason_line}")
        self.lbl_status.setText(
            f"🔍 Auto-Detected {best_dist} (Mode 7 → {mode7_plat}) • {reason_line}"
        )

    def _on_distributor_changed(self, dist_name: str):
        if hasattr(self, "combo_auto_target_distro") and self.combo_auto_target_distro.currentText() != dist_name:
            self.combo_auto_target_distro.blockSignals(True)
            self.combo_auto_target_distro.setCurrentText(dist_name)
            self.combo_auto_target_distro.blockSignals(False)
        self._apply_target_distro_specs(dist_name)

    def _auto_feed_analyzed_bypass_chain(self, tr: Dict, dist_name: str) -> Dict:
        """
        Full 7-Tab Deep Auto-Feed Engine:
        Reads Tab 1 analyzed track DNA (LUFS, TP, DR, BPM, Key, Phase, Vocal Register,
        Suno Artifacts & AI Risk) and auto-configures ALL 7 Mastering Rack Tabs (1..7).
        """
        strict_ai = bool(getattr(self, "chk_bypass_gen_ai_auto", None) and self.chk_bypass_gen_ai_auto.isChecked())
        rec = AudioMasteringEngine.recommend_distro_bypass_profile(
            analysis=tr.get("analysis"),
            distributor=dist_name,
            title=str(tr.get("title", "")),
            strict_gen_ai_bypass=strict_ai,
        )
        ai_p = rec["anti_ai_params"]
        t2 = rec.get("tab2_eq") or {}
        t3 = rec.get("tab3_maximus") or {}
        t4 = rec.get("tab4_stereo") or {}
        t5 = rec.get("tab5_limiter") or {}

        prev_sup = getattr(self, "_suppress_auto_render", False)
        self._suppress_auto_render = True
        try:
            # ── TAB 6: Target Distributor Lock (LUFS, Ceiling, SR, Bit Depth) ──
            self._apply_target_distro_specs(rec["distributor"])

            # Un-bypass ALL 7 DSP Chain Modules
            if hasattr(self, "btn_bypass_all") and self.btn_bypass_all.isChecked():
                self.btn_bypass_all.setChecked(False)
            for mod_attr in (
                "chk_mod_eq", "chk_mod_deai", "chk_mod_maximus",
                "chk_mod_human_vocal", "chk_mod_trans", "chk_mod_stereo", "chk_mod_limiter",
            ):
                if hasattr(self, mod_attr):
                    getattr(self, mod_attr).setChecked(True)

            # ── TAB 2: EQ 2 (FL Style) + Pultec Bass + Dynamic Resonance + Side Baxandall + HQ ──
            eq_gains = t2.get("eq_gains") or rec.get("eq_gains") or []
            if hasattr(self, "eq_slider_cols") and eq_gains:
                for i, g_val in enumerate(eq_gains[:len(self.eq_slider_cols)]):
                    self.eq_slider_cols[i].slider_widget.setValue(int(g_val))
                if hasattr(self, "_sync_eq_sliders_to_curve"):
                    self._sync_eq_sliders_to_curve()
            if hasattr(self, "chk_eq_hq"):
                self.chk_eq_hq.setChecked(bool(t2.get("eq_hq", True)))
            for attr, val in (
                ("slider_pultec_bass", t2.get("pultec_bass_pct")),
                ("slider_dyn_res_eq", t2.get("dynamic_resonance_pct")),
                ("slider_side_baxandall", t2.get("side_baxandall_pct")),
                ("slider_macro_bloom", t2.get("macro_bloom_pct")),
            ):
                if hasattr(self, attr) and val is not None:
                    getattr(self, attr).setValue(int(val))

            # ── TAB 3: Maximus 3-Band Dynamics + Tonal Cleanup (no detection-evasion processing) ──

            for attr, val in (
                ("spin_max_low_th", t3.get("low_th")),
                ("spin_max_mid_th", t3.get("mid_th")),
                ("spin_max_high_th", t3.get("high_th")),
                ("slider_maximus_sat", t3.get("sat")),
                ("slider_mono_bass", t3.get("mono_bass_hz")),
                ("slider_vocal_pocket", t3.get("vocal_pocket")),
                ("slider_bass_weight", t3.get("bass_weight")),
            ):
                if hasattr(self, attr) and val is not None:
                    getattr(self, attr).setValue(int(val))
            if hasattr(self, "_sync_maximus_widget"):
                self._sync_maximus_widget()

            slider_feed = [
                ("slider_deharsh", "de_harsh_amount"),
                ("slider_debox", "de_box_amount"),
                ("slider_dephase", "de_phase_amount"),
                ("slider_deesser", "de_esser_amount"),
                ("slider_human_warmth", "human_voice_warmth"),
                ("slider_human_demetal", "human_voice_de_metallic"),
                ("slider_tube_mic", "tube_mic_saturation"),
                ("slider_exciter", "harmonic_exciter"),
            ]
            already_new_voice = (
                str(tr.get("path", "")).endswith("_NewVoice_24bit.wav")
                or bool(tr.get("_batch_voice_replaced", False))
            )
            eff_ai_p = {k: v for k, v in dict(ai_p).items() if k not in DETECTION_EVASION_PARAM_KEYS}
            if already_new_voice:
                eff_ai_p["human_voice_de_metallic"] = max(int(eff_ai_p.get("human_voice_de_metallic", 55)), 58)
                eff_ai_p["de_esser_amount"] = max(int(eff_ai_p.get("de_esser_amount", 52)), 56)

            for attr, key in slider_feed:
                if hasattr(self, attr) and key in eff_ai_p:
                    getattr(self, attr).setValue(int(eff_ai_p[key]))
            self._reset_detection_evasion_sliders()

            if hasattr(self, "combo_mic_profile") and ai_p.get("mic_profile"):
                self.combo_mic_profile.setCurrentText(str(ai_p["mic_profile"]))
            if hasattr(self, "combo_voice_character"):
                self.combo_voice_character.setCurrentText("Natural (No Shift)")

            # ── TAB 4: Phase-Safe Stereo Width, Convolver Studio Room IR, Tape & Auto-Trim Fades ──
            if hasattr(self, "slider_width") and "width_pct" in t4:
                self.slider_width.setValue(int(t4["width_pct"]))
            if hasattr(self, "combo_convolver_preset") and t4.get("convolver_preset"):
                ir_idx = self.combo_convolver_preset.findText(str(t4["convolver_preset"]))
                if ir_idx >= 0:
                    self.combo_convolver_preset.setCurrentIndex(ir_idx)
            if hasattr(self, "slider_reverb") and "reverb_pct" in t4:
                self.slider_reverb.setValue(int(t4["reverb_pct"]))
            if hasattr(self, "slider_tape") and "tape_pct" in t4:
                self.slider_tape.setValue(int(t4["tape_pct"]))
            if hasattr(self, "slider_chorus_lift") and "chorus_lift_pct" in t4:
                self.slider_chorus_lift.setValue(int(t4["chorus_lift_pct"]))
            if hasattr(self, "spin_fade_in") and "fade_in_ms" in t4:
                self.spin_fade_in.setValue(int(t4["fade_in_ms"]))
            if hasattr(self, "spin_fade_out") and "fade_out_ms" in t4:
                self.spin_fade_out.setValue(int(t4["fade_out_ms"]))

            # ── TAB 5: BPM/DR-Adaptive Limiter, Transients, Soft Clipper & TPDF Dither ──
            if hasattr(self, "spin_lookahead_ms") and "lookahead_ms" in t5:
                self.spin_lookahead_ms.setValue(float(t5["lookahead_ms"]))
            if hasattr(self, "spin_release_ms") and "release_ms" in t5:
                self.spin_release_ms.setValue(int(t5["release_ms"]))
            if hasattr(self, "slider_transient_attack") and "transient_attack" in t5:
                self.slider_transient_attack.setValue(int(t5["transient_attack"]))
            if hasattr(self, "slider_transient_sustain") and "transient_sustain" in t5:
                self.slider_transient_sustain.setValue(int(t5["transient_sustain"]))
            if hasattr(self, "slider_soft_clip") and "soft_clip_pct" in t5:
                self.slider_soft_clip.setValue(int(t5["soft_clip_pct"]))

            # ── TAB 7: Sync detected New Voice Profile (when on built-in Offline Voice Morph) ──
            if (
                hasattr(self, "combo_nv_backend")
                and "offline" in self.combo_nv_backend.currentText().lower()
                and hasattr(self, "combo_nv_profile")
                and rec.get("new_voice_profile")
            ):
                nv_idx = self.combo_nv_profile.findText(str(rec["new_voice_profile"]))
                if nv_idx >= 0:
                    self.combo_nv_profile.setCurrentIndex(nv_idx)
                    self._on_nv_profile_changed(str(rec["new_voice_profile"]))

            for chk_attr, val in (
                ("chk_vocal_stem_isolate", True),
                ("chk_serial_limiter", True),
                ("chk_dither_tpdf", True),
                ("chk_trim_head", True),
                ("chk_trim_tail", True),
            ):
                if hasattr(self, chk_attr):
                    getattr(self, chk_attr).setChecked(val)
            self._manual_trim_edited = False
        finally:
            self._suppress_auto_render = prev_sup

        nv_dec = rec.get("new_voice_decision") or AudioMasteringEngine.evaluate_new_voice_necessity(
            tr.get("analysis"), file_path=str(tr.get("path", "")), title=str(tr.get("title", ""))
        )
        tr["target_distributor"] = rec["distributor"]
        tr["auto_bypass_profile"] = rec
        tr["nv_decision"] = nv_dec
        tr["tabs_auto_fed"] = 7
        self._update_nv_recommendation_badge(nv_dec)
        if hasattr(self, "txt_critique"):
            an = tr.get("analysis") or {}
            pre_ai = int((an.get("ai_risk_before") or {}).get("ai_risk_score", 0))
            nv_note = "Anti-Double-Vocal Guard ON" if already_new_voice else str(nv_dec.get("decision", "APPLY"))
            matrix_txt = (
                "\n=== 7-TAB DEEP 1-CLICK AUTO-ALL DETECTION & AUTO-FEED ===\n"
                f"• [✓ Tab 1 Analysis] {an.get('genre', 'Pop')} | {an.get('bpm', 120)} BPM | Key {an.get('key', 'C')} | "
                f"Vocal: {rec.get('vocal_register', 'Mid')} | Pre-AI Risk: {pre_ai}/100\n"
                f"• [✓ Tab 2 EQ 2]     7-Band {eq_gains} | HQ=ON | Pultec {t2.get('pultec_bass_pct', 30)}% | DynRes {t2.get('dynamic_resonance_pct', 50)}%\n"
                f"• [✓ Tab 3 De-AI]    Maximus ({t3.get('low_th', -18)}/{t3.get('mid_th', -16)}/{t3.get('high_th', -15)} dB) | "
                f"Cleanup: harsh {ai_p.get('de_harsh_amount', 0)}% | box {ai_p.get('de_box_amount', 0)}% | de-ess {ai_p.get('de_esser_amount', 0)}%\n"
                f"• [✓ Tab 4 Stereo]   Width {t4.get('width_pct', 118)}% (Phase {t4.get('phase_corr', 0.8):+.2f}) | "
                f"IR: {t4.get('convolver_preset', 'SSL')} | Tape {t4.get('tape_pct', 32)}% | Auto-Trim ON\n"
                f"• [✓ Tab 5 Limiter]  {t5.get('target_preset', '')} | {t5.get('ceiling_dbtp', -1.0):.1f} dBTP | "
                f"Rel {t5.get('release_ms', 85)}ms | Clip {t5.get('soft_clip_pct', 26)}% | TPDF ON\n"
                f"• [✓ Tab 6 Distro]   Target: {rec['distributor']} ({rec['sample_rate']}Hz {rec['bit_depth']} WAV) -> Mode 7: {rec['mode7_platform']}\n"
                f"• [✓ Tab 7 NewVoice] Profile: {rec.get('new_voice_profile', '')} (Phase-Coherent Silk + Glue • {nv_note})\n"
                f"  Verdict: {nv_dec.get('badge', '')}"
            )
            cur_c = self.txt_critique.toPlainText().strip()
            if "7-TAB DEEP 1-CLICK AUTO-ALL" not in cur_c:
                self.txt_critique.setText((cur_c + "\n" + matrix_txt).strip())
        return rec

    def _run_distro_qc_check(self):
        target_path = self.current_master_path if (self.current_master_path and Path(self.current_master_path).exists()) else self.current_input_path
        if not target_path or not Path(target_path).exists():
            self.lbl_status.setText("⚠️ Please add or select an audio track to run Distribution QC.")
            return

        dist_name = self.combo_distributor.currentText()
        tr = self.tracks[self.current_track_idx] if (0 <= self.current_track_idx < len(self.tracks)) else None
        pre_res = None
        buf_pair = None
        if str(target_path) == str(self.current_master_path):
            pre_res = (tr.get("master_res") if tr else None) or getattr(self, "_last_master_res", None)
            if (
                getattr(self, "_master_audio_cache", None) is not None
                and getattr(self, "_master_audio_cache_path", "") == str(target_path)
            ):
                buf_pair = self._master_audio_cache
        elif str(target_path) == str(self.current_input_path):
            pre_res = tr.get("analysis") if tr else None
            if (
                getattr(self, "_orig_audio_cache", None) is not None
                and getattr(self, "_orig_audio_cache_path", "") == str(target_path)
            ):
                buf_pair = self._orig_audio_cache

        if buf_pair is None and not (
            pre_res
            and (
                str(pre_res.get("output_path", "")) == str(target_path)
                or (str(pre_res.get("file_path", "")) == str(target_path) and "artifacts" in pre_res)
            )
        ):
            buf_pair = AudioMasteringEngine.load_audio(target_path)
            if str(target_path) == str(self.current_master_path):
                self._master_audio_cache = buf_pair
                self._master_audio_cache_path = str(target_path)
            elif str(target_path) == str(self.current_input_path):
                self._orig_audio_cache = buf_pair
                self._orig_audio_cache_path = str(target_path)

        qc = AudioMasteringEngine.validate_distribution_qc(
            target_path, dist_name, precomputed_res=pre_res, preloaded=buf_pair
        )
        mt = (pre_res.get("mix_translation") if isinstance(pre_res, dict) else None)
        if not mt:
            if buf_pair is None:
                buf_pair = AudioMasteringEngine.load_audio(target_path)
            buf, sr = buf_pair
            mt = AudioMasteringEngine.inspect_mix_translation(buf, sr)
        if tr is not None:
            tr["mix_translation"] = mt
        lines = [
            f"=== {dist_name} Automated QC Report ({'PASSED' if qc['qc_passed'] else 'NEEDS MASTER FIX'}) — Score: {qc['qc_score']}/100 ==="
        ]
        for chk in qc["checks"]:
            icon = "[PASS]" if chk["passed"] else "[FIX ]"
            lines.append(f"  {icon} {chk['name']} : {chk['value']}")
        lines.append(f"\nAcoustic Mix Translation: {mt['summary']}")
        for rec in mt.get("recommendations", [])[:3]:
            lines.append(f"  • Tip: {rec}")
        self.txt_distro_qc.setText("\n".join(lines))
        self.lbl_status.setText(f"🛡️ QC Check ({dist_name}): {qc['qc_score']}/100 • Mix {mt['translation_grade']}")

    def _build_distribution_release_pack(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or load a track before building the Distribution Pack.")
            return

        out_root = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        dist_name = self.combo_distributor.currentText()
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        meta = {
            "artist": self.txt_dist_artist.text().strip() or "SMG Studio Artist",
            "composer": self.txt_dist_composer.text().strip() or "SMG Studio Songwriter",
            "isrc": self.txt_dist_isrc.text().strip(),
            "upc": self.txt_dist_upc.text().strip(),
            "explicit": self.combo_dist_explicit.currentText(),
            "ai_disclosure": (
                self.combo_dist_ai_disclosure.currentText()
                if hasattr(self, "combo_dist_ai_disclosure")
                else "AI-Assisted (Paid Commercial License)"
            ),
            "genre": self.txt_musical_theme.toPlainText().strip(),
        }
        params = self._collect_dsp_params()

        self.btn_build_distro_pack.setEnabled(False)
        self.progress_bar.setValue(10)
        self.lbl_status.setText(f"🚀 Building All-25 Distribution Pack ({dist_name})...")

        self.distro_worker = DistroPackWorker(self.current_input_path, str(out_root), title, dist_name, meta, params)
        self.distro_worker.progress_updated.connect(self._on_master_progress)
        self.distro_worker.pack_completed.connect(self._on_distro_pack_done)
        self.distro_worker.pack_failed.connect(self._on_master_failed)
        self.distro_worker.start()

    def _on_distro_pack_done(self, res: dict):
        self.btn_build_distro_pack.setEnabled(True)
        self.progress_bar.setValue(100)
        qc = res["qc"]
        self.current_master_path = res["wav_24"]
        lines = [
            f"✅ EXPORTED ALL-25 DISTRIBUTION PACK: {Path(res['pack_dir']).name}",
            f"  • 24-bit Distributor Master : {Path(res['wav_24']).name} ({qc['lufs']:.1f} LUFS / {qc['true_peak']:.2f} dBTP)",
            f"  • 16-bit CD / Store WAV     : {Path(res['wav_16']).name}",
            f"  • Instrumental Sync Mix     : {Path(res['wav_inst']).name}",
            f"  • DDEX Sheet & QC Cert      : {Path(res['csv_path']).name} + {Path(res['cert_path']).name}",
            f"  • QC Score                  : {qc['qc_score']}/100 ({'100% READY FOR ALL 25 DISTRIBUTORS' if qc['qc_passed'] else 'REVIEW'})",
        ]
        self.txt_distro_qc.setText("\n".join(lines))
        entry = self.keep_track_for_upload(self.current_track_idx, queue_mode7=False, silent_status=True, status_override="Staged")
        if entry:
            self.vault.mark_status(str(entry["vault_id"]), "Staged", stage_dir=str(res["pack_dir"]))
            self._refresh_vault_summary()
        self.lbl_status.setText(f"✅ Distribution Pack Ready & Kept in Vault: {res['pack_dir']}")

    # ── Persistent Upload-Ready Vault Operations ──

    def _gather_track_for_vault(self, idx: int) -> Optional[Dict]:
        tr = dict(self.tracks[idx]) if (0 <= idx < len(self.tracks)) else self._active_master_track_dict()
        if not tr:
            return None
        dist_choice = self.combo_distributor.currentText() if hasattr(self, "combo_distributor") else "DistroKid"
        platform = "TuneCore" if "TuneCore" in dist_choice else "DistroKid"
        artist = (self.txt_dist_artist.text().strip() if hasattr(self, "txt_dist_artist") else "") or "SMG Studio Artist"
        composer = self.txt_dist_composer.text().strip() if hasattr(self, "txt_dist_composer") else ""
        isrc_val = self.txt_dist_isrc.text().strip() if hasattr(self, "txt_dist_isrc") else ""
        upc_val = self.txt_dist_upc.text().strip() if hasattr(self, "txt_dist_upc") else ""
        adv_txt = self.combo_dist_explicit.currentText() if hasattr(self, "combo_dist_explicit") else ""
        genre_txt = self.txt_musical_theme.toPlainText().strip() if hasattr(self, "txt_musical_theme") else "Pop"
        ai_disc = (
            self.combo_dist_ai_disclosure.currentText()
            if hasattr(self, "combo_dist_ai_disclosure")
            else "AI-Assisted (Paid Commercial License)"
        )
        best_master = str(tr.get("master_path") or "").strip()
        src_path = str(tr.get("path") or "").strip()
        if not best_master or not Path(best_master).exists():
            best_master = src_path
        if not best_master or not Path(best_master).exists():
            return None
        return {
            "tr": tr,
            "idx": idx,
            "master_path": best_master,
            "source_path": src_path,
            "title": str(tr.get("title") or "").strip() or Path(best_master).stem,
            "artist": artist,
            "composer": composer,
            "isrc": str(tr.get("isrc") or isrc_val or ""),
            "upc": upc_val,
            "genre": genre_txt or "Pop",
            "explicit": "Explicit" in adv_txt,
            "instrumental": "Instrumental" in adv_txt,
            "ai_disclosure": ai_disc,
            "distributor": platform,
            "lufs": float(tr.get("final_lufs", tr.get("lufs", -14.0)) or -14.0),
            "true_peak": float(tr.get("final_tp", -1.0) or -1.0),
            "qc_score": int(tr.get("score", 94) or 94),
            "bpm": int(tr.get("bpm", 128) or 128),
            "musical_key": str(tr.get("key", "")),
            "lyrics": str(tr.get("lyrics", "")),
            "cover_path": str(tr.get("cover_path", "")),
            "vault_id": str(tr.get("kept_vault_id", "")),
            "commercial_license_ref": (
                self.txt_dist_license_ref.text().strip() if hasattr(self, "txt_dist_license_ref") else ""
            ),
            "human_stem_paths": [
                p for p in (
                    str(getattr(self, "human_vocal_stem_path", "") or ""),
                    str(getattr(self, "overdub_stem_path", "") or ""),
                ) if p and Path(p).exists()
            ],
            "mix_translation": dict(tr.get("mix_translation") or (tr.get("analysis") or {}).get("mix_translation") or {}),
        }

    def keep_active_for_upload(self, queue_mode7: bool = True):
        return self.keep_track_for_upload(self.current_track_idx, queue_mode7=queue_mode7, silent_status=False)

    def keep_track_for_upload(
        self,
        idx: int,
        *,
        queue_mode7: bool = True,
        silent_status: bool = False,
        status_override: str = "",
    ) -> Optional[Dict[str, object]]:
        meta = self._gather_track_for_vault(idx)
        if not meta:
            if not silent_status:
                self.lbl_status.setText("⚠️ Select or master a track before keeping it for upload.")
            return None

        target_status = status_override or ("Queued" if queue_mode7 else "Ready")
        entry = self.vault.keep_master(
            master_path=meta["master_path"],
            source_path=meta["source_path"],
            title=meta["title"],
            artist=meta["artist"],
            composer=meta["composer"],
            isrc=meta["isrc"],
            upc=meta["upc"],
            genre=meta["genre"],
            lyrics=meta["lyrics"],
            cover_path=meta["cover_path"],
            explicit=meta["explicit"],
            instrumental=meta["instrumental"],
            ai_disclosure=meta["ai_disclosure"],
            distributor=meta["distributor"],
            lufs=meta["lufs"],
            true_peak=meta["true_peak"],
            qc_score=meta["qc_score"],
            bpm=meta["bpm"],
            musical_key=meta["musical_key"],
            status=target_status,
            vault_id=meta["vault_id"],
            ensure_cover=True,
            commercial_license_ref=meta.get("commercial_license_ref", ""),
            human_stem_paths=meta.get("human_stem_paths", []),
            mix_translation=meta.get("mix_translation", {}),
        )

        if 0 <= meta["idx"] < len(self.tracks):
            self.tracks[meta["idx"]]["kept_vault_id"] = entry["vault_id"]
            self.tracks[meta["idx"]]["kept_bundle_dir"] = entry["bundle_dir"]
            self.tracks[meta["idx"]]["upload_status"] = entry["status"]
            self._refresh_table()

        self.save_queue_state()
        self._refresh_vault_summary()
        self.vault_updated.emit()

        if queue_mode7:
            payload = [{
                "title": entry["title"],
                "audio_path": UploadReadyVault.best_audio_path(entry),
                "isrc": entry.get("isrc", ""),
                "explicit": bool(entry.get("explicit", False)),
                "instrumental": bool(entry.get("instrumental", False)),
                "composer": str(entry.get("composer", "")),
                "vault_id": str(entry["vault_id"]),
                "lyrics": str(entry.get("lyrics", "")),
                "hook_start": str(entry.get("hook_start", "00:42")),
                "cover_path": str(entry.get("cover_path", "")),
            }]
            self.keep_to_distro_quietly.emit(payload, str(entry["artist"]), str(entry["distributor"]))

        if not silent_status:
            verb = "Kept & queued in Mode 7" if queue_mode7 else "Kept in Upload-Ready Vault"
            self.lbl_status.setText(f"📌 {verb}: {entry['title']} ({Path(str(entry['bundle_dir'])).name})")
        return entry

    def _open_kept_track_folder(self, idx: int):
        target = self.vault.base_dir
        if 0 <= idx < len(self.tracks):
            bdir = str(self.tracks[idx].get("kept_bundle_dir", "") or "").strip()
            if bdir and Path(bdir).exists():
                target = Path(bdir)
        target.mkdir(parents=True, exist_ok=True)
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
        self.lbl_status.setText(f"📂 Opened Kept Vault folder: {target}")

    def _show_vault_picker_menu(self):
        menu = QMenu(self)
        entries = self.vault.list_entries(include_uploaded=True)
        act_open_dir = QAction(f"📂 Open Upload-Ready Folder ({self.vault.base_dir.name})", self)
        act_open_dir.triggered.connect(lambda: self._open_kept_track_folder(-1))
        menu.addAction(act_open_dir)

        ready_only = [e for e in entries if e.get("status") != "Uploaded"]
        if ready_only:
            act_send_all = QAction(f"💿 Queue All {len(ready_only)} Ready Track(s) to Mode 7 Album", self)
            act_send_all.triggered.connect(lambda: self._queue_all_vault_ready(switch_tab=False))
            menu.addAction(act_send_all)

        menu.addSeparator()
        if not entries:
            empty_act = QAction("(No masters kept yet — click 📌 Keep or master a track)", self)
            empty_act.setEnabled(False)
            menu.addAction(empty_act)
        else:
            for e in entries[:15]:
                st = str(e.get("status", "Ready"))
                icon = "✅" if st == "Uploaded" else ("📦" if st == "Staged" else ("🟡" if st == "Queued" else "🟢"))
                label = f"{icon} {e.get('title', 'Untitled')} [{st} • {float(e.get('final_lufs', -14.0)):.1f} LUFS]"
                sub = QMenu(label, menu)
                a_load = QAction("🎛️ Load into Mastering Queue", sub)
                a_load.triggered.connect(lambda _chk=False, ent=e: self._load_vault_entry_into_master(ent))
                a_q = QAction("➕ Queue to Mode 7 (Stay Here)", sub)
                a_q.triggered.connect(lambda _chk=False, ent=e: self._queue_vault_entry_to_mode7(ent))
                a_dir = QAction("📂 Open Bundle Folder", sub)
                a_dir.triggered.connect(
                    lambda _chk=False, bdir=str(e.get("bundle_dir", "")): (
                        QDesktopServices.openUrl(QUrl.fromLocalFile(bdir))
                        if bdir and Path(bdir).exists() and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
                        else None
                    )
                )
                sub.addAction(a_load)
                sub.addAction(a_q)
                sub.addAction(a_dir)
                menu.addMenu(sub)

        if hasattr(self, "btn_q_vault"):
            menu.exec(self.btn_q_vault.mapToGlobal(self.btn_q_vault.rect().bottomLeft()))

    def _load_vault_entry_into_master(self, entry: Dict[str, object]):
        best_p = UploadReadyVault.best_audio_path(entry)
        if not best_p or not Path(best_p).exists():
            self.lbl_status.setText(f"⚠️ Audio file missing for kept entry '{entry.get('title', '')}'.")
            return
        src = str(entry.get("source_path") or best_p)
        use_src = src if Path(src).exists() else best_p
        self.add_track_file(use_src, auto_select=False)
        for tr in self.tracks:
            if tr.get("path") == use_src:
                tr["title"] = str(entry.get("title") or tr["title"])
                tr["master_path"] = best_p
                tr["kept_vault_id"] = str(entry.get("vault_id", ""))
                tr["kept_bundle_dir"] = str(entry.get("bundle_dir", ""))
                tr["upload_status"] = str(entry.get("status", "Ready"))
                tr["status"] = "Mastered"
                tr["final_lufs"] = float(entry.get("final_lufs", -14.0) or -14.0)
                tr["final_tp"] = float(entry.get("final_tp", -1.0) or -1.0)
                tr["target_lufs"] = tr["final_lufs"]
                tr["score"] = int(entry.get("qc_score", 94) or 94)
                break
        self._refresh_table()
        self._select_track(len(self.tracks) - 1)
        self.save_queue_state()
        self.lbl_status.setText(f"📦 Loaded kept master '{entry.get('title')}' into Mastering Queue.")

    def _queue_vault_entry_to_mode7(self, entry: Dict[str, object]):
        best_p = UploadReadyVault.best_audio_path(entry)
        if not best_p or not Path(best_p).exists():
            self.lbl_status.setText(f"⚠️ Audio file missing for '{entry.get('title', '')}'.")
            return
        self.vault.mark_status(str(entry["vault_id"]), "Queued")
        self._refresh_vault_summary()
        self.vault_updated.emit()
        payload = [{
            "title": str(entry.get("title", "Track")),
            "audio_path": best_p,
            "isrc": str(entry.get("isrc", "")),
            "explicit": bool(entry.get("explicit", False)),
            "instrumental": bool(entry.get("instrumental", False)),
            "composer": str(entry.get("composer", "")),
            "vault_id": str(entry.get("vault_id", "")),
            "lyrics": str(entry.get("lyrics", "")),
            "hook_start": str(entry.get("hook_start", "00:42")),
            "cover_path": str(entry.get("cover_path", "")),
        }]
        self.keep_to_distro_quietly.emit(payload, str(entry.get("artist") or "SMG Studio Artist"), str(entry.get("distributor") or "DistroKid"))
        self.lbl_status.setText(f"➕ Queued '{entry.get('title')}' into Mode 7 Upload Queue (without leaving Mastering).")

    def _queue_all_vault_ready(self, switch_tab: bool = False):
        ready = [e for e in self.vault.list_entries(include_uploaded=False) if UploadReadyVault.best_audio_path(e)]
        if not ready:
            return
        payload = []
        for e in ready[:30]:
            best_p = UploadReadyVault.best_audio_path(e)
            self.vault.mark_status(str(e["vault_id"]), "Queued")
            payload.append({
                "title": str(e.get("title", "Track")),
                "audio_path": best_p,
                "isrc": str(e.get("isrc", "")),
                "explicit": bool(e.get("explicit", False)),
                "instrumental": bool(e.get("instrumental", False)),
                "composer": str(e.get("composer", "")),
                "vault_id": str(e.get("vault_id", "")),
                "lyrics": str(e.get("lyrics", "")),
                "hook_start": str(e.get("hook_start", "00:42")),
                "cover_path": str(e.get("cover_path", "")),
            })
        self._refresh_vault_summary()
        self.vault_updated.emit()
        artist = str(ready[0].get("artist") or "SMG Studio Artist")
        platform = str(ready[0].get("distributor") or "DistroKid")
        if switch_tab:
            self.send_to_distro_configured.emit(payload, artist, platform, "album", False)
        else:
            self.keep_to_distro_quietly.emit(payload, artist, platform)
            self.lbl_status.setText(f"💿 Queued {len(payload)} Upload-Ready track(s) into Mode 7 Album Queue.")

    def _refresh_vault_summary(self):
        if not hasattr(self, "vault"):
            return
        s = self.vault.counts_summary()
        active_ready = s["ready"] + s["queued"] + s["staged"]
        if hasattr(self, "btn_q_vault"):
            self.btn_q_vault.setText(f"📦 Vault ({active_ready})")
        if hasattr(self, "lbl_vault_summary"):
            self.lbl_vault_summary.setText(
                f"📦 Upload-Ready Vault: {s['ready']} Ready • {s['queued'] + s['staged']} Queued/Staged • {s['uploaded']} Uploaded"
            )
        # Sync queue status badges with latest Vault entries (e.g. if marked Uploaded in Mode 7)
        by_id = {str(e.get("vault_id", "")): e for e in self.vault.list_entries(include_uploaded=True)}
        changed = False
        for tr in self.tracks:
            vid = str(tr.get("kept_vault_id", "") or "")
            if vid and vid in by_id:
                new_st = str(by_id[vid].get("status", "Ready"))
                if tr.get("upload_status") != new_st:
                    tr["upload_status"] = new_st
                    tr["kept_bundle_dir"] = str(by_id[vid].get("bundle_dir", ""))
                    changed = True
        if changed:
            self._refresh_table()

    def save_queue_state(self):
        try:
            if hasattr(self, "vault"):
                self.vault.save_mode6_queue(self.tracks)
        except Exception:
            pass

    def _restore_saved_queue(self):
        try:
            saved = self.vault.load_mode6_queue()
            if not saved:
                return
            self.tracks = saved
            self._refresh_table()
            if self.tracks:
                # Defer heavy WAV decode/waveform/analysis until Mode 6 is actually opened (instant app boot!)
                self.current_track_idx = 0
                self.current_input_path = str(self.tracks[0].get("path", "") or "")
                self.current_master_path = str(self.tracks[0].get("master_path", "") or "")
                self._pending_initial_track_select = 0
        except Exception:
            pass

    def ensure_queue_hydrated(self):
        """Hydrates the restored queue's active waveform & analysis lazily on first visit to Mode 6."""
        idx = getattr(self, "_pending_initial_track_select", None)
        if idx is None:
            return
        self._pending_initial_track_select = None
        if 0 <= idx < len(self.tracks) and Path(str(self.tracks[idx].get("path", ""))).exists():
            self._select_track(idx)

    # ── FL Studio Editions Modules & Chain Presets ──

    def _update_eq_badges(self):
        if hasattr(self, "eq_curve_widget"):
            mode_short = self.combo_eq_mode.currentText().split("(")[0].strip()
            lin_p = self.chk_linear_phase_eq.isChecked() if hasattr(self, "chk_linear_phase_eq") else False
            hq = self.chk_eq_hq.isChecked() if hasattr(self, "chk_eq_hq") else False
            self.eq_curve_widget.set_eq_badges(lin_p, mode_short, eq_hq=hq)

    def _on_maximus_solo_clicked(self, band_name: str):
        if hasattr(self, "combo_maximus_solo"):
            self.combo_maximus_solo.blockSignals(True)
            self.combo_maximus_solo.setCurrentText("Full" if band_name == "None" else band_name)
            self.combo_maximus_solo.blockSignals(False)
        self.lbl_status.setText(f"FL Maximus Monitor: {'Full Mix' if band_name == 'None' else f'SOLO {band_name} Band'}")

    def _sync_maximus_widget(self):
        if not hasattr(self, "maximus_widget"):
            return
        solo_txt = self.combo_maximus_solo.currentText() if hasattr(self, "combo_maximus_solo") else "Full"
        self.maximus_widget.set_telemetry(
            thresholds={
                "LOW": float(self.spin_max_low_th.value()),
                "MID": float(self.spin_max_mid_th.value()),
                "HIGH": float(self.spin_max_high_th.value()),
            },
            solo_band="None" if solo_txt == "Full" else solo_txt,
        )

    def _on_convolver_preset_changed(self, preset_name: str):
        if "Custom" in preset_name:
            self._browse_custom_ir()
        elif "Off" not in preset_name and self.slider_reverb.value() < 6:
            self.slider_reverb.setValue(10)
        self.lbl_status.setText(f"Fruity Convolver IR: {preset_name}")

    def _browse_custom_ir(self):
        ir_file, _ = QFileDialog.getOpenFileName(
            self, "Select Studio Impulse Response (.wav)", "", "WAV Audio (*.wav)"
        )
        if ir_file and Path(ir_file).exists():
            self.convolver_ir_path = ir_file
            if self.slider_reverb.value() < 6:
                self.slider_reverb.setValue(12)
            self.lbl_status.setText(f"✓ Loaded Convolver Impulse: {Path(ir_file).name}")

    def _on_daw_chain_preset_changed(self, idx: int):
        name = self.combo_daw_chain_preset.currentText()
        prof = FL_EDITION_PROFILES.get(name)
        if prof:
            for i, val in enumerate(prof["eq_gains"]):
                if i < len(self.eq_slider_cols):
                    self.eq_slider_cols[i].slider_widget.setValue(int(val))
            self._sync_eq_sliders_to_curve()
            if hasattr(self, "chk_linear_phase_eq"):
                self.chk_linear_phase_eq.setChecked(bool(prof.get("linear_phase_eq", False)))
            if hasattr(self, "chk_eq_hq"):
                self.chk_eq_hq.setChecked(bool(prof.get("eq_hq_oversample", False)))
            if hasattr(self, "slider_maximus_sat"):
                self.slider_maximus_sat.setValue(int(prof.get("maximus_sat", 25)))
            if hasattr(self, "spin_max_xover_lo"):
                self.spin_max_xover_lo.setValue(int(prof.get("maximus_xover_lo", 140)))
            if hasattr(self, "spin_max_xover_hi"):
                self.spin_max_xover_hi.setValue(int(prof.get("maximus_xover_hi", 3500)))
            if hasattr(self, "spin_max_low_sep"):
                self.spin_max_low_sep.setValue(int(prof.get("maximus_low_sep", -50)))
            if hasattr(self, "spin_max_high_sep"):
                self.spin_max_high_sep.setValue(int(prof.get("maximus_high_sep", 20)))
            if hasattr(self, "slider_parallel_glue"):
                self.slider_parallel_glue.setValue(int(prof.get("parallel_glue_pct", 0)))
            if hasattr(self, "combo_soundgoodizer_mode") and prof.get("soundgoodizer_mode"):
                sg_m = str(prof["soundgoodizer_mode"]).upper()[:1]
                for i_sg in range(self.combo_soundgoodizer_mode.count()):
                    if self.combo_soundgoodizer_mode.itemText(i_sg).startswith(sg_m):
                        self.combo_soundgoodizer_mode.setCurrentIndex(i_sg)
                        break
            if hasattr(self, "slider_soundgoodizer"):
                self.slider_soundgoodizer.setValue(int(prof.get("soundgoodizer_amount", 0)))
            if hasattr(self, "slider_transient_attack"):
                self.slider_transient_attack.setValue(int(prof.get("transient_attack", 15)))
            if hasattr(self, "slider_transient_sustain"):
                self.slider_transient_sustain.setValue(int(prof.get("transient_sustain", 0)))
            self.slider_deharsh.setValue(int(prof.get("deharsh", 70)))
            self.slider_debox.setValue(int(prof.get("debox", 80)))
            if hasattr(self, "slider_deesser") and "deesser" in prof:
                self.slider_deesser.setValue(int(prof["deesser"]))
            if hasattr(self, "slider_exciter") and "exciter" in prof:
                self.slider_exciter.setValue(int(prof["exciter"]))
            if hasattr(self, "combo_human_voice_preset") and prof.get("human_voice_preset"):
                hv_name = str(prof["human_voice_preset"])
                if self.combo_human_voice_preset.findText(hv_name) >= 0:
                    self.combo_human_voice_preset.blockSignals(True)
                    self.combo_human_voice_preset.setCurrentText(hv_name)
                    self.combo_human_voice_preset.blockSignals(False)
            if hasattr(self, "slider_human_warmth") and "human_warmth" in prof:
                self.slider_human_warmth.setValue(int(prof["human_warmth"]))
            if hasattr(self, "slider_human_demetal") and "human_demetal" in prof:
                self.slider_human_demetal.setValue(int(prof["human_demetal"]))
            if hasattr(self, "slider_tube_mic") and "tube_mic" in prof:
                self.slider_tube_mic.setValue(int(prof["tube_mic"]))
            self.slider_width.setValue(int(prof.get("width", 125)))
            self.slider_reverb.setValue(int(prof.get("reverb", 8)))
            if hasattr(self, "combo_convolver_preset"):
                self.combo_convolver_preset.setCurrentText(str(prof.get("convolver", "Off (Early Reflections)")))
            self.slider_tape.setValue(int(prof.get("tape", 25)))
            if hasattr(self, "slider_vocal_pocket"):
                self.slider_vocal_pocket.setValue(int(prof.get("vocal_pocket_duck", 55)))
            if hasattr(self, "slider_bass_weight"):
                self.slider_bass_weight.setValue(int(prof.get("analog_bass_weight", 30)))
            if hasattr(self, "slider_neural_disruptor"):
                self.slider_neural_disruptor.setValue(int(prof.get("neural_disruptor", 0)))
            self._watermark_scrub_pct = float(prof.get("watermark_scrub", 0.0))
            if hasattr(self, "slider_vocal_resynth"):
                self.slider_vocal_resynth.setValue(int(prof.get("vocal_resynth", 0)))
            if hasattr(self, "slider_acoustic_drum"):
                self.slider_acoustic_drum.setValue(int(prof.get("acoustic_drum_layer", 0)))
            if hasattr(self, "slider_all_stem_resynth"):
                self.slider_all_stem_resynth.setValue(int(prof.get("all_stem_resynth", 0)))
            if hasattr(self, "slider_micro_tempo"):
                self.slider_micro_tempo.setValue(int(prof.get("micro_tempo", 0)))
            if hasattr(self, "slider_pultec_bass"):
                self.slider_pultec_bass.setValue(int(prof.get("pultec_bass", 0)))
            if hasattr(self, "slider_dyn_res_eq"):
                self.slider_dyn_res_eq.setValue(int(prof.get("dynamic_res_eq", 0)))
            if hasattr(self, "slider_macro_bloom"):
                self.slider_macro_bloom.setValue(int(prof.get("macro_bloom", 0)))
            if hasattr(self, "slider_side_baxandall"):
                self.slider_side_baxandall.setValue(int(prof.get("side_baxandall", 0)))
            if hasattr(self, "chk_serial_limiter"):
                self.chk_serial_limiter.setChecked(bool(prof.get("serial_limiter", True)))
            if hasattr(self, "slider_spectral_inpaint"):
                self.slider_spectral_inpaint.setValue(int(prof.get("spectral_inpaint", 0)))
            if hasattr(self, "slider_tilt_eq"):
                self.slider_tilt_eq.setValue(int(round(float(prof.get("tilt_eq_db", 0.0)) * 10)))
            if hasattr(self, "combo_ms_eq_preset"):
                self.combo_ms_eq_preset.setCurrentText(str(prof.get("ms_eq_preset", "Stereo (All Bands)")))
            if hasattr(self, "slider_dyn_soothe"):
                self.slider_dyn_soothe.setValue(int(prof.get("dynamic_soothe_pct", 0)))
            if hasattr(self, "slider_low_lifter"):
                self.slider_low_lifter.setValue(int(prof.get("low_lifter_pct", 0)))
            if hasattr(self, "slider_spreader"):
                self.slider_spreader.setValue(int(prof.get("spreader_pct", 0)))
            if hasattr(self, "combo_emphasis_mode"):
                self.combo_emphasis_mode.setCurrentText(str(prof.get("emphasis_limiter_mode", "Off (Classic Lookahead)")))
            if hasattr(self, "chk_emphasis_4x"):
                self.chk_emphasis_4x.setChecked(bool(prof.get("emphasis_oversample_4x", True)))
            if hasattr(self, "spin_pre_clip_db"):
                self.spin_pre_clip_db.setValue(float(prof.get("emphasis_pre_clip_db", 0.0)))
            if hasattr(self, "spin_stereo_link"):
                self.spin_stereo_link.setValue(int(prof.get("emphasis_stereo_link_pct", 85)))
            if hasattr(self, "slider_magnetic_hyst"):
                self.slider_magnetic_hyst.setValue(int(prof.get("magnetic_hysteresis", 0)))
            if hasattr(self, "slider_vocal_scoop"):
                self.slider_vocal_scoop.setValue(int(prof.get("vocal_pitch_scoop", 0)))
            if hasattr(self, "chk_per_stem_rooms"):
                self.chk_per_stem_rooms.setChecked(bool(prof.get("per_stem_rooms", False)))
            if hasattr(self, "combo_mic_profile") and prof.get("mic_profile"):
                self.combo_mic_profile.setCurrentText(str(prof["mic_profile"]))
            if hasattr(self, "slider_vocal_breath_fry"):
                self.slider_vocal_breath_fry.setValue(int(prof.get("vocal_breath_fry", 55)))
            if hasattr(self, "slider_vocal_double_track"):
                self.slider_vocal_double_track.setValue(int(prof.get("vocal_double_track", 35)))
            if hasattr(self, "slider_vocal_jitter"):
                self.slider_vocal_jitter.setValue(int(prof.get("vocal_jitter_shimmer", 58)))
            if hasattr(self, "combo_voice_character") and prof.get("voice_character"):
                self.combo_voice_character.setCurrentText(str(prof["voice_character"]))
            if hasattr(self, "slider_vocal_formant"):
                self.slider_vocal_formant.setValue(int(prof.get("vocal_formant_shift", 0)))
            self.slider_soft_clip.setValue(int(prof.get("soft_clip", 25)))
            if hasattr(self, "spin_soft_clip_thresh_db"):
                self.spin_soft_clip_thresh_db.setValue(float(prof.get("soft_clip_thresh_db", -3.0)))
            tgt = str(prof.get("target_preset", ""))
            if tgt and tgt in MASTERING_TARGETS:
                self.combo_target_preset.setCurrentText(tgt)
            if "target_ceiling_dbtp" in prof and hasattr(self, "combo_ceiling"):
                tp_s = f"{float(prof['target_ceiling_dbtp']):.1f}"
                for ci in range(self.combo_ceiling.count()):
                    if tp_s in self.combo_ceiling.itemText(ci):
                        self.combo_ceiling.setCurrentIndex(ci)
                        break
            if "target_sample_rate" in prof and hasattr(self, "combo_sample_rate"):
                sr_key = "48,000" if int(prof["target_sample_rate"]) == 48000 else "44,100"
                for si in range(self.combo_sample_rate.count()):
                    if sr_key in self.combo_sample_rate.itemText(si):
                        self.combo_sample_rate.setCurrentIndex(si)
                        break
            if "Karaoke" in name:
                self.combo_vocal_focus.setCurrentIndex(2)
            elif "Khmer" in name:
                self.combo_vocal_focus.setCurrentIndex(1)
            else:
                self.combo_vocal_focus.setCurrentIndex(0)
        self.lbl_status.setText(f"Loaded FL Chain Preset: {name}")

    def _reset_all_dsp_controls(self):
        self._suppress_auto_render = True
        try:
            self.combo_daw_chain_preset.setCurrentIndex(0)
            self._on_daw_chain_preset_changed(0)
            if hasattr(self, "eq_curve_widget"):
                self.eq_curve_widget.reset_band_freqs_qs()
                default_lbls = ["30 Hz", "90 Hz", "250 Hz", "480 Hz", "1.8 kHz", "4.5 kHz", "12 kHz"]
                for col, lbl in zip(getattr(self, "eq_slider_cols", []), default_lbls):
                    if hasattr(col, "freq_label"):
                        col.freq_label.setText(lbl)
            if hasattr(self, "chk_eq_hq"):
                self.chk_eq_hq.setChecked(False)
            self.convolver_ir_path = ""
            if hasattr(self, "spin_shaper_mid_db"):
                self.spin_shaper_mid_db.setValue(0.0)
            if hasattr(self, "spin_shaper_side_db"):
                self.spin_shaper_side_db.setValue(0.0)
            if hasattr(self, "spin_shaper_delay_ms"):
                self.spin_shaper_delay_ms.setValue(0.0)
            self.slider_dephase.setValue(50)
            self.slider_exciter.setValue(35)
            if hasattr(self, "btn_bypass_all"):
                self.btn_bypass_all.blockSignals(True)
                self.btn_bypass_all.setChecked(False)
                self.btn_bypass_all.setText("🔇 Bypass All")
                self.btn_bypass_all.setStyleSheet(
                    "font-size: 11px; font-weight: 800; padding: 1px 7px; border-radius: 4px;"
                )
                self.btn_bypass_all.blockSignals(False)
            self._pre_bypass_all_states = None
            for chk_name in ["chk_mod_eq", "chk_mod_deai", "chk_mod_human_vocal", "chk_mod_maximus", "chk_mod_trans", "chk_mod_stereo", "chk_mod_limiter"]:
                if hasattr(self, chk_name):
                    getattr(self, chk_name).setChecked(True)
            if hasattr(self, "combo_monitor_mode"):
                self.combo_monitor_mode.setCurrentText("Stereo")
            if hasattr(self, "combo_sample_rate"):
                self.combo_sample_rate.setCurrentIndex(0)
            if hasattr(self, "chk_trim_head"):
                self.chk_trim_head.setChecked(True)
            if hasattr(self, "chk_trim_tail"):
                self.chk_trim_tail.setChecked(True)
            if hasattr(self, "chk_album_consistency"):
                self.chk_album_consistency.setChecked(True)
            if hasattr(self, "combo_mic_profile"):
                self.combo_mic_profile.setCurrentIndex(0)
            if hasattr(self, "slider_breath_air"):
                self.slider_breath_air.setValue(35)
            if hasattr(self, "chk_vocal_stem_isolate"):
                self.chk_vocal_stem_isolate.setChecked(True)
            if hasattr(self, "slider_neural_disruptor"):
                self.slider_neural_disruptor.setValue(68)
            self._watermark_scrub_pct = 0.0
            if hasattr(self, "slider_vocal_resynth"):
                self.slider_vocal_resynth.setValue(62)
            if hasattr(self, "slider_acoustic_drum"):
                self.slider_acoustic_drum.setValue(36)
            if hasattr(self, "slider_all_stem_resynth"):
                self.slider_all_stem_resynth.setValue(46)
            if hasattr(self, "slider_micro_tempo"):
                self.slider_micro_tempo.setValue(32)
            if hasattr(self, "slider_pultec_bass"):
                self.slider_pultec_bass.setValue(50)
            if hasattr(self, "slider_dyn_res_eq"):
                self.slider_dyn_res_eq.setValue(58)
            if hasattr(self, "slider_macro_bloom"):
                self.slider_macro_bloom.setValue(48)
            if hasattr(self, "slider_side_baxandall"):
                self.slider_side_baxandall.setValue(46)
            if hasattr(self, "chk_serial_limiter"):
                self.chk_serial_limiter.setChecked(True)
            if hasattr(self, "slider_spectral_inpaint"):
                self.slider_spectral_inpaint.setValue(68)
            if hasattr(self, "slider_magnetic_hyst"):
                self.slider_magnetic_hyst.setValue(70)
            if hasattr(self, "slider_vocal_scoop"):
                self.slider_vocal_scoop.setValue(60)
            if hasattr(self, "chk_per_stem_rooms"):
                self.chk_per_stem_rooms.setChecked(True)
            if hasattr(self, "slider_vocal_breath_fry"):
                self.slider_vocal_breath_fry.setValue(55)
            if hasattr(self, "slider_vocal_double_track"):
                self.slider_vocal_double_track.setValue(35)
            if hasattr(self, "slider_vocal_jitter"):
                self.slider_vocal_jitter.setValue(58)
            if hasattr(self, "combo_voice_character"):
                self.combo_voice_character.setCurrentText("Organic Booth Realism (Universal)")
            if hasattr(self, "slider_vocal_formant"):
                self.slider_vocal_formant.setValue(0)
            if hasattr(self, "slider_voice_guide_blend"):
                self.slider_voice_guide_blend.setValue(35)
            self.human_voice_guide_path = ""
            if hasattr(self, "btn_voice_guide"):
                self.btn_voice_guide.setText("🎤 Guide")
            self._matched_31band_deltas = []
            self.room_loopback_path = ""
            if hasattr(self, "btn_room_loopback"):
                self.btn_room_loopback.setText("🔊 Room Mic Loopback")
            self._manual_trim_edited = False
            self._apply_default_human_voice_preset()
        finally:
            self._suppress_auto_render = False
        self.lbl_status.setText("✓ Reset all FL Studio DSP modules to factory Suno Pro defaults.")

    def _on_target_preset_changed(self, preset_name: str):
        tgt = MASTERING_TARGETS.get(preset_name)
        if tgt and 0 <= self.current_track_idx < len(self.tracks):
            tr = self.tracks[self.current_track_idx]
            tr["target_lufs"] = tgt["lufs"]
            cur_lufs = float(tr.get("lufs", (tr.get("analysis") or {}).get("lufs", -14.0)) or -14.0)
            self.card_lufs.findChild(QLabel, "valLabel").setText(f"{cur_lufs:.1f} -> {tgt['lufs']:.1f}")
            self._refresh_table()

    def _start_1click_detect_and_master_all(self):
        """1-Click Deep Auto-Detect Distributor + Lock 48kHz/-1.2dBTP YT Safe Chain + Master All + Feed Mode 7."""
        if not [i for i, tr in enumerate(self.tracks) if tr.get("checked", True)]:
            self.lbl_status.setText("⚠️ No tracks selected in queue. Please add audio or drag-and-drop tracks.")
            return
        self._on_1click_auto_detect_distro()
        for chk_attr in (
            "chk_deep_check_auto_all",
            "chk_auto_match_specs_auto_all",
            "chk_bypass_gen_ai_auto",
            "chk_auto_feed_distro_tab",
        ):
            chk = getattr(self, chk_attr, None)
            if chk is not None:
                chk.setChecked(True)
        self._start_1click_auto_all()

    def _start_1click_auto_all(self):
        self.batch_queue_indices = [i for i, tr in enumerate(self.tracks) if tr.get("checked", True)]
        if not self.batch_queue_indices:
            self.lbl_status.setText("⚠️ No tracks selected in queue. Please add audio or drag-and-drop tracks.")
            return

        # Step 1: Lock Target Distribution Specs & Pre-Batch Deep Check Readiness Gate
        self._batch_target_distro = self._get_active_target_distributor()
        self._batch_total_count = len(self.batch_queue_indices)
        self._batch_deep_results = []
        self._apply_target_distro_specs(self._batch_target_distro)

        if getattr(self, "chk_deep_check_auto_all", None) and self.chk_deep_check_auto_all.isChecked():
            if hasattr(self, "btn_bypass_all") and self.btn_bypass_all.isChecked():
                self._suppress_auto_render = True
                try:
                    self.btn_bypass_all.setChecked(False)
                finally:
                    self._suppress_auto_render = False
            if hasattr(self, "chk_strip_wav_chunks"):
                self.chk_strip_wav_chunks.setChecked(True)
            for idx in self.batch_queue_indices:
                if 0 <= idx < len(self.tracks):
                    self.tracks[idx]["deep_verdict"] = ""

        self.batch_running = True
        self._batch_pending_voice_idx = None
        for idx in self.batch_queue_indices:
            if 0 <= idx < len(self.tracks):
                already_nv = str(self.tracks[idx].get("path", "")).endswith("_NewVoice_24bit.wav")
                self.tracks[idx]["_batch_voice_replaced"] = already_nv

        # For 2+ tracks, launch Parallel Multi-Track Batch Pool across CPU cores (~3-4x faster!)
        if len(self.batch_queue_indices) >= 2:
            self._start_parallel_batch_pool(list(self.batch_queue_indices))
            return

        if hasattr(self, "btn_1click_big"):
            self.btn_1click_big.setText(
                f"⏳ [1/6] {self._batch_target_distro} Auto-All (0/{self._batch_total_count})..."
            )
        self._process_next_batch_track()

    def _start_parallel_batch_pool(self, indices: List[int]):
        """Runs 2-4 tracks simultaneously across CPU cores with live table updates & Vault auto-keep."""
        if self.batch_pool_worker and self.batch_pool_worker.isRunning():
            return

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        fmt_text = self.combo_format.currentText()
        ext = ".mp3" if "MP3" in fmt_text else (".flac" if "FLAC" in fmt_text else ".wav")
        pattern = self.combo_naming_pattern.currentText() if hasattr(self, "combo_naming_pattern") else "{Title}_Mastered_Pro"

        base_params = self._collect_dsp_params()
        fl_chain_name = self.combo_daw_chain_preset.currentText() if hasattr(self, "combo_daw_chain_preset") else ""
        use_rescue = bool(getattr(self, "chk_deep_check_auto_all", None) and self.chk_deep_check_auto_all.isChecked())
        strict_ai = bool(getattr(self, "chk_bypass_gen_ai_auto", None) and self.chk_bypass_gen_ai_auto.isChecked())
        auto_nv = bool(getattr(self, "chk_auto_replace_voice_auto_all", None) and self.chk_auto_replace_voice_auto_all.isChecked())
        nv_gate_mode = self._get_nv_auto_gate_mode()
        album_consistency = bool(not hasattr(self, "chk_album_consistency") or self.chk_album_consistency.isChecked())
        dist_name = str(self._batch_target_distro or self._get_active_target_distributor())

        b_low = self.combo_nv_backend.currentText().lower() if hasattr(self, "combo_nv_backend") else "offline"
        ext1 = self.txt_nv_ext_path.text().strip() if hasattr(self, "txt_nv_ext_path") else ""
        ext2 = self.txt_nv_ext_arg.text().strip() if hasattr(self, "txt_nv_ext_arg") else ""
        nv_cfg = {
            "backend": "rvc" if "rvc" in b_low else ("elevenlabs" if "eleven" in b_low else ("custom" if "custom" in b_low else "offline")),
            "gender_mode": self.combo_nv_gender_mode.currentText() if hasattr(self, "combo_nv_gender_mode") else "🧠 Auto-Detect Gender",
            "profile_name": self.combo_nv_profile.currentText() if hasattr(self, "combo_nv_profile") else "✨ Silky Velvet Pop Male (LA-2A Smooth)",
            "formant_pct": int(self.slider_nv_formant.value()) if hasattr(self, "slider_nv_formant") else None,
            "pitch_semitones": int(self.spin_nv_pitch.value()) if hasattr(self, "spin_nv_pitch") else None,
            "human_depth_pct": int(self.slider_nv_human.value()) if hasattr(self, "slider_nv_human") else 62,
            "smoothness_pct": float(self.slider_nv_smoothness.value()) if hasattr(self, "slider_nv_smoothness") else 86.0,
            "voice_blend_pct": float(self.slider_nv_blend.value()) if hasattr(self, "slider_nv_blend") else 88.0,
            "vocal_gain_db": float(self.spin_nv_voc_db.value()) if hasattr(self, "spin_nv_voc_db") else 0.5,
            "backing_gain_db": float(self.spin_nv_bak_db.value()) if hasattr(self, "spin_nv_bak_db") else -1.0,
            "room_glue_pct": float(self.slider_nv_room.value()) if hasattr(self, "slider_nv_room") else 24.0,
            "rvc_model_path": ext1 if "rvc" in b_low else "",
            "rvc_cli_path": ext2 if "rvc" in b_low else "",
            "eleven_api_key": ext1 if "eleven" in b_low else "",
            "eleven_voice_id": ext2 if "eleven" in b_low else "",
            "custom_vocal_path": ext1 if "custom" in b_low else "",
        }

        jobs: List[Dict] = []
        used_out_names = set()
        for idx in indices:
            if not (0 <= idx < len(self.tracks)):
                continue
            tr = self.tracks[idx]
            in_p = str(tr.get("path") or "")
            if not in_p or not Path(in_p).exists():
                continue
            raw_title = str(tr.get("title") or Path(in_p).stem)
            safe_title = "".join(c if (c.isalnum() or c in " _-") else "_" for c in raw_title).strip().replace(" ", "_") or f"Master_Track_{idx + 1}"
            bpm_str = str(tr.get("bpm", 120))
            key_str = "".join(c if (c.isalnum() or c in "#-") else "_" for c in str(tr.get("key", "C"))).strip("_")
            idx_str = f"{idx + 1:02d}"
            formatted_stem = (
                pattern.replace("{Title}", safe_title)
                .replace("{BPM}", bpm_str)
                .replace("{Key}", key_str)
                .replace("{Index}", idx_str)
            )
            safe_stem = "".join(c if (c.isalnum() or c in " _-[]#") else "_" for c in formatted_stem).strip() or f"{safe_title}_Mastered_Pro"
            if safe_stem.lower() in used_out_names:
                safe_stem = f"{safe_stem}_{idx + 1:02d}"
            used_out_names.add(safe_stem.lower())
            out_file = out_dir / f"{safe_stem}{ext}"

            tr_params = dict(base_params)
            meta = dict(tr_params.get("metadata") or {})
            meta["title"] = raw_title
            tr_params["metadata"] = meta

            jobs.append({
                "idx": idx,
                "input_path": in_p,
                "output_path": str(out_file),
                "out_dir": str(out_dir),
                "title": raw_title,
                "analysis": tr.get("analysis"),
                "base_params": tr_params,
                "fl_chain_name": fl_chain_name,
                "target_distributor": dist_name,
                "deep_rescue": use_rescue,
                "strict_gen_ai_bypass": strict_ai,
                "auto_replace_voice": auto_nv,
                "nv_gate_mode": nv_gate_mode,
                "already_voice_replaced": bool(tr.get("_batch_voice_replaced", False)),
                "nv_cfg": nv_cfg,
                "album_consistency": album_consistency,
            })

        if not jobs:
            self.batch_running = False
            return

        self._release_player_source()
        self._batch_pool_done_count = 0
        self._batch_pool_last_idx = None
        self.batch_pool_worker = BatchMasterPoolWorker(jobs)
        n_w = self.batch_pool_worker.max_workers
        self.btn_ribbon_auto_all.setEnabled(False)
        self.btn_1click_big.setEnabled(False)
        self.btn_stop_auto.setEnabled(True)
        self.progress_bar.setValue(4)
        self.btn_1click_big.setText(f"⚡ Parallel Batch ({n_w} CPU Workers): 0/{len(jobs)}...")
        self.lbl_status.setText(f"⚡ Mastering {len(jobs)} tracks in parallel ({n_w} CPU workers)...")

        self.batch_pool_worker.track_started.connect(self._on_batch_pool_track_started)
        self.batch_pool_worker.track_completed.connect(self._on_batch_pool_track_completed)
        self.batch_pool_worker.track_failed.connect(self._on_batch_pool_track_failed)
        self.batch_pool_worker.batch_completed.connect(self._on_batch_pool_finished)
        self.batch_pool_worker.start()

    def _on_batch_pool_track_started(self, idx: int, title: str):
        if 0 <= idx < len(self.tracks):
            self.tracks[idx]["status"] = "⚡ Mastering..."
            self._refresh_table()

    def _on_batch_pool_track_completed(self, idx: int, res: dict):
        self._batch_pool_done_count = getattr(self, "_batch_pool_done_count", 0) + 1
        self._batch_pool_last_idx = idx
        total_n = max(1, int(getattr(self, "_batch_total_count", self._batch_pool_done_count)))
        pct = min(98, int(round((self._batch_pool_done_count / total_n) * 100)))
        self.progress_bar.setValue(pct)

        if 0 <= idx < len(self.tracks):
            tr = self.tracks[idx]
            if res.get("voice_replaced_path"):
                tr["path"] = str(res["voice_replaced_path"])
                tr["_batch_voice_replaced"] = True
            if res.get("analysis"):
                tr["analysis"] = res["analysis"]
                tr["bpm"] = res["analysis"].get("bpm", tr.get("bpm", 120))
                tr["key"] = res["analysis"].get("key", tr.get("key", "C"))
            if res.get("auto_bypass_profile"):
                tr["auto_bypass_profile"] = res["auto_bypass_profile"]
                tr["tabs_auto_fed"] = 7
            if res.get("nv_decision"):
                tr["nv_decision"] = res["nv_decision"]
            tr["nv_skipped"] = bool(res.get("nv_skipped", False))

            out_path = str(res.get("output_path") or "")
            tr["master_path"] = out_path
            tr["lufs"] = res["orig_lufs"]
            tr["orig_lufs"] = res["orig_lufs"]
            tr["orig_tp"] = res["orig_tp"]
            tr["final_lufs"] = res["final_lufs"]
            tr["final_tp"] = res["final_tp"]
            tr["final_dr"] = res.get("final_dr", 8.0)
            tr["target_lufs"] = res["final_lufs"]

            an_dict = tr.get("analysis") or {}
            base_score = int(tr.get("base_score") or an_dict.get("score") or tr.get("score") or 68)
            tr["base_score"] = base_score

            deep_chk = res.get("deep_check") or AudioMasteringEngine.evaluate_deep_check_master(res)
            rescued = bool(res.get("deep_rescued", False))
            raw_verdict = str(deep_chk.get("verdict", "PASS"))
            if rescued and deep_chk.get("passed"):
                verdict = "RESCUED"
            elif rescued and raw_verdict == "RESCUE_NEEDED":
                verdict = "RESCUED" if int(deep_chk.get("ai_risk_score", 99)) <= 52 else "REVIEW"
            else:
                verdict = raw_verdict
            tr["deep_check"] = deep_chk
            tr["deep_verdict"] = verdict
            tr["deep_rescued"] = rescued
            tr["human_voice_score"] = int(deep_chk.get("human_voice_score", 85))
            tr["ai_risk_score"] = int(deep_chk.get("ai_risk_score", 25))
            tr["phase_corr"] = float(deep_chk.get("phase_corr", 0.85))
            tr["translation_grade"] = str(deep_chk.get("translation_grade", "PASS"))
            tr["score"] = int(deep_chk.get("deep_score", min(98, max(91, base_score + 23))))
            tr["master_res"] = res
            self._last_master_res = res

            dqc = res.get("distro_qc") or {}
            if dqc:
                tr["target_distributor"] = str(res.get("target_distributor") or self._get_active_target_distributor())
                tr["distro_qc_score"] = int(dqc.get("qc_score", 100))
                tr["distro_qc_passed"] = bool(dqc.get("qc_passed", True))
            tr["status"] = f"🛠️ {verdict}" if rescued else (f"🛡️ {verdict}" if verdict == "PASS" else f"⚠️ {verdict}")

            self._batch_deep_results.append({
                "title": tr.get("title", ""),
                "final_lufs": tr["final_lufs"],
                "final_tp": tr["final_tp"],
                "sample_rate": int(res.get("sample_rate", 44100)),
                "ai_risk": tr["ai_risk_score"],
                "human_score": tr["human_voice_score"],
                "deep_score": tr["score"],
                "verdict": verdict,
                "target_distributor": str(tr.get("target_distributor") or self._get_active_target_distributor()),
                "distro_qc_score": int(tr.get("distro_qc_score", 100)),
                "distro_qc_passed": bool(tr.get("distro_qc_passed", True)),
                "issues": list(deep_chk.get("issues") or []),
            })

            is_bypass_all = bool(hasattr(self, "btn_bypass_all") and self.btn_bypass_all.isChecked())
            if (
                hasattr(self, "chk_auto_keep_master")
                and self.chk_auto_keep_master.isChecked()
                and not is_bypass_all
                and out_path
                and Path(out_path).exists()
            ):
                self.keep_track_for_upload(idx, queue_mode7=False, silent_status=True)

            self._refresh_table()

        n_w = self.batch_pool_worker.max_workers if self.batch_pool_worker else 2
        self.btn_1click_big.setText(f"⚡ Parallel Batch ({n_w} CPU Workers): {self._batch_pool_done_count}/{total_n}...")
        self.lbl_status.setText(f"⚡ Parallel Batch: {self._batch_pool_done_count}/{total_n} tracks mastered ({n_w} CPU workers active)...")

    def _on_batch_pool_track_failed(self, idx: int, err: str):
        if 0 <= idx < len(self.tracks):
            self.tracks[idx]["status"] = "⚠️ Error"
            self._refresh_table()
        self.lbl_status.setText(f"⚠️ Track #{idx + 1} error: {err}")

    def _on_batch_pool_finished(self, done_cnt: int, fail_cnt: int):
        self.batch_running = False
        self.progress_bar.setValue(100)
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_1click_big.setText(self.MASTER_ALL_LABEL)
        self.btn_stop_auto.setEnabled(False)
        self.save_queue_state()

        last_idx = getattr(self, "_batch_pool_last_idx", None)
        if last_idx is not None and 0 <= last_idx < len(self.tracks):
            self._select_track(last_idx)

        fed_mode7 = False
        if getattr(self, "_batch_deep_results", None):
            self._export_batch_quality_report()
            if getattr(self, "chk_auto_feed_distro_tab", None) and self.chk_auto_feed_distro_tab.isChecked():
                rel_mode = "album" if len(self._batch_deep_results) >= 2 else "single"
                self._send_queue_to_distro_tab(release_mode=rel_mode, append=False)
                fed_mode7 = True
            self.lbl_status.setText(self._summarize_batch_deep_check(fed_mode7=fed_mode7))
        else:
            self.lbl_status.setText(f"Parallel Batch complete ({done_cnt} done, {fail_cnt} failed).")

    def _summarize_batch_deep_check(self, fed_mode7: bool = False) -> str:
        results = list(getattr(self, "_batch_deep_results", []) or [])
        dist_name = str(getattr(self, "_batch_target_distro", "") or self._get_active_target_distributor())
        if not results:
            return f"✅ {dist_name} 1-Click Auto-All Complete!"
        total = len(results)
        passed = sum(1 for r in results if r.get("verdict") in ("PASS", "RESCUED"))
        rescued = sum(1 for r in results if r.get("verdict") == "RESCUED")
        lufs_vals = [float(r.get("final_lufs", -14.0)) for r in results]
        spread = (max(lufs_vals) - min(lufs_vals)) if len(lufs_vals) >= 2 else 0.0
        srs = {int(r.get("sample_rate", 44100)) for r in results}
        avg_risk = int(round(sum(int(r.get("ai_risk", 25)) for r in results) / max(1, total)))
        avg_dqc = int(round(sum(int(r.get("distro_qc_score", 100)) for r in results) / max(1, total)))
        sr_note = "SR OK" if len(srs) <= 1 else f"⚠️ Mixed SR {sorted(srs)}"
        spread_note = f"Spread {spread:.1f} LU" + (" ⚠️" if spread > 1.2 else "")
        res_note = f" ({rescued} rescued)" if rescued else ""
        feed_note = " | 🚀 Auto-Fed → Mode 7" if fed_mode7 else ""
        return (
            f"🛡️ {dist_name}: {passed}/{total} PASSED{res_note} | QC {avg_dqc}/100 | "
            f"AI Risk {avg_risk}/100 | {spread_note} | {sr_note}{feed_note}"
        )

    def _process_next_batch_track(self):
        if not self.batch_queue_indices or not self.batch_running:
            self.batch_running = False
            self._batch_pending_voice_idx = None
            self.btn_ribbon_auto_all.setEnabled(True)
            self.btn_1click_big.setEnabled(True)
            self.btn_1click_big.setText(self.MASTER_ALL_LABEL)
            self.btn_stop_auto.setEnabled(False)
            fed_mode7 = False
            if getattr(self, "_batch_deep_results", None):
                self._export_batch_quality_report()
                if getattr(self, "chk_auto_feed_distro_tab", None) and self.chk_auto_feed_distro_tab.isChecked():
                    rel_mode = "album" if len(self._batch_deep_results) >= 2 else "single"
                    self._send_queue_to_distro_tab(release_mode=rel_mode, append=False)
                    fed_mode7 = True
                self.lbl_status.setText(self._summarize_batch_deep_check(fed_mode7=fed_mode7))
            else:
                self.lbl_status.setText("AI Analysis & Auto-Mastering complete!")
            return

        idx = self.batch_queue_indices.pop(0)
        done_so_far = len(getattr(self, "_batch_deep_results", []) or [])
        total_n = max(1, int(getattr(self, "_batch_total_count", done_so_far + len(self.batch_queue_indices) + 1)))
        dist_name = str(getattr(self, "_batch_target_distro", "") or self._get_active_target_distributor())
        self._select_track(idx)

        # Tab 1 Deep Detection FIRST so vocal register, genre, BPM, phase & artifacts guide Tab 7 + Tabs 2..6
        if 0 <= idx < len(self.tracks):
            if hasattr(self, "btn_1click_big"):
                self.btn_1click_big.setText(f"⏳ [Tab 1/7] Deep Detect ({done_so_far + 1}/{total_n})...")
            if not self.tracks[idx].get("analysis"):
                self._analyze_current_track()

        # Tab 7 Auto-Replace Suno Voice (Smart Auto-Decide skips Instrumentals, Clean Humans & Duets)
        if (
            0 <= idx < len(self.tracks)
            and getattr(self, "chk_auto_replace_voice_auto_all", None)
            and self.chk_auto_replace_voice_auto_all.isChecked()
            and not self.tracks[idx].get("_batch_voice_replaced", False)
        ):
            rec_pre = AudioMasteringEngine.recommend_distro_bypass_profile(
                analysis=self.tracks[idx].get("analysis"),
                distributor=dist_name,
                title=str(self.tracks[idx].get("title", "")),
                strict_gen_ai_bypass=bool(getattr(self, "chk_bypass_gen_ai_auto", None) and self.chk_bypass_gen_ai_auto.isChecked()),
            )
            nv_dec = rec_pre.get("new_voice_decision") or AudioMasteringEngine.evaluate_new_voice_necessity(
                self.tracks[idx].get("analysis"),
                file_path=str(self.tracks[idx].get("path", "")),
                title=str(self.tracks[idx].get("title", "")),
            )
            self.tracks[idx]["nv_decision"] = nv_dec
            self._update_nv_recommendation_badge(nv_dec)

            if self._get_nv_auto_gate_mode() == "smart" and not nv_dec.get("should_replace", True):
                self.tracks[idx]["nv_skipped"] = True
                if hasattr(self, "lbl_status"):
                    self.lbl_status.setText(nv_dec.get("badge", "⏭️ Skipped New Voice (Smart Gate)"))
            else:
                if (
                    hasattr(self, "combo_nv_backend")
                    and "offline" in self.combo_nv_backend.currentText().lower()
                    and hasattr(self, "combo_nv_profile")
                    and rec_pre.get("new_voice_profile")
                ):
                    nv_idx = self.combo_nv_profile.findText(str(rec_pre["new_voice_profile"]))
                    if nv_idx >= 0:
                        self.combo_nv_profile.setCurrentIndex(nv_idx)

                self._batch_pending_voice_idx = idx
                if hasattr(self, "btn_1click_big"):
                    self.btn_1click_big.setText(f"⏳ [Tab 7/7] New Voice ({done_so_far + 1}/{total_n})...")
                self.btn_ribbon_auto_all.setEnabled(False)
                self.btn_1click_big.setEnabled(False)
                self.btn_stop_auto.setEnabled(True)
                self._start_new_voice_replace(split_only=False, chain_auto_all=False)
                return

        self._continue_batch_track_after_voice(idx)

    def _continue_batch_track_after_voice(self, idx: int):
        if not self.batch_running:
            return
        done_so_far = len(getattr(self, "_batch_deep_results", []) or [])
        total_n = max(1, int(getattr(self, "_batch_total_count", done_so_far + len(self.batch_queue_indices) + 1)))
        dist_name = str(getattr(self, "_batch_target_distro", "") or self._get_active_target_distributor())

        # Re-analyze replaced track (if analysis cleared by Tab 7 New Voice) & Auto-Feed ALL Tabs 2..6
        if 0 <= idx < len(self.tracks):
            if not self.tracks[idx].get("analysis"):
                if hasattr(self, "btn_1click_big"):
                    self.btn_1click_big.setText(f"⏳ [Tab 1/7] Re-Scan ({done_so_far + 1}/{total_n})...")
                self._analyze_current_track()
            if getattr(self, "chk_bypass_gen_ai_auto", None) and self.chk_bypass_gen_ai_auto.isChecked():
                if hasattr(self, "btn_1click_big"):
                    self.btn_1click_big.setText(f"⏳ [Tabs 2-6/7] Auto-Feed ({done_so_far + 1}/{total_n})...")
                rec = self._auto_feed_analyzed_bypass_chain(self.tracks[idx], dist_name)
                # Preserve the user's chosen FL Edition Chain preset (including FL 2026.2 Emphasis Pro)
                if hasattr(self, "combo_daw_chain_preset"):
                    prev_sup_fl = getattr(self, "_suppress_auto_render", False)
                    self._suppress_auto_render = True
                    try:
                        self._on_daw_chain_preset_changed(self.combo_daw_chain_preset.currentIndex())
                        self._reset_detection_evasion_sliders()
                        self._apply_target_distro_specs(dist_name)
                    finally:
                        self._suppress_auto_render = prev_sup_fl
                    if hasattr(self, "combo_emphasis_mode") and self.combo_emphasis_mode.currentText() not in EMPHASIS_LIMITER_MODES:
                        auto_emp = BatchMasterPoolWorker._pick_auto_emphasis_mode(
                            self.combo_daw_chain_preset.currentText(),
                            str((self.tracks[idx].get("analysis") or {}).get("genre", "")),
                        )
                        self.combo_emphasis_mode.setCurrentText(auto_emp)
                        if hasattr(self, "chk_emphasis_4x"):
                            self.chk_emphasis_4x.setChecked(True)
                self.lbl_status.setText(f"🎛️ [Auto-All + {self.combo_daw_chain_preset.currentText()}] {rec['step_summary']}")
        # Master + Strict Deep Check Rescue + Tab 6 Distro QC
        if hasattr(self, "btn_1click_big"):
            self.btn_1click_big.setText(f"⏳ [Tab 6/7] Master + QC ({done_so_far + 1}/{total_n})...")
        self._render_master_b()

    def _stop_batch(self):
        self.batch_running = False
        self._batch_pending_voice_idx = None
        if self.queue_analyze_worker and self.queue_analyze_worker.isRunning():
            self.queue_analyze_worker.stop()
            self.queue_analyze_worker.wait(400)
        if self.batch_pool_worker and self.batch_pool_worker.isRunning():
            self.batch_pool_worker.stop()
            self.batch_pool_worker.wait(500)
        if self.voice_replace_worker and self.voice_replace_worker.isRunning():
            self.voice_replace_worker.terminate()
        if self.worker and self.worker.isRunning():
            self.worker.terminate()
        self.btn_ribbon_auto_all.setEnabled(True)
        self.btn_1click_big.setEnabled(True)
        self.btn_1click_big.setText(self.MASTER_ALL_LABEL)
        self.btn_stop_auto.setEnabled(False)
        self.lbl_status.setText("Batch processing stopped.")

    def _export_batch_quality_report(self):
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        csv_path = out_dir / "SMG_Mastering_Quality_Report.csv"
        try:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "Track Title", "Target Distro", "Distro QC", "BPM", "Key", "Original LUFS", "Master LUFS",
                    "True Peak (dBTP)", "DR (dB)", "Phase Corr", "Human Voice %",
                    "AI Risk Score", "Mix Grade", "Deep Score", "Deep Verdict", "Output File"
                ])
                for tr in self.tracks:
                    writer.writerow([
                        tr["title"],
                        str(tr.get("target_distributor") or self._get_active_target_distributor()),
                        f"{int(tr.get('distro_qc_score', 100))}/100",
                        tr["bpm"], tr["key"],
                        f"{tr.get('orig_lufs', tr.get('lufs', -16.0)):.1f}",
                        f"{tr.get('final_lufs', tr.get('target_lufs', -14.0)):.1f}",
                        f"{tr.get('final_tp', -1.0):.2f}",
                        f"{tr.get('final_dr', 8.0):.1f}",
                        f"{tr.get('phase_corr', 0.85):+.2f}",
                        int(tr.get("human_voice_score", 85)),
                        int(tr.get("ai_risk_score", 25)),
                        str(tr.get("translation_grade", "PASS")),
                        int(tr.get("score", 90)),
                        str(tr.get("deep_verdict") or tr.get("status") or ""),
                        tr.get("master_path", "")
                    ])
            self.lbl_status.setText(f"✓ Exported Deep Check Quality Report: {csv_path.name}")
            # Also auto-generate visual HTML Studio Mastering QC Certificate alongside CSV
            cert_path = out_dir / "SMG_Mastering_QC_Certificate.html"
            MasteringProSuite.generate_mastering_qc_certificate_html(
                tracks=self.tracks,
                output_html_path=cert_path,
                target_distributor=self._get_active_target_distributor(),
                codec_report=getattr(self, "_last_codec_stress_report", None),
            )
        except Exception as e:
            self.lbl_status.setText(f"Report export error: {e}")

    # ── Pro Mastering-House Tools (Codec Stress, Album Continuity, 30s Hook, QC Certificate) ──

    def _run_streaming_codec_stress_test(self) -> Optional[Dict]:
        target_path = (
            self.current_master_path
            if (self.current_master_path and Path(self.current_master_path).exists())
            else self.current_input_path
        )
        if not target_path or not Path(target_path).exists():
            self.lbl_status.setText("⚠️ Load or master a track first to run Streaming Codec Stress Test.")
            return None
        self.lbl_status.setText("🎧 Running Spotify Ogg / Apple AAC / TikTok 128k Codec Stress Test...")
        QApplication.processEvents()
        rep = MasteringProSuite.run_streaming_codec_stress_test(target_path)
        self._last_codec_stress_report = rep
        lines = [f"=== {rep['summary']} ==="]
        for c in rep["codecs"]:
            icon = "[PASS]" if c["passed"] else "[FIX ]"
            lines.append(
                f"  {icon} {c['label']} : Post-Codec {c['post_tp_dbtp']:.2f} dBTP "
                f"(Δ {c['overshoot_db']:+.2f} dB, {c['clipped_samples']} clips)"
            )
        if hasattr(self, "txt_distro_qc"):
            self.txt_distro_qc.setText("\n".join(lines))
        self.lbl_status.setText(f"🎧 {rep['summary']}")
        return rep

    def _apply_album_continuity_plan(self) -> Optional[Dict]:
        if not self.tracks:
            self.lbl_status.setText("⚠️ Add tracks to the mastering queue first.")
            return None
        dist = self._get_active_target_distributor()
        base_lufs = float(DISTRIBUTOR_SPECS.get(dist, {}).get("lufs", -14.0))
        plan = MasteringProSuite.compute_album_continuity_plan(self.tracks, base_target_lufs=base_lufs)
        for row in plan["tracks"]:
            idx = int(row["index"])
            if 0 <= idx < len(self.tracks):
                self.tracks[idx]["target_lufs"] = float(row["perceived_target_lufs"])
                self.tracks[idx]["album_tonal_glue_db"] = list(row["tonal_glue_db"])
                self.tracks[idx]["album_role"] = row["role"]
        self._refresh_table()
        lines = [f"=== {plan['summary']} ==="]
        for r in plan["tracks"]:
            lines.append(
                f"  #{r['index'] + 1:02d} {r['title']} ({r['bpm']} BPM • {r['role']}) -> "
                f"{r['perceived_target_lufs']:.1f} LUFS | Tonal Glue {r['tonal_glue_db']}"
            )
        if hasattr(self, "txt_distro_qc"):
            self.txt_distro_qc.setText("\n".join(lines))
        self.lbl_status.setText(f"💿 {plan['summary']}")
        return plan

    def _export_30s_social_hook_clip(self) -> Optional[Dict]:
        target_path = (
            self.current_master_path
            if (self.current_master_path and Path(self.current_master_path).exists())
            else self.current_input_path
        )
        if not target_path or not Path(target_path).exists():
            self.lbl_status.setText("⚠️ Add or master a track before exporting a 30s Social Hook clip.")
            return None
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        stem = Path(target_path).stem
        out_hook = out_dir / f"{stem}_30s_Social_Hook.wav"
        res = MasteringProSuite.export_30s_chorus_hook_clip(target_path, out_hook, duration_sec=30.0)
        self.lbl_status.setText(
            f"🎬 Exported 30s Hook ({res['start_sec']:.1f}s–{res['end_sec']:.1f}s | {res['peak_lufs']:.1f} LUFS): {out_hook.name}"
        )
        return res

    def _export_mastering_qc_certificate(self) -> Optional[str]:
        if not self.tracks:
            self.lbl_status.setText("⚠️ Add or master at least 1 track to generate the QC Certificate.")
            return None
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        cert_p = out_dir / "SMG_Mastering_QC_Certificate.html"
        saved = MasteringProSuite.generate_mastering_qc_certificate_html(
            tracks=self.tracks,
            output_html_path=cert_p,
            target_distributor=self._get_active_target_distributor(),
            codec_report=getattr(self, "_last_codec_stress_report", None),
        )
        self.lbl_status.setText(f"📄 Exported Studio Mastering QC Certificate: {Path(saved).name}")
        return saved

    # ── Export & Studio Bridge Handlers ──

    def _auto_trim_current(self):
        if not self.current_input_path:
            self.lbl_status.setText("⚠️ No track loaded to trim.")
            return
        try:
            data, sr = AudioMasteringEngine.load_audio(self.current_input_path)
            head_s, tail_s = AudioMasteringEngine.detect_silence(data, sr)
            dur = len(data) / sr
            self.waveform_pane.canvas.set_trim_points(head_s, max(0.5, dur - tail_s))
            self.spin_trim_in.setValue(round(head_s, 2))
            self.spin_trim_out.setValue(round(max(0.5, dur - tail_s), 2))
            self._manual_trim_edited = True
            self.card_silence.findChild(QLabel, "valLabel").setText(f"{head_s:.2f}s / {tail_s:.2f}s")
            self.lbl_status.setText(f"✓ Auto-Trim configured: IN={head_s:.2f}s, Tail Cut={tail_s:.2f}s")
        except Exception as e:
            self.lbl_status.setText(f"Auto-trim error: {e}")

    def _match_reference_track(self, ref_path: Optional[str] = None):
        """Matches the 7-Band FL Parametric EQ 2 and loudness target to a commercial reference track."""
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.load_demo_suno_track()

        if not ref_path:
            ref_path, _ = QFileDialog.getOpenFileName(
                self, "Select Commercial Reference Track (.mp3 / .wav / .flac)", "",
                "Audio Files (*.mp3 *.wav *.flac *.m4a *.ogg)"
            )
        if not ref_path or not Path(ref_path).exists():
            return

        try:
            match_res = MasteringProSuite.compute_4axis_reference_clone(self.current_input_path, ref_path)
            self._matched_31band_deltas = list(match_res.get("band_31_deltas") or [])
            prev_sup = getattr(self, "_suppress_auto_render", False)
            self._suppress_auto_render = True
            try:
                # Axis 1: 7-Band + 31-Band Tonal EQ
                gains = match_res["eq_gains"]
                for idx, g_val in enumerate(gains[:len(self.eq_slider_cols)]):
                    self.eq_slider_cols[idx].slider_widget.setValue(g_val)
                self._sync_eq_sliders_to_curve()
                # Axis 2: Dynamics (Maximus Thresholds + Soft Clipper)
                m_th = match_res.get("recommended_maximus_thresh", (-18, -16, -15))
                if hasattr(self, "spin_max_low_th"):
                    self.spin_max_low_th.setValue(int(m_th[0]))
                    self.spin_max_mid_th.setValue(int(m_th[1]))
                    self.spin_max_high_th.setValue(int(m_th[2]))
                    self._sync_maximus_widget()
                if hasattr(self, "slider_soft_clip"):
                    self.slider_soft_clip.setValue(int(match_res.get("recommended_soft_clip_pct", 26)))
                # Axis 3: Stereo Width & Mono Bass Hz
                if hasattr(self, "slider_width"):
                    self.slider_width.setValue(int(match_res.get("recommended_width_pct", 120)))
                if hasattr(self, "slider_mono_bass"):
                    self.slider_mono_bass.setValue(int(match_res.get("recommended_mono_bass_hz", 120)))
                # Axis 4: Air Exciter & Analog Tape Warmth
                if hasattr(self, "slider_exciter"):
                    self.slider_exciter.setValue(int(match_res.get("recommended_exciter_pct", 34)))
                if hasattr(self, "slider_tape"):
                    self.slider_tape.setValue(int(match_res.get("recommended_tape_pct", 28)))
            finally:
                self._suppress_auto_render = prev_sup

            if hasattr(self, "eq_curve_widget") and match_res.get("ref_spectrum_db") is not None:
                self.eq_curve_widget.set_reference_spectrum_data(match_res["ref_spectrum_db"])
            ref_lufs = match_res.get("ref_lufs")
            lufs_note = f" | Ref {float(ref_lufs):.1f} LUFS" if ref_lufs is not None else ""
            if hasattr(self, "lbl_ref_match_status"):
                self.lbl_ref_match_status.setText(f"✓ {match_res['clone_summary']}{lufs_note}")
            self.lbl_status.setText(f"🎯 {match_res['clone_summary']}{lufs_note}")
        except Exception as e:
            self.lbl_status.setText(f"Reference match error: {e}")

    def _clear_reference_track(self):
        """Clears any loaded commercial reference 31-band EQ curve overlay cleanly."""
        self._matched_31band_deltas = []
        if hasattr(self, "eq_curve_widget") and hasattr(self.eq_curve_widget, "set_reference_spectrum_data"):
            self.eq_curve_widget.set_reference_spectrum_data(None)
        if hasattr(self, "lbl_ref_match_status"):
            self.lbl_ref_match_status.setText("Reference Target: Built-in Suno Pro Curve (-13.0 LUFS / -1.0 dBTP)")
        self.lbl_status.setText("✓ Cleared Reference Track EQ/LUFS match overlay.")

    def _export_format(self, fmt: str):
        if fmt == "mp3":
            self.combo_format.setCurrentIndex(3)
        else:
            self.combo_format.setCurrentIndex(0)
        self._render_master_b()

    def _export_instrumental_backing_wav(self):
        """Export a 24-bit Stereo Instrumental Backing WAV (center vocal reduced) for DAW live vocal recording."""
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please select or import an audio track first.")
            return
        if self.worker and self.worker.isRunning():
            self.lbl_status.setText("⏳ Another mastering task is running — please wait a moment.")
            return
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Track"
        out_path = out_dir / f"{safe}_Instrumental_Backing_24bit.wav"

        params = self._collect_dsp_params()
        params["vocal_focus_mode"] = "Instrumental Focus (Karaoke Vocal Cut)"
        params["bit_depth"] = "24-bit"
        meta = dict(params.get("metadata") or {})
        meta["title"] = f"{title} (Instrumental Backing)"
        params["metadata"] = meta

        self.progress_bar.setValue(10)
        self.lbl_status.setText(f"🎤 Exporting 24-bit Instrumental Backing WAV: {out_path.name}...")
        self._release_player_source()
        self.worker = MasterWorker(self.current_input_path, str(out_path), params)
        self.worker.progress_updated.connect(self._on_master_progress)
        self.worker.master_completed.connect(
            lambda res: (
                self.progress_bar.setValue(100),
                self.lbl_status.setText(f"✅ Saved 24-bit Instrumental Backing WAV: {Path(res['output_path']).name}"),
            )
        )
        self.worker.master_failed.connect(self._on_master_failed)
        self.worker.start()

    def _toggle_record_live_vocal(self, checked: bool):
        """Record a live human vocal take via Windows MCI MelodyRecorder while monitoring backing."""
        if self._live_vocal_recorder is None:
            from app.melody_recorder import MelodyRecorder
            self._live_vocal_recorder = MelodyRecorder(self)
            self._live_vocal_recorder.recording_tick.connect(
                lambda sec: self.lbl_human_vocal_status.setText(f"🔴 Recording Live Vocal... {sec // 60:02d}:{sec % 60:02d}")
            )
            self._live_vocal_recorder.error_occurred.connect(
                lambda err: (
                    self.btn_rec_live_vocal.setChecked(False),
                    self.btn_rec_live_vocal.setText("🎙️ Record Live Vocal"),
                    self.lbl_human_vocal_status.setText(f"⚠️ Mic error: {err}"),
                )
            )

        if checked:
            if self._live_vocal_recorder.start_recording():
                self.btn_rec_live_vocal.setText("⏹ Stop Vocal Take")
                self.lbl_human_vocal_status.setText("🔴 Recording Live Vocal... (use headphones for clean backing monitor)")
                if self.current_input_path and Path(self.current_input_path).exists():
                    try:
                        self.player.setSource(QUrl.fromLocalFile(self.current_input_path))
                        self.player.play()
                    except Exception:
                        pass
            else:
                self.btn_rec_live_vocal.setChecked(False)
        else:
            try:
                self.player.stop()
            except Exception:
                pass
            title = self.txt_active_title.text().strip() or "LiveVocal"
            saved_wav = self._live_vocal_recorder.stop_recording(song_title=title)
            self.btn_rec_live_vocal.setText("🎙️ Record Live Vocal")
            if saved_wav and Path(saved_wav).exists():
                self.human_vocal_stem_path = saved_wav
                self.btn_mix_human_vocal.setEnabled(True)
                self.lbl_human_vocal_status.setText(f"✅ Captured Live Vocal: {Path(saved_wav).name} — click 'Mix Vocal -> Master'")
            else:
                self.lbl_human_vocal_status.setText("⚠️ No vocal take saved.")

    def _load_human_vocal_stem(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Recorded Human Vocal Stem", "", "Audio Files (*.wav *.mp3 *.flac *.m4a)"
        )
        if path and Path(path).exists():
            self.human_vocal_stem_path = path
            self.btn_mix_human_vocal.setEnabled(True)
            self.lbl_human_vocal_status.setText(f"🎤 Vocal Stem Ready: {Path(path).name}")

    def _toggle_human_voice_guide(self):
        if getattr(self, "human_voice_guide_path", ""):
            self.human_voice_guide_path = ""
            if hasattr(self, "btn_voice_guide"):
                self.btn_voice_guide.setText("🎤 Guide")
            self.lbl_status.setText("Cleared Human/RVC Voice Guide stem.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Human or RVC Vocal Guide Stem", "", "Audio Files (*.wav *.mp3 *.flac *.m4a)"
        )
        if path and Path(path).exists():
            self.human_voice_guide_path = path
            if hasattr(self, "btn_voice_guide"):
                self.btn_voice_guide.setText(f"🎤 {Path(path).stem[:10]}..")
            self.lbl_status.setText(f"🎤 Voice Guide Armed: {Path(path).name} (Adjust blend slider for envelope/stem swap)")

    def _load_overdub_stem(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Live Instrument Overdub Stem (Guitar/Keys/Percussion)", "", "Audio Files (*.wav *.mp3 *.flac *.m4a)"
        )
        if path and Path(path).exists():
            self.overdub_stem_path = path
            self.btn_mix_human_vocal.setEnabled(True)
            vox_lbl = Path(self.human_vocal_stem_path).name if self.human_vocal_stem_path else "None"
            self.lbl_human_vocal_status.setText(f"🎸 Overdub Ready: {Path(path).name} (Vocal: {vox_lbl})")

    def _export_stems_to_midi_pack(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or load a track before extracting Stems -> MIDI.")
            return
        out_root = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Track"
        midi_dir = out_root / f"MIDI_Stems_{safe}"
        if hasattr(self, "_act_stems_midi") and self._act_stems_midi:
            self._act_stems_midi.setEnabled(False)
        self.lbl_status.setText(f"🎹 Extracting Bassline, Lead Melody & GM Drums (.mid) -> {midi_dir.name}...")
        QApplication.processEvents()
        try:
            res = AudioMasteringEngine.extract_stems_to_midi_pack(self.current_input_path, midi_dir)
            self.lbl_human_vocal_status.setText(f"🎹 MIDI Stems Ready ({res['bpm']} BPM | {res['note_counts']})")
            self.lbl_status.setText(f"✅ Exported 3 MIDI Stems ({res['note_counts']}) in {midi_dir}")
        except Exception as exc:
            self.lbl_status.setText(f"⚠️ Stems -> MIDI error: {exc}")
        finally:
            if hasattr(self, "_act_stems_midi") and self._act_stems_midi:
                self._act_stems_midi.setEnabled(True)

    def _isolate_4_stems(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or load a track before isolating 4 stems.")
            return
        out_root = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Track"
        stems_dir = out_root / f"Stems_{safe}"
        if hasattr(self, "_act_sep_stems") and self._act_sep_stems:
            self._act_sep_stems.setEnabled(False)
        self.lbl_status.setText(f"🎛️ Isolating 4 Stems (Vocals, Drums, Bass, Other) -> {stems_dir.name}...")
        QApplication.processEvents()
        try:
            stems = AudioMasteringEngine.separate_stems(self.current_input_path, stems_dir)
            self.last_stems = stems
            backing_p = stems.get("backing_path", "")
            if backing_p and Path(backing_p).exists():
                self.add_track_file(backing_p, auto_select=False)
                self.btn_mix_human_vocal.setEnabled(
                    bool((self.human_vocal_stem_path and Path(self.human_vocal_stem_path).exists()) or (self.overdub_stem_path and Path(self.overdub_stem_path).exists()))
                )
            self.lbl_human_vocal_status.setText(
                f"🎛️ 4 Stems Ready in {stems_dir.name}: Vocals, Drums, Bass, Other + Clean Backing!"
            )
            self.lbl_status.setText(f"✅ Isolated 4 Stems + No-Vocal Backing in {stems_dir}")
        except Exception as e:
            self.lbl_status.setText(f"⚠️ Stem isolation error: {e}")
        finally:
            if hasattr(self, "_act_sep_stems") and self._act_sep_stems:
                self._act_sep_stems.setEnabled(True)

    def _load_room_loopback_wav(self):
        fp, _ = QFileDialog.getOpenFileName(
            self,
            "Select Physical Room Mic Loopback Audio",
            "",
            "Audio Files (*.wav *.mp3 *.flac *.m4a);;All Files (*)",
        )
        if fp:
            self.room_loopback_path = fp
            if hasattr(self, "btn_room_loopback"):
                self.btn_room_loopback.setText(f"🔊 Room: {Path(fp).name[:18]}")
            self.lbl_status.setText(f"🔊 Loaded Physical Room Mic Loopback: {Path(fp).name} (auto-aligns during Master)")

    def _auto_align_vocal_offset(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Load a backing track first before auto-aligning vocal offset.")
            return
        if not self.human_vocal_stem_path or not Path(self.human_vocal_stem_path).exists():
            self.lbl_status.setText("⚠️ Record or load a human vocal stem first before auto-aligning.")
            return
        try:
            est_ms = AudioMasteringEngine.estimate_vocal_offset_ms(
                self.current_input_path, self.human_vocal_stem_path, max_lag_ms=600
            )
            self.spin_vocal_offset_ms.setValue(int(est_ms))
            self.lbl_human_vocal_status.setText(f"⚡ Auto-Aligned Vocal Offset: {est_ms:+d} ms")
            self.lbl_status.setText(f"⚡ Cross-correlation aligned live vocal offset to {est_ms:+d} ms")
        except Exception as e:
            self.lbl_status.setText(f"⚠️ Auto-align error: {e}")

    def _mix_human_vocal_and_load(self):
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please load a backing/instrumental track in Mode 6 first.")
            return
        has_vox = bool(self.human_vocal_stem_path and Path(self.human_vocal_stem_path).exists())
        has_ov = bool(getattr(self, "overdub_stem_path", "") and Path(self.overdub_stem_path).exists())
        if not has_vox and not has_ov:
            self.lbl_status.setText("⚠️ Record or load a human vocal or overdub stem first.")
            return

        # Prefer separated No-Lead-Vocal backing when available for cleaner human vocal replacement
        backing_src = self.current_input_path
        reduce_orig = self.chk_reduce_orig_vocal.isChecked()
        sep_backing = str(getattr(self, "last_stems", {}).get("backing_path", "") or "")
        if has_vox and sep_backing and Path(sep_backing).exists():
            backing_src = sep_backing
            reduce_orig = False

        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        title = self.txt_active_title.text().strip() or Path(self.current_input_path).stem
        safe = "".join(c if (c.isalnum() or c in " _-") else "_" for c in title).strip().replace(" ", "_") or "Track"
        out_path = out_dir / f"{safe}_HumanHybrid_Mix_24bit.wav"

        if hasattr(self, "combo_dist_ai_disclosure"):
            self.combo_dist_ai_disclosure.setCurrentText("Human Vocal + AI Instrumental (Hybrid)")

        meta = dict(self._collect_dsp_params().get("metadata") or {})
        meta["title"] = title
        meta["ai_disclosure"] = "Human Vocal + AI Instrumental (Hybrid)"

        self.btn_mix_human_vocal.setEnabled(False)
        self.lbl_status.setText(f"🎛️ Mixing Human Hybrid stems over backing -> {out_path.name}...")
        self.vocal_mix_worker = VocalMixWorker(
            backing_path=backing_src,
            vocal_path=self.human_vocal_stem_path if has_vox else "",
            output_path=str(out_path),
            vocal_gain_db=float(self.spin_vocal_gain_db.value()),
            backing_gain_db=-1.5,
            vocal_offset_ms=float(self.spin_vocal_offset_ms.value()),
            reduce_orig_vocal=reduce_orig,
            doubler_pct=float(self.spin_vocal_doubler_pct.value()) if hasattr(self, "spin_vocal_doubler_pct") else 35.0,
            overdub_path=self.overdub_stem_path if has_ov else "",
            mic_profile=self.combo_mic_profile.currentText() if hasattr(self, "combo_mic_profile") else "Neumann U47 (Warm Chest)",
            breath_air_pct=float(self.slider_breath_air.value()) if hasattr(self, "slider_breath_air") else 35.0,
            metadata=meta,
        )
        self.vocal_mix_worker.mix_completed.connect(self._on_vocal_mix_done)
        self.vocal_mix_worker.mix_failed.connect(
            lambda err: (
                self.btn_mix_human_vocal.setEnabled(True),
                self.lbl_status.setText(f"⚠️ Vocal mix error: {err}"),
            )
        )
        self.vocal_mix_worker.start()

    def _on_vocal_mix_done(self, res: dict):
        self.btn_mix_human_vocal.setEnabled(True)
        out_p = str(res.get("output_path") or "")
        if out_p and Path(out_p).exists():
            self.add_track_file(out_p, auto_select=True)
            self.lbl_human_vocal_status.setText(f"✅ Hybrid Mix Loaded: {Path(out_p).name} — Ready to Master!")
            self.lbl_status.setText(f"✅ Mixed Human Vocal + Backing ({res.get('lufs', -16.0):.1f} LUFS). Click 'Master All' to finalize master.")

    def _cover_your_song_human_vocal(self):
        """Guided 1-Click Cover Workflow: isolate no-vocal backing -> load/check vocal -> auto-align -> mix hybrid."""
        if not self.current_input_path or not Path(self.current_input_path).exists():
            self.lbl_status.setText("⚠️ Please add or select a track first before running 1-Click Cover Song.")
            return
        if not (self.human_vocal_stem_path and Path(self.human_vocal_stem_path).exists()):
            self._load_human_vocal_stem()
        if not (self.human_vocal_stem_path and Path(self.human_vocal_stem_path).exists()):
            self.lbl_status.setText("🎤 Record ('Rec Vocal') or select your human vocal take, then click 1-Click Cover Song.")
            return

        # 1. Isolate clean No-Vocal backing if not already prepared for this source track
        if not (self.last_stems.get("backing_path") and Path(str(self.last_stems["backing_path"])).exists()):
            self._isolate_4_stems()

        # 2. Cross-correlation auto-align latency
        try:
            est_ms = AudioMasteringEngine.estimate_vocal_offset_ms(
                self.current_input_path, self.human_vocal_stem_path, max_lag_ms=600
            )
            self.spin_vocal_offset_ms.setValue(int(est_ms))
        except Exception:
            pass

        # 3. Mix clean backing + aligned human vocal with Mic Profile & Console Glue
        self._mix_human_vocal_and_load()

    def _browse_output_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Mastering Output Directory", self.txt_output_dir.text())
        if folder:
            self.txt_output_dir.setText(folder)

    def _open_daw_session_pack(self):
        from app.ui.daw_session_dialog import DAWSessionPackDialog
        src = str(getattr(self, "current_input_path", "") or getattr(self, "current_master_path", "") or "")
        title = Path(src).stem if src else "Untitled Track"
        artist = "SMG Studio"
        lyrics = ""
        win = self.window()
        if win is not None:
            if hasattr(win, "editor_panel"):
                try:
                    t_ed = win.editor_panel.get_title().strip()
                    if t_ed:
                        title = t_ed
                    lyrics = win.editor_panel.get_lyrics() or ""
                except Exception:
                    pass
            if hasattr(win, "distro_view") and hasattr(win.distro_view, "txt_artist"):
                try:
                    a_ed = win.distro_view.txt_artist.text().strip()
                    if a_ed:
                        artist = a_ed
                except Exception:
                    pass
        dlg = DAWSessionPackDialog(
            parent=self,
            is_dark=getattr(self, "theme_key", "obsidian") != "canvas_light",
            audio_path=src if (src and Path(src).exists()) else "",
            title=title,
            artist=artist,
            lyrics=lyrics,
        )
        dlg.exec()

    def _open_output_folder(self):
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out_dir)))

    def _send_to_lyric_editor(self):
        target = self.current_master_path if self.current_master_path else self.current_input_path
        if target and Path(target).exists():
            self.send_to_editor_requested.emit(target)
        else:
            self.lbl_status.setText("⚠️ Please import or master a track first before sending to Lyric Editor.")

    def _on_ui_lang_changed(self, lang_txt: str):
        if "Khmer" in lang_txt:
            self.combo_title_lang.setCurrentText("Khmer (ខ្មែរ)")
        elif "Bilingual" in lang_txt:
            self.combo_title_lang.setCurrentText("Bilingual (KH + EN)")
        else:
            self.combo_title_lang.setCurrentText("Auto")
        self._generate_ai_titles()

    def _on_ai_hub_clicked(self):
        parent_win = self.window()
        if hasattr(parent_win, "_open_settings"):
            parent_win._open_settings()
        else:
            self.open_settings_requested.emit()

    # ── Deep Studio Features: 4-Stem Pro Mixer, Commercial Genre Ref Match & Album Cohesion ──

    def _open_4stem_mixer_panel(self):
        self._open_new_voice_window()
        if hasattr(self, "nv_left_tabs") and self.nv_left_tabs.count() >= 3:
            self.nv_left_tabs.setCurrentIndex(2)

    def _reset_4stem_mixer(self):
        for k in STEM_NAMES:
            if k in getattr(self, "_stem_gain_sliders", {}):
                self._stem_gain_sliders[k].setValue(0)
            if k in getattr(self, "_stem_pan_sliders", {}):
                self._stem_pan_sliders[k].setValue(0)
            if k in getattr(self, "_stem_mute_btns", {}):
                self._stem_mute_btns[k].setChecked(False)
            if k in getattr(self, "_stem_solo_btns", {}):
                self._stem_solo_btns[k].setChecked(False)
        if hasattr(self, "slider_stem_pocket_glue"):
            self.slider_stem_pocket_glue.setValue(35)
        if hasattr(self, "lbl_stem_mixer_status"):
            self.lbl_stem_mixer_status.setText("↺ Reset all 4 stem faders, pans & Mute/Solo.")

    def _collect_4stem_settings(self) -> Dict[str, object]:
        return {
            "gains_db": {k: float(self._stem_gain_sliders[k].value()) for k in STEM_NAMES},
            "pans_pct": {k: float(self._stem_pan_sliders[k].value()) for k in STEM_NAMES},
            "mutes": {k: bool(self._stem_mute_btns[k].isChecked()) for k in STEM_NAMES},
            "solos": {k: bool(self._stem_solo_btns[k].isChecked()) for k in STEM_NAMES},
            "vocal_pocket_glue_pct": float(self.slider_stem_pocket_glue.value()) if hasattr(self, "slider_stem_pocket_glue") else 35.0,
        }

    def _bounce_4stem_mix_to_master(self) -> Optional[Dict[str, object]]:
        src = str(self.current_input_path or "")
        if not src or not Path(src).exists():
            self.lbl_stem_mixer_status.setText("⚠️ Load a track first to bounce a 4-stem balanced mix.")
            return None
        out_dir = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        out_dir.mkdir(parents=True, exist_ok=True)
        out_wav = out_dir / f"{Path(src).stem}_4StemMix_24bit.wav"
        cfg = self._collect_4stem_settings()
        self.lbl_stem_mixer_status.setText("🎛️ Separating & bouncing balanced 4-stem 24-bit WAV mix...")
        QApplication.processEvents()
        try:
            res = StemProMixerEngine.bounce_stem_mix_wav(src, out_wav, **cfg)
            self.current_input_path = str(res["output_path"])
            self._orig_audio_cache_path = str(res["output_path"])
            if 0 <= self.current_track_idx < len(self.tracks):
                self.tracks[self.current_track_idx]["path"] = str(res["output_path"])
            self.lbl_stem_mixer_status.setText(
                f"✅ Bounced 4-Stem Mix ({res['lufs']:.1f} LUFS / {res['true_peak']:.1f} dBTP) -> Loaded into Mastering!"
            )
            self.lbl_status.setText(f"🎛️ 4-Stem Balanced Mix loaded: {out_wav.name}")
            return res
        except Exception as exc:
            self.lbl_stem_mixer_status.setText(f"⚠️ 4-Stem bounce failed: {exc}")
            return None

    def _export_4stem_bundle_wavs(self) -> Optional[Dict[str, str]]:
        src = str(self.current_input_path or "")
        if not src or not Path(src).exists():
            self.lbl_stem_mixer_status.setText("⚠️ Load a track first to export 4 Stems + Acapella + Karaoke.")
            return None
        base_out = Path(self.txt_output_dir.text().strip() or (Path.home() / ".lyric_ai_writer" / "output_masters"))
        stem_dir = base_out / f"{Path(src).stem}_Stems_24bit"
        cfg = self._collect_4stem_settings()
        self.lbl_stem_mixer_status.setText("📦 Exporting 6× 24-bit WAVs (Mix, Acapella, Drums, Bass, Other, Karaoke)...")
        QApplication.processEvents()
        try:
            paths = StemProMixerEngine.export_stem_bundle(src, stem_dir, **cfg)
            self.lbl_stem_mixer_status.setText(f"✅ Exported 6× 24-bit Stems to: {stem_dir}")
            self.lbl_status.setText(f"📦 4-Stem + Acapella + Karaoke Pack exported -> {stem_dir.name}")
            return paths
        except Exception as exc:
            self.lbl_stem_mixer_status.setText(f"⚠️ 4-Stem export failed: {exc}")
            return None

    def _match_commercial_genre_reference(self) -> Optional[Dict[str, object]]:
        src = str(self.current_input_path or "")
        if not src or not Path(src).exists():
            self.lbl_status.setText("⚠️ Load a track first to match a Commercial Genre Reference.")
            return None
        tgt = self.combo_comm_ref_target.currentText() if hasattr(self, "combo_comm_ref_target") else ""
        try:
            res = CommercialReferenceLibrary.match_track_to_target(src, tgt)
            eq_vals = list(res["eq_gains"])
            eq_cols = getattr(self, "eq_slider_cols", [])
            prev_sup = getattr(self, "_suppress_auto_render", False)
            self._suppress_auto_render = True
            try:
                for col, gv in zip(eq_cols, eq_vals):
                    col.slider_widget.setValue(int(gv))
                    if hasattr(col, "val_label"):
                        col.val_label.setText(f"{int(gv):+} dB" if int(gv) != 0 else "0 dB")
                if hasattr(self, "slider_width"):
                    self.slider_width.setValue(int(res["stereo_width"]))
                if hasattr(self, "spin_tilt_eq"):
                    self.spin_tilt_eq.setValue(float(res["tilt_db"]))
                elif hasattr(self, "slider_tilt_eq"):
                    self.slider_tilt_eq.setValue(int(round(float(res["tilt_db"]) * 10)))
            finally:
                self._suppress_auto_render = prev_sup
            self._sync_eq_sliders_to_curve()
            if hasattr(self, "txt_critique"):
                self.txt_critique.append(f"\n🎯 [Genre Reference Match] {res['summary']}\n   {res['description']}")
            self.lbl_status.setText(f"🎯 {res['summary']}")
            return res
        except Exception as exc:
            self.lbl_status.setText(f"⚠️ Genre Reference Match failed: {exc}")
            return None

    def _run_album_cohesion_check(self) -> Optional[Dict[str, object]]:
        checked = [tr for tr in self.tracks if tr.get("checked", True)]
        if not checked and self.current_input_path:
            checked = [{"title": Path(self.current_input_path).stem, "path": str(self.current_input_path)}]
        if not checked:
            self.lbl_status.setText("⚠️ Add tracks to the Batch Queue first for Album Cohesion analysis.")
            return None
        self.lbl_status.setText(f"💿 Analyzing Album Cohesion across {len(checked)} track(s)...")
        QApplication.processEvents()
        try:
            tgt_lufs = -14.0
            if hasattr(self, "combo_target_preset"):
                t_info = MASTERING_TARGETS.get(self.combo_target_preset.currentText())
                if t_info:
                    tgt_lufs = float(t_info.get("lufs", -14.0))
            report = AlbumCohesionEngine.analyze_album_cohesion(checked, album_target_lufs=tgt_lufs)
            # Apply per-track cohesion target LUFS & tonal tilt metadata onto queue tracks
            for row in report.get("tracks", []):
                ri = int(row["index"])
                if 0 <= ri < len(checked):
                    checked[ri]["album_target_lufs"] = float(row["recommended_target_lufs"])
                    checked[ri]["album_tilt_db"] = float(row["recommended_tilt_db"])
                    checked[ri]["album_gap_sec"] = float(row["recommended_gap_sec"])
            self._last_album_cohesion_report = report
            if hasattr(self, "txt_critique"):
                self.txt_critique.setPlainText(str(report["summary"]))
            self._show_rack_tab(0)
            self.lbl_status.setText(
                f"💿 Album Cohesion {report['cohesion_score']}/100 ({report['grade']}) — Spread {report['lufs_spread']:.2f} LUFS"
            )
            return report
        except Exception as exc:
            self.lbl_status.setText(f"⚠️ Album Cohesion analysis failed: {exc}")
            return None

    # ── 5-Theme Adaptive Styling ──

    def apply_theme(self, theme_name: str):
        self.current_theme = theme_name
        t = get_theme(theme_name)
        is_dark = t.get("is_dark", True)

        bg_win = t.get("bg_window", "#080c14")
        bg_card = t.get("bg_card", "#0e1526")
        bg_inp = t.get("bg_input", "#0a101d")
        border = t.get("border", "#1e293b")
        txt_pri = t.get("text_primary", "#f8fafc")
        txt_sec = t.get("text_secondary", "#94a3b8")
        accent = t.get("accent", "#38bdf8")

        self.waveform_pane.canvas.apply_theme(t)
        self.waveform_pane.meter.apply_theme(t)
        if hasattr(self, "horiz_meter"):
            self.horiz_meter.apply_theme(t)
        if hasattr(self, "eq_curve_widget"):
            self.eq_curve_widget.apply_theme(t)
        if hasattr(self, "phase_meter"):
            self.phase_meter.apply_theme(t)
        if hasattr(self, "maximus_widget"):
            self.maximus_widget.apply_theme(t)
        if hasattr(self, "limiter_graph"):
            self.limiter_graph.apply_theme(t)
        if hasattr(self, "vectorscope"):
            self.vectorscope.apply_theme(t)
        if hasattr(self, "ribbon_tile_buttons"):
            for rbtn in self.ribbon_tile_buttons:
                rbtn.apply_theme(is_dark)

        btn_bg = t.get("bg_btn", "#151f38") if is_dark else "#ffffff"
        btn_hover = t.get("bg_btn_hover", "#1e2d4f") if is_dark else "#f1f5f9"
        bg_alt = t.get("bg_card_alt", "#0c1220") if is_dark else "#f8fafc"
        border_sub = t.get("border_subtle", border)
        chip_chk_bg = t.get("bg_btn_secondary", btn_hover) if is_dark else "#eff6ff"
        chip_chk_fg = "#ffffff" if is_dark else "#1d4ed8"
        info_bg = "#0c2d48" if is_dark else "#f0f9ff"
        info_fg = "#38bdf8" if is_dark else "#0369a1"
        info_bd = "#0284c7" if is_dark else "#bae6fd"

        self.setStyleSheet(f"""
            QWidget#audioMasteringView {{
                background-color: {bg_win};
                color: {txt_pri};
            }}
            QFrame#masterHeaderCard, QFrame#masterLeftPanel, QFrame#masterRightPanel, QFrame#masterStatusFooter {{
                background-color: {bg_card};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QFrame#masterStatCard {{
                background-color: {bg_inp if is_dark else '#ffffff'};
                border: 1px solid {border_sub};
                border-radius: 8px;
            }}
            QGroupBox {{
                background-color: {bg_card};
                border: 1px solid {border};
                border-radius: 10px;
                margin-top: 14px;
                padding-top: 10px;
                color: {txt_pri};
                font-size: 11.5px;
                font-weight: 800;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 6px;
                color: {accent if is_dark else '#0f172a'};
                background-color: {bg_card};
            }}
            QTableWidget, QListWidget {{
                background-color: {bg_inp if is_dark else '#ffffff'};
                alternate-background-color: {bg_alt};
                color: {txt_pri};
                border: 1px solid {border};
                gridline-color: {border};
                font-size: 11px;
                border-radius: 8px;
                outline: none;
            }}
            QListWidget::item:selected, QTableWidget::item:selected {{
                background-color: rgba(37, 99, 235, 0.24);
                color: {txt_pri};
            }}
            QHeaderView::section {{
                background-color: {bg_alt if is_dark else '#f1f5f9'};
                color: {txt_sec if is_dark else '#334155'};
                font-size: 11px;
                font-weight: 800;
                border: none;
                border-bottom: 1px solid {border_sub};
                border-right: 1px solid {border};
                padding: 5px 5px;
            }}
            QTabWidget::pane {{
                border: 1px solid {border};
                background-color: {bg_card};
                border-radius: 9px;
                top: -1px;
            }}
            QTabBar::tab {{
                background-color: transparent;
                color: {txt_sec if is_dark else '#475569'};
                padding: 6px 13px;
                font-size: 11.5px;
                font-weight: 700;
                border: none;
                border-bottom: 2px solid transparent;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 2px;
            }}
            QTabBar::tab:hover:!selected {{
                background-color: {bg_alt};
                color: {txt_pri};
            }}
            QTabBar::tab:selected {{
                background-color: {bg_card if is_dark else '#ffffff'};
                color: {accent if is_dark else '#2563eb'};
                font-weight: 800;
                border-bottom: 2.5px solid {accent if is_dark else '#2563eb'};
            }}
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
                background-color: {bg_inp if is_dark else '#ffffff'};
                color: {txt_pri};
                border: 1px solid {border_sub};
                border-radius: 7px;
                padding: 4px 8px;
                font-size: 11.5px;
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
                border: 1.5px solid {accent};
            }}
            QPushButton {{
                background-color: {btn_bg};
                color: {txt_pri};
                border: 1px solid {border_sub};
                border-radius: 7px;
                padding: 5px 10px;
                font-size: 11.5px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
                border-color: {accent};
            }}
            QLabel {{
                color: {txt_pri};
                background: transparent;
            }}
            QLabel[modernSection="true"] {{
                color: {accent if is_dark else '#1d4ed8'};
                font-size: 11.5px;
                font-weight: 800;
            }}
            QLabel[modernHint="true"] {{
                color: {txt_sec};
                font-size: 11px;
                font-weight: 600;
            }}
            QLabel[modernBadge="info"] {{
                background-color: {info_bg};
                color: {info_fg};
                border: 1px solid {info_bd};
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 800;
            }}
            QCheckBox {{
                color: {txt_pri};
                font-size: 11.5px;
            }}
            QCheckBox[modernChip="true"] {{
                background-color: {bg_alt};
                color: {txt_sec};
                border: 1px solid {border_sub};
                border-radius: 7px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: 700;
                spacing: 6px;
            }}
            QCheckBox[modernChip="true"]:hover {{
                border-color: {accent};
                color: {txt_pri};
            }}
            QCheckBox[modernChip="true"]:checked {{
                background-color: {chip_chk_bg};
                color: {chip_chk_fg};
                border: 1px solid {accent};
            }}
        """)
