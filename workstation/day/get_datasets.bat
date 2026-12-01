@echo off
title NeuroDrone dataset downloads
cd /d "%~dp0.."
if not exist results\logs mkdir results\logs
".venv\Scripts\python.exe" neurodrone\scripts\get_datasets.py --root data %* >> results\logs\downloads.log 2>&1
