// The Market Wall's page: tiles, strip, movers, live prices, and the buttons (Exodus, OBS, the site, music, status, Nova).
// Served by market_wall.py with wall.html and wall.css; the data comes from its /api.
const grid = document.getElementById('grid');
// /wall?preview is a look at this page that changes nothing: it does not load Nova's page (two of her pages
// would both listen), does not follow or set the view, and does not tell the server where the tiles are.
// For checking a change in a second window while the real wall is in use.
const PREVIEW = new URLSearchParams(location.search).has('preview');
const esc = (text) => String(text ?? '').replace(/[&<>"]/g, (ch) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[ch]));
function money(value, currency) {
  const digits = Math.abs(value) < 10 ? (Math.abs(value) < 1 ? 4 : 3) : Math.abs(value) >= 10000 ? 0 : 2;
  const text = value.toLocaleString('en-US', {minimumFractionDigits: digits, maximumFractionDigits: digits});
  return currency === 'USD' || !currency ? text : `${text}<small>${esc(currency)}</small>`;
}
// Yahoo's markers for indices (^), futures (=F) and currencies (=X) are dropped from the label.
const short = (symbol) => symbol.replace(/^\^/, '').replace(/=[FX]$/, '');
// Axis numbers: no decimals for five-figure prices, so the labels stay inside the axis.
const axisNum = (value) => Math.abs(value) >= 10000 ? Math.round(value).toLocaleString('en-US') : plain(value);
const compact = (value) => value >= 1e9 ? `${(value / 1e9).toFixed(1)}B` : value >= 1e6 ? `${(value / 1e6).toFixed(1)}M` : value >= 1e3 ? `${Math.round(value / 1e3)}K` : String(Math.round(value));
// Candles fill the top of the plot, volume the band below; heights are percentages of the plot.
const PRICE_TOP = 3, PRICE_BOTTOM = 80, VOLUME_TOP = 84;
function scale(tile) {
  const candles = tile.candles || [];
  // The price is part of the scale too: a trade newer than the candles must not land outside the plot.
  const low = Math.min(tile.start, tile.price, ...candles.map((c) => c[2])), high = Math.max(tile.start, tile.price, ...candles.map((c) => c[1]));
  return {low, high, y: (v) => PRICE_TOP + (1 - (v - low) / (high - low || 1)) * (PRICE_BOTTOM - PRICE_TOP)};
}
function graphics(tile) {
  const candles = tile.candles || [];
  if (!candles.length) return '<div class="g"></div>';
  const {low, high, y} = scale(tile);
  // Inset the bars so the first/last wick never touches the tile edge.
  const step = 96 / candles.length, body = step * 0.68;
  // Volume is scaled to its 90th percentile, so one opening or closing spike doesn't flatten every other bar.
  const sorted = candles.map((c) => c[5] || 0).filter(Boolean).sort((a, b) => a - b);
  const peak = Math.max(1, sorted[Math.floor(sorted.length * 0.9)] || 0);
  let marks = '', volume = '';
  candles.forEach(([open, top, bottom, close, , traded], i) => {
    const x = 2 + i * step + step / 2, colour = close >= open ? 'var(--up)' : 'var(--down)';
    const a = y(Math.max(open, close)), b = y(Math.min(open, close));
    // The newest candle's marks are named, so a streamed price can move them in place (see repaint).
    const newest = i === candles.length - 1;
    marks += `<line${newest ? ' class="lw"' : ''} x1="${x.toFixed(2)}" x2="${x.toFixed(2)}" y1="${y(top).toFixed(2)}" y2="${y(bottom).toFixed(2)}" stroke="${colour}" stroke-width="1.5"/>` +
             `<rect${newest ? ' class="lb"' : ''} x="${(x - body / 2).toFixed(2)}" y="${a.toFixed(2)}" width="${body.toFixed(2)}" height="${Math.max(b - a, 0.5).toFixed(2)}" fill="${colour}"/>`;
    if (traded) { const h = Math.min(1, traded / peak) * (100 - VOLUME_TOP); volume += `<rect${newest ? ' class="lv"' : ''} x="${(x - body / 2).toFixed(2)}" y="${(100 - h).toFixed(2)}" width="${body.toFixed(2)}" height="${h.toFixed(2)}" fill="${colour}" opacity=".3"/>`; }
  });
  // Faint guides at the range's high, middle and low; the dashed line is what the change is measured against.
  const guides = [high, (high + low) / 2, low].map((v) => `<line x1="0" x2="100" y1="${y(v).toFixed(2)}" y2="${y(v).toFixed(2)}" stroke="#ece8e1" stroke-width="1" opacity=".09"/>`).join('');
  // On a day chart that reaches back into yesterday, a faint line marks where today's session opened.
  const opened = tile.session ? candles.findIndex((c) => c[4] >= tile.session) : -1;
  const divider = opened > 0 ? `<line x1="${(2 + opened * step).toFixed(2)}" x2="${(2 + opened * step).toFixed(2)}" y1="0" y2="100" stroke="#ece8e1" stroke-width="1" stroke-dasharray="2 3" opacity=".22" vector-effect="non-scaling-stroke"/>` : '';
  const svg = `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${guides}${divider}` +
    `<line x1="0" x2="100" y1="${y(tile.start).toFixed(2)}" y2="${y(tile.start).toFixed(2)}" stroke="#8a847a" stroke-width="1" stroke-dasharray="3 4" opacity=".75"/>${volume}${marks}</svg>`;
  // Price axis: the last price always; the reference line, the high and the low when there is room for them.
  const rows = getComputedStyle(grid).gridTemplateRows.split(' ').length;
  const axisHeight = element(tile.symbol)?.querySelector('.axis')?.clientHeight || grid.clientHeight / rows * .6;
  // Reserve actual text height, including the last-price pill, even on short dense tiles.
  const clearance = 2200 / Math.max(35, axisHeight);
  const ticks = axisTicks(tile, high, low, y, clearance);
  // What was drawn, so a streamed price that changes neither the scale nor which labels fit is drawn in place.
  tile.drawn = {low, high, clearance, labels: ticks.map((t) => t.name).join()};
  // The newest candle is stamped with the latest trade's time; label it where its bar starts instead.
  const stamp = (i) => i < candles.length - 1 || candles.length < 3 ? candles[i][4] : 2 * candles[i - 1][4] - candles[i - 2][4];
  const at = (i) => tickTime(stamp(Math.min(candles.length - 1, i)), tile.range);
  const times = candles.length > 2 ? `<span>${at(0)}</span><span>${at(Math.floor(candles.length / 2))}</span><span>${at(candles.length - 1)}</span>` : '';
  return `<div class="g"><div class="plot">${svg}</div><div class="axis">${ticks.map(tickHtml).join('')}</div><div class="times">${times}</div></div>`;
}
function axisTicks(tile, high, low, y, clearance) {
  const placed = [], ticks = [];
  const add = (name, value, cls, text) => { const top = y(value); if (placed.some((t) => Math.abs(t - top) < clearance)) return; placed.push(top); ticks.push({name, cls, text, top}); };
  add('last', tile.price, 'last ' + (tile.change >= 0 ? 'up' : 'down'), axisNum(tile.price));
  add('prev', tile.start, 'prev', axisNum(tile.start));
  add('high', high, '', axisNum(high));
  add('low', low, '', axisNum(low));
  return ticks;
}
const tickTop = (top) => `clamp(.85em, ${top.toFixed(2)}%, 100% - .85em)`;
const tickHtml = (t) => `<span class="tick ${t.cls}" style="top:${tickTop(t.top)}">${t.text}</span>`;
// A streamed price moves only the newest candle and the last-price label. When it leaves the scale and the
// shown labels as they were, those few attributes are changed in place; otherwise it returns false and the
// chart is drawn again (at most once a second per tile, see paint). Rebuilding the whole SVG on every tick
// is what grew the renderer to ~700 MB.
function repaint(tile, el) {
  const drawn = tile.drawn, candles = tile.candles || [], g = el.querySelector('.chart .g');
  const wick = g?.querySelector('.lw'), bar = g?.querySelector('.lb'), label = g?.querySelector('.tick.last');
  if (!drawn || !candles.length || !wick || !bar || !label) return false;
  const {low, high, y} = scale(tile);
  if (low !== drawn.low || high !== drawn.high) return false;
  const ticks = axisTicks(tile, high, low, y, drawn.clearance);
  if (ticks.map((t) => t.name).join() !== drawn.labels) return false;
  const [open, top, bottom, close] = candles[candles.length - 1], colour = close >= open ? 'var(--up)' : 'var(--down)';
  const a = y(Math.max(open, close)), b = y(Math.min(open, close));
  wick.setAttribute('y1', y(top).toFixed(2)); wick.setAttribute('y2', y(bottom).toFixed(2)); wick.setAttribute('stroke', colour);
  bar.setAttribute('y', a.toFixed(2)); bar.setAttribute('height', Math.max(b - a, 0.5).toFixed(2)); bar.setAttribute('fill', colour);
  g.querySelector('.lv')?.setAttribute('fill', colour);
  const last = ticks[0];
  label.className = 'tick ' + last.cls;
  label.style.top = tickTop(last.top);
  label.textContent = last.text;
  return true;
}
let ranges = [];
// What each range button means, spelled out on every tile.
const SPAN = {'6H': '6 hours', '12H': '12 hours', '1D': '1 day', '5D': '5 days', '1M': '1 month', '3M': '3 months', '6M': '6 months', '1Y': '1 year', '2Y': '2 years', '5Y': '5 years', '10Y': '10 years', 'MAX': 'All time'};
const plain = (value) => value.toLocaleString('en-US', {minimumFractionDigits: Math.abs(value) < 10 ? 3 : 2, maximumFractionDigits: Math.abs(value) < 1 ? 4 : Math.abs(value) < 10 ? 3 : 2});
// The label under the pointer: time of day for the short ranges, the date for the rest.
// The day chart can include yesterday's session; its times carry the weekday so they aren't read as today's.
function dayTime(date) {
  return date.toLocaleString('en-US', date.toDateString() === new Date().toDateString() ?
    {hour: 'numeric', minute: '2-digit'} : {weekday: 'short', hour: 'numeric', minute: '2-digit'});
}
function when(seconds, range) {
  const date = new Date(seconds * 1000);
  if (range === '1D' || range === '6H' || range === '12H') return dayTime(date);
  if (range === '5D' || range === '1M') return date.toLocaleString('en-US', {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
  if (range === '10Y' || range === 'MAX') return date.toLocaleDateString('en-US', {month: 'short', year: 'numeric'});
  return date.toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'});
}
// Labels along the time axis: short enough for one line, and only the date beyond one day, so the label under
// the newest (still forming) candle doesn't change with every trade.
function tickTime(seconds, range) {
  const date = new Date(seconds * 1000);
  if (range === '1D' || range === '6H' || range === '12H') return dayTime(date);
  if (['2Y', '5Y', '10Y', 'MAX'].includes(range)) return date.toLocaleDateString('en-US', {month: 'short', year: 'numeric'});
  return date.toLocaleDateString('en-US', {month: 'short', day: 'numeric'});
}
const tiles = new Map();   // symbol -> the tile's data, kept so a streamed price can redraw it
const changeText = (tile) => `${tile.change >= 0 ? '▲' : '▼'} ${Math.abs(tile.change).toFixed(2)}%` +
  (tile.day_start ? `<span class="abs">${tile.price >= tile.day_start ? '+' : '−'}${Math.abs(tile.price - tile.day_start).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: tile.price < 1 ? 4 : 2})}</span>` : '');
// A stock's last trade outside the regular session, beside its close and measured from it.
const extText = (tile) => { const move = (tile.ext.price / tile.price - 1) * 100; return `${esc(tile.ext.when)} <b>${plain(tile.ext.price)}</b> <span class="${move >= 0 ? 'up' : 'down'}">${signed(move)}</span>`; };
function render(data) {
  const count = data.tiles.length;
  ranges = data.ranges;
  document.getElementById('empty')?.remove();
  tiles.clear();
  if (!count) { endDrag(); grid.style.gridTemplateColumns = grid.style.gridTemplateRows = '1fr'; grid.innerHTML = '<div id="empty">No symbols yet. Add some from the Markets tab of NewsMap\'s Desktop panel.</div>'; return; }
  // As square a grid as the count allows on a 16:9 tile: 1, 2, 3, 4, 5, then 6 columns.
  const columns = count <= 1 ? 1 : count <= 4 ? 2 : count <= 9 ? 3 : count <= 16 ? 4 : count <= 20 ? 5 : 6;
  grid.style.gridTemplateColumns = `repeat(${columns}, 1fr)`;
  grid.style.gridTemplateRows = `repeat(${Math.ceil(count / columns)}, 1fr)`;
  grid.innerHTML = data.tiles.map((tile) => {
    if (tile.error) return `<div class="tile" data-symbol="${esc(tile.symbol)}"><div class="in"><div class="row"><span class="symbol">${esc(short(tile.symbol))}</span></div><div class="note">No data right now</div></div></div>`;
    tiles.set(tile.symbol, tile);
    return `<div class="tile${tile.open ? ' live' : ''}${tile.stale ? ' stale' : ''}${tile.range !== data.range ? ' changing' : ''}" data-symbol="${esc(tile.symbol)}" title="${esc(tile.name)}${tile.open ? '' : ' · market closed'}${tile.stale ? ' · delayed' : ''}"><div class="in">
      <div class="row"><span class="symbol">${esc(short(tile.symbol))}</span><span class="period" title="${esc(SPAN[tile.range] || tile.range)} chart">${esc(tile.range)}</span><span class="price">${money(tile.price, tile.currency)}</span></div>
      <div class="row"><span class="name">${esc(tile.name)}</span><span class="ext">${tile.ext ? extText(tile) : ''}</span><span class="change ${tile.change >= 0 ? 'up' : 'down'}">${changeText(tile)}</span></div>
      <div class="chart">${graphics(tile)}<i class="cross"></i><div class="tip"></div><span class="tag">${esc(SPAN[tile.range] || tile.range)}</span></div>
    </div></div>`;
  }).join('');
  markPicked();
  if (drag?.on) return holdDrag();
  if (pointer) readout(document.elementFromPoint(...pointer), pointer[0]);  // keep the read-out under a resting mouse
}
const element = (symbol) => [...grid.children].find((el) => el.dataset.symbol === symbol);
let version = -1, polling = null, asked = 0, drawn = 0;
async function poll(soon) {
  const mine = ++asked;   // an answer that comes in after a newer one is dropped: its cards may stand in the old order
  try { const data = await (await fetch('/api/board' + (peeks?.size ? '?peek=' + encodeURIComponent([...peeks].map(([symbol, peek]) => `${symbol}:${peek.range}`).join(',')) : ''))).json(); if (mine > drawn) { drawn = mine; version = data.version; render(data); } } catch (error) { /* server restarting */ }
  if (!soon) { clearTimeout(polling); polling = setTimeout(poll, 15000); }
}
// A change made on the control page shows at once rather than at the next refresh.
async function follow() { try { const s = await (await fetch(PREVIEW ? '/api/state' : '/api/state?wall')).json(); setSite(s.site); setLive(s.obs); setMusic(s.music); if (s.board !== version) poll(true); if (!PREVIEW && s.version >= seen) { seen = s.version; setFull(s.full); show(s.view || 'wall', false, true); } } catch (error) {} }
setInterval(follow, 2000);

// Nova shares this window. Her page is loaded behind the wall as soon as she answers, without being asked
// for, and stays loaded, so she hears and talks whichever of the two is showing and swapping is instant.
// Which of the two is up is kept by the server ("view" in the state), so it survives a restart and Nova can
// put herself up when she starts.
const NOVA = 'http://127.0.0.1:8777';
const nova = document.getElementById('nova'), swapButton = document.getElementById('swap'), swapNote = document.getElementById('swap-note');
let live = '';   // what OBS is doing ("streaming", "recording"), for its button
let full = false;  // whether a view over the charts takes the whole wall, strip and movers too (the Stream Deck's key)
let view = 'wall', seen = 0;   // seen: the newest state version whose view has been applied
// The connection to her. Her page reports what she is doing every two seconds (web/app.js in her folder) and
// looks after its own link to her server: it reconnects, and reloads itself when she has been restarted. So
// while it reports, it is left alone. While it is silent the wall asks her server whether it is there, and
// loads the page when she has just come up, or (a few times at most) when a page that should be there is not.
let page = null, heard = 0, loadedAt = 0, up = false, tries = 0;
const alive = () => Date.now() - heard < 8000;
// Her page grows over a long uptime (it had reached 1.3 GB after half a day behind the charts). So once it
// has been up for a few hours it is loaded afresh, but only while she is hidden and has been quiet for a
// while: not hearing, speaking, thinking, working or waiting on you. Nothing she keeps lives in the page.
const FRESHEN_AFTER = 3 * 3600e3, QUIET_FOR = 10 * 60e3;
let lastActive = 0;
const doingSomething = (p) => p && (p.hearing || p.transcribing || p.speaking || p.busy || p.working || p.asking || p.queued);
// Tell her page whether she is the one showing: behind the charts it stops drawing her. docked: she has only
// the tiles' place, with the heart still in view beside her, so her page needs no button back to the charts.
// Over the whole wall (full) the heart is covered, and she shows her button.
const tellNova = () => { try { nova.contentWindow?.postMessage({wall: 'view', shown: view === 'nova', docked: !full}, NOVA); } catch (error) {} };
function freshen() {
  if (view === 'nova' || !alive() || !loadedAt || Date.now() - loadedAt < FRESHEN_AFTER || Date.now() - lastActive < QUIET_FOR) return false;
  loadedAt = Date.now(); tries = 0;
  nova.src = NOVA + '/?wall=' + loadedAt;
  return true;
}
function novaStatus() {
  const [text, tone, more] =
    !alive() ? (up && loadedAt ? ['connecting', '', 'her page is loading'] : ['offline', 'off', 'disconnected: she is not running; the wall connects by itself when she starts']) :
    !page.link ? ['offline', 'off', 'disconnected: her page has lost her; it is reconnecting'] :
    page.hearing ? ['hearing you', 'on', ''] :
    page.transcribing ? ['hearing you', 'on', 'working out what you said'] :
    page.speaking ? ['speaking', 'busy', ''] :
    page.working ? ['working', 'busy', 'running a task'] :
    page.busy ? ['thinking', 'busy', ''] :
    page.mic && page.waiting ? ['needs a click', 'off', 'click her page once so it can use sound'] :
    page.mic ? ['listening', 'on', ''] :
    page.stt ? ['mic off', 'off', 'idle, not listening'] : ['idle', '', 'no speech recognition'];
  swapButton.className = tone;
  swapButton.title = `${view === 'nova' ? 'Back to the charts' : 'Show Nova over the charts'} (${more && more !== text ? `${text}: ${more}` : text})`;
}
async function tendNova() {
  if (!alive()) {
    const was = up;
    try { await fetch(NOVA + '/api/status', {mode: 'no-cors', signal: AbortSignal.timeout(2500)}); up = true; } catch (error) { up = false; }
    if (up && !alive() && (!was || !loadedAt || (Date.now() - Math.max(heard, loadedAt) > 20000 && tries < 3))) {
      tries = was && loadedAt ? tries + 1 : 0;
      loadedAt = Date.now();
      nova.src = NOVA + '/?wall=' + loadedAt;   // a new address each time, so a page that failed is not kept
    }
  } else freshen();
  novaStatus();
}
addEventListener('message', (event) => {
  if (event.origin !== NOVA || event.source !== nova.contentWindow) return;
  if (event.data?.nova === 'mic') {   // her microphone was switched: passed on, so the Stream Deck and the left strip show it at once
    if (!PREVIEW) fetch('/api/action', {method: 'POST', body: JSON.stringify({do: 'mic-is', on: !!event.data.on})}).catch(() => {});
    return;
  }
  if (event.data?.nova !== 'status') return;
  page = event.data; heard = Date.now(); up = true; tries = 0;
  if (doingSomething(page)) lastActive = heard;
  tellNova();   // every report gets the answer, so a page that has just loaded learns it at once
  novaStatus();
});
if (!PREVIEW) { setInterval(tendNova, 3000); tendNova(); }
// told: the server said so, and is not told back (an echo could undo a newer change, with the dial turning fast).
function put(next, told) {
  view = next;
  if (next !== 'wall') { closePicker(); endDrag(); }
  siteButton.classList.toggle('on', next === 'site');
  musicButton.classList.toggle('on', next === 'music');
  musicTitle();
  for (const [name, app] of Object.entries(APPS)) {
    app.button.classList.toggle('on', next === name);
    app.button.title = (name === 'obs' && live ? `OBS is ${live}. ` : '') + (next === name ? 'Back to the charts' : `Show ${app.label} over the charts (starts it if it is not running)`);
  }
  nova.hidden = next !== 'nova';
  showStatus(next === 'status');
  swapButton.setAttribute('aria-pressed', next === 'nova');
  novaStatus();
  tellNova();
  if (PREVIEW || told) return;
  seen = Infinity;   // until the server has the change, an older state must not undo it
  fetch('/api/action', {method: 'POST', body: JSON.stringify({do: 'view', view: next})})
    .then((reply) => reply.json()).then((s) => { seen = s.version || 0; follow(); }, () => { seen = 0; });
}
function setFull(on) {
  if (full === !!on) return;
  full = !!on;
  document.body.classList.toggle('full', full);
  tellNova();
}
function sayProblem(text) {
  swapNote.textContent = text;
  swapNote.hidden = false;
  clearTimeout(swapNote.hide);
  swapNote.hide = setTimeout(() => { swapNote.hidden = true; }, 5000);
}
function show(next, asked, told) {
  if (next === view) return;
  if (next === 'nova' && !(loadedAt && (alive() || up))) {
    // Her page is not there to show. When the saved view asked for her (a restart, or her own start-up),
    // leave it asking: the next check tries again. A click says why.
    if (asked) {
      sayProblem('Nova isn\'t running. Start her with run.bat; the wall connects to her by itself.');
    }
    return;
  }
  put(next, told);
}
swapButton.addEventListener('click', () => show(view === 'nova' ? 'wall' : 'nova', true));
// The status page (Nova serves it) takes the tiles' place. It is loaded when it is shown and dropped a minute
// after it was last up, so it costs nothing behind the charts and is still there when the views go round.
const healthButton = document.getElementById('health'), statusPage = document.getElementById('status');
let statusUp = false, statusDrop = null;
function showStatus(on) {
  if (on) { clearTimeout(statusDrop); if (!statusUp) statusPage.src = NOVA + '/status'; statusUp = true; }
  else if (!statusPage.hidden) statusDrop = setTimeout(() => { statusPage.src = 'about:blank'; statusUp = false; }, 60e3);
  statusPage.hidden = !on;
  healthButton.classList.toggle('on', on);
  healthButton.title = on ? 'Back to the charts' : 'Show the status page over the charts';
}
healthButton.addEventListener('click', () => show(view === 'status' ? 'wall' : 'status', true));
// The site button is there while a site is set on the control page. The site is a window of its own that
// market_wall.py lays over the chart tiles, and only them, while the view is "site": this strip stays in
// view, so the same button brings the charts back. The page tells the server where its tiles are.
const siteButton = document.getElementById('site');
// Programs shown over the charts in their own window, by view name: its button and what to call it.
const APPS = {exodus: {button: document.getElementById('wallet'), label: 'Exodus'}, obs: {button: document.getElementById('obs'), label: 'OBS'}};
function setSite(site) {
  const on = !!site?.url;
  if (on) { let host = site.url; try { host = new URL(site.url).host; } catch (error) {} siteButton.title = view === 'site' ? 'Back to the charts' : `Show ${site.name || 'the site'} over the charts (${host})`; siteButton.setAttribute('aria-label', siteButton.title); }
  siteButton.hidden = !on;
}
siteButton.addEventListener('click', () => show(view === 'site' ? 'wall' : 'site', true));
// The music button shows the music site's player over the chart tiles, in a window of its own that
// market_wall.py keeps (signed in once, like the site). The player goes on playing behind the charts: the
// button is green while a song plays and its note names the song. A right-click plays or pauses without
// leaving the charts; with the player not open yet, it opens it.
const musicButton = document.getElementById('music');
let music = {};   // what the music window last said: open, playing, title, artist
function musicTitle() {
  const song = [music.artist, music.title].filter(Boolean).join(' - ');
  musicButton.title = (song ? `${music.playing ? 'Playing' : 'Paused'}: ${song}. ` : '') +
    (view === 'music' ? 'Back to the charts' : 'Show the music player over the charts') +
    (music.open ? `. Right-click to ${music.playing ? 'pause' : 'play'}` : '');
  musicButton.setAttribute('aria-label', musicButton.title);
}
function setMusic(now) {
  music = now || {};
  musicButton.classList.toggle('live', !!music.playing);
  musicTitle();
}
musicButton.addEventListener('click', () => show(view === 'music' ? 'wall' : 'music', true));
musicButton.addEventListener('contextmenu', (event) => {
  event.preventDefault();
  if (PREVIEW) return;
  if (!music.open) return show('music', true);
  fetch('/api/music', {method: 'POST', body: JSON.stringify({do: 'toggle'})}).then(() => setTimeout(follow, 1500), () => {});
});
function reportTiles() {
  if (PREVIEW) return;
  const box = grid.getBoundingClientRect();
  fetch('/api/area', {method: 'POST', body: JSON.stringify({left: box.left, top: box.top, width: box.width, height: box.height, scale: devicePixelRatio, page: [innerWidth, innerHeight]})}).catch(() => {});
}
new ResizeObserver(reportTiles).observe(grid);
setInterval(reportTiles, 10000);   // and again now and then: a restarted server has forgotten
// OBS's button turns green while OBS is streaming or recording (the server reads that from OBS's own log),
// and its note says which, so being live is never a surprise.
function setLive(doing) {
  const now = (doing || []).join(' and ');
  if (now === live) return;
  live = now;
  APPS.obs.button.classList.toggle('live', !!live);
  APPS.obs.button.title = (live ? `OBS is ${live}. ` : '') + APPS.obs.button.title.replace(/^OBS is [a-z ]+\. /, '');
}
// An app's button (the wallet for Exodus, the lens for OBS) shows it over the chart tiles, the way the site
// button shows the site: market_wall.py starts the app if it is not running and lays its window over the
// tiles while the view carries its name; pressed again, it brings the charts back. Only the window is moved:
// nothing in it is read. A failure is said in the note under the strip for a few seconds.
for (const [name, app] of Object.entries(APPS)) app.button.addEventListener('click', async () => {
  if (PREVIEW) return;
  if (view === name) return show('wall', true);
  let problem = '';
  seen = Infinity;
  try {
    const reply = await fetch('/api/action', {method: 'POST', body: JSON.stringify({do: name})});
    const s = await reply.json().catch(() => ({}));
    if (!reply.ok) problem = s.error || `${app.label} could not be opened.`;
    seen = s.version || 0;
  } catch (error) { seen = 0; problem = 'The wall is restarting. Try the button again in a moment.'; }
  if (!problem) return show(name, true, true);
  sayProblem(problem);
});
// The button on Nova's own page asks for the wall back.
addEventListener('message', (event) => { if (event.origin === NOVA && event.data === 'show-wall') show('wall'); });

// Live prices: the server pushes every trade it hears the moment it arrives. The price, the change and the
// newest candle are updated in place; nothing waits for a refresh.
const pending = new Set();
const REDRAW_GAP = 1000;   // a tile's whole chart is drawn again at most this often
function paint() {
  const now = Date.now();
  for (const symbol of pending) {
    const tile = tiles.get(symbol), el = element(symbol);
    if (!tile || !el) continue;
    const price = el.querySelector('.price'), change = el.querySelector('.change'), box = el.querySelector('.chart');
    price.innerHTML = money(tile.price, tile.currency);
    change.innerHTML = changeText(tile);
    change.className = 'change ' + (tile.change >= 0 ? 'up' : 'down');
    if (repaint(tile, el)) continue;
    const wait = (tile.redrawn || 0) + REDRAW_GAP - now;
    if (wait > 0) {
      // Too soon for another full drawing: do it once the gap is over, with the newest price by then.
      if (!tile.redrawLater) tile.redrawLater = setTimeout(() => { tile.redrawLater = null; if (!pending.size) requestAnimationFrame(paint); pending.add(symbol); }, wait);
      continue;
    }
    tile.redrawn = now;
    box.querySelector('.g').outerHTML = graphics(tile);
  }
  pending.clear();
}
function listen() {
  const source = new EventSource('/api/stream');
  source.onmessage = (event) => {
    const tick = JSON.parse(event.data);
    if (tick.look) { if (!PREVIEW && tick.version >= seen) { seen = tick.version; setFull(tick.full); show(tick.look, false, true); } return; }   // the view was changed from outside this page (the Stream Deck)
    if ('mic' in tick) {   // Nova's microphone, from the Stream Deck: her page has the switch
      if (!PREVIEW) nova.contentWindow?.postMessage({wall: 'mic', on: tick.mic}, NOVA);
      return;
    }
    const tile = tiles.get(tick.symbol), chip = strip.get(tick.symbol);
    if (tick.ext) {
      if (tile) { tile.ext = tick.ext; const el = element(tick.symbol)?.querySelector('.ext'); if (el) el.innerHTML = extText(tile); }
      return;
    }
    if (chip) {  // a futures or macro number in the strip
      chip.price = tick.price;
      chip.change = chip.day_start ? (tick.price / chip.day_start - 1) * 100 : 0;
      const el = document.querySelector(`.fut[data-symbol="${CSS.escape(tick.symbol)}"]`);
      if (el) { el.querySelector('.p').textContent = plain(chip.price); const c = el.querySelector('.c'); c.textContent = signed(chip.change); c.className = 'c ' + (chip.change >= 0 ? 'up' : 'down'); }
    }
    if (!tile) return;
    tile.price = tick.price;
    tile.change = tile.day_start ? (tick.price / tile.day_start - 1) * 100 : 0;   // always today's change
    const last = tile.candles?.[tile.candles.length - 1];
    if (last) { last[3] = tick.price; last[1] = Math.max(last[1], tick.price); last[2] = Math.min(last[2], tick.price); }
    if (!pending.size) requestAnimationFrame(paint);  // at most one redraw per frame, however fast ticks arrive
    pending.add(tick.symbol);
  };
  source.onerror = () => { source.close(); setTimeout(listen, 2000); };
}

// The wall shows every symbol on one range. The mouse wheel over a tile is a temporary look at that one
// symbol on another range (down for longer, up for shorter); a few seconds after the pointer leaves, the
// tile goes back to the wall's range. Nothing is saved.
const peeks = new Map();   // symbol -> {range, leave: timer}
document.addEventListener('wheel', (event) => {
  if (event.target.closest?.('#side, #picker')) return;   // the movers lists and the search results scroll normally
  event.preventDefault();
  const el = event.target.closest?.('.tile[data-symbol]'), symbol = el?.dataset.symbol, tile = tiles.get(symbol);
  if (!tile) return;
  const peek = peeks.get(symbol) || {range: tile.range, leave: null, settle: null};
  const next = ranges[Math.min(ranges.length - 1, Math.max(0, ranges.indexOf(peek.range) + (event.deltaY > 0 ? 1 : -1)))];
  if (!next || next === peek.range) return;
  peek.range = next;
  peeks.set(symbol, peek);
  el.classList.add('changing');
  el.querySelector('.tag').textContent = SPAN[next] || next;
  clearTimeout(peek.settle);
  peek.settle = setTimeout(() => poll(true), 200);   // one fetch once the wheel stops turning
}, {passive: false});
grid.addEventListener('mouseover', (event) => {
  // Entering a tile cancels its pending return; leaving one starts it.
  const symbol = event.target.closest?.('.tile[data-symbol]')?.dataset.symbol;
  for (const [key, peek] of peeks) {
    clearTimeout(peek.leave);
    if (key !== symbol) peek.leave = setTimeout(() => { peeks.delete(key); poll(true); }, 5000);
  }
});
grid.addEventListener('mouseleave', () => {
  for (const [key, peek] of peeks) { clearTimeout(peek.leave); peek.leave = setTimeout(() => { peeks.delete(key); poll(true); }, 5000); }
});
let pointer = null;  // where the mouse last was, so the read-out survives a redraw
function readout(target, clientX) {
  const box = target?.closest?.('.chart'), symbol = box?.closest('.tile')?.dataset.symbol, tile = tiles.get(symbol);
  for (const other of grid.querySelectorAll('.chart.hover')) if (other !== box) other.classList.remove('hover');
  if (!tile?.candles?.length) return;
  const area = box.querySelector('.plot').getBoundingClientRect(), count = tile.candles.length;
  const index = Math.min(count - 1, Math.max(0, Math.floor(((clientX - area.left) / area.width - .02) / .96 * count)));
  const [open, high, low, close, time, traded] = tile.candles[index];
  const x = (.02 + (index + 0.5) / count * .96) * area.width, tip = box.querySelector('.tip');
  box.querySelector('.cross').style.left = `${x}px`;
  // The candle's high in green and low in red, no letters; the close is coloured by the candle's direction.
  tip.innerHTML = `<b>${when(time, tile.range)}</b> &nbsp;<b class="${close >= open ? 'up' : 'down'}">${plain(close)}</b><br>` +
    `<b class="up">${plain(high)}</b> &nbsp;<b class="down">${plain(low)}</b>${traded ? ` &nbsp;<span>Vol ${compact(traded)}</span>` : ''}`;
  box.classList.add('hover');
  // Keep the label inside the tile: to the right of the hairline, or to its left near the right edge.
  const width = tip.offsetWidth;
  tip.style.left = `${x + 8 + width > area.width ? Math.max(0, x - 8 - width) : x + 8}px`;
}
grid.addEventListener('mousemove', (event) => { pointer = [event.clientX, event.clientY]; readout(event.target, event.clientX); });
grid.addEventListener('mouseleave', () => { pointer = null; for (const box of grid.querySelectorAll('.chart.hover')) box.classList.remove('hover'); });
// A right-click on a tile opens a box beside the pointer that searches companies, funds and coins by name or
// ticker; the one chosen takes that tile's place. Arrows and Enter work as well as a click, Escape or a click
// elsewhere closes it. The box is outside the grid, so a redraw of the tiles leaves it and its text alone.
const picker = document.getElementById('picker'), pickerQuery = document.getElementById('picker-query'), pickerResults = document.getElementById('picker-results'), pickerNote = document.getElementById('picker-note');
let picking = null;   // {old: the symbol being replaced, found: results, text: what they answer, at: the highlighted one, saving}
let pickerWait = null;
function markPicked() { for (const el of grid.children) el.classList.toggle('picked', !!picking && el.dataset.symbol === picking.old); }
function pickerSay(text, bad) { pickerNote.textContent = text; pickerNote.className = bad ? 'bad' : ''; }
function openPicker(symbol, x, y) {
  clearTimeout(pickerWait);
  picking = {old: symbol, found: [], text: '', at: -1, saving: false};
  document.getElementById('picker-old').textContent = short(symbol);
  document.getElementById('picker-name').textContent = tiles.get(symbol)?.name || '';
  pickerQuery.value = '';
  drawFound();
  pickerSay('');
  picker.hidden = false;
  picker.style.left = `${Math.max(6, Math.min(x, innerWidth - picker.offsetWidth - 6))}px`;
  picker.style.top = `${Math.max(6, Math.min(y, innerHeight - picker.offsetHeight - 6))}px`;
  markPicked();
  pickerQuery.focus();
}
function closePicker() {
  if (!picking) return;
  clearTimeout(pickerWait);
  picking = null;
  picker.hidden = true;
  markPicked();
}
const onWall = (symbol) => [...grid.children].some((el) => el.dataset.symbol === symbol);
function drawFound() {
  pickerResults.classList.remove('old');
  pickerResults.innerHTML = picking.found.map((item, i) => {
    const have = onWall(item.symbol);
    return `<div class="found${have ? ' have' : ''}" id="found-${i}" role="option" aria-disabled="${have}" data-n="${i}" title="${esc(item.name)}"><b>${esc(item.symbol)}</b><span>${esc(item.name || item.symbol)}</span>` +
      `<small>${esc([item.kind === 'Equity' ? 'Stock' : item.kind === 'Etf' ? 'ETF' : item.kind, item.exchange, have ? 'on the wall' : ''].filter(Boolean).join(' · '))}</small></div>`;
  }).join('');
  // The best match only: when that one is on the wall already, Enter must not take the next one unasked.
  highlight(picking.found.length && !onWall(picking.found[0].symbol) ? 0 : -1);
}
function highlight(n) {
  picking.at = n;
  for (const row of pickerResults.children) { const on = +row.dataset.n === n; row.classList.toggle('at', on); row.setAttribute('aria-selected', on); if (on) row.scrollIntoView({block: 'nearest'}); }
  if (n >= 0) pickerQuery.setAttribute('aria-activedescendant', `found-${n}`); else pickerQuery.removeAttribute('aria-activedescendant');
}
async function findSymbols() {
  clearTimeout(pickerWait);
  const mine = picking, text = pickerQuery.value.trim();
  const current = () => picking === mine && pickerQuery.value.trim() === text;   // an answer to older text is dropped
  if (!text) { mine.found = []; mine.text = ''; drawFound(); return pickerSay(''); }
  try {
    const reply = await fetch('/api/search?q=' + encodeURIComponent(text)), data = await reply.json();
    if (!current()) return;
    if (!reply.ok) throw new Error();
    // Yahoo mixes futures and currency pairs in between the companies: those go last.
    const last = (item) => ['Future', 'Currency', 'Option'].includes(item.kind) ? 1 : 0;
    mine.found = data.results.sort((a, b) => last(a) - last(b));
    mine.text = text;
    drawFound();
    pickerSay(!mine.found.length ? 'Nothing found.' : onWall(mine.found[0].symbol) ? `${mine.found[0].symbol} is already on the wall.` : '');
  } catch (error) { if (current()) { mine.found = []; mine.text = ''; drawFound(); pickerSay('The search did not answer. Try again.', true); } }
}
async function choose(n) {
  const mine = picking, item = mine?.found[n];
  if (!item || mine.saving || onWall(item.symbol)) return;
  if (PREVIEW) return pickerSay('This is a preview: nothing is changed.');
  mine.saving = true;
  pickerSay(`Loading ${item.symbol}...`);
  let problem = '';
  try {
    const reply = await fetch('/api/action', {method: 'POST', body: JSON.stringify({do: 'replace', old: mine.old, symbol: item.symbol, name: item.name})});
    if (!reply.ok) problem = (await reply.json().catch(() => ({}))).error || 'The card could not be replaced.';
  } catch (error) { problem = 'The wall is restarting. Try again in a moment.'; }
  mine.saving = false;
  if (problem) { if (picking === mine) pickerSay(problem, true); return; }
  clearTimeout(peeks.get(mine.old)?.leave);
  peeks.delete(mine.old);
  await poll(true);
  if (picking === mine) closePicker();
}
grid.addEventListener('contextmenu', (event) => {
  const symbol = event.target.closest?.('.tile[data-symbol]')?.dataset.symbol;
  if (!symbol) return;
  event.preventDefault();
  openPicker(symbol, event.clientX, event.clientY);
});
// A tile dragged onto another one changes places with it. The tile follows the mouse and the one it would swap
// with is marked; let go anywhere else, or Escape, and nothing has changed. It starts only once the mouse has
// gone DRAG_FROM pixels with the button down, so a click with an unsteady hand is still a click. Prices go on
// moving meanwhile, and a redraw of the tiles picks the drag up again (holdDrag).
const DRAG_FROM = 8;
let drag = null;   // {symbol, x, y: where it was pressed, dx, dy: how far it is, place: its place in the grid, count: of how many, over: the tile it would swap with, id: the pointer, on: past DRAG_FROM, saving}
const place = (symbol) => [...grid.children].findIndex((el) => el.dataset.symbol === symbol);
function markDrag() {
  for (const el of grid.children) {
    const held = !!drag?.on && el.dataset.symbol === drag.symbol;
    el.classList.toggle('held', held);
    el.classList.toggle('landing', !!drag?.on && !held && el.dataset.symbol === drag.over);
    el.style.transform = held ? `translate(${drag.dx}px, ${drag.dy}px) scale(.94)` : '';
  }
}
function holdDrag() {
  // The cards changed under the drag (the control page): the one in hand is gone or stands elsewhere, or the grid may have other columns.
  if (place(drag.symbol) !== drag.place || grid.children.length !== drag.count) return endDrag();
  if (drag.over && place(drag.over) < 0) drag.over = null;
  markDrag();
}
function endDrag() {
  if (!drag) return;
  const {on, id} = drag;
  drag = null;   // first: letting go of the pointer reports back here
  if (!on) return;
  if (grid.hasPointerCapture(id)) grid.releasePointerCapture(id);
  grid.classList.remove('dragging');
  markDrag();
}
async function drop() {
  const mine = drag, {symbol, over} = mine;
  if (!over || PREVIEW) return endDrag();
  mine.saving = true;   // the tile stays where it was let go until the server has the new order
  let problem = '', order = null;
  try {
    const reply = await fetch('/api/action', {method: 'POST', body: JSON.stringify({do: 'swap', symbol, with: over}), signal: AbortSignal.timeout(5000)});
    const answer = await reply.json().catch(() => ({}));
    if (reply.ok) order = Array.isArray(answer.symbols) ? answer.symbols : []; else problem = answer.error || 'The cards could not be swapped.';
  } catch (error) { problem = 'The wall did not answer. Try again in a moment.'; }
  if (order) {
    drawn = asked;   // a board asked for before this still has the old order
    for (const entry of order) { const el = element(entry?.symbol); if (el) grid.append(el); }
  }
  if (drag === mine) endDrag();
  if (problem) sayProblem(problem);
  poll(true);
}
grid.addEventListener('pointerdown', (event) => {
  const symbol = event.target.closest?.('.tile[data-symbol]')?.dataset.symbol;
  if (drag?.saving || !symbol || event.button !== 0 || event.pointerType !== 'mouse') return;
  endDrag();   // one whose end was never heard of
  drag = {symbol, x: event.clientX, y: event.clientY, dx: 0, dy: 0, place: place(symbol), count: grid.children.length, over: null, id: event.pointerId, on: false, saving: false};
});
addEventListener('pointermove', (event) => {
  if (!drag || drag.saving || event.pointerId !== drag.id) return;
  if (!(event.buttons & 1)) return endDrag();   // the button came up where the page could not see it
  drag.dx = event.clientX - drag.x; drag.dy = event.clientY - drag.y;
  if (!drag.on) {
    if (Math.hypot(drag.dx, drag.dy) < DRAG_FROM) return;
    if (place(drag.symbol) !== drag.place) return endDrag();
    drag.on = true;
    grid.setPointerCapture(drag.id);   // followed outside the window too
    grid.classList.add('dragging');
    for (const box of grid.querySelectorAll('.chart.hover')) box.classList.remove('hover');
    markDrag();   // the tile in hand lets the pointer through to the one below it
  }
  drag.over = document.elementFromPoint(event.clientX, event.clientY)?.closest('#grid .tile[data-symbol]')?.dataset.symbol || null;
  markDrag();
});
addEventListener('pointerup', (event) => { if (drag && !drag.saving && event.pointerId === drag.id) { if (drag.on) drop(); else endDrag(); } });
addEventListener('pointercancel', () => { if (!drag?.saving) endDrag(); });
grid.addEventListener('lostpointercapture', () => { if (!drag?.saving) endDrag(); });
addEventListener('keydown', (event) => { if (event.key === 'Escape' && drag?.on && !drag.saving) { event.preventDefault(); endDrag(); } });
addEventListener('contextmenu', (event) => { if (drag?.on) { event.preventDefault(); event.stopPropagation(); } }, true);   // no search box in the middle of a drag
pickerQuery.addEventListener('input', () => {
  clearTimeout(pickerWait);
  pickerResults.classList.add('old');
  pickerWait = setTimeout(findSymbols, 250);
});
picker.addEventListener('keydown', (event) => {
  if (event.isComposing) return;
  if (event.key === 'Escape') { event.preventDefault(); return closePicker(); }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    const step = event.key === 'ArrowDown' ? 1 : -1, found = picking.found;
    let n = picking.at + step;
    while (found[n] && onWall(found[n].symbol)) n += step;
    if (found[n]) highlight(n);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    // Only what is listed for the text as it stands: with a search still on its way, Enter hurries it instead.
    if (picking.text && picking.text === pickerQuery.value.trim()) choose(picking.at); else findSymbols();
  }
});
pickerResults.addEventListener('mousemove', (event) => { const row = event.target.closest('.found:not(.have)'); if (row && +row.dataset.n !== picking.at) highlight(+row.dataset.n); });
pickerResults.addEventListener('mousedown', (event) => { if (event.target !== pickerResults) event.preventDefault(); });   // the text keeps the focus
pickerResults.addEventListener('click', (event) => { const row = event.target.closest('.found'); if (row && picking.text === pickerQuery.value.trim()) choose(+row.dataset.n); });
document.addEventListener('pointerdown', (event) => { if (picking && !picker.contains(event.target)) closePicker(); });
// Safety net for the whole page, as on the Stream Wall: whatever the renderer holds on to (it reached ~710 MB
// and ~5,400 handles), a page that has been up 20 hours loads itself again, but only unseen or at night: while
// another window (the site, the music, Exodus, OBS) covers the charts, or else at 5 a.m. Never while Nova is showing, nor
// while she has been busy in the last minutes, since her page is part of this one. The view is kept by the
// server, so the wall comes back as it was.
const PAGE_BORN = Date.now(), PAGE_RELOAD_AFTER = 20 * 3600e3, PAGE_RELOAD_HOUR = 5;
setInterval(() => {
  if (Date.now() - PAGE_BORN < PAGE_RELOAD_AFTER || view === 'nova' || Date.now() - lastActive < QUIET_FOR) return;
  if (view !== 'wall' || new Date().getHours() === PAGE_RELOAD_HOUR) location.reload();
}, 60e3);
// The strip and the movers column. Strip prices also tick live; breadth and sectors follow the trades every 5 s, the movers every half minute.
const strip = new Map();
const signed = (value) => `${value >= 0 ? '+' : '−'}${Math.abs(value).toFixed(2)}%`;
let shownLists = '';
function renderExtras(data) {
  // An error answer (the server could not reach Yahoo) has no strip: keep what is shown, and keep the strip's
  // live prices going (clearing first left them dead until the next good answer).
  if (!Array.isArray(data?.strip)) return;
  const old = new Set(data.stale || []), late = (name) => old.has(name) ? ' stale' : '';
  const lateNote = (name) => old.has(name) ? ' (not refreshed for a while: these numbers are old)' : '';
  strip.clear();
  for (const item of data.strip) strip.set(item.symbol, item);
  const futures = data.strip.map((item) => `<div class="fut${item.open ? ' live' : ''}${item.late ? ' late' : ''}${item.estimate ? ' est' : ''}" title="${item.late ? '10 minutes late: no live price right now' : item.estimate ? 'Live, worked out from OANDA\'s price. The exchange\'s own is 10 minutes late.' : ''}" data-symbol="${esc(item.symbol)}"><div class="l">${item.estimate ? "≈ " : ""}${esc(item.label)}</div><div class="v"><span class="p">${plain(item.price)}</span><span class="c ${item.change >= 0 ? 'up' : 'down'}">${signed(item.change)}</span></div></div>`).join('');
  const b = data.breadth;
  const tint = (change) => `rgba(${change >= 0 ? '127,191,143' : '224,108,108'},${Math.min(0.46, 0.07 + Math.abs(change) / 3 * 0.39).toFixed(2)})`;
  const sectors = (data.sectors || []).map((s) => `<div class="sec" style="--heat:${tint(s.change)}" title="${esc(s.name)} sector"><span class="l">${esc(s.name)}</span><b>${signed(s.change)}</b></div>`).join('');
  document.getElementById('strip-data').innerHTML =`<div class="futures">${futures}</div>` +
    `<div class="breadth"><div class="bcell${late('breadth')}"><span class="l">S&amp;P 100 breadth</span>${b ? `<span class="v" title="${b.up} of the ${b.of} members are up today, ${b.down} are down${lateNote('breadth')}"><span class="up">${b.up} up</span><span class="down">${b.down} down</span></span><i class="split"><i style="width:${(b.up / Math.max(1, b.up + b.down) * 100).toFixed(1)}%"></i></i>` : '<span class="wait">waiting for data</span>'}</div><div class="sectors${late('sectors')}">${sectors}</div></div>`;
  const list = (key, title, items) => {
    if (!items?.length) return '';
    const biggest = Math.max(...items.map((m) => Math.abs(m.change)), 0.01);
    return `<section class="list${late(key)}" title="${old.has(key) ? title + lateNote(key) : ''}"><h3>${title}<small>${items.length}</small></h3><div class="rows" data-list="${key}">` + items.map((m) => {
      const width = (Math.abs(m.change) / biggest * 100).toFixed(1), tone = m.change >= 0 ? '127,191,143' : '224,108,108';
      return `<div class="mover" title="${esc(m.name)}" style="background:linear-gradient(to left, rgba(${tone},.13) ${width}%, transparent ${width}%)"><b>${esc(m.symbol)}</b><span>${m.price != null ? plain(m.price) : ''}</span><i class="${m.change >= 0 ? 'up' : 'down'}">${signed(m.change)}</i></div>`;
    }).join('') + '</div></section>';
  };
  // A refresh keeps each list where it was scrolled to.
  const side = document.getElementById('side');
  const kept = Object.fromEntries([...side.querySelectorAll('.rows')].map((rows) => [rows.dataset.list, rows.scrollTop]));
  const lists = JSON.stringify([data.movers, data.stale]);
  if (lists === shownLists) return;   // hundreds of rows: rebuilt only when they changed
  shownLists = lists;
  side.innerHTML = list('gainers', 'Top gainers', data.movers?.gainers) + list('losers', 'Top losers', data.movers?.losers) + list('active', 'Most active', data.movers?.active);
  for (const rows of side.querySelectorAll('.rows')) rows.scrollTop = kept[rows.dataset.list] || 0;
}
// Show a list's scrollbar while it scrolls and for a moment after.
document.getElementById('side').addEventListener('scroll', (event) => {
  const rows = event.target;
  rows.classList.add('scrolling');
  clearTimeout(rows.hideBar);
  rows.hideBar = setTimeout(() => rows.classList.remove('scrolling'), 900);
}, true);
async function extras() {
  try { renderExtras(await (await fetch('/api/extras')).json()); } catch (error) { /* keep what is shown */ }
  setTimeout(extras, 5000);
}
poll();
listen();
extras();
