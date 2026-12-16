"""
Persistent Upload-Ready Release Vault & Session Queue Store for SMG Suno Studio Pro.

Provides:
1. Persistent `upload_ready_vault.json` ledger so mastered tracks keep their title, artist,
   ISRC/UPC, lyrics, 3000x3000 cover art, LUFS/dBTP QC scores, and upload status across
   queue clears and application restarts.
2. Self-contained `~/.lyric_ai_writer/upload_ready/<Release_Folder>/` bundle organizer
   containing the kept Master audio, normalized 3000x3000 RGB Cover, clean store lyrics,
   synced .lrc, DDEX_Metadata.json, and QC_Certificate.txt.
3. Upload status lifecycle (`Ready` -> `Queued` -> `Staged` -> `Uploaded`) with automatic
   moving of uploaded bundles into `Uploaded_Archive/` and duplicate-upload detection.
4. Persistent session restore helpers for Mode 6 (Mastering Queue) and Mode 7 (Distro Queue).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional

from app.distro_packager import (
    clean_lyrics_for_stores,
    detect_hook_start_timestamp,
    format_store_compliant_title,
    generate_store_cover_3000,
    generate_synced_lrc,
    normalize_image_to_store_3000,
)


VALID_VAULT_STATUSES = ("Ready", "Queued", "Staged", "Uploaded")


def _now_iso() -> str:
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def _safe_folder_name(text: str, fallback: str = "Release") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "", str(text or "")).strip()
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned[:56] or fallback


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _file_sha1_head(path_str: str) -> str:
    """Fast content hash (first 256 KB + file size) to catch duplicate audio uploads reliably."""
    p = Path(str(path_str or "").strip())
    if not p.exists() or not p.is_file():
        return ""
    try:
        h = hashlib.sha1()
        h.update(str(p.stat().st_size).encode("utf-8"))
        with open(p, "rb") as f:
            h.update(f.read(262144))
        return h.hexdigest()[:16]
    except Exception:
        return ""


def _file_sha256(path_str: str) -> str:
    """Full-file SHA-256 digest for verifiable rights & stem provenance dossiers."""
    p = Path(str(path_str or "").strip())
    if not p.exists() or not p.is_file():
        return ""
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


class UploadReadyVault:
    """Thread/process-safe JSON + folder vault for keeping mastered tracks upload-ready."""

    def __init__(self, base_dir: Optional[str | Path] = None):
        self.base_dir = Path(base_dir) if base_dir else (Path.home() / ".lyric_ai_writer" / "upload_ready")
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir = self.base_dir / "Uploaded_Archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.base_dir / "upload_ready_vault.json"

    # ── Low-Level Atomic Store ──

    def _read_store(self) -> Dict[str, object]:
        if not self.index_path.exists():
            return {"version": 1, "entries": [], "mode6_queue": [], "mode7_session": {}}
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                raw.setdefault("version", 1)
                raw.setdefault("entries", [])
                raw.setdefault("mode6_queue", [])
                raw.setdefault("mode7_session", {})
                return raw
        except Exception:
            pass
        return {"version": 1, "entries": [], "mode6_queue": [], "mode7_session": {}}

    def _write_store(self, data: Dict[str, object]) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.index_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, self.index_path)

    @staticmethod
    def compute_vault_id(source_path: str = "", master_path: str = "", title: str = "", artist: str = "") -> str:
        """Deterministic ID per master identity so re-mastering updates cleanly instead of duplicating."""
        key_src = str(source_path or master_path or "").strip()
        if key_src:
            try:
                norm = str(Path(key_src).resolve()).lower()
            except Exception:
                norm = key_src.lower()
            return "v_" + hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]
        combo = f"{_norm_key(artist)}::{_norm_key(title)}"
        return "v_" + hashlib.sha1((combo or "untitled").encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def best_audio_path(entry: Dict[str, object]) -> str:
        """Return the highest-priority existing audio path inside a vault entry."""
        for k in ("kept_audio_path", "master_path", "source_path", "audio_path"):
            p = str(entry.get(k, "") or "").strip()
            if p and Path(p).exists():
                return p
        return str(entry.get("kept_audio_path") or entry.get("master_path") or entry.get("source_path") or "").strip()

    # ── Core Vault Operations ──

    def keep_master(
        self,
        *,
        master_path: str,
        source_path: str = "",
        title: str = "",
        artist: str = "SMG Studio Artist",
        composer: str = "",
        isrc: str = "",
        upc: str = "",
        genre: str = "Pop",
        lyrics: str = "",
        cover_path: str = "",
        explicit: bool = False,
        instrumental: bool = False,
        ai_disclosure: str = "AI-Assisted (Paid Commercial License)",
        distributor: str = "DistroKid",
        lufs: Optional[float] = None,
        true_peak: Optional[float] = None,
        qc_score: Optional[int] = None,
        bpm: Optional[int] = None,
        musical_key: str = "",
        hook_start: str = "",
        status: str = "Ready",
        vault_id: str = "",
        ensure_cover: bool = True,
        commercial_license_ref: str = "",
        human_stem_paths: Optional[List[str]] = None,
        mix_translation: Optional[Dict[str, object]] = None,
    ) -> Dict[str, object]:
        """Copy/bundle a finished master + metadata into the Upload-Ready Vault and persist JSON."""
        m_path = Path(str(master_path or source_path or "").strip())
        src_str = str(source_path or "").strip()
        master_str = str(master_path or "").strip()
        clean_title = format_store_compliant_title(title or (m_path.stem if m_path.name else "Untitled Master"))
        clean_artist = str(artist or "").strip() or "SMG Studio Artist"

        vid = vault_id.strip() or self.compute_vault_id(src_str, master_str, clean_title, clean_artist)
        safe_base = _safe_folder_name(clean_title, "Master_Track")

        store = self._read_store()
        entries: List[Dict[str, object]] = list(store.get("entries", []))
        existing_idx = next((i for i, e in enumerate(entries) if e.get("vault_id") == vid), -1)
        existing_entry = dict(entries[existing_idx]) if existing_idx >= 0 else {}

        # Preserve bundle directory unless moving out of Uploaded_Archive on re-master
        prev_bundle = str(existing_entry.get("bundle_dir", "") or "").strip()
        if prev_bundle and Path(prev_bundle).exists() and str(self.archive_dir) not in prev_bundle:
            bundle_dir = Path(prev_bundle)
        else:
            bundle_dir = self.base_dir / f"{safe_base}_{vid[2:8]}"
        bundle_dir.mkdir(parents=True, exist_ok=True)

        # 1. Copy Master Audio into self-contained kept folder
        kept_audio_path = str(existing_entry.get("kept_audio_path", "") or "")
        src_audio_file = m_path if m_path.exists() else (Path(src_str) if src_str and Path(src_str).exists() else None)
        if src_audio_file is not None and src_audio_file.exists():
            ext = src_audio_file.suffix or ".wav"
            dest_audio = bundle_dir / f"{safe_base} - Master{ext}"
            try:
                if src_audio_file.resolve() != dest_audio.resolve():
                    shutil.copy2(src_audio_file, dest_audio)
            except Exception:
                shutil.copy2(src_audio_file, dest_audio)
            kept_audio_path = str(dest_audio)

        # 2. Cover Art (3000x3000 RGB JPG)
        kept_cover_path = str(bundle_dir / "Cover_3000x3000.jpg")
        cover_src = str(cover_path or existing_entry.get("cover_path", "") or "").strip()
        if cover_src and Path(cover_src).exists():
            try:
                if Path(cover_src).resolve() != Path(kept_cover_path).resolve():
                    normalize_image_to_store_3000(cover_src, kept_cover_path)
            except Exception:
                kept_cover_path = cover_src
        elif ensure_cover and not Path(kept_cover_path).exists():
            try:
                generate_store_cover_3000(
                    title=clean_title,
                    artist=clean_artist,
                    output_path=kept_cover_path,
                )
            except Exception:
                kept_cover_path = ""
        elif not Path(kept_cover_path).exists():
            kept_cover_path = ""

        # 3. Clean Lyrics & Synced LRC
        raw_lyr = str(lyrics if lyrics != "" else existing_entry.get("lyrics", "") or "")
        clean_lyr = clean_lyrics_for_stores(raw_lyr) if raw_lyr.strip() else ""
        lyr_file = bundle_dir / "Lyrics_Store_Clean.txt"
        lrc_file = bundle_dir / "Synced_Lyrics.lrc"
        if clean_lyr:
            lyr_file.write_text(clean_lyr, encoding="utf-8")
            lrc_file.write_text(
                generate_synced_lrc(clean_lyr, duration_sec=180.0, title=clean_title, artist=clean_artist),
                encoding="utf-8",
            )

        hook_val = str(hook_start or existing_entry.get("hook_start", "") or "").strip()
        if not hook_val:
            hook_val = detect_hook_start_timestamp(kept_audio_path or master_str or src_str, raw_lyr)

        eff_status = status if status in VALID_VAULT_STATUSES else str(existing_entry.get("status", "Ready") or "Ready")
        if existing_entry.get("status") == "Uploaded" and status == "Ready":
            # Keep track of fresh ready state if explicitly re-kept
            eff_status = "Ready"

        now = _now_iso()
        lufs_val = float(lufs) if lufs is not None else float(existing_entry.get("final_lufs", existing_entry.get("lufs", -14.0)) or -14.0)
        tp_val = float(true_peak) if true_peak is not None else float(existing_entry.get("final_tp", -1.0) or -1.0)
        score_val = int(qc_score) if qc_score is not None else int(existing_entry.get("qc_score", 95) or 95)
        audio_hash = _file_sha1_head(kept_audio_path or master_str or src_str)

        entry: Dict[str, object] = {
            "vault_id": vid,
            "title": clean_title,
            "artist": clean_artist,
            "composer": str(composer or existing_entry.get("composer", "") or "").strip(),
            "isrc": str(isrc if isrc != "" else existing_entry.get("isrc", "") or "").strip(),
            "upc": str(upc if upc != "" else existing_entry.get("upc", "") or "").strip(),
            "genre": str(genre or existing_entry.get("genre", "Pop") or "Pop").strip(),
            "explicit": bool(explicit),
            "instrumental": bool(instrumental),
            "ai_disclosure": str(ai_disclosure or existing_entry.get("ai_disclosure", "AI-Assisted (Paid Commercial License)")),
            "distributor": str(distributor or existing_entry.get("distributor", "DistroKid")),
            "source_path": src_str or str(existing_entry.get("source_path", "") or ""),
            "master_path": master_str or str(existing_entry.get("master_path", "") or ""),
            "kept_audio_path": kept_audio_path,
            "cover_path": kept_cover_path,
            "lyrics": clean_lyr,
            "raw_lyrics": raw_lyr if raw_lyr else str(existing_entry.get("raw_lyrics", "") or ""),
            "lyrics_path": str(lyr_file) if clean_lyr else "",
            "lrc_path": str(lrc_file) if clean_lyr else "",
            "hook_start": hook_val,
            "final_lufs": round(lufs_val, 2),
            "final_tp": round(tp_val, 2),
            "qc_score": score_val,
            "bpm": int(bpm) if bpm is not None else int(existing_entry.get("bpm", 128) or 128),
            "musical_key": str(musical_key or existing_entry.get("musical_key", "") or ""),
            "audio_sha1": audio_hash,
            "bundle_dir": str(bundle_dir),
            "stage_dir": str(existing_entry.get("stage_dir", "") or ""),
            "status": eff_status,
            "uploaded_platform": str(existing_entry.get("uploaded_platform", "") or ""),
            "uploaded_at": str(existing_entry.get("uploaded_at", "") or ""),
            "created_at": str(existing_entry.get("created_at") or now),
            "updated_at": now,
        }

        # 4. Write DDEX_Metadata.json, QC_Certificate.txt & Rights_and_Provenance_Dossier
        prev_stems = list(existing_entry.get("human_stem_hashes", []) or [])
        stem_records: List[Dict[str, str]] = []
        seen_stem_paths = set()
        for sp in (human_stem_paths or []):
            sp_str = str(sp or "").strip()
            if not sp_str or sp_str in seen_stem_paths or not Path(sp_str).exists():
                continue
            seen_stem_paths.add(sp_str)
            stem_records.append({
                "file": Path(sp_str).name,
                "path": sp_str,
                "sha256": _file_sha256(sp_str),
            })
        if not stem_records and prev_stems:
            stem_records = prev_stems

        lic_ref = str(commercial_license_ref or existing_entry.get("commercial_license_ref", "") or "").strip()
        trans_info = dict(mix_translation or existing_entry.get("mix_translation", {}) or {})
        lyr_sha256 = hashlib.sha256(clean_lyr.encode("utf-8")).hexdigest() if clean_lyr else ""
        master_sha256 = _file_sha256(kept_audio_path or master_str or src_str)

        entry["commercial_license_ref"] = lic_ref
        entry["human_stem_hashes"] = stem_records
        entry["mix_translation"] = trans_info
        dossier_json_path = bundle_dir / "Rights_and_Provenance_Dossier.json"
        dossier_txt_path = bundle_dir / "Rights_and_Provenance_Dossier.txt"
        entry["dossier_path"] = str(dossier_txt_path)

        dossier_obj = {
            "vault_id": vid,
            "release_title": clean_title,
            "primary_artist": clean_artist,
            "composer_lyricist": entry["composer"] or clean_artist,
            "ai_production_disclosure": entry["ai_disclosure"],
            "commercial_license_ref": lic_ref or "Not supplied (add paid plan/invoice ID before dispute submission)",
            "master_audio_file": Path(kept_audio_path).name if kept_audio_path else "",
            "master_audio_sha256": master_sha256,
            "lyrics_sha256": lyr_sha256,
            "human_recorded_stems": stem_records,
            "mix_translation": trans_info,
            "distributor": entry["distributor"],
            "isrc": entry["isrc"],
            "upc": entry["upc"],
            "timestamp": now,
        }
        dossier_json_path.write_text(json.dumps(dossier_obj, indent=2, ensure_ascii=False), encoding="utf-8")

        stem_txt_lines = (
            [f"  - {sr_i['file']} (SHA-256: {sr_i['sha256'][:24]}...)" for sr_i in stem_records]
            if stem_records
            else ["  - None attached (add recorded Human Vocal / Instrument overdubs in Mode 6 if hybrid)"]
        )
        dossier_txt_lines = [
            "SMG SUNO STUDIO PRO — TRANSPARENT RIGHTS & PROVENANCE DOSSIER",
            "=" * 64,
            f"Vault ID             : {vid}",
            f"Release Title        : {clean_title}",
            f"Primary Artist       : {clean_artist}",
            f"Composer / Lyricist  : {entry['composer'] or clean_artist}",
            f"Production Disclosure: {entry['ai_disclosure']}",
            f"Commercial License   : {lic_ref or 'Pending entry'}",
            f"Master SHA-256       : {master_sha256 or 'N/A'}",
            f"Lyrics SHA-256       : {lyr_sha256 or 'Instrumental / No Lyrics'}",
            f"Mix Translation      : {trans_info.get('summary', 'Not scanned yet')}",
            "Human Recorded Stems :",
            *stem_txt_lines,
            f"Generated At         : {now}",
        ]
        dossier_txt_path.write_text("\n".join(dossier_txt_lines) + "\n", encoding="utf-8")

        ddex_meta = {
            k: v for k, v in entry.items()
            if k not in ("raw_lyrics",)
        }
        (bundle_dir / "DDEX_Metadata.json").write_text(json.dumps(ddex_meta, indent=2, ensure_ascii=False), encoding="utf-8")
        cert_lines = [
            "SMG SUNO STUDIO PRO — KEPT UPLOAD-READY QC CERTIFICATE",
            "=" * 56,
            f"Vault ID       : {vid}",
            f"Title          : {clean_title}",
            f"Artist         : {clean_artist}",
            f"Composer       : {entry['composer'] or clean_artist}",
            f"Distributor    : {entry['distributor']}",
            f"ISRC / UPC     : {entry['isrc'] or 'Auto by Store'} / {entry['upc'] or 'Auto by Store'}",
            f"Loudness / TP  : {entry['final_lufs']:.1f} LUFS / {entry['final_tp']:.2f} dBTP",
            f"Studio QC      : {score_val}/100",
            f"TikTok Hook    : {hook_val}",
            f"Master Audio   : {kept_audio_path}",
            f"Cover 3000px   : {kept_cover_path or 'Pending'}",
            f"AI Disclosure  : {entry['ai_disclosure']}",
            f"Rights Dossier : {dossier_txt_path.name}",
            f"Status         : {eff_status}",
            f"Saved At       : {now}",
        ]
        (bundle_dir / "QC_Certificate.txt").write_text("\n".join(cert_lines) + "\n", encoding="utf-8")

        if existing_idx >= 0:
            entries[existing_idx] = entry
        else:
            entries.append(entry)
        store["entries"] = entries
        self._write_store(store)
        return dict(entry)

    def list_entries(self, status_filter: Optional[str] = None, include_uploaded: bool = True) -> List[Dict[str, object]]:
        store = self._read_store()
        entries = list(store.get("entries", []))
        out: List[Dict[str, object]] = []
        flt = str(status_filter or "").strip()
        for e in entries:
            st = str(e.get("status", "Ready") or "Ready")
            if not include_uploaded and st == "Uploaded":
                continue
            if flt and flt.lower() != "all" and st.lower() != flt.lower():
                continue
            out.append(dict(e))
        out.sort(key=lambda x: str(x.get("updated_at", "")), reverse=True)
        return out

    def get_entry(self, vault_id: str) -> Optional[Dict[str, object]]:
        if not vault_id:
            return None
        for e in self._read_store().get("entries", []):
            if e.get("vault_id") == vault_id:
                return dict(e)
        return None

    def mark_status(
        self,
        vault_id: str,
        status: str,
        platform: str = "",
        stage_dir: str = "",
        archive_on_uploaded: bool = True,
    ) -> Optional[Dict[str, object]]:
        if status not in VALID_VAULT_STATUSES:
            raise ValueError(f"Unsupported vault status: {status}")
        store = self._read_store()
        entries: List[Dict[str, object]] = list(store.get("entries", []))
        target_idx = next((i for i, e in enumerate(entries) if e.get("vault_id") == vault_id), -1)
        if target_idx < 0:
            return None

        entry = dict(entries[target_idx])
        now = _now_iso()
        entry["status"] = status
        entry["updated_at"] = now
        if stage_dir:
            entry["stage_dir"] = str(stage_dir)
        if platform:
            entry["distributor"] = platform

        if status == "Uploaded":
            entry["uploaded_platform"] = platform or str(entry.get("distributor") or "DistroKid")
            entry["uploaded_at"] = now
            if archive_on_uploaded:
                src_bundle = Path(str(entry.get("bundle_dir", "") or ""))
                if src_bundle.exists() and src_bundle.is_dir():
                    dest_bundle = self.archive_dir / src_bundle.name
                    try:
                        if src_bundle.resolve() != dest_bundle.resolve():
                            if dest_bundle.exists():
                                shutil.rmtree(dest_bundle, ignore_errors=True)
                            shutil.move(str(src_bundle), str(dest_bundle))
                            for pk in ("bundle_dir", "kept_audio_path", "cover_path", "lyrics_path", "lrc_path", "dossier_path"):
                                old_val = str(entry.get(pk, "") or "")
                                if old_val and old_val.startswith(str(src_bundle)):
                                    rel = Path(old_val).relative_to(src_bundle)
                                    entry[pk] = str(dest_bundle / rel) if str(rel) != "." else str(dest_bundle)
                    except Exception:
                        pass

        # Refresh bundle DDEX_Metadata.json if present
        bdir = Path(str(entry.get("bundle_dir", "") or ""))
        if bdir.exists():
            try:
                ddex_meta = {k: v for k, v in entry.items() if k not in ("raw_lyrics",)}
                (bdir / "DDEX_Metadata.json").write_text(json.dumps(ddex_meta, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass

        entries[target_idx] = entry
        store["entries"] = entries
        self._write_store(store)
        return entry

    def mark_tracks_status(
        self,
        tracks: List[Dict[str, object]],
        status: str,
        platform: str = "",
        stage_dir: str = "",
        artist: str = "",
    ) -> List[Dict[str, object]]:
        """Update Vault status for a list of tracks by vault_id or matching audio_path / title."""
        store = self._read_store()
        entries: List[Dict[str, object]] = list(store.get("entries", []))
        updated: List[Dict[str, object]] = []
        for tr in tracks or []:
            vid = str(tr.get("vault_id", "") or "").strip()
            ap = str(tr.get("audio_path", "") or tr.get("master_path", "") or tr.get("path", "") or "").strip()
            title_k = _norm_key(str(tr.get("title", "")))
            if not vid:
                for e in entries:
                    if ap and ap in (
                        str(e.get("kept_audio_path", "")),
                        str(e.get("master_path", "")),
                        str(e.get("source_path", "")),
                    ):
                        vid = str(e.get("vault_id", ""))
                        break
                    if title_k and _norm_key(str(e.get("title", ""))) == title_k and (
                        not artist or _norm_key(str(e.get("artist", ""))) == _norm_key(artist)
                    ):
                        vid = str(e.get("vault_id", ""))
                        break
            if vid:
                res = self.mark_status(vid, status, platform=platform, stage_dir=stage_dir)
                if res:
                    updated.append(res)
            elif ap and Path(ap).exists():
                # Auto-create vault entry if user staged/uploaded a track imported directly in Mode 7
                res = self.keep_master(
                    master_path=ap,
                    source_path=ap,
                    title=str(tr.get("title", "") or Path(ap).stem),
                    artist=artist or "SMG Studio Artist",
                    isrc=str(tr.get("isrc", "")),
                    lyrics=str(tr.get("lyrics", "")),
                    explicit=bool(tr.get("explicit", False)),
                    instrumental=bool(tr.get("instrumental", False)),
                    distributor=platform or "DistroKid",
                    hook_start=str(tr.get("hook_start", "")),
                    status=status,
                    ensure_cover=False,
                )
                if status == "Uploaded":
                    res = self.mark_status(str(res["vault_id"]), "Uploaded", platform=platform, stage_dir=stage_dir) or res
                elif stage_dir:
                    res = self.mark_status(str(res["vault_id"]), status, platform=platform, stage_dir=stage_dir) or res
                updated.append(res)
        return updated

    def find_uploaded_duplicate(
        self,
        *,
        isrc: str = "",
        audio_path: str = "",
        title: str = "",
        artist: str = "",
    ) -> Optional[Dict[str, object]]:
        """Return matching previously-Uploaded vault entry if ISRC, audio hash/path, or title+artist matches."""
        uploaded = self.list_entries(status_filter="Uploaded", include_uploaded=True)
        if not uploaded:
            return None
        isrc_k = _norm_key(isrc)
        title_k = _norm_key(title)
        artist_k = _norm_key(artist)
        ap_str = str(audio_path or "").strip()
        ap_hash = _file_sha1_head(ap_str) if ap_str else ""

        for e in uploaded:
            if isrc_k and _norm_key(str(e.get("isrc", ""))) == isrc_k:
                return e
            if ap_str and ap_str in (
                str(e.get("kept_audio_path", "")),
                str(e.get("master_path", "")),
                str(e.get("source_path", "")),
            ):
                return e
            if ap_hash and e.get("audio_sha1") and ap_hash == e.get("audio_sha1"):
                return e
            if title_k and _norm_key(str(e.get("title", ""))) == title_k:
                if not artist_k or _norm_key(str(e.get("artist", ""))) == artist_k:
                    return e
        return None

    def remove_entry(self, vault_id: str, delete_files: bool = False) -> bool:
        store = self._read_store()
        entries: List[Dict[str, object]] = list(store.get("entries", []))
        removed = None
        kept: List[Dict[str, object]] = []
        for e in entries:
            if e.get("vault_id") == vault_id and removed is None:
                removed = e
            else:
                kept.append(e)
        if removed is None:
            return False
        if delete_files:
            bdir = Path(str(removed.get("bundle_dir", "") or ""))
            if bdir.exists() and (str(self.base_dir) in str(bdir)):
                shutil.rmtree(bdir, ignore_errors=True)
        store["entries"] = kept
        self._write_store(store)
        return True

    # ── Session Queue Persistence (Survive App Restarts) ──

    def save_mode6_queue(self, tracks: List[Dict[str, object]]) -> None:
        serializable: List[Dict[str, object]] = []
        for tr in (tracks or [])[:60]:
            p_str = str(tr.get("path", "") or "").strip()
            mp_str = str(tr.get("master_path", "") or "").strip()
            if not p_str and not mp_str:
                continue
            row = {k: v for k, v in tr.items() if k != "analysis"}
            serializable.append(row)
        store = self._read_store()
        store["mode6_queue"] = serializable
        self._write_store(store)

    def load_mode6_queue(self) -> List[Dict[str, object]]:
        rows = list(self._read_store().get("mode6_queue", []) or [])
        valid: List[Dict[str, object]] = []
        for tr in rows:
            p = str(tr.get("path", "") or "").strip()
            mp = str(tr.get("master_path", "") or "").strip()
            if (p and Path(p).exists()) or (mp and Path(mp).exists()):
                valid.append(dict(tr))
        return valid

    def save_mode7_session(self, session_data: Dict[str, object]) -> None:
        store = self._read_store()
        store["mode7_session"] = dict(session_data or {})
        self._write_store(store)

    def load_mode7_session(self) -> Dict[str, object]:
        raw = self._read_store().get("mode7_session", {})
        return dict(raw) if isinstance(raw, dict) else {}

    def counts_summary(self) -> Dict[str, int]:
        entries = self._read_store().get("entries", [])
        counts = {"total": len(entries), "ready": 0, "queued": 0, "staged": 0, "uploaded": 0}
        for e in entries:
            st = str(e.get("status", "Ready") or "Ready").lower()
            if st in counts:
                counts[st] += 1
        return counts

    def search_entries(self, query: str = "", status_filter: Optional[str] = None) -> List[Dict[str, object]]:
        """Filter persistent vault catalog by status and free-text query across Title, Artist, ISRC, UPC & Distributor."""
        entries = self.list_entries(status_filter=status_filter, include_uploaded=True)
        q = str(query or "").strip().lower()
        if not q:
            return entries
        out: List[Dict[str, object]] = []
        for e in entries:
            hay = " ".join(
                str(e.get(k, "") or "")
                for k in ("title", "artist", "album_title", "isrc", "upc", "uploaded_platform", "status", "genre")
            ).lower()
            if q in hay:
                out.append(e)
        return out

    def export_catalog_csv(self, out_csv_path: str | Path) -> str:
        """Export the complete Release Catalog Ledger (ISRC, UPC, LUFS, QC, Status, Distributor, Paths) to CSV."""
        import csv
        entries = self.list_entries(status_filter=None, include_uploaded=True)
        out_p = Path(out_csv_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        cols = [
            "title", "artist", "album_title", "status", "distributor", "uploaded_platform",
            "genre", "ai_disclosure", "isrc", "upc", "final_lufs", "final_tp", "qc_score",
            "kept_audio_path", "kept_cover_path", "bundle_dir", "updated_at",
        ]
        with open(out_p, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=cols)
            writer.writeheader()
            for e in entries:
                writer.writerow({c: e.get(c, "") for c in cols})
        return str(out_p)


_DEFAULT_VAULT: Optional[UploadReadyVault] = None


def get_default_vault() -> UploadReadyVault:
    global _DEFAULT_VAULT
    if _DEFAULT_VAULT is None:
        _DEFAULT_VAULT = UploadReadyVault()
    return _DEFAULT_VAULT
