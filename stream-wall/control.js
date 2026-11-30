/* Stream Wall control page. Served by stream_wall.py at "/", and by NewsMap under a prefix
   (it sets data-base on <html>), so every request goes through BASE. */
(() => {
  const BASE = document.documentElement.dataset.base || '';
  const $ = (id) => document.getElementById(id);
  const ICON = {
    sound: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.500h3.500L12 5.500v13l-4.500-4H4z"/><path d="M16 9a4.500 4.500 0 0 1 0 6M18.500 6.500a8 8 0 0 1 0 11"/></svg>',
    reload: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.600-5.900"/><path d="M20 4v5h-5"/></svg>',
    remove: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    block: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.500"/><path d="M6 18L18 6"/></svg>',
  };
  let state = null, selected = null, dragged = null, searching = false, foundKey = '', toastTimer = null;

  function toast(text, error) {
    const el = $('toast');
    el.textContent = text; el.className = 'show' + (error ? ' error' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = ''; }, error ? 5000 : 2400);
  }
  async function api(path, body) {
    const response = await fetch(BASE + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || (response.status === 401 ? 'Sign in to NewsMap first.' : 'The stream wall did not answer.'));
    return data;
  }
  function run(body, done) {
    return api('/api/action', body).then((next) => { render(next); if (done) toast(done); }).catch((error) => toast(error.message, true));
  }
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text != null) node.textContent = text; return node; };
  const thumb = (id) => `url(https://i.ytimg.com/vi/${encodeURIComponent(id)}/mqdefault.jpg)`;
  // A camera's current picture, fetched through NewsMap (the page may only load pictures from its own address).
  const shot = (id) => `url(/api/context/camera?id=${encodeURIComponent(id)}&t=${Math.floor(Date.now() / 30000)})`;
  let mode = 'streams', camQuery = '';

  function act(svg, title, on, click) {
    const button = el('button', on ? 'on' : '');
    button.type = 'button'; button.innerHTML = svg; button.title = title; button.setAttribute('aria-label', title);
    button.onclick = (event) => { event.stopPropagation(); click(); };
    return button;
  }
  function render(next) {
    state = next;
    const filled = state.slots.filter(Boolean).length;
    const visible = state.slots.filter((slot, i) => slot && (state.layout === 'grid' || i < 5)).length;
    $('grid').classList.toggle('on', state.layout === 'grid');
    $('focus').classList.toggle('on', state.layout === 'focus');
    $('auto').setAttribute('aria-checked', String(state.auto));
    const pills = [[`${visible} playing${filled > visible ? ` · ${filled - visible} parked` : ''}`, visible ? 'ok' : ''], [state.audio == null ? 'All muted' : `Sound: slot ${state.audio + 1}`, '']];
    $('playback').value = state.playback || 'efficient';
    $('quality').value = String(state.quality || 480);
    $('quality').disabled = state.playback === 'original';
    if (state.choosing) pills.push(['AI is choosing a replacement…', 'busy']);
    else if (state.ai) pills.push(['AI picks replacements', 'ok']);
    if (state.repeats) pills.push([`${state.repeats} repeated feed${state.repeats > 1 ? 's' : ''} kept off`, '']);
    $('pills').replaceChildren(...pills.map(([text, cls]) => el('span', 'pill ' + cls, text)));
    $('chips').replaceChildren(...state.topics.map((topic) => {
      const chip = el('span', 'chip', topic), drop = el('button');
      drop.type = 'button'; drop.innerHTML = ICON.remove; drop.title = `Stop looking for "${topic}"`; drop.setAttribute('aria-label', drop.title);
      drop.onclick = () => run({ do: 'topics', topics: state.topics.filter((t) => t !== topic) }).then(() => setTimeout(found, 6000));
      chip.append(drop);
      return chip;
    }));
    $('blocked').replaceChildren(...(state.blocked || []).map((phrase) => {
      const chip = el('span', 'chip', phrase), drop = el('button');
      drop.type = 'button'; drop.innerHTML = ICON.remove; drop.title = `Allow "${phrase}" again`; drop.setAttribute('aria-label', drop.title);
      drop.onclick = () => run({ do: 'unblock', phrase });
      chip.append(drop);
      return chip;
    }));
    const box = $('slots');
    box.className = 'slots ' + state.layout;
    box.replaceChildren(...state.slots.map((slot, i) => {
      const card = el('div', 'slot' + (slot ? '' : ' empty') + (selected === i ? ' selected' : '') + (slot && state.audio === i ? ' sound' : ''));
      card.tabIndex = 0;
      card.title = slot ? slot.title + (slot.why ? `\nPicked because: ${slot.why}` : '') : `Slot ${i + 1} is empty — click to aim the next stream here`;
      const pick = () => { selected = selected === i ? null : i; render(state); };
      card.onclick = pick;
      card.onkeydown = (event) => { if (event.target === card && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); pick(); } };
      card.ondragover = (event) => { event.preventDefault(); card.classList.add('over'); };
      card.ondragleave = () => card.classList.remove('over');
      card.ondrop = (event) => { event.preventDefault(); card.classList.remove('over'); if (dragged !== null && dragged !== i) run({ do: 'swap', slot: dragged, other: i }); dragged = null; };
      if (!slot) { card.textContent = i + 1; return card; }
      card.draggable = true;
      card.ondragstart = () => { dragged = i; };
      if (slot.kind === 'youtube') card.style.backgroundImage = thumb(slot.id);
      if (slot.kind === 'camera' && slot.image) card.style.backgroundImage = BASE ? shot(slot.id) : `url(${JSON.stringify(slot.image)})`;
      const tags = el('div', 'tags');
      if (slot.kind !== 'youtube') tags.append(el('span', 'tag', slot.kind.toUpperCase()));
      if (slot.auto) tags.append(el('span', 'tag' + (slot.why ? ' ai' : ''), slot.why ? 'AI PICK' : 'AUTO'));
      const audio = state.audio === i, acts = el('div', 'acts');
      acts.append(
        act(ICON.sound, audio ? 'Mute this slot' : 'Play sound from this slot only', audio, () => run({ do: 'audio', slot: audio ? null : i })),
        act(ICON.reload, 'Reload this stream', false, () => run({ do: 'reload', slot: i }, `Reloaded slot ${i + 1}`)),
        act(ICON.remove, 'Remove this stream', false, () => run({ do: 'clear', slot: i })),
        ...(slot.channel ? [act(ICON.block, `Never show ${slot.channel}`, false, () => { if (confirm(`Never show streams from ${slot.channel}?`)) run({ do: 'block', phrase: slot.channel }, `${slot.channel} will not be shown again`); })] : []));
      card.append(el('span', 'num', i + 1), tags, el('div', 'cap', slot.title), acts);
      return card;
    }));
    markOnWall();
  }
  function markOnWall() {
    const ids = new Set((state?.slots || []).filter(Boolean).map((slot) => slot.id));
    for (const card of $('results').children) if (card.dataset.id) card.classList.toggle('on-wall', ids.has(card.dataset.id));
  }
  function target() {
    if (selected !== null) return selected;
    const limit = state.layout === 'focus' ? 5 : 8;
    const free = state.slots.findIndex((slot, i) => !slot && i < limit);
    return free < 0 ? null : free;
  }
  async function place(url, title, channel) {
    const slot = target();
    if (slot === null) return toast('Every slot is in use. Click the one to replace, then add again.', true);
    try {
      const next = await api('/api/action', { do: 'set', slot, url, title: title || '', channel: channel || '' });
      selected = null; render(next); toast(`Added to slot ${slot + 1}, muted`);
    } catch (error) { toast(error.message, true); }
  }
  function show(items, heading, emptyText) {
    $('heading').textContent = heading;
    $('back').hidden = !searching;
    if (!items.length) { $('results').replaceChildren(el('div', 'empty-note', emptyText)); return; }
    $('results').replaceChildren(...items.map((item) => {
      const card = el('button', 'result'), shot = el('div', 'shot');
      card.type = 'button'; card.dataset.id = item.id; card.title = 'Add to the wall';
      shot.style.backgroundImage = thumb(item.id);
      if (item.viewers) shot.append(el('span', 'live', item.viewers.replace(' watching', '')));
      card.append(shot, el('div', 'title', item.title), el('div', 'meta', [item.channel, item.topic].filter(Boolean).join(' · ')));
      card.onclick = () => place(item.url, `${item.channel} — ${item.title}`, item.channel);
      return card;
    }));
    markOnWall();
  }
  const skeletons = () => $('results').replaceChildren(...Array.from({ length: 6 }, () => el('div', 'skeleton')));
  async function found() {
    // The picker opens already filled with what the automatic search turned up.
    if (searching || mode !== 'streams') return;
    try {
      const { results } = await api('/api/found');
      const key = results.map((item) => item.id + item.viewers).join();
      if (key === foundKey && $('results').children.length) return;
      foundKey = key;
      show(results, 'Found for your topics', state?.topics.length ? 'Nothing live for your topics right now. The wall checks again every five minutes.' : 'Add a topic above and the wall will look for live streams about it.');
    } catch { /* keep what is shown */ }
  }

  $('add').onsubmit = async (event) => {
    event.preventDefault();
    const text = $('query').value.trim();
    if (mode === 'cameras') { if (text) { camQuery = text; cameras(); } return; }
    if (!text) return;
    if (mode === 'dashboards') { await place(/^\w+:\/\//.test(text) ? text : 'http://' + text); $('query').value = ''; return; }
    if (/^https?:\/\//i.test(text) || /^[\w-]+(\.[\w-]+)+\//.test(text)) { await place(text); $('query').value = ''; return; }
    searching = true; $('heading').textContent = `Searching for “${text}”`; $('back').hidden = false; skeletons();
    try {
      const { results } = await api('/api/search?q=' + encodeURIComponent(text));
      show(results, `Live results for “${text}”`, 'No live streams found for that search.');
    } catch (error) { show([], `Live results for “${text}”`, error.message); }
  };
  // ---- cameras: public cameras from NewsMap's list, browsed by city or searched by street, set on a slot by hand ----
  async function placeCamera(cam) {
    const slot = target();
    if (slot === null) return toast('Every slot is in use. Click the one to replace, then add again.', true);
    try {
      const next = await api('/api/camera', { id: cam.id, slot });
      selected = null; render(next); toast(`Camera added to slot ${slot + 1}`);
    } catch (error) { toast(error.message, true); }
  }
  const CITIES = ['Tbilisi', 'Moscow', 'Kyiv', 'Istanbul', 'Tel Aviv', 'Jerusalem', 'Beirut', 'Tehran', 'Dubai', 'Tokyo', 'Seoul', 'Taipei', 'Hong Kong', 'London', 'Paris', 'Berlin', 'New York', 'Washington'];
  let camRun = 0;
  // Live video first: streams found on YouTube that name the place. Then the road cameras NewsMap knows there,
  // which only publish a still picture every so often and are marked as such.
  async function cameras() {
    const place = camQuery, run = ++camRun, q = encodeURIComponent(place);
    $('cities').replaceChildren(...CITIES.map((city) => {
      const button = el('button', city.toLowerCase() === place.toLowerCase() ? 'on' : '', city);
      button.type = 'button';
      button.onclick = () => { camQuery = city; $('query').value = city; cameras(); };
      return button;
    }));
    $('heading').textContent = `Live cameras in ${place}`; $('back').hidden = true;
    skeletons();
    try { localStorage.setItem('wall.city', place); } catch { /* not remembered */ }
    const [live, still] = await Promise.all([
      api('/api/cams?q=' + q).then((r) => r.results, () => []),
      BASE ? api('/api/cameras?q=' + q).then((r) => r.cameras, () => []) : [],
    ]);
    if (run !== camRun || mode !== 'cameras') return;
    const cards = live.map((item) => {
      const card = el('button', 'result'), picture = el('div', 'shot');
      card.type = 'button'; card.dataset.id = item.id; card.title = 'Put on the wall';
      picture.style.backgroundImage = thumb(item.id);
      picture.append(el('span', 'live', item.viewers ? item.viewers.replace(' watching', '') : 'Live'));
      card.append(picture, el('div', 'title', item.title), el('div', 'meta', item.channel));
      card.onclick = () => place_(item);
      return card;
    }).concat(still.map((cam) => {
      const card = el('button', 'result'), picture = el('div', 'shot');
      card.type = 'button'; card.dataset.id = cam.id; card.title = 'Put on the wall. This camera sends a still picture, not video.';
      picture.style.backgroundImage = shot(cam.id);
      picture.append(el('span', 'live still', 'Still picture'));
      card.append(picture, el('div', 'title', cam.name), el('div', 'meta', `${cam.by} · ${cam.place.split(',')[0]}`));
      card.onclick = () => placeCamera(cam);
      return card;
    }));
    if (!cards.length) { $('results').replaceChildren(el('div', 'empty-note', `No live camera is streaming from ${place} right now. Try its country, or a larger city nearby.`)); return; }
    $('results').replaceChildren(...cards);
    markOnWall();
  }
  const place_ = (item) => place(item.url, `${item.channel} — ${item.title}`, item.channel);
  // ---- dashboards: local pages (Nova's App Monitor and the like) shown whole on a slot, with no place label ----
  function dashboards() {
    $('heading').textContent = 'Dashboards'; $('back').hidden = true;
    const items = state?.dashboards || [];
    if (!items.length) { $('results').replaceChildren(el('div', 'empty-note', 'No dashboards are listed. Paste a page address above.')); return; }
    $('results').replaceChildren(...items.map((item) => {
      const card = el('button', 'result'), picture = el('div', 'shot page');
      card.type = 'button'; card.dataset.id = item.url;
      card.title = 'Put on the wall. Click a slot above first to choose which one; otherwise it takes the first free slot.';
      picture.append(el('span', 'page-name', item.title));
      card.append(picture, el('div', 'title', item.about || item.url), el('div', 'meta', `${item.by ? item.by + ' · ' : ''}${item.url.replace(/^https?:\/\//, '')}`));
      card.onclick = () => place(item.url, item.title, '');
      return card;
    }));
    markOnWall();
  }
  function setMode(next) {
    mode = next; searching = false; foundKey = ''; $('query').value = '';
    $('modeStreams').classList.toggle('on', mode === 'streams'); $('modeCameras').classList.toggle('on', mode === 'cameras');
    $('modeDashboards').classList.toggle('on', mode === 'dashboards');
    $('cities').hidden = mode !== 'cameras';
    $('query').placeholder = mode === 'cameras' ? 'Any city in the world'
      : mode === 'dashboards' ? 'Or paste any page address, like 127.0.0.1:8777/dashboard'
      : 'Search live streams, or paste a YouTube, Twitch or Kick link';
    if (mode === 'dashboards') dashboards();
    else if (mode === 'cameras') { let last = ''; try { last = localStorage.getItem('wall.city') || ''; } catch { /* none */ } camQuery = last || 'Tbilisi'; $('query').value = camQuery; cameras(); } else { $('results').replaceChildren(); found(); }
  }
  $('modeStreams').onclick = () => setMode('streams');
  $('modeCameras').onclick = () => setMode('cameras');
  $('modeDashboards').onclick = () => setMode('dashboards');
  $('mode').hidden = false;

  $('back').onclick =() => { searching = false; foundKey = ''; $('query').value = ''; found(); };
  $('topicForm').onsubmit = (event) => {
    event.preventDefault();
    const topic = $('topic').value.trim();
    if (!topic) return;
    $('topic').value = '';
    run({ do: 'topics', topics: [...state.topics, topic] }, `Looking for “${topic}”`).then(() => setTimeout(found, 6000));
  };
  $('blockForm').onsubmit = (event) => {
    event.preventDefault();
    const phrase = $('block').value.trim();
    if (!phrase) return;
    $('block').value = '';
    run({ do: 'block', phrase }, `"${phrase}" will not be shown`);
  };
  $('auto').onclick = () => run({ do: 'auto', on: !state.auto }, state.auto ? 'Automatic finding is off' : 'Automatic finding is on');
  $('grid').onclick = () => run({ do: 'layout', layout: 'grid' });
  $('focus').onclick = () => run({ do: 'layout', layout: 'focus' });
  $('mute').onclick = () => run({ do: 'audio', slot: null }, 'All slots muted');
  const playback = () => run({do: 'playback', mode: $('playback').value, quality: Number($('quality').value)}, 'Playback settings saved');
  $('playback').onchange = playback;
  $('quality').onchange = playback;
  $('open').onclick = () => { document.querySelector('.more').open = false; run({ do: 'open' }, 'Wall window opened'); };
  $('clear').onclick = () => { document.querySelector('.more').open = false; if (confirm('Remove every stream from the wall?')) run({ do: 'clear_all' }, 'Wall cleared'); };
  document.addEventListener('click', (event) => { const more = document.querySelector('.more'); if (more.open && !more.contains(event.target)) more.open = false; });

  async function refresh() {
    // Picks up changes made elsewhere (another tab, the automatic finder) without disturbing a drag.
    try { const next = await api('/api/state'); if (!state || next.version !== state.version || next.choosing !== state.choosing || next.ai !== state.ai || next.repeats !== state.repeats) render(next); } catch { /* server restarting */ }
    setTimeout(refresh, 3000);
  }
  refresh();
  found();
  setInterval(found, 30000);
})();
