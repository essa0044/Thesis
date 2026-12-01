@echo off
echo === stopping job 092 (its download retries gave up too soon for Drive's quota)
powershell -NoProfile -Command "$a = '*092_cpu' + '_weekend.ps1*'; $b = '*get_' + 'datasets.py*'; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like $a -or $_.CommandLine -like $b } | ForEach-Object { 'stopping ' + $_.ProcessId + ' ' + $_.Name; Invoke-CimMethod -InputObject $_ -MethodName Terminate | Out-Null }"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0093_cpu_weekend.ps1"
