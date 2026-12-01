# Job 124 (Thu 5 Nov): pull the models for job 125 while its first steps run on models already present.
#  - Qwen3-VL 2B / 4B at 8-bit (q8_0): does 4-bit quantisation (the default, and what fits the Jetson) cost accuracy?
#  - new small vision models from the last two weeks: LFM3-VL 2B (Liquid AI, "on-device"), Bonsai-2 2B / 4B
#    (ternary weights, about half the size of 4-bit), Nemotron-3.5-Bolt E4B (NVIDIA, from Gemma 4 E4B; 7 GB, a reference
#    only - too big for the 8 GB Jetson next to everything else)
# If this Ollama (0.40.13) is too old for a new model, the pull fails and job 125 skips that model.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
function Up { try { Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5 | Out-Null; return $true } catch { return $false } }
if (-not (Up)) { "--- Ollama not answering, starting it  " + (Get-Date -Format "ddd HH:mm:ss"); & powershell -NoProfile -ExecutionPolicy Bypass -File "day\jobs\start_ollama_vulkan.ps1" }
try { "Ollama " + (Invoke-WebRequest -Uri http://127.0.0.1:11434/api/version -UseBasicParsing -TimeoutSec 5).Content } catch { "Ollama still down" }
& $py day\jobs\pull_models.py qwen3-vl:4b-instruct-q8_0 qwen3-vl:2b-instruct-q8_0 lfm3-vl:2b bonsai-2:2b bonsai-2:4b nemotron-3.5-bolt:e4b
"=== pulls finished  " + (Get-Date -Format "ddd HH:mm:ss")
