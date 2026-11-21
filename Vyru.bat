@echo off
rem Starts Vyru. The page opens in its own window at 127.0.0.1:8790 (this PC only).
cd /d "%~dp0"
if exist "%~dp0python\env\Scripts\python.exe" (
  "%~dp0python\env\Scripts\python.exe" -m app %*
) else (
  echo Vyru isn't set up yet. Double-click Setup.bat first.
  pause
)
