# Has Mozilla sign the add-on in fill-browser-addon so that regular Firefox installs it, and leaves
# the result as "Fill Browser Video signed.xpi" in the Pepsi folder. The add-on is sent to
# addons.mozilla.org as an unlisted (private) add-on of your account; it is not published.
# Each signing needs a version number Mozilla has not seen: raise "version" in manifest.json first.
#
# The API keys (addons.mozilla.org > Tools > Manage API Keys) are read from a text file holding the
# line "JWT issuer", the issuer, the line "JWT secret" and the secret. They are never printed.
# Usage: powershell -ExecutionPolicy Bypass -File tools\sign_addon.ps1 [-Keys file] [-LintOnly]
# Without -Keys, the file named by the AMO_KEYS_FILE environment variable is used.
param(
  [string]$Keys = $env:AMO_KEYS_FILE,
  [switch]$LintOnly
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$source = Join-Path $root 'fill-browser-addon'
$work = Join-Path $env:TEMP ("pepsi-sign-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $work | Out-Null
try {
  Push-Location $work   # npx keeps its files out of the Pepsi folder
  & npx --yes web-ext@8 lint --source-dir $source --ignore-files INSTALL.txt
  if ($LASTEXITCODE -ne 0) { throw 'The add-on did not pass the check.' }
  if ($LintOnly) { return }
  if (-not $Keys) { throw 'No keys file: pass -Keys or set AMO_KEYS_FILE.' }
  $lines = @(Get-Content $Keys | ForEach-Object { $_.Trim() } | Where-Object { $_ })
  $issuer = $lines[[array]::IndexOf($lines, 'JWT issuer') + 1]
  $secret = $lines[[array]::IndexOf($lines, 'JWT secret') + 1]
  if (-not $issuer -or -not $secret) { throw "No API keys found in $Keys." }
  $env:WEB_EXT_API_KEY = $issuer
  $env:WEB_EXT_API_SECRET = $secret
  & npx --yes web-ext@8 sign --channel unlisted --source-dir $source --artifacts-dir $work --ignore-files INSTALL.txt
  if ($LASTEXITCODE -ne 0) { throw 'Mozilla did not sign the add-on.' }
  $signed = Get-ChildItem $work -Filter *.xpi | Select-Object -First 1
  if (-not $signed) { throw 'No signed file came back.' }
  $result = Join-Path $root 'Fill Browser Video signed.xpi'
  try { Copy-Item $signed.FullName $result -Force }
  catch {
    # The last signed file is held open (OneDrive, or a browser reading it): keep this one beside it.
    $version = (Get-Content (Join-Path $source 'manifest.json') -Raw | ConvertFrom-Json).version
    $result = Join-Path $root "Fill Browser Video signed $version.xpi"
    Copy-Item $signed.FullName $result -Force
  }
  "signed: $result"
} finally {
  Pop-Location
  Remove-Item Env:WEB_EXT_API_KEY, Env:WEB_EXT_API_SECRET -ErrorAction SilentlyContinue
  Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}
