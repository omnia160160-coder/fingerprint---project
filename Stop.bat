@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title OBSIDIAN FORENSIC - Stop

if not exist "runtime\python\python.exe" goto :broken
"%~dp0runtime\python\python.exe" "%~dp0launcher.py" --stop
echo.
pause
exit /b 0

:broken
echo.
echo The portable folder is incomplete.
echo.
pause
exit /b 1
