# The smoke run got HTTP 500 from Ollama on every request (and job 030 had run against models that were
# not there yet). Stop it, move its outputs aside (nothing deleted), and find out why the server fails.
$ErrorActionPreference = "Continue"
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*bench_grounding.py*' } | ForEach-Object { "stopping bench pid " + $_.ProcessId; Stop-Process -Id $_.ProcessId -Force }
Start-Sleep 2
if (Test-Path "results\vlm\smoke") { Move-Item "results\vlm\smoke" ("results\vlm\_smoke_failed_" + (Get-Date -Format HHmm)); "moved the failed smoke outputs aside" }
& ".venv\Scripts\python.exe" day\jobs\diag_ollama.py qwen3-vl:2b-instruct qwen2.5vl:3b 2>&1
"---- ollama server log (last 80 lines)"
$log = Join-Path $env:LOCALAPPDATA "Ollama\server.log"
if (Test-Path $log) { Get-Content $log -Tail 80 } else { "no server.log at $log"; Get-ChildItem (Join-Path $env:LOCALAPPDATA "Ollama") }
