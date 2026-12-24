@echo off
REM Project Abyss - one-time setup (creates .venv and installs dependencies)
cd /d "%~dp0\.."
where py >nul 2>nul || (echo Python launcher not found. Install Python 3.12+ from python.org & exit /b 1)
py -3.12 -m venv .venv || py -3 -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt || exit /b 1
echo.
echo Optional voice + notification support:  pip install -r requirements-optional.txt
echo Checking environment...
python main.py --check
echo.
echo Done. Start the creature with scripts\run_abyss.bat
