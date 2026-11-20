param([switch]$BuildOnly)
$ErrorActionPreference = 'Stop'
$source = Join-Path $env:LOCALAPPDATA 'MessengerDock\VencordSource'
$revision = 'd07030c0968e31e41caa0c35fda0ef8ae63a079e'
if (!(Test-Path -LiteralPath $source)) {
    & git clone https://github.com/Vendicated/Vencord.git $source
    if ($LASTEXITCODE -ne 0) { throw 'Vencord clone failed.' }
    & git -C $source checkout $revision
    if ($LASTEXITCODE -ne 0) { throw 'Vencord checkout failed.' }
}
$current = & git -C $source rev-parse HEAD
if ($current.Trim() -ne $revision) { throw 'Vencord source revision differs from the tested revision. Keep the existing build or review compatibility before updating.' }
# Do not accidentally rebuild the retired AI plugin alongside the sidebar plugin.
if (Test-Path -LiteralPath (Join-Path $source 'src\userplugins\messengerCatchUp')) { throw 'Move the retired messengerCatchUp folder out of src/userplugins before rebuilding.' }
$destination = Join-Path $source 'src\userplugins\messengerSidebar'
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot 'vencord\sidebar\*') -Destination $destination -Force
# Keeps each docked client inside its window: no global hotkeys, game scanning or overlay.
$isolation = Join-Path $source 'src\userplugins\messengerIsolation'
New-Item -ItemType Directory -Path $isolation -Force | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot 'vencord\isolation\*') -Destination $isolation -Force
Push-Location $source
try {
    & pnpm install --frozen-lockfile
    if ($LASTEXITCODE -ne 0) { throw 'Vencord dependencies failed.' }
    & pnpm exec tsc --noEmit
    if ($LASTEXITCODE -ne 0) { throw 'Vencord type checks failed.' }
    & pnpm build --disable-updater
    if ($LASTEXITCODE -ne 0) { throw 'Vencord build failed.' }
} finally { Pop-Location }
if ($BuildOnly) { Write-Output 'Messenger Sidebar build and checks passed. Installation skipped.'; return }
$configDirectory = Join-Path $env:LOCALAPPDATA 'MessengerDock'
New-Item -ItemType Directory -Path $configDirectory -Force | Out-Null
$installed = Join-Path $env:APPDATA 'Vencord\dist'
if (!(Test-Path -LiteralPath (Join-Path $installed 'patcher.js'))) { throw 'Install Vencord normally before installing Messenger Sidebar.' }
$backup = Join-Path $configDirectory ('VencordBackup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
Copy-Item -LiteralPath $installed -Destination $backup -Recurse
Copy-Item -Path (Join-Path $source 'dist\*') -Destination $installed -Force
Write-Output "Installed Messenger Sidebar and Messenger Isolation. Previous Vencord build: $backup"
Write-Output 'Restart the Discord accounts to load the plugin. Automatic Vencord updates are disabled for this custom build; Discord itself still updates normally.'
