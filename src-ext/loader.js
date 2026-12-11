/* Load the bundled exporter into the actual page world, not the isolated extension world. */
(() => {
  'use strict';
  if (location.origin !== 'https://cloud.boosteroid.com' || window.top !== window) return;
  if (document.getElementById('list-boosteroid-export-panel')) return;
  const api = globalThis.browser || globalThis.chrome;
  const script = document.createElement('script');
  script.src = api.runtime.getURL('exporter.js');
  let fallbackStarted = false;
  let timer;
  function fallback() {
    if (fallbackStarted || document.getElementById('list-boosteroid-export-panel')) return;
    fallbackStarted = true;
    clearTimeout(timer);
    script.remove();
    try {
      const request = api.runtime.sendMessage({type: 'inject-boosteroid-exporter'});
      if (request && typeof request.catch === 'function') request.catch(() => {});
    } catch { /* The browser may not implement scripting on iOS. */ }
    setTimeout(() => {
      if (document.getElementById('list-boosteroid-export-panel')) return;
      const notice = document.createElement('p');
      notice.textContent = 'Boosteroid exporter could not load in the page context. Check extension permissions and reload.';
      notice.setAttribute('role', 'status');
      Object.assign(notice.style, {position:'fixed', bottom:'12px', right:'12px', zIndex:'2147483647',
        background:'#20242b', color:'#fff', padding:'12px', maxWidth:'280px'});
      document.body.append(notice);
    }, 2000);
  }
  script.addEventListener('load', () => {
    clearTimeout(timer);
    script.remove();
    if (!document.getElementById('list-boosteroid-export-panel')) fallback();
  }, {once:true});
  script.addEventListener('error', fallback, {once:true});
  timer = setTimeout(fallback, 4000);
  (document.head || document.documentElement).append(script);
})();
