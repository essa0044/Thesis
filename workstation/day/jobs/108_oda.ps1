# Job 108 (Wed 4 Nov): replaces the detector runs of job 107. A few ODA trials hold events with corrupted
# timestamps (the smoke run hit one: a trial stretched to ~1e11 packets), so oda.py now drops events outside
# the IMU/pose time span. Stop 107's runs (and only their worker processes), then run the job-100 steps again
# (download and unpacking are already done and are skipped).
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
"=== stopping job 107's detector runs  " + (Get-Date -Format "ddd HH:mm:ss")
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
