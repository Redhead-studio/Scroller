@echo off
setlocal
call "%~dp0scripts\build_windows.bat"
exit /b %errorlevel%
