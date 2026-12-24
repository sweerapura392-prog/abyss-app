@echo off
cd /d "%~dp0\.."
call .venv\Scripts\activate.bat
python main.py --check
echo.
echo Log file: %APPDATA%\Abyss\logs\abyss.log
pause
