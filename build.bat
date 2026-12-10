@echo off
rem Build BasaltLauncher.exe (single file, no console window) with PyInstaller.
rem Just double-click this file. The exe lands in dist\BasaltLauncher.exe.
setlocal
cd /d "%~dp0"

echo Installing PyInstaller (first run only)...
py -3.12 -m pip install --user pyinstaller
if errorlevel 1 goto :fail

if exist icon.ico (set ICONARG=--icon icon.ico) else (set ICONARG=)
echo Building BasaltLauncher.exe...
py -3.12 -m PyInstaller --onefile --windowed --name BasaltLauncher %ICONARG% --distpath dist --workpath build --specpath build basalt_launcher.py
if errorlevel 1 goto :fail

echo.
echo Done: dist\BasaltLauncher.exe
echo Copy it anywhere (for example next to basalt_config.json) and double-click to run.
pause
exit /b 0

:fail
echo.
echo Build FAILED - see the messages above.
pause
exit /b 1
