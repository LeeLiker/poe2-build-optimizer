@echo off
setlocal
title PoE 2 Companion HUD
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo ERROR: .venv\Scripts\python.exe not found in %~dp0
  pause
  exit /b 1
)

echo [PoE 2 Companion HUD] Launching always-on-top HUD (F9 Toggle / Ctrl+Alt+C Eval)...
start "" ".venv\Scripts\pythonw.exe" "companion_hud.py"
if errorlevel 1 (
  ".venv\Scripts\python.exe" "companion_hud.py"
)
exit /b 0
