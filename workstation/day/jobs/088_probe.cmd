@echo off
cd /d "%~dp0..\.."
.venv\Scripts\python.exe day\jobs\probe_weekend.py
powershell -NoProfile -Command "Get-CimInstance Win32_OperatingSystem | Select-Object @{n='RAM_GB';e={[math]::Round($_.TotalVisibleMemorySize/1MB)}}, @{n='FreeRAM_GB';e={[math]::Round($_.FreePhysicalMemory/1MB)}} | Format-List; Get-PSDrive -PSProvider FileSystem | Select-Object Name, @{n='UsedGB';e={[math]::Round($_.Used/1GB)}}, @{n='FreeGB';e={[math]::Round($_.Free/1GB)}} | Format-Table; powercfg /getactivescheme"
echo === done
