"""
SMG Suno Studio Pro — Release AI-Assistance Disclosure, Per-Distributor Policy
Checklist & Timestamped Human Authorship Log.

Helps independent artists declare AI involvement accurately across major
distributors (DistroKid, TuneCore, CD Baby, Believe/AWAL, Spotify, Apple Music,
Deezer, YouTube Content ID) and maintain a verifiable, timestamped record of
genuine human creative contributions (lyrics, vocal takes, live overdubs,
DAW mixing/mastering, cover design) for copyright & distributor reviews.
"""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional


AI_DISCLOSURE_LEVELS: List[str] = [
    "AI-Assisted (Paid Commercial License)",
    "Human Vocal + AI Instrumental (Hybrid)",
    "Human Lyrics + AI Demo / Arrangement (Hybrid)",
    "100% Human Recorded (Original Master)",
    "Fully AI-Generated (Disclosed)",
]

HUMAN_CONTRIBUTION_ROLES: List[str] = [
    "Original Lyrics Authored",
    "Lead Vocal Recorded (Human Microphone Take)",
    "Backing Vocals / Harmonies Recorded",
    "Live Instrument Overdub (Guitar / Keys / Bass / Drums)",
    "DAW Arrangement / MIDI Programming",
    "Human Mixing & Mastering",
    "Original Cover Art / Photography",
]

YOUTUBE_MONETIZATION_CHANNELS: List[Dict[str, object]] = [
    {"name": "YouTube (Audio)", "kind": "art_track", "requires_pure_human": False, "requires_composition": False, "note": "YouTube Music / Art Track streaming"},
    {"name": "YouTube (Red)", "kind": "premium", "requires_pure_human": False, "requires_composition": False, "note": "YouTube Premium listener stream share"},
    {"name": "YouTube (Ads)", "kind": "ads", "requires_pure_human": False, "requires_composition": False, "note": "Art Track / Channel YPP ad share (with honest disclosure)"},
    {"name": "Youtube Shorts", "kind": "shorts", "requires_pure_human": False, "requires_composition": False, "note": "YouTube Shorts Audio Library usage"},
    {"name": "YouTube (Ads) - Composition", "kind": "composition", "requires_pure_human": False, "requires_composition": True, "note": "Publishing share on ad-supported plays"},
    {"name": "YouTube (Red) - Composition", "kind": "composition", "requires_pure_human": False, "requires_composition": True, "note": "Publishing share on YouTube Premium plays"},
    {"name": "Youtube Shorts Composition", "kind": "composition", "requires_pure_human": False, "requires_composition": True, "note": "Publishing share on Shorts creations"},
    {"name": "YouTube (ContentID)", "kind": "content_id", "requires_pure_human": True, "requires_composition": False, "note": "Strict: requires 100% exclusive human-recorded master"},
    {"name": "YouTube (ContentID Red)", "kind": "content_id", "requires_pure_human": True, "requires_composition": False, "note": "Strict: requires 100% exclusive human-recorded master"},
    {"name": "Youtube Creator Music", "kind": "creator_music", "requires_pure_human": True, "requires_composition": False, "note": "Master licensing marketplace (exclusive human rights required)"},
    {"name": "Youtube Creator Music PUB", "kind": "creator_music_pub", "requires_pure_human": True, "requires_composition": True, "note": "Publishing rights on Creator Music syncs"},
]

