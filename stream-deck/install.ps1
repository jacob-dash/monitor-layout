# Builds the Stream Deck plugin, puts it in the Stream Deck app's plugin folder and restarts the app.
# Usage: powershell -ExecutionPolicy Bypass -File stream-deck\install.ps1
$ErrorActionPreference = 'Stop'
$pepsi = Split-Path -Parent $PSScriptRoot
$app = Join-Path $env:ProgramFiles 'Elgato\StreamDeck\StreamDeck.exe'
$plugin = Join-Path $env:APPDATA 'Elgato\StreamDeck\Plugins\space.spherein.pepsi.sdPlugin'
& (Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe') -NoProfile -ExecutionPolicy Bypass -File (Join-Path $pepsi 'rust\build.ps1') -Bin stream_deck
if ($LASTEXITCODE -ne 0) { throw 'The plugin did not build.' }
& (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe') (Join-Path $PSScriptRoot 'build.py')  # pictures and manifest
if ($LASTEXITCODE -ne 0) { throw 'The pictures and the manifest were not made.' }
Get-Process StreamDeck -ErrorAction SilentlyContinue | Stop-Process -Force -Confirm:$false
Get-Process stream_deck -ErrorAction SilentlyContinue | Stop-Process -Force -Confirm:$false
Start-Sleep 2
New-Item -ItemType Directory -Force $plugin | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'plugin\*') $plugin -Recurse -Force
Copy-Item (Join-Path $pepsi 'bin\stream_deck.exe') $plugin -Force
[IO.File]::WriteAllText((Join-Path $plugin 'pepsi-dir.txt'), $pepsi)
Start-Process explorer.exe $app
"installed $plugin"
