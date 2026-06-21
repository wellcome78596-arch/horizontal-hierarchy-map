@echo off
cd /d "%~dp0"
start "" wscript.exe "%~dp0run_windows_silent.vbs"
exit /b
