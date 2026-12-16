"""
Release AI-Assistance Disclosure, Per-Distributor Policy Checklist &
Timestamped Human Authorship Log Dialog for Mode 7 Distribution.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.config import config_manager
from app.release_disclosure import (
    AI_DISCLOSURE_LEVELS,
    DISTRIBUTOR_DISCLOSURE_POLICIES,
    HUMAN_CONTRIBUTION_ROLES,
    ReleaseDisclosureManager,
)


class ReleaseDisclosureDialog(QDialog):
    """Interactive AI Disclosure, Distributor Policy Checklist & Human Authorship Log."""

    disclosure_applied = pyqtSignal(dict)

    def __init__(
        self,
        parent=None,
        is_dark: bool = True,
        title: str = "Untitled Release",
        artist: str = "Independent Artist",
        songwriter_legal: str = "",
        distributor: str = "DistroKid",
        ai_disclosure: str = "AI-Assisted (Paid Commercial License)",
        ai_tools_used: str = "",
        license_ref: str = "",
        youtube_content_id: bool = False,
        lyrics: str = "",
        audio_path: str = "",
        human_contributions: Optional[List[Dict[str, str]]] = None,
    ):
        super().__init__(parent)
        self.is_dark = is_dark
        self._title = str(title or "Untitled Release")
        self._artist = str(artist or "Independent Artist")
        self._songwriter = str(songwriter_legal or artist or "")
        self._lyrics = str(lyrics or "")
        self._audio_path = str(audio_path or "")
        self.contributions: List[Dict[str, str]] = [dict(c) for c in (human_contributions or [])]

        self.setWindowTitle(f"🧾 AI Disclosure, Policy Checklist & Human Authorship Log — {self._title}")
        self.resize(1040, 660)
        self.setMinimumSize(900, 580)

        self._init_ui(
            distributor=distributor,
            ai_disclosure=ai_disclosure,
            ai_tools_used=ai_tools_used,
            license_ref=license_ref or str(config_manager.get("distro_commercial_license_ref", "") or ""),
            youtube_content_id=youtube_content_id,
        )
        self.apply_theme(self.is_dark)
        self._refresh_table()
        self._refresh_policy_and_compliance()

    def _init_ui(
        self,
        distributor: str,
        ai_disclosure: str,
        ai_tools_used: str,
        license_ref: str,
        youtube_content_id: bool,
    ):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QLabel("🧾 Release AI-Assistance Disclosure & Human Authorship Log")
        hdr.setStyleSheet("font-size: 15.5px; font-weight: 800;")
        sub = QLabel(
            "Declare AI involvement honestly for your distributor, verify Content ID eligibility, "
            "and log timestamped proof of your human creative work (lyrics, vocal takes, overdubs, DAW mix)."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size: 11px; color: #94a3b8;")
        root.addWidget(hdr)
        root.addWidget(sub)

        body = QHBoxLayout()
        body.setSpacing(12)

        # ── Left: Disclosure Settings + Per-Distributor Policy Checklist ──
        left_card = QFrame()
        left_card.setObjectName("policyCard")
        left = QVBoxLayout(left_card)
        left.setContentsMargins(12, 10, 12, 10)
        left.setSpacing(7)

        grid = QGridLayout()
        grid.setSpacing(6)
        grid.addWidget(QLabel("AI Disclosure:"), 0, 0)
        self.combo_disclosure = QComboBox()
        self.combo_disclosure.addItems(AI_DISCLOSURE_LEVELS)
        idx_d = self.combo_disclosure.findText(ai_disclosure)
        if idx_d >= 0:
            self.combo_disclosure.setCurrentIndex(idx_d)
        self.combo_disclosure.currentIndexChanged.connect(self._refresh_policy_and_compliance)
        grid.addWidget(self.combo_disclosure, 0, 1)

        grid.addWidget(QLabel("Distributor Policy:"), 1, 0)
        self.combo_distributor = QComboBox()
        self.combo_distributor.addItems(list(DISTRIBUTOR_DISCLOSURE_POLICIES.keys()))
        idx_p = self.combo_distributor.findText(distributor)
        if idx_p >= 0:
            self.combo_distributor.setCurrentIndex(idx_p)
        self.combo_distributor.currentIndexChanged.connect(self._refresh_policy_and_compliance)
        grid.addWidget(self.combo_distributor, 1, 1)

        grid.addWidget(QLabel("AI Tools Used:"), 2, 0)
        self.txt_ai_tools = QLineEdit(ai_tools_used)
        self.txt_ai_tools.setPlaceholderText("e.g., Suno Pro (Demo/Instrumental) or None")
        grid.addWidget(self.txt_ai_tools, 2, 1)

        grid.addWidget(QLabel("License Receipt Ref:"), 3, 0)
        self.txt_license_ref = QLineEdit(license_ref)
        self.txt_license_ref.setPlaceholderText("e.g., Suno Pro Receipt # / Plan ID")
        self.txt_license_ref.textChanged.connect(self._refresh_policy_and_compliance)
        grid.addWidget(self.txt_license_ref, 3, 1)
        left.addLayout(grid)

        self.chk_content_id = QCheckBox("YouTube Content ID Enabled (100% Human Only)")
        self.chk_content_id.setChecked(bool(youtube_content_id))
        self.chk_content_id.toggled.connect(self._refresh_policy_and_compliance)
        left.addWidget(self.chk_content_id)

        self.lbl_compliance_badge = QLabel("Compliance Check")
        self.lbl_compliance_badge.setWordWrap(True)
        left.addWidget(self.lbl_compliance_badge)

        left.addWidget(QLabel("📋 Per-Distributor Policy Checklist:"))
        self.txt_policy_checklist = QPlainTextEdit()
        self.txt_policy_checklist.setReadOnly(True)
        left.addWidget(self.txt_policy_checklist, stretch=1)
        body.addWidget(left_card, stretch=5)

        # ── Right: Timestamped Human Authorship Log ──
        right_card = QFrame()
        right_card.setObjectName("authCard")
        right = QVBoxLayout(right_card)
        right.setContentsMargins(12, 10, 12, 10)
        right.setSpacing(7)

        lbl_r = QLabel("✍️ Timestamped Human Authorship & Contribution Log")
        lbl_r.setStyleSheet("font-size: 12.5px; font-weight: 800;")
        right.addWidget(lbl_r)

        fg = QGridLayout()
        fg.setSpacing(6)
        fg.addWidget(QLabel("Human Role:"), 0, 0)
        self.combo_role = QComboBox()
        self.combo_role.addItems(HUMAN_CONTRIBUTION_ROLES)
        fg.addWidget(self.combo_role, 0, 1, 1, 2)

        fg.addWidget(QLabel("Contributor:"), 1, 0)
        self.txt_contributor = QLineEdit(self._songwriter or self._artist)
        fg.addWidget(self.txt_contributor, 1, 1, 1, 2)

        fg.addWidget(QLabel("Notes:"), 2, 0)
        self.txt_notes = QLineEdit("")
        self.txt_notes.setPlaceholderText("e.g., Recorded 3 lead takes + doubles on SM7B in FL Studio")
        fg.addWidget(self.txt_notes, 2, 1, 1, 2)

        fg.addWidget(QLabel("Proof File:"), 3, 0)
        self.txt_evidence = QLineEdit("")
        self.txt_evidence.setPlaceholderText("Optional: raw vocal .wav, .flp/.als DAW project, or lyric file")
        self.btn_browse_ev = QPushButton("📂")
        self.btn_browse_ev.setFixedWidth(34)
        self.btn_browse_ev.clicked.connect(self._browse_evidence)
        fg.addWidget(self.txt_evidence, 3, 1)
        fg.addWidget(self.btn_browse_ev, 3, 2)
        right.addLayout(fg)

        add_row = QHBoxLayout()
        self.btn_add_contrib = QPushButton("➕ Log Human Contribution")
        self.btn_add_contrib.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_contrib.clicked.connect(self._add_contribution)
        self.btn_remove_contrib = QPushButton("🗑️ Remove")
        self.btn_remove_contrib.setFixedWidth(92)
        self.btn_remove_contrib.clicked.connect(self._remove_selected_contribution)
        add_row.addWidget(self.btn_add_contrib, stretch=1)
        add_row.addWidget(self.btn_remove_contrib)
        right.addLayout(add_row)

        self.table_contribs = QTableWidget(0, 4)
        self.table_contribs.setHorizontalHeaderLabels(["Timestamp", "Human Role", "Contributor", "Proof File / SHA"])
        self.table_contribs.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_contribs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_contribs.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_contribs.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_contribs.verticalHeader().setVisible(False)
        self.table_contribs.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        right.addWidget(self.table_contribs, stretch=1)
        body.addWidget(right_card, stretch=6)
        root.addLayout(body, stretch=1)

        # Bottom Actions
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_export_log = QPushButton("💾 Export Disclosure & Authorship Log (.json + .txt)")
        self.btn_export_log.setFixedHeight(34)
        self.btn_export_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_log.clicked.connect(self._export_bundle)

        self.btn_apply = QPushButton("✅ Apply to Release")
        self.btn_apply.setFixedHeight(34)
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.clicked.connect(self._apply_and_close)

        self.btn_close = QPushButton("Close")
        self.btn_close.setFixedHeight(34)
        self.btn_close.setFixedWidth(78)
        self.btn_close.clicked.connect(self.reject)

        btn_row.addWidget(self.btn_export_log)
        btn_row.addWidget(self.btn_apply)
        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_close)
        root.addLayout(btn_row)

    def apply_theme(self, is_dark: bool):
        self.is_dark = is_dark
        bg = "#0f172a" if is_dark else "#f8fafc"
        card = "#1e293b" if is_dark else "#ffffff"
        txt = "#f8fafc" if is_dark else "#0f172a"
        border = "#334155" if is_dark else "#cbd5e1"
        self.setStyleSheet(f"""
            QDialog {{ background-color: {bg}; color: {txt}; }}
            QLabel, QCheckBox {{ color: {txt}; background: transparent; font-size: 11px; }}
            QFrame#policyCard, QFrame#authCard {{ background-color: {card}; border: 1px solid {border}; border-radius: 8px; }}
            QLineEdit, QPlainTextEdit, QComboBox, QTableWidget {{
                background-color: {bg}; color: {txt}; border: 1px solid {border};
                border-radius: 6px; padding: 4px 6px; font-size: 10.5px;
            }}
            QPushButton {{
                background-color: {card}; color: {txt}; border: 1px solid {border};
                border-radius: 6px; font-weight: 700; padding: 5px 10px; font-size: 11px;
            }}
            QPushButton:hover {{ border-color: #38bdf8; }}
        """)
        self.btn_add_contrib.setStyleSheet("background-color: #0284c7; color: #ffffff; border-radius: 6px; font-weight: 800;")
        self.btn_export_log.setStyleSheet("background-color: #7c3aed; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 14px;")
        self.btn_apply.setStyleSheet("background-color: #10b981; color: #ffffff; border-radius: 6px; font-weight: 800; padding: 0 14px;")

    def _browse_evidence(self):
        fp, _ = QFileDialog.getOpenFileName(
            self, "Attach Human Authorship Proof File", "", "All Files (*.*)"
        )
        if fp:
            self.txt_evidence.setText(fp)

    def _add_contribution(self):
        entry = ReleaseDisclosureManager.create_contribution_entry(
            role=self.combo_role.currentText(),
            contributor=self.txt_contributor.text().strip() or self._artist,
            notes=self.txt_notes.text().strip(),
            evidence_path=self.txt_evidence.text().strip(),
        )
        self.contributions.append(entry)
        self.txt_notes.clear()
        self.txt_evidence.clear()
        self._refresh_table()
        self._refresh_policy_and_compliance()

    def _remove_selected_contribution(self):
        row = self.table_contribs.currentRow()
        if 0 <= row < len(self.contributions):
            del self.contributions[row]
            self._refresh_table()
            self._refresh_policy_and_compliance()

    def _refresh_table(self):
        self.table_contribs.setRowCount(len(self.contributions))
        for r, c in enumerate(self.contributions):
            self.table_contribs.setItem(r, 0, QTableWidgetItem(str(c.get("timestamp", ""))[:19]))
            self.table_contribs.setItem(r, 1, QTableWidgetItem(str(c.get("role", ""))))
            self.table_contribs.setItem(r, 2, QTableWidgetItem(str(c.get("contributor", ""))))
            ev_txt = str(c.get("evidence_file", ""))
            sha = str(c.get("evidence_sha256", ""))
            if ev_txt and sha:
                ev_txt = f"{ev_txt} ({sha[:8]})"
            self.table_contribs.setItem(r, 3, QTableWidgetItem(ev_txt or "—"))

    def build_current_record(self) -> Dict[str, object]:
        return ReleaseDisclosureManager.build_disclosure_record(
            title=self._title,
            artist=self._artist,
            songwriter_legal=self._songwriter,
            distributor=self.combo_distributor.currentText(),
            ai_disclosure=self.combo_disclosure.currentText(),
            ai_tools_used=self.txt_ai_tools.text().strip(),
            license_ref=self.txt_license_ref.text().strip(),
            youtube_content_id=self.chk_content_id.isChecked(),
            lyrics=self._lyrics,
            audio_path=self._audio_path,
            human_contributions=self.contributions,
        )

    def _refresh_policy_and_compliance(self):
        ev = ReleaseDisclosureManager.evaluate_distributor_compliance(
            disclosure_label=self.combo_disclosure.currentText(),
            distributor=self.combo_distributor.currentText(),
            youtube_content_id=self.chk_content_id.isChecked(),
            license_ref=self.txt_license_ref.text().strip(),
            human_contributions=self.contributions,
        )
        ok = bool(ev["passed"])
        col = "#10b981" if ok else "#f59e0b"
        bg = "rgba(6, 78, 59, 0.35)" if ok else "rgba(120, 53, 15, 0.35)"
        status_msg = f"{'✅' if ok else '⚠️'} Compliance Readiness: {ev['score']}% ({ev['distributor']})"
        if ev["warnings"]:
            status_msg += " — " + " | ".join(ev["warnings"])
        self.lbl_compliance_badge.setText(status_msg)
        self.lbl_compliance_badge.setStyleSheet(
            f"font-size: 10.5px; font-weight: 800; color: {col}; background: {bg}; "
            f"border: 1px solid {col}; border-radius: 6px; padding: 6px 8px;"
        )

        lines = [
            f"Policy Summary ({ev['distributor']}):",
            f"{ev['policy_summary']}",
            "",
            "Required Checks:",
        ]
        for chk in ev["checks"]:
            lines.append(f"  {'[PASS]' if chk['ok'] else '[TODO]'} {chk['label']}: {chk['detail']}")
        lines.extend(["", "Distributor Checklist:"])
        for item in ev["policy_checklist"]:
            lines.append(f"  • {item}")
        self.txt_policy_checklist.setPlainText("\n".join(lines))

    def _export_bundle(self):
        default_dir = str(Path.home() / ".lyric_ai_writer" / "exports")
        out_dir = QFileDialog.getExistingDirectory(self, "Select Output Folder for Disclosure & Authorship Log", default_dir)
        if not out_dir:
            return
        rec = self.build_current_record()
        res = ReleaseDisclosureManager.export_disclosure_bundle(rec, out_dir)
        QMessageBox.information(
            self,
            "Disclosure & Authorship Log Exported",
            f"Exported verifiable disclosure and timestamped authorship log:\n\n"
            f"• {res['txt_path']}\n• {res['json_path']}",
        )
        try:
            os.startfile(out_dir)
        except Exception:
            pass

    def _apply_and_close(self):
        lic = self.txt_license_ref.text().strip()
        if lic:
            config_manager.set("distro_commercial_license_ref", lic)
        payload = {
            "ai_disclosure": self.combo_disclosure.currentText(),
            "ai_tools_used": self.txt_ai_tools.text().strip(),
            "commercial_license_ref": lic,
            "youtube_content_id": self.chk_content_id.isChecked(),
            "human_contributions": [dict(c) for c in self.contributions],
        }
        self.disclosure_applied.emit(payload)
        self.accept()
