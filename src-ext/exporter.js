/* Orion page-world exporter, adapted from src-js/export_boosteroid_catalogue.js.
 * Authentication stays in the existing tab and is never logged, persisted or sent to the extension.
 */
(() => {
'use strict';
if (location.origin !== 'https://cloud.boosteroid.com' || window.top !== window) return;
if (document.getElementById('list-boosteroid-export-panel')) return;

async function collectCatalogue(progress, signal, inspect = false) {
  const originalFetch = window.fetch;
  const originalOpen = XMLHttpRequest.prototype.open;
  const originalSetHeader = XMLHttpRequest.prototype.setRequestHeader;
  const originalSend = XMLHttpRequest.prototype.send;
  const xhrState = new WeakMap();
  let captured = false;
  let resolveHeaders;
  const headersReady = new Promise(resolve => { resolveHeaders = resolve; });
  const columns = ['id', 'title', 'is_free', 'price_status', 'collection',
    'developer', 'publisher', 'genres', 'genre_ids', 'unavailable',
    'store_urls', 'maintenance', 'controller_support', 'platforms',
    'price_type', 'url', 'launch_platforms'];

  function restore() {
    if (window.fetch === wrappedFetch) window.fetch = originalFetch;
    if (XMLHttpRequest.prototype.open === wrappedOpen) XMLHttpRequest.prototype.open = originalOpen;
    if (XMLHttpRequest.prototype.setRequestHeader === wrappedSetHeader) XMLHttpRequest.prototype.setRequestHeader = originalSetHeader;
    if (XMLHttpRequest.prototype.send === wrappedSend) XMLHttpRequest.prototype.send = originalSend;
  }
  function isCatalogueRequest(value) {
    try {
      const url = new URL(value, location.href);
      return url.origin === location.origin && /^\/api\/v1\/boostore\/applications\/?$/.test(url.pathname);
    } catch { return false; }
  }
  function capture(url, incoming) {
    if (captured || signal.aborted || !isCatalogueRequest(url)) return;
    const headers = {};
    new Headers(incoming).forEach((value, key) => {
      if (['authorization', 'authorization-data', 'accept', 'accept-language'].includes(key)) headers[key] = value;
    });
    headers['accept-language'] = 'en-US,en;q=0.9';
    captured = true;
    restore();
    resolveHeaders(headers);
    progress('Catalogue request received. Collecting games…');
  }
  function wrappedFetch(input, init) {
    const url = input instanceof Request ? input.url : String(input);
    if (isCatalogueRequest(url)) {
      const headers = new Headers(input instanceof Request ? input.headers : undefined);
      new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
      capture(url, headers);
    }
    return originalFetch.apply(this, arguments);
  }
  function wrappedOpen(method, url) {
    xhrState.delete(this);
    if (isCatalogueRequest(url)) xhrState.set(this, {url: String(url), headers: {}});
    return originalOpen.apply(this, arguments);
  }
  function wrappedSetHeader(key, value) {
    const state = xhrState.get(this);
    if (state) state.headers[String(key).toLowerCase()] = String(value);
    return originalSetHeader.apply(this, arguments);
  }
  function wrappedSend() {
    const state = xhrState.get(this);
    if (state) capture(state.url, state.headers);
    return originalSend.apply(this, arguments);
  }
  window.fetch = wrappedFetch;
  XMLHttpRequest.prototype.open = wrappedOpen;
  XMLHttpRequest.prototype.setRequestHeader = wrappedSetHeader;
  XMLHttpRequest.prototype.send = wrappedSend;

  const sleep = ms => new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new Error('Export cancelled.')); return; }
    const cancel = () => { clearTimeout(timer); reject(new Error('Export cancelled.')); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', cancel); resolve(); }, ms);
    signal.addEventListener('abort', cancel, {once: true});
  });
  const cell = value => '"' + String(value ?? '').replaceAll('"', '""') + '"';
  // Use the API's platform names, not purchase-store keys or guessed IDs.
  function platformLookup(payload) {
    const data = payload?.data ?? payload;
    const items = Array.isArray(data) ? data : data && typeof data === 'object'
      ? Object.entries(data).map(([id, value]) => typeof value === 'string'
        ? {id, name: value} : {id, name: value?.name}) : [];
    const names = new Map(), conflicts = new Set();
    for (const item of items) {
      const id = String(item?.id ?? '');
      const name = typeof item?.name === 'string' ? item.name.trim() : '';
      if (!/^[1-9]\d*$/.test(id) || !name || /[|\r\n]/.test(name)) continue;
      if (names.has(id) && names.get(id) !== name) conflicts.add(id);
      names.set(id, name);
    }
    for (const id of conflicts) names.delete(id);
    return names;
  }
  function launchPlatforms(game, names) {
    const ids = Array.isArray(game.platform) ? game.platform : [];
    return [...new Set(ids.map(id => names.get(String(id))).filter(Boolean))].join('|');
  }
  function makeCsv(rows) {
    return '\uFEFF' + [columns, ...rows.map(row => columns.map(key => row[key]))]
      .map(row => row.map(cell).join(';')).join('\r\n');
  }
  // Diagnostic output contains field names from a metadata allowlist and type counts only.
  // Never serialize raw game objects, headers, arbitrary strings or URLs.
  function inspectFields(games) {
    const allowed = /^(?:id|name|title|developer|publisher|genre[s]?|stores?|platform[s]?|controller(?:Support)?|maintenance|unavailable|monetizeType|(?:image|cover|poster|banner|thumbnail|artwork|screenshot|picture|description|summary|release|added|created|updated|published|available|date|time)(?:s|Url|Urls|URL|Id|At|Date|Time|Timestamp|_url|_urls|_id|_at|_date|_time|_timestamp)?|(?:short|long|header|background|portrait|landscape)[_-]?(?:image|cover|description|artwork|banner)(?:Url|_url|s)?)$/i;
    const counts = Object.create(null);
    const typeOf = value => value === null ? 'null' : Array.isArray(value) ? 'array' : typeof value;
    for (const game of games) {
      if (!game || typeof game !== 'object' || Array.isArray(game)) continue;
      for (const [key, value] of Object.entries(game)) {
        if (!allowed.test(key)) continue;
        const entry = counts[key] ||= Object.create(null);
        const type = typeOf(value);
        entry[type] = (entry[type] || 0) + 1;
      }
    }
    return Object.fromEntries(Object.keys(counts).sort().map(key => [key, counts[key]]));
  }
  async function getJson(path, headers) {
    for (let attempt = 0; attempt < 3; attempt++) {
      if (signal.aborted) throw new Error('Export cancelled.');
      const response = await originalFetch.call(window, path, {headers, credentials: 'same-origin', redirect: 'error', signal});
      if (response.ok) return response.json();
      if ([401, 403].includes(response.status)) throw new Error('Session rejected. Log in again and retry.');
      if (attempt === 2 || (response.status !== 429 && response.status < 500)) {
        throw new Error('Boosteroid HTTP ' + response.status);
      }
      const wait = response.status === 429 ? 60000 : 5000;
      progress('Boosteroid retry in ' + wait / 1000 + ' seconds.');
      await sleep(wait);
    }
  }
  let timer;
  let cancelWait;
  try {
      progress('Change a catalogue filter without reloading (120 seconds).');
      const headers = await Promise.race([headersReady, new Promise((_, reject) => {
        cancelWait = () => reject(new Error('Export cancelled.'));
        signal.addEventListener('abort', cancelWait, {once: true});
        if (signal.aborted) cancelWait();
        timer = setTimeout(() => reject(new Error('No catalogue request received. Start again and change a filter without reloading.')), 120000);
      })]);
      clearTimeout(timer);
      if (inspect) {
        const samples = [];
        for (const [collection, label] of [[1, 'Catalogue'], [5, 'Install']]) {
          const payload = await getJson('/api/v1/boostore/applications?collection=' + collection + '&page=1&orderBy=new&paginate=50', headers);
          if (!Array.isArray(payload.data)) throw new Error('Unexpected applications response.');
          const games = payload.data.slice(0, 50);
          samples.push({collection: label, rows: games.length, fields: inspectFields(games)});
        }
        const report = {version: 1, scope: 'first page of each collection', samples};
        return {filename: 'boosteroid-field-inventory.json', content: JSON.stringify(report, null, 2), mime: 'application/json', inspection: true};
      }
      const genrePayload = await getJson('/api/v1/boostore/applications/genres', headers);
      if (!Array.isArray(genrePayload.data)) throw new Error('Unexpected genres response. No CSV exported.');
      const genreNames = new Map(genrePayload.data.map(g => [String(g.id), g.name]));
      let platformNames = new Map();
      try {
        platformNames = platformLookup(await getJson('/api/v1/boostore/applications/platforms', headers));
      } catch {
        progress('Platform lookup unavailable; launch-platform names will remain blank.');
      }
      if (!platformNames.size) progress('No platform names resolved from lookup.');
      const rows = [];
      const summaries = [];
      for (const [collection, label] of [[1, 'Catalogue'], [5, 'Install']]) {
        let last = 1, total, count = 0;
        for (let page = 1; page <= last; page++) {
          await sleep(300);
          const data = await getJson('/api/v1/boostore/applications?collection=' + collection + '&page=' + page + '&orderBy=new&paginate=50', headers);
          if (!Array.isArray(data.data) || !Number.isInteger(data.meta?.last_page) || !Number.isInteger(data.meta?.total)) {
            throw new Error('Unexpected applications response. No CSV exported.');
          }
          if (total !== undefined && total !== data.meta.total) throw new Error('Catalogue changed during export. Retry for a consistent snapshot.');
          total = data.meta.total;
          last = data.meta.last_page;
          if (last < 1 || last > 1000) throw new Error('Unexpected page count.');
          count += data.data.length;
          for (const game of data.data) {
            const genreIds = Array.isArray(game.genre) ? game.genre : [];
            const stores = Object.entries(game.stores || {});
            rows.push({id: game.id, title: game.name,
              is_free: game.monetizeType === 'free',
              price_status: game.monetizeType === 'free' ? 'Free' : 'License required',
              collection: label, developer: game.developer, publisher: game.publisher,
              genres: genreIds.map(id => genreNames.get(String(id)) || 'Unknown (' + id + ')').join('|'),
              genre_ids: genreIds.join('|'), unavailable: game.unavailable,
              store_urls: stores.map(([, url]) => url).join('|'),
              maintenance: game.maintenance, controller_support: game.controller,
              platforms: stores.map(([platform]) => platform).join('|'),
              launch_platforms: launchPlatforms(game, platformNames),
              price_type: game.monetizeType,
              url: 'https://cloud.boosteroid.com/application/' + game.id});
          }
          progress(label + ': page ' + page + '/' + last + ', ' + count + '/' + total + ' rows');
        }
        if (count !== total) throw new Error('Incomplete ' + label + ': ' + count + '/' + total + '. No CSV exported.');
        const collectionRows = rows.filter(row => row.collection === label);
        const missingLinks = collectionRows.filter(row => !row.store_urls).length;
        const resolvedPlatforms = collectionRows.filter(row => row.launch_platforms).length;
        const recoveredWithoutLinks = collectionRows.filter(row => !row.store_urls && row.launch_platforms).length;
        summaries.push({collection: label, rows: count, missing_links: missingLinks,
          resolved_platforms: resolvedPlatforms, resolved_without_links: recoveredWithoutLinks});
      }
      const date = new Date().toLocaleDateString('en-CA', {timeZone: 'Europe/Paris'});
      const filename = 'boosteroid-catalogue-' + date + '.csv';
      return {filename, content: makeCsv(rows), mime: 'text/csv;charset=utf-8', rows: rows.length,
        unique_ids: new Set(rows.map(r => String(r.id))).size, collections: summaries};
  } finally {
      clearTimeout(timer);
      if (cancelWait) signal.removeEventListener('abort', cancelWait);
      restore();
  }

}

