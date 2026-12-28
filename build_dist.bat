@echo off
setlocal enabledelayedexpansion
pushd "%~dp0"

set "APP_VERSION=3.2.0"
set "ROOT_DIR=%CD%\"
set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe" (
    set "PY_EXE=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
) else (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        set "PY_EXE=%%P"
        goto :py_found
    )
)
:py_found

echo =====================================================================
echo    SMG Suno Studio Pro v%APP_VERSION% - Production Release Builder
echo    Builds Portable Standalone EXE + Inno Setup Windows Installer
echo    Python: %PY_EXE%
echo =====================================================================
echo.

:: 0. Preflight Tool Check
"%PY_EXE%" -m PyInstaller --version >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [!] PyInstaller not found in %PY_EXE%. Install with: "%PY_EXE%" -m pip install pyinstaller
    popd
    exit /b 1
)

:: 1. Clean previous builds
echo [*] Cleaning previous build artifacts...
if exist "dist\SMG Suno Studio Pro" rmdir /s /q "dist\SMG Suno Studio Pro"
if exist "build" rmdir /s /q "build"
if not exist "dist_installer" mkdir "dist_installer"

:: 2. Run PyInstaller
echo [*] Compiling Application with PyInstaller...
"%PY_EXE%" -m PyInstaller --noconfirm --clean SMG_Suno_Studio_Pro.spec
if %ERRORLEVEL% NEQ 0 (
    echo [!] PyInstaller build failed with error code %ERRORLEVEL%.
    popd
    exit /b %ERRORLEVEL%
)

:: 3. Mirror assets, version.json & ALL VC++ 2015-2022 runtime DLLs to EXE root for clean Windows 10/11 PCs
if not exist "dist\SMG Suno Studio Pro\assets" (
    echo [*] Mirroring assets directory to dist bundle root...
    xcopy /E /I /Y "assets" "dist\SMG Suno Studio Pro\assets" >nul
)
copy /Y "version.json" "dist\SMG Suno Studio Pro\version.json" >nul
for %%D in (
    vcruntime140.dll vcruntime140_1.dll vcruntime140_threads.dll
    msvcp140.dll msvcp140_1.dll msvcp140_2.dll
    msvcp140_atomic_wait.dll msvcp140_codecvt_ids.dll
    concrt140.dll vcomp140.dll vccorlib140.dll
    opengl32sw.dll d3dcompiler_47.dll
) do (
    if not exist "dist\SMG Suno Studio Pro\%%D" (
        if exist "dist\SMG Suno Studio Pro\_internal\%%D" (
            copy /Y "dist\SMG Suno Studio Pro\_internal\%%D" "dist\SMG Suno Studio Pro\%%D" >nul
        ) else if exist "dist\SMG Suno Studio Pro\_internal\PyQt6\Qt6\bin\%%D" (
            copy /Y "dist\SMG Suno Studio Pro\_internal\PyQt6\Qt6\bin\%%D" "dist\SMG Suno Studio Pro\%%D" >nul
        )
    )
)

:: 4. Portable Bundle Integrity Gate (Verifies ZERO missing runtimes for clean Windows 10/11 PCs)
echo [*] Verifying portable runtime files inside dist\SMG Suno Studio Pro...
"%PY_EXE%" -c "import pathlib, sys; root=pathlib.Path(r'dist\SMG Suno Studio Pro'); req={'EXE': list(root.glob('SMG Suno Studio Pro.exe')), 'VC++': [p for n in ('vcruntime140.dll','vcruntime140_1.dll','vcruntime140_threads.dll','msvcp140.dll','msvcp140_atomic_wait.dll') if (root/n).exists() for p in [root/n]], 'WebEngine': [p for p in root.rglob('QtWebEngineProcess.exe') if list(root.rglob('icudtl.dat'))], 'QtPlatforms': list(root.rglob('qwindows.dll')), 'QtGL': list(root.rglob('opengl32sw.dll')), 'QtTLS': list(root.rglob('qschannelbackend.dll')) or list(root.rglob('qopensslbackend.dll')), 'QtImg': list(root.rglob('qico.dll')), 'QtMedia': list(root.rglob('ffmpegmediaplugin.dll')) or list(root.rglob('windowsmediaplugin.dll')), 'SciPy': list(root.rglob('scipy')), 'NumPy': list(root.rglob('numpy')), 'SoundFile': list(root.rglob('_soundfile_data')), 'FFmpeg': list(root.rglob('ffmpeg-win*.exe')), 'Certifi': list(root.rglob('cacert.pem')), 'KhmerFonts': list((root/'assets'/'fonts').glob('*.ttf')) if (root/'assets'/'fonts').exists() else [], 'Assets': [root/'assets'/'logo.ico'] if (root/'assets'/'logo.ico').exists() else []}; missing=[k for k,v in req.items() if not v] + (['VC++ count<5'] if len(req['VC++'])<5 else []) + (['KhmerFonts<5'] if len(req['KhmerFonts'])<5 else []); print('Bundle check:', {k: len(v) for k,v in req.items()}); sys.exit(1 if missing else 0)"
if %ERRORLEVEL% NEQ 0 (
    echo [!] Portable bundle integrity check FAILED! Missing required runtime files.
    popd
    exit /b 1
)
echo [OK] All portable runtimes verified (VC++, QtWebEngine, QtPlatforms, QtGL, QtTLS, QtImg, QtMedia, SciPy, NumPy, SoundFile, FFmpeg, Certifi, KhmerFonts, Assets)!

