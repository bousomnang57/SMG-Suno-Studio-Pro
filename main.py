"""
SMG Suno Studio Pro — Global Music Studio
Main Desktop Application Launcher (PyQt6 + Gemini AI)
Hardened for portable zero-error execution across all Windows 10/11 PCs.
"""

import sys
import os
import traceback
from pathlib import Path

# Ensure the project root is in sys.path (dev & frozen PyInstaller)
_BOOT_DIR = os.path.dirname(os.path.abspath(__file__))
if _BOOT_DIR not in sys.path:
    sys.path.insert(0, _BOOT_DIR)

# Force UTF-8 I/O, null GUI stream guard (console=False), & bundled SSL CA certificates before any network/AI imports
os.environ.setdefault("PYTHONUTF8", "1")
if sys.stdout is None:
    try:
        sys.stdout = open(os.devnull, "w", encoding="utf-8", errors="ignore")
    except Exception:
        pass
if sys.stderr is None:
    try:
        sys.stderr = open(os.devnull, "w", encoding="utf-8", errors="ignore")
    except Exception:
        pass

if getattr(sys, "frozen", False):
    # Prevent external Python or Qt installations on other Windows PCs from hijacking DLLs/plugins
    os.environ.pop("PYTHONPATH", None)
    os.environ.pop("PYTHONHOME", None)
    if "--smoke-test" not in sys.argv and os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
        os.environ.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)

    _dll_dirs = [
        Path(sys.executable).parent,
        Path(sys.executable).parent / "_internal",
        Path(sys.executable).parent / "_internal" / "PyQt6" / "Qt6" / "bin",
    ]
    if hasattr(sys, "_MEIPASS"):
        _mp = Path(sys._MEIPASS)
        _dll_dirs.extend([_mp, _mp / "PyQt6" / "Qt6" / "bin"])
    for _dd in _dll_dirs:
        if _dd.exists():
            try:
                os.add_dll_directory(str(_dd))
            except Exception:
                pass
            if str(_dd) not in os.environ.get("PATH", ""):
                os.environ["PATH"] = str(_dd) + os.pathsep + os.environ.get("PATH", "")

    # Pin QT_PLUGIN_PATH strictly to the bundled PyQt6 plugins folder so external Qt apps never break startup
    for _p_root in (
        Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)),
        Path(sys.executable).parent / "_internal",
        Path(sys.executable).parent,
    ):
        _qt_plugs = _p_root / "PyQt6" / "Qt6" / "plugins"
        if _qt_plugs.exists():
            os.environ["QT_PLUGIN_PATH"] = str(_qt_plugs)
            break

try:
    import certifi
    _CA_PATH = certifi.where()
    if _CA_PATH and os.path.exists(_CA_PATH):
        os.environ.setdefault("SSL_CERT_FILE", _CA_PATH)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", _CA_PATH)
except Exception:
    pass


def _install_crash_logger():
    """Log unhandled exceptions to ~/.lyric_ai_writer/crash.log so frozen builds never fail silently."""
    log_dir = Path.home() / ".lyric_ai_writer"

    def _handle_exception(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        trace_txt = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            with open(log_dir / "crash.log", "a", encoding="utf-8") as f:
                f.write("\n" + "=" * 60 + "\n")
                f.write(trace_txt)
        except Exception:
            pass
        if "--smoke-test" in sys.argv:
            os._exit(1)
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance():
                QMessageBox.critical(
                    None,
                    "SMG Suno Studio Pro — Unexpected Error",
                    f"An unexpected error occurred and was logged to:\n{log_dir / 'crash.log'}\n\n{exc_value}"
                )
        except Exception:
            pass

    sys.excepthook = _handle_exception


from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QCoreApplication
from PyQt6.QtGui import QFont, QIcon, QFontDatabase

# Ensure persistent 3rd-party auth cookies (Clerk / Google OAuth on Suno, DistroKid, TuneCore)
# survive across app restarts in Chromium 130+ / Qt 6.11 WebEngine!
_BASE_CHROMIUM_FLAGS = "--disable-features=ThirdPartyStoragePartitioning,TrackingProtection3pcd"
if getattr(sys, "frozen", False):
    os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS",
        f"--disable-gpu-sandbox --no-sandbox --ignore-gpu-blocklist {_BASE_CHROMIUM_FLAGS}",
    )
