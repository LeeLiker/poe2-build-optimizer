@echo off
setlocal
echo [PoE 2 Command Center] Stopping backend and overlay processes...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and ( $_.CommandLine -like '*backend.api:app*' -or $_.CommandLine -like '*overlay_webview.py*' ) } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; Write-Host ('Stopped PID ' + $_.ProcessId) } catch {} }"
echo Done.
exit /b 0
