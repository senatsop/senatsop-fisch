@echo off
cd /d "%~dp0"
python main.py
if errorlevel 1 (
    echo.
    echo Senatsop Fisch exited with an error.
    pause
)
