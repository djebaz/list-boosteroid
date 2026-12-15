/* Run in Brave DevTools on your logged-in cloud.boosteroid.com catalogue tab.
   Install this snippet, change a catalogue filter, then run:
   await exportBoosteroidCatalogue()
   Authentication stays in tab memory and is never printed or saved. */
(() => {
  'use strict';
  if (location.origin !== 'https://cloud.boosteroid.com') {
    throw new Error('Run this on https://cloud.boosteroid.com, not a local file.');
  }
  if (typeof window.cancelBoosteroidExport === 'function') window.cancelBoosteroidExport();
  const originalFetch = window.fetch;
  const originalOpen = XMLHttpRequest.prototype.open;
  const originalSetHeader = XMLHttpRequest.prototype.setRequestHeader;
  const originalSend = XMLHttpRequest.prototype.send;
  const xhrState = new WeakMap();
  let captured = false;
  let running = false;
  let cancelled = false;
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
    if (captured || cancelled || !isCatalogueRequest(url)) return;
    const headers = {};
    new Headers(incoming).forEach((value, key) => {
      if (['authorization', 'authorization-data', 'accept', 'accept-language'].includes(key)) headers[key] = value;
    });
    headers['accept-language'] = 'en-US,en;q=0.9';
    captured = true;
    restore();
    resolveHeaders(headers);
    console.info('Boosteroid request context captured in memory. Ready to export.');
  }
  function wrappedFetch(input, init) {
    const headers = new Headers(input instanceof Request ? input.headers : undefined);
    new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
    capture(input instanceof Request ? input.url : String(input), headers);
    return originalFetch.apply(this, arguments);
  }
  function wrappedOpen(method, url) {
    xhrState.set(this, {url: String(url), headers: {}});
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
  window.cancelBoosteroidExport = () => { cancelled = true; restore(); };

  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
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
      if (cancelled) throw new Error('Export cancelled.');
      const response = await originalFetch.call(window, path, {headers, credentials: 'same-origin'});
      if (response.ok) return response.json();
      if ([401, 403].includes(response.status)) throw new Error('Session rejected. Log in again, reinstall the snippet, and retry.');
      if (attempt === 2 || (response.status !== 429 && response.status < 500)) {
        throw new Error('Boosteroid HTTP ' + response.status);
      }
      const wait = response.status === 429 ? 60000 : 5000;
      console.info('Boosteroid retry in ' + wait / 1000 + ' seconds.');
      await sleep(wait);
    }
  }
  async function runExport(inspect = false) {
    if (running) throw new Error('An export is already running.');
    if (cancelled) throw new Error('Snippet cancelled. Reinstall it first.');
    running = true;
    let timer;
    try {
      if (!captured) console.info('Change a catalogue filter now; waiting for a fresh API request (120 seconds).');
      const headers = await Promise.race([headersReady, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('No catalogue request captured. Reinstall snippet and change a filter, without reloading.')), 120000);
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
        console.info('Sanitized Boosteroid field inventory (no values):', JSON.stringify(report));
        return report;
      }
      const genrePayload = await getJson('/api/v1/boostore/applications/genres', headers);
      if (!Array.isArray(genrePayload.data)) throw new Error('Unexpected genres response. No CSV exported.');
      const genreNames = new Map(genrePayload.data.map(g => [String(g.id), g.name]));
      let platformNames = new Map();
      try {
        platformNames = platformLookup(await getJson('/api/v1/boostore/applications/platforms', headers));
      } catch {
        console.info('Platform lookup unavailable; launch-platform names will remain blank.');
      }
      if (!platformNames.size) console.info('No platform names resolved from lookup.');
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
          console.info(label + ': page ' + page + '/' + last + ', ' + count + '/' + total + ' rows');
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
      const url = URL.createObjectURL(new Blob([makeCsv(rows)], {type: 'text/csv;charset=utf-8'}));
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      console.info('CSV download requested. Check Brave Downloads for completion.');
      return {filename, rows: rows.length, unique_ids: new Set(rows.map(r => String(r.id))).size, collections: summaries};
    } finally {
      clearTimeout(timer);
      restore();
      running = false;
    }
  }
  window.exportBoosteroidCatalogue = () => runExport(false);
  window.inspectBoosteroidFields = () => runExport(true);
  console.info('Installed. Change a catalogue filter WITHOUT reloading, then run: await exportBoosteroidCatalogue() or await inspectBoosteroidFields()');
})();
