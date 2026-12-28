"""
Hit Potential & AI Vocal Safety Inspector Dialog.
Presents interactive gauges, energy curve breakdown, and actionable hit recommendations.
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QFrame, QGridLayout
)
from PyQt6.QtCore import Qt
from app.hit_analyzer import HitAnalyzer
from app.ui.styles import get_theme
from app.ui.ui_kit import set_kind, set_role, strip_emoji


class HitAnalyzerDialog(QDialog):
    def __init__(self, lyrics: str, bpm: int = 120, theme_or_dark=True, parent=None):
        super().__init__(parent)
        self.lyrics = lyrics
        self.bpm = bpm
        self.theme = get_theme(theme_or_dark)
        self.is_dark = self.theme.get("is_dark", True)
        self.setWindowTitle("Commercial Hit Potential & AI Vocal Safety Inspector")
        self.setFixedSize(620, 560)
        self._init_ui()

    def _init_ui(self):
        analysis = HitAnalyzer.analyze(self.lyrics, self.bpm)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # ── 1. Header with Big Composite Hit Score ──
        score_card = QFrame()
        set_role(score_card, "panel")
        score_layout = QHBoxLayout(score_card)

        # Left: Score badge
        badge_box = QVBoxLayout()
        score_val = analysis["hit_score"]
        lbl_num = QLabel(f"{score_val}%")
        set_role(lbl_num, "figure")
        lbl_badge = QLabel("Commercial Hit Index")
        set_role(lbl_badge, "hint")
        badge_box.addWidget(lbl_num)
        badge_box.addWidget(lbl_badge)
        score_layout.addLayout(badge_box)

        score_layout.addSpacing(16)

        # Right: Sub-scores
        sub_layout = QGridLayout()
        sub_layout.setVerticalSpacing(4)
        sub_layout.setHorizontalSpacing(10)

        # Hook Score
        sub_layout.addWidget(QLabel("Hook & Earworm Retention:"), 0, 0)
        lbl_h = QLabel(f"{analysis['hook_score']}%")
        set_role(lbl_h, "value")
        sub_layout.addWidget(lbl_h, 0, 1)

        # AI Vocal Safety
        sub_layout.addWidget(QLabel("Suno AI Vocal Safety:"), 1, 0)
        lbl_s = QLabel(f"{analysis['safety_score']}% ({analysis['safety_grade']})")
        score = analysis["safety_score"]
        set_role(lbl_s, "ok" if score >= 80 else ("warn" if score >= 60 else "bad"))
        sub_layout.addWidget(lbl_s, 1, 1)

        # Meter Balance
        sub_layout.addWidget(QLabel("Syllable Cadence Balance:"), 2, 0)
        lbl_m = QLabel(f"{analysis['meter_score']}% (Avg {analysis['avg_syllables']}s/line)")
        set_role(lbl_m, "value")
        sub_layout.addWidget(lbl_m, 2, 1)

        score_layout.addLayout(sub_layout)
        layout.addWidget(score_card)

        # ── 2. Dynamic Energy Curve ──
        energy_card = QFrame()
        set_role(energy_card, "panel")
        e_layout = QVBoxLayout(energy_card)
        e_layout.setSpacing(4)

        lbl_e_title = QLabel("Song Dynamic Energy & Arrangement Curve")
        set_role(lbl_e_title, "section")
        e_layout.addWidget(lbl_e_title)

        sec_bars = QHBoxLayout()
        sec_bars.setSpacing(6)
        sections = analysis.get("sections", [])
        if sections:
            for s in sections[:7]:
                col_box = QVBoxLayout()
                col_box.setSpacing(2)
                col_box.setAlignment(Qt.AlignmentFlag.AlignBottom)

                val = s["energy"]
                bar = QFrame()
                bar.setFixedWidth(45)
                bar.setFixedHeight(int(max(15, val * 0.65)))
                set_role(bar, "bar")

                lbl_val = QLabel(f"{val}%")
                set_role(lbl_val, "hint")
                lbl_val.setAlignment(Qt.AlignmentFlag.AlignCenter)

                sec_name = s.get("name", "Sec")
                lbl_sec = QLabel(sec_name[:11])
                lbl_sec.setToolTip(s.get("full_name", sec_name))
                set_role(lbl_sec, "hint")
                lbl_sec.setAlignment(Qt.AlignmentFlag.AlignCenter)

                col_box.addWidget(lbl_val)
                col_box.addWidget(bar, alignment=Qt.AlignmentFlag.AlignHCenter)
                col_box.addWidget(lbl_sec)
                sec_bars.addLayout(col_box)
        else:
            sec_bars.addWidget(QLabel("No tagged sections detected (e.g. [Verse], [Chorus])."))

        e_layout.addLayout(sec_bars)
        layout.addWidget(energy_card)

        # ── 3. Actionable Strengths & Improvement Tips ──
        tips_card = QFrame()
        set_role(tips_card, "panel")
        t_layout = QVBoxLayout(tips_card)
        t_layout.setSpacing(4)

        lbl_t_title = QLabel("Producer Recommendations & AI Safety Insights")
        set_role(lbl_t_title, "section")
        t_layout.addWidget(lbl_t_title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        set_role(scroll, "clear")
        scroll_content = QWidget()
        set_role(scroll_content, "clear")
        sc_layout = QVBoxLayout(scroll_content)
        sc_layout.setContentsMargins(0, 4, 0, 4)
        sc_layout.setSpacing(6)

        for s in analysis.get("strengths", []):
            lbl = QLabel(strip_emoji(s))
            set_role(lbl, "ok")
            lbl.setWordWrap(True)
            sc_layout.addWidget(lbl)

        for w in analysis.get("warnings", []):
            lbl = QLabel(strip_emoji(w))
            set_role(lbl, "warn")
            lbl.setWordWrap(True)
            sc_layout.addWidget(lbl)

        overcrowded = analysis.get("overcrowded_lines", [])
        if overcrowded:
            sc_layout.addSpacing(4)
            lbl_ov = QLabel("Overcrowded Lines (>13 Syllables - Suno Slur Warning):")
            set_role(lbl_ov, "bad")
            sc_layout.addWidget(lbl_ov)

            for item in overcrowded[:3]:
                lbl_item = QLabel(f"• \"{item['line']}\" ({item['syllables']}s) → {item['tip']}")
                set_role(lbl_item, "hint")
                lbl_item.setWordWrap(True)
                sc_layout.addWidget(lbl_item)

        scroll_content.setLayout(sc_layout)
        scroll.setWidget(scroll_content)
        t_layout.addWidget(scroll)

        layout.addWidget(tips_card, stretch=1)

        # Bottom Close button
        btn_box = QHBoxLayout()
        btn_box.addStretch()
        btn_close = QPushButton("Close Inspector")
        set_kind(btn_close, "primary")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        btn_box.addWidget(btn_close)
        layout.addLayout(btn_box)
