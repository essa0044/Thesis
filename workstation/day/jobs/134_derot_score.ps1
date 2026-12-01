# Job 134 (Fri 6 Nov): re-score the derotated traces (job 130). Jobs 130/133 broke because a loop variable ($e / $env)
# overwrote the script path $E (PowerShell variable names ignore case). Loop variables renamed.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$Script = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$D = "$R\derot"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
$names = @("AbandonedFactory", "OldTownSummer", "ConstructionSite")
foreach ($det in @("spiking", "classical", "hybrid")) {
    $dirs = @()
    foreach ($nm in $names) { $dirs += "$D\$nm\$det\traces" }
    foreach ($mh in @("0.85", "0.70")) {
        "=== score ALL $det (derotated), r 0.3, min hit $mh  " + (T)
        & $py $Script score --root $root --traces $dirs --out "$R\score_derot_ALL_r0.3\$det" --r-hit 0.3 --hold-ms 0 250 500 --tau-grid 0.5 1 1.5 2 3 4 5 6 8 10 12 16 --folds 3 --min-hit $mh 2>&1 | ForEach-Object { "$_" } | Where-Object { $_ -notmatch "^\s+scored " }
    }
}
"=== job 134 finished  " + (T)
