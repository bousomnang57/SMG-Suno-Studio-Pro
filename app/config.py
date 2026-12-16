import os
import sys
import re
import json
import subprocess
import threading
from pathlib import Path


def hidden_subprocess_kwargs() -> dict:
    """Return Windows subprocess kwargs that suppress flashing console windows cleanly."""
    if sys.platform != "win32":
        return {}
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE
        kw["startupinfo"] = si
    except Exception:
        pass
    return kw

def get_resource_dir() -> Path:
    """Returns the base directory for bundled assets and resources across dev and PyInstaller."""
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS') and Path(sys._MEIPASS).exists():
            return Path(sys._MEIPASS)
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent

def get_asset_path(filename: str = "") -> Path:
    """Returns absolute path to an asset file or the assets directory, searching all potential bundle paths."""
    candidates = []
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            candidates.append(Path(sys._MEIPASS) / "assets")
        candidates.append(Path(sys.executable).parent / "assets")
        candidates.append(Path(sys.executable).parent / "_internal" / "assets")
    candidates.append(Path(__file__).resolve().parent.parent / "assets")
    candidates.append(Path.cwd() / "assets")

    found_dir = candidates[-1]
    for c in candidates:
        if c.exists():
            found_dir = c
            break

    return found_dir / filename if filename else found_dir

CONFIG_DIR = Path.home() / ".lyric_ai_writer"
CONFIG_FILE = CONFIG_DIR / "config.json"

# Application Metadata & Versioning
APP_NAME = "SMG Suno Studio Pro"
APP_VERSION = "3.0.0"
APP_TITLE = f"{APP_NAME} v{APP_VERSION}"
DEFAULT_UPDATE_URL = "https://raw.githubusercontent.com/bousomnang57/SMG-Suno-Studio-Pro/main/version.json"

# Canonical Hybrid Engine Catalog (Live Verified Gemini API + OpenAI API Models + Built-in Local Code Engine)
GEMINI_MODELS = [
    "gemini-flash-lite-latest",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-4-neon",
    "gemini-4-carbon",
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-pro-latest",
    "local-code-engine",
]

OPENAI_MODELS = [
    "gpt-4.1-mini",
    "gpt-4.1-nano",
    "gpt-4.1",
    "gpt-4o-mini",
    "gpt-4o",
    "gpt-5-mini",
    "gpt-5",
    "o4-mini",
    "openai/gpt-4o-mini",
    "openai/gpt-oss-20b:free",
    "llama-3.3-70b-versatile",
]

CLAUDE_MODELS = [
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "claude-opus-5-5",
    "claude-fable-5-2",
    "anthropic/claude-sonnet-4",
    "anthropic/claude-3.7-sonnet",
]

AI_MODELS = (
    [m for m in GEMINI_MODELS if m != "local-code-engine"]
    + OPENAI_MODELS
    + CLAUDE_MODELS
    + ["local-code-engine"]
)
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_CLAUDE_BASE_URL = "https://api.anthropic.com/v1"

