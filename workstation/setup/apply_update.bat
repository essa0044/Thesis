@echo off
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Force -Path 'nd_update.zip' -DestinationPath '.'; 'unpacked ' + (Get-Date) | Out-File -Encoding utf8 'update_applied.txt'"
start "" explorer.exe "%~dp0..\day"
