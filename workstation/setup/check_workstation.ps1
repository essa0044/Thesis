# NeuroDrone - workstation check (changes nothing, needs no admin rights)
# Finds out whether this PC can run the PX4 simulator (WSL2 + Ubuntu + Gazebo) and the VLM tests.
# Writes everything to check_results.txt next to this script.

$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$out  = Join-Path $here "check_results.txt"
"NeuroDrone workstation check, " + (Get-Date -Format o) | Out-File -FilePath $out -Encoding utf8

function Section([string]$name) { ("`r`n=== " + $name) | Out-File -FilePath $out -Append -Encoding utf8; Write-Host ("Checking: " + $name) }
function Put($obj) { ($obj | Out-String).TrimEnd() | Out-File -FilePath $out -Append -Encoding utf8 }
function Clean([string]$s) { return ($s -replace "`0", "").Trim() }   # wsl.exe prints UTF-16

Section "Windows"
$os = Get-CimInstance Win32_OperatingSystem
Put ("{0} | version {1} | build {2}" -f $os.Caption, $os.Version, $os.BuildNumber)

Section "Admin rights"
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$elevated = (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$member = [bool]((whoami /groups) -match "S-1-5-32-544")
Put ("user: " + $id.Name)
Put ("member of the Administrators group: " + $member)
Put ("this window runs as admin: " + $elevated)

Section "Virtualization (needed for WSL2)"
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$cs  = Get-CimInstance Win32_ComputerSystem
Put ("firmware virtualization enabled: " + $cpu.VirtualizationFirmwareEnabled + " (often shows False when a hypervisor is already running)")
Put ("hypervisor already running: " + $cs.HypervisorPresent)

Section "WSL"
$wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue
if ($wsl) {
    Put ("wsl --status: " + (Clean ((& wsl.exe --status 2>&1) | Out-String)))
    Put ("installed distributions: " + (Clean ((& wsl.exe -l -v 2>&1) | Out-String)))
} else { Put "wsl.exe not found" }

Section "CPU, RAM, disk"
Put ("CPU: " + $cpu.Name + " | cores " + $cpu.NumberOfCores + " | threads " + $cpu.NumberOfLogicalProcessors)
Put ("RAM: " + [math]::Round($cs.TotalPhysicalMemory / 1GB, 1) + " GB")
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    Put ("drive {0} free {1} GB of {2} GB" -f $_.DeviceID, [math]::Round($_.FreeSpace / 1GB, 1), [math]::Round($_.Size / 1GB, 1))
}

Section "Graphics"
Get-CimInstance Win32_VideoController | ForEach-Object { Put ($_.Name + " | driver " + $_.DriverVersion) }
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Put (nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv 2>&1 | Out-String)
} else { Put "nvidia-smi not found (no NVIDIA driver tools on PATH)" }

Section "Tools already installed"
foreach ($t in @("ollama", "py", "python", "git", "docker", "QGroundControl")) {
    $c = Get-Command $t -ErrorAction SilentlyContinue
    if ($c) { Put ($t + ": " + $c.Source) } else { Put ($t + ": not found") }
}
$ol = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
if (Test-Path $ol) { Put ("Ollama installed at " + $ol) }
if (Get-Command py -ErrorAction SilentlyContinue) { Put ("py -3 version: " + ((& py -3 --version 2>&1) | Out-String).Trim()) }
$airsim = Join-Path $env:USERPROFILE "Unity-airsim"
if (Test-Path $airsim) { Put ("Unity-airsim folder exists: " + $airsim) }

Write-Host ""
Write-Host ("Done. Results saved to " + $out)
