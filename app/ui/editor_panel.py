"""
Center Workspace: Lyric Editor with Real-Time Syllable Counting Gutter,
Studio Metronome & Tap Tempo, Multi-Take Production Manager, Suno Meta-Tag Toolbar,
Khmer/English Dual Metatag Bar, Inline Chord Studio & Transposer.
"""

from PyQt6.QtWidgets import (
    QBoxLayout, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QPlainTextEdit, QFrame, QMenu,
    QSpinBox, QComboBox, QApplication, QMessageBox,
    QInputDialog, QSlider, QFileDialog, QSizePolicy
)
from PyQt6.QtCore import Qt, QRect, QSize, pyqtSignal, QTimer, QUrl
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QTextFormat
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
from pathlib import Path
from app.syllable_meter import count_line_syllables, LyricMeterAnalyzer
from app.metronome import StudioMetronome
from app.version_manager import VersionManager
from app.song_blueprints import SONG_BLUEPRINTS
from app.ui.styles import get_theme
from app.ui.ui_kit import (
    ElidedLabel, badge_qss, button_qss, field_qss, panel_qss, set_icon, set_kind, set_role, strip_emoji, text_qss, tone_colors
)
from app.ui.lyric_highlighter import LyricSyntaxHighlighter
from app.chord_engine import AudioChordSynthesizer, ChordEngine
from app.rhythm_engine import RhythmEngine
from app.hit_analyzer import HitAnalyzer
import re


class SyllableGutterArea(QWidget):
    """Gutter widget displaying line numbers and syllable counts."""
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event):
        self.editor.gutter_paint_event(event)


class LyricCodeEditor(QPlainTextEdit):
    text_analyzed = pyqtSignal(dict)
    chord_clicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_dark = False
        self.gutter = SyllableGutterArea(self)

        # Attach Professional Lyric & ChordPro Syntax Highlighter
        self.highlighter = LyricSyntaxHighlighter(self, is_dark=False)
        self.highlighter.setDocument(self.document())

        self.blockCountChanged.connect(self.update_gutter_width)
        self.updateRequest.connect(self.update_gutter)
        self.cursorPositionChanged.connect(self.highlight_current_line)
        self.textChanged.connect(self._on_text_changed)

        self.update_gutter_width(0)
        self.highlight_current_line()

        # Modern monospace coding font with fallback (supports Latin & Khmer)
        font = QFont()
        font.setFamilies(["Cascadia Code", "Consolas", "Courier New", "Khmer OS Battambang", "monospace"])
        font.setPointSize(12)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)

    def set_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme = t
        self.is_dark = t.get("is_dark", True)
        try:
            if hasattr(self, "highlighter") and self.highlighter:
                self.highlighter.set_theme(t)
            else:
                self.highlighter = LyricSyntaxHighlighter(self, is_dark=t)
                self.highlighter.setDocument(self.document())
        except (RuntimeError, AttributeError):
            self.highlighter = LyricSyntaxHighlighter(self, is_dark=t)
            self.highlighter.setDocument(self.document())
        self.highlight_current_line()
        self.gutter.update()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        # Check if user clicked on a chord tag like [Am], [C#m7], [F]
        cursor = self.cursorForPosition(event.pos())
        block_text = cursor.block().text()
        col = cursor.positionInBlock()

        chord_match = re.search(r'\[([A-G][#b]?(m|maj|min|dim|aug|sus[24]?|[0-9])*(/[A-G][#b]?)?)\]', block_text)
        if chord_match:
            for m in re.finditer(r'\[([A-G][#b]?(m|maj|min|dim|aug|sus[24]?|[0-9])*(/[A-G][#b]?)?)\]', block_text):
                if m.start() <= col <= m.end():
                    chord_token = m.group(1)
                    AudioChordSynthesizer.play_chord(chord_token)
                    self.chord_clicked.emit(chord_token)
                    break

    def gutter_width(self):
        digits = max(1, len(str(self.blockCount())))
        space = 10 + self.fontMetrics().horizontalAdvance('9') * (digits + 5)
        return max(75, space)

    def update_gutter_width(self, _):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def update_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

        if rect.contains(self.viewport().rect()):
            self.update_gutter_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def highlight_current_line(self):
        extra_selections = []
        if not self.isReadOnly():
            from PyQt6.QtWidgets import QTextEdit
            selection = QTextEdit.ExtraSelection()
            line_color = QColor(getattr(self, "theme", get_theme(self.is_dark))["bg_btn" if self.is_dark else "bg_card_alt"])
            selection.format.setBackground(line_color)
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            extra_selections.append(selection)
        self.setExtraSelections(extra_selections)

    def gutter_paint_event(self, event):
        painter = QPainter(self.gutter)
        t = getattr(self, "theme", get_theme(self.is_dark))
        bg_col = QColor(t["bg_card_alt"] if self.is_dark else t["bg_input"])
        painter.fillRect(event.rect(), bg_col)

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())

        small_font = QFont("Segoe UI", 9)
        painter.setFont(small_font)

        line_num_col = QColor(t["border_subtle"] if self.is_dark else "#a5a5ae")
        muted_col = QColor(t["text_muted"])
        good_col, long_col = QColor(tone_colors(t, "ok")[0]), QColor(tone_colors(t, "warn")[0])

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                line_text = block.text().strip()
                is_header = line_text.startswith("[") and line_text.endswith("]")

                # Draw Line number in muted grey
                painter.setPen(line_num_col)
                painter.drawText(4, top, 24, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(block_number + 1))

                # Syllable count for sung lines
                if line_text and not is_header:
                    syl_count = count_line_syllables(line_text)
                    if syl_count > 0:
                        if syl_count in (7, 8):
                            painter.setPen(good_col)  # classic Khmer / ballad meter
                        elif syl_count in (4, 5):
                            painter.setPen(QColor(t["text_accent"]))  # fast rhythm: Kantrum, Kakagati
                        elif syl_count > 13:
                            painter.setPen(long_col)  # hard to sing in one breath
                        else:
                            painter.setPen(muted_col)
                        painter.drawText(34, top, self.gutter.width() - 46, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(syl_count))

            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def _on_text_changed(self):
        self.gutter.update()
        text = self.toPlainText()
        analysis = LyricMeterAnalyzer.analyze(text)
        self.text_analyzed.emit(analysis)


