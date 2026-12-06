@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title OBSIDIAN FORENSIC - Reset Demo Data

if not exist "runtime\python\python.exe" goto :broken
echo.
echo This will delete the local portable database and stored images,
echo then rebuild the synthetic demo corpus from scratch.
echo.
"%~dp0runtime\python\python.exe" "%~dp0launcher.py" --reset
echo.
pause
exit /b 0

:broken
echo.
echo The portable folder is incomplete.
echo.
pause
exit /b 1
