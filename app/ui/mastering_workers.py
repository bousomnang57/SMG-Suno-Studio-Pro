"""
SMG Suno Studio Pro — Mode 6 Background QThread Mastering & Voice Workers.
Extracted from `app/ui/audio_mastering_view.py` for clean modular architecture.
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import QThread, pyqtSignal

from app.audio_mastering_engine import (
    AudioMasteringEngine,
    DETECTION_EVASION_PARAM_KEYS,
    DISTRIBUTOR_SPECS,
    FL_EDITION_PROFILES,
    NEW_VOICE_REPLACE_CHAIN_NAME,
)
from app.fl_deep_mastering_dsp import EMPHASIS_LIMITER_MODES
from app.voice_replacer_engine import VoiceReplacerEngine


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
            ai_p["de_harsh_amount"] = min(int(ai_p.get("de_harsh_amount", 46)), 50)
            ai_p["de_box_amount"] = min(int(ai_p.get("de_box_amount", 42)), 46)
            ai_p["human_voice_de_metallic"] = max(54, min(int(ai_p.get("human_voice_de_metallic", 58)), 62))
            ai_p["de_esser_amount"] = max(int(ai_p.get("de_esser_amount", 52)), 58)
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
        eff_chain_name = fl_chain_name
        if already_new_voice and (
            not eff_chain_name
            or any(k in eff_chain_name for k in ("Suno v6 Pro", "Deep Human Bypass", "FL Studio Producer"))
        ):
            eff_chain_name = NEW_VOICE_REPLACE_CHAIN_NAME
        if eff_chain_name:
            p = BatchMasterPoolWorker.apply_fl_chain_overlay(p, eff_chain_name, genre=str(rec.get("genre", "")))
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
        already_nv = bool(job.get("already_voice_replaced", False)) or in_path.endswith(("_NewVoice_24bit.wav", "_HumanHybrid_Mix_24bit.wav"))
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
                chorus_harmony_pct=float(nv_cfg.get("chorus_harmony_pct", 0.0)),
                ref_timbre_path=str(nv_cfg.get("ref_timbre_path", "")),
                ref_timbre_pct=float(nv_cfg.get("ref_timbre_pct", 65.0)),
                replace_range_mode=str(nv_cfg.get("replace_range_mode", "full")),
                use_stem_cache=bool(nv_cfg.get("use_stem_cache", True)),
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
    """Background worker for 1-Click Vocal Stem Split, 10s Chorus A/B Preview, New Voice Conversion & Studio Re-Mix."""
    progress_updated = pyqtSignal(int, str)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, input_path: str, out_dir: str, cfg: dict, split_only: bool = False, preview_only: bool = False):
        super().__init__()
        self.input_path = input_path
        self.out_dir = out_dir
        self.cfg = dict(cfg or {})
        self.split_only = bool(split_only)
        self.preview_only = bool(preview_only)

    def run(self):
        try:
            cb = lambda pct, msg: self.progress_updated.emit(pct, msg)
            if self.split_only:
                work_dir = Path(self.out_dir) / f"{Path(self.input_path).stem}_VoiceStudio"
                stems = VoiceReplacerEngine.separate_vocals_and_instrumental(
                    self.input_path,
                    work_dir,
                    prefer_demucs=True,
                    use_cache=bool(self.cfg.get("use_stem_cache", True)),
                    progress_callback=cb,
                )
                self.completed.emit({"split_only": True, **stems})
                return

            if self.preview_only:
                res = VoiceReplacerEngine.render_10s_chorus_preview(
                    input_path=self.input_path,
                    out_dir=self.out_dir,
                    cfg=self.cfg,
                    window_sec=10.0,
                    progress_callback=cb,
                )
                res["split_only"] = False
                self.completed.emit(res)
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
                chorus_harmony_pct=float(self.cfg.get("chorus_harmony_pct", 0.0)),
                ref_timbre_path=str(self.cfg.get("ref_timbre_path", "")),
                ref_timbre_pct=float(self.cfg.get("ref_timbre_pct", 65.0)),
                replace_range_mode=str(self.cfg.get("replace_range_mode", "full")),
                region_start_sec=float(self.cfg.get("region_start_sec", 0.0)),
                region_end_sec=float(self.cfg.get("region_end_sec", 0.0)),
                use_stem_cache=bool(self.cfg.get("use_stem_cache", True)),
                progress_callback=cb,
            )
            res["split_only"] = False
            res["preview_only"] = False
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
        room_blend_pct: float = 18.0,
        vocal_pocket_duck_pct: float = 55.0,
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
        self.room_blend_pct = room_blend_pct
        self.vocal_pocket_duck_pct = vocal_pocket_duck_pct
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
                    room_blend_pct=self.room_blend_pct,
                    vocal_pocket_duck_pct=self.vocal_pocket_duck_pct,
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
                    room_blend_pct=self.room_blend_pct,
                    vocal_pocket_duck_pct=self.vocal_pocket_duck_pct,
                    metadata=self.metadata,
                )
            self.mix_completed.emit(res)
        except Exception as e:
            self.mix_failed.emit(str(e))
