@echo off
rem Vyru setup: checks what this PC already has, shows what's missing with sizes,
rem and installs only after you type Y. ComfyUI's own Python is never changed.
cd /d "%~dp0"
set "PY="
for %%V in (3.13 3.12) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo No Python 3.12 or newer was found on this PC.
  echo Tell Claude: Vyru's private Python ^(item 1 on the approval list^) is needed.
  pause
  exit /b 2
)
%PY% -m app.setup_pc %*
pause
