@echo off
setlocal
cd /d "%~dp0"
if not exist "temp" mkdir "temp"
set "TEMP=%cd%\temp"
set "TMP=%TEMP%"
".\python\python.exe" -B -X utf8 ".\app\start.py" %*
if errorlevel 1 pause
