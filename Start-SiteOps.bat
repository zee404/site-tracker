@echo off
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 start.py %*
) else (
    python start.py %*
)
if errorlevel 1 (
    echo Install Python 3.10 or newer from https://www.python.org/downloads/ if Python was not found.
    pause
)
