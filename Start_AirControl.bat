@echo off
cd /d "%~dp0"
echo Starting AirControl...
echo (First run will open a 5-second Owner Face Enrollment window.)
echo Press Ctrl+Alt+A anytime to turn the camera OFF/ON.
echo.
".venv\Scripts\python.exe" run.py --preview
pause
