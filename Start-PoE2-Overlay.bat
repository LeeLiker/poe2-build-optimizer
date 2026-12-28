@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "launch_command_center.pyw" --overlay-only
) else (
  start "" pythonw "launch_command_center.pyw" --overlay-only
)
exit /b 0
