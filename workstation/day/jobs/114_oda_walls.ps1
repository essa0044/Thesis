# Job 114 (Wed 4 Nov, night): replaces job 113. Trials 483-553 (71) have OptiTrack positions in millimetres; they
# are now converted to metres (oda.fix_mm) instead of dropped. Stop 113 (and 112 under it)
# and only their worker processes, then run 112 again.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
"=== stopping job 113  " + (Get-Date -Format "ddd HH:mm:ss")
$all = Get-CimInstance Win32_Process
$pats = @(('*113_oda' + '_walls.ps1*'), ('*112_oda' + '_walls.ps1*'), ('*eval_' + 'oda.py*'))
$kill = @($all | Where-Object { $cl = $_.CommandLine; $cl -and ($pats | Where-Object { $cl -like $_ }) } | ForEach-Object { $_.ProcessId })
for ($i = 0; $i -lt 3; $i++) {
    $kill += @($all | Where-Object { $kill -contains $_.ParentProcessId -and -not ($kill -contains $_.ProcessId) } | ForEach-Object { $_.ProcessId })
}
foreach ($p in ($kill | Select-Object -Unique)) {
    $x = $all | Where-Object { $_.ProcessId -eq $p }
    try { Invoke-CimMethod -InputObject $x -MethodName Terminate -ErrorAction Stop | Out-Null } catch { }
}
"stopped $(($kill | Select-Object -Unique).Count) processes"
Start-Sleep 5
Remove-Item -Recurse -Force "results\oda3" -ErrorAction SilentlyContinue
& powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\112_oda_walls.ps1"
