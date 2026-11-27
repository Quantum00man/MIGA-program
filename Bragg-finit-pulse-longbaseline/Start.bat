@echo off
cd /d "%~dp0"
python bragg_gradiometer_gui.py
if errorlevel 1 pause
