# Job 117 (Wed 4 Nov, night): replaces job 115. The raw gyro of the ODA flights is mostly propeller vibration
# (std ~0.5 rad/s), so "turning" is now the 50 ms-smoothed turn rate (> 0.3 rad/s) and the gyro gates are
# 0.3 / 0.6 rad/s of that. Stop 115 (and only its worker processes), then run it again.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
"=== stopping job 115  " + (Get-Date -Format "ddd HH:mm:ss")
$all = Get-CimInstance Win32_Process
$pats = @(('*115_oda' + '_hold.ps1*'), ('*eval_' + 'oda.py*'))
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
Remove-Item -Recurse -Force "results\oda4" -ErrorAction SilentlyContinue
& powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\115_oda_hold.ps1"
