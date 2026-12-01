# Job 101 (Wed 4 Nov): pull the newer small VLM families (Qwen3.5, Gemma 4; vision built in) for job 102.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
function Up { try { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5 | Out-Null; return $true } catch { return $false } }
if (-not (Up)) {
    "--- Ollama not answering, starting it  " + (Get-Date -Format "ddd HH:mm:ss")
    & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1"
}
try { "Ollama " + (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5).Content } catch { "Ollama still down" }
& $py day\jobs\pull_models.py qwen3.5:4b qwen3.5:2b qwen3.5:9b qwen3.5:0.8b gemma4:e4b gemma4:e2b gemma4:12b
"=== pulls finished  " + (Get-Date -Format "ddd HH:mm:ss")
