# Job 130 (Fri 6 Nov, CPU, SNN side study): ego-rotation compensation. Every event is re-projected with the exact
# camera orientation (from the 1 kHz poses) as if the camera had not rotated since the start of its 100 ms window;
# translation (what makes obstacles expand) stays. Same detectors, flights and scoring as jobs 123/126, half
# resolution. Starts after job 129 (waits for its .done marker).
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$D = "$R\derot"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
$pat = "trajectories x|done in|Error|Traceback"
"=== waiting for job 129  " + (T)
while (-not (Test-Path "day\jobs\129_tartanair_depth.done")) { Start-Sleep -Seconds 60 }
New-Item -ItemType Directory -Force -Path $D | Out-Null
$g = @(); foreach ($th in 6, 12, 24) { foreach ($b in 0.02, 0.04) { $g += '{"sp_theta0": ' + $th + ', "sp_beta": ' + $b + '}' } }
Set-Content -Path "$D\grid_spiking.json" -Value ('[' + ($g -join ', ') + ']') -Encoding ascii
Set-Content -Path "$D\grid_hybrid.json" -Value '[{"hy_theta": 16}, {"hy_theta": 32}]' -Encoding ascii
function Run($env, $out, $impl, $grid, $chunk) {
    $c = @("--root", $root, "--env", $env, "--scale", "2", "--dedup-us", "1000", "--workers", "20", "--save-traces", "--out", $out, "--impl", $impl, "--chunk", $chunk, "--derotate-ms", "100")
    if ($grid) { $c += @("--grid", $grid) } else { $c += @("--tau-grid", "3") }
    & $py $E run $c 2>&1 | Select-String -Pattern $pat
}
function Score($tag, $impl, $dirs) {
    foreach ($rh in "0.3", "0.5") {
        "=== score $tag $impl (derotated), on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces $dirs --out "$R\score_derot_$tag`_r$rh\$impl" --r-hit $rh --hold-ms 0 250 500 --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 12 16 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^(spiking|classical|hybrid) |Error|Traceback"
        }
    }
}
$envs = "AbandonedFactory", "OldTownSummer", "ConstructionSite"
foreach ($env in $envs) {
    "=== $env, derotated: spiking  " + (T); Run $env "$D\$env\spiking" "spiking" "$D\grid_spiking.json" 3
    "=== $env, derotated: classical  " + (T); Run $env "$D\$env\classical" "classical" $null 1
    "=== $env, derotated: hybrid  " + (T); Run $env "$D\$env\hybrid" "hybrid" "$D\grid_hybrid.json" 1
}
foreach ($d in "spiking", "classical", "hybrid") {
    foreach ($env in $envs) { Score $env $d @("$D\$env\$d\traces") }
    Score "ALL" $d @($envs | ForEach-Object { "$D\$_\$d\traces" })
}
"=== job 130 finished  " + (T)
