# Job 109 (Wed 4 Nov): replaces the detector runs of job 108 (same reason, better fix). In some ODA trials the camera clock was not yet
# synchronised at the start (trial 9: 56 % of events on the sensor clock), so oda.py now keeps only events and IMU
# samples inside the OptiTrack time span. Stop 108's runs (and only their worker processes), then run the job-100 steps again
# (download and unpacking are already done and are skipped).
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
"=== stopping job 108's detector runs  " + (Get-Date -Format "ddd HH:mm:ss")
$all = Get-CimInstance Win32_Process
$pats = @(('*100_' + 'oda.ps1*'), ('*eval_' + 'oda.py*'))
$kill = @($all | Where-Object { $cl = $_.CommandLine; $cl -and ($pats | Where-Object { $cl -like $_ }) } | ForEach-Object { $_.ProcessId })
for ($i = 0; $i -lt 3; $i++) {   # their children: the venv launcher's python and the worker pool
    $kill += @($all | Where-Object { $kill -contains $_.ParentProcessId -and -not ($kill -contains $_.ProcessId) } | ForEach-Object { $_.ProcessId })
}
foreach ($p in ($kill | Select-Object -Unique)) {
    $x = $all | Where-Object { $_.ProcessId -eq $p }
    'stopping ' + $p + ' ' + $x.Name
    try { Invoke-CimMethod -InputObject $x -MethodName Terminate -ErrorAction Stop | Out-Null } catch { }
}
Start-Sleep 5
Remove-Item -Recurse -Force "results\oda\smoke", "results\oda\spiking" -ErrorAction SilentlyContinue
& powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\100_oda.ps1"
