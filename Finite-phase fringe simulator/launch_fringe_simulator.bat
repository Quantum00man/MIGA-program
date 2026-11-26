@echo off
cd /d "%~dp0"
python fringe_simulator_gui.py
if errorlevel 1 pause
