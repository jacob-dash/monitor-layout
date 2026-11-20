# Monitor layout tools

Personal Windows desktop setup: saved portrait-monitor panels, a scrolling market ticker, window-filling browser video, a NewsMap color theme for T3 Code, and Messenger Dock source.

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

Since 2026-11-14 the strip sits in the **main** monitor's taskbar, left of the tray icons and clock, and is click-through: clicks, hovers and right-clicks reach the taskbar beneath it. (The paragraph below predates this where it says right monitor and double-click.)

`pythonw taskbar_stats.py` draws live stats inside the right monitor's taskbar, just left of its clock: CPU, GPU load and temperature, VRAM, RAM, free space per fixed disk, network down/up speed and uptime. It matches the taskbar's shade, never takes focus, and is owned by the taskbar so it stays on top of it and drops behind fullscreen apps with it. Double-click it for Task Manager; stop it with `python taskbar_stats.py --stop`. It reattaches after an Explorer restart. Needs `psutil`; GPU stats need `nvidia-smi`. Failures go to `taskbar-stats-error.log`. Sign-in startup is configured separately on this PC.

## Taskbar and Start menu look

[Windhawk](https://windhawk.net) is installed in portable mode under `%LOCALAPPDATA%\Programs\Windhawk` and started at sign-in with `-tray-only`. Two of its mods carry the look, each with a style file in `start-menu/`; after editing one, run `python start-menu/apply.py` and the change shows at once.

- **Taskbar** (`taskbar-style.json`, "Windows 11 Taskbar Styler"): a solid fill in the ticker's charcoal (`#1b1a18`) with the ticker's top line (`#3a3834`). This is what makes the colour exact. Windows' own transparency effects stay on: with them off, dragging a selection box on the desktop left black patches over the wallpaper. As a fallback, "Show accent colour on Start and taskbar" is on and the dark entries of the accent palette (`HKCU\...\Explorer\Accent\AccentPalette`) hold the same colour; Explorer only reads the palette when it starts. The earlier values are in the local `*-backup-2026-11-14.reg` files (not tracked).
- **Start menu** (`start-menu-style.json`, "Windows 11 Start Menu Styler"): the side-by-side minimal layout (app list on the left, pinned apps on the right), no Recommended area, the account name hidden, charcoal background and border.

`start-menu/install_mod.py <mod>.wh.cpp` compiles a mod from the windhawk-mods repository with Windhawk's bundled compiler and registers it, the same way Windhawk's own window does, for reinstalling or updating a mod without opening it. The all-apps list view is `AllAppsViewMode=2` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Start`.

## Market wall

**Tile layout.** Each tile has a compact header (symbol, chosen name, price, today's change in percent and points), candles in the upper three quarters of the chart with volume bars beneath, a price axis on the right (the last price in a coloured tag, the reference close in a dashed tag, the range's high and low) and the first, middle and last candle times along the bottom. The hover label adds the candle's volume. The range pill appears only while peeking at another range. The movers lists share the column's full height and each row is tinted by the size of its move.

**Strip and movers (2026-11-14).** The wall has three areas. Across the top, a strip: S&P, Nasdaq, Dow and Russell futures, VIX, the 10-year yield, the dollar index, gold, oil and Bitcoin (live, like the tiles), then S&P 100 breadth (members up and down on the day) and the eleven sector funds tinted by their day's move. Down the right, a movers column from Yahoo's market-wide screens: top gainers, top losers and most active. The rest is the chart grid, now twelve larger tiles by default (four columns up to 16 symbols, five up to 20). Breadth, sectors and movers refresh once a minute. The lists are fixed in `market_wall.py` (`STRIP`, `SECTORS`, `SP100`, `SCANS`).

**One view for every tile (2026-11-14).** The wall has a single range, chosen with the buttons on the control page: Intraday shows today in 5-minute candles (a stock's 78 bars unmerged; round-the-clock markets such as crypto are merged down to 96 candles), the others look further back. The percentage on a tile is always today's change, price against the previous close, whatever the chart's range, so it agrees with the ticker strip. Scrolling over a tile is only a temporary look at that one symbol on another range; it returns to the wall's range five seconds after the pointer leaves and is never saved. Where the paragraphs below describe per-tile ranges or a change measured against the range's first price, this replaces them.

The wall is its own borderless window (WebView2 through the `pywebview` package), not an Edge app window: a browser's title bar keeps being drawn even where a window clip removes it, which left a strip over Messenger Dock. In `left-monitor.json` both walls carry `"topmost": true`: Messenger Dock's embedded apps (Discord and the other Electron clients) paint about ten pixels past the edge the dock clips them to, and keeping the walls always on top hides that overspill without any flicker when focus changes. The cost is that an ordinary window dragged over a wall goes behind it.

**Live prices.** The server holds two streaming connections and pushes every price it hears to the wall at once (server-sent events at `/api/stream`); the price, the change and the newest candle update in place. Crypto pairs quoted in USD come trade by trade from Coinbase's public feed. Everything else comes from Yahoo's streaming feed, which sends a new price every second or so while a market is open. That is not a broker's consolidated tape: matching TradeStation or E*TRADE tick for tick needs their API with your own account credentials. The 30-second chart fetch only refreshes candle history.

Every tile carries a pill naming its time frame ("1 day", "3 months", "All time"), which turns accent-coloured while the wheel is changing it. Moving the mouse over a chart draws a hairline on the candle under the pointer and labels it with its time or date, its close and its high and low.

On the wall itself, the mouse wheel zooms time for the tile under the pointer only (down for a longer range, up for a shorter one: 1D, 5D, 1M, 3M, 6M, 1Y, 2Y, 5Y, 10Y, MAX; the control page's range buttons reset every tile to one range). Clicking a tile does nothing; the wall has no enlarged view.

The right monitor has no taskbar: `"hide_taskbars"` in `left-monitor.json` lists monitor rectangles whose taskbar the layout lock keeps hidden, so the Market Wall (top-left), Messenger Dock (bottom-left) and the Stream Wall (right half) use the full 2160 pixels. Unlocking the layout shows the taskbar again, as does `python screen_layout.py show-taskbars`. Windows still reserves that strip, so only pinned windows reach into it.

`pythonw market_wall.py` shows live price tiles with charts in the top-left quarter of the right monitor, above Messenger Dock (which takes the bottom-left quarter). It is built like the stream wall: a local server on `http://localhost:8792` serving `/wall` (the tiles, opened as a title-bar-less Edge app window pinned by the `Market Wall` entry in `left-monitor.json`) and `/` (the control page). The wall itself has no controls: the control page is the Markets tab of NewsMap's Desktop panel (NewsMap serves it under `/marketwall`), or `http://localhost:8792` directly.

Each tile shows the symbol, price, percentage change against the dashed start line (yesterday's close on 1D, the first price of the range otherwise) and a candlestick chart of up to 44 candles; a filled dot beside the symbol means its market is open. The grid arranges itself: four columns up to 16 symbols, five up to 20, six up to 24. The control page searches companies, ETFs, indices, futures, crypto and currencies, adds up to twenty-four symbols, reorders them by dragging and switches the range (1D to 5Y) for the whole wall. Prices come from Yahoo's public chart feed, refreshed every 30 seconds on 1D; a tile marked "Delayed" is showing its last good numbers. Choices are saved in `market-wall-state.json`. Streaming needs the `websocket-client` package. Stop it with `python market_wall.py --stop`. It is not started at sign-in.

## Stream wall

Since 2026-11-14 the wall is its own borderless window (WebView2 through `pywebview`, like the market wall) rather than an Edge app window, so there is no title bar to trim and no separate browser profile; where the text below mentions Edge, its profile folder or `trim_top`, that describes the earlier setup. Closing the window stops the program.

`pythonw stream_wall.py` runs a self-hosted multi-stream viewer. It serves two local pages on `http://localhost:8791`: `/wall`, a 2×4 grid of up to eight live streams, and `/`, the control page. The wall opens as an Edge app window with its own signed-out profile (kept in `%LOCALAPPDATA%\PepsiStreamWall`), and the layout lock tiles it into the right half of the right monitor through the `Stream Wall` entry in `left-monitor.json`.

On the control page, paste a YouTube, Twitch or Kick link, or type words to search live YouTube streams, then click a result to drop it into a slot. Slots can be swapped by dragging, reloaded, removed, and one at a time given sound. "Focus + 4" shows slot 1 large with four below. Choices are saved in `stream-wall-state.json`.

The wall window has no taskbar button (`hide_taskbar_button` on its layout entry, kept by `screen_layout.py watch-taskbar`).

**NewsMap integration.** `desktop-tools.json` lists this folder's helpers (Stream Wall, layout lock, Pause key, taskbar stats, market ticker, privacy cover, Messenger Dock) for NewsMap's Desktop panel; NewsMap finds the folder through `DESKTOP_DIR` in its own `.env`. From that panel the helpers can be started and stopped, and the control page is shown under NewsMap's `/streamwall`. While NewsMap is running it also chooses replacement streams: the wall offers its live candidates at `/api/pending`, waits up to 45 seconds, and NewsMap's small model answers with the most meaningful ones (the Anthropic key stays in NewsMap's `.env`; this folder never sees it). Without an answer the wall fills the slot with the most-watched stream that names the topic.

**Never show.** The control page keeps a list of channel names and title phrases that must never appear (the circle-and-slash button on a slot adds its channel; phrases can also be typed in). Matching streams leave the wall at once and are skipped by the finder, the picker and the found list.

**Where each stream is from.** Every tile carries a small label in its top-left corner with the place the footage comes from ("Paris, France", "Spain"). NewsMap's small model works it out from the channel and title: together with the pick when it chooses a stream, or in one short call for streams that arrived another way. The label is left off when the title names no place, and none appear while NewsMap is not running.

**Repeated feeds.** News outlets often carry the same camera feed under different titles, so the wall compares what its tiles actually show. Every five minutes, and half a minute after a stream changes, it photographs its own window once a second for two minutes, reduces each tile to a small brightness pattern (centre only, so logos and tickers do not count) and looks for pairs whose patterns match at some time offset up to 45 seconds. Of a matching set it keeps a stream you added by hand, or else the one running furthest ahead, and takes the others off for two hours so the finder brings in something different. The check needs `numpy` and Pillow.

The wall has no title bar, gaps or black bars: the layout entry's `trim_top` pushes Edge's 45-pixel title bar above the tile, and each player is sized 16:9 to cover its tile (a few pixels are cropped). The wall has no controls of its own: the control page is the Stream Wall tab of NewsMap's Desktop panel, or `http://localhost:8791` directly. Every stream starts muted, and each start of the wall is silent until a slot is given sound.

With "Auto" on (the default), the server searches the saved topics every five minutes, fills empty slots with the most-watched live streams whose title or channel names the topic (one per channel), and replaces automatic streams that have ended. Streams added by hand are never replaced, and removed ones are not picked again. The server only listens on this PC and rejects requests from other sites. Streams still come from the platforms' own embedded players; search reads YouTube's results page and may need updating if YouTube changes it. Stop everything with `python stream_wall.py --stop`. No extra packages are needed. It is not started at sign-in.

## Browser video

`fill-browser-addon/` contains the Firefox/LibreWolf extension source. It expands supported players inside the existing window and maps their fullscreen controls to that view. Use **Alt+Shift+V** to toggle it. `window-video-userChrome.css` supplies the optional browser chrome styling. The bookmarklet files provide an alternate manual entry point. Pack the extension directory as a ZIP/XPI for installation; generated packages are not tracked.

`test-fill-browser.cjs` runs DOM regression checks with Node.js and `jsdom` installed (`npm install --no-save jsdom@26`).

## Global Pause key

Run `pythonw media_pause_key.py` to make the physical **Pause** key toggle Windows' current media session, including background browser playback. It does not move focus. If several apps are playing, Windows chooses the current media session. Players must support Windows media controls; the helper does not control arbitrary unsupported web players. The helper registers one global hotkey, ignores key repeats, and prevents duplicate instances. Its local `.status` file confirms registration and `.log` reports startup errors. Sign-in startup is configured separately on this PC.

## T3 theme

Apply the saved palette with T3 Code's CLI:

```powershell
t3 theme set ./newsmap-theme.json --id newsmap
```

## Messenger Dock

See `MessengerDock/README.txt` for features and build instructions. Source, build/check scripts, and third-party notices are included. Generated executables and third-party binaries are excluded; obtain any required dependencies separately.

Screenshots, logs, credentials, vault files, unrelated addon copies, and local backups are excluded from this repository.

Black-out keys (monitor privacy)
--------------------------------
Each key toggles a black cover, whichever app has focus:

- Scroll Lock: Messenger Dock
- Home: Stream Wall (mapped to M2 in SteelSeries GG)
- End: Market Wall (M5)
- Delete: every monitor (M4)

Home, End and Delete are taken system-wide, so they no longer do their usual
jobs in other apps while the helper runs. A cover follows its window when it
moves or resizes, and hides while the window is minimized or closed. Covers stay
up when focus moves or you click elsewhere; everything keeps running underneath.
The helper starts at Windows sign-in and starts uncovered. Start Monitor
Privacy.cmd can launch it manually; duplicate launches are ignored. Rebuild with
MessengerDock\build-privacy.ps1. MonitorPrivacy.status records registration and
cover state; MonitorPrivacy.log records failures. This is a desktop privacy
cover, not a Windows lock or a screen-sharing protection feature.

Messenger Dock chrome uses NewsMap's warm charcoal surfaces, cream text and
terracotta accent. Embedded Discord and Telegram retain their own app themes.
