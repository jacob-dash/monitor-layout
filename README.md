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

Watch mode preserves minimized windows; restore brings them back. The `.cmd` shortcuts provide the same operations and other layout controls. Some shortcuts contain this machine's Python path; update those paths for another installation. Startup registration is local to Windows and is not installed by cloning this repository.

## Market ticker

```powershell
python -m pip install -r requirements.txt
python market_ticker.py
```

Configure symbols and refresh rates in `market-ticker.json`. The ticker uses NewsMap's warm charcoal palette. Stop it with `python market_ticker.py --stop`. Runtime quotes and logs are excluded from Git.

## Browser video

`fill-browser-addon/` contains the Firefox/LibreWolf extension source. It expands supported players inside the existing window and maps their fullscreen controls to that view. Use **Alt+Shift+V** to toggle it. `window-video-userChrome.css` supplies the optional browser chrome styling. The bookmarklet files provide an alternate manual entry point. Pack the extension directory as a ZIP/XPI for installation; generated packages are not tracked.

`test-fill-browser.cjs` runs DOM regression checks with Node.js and `jsdom` installed (`npm install --no-save jsdom@26`).

## T3 theme

Apply the saved palette with T3 Code's CLI:

```powershell
t3 theme set ./newsmap-theme.json --id newsmap
```

## Messenger Dock

See `MessengerDock/README.txt` for features and build instructions. Source, build/check scripts, and third-party notices are included. Generated executables and third-party binaries are excluded; obtain any required dependencies separately.

Screenshots, logs, credentials, vault files, unrelated addon copies, and local backups are excluded from this repository.
