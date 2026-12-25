/* Market Wall control page. Served by market_wall.py at "/"; BASE lets another server host it under a prefix
   (by setting data-base on <html>), the way NewsMap hosts the Stream Wall's page. */
(() => {
  const BASE = document.documentElement.dataset.base || '';
  const $ = (id) => document.getElementById(id);
  const REMOVE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  let state = null, dragged = null, toastTimer = null;

  function toast(text, error) {
    const el = $('toast');
    el.textContent = text; el.className = 'show' + (error ? ' error' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = ''; }, error ? 5000 : 2200);
  }
  async function api(path, body) {
    const response = await fetch(BASE + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'The market wall did not answer.');
    return data;
  }
  const run = (body, done) => api('/api/action', body).then((next) => { render(next); if (done) toast(done); }).catch((error) => toast(error.message, true));
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text != null) node.textContent = text; return node; };

  function render(next) {
    state = next;
    $('count').textContent = `${state.symbols.length} of ${state.limit} tiles`;
    $('ranges').replaceChildren(...state.ranges.map((range) => {
      const button = el('button', range === state.range ? 'on' : '', range === '1D' ? 'Intraday' : range);
      button.title = range === '1D' ? 'Today in 5-minute candles' : /H$/.test(range) ? `The last ${parseInt(range)} hours of trading` : `The last ${range}`;
      button.type = 'button';
      button.onclick = () => run({ do: 'range', range });
      return button;
    }));
    $('symbols').replaceChildren(...state.symbols.map((entry, i) => {
      const row = el('li'), drop = el('button');
      row.draggable = true;
      row.ondragstart = () => { dragged = i; };
      row.ondragover = (event) => { event.preventDefault(); row.classList.add('over'); };
      row.ondragleave = () => row.classList.remove('over');
      row.ondrop = (event) => { event.preventDefault(); row.classList.remove('over'); if (dragged !== null && dragged !== i) run({ do: 'move', from: dragged, to: i }); dragged = null; };
      drop.type = 'button'; drop.innerHTML = REMOVE; drop.title = `Remove ${entry.symbol}`; drop.setAttribute('aria-label', drop.title);
      drop.onclick = () => run({ do: 'remove', symbol: entry.symbol }, `${entry.symbol} removed`);
      row.append(el('span', 'tick', entry.symbol), el('span', 'what', entry.name), drop);
      return row;
    }));
    $('full').checked = !!state.full;
    // The site fields follow the saved values, except while one of them is being typed in.
    if (!$('site').contains(document.activeElement)) { $('site-name').value = state.site?.name || ''; $('site-url').value = state.site?.url || ''; $('site-width').value = state.site?.width || ''; }
    for (const row of $('results').children) if (row.dataset.symbol) row.classList.toggle('have', state.symbols.some((entry) => entry.symbol === row.dataset.symbol));
  }

  $('add').onsubmit = async (event) => {
    event.preventDefault();
    const text = $('query').value.trim();
    if (!text) { $('results').replaceChildren(); return; }
    try {
      const { results } = await api('/api/search?q=' + encodeURIComponent(text));
      if (!results.length) { $('results').replaceChildren(el('li', 'none', 'Nothing found for that search.')); return; }
      $('results').replaceChildren(...results.map((item) => {
        const row = el('li'), what = el('span', 'what', item.name);
        row.dataset.symbol = item.symbol;
        what.append(el('small', '', [item.kind, item.exchange].filter(Boolean).join(' · ')));
        row.append(el('span', 'tick', item.symbol), what, el('span', 'add', 'Add'));
        row.onclick = () => { if (!row.classList.contains('have')) run({ do: 'add', symbol: item.symbol, name: item.name }, `${item.symbol} added`); };
        return row;
      }));
      render(state);
    } catch (error) { toast(error.message, true); }
  };
  $('site').onsubmit = (event) => {
    event.preventDefault();
    document.activeElement?.blur();
    const url = $('site-url').value.trim();
    run({ do: 'site', name: $('site-name').value.trim(), url, width: $('site-width').value.trim() || null }, url ? 'Site saved' : 'Site button removed');
  };
  $('full').onchange = () => run({ do: 'full', on: $('full').checked });
  $('open').onclick = () => run({ do: 'open' }, 'Wall window opened');

  async function refresh() {
    // Picks up changes made in another tab without disturbing a drag.
    try { const next = await api('/api/state'); if (!state || next.version !== state.version) render(next); } catch { /* server restarting */ }
    setTimeout(refresh, 3000);
  }
  refresh();
})();