OPENAI_PROVIDER_PRESETS = {
    "OpenAI Paid / Platform (api.openai.com)": {
        "base_url": DEFAULT_OPENAI_BASE_URL,
        "default_model": "gpt-4.1-mini",
        "key_hint": "Paste OpenAI Paid Key (sk-... or sk-proj-...)",
        "key_url": "https://platform.openai.com/api-keys",
        "free_tier": False,
        "provider": "openai",
    },
    "OpenAI Free / Mini Tier (api.openai.com)": {
        "base_url": DEFAULT_OPENAI_BASE_URL,
        "default_model": "gpt-4.1-nano",
        "key_hint": "Paste OpenAI Key (sk-... / requires free trial or credits)",
        "key_url": "https://platform.openai.com/api-keys",
        "free_tier": True,
        "provider": "openai",
    },
    "Claude Anthropic Paid (api.anthropic.com)": {
        "base_url": DEFAULT_CLAUDE_BASE_URL,
        "default_model": "claude-sonnet-5-5",
        "key_hint": "Paste Anthropic Claude Key (sk-ant-api03-...)",
        "key_url": "https://console.anthropic.com/settings/keys",
        "free_tier": False,
        "provider": "claude",
    },
    "Claude via OpenRouter (Paid & :free Pool)": {
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "anthropic/claude-sonnet-4",
        "key_hint": "Paste OpenRouter Key (sk-or-v1-...) for Paid Claude or :free models",
        "key_url": "https://openrouter.ai/keys",
        "free_tier": True,
        "provider": "openai",
    },
    "GitHub Models FREE (GPT-4o-mini / GPT-4.1)": {
        "base_url": "https://models.github.ai/inference",
        "default_model": "openai/gpt-4o-mini",
        "key_hint": "Paste FREE GitHub Token (github_pat_... or ghp_...)",
        "key_url": "https://github.com/settings/tokens",
        "free_tier": True,
        "provider": "openai",
    },
    "OpenRouter FREE (:free Models)": {
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-oss-20b:free",
        "key_hint": "Paste FREE OpenRouter Key (sk-or-v1-...)",
        "key_url": "https://openrouter.ai/keys",
        "free_tier": True,
        "provider": "openai",
    },
    "Groq FREE Fast API (Llama 3.3 70B)": {
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "key_hint": "Paste FREE Groq Key (gsk_...)",
        "key_url": "https://console.groq.com/keys",
        "free_tier": True,
        "provider": "openai",
    },
    "Local Ollama FREE (No Key Needed)": {
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3.2",
        "key_hint": "Local Ollama — no key needed (auto uses 'ollama')",
        "key_url": "https://ollama.com/download",
        "free_tier": True,
        "provider": "openai",
    },
}

# Suno Account Plans & Engine Limits (Local Profile & Credit Estimator — never stores passwords/cookies)
SUNO_PLANS = {
    "Free (50 cr/day — Personal)": {"monthly_credits": 50, "commercial": False, "badge": "Free • Personal Only"},
    "Pro (2,500 cr/mo — Commercial)": {"monthly_credits": 2500, "commercial": True, "badge": "Pro • Commercial Rights"},
    "Premier (10,000 cr/mo — Commercial)": {"monthly_credits": 10000, "commercial": True, "badge": "Premier • Commercial Rights"},
}

SUNO_ENGINES = [
    "Suno v6 Pro / Max (1000 chars)",
    "Suno v5 / v4.5 (1000 chars)",
    "Suno v4 / v3.5 (200 chars)",
    "Suno v3 (120 chars)",
    "Udio v1.5 / v2 (350 chars)",
]

DEFAULT_CONFIG = {
    "gemini_api_key": "",
    "gemini_api_keys": [],
    "gemini_model": "gemini-flash-lite-latest",
    "openai_api_key": "",
    "openai_api_keys": [],
    "openai_base_url": DEFAULT_OPENAI_BASE_URL,
    "claude_api_key": "",
    "claude_api_keys": [],
    "claude_base_url": DEFAULT_CLAUDE_BASE_URL,
    "theme": "obsidian",
    "default_region": "Global Pop & Contemporary",
    "default_genre": "Synthwave / Retro Pop",
    "default_language": "English",
    "tts_voice": "en-US-ChristopherNeural",
    "tts_rate": "+0%",
    "auto_count_syllables": True,
    "auto_check_updates": True,
    "update_url": DEFAULT_UPDATE_URL,
    "suno_plan": "Pro (2,500 cr/mo — Commercial)",
    "suno_engine": "Suno v6 Pro / Max (1000 chars)",
    "suno_account_handle": "",
    "suno_credits_remaining": 2500,
    "suno_create_url": "https://suno.com/create",
    "suno_more_options": {
        "preset": "Human Hit Radio (Recommended)",
        "exclude": "auto-tune, robotic vocals, metallic fizz, harsh sibilance, lo-fi mud, over-compressed, heavy reverb wash, repetitive loop",
        "vocal_gender": "Auto",
        "duration": "Auto",
        "max_mode": "On",
        "weirdness": 30,
        "style_influence": 75,
        "variety": "Normal",
        "personalize": "Off",
    },
    "last_lyrics": "",
    "last_title": "Untitled Song",
    "global_track_offset": 0,
    "last_launched_version": "",
    "history": []
}


