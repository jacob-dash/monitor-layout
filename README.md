# Monitor layout tools

Personal Windows desktop setup: saved portrait-monitor panels, a scrolling market ticker, window-filling browser video, a NewsMap color theme for T3 Code, and Messenger Dock: one window for Discord (on Serein, a custom Discord client written in Rust), BlueDial, Mailspring and a home-built password manager.

## Shared library, registry and tests

`deskkit/` holds what the helpers have in common, so a fix lands once. A helper imports what it needs (`from deskkit import app`); it is standard library only.

| Module | What it does | Used by |
| --- | --- | --- |
| `deskkit.app` | one copy at a time (a named mutex), and the error file | every helper |
| `deskkit.localserver` | the local-only web server the walls serve their pages from | market wall, stream wall |
| `deskkit.wallwindow` | the borderless browser windows: keeping the page as large as its window, tool-window style, square corners | market wall, its site window, stream wall |
| `deskkit.win` | whether a black-out cover is over a wall | market wall site, stream wall |
| `deskkit.net` | reading public pages and feeds the way a browser would | market wall, stream wall |
| `deskkit.store` | saving a helper's choices as JSON, never half written | market wall, stream wall |
| `deskkit.registry` | every port, every claimed key, every mutex name and window title | everything |

**Before taking a port or a key**, look in `deskkit/registry.py` and add the new one there. It also lists what programs outside this folder use (Nova, the SteelSeries key mappings), since a clash with them is just as real.

**Check before a commit.** `Check.cmd` (or `python tools/check.py`) compiles every script, lints them with pyflakes, runs the tests and parses the pages' scripts. It takes a couple of seconds and touches nothing that is running. `.github/workflows/check.yml` runs the same on every push.

**Tests.** `python -m unittest discover tests` needs no screen, no network and none of the helpers running. It covers the registry (no two entries collide), the one-copy rule, the server's local-only check, the cover file, saving, the Market Wall's candle merging, ranges and control-page actions, and the Stream Wall's link reading. `test-fill-browser.cjs` covers the browser add-on separately.

**Looking at a page change safely.** The walls' servers read their pages from disk at every load, so a change to a page can be looked at before the wall is restarted: `python tools/preview_wall.py out.png` opens the Market Wall's page in a window parked off the screen, photographs it and closes it. It uses `/wall?preview`, which loads no Nova page (two of her pages would both listen), follows and sets no view, and reports no tile positions.

**Shortcuts.** The `.cmd` files find Python through `_python.cmd` (the Anaconda folder in your user folder, or `PEPSI_PYTHON` if set, or whatever `python` is on the PATH). Change it there, once. The Startup-folder shortcuts and `left-monitor.json` still name this PC's paths.

**Working on this folder.** Commit before and after a piece of work. When more than one thread or person works here at the same time, give each its own git worktree (`git worktree add ../Pepsi-<topic> -b <topic>`) so edits merge instead of landing on top of each other, and restart a helper only from the copy you mean to run. This README describes how things are now; what changed and when is in the commit history.

## Layout

`left-monitor.json` stores the machine-specific executable paths and physical pixel positions. The current arrangement is LibreWolf at the top, T3 Code in the middle, NewsMap below, and the ticker along the bottom. Capture a new profile when using another machine.

With Python on Windows:

```powershell
python screen_layout.py capture
python screen_layout.py restore
python screen_layout.py watch
```

Watch mode preserves minimized windows by default. This saved profile sets `restore_minimized` to `true`, so its panels automatically return when minimized. Set it to `false` to allow panels to stay minimized. Restore always brings them back. The `.cmd` shortcuts provide the same operations and other layout controls. Some shortcuts contain this machine's Python path; update those paths for another installation. Startup registration is local to Windows and is not installed by cloning this repository.

## Market ticker

```powershell
python -m pip install -r requirements.txt
python market_ticker.py
```

Configure symbols and refresh rates in `market-ticker.json`. The ticker uses NewsMap's warm charcoal palette. Stop it with `python market_ticker.py --stop`. Runtime quotes and logs are excluded from Git.

## Taskbar stats

