# NeuroDrone job runner. Runs each job file that appears in day\jobs (in name order), one process per
# job, output to results\logs\jobs\<job>.log. A job is a .cmd file. <job>.started / <job>.done mark progress.
# Close this window (or create day\jobs\STOP) to stop it. It only ever runs files from day\jobs.
$day  = Split-Path -Parent $MyInvocation.MyCommand.Path
$base = Split-Path -Parent $day
$jobs = Join-Path $day "jobs"
$logs = Join-Path $base "results\logs\jobs"
New-Item -ItemType Directory -Force -Path $jobs, $logs | Out-Null
$host.UI.RawUI.WindowTitle = "NeuroDrone job runner - close this window to stop"
Write-Host "NeuroDrone job runner: watching $jobs (close this window to stop)"
Set-Content -Path (Join-Path $logs "_runner_alive.txt") -Value ("started " + (Get-Date -Format o)) -Encoding utf8
$running = @{}
while (-not (Test-Path (Join-Path $jobs "STOP"))) {
    Get-ChildItem -Path $jobs -Filter "*.cmd" | Sort-Object Name | ForEach-Object {
        $n = $_.BaseName
        $started = Join-Path $jobs ($n + ".started")
        if (-not (Test-Path $started)) {
            Set-Content -Path $started -Value (Get-Date -Format o) -Encoding utf8
            $log = Join-Path $logs ($n + ".log")
            Write-Host ((Get-Date -Format "HH:mm:ss") + " start " + $_.Name)
            $p = Start-Process -FilePath "cmd.exe" -ArgumentList "/c `"`"$($_.FullName)`" > `"$log`" 2>&1`"" -WorkingDirectory $base -WindowStyle Minimized -PassThru
            $running[$n] = $p
        }
    }
    foreach ($k in @($running.Keys)) {
        $p = $running[$k]
        if ($p.HasExited) {
            Set-Content -Path (Join-Path $jobs ($k + ".done")) -Value ("exit " + $p.ExitCode + " at " + (Get-Date -Format o)) -Encoding utf8
            Write-Host ((Get-Date -Format "HH:mm:ss") + " done  " + $k + " (exit " + $p.ExitCode + ")")
            $running.Remove($k)
        }
    }
    Set-Content -Path (Join-Path $logs "_runner_alive.txt") -Value ("alive " + (Get-Date -Format o) + " running: " + (($running.Keys) -join ", ")) -Encoding utf8
    Start-Sleep -Seconds 5
}
Write-Host "STOP file found - runner exits."
