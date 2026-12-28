"""
Gemini Multi-API Key Pool Dialog.
Enables pasting, validating, and rotating multiple Gemini API keys
to prevent 429 quota exhaustion during high-volume batch generations.
Engineered for clean UI fit, high contrast, zero background artifacts, and full theme synchronization.
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QMessageBox, QFrame, QApplication
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from app.config import config_manager, parse_api_keys, get_asset_path
from app.gemini_client import ConnectionTestWorker
from app.ui.styles import get_theme
from app.ui.ui_kit import set_icon, set_kind, set_role

class MultiKeyDialog(QDialog):
    """Sleek modal dialog for managing the Gemini API key rotation pool."""
    keys_updated = pyqtSignal(int)

    BUTTON_ICONS = {
        "btn_paste": "copy", "btn_clear": "trash",
    }

    def __init__(self, parent=None, is_dark: bool = None):
        super().__init__(parent)
        if is_dark is None:
            if parent and hasattr(parent, "is_dark"):
                is_dark = parent.is_dark
            elif parent and hasattr(parent, "is_dark_theme"):
                is_dark = parent.is_dark_theme
            else:
                is_dark = (config_manager.get("theme", "light") == "dark")
        self.is_dark = is_dark

        self.setWindowTitle("SMG Suno AI — Gemini API Key Pool")
        self.setFixedSize(540, 480)
        self.setModal(True)

        logo_path = get_asset_path("logo.png")
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))

        self._init_ui()
        self.apply_theme(self.is_dark)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        # Header Title
        title = QLabel("Gemini API Key Pool")
        set_role(title, "title")
        self.title_lbl = title
        layout.addWidget(title)

        desc = QLabel(
            "បញ្ចូល ឬ Paste API Key ច្រើនគ្រាប់ (បំបែកដោយបន្ទាត់ថ្មី ឬក្បៀស)។\n"
            "ប្រព័ន្ធនឹងធ្វើការបង្វិល (Auto-Rotate) ឆ្លាស់គ្នាដោយស្វ័យប្រវត្តិកុំឱ្យជាប់ 429 Quota Exhaustion។"
        )
        desc.setWordWrap(True)
        self.desc_lbl = desc
        layout.addWidget(desc)

        # Live Status Badge Card
        self.status_card = QFrame()
        sc_layout = QHBoxLayout(self.status_card)
        sc_layout.setContentsMargins(10, 7, 10, 7)

        self.lbl_badge = QLabel()
        sc_layout.addWidget(self.lbl_badge)
        sc_layout.addStretch()

        self.lbl_counter = QLabel("0 keys detected")
        sc_layout.addWidget(self.lbl_counter)

        layout.addWidget(self.status_card)

        # Multiline Text Editor for Keys
        self.txt_keys = QPlainTextEdit()
        self.txt_keys.setPlaceholderText(
            "AIzaSyExampleKey1...\n"
            "AIzaSyExampleKey2...\n"
            "AIzaSyExampleKey3...\n"
            "(Paste 1 to 50+ Gemini API keys here, 1 per line or comma-separated)"
        )
        self.txt_keys.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.txt_keys, stretch=1)

        # Quick Helper Buttons
        h_tools = QHBoxLayout()
        h_tools.setSpacing(8)

        self.btn_paste = QPushButton("Paste Clipboard")
        set_kind(self.btn_paste, "small")
        self.btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste.clicked.connect(self._paste_clipboard)
        h_tools.addWidget(self.btn_paste)

        self.btn_clear = QPushButton("Clear")
        set_kind(self.btn_clear, "small")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self._clear_text)
        h_tools.addWidget(self.btn_clear)

        self.btn_test_pool = QPushButton("Test Pool")
        set_kind(self.btn_test_pool, "small")
        self.btn_test_pool.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_pool.setToolTip("Test connectivity of the entered API key(s)")
        self.btn_test_pool.clicked.connect(self._test_pool)
        h_tools.addWidget(self.btn_test_pool)

        h_tools.addStretch()
        layout.addLayout(h_tools)

        # Bottom Action Buttons
        h_actions = QHBoxLayout()
        h_actions.setSpacing(10)
        h_actions.addStretch()

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)
        h_actions.addWidget(self.btn_cancel)

        self.btn_save = QPushButton("Save Key Pool")
        set_kind(self.btn_save, "primary")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_pool)
        h_actions.addWidget(self.btn_save)

        layout.addLayout(h_actions)

        # Load existing keys
        existing = config_manager.get_api_keys()
        if existing:
            self.txt_keys.setPlainText("\n".join(existing))
        self._on_text_changed()

    def _on_text_changed(self):
        text = self.txt_keys.toPlainText().strip()
        keys = parse_api_keys(text)
        count = len(keys)
        if count > 0:
            self.lbl_badge.setText(f"✓ Key ត្រឹមត្រូវ — {count} គ្រាប់")
            set_role(self.lbl_badge, "ok")
            set_role(self.lbl_counter, "hint")
            self.lbl_counter.setText(f"{count} active keys in pool")
        else:
            self.lbl_badge.setText("No Keys Configured (Demo Mode)")
            set_role(self.lbl_badge, "warn")
            set_role(self.lbl_counter, "hint")
            self.lbl_counter.setText("0 keys detected")

    def _paste_clipboard(self):
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip()
        if text:
            cur = self.txt_keys.toPlainText().strip()
            if cur:
                self.txt_keys.setPlainText(cur + "\n" + text)
            else:
                self.txt_keys.setPlainText(text)

    def _clear_text(self):
        self.txt_keys.clear()

    def _test_pool(self):
        text = self.txt_keys.toPlainText().strip()
        keys = parse_api_keys(text)
        if not keys:
            QMessageBox.warning(self, "No Keys", "Please enter or paste at least one valid Gemini API key to test.")
            return

        self.btn_test_pool.setText("Testing...")
        self.btn_test_pool.setEnabled(False)
        self.lbl_counter.setText("Verifying with Google API (timeout 10s)...")
        set_role(self.lbl_counter, "hint")

        model = config_manager.get("gemini_model", "gemini-flash-lite-latest")
        self.test_worker = ConnectionTestWorker(key=text, model=model, parent=self)
        self.test_worker.status_update.connect(lambda msg: self.lbl_counter.setText(f"{msg}"))
        self.test_worker.finished_success.connect(self._on_pool_test_success)
        self.test_worker.finished_error.connect(self._on_pool_test_error)
        self.test_worker.start()

    def _on_pool_test_success(self, resp_text: str, active_model: str, latency: float, pool_count: int):
        self.btn_test_pool.setText("✓ Verified")
        self.btn_test_pool.setEnabled(True)
        self.lbl_counter.setText(f"Verified! {pool_count} key(s) • {latency}s")
        set_role(self.lbl_counter, "ok")

        QMessageBox.information(
            self,
            "Key Pool Verified",
            f"API Key Pool Verified Successfully! 🚀\n\n"
            f"• Verified Keys: {pool_count} active\n"
            f"• Active Model: {active_model}\n"
            f"• Response Time: {latency}s\n"
            f"• Echo Response: \"{resp_text}\"\n\n"
            f"Your key rotation pool is active and ready for batch generation."
        )

    def _on_pool_test_error(self, err_msg: str, category: str):
        self.btn_test_pool.setText("Test Pool")
        self.btn_test_pool.setEnabled(True)
        self.lbl_counter.setText("Verification Failed")
        set_role(self.lbl_counter, "bad")

        QMessageBox.critical(self, "Verification Failed", err_msg)

    def closeEvent(self, event):
        if hasattr(self, "test_worker") and self.test_worker and self.test_worker.isRunning():
            self.test_worker.terminate()
            self.test_worker.wait(500)
        super().closeEvent(event)

    def _save_pool(self):
        text = self.txt_keys.toPlainText().strip()
        keys = parse_api_keys(text)
        config_manager.set_api_keys(keys)
        self.keys_updated.emit(len(keys))
        self.accept()

    def apply_theme(self, is_dark: bool):
        t = get_theme(is_dark)
        self.theme = t
        self.theme_key = t["id"]
        self.is_dark = t["is_dark"]
        for name, icon in self.BUTTON_ICONS.items():
            set_icon(getattr(self, name), icon, t)
        self._on_text_changed()
