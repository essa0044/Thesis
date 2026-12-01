# Job 121 (Thu 5 Nov): TartanAir V2, second environment (OldTownSummer, outdoor town, easy flights): depth, IMU and
# events (~30 GB), then unpack the event files. ConstructionSite (~80 GB) afterwards if time allows.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
foreach ($env in "OldTownSummer", "ConstructionSite") {
    "=== $env  " + (Get-Date -Format "ddd HH:mm:ss")
    & $py neurodrone\scripts\get_tartanair.py --out data\tartanair2 --env $env --files imu depth_lcam_front events_lcam_front --deadline-h 20 2>&1 | Select-String -Pattern "GB\)|not complete|inventory|Error" | Select-Object -First 10
    & $py neurodrone\scripts\eval_tartanair.py unpack --root data\tartanair2 --env $env 2>&1 | Select-Object -Last 3
}
"=== job 121 finished  " + (Get-Date -Format "ddd HH:mm:ss")
