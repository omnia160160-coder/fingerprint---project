@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title OBSIDIAN FORENSIC - Portable

if not exist "runtime\python\python.exe" goto :broken
if not exist "runtime\node\node.exe" goto :broken
if not exist "runtime\pgsql\bin\pg_ctl.exe" goto :broken

"%~dp0runtime\python\python.exe" "%~dp0launcher.py"
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo The application stopped with an error. See the logs folder.
    echo.
    pause
)
exit /b %RC%

:broken
echo.
echo The portable folder is incomplete.
echo Copy the whole Fingerprint_System_Portable folder again.
echo.
pause
exit /b 1
