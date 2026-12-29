# Monitor Layout

> **Personal project.** This repository is just how I manage my own three-monitor Windows desktop. It is tuned to my hardware, my apps and my habits, it is not a product, and it is not meant for anyone else to install. It is public-safe by design (no credentials, logs, vaults or personal files are tracked), but expect hard-coded positions, paths and app choices that only make sense on my PC.

![My desktop, November 2026. Browser, T3 Code, terminal and Messenger Dock are blurred.](docs/desktop.png)

<sub>Live capture from 2026-11-29. Browser, T3 Code, terminal and Messenger Dock windows are blurred for privacy.</sub>

## The layout at a glance

| Monitor | What lives there |
| --- | --- |
| **Left** (portrait, 2160 × 3840) | Video slot (LibreWolf / Video Viewer) on top → **T3 Code** → **NewsMap** → scrolling **market ticker** along the bottom |
| **Main** (3840 × 2160) | Free working space, with **taskbar stats** (CPU, GPU, RAM, disk, network) built into the taskbar |
| **Right** (3840 × 2160, no taskbar) | **Market Wall** (top-left quarter) · **Messenger Dock** (bottom-left quarter) · **Stream Wall** (right half, 2 × 4 live streams) |

A layout lock keeps every panel where it belongs, hides their taskbar buttons and puts them back if they get minimized or moved.

## What's in here

