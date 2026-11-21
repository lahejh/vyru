@echo off
rem Runs every test and writes a plain log to logs\selfcheck-*.txt
cd /d "%~dp0"
"%~dp0python\python.exe" -m app.selfcheck
pause
