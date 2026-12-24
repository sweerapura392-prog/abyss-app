@echo off
REM Builds dist\Abyss\Abyss.exe and then dist_installer\Abyss-Setup-1.0.0.exe
REM Needs: scripts\install.bat already run, and Inno Setup 6 (https://jrsoftware.org/isdl.php)
cd /d "%~dp0\.."
call .venv\Scripts\activate.bat
pip install -r requirements-dev.txt || exit /b 1
python installer\build.py || exit /b 1
set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" (echo Inno Setup 6 not found. Install it, then run this again. & exit /b 1)
"%ISCC%" installer\abyss_setup.iss || exit /b 1
echo.
echo Installer ready: dist_installer\Abyss-Setup-1.0.0.exe