else:
    _cur_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "ThirdPartyStoragePartitioning" not in _cur_flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{_cur_flags} {_BASE_CHROMIUM_FLAGS}".strip()

# Preload QtWebEngineProcess.exe & resources BEFORE importing QtWebEngineWidgets in frozen builds
if getattr(sys, "frozen", False):
    _early_roots = [
        Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)),
        Path(sys.executable).parent,
        Path(sys.executable).parent / "_internal",
    ]
    for _er in _early_roots:
        if not _er.exists():
            continue
        for _rel in (
            Path("PyQt6") / "Qt6" / "bin" / "QtWebEngineProcess.exe",
            Path("Qt6") / "bin" / "QtWebEngineProcess.exe",
            Path("QtWebEngineProcess.exe"),
        ):
            _p = _er / _rel
            if _p.exists():
                os.environ.setdefault("QTWEBENGINEPROCESS_PATH", str(_p))
                break
        for _res_rel in (
            Path("PyQt6") / "Qt6" / "resources",
            Path("Qt6") / "resources",
            Path("resources"),
        ):
            _r = _er / _res_rel
            if _r.exists() and (_r / "icudtl.dat").exists():
                os.environ.setdefault("QTWEBENGINE_RESOURCES_PATH", str(_r))
                break
        for _loc_rel in (
            Path("PyQt6") / "Qt6" / "translations" / "qtwebengine_locales",
            Path("Qt6") / "translations" / "qtwebengine_locales",
        ):
            _l = _er / _loc_rel
            if _l.exists():
                os.environ.setdefault("QTWEBENGINE_LOCALES_PATH", str(_l))
                break

# Preload Chromium WebEngine OpenGL context sharing BEFORE any QApplication or Qt widget creation
# Crucial on Windows to prevent "QtWebEngineWidgets must be imported or Qt.AA_ShareOpenGLContexts must be set before a QCoreApplication instance is created"
try:
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
except Exception:
    pass

from app.config import (
    ensure_first_run_bootstrap,
    get_asset_path,
    get_resource_dir,
    APP_NAME,
    APP_VERSION,
)
from app.ui.select_only_guard import install_select_only_guard
from app.ui.main_window import MainWindow


def setup_application_fonts():
    """Load bundled Khmer and UI fonts into memory so the app renders perfectly on all PCs."""
    fonts_dir = get_asset_path("fonts")
    if fonts_dir.exists():
        for font_file in sorted(fonts_dir.glob("*.ttf")):
            try:
                QFontDatabase.addApplicationFont(str(font_file))
            except Exception:
                pass


def _extract_cli_project_file(argv: list[str]) -> Path | None:
    """Resolve an optional .smgsong / .json / .txt / .lrc / .cho path before changing cwd."""
    supported = {".smgsong", ".json", ".txt", ".lrc", ".cho"}
    for arg in argv[1:]:
        if arg.startswith("-"):
            continue
        try:
            p = Path(arg).expanduser().resolve()
            if p.is_file() and p.suffix.lower() in supported:
                return p
        except Exception:
            continue
    return None


