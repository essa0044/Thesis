# Job 128 (Thu 5 Nov, night, CPU): does camera resolution matter on TartanAir? All runs so far used half resolution
# (320 x 320, --scale 2). On EvTTC, going below ~426 x 240 lost pedestrians. Here: AbandonedFactory at full 640 x 640
# (--scale 1), spiking (the sensitive settings that won in job 126), classical, hybrid (theta 16/32); traces saved,
# scored like job 123 so it compares directly with the half-resolution AbandonedFactory results.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$root = "data\tartanair2"
$O = "$R\fullres\AbandonedFactory"
function T { Get-Date -Format "ddd HH:mm:ss" }
$pat = "trajectories x|done in|Error|Traceback"
New-Item -ItemType Directory -Force -Path $O | Out-Null
Set-Content -Path "$O\grid_spiking.json" -Value '[{"sp_theta0": 6, "sp_beta": 0.02}, {"sp_theta0": 12, "sp_beta": 0.02}, {"sp_theta0": 12, "sp_beta": 0.04}, {"sp_theta0": 24, "sp_beta": 0.04}]' -Encoding ascii
Set-Content -Path "$O\grid_hybrid.json" -Value '[{"hy_theta": 16}, {"hy_theta": 32}]' -Encoding ascii
function Run($out, $impl, $grid, $chunk) {
    $c = @("--root", $root, "--env", "AbandonedFactory", "--scale", "1", "--dedup-us", "1000", "--workers", "26", "--save-traces", "--out", $out, "--impl", $impl, "--chunk", $chunk)
    if ($grid) { $c += @("--grid", $grid) } else { $c += @("--tau-grid", "3") }
    & $py $E run $c 2>&1 | Select-String -Pattern $pat
}
function Score($impl, $dir) {
    foreach ($rh in "0.3", "0.5") {
        "=== score full resolution $impl, on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces $dir --out "$R\score_AFfull_r$rh\$impl" --r-hit $rh --hold-ms 0 250 500 --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 12 16 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^(spiking|classical|hybrid) |Error|Traceback"
        }
    }
}
"=== spiking, full resolution  " + (T); Run "$O\spiking" "spiking" "$O\grid_spiking.json" 2; Score "spiking" "$O\spiking\traces"
"=== classical, full resolution  " + (T); Run "$O\classical" "classical" $null 1; Score "classical" "$O\classical\traces"
"=== hybrid, full resolution  " + (T); Run "$O\hybrid" "hybrid" "$O\grid_hybrid.json" 1; Score "hybrid" "$O\hybrid\traces"
"=== job 128 finished  " + (T)
