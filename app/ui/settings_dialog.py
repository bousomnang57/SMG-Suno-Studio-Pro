"""
Settings Dialog: Configure Gemini API Key Pool, Model Selection, and Application Preferences.
Engineered for clean UI fit, high contrast, responsive feedback, and seamless Light/Dark themes.
"""

from PyQt6.QtWidgets import (
    QGridLayout,
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QGroupBox, QMessageBox, QFrame, QCheckBox,
    QTabWidget, QWidget, QSpinBox
)
from PyQt6.QtCore import QSize, Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from app.config import (
    config_manager, OPENAI_PROVIDER_PRESETS, AI_MODELS, SUNO_PLANS, SUNO_ENGINES, DEFAULT_OPENAI_BASE_URL, DEFAULT_CLAUDE_BASE_URL, detect_provider_from_key,
    is_claude_model, is_local_openai_base, is_openai_model,
    parse_claude_keys, parse_openai_keys, get_asset_path, APP_VERSION, APP_NAME,
    DEFAULT_UPDATE_URL
)
from app.ui.styles import STUDIO_THEMES, get_theme
from app.gemini_client import ModelDetectWorker
from app.ui.select_only_guard import enforce_select_only_on_tree
from app.license_manager import license_manager
from app.ui.ui_kit import PlainCombo, set_icon, set_kind, set_role, strip_emoji