def main():
    _install_crash_logger()

    smoke_test = "--smoke-test" in sys.argv
    initial_project_file = _extract_cli_project_file(sys.argv)

    # If running frozen executable, ensure current working directory is the app bundle folder
    try:
        os.chdir(get_resource_dir())
    except Exception:
        pass

    # Improve Chromium WebEngine & Qt stability across diverse Windows 10/11 PCs, GPUs & non-admin installs
    if getattr(sys, "frozen", False):
        # Explicitly locate bundled QtWebEngineProcess.exe and resources so WebEngine never opens blank on other PCs
        _bundle_roots = [get_resource_dir(), Path(sys.executable).parent, Path(sys.executable).parent / "_internal"]
        for _root in _bundle_roots:
            if not _root.exists():
                continue
            for _rel in (
                Path("PyQt6") / "Qt6" / "bin" / "QtWebEngineProcess.exe",
                Path("Qt6") / "bin" / "QtWebEngineProcess.exe",
                Path("QtWebEngineProcess.exe"),
            ):
                _proc = _root / _rel
                if _proc.exists():
                    os.environ.setdefault("QTWEBENGINEPROCESS_PATH", str(_proc))
                    break
            for _res_rel in (
                Path("PyQt6") / "Qt6" / "resources",
                Path("Qt6") / "resources",
                Path("resources"),
            ):
                _rdir = _root / _res_rel
                if _rdir.exists() and (_rdir / "icudtl.dat").exists():
                    os.environ.setdefault("QTWEBENGINE_RESOURCES_PATH", str(_rdir))
                    break
            for _loc_rel in (
                Path("PyQt6") / "Qt6" / "translations" / "qtwebengine_locales",
                Path("Qt6") / "translations" / "qtwebengine_locales",
            ):
                _ldir = _root / _loc_rel
                if _ldir.exists():
                    os.environ.setdefault("QTWEBENGINE_LOCALES_PATH", str(_ldir))
                    break

    # First-run / new-version directory & config bootstrap (zero-error clean PC start)
    is_first_new_version = False
    if not smoke_test:
        try:
            is_first_new_version = ensure_first_run_bootstrap()
        except Exception:
            pass

    # Enable High DPI and Modern Scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("SMG Studio")

    # Set Application Window Icon
    logo_path = get_asset_path("logo.png")
    if logo_path.exists():
        app.setWindowIcon(QIcon(str(logo_path)))

    # Load Bundled Khmer & Latin Fonts
    setup_application_fonts()

    # Set default modern font with robust Khmer fallback
    font = QFont()
    font.setFamilies([
        "Segoe UI",
        "Khmer OS Battambang",
        "Noto Sans Khmer",
        "Khmer OS Content",
        "Khmer UI",
        "Leelawadee UI",
        "Arial",
        "sans-serif"
    ])
    font.setPointSize(10)
    app.setFont(font)

    # MainWindow._apply_all_themes() applies the active studio stylesheet in a single pass
    window = MainWindow()
    install_select_only_guard(app, window)
    if logo_path.exists():
        window.setWindowIcon(QIcon(str(logo_path)))
    if is_first_new_version and hasattr(window, "statusBar") and window.statusBar():
        window.statusBar().showMessage(
            f"✨ Welcome to {APP_NAME} v{APP_VERSION} — First Launch Ready Across All 8 Studio Modes!",
            9000,
        )

    # If launched by double-clicking a .smgsong or lyric file, open it directly into the studio
    if initial_project_file is not None:
        try:
            from app.project_manager import ProjectManager
            proj = ProjectManager.load_project(str(initial_project_file))
            window._apply_project(proj)
            if initial_project_file.suffix.lower() == ".smgsong":
                window.current_project_path = str(initial_project_file)
                window._update_window_title()
            window._set_studio_mode(3)
        except Exception:
            pass

    if smoke_test:
        # Automated frozen-EXE health verification across all 8 Studio Modes + core DSP/AI/WebEngine runtimes
        import numpy as _np
        import scipy.signal as _sp_sig
        import scipy.ndimage as _sp_ndi
        import soundfile as _sf
        import imageio_ffmpeg as _iio_ff
        import requests as _req
        from app.config import (
            AI_MODELS as _AIM,
            CLAUDE_MODELS as _CLM,
            GEMINI_MODELS as _GEM,
            OPENAI_PROVIDER_PRESETS as _OAI_PRESETS,
            detect_provider_from_key as _dpk,
            is_claude_model as _is_cl,
            is_openai_model as _is_oai,
        )
        from app.gemini_client import (
            _filter_and_rank_chat_models as _rank_m,
            has_cloud_ai_for_model as _has_ai,
        )
        from app.audio_mastering_engine import (
            AudioMasteringEngine as _AME,
            NEW_VOICE_REPLACE_CHAIN_NAME as _NVR_CHAIN,
            FL_EDITION_PROFILES as _FLEP,
        )
        from app.mastering_presets import MASTERING_TARGETS as _MTGT
        from app.ui.mastering_workers import (
            BatchMasterPoolWorker as _BMPW,
            VoiceReplaceWorker as _VRW,
            VocalMixWorker as _VMW,
        )
        from app.anti_cliche_engine import (
            AntiClicheEngine as _ACE_TITLE,
            PRO_TITLE_STYLES as _PTS,
        )
        from app.voice_replacer_engine import VoiceReplacerEngine as _VRE
        from app.mastering_pro_suite import MasteringProSuite as _MPS
        from app.account_profile_manager import AccountProfileStore as _APS
        from app.release_disclosure import ReleaseDisclosureManager as _RDM
        from app.daw_session_pack import DAWSessionPackExporter as _DAWE
        from app.distro_packager import DistroStagePackager as _DSP
        from app.studio_deep_features import (
            AlbumCohesionEngine as _ACE,
            CommercialReferenceLibrary as _CRL,
            ReleaseVideoPackEngine as _RVPE,
            StemProMixerEngine as _SPME,
        )
        from app.video_visualizer_engine import MusicVideoVisualizerEngine as _MVVE
        from app.dsp_fast_kernels import HAS_NUMBA as _HN
        from app.ui.settings_dialog import SettingsDialog as _SDlg

        _t = _np.zeros((2048, 2), dtype=_np.float32)
        _ = _VRE.apply_studio_vocal_silk_chain(_t.astype(_np.float64), 44100, smoothness_pct=80.0)
        _ = _VRE.apply_chorus_harmony_stack(_t.astype(_np.float64), 44100, chorus_harmony_pct=30.0)
        _ = _VRE.splice_replaced_region(_t, _t, 44100, 0.0, 0.02, xfade_ms=5.0)
        _wm = _AME.apply_watermark_phase_scrambler(_t, 44100, amount_pct=65.0)
        assert _wm.shape == _t.shape and _np.isfinite(_wm).all()
        assert _NVR_CHAIN in _FLEP and len(_MTGT) >= 6
        assert _AME.sanitize_master_filename_stem("Track_01_Suno_v4 (Suno)", strip_generator_tags=True) == "Track_01"
        assert _BMPW is not None and _VRW is not None and _VMW is not None
        assert len(_PTS) == 5 and _ACE_TITLE.polish_professional_title("leave the door open (Part 2).") == "Leave the Door Open"
        assert _ACE_TITLE.is_title_too_similar("កាហ្វេត្រជាក់មុនភ្លៀង", ["កាហ្វេត្រជាក់ក្រោយភ្លៀង"])[0]
        _risk = _AME.scan_ai_distribution_risk(_wm, 44100)
        assert "hf_watermark_score" in _risk and "phase_rigidity_score" in _risk
        _ = _sp_ndi.gaussian_filter(_np.ones((8, 8)), sigma=1.0)
        assert _sp_sig.butter(2, 0.1, output="sos") is not None
        assert _iio_ff.get_ffmpeg_exe()
        assert "gemini-4-hydrogen" in _GEM and "gemini-4-neon" in _GEM and "gemini-3.8-flash" in _GEM
        assert "gpt-4.1-mini" in _AIM and "claude-sonnet-5-5" in _CLM
        assert _is_oai("gpt-4o") and _is_cl("claude-sonnet-5-5") and len(_OAI_PRESETS) >= 7
        assert _dpk("sk-ant-test1234567890123456")["provider"] == "claude"
        assert "gpt-4.1-mini" in _rank_m(["whisper-1", "gpt-4.1-mini"], "openai")
        assert isinstance(_has_ai("gpt-4.1-mini"), tuple) and isinstance(_HN, bool)
        assert _sf is not None and _req is not None and _MPS is not None and _APS is not None
        assert _RDM is not None and _DAWE is not None and _DSP is not None
        assert _SPME is not None and _CRL is not None and _ACE is not None and _RVPE is not None and _MVVE is not None
        assert hasattr(window.distro_view, "btn_yt_safe_guard") and hasattr(window.batch_view, "combo_title_style")
        assert hasattr(window.master_view, "btn_nv_preview_10s") and hasattr(window.master_view, "slider_nv_chorus_harmony")
        _sd = _SDlg(window, is_dark=True)
        assert hasattr(_sd, "openai_preset_combo") and hasattr(_sd, "claude_key_input") and hasattr(_sd, "btn_detect_models")
        assert _sd.settings_tabs.count() == 3

        for idx in range(window.stack.count()):
            window._set_studio_mode(idx)
        window.hide()
        app.processEvents()
        if sys.stdout is not None:
            sys.stdout.flush()
        if sys.stderr is not None:
            sys.stderr.flush()
        os._exit(0)

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
