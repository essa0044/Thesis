@echo off
cd /d "%~dp0..\..\neurodrone"
echo === full test suite on this workstation
"..\.venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider
