# Job 103 (Wed 4 Nov): detector design questions on all 32 EvTTC recordings. Results under results\sweep\.
# Every variant: spiking detector at the same 10 beta values as results\events32, then the leave-one-
# recording-out choice of beta (rule A: car approaches; rule B: cars + pedestrians), as before.
#  1. smaller designs at 426x240 (+ the 4 MVSEC flights for false alarms):
#       ON/OFF merged (4 neurons per pixel), one baseline only (3 px or 7 px: 4 per pixel), both (2 per pixel)
#  2. lower event rate: 5 ms per-pixel merge with beta chosen by CV (the weekend run fixed beta 0.2)
#  3. resolution sweep: 160x90, 213x120, 320x180, 640x360, 1280x720 (426x240 = results\events32), each with
#     theta0 96 (as at 426x240) and theta0 scaled with the pixel count; classical baseline at each size
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$S = "neurodrone\scripts"
$E = "$S\eval_events.py"
$R = "results\sweep"
$W = "12"
$betas = "0.12", "0.14", "0.16", "0.18", "0.2", "0.22", "0.25", "0.3", "0.35", "0.4"
$taus = "1", "2", "3", "4", "5", "6", "7", "8", "10", "12"
New-Item -ItemType Directory -Force $R | Out-Null
function T { Get-Date -Format "ddd HH:mm:ss" }
function Settings($path, $json) { Set-Content -Path $path -Value $json -Encoding ascii }
function Curve([string]$dir, [string]$extraJson, [string[]]$evalArgs) {
    foreach ($b in $betas) {
        $d = "$dir\b$b"; New-Item -ItemType Directory -Force $d | Out-Null
        if (Test-Path "$d\curve_b$b.json") { continue }   # resumable: a finished beta is not re-run
        Settings "$d\settings.json" ('{"spiking": {"sp_beta": ' + $b + $extraJson + '}}')
        "--- $dir beta $b  " + (T)
        & $py $E run --data data --seqs all --workers $W --out $d --impl spiking --tuned "$d\settings.json" --tag "curve_b$b" $evalArgs 2>&1 | Select-String -Pattern "Error|Traceback"
    }
    & $py "$S\select_beta_cv.py" --runs "$dir\b*\curve_b*.json" --out "$dir\cv_A" 2>&1 | Select-Object -Last 1
    & $py "$S\select_beta_cv.py" --runs "$dir\b*\curve_b*.json" --out "$dir\cv_B" --hit-categories "collision course" "pedestrian dummy" 2>&1 | Select-Object -Last 1
}
function Classical([string]$dir, [string[]]$evalArgs) {
    New-Item -ItemType Directory -Force $dir | Out-Null
    if (-not (Test-Path "$dir\run.json")) {
        "--- $dir classical  " + (T)
        & $py $E run --data data --seqs all --workers $W --out $dir --impl classical --tau-grid $taus $evalArgs 2>&1 | Select-String -Pattern "Error|Traceback"
    }
    & $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "$dir\run.json" --out "$dir\cv_A" 2>&1 | Select-Object -Last 1
    & $py "$S\select_beta_cv.py" --impl classical --param cl_tau_alarm_s --less-sensitive lower --runs "$dir\run.json" --out "$dir\cv_B" --hit-categories "collision course" "pedestrian dummy" 2>&1 | Select-Object -Last 1
}

"=== tests  " + (T)
Push-Location neurodrone; & $py -m pytest -q -p no:cacheprovider tests\test_eval_events.py 2>&1 | Select-Object -Last 2; Pop-Location

"=== 1. smaller designs, 426x240, theta0 96  " + (T)
Curve "$R\design_merged_polarity" ', "sp_theta0": 96.0, "sn_merge_polarity": true' @()
Curve "$R\design_delta3" ', "sp_theta0": 96.0, "sn_deltas_px": [3]' @()
Curve "$R\design_delta7" ', "sp_theta0": 96.0, "sn_deltas_px": [7]' @()
Curve "$R\design_merged_delta3" ', "sp_theta0": 96.0, "sn_merge_polarity": true, "sn_deltas_px": [3]' @()

"=== 2. 5 ms event merge, beta by CV  " + (T)
Curve "$R\dedup5000" ', "sp_theta0": 96.0' @("--dedup-us", "5000", "--skip-mvsec")
Classical "$R\dedup5000_classical" @("--dedup-us", "5000", "--skip-mvsec")

"=== 3. resolution  " + (T)
# theta0 scaled = 96 x pixels / (426 x 240)
foreach ($p in @(@(8, 14), @(6, 24), @(4, 54), @(2, 216), @(1, 864))) {
    $sc = $p[0]; $ths = $p[1]
    $theta = @($ths); if ($sc -ne 2) { $theta = @(96, $ths) }   # 640x360 at theta0 96 is already in results\events32\scale2
    foreach ($th in $theta) {
        Curve "$R\scale$sc\th$th" (', "sp_theta0": ' + $th + '.0') @("--scale", "$sc", "--skip-mvsec")
    }
    if ($sc -ne 2) { Classical "$R\scale$sc\classical" @("--scale", "$sc", "--skip-mvsec") }
}
"=== job 103 finished  " + (T)
