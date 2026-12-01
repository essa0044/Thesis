# Job 111 (Wed 4 Nov): TartanAir V2, one environment to start (AbandonedFactory, easy flights): IMU, front-camera
# depth, optical flow, RGB (+ poses, if they ship with it) and the simulated events, ~43 GB from Hugging Face.
# Downloads resume after errors. Afterwards data\tartanair2\AbandonedFactory\Data_easy\inventory.txt describes
# what is inside each zip (to write the loader). Nothing is evaluated yet.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
"=== TartanAir V2 AbandonedFactory  " + (Get-Date -Format "ddd HH:mm:ss")
& $py -c "import shutil; print('free disk', round(shutil.disk_usage('.').free/1e9), 'GB')"
& $py neurodrone\scripts\get_tartanair.py --out data\tartanair2 --env AbandonedFactory --files imu depth_lcam_front flow_lcam_front image_lcam_front events_lcam_front
"=== inventory  " + (Get-Date -Format "ddd HH:mm:ss")
Get-Content "data\tartanair2\AbandonedFactory\Data_easy\inventory.txt" -ErrorAction SilentlyContinue | Select-Object -First 300
"=== job 111 finished  " + (Get-Date -Format "ddd HH:mm:ss")
