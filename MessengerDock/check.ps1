$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$wpf = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\WPF'
$checkDirectory = Join-Path $env:TEMP ('MessengerDock-checks-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $checkDirectory | Out-Null
Copy-Item -LiteralPath "$PSScriptRoot\KeePass.exe","$PSScriptRoot\KeePassLibN.x64.dll","$PSScriptRoot\Microsoft.Web.WebView2.Core.dll","$PSScriptRoot\Microsoft.Web.WebView2.WinForms.dll","$PSScriptRoot\WebView2Loader.dll" -Destination $checkDirectory
$assembly = Join-Path $checkDirectory 'MessengerDock.exe'
& $compiler /nologo /target:winexe /platform:x64 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Xml.dll /reference:System.Core.dll /reference:System.Web.Extensions.dll /reference:System.Security.dll /reference:"$PSScriptRoot\KeePass.exe" /reference:"$PSScriptRoot\Microsoft.Web.WebView2.Core.dll" /reference:"$PSScriptRoot\Microsoft.Web.WebView2.WinForms.dll" /reference:"$wpf\UIAutomationClient.dll" /reference:"$wpf\UIAutomationTypes.dll" /reference:"$wpf\WindowsBase.dll" /out:$assembly "$PSScriptRoot\MessengerDock.cs" "$PSScriptRoot\BlueDialClient.cs" "$PSScriptRoot\PasswordVault.cs" "$PSScriptRoot\DesktopPolish.cs" "$PSScriptRoot\VaultPolish.cs" "$PSScriptRoot\NotesView.cs" "$PSScriptRoot\SshKeys.cs" "$PSScriptRoot\WebSites.cs"
if ($LASTEXITCODE -ne 0) { throw 'Test assembly compilation failed.' }
foreach ($check in @('Checks','InputChecks','VaultChecks','PolishChecks')) {
    $executable = Join-Path $checkDirectory "$check.exe"
    & $compiler /nologo /target:exe /platform:x64 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /reference:System.Xml.dll /reference:$assembly /reference:"$PSScriptRoot\KeePass.exe" /reference:"$wpf\UIAutomationClient.dll" /reference:"$wpf\UIAutomationTypes.dll" /reference:"$wpf\WindowsBase.dll" /out:$executable "$PSScriptRoot\$check.cs"
    if ($LASTEXITCODE -ne 0) { throw "$check compilation failed." }
    & $executable
    if ($LASTEXITCODE -ne 0) { throw "$check failed." }
}
