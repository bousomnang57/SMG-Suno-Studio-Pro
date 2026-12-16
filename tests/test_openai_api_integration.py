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
    DEFAULT_OPENAI_BASE_URL,
    OPENAI_MODELS,
    config_manager,
    is_openai_model,
)
from app.gemini_client import (
    ConnectionTestWorker,
    generate_with_gemini,
    generate_with_openai,
    has_cloud_ai_for_model,
)
from app.ui.main_window import MainWindow
from app.ui.settings_dialog import SettingsDialog


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    seen_requests = []

    def log_message(self, format, *args):
        return

    def do_GET(self):
        auth = self.headers.get("Authorization", "")
        if self.path.endswith("/models"):
            if "invalid" in auth:
                self.send_response(401)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"data": [{"id": "gpt-4.1-mini"}, {"id": "gpt-4o-mini"}]}).encode("utf-8"))
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw_body = self.rfile.read(length).decode("utf-8", errors="ignore")
        payload = json.loads(raw_body or "{}")
        auth = self.headers.get("Authorization", "")
        _MockOpenAIHandler.seen_requests.append({"path": self.path, "auth": auth, "payload": payload})

        if "freezero" in auth:
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": {"code": "insufficient_quota", "message": "You exceeded your current quota, please check your plan and billing details."}}).encode("utf-8"))
            return

        if "key1" in auth:
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": {"message": "Rate limit exceeded"}}).encode("utf-8"))
            return

        model = payload.get("model", "")
        if "restricted" in auth and model == "gpt-4.1-mini":
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": {"message": "Project does not have access to gpt-4.1-mini"}}).encode("utf-8"))
            return

        if str(model).lower().startswith(("o4", "gpt-5")):
            assert "temperature" not in payload
            assert "max_completion_tokens" in payload

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        reply = {
            "id": "chatcmpl-mock",
            "choices": [{"message": {"role": "assistant", "content": f"Title: Neon Skylight ({model})\n\n[Verse 1]\nLine one"}}],
        }
        self.wfile.write(json.dumps(reply).encode("utf-8"))


