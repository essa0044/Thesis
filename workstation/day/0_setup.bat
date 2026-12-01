@echo off
title NeuroDrone setup
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_workstation.ps1"