DISTRIBUTOR_DISCLOSURE_POLICIES: Dict[str, Dict[str, object]] = {
    "DistroKid": {
        "accepts_ai_assisted": True,
        "content_id_allowed_for_ai": False,
        "summary": "Accepts AI-assisted tracks created under a paid commercial license; requires honest metadata and no voice/artist impersonation.",
        "checklist": [
            "Confirm you hold a paid commercial license covering the generated elements (e.g., Suno Pro/Premier).",
            "Do NOT enable YouTube Content ID or Social Media Pack monetization on AI-generated / hybrid audio.",
            "Do NOT impersonate real artists, living/deceased vocalists, or trademarked names in title or credits.",
            "Enter the real legal First & Last Name of the human lyricist/songwriter.",
        ],
    },
    "TuneCore": {
        "accepts_ai_assisted": True,
        "content_id_allowed_for_ai": False,
        "summary": "Permits AI-assisted releases when original human authorship is documented; may request stems/session proof during review.",
        "checklist": [
            "Keep your DAW project, raw dry human vocal takes, and lyric drafts archived in case A&R requests verification.",
            "Disable YouTube Content ID / Social Platforms monetization unless the recording is 100% exclusive human audio.",
            "Ensure release titles, artist names, and genre tags follow TuneCore style rules (no generic spam titles).",
        ],
    },
    "CD Baby": {
        "accepts_ai_assisted": True,
        "content_id_allowed_for_ai": False,
        "summary": "Allows AI-assisted music with commercial rights; strictly restricts Sync Licensing and YouTube Content ID to 100% human-owned works.",
        "checklist": [
            "Opt out of YouTube Content ID and Sync Licensing for any track containing AI-generated audio.",
            "Accurately credit human writers/performers and retain commercial license receipts.",
        ],
    },
    "Believe / AWAL / UnitedMasters": {
        "accepts_ai_assisted": True,
        "content_id_allowed_for_ai": False,
        "summary": "Strict editorial review; requires clear disclosure of AI tools and verifiable human creative ownership.",
        "checklist": [
            "Declare AI-assisted elements transparently in distributor intake questionnaires.",
            "Maintain timestamped authorship logs + 24-bit multi-track stems of human performances.",
            "Keep Content ID disabled unless 100% human-recorded and composed.",
        ],
    },
    "Spotify / Apple Music / Deezer": {
        "accepts_ai_assisted": True,
        "content_id_allowed_for_ai": False,
        "summary": "Streaming stores require accurate metadata/credits and penalize undisclosed spam, voice cloning, or fake artist impersonation.",
        "checklist": [
            "List accurate Performer and Producer credits (mandatory for Apple Music delivery).",
            "Use clean, human-edited lyrics without raw bracket cues or AI watermarks/artifacts in text.",
            "Avoid mass-uploading repetitive low-effort tracks (protects catalog against anti-spam filters).",
        ],
    },
    "YouTube Content ID / Meta Rights Manager": {
        "accepts_ai_assisted": False,
        "content_id_allowed_for_ai": False,
        "summary": "Exclusive rights only: tracks containing AI-generated audio or non-exclusive samples are NOT eligible for Content ID fingerprinting.",
        "checklist": [
            "Enable Content ID ONLY when 100% of audio (vocals + instruments + composition) is original human work.",
            "Uncheck Content ID for all Hybrid or AI-Assisted releases to prevent false claims and account termination.",
        ],
    },
}


