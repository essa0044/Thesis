@echo off
echo === stopping job 093 (replaced: longer download retry window)
powershell -NoProfile -Command "$a = '*093_cpu' + '_weekend.ps1*'; $b = '*get_' + 'datasets.py*'; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like $a -or $_.CommandLine -like $b } | ForEach-Object { 'stopping ' + $_.ProcessId + ' ' + $_.Name; try { Invoke-CimMethod -InputObject $_ -MethodName Terminate -ErrorAction Stop | Out-Null } catch { } }"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0095_cpu_weekend.ps1"
