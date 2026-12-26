(() => {
  // This frame's side of the Video Viewer hand-over (bin\video_viewer.exe). The
  // background script asks here what is playing, has the page's own video paused
  // while the viewer shows it, and puts the page back where the viewer got to.
  if (window.__fillBrowserMedia) return;
  const shown = v => {
    const r = v.getBoundingClientRect();
    return v.isConnected && r.width > 120 && r.height > 80;
  };
  const area = v => { const r = v.getBoundingClientRect(); return r.width * r.height; };
  // The largest video on screen that is playing, or else the largest on screen.
  const main = () => {
    const videos = [...document.querySelectorAll('video')].filter(shown).sort((a, b) => area(b) - area(a));
    return videos.find(v => !v.paused && !v.ended) || videos[0] || null;
  };
  const send = message => {
    try { const pending = browser.runtime.sendMessage(message); if (pending) pending.catch(() => {}); } catch (e) {}
  };
  const quiet = pending => { if (pending) pending.catch(() => {}); };
  // held: the video the viewer is showing in this frame's place.
  // finishing: a held video sent to its last moment so the site moves on by itself.
  // asked: the video the viewer was last told about, while it is still being handed over.
  // touched: when the page was last clicked or typed in.
  let touched = 0;
  const byHand = () => Date.now() - touched < 10000;
  // The page, as background.js tells one from the next.
  const place = () => {
    const kept = [...new URLSearchParams(location.search)].filter(([name]) => !/^(t|time|start|list|index|pp|si|start_radio|ab_channel|feature|utm_\w+)$/i.test(name));
    return location.pathname + '|' + kept.sort().join('&') + (/^#[!/]/.test(location.hash) ? location.hash : '');
  };
  let held = null, finishing = null, lastReport = 0, asked = null;
  // While the viewer has the video, the page's copy is covered: it does not show a
  // second (frozen) picture, and a click on it does nothing, so it cannot pull the
  // video back by accident. Taking it back is the toolbar button, Alt+Shift+V, the
  // F key, or closing the viewer.
  let cover = null;
  const uncover = () => {
    if (!cover) return;
    clearInterval(cover.timer);
    for (const [el, was] of cover.glow) el.style.setProperty('visibility', was[0], was[1]);
    window.removeEventListener('scroll', cover.place, true);
    window.removeEventListener('resize', cover.place);
    cover.el.remove();
    cover = null;
  };
  const spotEnd = () => { try { window.__fillBrowserSpot.end(); } catch (e) {} };
  const coverUp = v => {
    uncover();
    const el = document.createElement('div');
    el.setAttribute('data-fill-browser-cover', '');
    el.setAttribute('style', 'all:initial;position:fixed;z-index:2147483647;display:none;align-items:center;' +
      'justify-content:center;background:#0d0d0d;color:#6b6b6b;font:13px "Segoe UI",sans-serif;cursor:default;user-select:none');
    el.textContent = 'Playing in Video Viewer';
    const swallow = event => { event.preventDefault(); event.stopPropagation(); event.stopImmediatePropagation(); };
    for (const type of ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click', 'dblclick', 'touchstart', 'touchend']) {
      el.addEventListener(type, swallow, true);
    }
    const place = () => {
      const r = v.getBoundingClientRect();
      const left = Math.max(0, r.left), top = Math.max(0, r.top);
      const width = Math.min(innerWidth, r.left + r.width) - left, height = Math.min(innerHeight, r.top + r.height) - top;
      if (!v.isConnected || width < 2 || height < 2) { el.style.display = 'none'; return; }
      Object.assign(el.style, {display: 'flex', left: left + 'px', top: top + 'px', width: width + 'px', height: height + 'px'});
    };
    // A site's "ambient" glow (YouTube's cinematic lighting) is a blurred, larger copy of the picture
    // drawn on its own canvas behind the player: it would shine out around the cover. Anything like
    // that lying over the video (not the video's own frame or the boxes holding it) is hidden too.
    const glow = new Map();
    const dim = () => {
      const r = v.getBoundingClientRect();
      for (const one of document.querySelectorAll('canvas, video, [id*="cinematic" i], [class*="cinematic" i], [id*="ambient" i]')) {
        if (one === v || one === el || glow.has(one) || one.contains(v)) continue;
        const e = one.getBoundingClientRect();
        const w = Math.min(r.left + r.width, e.left + e.width) - Math.max(r.left, e.left);
        const h = Math.min(r.top + r.height, e.top + e.height) - Math.max(r.top, e.top);
        if (w <= 0 || h <= 0 || w * h < 0.3 * r.width * r.height) continue;
        glow.set(one, [one.style.getPropertyValue('visibility'), one.style.getPropertyPriority('visibility')]);
        one.style.setProperty('visibility', 'hidden', 'important');
      }
    };
    let ticks = 0;
    const tick = () => { place(); if (ticks++ % 4 === 0) dim(); };
    (document.body || document.documentElement).appendChild(el);
    cover = {el, place, glow, timer: setInterval(tick, 250)};
    window.addEventListener('scroll', place, {capture: true, passive: true});
    window.addEventListener('resize', place, {passive: true});
    tick();
  };
  // A track with no file of its own (VidLink lists its languages that way and loads them
  // itself) reads as the page's own address: those are left out, and the background
  // script falls back to the subtitle files the page fetched.
  const subtitles = v => [...v.querySelectorAll('track')]
    .filter(t => /^(subtitles|captions)$/.test(t.kind || 'subtitles') && (t.getAttribute('src') || '').trim() &&
      /^https?:/.test(t.src) && t.src.split('#')[0] !== location.href.split('#')[0])
    .map(t => ({url: t.src, label: t.label || '', lang: t.srclang || '',
      selected: !!t.track && t.track.mode === 'showing', preferred: !!t.default}));
  // AnimDL's player page shows its subtitles itself (from files it fetches, with no
  // <track> to read); the list it was opened with is in the page's address.
  const listed = () => {
    const menu = document.querySelector('#player.video-player #captions');
    if (!menu) return [];
    try {
      const text = decodeURIComponent(location.hash.slice(1));
      if (!text.startsWith('{')) return [];
      const media = JSON.parse(text);
      const list = (media.subtitle_tracks && media.subtitle_tracks.length ? media.subtitle_tracks : media.subtitles) || [];
      const subs = list.map((item, index) => {
        const entry = typeof item === 'string' ? {url: item} : (item || {});
        let url = '';
        try { url = new URL(entry.url, media.url).href; } catch (e) {}
        return {url, label: entry.label || entry.name || '', lang: entry.language || entry.lang || '',
          selected: menu.value === String(index)};
      }).filter(sub => /^https?:/.test(sub.url));
      // None chosen in the page: English if there is one, or else the first.
      if (subs.length && !subs.some(sub => sub.selected)) {
        (subs.find(sub => /^en|english/i.test(sub.lang + ' ' + sub.label)) || subs[0]).selected = true;
      }
      return subs;
    } catch (e) { return []; }
  };
  const api = {
    info() {
      const v = main();
      if (!v) return null;
      asked = {video: v, src: v.currentSrc, time: v.currentTime || 0, duration: v.duration};
      const live = v.duration === Infinity;
      return {area: area(v), playing: !v.paused && !v.ended, time: v.currentTime || 0,
        duration: Number.isFinite(v.duration) ? v.duration : 0, live,
        src: v.currentSrc || v.src || '', volume: Math.round(v.volume * 100), muted: v.muted,
        rate: v.playbackRate, loop: v.loop, subs: (found => found.length ? found : listed())(subtitles(v)), url: location.href, agent: navigator.userAgent};
    },
    // Which of the playlists this frame asked for is the one to play. They come
    // newest first. The newest is usually one quality of the video; the list of
    // qualities that names it (the "master") is the better thing to hand over.
    async probe(urls) {
      const get = (typeof content !== 'undefined' && content.fetch) ? content.fetch.bind(content) : fetch;
      const read = async url => {
        try {
          const response = await get(url);
          if (!response.ok) return '';
          return (await response.text()).slice(0, 400000);
        } catch (e) { return ''; }
      };
      const plain = url => url.split('#')[0];
      const names = (text, base) => {
        const found = [];
        for (const line of text.split(/\r?\n/)) {
          const uri = /URI="([^"]+)"/.exec(line);
          const value = line.startsWith('#') ? (uri && uri[1]) : line.trim();
          if (!value) continue;
          try { found.push(plain(new URL(value, base).href)); } catch (e) {}
        }
        return found;
      };
      // The one quality to play out of a list of them: the best up to 1080 lines. Handed
      // that alone, the viewer does not open every quality first, which starts it about
      // a second sooner. Lists with sound or subtitles kept apart are left whole.
      const best = (text, base) => {
        if (/#EXT-X-MEDIA:[^\n]*URI=/.test(text)) return '';
        const lines = text.split(/\r?\n/);
        let pick = null;
        lines.forEach((line, index) => {
          if (!line.startsWith('#EXT-X-STREAM-INF')) return;
          const address = lines.slice(index + 1).find(next => next.trim() && !next.startsWith('#'));
          if (!address) return;
          const height = +(/RESOLUTION=\d+x(\d+)/.exec(line) || [])[1] || 0;
          const rate = +(/[:,]BANDWIDTH=(\d+)/.exec(line) || [])[1] || 0;
          // Within 1080 lines the tallest wins, then the richest; above it, the shortest.
          const rank = height <= 1080 ? [1, height, rate] : [0, -height, rate];
          if (!pick || rank.some((value, at) => value !== pick.rank[at] && rank.slice(0, at).every((v, i) => v === pick.rank[i]) && value > pick.rank[at])) {
            pick = {rank, address: address.trim()};
          }
        });
        try { return pick ? new URL(pick.address, base).href : ''; } catch (e) { return ''; }
      };
      if (!urls.length) return null;
      const newest = urls[0], first = await read(newest);
      if (first.includes('#EXT-X-STREAM-INF')) return {url: newest, kind: 'master', variant: best(first, newest)};
      for (const url of urls.slice(1, 6)) {
        const text = await read(url);
        if (text.includes('#EXT-X-STREAM-INF') && names(text, url).includes(plain(newest))) return {url, kind: 'master', variant: best(text, url)};
      }
      return {url: newest, kind: first ? 'media' : 'unread'};
    },
    // With `later`, the page's copy is covered only when cover() is called: until the viewer has gone on from
    // it, it is what the viewer shows.
    hold(options) {
      const v = main();
      if (!v || !asked || v !== asked.video || v.currentSrc !== asked.src) return false;
      const paused = v.paused || v.ended;
      const mine = held = {video: v, src: v.currentSrc, place: place(), changed: false, at: Date.now()};
      asked = null;
      // A new video loaded into the same element is no longer the one handed over.
      v.addEventListener('emptied', () => { mine.changed = true; if (held === mine) uncover(); }, {once: true});
      v.pause();
      if (!(options && options.later)) coverUp(v);
      return {paused};
    },
    // The page's copy has been stopped for the viewer: what is clicked now is for the viewer's.
    holding() { return !!(held && !held.changed); },
    cover() {
      if (held && !held.changed) coverUp(held.video);
      spotEnd();
      // Answered once that is on the screen: the viewer's own black over the page, there since the press, goes then.
      // A page out of sight draws nothing, and is not waited for.
      return new Promise(resolve => {
        const drawn = () => setTimeout(() => resolve(true), 30);
        if (document.visibilityState === 'visible') requestAnimationFrame(() => requestAnimationFrame(drawn));
        setTimeout(() => resolve(true), 400);
      });
    },
    // Where the video is on the screen (see spot.js), for a press that did not come from this frame.
    spot() { try { return window.__fillBrowserSpot.begin(main()); } catch (e) { return null; } },
    // The viewer has the video waiting at `target`: play on until then, and stop there
    // so the viewer carries on from the same moment. With `now`, stop at once.
    sync(options) {
      const v = main(), o = options || {}, mine = asked;
      if (!v) return null;
      // Nothing was handed over from here, or it has been let go of: this page's video is not the one to stop.
      if (!mine) return {changed: true};
      // The page has moved on to another video: that one is not the one to stop.
      if (v !== mine.video || v.currentSrc !== mine.src) { asked = null; return {changed: true}; }
      const stop = () => { const paused = v.paused || v.ended; api.hold({later: true}); return {time: v.currentTime, paused, muted: v.muted, volume: Math.round(v.volume * 100)}; };
      if (o.now || v.paused || v.ended) return stop();
      const rate = v.playbackRate || 1;
      // A video that loops (Shorts) may only get to the moment on its next round.
      let round = o.from > o.target && v.currentTime > o.target + 1 ? v.duration : 0;
      const togo = () => {
        if (round && v.currentTime < o.target) round = 0; // the next round has begun
        return o.target - v.currentTime + round;
      };
      // Also when it is far off (moved back by hand meanwhile): sooner to aim again than to wait for it.
      if (togo() < 0.03 || togo() > 12) return {late: true, time: v.currentTime, rate, duration: v.duration, loop: v.loop};
      return new Promise(resolve => {
        const end = Date.now() + togo() / rate * 1000 + 1500;
        // Another video loaded into the element meanwhile is not the one to stop.
        const changed = () => { clearInterval(timer); asked = null; resolve({changed: true}); };
        v.addEventListener('emptied', changed, {once: true});
        const timer = setInterval(() => {
          if (asked !== mine) { v.removeEventListener('emptied', changed); clearInterval(timer); resolve({changed: true}); return; }
          // Also stops for a pause or a jump made in the page meanwhile; the viewer is moved to match.
          if (togo() >= 0.03 && !v.paused && !v.ended && togo() < 30 && Date.now() < end) return;
          clearInterval(timer);
          v.removeEventListener('emptied', changed);
          resolve(stop());
        }, 8);
      });
    },
    // Another frame's video is the one picked.
    unasked() { asked = null; return true; },
    // The hand-over was called off before the page was stopped.
    settle() { asked = null; spotEnd(); return true; },
    // The page is being left, or shows something else now: nothing of the hand-over stays on it. The video that was
    // picked goes quiet if it was still playing for the viewer to catch up; any other is not touched.
    drop() {
      const was = held ? null : asked;
      held = asked = null;
      uncover();
      spotEnd();
      if (was && was.video.currentSrc === was.src && was.video.duration === was.duration && was.video.currentTime >= was.time - 1) was.video.pause();
      return true;
    },
    touched: byHand,
    // Back to the page: continue from where the viewer got to.
    release(options) {
      const mine = held, o = options || {};
      held = asked = null;
      uncover();
      spotEnd();
      if (!mine || mine.changed || !mine.video.isConnected) return false;
      const v = mine.video;
      if (Number.isFinite(o.time) && o.time > 0 && Number.isFinite(v.duration)) {
        try { v.currentTime = Math.max(0, Math.min(o.time, v.duration - 1)); } catch (e) {}
      }
      if (o.play) quiet(v.play());
      return true;
    },
    // The viewer reached the end: let the page reach it too, so the site saves
    // the episode as watched and starts the next one if it does that.
    finish() {
      const mine = held;
      held = null;
      uncover();
      if (!mine || mine.changed || !mine.video.isConnected) return false;
      const v = mine.video;
      if (!Number.isFinite(v.duration)) return false;
      finishing = v;
      setTimeout(() => { if (finishing === v) finishing = null; }, 20000);
      try { v.currentTime = Math.max(0, v.duration - 0.4); } catch (e) {}
      quiet(v.play());
      return true;
    }
  };
  window.__fillBrowserMedia = api;
  // Media events do not bubble; capture them at the document.
  document.addEventListener('playing', event => {
    const v = event.target;
    if (!(v instanceof HTMLVideoElement) || !shown(v)) return;
    if (v === finishing) {
      if (!(v.duration - v.currentTime > 5)) return; // our own push to the end
      finishing = null;
    }
    // YouTube can put the next video into the same element, under the same address.
    if (held && v === held.video && !held.changed && v.currentSrc === held.src && held.place === place()) {
      // The handed-over video started again in the page (the site itself, or a key
      // press): kept quiet. It only comes back on purpose (see the cover above).
      v.pause();
      return;
    }
    const moved = !!held && v === held.video;
    if (moved) { held = null; uncover(); }
    // Still being handed over, and only starting again after a wait for its stream.
    if (asked && v === asked.video && v.currentSrc === asked.src) return;
    if (!moved && Date.now() - lastReport < 1500) return;
    lastReport = Date.now();
    // A new video: the background script sends it on to the viewer when it is the next
    // episode, started by the site after the viewer had played the last one to its end.
    send({type: 'fill-browser-viewer', event: 'playing', moved, byHand: byHand()});
  }, true);
  for (const type of ['pointerdown', 'keydown']) window.addEventListener(type, () => { touched = Date.now(); }, {capture: true, passive: true});
  // The browser may keep this page for its Back button: it must not come back covered.
  window.addEventListener('pagehide', () => {
    if (byHand()) send({type: 'fill-browser-viewer', event: 'leaving'});
    api.drop();
  }, true);
  // Already playing when this script arrived (a page opened straight on a video starts
  // it before then): the background script can have the viewer work it out ahead.
  const already = main();
  if (already && !already.paused && !already.ended) send({type: 'fill-browser-viewer', event: 'present'});
})();
