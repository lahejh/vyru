@echo off
title Manhwa Studio
cd /d "%~dp0"
if exist "%~dp0python\python.exe" (
  "%~dp0python\python.exe" "%~dp0app\server.py" --open
  goto end
)
where py >/dev/null 2>/dev/null && (
  py -3 "%~dp0app\server.py" --open
  goto end
)
echo Python was not found. See README.txt, step 2.
:end
pause
