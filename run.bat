@echo off
rem Launch the gauge bridge.
rem   Double-click (no arguments): drive the Pico and the phone pages from FH6 (--serial --web).
rem   From a terminal, arguments pass through, e.g.:  run.bat --mock --print
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Not set up yet. Run setup.bat first.
    pause
    exit /b 1
)
if "%~1"=="" (
    title Sim gauge cluster
    echo Gauge cluster: Pico + phone pages from FH6. Close this window or press Ctrl+C to stop.
    echo.
    "%~dp0.venv\Scripts\python.exe" "%~dp0pc\gauge_bridge.py" --serial --web
    rem Keep the window open so an error stays readable.
    pause
    exit /b
)
"%~dp0.venv\Scripts\python.exe" "%~dp0pc\gauge_bridge.py" %*
