# Google Drive started refusing gdown at 14:31. Stop the downloader (retrying makes throttling worse) and look at what Drive answers.
$ErrorActionPreference = "Continue"
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*get_datasets.py*' } | ForEach-Object { "stopping downloader pid " + $_.ProcessId; Stop-Process -Id $_.ProcessId -Force }
$py = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis\.venv\Scripts\python.exe"
"gdown version: " + (& $py -c "import gdown; print(gdown.__version__)" 2>&1)
$out = Join-Path $env:TEMP "drive_probe"
New-Item -ItemType Directory -Force $out | Out-Null
$ids = @{ "evttc_CCRs-1-low-100" = "1IRKsc70nwGkOcAmrkg5K3LuJf2hfzCz2"; "mvsec_flying3_data" = "1Q7Mm_oZrSI_cTRktY8LcUaLSrGUmAERJ"; "evttc_gt_small" = "1l5_doDb30GsscNAtJquthr96RYZUXGBy" }
foreach ($k in $ids.Keys) {
    $id = $ids[$k]
    foreach ($u in @("https://drive.usercontent.google.com/download?id=$id&export=download&confirm=t", "https://drive.google.com/uc?export=download&id=$id")) {
        "---- $k  $u"
        $f = Join-Path $out ($k + ".bin")
        & curl.exe -sS -L --max-time 15 -r 0-4095 -D (Join-Path $out ($k + ".hdr")) -o $f $u 2>&1
        Get-Content (Join-Path $out ($k + ".hdr")) | Select-String -Pattern "^HTTP|content-type|content-length|content-range|content-disposition|location" | ForEach-Object { "   " + $_.Line }
        if (Test-Path $f) {
            $b = [System.IO.File]::ReadAllBytes($f)
            "   body " + $b.Length + " bytes; starts: " + ([System.Text.Encoding]::ASCII.GetString($b, 0, [Math]::Min(16, $b.Length)) -replace '[^\x20-\x7e]', '.')
            $t = [System.Text.Encoding]::UTF8.GetString($b)
            $m = [regex]::Match($t, "<title>(.*?)</title>"); if ($m.Success) { "   title: " + $m.Groups[1].Value }
            $m = [regex]::Matches($t, "(?s)<p[^>]*>(.*?)</p>"); foreach ($x in $m) { "   p: " + ($x.Groups[1].Value -replace '<[^>]+>', '' -replace '\s+', ' ').Substring(0, [Math]::Min(200, ($x.Groups[1].Value -replace '<[^>]+>', '' -replace '\s+', ' ').Length)) }
        }
    }
}
