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

`pythonw taskbar_stats.py` draws live stats inside the right monitor's taskbar, just left of its clock: CPU, GPU load and temperature, VRAM, RAM, free space per fixed disk, network down/up speed and uptime. It matches the taskbar's shade, never takes focus, and is owned by the taskbar so it stays on top of it and drops behind fullscreen apps with it. Double-click it for Task Manager; stop it with `python taskbar_stats.py --stop`. It reattaches after an Explorer restart. Needs `psutil`; GPU stats need `nvidia-smi`. Failures go to `taskbar-stats-error.log`. Sign-in startup is configured separately on this PC.

## Stream wall

`pythonw stream_wall.py` runs a self-hosted multi-stream viewer. It serves two local pages on `http://localhost:8791`: `/wall`, a 2×4 grid of up to eight live streams, and `/`, the control page. The wall opens as an Edge app window with its own signed-out profile (kept in `%LOCALAPPDATA%\PepsiStreamWall`), and the layout lock tiles it into the right half of the right monitor through the `Stream Wall` entry in `left-monitor.json`.

On the control page, paste a YouTube, Twitch or Kick link, or type words to search live YouTube streams, then click a result to drop it into a slot. Slots can be swapped by dragging, reloaded, removed, and one at a time given sound. "Focus + 4" shows slot 1 large with four below. Choices are saved in `stream-wall-state.json`.

The wall window has no taskbar button (`hide_taskbar_button` on its layout entry, kept by `screen_layout.py watch-taskbar`).

**NewsMap integration.** `desktop-tools.json` lists this folder's helpers (Stream Wall, layout lock, Pause key, taskbar stats, market ticker, privacy cover, Messenger Dock) for NewsMap's Desktop panel; NewsMap finds the folder through `DESKTOP_DIR` in its own `.env`. From that panel the helpers can be started and stopped, and the control page is shown under NewsMap's `/streamwall`. While NewsMap is running it also chooses replacement streams: the wall offers its live candidates at `/api/pending`, waits up to 45 seconds, and NewsMap's small model answers with the most meaningful ones (the Anthropic key stays in NewsMap's `.env`; this folder never sees it). Without an answer the wall fills the slot with the most-watched stream that names the topic.

**Repeated feeds.** News outlets often carry the same camera feed under different titles, so the wall compares what its tiles actually show. Every five minutes, and half a minute after a stream changes, it photographs its own window once a second for two minutes, reduces each tile to a small brightness pattern (centre only, so logos and tickers do not count) and looks for pairs whose patterns match at some time offset up to 45 seconds. Of a matching set it keeps a stream you added by hand, or else the one running furthest ahead, and takes the others off for two hours so the finder brings in something different. The check pauses while the picker panel is open and needs `numpy` and Pillow.

The wall has no title bar, gaps or black bars: the layout entry's `trim_top` pushes Edge's 45-pixel title bar above the tile, and each player is sized 16:9 to cover its tile (a few pixels are cropped). The orange tab on the wall's right edge slides the same control page over the wall as a stream picker. Every stream starts muted, and each start of the wall is silent until a slot is given sound.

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

Scroll Lock monitor privacy
---------------------------
Press Scroll Lock to cover only Messenger Dock in black. The rest of the
monitor and taskbar stay visible. The cover follows the dock when it moves or
resizes, and hides while the dock is minimized or closed. Press Scroll Lock again to reveal it. The cover stays up when focus
moves or you click elsewhere. Chats and other apps continue running underneath.
The helper starts at Windows sign-in and starts uncovered. Start Monitor
Privacy.cmd can launch it manually; duplicate launches are ignored. Rebuild with
MessengerDock\build-privacy.ps1. MonitorPrivacy.status records registration and
cover state; MonitorPrivacy.log records failures. This is a desktop privacy
cover, not a Windows lock or a screen-sharing protection feature.

Messenger Dock chrome uses NewsMap's warm charcoal surfaces, cream text and
terracotta accent. Embedded Discord and Telegram retain their own app themes.
