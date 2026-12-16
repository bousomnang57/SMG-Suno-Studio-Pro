"""
SMG Suno Studio Pro — Multi-Account Persistent Browser Profile Manager
Provides rock-solid, 100% isolated account profiles for ALL THREE embedded websites:
  1. Mode 5: Suno AI (suno.com)                       -> ~/.lyric_ai_writer/suno_web_profiles/
  2. Mode 7: DistroKid (distrokid.com)                -> ~/.lyric_ai_writer/distro_profiles/
  3. Mode 7: TuneCore (web.tunecore.com)              -> ~/.lyric_ai_writer/tunecore_profiles/

Key guarantees:
  - Switching between Account 1, Account 2, Account 3, or any newly created account
    NEVER affects or logs out any other account across Suno, DistroKid, or TuneCore.
  - Immutable account `id`, `storage_dir`, and `storage_name` are decoupled from the
    editable display `name` (renaming an account NEVER loses saved cookies or logins).
  - Shared `IsolatedAccountWebPage` handles OAuth/SSO login popups (e.g. Sign in with
    Google/Apple) inside the EXACT SAME account `QWebEngineProfile` so logins never
    leak into the shared default profile.
  - Clean `flush_and_shutdown_sessions()` commits SQLite Cookies & LevelDB LocalStorage
    before app exit so logins persist reliably across restarts.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.config import config_manager


DEFAULT_SUNO_ACCOUNTS: List[Dict[str, str]] = [
    {
        "id": "suno_acct_1",
        "name": "Account 1 (Primary)",
        "storage_dir": "account_1_primary",
        "storage_name": "SMGSuno_Account1Primary",
    },
    {
        "id": "suno_acct_2",
        "name": "Account 2 (Backup)",
        "storage_dir": "account_2_backup",
        "storage_name": "SMGSuno_Account2Backup",
    },
    {
        "id": "suno_acct_3",
        "name": "Account 3 (Studio)",
        "storage_dir": "account_3_studio",
        "storage_name": "SMGSuno_Account3Studio",
    },
]

DEFAULT_DISTRO_ACCOUNTS: List[Dict[str, str]] = [
    {
        "id": "distro_acct_1",
        "name": "Account 1 (Main Artist)",
        "storage_dir": "Account_1_Main_Artist",
        "storage_name": "SMGDistro_Account1MainArtist",
    },
    {
        "id": "distro_acct_2",
        "name": "Account 2 (Label / Alias)",
        "storage_dir": "Account_2_Label_Alias",
        "storage_name": "SMGDistro_Account2LabelAlias",
    },
    {
        "id": "distro_acct_3",
        "name": "Account 3 (Client Release)",
        "storage_dir": "Account_3_Client_Release",
        "storage_name": "SMGDistro_Account3ClientRelease",
    },
]

DEFAULT_TUNECORE_ACCOUNTS: List[Dict[str, str]] = [
    {
        "id": "tunecore_acct_1",
        "name": "Account 1 (Main Artist)",
        "storage_dir": "TuneCore_Account_1",
        "storage_name": "SMGTuneCore_Account1",
    },
    {
        "id": "tunecore_acct_2",
        "name": "Account 2 (Label / Alias)",
        "storage_dir": "TuneCore_Account_2",
        "storage_name": "SMGTuneCore_Account2",
    },
    {
        "id": "tunecore_acct_3",
        "name": "Account 3 (Client Release)",
        "storage_dir": "TuneCore_Account_3",
        "storage_name": "SMGTuneCore_Account3",
    },
]


class AccountProfileStore:
    """Manages persistent named browser accounts with stable on-disk cookie directories."""

    def __init__(
        self,
        namespace: str,
        config_accounts_key: str,
        config_active_id_key: str,
        config_legacy_slot_key: str,
        base_dir: Path,
        defaults: List[Dict[str, str]],
        fallback_accounts_key: Optional[str] = None,
    ):
        self.namespace = re.sub(r"[^a-zA-Z0-9]", "", namespace) or "SMG"
        self.config_accounts_key = config_accounts_key
        self.config_active_id_key = config_active_id_key
        self.config_legacy_slot_key = config_legacy_slot_key
        self.fallback_accounts_key = fallback_accounts_key
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._defaults = [dict(d) for d in defaults]
        self._default_sname_by_id = {d["id"]: d.get("storage_name", "") for d in self._defaults}

        self.accounts: List[Dict[str, str]] = self._load_accounts()
        self.active_id: str = self._load_active_id()
        self._save()

    def _load_accounts(self) -> List[Dict[str, str]]:
        raw = config_manager.get(self.config_accounts_key, None)
        if (not isinstance(raw, list) or not raw) and self.fallback_accounts_key:
            raw = config_manager.get(self.fallback_accounts_key, None)

        loaded: List[Dict[str, str]] = []
        seen_ids = set()
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict):
                    continue
                aid = str(item.get("id", "")).strip()
                name = str(item.get("name", "")).strip()
                sdir = str(item.get("storage_dir", "")).strip()
                sname = str(item.get("storage_name", "")).strip()
                if not aid or not name or aid in seen_ids:
                    continue
                if not sdir:
                    sdir = re.sub(r"[^a-zA-Z0-9_-]+", "_", aid).strip("_") or "account_1"
                if not sname:
                    sname = self._default_sname_by_id.get(aid) or f"SMG_{self.namespace}_{re.sub(r'[^a-zA-Z0-9_]', '', aid)}"
                seen_ids.add(aid)
                loaded.append({"id": aid, "name": name, "storage_dir": sdir, "storage_name": sname})
        if not loaded:
            loaded = [dict(d) for d in self._defaults]
        return loaded

    def _load_active_id(self) -> str:
        saved_id = str(config_manager.get(self.config_active_id_key, "") or "").strip()
        if saved_id and self.get_by_id(saved_id) is not None:
            return saved_id
        legacy_name = str(config_manager.get(self.config_legacy_slot_key, "") or "").strip()
        if legacy_name:
            found = self.get_by_name(legacy_name)
            if found is not None:
                return found["id"]
        return self.accounts[0]["id"]

    def _save(self):
        config_manager.set(self.config_accounts_key, [dict(a) for a in self.accounts])
        config_manager.set(self.config_active_id_key, self.active_id)
        if self.config_legacy_slot_key:
            config_manager.set(self.config_legacy_slot_key, self.active_account["name"])

    @property
    def account_names(self) -> List[str]:
        return [a["name"] for a in self.accounts]

    @property
    def active_account(self) -> Dict[str, str]:
        found = self.get_by_id(self.active_id)
        if found is not None:
            return found
        self.active_id = self.accounts[0]["id"]
        return self.accounts[0]

    @property
    def active_name(self) -> str:
        return self.active_account["name"]

    def get_by_id(self, acct_id: str) -> Optional[Dict[str, str]]:
        target = str(acct_id or "").strip()
        for a in self.accounts:
            if a["id"] == target:
                return a
        return None

    def get_by_name(self, name: str) -> Optional[Dict[str, str]]:
        target = str(name or "").strip()
        for a in self.accounts:
            if a["name"] == target:
                return a
        return None

    def _unique_name(self, desired: str, exclude_id: str = "") -> str:
        base = " ".join(str(desired or "").split()).strip() or f"Account {len(self.accounts) + 1}"
        existing = {a["name"].lower() for a in self.accounts if a["id"] != exclude_id}
        if base.lower() not in existing:
            return base
        n = 2
        while f"{base} ({n})".lower() in existing:
            n += 1
        return f"{base} ({n})"

    def set_active_by_id(self, acct_id: str) -> Optional[Dict[str, str]]:
        found = self.get_by_id(acct_id)
        if found is None:
            return None
        self.active_id = found["id"]
        self._save()
        return found

    def set_active_by_name(self, name: str) -> Optional[Dict[str, str]]:
        found = self.get_by_name(name)
        if found is None:
            return None
        self.active_id = found["id"]
        self._save()
        return found

    def add_account(self, name: str) -> Dict[str, str]:
        clean_name = self._unique_name(name)
        suffix = uuid.uuid4().hex[:8]
        acct_id = f"{self.namespace.lower()}_acct_{suffix}"
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", clean_name).strip("_")[:24] or "account"
        storage_dir = f"{slug}_{suffix}"
        storage_name = f"SMG_{self.namespace}_{suffix}"
        entry = {
            "id": acct_id,
            "name": clean_name,
            "storage_dir": storage_dir,
            "storage_name": storage_name,
        }
        self.accounts.append(entry)
        self.active_id = acct_id
        self.profile_dir(acct_id)
        self._save()
        return entry

    def rename_account(self, acct_id: str, new_name: str) -> Optional[Dict[str, str]]:
        found = self.get_by_id(acct_id)
        if found is None:
            return None
        clean_name = self._unique_name(new_name, exclude_id=found["id"])
        found["name"] = clean_name
        # NOTE: `id`, `storage_dir`, and `storage_name` are NEVER changed on rename,
        # so saved login cookies & localStorage remain 100% intact!
        self._save()
        return found

    def delete_account(self, acct_id: str) -> Tuple[bool, Optional[Dict[str, str]]]:
        if len(self.accounts) <= 1:
            return False, None
        idx = next((i for i, a in enumerate(self.accounts) if a["id"] == acct_id), -1)
        if idx < 0:
            return False, None
        removed = self.accounts.pop(idx)
        if self.active_id == acct_id:
            next_idx = min(idx, len(self.accounts) - 1)
            self.active_id = self.accounts[next_idx]["id"]
        self._save()
        return True, removed

    def profile_dir(self, acct_id_or_name: str) -> Path:
        acct = self.get_by_id(acct_id_or_name) or self.get_by_name(acct_id_or_name)
        if acct is not None:
            sdir = acct["storage_dir"]
        else:
            sdir = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(acct_id_or_name or "default")).strip("_") or "default"
        p = self.base_dir / sdir
        (p / "storage").mkdir(parents=True, exist_ok=True)
        (p / "cache").mkdir(parents=True, exist_ok=True)
        return p

    def storage_name(self, acct_id_or_name: str) -> str:
        acct = self.get_by_id(acct_id_or_name) or self.get_by_name(acct_id_or_name)
        if acct is not None and acct.get("storage_name"):
            return str(acct["storage_name"])
        key = acct["id"] if acct is not None else str(acct_id_or_name or "default")
        safe = re.sub(r"[^a-zA-Z0-9_]", "", key) or "default"
        return f"SMG_{self.namespace}_{safe}"


def _clean_desktop_chrome_ua(raw_ua: str) -> str:
    """
    Strip the embedded `QtWebEngine/x.y.z` token while keeping the exact Chromium version
    so Clerk (suno.com), Google OAuth, DistroKid, and TuneCore issue persistent login cookies.
    """
    ua = str(raw_ua or "").strip()
    if not ua:
        return (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
        )
    cleaned = re.sub(r"\s*QtWebEngine/\S+", "", ua).strip()
    return cleaned or ua


def build_isolated_web_profile(storage_name: str, profile_dir: Path, parent):
    """
    Creates a truly persistent, isolated QWebEngineProfile backed by explicit
    per-account `storage` and `cache` directories on disk.
    Must be created ONCE per account ID and reused (never duplicated for the same storage_name).
    """
    from PyQt6.QtWebEngineCore import QWebEngineProfile

    storage_path = Path(profile_dir) / "storage"
    cache_path = Path(profile_dir) / "cache"
    storage_path.mkdir(parents=True, exist_ok=True)
    cache_path.mkdir(parents=True, exist_ok=True)

    profile = QWebEngineProfile(storage_name, parent)
    profile.setPersistentStoragePath(str(storage_path))
    profile.setCachePath(str(cache_path))
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
    profile.setPersistentCookiesPolicy(
        QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
    )
    try:
        profile.setHttpUserAgent(_clean_desktop_chrome_ua(profile.httpUserAgent()))
    except Exception:
        pass
    # Eagerly hydrate persisted cookies from SQLite before the first navigation
    try:
        profile.cookieStore().loadAllCookies()
    except Exception:
        pass
    return profile


def create_isolated_popup_page(parent_page, owner_widget=None):
    """
    Opens OAuth / SSO login popups (e.g., Sign in with Google / Apple / Microsoft)
    inside a clean dialog bound to the EXACT SAME isolated QWebEngineProfile as
    `parent_page`, so login cookies are saved into THAT account and never leak
    into the shared default profile.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QDialog, QVBoxLayout

    dlg = QDialog(owner_widget)
    dlg.setWindowTitle("Account Sign-In (Isolated Profile)")
    dlg.resize(540, 680)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(0, 0, 0, 0)

    pop_view = QWebEngineView(dlg)
    pop_page = QWebEnginePage(parent_page.profile(), pop_view)
    ps = pop_page.settings()
    ps.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
    ps.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
    ps.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
    ps.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
    ps.setAttribute(QWebEngineSettings.WebAttribute.AllowWindowActivationFromJavaScript, True)
    ps.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
    pop_view.setPage(pop_page)
    lay.addWidget(pop_view)

    # Keep a live reference on parent_page until popup closes so GC never drops it mid-OAuth
    popups = getattr(parent_page, "_active_oauth_popups", None)
    if popups is None:
        popups = []
        setattr(parent_page, "_active_oauth_popups", popups)
    popups.append(dlg)

    def _cleanup(*_args):
        try:
            pop_view.setPage(None)
            pop_page.deleteLater()
        except Exception:
            pass
        try:
            if dlg in popups:
                popups.remove(dlg)
        except Exception:
            pass

    pop_page.windowCloseRequested.connect(dlg.close)
    dlg.destroyed.connect(_cleanup)
    dlg.show()
    return pop_page


