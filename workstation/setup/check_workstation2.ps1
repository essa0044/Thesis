# NeuroDrone - workstation check 2 (changes nothing, needs no admin rights)
$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$out  = Join-Path $here "check_results2.txt"
"NeuroDrone workstation check 2, " + (Get-Date -Format o) | Out-File -FilePath $out -Encoding utf8
function Section([string]$n) { ("`r`n=== " + $n) | Out-File -FilePath $out -Append -Encoding utf8 }
function Put($o) { try { ($o | Out-String).TrimEnd() | Out-File -FilePath $out -Append -Encoding utf8 } catch { ("ERR " + $_) | Out-File -FilePath $out -Append -Encoding utf8 } }
function Run([string]$cmdline) { try { $r = cmd.exe /c "$cmdline 2>&1"; Put ("> " + $cmdline); Put $r } catch { Put ("ERR running " + $cmdline + ": " + $_) } }

Section "CPU, RAM, disk"
try {
  $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
  $cs  = Get-CimInstance Win32_ComputerSystem
  Put ("CPU: " + $cpu.Name + " | cores " + $cpu.NumberOfCores + " | threads " + $cpu.NumberOfLogicalProcessors)
  Put ("RAM: " + [math]::Round($cs.TotalPhysicalMemory / 1GB, 1) + " GB")
  Get-CimInstance Win32_LogicalDisk | ForEach-Object { Put ("drive {0} type {1} free {2} GB of {3} GB" -f $_.DeviceID, $_.DriveType, [math]::Round($_.FreeSpace / 1GB, 1), [math]::Round($_.Size / 1GB, 1)) }
} catch { Put ("ERR " + $_) }

Section "Graphics"
try { Get-CimInstance Win32_VideoController | ForEach-Object { Put ($_.Name + " | driver " + $_.DriverVersion + " | AdapterRAM " + $_.AdapterRAM) } } catch { Put ("ERR " + $_) }
Run "nvidia-smi"
Run "where nvidia-smi"

Section "Python"
Run "where python"
Run "where py"
Run "py -0p"
Run "python --version"
Run "dir /b C:\PyEnv"
Run "dir /b C:\PyEnv\Scripts"
Run "C:\PyEnv\python.exe --version"
Run "C:\PyEnv\Scripts\python.exe --version"
Run "dir /b %LOCALAPPDATA%\Programs\Python"

Section "Other tools"
Run "where git"
Run "where ollama"
Run "dir /b %LOCALAPPDATA%\Programs\Ollama"
Run "where conda"
Run "where curl"
Run "where tar"

Section "Proxy settings"
Run "netsh winhttp show proxy"
Put ("HTTP_PROXY=" + $env:HTTP_PROXY + " HTTPS_PROXY=" + $env:HTTPS_PROXY)
try { $ie = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'; Put ("IE ProxyEnable=" + $ie.ProxyEnable + " ProxyServer=" + $ie.ProxyServer + " AutoConfigURL=" + $ie.AutoConfigURL) } catch { Put ("ERR " + $_) }

Section "Internet reachability (HEAD requests)"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
foreach ($u in @("https://huggingface.co", "https://drive.google.com", "https://ollama.com", "https://pypi.org/simple/numpy/", "https://www.python.org", "https://github.com", "http://images.cocodataset.org/train2014/COCO_train2014_000000000072.jpg")) {
  try { $r = Invoke-WebRequest -Uri $u -Method Head -UseBasicParsing -TimeoutSec 15; Put ("OK   " + $r.StatusCode + " " + $u) } catch { Put ("FAIL " + $u + " : " + $_.Exception.Message) }
}

Section "Execution policy"
Run "powershell -NoProfile -Command Get-ExecutionPolicy -List"
"`r`nDONE" | Out-File -FilePath $out -Append -Encoding utf8
