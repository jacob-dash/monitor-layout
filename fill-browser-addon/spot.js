(() => {
  // Where this frame's video is on the screen, for the Video Viewer: at a fullscreen press it shows the
  // browser's own live picture, cut to the video, until its player has the stream open. Known here at the
  // press itself, so nothing has to be asked first.
  if (window.__fillBrowserSpot) return;
  const box = v => v.getBoundingClientRect();
  const big = v => { const r = box(v); return v.isConnected && r.width > 120 && r.height > 80; };
  const area = v => { const r = box(v); return r.width * r.height; };
  const main = () => {
    const videos = [...document.querySelectorAll('video')].filter(big).sort((a, b) => area(b) - area(a));
    return videos.find(v => !v.paused && !v.ended) || videos[0] || null;
  };
  // A player in a frame of the page can be scrolled half out of sight without the frame knowing: the browser says
  // which part of the frame's window can be seen, so the black does not reach over the toolbar.
  // Asked for from the moment a video plays, so it is known at a press.
  const parts = new WeakMap(), framed = window !== window.top;
  const observer = framed && window.IntersectionObserver ? new IntersectionObserver(entries => {
    // All of it in sight: nothing to cut, whatever size it has by the next press.
    for (const {target, intersectionRatio, intersectionRect: e} of entries) parts.set(target, intersectionRatio >= 1 ? [-Infinity, -Infinity, Infinity, Infinity] : [e.left, e.top, e.right, e.bottom]);
    if (shown && entries.some(entry => entry.target === shown)) look();
  }, {threshold: Array.from({length: 101}, (_, i) => i / 100)}) : null;
  const sight = v => { if (observer) { observer.unobserve(v); observer.observe(v); } };
  if (observer) document.addEventListener('playing', event => { if (event.target instanceof HTMLVideoElement) sight(event.target); }, true);
  // {picture, seen, cover}: the whole picture, the part inside the page's window, and all the page gives the video
  // there (black bars included), which the viewer blacks out on the screen; each [left, top, width, height] in
  // screen pixels. Null when there is none to show.
  const measure = v => {
    if (!v || !v.videoWidth || document.visibilityState !== 'visible') return null;
    const r = box(v), fit = getComputedStyle(v).objectFit;
    let {left, top, width, height} = r;
    if (fit === 'contain' || fit === 'scale-down') {
      // The black bars around the picture are not part of it.
      const scale = Math.min(width / v.videoWidth, height / v.videoHeight);
      left += (width - v.videoWidth * scale) / 2; width = v.videoWidth * scale;
      top += (height - v.videoHeight * scale) / 2; height = v.videoHeight * scale;
    }
    const x = Math.max(0, left), y = Math.max(0, top);
    const w = Math.min(innerWidth, left + width) - x, h = Math.min(innerHeight, top + height) - y;
    if (w * h < 0.3 * width * height) return null; // mostly scrolled away
    const scale = devicePixelRatio, at = (a, b, c, d) => [(mozInnerScreenX + a) * scale, (mozInnerScreenY + b) * scale, c * scale, d * scale];
    const part = parts.get(v);
    // Not known yet: nothing is covered until it is.
    if (framed && !part) return {picture: at(left, top, width, height), seen: at(x, y, w, h)};
    const [cl, ct, cr, cb] = part || [0, 0, innerWidth, innerHeight];
    const cx = Math.max(cl, r.left), cy = Math.max(ct, r.top);
    const cover = at(cx, cy, Math.max(0, Math.min(cr, r.left + r.width) - cx), Math.max(0, Math.min(cb, r.top + r.height) - cy));
    return {picture: at(left, top, width, height), seen: at(x, y, w, h), cover};
  };
  // The player's controls and titles over the picture are not wanted in the viewer: unseen for as long as it
  // shows the page. Subtitles stay.
  let hidden = new Map(), timer = 0, shown = null, last = '', ends = 0, popOut = '';
  const words = /caption|subtitle|cue|libass|jassub/i;
  const clean = v => {
    const r = box(v);
    for (let i = 1; i < 12; i++) for (let j = 1; j < 12; j++) {
      for (const el of document.elementsFromPoint(r.left + r.width * i / 12, r.top + r.height * j / 12)) {
        if (el === v || el.contains(v)) break;
        if (hidden.has(el) || el.hasAttribute('data-fill-browser-cover')) continue;
        if (words.test(el.id + ' ' + el.getAttribute('class')) || el.querySelector('[class*="caption" i],[class*="subtitle" i],[id*="caption" i],[id*="subtitle" i]')) continue;
        hidden.set(el, [el.style.getPropertyValue('opacity'), el.style.getPropertyPriority('opacity'),
          el.style.getPropertyValue('transition'), el.style.getPropertyPriority('transition')]);
        el.style.setProperty('transition', 'none', 'important');
        el.style.setProperty('opacity', '0', 'important');
      }
    }
  };
  const look = () => {
    if (!shown) return;
    if (Date.now() > ends || !shown.isConnected) { tell(null); end(); return; }
    const now = measure(shown), text = JSON.stringify(now), stands = page(shown);
    if (text !== last || (now && strayed(stands))) { last = text; told = {...stands, at: Date.now()}; tell(now && {...now, page: stands}); }
    return now;
  };
  // The black over the page goes with what it covers, and at once when another tab comes in front.
  const watched = [[window, 'scroll'], [window, 'resize'], [document, 'visibilitychange'], [window, 'pagehide']];
  const moved = event => { if (event.type === 'pagehide') tell(null); else look(); };
  const end = () => {
    clearInterval(timer); timer = 0;
    for (const [where, what] of watched) where.removeEventListener(what, moved, true);
    if (shown && popOut === null) shown.removeAttribute('disablepictureinpicture');
    shown = null;
    for (const [el, was] of hidden) {
      el.style.setProperty('opacity', was[0], was[1]);
      el.style.setProperty('transition', was[2], was[3]);
    }
    hidden = new Map();
  };
  // Firefox looks again at whether to draw that button only when the video changes size: by a pixel, for a moment.
  const nudge = v => {
    const was = [v.style.getPropertyValue('height'), v.style.getPropertyPriority('height')];
    v.style.setProperty('height', (parseFloat(getComputedStyle(v).height) - 1) + 'px', 'important');
    requestAnimationFrame(() => requestAnimationFrame(() => v.style.setProperty('height', was[0], was[1])));
  };
  // How the video stands, for the bar the viewer shows over this picture.
  const page = v => ({time: v.currentTime || 0, duration: Number.isFinite(v.duration) ? v.duration : 0, rate: v.playbackRate || 1,
    paused: v.paused || v.ended, muted: v.muted, volume: Math.round(v.volume * 100)});
  // Whether the viewer, counting on from what it was last told, has that wrong now.
  let told = null;
  const strayed = now => !told || ['duration', 'rate', 'paused', 'muted', 'volume'].some(key => now[key] !== told[key]) ||
    Math.abs(told.time + (told.paused ? 0 : (Date.now() - told.at) / 1000 * told.rate) - now.time) > 0.7;
  const tell = spot => {
    try { const sent = browser.runtime.sendMessage({type: 'fill-browser-spot', spot}); if (sent) sent.catch(() => {}); } catch (e) {}
  };
  window.__fillBrowserSpot = {
    // At a press: where the video is now. What it says is kept up to date until end() (the page scrolled, the
    // window moved, another tab in front).
    begin(video) {
      const v = video || main(), spot = measure(v);
      if (!spot) return null;
      if (shown) end();
      // Firefox's own "Pop out this video" button is drawn over the picture too.
      popOut = v.getAttribute('disablepictureinpicture');
      v.setAttribute('disablepictureinpicture', '');
      nudge(v);
      told = {...page(v), at: Date.now()};
      shown = v; last = JSON.stringify(spot); ends = Date.now() + 90000;
      timer = setInterval(() => { if (look()) { clean(shown); sight(shown); } }, 100);
      sight(v);
      for (const [where, what] of watched) where.addEventListener(what, moved, {capture: true, passive: true});
      // After the press has been told: laying the page out again can wait.
      setTimeout(() => { if (shown === v) clean(v); }, 0);
      return {...spot, page: page(v)};
    },
    // Something clicked on the viewer's bar while the page's picture is up: {paused}, {by}, {time}, {muted}, {volume}.
    control(what) {
      const v = shown;
      if (!v || !v.isConnected) return false;
      if (Number.isFinite(what.volume)) v.volume = Math.max(0, Math.min(1, what.volume / 100));
      if (typeof what.muted === 'boolean') v.muted = what.muted;
      const to = Number.isFinite(what.by) ? v.currentTime + what.by : what.time;
      if (Number.isFinite(to) && Number.isFinite(v.duration)) v.currentTime = Math.max(0, Math.min(to, v.duration - 0.5));
      if (what.paused === true) v.pause();
      if (what.paused === false) { const started = v.play(); if (started) started.catch(() => {}); }
      return true;
    },
    end
  };
})();
