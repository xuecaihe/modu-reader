@echo off
setlocal
cd /d "%~dp0"
if not exist "temp" mkdir "temp"
set "TEMP=%cd%\temp"
set "TMP=%TEMP%"
set "TMPDIR=%TEMP%"
if /i "%~1"=="--browser" (
    ".\python\python.exe" -B -X utf8 ".\app\start.py"
    if errorlevel 1 pause
    exit /b
)
if not "%~1"=="" (
    ".\python\python.exe" -B -X utf8 ".\app\start.py" %*
    exit /b
)
if exist "desktop-bin\Modu.exe" (
    start "" "%cd%\desktop-bin\Modu.exe"
    exit /b
)
echo Desktop files are missing. Run setup.cmd api or setup.cmd offline first.
pause
exit /b 1
