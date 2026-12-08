@echo off
rem One-time setup: creates a Python 3.12 virtual environment and installs dependencies.
cd /d "%~dp0"
py -3.12 -m venv .venv || (echo Python 3.12 is required: https://www.python.org/downloads/ & pause & exit /b 1)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
echo.
echo Setup complete. Start LiveLang with run.bat
pause
