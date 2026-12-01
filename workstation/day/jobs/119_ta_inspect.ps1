# Job 119 (repeat of 118 with the HDF5 compression plugins installed) (Wed 4 Nov, night): unpack one TartanAir trajectory (AbandonedFactory P009, ~1.8 GB of events) and print the
# layout of the event HDF5 file, the depth encoding and the poses, to write the loader.
$base = "C:\Users\esa0146\PycharmProjects\NeuroDrone-Thesis"
Set-Location $base
$py = Join-Path $base ".venv\Scripts\python.exe"
& $py -c "import h5py; print('h5py', h5py.__version__)"
if ($LASTEXITCODE -ne 0) { & $py -m pip install -q h5py 2>&1 | Select-Object -Last 2 }
& $py -m pip install --disable-pip-version-check -q hdf5plugin 2>&1 | Select-Object -Last 2
& $py day\jobs\inspect_tartanair.py 2>&1
"=== job 118 finished  " + (Get-Date -Format "ddd HH:mm:ss")
