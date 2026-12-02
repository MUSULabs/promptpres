@echo off
setlocal
cd /d "%~dp0..\.."
where python >nul 2>&1
if errorlevel 1 (
  echo Python was not found on PATH.
  pause
  exit /b 1
)
python -X utf8 -m research.field_handoff --pick
if errorlevel 1 pause
