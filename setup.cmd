@echo off
setlocal
cd /d "%~dp0"
if /i not "%~d0"=="D:" (
    echo Please extract Modu to drive D: before running setup.
    exit /b 1
)
if not exist "temp" mkdir "temp"
set "TEMP=%cd%\temp"
set "TMP=%TEMP%"
set "TMPDIR=%TEMP%"
where python.exe >nul 2>&1
if errorlevel 1 (
    py.exe -3 -B -X utf8 tools\prepare.py %*
) else (
    python.exe -B -X utf8 tools\prepare.py %*
)
if errorlevel 1 exit /b %errorlevel%
powershell.exe -NoProfile -File "%cd%\desktop\build.ps1"
exit /b %errorlevel%
