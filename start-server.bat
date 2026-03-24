@echo off
echo Starting JP Transcript Generator Server...
echo Press Ctrl+C to stop.
echo.
cd /d "%~dp0server"
python main.py
pause