class SettingsDialog(QDialog):
    BUTTON_ICONS = {
        "btn_toggle_key": "eye", "btn_toggle_openai_key": "eye", "btn_toggle_claude_key": "eye",
        "btn_detect_models": "search", "btn_check_update": "reload",
    }

    def __init__(self, parent=None, is_dark: bool = None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Settings")
        self.resize(660, 760)
        self.setMinimumSize(610, 620)
        self.setModal(True)
        self.update_worker = None

        # Selected Studio Theme
        raw_t = config_manager.get("theme", "obsidian")
        if raw_t in ["dark", "dark_modern"]:
            raw_t = "obsidian"
        elif raw_t in ["light", "modern_light"]:
            raw_t = "canvas_light"
        self.selected_theme = raw_t if raw_t in STUDIO_THEMES else "obsidian"
        self.theme_cards = {}

        if is_dark is None:
            if parent and hasattr(parent, "is_dark_theme"):
                is_dark = parent.is_dark_theme
            elif parent and hasattr(parent, "is_dark"):
                is_dark = parent.is_dark
            else:
                is_dark = STUDIO_THEMES[self.selected_theme]["is_dark"]
        self.is_dark = is_dark

        logo_path = get_asset_path("logo.png")
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))

        self._init_ui()
        self.apply_theme(self.is_dark)
        for field in (self.openai_key_input, self.openai_preset_combo, self.openai_base_url_input):
            field.setMinimumHeight(30)
        screen = self.screen().availableGeometry().height() - 60
        self.resize(700, min(max(760, self.sizeHint().height()), screen))

    def _init_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(16, 14, 16, 14)
        outer_layout.setSpacing(10)

        # Header Title (Pinned Top)
        self.title_lbl = QLabel("AI Studio Settings")
        set_role(self.title_lbl, "title")
        outer_layout.addWidget(self.title_lbl)

        # Selectable 3-Tab Settings Container (All options selectable by click/tab — Zero scrolling!)
        self.settings_tabs = QTabWidget()
        self.settings_tabs.setUsesScrollButtons(False)

        tab_ai = QWidget()
        layout = QVBoxLayout(tab_ai)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        tab_theme_suno = QWidget()
        layout_ts = QVBoxLayout(tab_theme_suno)
        layout_ts.setContentsMargins(8, 8, 8, 8)
        layout_ts.setSpacing(10)

        tab_updates = QWidget()
        layout_upd = QVBoxLayout(tab_updates)
        layout_upd.setContentsMargins(8, 8, 8, 8)
        layout_upd.setSpacing(10)

        self.settings_tabs.addTab(tab_ai, "1. AI && Model")
        self.settings_tabs.addTab(tab_theme_suno, "2. Theme && Suno")
        self.settings_tabs.addTab(tab_updates, "3. Updates && Pro")
        outer_layout.addWidget(self.settings_tabs, stretch=1)
        self._outer_layout = outer_layout

        # Gemini API Box Card
        self.api_group = QGroupBox("Google Gemini API Configuration")
        g_layout = QVBoxLayout(self.api_group)
        g_layout.setContentsMargins(10, 8, 10, 6)
        g_layout.setSpacing(4)

        self.lbl_key_title = QLabel("Gemini API Key (Single or Multi-Key Pool):")
        set_role(self.lbl_key_title, "field")
        g_layout.addWidget(self.lbl_key_title)

        key_row = QHBoxLayout()
        key_row.setSpacing(6)

        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("Paste Gemini API Key(s) (AIzaSy...)")
        self.key_input.setText(config_manager.get("gemini_api_key", ""))
        self.key_input.textChanged.connect(self._on_key_text_changed)
        key_row.addWidget(self.key_input, stretch=1)

        self.btn_toggle_key = QPushButton("")
        set_kind(self.btn_toggle_key, "icon")
        self.btn_toggle_key.setFixedSize(36, 28)
        self.btn_toggle_key.setCheckable(True)
        self.btn_toggle_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_key.setToolTip("Show / Hide API Key")
        self.btn_toggle_key.clicked.connect(self._toggle_key_visibility)
        key_row.addWidget(self.btn_toggle_key)

        self.btn_pool = QPushButton("Pool")
        set_kind(self.btn_pool, "small")
        self.btn_pool.setMinimumWidth(88)
        self.btn_pool.setFixedHeight(28)
        self.btn_pool.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pool.setToolTip("Manage multi-key rotation pool for high-volume batch generations")
        self.btn_pool.clicked.connect(self._open_key_pool)
        key_row.addWidget(self.btn_pool)

        g_layout.addLayout(key_row)

        gem_badge_row = QHBoxLayout()
        gem_badge_row.setSpacing(8)
        self.lbl_key_badge = QLabel()
        gem_badge_row.addWidget(self.lbl_key_badge, stretch=1)
        self.link_btn = QPushButton("Get Gemini Key")
        set_kind(self.link_btn, "link")
        self.link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://aistudio.google.com/app/apikey")))
        gem_badge_row.addWidget(self.link_btn)
        g_layout.addLayout(gem_badge_row)
        layout.addWidget(self.api_group)

        # OpenAI API Box Card
        self.openai_group = QGroupBox("OpenAI && Multi-Provider API (Paid && Free: GPT / OpenRouter / GitHub / Groq / Ollama)")
        o_layout = QVBoxLayout(self.openai_group)
        o_layout.setContentsMargins(10, 8, 10, 6)
        o_layout.setSpacing(4)

        self.lbl_openai_title = QLabel("OpenAI / Compatible Key (Paid sk-... or Free GitHub / OpenRouter / Groq):")
        set_role(self.lbl_openai_title, "field")
        o_layout.addWidget(self.lbl_openai_title)

        oai_row = QHBoxLayout()
        oai_row.setSpacing(6)

        self.openai_key_input = QLineEdit()
        self.openai_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.openai_key_input.setPlaceholderText("Paste OpenAI Paid/Free Key (sk-..., github_pat_..., sk-or-..., gsk_...)")
        self.openai_key_input.setText(config_manager.get("openai_api_key", ""))
        self.openai_key_input.textChanged.connect(self._on_key_text_changed)
        oai_row.addWidget(self.openai_key_input, stretch=1)

        self.btn_toggle_openai_key = QPushButton("")
        set_kind(self.btn_toggle_openai_key, "icon")
        self.btn_toggle_openai_key.setFixedSize(36, 28)
        self.btn_toggle_openai_key.setCheckable(True)
        self.btn_toggle_openai_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_openai_key.setToolTip("Show / Hide OpenAI API Key")
        self.btn_toggle_openai_key.clicked.connect(self._toggle_openai_key_visibility)
        oai_row.addWidget(self.btn_toggle_openai_key)

        self.btn_test_openai = QPushButton("Test OpenAI")
        set_kind(self.btn_test_openai, "small")
        self.btn_test_openai.setMinimumWidth(102)
        self.btn_test_openai.setFixedHeight(28)
        self.btn_test_openai.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_openai.setToolTip("Test OpenAI Paid or Free Endpoint Chat Completions connection cleanly")
        self.btn_test_openai.clicked.connect(lambda: self._test_connection(provider="openai"))
        oai_row.addWidget(self.btn_test_openai)
        o_layout.addLayout(oai_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.lbl_openai_preset = QLabel("Tier / Mode:")
        set_role(self.lbl_openai_preset, "field")
        preset_row.addWidget(self.lbl_openai_preset)

        self.openai_preset_combo = PlainCombo()
        self.openai_preset_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.openai_preset_combo.setMinimumContentsLength(14)
        self.openai_preset_combo.addItems(list(OPENAI_PROVIDER_PRESETS.keys()) + ["Custom OpenAI-Compatible"])
        saved_base = config_manager.get_openai_base_url()
        self._openai_key_url = "https://platform.openai.com/api-keys"
        matched_preset = "Custom OpenAI-Compatible"
        for p_name, p_info in OPENAI_PROVIDER_PRESETS.items():
            if saved_base.rstrip("/") == p_info["base_url"].rstrip("/"):
                matched_preset = p_name
                self._openai_key_url = p_info["key_url"]
                break
        if matched_preset == "OpenAI Paid / Platform (api.openai.com)" and str(config_manager.get("gemini_model", "")).lower() == "gpt-4.1-nano":
            matched_preset = "OpenAI Free / Mini Tier (api.openai.com)"
        self.openai_preset_combo.setCurrentText(matched_preset)
        self.openai_preset_combo.currentTextChanged.connect(self._on_openai_preset_changed)
        preset_row.addWidget(self.openai_preset_combo, stretch=1)

        self.openai_link_btn = QPushButton("Get Key")
        set_kind(self.openai_link_btn, "link")
        self.openai_link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.openai_link_btn.setToolTip("Open API key page for the selected OpenAI Paid or Free tier")
        self.openai_link_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(getattr(self, "_openai_key_url", "https://platform.openai.com/api-keys"))))
        preset_row.addWidget(self.openai_link_btn)
        o_layout.addLayout(preset_row)

        base_row = QHBoxLayout()
        base_row.setSpacing(6)
        self.lbl_openai_base = QLabel("Base URL:")
        set_role(self.lbl_openai_base, "field")
        base_row.addWidget(self.lbl_openai_base)
        self.openai_base_url_input = QLineEdit()
        self.openai_base_url_input.setPlaceholderText(DEFAULT_OPENAI_BASE_URL)
        self.openai_base_url_input.setText(saved_base)
        self.openai_base_url_input.textChanged.connect(lambda _: self._update_badge_style())
        base_row.addWidget(self.openai_base_url_input, stretch=1)
        o_layout.addLayout(base_row)

        self.lbl_openai_badge = QLabel()
        o_layout.addWidget(self.lbl_openai_badge)
        layout.addWidget(self.openai_group)

        # Anthropic Claude API Box Card
        self.claude_group = QGroupBox("Claude / Anthropic API (Paid sk-ant-... | or OpenRouter Paid/Free above)")
        c_layout = QVBoxLayout(self.claude_group)
        c_layout.setContentsMargins(10, 8, 10, 6)
        c_layout.setSpacing(4)

        self.lbl_claude_title = QLabel("Anthropic Claude API Key (Single or Pool — sk-ant-api03-...):")
        set_role(self.lbl_claude_title, "field")
        c_layout.addWidget(self.lbl_claude_title)

        cl_row = QHBoxLayout()
        cl_row.setSpacing(6)
        self.claude_key_input = QLineEdit()
        self.claude_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.claude_key_input.setPlaceholderText("Paste Claude API Key (sk-ant-...)")
        self.claude_key_input.setText(config_manager.get("claude_api_key", ""))
        self.claude_key_input.textChanged.connect(self._on_key_text_changed)
        cl_row.addWidget(self.claude_key_input, stretch=1)

        self.btn_toggle_claude_key = QPushButton("")
        set_kind(self.btn_toggle_claude_key, "icon")
        self.btn_toggle_claude_key.setFixedSize(36, 28)
        self.btn_toggle_claude_key.setCheckable(True)
        self.btn_toggle_claude_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_claude_key.setToolTip("Show / Hide Claude API Key")
        self.btn_toggle_claude_key.clicked.connect(self._toggle_claude_key_visibility)
        cl_row.addWidget(self.btn_toggle_claude_key)

        self.btn_test_claude = QPushButton("Test Claude")
        set_kind(self.btn_test_claude, "small")
        self.btn_test_claude.setMinimumWidth(102)
        self.btn_test_claude.setFixedHeight(28)
        self.btn_test_claude.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_claude.setToolTip("Test Anthropic Claude Messages API & auto-detect active Claude models")
        self.btn_test_claude.clicked.connect(lambda: self._test_connection(provider="claude"))
        cl_row.addWidget(self.btn_test_claude)
        c_layout.addLayout(cl_row)

        cl_badge_row = QHBoxLayout()
        cl_badge_row.setSpacing(8)
        self.lbl_claude_badge = QLabel()
        cl_badge_row.addWidget(self.lbl_claude_badge, stretch=1)
        self.claude_link_btn = QPushButton("Get Claude Key")
        set_kind(self.claude_link_btn, "link")
        self.claude_link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.claude_link_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://console.anthropic.com/settings/keys")))
        cl_badge_row.addWidget(self.claude_link_btn)
        c_layout.addLayout(cl_badge_row)
        layout.addWidget(self.claude_group)

        # Shared Model Engine & Connection Test Footer inside Tab 1
        self.lbl_model_title = QLabel("Active AI Model Engine (Gemini + OpenAI GPT + Anthropic Claude + Local):")
        set_role(self.lbl_model_title, "field")
        layout.addWidget(self.lbl_model_title)

        model_row = QHBoxLayout()
        model_row.setSpacing(6)
        self.model_combo = PlainCombo()
        self.model_combo.addItems(AI_MODELS)
        current_model = config_manager.get("gemini_model", "gemini-flash-lite-latest")
        idx = self.model_combo.findText(current_model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        else:
            self.model_combo.addItem(current_model)
            self.model_combo.setCurrentText(current_model)
        model_row.addWidget(self.model_combo, stretch=1)

        self.btn_detect_models = QPushButton("Detect Models")
        set_kind(self.btn_detect_models, "small")
        self.btn_detect_models.setMinimumWidth(128)
        self.btn_detect_models.setFixedHeight(28)
        self.btn_detect_models.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detect_models.setToolTip("Probe active key & endpoint to detect live models and Free vs Paid status")
        self.btn_detect_models.clicked.connect(self._detect_models_and_tier)
        model_row.addWidget(self.btn_detect_models)
        layout.addLayout(model_row)

        self.tip_lbl = QLabel(
            "Gemini ('gemini-4-hydrogen' / 'gemini-3.8-flash' Free, 'gemini-4-neon' Paid), OpenAI ('gpt-4.1-mini'/'gpt-5') & Claude ('claude-sonnet-5-5').\n"
            "Use 'Detect Models' to auto-fetch live models & verify Free vs. Paid credits on any key."
        )
        self.tip_lbl.setWordWrap(True)
        layout.addWidget(self.tip_lbl)

        t_btn_row = QHBoxLayout()
        t_btn_row.setSpacing(8)
        self.btn_test = QPushButton("Test Active Model")
        set_kind(self.btn_test, "soft")
        self.btn_test.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test.setFixedHeight(30)
        self.btn_test.clicked.connect(lambda: self._test_connection(provider="auto"))
        t_btn_row.addWidget(self.btn_test)

        self.lbl_test_status = QLabel("Click to test connection")
        t_btn_row.addWidget(self.lbl_test_status, stretch=1)
        layout.addLayout(t_btn_row)
        layout.addStretch(1)
        self._update_badge_style()

        # 🎨 Studio Theme & Appearance Group
        self.theme_group = QGroupBox("Theme")
        t_layout = QVBoxLayout(self.theme_group)
        t_layout.setContentsMargins(12, 14, 12, 12)
        t_layout.setSpacing(8)

        t_cards_row = QGridLayout()
        t_cards_row.setSpacing(8)

        for t_id, t_info in STUDIO_THEMES.items():
            card = QPushButton()
            set_kind(card, "card")
            card.setCheckable(True)
            card.setIcon(self._theme_swatch(t_info))
            card.setIconSize(QSize(30, 18))
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setFixedHeight(40)
            card.setToolTip(f"{t_info['name']}\n{t_info['tagline']}")
            card.clicked.connect(lambda _, k=t_id: self._select_theme_card(k))
            n = len(self.theme_cards)
            t_cards_row.addWidget(card, n // 3, n % 3)
            self.theme_cards[t_id] = card

        t_layout.addLayout(t_cards_row)
        layout_ts.addWidget(self.theme_group)
        self._update_theme_cards_ui()

        # ── 🎵 Suno Account Profile & Credit Tracker (Local — No Password Needed) ──
        self.suno_group = QGroupBox("Suno Account Profile && Credit Tracker (Safe Companion Mode)")
        suno_l = QVBoxLayout(self.suno_group)
        suno_l.setContentsMargins(14, 14, 14, 12)
        suno_l.setSpacing(8)

        suno_profile = config_manager.get_suno_profile()

        s_row1 = QHBoxLayout()
        s_row1.setSpacing(8)
        s_row1.addWidget(QLabel("Account Label:"))
        self.suno_handle_input = QLineEdit()
        self.suno_handle_input.setPlaceholderText("e.g. myemail@gmail.com or @studio (local reminder only)")
        self.suno_handle_input.setText(suno_profile["handle"])
        s_row1.addWidget(self.suno_handle_input, stretch=1)
        suno_l.addLayout(s_row1)

        s_row2 = QHBoxLayout()
        s_row2.setSpacing(8)
        s_row2.addWidget(QLabel("Plan:"))
        self.suno_plan_combo = PlainCombo()
        self.suno_plan_combo.addItems(list(SUNO_PLANS.keys()))
        p_idx = self.suno_plan_combo.findText(suno_profile["plan"])
        if p_idx >= 0:
            self.suno_plan_combo.setCurrentIndex(p_idx)
        self.suno_plan_combo.currentTextChanged.connect(self._on_suno_plan_changed)
        s_row2.addWidget(self.suno_plan_combo, stretch=1)

        s_row2.addWidget(QLabel("Engine:"))
        self.suno_engine_combo = PlainCombo()
        self.suno_engine_combo.addItems(SUNO_ENGINES)
        e_idx = self.suno_engine_combo.findText(suno_profile["engine"])
        if e_idx >= 0:
            self.suno_engine_combo.setCurrentIndex(e_idx)
        s_row2.addWidget(self.suno_engine_combo, stretch=1)
        suno_l.addLayout(s_row2)

        s_row3 = QHBoxLayout()
        s_row3.setSpacing(8)
        s_row3.addWidget(QLabel("Est. Credits Left:"))
        self.suno_credits_spin = QSpinBox()
        self.suno_credits_spin.setRange(0, 100000)
        self.suno_credits_spin.setSingleStep(50)
        self.suno_credits_spin.setValue(suno_profile["credits_remaining"])
        self.suno_credits_spin.setSuffix(" cr")
        s_row3.addWidget(self.suno_credits_spin)

        self.btn_refill_credits = QPushButton("Refill Plan Credits")
        set_kind(self.btn_refill_credits, "small")
        self.btn_refill_credits.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refill_credits.setFixedHeight(28)
        self.btn_refill_credits.clicked.connect(self._refill_suno_credits)
        s_row3.addWidget(self.btn_refill_credits)

        self.lbl_suno_rights = QLabel("")
        s_row3.addWidget(self.lbl_suno_rights, stretch=1)
        suno_l.addLayout(s_row3)

        s_links = QHBoxLayout()
        s_links.setSpacing(6)
        self.btn_suno_create_link = QPushButton("Open suno.com/create")
        set_kind(self.btn_suno_create_link, "small")
        self.btn_suno_create_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suno_create_link.setFixedHeight(28)
        self.btn_suno_create_link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://suno.com/create")))
        s_links.addWidget(self.btn_suno_create_link, stretch=1)

        self.btn_suno_lib_link = QPushButton("My Suno Library")
        set_kind(self.btn_suno_lib_link, "small")
        self.btn_suno_lib_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suno_lib_link.setFixedHeight(28)
        self.btn_suno_lib_link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://suno.com/me")))
        s_links.addWidget(self.btn_suno_lib_link, stretch=1)

        self.btn_suno_acct_link = QPushButton("Account && Plan")
        set_kind(self.btn_suno_acct_link, "small")
        self.btn_suno_acct_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_suno_acct_link.setFixedHeight(28)
        self.btn_suno_acct_link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://suno.com/account")))
        s_links.addWidget(self.btn_suno_acct_link, stretch=1)
        suno_l.addLayout(s_links)

        self._on_suno_plan_changed(self.suno_plan_combo.currentText())
        layout_ts.addWidget(self.suno_group)
        layout_ts.addStretch(1)

        # ── 🚀 Application Updates & License Section ──
        self.update_group = QGroupBox("Application Updates && License")
        u_layout = QVBoxLayout(self.update_group)
        u_layout.setContentsMargins(14, 12, 14, 12)
        u_layout.setSpacing(6)

        u_row = QHBoxLayout()
        u_row.setSpacing(10)

        self.lbl_app_ver = QLabel(f"Version: <b>v{APP_VERSION}</b> (Official Stable)")
        u_row.addWidget(self.lbl_app_ver)

        u_row.addStretch(1)

        self.chk_auto_update = QCheckBox("Auto-check on startup")
        self.chk_auto_update.setChecked(config_manager.get("auto_check_updates", True))
        self.chk_auto_update.setCursor(Qt.CursorShape.PointingHandCursor)
        u_row.addWidget(self.chk_auto_update)

        self.btn_check_update = QPushButton("Check for Updates")
        set_kind(self.btn_check_update, "small")
        self.btn_check_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_update.setFixedHeight(28)
        self.btn_check_update.clicked.connect(self._check_for_updates)
        u_row.addWidget(self.btn_check_update)

        u_layout.addLayout(u_row)

        self.lbl_update_status = QLabel("● Ready to check for updates")
        set_role(self.lbl_update_status, "hint")
        u_layout.addWidget(self.lbl_update_status)

        # ── License Status & Activation Row ──
        self.lic_separator = QFrame()
        self.lic_separator.setFrameShape(QFrame.Shape.HLine)
        self.lic_separator.setFrameShadow(QFrame.Shadow.Sunken)
        u_layout.addWidget(self.lic_separator)

        lic_row = QHBoxLayout()
        lic_row.setSpacing(10)

        self.lbl_license_status = QLabel()
        self.lbl_license_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lic_row.addWidget(self.lbl_license_status, 1)

        self.btn_manage_license = QPushButton("Activate Pro")
        set_kind(self.btn_manage_license, "small")
        self.btn_manage_license.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_manage_license.setFixedHeight(28)
        self.btn_manage_license.clicked.connect(self._open_license_dialog)
        lic_row.addWidget(self.btn_manage_license)

        u_layout.addLayout(lic_row)

        layout_upd.addWidget(self.update_group)
        layout_upd.addStretch(1)

        # Pinned Bottom Action Buttons (always visible below scroll area)
        btn_box = QHBoxLayout()
        btn_box.setSpacing(10)
        btn_box.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save Settings")
        set_kind(self.btn_save, "primary")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_settings)
        btn_box.addWidget(self.btn_save)

        self._outer_layout.addLayout(btn_box)
        enforce_select_only_on_tree(self)

    def _on_suno_plan_changed(self, plan_text: str):
        if not hasattr(self, "lbl_suno_rights"):
            return
        info = SUNO_PLANS.get(plan_text, {"commercial": True})
        if info.get("commercial", True):
            self.lbl_suno_rights.setText("✓ Commercial Rights Active")
            set_role(self.lbl_suno_rights, "ok")
        else:
            self.lbl_suno_rights.setText("Personal Use Only (Upgrade to Pro for Monetization)")
            set_role(self.lbl_suno_rights, "warn")

    def _refill_suno_credits(self):
        plan_text = self.suno_plan_combo.currentText()
        monthly = SUNO_PLANS.get(plan_text, {"monthly_credits": 2500})["monthly_credits"]
        self.suno_credits_spin.setValue(monthly)

    def _select_theme_card(self, theme_id: str):
        self.selected_theme = theme_id
        is_dark = STUDIO_THEMES[theme_id]["is_dark"]
        self.apply_theme(is_dark)
        self._update_theme_cards_ui()

    @staticmethod
    def _theme_swatch(t_info: dict) -> QIcon:
        """Preview of a theme: its panel colour with an accent dot."""
        pix = QPixmap(60, 36)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(t_info["border"]), 2))
        p.setBrush(QColor(t_info["bg_card"]))
        p.drawRoundedRect(1, 1, 50, 34, 8, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t_info["accent"]))
        p.drawEllipse(17, 9, 18, 18)
        p.end()
        return QIcon(pix)

    def _update_theme_cards_ui(self):
        for t_id, card in self.theme_cards.items():
            t_info = STUDIO_THEMES[t_id]
            card.setText(strip_emoji(t_info["name"]))
            card.setChecked(t_id == self.selected_theme)

    def apply_theme(self, theme_or_dark):
        t = get_theme(theme_or_dark)
        self.theme = t
        self.theme_key = t["id"]
        self.is_dark = t["is_dark"]
        for name, icon in self.BUTTON_ICONS.items():
            set_icon(getattr(self, name), icon, t)
        self._update_badge_style()
        self._update_theme_cards_ui()
        self._refresh_license_status_label()


    def _on_key_text_changed(self, text: str):
        self._update_badge_style()

    def _open_key_pool(self):
        try:
            from app.ui.multi_key_dialog import MultiKeyDialog
            dlg = MultiKeyDialog(self.key_input.text(), parent=self, is_dark=self.is_dark)
            if dlg.exec():
                keys = dlg.get_keys()
                self.key_input.setText("\n".join(keys) if len(keys) > 1 else (keys[0] if keys else ""))
                self._update_badge_style()
        except Exception:
            pass

    def _update_badge_style(self):
        raw = self.key_input.text().strip()
        from app.config import parse_api_keys
        keys = parse_api_keys(raw)
        count = len(keys)
        t = getattr(self, "theme", get_theme(self.is_dark))
        if count > 0:
            self.lbl_key_badge.setText(f"✓ Key ត្រឹមត្រូវ — {count} គ្រាប់សកម្ម (Active Key Pool)")
            set_role(self.lbl_key_badge, "ok")
        else:
            self.lbl_key_badge.setText("Demo Mode (Add Key for Unlimited Live Generation)")
            set_role(self.lbl_key_badge, "warn")

        if hasattr(self, "lbl_openai_badge") and hasattr(self, "openai_key_input"):
            o_keys = parse_openai_keys(self.openai_key_input.text().strip())
            o_cnt = len(o_keys)
            cur_base = self.openai_base_url_input.text().strip() if hasattr(self, "openai_base_url_input") else DEFAULT_OPENAI_BASE_URL
            fp_o = detect_provider_from_key(self.openai_key_input.text().strip(), cur_base)
            is_local = is_local_openai_base(cur_base)
            is_ollama_port = any(p in cur_base for p in (":11434", ":1234")) or any(k.lower() in {"ollama", "lm-studio", "local"} for k in o_keys)
            is_free_cloud = any(h in cur_base.lower() for h in ("models.github.ai", "openrouter.ai", "api.groq.com"))
            if o_cnt > 0:
                if is_free_cloud:
                    self.lbl_openai_badge.setText(f"✓ {fp_o['label']} ({fp_o['tier']}) — {o_cnt} key(s) active")
                elif is_local and is_ollama_port:
                    self.lbl_openai_badge.setText("✓ Local Ollama / LM Studio FREE Ready")
                else:
                    self.lbl_openai_badge.setText(f"✓ OpenAI API Ready — {o_cnt} key(s) active ({fp_o['tier']})")
                set_role(self.lbl_openai_badge, "ok")
            elif is_local:
                self.lbl_openai_badge.setText("✓ Local Ollama FREE Ready (No API Key required)")
                set_role(self.lbl_openai_badge, "ok")
            else:
                self.lbl_openai_badge.setText("Optional: Add Paid OpenAI Key (sk-...) or pick a FREE Tier preset above")
                set_role(self.lbl_openai_badge, "hint")

        if hasattr(self, "lbl_claude_badge") and hasattr(self, "claude_key_input"):
            c_keys = parse_claude_keys(self.claude_key_input.text().strip())
            c_cnt = len(c_keys)
            if c_cnt > 0:
                self.lbl_claude_badge.setText(f"✓ Anthropic Claude Ready — {c_cnt} key(s) active (Paid / Credits)")
                set_role(self.lbl_claude_badge, "ok")
            else:
                self.lbl_claude_badge.setText("Optional: Add Paid Claude Key (sk-ant-...) or pick OpenRouter above")
                set_role(self.lbl_claude_badge, "hint")

    def _on_openai_preset_changed(self, preset_name: str):
        info = OPENAI_PROVIDER_PRESETS.get(preset_name)
        if not info:
            return
        self._openai_key_url = info.get("key_url", "https://platform.openai.com/api-keys")
        if info.get("provider") != "claude" and hasattr(self, "openai_base_url_input"):
            self.openai_base_url_input.setText(info["base_url"])
        if info.get("provider") != "claude" and hasattr(self, "openai_key_input"):
            self.openai_key_input.setPlaceholderText(info.get("key_hint", "Paste API Key..."))
        elif info.get("provider") == "claude" and hasattr(self, "claude_key_input"):
            self.claude_key_input.setPlaceholderText(info.get("key_hint", "Paste Claude API Key (sk-ant-...)"))
        def_m = info.get("default_model", "gpt-4.1-mini")
        if hasattr(self, "model_combo") and def_m:
            idx = self.model_combo.findText(def_m)
            if idx < 0:
                self.model_combo.addItem(def_m)
                idx = self.model_combo.findText(def_m)
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)
        self._update_badge_style()

    def _toggle_key_visibility(self, checked: bool):
        if checked:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Password)

    def _toggle_openai_key_visibility(self, checked: bool):
        if checked:
            self.openai_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.openai_key_input.setEchoMode(QLineEdit.EchoMode.Password)

    def _toggle_claude_key_visibility(self, checked: bool):
        if checked:
            self.claude_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.claude_key_input.setEchoMode(QLineEdit.EchoMode.Password)

    def _detect_models_and_tier(self):
        model = self.model_combo.currentText()
        cl_key = self.claude_key_input.text().strip() if hasattr(self, "claude_key_input") else ""
        oai_key = self.openai_key_input.text().strip() if hasattr(self, "openai_key_input") else ""
        gem_key = self.key_input.text().strip() if hasattr(self, "key_input") else ""
        oai_base = self.openai_base_url_input.text().strip() if hasattr(self, "openai_base_url_input") else DEFAULT_OPENAI_BASE_URL

        if (is_claude_model(model) and cl_key) or (cl_key and not oai_key and not gem_key):
            use_key, use_base, prov = cl_key, DEFAULT_CLAUDE_BASE_URL, "claude"
        elif (is_openai_model(model) and (oai_key or is_local_openai_base(oai_base))) or ((oai_key or is_local_openai_base(oai_base)) and not gem_key):
            use_key, use_base, prov = (oai_key or "ollama"), oai_base, "openai"
        elif gem_key:
            use_key, use_base, prov = gem_key, "", "gemini"
        elif cl_key:
            use_key, use_base, prov = cl_key, DEFAULT_CLAUDE_BASE_URL, "claude"
        elif oai_key or is_local_openai_base(oai_base):
            use_key, use_base, prov = (oai_key or "ollama"), oai_base, "openai"
        else:
            QMessageBox.warning(self, "Missing API Key", "Enter a Gemini, OpenAI/OpenRouter/GitHub/Groq, or Claude key (or select Local Ollama FREE) first.")
            return

        if hasattr(self, "btn_detect_models"):
            self.btn_detect_models.setEnabled(False)
            self.btn_detect_models.setText("Probing...")
        self.lbl_test_status.setText("Auto-detecting Free/Paid tier & live permitted models...")
        self.detect_worker = ModelDetectWorker(key=use_key, base_url=use_base, provider=prov, preferred_model=model, parent=self)
        self.detect_worker.finished_detect.connect(self._on_detect_models_finished)
        self.detect_worker.start()

    def _on_detect_models_finished(self, info: dict):
        if hasattr(self, "btn_detect_models"):
            self.btn_detect_models.setEnabled(True)
            self.btn_detect_models.setText("Detect Models")

        live_models = list(info.get("models") or [])
        for m in reversed(live_models):
            if m and self.model_combo.findText(m) < 0:
                self.model_combo.insertItem(0, m)

        work_m = str(info.get("working_model") or "").strip()
        if work_m:
            if self.model_combo.findText(work_m) < 0:
                self.model_combo.insertItem(0, work_m)
            self.model_combo.setCurrentText(work_m)

        tier = str(info.get("tier") or "")
        n_vis = len(live_models)
        if info.get("ok"):
            self.lbl_test_status.setText(f"{tier} • {n_vis} model(s) • Active: {work_m}")
            set_role(self.lbl_test_status, "ok")
        elif info.get("auth_valid"):
            self.lbl_test_status.setText(f"{tier} • {n_vis} model(s) visible")
            set_role(self.lbl_test_status, "warn")
        else:
            self.lbl_test_status.setText(f"{tier}: {str(info.get('note') or '')[:90]}")
            set_role(self.lbl_test_status, "bad")

    def _test_connection(self, provider: str = "auto"):
        from app.gemini_client import ConnectionTestWorker
        model = self.model_combo.currentText()
        use_claude = (provider == "claude") or (provider == "auto" and is_claude_model(model))
        use_openai = (not use_claude) and ((provider == "openai") or (provider == "auto" and is_openai_model(model)))

        if use_claude:
            key = self.claude_key_input.text().strip() if hasattr(self, "claude_key_input") else ""
            if not key:
                QMessageBox.warning(
                    self,
                    "Missing Claude Key",
                    "Please enter an Anthropic Claude API Key (sk-ant-...) — or pick 'Claude via OpenRouter' in Tier/Mode and use your OpenRouter key.",
                )
                return
            test_model = model if is_claude_model(model) else "claude-sonnet-5-5"
            self.btn_test.setText("Testing...")
            self.btn_test.setEnabled(False)
            if hasattr(self, "btn_test_claude"):
                self.btn_test_claude.setEnabled(False)
            if hasattr(self, "btn_test_openai"):
                self.btn_test_openai.setEnabled(False)
            self.lbl_test_status.setText(f"Connecting to Anthropic Claude API ({test_model})...")
            set_role(self.lbl_test_status, "warn")
            self.test_worker = ConnectionTestWorker(key=key, model=test_model, parent=self, provider="claude", base_url=DEFAULT_CLAUDE_BASE_URL)
        elif use_openai:
            key = self.openai_key_input.text().strip()
            base_url = self.openai_base_url_input.text().strip() if hasattr(self, "openai_base_url_input") else DEFAULT_OPENAI_BASE_URL
            if not key and not is_local_openai_base(base_url):
                QMessageBox.warning(
                    self,
                    "Missing OpenAI Key",
                    "Please enter an OpenAI Paid Key (sk-...) or Free GitHub/OpenRouter/Groq Key — or select 'Local Ollama FREE' in Tier/Mode.",
                )
                return
            is_official = "api.openai.com" in (base_url or DEFAULT_OPENAI_BASE_URL).lower()
            preset_info = OPENAI_PROVIDER_PRESETS.get(self.openai_preset_combo.currentText()) if hasattr(self, "openai_preset_combo") else None
            if is_openai_model(model) or not is_official:
                test_model = model
            elif preset_info and preset_info.get("default_model"):
                test_model = preset_info["default_model"]
            else:
                test_model = "gpt-4.1-mini"
            self.btn_test.setText("Testing...")
            self.btn_test.setEnabled(False)
            if hasattr(self, "btn_test_openai"):
                self.btn_test_openai.setEnabled(False)
            if hasattr(self, "btn_test_claude"):
                self.btn_test_claude.setEnabled(False)
            self.lbl_test_status.setText(f"Connecting to OpenAI / Compat API ({test_model})...")
            set_role(self.lbl_test_status, "hint")
            self.test_worker = ConnectionTestWorker(key=key or "ollama", model=test_model, parent=self, provider="openai", base_url=base_url)
        else:
            key = self.key_input.text().strip()
            base_url = self.openai_base_url_input.text().strip() if hasattr(self, "openai_base_url_input") else DEFAULT_OPENAI_BASE_URL
            if not key:
                # Fallback cleanly if user only entered a Claude or OpenAI key or selected Local Ollama and clicked Test!
                if hasattr(self, "claude_key_input") and self.claude_key_input.text().strip():
                    self._test_connection(provider="claude")
                    return
                if (hasattr(self, "openai_key_input") and self.openai_key_input.text().strip()) or is_local_openai_base(base_url):
                    self._test_connection(provider="openai")
                    return
                QMessageBox.warning(self, "Missing Key", "Please enter a Gemini, OpenAI, or Claude API key before testing.")
                return
            self.btn_test.setText("Testing...")
            self.btn_test.setEnabled(False)
            if hasattr(self, "btn_test_openai"):
                self.btn_test_openai.setEnabled(False)
            if hasattr(self, "btn_test_claude"):
                self.btn_test_claude.setEnabled(False)
            self.lbl_test_status.setText("Connecting to Google Gemini API (timeout 10s)...")
            set_role(self.lbl_test_status, "hint")
            self.test_worker = ConnectionTestWorker(key=key, model=model, parent=self, provider="gemini")

        self.test_worker.status_update.connect(self._on_test_status_update)
        self.test_worker.finished_success.connect(self._on_test_success)
        self.test_worker.finished_error.connect(self._on_test_error)
        self.test_worker.start()

    def _on_test_status_update(self, msg: str):
        self.lbl_test_status.setText(f"{msg}")

    def _on_test_success(self, resp_text: str, active_model: str, latency: float, pool_count: int):
        self.btn_test.setText("✓ Connected")
        self.btn_test.setEnabled(True)
        if hasattr(self, "btn_test_openai"):
            self.btn_test_openai.setEnabled(True)
        if hasattr(self, "btn_test_claude"):
            self.btn_test_claude.setEnabled(True)

        if active_model != self.model_combo.currentText():
            idx = self.model_combo.findText(active_model)
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)
            else:
                self.model_combo.addItem(active_model)
                self.model_combo.setCurrentText(active_model)
            config_manager.set("gemini_model", active_model)
            model_switched_note = f"\n\n⚡ Notice: Model auto-switched to active endpoint '{active_model}'."
        else:
            model_switched_note = ""

        pool_info = f"\n• Configured Pool: {pool_count} API key(s)" if pool_count > 1 else ""
        self.lbl_test_status.setText(f"Connected! Latency: {latency}s • {active_model}")
        set_role(self.lbl_test_status, "ok")

        t_prov = getattr(self.test_worker, "provider", "") if hasattr(self, "test_worker") else ""
        if is_claude_model(active_model) or t_prov == "claude":
            resp_lbl = "Claude API Response"
        elif is_openai_model(active_model) or t_prov == "openai":
            resp_lbl = "OpenAI / API Response"
        else:
            resp_lbl = "Gemini Response"
        QMessageBox.information(
            self,
            "Connection Verified",
            f"Connection Verified Successfully! 🚀\n\n"
            f"• Active Engine: {active_model}\n"
            f"• Response Time: {latency} seconds{pool_info}\n"
            f"• {resp_lbl}: \"{resp_text}\"{model_switched_note}\n\n"
            f"All systems are ready for high-speed AI songwriting!"
        )

    def _on_test_error(self, err_msg: str, category: str):
        self.btn_test.setText("Test Active Model")
        self.btn_test.setEnabled(True)
        if hasattr(self, "btn_test_openai"):
            self.btn_test_openai.setEnabled(True)
        if hasattr(self, "btn_test_claude"):
            self.btn_test_claude.setEnabled(True)
        self.apply_theme(self.is_dark)
        self.lbl_test_status.setText("Connection Failed (Click to recheck)")
        set_role(self.lbl_test_status, "bad")
        QMessageBox.critical(self, "Connection Test Result", err_msg)

    def closeEvent(self, event):
        if hasattr(self, "test_worker") and self.test_worker and self.test_worker.isRunning():
            self.test_worker.terminate()
            self.test_worker.wait(500)
        if hasattr(self, "detect_worker") and self.detect_worker and self.detect_worker.isRunning():
            self.detect_worker.terminate()
            self.detect_worker.wait(500)
        if hasattr(self, "update_worker") and self.update_worker and self.update_worker.isRunning():
            self.update_worker.quit()
            self.update_worker.wait(500)
        super().closeEvent(event)

    def _check_for_updates(self):
        self.btn_check_update.setEnabled(False)
        self.btn_check_update.setText("Checking...")
        self.lbl_update_status.setText("Connecting to update server...")
        set_role(self.lbl_update_status, "hint")

        from app.updater import UpdateCheckWorker
        url = config_manager.get("update_url", DEFAULT_UPDATE_URL)
        self.update_worker = UpdateCheckWorker(update_url=url, current_version=APP_VERSION, parent=self)
        self.update_worker.update_available.connect(self._on_update_available)
        self.update_worker.up_to_date.connect(self._on_up_to_date)
        self.update_worker.check_failed.connect(self._on_check_failed)
        self.update_worker.start()

    def _on_update_available(self, manifest: dict):
        self.btn_check_update.setEnabled(True)
        self.btn_check_update.setText("Update Ready!")
        new_v = manifest.get("version", "")
        self.lbl_update_status.setText(f"New version v{new_v} is available! Click to inspect and install.")
        set_role(self.lbl_update_status, "ok")

        from app.ui.update_dialog import StudioUpdateDialog
        dlg = StudioUpdateDialog(self, manifest=manifest, theme_key=self.selected_theme)
        dlg.exec()

    def _on_up_to_date(self, remote_ver: str):
        self.btn_check_update.setEnabled(True)
        self.btn_check_update.setText("Check for Updates")
        self.lbl_update_status.setText(f"✓ កម្មវិធីស្ថិតក្នុងកំណែថ្មីបំផុតហើយ (v{APP_VERSION} is the latest version)")
        set_role(self.lbl_update_status, "ok")

    def _on_check_failed(self, error_msg: str):
        self.btn_check_update.setEnabled(True)
        self.btn_check_update.setText("Check for Updates")
        self.lbl_update_status.setText(f"Check failed: {error_msg}")
        set_role(self.lbl_update_status, "bad")

    def _open_license_dialog(self):
        from app.ui.activation_dialog import LicenseActivationDialog
        dlg = LicenseActivationDialog(self, theme_key=self.selected_theme)
        dlg.exec()
        self._refresh_license_status_label()
        if self.parent():
            if hasattr(self.parent(), "_update_license_btn_style"):
                self.parent()._update_license_btn_style()
            if hasattr(self.parent(), "_update_status_bar"):
                self.parent()._update_status_bar()

    def _refresh_license_status_label(self):
        if not hasattr(self, "lbl_license_status"):
            return
        info = license_manager.get_license_info()
        machine_id = license_manager.get_machine_id()
        if info["is_active"]:
            self.lbl_license_status.setText(f"<b>{info['plan_name']}</b> — Active (ID: <code>{machine_id}</code>)")
            set_role(self.lbl_license_status, "ok")
            self.btn_manage_license.setText("License Info")
        else:
            self.lbl_license_status.setText(f"<b>Demo Mode</b> (ID: <code>{machine_id}</code>)")
            set_role(self.lbl_license_status, "warn")
            self.btn_manage_license.setText("Activate Pro")

    def _save_settings(self):
        key = self.key_input.text().strip()
        model = self.model_combo.currentText()
        chosen_theme = getattr(self, "selected_theme", "obsidian")
        config_manager.set_api_keys(key)
        if hasattr(self, "openai_key_input"):
            config_manager.set_openai_api_keys(self.openai_key_input.text().strip())
        if hasattr(self, "openai_base_url_input"):
            b_url = self.openai_base_url_input.text().strip().rstrip("/") or DEFAULT_OPENAI_BASE_URL
            config_manager.set("openai_base_url", b_url)
        if hasattr(self, "claude_key_input"):
            config_manager.set_claude_api_keys(self.claude_key_input.text().strip())
        config_manager.set("gemini_model", model)
        config_manager.set("theme", chosen_theme)
        config_manager.set("studio_theme", chosen_theme)
        if hasattr(self, "chk_auto_update"):
            config_manager.set("auto_check_updates", self.chk_auto_update.isChecked())
        if hasattr(self, "suno_plan_combo"):
            config_manager.set("suno_plan", self.suno_plan_combo.currentText())
        if hasattr(self, "suno_engine_combo"):
            config_manager.set("suno_engine", self.suno_engine_combo.currentText())
        if hasattr(self, "suno_handle_input"):
            config_manager.set("suno_account_handle", self.suno_handle_input.text().strip())
        if hasattr(self, "suno_credits_spin"):
            config_manager.set("suno_credits_remaining", int(self.suno_credits_spin.value()))
        self.accept()
