# Job 132 (Fri 6 Nov, CPU): job 129 pools the ideal and the RealSense-like depth sensor in one grid, and the CV then
# picks the ideal one (it matches the labels exactly). Score the realistic sensor alone (noise c = 0.01/m, dropout,
# 0.3-10 m, velocity noise): copy its traces to their own folders and score per environment and pooled.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
"=== waiting for job 129  " + (T)
while (-not (Test-Path "day\jobs\129_tartanair_depth.done")) { Start-Sleep -Seconds 60 }
$envs = "AbandonedFactory", "OldTownSummer", "ConstructionSite"
foreach ($env in $envs) {
    $dst = "$R\depth_real\$env\traces"
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item "$R\depth\$env\traces\*_n0.01.npz" $dst
    "$env : " + (Get-ChildItem $dst).Count + " realistic traces"
}
function Score($tag, $dirs) {
    foreach ($rh in "0.3", "0.5") {
        "=== score $tag depth (RealSense-like), on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces $dirs --out "$R\score_real_$tag`_r$rh\depth" --r-hit $rh --hold-ms 0 250 500 --tau-grid 0.5 0.75 1 1.5 2 3 4 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^depth |Error|Traceback"
        }
    }
}
foreach ($env in $envs) { Score $env @("$R\depth_real\$env\traces") }
Score "ALL" @($envs | ForEach-Object { "$R\depth_real\$_\traces" })
"=== job 132 finished  " + (T)