const panel = document.createElement('section');
panel.id = 'list-boosteroid-export-panel';
panel.setAttribute('aria-label', 'Boosteroid catalogue export');
Object.assign(panel.style, {
  position: 'fixed', right: '12px', bottom: 'max(16px, env(safe-area-inset-bottom))',
  zIndex: '2147483647', maxWidth: 'min(300px, calc(100vw - 24px))',
  padding: '12px', background: '#20242b', color: '#fff', borderRadius: '10px',
  font: '14px system-ui, sans-serif', boxShadow: '0 2px 12px #0008'
});
const title = document.createElement('strong');
title.textContent = 'Boosteroid export';
const status = document.createElement('p');
status.setAttribute('role', 'status');
status.setAttribute('aria-live', 'polite');
status.textContent = 'Open Catalogue while signed in.';
function button(label) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = label;
  Object.assign(b.style, {padding: '10px', margin: '3px', minHeight: '44px',
    color: '#fff', background: '#3b506a', border: '1px solid #8594a5', borderRadius: '6px'});
  return b;
}
const startButton = button('Start export');
const inspectButton = button('Inspect fields');
const cancelButton = button('Cancel');
const saveButton = button('Save CSV');
cancelButton.hidden = true;
saveButton.hidden = true;
panel.append(title, status, startButton, inspectButton, cancelButton, saveButton);
document.body.append(panel);

