@echo off
rem Daily pipeline for Task Scheduler ("PDP daily pipeline").
rem Shows the run in a window and keeps it open until a key is pressed, so the result can be read.
rem The window closes by itself after 11 hours so it never blocks the next day's run.
rem The pipeline's exit code (0 = ok, 1 = a step failed) is passed back to Task Scheduler.
rem
rem Catch-up: the task also runs 5 min after logon (the 07:30 run is missed when Matan is not
rem logged on, e.g. after a Windows Update restart). If today's run already succeeded, exit at
rem once. This guard is scheduler plumbing, so it lives here, not in pipeline/; it goes away
rem with this file when Airflow (catchup/backfill) replaces Task Scheduler.

cd /d "%~dp0.."
title PDP daily pipeline
chcp 65001 >nul
set PYTHONIOENCODING=utf-8

set "MARKER=data\.last_success"
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set "TODAY=%%d"
set "LAST="
if exist "%MARKER%" set /p LAST=<"%MARKER%"
if "%LAST%"=="%TODAY%" (
    echo Already ran OK today (%TODAY%^); nothing to do.
    exit /b 0
)

".venv\Scripts\python.exe" -m pipeline.daily
set RC=%ERRORLEVEL%
if %RC%==0 >"%MARKER%" echo %TODAY%

echo.
if %RC%==0 (
    echo ===== daily run OK =====
) else (
    echo ===== daily run FAILED - see the errors above =====
)
echo Press any key to close.
timeout /t 39600 >nul
exit /b %RC%
