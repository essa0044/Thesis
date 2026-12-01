# The plain qwen3-vl tags (2b/4b/8b) are the THINKING variants (same digests as *-thinking on ollama.com).
# The drone needs a direct answer, so the benchmark uses the *-instruct variants. Pull them once the server is up.
$ErrorActionPreference = "Continue"
$ollama = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
function Up { try { Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/version" -UseBasicParsing -TimeoutSec 3 | Out-Null; $true } catch { $false } }
for ($i = 0; $i -lt 360 -and -not ((Test-Path $ollama) -and (Up)); $i++) { Start-Sleep 10 }
if (-not (Up)) { "Ollama server never came up"; exit 1 }
"server up, pulling the instruct variants"
foreach ($m in @("qwen3-vl:2b-instruct", "qwen3-vl:4b-instruct", "qwen3-vl:8b-instruct")) {
    $t0 = Get-Date
    & $ollama pull $m *> $null
    "pulled $m (exit $LASTEXITCODE) in " + [int]((Get-Date) - $t0).TotalSeconds + " s"
}
& $ollama list
