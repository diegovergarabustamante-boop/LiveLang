@echo off
rem Builds the installer: dist\LiveLang\ (PyInstaller) -> dist\LiveLang-Setup.exe (Inno Setup).
rem Needs setup.bat to have run, plus Inno Setup 6 (winget install JRSoftware.InnoSetup).
cd /d "%~dp0"
.venv\Scripts\python -m pip install -r requirements-dev.txt || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --clean --workpath build --distpath dist packaging\livelang.spec || exit /b 1
set ISCC=iscc
where iscc >nul 2>nul || set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
"%ISCC%" packaging\installer.iss || (echo Inno Setup not found - the app folder in dist\LiveLang still works on its own. & exit /b 1)
echo.
echo Done: dist\LiveLang-Setup.exe