:: 5. Clean-PC Isolated Smoke Test (clean TEMP working dir + clean minimal Windows PATH + cleared PYTHONPATH/PYTHONHOME/QT_PLUGIN_PATH)
echo [*] Running clean-PC isolated frozen EXE smoke test...
set "SAVED_PATH=%PATH%"
set "SAVED_PYTHONPATH=%PYTHONPATH%"
set "SAVED_PYTHONHOME=%PYTHONHOME%"
set "SAVED_QT_PLUGIN_PATH=%QT_PLUGIN_PATH%"
set "PYTHONPATH="
set "PYTHONHOME="
set "QT_PLUGIN_PATH="
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\Wbem"
set "QT_QPA_PLATFORM=offscreen"
pushd "%TEMP%"
"%ROOT_DIR%dist\SMG Suno Studio Pro\SMG Suno Studio Pro.exe" --smoke-test
set "SMOKE_RC=%ERRORLEVEL%"
popd
set "PATH=%SAVED_PATH%"
set "PYTHONPATH=%SAVED_PYTHONPATH%"
set "PYTHONHOME=%SAVED_PYTHONHOME%"
set "QT_PLUGIN_PATH=%SAVED_QT_PLUGIN_PATH%"
if %SMOKE_RC% NEQ 0 (
    echo [!] Frozen EXE clean-PC smoke test failed with error code %SMOKE_RC%!
    popd
    exit /b %SMOKE_RC%
)
echo [OK] Frozen EXE booted cleanly across all 8 Studio Modes with isolated system PATH!
echo.

:: 6. Detect Inno Setup Compiler
set "ISCC_PATH="
if exist "C:\Program Files\Inno Setup 7\ISCC.exe" set "ISCC_PATH=C:\Program Files\Inno Setup 7\ISCC.exe"
if exist "C:\Program Files (x86)\Inno Setup 7\ISCC.exe" set "ISCC_PATH=C:\Program Files (x86)\Inno Setup 7\ISCC.exe"
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set "ISCC_PATH=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe" set "ISCC_PATH=C:\Program Files\Inno Setup 6\ISCC.exe"

if "%ISCC_PATH%"=="" (
    where ISCC.exe >nul 2>&1
    if %ERRORLEVEL% EQU 0 set "ISCC_PATH=ISCC.exe"
)

if "%ISCC_PATH%"=="" (
    echo [!] Inno Setup compiler ISCC.exe not found in standard paths.
    echo     Please compile 'installer.iss' manually via Inno Setup Compiler GUI.
    popd
    exit /b 0
)

:: 7. Compile Installer
echo [*] Compiling Inno Setup Windows Installer using:
echo     "%ISCC_PATH%"
"%ISCC_PATH%" installer.iss
if %ERRORLEVEL% NEQ 0 (
    echo [!] Inno Setup compilation failed with error code %ERRORLEVEL%.
    popd
    exit /b %ERRORLEVEL%
)

echo.
echo =====================================================================
echo    BUILD COMPLETE! (v%APP_VERSION%)
echo    Portable EXE : dist\SMG Suno Studio Pro\SMG Suno Studio Pro.exe
echo    Setup File   : dist_installer\SMG_Suno_Studio_Pro_v%APP_VERSION%_Setup.exe
echo =====================================================================
echo.
popd
exit /b 0
