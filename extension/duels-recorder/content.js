// Watches the game page and hands each new, settled frame to background.js.
// Bot games only: for any other game nothing is kept or sent.
(function () {
  "use strict";
  const EVERY = 500;           // ms between looks
  let enabled = true;
  let gameId = null, bot = false;
  let previous = "", sent = "";
  let pill = null;

  chrome.storage.local.get({ enabled: true }, (v) => { enabled = v.enabled; });
  chrome.storage.onChanged.addListener((c) => {
    if (c.enabled) { enabled = c.enabled.newValue; sent = ""; }
  });

  function show(text, color) {
    if (!text) { if (pill) pill.host.remove(); pill = null; return; }
    if (!pill) {
      const host = document.createElement("div");
      const el = document.createElement("div");
      el.style.cssText = "position:fixed;left:8px;bottom:8px;z-index:2147483647;" +
        "font:12px system-ui;color:#fff;background:#111c;padding:3px 9px;" +
        "border-radius:99px;pointer-events:none";
      host.attachShadow({ mode: "closed" }).append(el);   // unseen by page_reader
      document.documentElement.append(host);
      pill = { host, el };
    }
    pill.el.textContent = text;
    pill.el.style.border = `1px solid ${color}`;
  }

  // The tablet layout names the opponent only during the mulligan, so a game
  // seen to be a bot game stays one, across reloads of this tab too.
  function knownBot(id) {
    try { return sessionStorage.getItem("lorcana-recorder-bot") === id; } catch { return false; }
  }
  function rememberBot(id) {
    try { sessionStorage.setItem("lorcana-recorder-bot", id); } catch { /* private mode */ }
  }

  function look() {
    const m = location.pathname.match(/^\/game\/([0-9a-f-]{8,64})/i);
    if (!m || !enabled) { gameId = null; show(null); return; }
    if (m[1] !== gameId) {
      gameId = m[1]; bot = knownBot(gameId); previous = sent = "";
    }
    const frame = window.duelsReadPage(document);
    if (frame.bot_game && !bot) { bot = true; rememberBot(gameId); }
    if (!bot) { show(null); return; }
    frame.bot_game = true;
    // Two identical looks in a row: animations are over.
    const now = JSON.stringify(frame);
    const settled = now === previous;
    previous = now;
    if (!settled || now === sent) return;
    sent = now;
    chrome.runtime.sendMessage({ kind: "frame", game: gameId, t: Date.now(), frame }, (r) => {
      if (chrome.runtime.lastError || !r) return show("● recorder: reload this page", "#e55");
      if (r.queued) return show(`● recording (helper off, ${r.queued} saved up)`, "#eb4");
      const off = r.reply && r.reply.differences;
      show(off && off.length ? `● recording · tracker differs: ${off[0]}` : "● recording",
        off && off.length ? "#eb4" : "#4c8");
    });
  }

  setInterval(() => {
    try { look(); } catch (e) {
      show("● recorder error (see console)", "#e55");
      console.warn("[lorcana recorder]", e);
    }
  }, EVERY);
})();
