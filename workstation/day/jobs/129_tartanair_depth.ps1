# Job 129 (Fri 6 Nov, CPU): the thesis baseline on TartanAir - a classical depth-camera obstacle check (RealSense-like:
# 0.3-10 m range, 5 % dropout, noise sigma = c Z^2 with c = 0.01/m (~2 % at 2 m), velocity noise 0.1 m/s; plus an ideal
# version without noise). Alarm when the closest obstacle in a corridor of radius r along the flight direction is
# less than tau seconds away; r in {0.3, 0.5, 0.8} m, tau swept in the scoring. Same flights, labels and scoring as the
# event detectors (jobs 123/126). NB: the labels come from the same true depth, so this detector has an advantage.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_tartanair.py tests\test_oda.py 2>&1 | Select-Object -Last 1; Pop-Location
foreach ($env in "AbandonedFactory", "OldTownSummer", "ConstructionSite") {
    "=== depth detector, $env  " + (T)
    & $py $E depth --root $root --env $env --out "$R\depth\$env" --workers 12 2>&1 | Select-String -Pattern "trajectories|done in|Error|Traceback"
}
function Score($tag, $dirs) {
    foreach ($rh in "0.3", "0.5") {
        "=== score $tag depth, on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces $dirs --out "$R\score_$tag`_r$rh\depth" --r-hit $rh --hold-ms 0 250 500 --tau-grid 0.5 0.75 1 1.5 2 3 4 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^depth |Error|Traceback"
        }
    }
}
Score "AF" @("$R\depth\AbandonedFactory\traces")
Score "OldTownSummer" @("$R\depth\OldTownSummer\traces")
Score "ConstructionSite" @("$R\depth\ConstructionSite\traces")
Score "ALL" @("$R\depth\AbandonedFactory\traces", "$R\depth\OldTownSummer\traces", "$R\depth\ConstructionSite\traces")
"=== job 129 finished  " + (T)
