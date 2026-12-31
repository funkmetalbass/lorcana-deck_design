"use strict";
const on = document.getElementById("on");
const line = document.getElementById("status");
function draw({ enabled = true, status }) {
  on.checked = enabled;
  if (!status) return;
  const when = new Date(status.at).toLocaleTimeString();
  line.textContent = status.waiting
    ? `Helper not reachable. ${status.waiting} snapshots are saved up; start tools/live_recorder.py.`
    : `Last snapshot ${when}` + (status.reply && status.reply.turn ? `, turn ${status.reply.turn}.` : ".");
}
const refresh = () => chrome.storage.local.get(["enabled", "status"]).then(draw);
on.addEventListener("change", () => chrome.storage.local.set({ enabled: on.checked }));
chrome.storage.onChanged.addListener(refresh);
refresh();
