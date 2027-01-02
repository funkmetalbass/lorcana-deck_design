// Passes frames to tools/live_recorder.py on this computer. While that isn't
// running they wait in the extension's own storage and go out, in order, later.
"use strict";
const HELPER = "http://127.0.0.1:8765/";
const MAX_WAITING = 5000;

async function post(what, message) {
  const r = await fetch(HELPER + what, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(message),
  });
  if (!r.ok) throw new Error(`helper answered ${r.status}`);
  return r.json();
}

async function deliver(message) {
  let { waiting = [] } = await chrome.storage.local.get("waiting");
  waiting.push(message);
  let reply = null, sent = 0, error = null;
  try {
    for (const m of waiting) { reply = await post("frame", m); sent += 1; }
  } catch (e) { error = String(e.message || e); }
  waiting = waiting.slice(sent).slice(-MAX_WAITING);
  const status = { at: Date.now(), waiting: waiting.length, reply, error };
  await chrome.storage.local.set({ waiting, status });
  return waiting.length ? { queued: waiting.length } : { reply };
}

let chain = Promise.resolve();   // one at a time, in order
chrome.runtime.onMessage.addListener((m, _sender, answer) => {
  const { kind, ...message } = m;
  const todo = {
    frame: () => deliver(message),
    ask: () => post("ask", message),         // starts the search, answers at once
    advice: () => post("advice", message),   // how far it is
  }[kind];
  if (!todo) return false;
  chain = chain.then(todo).then(answer, () => answer(null));
  return true;
});
