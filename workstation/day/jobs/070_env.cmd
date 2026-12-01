@echo off
cd /d "%~dp0..\.."
set OUT=results\environment.txt
echo === captured %DATE% %TIME% > %OUT%
echo === python >> %OUT%
".venv\Scripts\python.exe" -c "import sys, platform; print(sys.version); print(platform.platform())" >> %OUT% 2>&1
echo === pip freeze >> %OUT%
".venv\Scripts\python.exe" -m pip freeze >> %OUT% 2>&1
echo === ollama >> %OUT%
"%LOCALAPPDATA%\Programs\Ollama\ollama.exe" --version >> %OUT% 2>&1
"%LOCALAPPDATA%\Programs\Ollama\ollama.exe" list >> %OUT% 2>&1
echo === gpu >> %OUT%
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv >> %OUT% 2>&1
echo === cpu / os >> %OUT%
powershell -NoProfile -Command "Get-CimInstance Win32_Processor | Select-Object -ExpandProperty Name; (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB; (Get-CimInstance Win32_OperatingSystem).Caption + ' ' + (Get-CimInstance Win32_OperatingSystem).Version" >> %OUT% 2>&1
echo === tests >> %OUT%
type results\logs\jobs\045_rescore_report.log | findstr /C:"passed" /C:"failed" >> %OUT%
