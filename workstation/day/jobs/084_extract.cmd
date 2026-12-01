@echo off
cd /d "%~dp0..\.."
".venv\Scripts\python.exe" day\jobs\extract_slices.py
