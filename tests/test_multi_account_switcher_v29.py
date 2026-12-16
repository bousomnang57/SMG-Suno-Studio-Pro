import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QApplication

from app.account_profile_manager import (
    AccountProfileStore,
    DEFAULT_DISTRO_ACCOUNTS,
    DEFAULT_SUNO_ACCOUNTS,
    DEFAULT_TUNECORE_ACCOUNTS,
)
from app.config import config_manager
from app.ui.main_window import MainWindow


class _CookieTestHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/login/"):
            who = self.path.split("/")[-1]
            self.send_response(200)
            self.send_header("Set-Cookie", f"smg_sess={who}; Path=/; Max-Age=86400")
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            html = f'<html><body>IN={who}<script>localStorage.setItem("acct","{who}");</script></body></html>'
            self.wfile.write(html.encode("utf-8"))
        else:
            ck = self.headers.get("Cookie", "NONE")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f"<html><body>CK={ck}</body></html>".encode("utf-8"))


_CHILD_PERSIST_SCRIPT = r"""
import os, sys, pathlib
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, r'd:\Software Create\Lyric AI Writer')
from PyQt6.QtWidgets import QApplication, QStackedWidget
from PyQt6.QtCore import QUrl, QEventLoop, QTimer
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView
from app.account_profile_manager import build_isolated_web_profile, flush_and_shutdown_sessions

mode, base_s, port = sys.argv[1], sys.argv[2], sys.argv[3]
base = pathlib.Path(base_s)
app = QApplication(sys.argv)
stack = QStackedWidget()
sessions = {}

def mount(key, sname, sub):
    p = build_isolated_web_profile(sname, base / sub, stack)
    v = QWebEngineView(stack)
    pg = QWebEnginePage(p, v)
    v.setPage(pg)
    stack.addWidget(v)
    sessions[key] = {'profile': p, 'page': pg, 'view': v}
    return v

def load_and_read(v, url):
    stack.setCurrentWidget(v)
    loop = QEventLoop()
    def _done(ok):
        loop.quit()
    v.loadFinished.connect(_done)
    v.setUrl(QUrl(url))
    QTimer.singleShot(6000, loop.quit)
    loop.exec()
    try:
        v.loadFinished.disconnect(_done)
    except Exception:
        pass
    out = []
    loop2 = QEventLoop()
    v.page().runJavaScript('document.body.innerText + "|LS=" + localStorage.getItem("acct")', lambda x: (out.append(x), loop2.quit()))
    QTimer.singleShot(3000, loop2.quit)
    loop2.exec()
    return out[0] if out else 'ERR'

v_suno1 = mount('suno1', 'SMGSuno_Account1Primary', 'suno_1')
v_suno2 = mount('suno2', 'SMGSuno_Account2Backup', 'suno_2')
v_dk1 = mount('dk1', 'SMGDistro_Account1MainArtist', 'dk_1')
v_tc1 = mount('tc1', 'SMGTuneCore_Account1', 'tc_1')
v_tc_new = mount('tc_new', 'SMG_TuneCore_custom4', 'tc_custom4')

if mode == 'login':
    load_and_read(v_suno1, f'http://127.0.0.1:{port}/login/SUNO_1')
    load_and_read(v_suno2, f'http://127.0.0.1:{port}/login/SUNO_2')
    load_and_read(v_dk1, f'http://127.0.0.1:{port}/login/DK_1')
    load_and_read(v_tc1, f'http://127.0.0.1:{port}/login/TC_1')
    load_and_read(v_tc_new, f'http://127.0.0.1:{port}/login/TC_NEW4')
    # Rapidly switch across Suno / DistroKid / TuneCore / New Account and verify ZERO cross-bleed!
    assert 'SUNO_1' in load_and_read(v_suno1, f'http://127.0.0.1:{port}/me')
    assert 'SUNO_2' in load_and_read(v_suno2, f'http://127.0.0.1:{port}/me')
    assert 'DK_1' in load_and_read(v_dk1, f'http://127.0.0.1:{port}/me')
    assert 'TC_1' in load_and_read(v_tc1, f'http://127.0.0.1:{port}/me')
    assert 'TC_NEW4' in load_and_read(v_tc_new, f'http://127.0.0.1:{port}/me')
    print('LIVE_ISOLATION_OK')
else:
    r_s1 = load_and_read(v_suno1, f'http://127.0.0.1:{port}/me')
    r_s2 = load_and_read(v_suno2, f'http://127.0.0.1:{port}/me')
    r_dk1 = load_and_read(v_dk1, f'http://127.0.0.1:{port}/me')
    r_tc1 = load_and_read(v_tc1, f'http://127.0.0.1:{port}/me')
    r_tcn = load_and_read(v_tc_new, f'http://127.0.0.1:{port}/me')
    assert 'smg_sess=SUNO_1' in r_s1 and 'LS=SUNO_1' in r_s1, r_s1
    assert 'smg_sess=SUNO_2' in r_s2 and 'LS=SUNO_2' in r_s2, r_s2
    assert 'smg_sess=DK_1' in r_dk1 and 'LS=DK_1' in r_dk1, r_dk1
    assert 'smg_sess=TC_1' in r_tc1 and 'LS=TC_1' in r_tc1, r_tc1
    assert 'smg_sess=TC_NEW4' in r_tcn and 'LS=TC_NEW4' in r_tcn, r_tcn
    print('RESTART_PERSISTENCE_OK')

flush_and_shutdown_sessions(sessions)
loop_end = QEventLoop(); QTimer.singleShot(350, loop_end.quit); loop_end.exec()
"""


