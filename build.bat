@echo off
setlocal
title SsakSsak Macro - EXE Builder
cd /d "%~dp0"

set "VENV_DIR=%~dp0.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
set "VENV_PYINSTALLER=%VENV_DIR%\Scripts\pyinstaller.exe"

echo ====================================================================
echo      SSAKSSAK HIGH-PRECISION MOUSE MACRO - Standalone EXE Builder
echo ====================================================================
echo.

if not exist "%VENV_PY%" (
    echo [1/4] Creating local virtual environment in .venv ...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create local .venv. Ensure Python 3.12+ is installed.
        goto end
    )
) else (
    echo [1/4] Reusing local virtual environment: .venv
)

echo.
echo [2/4] Installing pinned build dependencies into .venv ...
"%VENV_PY%" -m pip install --upgrade "pip>=24,<26"
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip inside .venv.
    goto end
)
"%VENV_PY%" -m pip install -r requirements-build.txt
if errorlevel 1 (
    echo [ERROR] Failed to install requirements-build.txt inside .venv.
    goto end
)

echo.
echo [3/4] Running unit tests inside .venv ...
set "PYTHONDONTWRITEBYTECODE=1"
set "QT_QPA_PLATFORM=offscreen"
"%VENV_PY%" -m pytest -o cache_dir="%TEMP%\pytest_macro"
if errorlevel 1 (
    echo [ERROR] Unit tests failed. Aborting build.
    goto end
)

echo.
echo [4/4] Compiling the app folder (onedir) ...
echo Resources (Pretendard fonts and brand icons) will be placed in dist\SsakSsakMacro\_internal.
echo.
"%VENV_PYINSTALLER%" --noconfirm SsakSsakMacro.spec
if errorlevel 1 (
    echo.
    echo [ERROR] Compilation failed.
    goto end
)
"%VENV_PY%" tools\check_bundle.py dist\SsakSsakMacro
if errorlevel 1 (
    echo [ERROR] Built folder has parts that must not be shipped.
    goto end
)
"%VENV_PY%" tools\make_keep_list.py dist\SsakSsakMacro
if errorlevel 1 (
    echo [ERROR] Could not write keep-list.txt.
    goto end
)

echo.
echo ====================================================================
echo  The app folder is located at:
echo  %~dp0dist\SsakSsakMacro\SsakSsakMacro.exe
echo  Build the installer with: ISCC.exe installer.iss
echo.
echo  Global Python was NOT modified (.venv only).
echo ====================================================================

:end
endlocal
pause
