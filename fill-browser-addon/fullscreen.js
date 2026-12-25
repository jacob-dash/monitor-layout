(() => {
  // Every way into real fullscreen, on any site, while a fullscreen press means the
  // Video Viewer: a player's own button (known to auto.js or not), Firefox's video
  // controls, a double-click, a key. A video that would go fullscreen goes to the
  // viewer instead, and the browser stays as it was. Pages with no video in what
  // goes fullscreen (games, slides, maps) are left alone.
  if (window.__fillBrowserFullscreen) return;
  window.__fillBrowserFullscreen = true;
  let viewerMode = false;
  try {
    const asked = browser.runtime.sendMessage({type: 'fill-browser-mode'});
    if (asked) asked.then(chosen => { window.__fillBrowserViewerMode = viewerMode = chosen === 'viewer'; }).catch(() => {});
  } catch (e) {}
  try { browser.storage.onChanged.addListener(() => {
    browser.runtime.sendMessage({type: 'fill-browser-mode'}).then(chosen => { window.__fillBrowserViewerMode = viewerMode = chosen === 'viewer'; }, () => {});
  }); } catch (e) {}
  const big = v => { const r = v.getBoundingClientRect(); return r.width > 120 && r.height > 80; };
  const holdsVideo = el => el instanceof Element &&
    (el instanceof HTMLVideoElement ? big(el) : [...el.querySelectorAll('video')].some(big));
  const spot = () => { try { return window.__fillBrowserSpot.begin(); } catch (e) { return null; } };
  const send = () => {
    try { const sent = browser.runtime.sendMessage({type: 'fill-browser-command', command: 'toggle', spot: viewerMode && spot()}); if (sent) sent.catch(() => {}); } catch (e) {}
  };
  // The background script is unloaded when idle, and waking it takes longer than the hand-over does: it is
  // kept up while a video plays in a page that is on screen.
  setInterval(() => {
    if (!viewerMode || document.visibilityState !== 'visible') return;
    if ([...document.querySelectorAll('video')].some(v => !v.paused && !v.ended && big(v))) {
      try { browser.runtime.sendMessage({type: 'fill-browser-awake'}).catch(() => {}); } catch (e) {}
    }
  }, 15000);
  // Stopped before it happens: the page's requestFullscreen is answered here, so the
  // screen does not flash to fullscreen and back.
  try {
    const page = window.wrappedJSObject, proto = Element.prototype.wrappedJSObject;
    for (const name of ['requestFullscreen', 'mozRequestFullScreen']) {
      const original = proto[name];
      if (typeof original !== 'function') continue;
      proto[name] = exportFunction(function (options) {
        const el = this;
        if (viewerMode && holdsVideo(el) && (!navigator.userActivation || navigator.userActivation.isActive)) {
          send();
          return page.Promise.resolve();
        }
        return original.call(el, options);
      }, window);
    }
  } catch (e) {}
  // Whatever got past that (the browser's own video controls, a frame this script
  // does not run in): leave fullscreen at once and hand the video over.
  document.addEventListener('fullscreenchange', () => {
    const el = document.fullscreenElement;
    if (!viewerMode || !holdsVideo(el)) return;
    const pending = document.exitFullscreen();
    if (pending) pending.catch(() => {});
    send();
  });
})();
