# Job 126 (Thu 5 Nov, CPU): job 123 showed the spiking detector catching 88 % on AbandonedFactory only with its most
# sensitive settings (theta0 3-12, beta 0.02-0.04), but OldTownSummer and ConstructionSite were run with a grid that
# stopped at theta0 6 / beta 0.04 - and there it caught only 60-66 %. Run the same sensitive grid on those two
# environments, then score per environment and all environments pooled with every spiking setting.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$E = "neurodrone\scripts\eval_tartanair.py"
$R = "results\tartanair2"
$root = "data\tartanair2"
function T { Get-Date -Format "ddd HH:mm:ss" }
$pat = "trajectories x|done in|Error|Traceback"
function Run($env, $out, $impl, $grid, $chunk) {
    $c = @("--root", $root, "--env", $env, "--scale", "2", "--dedup-us", "1000", "--workers", "26", "--save-traces", "--out", $out, "--impl", $impl, "--chunk", $chunk, "--grid", $grid)
    & $py $E run $c 2>&1 | Select-String -Pattern $pat
}
function Score($tag, $impl, $dirs) {
    foreach ($rh in "0.3", "0.5") {
        "=== score $tag $impl, on course = within $rh m  " + (T)
        foreach ($mh in "0.85", "0.70") {
            & $py $E score --root $root --traces $dirs --out "$R\score_$tag`_r$rh\$impl" --r-hit $rh --hold-ms 0 250 500 --folds 3 --min-hit $mh 2>&1 | Select-String -Pattern "^(spiking|classical|hybrid) |Error|Traceback"
        }
    }
}
foreach ($env in "OldTownSummer", "ConstructionSite") {
    "=== $env spiking, 9 more sensitive settings  " + (T)
    Run $env "$R\$env\spiking_lo" "spiking" "$R\grid_spiking_lo.json" 3
    Score "$env`2" "spiking" @("$R\$env\spiking\traces", "$R\$env\spiking_lo\traces")
}
"=== all environments pooled, every spiking setting  " + (T)
Score "ALL2" "spiking" @("$R\spiking\traces", "$R\spiking_lo\traces", "$R\OldTownSummer\spiking\traces", "$R\OldTownSummer\spiking_lo\traces", "$R\ConstructionSite\spiking\traces", "$R\ConstructionSite\spiking_lo\traces")
"=== job 126 finished  " + (T)
