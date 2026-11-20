$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw 'The Windows .NET Framework C# compiler was not found.' }
$wpf = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF'
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Xml.dll /reference:System.Core.dll /reference:System.Web.Extensions.dll /reference:System.Security.dll /reference:"$PSScriptRoot\KeePass.exe" /reference:"$wpf\UIAutomationClient.dll" /reference:"$wpf\UIAutomationTypes.dll" /reference:"$wpf\WindowsBase.dll" /out:"$PSScriptRoot\MessengerDock.exe" "$PSScriptRoot\MessengerDock.cs" "$PSScriptRoot\PasswordVault.cs" "$PSScriptRoot\DesktopPolish.cs" "$PSScriptRoot\VaultPolish.cs" "$PSScriptRoot\NotesView.cs"
if ($LASTEXITCODE -ne 0) { throw 'Messenger Dock build failed.' }
Write-Output "Built $PSScriptRoot\MessengerDock.exe"
