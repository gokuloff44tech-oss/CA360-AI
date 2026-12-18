@echo off
cd /d "%~dp0"
py -3.12 run_local.py
if errorlevel 1 pause
