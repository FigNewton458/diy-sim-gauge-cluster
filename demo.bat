@echo off
rem Demo player: game footage in the browser, the gauge cluster in step with it.
rem   Double-click. Clips come from the demo\ folder (name.fh6rec + name.mp4) and pc\recordings\.
rem   Guide: docs\demo.md
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Not set up yet. Run setup.bat first.
    pause
    exit /b 1
)
title Gauge cluster demo
echo Gauge cluster demo. The player opens in your browser. Close this window or press Ctrl+C to stop.
echo.
"%~dp0.venv\Scripts\python.exe" "%~dp0pc\gauge_bridge.py" --demo --serial %*
pause
