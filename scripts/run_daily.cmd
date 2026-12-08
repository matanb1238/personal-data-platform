@echo off
rem Daily pipeline for Task Scheduler ("PDP daily pipeline").
rem Shows the run in a window and keeps it open until a key is pressed, so the result can be read.
rem The window closes by itself after 11 hours so it never blocks the next day's run.
rem The pipeline's exit code (0 = ok, 1 = a step failed) is passed back to Task Scheduler.

cd /d "%~dp0.."
title PDP daily pipeline
chcp 65001 >nul
set PYTHONIOENCODING=utf-8

".venv\Scripts\python.exe" -m pipeline.daily
set RC=%ERRORLEVEL%

echo.
if %RC%==0 (
    echo ===== daily run OK =====
) else (
    echo ===== daily run FAILED - see the errors above =====
)
echo Press any key to close.
timeout /t 39600 >nul
exit /b %RC%
