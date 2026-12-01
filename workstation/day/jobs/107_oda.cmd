@echo off
echo === job 107: ODA unpack, third try (skip the subset zips inside the dataset zip), then the detector runs of job 100
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0100_oda.ps1"
