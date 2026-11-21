@echo off
rem Real check on the graphics card with made-up pictures only (about 15 minutes).
rem Run it while you're not gaming. Results go to logs\realcheck-<time>\ for Claude to look at.
cd /d "%~dp0"
if exist "%~dp0python\env\Scripts\python.exe" (
  "%~dp0python\env\Scripts\python.exe" -m app.realcheck
) else (
  echo Vyru isn't set up yet. Double-click Setup.bat first.
)
pause
