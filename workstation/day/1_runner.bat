@echo off
title NeuroDrone job runner
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0runner.ps1"