class ReleaseDisclosureManager:
    """Builds AI-assistance disclosure records, policy evaluations, and timestamped human authorship logs."""

    @staticmethod
    def is_pure_human_disclosure(disclosure_label: str) -> bool:
        low = str(disclosure_label or "").strip().lower()
        return ("100% human" in low) and ("ai" not in low)

    @staticmethod
    def file_sha256(file_path: str | Path) -> str:
        p = Path(str(file_path or ""))
        if not str(file_path or "").strip() or not p.exists() or not p.is_file():
            return ""
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def text_sha256(text: str) -> str:
        clean = str(text or "").strip()
        if not clean:
            return ""
        return hashlib.sha256(clean.encode("utf-8")).hexdigest()

    @classmethod
    def create_contribution_entry(
        cls,
        role: str,
        contributor: str,
        notes: str = "",
        evidence_path: str = "",
        timestamp: Optional[str] = None,
    ) -> Dict[str, str]:
        """Creates a single timestamped human-authorship entry with optional file SHA-256."""
        ev = str(evidence_path or "").strip()
        return {
            "timestamp": timestamp or datetime.datetime.now().isoformat(timespec="seconds"),
            "role": str(role or "Original Lyrics Authored").strip(),
            "contributor": str(contributor or "Artist").strip(),
            "notes": str(notes or "").strip(),
            "evidence_file": Path(ev).name if ev else "",
            "evidence_path": ev,
            "evidence_sha256": cls.file_sha256(ev) if ev else "",
        }

    @classmethod
    def evaluate_distributor_compliance(
        cls,
        disclosure_label: str,
        distributor: str = "DistroKid",
        youtube_content_id: bool = False,
        license_ref: str = "",
        human_contributions: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, object]:
        """Evaluates release compliance against honest distributor AI disclosure policies."""
        pure_human = cls.is_pure_human_disclosure(disclosure_label)
        contribs = list(human_contributions or [])
        warnings: List[str] = []
        checks: List[Dict[str, object]] = []

        # 1. Explicit disclosure selected
        disc_ok = bool(str(disclosure_label or "").strip())
        checks.append({
            "label": "AI-Assistance Level Declared",
            "ok": disc_ok,
            "detail": str(disclosure_label or "Not specified"),
        })

        # 2. Content ID eligibility guard
        cid_ok = (not youtube_content_id) or pure_human
        checks.append({
            "label": "YouTube Content ID Eligibility",
            "ok": cid_ok,
            "detail": (
                "SAFE: Content ID is OFF (required for AI-assisted / hybrid tracks)"
                if not youtube_content_id
                else (
                    "OK: Enabled on 100% Human Recorded master"
                    if pure_human
                    else "ACTION REQUIRED: Disable YouTube Content ID on AI-assisted / hybrid releases"
                )
            ),
        })
        if not cid_ok:
            warnings.append("Disable YouTube Content ID unless the track is 100% human-recorded and composed.")

        # 3. Commercial license receipt for AI-assisted / hybrid / AI-generated tracks
        lic_ok = pure_human or bool(str(license_ref or "").strip())
        checks.append({
            "label": "Commercial License Reference",
            "ok": lic_ok,
            "detail": (
                "Not required (100% human master)"
                if pure_human
                else (
                    f"Recorded: {license_ref.strip()}"
                    if lic_ok
                    else "Recommended: record your paid commercial plan/receipt ID (e.g. Suno Pro)"
                )
            ),
        })
        if not lic_ok:
            warnings.append("Record your paid commercial license reference for distributor proof.")

        # 4. Timestamped Human Authorship Log
        has_human_log = len(contribs) > 0
        checks.append({
            "label": "Timestamped Human Authorship Log",
            "ok": has_human_log,
            "detail": (
                f"{len(contribs)} human contribution(s) logged with timestamps"
                if has_human_log
                else "Log at least 1 human contribution (lyrics, vocal take, DAW edit, or artwork)"
            ),
        })
        if not has_human_log and ("fully ai" not in str(disclosure_label or "").lower()):
            warnings.append("Add your human contributions (lyrics, vocal takes, overdubs, DAW edits) to the authorship log.")

        policy = DISTRIBUTOR_DISCLOSURE_POLICIES.get(
            distributor, DISTRIBUTOR_DISCLOSURE_POLICIES["DistroKid"]
        )
        passed = sum(1 for c in checks if c["ok"])
        return {
            "distributor": distributor,
            "ai_disclosure": str(disclosure_label or AI_DISCLOSURE_LEVELS[0]),
            "is_pure_human": pure_human,
            "passed": len(warnings) == 0 and cid_ok,
            "score": int(round((passed / max(1, len(checks))) * 100)),
            "checks": checks,
            "warnings": warnings,
            "policy_summary": str(policy.get("summary", "")),
            "policy_checklist": list(policy.get("checklist", [])),
        }

    @classmethod
    def evaluate_youtube_monetization_channels(
        cls,
        disclosure_label: str,
        distributor: str = "DistroKid",
        license_ref: str = "",
        human_contributions: Optional[List[Dict[str, str]]] = None,
        composition_owned: bool = True,
    ) -> Dict[str, object]:
        """
        Evaluates safe eligibility across all 11 YouTube store & monetization channels
        based on honest AI-disclosure tier, exclusive master rights, and composition ownership.
        """
        pure_human = cls.is_pure_human_disclosure(disclosure_label)
        contribs = list(human_contributions or [])
        has_lyrics_or_comp = composition_owned or any(
            "lyric" in str(c.get("role", "")).lower() or "composition" in str(c.get("role", "")).lower()
            for c in contribs
        )
        channels: List[Dict[str, object]] = []
        eligible_names: List[str] = []
        blocked_names: List[str] = []

        for ch in YOUTUBE_MONETIZATION_CHANNELS:
            req_human = bool(ch.get("requires_pure_human"))
            req_comp = bool(ch.get("requires_composition"))
            ok = True
            status_note = str(ch.get("note", ""))
            if req_human and not pure_human:
                ok = False
                status_note = "Keep OFF unless 100% Human Recorded (prevents Content ID / account bans)"
            elif req_comp and not has_lyrics_or_comp:
                ok = False
                status_note = "Requires original human lyrics/composition rights"
            channels.append({
                "name": str(ch["name"]),
                "kind": str(ch["kind"]),
                "eligible": ok,
                "note": status_note,
            })
            if ok:
                eligible_names.append(str(ch["name"]))
            else:
                blocked_names.append(str(ch["name"]))

        total_n = len(channels)
        on_n = len(eligible_names)
        if pure_human:
            summary_line = (
                f"YT {on_n}/{total_n} Eligible (Full ContentID + Creator Music + Audio/Red/Ads/Shorts)"
            )
        else:
            summary_line = (
                f"YT {on_n}/{total_n} Safe ON (Audio/Red/Ads/Shorts{' + Comp' if has_lyrics_or_comp else ''}) "
                f"• ContentID/CreatorMusic OFF (Ban-Safe)"
            )
        return {
            "distributor": distributor,
            "ai_disclosure": str(disclosure_label or AI_DISCLOSURE_LEVELS[0]),
            "is_pure_human": pure_human,
            "youtube_content_id_recommended": pure_human,
            "eligible_count": on_n,
            "total_count": total_n,
            "channels": channels,
            "eligible_names": eligible_names,
            "blocked_names": blocked_names,
            "summary_line": summary_line,
            "has_commercial_license": bool(str(license_ref or "").strip()) or pure_human,
        }

    @classmethod
    def build_disclosure_record(
        cls,
        title: str,
        artist: str,
        songwriter_legal: str = "",
        distributor: str = "DistroKid",
        ai_disclosure: str = "AI-Assisted (Paid Commercial License)",
        ai_tools_used: str = "",
        license_ref: str = "",
        youtube_content_id: bool = False,
        lyrics: str = "",
        audio_path: str = "",
        human_contributions: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, object]:
        """Builds a complete, verifiable Release AI Disclosure & Human Authorship record."""
        contribs = list(human_contributions or [])
        compliance = cls.evaluate_distributor_compliance(
            disclosure_label=ai_disclosure,
            distributor=distributor,
            youtube_content_id=youtube_content_id,
            license_ref=license_ref,
            human_contributions=contribs,
        )
        return {
            "schema": "smg_release_disclosure_v1",
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "release_title": str(title or "Untitled Release").strip(),
            "artist_name": str(artist or "Independent Artist").strip(),
            "songwriter_legal": str(songwriter_legal or artist or "").strip(),
            "target_distributor": str(distributor or "DistroKid").strip(),
            "ai_disclosure": str(ai_disclosure or AI_DISCLOSURE_LEVELS[0]).strip(),
            "ai_tools_used": str(ai_tools_used or "").strip(),
            "commercial_license_ref": str(license_ref or "").strip(),
            "youtube_content_id_enabled": bool(youtube_content_id),
            "audio_file": Path(audio_path).name if audio_path else "",
            "audio_sha256": cls.file_sha256(audio_path) if audio_path else "",
            "lyrics_sha256": cls.text_sha256(lyrics),
            "human_contributions": contribs,
            "compliance_evaluation": compliance,
        }

    @classmethod
    def export_disclosure_bundle(
        cls,
        record: Dict[str, object],
        out_dir: str | Path,
        filename_prefix: str = "Release_AI_Disclosure_and_Authorship_Log",
    ) -> Dict[str, str]:
        """Writes both JSON and human-readable TXT disclosure & authorship proof files."""
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        json_p = dest / f"{filename_prefix}.json"
        txt_p = dest / f"{filename_prefix}.txt"

        json_p.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

        comp = dict(record.get("compliance_evaluation") or {})
        contribs = list(record.get("human_contributions") or [])
        lines = [
            "=" * 72,
            "  RELEASE AI-ASSISTANCE DISCLOSURE & HUMAN AUTHORSHIP LOG",
            "=" * 72,
            f"  Release Title       : {record.get('release_title', '')}",
            f"  Artist              : {record.get('artist_name', '')}",
            f"  Legal Songwriter    : {record.get('songwriter_legal', '')}",
            f"  Target Distributor  : {record.get('target_distributor', '')}",
            f"  AI Disclosure       : {record.get('ai_disclosure', '')}",
            f"  AI Tools Used       : {record.get('ai_tools_used', '') or 'None declared'}",
            f"  Commercial License  : {record.get('commercial_license_ref', '') or 'Not entered'}",
            f"  YouTube Content ID  : {'ENABLED' if record.get('youtube_content_id_enabled') else 'DISABLED (Recommended for AI/Hybrid)'}",
            f"  Generated At        : {record.get('generated_at', '')}",
            f"  Audio SHA-256       : {record.get('audio_sha256', '') or 'N/A'}",
            f"  Lyrics SHA-256      : {record.get('lyrics_sha256', '') or 'N/A'}",
            "=" * 72,
            "",
            "[1] TIMESTAMPED HUMAN CREATIVE CONTRIBUTIONS",
        ]
        if contribs:
            for idx, c in enumerate(contribs, 1):
                lines.append(
                    f"  {idx:02d}. [{c.get('timestamp', '')}] {c.get('role', '')} — {c.get('contributor', '')}"
                )
                if c.get("notes"):
                    lines.append(f"      Notes    : {c['notes']}")
                if c.get("evidence_file"):
                    lines.append(
                        f"      Evidence : {c['evidence_file']} (SHA-256: {c.get('evidence_sha256', 'N/A')[:16]}...)"
                    )
        else:
            lines.append("  (No human contributions logged yet.)")

        lines.extend([
            "",
            f"[2] DISTRIBUTOR POLICY CHECKLIST ({record.get('target_distributor', 'DistroKid')})",
            f"  Summary: {comp.get('policy_summary', '')}",
        ])
        for item in comp.get("policy_checklist", []):
            lines.append(f"  [ ] {item}")

        if comp.get("warnings"):
            lines.extend(["", "[3] COMPLIANCE WARNINGS"])
            for w in comp["warnings"]:
                lines.append(f"  ! {w}")

        txt_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"json_path": str(json_p), "txt_path": str(txt_p)}
