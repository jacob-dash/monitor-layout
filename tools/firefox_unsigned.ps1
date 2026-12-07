# Lets the installed Firefox run add-ons Mozilla has not signed, so "Fill Browser Video.xpi" (the
# unsigned build) installs without waiting for addons.mozilla.org. It puts tools\firefox-unsigned\
# autoconfig.js in Firefox's defaults\pref folder and mozilla.cfg beside firefox.exe; Firefox reads
# them at startup. This turns signature checks off for every add-on in that Firefox.
# A Firefox update can remove or break it: run this again after one. Asks for admin rights.
# Usage: powershell -ExecutionPolicy Bypass -File tools\firefox_unsigned.ps1 [-Remove] [-Firefox folder]
param(
  [switch]$Remove,
  [string]$Firefox = 'C:\Program Files\Mozilla Firefox'
)
$ErrorActionPreference = 'Stop'
$here = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'firefox-unsigned'
if (-not (Test-Path (Join-Path $Firefox 'firefox.exe'))) { throw "No firefox.exe in $Firefox." }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
  # Run again elevated, and wait for it.
  $argsList = @('-ExecutionPolicy', 'Bypass', '-File', "`"$($MyInvocation.MyCommand.Path)`"", '-Firefox', "`"$Firefox`"")
  if ($Remove) { $argsList += '-Remove' }
  $child = Start-Process powershell -Verb RunAs -ArgumentList $argsList -Wait -PassThru
  exit $child.ExitCode
}
$pref = Join-Path $Firefox 'defaults\pref\autoconfig.js'
$cfg = Join-Path $Firefox 'mozilla.cfg'
if ($Remove) {
  Remove-Item $pref, $cfg -Force -ErrorAction SilentlyContinue
  "removed: Firefox requires signed add-ons again after a restart"
} else {
  Copy-Item (Join-Path $here 'autoconfig.js') $pref -Force
  Copy-Item (Join-Path $here 'mozilla.cfg') $cfg -Force
  "installed: restart Firefox, then open 'Fill Browser Video.xpi' in it"
}
