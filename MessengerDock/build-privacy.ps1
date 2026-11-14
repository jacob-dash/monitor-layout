$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /out:"$PSScriptRoot\MonitorPrivacy.exe" "$PSScriptRoot\MonitorPrivacy.cs"
if ($LASTEXITCODE -ne 0) { throw 'Monitor Privacy build failed.' }
