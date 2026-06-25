@echo off
title Anti-Theft Guardian (visible mode)
cd /d "%~dp0"
echo Starting Anti-Theft Guardian (visible window - for setup/testing)...
echo For real background use, run: "Start Anti-Theft (Background).bat"
echo.
python app.py
pause
