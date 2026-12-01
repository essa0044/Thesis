# Job 113 (Wed 4 Nov, night): replaces job 112. Its arena estimate came out thousands of metres wide: some trials
# have broken OptiTrack tracks far from the arena. Those are now listed and left out of the estimate. Stop 112
# (and only its worker processes), then run it again.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
"=== stopping job 112  " + (Get-Date -Format "ddd HH:mm:ss")
$all = Get-CimInstance Win32_Process
$pats = @(('*112_oda' + '_walls.ps1*'), ('*eval_' + 'oda.py*'))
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