`pythonw taskbar_stats.py` draws live stats inside the **main** monitor's taskbar, left of the tray icons and clock: CPU, GPU load and temperature, VRAM, RAM, free space per fixed disk, network down/up speed and uptime. It matches the taskbar's shade, never takes focus and is click-through: clicks, hovers and right-clicks reach the taskbar beneath it. It is owned by the taskbar, so it stays on top of it and drops behind fullscreen apps with it, and it reattaches after an Explorer restart. Stop it with `python taskbar_stats.py --stop`. Needs `psutil`; GPU stats need `nvidia-smi`. Failures go to `taskbar-stats-error.log`. It starts at sign-in (the `Pepsi Taskbar Stats` shortcut in the Startup folder).

## Taskbar and Start menu look

[Windhawk](https://windhawk.net) is installed in portable mode under `%LOCALAPPDATA%\Programs\Windhawk` and started at sign-in with `-tray-only`. Two of its mods carry the look, each with a style file in `start-menu/`; after editing one, run `python start-menu/apply.py` and the change shows at once.

- **Taskbar** (`taskbar-style.json`, "Windows 11 Taskbar Styler"): a solid fill in the ticker's charcoal (`#1b1a18`) with the ticker's top line (`#3a3834`). This is what makes the colour exact. Windows' own transparency effects stay on: with them off, dragging a selection box on the desktop left black patches over the wallpaper. As a fallback, "Show accent colour on Start and taskbar" is on and the dark entries of the accent palette (`HKCU\...\Explorer\Accent\AccentPalette`) hold the same colour; Explorer only reads the palette when it starts. The earlier values are in the local `*-backup-2026-11-14.reg` files (not tracked).
- **Start menu** (`start-menu-style.json`, "Windows 11 Start Menu Styler"): the side-by-side minimal layout (app list on the left, pinned apps on the right), no Recommended area, the account name hidden, charcoal background and border.

`start-menu/install_mod.py <mod>.wh.cpp` compiles a mod from the windhawk-mods repository with Windhawk's bundled compiler and registers it, the same way Windhawk's own window does, for reinstalling or updating a mod without opening it. The all-apps list view is `AllAppsViewMode=2` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Start`.

## Market wall

`pythonw market_wall.py` shows live prices and charts in the top-left quarter of the right monitor, above Messenger Dock. It is a local server on `http://localhost:8792` serving `/wall` (the wall: `wall.html`, `wall.css` and `wall.js` in `market-wall/`) and `/` (the control page), and a borderless window of its own (WebView2 through the `pywebview` package) showing `/wall`, pinned by the `Market Wall` entry in `left-monitor.json`. The wall has no controls beyond the two buttons described below: the control page is the Markets tab of NewsMap's Desktop panel (NewsMap serves it under `/marketwall`), or `http://localhost:8792` directly. Choices are saved in `market-wall-state.json`. Stop it with `python market_wall.py --stop`; it starts at sign-in (the `Pepsi Market Wall` shortcut in the Startup folder). Streaming needs the `websocket-client` package. Failures go to `market-wall-error.log`.

**The three areas.** Across the top, a strip in two bands on one grid of ten columns. The first band is S&P, Nasdaq, Dow and Russell futures, VIX, the 10-year yield, the dollar index, gold, oil and Bitcoin, each with its price at the left of its cell and the day's change at the right. The second, thinner band is S&P 100 breadth (members up and down, with a hairline split in the same proportion), the eleven sector funds as cells filled with the colour of their day, and two small buttons at the end. Down the right, a movers column from Yahoo's market-wide screens: top gainers, top losers and most active, each list scrolling on its own. The rest is the chart grid: three columns up to 9 symbols, four up to 16, five up to 20, six up to 24. The lists are fixed in `market_wall.py` (`STRIP`, `SECTORS`, `SP100`, `SCANS`); breadth, sectors and movers refresh once a minute.

**A tile.** Symbol, chosen name, price, today's change in percent and points; candles in the upper three quarters of the chart with volume bars beneath; a price axis on the right (the last price in a coloured tag, the reference price in a dashed tag, the range's high and low); the first, middle and last candle times along the bottom. A filled dot beside the symbol means its market is open. Moving the mouse over a chart draws a hairline on the candle under the pointer and labels it with its time, close, high, low and volume. A tile marked "Delayed" is showing its last good numbers.

