@echo off
cd /d "%~dp0"
echo Starting Kanagasri Medical Web Portal on http://127.0.0.1:5000 ...
start "" "http://127.0.0.1:5000"
python web_portal.py
pause
