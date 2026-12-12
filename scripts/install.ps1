$ErrorActionPreference = 'Stop'
$trackingRoot = Split-Path $PSScriptRoot -Parent
$trackingLinux = (& wsl.exe -d Ubuntu-ROCm -- wslpath -a $trackingRoot).Trim()
if (-not (Test-Path -LiteralPath (Join-Path $trackingRoot '.bootstrap\bin\uv'))) {
    & wsl.exe -d Ubuntu-ROCm -- python3 -m pip install --target "$trackingLinux/.bootstrap" uv==0.8.22
    if ($LASTEXITCODE -ne 0) { throw 'uv bootstrap failed' }
}
& wsl.exe -d Ubuntu-ROCm -- python3 "$trackingLinux/scripts/setup_runtime.py"
if ($LASTEXITCODE -ne 0) { throw 'Isolated runtime installation failed; see output' }