**Ranges.** The wall has one range for every tile, chosen with the buttons on the control page: 6H, 12H, Intraday (1D), 5D, 1M, 3M, 6M, 1Y, 2Y, 5Y, 10Y and MAX. A tile draws at most 48 candles on any range (`DAY_CANDLES`, `LONG_CANDLES`), merging bars to fit: a stock's day is 39 ten-minute candles, crypto's 48 half-hour ones, 6H is 36 ten-minute candles and 12H is 48 quarter-hour ones. 6H and 12H are the last 6 or 12 hours of trading: by the clock for crypto, the same for futures apart from their daily break, and reaching back over the night or weekend for a stock. Intraday for a stock is the last full session's worth of bars, with a faint line where today's session opened; for crypto it is the last 24 hours. The percentage on a tile is always today's change, price against the previous close, whatever the range, so it agrees with the strip. Scrolling the wheel over a tile is a temporary look at that one symbol on another range (down for longer, up for shorter); it returns five seconds after the pointer leaves and is never saved.

**Live prices.** The server holds two streaming connections and pushes every price it hears to the wall at once (server-sent events at `/api/stream`); the price, the change and the newest candle update in place. Crypto pairs quoted in USD come trade by trade from Coinbase's public feed. Everything else comes from Yahoo's streaming feed, which sends a new price every second or so while a market is open. That is not a broker's consolidated tape. Chart history is fetched every 30 seconds on the intraday ranges.

**Nova.** The heart at the end of the strip is Nova. The wall connects to her by itself: at every start it loads her page (`http://127.0.0.1:8777`) behind the charts as soon as she answers, checks every three seconds while she is not there, and so picks her up when she starts later; her page reconnects on its own when she drops or restarts. The heart's colour is what she is doing: green and filled while she listens, amber while she is busy, red and hollow when her mic is off or she is offline, grey while connecting; the note under the pointer says it in words. Clicking it shows her page over the whole wall, and the button on her page brings the wall back. Her state comes from her page (`tellWall` in her `web/app.js`), which reports to the wall every two seconds.

**Site button.** One web site of your choice (a work tool, say) can be shown over the chart tiles, and only them: the strip and the movers stay in view. The window icon left of the heart swaps it in, turns orange while it is up, and pressed again brings the charts back. The site is a borderless window of its own (`market_wall.py --site`, started by the wall), not part of Edge, so Edge never opens tabs in it; its sign-in is kept in a profile of its own in `%LOCALAPPDATA%\PepsiWallSite`. While the charts are showing it is parked off the screen and goes on running. A restart of the wall does not touch it, so a call in it goes on; it only leaves when the wall has been gone for half a minute or the site is removed. Whatever a page in it asks leave for is allowed without a prompt: notifications (call alerts), microphone, camera, clipboard and the rest, for any site set there. Name and address are set under "Site button" on the control page (saved as `site` in the state file); an empty address removes the button. While a black-out cover is over the wall (End, or Page Down) the site steps off the screen. Failures go to `market-wall-site-error.log`.

**The window.** In `left-monitor.json` both walls carry `"topmost": true`: Messenger Dock's embedded apps paint about ten pixels past the edge the dock clips them to, and keeping the walls always on top hides that overspill. The cost is that an ordinary window dragged over a wall goes behind it. The right monitor has no taskbar: `"hide_taskbars"` in `left-monitor.json` lists monitor rectangles whose taskbar the layout lock keeps hidden, so the walls and the dock use the full 2160 pixels. Unlocking the layout shows it again, as does `python screen_layout.py show-taskbars`. At some starts the browser inside a wall's window comes up smaller than the window; the walls check for that once a second and correct it (`deskkit.wallwindow.fill`).

## Stream wall

`pythonw stream_wall.py` runs a self-hosted multi-stream viewer. It serves two local pages on `http://localhost:8791`: `/wall`, a 2×4 grid of up to eight live streams, and `/`, the control page. The wall is a borderless window of its own (WebView2 through `pywebview`, like the market wall), so there is no title bar and no separate browser profile, and the layout lock tiles it into the right half of the right monitor through the `Stream Wall` entry in `left-monitor.json`. Closing the window stops the program.

