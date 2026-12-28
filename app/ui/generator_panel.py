"""
Song setup: the "Song" tab of the Editor's side panel.
Presets, genre, language, structure, rhyme scheme and the Generate button.
"""

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QPushButton, QTextEdit, QSpinBox, QScrollArea,
    QFrame, QSizePolicy
)
from PyQt6.QtCore import pyqtSignal, Qt
from app.music_data import (
    WORLD_REGIONS, SONG_STRUCTURES, MOODS, THEMES,
    RHYME_SCHEMES, LANGUAGES, ONE_CLICK_PRESETS
)
from app.ui.styles import get_theme
from app.ui.ui_kit import PlainCombo, button_qss, field_qss, text_qss

class GeneratorPanel(QWidget):
    generate_requested = pyqtSignal(dict)
    demo_requested = pyqtSignal(dict)
    load_skeleton_requested = pyqtSignal(str)

    _GENERATE_LABEL = "Generate song"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_dark = True
        self._init_ui()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Fields scroll on small windows; the actions below stay in reach
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.content = QWidget()
        self.content.setObjectName("songSetupContent")
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(12, 12, 12, 8)
        layout.setSpacing(10)
        self._field_labels = []

        def _setup_combo(cb: QComboBox) -> QComboBox:
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(4)
            cb.setFixedHeight(30)
            # Share the panel width instead of forcing it wider than the panel (clipped right edge)
            cb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            return cb

        def _field(label: str, widget: QWidget) -> QVBoxLayout:
            box = QVBoxLayout()
            box.setSpacing(3)
            lbl = QLabel(label)
            self._field_labels.append(lbl)
            box.addWidget(lbl)
            box.addWidget(widget)
            return box

        def _pair(left: QVBoxLayout, right: QVBoxLayout, stretch=(1, 1)) -> QHBoxLayout:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addLayout(left, stretch[0])
            row.addLayout(right, stretch[1])
            return row

        # ── Preset ──
        self.preset_combo = _setup_combo(PlainCombo())
        self.preset_combo.addItem("— Custom Song Setup —", None)
        en_first_keys = sorted(
            ONE_CLICK_PRESETS.keys(),
            key=lambda k: (
                0 if ONE_CLICK_PRESETS[k].get("language") == "English" and ("🏆" in k or "🍂" in k or "🌌" in k or "🏟️" in k or "🌙" in k or "🎹" in k or "🔥" in k)
                else (1 if ONE_CLICK_PRESETS[k].get("language") == "English" else 2)
            )
        )
        for name in en_first_keys:
            self.preset_combo.addItem(name, name)
        self.preset_combo.currentTextChanged.connect(self._on_preset_selected)
        preset_box = _field("Preset", self.preset_combo)
        self.preset_desc = QLabel("Fills in every field below")
        self.preset_desc.setWordWrap(True)
        preset_box.addWidget(self.preset_desc)
        layout.addLayout(preset_box)

        # ── Style ──
        self.region_combo = _setup_combo(PlainCombo())
        self.region_combo.addItems(list(WORLD_REGIONS.keys()))
        self.region_combo.currentTextChanged.connect(self._on_region_changed)
        self.genre_combo = _setup_combo(PlainCombo())
        self.genre_combo.addItems(["Pop & Synthpop"])
        self.genre_combo.currentTextChanged.connect(self._on_genre_changed)
        layout.addLayout(_pair(_field("Region", self.region_combo), _field("Genre", self.genre_combo)))

        self.genre_desc = QLabel("")
        self.genre_desc.setWordWrap(True)
        layout.addWidget(self.genre_desc)

        # ── Language and tempo ──
        self.lang_combo = _setup_combo(PlainCombo())
        for item in LANGUAGES:
            self.lang_combo.addItem(f"{item['name']} ({item['native']})", item["name"])
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(50, 220)
        self.bpm_spin.setValue(120)
        self.bpm_spin.setFixedHeight(30)
        self.bpm_spin.setToolTip("Target tempo in beats per minute")
        layout.addLayout(_pair(_field("Language", self.lang_combo), _field("Tempo (BPM)", self.bpm_spin), (2, 1)))

        self.rhyme_combo = _setup_combo(PlainCombo())
        self.rhyme_combo.addItems(RHYME_SCHEMES)
        layout.addLayout(_field("Rhyme", self.rhyme_combo))

        # ── Structure, mood and story ──
        self.structure_combo = _setup_combo(PlainCombo())
        self.structure_combo.addItems(list(SONG_STRUCTURES.keys()))
        self.mood_combo = _setup_combo(PlainCombo())
        self.mood_combo.addItems(MOODS)
        layout.addLayout(_pair(_field("Structure", self.structure_combo), _field("Mood", self.mood_combo)))

        self.theme_combo = _setup_combo(PlainCombo())
        self.theme_combo.addItems(THEMES)
        layout.addLayout(_field("Theme", self.theme_combo))

        self.custom_notes = QTextEdit()
        self.custom_notes.setPlaceholderText("Story, phrases or artist vibes to include")
        self.custom_notes.setFixedHeight(72)
        layout.addLayout(_field("Notes", self.custom_notes))
        layout.addStretch()

        self.scroll.setWidget(self.content)
        main_layout.addWidget(self.scroll, stretch=1)

        # ── Actions ──
        self.action_frame = QFrame()
        self.action_frame.setObjectName("songSetupActions")
        action_layout = QVBoxLayout(self.action_frame)
        action_layout.setContentsMargins(12, 8, 12, 10)
        action_layout.setSpacing(6)

        self.btn_generate = QPushButton(self._GENERATE_LABEL)
        self.btn_generate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_generate.setFixedHeight(36)
        self.btn_generate.clicked.connect(self._emit_generate)
        action_layout.addWidget(self.btn_generate)

        sub_btns_row = QHBoxLayout()
        sub_btns_row.setSpacing(6)
        self.btn_demo = QPushButton("Demo song")
        self.btn_demo.setToolTip("Load a finished example in this genre")
        self.btn_demo.clicked.connect(self._emit_demo)
        self.btn_insert_skeleton = QPushButton("Load outline")
        self.btn_insert_skeleton.setToolTip("Put the empty section tags of this structure into the editor")
        self.btn_insert_skeleton.clicked.connect(self._emit_load_skeleton)
        for btn in (self.btn_demo, self.btn_insert_skeleton):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(30)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            sub_btns_row.addWidget(btn)
        action_layout.addLayout(sub_btns_row)

        self.status_label = QLabel("Ready to compose")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        action_layout.addWidget(self.status_label)
        main_layout.addWidget(self.action_frame)

        # Trigger initial genre population
        self._on_region_changed(self.region_combo.currentText())
        self.apply_theme(True)

    def apply_theme(self, theme_or_dark=True):
        t = get_theme(theme_or_dark)
        self.is_dark = t["is_dark"]
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.content.setStyleSheet("QWidget#songSetupContent { background: transparent; }")
        self.action_frame.setStyleSheet(
            f"QFrame#songSetupActions {{ background: transparent; border: none; border-top: 1px solid {t['border']}; }}")
        for lbl in self._field_labels + [self.preset_desc, self.genre_desc, self.status_label]:
            lbl.setStyleSheet(text_qss(t, "hint"))
        fields = field_qss(t)
        for w in (self.preset_combo, self.region_combo, self.genre_combo, self.lang_combo, self.bpm_spin,
                  self.rhyme_combo, self.structure_combo, self.mood_combo, self.theme_combo):
            w.setStyleSheet(fields)
        self.custom_notes.setStyleSheet(f"""
            QTextEdit {{
                background: {t['bg_input']}; color: {t['text_primary']}; border: 1px solid {t['border_subtle']};
                border-radius: 6px; padding: 4px 6px; font-size: 13px;
                font-family: "Segoe UI", "Khmer OS Battambang", "Noto Sans Khmer", sans-serif;
            }}
            QTextEdit:focus {{ border-color: {t['accent']}; }}
        """)
        self.btn_generate.setStyleSheet(button_qss(t, "primary", font=14))
        for btn in (self.btn_demo, self.btn_insert_skeleton):
            btn.setStyleSheet(button_qss(t))

    def _on_preset_selected(self, preset_name: str):
        if not preset_name or preset_name.startswith("—"):
            self.preset_desc.setText("Fills in every field below")
            return

        preset = ONE_CLICK_PRESETS.get(preset_name)
        if not preset:
            return

        self.preset_desc.setText(preset.get("user_notes", ""))

        # Set Region
        region = preset.get("region")
        if region:
            idx = self.region_combo.findText(region)
            if idx >= 0:
                self.region_combo.setCurrentIndex(idx)

        # Set Genre
        genre = preset.get("genre")
        if genre:
            idx = self.genre_combo.findText(genre)
            if idx >= 0:
                self.genre_combo.setCurrentIndex(idx)

        # Set Language
        lang = preset.get("language")
        if lang:
            for i in range(self.lang_combo.count()):
                if lang in self.lang_combo.itemText(i) or lang == self.lang_combo.itemData(i):
                    self.lang_combo.setCurrentIndex(i)
                    break

        # Set Structure
        structure = preset.get("structure")
        if structure:
            idx = self.structure_combo.findText(structure)
            if idx >= 0:
                self.structure_combo.setCurrentIndex(idx)

        # Set Mood
        mood = preset.get("mood")
        if mood:
            idx = self.mood_combo.findText(mood)
            if idx >= 0:
                self.mood_combo.setCurrentIndex(idx)

        # Set Theme
        theme = preset.get("theme")
        if theme:
            idx = self.theme_combo.findText(theme)
            if idx >= 0:
                self.theme_combo.setCurrentIndex(idx)

        # Set Rhyme
        rhyme = preset.get("rhyme")
        if rhyme:
            idx = self.rhyme_combo.findText(rhyme)
            if idx >= 0:
                self.rhyme_combo.setCurrentIndex(idx)

        # Set BPM
        bpm_str = preset.get("bpm", "120")
        clean_bpm = "".join(filter(str.isdigit, bpm_str[:4]))
        if clean_bpm:
            self.bpm_spin.setValue(int(clean_bpm))

        # Set Notes
        self.custom_notes.setText(preset.get("user_notes", ""))

    def _emit_load_skeleton(self):
        preset_name = self.preset_combo.currentText()
        preset = ONE_CLICK_PRESETS.get(preset_name)

        if preset and preset.get("skeleton"):
            skeleton_text = preset["skeleton"]
        else:
            structure_name = self.structure_combo.currentText()
            tags = SONG_STRUCTURES.get(structure_name, [])
            skeleton_text = "\n\n".join(tags)

        self.load_skeleton_requested.emit(skeleton_text)
        self.status_label.setText("Loaded structure outline into Editor")

    def _on_region_changed(self, region_name: str):
        self.genre_combo.blockSignals(True)
        self.genre_combo.clear()
        genres = WORLD_REGIONS.get(region_name, {})
        self.genre_combo.addItems(list(genres.keys()))
        self.genre_combo.blockSignals(False)
        if self.genre_combo.count() > 0:
            self._on_genre_changed(self.genre_combo.currentText())

    def _on_genre_changed(self, genre_name: str):
        region_name = self.region_combo.currentText()
        genre_info = WORLD_REGIONS.get(region_name, {}).get(genre_name, {})
        if genre_info:
            bpm_val = genre_info.get("bpm", "120")
            meter = genre_info.get("meter", "4/4")
            self.genre_desc.setText(f"{bpm_val} BPM · {meter} · {genre_info.get('description', '')}")

            clean_bpm = "".join(filter(str.isdigit, bpm_val[:4]))
            if clean_bpm and self.preset_combo.currentIndex() <= 0:
                self.bpm_spin.setValue(int(clean_bpm))

            if not self.custom_notes.toPlainText().strip():
                sample = genre_info.get("sample_prompt", "")
                if sample:
                    self.custom_notes.setPlaceholderText(f"Sample idea: {sample[:40]}...")

    def get_generation_parameters(self) -> dict:
        return {
            "preset": self.preset_combo.currentText(),
            "region": self.region_combo.currentText(),
            "genre": self.genre_combo.currentText(),
            "language": self.lang_combo.currentData() or self.lang_combo.currentText(),
            "rhyme": self.rhyme_combo.currentText(),
            "bpm": f"{self.bpm_spin.value()} BPM",
            "structure": self.structure_combo.currentText(),
            "mood": self.mood_combo.currentText(),
            "theme": self.theme_combo.currentText(),
            "user_notes": self.custom_notes.toPlainText().strip()
        }

    def _emit_generate(self):
        self.status_label.setText("Composing with Gemini...")
        self.generate_requested.emit(self.get_generation_parameters())

    def _emit_demo(self):
        self.status_label.setText("Loaded genre demo track")
        self.demo_requested.emit(self.get_generation_parameters())

    def set_loading(self, is_loading: bool):
        self.btn_generate.setEnabled(not is_loading)
        self.btn_demo.setEnabled(not is_loading)
        if is_loading:
            self.btn_generate.setText("Writing lyrics…")
        else:
            self.btn_generate.setText(self._GENERATE_LABEL)
