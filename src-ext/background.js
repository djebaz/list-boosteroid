/* Fallback for browsers that block an extension script element. No credentials cross worlds. */
const api = globalThis.browser || globalThis.chrome;
api.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type !== 'inject-boosteroid-exporter' || sender.frameId !== 0 ||
      !Number.isInteger(sender.tab?.id)) return false;
  try {
    if (new URL(sender.url || '').origin !== 'https://cloud.boosteroid.com') return false;
  } catch { return false; }
  if (!api.scripting?.executeScript) { sendResponse({ok:false}); return false; }
  try {
    Promise.resolve(api.scripting.executeScript({
      target: {tabId: sender.tab.id, frameIds:[0]}, files:['exporter.js'], world:'MAIN'
    })).then(() => sendResponse({ok:true}), () => sendResponse({ok:false}));
    return true;
  } catch { sendResponse({ok:false}); return false; }
});
