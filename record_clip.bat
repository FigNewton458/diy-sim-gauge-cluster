@echo off
rem Record a demo clip on the gaming PC: FH6 telemetry + an OBS screen recording, in step.
rem   OBS must be open with its WebSocket server on (docs\demo.md, "One-time OBS setup").
rem   The clip lands in demo\<name>.fh6rec / .mp4 / .json, ready for demo.bat.
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Not set up yet. Run setup.bat first.
    pause
    exit /b 1
)
title Record a demo clip
set "NAME="
set /p "NAME=Clip name (letters, numbers, spaces, - and _; e.g. f355 legend island): "
if "%NAME%"=="" (
    echo No name given.
    pause
    exit /b 1
)
echo.
echo When it says OBS is recording: drive, then press Ctrl+C in this window to stop.
echo The gauge cluster and phone pages run too, as with run.bat.
echo.
"%~dp0.venv\Scripts\python.exe" "%~dp0pc\gauge_bridge.py" --record "%~dp0demo\%NAME%.fh6rec" --obs --serial --web
pause
