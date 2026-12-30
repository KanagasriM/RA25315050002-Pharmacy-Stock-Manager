@echo off
cd /d "%~dp0"
echo Starting Kanagasri Medical Console Terminal...
echo Any stock added, sold, or cleared here updates http://127.0.0.1:5000 in real time.
echo.
python kanagasri_pharmacy.py
pause
