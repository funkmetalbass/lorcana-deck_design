// Watches the game page, hands each new, settled frame to background.js, and
// passes "Advise me" on to the engine. Bot games only: for any other game
// nothing is kept or sent, and there is no button.
(function () {
  "use strict";
  const EVERY = 500;           // ms between looks
  const POLL = 1000;           // ms between "how far are you?"
  const GOOD = "#4c8", WARN = "#eb4", BAD = "#e55";
  let enabled = true;
  let gameId = null, bot = false;
  let previous = "", sent = "";
  let polling = null;

  chrome.storage.local.get({ enabled: true }, (v) => { enabled = v.enabled; });
  chrome.storage.onChanged.addListener((c) => {
    if (c.enabled) { enabled = c.enabled.newValue; sent = ""; }
  });

  const panel = window.lorcanaPanel(ask);

  // The tablet layout names the opponent only during the mulligan, so a game
  // seen to be a bot game stays one, across reloads of this tab too.
  function knownBot(id) {
    try { return sessionStorage.getItem("lorcana-recorder-bot") === id; } catch { return false; }
  }
  function rememberBot(id) {
    try { sessionStorage.setItem("lorcana-recorder-bot", id); } catch { /* private mode */ }
  }

  function tell(message, answer) {
    chrome.runtime.sendMessage(message, (r) => answer(chrome.runtime.lastError ? null : r));
  }

  function look() {
    const m = location.pathname.match(/^\/game\/([0-9a-f-]{8,64})/i);
    if (!m || !enabled) { gameId = null; stopPolling(); panel.clear(); panel.label(null); return; }
    if (m[1] !== gameId) {
      gameId = m[1]; bot = knownBot(gameId); previous = sent = "";
      stopPolling(); panel.clear();
    }
    const frame = window.duelsReadPage(document);
    if (frame.bot_game && !bot) { bot = true; rememberBot(gameId); }
    if (!bot) { panel.label(null); return; }
    frame.bot_game = true;
    // Two identical looks in a row: animations are over.
    const now = JSON.stringify(frame);
    const settled = now === previous;
    previous = now;
    if (!settled || now === sent) return;
    sent = now;
    const game = gameId;
    tell({ kind: "frame", game, t: Date.now(), frame }, (r) => {
      if (game !== gameId) return;
      if (!r) return panel.label("Reload this page", BAD);
      if (r.queued) return panel.label(`Helper off, ${r.queued} saved up`, WARN);
      const off = (r.reply && r.reply.differences) || [];
      panel.label(off.length ? `Tracker differs: ${off[0]}` : "Recording", off.length ? WARN : GOOD);
      panel.advice(r.reply && r.reply.advice, false);
    });
  }

  function ask() {
    if (!gameId || !bot) return;
    const game = gameId;
    const frame = window.duelsReadPage(document);
    frame.bot_game = true;
    panel.advice({ status: "thinking", seconds: 0, steps: [] }, true);
    tell({ kind: "ask", game, t: Date.now(), frame }, (r) => {
      if (game !== gameId) return;
      if (!r || !r.advice) {
        panel.advice({ status: "no", why: "The helper isn't running. Start tools/live_recorder.py " +
          "on this computer, then ask again." }, true);
        return;
      }
      panel.advice(r.advice, true);
      if (r.advice.status === "thinking") poll(game);
    });
  }

  function stopPolling() { clearTimeout(polling); polling = null; }
  function poll(game) {
    stopPolling();
    polling = setTimeout(() => tell({ kind: "advice", game }, (r) => {
      if (game !== gameId || !r || !r.advice) return;
      panel.advice(r.advice, false);
      if (r.advice.status === "thinking") poll(game);
    }), POLL);
  }

  setInterval(() => {
    try { look(); } catch (e) {
      panel.label("Recorder error (see console)", BAD);
      console.warn("[lorcana recorder]", e);
    }
  }, EVERY);
})();
