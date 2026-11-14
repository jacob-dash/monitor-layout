# Installs Mailspring (the Mail tab's desktop client) and the matching
# Messenger Dock theme. Safe to rerun; accounts and mail are never touched.
$ErrorActionPreference = 'Stop'
$client = Join-Path $env:LOCALAPPDATA 'Mailspring\Update.exe'
if (!(Test-Path -LiteralPath $client)) {
    $winget = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\winget.exe'
    if (!(Test-Path -LiteralPath $winget)) { throw 'winget was not found. Install Mailspring from https://getmailspring.com, then rerun this script.' }
    & $winget install --id Foundry376.Mailspring --exact --scope user --silent --accept-source-agreements --accept-package-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) { throw 'Mailspring installation failed.' }
}
if (Get-Process mailspring -ErrorAction SilentlyContinue) { throw 'Close the Mail tab and quit Mailspring before installing the theme, then rerun this script.' }
$data = Join-Path $env:APPDATA 'Mailspring'
$theme = Join-Path $data 'packages\ui-messenger-dock'
New-Item -ItemType Directory -Force -Path (Join-Path $theme 'styles') | Out-Null
Copy-Item -LiteralPath "$PSScriptRoot\mailspring-theme\package.json" -Destination $theme -Force
Copy-Item -LiteralPath "$PSScriptRoot\mailspring-theme\styles\ui-variables.less" -Destination (Join-Path $theme 'styles') -Force
$configPath = Join-Path $data 'config.json'
$config = if (Test-Path -LiteralPath $configPath) { Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
if (!$config.PSObject.Properties['*']) { $config | Add-Member -NotePropertyName '*' -NotePropertyValue ([pscustomobject]@{}) }
$root = $config.'*'
if (!$root.PSObject.Properties['core']) { $root | Add-Member -NotePropertyName 'core' -NotePropertyValue ([pscustomobject]@{}) }
if ($root.core.PSObject.Properties['theme']) { $root.core.theme = 'ui-messenger-dock' } else { $root.core | Add-Member -NotePropertyName 'theme' -NotePropertyValue 'ui-messenger-dock' }
if (Test-Path -LiteralPath $configPath) { Copy-Item -LiteralPath $configPath -Destination "$configPath.before-dock-theme.bak" -Force }
[IO.File]::WriteAllText($configPath, ($config | ConvertTo-Json -Depth 32), (New-Object Text.UTF8Encoding $false))
Write-Output 'Mailspring is installed with the Messenger Dock theme. Open the Mail tab to add your email account.'
