# Job 122 (Thu 5 Nov): TartanAir AbandonedFactory again, now saving the per-packet alarms (results\tartanair2\traces),
# because job 120 scored a whole 1-2 min trajectory as ONE trial (every detector "caught" it). Scoring is now per
# threat EPISODE, from the saved traces, with two definitions of on-course (passing within 0.3 m / 0.5 m), alarm
# hold 0 / 250 / 500 ms, and cross-validation over trajectories (3 folds).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$root = "data\tartanair2"
New-Item -ItemType Directory -Force "$R\spiking", "$R\spiking_delta", "$R\classical", "$R\hybrid" | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_tartanair.py 2>&1 | Select-Object -Last 1; Pop-Location
$g = @(); foreach ($th in 24, 96, 384, 1536) { foreach ($b in 0.08, 0.16, 0.32) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$R\grid_spiking.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$R\grid_spiking_delta.json" -Value '[{"sn_deltas_px": [3], "sp_theta0": 96, "sp_beta": 0.08}, {"sn_deltas_px": [3], "sp_theta0": 96, "sp_beta": 0.16}, {"sn_deltas_px": [3], "sp_theta0": 384, "sp_beta": 0.08}, {"sn_deltas_px": [3], "sp_theta0": 384, "sp_beta": 0.16}]' -Encoding ascii
Set-Content -Path "$R\grid_hybrid.json" -Value '[{"hy_theta": 2}, {"hy_theta": 4}, {"hy_theta": 8}]' -Encoding ascii
$common = @("--root", $root, "--env", "AbandonedFactory", "--scale", "2", "--dedup-us", "1000", "--workers", "26", "--save-traces")
$pat = "trajectories x|done in|Error|Traceback"
"=== spiking, 12 settings  " + (T)
& $py $E run --out "$R\spiking" --impl spiking --grid "$R\grid_spiking.json" --chunk 4 $common 2>&1 | Select-String -Pattern $pat
"=== spiking, one distance (3 px), 4 settings  " + (T)
& $py $E run --out "$R\spiking_delta" --impl spiking --grid "$R\grid_spiking_delta.json" --chunk 4 $common 2>&1 | Select-String -Pattern $pat
"=== classical  " + (T)
& $py $E run --out "$R\classical" --impl classical --tau-grid 3 --chunk 1 $common 2>&1 | Select-String -Pattern $pat
"=== hybrid  " + (T)
& $py $E run --out "$R\hybrid" --impl hybrid --grid "$R\grid_hybrid.json" --chunk 1 $common 2>&1 | Select-String -Pattern $pat
foreach ($rh in "0.3", "0.5") {
    foreach ($d in "spiking", "spiking_delta", "classical", "hybrid") {
        "=== score $d, on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces "$R\$d\traces" --out "$R\score_r$rh\$d" --r-hit $rh --hold-ms 0 250 500 --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^(spiking|classical|hybrid) |Error|Traceback"
        }
    }
}
"=== job 122 finished  " + (T)