def ensure_first_run_bootstrap() -> bool:
    """
    Guarantees clean zero-error first startup on ANY fresh Windows PC or first launch
    of a new release version (v3.0.0+):
      - Creates all user workspace & isolated browser profile directories
      - Ensures all new DEFAULT_CONFIG keys exist without erasing user settings/logins
      - Returns True if this is the first launch of the current APP_VERSION.
    """
    for sub in (
        "",
        "suno_downloads",
        "output_masters",
        "suno_web_profiles",
        "distro_profiles",
        "tunecore_profiles",
        "projects",
        "distro_covers",
        "exports",
    ):
        try:
            target = (CONFIG_DIR / sub) if sub else CONFIG_DIR
            target.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    prev_ver = str(config_manager.get("last_launched_version", "") or "").strip()
    is_new_version = prev_ver != APP_VERSION
    if is_new_version:
        # Non-destructive merge of any new default keys
        changed = False
        for k, v in DEFAULT_CONFIG.items():
            if k not in config_manager.config:
                config_manager.config[k] = v
                changed = True
        config_manager.config["last_launched_version"] = APP_VERSION
        if changed or prev_ver != APP_VERSION:
            config_manager.save()
    return is_new_version

def is_local_openai_base(base_url: str) -> bool:
    """Returns True if base_url targets a local OpenAI-compatible runtime (Ollama/LM Studio)."""
    b = str(base_url or "").strip().lower()
    return any(h in b for h in ("localhost", "127.0.0.1", "0.0.0.0"))


def is_claude_model(model_name: str) -> bool:
    """Returns True if model_name targets Anthropic Claude official Messages API."""
    m = str(model_name or "").strip().lower()
    if not m or m == "local-code-engine":
        return False
    # OpenRouter slash-namespaced Claude ('anthropic/claude-...') routes through OpenAI-compatible Chat Completions unless pointed at api.anthropic.com
    return m.startswith("claude-")


def is_openai_model(model_name: str) -> bool:
    """Returns True if model_name targets OpenAI or an OpenAI-compatible endpoint."""
    m = str(model_name or "").strip().lower()
    if not m or m == "local-code-engine" or m.startswith("gemini") or m.startswith("claude-"):
        return False
    if m in {x.lower() for x in OPENAI_MODELS}:
        return True
    return m.startswith(("gpt-", "o1", "o3", "o4", "openai/", "anthropic/", "llama", "meta-llama/", "deepseek", "qwen", "mistral", "gemma")) or m.endswith(":free")