class EditorPanel(QWidget):
    rewrite_requested = pyqtSignal(str, str)  # selected_text, instruction
    metronome_state_changed = pyqtSignal(bool)
    visual_arranger_requested = pyqtSignal()
    transpose_requested = pyqtSignal(int)      # semitones (-1, +1)
    rhyme_search_requested = pyqtSignal(str)   # word
    clone_song_requested = pyqtSignal()
    download_suno_requested = pyqtSignal()
    copy_style_requested = pyqtSignal()
    copy_lyrics_requested = pyqtSignal()
    focus_toggle_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.metronome = StudioMetronome(120)
        self.version_manager = VersionManager()
        self.current_take_name = "Take 1 (Main)"
        self.theme = get_theme(True)
        self._narrow = False
        self.is_dark = True

        # Media player for attached Suno/Udio audio stem
        self.stem_player = QMediaPlayer()
        self.stem_audio_output = QAudioOutput()
        self.stem_player.setAudioOutput(self.stem_audio_output)
        self.stem_player.positionChanged.connect(self._on_stem_position_changed)
        self.stem_player.durationChanged.connect(self._on_stem_duration_changed)
        self.stem_player.playbackStateChanged.connect(self._on_stem_state_changed)
        self.attached_audio_path = None

        self._init_ui()
        self._connect_metronome()
        self.apply_theme(self.theme)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 6, 8)
        layout.setSpacing(8)
        hand = Qt.CursorShape.PointingHandCursor

        # ── 1. Title and takes ──
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        self.title_input = QLineEdit("Untitled Song")
        self.title_input.setMinimumWidth(150)
        self.title_input.setFixedHeight(34)
        self.title_input.textChanged.connect(self.title_input.setToolTip)
        top_bar.addWidget(self.title_input, stretch=1)

        self.take_combo = QComboBox()
        self.take_combo.addItems(self.version_manager.list_takes())
        self.take_combo.setFixedHeight(32)
        self.take_combo.setMinimumWidth(110)
        self.take_combo.setToolTip("Switch between takes of this song")
        self.take_combo.currentTextChanged.connect(self._on_take_switched)
        top_bar.addWidget(self.take_combo)

        self.btn_takes = QPushButton("Takes ▾")
        self.btn_takes.setToolTip("Add, duplicate, compare or delete takes")
        takes_menu = QMenu(self)
        takes_menu.addAction("New empty take…", self._on_add_take)
        takes_menu.addAction("Duplicate this take", self._on_dup_take)
        takes_menu.addAction("Compare two takes (A/B)…", self._open_take_compare_dialog)
        takes_menu.addSeparator()
        takes_menu.addAction("Delete this take…", self._on_del_take)
        self.btn_takes.setMenu(takes_menu)
        top_bar.addWidget(self.btn_takes)

        # Shows or hides the panel beside the lyrics; MainWindow owns the panel
        self.btn_focus_mode = QPushButton()
        self.btn_focus_mode.setCheckable(True)
        self.btn_focus_mode.setFixedWidth(34)
        self.btn_focus_mode.setToolTip("Focus: hide the side panel for full-width writing [Ctrl+F]")
        self.btn_focus_mode.clicked.connect(self.focus_toggle_requested.emit)
        top_bar.addWidget(self.btn_focus_mode)
        layout.addLayout(top_bar)

        # ── 2. Toolbar ──
        tool_row = QHBoxLayout()
        tool_row.setSpacing(6)

        self.btn_insert = QPushButton("Insert ▾")
        self.btn_insert.setToolTip("Insert section tags, hooks, song templates and vocal cues at the cursor")
        self.btn_insert.setMenu(self._build_insert_menu())
        tool_row.addWidget(self.btn_insert)

        self.btn_chords_menu = QPushButton("Chords ▾")
        self.btn_chords_menu.setToolTip("Insert, hear and transpose chords")
        self.btn_chords_menu.setMenu(self._build_chords_menu())
        tool_row.addWidget(self.btn_chords_menu)

        self.btn_tempo = QPushButton("Tempo")
        self.btn_tempo.setCheckable(True)
        self.btn_tempo.setToolTip("Metronome, groove and the attached audio track")
        self.btn_tempo.toggled.connect(lambda on: self.metro_frame.setVisible(on))
        tool_row.addWidget(self.btn_tempo)

        self.btn_song_tools = QPushButton("Tools ▾")
        self.btn_song_tools.setToolTip("Melody guide, scratch vocal, humanize, clone, cover art and more")
        self.btn_song_tools.setMenu(self._build_song_tools_menu())
        tool_row.addWidget(self.btn_song_tools)

        tool_row.addStretch(1)

        self.btn_copy_style = QPushButton("Copy style")
        self.btn_copy_style.setToolTip("Copy the Suno / Udio style prompt")
        self.btn_copy_style.clicked.connect(self.copy_style_requested.emit)
        tool_row.addWidget(self.btn_copy_style)

        self.btn_copy_lyrics = QPushButton("Copy lyrics")
        self.btn_copy_lyrics.setToolTip("Copy the full lyric sheet for Suno [Ctrl+Shift+C]")
        self.btn_copy_lyrics.clicked.connect(self.copy_lyrics_requested.emit)
        tool_row.addWidget(self.btn_copy_lyrics)

        self.btn_copy_more = QPushButton()
        self.btn_copy_more.setFixedWidth(32)
        self.btn_copy_more.setToolTip("More copy options")
        copy_menu = QMenu(self)
        copy_menu.addAction("Copy style prompt", self.copy_style_requested.emit)
        copy_menu.addAction("Copy for singers (no tags or chords)", self._copy_clean_lyrics)
        self.btn_copy_more.setMenu(copy_menu)
        tool_row.addWidget(self.btn_copy_more)
        layout.addLayout(tool_row)

        self._toolbar_buttons = [
            (self.btn_takes, None), (self.btn_focus_mode, "panel_right"), (self.btn_insert, "tag"),
            (self.btn_chords_menu, "chord"), (self.btn_tempo, "tempo"), (self.btn_song_tools, "tools"),
            (self.btn_copy_style, "copy"), (self.btn_copy_lyrics, "copy"), (self.btn_copy_more, "more"),
        ]
        for btn, _icon in self._toolbar_buttons:
            btn.setFixedHeight(32)
            btn.setCursor(hand)

        # ── 3. Tempo and audio row (shown by the Tempo button) ──
        self.metro_frame = self._build_tempo_row()
        self.metro_frame.setVisible(False)
        layout.addWidget(self.metro_frame)

        # ── 4. Jump to a section ──
        self.section_jump_frame = QFrame()
        self.section_jump_frame.setObjectName("sectionJumpFrame")
        self.section_jump_frame.setVisible(False)
        self.section_jump_frame.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.section_jump_layout = QHBoxLayout(self.section_jump_frame)
        self.section_jump_layout.setContentsMargins(0, 0, 0, 0)
        self.section_jump_layout.setSpacing(4)
        layout.addWidget(self.section_jump_frame)

        # ── 5. Lyrics with syllable gutter ──
        self.editor = LyricCodeEditor()
        self.editor.text_analyzed.connect(self._on_analysis_updated)
        self.editor.selectionChanged.connect(self._on_selection_changed)
        layout.addWidget(self.editor, stretch=1)

        # ── 6. One status line: song stats, scores and selection actions ──
        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(6)
        self.stats_label = ElidedLabel("0 words")
        stats_layout.addWidget(self.stats_label, stretch=1)

        self.btn_hit_score = QPushButton("Hit 85%")
        self.btn_hit_score.setToolTip("Commercial hit potential and AI vocal safety. Click for details.")
        self.btn_hit_score.clicked.connect(self._open_hit_inspector)
        stats_layout.addWidget(self.btn_hit_score)

        self._stats_text = "0 words"
        self._detected_cliches = []
        self.btn_cliche_check = QPushButton("Fresh")
        self.btn_cliche_check.clicked.connect(self._on_cliche_badge_clicked)
        stats_layout.addWidget(self.btn_cliche_check)

        self.btn_rhyme_sel = QPushButton("Rhymes")
        self.btn_rhyme_sel.setToolTip("Find rhymes for the selected word")
        self.btn_rhyme_sel.setEnabled(False)
        self.btn_rhyme_sel.clicked.connect(self._lookup_rhyme_for_selection)
        stats_layout.addWidget(self.btn_rhyme_sel)

        self.btn_rewrite_menu = QPushButton("Refine ▾")
        self.btn_rewrite_menu.setToolTip("Select lines to rewrite them with Gemini, or humanize the whole song")
        self.btn_rewrite_menu.setMenu(self._build_refine_menu())
        stats_layout.addWidget(self.btn_rewrite_menu)

        for btn in (self.btn_hit_score, self.btn_cliche_check, self.btn_rhyme_sel, self.btn_rewrite_menu):
            btn.setFixedHeight(28)
            btn.setCursor(hand)
        layout.addLayout(stats_layout)

    # ── Menus ──
    def _add_tag_submenu(self, menu: QMenu, title: str, entries) -> QMenu:
        """Submenu whose entries insert text; an entry is a tag or a (label, text) pair."""
        sub = menu.addMenu(title)
        for entry in entries:
            label, text = entry if isinstance(entry, tuple) else (entry, entry)
            sub.addAction(label, lambda t=text: self.insert_section_tag(t))
        return sub

    def _build_insert_menu(self) -> QMenu:
        menu = QMenu(self)
        self._add_tag_submenu(menu, "Section", [
            "[Intro: Atmospheric Instrumental Build]",
            "[Verse 1: Intimate Storytelling Vocal]",
            "[Pre-Chorus: Rising Drum Build & Tension]",
            "[Chorus: Anthemic Earworm Hook, Full Harmonies]",
            "[Post-Chorus: Catchy Vocal Chant]",
            "[Verse 2: Bass & Drums Lock In]",
            "[Bridge: Stripped Emotional Breakdown]",
            "[Guitar / Synth Solo]",
            "[Final Chorus: Key Change +1, Maximum Energy]",
            "[Outro: Fading Reverb Tail]",
            "[End]",
        ])
        self._add_tag_submenu(menu, "Khmer section", [
            "[អារម្ភកថា: Intro - សំឡេងទ្រ និងព្យាណូ]",
            "[វគ្គ១: Verse 1 - សំឡេងស្រទន់]",
            "[វគ្គ២: Verse 2 - ចង្វាក់រលូន]",
            "[តភ្ជាប់: Pre-Chorus - ចង្វាក់កើនឡើង]",
            "[បន្ទរ: Chorus - អារម្មណ៍ឡើងខ្ពស់ ស្គរបុកពេញ]",
            "[តភ្ជាប់ផ្លាស់ប្តូរ: Bridge - សំឡេងកូតទ្រកំសត់]",
            "[បញ្ចប់: Outro - សំឡេងស្រុតចុះបន្តិចម្តងៗ]",
        ])
        self._add_tag_submenu(menu, "Vocal and dynamics", [
            "[Whisper - intimate]", "[Belting - powerful peak]", "[Falsetto Run]",
            "[Harmonies & Backing Vocals]", "[Call & Response]", "[Autotune Heavy]",
            "[808 Bass Drop]", "[Key Change +1]", "[Epic Guitar Solo]",
            "[Tape Stop Effect]", "[Vinyl Crackle]", "[Crowd Cheers & Atmosphere]",
        ])
        self._add_tag_submenu(menu, "Suno cue", [
            "[Intro - atmospheric build]", "[Drop - full energy]", "[Bass Drop]",
            "[Guitar Solo]", "[Acoustic Breakdown]", "[Key Change +1]",
            "[Vocal Ad-libs]", "[Fade Out - reverb tail]",
        ])
        menu.addSeparator()
        self._add_tag_submenu(menu, "Hook starter", [
            ("Midnight Neon Pop Chorus", "[Chorus: Anthemic Pop Hook]\nUnderneath the midnight neon lights\nWe are turning broken yesterdays to flights\nHands up through the sunroof, racing with the dawn\nYeah, we keep on burning long after the storm is gone!"),
            ("Confessional Heartbreak Chorus", "[Chorus: Soaring Emotional Belt]\nI still see your jacket on the kitchen chair\nBreathing in a memory that isn't really there\nIf moving on is easy like you said it'd be\nWhy does every green light still remind you of me?"),
            ("Melodic 808 Trap / R&B Hook", "[Chorus: Melodic Trap Flow, 808 Sub]\nPenthouse rain falling on the window pane\nTen thousand miles just to outrun the pain\nEverybody talking like they know my name\nNothing in the skyline ever stays the same"),
            ("Pre-Chorus Tension Riser", "[Pre-Chorus: Snare Roll & Rising Synth]\nHeart beats faster as the static clears\nTrading all the silence for the open years\nHold your breath and count it down from three—"),
            ("Vulnerable Bridge Twist", "[Bridge: Stripped Piano & Whispered Vocal]\nMaybe we were never meant to play it safe\nMaybe every scar is just a sacred place\n(Drums crash back in — Full Wall of Sound!)"),
        ])
        blueprints = menu.addMenu("Hit song template")
        for bp_name in SONG_BLUEPRINTS.keys():
            blueprints.addAction(strip_emoji(bp_name), lambda name=bp_name: self._load_blueprint(name))
        return menu

    def _build_chords_menu(self) -> QMenu:
        menu = QMenu(self)
        insert = menu.addMenu("Insert chord")
        for ch in [
            "Am", "C", "F", "G", "Dm", "Em", "Bb", "D", "A", "E",
            "Cmaj7", "Dm7", "G7", "Am7", "Fmaj7", "E7", "F#m", "Bm", "Gm",
        ]:
            insert.addAction(f"[{ch}]", lambda c=ch: self._insert_chord_at_cursor(c))
        insert.addSeparator()
        insert.addAction("Custom chord…", self._prompt_custom_chord)

        self.menu_song_chords = menu.addMenu("Hear a chord in this song")
        self.menu_song_chords.setEnabled(False)
        menu.addAction("Play the song's chords", self._audition_lyrics_chords)
        menu.addSeparator()
        menu.addAction("Transpose down 1 semitone", lambda: self._on_transpose(-1))
        menu.addAction("Transpose up 1 semitone", lambda: self._on_transpose(1))
        menu.addSeparator()
        menu.addAction("Chord soundboard…", self._open_chord_soundboard)
        return menu

    def _build_song_tools_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for label, slot, tip in (
            ("Melody guide and sheet music…", self._open_melody_guide, "Vocal topline guide with MIDI and MusicXML export"),
            ("Scratch vocal…", self._open_scratch_vocalist, "Hear the lyrics sung by neural Khmer and international voices"),
            ("Khmer poetic meter…", self._open_khmer_poetry_meter, "ពាក្យ៧, ពាក្យ៨, ព្រហ្មគីតិ, កាកគតិ, ភុជង្គលីលា"),
            ("Cover art…", self._open_cover_art_generator, "Album cover and YouTube thumbnail (1:1 and 16:9)"),
            (None, None, None),
            ("Humanize whole song", self._humanize_entire_lyrics, "Adds breath marks, pauses and sensory detail"),
            ("Clone this song…", self.clone_song_requested.emit, "New original lyrics and chords with the same story"),
            ("Open visual arranger", self.visual_arranger_requested.emit, "Timeline and chords"),
        ):
            if label is None:
                menu.addSeparator()
            else:
                menu.addAction(label, slot).setToolTip(tip)
        return menu

    def _build_refine_menu(self) -> QMenu:
        menu = QMenu(self)
        self._selection_actions = [
            menu.addAction(label, lambda text=instruction: self._trigger_rewrite(text))
            for label, instruction in (
                ("Make more rhythmic and punchy", "Make more rhythmic, punchy, and lock tight into musical tempo"),
                ("Elevate poetry and metaphors", "Elevate lyrical poetry, deeper imagery, and vivid sensory metaphors"),
                ("Strengthen end rhymes", "Strengthen end-rhymes and multi-syllabic cadences"),
                ("Adapt to poetic Khmer (កំណាព្យខ្មែរ)", "Adapt and translate into authentic poetic Khmer lyrics (បទកាកគតិ ឬ ពាក្យ៧) preserving song meter"),
                ("Adapt to Billboard English", "Translate and culturally adapt into Billboard English radio hit lyrics"),
                ("Add singer ad-libs and dynamics", "Insert authentic vocal cues, harmonies, and ad-libs in brackets"),
            )
        ]
        self._selection_actions.append(menu.addAction("Humanize selection", self._trigger_humanize_selection))
        for act in self._selection_actions:
            act.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Humanize whole song", self._humanize_entire_lyrics)
        return menu

    def _build_tempo_row(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("metroFrame")
        # One line when there is room, two lines in a narrow window (see resizeEvent)
        self._tempo_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, frame)
        self._tempo_layout.setContentsMargins(8, 6, 8, 6)
        self._tempo_layout.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(6)
        audio_row = QHBoxLayout()
        audio_row.setSpacing(6)
        self._tempo_layout.addLayout(row)
        self._tempo_layout.addLayout(audio_row, stretch=1)
        hand = Qt.CursorShape.PointingHandCursor

        self.metro_led = QLabel("●")
        row.addWidget(self.metro_led)

        self.btn_metro_toggle = QPushButton("Metronome")
        self.btn_metro_toggle.clicked.connect(self._toggle_metronome)
        row.addWidget(self.btn_metro_toggle)

        self.metro_bpm_spin = QSpinBox()
        self.metro_bpm_spin.setRange(40, 240)
        self.metro_bpm_spin.setValue(120)
        self.metro_bpm_spin.setSuffix(" BPM")
        self.metro_bpm_spin.setMinimumWidth(86)
        self.metro_bpm_spin.valueChanged.connect(lambda v: self.metronome.set_bpm(v))
        row.addWidget(self.metro_bpm_spin)

        self.btn_tap = QPushButton("Tap")
        self.btn_tap.setToolTip("Tap the tempo")
        self.btn_tap.clicked.connect(self._on_tap_clicked)
        row.addWidget(self.btn_tap)

        self.metro_sig_combo = QComboBox()
        self.metro_sig_combo.addItems(["4/4", "3/4", "6/8"])
        self.metro_sig_combo.setMinimumWidth(62)
        self.metro_sig_combo.currentIndexChanged.connect(self._on_time_sig_changed)
        row.addWidget(self.metro_sig_combo)

        self.combo_groove = QComboBox()
        self.combo_groove.addItems(RhythmEngine.get_available_grooves())
        self.combo_groove.setMinimumWidth(80)
        self.combo_groove.setMaximumWidth(190)
        self.combo_groove.setToolTip("Khmer or pop rhythm loop that follows the tempo")
        self.combo_groove.currentTextChanged.connect(self._on_groove_changed)
        row.addWidget(self.combo_groove)

        self.btn_load_stem = QPushButton("Audio ▾")
        self.btn_load_stem.setToolTip("Attach a Suno or Udio song to play along with the lyrics")
        audio_menu = QMenu(self)
        audio_menu.addAction("Attach audio file…", self._attach_audio_stem)
        audio_menu.addAction("Download from Suno link…  [Ctrl+Shift+D]", self.download_suno_requested.emit)
        self.btn_load_stem.setMenu(audio_menu)
        audio_row.addWidget(self.btn_load_stem)
        self.btn_download_stem = QPushButton()
        self.btn_download_stem.setToolTip("Download a song from a Suno link")
        self.btn_download_stem.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_stem.setFixedSize(30, 28)
        self.btn_download_stem.clicked.connect(self.download_suno_requested.emit)
        audio_row.addWidget(self.btn_download_stem)

        self.btn_play_stem = QPushButton()
        self.btn_play_stem.setEnabled(False)
        self.btn_play_stem.setToolTip("Play or pause the attached audio")
        self.btn_play_stem.setFixedWidth(30)
        self.btn_play_stem.clicked.connect(self._toggle_stem_playback)
        audio_row.addWidget(self.btn_play_stem)

        self.stem_slider = QSlider(Qt.Orientation.Horizontal)
        self.stem_slider.setRange(0, 1000)
        self.stem_slider.setMinimumWidth(50)
        self.stem_slider.setEnabled(False)
        self.stem_slider.sliderMoved.connect(self._seek_stem)
        audio_row.addWidget(self.stem_slider, stretch=1)

        self.lbl_stem_time = QLabel("0:00")
        audio_row.addWidget(self.lbl_stem_time)

        self.btn_remove_stem = QPushButton()
        self.btn_remove_stem.setToolTip("Detach the audio track")
        self.btn_remove_stem.setFixedWidth(28)
        self.btn_remove_stem.setVisible(False)
        self.btn_remove_stem.clicked.connect(self._remove_audio_stem)
        audio_row.addWidget(self.btn_remove_stem)

        for w in (self.btn_metro_toggle, self.metro_bpm_spin, self.btn_tap, self.metro_sig_combo,
                  self.combo_groove, self.btn_load_stem, self.btn_play_stem, self.btn_remove_stem):
            w.setFixedHeight(28)
        for b in (self.btn_metro_toggle, self.btn_tap, self.btn_load_stem, self.btn_play_stem, self.btn_remove_stem):
            b.setCursor(hand)
        return frame

    # ── Metronome Event Handlers ──
    def _connect_metronome(self):
        self.metronome.beat_pulse.connect(self._on_metro_beat)
        self.metronome.bpm_changed.connect(lambda bpm: self.metro_bpm_spin.setValue(bpm))

    def _toggle_metronome(self):
        running = self.metronome.toggle()
        groove_name = self.combo_groove.currentText()
        self._style_metro_button(running)
        if running:
            if groove_name != "Off (Standard Metronome)":
                RhythmEngine.play_groove(groove_name, self.metro_bpm_spin.value())
        else:
            self._set_metro_led(0)
            RhythmEngine.stop_groove()
        self.metronome_state_changed.emit(running)

    def _on_groove_changed(self, groove_name: str):
        if groove_name != "Off (Standard Metronome)":
            def_bpm = RhythmEngine.get_groove_default_bpm(groove_name)
            self.metro_bpm_spin.setValue(def_bpm)
            if self.metronome.is_running:
                RhythmEngine.play_groove(groove_name, def_bpm)
        else:
            RhythmEngine.stop_groove()

    # ── Stem Player Handlers ──
    def load_audio_stem(self, path: str):
        """Programmatically attach a local audio file (e.g. from Suno Browser downloads)."""
        if not path or not Path(path).exists():
            return
        self.attached_audio_path = str(path)
        p = Path(path)
        self.stem_slider.setToolTip(f"Attached audio: {p.name}")
        self.btn_play_stem.setEnabled(True)
        self.stem_slider.setEnabled(True)
        self.btn_remove_stem.setVisible(True)
        self.stem_player.setSource(QUrl.fromLocalFile(str(path)))

    def _attach_audio_stem(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Attach Suno / Udio Master Audio", "", "Audio Files (*.mp3 *.wav *.m4a *.ogg);;All Files (*.*)"
        )
        if not path:
            return
        self.load_audio_stem(path)

    def _toggle_stem_playback(self):
        from PyQt6.QtMultimedia import QMediaPlayer
        if self.stem_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.stem_player.pause()
        else:
            self.stem_player.play()

    def _on_stem_state_changed(self, state):
        self._style_stem_button()

    def _on_stem_position_changed(self, pos: int):
        dur = self.stem_player.duration()
        if dur > 0 and not self.stem_slider.isSliderDown():
            val = int((pos / dur) * 1000)
            self.stem_slider.setValue(val)
        self._update_stem_time(pos, dur)

    def _on_stem_duration_changed(self, dur: int):
        pos = self.stem_player.position()
        self._update_stem_time(pos, dur)

    def _update_stem_time(self, pos: int, dur: int):
        cur_m, cur_s = divmod(pos // 1000, 60)
        tot_m, tot_s = divmod(dur // 1000, 60)
        self.lbl_stem_time.setText(f"{cur_m:02d}:{cur_s:02d} / {tot_m:02d}:{tot_s:02d}")

    def _seek_stem(self, val: int):
        dur = self.stem_player.duration()
        if dur > 0:
            target_pos = int((val / 1000.0) * dur)
            self.stem_player.setPosition(target_pos)

    def _remove_audio_stem(self):
        self.stem_player.stop()
        self.stem_player.setSource(QUrl())
        self.attached_audio_path = None
        self.stem_slider.setToolTip("")
        self.lbl_stem_time.setText("0:00 / 0:00")
        self.btn_play_stem.setEnabled(False)
        self.stem_slider.setEnabled(False)
        self.btn_remove_stem.setVisible(False)

    def _open_hit_inspector(self):
        from app.ui.hit_analyzer_dialog import HitAnalyzerDialog
        dlg = HitAnalyzerDialog(self.editor.toPlainText(), bpm=self.metro_bpm_spin.value(), theme_or_dark=self.editor.is_dark, parent=self)
        dlg.exec()

    def _on_metro_beat(self, beat: int, total: int):
        self._set_metro_led(beat)

    def _on_tap_clicked(self):
        bpm = self.metronome.tap()
        self.btn_tap.setText(f"Tap ({bpm})")

    def _on_time_sig_changed(self, idx: int):
        if idx == 0:
            self.metronome.set_time_signature(4)
        elif idx == 1:
            self.metronome.set_time_signature(3)
        elif idx == 2:
            self.metronome.set_time_signature(6)

    # ── Take Version Management ──
    def _on_take_switched(self, new_take: str):
        if not new_take:
            return
        # Save current take
        self.version_manager.save_take(self.current_take_name, self.editor.toPlainText())
        self.current_take_name = new_take
        # Load new take
        take_content = self.version_manager.get_take(new_take)
        self.editor.setPlainText(take_content)

    def _on_add_take(self):
        name, ok = QInputDialog.getText(self, "New Take", "Enter name for new take:", text=f"Take {len(self.version_manager.list_takes()) + 1}")
        if ok and name.strip():
            created_name = self.version_manager.add_take(name.strip(), "")
            self.take_combo.blockSignals(True)
            self.take_combo.clear()
            self.take_combo.addItems(self.version_manager.list_takes())
            self.take_combo.setCurrentText(created_name)
            self.take_combo.blockSignals(False)
            self._on_take_switched(created_name)

    def _on_dup_take(self):
        dup_name = self.version_manager.duplicate_take(self.current_take_name)
        self.take_combo.blockSignals(True)
        self.take_combo.clear()
        self.take_combo.addItems(self.version_manager.list_takes())
        self.take_combo.setCurrentText(dup_name)
        self.take_combo.blockSignals(False)
        self._on_take_switched(dup_name)

    def _on_del_take(self):
        takes = self.version_manager.list_takes()
        if len(takes) <= 1:
            QMessageBox.information(self, "Cannot Delete", "You must keep at least one take.")
            return
        reply = QMessageBox.question(
            self,
            "Delete Take",
            f"Are you sure you want to delete '{self.current_take_name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            to_remove = self.current_take_name
            self.version_manager.delete_take(to_remove)
            remaining = self.version_manager.list_takes()
            next_take = remaining[0]
            self.take_combo.blockSignals(True)
            self.take_combo.clear()
            self.take_combo.addItems(remaining)
            self.take_combo.setCurrentText(next_take)
            self.take_combo.blockSignals(False)
            self._on_take_switched(next_take)

    # ── Chord Insertion & Audition ──
    def _insert_chord_at_cursor(self, chord: str):
        cursor = self.editor.textCursor()
        cursor.insertText(f"[{chord}] ")
        AudioChordSynthesizer.play_chord(chord)
        self.editor.setFocus()

    def _prompt_custom_chord(self):
        chord, ok = QInputDialog.getText(self, "Insert Custom Chord", "Enter chord symbol (e.g. F#m7, Dsus4, G/B):")
        if ok and chord.strip():
            clean = chord.strip().replace("[", "").replace("]", "")
            self._insert_chord_at_cursor(clean)

    def _on_transpose(self, semitones: int):
        cur_text = self.editor.toPlainText()
        if cur_text.strip():
            new_text = ChordEngine.transpose_lyric_sheet(cur_text, semitones)
            self.editor.setPlainText(new_text)
        self.transpose_requested.emit(semitones)

    def _audition_lyrics_chords(self):
        """Extract all unique chords present in the lyrics and audition them in progression."""
        text = self.editor.toPlainText()
        chord_matches = re.findall(r'\[([A-G][#b]?(m|maj|min|dim|aug|sus[24]?|[0-9])*(/[A-G][#b]?)?)\]', text)
        chords = [m[0] for m in chord_matches]
        if not chords:
            # Fallback to standard pop progression
            chords = ["Am", "F", "C", "G"]
        bpm_val = self.metro_bpm_spin.value()
        AudioChordSynthesizer.play_progression(chords[:8], bpm=bpm_val)

    def _copy_clean_lyrics(self):
        """Strip all [bracket] metatags and chords for singers, and copy to clipboard."""
        text = self.editor.toPlainText()
        lines = []
        for line in text.splitlines():
            cleaned = re.sub(r'\[[^\]]*\]', '', line).strip()
            if cleaned:
                lines.append(cleaned)
            elif not line.strip():
                lines.append("")
        clean_text = "\n".join(lines).strip()
        if clean_text:
            QApplication.clipboard().setText(clean_text)
            self._flash_text(self.btn_copy_lyrics, "✓ Copied")

    def _flash_text(self, btn: QPushButton, text: str):
        """Shows a short confirmation on a button, then its own label again."""
        if btn.property("restingText") is None:
            btn.setProperty("restingText", btn.text())
        btn.setText(text)
        QTimer.singleShot(1800, btn, lambda: btn.setText(btn.property("restingText")))

    def insert_section_tag(self, tag: str):
        cursor = self.editor.textCursor()
        cursor.insertText(f"\n{tag}\n")
        self.editor.setFocus()

    def get_title(self) -> str:
        return self.title_input.text().strip() or "Untitled Song"

    def set_title(self, title: str):
        self.title_input.setText(title)
        self.title_input.setCursorPosition(0)

    def get_lyrics(self) -> str:
        return self.editor.toPlainText()

    def set_lyrics(self, lyrics: str):
        self.editor.setPlainText(lyrics)
        self.version_manager.save_take(self.current_take_name, lyrics)

    def get_takes_state(self) -> tuple:
        """Return (takes_dict, current_take_name) with current editor text synced."""
        self.version_manager.save_take(self.current_take_name, self.editor.toPlainText())
        return dict(self.version_manager.takes), self.current_take_name

    def set_takes_state(self, takes: dict, current_take: str = ""):
        """Restore multi-take lyric versions and select the active take."""
        if not takes or not isinstance(takes, dict):
            return
        clean_takes = {str(k): str(v or "") for k, v in takes.items() if str(k).strip()}
        if not clean_takes:
            return
        self.version_manager.takes = clean_takes
        target = current_take if current_take in clean_takes else next(iter(clean_takes.keys()))
        self.current_take_name = target
        self.version_manager.current_take = target
        self.take_combo.blockSignals(True)
        self.take_combo.clear()
        self.take_combo.addItems(self.version_manager.list_takes())
        self.take_combo.setCurrentText(target)
        self.take_combo.blockSignals(False)
        self.editor.setPlainText(clean_takes.get(target, ""))

    def insert_text_at_cursor(self, text: str):
        cursor = self.editor.textCursor()
        cursor.insertText(text)

    def replace_selection(self, new_text: str):
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            cursor.insertText(new_text)

    def _on_selection_changed(self):
        cursor = self.editor.textCursor()
        has_sel = cursor.hasSelection()
        self.btn_rhyme_sel.setEnabled(has_sel)
        for act in self._selection_actions:
            act.setEnabled(has_sel)
        if has_sel:
            sel_text = cursor.selectedText()
            line_count = len(sel_text.split("\u2029"))
            self.stats_label.setText(
                f"Selected: {len(sel_text.split())} words · {line_count} line{'s' if line_count != 1 else ''}")
        else:
            self.stats_label.setText(self._stats_text)

    def _lookup_rhyme_for_selection(self):
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            return
        sel_text = cursor.selectedText().replace("\u2029", " ").strip()
        words = re.findall(r'[a-zA-Z\u1780-\u17FF]+', sel_text)
        if words:
            last_word = words[-1]
            self.rhyme_search_requested.emit(last_word)

    def _humanize_entire_lyrics(self):
        from app.humanizer_engine import HumanizerEngine
        curr = self.editor.toPlainText()
        if not curr.strip():
            return
        h_lyrics = HumanizerEngine.humanize_lyrics_locally(curr, "English")
        self.editor.setPlainText(h_lyrics)
        self._flash_text(self.btn_rewrite_menu, "✓ Humanized")

    def _trigger_humanize_selection(self):
        cursor = self.editor.textCursor()
        selected_text = cursor.selectedText()
        if not selected_text.strip():
            return
        from app.humanizer_engine import HumanizerEngine
        h_text = HumanizerEngine.humanize_lyrics_locally(selected_text.replace('\u2029', '\n'), "English")
        cursor.insertText(h_text)

    def _trigger_rewrite(self, instruction: str):
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText().replace("\u2029", "\n")
            self.rewrite_requested.emit(text, instruction)

    def _on_analysis_updated(self, analysis: dict):
        text = self.editor.toPlainText()
        words = len([w for w in text.split() if not (w.startswith("[") and w.endswith("]"))])
        bpm = self.metro_bpm_spin.value()

        # Estimated running time from the syllable count and tempo
        seconds_per_beat = 60.0 / max(40, bpm)
        total_syl = analysis['total_syllables']
        est_bars = max(2, total_syl / 8.0) if total_syl > 0 else 0
        mins, secs = divmod(int(est_bars * (4 * seconds_per_beat)), 60)

        self._update_song_chords(text)
        parts = [
            f"{words} words", f"{analysis['total_lines']} lines", f"about {mins}:{secs:02d}",
            f"Flow {analysis['flow_score']}%",
        ]
        if words >= 10:
            from app.humanizer_engine import HumanizerEngine
            parts.append(f"Human {HumanizerEngine.score_human_authenticity(text)['overall_score']}%")
        parts += [
            f"{total_syl} syllables ({analysis['avg_syllables']} per line)", f"{len(self._song_chords)} chords",
        ]
        self._stats_text = " · ".join(parts)
        self.stats_label.setText(self._stats_text)
        self.stats_label.setToolTip("\n".join(parts))

        self.btn_hit_score.setText(f"Hit {HitAnalyzer.analyze(text, bpm)['hit_score']}%")
        self._update_cliche_badge(text)
        self._update_section_jump_bar(text)

    def _update_cliche_badge(self, lyrics_text: str):
        if len(lyrics_text.strip()) < 20:
            self._detected_cliches = []
            self.btn_cliche_check.setText("Fresh")
            self.btn_cliche_check.setToolTip("Checks for overused AI phrases as you write")
        else:
            from app.anti_cliche_engine import AntiClicheEngine
            nov = AntiClicheEngine.calculate_novelty_score(self.get_title(), lyrics_text)
            hits = self._detected_cliches = nov.get("cliche_hits", [])
            if hits:
                self.btn_cliche_check.setText(f"{len(hits)} cliché{'s' if len(hits) != 1 else ''}")
                self.btn_cliche_check.setToolTip(f"Overused phrases: {', '.join(hits[:6])}\nClick to find or clean them")
            else:
                self.btn_cliche_check.setText(f"Fresh {nov.get('score', 95)}%")
                self.btn_cliche_check.setToolTip("No overused AI phrases found")
        self._style_cliche_badge()

    def _on_cliche_badge_clicked(self):
        hits = getattr(self, "_detected_cliches", [])
        if not hits:
            QMessageBox.information(self, "Authentic Human Lyrics", "No overused AI clichés detected. Your lyrics read clean and original.")
            return
        # Jump to and highlight the first cliché phrase in the editor
        first = hits[0]
        full = self.editor.toPlainText()
        pos = full.lower().find(first.lower())
        if pos >= 0:
            cursor = self.editor.textCursor()
            cursor.setPosition(pos)
            cursor.setPosition(pos + len(first), cursor.MoveMode.KeepAnchor)
            self.editor.setTextCursor(cursor)
            self.editor.centerCursor()
            self.editor.setFocus()
        reply = QMessageBox.question(
            self,
            "AI-Cliché Inspector",
            f"Detected {len(hits)} overused AI phrase(s):\n• " + "\n• ".join(hits[:8]) +
            "\n\nThe first phrase is now highlighted in the editor.\nWould you like to run Humanize Lyrics now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._humanize_entire_lyrics()

    def _update_section_jump_bar(self, lyrics_text: str):
        if not hasattr(self, "section_jump_layout"):
            return
        chord_re = re.compile(r'^[A-G][#b]?(?:m|maj|min|dim|aug|sus[24]?|[0-9])*(?:/[A-G][#b]?)?$')
        markers = []
        for idx, raw_line in enumerate(lyrics_text.split("\n")):
            stripped = raw_line.strip()
            m = re.match(r'^\[([^\]]{2,90})\]$', stripped)
            if m:
                label = m.group(1).strip()
                if not chord_re.match(label):
                    markers.append((idx, label))

        # Avoid unnecessary widget churn if markers are unchanged
        sig = [(i, lbl) for i, lbl in markers]
        if getattr(self, "_last_section_markers", None) == sig:
            return
        self._last_section_markers = sig

        while self.section_jump_layout.count():
            item = self.section_jump_layout.takeAt(0)
            w = item.widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not markers:
            self.section_jump_frame.setVisible(False)
            return

        self.section_jump_frame.setVisible(True)
        section_qss = button_qss(self.theme, "ghost", font=12, pad="1px 8px")
        self._section_buttons = []
        for line_idx, sec_label in markers:
            btn = QPushButton(sec_label.split(":")[0].split(" - ")[0].strip()[:18])
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"Jump to [{sec_label}] (line {line_idx + 1})")
            btn.setFixedHeight(26)
            btn.setStyleSheet(section_qss)
            btn.clicked.connect(lambda _, ln=line_idx: self._jump_to_line(ln))
            self.section_jump_layout.addWidget(btn)
            self._section_buttons.append(btn)

        more = QPushButton("More ▾")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setToolTip("All sections in this song")
        more.setFixedHeight(26)
        more.setStyleSheet(section_qss)
        more_menu = QMenu(more)
        for line_idx, sec_label in markers:
            more_menu.addAction(f"{sec_label}  ·  line {line_idx + 1}", lambda ln=line_idx: self._jump_to_line(ln))
        more.setMenu(more_menu)
        self.section_jump_layout.addWidget(more)
        self._section_more = more
        self.section_jump_layout.addStretch()
        self._fit_section_buttons()

    def _fit_section_buttons(self):
        """Shows as many section buttons as fit; "More" lists all of them when some are hidden."""
        buttons = getattr(self, "_section_buttons", [])
        if not buttons or not self._last_section_markers:
            return
        gap = self.section_jump_layout.spacing()
        room = self.width() - 16
        widths = [b.sizeHint().width() + gap for b in buttons]
        fits_all = sum(widths) <= room
        room -= 0 if fits_all else self._section_more.sizeHint().width() + gap
        used = 0
        for btn, w in zip(buttons, widths):
            used += w
            btn.setVisible(used <= room)
        self._section_more.setVisible(not fits_all)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_section_buttons()
        narrow = self.width() < 720
        self._tempo_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        if narrow != self._narrow:
            self._narrow = narrow
            self.btn_copy_style.setVisible(not narrow)  # stays in the "…" menu
            self.btn_download_stem.setVisible(not narrow)  # stays in the Audio menu
            self._apply_toolbar_icons()

    def _jump_to_line(self, line_index: int):
        block = self.editor.document().findBlockByNumber(line_index)
        if block.isValid():
            cursor = self.editor.textCursor()
            cursor.setPosition(block.position())
            self.editor.setTextCursor(cursor)
            self.editor.centerCursor()
            self.editor.setFocus()

    def _open_take_compare_dialog(self):
        from PyQt6.QtWidgets import QDialog, QPlainTextEdit
        takes, active = self.get_takes_state()
        take_names = list(takes.keys())
        if len(take_names) < 2:
            QMessageBox.information(self, "Compare Takes", "Create or duplicate at least 2 takes first using '+ Take' or 'Dup' to compare A/B drafts.")
            return

        dlg = QDialog(self)
        dlg.setWindowTitle("Compare takes")
        dlg.resize(920, 560)

        root = QVBoxLayout(dlg)
        root.setSpacing(8)

        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("Take A (Left):"))
        cb_a = QComboBox()
        cb_a.addItems(take_names)
        cb_a.setCurrentText(active)
        ctrl.addWidget(cb_a, stretch=1)

        ctrl.addWidget(QLabel("Take B (Right):"))
        cb_b = QComboBox()
        cb_b.addItems(take_names)
        other_idx = 1 if take_names[0] == active else 0
        cb_b.setCurrentIndex(other_idx)
        ctrl.addWidget(cb_b, stretch=1)
        root.addLayout(ctrl)

        panes = QHBoxLayout()
        panes.setSpacing(10)
        txt_a = QPlainTextEdit()
        txt_a.setReadOnly(True)
        txt_b = QPlainTextEdit()
        txt_b.setReadOnly(True)
        panes.addWidget(txt_a, stretch=1)
        panes.addWidget(txt_b, stretch=1)
        root.addLayout(panes, stretch=1)

        lbl_diff = QLabel("")
        set_role(lbl_diff, "hint")
        root.addWidget(lbl_diff)

        def _refresh_ab():
            a_text = takes.get(cb_a.currentText(), "")
            b_text = takes.get(cb_b.currentText(), "")
            txt_a.setPlainText(a_text)
            txt_b.setPlainText(b_text)
            a_lines = [l for l in a_text.splitlines() if l.strip()]
            b_lines = [l for l in b_text.splitlines() if l.strip()]
            diff_lines = sum(1 for i in range(max(len(a_lines), len(b_lines))) if (a_lines[i] if i < len(a_lines) else "") != (b_lines[i] if i < len(b_lines) else ""))
            lbl_diff.setText(f"Take A: {len(a_lines)} lines ({len(a_text.split())} words)  •  Take B: {len(b_lines)} lines ({len(b_text.split())} words)  •  {diff_lines} line(s) differ")

        cb_a.currentTextChanged.connect(lambda _: _refresh_ab())
        cb_b.currentTextChanged.connect(lambda _: _refresh_ab())
        _refresh_ab()

        btns = QHBoxLayout()
        btns.addStretch()
        btn_promote = QPushButton("✓ Use Take B as Active")
        btn_promote.setCursor(Qt.CursorShape.PointingHandCursor)
        set_kind(btn_promote, "primary")
        def _promote_b():
            target_b = cb_b.currentText()
            self.take_combo.setCurrentText(target_b)
            dlg.accept()
        btn_promote.clicked.connect(_promote_b)
        btns.addWidget(btn_promote)

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(dlg.reject)
        btns.addWidget(btn_close)
        root.addLayout(btns)
        dlg.exec()

    def _update_song_chords(self, lyrics_text: str):
        """Lists the chords used in the lyrics under Chords ▸ Hear a chord in this song."""
        from app.chord_soundboard import ChordSoundboardSynthesizer
        chords = ChordSoundboardSynthesizer.extract_chords_from_lyrics(lyrics_text)
        if chords == getattr(self, "_song_chords", None):
            return
        self._song_chords = chords
        self.menu_song_chords.clear()
        self.menu_song_chords.setEnabled(bool(chords))
        for chord in chords:
            self.menu_song_chords.addAction(chord, lambda c=chord: ChordSoundboardSynthesizer.play_chord_async(c))

    def _open_melody_guide(self):
        from app.ui.melody_guide_dialog import MelodyGuideDialog
        lyrics = self.editor.toPlainText()
        title = self.title_input.text().strip() or "Untitled Song"
        bpm = self.metro_bpm_spin.value()
        dlg = MelodyGuideDialog(self, is_dark=self.is_dark, lyrics=lyrics, title=title, bpm=bpm)
        dlg.exec()

    def _open_scratch_vocalist(self):
        from app.ui.scratch_vocalist_dialog import ScratchVocalistDialog
        lyrics = self.editor.toPlainText()
        title = self.title_input.text().strip() or "Untitled Song"
        dlg = ScratchVocalistDialog(self, is_dark=self.is_dark, lyrics=lyrics, title=title)
        dlg.exec()

    def _open_chord_soundboard(self):
        from app.ui.chord_soundboard_view import ChordSoundboardDialog
        lyrics = self.editor.toPlainText()
        dlg = ChordSoundboardDialog(self, is_dark=self.is_dark, initial_lyrics=lyrics)
        dlg.chord_inserted.connect(self._insert_chord_at_cursor)
        dlg.exec()

    def _open_khmer_poetry_meter(self):
        from app.ui.khmer_poetry_dialog import KhmerPoetryMeterDialog
        lyrics = self.editor.toPlainText()
        dlg = KhmerPoetryMeterDialog(self, is_dark=self.is_dark, initial_lyrics=lyrics)
        dlg.text_updated.connect(lambda t: self.editor.insertPlainText(t))
        dlg.exec()

    def _open_cover_art_generator(self):
        from app.ui.cover_art_dialog import CoverArtDialog
        lyrics = self.editor.toPlainText()
        title = self.title_input.text().strip() or "Untitled Song"
        dlg = CoverArtDialog(self, is_dark=self.is_dark, title=title, lyrics=lyrics)
        dlg.exec()

    def _load_blueprint(self, name: str):
        bp = SONG_BLUEPRINTS.get(name)
        if not bp:
            return
        current_text = self.editor.toPlainText().strip()
        if current_text:
            reply = QMessageBox.question(
                self,
                "Load Hit Blueprint",
                f"Load the '{name}' hit structure template?\n\n(Tip: Your previous text remains safely preserved in your takes)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self.set_lyrics(bp.get("template_lyrics", ""))
        self.title_input.setText(name.split("(")[0].strip())
        bpm_str = bp.get("bpm", "120 BPM")
        try:
            bpm_val = int("".join(filter(str.isdigit, bpm_str[:4])))
            self.metro_bpm_spin.setValue(bpm_val)
        except Exception:
            pass

    def _switch_tool_deck(self, index: int):
        """Opens the tempo and audio row (deck 1); the other decks are toolbar menus now."""
        self.btn_tempo.setChecked(index == 1)

    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme = t
        self.theme_key = t["id"]
        self.is_dark = t["is_dark"]
        self.editor.set_theme(t)

        self.title_input.setStyleSheet(f"""
            QLineEdit {{
                background: transparent; color: {t['text_primary']}; border: 1px solid transparent;
                border-radius: 6px; padding: 2px 8px; font-size: 18px; font-weight: 600;
            }}
            QLineEdit:hover {{ border-color: {t['border_subtle']}; }}
            QLineEdit:focus {{ background: {t['bg_input']}; border-color: {t['accent']}; }}
        """)
        fields = field_qss(t)
        for w in (self.take_combo, self.metro_bpm_spin, self.metro_sig_combo, self.combo_groove):
            w.setStyleSheet(fields)

        outline, ghost = button_qss(t), button_qss(t, "ghost")
        for btn, icon in self._toolbar_buttons:
            icon_only = not btn.text()
            btn.setStyleSheet(button_qss(t, "ghost", pad="0px") if icon_only else outline)
        self._apply_toolbar_icons()

        self.metro_frame.setStyleSheet(panel_qss(t, "metroFrame"))
        for btn in (self.btn_tap, self.btn_load_stem):
            btn.setStyleSheet(ghost)
        self.btn_remove_stem.setStyleSheet(button_qss(t, "ghost", pad="0px"))
        self.btn_download_stem.setStyleSheet(button_qss(t, "ghost", pad="0px"))
        set_icon(self.btn_download_stem, "download", t)
        set_icon(self.btn_remove_stem, "close", t)
        self.lbl_stem_time.setStyleSheet(text_qss(t, "hint"))
        self._style_metro_button(self.metronome.is_running)
        self._style_stem_button()
        self._set_metro_led(0)

        self.stats_label.setStyleSheet(text_qss(t, "hint"))
        self.btn_hit_score.setStyleSheet(button_qss(t, "ghost", font=12, pad="2px 8px"))
        self.btn_rhyme_sel.setStyleSheet(button_qss(t, font=12, pad="2px 10px"))
        self.btn_rewrite_menu.setStyleSheet(button_qss(t, "soft", font=12, pad="2px 10px"))
        set_icon(self.btn_rewrite_menu, "refine", t, 15, t["text_accent"])
        self._style_cliche_badge()

        self._last_section_markers = None  # rebuild the section buttons in the new colors
        self._update_section_jump_bar(self.editor.toPlainText())

    def _apply_toolbar_icons(self):
        for btn, icon in self._toolbar_buttons:
            if icon and self._narrow and btn.text():
                btn.setIcon(QIcon())
            elif icon:
                set_icon(btn, icon, self.theme)

    def _style_metro_button(self, running: bool):
        t = self.theme
        self.btn_metro_toggle.setText("Stop" if running else "Metronome")
        self.btn_metro_toggle.setStyleSheet(button_qss(t, "stop" if running else "outline"))
        set_icon(self.btn_metro_toggle, "stop" if running else "play", t, 14,
                 tone_colors(t, "bad")[0] if running else None)

    def _style_stem_button(self):
        t = self.theme
        playing = self.stem_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play_stem.setStyleSheet(button_qss(t, pad="0px"))
        set_icon(self.btn_play_stem, "pause" if playing else "play", t, 14, t["text_primary"])

    def _set_metro_led(self, beat: int):
        t = self.theme
        color = tone_colors(t, "bad")[0] if beat == 1 else t["accent"] if beat > 1 else t["border_subtle"]
        self.metro_led.setStyleSheet(f"color: {color}; font-size: 14px; border: none; background: transparent;")

    def _style_cliche_badge(self):
        self.btn_cliche_check.setStyleSheet(
            badge_qss(self.theme, "warn" if self._detected_cliches else "ok", selector="QPushButton"))