def test_openai_integration():
    app = QApplication.instance() or QApplication(sys.argv)

    # Backup user config keys so test never pollutes disk config
    backup_keys = (
        "gemini_api_key",
        "gemini_api_keys",
        "gemini_model",
        "openai_api_key",
        "openai_api_keys",
        "openai_base_url",
    )
    backup = {k: config_manager.config.get(k) for k in backup_keys}

    srv = HTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    try:
        # 1. Model registry & helpers (Paid + Free OpenAI-compatible models)
        for m in ("gpt-4.1-mini", "gpt-4.1-nano", "gpt-4.1", "gpt-4o-mini", "gpt-4o", "gpt-5-mini", "o4-mini", "openai/gpt-oss-20b:free"):
            assert m in OPENAI_MODELS and m in AI_MODELS
            assert is_openai_model(m) is True
        assert is_openai_model("gemini-flash-lite-latest") is False
        assert is_openai_model("local-code-engine") is False

        # 2. Config key pool + OpenAI-compatible base URL
        config_manager.set_api_keys("")
        config_manager.set_openai_api_keys("sk-proj-testkey1-1234567890, sk-proj-testkey2-0987654321")
        config_manager.set("openai_base_url", f"http://127.0.0.1:{port}/v1")
        config_manager.set("gemini_model", "gpt-4.1-mini")

        assert config_manager.get_openai_key_count() == 2
        has_cloud, prov_name, pool_cnt = has_cloud_ai_for_model("gpt-4.1-mini")
        assert has_cloud is True and prov_name == "OpenAI" and pool_cnt == 2

        # 3. Rotation on 429 (key1 -> key2) & routing through generate_with_gemini
        _MockOpenAIHandler.seen_requests.clear()
        retries = []
        txt = generate_with_gemini(
            "Write a short chorus",
            model_name="gpt-4.1-mini",
            on_retry=lambda msg: retries.append(msg),
        )
        assert "Neon Skylight (gpt-4.1-mini)" in txt, txt
        assert any("Auto-switching" in r for r in retries), retries

        # 4. Reasoning / GPT-5 parameter handling (max_completion_tokens, no temperature)
        txt_o4 = generate_with_openai("Ping reasoning", model_name="o4-mini")
        assert "o4-mini" in txt_o4
        txt_g5 = generate_with_openai("Ping gpt5", model_name="gpt-5-mini")
        assert "gpt-5-mini" in txt_g5

        # 4b. Restricted key 403 fallback to mini/nano + Free compatible custom model preservation
        config_manager.set_openai_api_keys("sk-proj-restrictedkey-1234567890")
        txt_rest = generate_with_openai("Ping restricted", model_name="gpt-4.1-mini")
        assert "gpt-4.1-nano" in txt_rest or "gpt-4o-mini" in txt_rest, txt_rest

        txt_free_m = generate_with_openai("Ping free model", model_name="openai/gpt-oss-20b:free")
        assert "openai/gpt-oss-20b:free" in txt_free_m, txt_free_m

        # Restore key2 for UI test check
        config_manager.set_openai_api_keys("sk-proj-testkey1-1234567890, sk-proj-testkey2-0987654321")

        # 5. Seamless fallback when Gemini model selected & no Gemini key present
        txt_fb = generate_with_gemini("Write chorus", model_name="gemini-flash-lite-latest")
        assert "Neon Skylight (gpt-4.1-mini)" in txt_fb

        # 6. ConnectionTestWorker Paid vs Free ($0 quota diagnostic)
        worker = ConnectionTestWorker(
            key="sk-proj-testkey2-0987654321",
            model="gpt-4o",
            provider="openai",
            base_url=f"http://127.0.0.1:{port}/v1",
        )
        test_res = []
        lp = QEventLoop()
        worker.finished_success.connect(lambda r, am, lat, cnt: (test_res.append((r, am, cnt)), lp.quit()))
        worker.finished_error.connect(lambda err, cat: (test_res.append(("ERR", err, cat)), lp.quit()))
        worker.start()
        QTimer.singleShot(5000, lp.quit)
        lp.exec()
        worker.wait(1000)
        assert test_res and test_res[0][1] == "gpt-4o", test_res

        worker_free0 = ConnectionTestWorker(
            key="sk-proj-freezero-123456789012",
            model="gpt-4.1-mini",
            provider="openai",
            base_url=f"http://127.0.0.1:{port}/v1",
        )
        free_res = []
        lp2 = QEventLoop()
        worker_free0.finished_success.connect(lambda r, am, lat, cnt: (free_res.append(("OK", r)), lp2.quit()))
        worker_free0.finished_error.connect(lambda err, cat: (free_res.append(("ERR", err, cat)), lp2.quit()))
        worker_free0.start()
        QTimer.singleShot(5000, lp2.quit)
        lp2.exec()
        worker_free0.wait(1000)
        assert free_res and free_res[0][0] == "ERR" and free_res[0][2] == "billing_zero", free_res

        # 7. SettingsDialog & MainWindow UI check (Dark & Light + Tier/Mode preset switching)
        dlg_dark = SettingsDialog(is_dark=True)
        assert dlg_dark.settings_tabs.count() == 3
        assert hasattr(dlg_dark, "openai_key_input") and hasattr(dlg_dark, "btn_test_openai")
        assert hasattr(dlg_dark, "openai_preset_combo")
        assert dlg_dark.openai_preset_combo.maxVisibleItems() >= 28
        assert "OpenAI" in dlg_dark.lbl_openai_badge.text()
        assert dlg_dark.model_combo.findText("gpt-4.1-mini") >= 0
        dlg_dark.openai_preset_combo.setCurrentText("GitHub Models FREE (GPT-4o-mini / GPT-4.1)")
        assert "models.github.ai" in dlg_dark.openai_base_url_input.text()
        assert dlg_dark.model_combo.currentText() == "openai/gpt-4o-mini"
        dlg_dark.openai_preset_combo.setCurrentText("OpenAI Paid / Platform (api.openai.com)")
        assert dlg_dark.openai_base_url_input.text() == DEFAULT_OPENAI_BASE_URL
        dlg_dark.openai_key_input.setText("sk-proj-savedtestkey-1234567890")
        dlg_dark.model_combo.setCurrentText("gpt-4o")
        dlg_dark._save_settings()
        assert config_manager.get("gemini_model") == "gpt-4o"
        assert config_manager.get("openai_api_key") == "sk-proj-savedtestkey-1234567890"

        # Verify Local Ollama FREE works without requiring a real key
        config_manager.set_openai_api_keys("")
        config_manager.set("openai_base_url", "http://127.0.0.1:11434/v1")
        assert config_manager.get_openai_api_keys() == ["ollama"]

        dlg_light = SettingsDialog(is_dark=False)
        assert hasattr(dlg_light, "openai_base_url_input")

        win = MainWindow()
        win.resize(1380, 840)
        try:
            assert win.header_model_combo.findText("gpt-4.1-mini") >= 0
            assert win.header_model_combo.findText("gpt-4o") >= 0
            win.header_model_combo.setCurrentText("gpt-4o")
            assert "OpenAI GPT" in win.status_bar.currentMessage()
        finally:
            win.master_view.player.stop()
            win.distro_view.hook_player.stop()
            app.processEvents()

        return app, dlg_dark, dlg_light, win

    finally:
        srv.shutdown()
        for k, v in backup.items():
            if v is None:
                config_manager.config.pop(k, None)
            else:
                config_manager.config[k] = v
        config_manager.config.setdefault("openai_base_url", DEFAULT_OPENAI_BASE_URL)
        config_manager.save()


if __name__ == "__main__":
    _refs = test_openai_integration()
    print("OPENAI_API_INTEGRATION_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