def flush_and_shutdown_sessions(sessions: Dict[str, Dict[str, object]], flush_ms: int = 240):
    """
    Cleanly shuts down all cached QWebEngineView / QWebEnginePage / QWebEngineProfile
    instances in the strict order Qt 6.11 requires (detach views -> delete pages ->
    flush event loop -> delete profiles -> brief async wait) so Chromium's NetworkService
    commits every account's SQLite Cookies & LevelDB LocalStorage cleanly to disk.
    """
    from PyQt6.QtCore import QEventLoop, QTimer
    from PyQt6.QtWidgets import QApplication

    profiles = []
    for sess in list(sessions.values()):
        view = sess.get("view")
        page = sess.get("page")
        profile = sess.get("profile")
        if page is not None:
            for pop in list(getattr(page, "_active_oauth_popups", []) or []):
                try:
                    pop.close()
                except Exception:
                    pass
        try:
            if view is not None:
                view.setPage(None)
        except Exception:
            pass
        try:
            if page is not None:
                page.deleteLater()
        except Exception:
            pass
        if profile is not None:
            profiles.append(profile)
    sessions.clear()

    app = QApplication.instance()
    if app is not None and profiles:
        try:
            app.processEvents()
            if flush_ms > 0:
                lp1 = QEventLoop()
                QTimer.singleShot(min(120, flush_ms // 2), lp1.quit)
                lp1.exec()
        except Exception:
            pass

    for prof in profiles:
        try:
            prof.deleteLater()
        except Exception:
            pass

    if app is not None and profiles:
        try:
            app.processEvents()
            if flush_ms > 0:
                lp2 = QEventLoop()
                QTimer.singleShot(flush_ms, lp2.quit)
                lp2.exec()
        except Exception:
            pass
