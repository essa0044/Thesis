@echo off
title NeuroDrone workstation check
cd /d "%~dp0"
echo Checking whether this PC can run the PX4 simulator. This changes nothing.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0check_workstation.ps1"
echo.
pause
