# Job 123 (Thu 5 Nov): TartanAir, after job 122.
# (1) AbandonedFactory: job 122 picked the edge of every grid (spiking at its most sensitive setting still caught only
#     31-38 % of threat episodes; hybrid at its least sensitive still had ~87 false alarms/min), so extend the grids:
#     spiking theta0 3/6/12 x beta 0.02/0.04/0.08, hybrid theta 16/32/64. Scored pooled with job 122's grids.
# (2) OldTownSummer and ConstructionSite (unpacked by job 121): all four detectors, wide grids, traces saved.
# (3) Score per environment and all environments pooled (CV over trajectories), r_hit 0.3 and 0.5, min hit 0.85 / 0.70.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
$pat = "trajectories x|done in|Error|Traceback"
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_tartanair.py 2>&1 | Select-Object -Last 1; Pop-Location

$g = @(); foreach ($th in 3, 6, 12) { foreach ($b in 0.02, 0.04, 0.08) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$R\grid_spiking_lo.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$R\grid_hybrid_hi.json" -Value '[{"hy_theta": 16}, {"hy_theta": 32}, {"hy_theta": 64}]' -Encoding ascii
$g = @(); foreach ($th in 6, 12, 24, 96) { foreach ($b in 0.04, 0.08) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$R\grid_spiking_env.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$R\grid_spiking_delta_env.json" -Value '[{"sn_deltas_px": [3], "sp_theta0": 24, "sp_beta": 0.08}, {"sn_deltas_px": [3], "sp_theta0": 48, "sp_beta": 0.08}, {"sn_deltas_px": [3], "sp_theta0": 96, "sp_beta": 0.08}, {"sn_deltas_px": [3], "sp_theta0": 384, "sp_beta": 0.08}]' -Encoding ascii
Set-Content -Path "$R\grid_hybrid_env.json" -Value '[{"hy_theta": 4}, {"hy_theta": 8}, {"hy_theta": 16}, {"hy_theta": 32}, {"hy_theta": 64}]' -Encoding ascii

function Run($env, $out, $impl, $grid, $chunk) {
    $c = @("--root", $root, "--env", $env, "--scale", "2", "--dedup-us", "1000", "--workers", "26", "--save-traces", "--out", $out, "--impl", $impl, "--chunk", $chunk)
    if ($grid) { $c += @("--grid", $grid) } else { $c += @("--tau-grid", "3") }
    & $py $E run $c 2>&1 | Select-String -Pattern $pat
}
function Score($tag, $impl, $dirs) {
    foreach ($rh in "0.3", "0.5") {
        "=== score $tag $impl, on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces $dirs --out "$R\score_$tag`_r$rh\$impl" --r-hit $rh --hold-ms 0 250 500 --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 12 16 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^(spiking|classical|hybrid) |Error|Traceback"
        }
    }
}

"=== (1) AbandonedFactory spiking, 9 more sensitive settings  " + (T)
Run "AbandonedFactory" "$R\spiking_lo" "spiking" "$R\grid_spiking_lo.json" 3
"=== (1) AbandonedFactory hybrid, 3 less sensitive settings  " + (T)
Run "AbandonedFactory" "$R\hybrid_hi" "hybrid" "$R\grid_hybrid_hi.json" 1
Score "AF" "spiking" @("$R\spiking\traces", "$R\spiking_lo\traces")
Score "AF" "hybrid" @("$R\hybrid\traces", "$R\hybrid_hi\traces")

foreach ($env in "OldTownSummer", "ConstructionSite") {
    $o = "$R\$env"
    "=== (2) $env spiking  " + (T)
    Run $env "$o\spiking" "spiking" "$R\grid_spiking_env.json" 4
    "=== (2) $env spiking one distance  " + (T)
    Run $env "$o\spiking_delta" "spiking" "$R\grid_spiking_delta_env.json" 4
    "=== (2) $env classical  " + (T)
    Run $env "$o\classical" "classical" $null 1
    "=== (2) $env hybrid  " + (T)
    Run $env "$o\hybrid" "hybrid" "$R\grid_hybrid_env.json" 1
    foreach ($d in "spiking", "spiking_delta", "classical", "hybrid") { Score $env $d @("$o\$d\traces") }
}

"=== (3) all environments pooled  " + (T)
foreach ($d in "spiking", "spiking_delta", "classical", "hybrid") {
    $dirs = @("$R\OldTownSummer\$d\traces", "$R\ConstructionSite\$d\traces", "$R\$d\traces")
    if ($d -eq "spiking") { $dirs += "$R\spiking_lo\traces" }
    if ($d -eq "hybrid") { $dirs += "$R\hybrid_hi\traces" }
    Score "ALL" $d $dirs
}
"=== job 123 finished  " + (T)
