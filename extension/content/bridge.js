// rent: lets the rent dashboard talk to this extension (window.postMessage <-> extension).
// Only injected on localhost and on the rent server this browser is paired with.
// The page can ask: is the extension here / paired? save a platform login in the extension,
// re-check platform logins. It can never read a saved password back.

(function () {
  if (window.__rentBridge) return;
  window.__rentBridge = true;
  const ORIGIN = location.origin;
  document.documentElement.dataset.rentExtension = RENT_VERSION;

  window.addEventListener("message", (ev) => {
    if (ev.source !== window || ev.origin !== ORIGIN) return;
    const data = ev.data;
    if (!data || data.source !== "rent-app" || typeof data.type !== "string") return;
    try {
      chrome.runtime.sendMessage({ type: "bridge", action: data.type, payload: data.payload || null }, (reply) => {
        void chrome.runtime.lastError;
        window.postMessage({ source: "rent-ext", id: data.id, type: data.type, ...(reply || { error: "extension unavailable" }) }, ORIGIN);
      });
    } catch (e) {
      window.postMessage({ source: "rent-ext", id: data.id, type: data.type, error: "extension reloaded: refresh this page" }, ORIGIN);
    }
  });

  window.postMessage({ source: "rent-ext", type: "ready", version: RENT_VERSION }, ORIGIN);
})();
