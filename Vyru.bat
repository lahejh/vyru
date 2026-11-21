@echo off
rem Starts Vyru with its private Python. The page opens in its own window.
cd /d "%~dp0"
"%~dp0python\python.exe" -m app %*
