"""Every port, every claimed key and every name the helpers find each other by. Look here before taking a new
one, and add it here when you do: tests/test_registry.py fails when two entries collide.

Programs outside this folder that take part (Nova in Desktop\\waifu, NewsMap, the SteelSeries key mappings) are
listed too, since a clash with them is just as real. They cannot import this file; it records what they use.
"""

# Local web servers, all on 127.0.0.1.
PORTS = {
    'nova': 8777,          # Nova's page and API (Desktop\\waifu, "port" in her config.json)
    'stream_wall': 8791,   # stream_wall.py: /wall and the control page
    'market_wall': 8792,   # market_wall.py: /wall and the control page
    'pause_key': 8797,     # media_pause_key.py: the Fill Browser Video add-on waits here (extensions only)
    'video_viewer': 8798,  # bin\video_viewer.exe: the add-on hands a tab's video over here (extensions only)
}

# Mutex names: a helper holds its name while it runs (deskkit.app). The native helpers in rust/ claim the same
# names (rust/src/lib.rs, mod mutex): change a name in both places.
MUTEX = {
    'market_wall': 'Local\\PepsiMarketWall',
    'market_wall_site': 'Local\\PepsiWallSite',
    'market_wall_music': 'Local\\PepsiWallMusic',
    'stream_wall': 'Local\\PepsiStreamWall',
    'market_ticker': 'Local\\PepsiLeftMonitorMarketTape',
    'taskbar_stats': 'Local\\PepsiTaskbarStats',
    'layout_lock': 'Local\\PepsiLeftMonitorLayoutLock',
    'taskbar_buttons': 'Local\\PepsiLeftMonitorTaskbarButtons',
    'pause_key': 'Local\\PepsiPauseMediaKey',
    'nova_mic_button': 'Local\\PepsiNovaMicButton',
    'screen_translate': 'Local\\PepsiScreenTranslate',
    'video_viewer': 'Local\\PepsiVideoViewer',  # bin\video_viewer.exe (Rust only)
    'privacy': 'Local\\Pepsi.MonitorPrivacy',   # MessengerDock/MonitorPrivacy.exe (C#)
}

# Window titles other programs look windows up by. The layout lock (left-monitor.json) and the black-out keys
# find the walls by exactly these, so no other window of ours may carry them.
TITLES = {
    'market_wall': 'Market Wall',
    'market_wall_site': 'Wall Site',
    'market_wall_music': 'Wall Music',
    'stream_wall': 'Stream Wall',
    'video_viewer': 'Video Viewer',
}

# Keys and buttons taken system-wide, and by whom. A key listed here does not reach other programs while its
# owner runs. Nothing in this folder may claim a key that is not listed; add it first.
KEYS = {
    # F14-F17 are on no keyboard. The Stream Deck plugin (rust/src/bin/stream_deck.rs) hands the helpers the same
    # message directly, by window or thread, because key presses from the deck did not always arrive (2026-12-23).
    'Pause': 'media_pause_key (bin exe or .py): play or pause the current media',
    'F14': 'MonitorPrivacy.exe: black out Messenger Dock',
    'F15': 'MonitorPrivacy.exe: black out the Stream Wall',
    'F16': 'MonitorPrivacy.exe: black out the Market Wall',
    'F17': 'MonitorPrivacy.exe: black out every monitor',
    'Scroll Lock': 'screen_translate.py: select a region to translate',
    'Alt+Scroll Lock': 'screen_translate.py: translate the last image again',
    'Alt+Shift+Scroll Lock': 'screen_translate.py: translate the clipboard image, or open the popup to drop one',
    'F24': "Nova: her mic key, claimed only when she runs on the desktop; Mouse Button 5 presses it then",
    'Mouse Button 5': "nova_mic_button (bin exe or .py): Nova's mic on and off, while she runs",
    'Mouse Button 4': "librewolf_mute (bin exe): press Hang up, else Call now, in the Market Wall's calling tool while it shows; else mute the Video Viewer only, or the music window's player when no video has sound and a song plays",
    'Alt+Shift+V': 'Fill Browser Video add-on: video to the Video Viewer, or fill the window (in the browser only)',
}
