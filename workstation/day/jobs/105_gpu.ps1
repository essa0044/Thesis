# Job 105 (Wed 4 Nov): replaces the running jobs 102 + 104. The Ollama that was answering was the instance
# the Ollama app starts at login, on the CUDA backend, which crashes on this PC's driver (546.12); every
# request failed. Restart Ollama on Vulkan, then run 102 (new models) and 104 (follow-ups) one after the other.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
"=== stopping jobs 102 / 104  " + (Get-Date -Format "ddd HH:mm:ss")
$pats = @(('*102_gpu' + '_new.ps1*'), ('*104_gpu' + '_followup.ps1*'), ('*bench_' + 'grounding.py*'), ('*bench_' + 'zoom.py*'))
Get-CimInstance Win32_Process | Where-Object { $cl = $_.CommandLine; $cl -and ($pats | Where-Object { $cl -like $_ }) } | ForEach-Object {
    'stopping ' + $_.ProcessId + ' ' + $_.Name
    try { Invoke-CimMethod -InputObject $_ -MethodName Terminate -ErrorAction Stop | Out-Null } catch { }
}
Start-Sleep 5
"=== Ollama on Vulkan  " + (Get-Date -Format "ddd HH:mm:ss")
& powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1"
Remove-Item -Recurse -Force "results\vlm\_smoke102" -ErrorAction SilentlyContinue
"=== job 102 (new models)  " + (Get-Date -Format "ddd HH:mm:ss")
& powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\102_gpu_new.ps1"
"=== job 104 (follow-ups)  " + (Get-Date -Format "ddd HH:mm:ss")
& powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\104_gpu_followup.ps1"
"=== job 105 finished  " + (Get-Date -Format "ddd HH:mm:ss")
