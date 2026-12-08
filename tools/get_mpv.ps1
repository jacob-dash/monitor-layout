# Fetches the mpv playback library (libmpv-2.dll) that bin\video_viewer.exe plays video with.
# It is kept out of OneDrive, in %LOCALAPPDATA%\PepsiHelpers\mpv. Run again to update it.
# Usage: powershell -ExecutionPolicy Bypass -File tools\get_mpv.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$dest = Join-Path $env:LOCALAPPDATA 'PepsiHelpers\mpv'
$work = Join-Path $env:TEMP ("pepsi-mpv-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $dest, $work | Out-Null
try {
  # The Windows builds mpv.io points to.
  $release = Invoke-RestMethod 'https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest' -Headers @{ 'User-Agent' = 'curl' }
  $asset = $release.assets | Where-Object { $_.name -match '^mpv-dev-x86_64-\d' } | Select-Object -First 1
  if (-not $asset) { throw 'No mpv library build was found in the latest release.' }
  $archive = Join-Path $work 'mpv-dev.7z'
  "downloading $($asset.name)"
  Invoke-WebRequest $asset.browser_download_url -OutFile $archive
  & "$env:SystemRoot\System32\tar.exe" -xf $archive -C $work libmpv-2.dll
  if ($LASTEXITCODE -ne 0) { throw 'Could not unpack the archive.' }
  try { Copy-Item (Join-Path $work 'libmpv-2.dll') $dest -Force }
  catch { throw 'libmpv-2.dll is in use: stop bin\video_viewer.exe and run this again.' }
  Set-Content (Join-Path $dest 'version.txt') $asset.name -Encoding utf8
  "installed $dest\libmpv-2.dll"
  # The control bar's skin (ModernZ: one script and its icon font). Without it mpv's own bar is used.
  $skin = Join-Path $dest 'skin'
  New-Item -ItemType Directory -Force $skin | Out-Null
  foreach ($file in 'modernz.lua', 'modernz-icons.ttf') {
    Invoke-WebRequest "https://github.com/Samillion/ModernZ/releases/latest/download/$file" -OutFile (Join-Path $skin $file)
  }
  # Its companion: the play / pause mark that flashes in the middle of the picture.
  Invoke-WebRequest 'https://raw.githubusercontent.com/Samillion/ModernZ/main/extras/pause-indicator-lite/pause_indicator_lite.lua' -OutFile (Join-Path $skin 'pause_indicator_lite.lua')
  "installed $skin"
  # yt-dlp: what mpv works YouTube and Twitch streams out with. Without it those fall back to window fill.
  # The unpacked build (a folder), which starts a second or more sooner than the one-file yt-dlp.exe:
  # that one unpacks itself again at every run, and every fullscreen press of a YouTube video runs it.
  $zip = Join-Path $work 'yt-dlp_win.zip'
  Invoke-WebRequest 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_win.zip' -OutFile $zip
  $ytdlp = Join-Path $dest 'yt-dlp'
  Remove-Item $ytdlp -Recurse -Force -ErrorAction SilentlyContinue
  Expand-Archive $zip $ytdlp -Force
  # It needs a JavaScript runtime for YouTube; Node (already installed for the add-on tests) is the one used.
  Set-Content (Join-Path $ytdlp 'yt-dlp.conf') '--js-runtimes node' -Encoding ascii
  # The one-file build from before, kept working for a viewer that has not been rebuilt.
  Copy-Item (Join-Path $ytdlp 'yt-dlp.conf') (Join-Path $dest 'yt-dlp.conf') -Force
  "installed $ytdlp\yt-dlp.exe"
} finally {
  Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}
