# Builds the helpers and puts them in ..\bin. The build folder is kept out of OneDrive.
# Usage: powershell -ExecutionPolicy Bypass -File rust\build.ps1 [-Bin name]
param([string]$Bin = '')
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$target = if ($env:PEPSI_TARGET_DIR) { $env:PEPSI_TARGET_DIR } else { Join-Path $env:LOCALAPPDATA 'PepsiHelpers\target' }
$out = Join-Path (Split-Path -Parent $here) 'bin'
$cargoArgs = @('build', '--release', '--manifest-path', (Join-Path $here 'Cargo.toml'), '--target-dir', $target)
if ($Bin) { $cargoArgs += @('--bin', $Bin) }
& cargo @cargoArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
New-Item -ItemType Directory -Force $out | Out-Null
Get-ChildItem (Join-Path $target 'release') -Filter *.exe | ForEach-Object {
  if ($Bin -and $_.BaseName -ne $Bin) { return }
  try { Copy-Item $_.FullName $out -Force; "installed bin\$($_.Name)" }
  catch { Write-Warning "bin\$($_.Name) is running and was not replaced; stop it and build again." }
}
