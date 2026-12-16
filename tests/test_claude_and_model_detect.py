import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

from app.config import (
    AI_MODELS,
    CLAUDE_MODELS,
    DEFAULT_CLAUDE_BASE_URL,
    DEFAULT_OPENAI_BASE_URL,
    config_manager,
    detect_provider_from_key,
    is_claude_model,
    is_openai_model,
)
from app.gemini_client import (
    ConnectionTestWorker,
    ModelDetectWorker,
    detect_api_models_and_tier,
    generate_with_claude,
    generate_with_gemini,
    has_cloud_ai_for_model,
)
from app.ui.main_window import MainWindow
from app.ui.settings_dialog import SettingsDialog


class _MockMultiAIHandler(BaseHTTPRequestHandler):
    seen_requests = []

    def log_message(self, format, *args):
        return

    def do_GET(self):
        x_key = self.headers.get("x-api-key", "")
        auth = self.headers.get("Authorization", "")
        if self.path.endswith("/auth/key"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"data": {"is_free_tier": True, "limit_remaining": 0}}).encode("utf-8"))
            return
        if self.path.endswith("/models"):
            if "invalid" in (x_key + auth):
                self.send_response(401)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if x_key:
                models = [
                    {"id": "claude-sonnet-5-5"},
                    {"id": "claude-haiku-5-5"},
                    {"id": "claude-opus-5-5"},
                ]
            else:
                models = [
                    {"id": "gpt-5-mini"},
                    {"id": "gpt-4.1-mini"},
                    {"id": "text-embedding-3-small"},
                    {"id": "whisper-1"},
                    {"id": "openai/gpt-oss-20b:free"},
                ]
            self.wfile.write(json.dumps({"data": models}).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw_body = self.rfile.read(length).decode("utf-8", errors="ignore")
        payload = json.loads(raw_body or "{}")
        x_key = self.headers.get("x-api-key", "")
        auth = self.headers.get("Authorization", "")
        _MockMultiAIHandler.seen_requests.append({"path": self.path, "x_key": x_key, "auth": auth, "payload": payload})

        if self.path.endswith("/messages"):
            if "invalid" in x_key:
                self.send_response(401)
                self.end_headers()
                return
            if "nocredit" in x_key:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": {"message": "Your credit balance is too low to access the Anthropic API."}}).encode("utf-8"))
                return
            if "clkey1" in x_key:
                self.send_response(429)
                self.end_headers()
                return
            model = payload.get("model", "claude-sonnet-5-5")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps({"id": "msg_mock", "content": [{"type": "text", "text": f"Claude Ready ({model})"}]}).encode("utf-8")
            )
            return

        # OpenAI / Chat Completions
        if "freezero" in auth:
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": {"code": "insufficient_quota", "message": "exceeded your current quota"}}).encode("utf-8"))
            return
        model = payload.get("model", "gpt-5-mini")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(
            json.dumps({"id": "chatcmpl_mock", "choices": [{"message": {"role": "assistant", "content": f"OpenAI OK ({model})"}}]}).encode("utf-8")
        )


