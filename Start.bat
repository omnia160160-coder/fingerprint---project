@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title Veridian - Fingerprint System (Portable)
cd /d "%~dp0"

if not exist "runtime\python\python.exe" goto :missing_runtime
if not exist "app\app.py" goto :missing_app

"runtime\python\python.exe" "launcher.py"
set "EXITCODE=%ERRORLEVEL%"

if not "%EXITCODE%"=="0" (
    echo.
    echo The application exited with code %EXITCODE%.
    echo Review the message above, then press any key to close.
    pause >nul
)
endlocal
exit /b %EXITCODE%

:missing_runtime
echo.
echo ERROR: runtime\python\python.exe was not found.
echo Copy the complete Fingerprint_System_Portable folder, then try again.
echo.
pause
endlocal
exit /b 1

:missing_app
echo.
echo ERROR: app\app.py was not found.
echo Copy the complete Fingerprint_System_Portable folder, then try again.
echo.
pause
endlocal
exit /b 1
