(() => {
  // Lets the Pause-key helper (media_pause_key.py) play and pause this page's
  // video directly. The browser's own media-key handling is not used: its idea
  // of the playback state can stick on "playing", and then it only ever pauses.
  // Each frame that has played a video reports its real state to the background
  // script, which passes on the helper's key presses.
  if (window.__fillBrowserMediaKeys) return;
  window.__fillBrowserMediaKeys = true;
  let port = null, dead = false, lastChange = 0;
  const halted = v => v.paused || v.ended;
  const shown = v => {
    const r = v.getBoundingClientRect();
    return v.isConnected && r.width > 120 && r.height > 80;
  };
  const area = v => { const r = v.getBoundingClientRect(); return r.width * r.height; };
  // The video the key acts on: the largest one on screen that is playing, or
  // else the largest one on screen. Hidden and detached players are ignored.
  const main = () => {
    const videos = [...document.querySelectorAll('video')].filter(shown).sort((a, b) => area(b) - area(a));
    return videos.find(v => !halted(v)) || videos[0] || null;
  };
  const describe = () => [...document.querySelectorAll('video')].map(v => {
    const r = v.getBoundingClientRect();
    return `${Math.round(r.width)}x${Math.round(r.height)} ${v.paused ? 'paused' : 'playing'}${v.ended ? ' ended' : ''} ` +
      `${Math.round(v.currentTime)}/${Math.round(v.duration)}s ready=${v.readyState}`;
  }).join('; ');
  const state = () => {
    const v = main();
    return {type: 'state', playing: !!v && !halted(v), visible: document.visibilityState === 'visible', changed: lastChange};
  };
  const post = message => { try { if (port) port.postMessage(message); } catch (e) {} };
  const connect = () => {
    if (port || dead) return;
    try { port = browser.runtime.connect({name: 'fill-browser-media'}); } catch (e) { dead = true; return; }
    port.onMessage.addListener(message => {
      const v = main();
      if (v && message.command === 'play') { const pending = v.play(); if (pending) pending.catch(() => {}); }
      if (v && message.command === 'pause') v.pause();
      post({type: 'log', text: `${message.command} on ${location.hostname}: ${describe() || 'no video'}`});
    });
    // The background script is unloaded when idle; reconnecting wakes it.
    port.onDisconnect.addListener(() => { port = null; setTimeout(() => { if (main()) connect(); }, 1000); });
    post(state());
  };
  // Media events do not bubble; capture them at the document.
  for (const type of ['play', 'playing', 'pause', 'ended', 'emptied']) {
    document.addEventListener(type, event => {
      if (!(event.target instanceof HTMLVideoElement) || !shown(event.target)) return;
      lastChange = Date.now();
      connect(); post(state());
    }, true);
  }
  document.addEventListener('visibilitychange', () => post(state()));
  // Keeps the background script (and its link to the helper) awake while a
  // video page is open, and corrects any state change that raised no event.
  setInterval(() => post(state()), 20000);
  // The add-on may be installed or updated while a video is already open.
  const open = main();
  if (open && (!halted(open) || open.currentTime > 0)) { lastChange = Date.now(); connect(); }
})();
