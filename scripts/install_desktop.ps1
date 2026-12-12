$ErrorActionPreference = 'Stop'
$sptRoot = Split-Path -Parent $PSScriptRoot
$sptPython = (& py -3.12 -c 'import sys; print(sys.executable)').Trim()
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required.' }
$sptWscript = Join-Path $env:SystemRoot 'System32/wscript.exe'
$sptIcon = Join-Path $sptRoot 'assets/desktop.ico'
& $sptPython -c 'import sys; from PIL import Image; Image.open(sys.argv[1]).convert("RGBA").save(sys.argv[2], sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])' (Join-Path $sptRoot 'assets/logo.png') $sptIcon
if ($LASTEXITCODE -ne 0) { throw 'Icon conversion failed.' }
$sptShell = New-Object -ComObject WScript.Shell
$sptDestinations = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'), $sptRoot)
foreach ($sptDirectory in $sptDestinations) {
    $sptLink = Join-Path $sptDirectory 'Subject & Point Tracking.lnk'
    if (Test-Path -LiteralPath $sptLink) {
        $sptExisting = $sptShell.CreateShortcut($sptLink)
        if ($sptExisting.Arguments -ne ('"' + (Join-Path $PSScriptRoot 'desktop_launch.vbs') + '"')) {
            throw "Existing unrelated shortcut preserved: $sptLink"
        }
    }
    $sptShortcut = $sptShell.CreateShortcut($sptLink)
    $sptShortcut.TargetPath = $sptWscript
    $sptShortcut.Arguments = '"' + (Join-Path $PSScriptRoot 'desktop_launch.vbs') + '"'
    $sptShortcut.WorkingDirectory = $sptRoot
    $sptShortcut.IconLocation = "$sptIcon,0"
    $sptShortcut.Description = '主体与点追踪：自动启动本地 GPU 服务并打开独立窗口'
    $sptShortcut.Save()
    Write-Output $sptLink
}
