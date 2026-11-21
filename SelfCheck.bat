@echo off
rem Runs every test and writes a plain log to logs\selfcheck-*.txt
cd /d "%~dp0"
if exist "%~dp0python\env\Scripts\python.exe" (
  "%~dp0python\env\Scripts\python.exe" -m app.selfcheck
) else (
  py -3 -m app.selfcheck
)
pause
