@echo off
setlocal
cd /d "%~dp0.."
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\pip.exe install pyinstaller==6.16.0
.venv\Scripts\playwright.exe install chromium
.venv\Scripts\pip.exe install -e .
.venv\Scripts\pyinstaller.exe --noconsole --clean --name OzonScroller ^
  --add-data "README.md;." ^
  --add-data "doc;doc" ^
  --icon NONE ^
  src/scroller/app.py
echo Installer build requires signing and Inno Setup via installer\setup.iss