def detect_provider_from_key(api_key: str = "", base_url: str = "", model_name: str = "") -> dict:
    """
    Infers likely provider, default endpoint, and Free/Paid tier characteristics from API key prefix,
    base URL, and active model name with zero network latency.
    """
    raw_k = str(api_key or "").strip()
    first_k = raw_k.split()[0].split(",")[0].strip() if raw_k else ""
    b = str(base_url or "").strip()
    b_low = b.lower()
    m_low = str(model_name or "").strip().lower()

    if first_k.startswith("sk-ant-"):
        return {
            "provider": "claude",
            "base_url": b if "anthropic.com" in b_low else DEFAULT_CLAUDE_BASE_URL,
            "tier": "Paid / Credits (Anthropic API)",
            "label": "Claude Anthropic API",
        }
    if first_k.startswith("sk-or-v1-") or "openrouter.ai" in b_low:
        return {
            "provider": "openai",
            "base_url": b if "openrouter.ai" in b_low else "https://openrouter.ai/api/v1",
            "tier": "Free (:free) + Paid Pool (OpenRouter)",
            "label": "OpenRouter (Claude/GPT/Free)",
        }
    if first_k.startswith(("github_pat_", "ghp_")) or "models.github.ai" in b_low:
        return {
            "provider": "openai",
            "base_url": b if "models.github.ai" in b_low else "https://models.github.ai/inference",
            "tier": "Free Tier (GitHub Models)",
            "label": "GitHub Models FREE",
        }
    if first_k.startswith("gsk_") or "api.groq.com" in b_low:
        return {
            "provider": "openai",
            "base_url": b if "api.groq.com" in b_low else "https://api.groq.com/openai/v1",
            "tier": "Free Tier (Groq Fast API)",
            "label": "Groq FREE Fast API",
        }
    if first_k.startswith("AIza"):
        return {
            "provider": "gemini",
            "base_url": "",
            "tier": "Free + Paid (Google Gemini)",
            "label": "Google Gemini API",
        }
    if is_local_openai_base(b_low) or first_k.lower() in {"ollama", "lm-studio", "local"}:
        return {
            "provider": "openai",
            "base_url": b or "http://localhost:11434/v1",
            "tier": "Free Local Runtime (No Key)",
            "label": "Local Ollama / LM Studio FREE",
        }
    if "api.anthropic.com" in b_low or m_low.startswith("claude-"):
        return {
            "provider": "claude",
            "base_url": b or DEFAULT_CLAUDE_BASE_URL,
            "tier": "Paid / Credits (Anthropic API)",
            "label": "Claude Anthropic API",
        }
    if first_k.startswith("sk-") or "api.openai.com" in b_low or is_openai_model(m_low):
        return {
            "provider": "openai",
            "base_url": b or DEFAULT_OPENAI_BASE_URL,
            "tier": "Paid / Free Trial Credits (OpenAI)",
            "label": "OpenAI Platform API",
        }
    return {
        "provider": "gemini",
        "base_url": b,
        "tier": "Free + Paid (Google Gemini)",
        "label": "Google Gemini API",
    }


def is_valid_gemini_key(k: str) -> bool:
    if not k or len(k) < 25:
        return False
    # Filter placeholder/dummy/sample keys
    if any(d.lower() in k.lower() for d in ["demo", "sample", "xyz123", "examplekey", "dummy"]):
        return False
    return True


def is_valid_openai_key(k: str) -> bool:
    if not k:
        return False
    low = k.lower()
    if any(d in low for d in ["demo", "sample", "xyz123", "examplekey", "dummy", "sk-your"]):
        return False
    if low in {"ollama", "lm-studio", "local"}:
        return True
    if len(k) < 20:
        return False
    return True


def _parse_key_pool(raw, validator) -> list[str]:
    """Splits newline/comma/semicolon/space separated API keys and filters via validator."""
    if not raw:
        return []
    items = raw if isinstance(raw, list) else re.split(r'[\r\n,;\s]+', str(raw))
    keys: list[str] = []
    for item in items:
        k = str(item).strip().strip("\"'[] \t•-")
        if k and k not in keys and validator(k):
            keys.append(k)
    return keys


def parse_api_keys(raw) -> list[str]:
    """Extracts unique non-empty Gemini API keys preserving order."""
    return _parse_key_pool(raw, is_valid_gemini_key)


def parse_openai_keys(raw) -> list[str]:
    """Extracts unique non-empty OpenAI API keys preserving order."""
    return _parse_key_pool(raw, is_valid_openai_key)


def is_valid_claude_key(k: str) -> bool:
    if not k:
        return False
    low = k.lower()
    if any(d in low for d in ["demo", "sample", "xyz123", "examplekey", "dummy", "sk-ant-your"]):
        return False
    return len(k) >= 20


def parse_claude_keys(raw) -> list[str]:
    """Extracts unique non-empty Anthropic Claude API keys preserving order."""
    return _parse_key_pool(raw, is_valid_claude_key)