On the control page, paste a YouTube, Twitch or Kick link, or type words to search live YouTube streams, then click a result to drop it into a slot. Slots can be swapped by dragging, reloaded, removed, and one at a time given sound. "Focus + 4" shows slot 1 large with four below. Choices are saved in `stream-wall-state.json`.

**Low-memory playback.** YouTube live streams normally play directly in video elements through a bundled HLS.js 1.7.4 player, rather than loading a full embedded YouTube site per tile. The default is 480p; the control page offers 360p, 480p, 720p and 1080p, and an Original players option. Audio still switches in place. A source that fails to resolve or play automatically falls back to its original embedded player. Twitch and Kick retain their original players. HLS buffers retain five seconds behind playback and target ten seconds ahead, with a fifteen-second forward limit. Native players do not need the scheduled iframe refresh.

Live feed lookup uses `yt-dlp` in short-lived child processes, at most two at once, with a bounded metadata cache. The local proxy streams media without transcoding, recording, or caching segments. Signed proxy links are restricted to the Google video CDN. Large DVR playlists are reduced to twelve current segments while preserving media/discontinuity sequence numbers and key/map state. HLS.js is vendored in `stream-wall/hls.js`; its license is alongside it, and its SHA-256 is `cfc70cc9e9fc63d071919e087670abc760c8fd1bc889b88588026e4d22193bbe`. The local `/api/player-status` endpoint reports each player's mode, actual resolution, decoded frame count, playback time and forward buffer for diagnosis. `Check.cmd` includes player lifecycle checks when Node and jsdom are available; Python tests cover format selection, playlist trimming, signed links and resolver caching.

The wall window has no taskbar button (`hide_taskbar_button` on its layout entry, kept by `screen_layout.py watch-taskbar`).

