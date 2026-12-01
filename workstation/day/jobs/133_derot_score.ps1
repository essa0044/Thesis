# Job 133 (Fri 6 Nov): job 130's scoring printed nothing (each call ~1 s). Re-score the derotated traces with the
# full output visible, first one call unfiltered to see any error, then all.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$D = "$R\derot"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
"=== test call, unfiltered  " + (T)
& $py $E score --root $root --traces "$D\AbandonedFactory\spiking\traces" --out "$R\score_derot_test" --r-hit 0.3 --hold-ms 0 250 500 --folds 3 --min-hit 0.85 2>&1 | ForEach-Object { "$_" } | Select-Object -Last 40
$envs = @("AbandonedFactory", "OldTownSummer", "ConstructionSite")
foreach ($d in @("spiking", "classical", "hybrid")) {
    $dirs = @()
    foreach ($e in $envs) { $dirs += "$D\$e\$d\traces" }
    foreach ($mh in @("0.85", "0.70")) {
        "=== score ALL $d (derotated), r 0.3, min hit $mh  " + (T)
        & $py $E score --root $root --traces $dirs --out "$R\score_derot_ALL_r0.3\$d" --r-hit 0.3 --hold-ms 0 250 500 --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 12 16 --folds 3 --min-hit $mh 2>&1 | ForEach-Object { "$_" } | Select-Object -Last 6
    }
}
"=== job 133 finished  " + (T)
