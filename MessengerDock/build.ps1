param([string]$OutputPath = (Join-Path $PSScriptRoot 'MessengerDock.exe'))
$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw 'The Windows .NET Framework C# compiler was not found.' }
$wpf = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF'
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Xml.dll /reference:System.Core.dll /reference:System.Web.Extensions.dll /reference:System.Security.dll /reference:"$PSScriptRoot\KeePass.exe" /reference:"$PSScriptRoot\Microsoft.Web.WebView2.Core.dll" /reference:"$PSScriptRoot\Microsoft.Web.WebView2.WinForms.dll" /reference:"$wpf\UIAutomationClient.dll" /reference:"$wpf\UIAutomationTypes.dll" /reference:"$wpf\WindowsBase.dll" /out:"$OutputPath" "$PSScriptRoot\MessengerDock.cs" "$PSScriptRoot\BlueDialClient.cs" "$PSScriptRoot\PasswordVault.cs" "$PSScriptRoot\DesktopPolish.cs" "$PSScriptRoot\VaultPolish.cs" "$PSScriptRoot\NotesView.cs" "$PSScriptRoot\SshKeys.cs" "$PSScriptRoot\WebSites.cs"
if ($LASTEXITCODE -ne 0) { throw 'Messenger Dock build failed.' }
# Web tabs: the WebView2 SDK must sit beside the exe (signed Microsoft files, not in git).
$outDir = Split-Path -Parent ([IO.Path]::GetFullPath($OutputPath))
foreach ($dll in 'Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll','KeePass.exe','KeePassLibN.x64.dll') {
    if ($outDir -ne $PSScriptRoot -and (Test-Path -LiteralPath "$PSScriptRoot\$dll")) { Copy-Item -LiteralPath "$PSScriptRoot\$dll" -Destination $outDir -Force }
}
Write-Output "Built $OutputPath"