def test_multi_account_switcher_all_three_websites():
    # 1. Real 2-process HTTP Cookie + LocalStorage isolation & restart survival test across Suno + DistroKid + TuneCore + New Account
    srv = HTTPServer(("127.0.0.1", 0), _CookieTestHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            script = Path(td) / "persist_child.py"
            script.write_text(_CHILD_PERSIST_SCRIPT, encoding="utf-8")
            r1 = subprocess.run([sys.executable, str(script), "login", td, str(port)], capture_output=True, text=True, timeout=40)
            assert r1.returncode == 0 and "LIVE_ISOLATION_OK" in r1.stdout, f"Step1 failed: {r1.stdout}\n{r1.stderr}"
            r2 = subprocess.run([sys.executable, str(script), "restart", td, str(port)], capture_output=True, text=True, timeout=40)
            assert r2.returncode == 0 and "RESTART_PERSISTENCE_OK" in r2.stdout, f"Step2 failed: {r2.stdout}\n{r2.stderr}"
    finally:
        srv.shutdown()

    # 2. Full UI verification across ALL 3 independent website account stores (Suno, DistroKid, TuneCore)
    keys_to_restore = [
        "suno_accounts",
        "suno_active_account_id",
        "suno_active_account_slot",
        "distro_accounts",
        "distrokid_accounts",
        "distrokid_active_account_id",
        "distro_active_account_slot",
        "tunecore_accounts",
        "tunecore_active_account_id",
        "tunecore_active_account_slot",
        "distro_active_platform",
    ]
    saved_cfg = {k: config_manager.get(k, None) for k in keys_to_restore}
    created_dirs = []

    app = QApplication.instance() or QApplication(sys.argv)
    win = None

    try:
        win = MainWindow()
        win.resize(1380, 840)
        sb = win.suno_browser_view
        dv = win.distro_view

        # --- Website 1: Suno ---
        sb.ensure_browser_initialized()
        orig_suno_count = len(sb.account_store.accounts)
        sb.combo_account.setCurrentIndex(1)
        assert sb.current_account_id == sb.account_store.accounts[1]["id"]
        new_suno = sb.add_account_profile("Suno Extra Studio")
        suno_dir = sb._profile_dir(new_suno["id"])
        created_dirs.append(suno_dir)
        suno_sname = sb.account_store.storage_name(new_suno["id"])
        sb.rename_account_profile("Suno VIP Rename", new_suno["id"])
        assert sb._profile_dir(new_suno["id"]) == suno_dir
        assert sb.account_store.storage_name(new_suno["id"]) == suno_sname
        assert sb.delete_account_profile(new_suno["id"])
        assert len(sb.account_store.accounts) == orig_suno_count

        # --- Website 2: DistroKid (100% independent from TuneCore!) ---
        dv.ensure_browser_initialized()
        dv.set_platform("DistroKid")
        orig_dk_count = len(dv.account_store.accounts)
        new_dk = dv.add_account_profile("DistroKid Indie Label")
        dk_dir = dv._profile_dir(new_dk["id"])
        created_dirs.append(dk_dir)
        dk_sname = dv.account_store.storage_name(new_dk["id"])
        dv.rename_account_profile("DistroKid Renamed Label", new_dk["id"])
        assert dv._profile_dir(new_dk["id"]) == dk_dir
        assert dv.account_store.storage_name(new_dk["id"]) == dk_sname
        assert dv.combo_account_slot.currentText() == "DistroKid Renamed Label"

        # --- Website 3: TuneCore (MUST NOT be affected by DistroKid add/rename/switch!) ---
        dv.set_platform("TuneCore")
        orig_tc_count = len(dv.account_store.accounts)
        assert "DistroKid Renamed Label" not in dv.account_slots
        assert dv.platform_account_stores["TuneCore"].base_dir != dv.platform_account_stores["DistroKid"].base_dir
        new_tc = dv.add_account_profile("TuneCore Khmer Account")
        tc_dir = dv._profile_dir(new_tc["id"])
        created_dirs.append(tc_dir)
        assert tc_dir != dk_dir
        dv.rename_account_profile("TuneCore Official", new_tc["id"])
        assert dv._profile_dir(new_tc["id"]) == tc_dir
        assert dv.combo_account_slot.currentText() == "TuneCore Official"

        # Switch back to DistroKid -> DistroKid's active account is STILL "DistroKid Renamed Label"!
        dv.set_platform("DistroKid")
        assert dv.combo_account_slot.currentText() == "DistroKid Renamed Label"
        assert dv.delete_account_profile(new_dk["id"])
        assert len(dv.account_store.accounts) == orig_dk_count

        # Switch back to TuneCore -> TuneCore's active account is STILL "TuneCore Official"!
        dv.set_platform("TuneCore")
        assert dv.combo_account_slot.currentText() == "TuneCore Official"
        assert dv.delete_account_profile(new_tc["id"])
        assert len(dv.account_store.accounts) == orig_tc_count

    finally:
        for k, v in saved_cfg.items():
            if v is not None:
                config_manager.set(k, v)
            else:
                try:
                    config_manager._config.pop(k, None)
                except Exception:
                    pass
        config_manager.save()
        for d in created_dirs:
            shutil.rmtree(d, ignore_errors=True)
        if win is not None:
            try:
                win.distro_view.hook_player.stop()
                win.distro_view.hook_player.setSource(QUrl())
                win.master_view.player.stop()
                win.master_view.player.setSource(QUrl())
                win.suno_browser_view.shutdown_browser_sessions()
                win.distro_view.shutdown_browser_sessions()
                app.processEvents()
            except Exception:
                pass

    return app, win


if __name__ == "__main__":
    _app_ref, _win_ref = test_multi_account_switcher_all_three_websites()
    print("MULTI_ACCOUNT_SWITCHER_V29_TEST=OK")
    sys.stdout.flush()
    os._exit(0)
