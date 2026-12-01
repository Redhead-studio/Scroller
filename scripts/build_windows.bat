@echo off
setlocal
cd /d "%~dp0.."
set "PYTHON=py -3.11"
%PYTHON% --version >nul 2>&1
if errorlevel 1 (
  python --version >nul 2>&1
  if errorlevel 1 (
    echo Python 3.11 or newer was not found. Install Python and add it to PATH.
    exit /b 1
  )
  set "PYTHON=python"
)
%PYTHON% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo Python 3.11 or newer is required.
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  %PYTHON% -m venv .venv || exit /b 1
)
.venv\Scripts\python.exe -m pip install --upgrade pip || exit /b 1
.venv\Scripts\pip.exe install -r requirements.txt || exit /b 1
.venv\Scripts\pip.exe install pyinstaller==6.16.0 || exit /b 1
.venv\Scripts\pip.exe install -e . || exit /b 1

set "PLAYWRIGHT_BROWSERS_PATH=%CD%\dist\browser-cache"
.venv\Scripts\playwright.exe install chromium || exit /b 1
dir /b "dist\browser-cache\chromium-*" >nul 2>&1
if errorlevel 1 (
  echo Chromium was not downloaded. Build stopped.
  exit /b 1
)

.venv\Scripts\pyinstaller.exe --noconsole --clean --noconfirm --name OzonScroller ^
  --collect-all playwright ^
  --add-data "dist\browser-cache;browser-cache" ^
  --add-data "icon.png;." ^
  --add-data "README.md;." ^
  --add-data "doc;doc" ^
  --icon "icon.ico" ^
  src/scroller/app.py || exit /b 1

echo PyInstaller package created in dist\OzonScroller
echo Build the Inno Setup installer with:
echo iscc installer\setup.iss
