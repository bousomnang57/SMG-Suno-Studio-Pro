"""
Professional Lyric & Suno ChordPro Syntax Highlighter for PyQt6.
Color-codes musical sections, chord markers, and performance metatags
with industry-standard DAW styling (Hookpad, Logic Pro, and Suno).
"""

import re
from PyQt6.QtGui import QSyntaxHighlighter, QTextCharFormat, QColor, QFont

from app.ui.styles import get_theme

class LyricSyntaxHighlighter(QSyntaxHighlighter):
    def __init__(self, document, is_dark: bool = False):
        super().__init__(document)
        self.theme = get_theme(is_dark)
        self._init_rules()

    def set_theme(self, theme_or_dark):
        self.theme = get_theme(theme_or_dark)
        self._init_rules()
        self.rehighlight()

    def _init_rules(self):
        self.highlighting_rules = []
        t = self.theme

        def _make_fmt(color: str, bold: bool = True, italic: bool = False):
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if bold:
                fmt.setFontWeight(QFont.Weight.Bold)
            if italic:
                fmt.setFontItalic(True)
            return fmt

        # The chorus carries the accent; other sections are quiet so the lyrics lead
        fmt_chorus = _make_fmt(t["text_accent"])
        fmt_section = _make_fmt(t["text_muted"])

        # Regex rules for sections (English & authentic Khmer poetic tags)
        section_rules = [
            (re.compile(r'\[(Chorus|បន្ទរ|បន្ទរបន្ថែម|Hook)[^\]]*\]', re.IGNORECASE), fmt_chorus),
            (re.compile(r'\[(Pre-Chorus|ត្រៀមបន្ទរ|តភ្ជាប់)[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[(Verse|វគ្គ|វគ្គ១|វគ្គ២|វគ្គ៣)[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[(Bridge|ស្ពានចម្លង|តភ្ជាប់ផ្លាស់ប្តូរ)[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[(Drop|Bass Drop|Beat Drop)[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[(Intro|Outro|End|ផ្តើម|អារម្ភកថា|បញ្ចប់)[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[(Guitar Solo|Drum Break|Solo|ទោល|Instrumental)[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[Title:[^\]]*\]', re.IGNORECASE), fmt_section),
            (re.compile(r'\[Style:[^\]]*\]', re.IGNORECASE), fmt_section),
        ]
        self.highlighting_rules.extend(section_rules)

        # ── 2. Musical Chord Markers: [Am], [C#m7], [G/B], [Fadd9], etc. ──
        fmt_chord = _make_fmt(t["accent"], bold=False)
        chord_regex = re.compile(r'\[([A-G][#b]?(m|maj|min|dim|aug|sus[24]?|[0-9])*(/[A-G][#b]?)?)\]')
        self.highlighting_rules.append((chord_regex, fmt_chord))

        # ── 3. Vocal Direction & Performance Cues: (Whisper), (Belt), (Male Vocals) ──
        fmt_cue = _make_fmt(t["text_muted"], bold=False, italic=True)
        cue_regex = re.compile(r'\([^\)]+\)')
        self.highlighting_rules.append((cue_regex, fmt_cue))

    def highlightBlock(self, text: str):
        if not text:
            return

        for pattern, fmt in self.highlighting_rules:
            for match in pattern.finditer(text):
                start, end = match.span()
                self.setFormat(start, end - start, fmt)

