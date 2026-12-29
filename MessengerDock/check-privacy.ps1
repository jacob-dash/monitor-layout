# Checks the black-out covers in a temporary folder. The running helper and the screens are left alone.
# -NoWindows checks only the rules and opens no window at all (while a game is running).
param([switch]$NoWindows)
$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$folder = Join-Path $env:TEMP ('MonitorPrivacy-checks-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $folder | Out-Null
try {
    $check = Join-Path $folder 'PrivacyChecks.exe'
    & $compiler /nologo /target:exe /platform:x64 /main:PrivacyChecks /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /out:$check "$PSScriptRoot\MonitorPrivacy.cs" "$PSScriptRoot\PrivacyChecks.cs"
    if ($LASTEXITCODE -ne 0) { throw 'The checks did not compile.' }
    if ($NoWindows) { & $check --no-windows } else { & $check }
    if ($LASTEXITCODE -ne 0) { throw 'Monitor Privacy checks failed.' }
} finally {
    Remove-Item -LiteralPath $folder -Recurse -Force -ErrorAction SilentlyContinue
}
