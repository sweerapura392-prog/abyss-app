@echo off
REM Builds dist\Abyss\Abyss.exe with PyInstaller
cd /d "%~dp0\.."
call .venv\Scripts\activate.bat
pip install -r requirements-dev.txt
python installer\build.py