def test_claude_and_model_detection():
    app = QApplication.instance() or QApplication(sys.argv)

    backup_keys = (
        "gemini_api_key",
        "gemini_api_keys",
        "gemini_model",
        "openai_api_key",
        "openai_api_keys",
        "openai_base_url",
        "claude_api_key",
        "claude_api_keys",
        "claude_base_url",
    )
    backup = {k: config_manager.config.get(k) for k in backup_keys}

    srv = HTTPServer(("127.0.0.1", 0), _MockMultiAIHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()

    try:
        # 1. Registry & Provider Fingerprinting
        for cm in ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"):
            assert cm in CLAUDE_MODELS and cm in AI_MODELS
            assert is_claude_model(cm) is True and is_openai_model(cm) is False
        assert is_openai_model("anthropic/claude-sonnet-4") is True and is_claude_model("anthropic/claude-sonnet-4") is False

        assert detect_provider_from_key("sk-ant-api03-abcdef1234567890")["provider"] == "claude"
        assert detect_provider_from_key("sk-or-v1-abcdef1234567890")["provider"] == "openai"
        assert detect_provider_from_key("github_pat_abcdef1234567890")["provider"] == "openai"
        assert detect_provider_from_key("gsk_abcdef1234567890")["provider"] == "openai"
        assert detect_provider_from_key("AIzaSyAbCdEfGhIjKlMnOpQrStUvWx")["provider"] == "gemini"
        assert detect_provider_from_key("sk-proj-abcdef1234567890")["provider"] == "openai"

        # 2. Anthropic Claude Key Rotation + Unified Generation Routing + Seamless Fallback
        config_manager.set_api_keys("")
        config_manager.set_openai_api_keys("")
        config_manager.set_claude_api_keys("sk-ant-api03-clkey1-1234567890, sk-ant-api03-clkey2-0987654321")
        config_manager.set("claude_base_url", f"http://127.0.0.1:{port}/v1")

        has_c, prov, cnt = has_cloud_ai_for_model("claude-sonnet-5-5")
        assert has_c is True and prov == "Claude" and cnt == 2

        retries = []
        out_cl = generate_with_gemini("Write verse", model_name="claude-sonnet-5-5", on_retry=lambda m: retries.append(m))
        assert "Claude Ready (claude-sonnet-5-5)" in out_cl
        assert any("Claude" in r for r in retries)

        # Gemini model with no Gemini/OpenAI key falls back seamlessly to Claude
        out_fb = generate_with_gemini("Write hook", model_name="gemini-flash-lite-latest")
        assert "Claude Ready" in out_fb

        # 3. Live Model & Free/Paid Tier Detection
        det_cl = detect_api_models_and_tier(
            api_key="sk-ant-api03-clkey2-0987654321",
            base_url=f"http://127.0.0.1:{port}/v1",
            provider="claude",
        )
        assert det_cl["ok"] is True and "PAID" in det_cl["tier"]
        assert det_cl["working_model"] == "claude-sonnet-5-5"
        assert "claude-haiku-5-5" in det_cl["models"]

        det_cl0 = detect_api_models_and_tier(
            api_key="sk-ant-api03-nocredit-1234567890",
            base_url=f"http://127.0.0.1:{port}/v1",
            provider="claude",
        )
        assert det_cl0["ok"] is False and det_cl0["auth_valid"] is True and det_cl0["error_category"] == "billing_zero"
        assert len(det_cl0["models"]) >= 3

        # OpenAI endpoint filters out embedding/whisper and returns live chat models even when $0 quota triggers
        det_oai = detect_api_models_and_tier(
            api_key="sk-proj-paidtestkey-1234567890",
            base_url=f"http://127.0.0.1:{port}/v1",
            provider="openai",
        )
        assert det_oai["ok"] is True
        assert "gpt-5-mini" in det_oai["models"]
        assert not any(bad in det_oai["models"] for bad in ("text-embedding-3-small", "whisper-1"))

        det_oai0 = detect_api_models_and_tier(
            api_key="sk-proj-freezero-1234567890",
            base_url=f"http://127.0.0.1:{port}/v1",
            provider="openai",
        )
        assert det_oai0["ok"] is False and det_oai0["auth_valid"] is True and det_oai0["error_category"] == "billing_zero"
        assert "gpt-5-mini" in det_oai0["models"]

        # 4. Async ConnectionTestWorker (Claude) & ModelDetectWorker
        w_cl = ConnectionTestWorker(
            key="sk-ant-api03-clkey2-0987654321",
            model="claude-opus-5-5",
            provider="claude",
            base_url=f"http://127.0.0.1:{port}/v1",
        )
        res_cl = []
        lp = QEventLoop()
        w_cl.finished_success.connect(lambda r, am, lat, c: (res_cl.append((r, am, c)), lp.quit()))
        w_cl.finished_error.connect(lambda e, cat: (res_cl.append(("ERR", e, cat)), lp.quit()))
        w_cl.start()
        QTimer.singleShot(5000, lp.quit)
        lp.exec()
        w_cl.wait(1000)
        assert res_cl and res_cl[0][1] == "claude-opus-5-5", res_cl

        # 5. SettingsDialog Dark & Light UI Fit + Claude Key & Detect Integration
        dlg = SettingsDialog(is_dark=True)
        dlg.show()
        app.processEvents()
        assert hasattr(dlg, "claude_key_input") and hasattr(dlg, "btn_test_claude") and hasattr(dlg, "btn_detect_models")
        # Check Tab 1 sizeHint fits cleanly inside dialog without vertical clipping
        tab1 = dlg.settings_tabs.widget(0)
        assert tab1.sizeHint().height() <= dlg.height() + 40, (tab1.sizeHint().height(), dlg.height())
        assert "Claude Ready" in dlg.lbl_claude_badge.text()

        # Verify async ModelDetectWorker callback populates model_combo cleanly
        dlg._on_detect_models_finished(det_oai)
        assert dlg.model_combo.findText("gpt-5-mini") >= 0
        assert "gpt-5-mini" in dlg.lbl_test_status.text()

        dlg.claude_key_input.setText("sk-ant-api03-savedkey-1234567890")
        dlg.model_combo.setCurrentText("claude-sonnet-5-5")
        dlg._save_settings()
        assert config_manager.get("claude_api_key") == "sk-ant-api03-savedkey-1234567890"
        assert config_manager.get("gemini_model") == "claude-sonnet-5-5"

        dlg_light = SettingsDialog(is_dark=False)
        assert hasattr(dlg_light, "claude_group")

        # 6. MainWindow Status Bar displays Claude AI cleanly
        win = MainWindow()
        win.resize(1380, 840)
        try:
            assert win.header_model_combo.findText("claude-sonnet-5-5") >= 0
            win.header_model_combo.setCurrentText("claude-sonnet-5-5")
            assert "Claude AI" in win.status_bar.currentMessage(), win.status_bar.currentMessage()
        finally:
            win.master_view.player.stop()
            win.distro_view.hook_player.stop()
            app.processEvents()

        return app, dlg, dlg_light, win
    finally:
        srv.shutdown()
        for k, v in backup.items():
            if v is None:
                config_manager.config.pop(k, None)
            else:
                config_manager.config[k] = v
        config_manager.config.setdefault("openai_base_url", DEFAULT_OPENAI_BASE_URL)
        config_manager.config.setdefault("claude_base_url", DEFAULT_CLAUDE_BASE_URL)
        config_manager.save()


if __name__ == "__main__":
    _refs = test_claude_and_model_detection()
    print("CLAUDE_AND_MODEL_DETECT_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