let active = null;
let completed = null;
async function start(inspect = false) {
  if (active) return;
  completed = null;
  saveButton.hidden = true;
  startButton.disabled = inspectButton.disabled = true;
  cancelButton.hidden = false;
  active = new AbortController();
  try {
    completed = await collectCatalogue(message => { status.textContent = message; }, active.signal, inspect);
    saveButton.textContent = inspect ? 'Save inventory' : 'Save CSV';
    status.textContent = inspect ? 'Sanitized field inventory ready. No raw values included.' : completed.rows + ' rows; ' + completed.unique_ids + ' unique IDs. Tap Save CSV.';
    saveButton.hidden = false;
  } catch (error) {
    status.textContent = active.signal.aborted ? 'Export cancelled.' :
      (error instanceof Error ? error.message : 'Export failed. Retry.');
  } finally {
    active = null;
    startButton.disabled = inspectButton.disabled = false;
    cancelButton.hidden = true;
  }
}
startButton.addEventListener('click', () => start(false));
inspectButton.addEventListener('click', () => start(true));
cancelButton.addEventListener('click', () => { if (active) active.abort(); });
saveButton.addEventListener('click', () => {
  if (!completed) return;
  const url = URL.createObjectURL(new Blob([completed.content], {type: completed.mime}));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = completed.filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  status.textContent = 'Download requested. Check Orion Downloads or Files.';
});
})();
