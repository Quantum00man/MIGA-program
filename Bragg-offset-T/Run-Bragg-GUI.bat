@echo off
cd /d "%~dp0"
python bragg_gui.py
if errorlevel 1 pause
