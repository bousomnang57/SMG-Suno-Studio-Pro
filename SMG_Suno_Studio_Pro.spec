# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller Production Spec for SMG Suno Studio Pro v3.2.0
Hardened for zero-error standalone execution on ANY Windows 10/11 (x64) PC:
- Bundles all app.* modules (Modular Mastering Presets/Workers, Replace Pro 5-Feature Suite, Post-Replace Vocal Silk Master, Pro Song Title Engine, Mode 7 YouTube 11-Channel Safe Guard, UploadReadyVault, DistroAutoFillBuilder)
- Bundles PyQt6 QtWidgets, QtGui, QtCore, QtSvg, QtMultimedia + QtWebEngine (Chromium QtWebEngineProcess.exe, icudtl.dat, pak, locales)
- Bundles NumPy + SciPy (signal, ndimage, fft, interpolate + OpenBLAS DLLs), Pillow (PIL), fpdf2, edge_tts/aiohttp, requests, imageio_ffmpeg, soundfile (libsndfile DLLs), mutagen, pywin32
- Bundles certifi CA certificates for resilient HTTPS/Gemini/Auto-Updater calls
- Bundles VC++ 2015-2022 runtime DLLs (vcruntime140, vcruntime140_1, msvcp140, msvcp140_1, concrt140, vcomp140)
- Bundles assets/ (icons, SVGs, Khmer fonts) and version.json
"""

import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, collect_dynamic_libs
from PyInstaller.utils.hooks.qt import pyqt6_library_info

block_cipher = None
base_dir = Path(os.path.abspath('.'))

# ── 1. Data Files (Assets, Khmer Fonts, Version Manifest, SSL Certs, FPDF, SoundFile, FFmpeg, WebEngine) ──
datas = [
    (str(base_dir / 'assets'), 'assets'),
    (str(base_dir / 'version.json'), '.'),
]

for pkg in ('certifi', 'fpdf', 'imageio_ffmpeg', '_soundfile_data', 'faster_whisper'):
    try:
        datas.extend(collect_data_files(pkg))
    except Exception:
        pass

# ── 2. Portable Windows VC++ Runtime & Native Binaries (NumPy / SciPy / SoundFile / PIL) ──
binaries = []
_dll_names = (
    'vcruntime140.dll',
    'vcruntime140_1.dll',
    'vcruntime140_threads.dll',
    'msvcp140.dll',
    'msvcp140_1.dll',
    'msvcp140_2.dll',
    'msvcp140_atomic_wait.dll',
    'msvcp140_codecvt_ids.dll',
    'concrt140.dll',
    'vcomp140.dll',
    'vccorlib140.dll',
)
_qt_bin_search = []
try:
    import PyQt6 as _pq6_boot
    _qt_bin_search.append(Path(_pq6_boot.__file__).parent / 'Qt6' / 'bin')
except Exception:
    pass
_search_dirs = _qt_bin_search + [
    Path(sys.base_prefix),
    Path(sys.prefix),
    Path(sys.executable).parent,
    Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32',
]
_added_dlls = set()
for dll_name in _dll_names:
    for sdir in _search_dirs:
        cand = sdir / dll_name
        if cand.exists() and dll_name.lower() not in _added_dlls:
            binaries.append((str(cand), '.'))
            _added_dlls.add(dll_name.lower())
            break

for dyn_pkg in ('PIL', 'numpy', 'scipy', '_soundfile_data', 'ctranslate2', 'tokenizers', 'av'):
    try:
        binaries.extend(collect_dynamic_libs(dyn_pkg))
    except Exception:
        pass

# ── 2a. Qt6 Fallback OpenGL / D3DCompiler / Multimedia / TLS Plugins for Clean Windows PCs ──
try:
    import PyQt6
    _qt6_dir = Path(PyQt6.__file__).parent / 'Qt6'
    _qt6_bin = _qt6_dir / 'bin'
    _seen_qbin = set()
    for _qt_glob in ('d3d*.dll', 'opengl32sw.dll', 'libEGL*.dll', 'libGLESv2*.dll', 'av*.dll', 'sw*.dll', 'dx*.dll'):
        for _qpath in _qt6_bin.glob(_qt_glob):
            if _qpath.name.lower() not in _seen_qbin:
                binaries.append((str(_qpath), 'PyQt6/Qt6/bin'))
                _seen_qbin.add(_qpath.name.lower())
    _qt6_plugins = _qt6_dir / 'plugins'
    for _p_sub in ('platforms', 'multimedia', 'tls', 'networkinformation', 'iconengines', 'imageformats', 'styles'):
        _psrc = _qt6_plugins / _p_sub
        if _psrc.exists():
            for _pdll in _psrc.glob('*.dll'):
                binaries.append((str(_pdll), f'PyQt6/Qt6/plugins/{_p_sub}'))
except Exception as _q_exc:
    print(f"Notice: Extra Qt6 bin/plugin collection: {_q_exc}")

# ── 2b. Explicit Chromium WebEngine Process & Resources (Prevents Blank WebEngine on Other PCs) ──
if pyqt6_library_info.version is not None:
    try:
        web_bins, web_datas = pyqt6_library_info.collect_qtwebengine_files()
        binaries.extend(web_bins)
        datas.extend(web_datas)
    except Exception as e:
        print(f"Notice: WebEngine collection via hook info: {e}")

# ── 3. Explicit Hidden Imports (Zero ModuleNotFoundError on Clean Windows 10/11 PCs) ──
hiddenimports = [
    # PyQt6 GUI, SVG Icons, Multimedia & Embedded WebEngine Browser
    'PyQt6',
    'PyQt6.QtCore',
    'PyQt6.QtGui',
    'PyQt6.QtWidgets',
    'PyQt6.QtSvg',
    'PyQt6.QtOpenGL',
    'PyQt6.QtOpenGLWidgets',
    'PyQt6.QtMultimedia',
    'PyQt6.QtMultimediaWidgets',
    'PyQt6.QtWebEngineWidgets',
    'PyQt6.QtWebEngineCore',
    'PyQt6.QtWebChannel',
    'PyQt6.QtNetwork',
    'PyQt6.QtPrintSupport',
    'PyQt6.sip',

    # Google Gemini SDK & Async HTTP/SSL Stack
    'google',
    'google.genai',
    'google.genai.types',
    'google.genai.client',
    'google.genai.models',
    'pydantic',
    'pydantic_core',
    'anyio',
    'anyio._backends._asyncio',
    'sniffio',
    'httpx',
    'httpcore',
    'h11',
    'requests',
    'urllib3',
    'idna',
    'certifi',
    'ssl',
    '_ssl',
    'cryptography',
    'sqlite3',
    '_sqlite3',
    'select',
    'selectors',
    'queue',
    'concurrent.futures',
    'mimetypes',
    'urllib.request',
    'urllib.parse',

    # Audio DSP, Mastering, Smooth Voice Replacer, Imaging, PDF & TTS Engines
    'PIL',
    'PIL.Image',
    'PIL.ImageDraw',
    'PIL.ImageFont',
    'PIL.ImageFilter',
    'numpy',
    'scipy',
    'scipy.signal',
    # Synced Lyrics & Modular Mastering / Replace Pro / Batch Title / Distro Engines
    'app.lyric_sync_engine',
    'app.ui.lyric_sync_dialog',
    'app.mastering_presets',
    'app.ui.mastering_workers',
    'app.audio_mastering_engine',
    'app.voice_replacer_engine',
    'app.fl_deep_mastering_dsp',
    'app.dsp_fast_kernels',
    'app.mastering_pro_suite',
    'app.anti_cliche_engine',
    'app.distro_packager',
    'app.upload_ready_vault',
    'app.release_disclosure',
    'app.daw_session_pack',
    'app.account_profile_manager',
    'app.studio_deep_features',
    'app.video_visualizer_engine',
    'app.cover_art_generator',
    'app.music_bg_feed',
    'faster_whisper', 'faster_whisper.transcribe', 'faster_whisper.utils',
    'ctranslate2', 'tokenizers', 'huggingface_hub', 'av',
    'scipy.ndimage',
    'scipy.fft',
    'scipy.interpolate',
    'scipy.linalg',
    'scipy.special',
    'scipy.stats',
    'scipy._lib',
    'scipy._lib.messagestream',
    'fpdf',
    'edge_tts',
    'aiohttp',
    'imageio_ffmpeg',
    'mutagen',
    'mutagen.mp3',
    'mutagen.id3',
    'mutagen.wave',
    'mutagen.flac',
    'soundfile',
    '_soundfile_data',
    'cffi',
    '_cffi_backend',
    'charset_normalizer',
    'multidict',
    'yarl',
    'win32com',
    'win32com.client',
    'pythoncom',
    'pywintypes',
    'winsound',

    # Standard Library Modules Used Dynamically
    'asyncio',
    'base64',
    'colorsys',
    'ctypes',
    'importlib',
    'json',
    'wave',
    'struct',
    'math',
    'shutil',
    'tempfile',
    'threading',
    'traceback',
    'unicodedata',
    'pathlib',
    'hashlib',
    'hmac',
    'winreg',
    'platform',
    'uuid',
    'zipfile',
    'csv',
    'html',
    're',
    'dataclasses',
    'xml.etree.ElementTree',
]

# Auto-collect all internal app modules + core runtime packages (excluding bulky *.tests subpackages)
for sub_pkg in (
    'app',
    'google.genai',
    'edge_tts',
    'mutagen',
    'imageio_ffmpeg',
    'soundfile',
    'PIL',
    'requests',
    'scipy.signal',
    'scipy.ndimage',
    'scipy.fft',
    'scipy.interpolate',
    'scipy.linalg',
):
    try:
        hiddenimports.extend(
            collect_submodules(sub_pkg, filter=lambda name: '.tests' not in name and not name.endswith('.test'))
        )
    except Exception:
        pass

# Deduplicate while preserving order
hiddenimports = list(dict.fromkeys(hiddenimports))

# Exclude heavy unrelated ML/data-science packages to keep installer lean & fast
# NOTE: scipy is REQUIRED (used by Smooth Human Voice Replacer & Mastering DSP) — NEVER exclude scipy!
excludes = [
    'tkinter', 'matplotlib', 'torch', 'torchaudio', 'IPython', 'notebook',
    'transformers', 'onnxruntime', 'funasr', 'librosa', 'numba', 'llvmlite',
    'mediapipe', 'modelscope', 'kaldiio', 'sentencepiece', 'cv2', 'opencv_python',
    'sounddevice', 'webrtcvad', 'openai_whisper', 'yt_dlp',
    'pytest', 'setuptools', 'pip', 'wheel',
]

a = Analysis(
    ['main.py'],
    pathex=[str(base_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# Directory Bundle for Inno Setup (Instant startup, zero antivirus UPX false-positives)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SMG Suno Studio Pro',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(base_dir / 'assets' / 'logo.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='SMG Suno Studio Pro',
)
