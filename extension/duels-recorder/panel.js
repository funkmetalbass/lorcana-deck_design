// The label at the bottom left, its "Advise me" button, and the panel with the
// engine's line. Everything is drawn with textContent in a closed shadow root,
// so the page can't read or restyle it and page_reader.js doesn't see it.
(function (root) {
  "use strict";
  const CSS = `
    :host { all: initial }
    .box { position: fixed; left: 8px; bottom: 8px; z-index: 2147483647; width: 320px;
      font: 13px/1.4 system-ui, sans-serif; color: #eef; pointer-events: none }
    .card, .bar { pointer-events: auto; background: #12161f; border: 1px solid #3a4356;
      border-radius: 10px; box-shadow: 0 4px 18px #0009 }
    .card { padding: 10px 12px; margin-bottom: 6px; max-height: 60vh; overflow: auto }
    .bar { display: inline-flex; align-items: center; gap: 8px; padding: 4px 6px 4px 10px;
      max-width: 320px; box-sizing: border-box }
    .dot { flex: none; width: 8px; height: 8px; border-radius: 50% }
    .note { font-size: 12px; color: #c3cad8 }
    button { font: 600 13px system-ui, sans-serif; color: #fff; background: #2f6fde; border: 0;
      border-radius: 7px; padding: 5px 10px; cursor: pointer; white-space: nowrap }
    button:hover { background: #4280ec }
    button:focus-visible { outline: 2px solid #fff; outline-offset: 1px }
    button.x { background: none; color: #c3cad8; padding: 0 4px; font-size: 18px; line-height: 1 }
    .head { display: flex; justify-content: space-between; align-items: center; font-weight: 700 }
    ol { margin: 8px 0; padding-left: 20px }
    li { margin: 4px 0 }
    li.done { color: #8b95a8; text-decoration: line-through }
    li.next { font-weight: 700; color: #fff }
    .then { font-weight: 400; font-size: 12px; color: #a9b3c6 }
    .warn { background: #4a3510; color: #ffdf9e; border-radius: 6px; padding: 5px 8px;
      margin: 8px 0; display: flex; gap: 8px; align-items: center; justify-content: space-between }
    p { margin: 6px 0 } .small { font-size: 12px; color: #a9b3c6 }`;

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  };

  function createPanel(onAsk) {
    const host = el("div");
    const shadow = host.attachShadow({ mode: "closed" });
    const box = el("div", "box"), card = el("div", "card"), bar = el("div", "bar");
    const dot = el("span", "dot"), note = el("span", "note"), ask = el("button", "", "Advise me");
    shadow.append(el("style", "", CSS), box);
    bar.append(dot, note, ask);
    box.append(card, bar);
    card.hidden = true;
    card.setAttribute("role", "status");
    let shown = "";

    const press = (b) => b.addEventListener("click", (e) => {
      e.stopPropagation();
      b.blur();                 // or Space, "end turn" on the site, presses it again
      onAsk();
    });
    press(ask);
    // the site has its own keys and drags; keep clicks here to ourselves
    for (const t of ["pointerdown", "mousedown"]) box.addEventListener(t, (e) => e.stopPropagation());

    function stepList(steps) {
      const list = el("ol");
      let next = true;
      for (const s of steps) {
        const li = el("li", s.done ? "done" : next ? "next" : "", s.say);
        if (!s.done) next = false;
        if (!s.done && s.then.length) li.append(el("div", "then", s.then.join("; ")));
        if (!s.done && s.rule) {
          li.append(el("div", "then", "The engine didn't compare targets here. Check that you agree."));
        }
        list.append(li);
      }
      return list;
    }

    function draw(a) {
      card.replaceChildren();
      const head = el("div", "head");
      const close = el("button", "x", "×");
      close.setAttribute("aria-label", "Close");
      close.addEventListener("click", (e) => { e.stopPropagation(); card.hidden = true; });
      head.append(el("span", "", a.turn ? `Engine's plan, turn ${a.turn}` : "Advice"), close);
      card.append(head);
      if (a.status === "no") { card.append(el("p", "", a.why)); return; }
      if (a.status === "error") {
        card.append(el("p", "", "The engine stopped on this position."), el("p", "small", a.why));
        return;
      }
      if (a.status === "old") {
        const w = el("div", "warn", a.why);
        if (!/Turn over/.test(a.why)) {
          const again = el("button", "", "Ask again");
          press(again);
          w.append(again);
        }
        card.append(w);
      }
      if (a.steps && a.steps.length) card.append(stepList(a.steps));
      if (a.status === "thinking") {
        card.append(el("p", "small", `Still thinking, ${a.seconds} s. ` +
          (a.steps.length ? "Later steps are on the way, and the plan may change." : "")));
        return;
      }
      if (a.value == null) return;
      const pct = (v) => `${Math.round(100 * v)}%`;
      card.append(el("p", "", `Win chance with this plan: about ${pct(a.value)}.`));
      card.append(el("p", "small", a.agree ? "Both searches chose the same plan."
        : `Close call. The other search (${pct(a.other_value)}) chose: ${a.other.join("; ")}.`));
      card.append(el("p", "small", `Your deck: ${a.decks.yours}. Opponent's: ${a.decks.theirs}.`));
    }

    return {
      // the label: text and a colour; null hides everything
      label(text, color) {
        if (!text) { host.remove(); return; }
        if (!host.isConnected) document.documentElement.append(host);
        note.textContent = text;
        dot.style.background = color;
      },
      // the advice; `open` shows the panel even if it was closed
      advice(a, open) {
        if (!a) return;
        const now = JSON.stringify(a);
        if (now !== shown) { shown = now; draw(a); }
        if (open) card.hidden = false;
      },
      clear() { card.hidden = true; shown = ""; },
    };
  }

  root.lorcanaPanel = createPanel;
})(typeof window !== "undefined" ? window : globalThis);
