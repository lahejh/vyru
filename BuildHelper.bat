@echo off
rem Build helper: while this window is open, Claude can ask for Vyru's own checks
rem (self-check, real check, installed list, approved setup). Nothing else runs.
rem Close this window to stop it.
cd /d "%~dp0"
"%~dp0python\env\Scripts\python.exe" -m app.buildhelper
pause
