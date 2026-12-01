# Sensitivity analysis (NOT tuning): the setting chosen on the two training sequences (beta 0.4) stays
# silent on all 10 held-out approaches; the default (beta 0.12) alarms on all of them but also early.
# Run the spiking detector on every sequence for a range of beta to show the whole trade-off curve.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
$out = "results\events_beta_curve"
New-Item -ItemType Directory -Force $out | Out-Null
foreach ($b in @("0.16", "0.2", "0.25", "0.3", "0.35")) {
    $f = Join-Path $out "settings_b$b.json"
    Set-Content -Path $f -Value ('{"spiking": {"sp_theta0": 96.0, "sp_beta": ' + $b + '}}') -Encoding ascii
    "=== beta $b  " + (Get-Date -Format HH:mm:ss)
    & $py neurodrone\scripts\eval_events.py run --data data --out $out --impl spiking --tuned $f --tag "curve_b$b" 2>&1
}
"=== done  " + (Get-Date -Format HH:mm:ss)
