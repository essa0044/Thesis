@echo off
echo === job 106: ODA unpack again (the 4TU zip holds a second zip), then the detector runs of job 100
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0100_oda.ps1"