class ConfigManager:
    """Manages application persistent settings, Gemini models, and multi-key rotation pool."""

    def __init__(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.config = DEFAULT_CONFIG.copy()
        self._key_index = 0
        self._openai_key_index = 0
        self._claude_key_index = 0
        self._lock = threading.Lock()
        self.load()

    def load(self):
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.config.update(data)
            except Exception as e:
                print(f"Warning: Failed to load config: {e}")

        # Ensure active model is valid
        current_m = self.config.get("gemini_model", "")
        legacy_deprecated = [
            "gemini-1.0-pro", "gemini-1.5-pro", "gemini-1.5-flash",
            "gemini-2.0-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite",
        ]
        if not current_m or current_m in legacy_deprecated or (current_m not in AI_MODELS and not is_openai_model(current_m) and not is_claude_model(current_m)):
            self.config["gemini_model"] = "gemini-flash-lite-latest"
            self.save()

        # Check environment variable fallback
        env_keys = os.environ.get("GEMINI_API_KEYS", "") or os.environ.get("GEMINI_API_KEY", "")
        if env_keys and not self.get_api_keys():
            self.set_api_keys(env_keys)

        env_oai_keys = os.environ.get("OPENAI_API_KEYS", "") or os.environ.get("OPENAI_API_KEY", "")
        if env_oai_keys and not self.get_openai_api_keys():
            self.set_openai_api_keys(env_oai_keys)
        if not self.config.get("openai_base_url"):
            self.config["openai_base_url"] = os.environ.get("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL) or DEFAULT_OPENAI_BASE_URL

        env_cl_keys = os.environ.get("ANTHROPIC_API_KEYS", "") or os.environ.get("ANTHROPIC_API_KEY", "") or os.environ.get("CLAUDE_API_KEY", "")
        if env_cl_keys and not self.get_claude_api_keys():
            self.set_claude_api_keys(env_cl_keys)
        if not self.config.get("claude_base_url"):
            self.config["claude_base_url"] = os.environ.get("ANTHROPIC_BASE_URL", DEFAULT_CLAUDE_BASE_URL) or DEFAULT_CLAUDE_BASE_URL

        # Normalize theme
        raw_theme = self.config.get("theme", "obsidian")
        if raw_theme in ["dark", "dark_modern"]:
            self.config["theme"] = "obsidian"
            self.save()
        elif raw_theme in ["light", "modern_light"]:
            self.config["theme"] = "canvas_light"
            self.save()

        # Normalize suno_engine to V6 Pro (1000 chars) if unset or legacy
        current_eng = self.config.get("suno_engine", "")
        if not current_eng or "400" in current_eng or current_eng not in SUNO_ENGINES:
            self.config["suno_engine"] = "Suno v6 Pro / Max (1000 chars)"
            self.save()

        # Synchronize single and multi-key lists
        keys = self.get_api_keys()
        if keys:
            self.config["gemini_api_key"] = keys[0]
            self.config["gemini_api_keys"] = keys

        oai_keys = self.get_openai_api_keys()
        if oai_keys:
            self.config["openai_api_key"] = oai_keys[0]
            self.config["openai_api_keys"] = oai_keys

        cl_keys = self.get_claude_api_keys()
        if cl_keys:
            self.config["claude_api_key"] = cl_keys[0]
            self.config["claude_api_keys"] = cl_keys

    def save(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Warning: Failed to save config: {e}")

    def get(self, key, default=None):
        return self.config.get(key, default)

    def set(self, key, value):
        self.config[key] = value
        if key == "gemini_api_key":
            parsed = parse_api_keys(value)
            if parsed:
                # Merge into api keys pool if not already primary
                current_pool = self.get_api_keys()
                for p in parsed:
                    if p not in current_pool:
                        current_pool.append(p)
                self.config["gemini_api_keys"] = current_pool
            else:
                self.config["gemini_api_keys"] = []
        elif key == "gemini_api_keys":
            parsed = parse_api_keys(value)
            self.config["gemini_api_keys"] = parsed
            self.config["gemini_api_key"] = parsed[0] if parsed else ""
        elif key == "openai_api_key":
            parsed = parse_openai_keys(value)
            if parsed:
                current_pool = self.get_openai_api_keys()
                for p in parsed:
                    if p not in current_pool:
                        current_pool.append(p)
                self.config["openai_api_keys"] = current_pool
                self.config["openai_api_key"] = current_pool[0]
            else:
                self.config["openai_api_keys"] = []
                self.config["openai_api_key"] = ""
        elif key == "openai_api_keys":
            parsed = parse_openai_keys(value)
            self.config["openai_api_keys"] = parsed
            self.config["openai_api_key"] = parsed[0] if parsed else ""
        elif key == "claude_api_key":
            parsed = parse_claude_keys(value)
            if parsed:
                current_pool = self.get_claude_api_keys()
                for p in parsed:
                    if p not in current_pool:
                        current_pool.append(p)
                self.config["claude_api_keys"] = current_pool
                self.config["claude_api_key"] = current_pool[0]
            else:
                self.config["claude_api_keys"] = []
                self.config["claude_api_key"] = ""
        elif key == "claude_api_keys":
            parsed = parse_claude_keys(value)
            self.config["claude_api_keys"] = parsed
            self.config["claude_api_key"] = parsed[0] if parsed else ""
        self.save()

    def get_api_keys(self) -> list[str]:
        """Returns all configured Gemini API keys as a list of strings."""
        pool = self.config.get("gemini_api_keys")
        if isinstance(pool, list) and pool:
            cleaned = parse_api_keys(pool)
            if cleaned:
                return cleaned

        single_key = self.config.get("gemini_api_key", "")
        if single_key:
            cleaned = parse_api_keys(single_key)
            if cleaned:
                return cleaned

        return []

    def set_api_keys(self, keys: list[str] | str):
        """Saves a pool of keys, updating both gemini_api_keys and gemini_api_key."""
        parsed = parse_api_keys(keys)
        self.config["gemini_api_keys"] = parsed
        self.config["gemini_api_key"] = parsed[0] if parsed else ""
        self.save()

    def get_next_api_key(self) -> str:
        """Returns the next API key in round-robin sequence for balanced load across the pool."""
        keys = self.get_api_keys()
        if not keys:
            return ""
        with self._lock:
            key = keys[self._key_index % len(keys)]
            self._key_index = (self._key_index + 1) % len(keys)
            return key

    def get_key_count(self) -> int:
        """Returns total number of configured Gemini API keys in the rotation pool."""
        return len(self.get_api_keys())

    def get_openai_api_keys(self) -> list[str]:
        """Returns all configured OpenAI API keys as a list of strings."""
        pool = self.config.get("openai_api_keys")
        if isinstance(pool, list) and pool:
            cleaned = parse_openai_keys(pool)
            if cleaned:
                return cleaned
        single_key = self.config.get("openai_api_key", "")
        if single_key:
            cleaned = parse_openai_keys(single_key)
            if cleaned:
                return cleaned
        if is_local_openai_base(self.get_openai_base_url()):
            return ["ollama"]
        return []

    def set_openai_api_keys(self, keys: list[str] | str):
        """Saves OpenAI key(s), updating both openai_api_keys and openai_api_key."""
        parsed = parse_openai_keys(keys)
        self.config["openai_api_keys"] = parsed
        self.config["openai_api_key"] = parsed[0] if parsed else ""
        self.save()

    def get_next_openai_api_key(self) -> str:
        """Returns the next OpenAI API key in round-robin sequence."""
        keys = self.get_openai_api_keys()
        if not keys:
            return ""
        with self._lock:
            key = keys[self._openai_key_index % len(keys)]
            self._openai_key_index = (self._openai_key_index + 1) % len(keys)
            return key

    def get_openai_key_count(self) -> int:
        """Returns total number of configured OpenAI API keys."""
        return len(self.get_openai_api_keys())

    def get_openai_base_url(self) -> str:
        raw = str(self.config.get("openai_base_url", "") or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
        return raw or DEFAULT_OPENAI_BASE_URL

    def get_claude_api_keys(self) -> list[str]:
        """Returns all configured Anthropic Claude API keys as a list of strings."""
        pool = self.config.get("claude_api_keys")
        if isinstance(pool, list) and pool:
            cleaned = parse_claude_keys(pool)
            if cleaned:
                return cleaned
        single_key = self.config.get("claude_api_key", "")
        if single_key:
            cleaned = parse_claude_keys(single_key)
            if cleaned:
                return cleaned
        return []

    def set_claude_api_keys(self, keys: list[str] | str):
        """Saves Claude API key(s), updating both claude_api_keys and claude_api_key."""
        parsed = parse_claude_keys(keys)
        self.config["claude_api_keys"] = parsed
        self.config["claude_api_key"] = parsed[0] if parsed else ""
        self.save()

    def get_next_claude_api_key(self) -> str:
        """Returns the next Claude API key in round-robin sequence."""
        keys = self.get_claude_api_keys()
        if not keys:
            return ""
        with self._lock:
            key = keys[self._claude_key_index % len(keys)]
            self._claude_key_index = (self._claude_key_index + 1) % len(keys)
            return key

    def get_claude_key_count(self) -> int:
        """Returns total number of configured Claude API keys."""
        return len(self.get_claude_api_keys())

    def get_claude_base_url(self) -> str:
        raw = str(self.config.get("claude_base_url", "") or DEFAULT_CLAUDE_BASE_URL).strip().rstrip("/")
        return raw or DEFAULT_CLAUDE_BASE_URL

    def next_track_offset(self, step: int = 1) -> int:
        """Atomically returns the current cross-session track offset and advances it on disk."""
        with self._lock:
            cur = int(self.config.get("global_track_offset", 0) or 0)
            self.config["global_track_offset"] = cur + max(1, int(step))
            self.save()
            return cur

    def add_history(self, item: dict):
        """Inserts a song into history while deduplicating normalized titles and lyric fingerprints."""
        import hashlib
        history = self.config.get("history", [])
        title_norm = re.sub(r"\s*\([^)]*\)", "", str(item.get("title", ""))).strip().lower()
        lyrics_clean = re.sub(r"\[[^\]]*\]|\s+", " ", str(item.get("lyrics", ""))).strip().lower()
        lyric_hash = hashlib.sha256(lyrics_clean.encode("utf-8", errors="ignore")).hexdigest() if lyrics_clean else ""

        filtered = []
        for h in history:
            if not isinstance(h, dict):
                continue
            ht_norm = re.sub(r"\s*\([^)]*\)", "", str(h.get("title", ""))).strip().lower()
            hl_clean = re.sub(r"\[[^\]]*\]|\s+", " ", str(h.get("lyrics", ""))).strip().lower()
            hl_hash = hashlib.sha256(hl_clean.encode("utf-8", errors="ignore")).hexdigest() if hl_clean else ""
            if (title_norm and ht_norm == title_norm) or (lyric_hash and hl_hash == lyric_hash):
                continue
            filtered.append(h)

        if lyric_hash:
            item = dict(item)
            item["lyric_hash"] = lyric_hash[:16]
        filtered.insert(0, item)
        # Keep latest 50 unique items
        self.config["history"] = filtered[:50]
        self.save()

    def get_history(self):
        return self.config.get("history", [])

    def get_suno_profile(self) -> dict:
        """Return local Suno account profile & credit estimator settings."""
        plan = self.config.get("suno_plan", "Pro (2,500 cr/mo — Commercial)")
        plan_info = SUNO_PLANS.get(plan, {"monthly_credits": 2500, "commercial": True, "badge": "Pro"})
        return {
            "plan": plan,
            "engine": self.config.get("suno_engine", "Suno v4 / v3.5 (200 chars)"),
            "handle": self.config.get("suno_account_handle", ""),
            "credits_remaining": int(self.config.get("suno_credits_remaining", plan_info["monthly_credits"])),
            "commercial": plan_info["commercial"],
            "create_url": self.config.get("suno_create_url", "https://suno.com/create"),
        }

    def consume_suno_credits(self, amount: int = 10) -> int:
        """Decrement local Suno credit estimator when a track is marked created in Suno."""
        cur = int(self.config.get("suno_credits_remaining", 2500))
        new_val = max(0, cur - max(0, int(amount)))
        self.config["suno_credits_remaining"] = new_val
        self.save()
        return new_val

# Global singleton
config_manager = ConfigManager()