**NewsMap integration.** `desktop-tools.json` lists this folder's helpers (Stream Wall, layout lock, Pause key, taskbar stats, market ticker, privacy cover, Messenger Dock) for NewsMap's Desktop panel; NewsMap finds the folder through `DESKTOP_DIR` in its own `.env`. From that panel the helpers can be started and stopped, and the control page is shown under NewsMap's `/streamwall`. While NewsMap is running it also chooses replacement streams: the wall offers its live candidates at `/api/pending`, waits up to 45 seconds, and NewsMap's small model answers with the most meaningful ones (the Anthropic key stays in NewsMap's `.env`; this folder never sees it). Without an answer the wall fills the slot with the most-watched stream that names the topic.

**Never show.** The control page keeps a list of channel names and title phrases that must never appear (the circle-and-slash button on a slot adds its channel; phrases can also be typed in). Matching streams leave the wall at once and are skipped by the finder, the picker and the found list.

**Where each stream is from.** Every tile carries a small label in its top-left corner with the place the footage comes from ("Paris, France", "Spain"). NewsMap's small model works it out from the channel and title: together with the pick when it chooses a stream, or in one short call for streams that arrived another way. The label is left off when the title names no place, and none appear while NewsMap is not running.

**Repeated feeds.** News outlets often carry the same camera feed under different titles, so the wall compares what its tiles actually show. Every five minutes, and half a minute after a stream changes, it photographs its own window once a second for two minutes, reduces each tile to a small brightness pattern (centre only, so logos and tickers do not count) and looks for pairs whose patterns match at some time offset up to 45 seconds. Of a matching set it keeps a stream you added by hand, or else the one running furthest ahead, and takes the others off for two hours so the finder brings in something different. The check needs `numpy` and Pillow.

The wall has no title bar, gaps or black bars: each player is sized 16:9 to cover its tile (a few pixels are cropped). The wall has no controls of its own: the control page is the Stream Wall tab of NewsMap's Desktop panel, or `http://localhost:8791` directly. Every stream starts muted, and each start of the wall is silent until a slot is given sound.

With "Auto" on (the default), the server searches the saved topics every five minutes, fills empty slots with the most-watched live streams whose title or channel names the topic (one per channel), and replaces automatic streams that have ended. Streams added by hand are never replaced, and removed ones are not picked again. The server only listens on this PC and rejects requests from other sites. Search reads YouTube's results page and may need updating if YouTube changes it; low-memory playback also depends on current `yt-dlp` support. Stop everything with `python stream_wall.py --stop`. Install dependencies from `requirements.txt`. Since 2026-11-20 it starts at sign-in (the `Pepsi Stream Wall` shortcut in the Startup folder).

## Browser video

`fill-browser-addon/` contains the Firefox/LibreWolf extension source. It expands supported players inside the existing window and maps their fullscreen controls to that view. Use **Alt+Shift+V** to toggle it. `window-video-userChrome.css` supplies the optional browser chrome styling. The bookmarklet files provide an alternate manual entry point. Pack the extension directory as a ZIP/XPI for installation; generated packages are not tracked.

`test-fill-browser.cjs` runs DOM regression checks with Node.js and `jsdom` installed (`npm install --no-save jsdom@26`).

## Global Pause key

Run `pythonw nova_mic_button.py` to make **Mouse Button 5** (the front side button, XButton2) switch Nova's listening on and off from any window. It presses Nova's own mic key for you: F24, a key no keyboard has, so no keyboard key is taken (it used to be Insert, an ordinary key again); if her `listen_hotkey` is ever changed, change `NOVA_KEY` at the top of the script to match. While Nova is running the click is kept from every other program, so a browser does not go forward a page; while she is not running the button is an ordinary Forward button again. With Shift, Ctrl, Alt or the Windows key held it is always left alone. It starts at sign-in from the Startup shortcut **Pepsi Nova Mic Button**, prevents duplicate instances, and is listed in NewsMap's Desktop panel.

Run `pythonw media_pause_key.py` to make the physical **Pause** key play or pause video in LibreWolf, and nothing else. The key is taken system-wide so no other window sees it, and focus does not move. No media key is sent (Windows would hand that to whichever app it calls current, such as the Stream Wall's Edge view, Discord or Spotify): the helper addresses LibreWolf's own Windows media session by its media id (found from its Start menu entry), pausing it if it is playing and playing it otherwise, through one hidden PowerShell it keeps running so presses answer at once. When LibreWolf has nothing playable, the press does nothing. The helper registers one global hotkey, ignores key repeats, and prevents duplicate instances. LibreWolf's own handling of the media key can stick on "playing" and then only ever pauses, so videos on the sites the Fill Browser Video add-on supports (1.4.5 and later) are toggled through the add-on instead: while such a video is open the add-on waits on the helper at `127.0.0.1:8797` (extensions only, web pages are refused) and plays or pauses the video element itself. With no such video, or only one paused in a background tab, LibreWolf's media session is used as above. Its local `.status` file confirms registration and `.log` records each press, what handled it, and startup errors. Sign-in startup is configured separately on this PC.

## T3 theme

Apply the saved palette with T3 Code's CLI:

```powershell
t3 theme set ./newsmap-theme.json --id newsmap
```

## Messenger Dock

Messenger Dock (`MessengerDock/`, C# WinForms) gathers the desktop apps I talk and work through into one window, with one taskbar button and a tab per app. Each app keeps running as its own program, signed in as before. The dock places its window inside the tab and crops its title bar, so only the dock's tab bar shows. It was made to hold:

- **Discord, on Serein.** Every Discord account tab runs [Serein](https://github.com/ViceVerse-cz/Serein), a custom Discord client written in Rust, in place of the official Electron app. It uses far less memory and starts quickly. Serein runs one copy at a time, so the dock gives each account its own renamed copy and data folder, and several accounts stay open side by side. `MessengerDock/serein-theme.py` gives Serein the dock's colours and builds the template new accounts start from. Serein is unofficial and not approved by Discord.
- **BlueDial**, my own Bluetooth connector for my phone: calls, texts and contacts from the PC. It docks in the Phone tab and has no taskbar or Alt+Tab entry of its own while docked.
- **Mailspring**, the desktop mail client, in the Mail tab, with a matching dark theme (`MessengerDock/mailspring-theme`, installed by `install-mail.ps1`).
- **Passwords**, a password manager built into the dock. Its vault is a standard encrypted KeePass file (KDBX with Argon2id, through the bundled KeePass engine), so KeePass and KeePassXC can open it too. It stores SSH keys, keeps encrypted backups and password history, clears copied values from the clipboard, and locks when you leave the tab, lock Windows or step away for an hour.

Telegram and a Notes tab (NewsMap's notes) dock the same way.

See `MessengerDock/README.txt` for every feature and the build instructions. Source, build/check scripts, and third-party notices are included. Generated executables and third-party binaries are excluded; obtain any required dependencies separately.

Screenshots, logs, credentials, vault files, unrelated addon copies, and local backups are excluded from this repository.

Black-out keys (monitor privacy)
--------------------------------
Each key toggles a black cover, whichever app has focus:

- Scroll Lock: Messenger Dock
- Home: Stream Wall (mapped to M2 in SteelSeries GG)
- End: Market Wall (M5)
- Page Down: every monitor

Home, End and Page Down are taken system-wide, so they no longer do their usual
jobs in other apps while the helper runs. A cover follows its window when it
moves or resizes, and hides while the window is minimized or closed. Covers stay
up when focus moves or you click elsewhere; everything keeps running underneath,
except the Stream Wall: while a cover is over it (Home, or Page Down) its page
unloads every player, so nothing is decoded or downloaded, and loads them again
at the live edge when the cover lifts, with sound on the tile that had it (a
volume set by hand on a tile is not kept). stream_wall.py reads the cover state
from MonitorPrivacy.status four times a second, pauses its repeated-feed check
meanwhile, and records each change in stream-wall.log.
The helper starts at Windows sign-in and starts uncovered. Start Monitor
Privacy.cmd can launch it manually; duplicate launches are ignored. Rebuild with
MessengerDock\build-privacy.ps1. MonitorPrivacy.status records registration and
cover state; MonitorPrivacy.log records failures. This is a desktop privacy
cover, not a Windows lock or a screen-sharing protection feature.

Messenger Dock chrome uses NewsMap's warm charcoal surfaces, cream text and
terracotta accent. Serein and Mailspring are themed to match; Telegram keeps its own theme.


## Screen Translate

Run **Start Screen Translate.cmd**. Press **Page Up**, drag a rectangle around text on any monitor,
and release to translate. **Esc** cancels. A dark popup appears at the selected region with the source
image and copyable translated text, without a taskbar entry. Drag its header to move it or its lower-right
corner or any edge to resize it; the header and image adapt to smaller windows. **Esc** or **?** dismisses it and leaves the hotkey running; **Settings ? Quit translator** stops it. Page Down toggles every-monitor blackout;
Delete works normally again. Hardware macros that emit Delete should be changed to Page Down too.

**Settings** chooses **Local (Ollama)** or **Claude (signed-in CLI)**, the target language (English by
 default), and models. Settings are saved in `screen-translate.json` (machine-local, ignored by Git).
Local uses Ollama at 127.0.0.1:11434 with `qwen3-vl:2b` by default; install it with
`ollama pull qwen3-vl:2b`. Models must support images. Screenshots stay on this PC in local mode.
Claude uses the installed `claude` CLI and its existing login (`claude auth login`); it sends only
 the selected crop to Anthropic. Temporary crop files are deleted after the request, and CLI session
persistence is disabled. There is no automatic provider fallback. The first local request can take
longer while the model loads. Translation accuracy depends on text clarity and model/language support.

Requires this folder's Python dependencies (`Pillow`) and Tkinter (included with the configured Python).
NewsMap's Desktop panel can also start/stop Screen Translate. `screen-translate-error.log` records startup
failures. NewsMap and Nova check every 30 seconds and restart the helper when missing, including after Quit.
This is controlled by the Screen Translate entry's `keepRunning` flag in `desktop-tools.json`; set it
 to `false` to stop both apps managing it. NewsMap's Desktop panel disables Stop while it is managed.
Closing the popup only dismisses it. The helper does not install a separate Windows startup task.
