@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Force -Path '%~dp0nd_update.zip' -DestinationPath '%~dp0'; 'unpacked ' + (Get-Date) | Out-File -Encoding utf8 '%~dp0update_applied.txt'"