| Piece | What it does | Start / stop |
| --- | --- | --- |
| [Layout lock](#layout) | Saves and enforces window positions from `left-monitor.json` | `Lock layout.cmd` / `Unlock layout.cmd` |
| [Market ticker](#market-ticker) | Scrolling crypto and stock prices on the left monitor | `Start/Stop market ticker.cmd` |
| [Taskbar stats](#taskbar-stats) | Live system stats inside the main taskbar | `Start/Stop taskbar stats.cmd` |
| [Market Wall](#market-wall) | Live price tiles, futures strip, sector heat and movers | `Start/Stop market wall.cmd` |
| [Stream Wall](#stream-wall) | Eight self-curated live streams with auto-finding | `Start/Stop stream wall.cmd` |
| [Messenger Dock](#messenger-dock) | Discord, Telegram, phone, mail, notes and passwords in one window | `Start Messenger Dock.cmd` |
| [Black-out keys](#black-out-keys) | One key blacks out a panel or every monitor | `Start Monitor Privacy.cmd` |
| [Screen Translate](#screen-translate) | Scroll Lock, drag a box and translate any text on screen | `Start Screen Translate.cmd` |
| [Browser video](#browser-video) | Fills the window or hands video to a native player | Firefox / LibreWolf add-on |
| [Hotkeys](#hotkeys) | Pause key for browser video, Mouse 5 for Nova's mic | run at sign-in |
| [Look and feel](#look-and-feel) | Charcoal taskbar and Start menu, T3 Code theme | Windhawk, `t3 theme` |

Most helpers start at sign-in from shortcuts in the Startup folder and can also be started and stopped from **NewsMap's Desktop panel** (driven by `desktop-tools.json`).

## Quick start

```powershell
python -m pip install -r requirements.txt
python screen_layout.py capture        # save where the windows are now
bin\layout_lock.exe watch              # or: python screen_layout.py watch
Check.cmd                              # compile, lint and test everything
```

The `.cmd` files find Python through `_python.cmd` (`PEPSI_PYTHON` if set, else Anaconda in the user folder, else `python` on PATH).

---

## Layout

`left-monitor.json` stores each panel's executable, window class and physical pixel bounds, plus monitors whose taskbar should stay hidden (`hide_taskbars`). It holds full paths on this machine, so it is not in the repo: capture it on each machine (`Save current layout.cmd`).

```powershell
python screen_layout.py capture
bin\layout_lock.exe restore     # or: python screen_layout.py restore
bin\layout_lock.exe watch       # or: python screen_layout.py watch
```

- `restore_minimized: true` brings panels back automatically when minimized; `restore` always does.
- Both walls are `topmost` so Messenger Dock's embedded apps can't paint over them.
- Unlocking the layout (or `python screen_layout.py show-taskbars`) shows the right monitor's taskbar again.

## Market ticker

Scrolling prices along the bottom of the left monitor, in NewsMap's warm charcoal palette. Symbols and refresh rates are set in `market-ticker.json` (crypto every 5 s, stocks every 30 s).

## Taskbar stats

CPU, GPU load and temperature, VRAM, RAM, free disk space, network speed and uptime, drawn inside the main monitor's taskbar left of the clock. It matches the taskbar's shade, never takes focus, lets every click through, and reattaches after an Explorer restart. Needs `psutil`; GPU stats need `nvidia-smi`.

## Market Wall

A local server on `http://localhost:8792` and a borderless WebView2 window in the right monitor's top-left quarter.

- **Strip.** Index futures, VIX, 10-year yield, dollar, gold, oil and Bitcoin, then S&P 100 breadth and the eleven sector funds as a heat row.
- **Tiles.** Up to 24 candle charts with volume, a price axis, and a hover crosshair. One shared range from 6H to MAX; scroll on a tile to peek at another range. Right-click a tile to search for a company, fund or coin by name or ticker and put it in that tile's place. Drag a tile onto another one and the two swap places; Escape, or letting go anywhere else, changes nothing.
- **Movers.** Yahoo's top gainers, losers and most active, each scrolling on its own.
- **Live.** Crypto ticks from Coinbase, stocks from Yahoo's streaming feed, the VIX, 10-year and dollar from CNBC, pushed to the page over server-sent events. Free futures quotes are ten minutes late by the exchanges' rules, so a future's price (its label marked ≈) is OANDA's live price plus the gap measured against the late one (`deskkit/livequotes.py`); with no live price it is dimmed. `/api/feeds` lists each one's source, age and error. While the stock market is shut, a tile names the last overnight, pre-market or after-hours trade beside the close.
- **Nova.** The heart in the strip shows my voice assistant's state; click it to put her page where the charts are, and again for the charts.
- **Status.** The pulse button shows my status page in the tiles' place.
- **Site button.** Swaps one chosen web site in over the charts (my CRM's calling screen, `https://crm.spherein.space/#leads`), kept in its own window and profile so calls survive wall restarts. Its optional layout width (1200 for the CRM, which is laid out for the tile area) sets how far the page is zoomed out; empty means 1440.
- **Music button.** Shows my self-hosted music player over the charts in a window of its own. It keeps playing behind the charts; the button is green while a song plays and names it, and a right-click plays or pauses.

The control page is the Markets tab in NewsMap (or `http://localhost:8792`). Choices are saved in `market-wall-state.json`.

<details>
<summary>Range and candle details</summary>

Every range draws at most 48 candles (`DAY_CANDLES`, `LONG_CANDLES`): a stock's day is 39 ten-minute candles, crypto's 48 half-hour ones, 6H is 36 ten-minute candles and 12H is 48 quarter-hour ones. 6H and 12H reach back over nights and weekends for stocks. The percentage on a tile is always today's change against the previous close, whatever the range. Chart history refreshes every 30 s on intraday ranges; breadth and sectors follow the streamed trades, the movers refresh every 30 s. Lists are fixed in `market_wall.py` (`STRIP`, `SECTORS`, `SP100`, `SCANS`).
</details>

## Stream Wall

A self-hosted 2 × 4 grid of live streams on `http://localhost:8791`, in a borderless window over the right half of the right monitor.

- Paste a YouTube, Twitch or Kick link or search live YouTube; drag to swap, click to give one tile sound. "Focus + 4" makes slot 1 large.
- **Auto mode** searches saved topics every five minutes and fills empty slots with the most-watched matching streams. NewsMap's small model picks the most meaningful candidates and labels where each feed is from.
- **Never show** keeps listed channels and phrases off the wall for good.
- **Repeated feeds.** The wall compares tile brightness patterns over time and drops duplicates of the same camera feed.
- **Low-memory playback.** YouTube plays through a bundled HLS.js player at 480p by default (360p to 1080p available) instead of a full embed per tile, with `yt-dlp` resolving the feeds.

<details>
<summary>Playback and proxy details</summary>

Feed lookup runs `yt-dlp` in short-lived child processes (at most two at once) with a bounded cache. The local proxy streams without transcoding, recording or caching, only to the Google video CDN, and trims large DVR playlists to twelve current segments. HLS buffers keep 5 s behind and target 10 s ahead. HLS.js 1.7.4 is vendored in `stream-wall/hls.js` (SHA-256 `cfc70cc9e9fc63d071919e087670abc760c8fd1bc889b88588026e4d22193bbe`) with its license. `/api/player-status` reports each player's mode, resolution and buffer. The server only listens on this PC and rejects cross-site requests.
</details>

## Messenger Dock

`MessengerDock/` (C# WinForms) gathers the apps I talk and work through into one window with one taskbar button. Each app keeps running as its own program; the dock crops its title bar and shows only a tab.

- **Discord, on [Serein](https://github.com/ViceVerse-cz/Serein).** A lightweight Rust Discord client, one renamed copy per account so several stay open side by side. (Unofficial; not approved by Discord.)
- **Phone.** BlueDial, my Bluetooth bridge for calls, texts and contacts.
- **Mail.** Mailspring with a matching dark theme (`install-mail.ps1`).
- **Passwords.** A built-in manager on a standard KeePass (KDBX, Argon2id) vault, with SSH keys, encrypted backups, password history, clipboard clearing and auto-lock.
- **Telegram** and **Notes** dock the same way.

See `MessengerDock/README.txt` for every feature and build steps. Binaries and third-party executables are not tracked.

## Black-out keys

`MonitorPrivacy.exe` toggles a black cover over one area, whatever has focus. The keys are on the Stream Deck (F14-F17, on no keyboard, also work), so nothing on the keyboard is taken:

| Stream Deck key | Covers |
| --- | --- |
| Hide dock (F14) | Messenger Dock |
| Hide streams (F15) | Stream Wall (also unloads every player until lifted) |
| Hide wall (F16) | Market Wall (the site window steps off screen too) |
| Hide all (F17) | Every monitor |

Covers follow their window, stay up when focus moves, and start lifted at sign-in. Each cover shows one dim line naming the key that lifts it, so a covered panel is not mistaken for an app that stopped drawing. Several can be on at once: they keep one fixed order, every monitor in front, and lifting one leaves the others up; `MessengerDock\MonitorPrivacy.status` says which covers are on. It is a privacy cover, not a lock screen. Rebuild with `MessengerDock\build-privacy.ps1`; `MessengerDock\check-privacy.ps1` checks the order with windows on a desktop that is never shown.

## Screen Translate

Press **Scroll Lock**, drag a rectangle around text on any monitor, and release. A popup shows the crop and copyable translated text. **Settings** switches between **local Ollama** (`qwen3-vl:2b` by default; nothing leaves the PC) and the **signed-in Claude CLI** (only the crop is sent). NewsMap and Nova keep it running unless `keepRunning` is set to `false` in `desktop-tools.json`.

## Browser video

`fill-browser-addon/` is a Firefox / LibreWolf extension (**Alt+Shift+V**) that turns a page's fullscreen button into "fill this window". In Firefox it can instead hand the video to **Video Viewer** (`bin\video_viewer.exe`, an mpv-based frameless player in the left monitor's top slot), then return the page to where the viewer got to. For YouTube and Twitch the viewer runs `yt-dlp` while the video still plays in the page, so its player is ready sooner. From the press until then the slot shows a live copy of the video in the Firefox window (a DWM thumbnail, up in about 10–100 ms) while the page plays on with its sound; a control bar like the player's own works the page's video meanwhile (`rust/src/viewer_bar.rs`). `window-video-userChrome.css` hides browser chrome; `test-fill-browser.cjs` runs DOM regression checks with `jsdom`. See `fill-browser-addon/INSTALL.txt`.

## Hotkeys

- **Pause key** plays or pauses the video being watched, without moving focus: a video up in the Video Viewer first (playing, paused or stopped on its last picture), otherwise video in LibreWolf only (through the add-on when possible, else LibreWolf's media session).
- **Print Screen** is Flameshot's own key: it runs from sign-in and takes it itself.
- **Mouse Button 4** mutes and unmutes the Video Viewer only, also while its video is paused; with no video sounding and a song playing on the wall, it mutes the song instead. While the Market Wall shows its calling tool, a press instead clicks the page's call button and leaves the viewer's sound alone: the CRM's **Call** (`#call-btn`, which hands the number to the phone app), or on another tool its **Hang up** during a call or **Call now** otherwise. With no such button to press (the CRM while it is on a call, or another page) it mutes as usual. Modifier keys always pass through.
- **Mouse Button 5** toggles Nova's listening while her page is up on the Market Wall, like the Stream Deck's Nova key, and is a normal Forward button when it isn't. Modifier keys always pass through.

## Stream Deck

`stream-deck/` is a plugin for the Stream Deck app, with its program in `rust/src/bin/stream_deck.rs` (about 3 MB). The top right key gives the wall's view, and a video in the Video Viewer, the whole wall (**FULL**) or only the chart tiles' place (**WINDOWED**); it reads what a press does. One key goes on to the wall's next view (charts, Nova, status, OBS, the site, music, Exodus) and shows which is up; quick presses and turns are followed as fast as they come, except that a closed app is only started once the turning stops. Another goes through Messenger Dock's open tabs the same way, and News swaps NewsMap between the map and the anime calendar. Two keys show how busy the processor and graphics card are and how full the memory and video memory (a press opens Task Manager). One key covers Messenger Dock, then the Market Wall too, then shows both; the last covers every monitor. All eight fit one page. Its dials are volume, Claude's weekly limits (from the left strip's own check; touch it for when they reset), the video or song that is playing, and Nova's microphone; tapping one on the touch strip is the same as pressing it. It works through the panels' own local links and window messages, never simulated keys. `stream-deck\install.ps1` builds it, installs it and restarts the app; `stream-deck/build.py` makes the pictures and manifest; `stream_deck.exe --probe` prints what it sees. Failures go to `stream-deck.log`.

## Look and feel

- **Taskbar and Start menu.** [Windhawk](https://windhawk.net) mods styled from `start-menu/*.json`: solid charcoal (`#1b1a18`), minimal side-by-side Start menu, no Recommended area. Apply edits with `python start-menu/apply.py`.
- **T3 Code theme.** `t3 theme set ./newsmap-theme.json --id newsmap`
- Messenger Dock, Serein and Mailspring share NewsMap's charcoal, cream and terracotta palette.

---

## Under the hood

**`deskkit/`** is the shared, standard-library-only Python core: one-copy mutexes and error files (`app`), the local-only web server (`localserver`), borderless WebView windows (`wallwindow`), cover detection (`win`), browser-like fetching (`net`), atomic JSON state (`store`) and **`registry`**, the single list of every port, hotkey, mutex and window title. Check the registry before claiming a new port or key.

**Native helpers.** The always-running helpers (layout lock, taskbar button hider, taskbar stats, Pause key, Nova mic button, Video Viewer) have small Rust builds in `bin\`, built from `rust/` with `rust\build.ps1`. Each uses 1–3 MB instead of 10–30 MB. They share names, files and logs with their Python twins, which stay as the reference and fallback. `bin\` is not tracked; build after a fresh clone.

**Checks.** `Check.cmd` (or `python tools/check.py`) compiles, lints with pyflakes, runs `python -m unittest discover tests` and parses the page scripts in a few seconds, touching nothing that's running. The same runs in CI on every push. `python tools/preview_wall.py out.png` photographs a wall page off screen before a restart.

**Working here.** Commit before and after each piece of work, and give parallel work its own git worktree (`git worktree add ../Pepsi-<topic> -b <topic>`).

**Not tracked.** `.gitignore` is an allowlist: only source and deliberate config are published. Screenshots (except `docs/`), logs, state files, vaults, keys, `.env` files, packaged add-ons and local backups stay on this PC.
