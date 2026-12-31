// Reads a Duels.ink game page into one plain object (a "frame").
//
// It only looks; it never clicks or changes the page. It reports what is on
// screen and where, and leaves the meaning (whose card, exerted, at which
// location) to lorcana/live/board.py, so saved recordings can be re-read when
// that improves. It relies on card names in image labels and on visible words
// ("Lore", "Game Log"), not on the site's CSS class names, which change.
(function (root) {
  "use strict";

  const BOT_NAME = /^Bot \((Easy|Normal|Strong|Hard)\)$/;
  const TIMESTAMP = /\s*·\s*(?:\d+\s*[a-z]+|now|just now)\s*$/i;

  const squash = (s) => s.replace(/\u2212/g, "-").replace(/\s+/g, " ").trim();

  function label(el) {
    const own = el.getAttribute("aria-label") || el.getAttribute("alt");
    if (own) return squash(own);
    if (el.tagName.toLowerCase() === "svg") {
      const t = el.querySelector(":scope > title");
      if (t) return squash(t.textContent);
    }
    return "";
  }

  const isPicture = (el) => {
    const tag = el.tagName.toLowerCase();
    return tag === "img" || tag === "svg" || el.getAttribute("role") === "img";
  };

  function box(el) {
    const r = el.getBoundingClientRect();
    return { x: Math.round(r.left), y: Math.round(r.top),
             w: Math.round(r.width), h: Math.round(r.height) };
  }

  // Every element under `top` whose own text is all it has: [{s, el}].
  // Words inside pictures (icons, stand-in cards) are skipped.
  function leafTexts(top) {
    const out = [];
    const walk = (el) => {
      if (isPicture(el) || el.tagName === "SCRIPT" || el.tagName === "STYLE") return;
      let own = "";
      for (const n of el.childNodes) if (n.nodeType === 3) own += n.data;
      own = squash(own);
      if (own) out.push({ s: own, el });
      for (const c of el.children) walk(c);
    };
    if (top) walk(top);
    return out;
  }

  function commonAncestor(els) {
    let a = els[0];
    while (a && !els.every((e) => a.contains(e))) a = a.parentElement;
    return a;
  }

  // One log entry as text; icons become their names ("+1 Lore, 0 -> 1").
  function entryText(el) {
    let s = "";
    const walk = (n) => {
      if (n.nodeType === 3) { s += n.data; return; }
      if (n.nodeType !== 1) return;
      if (isPicture(n)) {
        s += " " + (label(n) || squash(n.textContent)) + " ";
        return;
      }
      n.childNodes.forEach(walk);
    };
    walk(el);
    return squash(s).replace(/ ([,)!.])/g, "$1").replace(/\( /g, "(")
      .replace(TIMESTAMP, "");
  }

  function takenBack(el) {
    if (el.querySelector("del, s, strike, [role=deletion], [title*='taken back']")) return true;
    if (el.matches("del, s, strike, [role=deletion], [title*='taken back']")) return true;
    for (const c of [el, ...el.querySelectorAll("*")]) {
      if (getComputedStyle(c).textDecorationLine.includes("line-through")) return true;
    }
    return false;
  }

  // The log, or null when this layout doesn't show one (tablet, phone).
  function readLog(doc) {
    const head = leafTexts(doc.body).find((t) => /^game log$/i.test(t.s));
    if (!head) return null;
    // the panel: the nearest ancestor that holds more than the heading
    let panel = head.el;
    while (panel.parentElement && leafTexts(panel).length < 2) {
      panel = panel.parentElement;
    }
    const marks = leafTexts(panel).filter((t) => /^(Turn \d+|Game started!)$/.test(t.s));
    if (marks.length < 2) return [];
    const list = commonAncestor(marks.map((m) => m.el));
    const out = [];
    for (const entry of list.children) {
      const turn = leafTexts(entry).find((t) => /^Turn \d+$/.test(t.s));
      if (turn) {
        out.push({ s: turn.s });
        const rest = entryText(entry).replace(turn.s, "").trim();
        if (rest) out.push({ s: rest });
        continue;
      }
      const s = entryText(entry);
      if (s) out.push(takenBack(entry) ? { s, undone: true } : { s });
    }
    return out;
  }

  // The element holding the whole table (both hands and boards). Card
  // previews, dragged cards and the bot's hints are drawn outside it.
  function boardRoot(doc) {
    const lore = leafTexts(doc.body).filter((t) => /^lore$/i.test(t.s));
    if (lore.length !== 2) return { lore, el: null };
    let el = commonAncestor(lore.map((t) => t.el));
    while (el && el !== doc.body &&
           el.getBoundingClientRect().width < 0.6 * root.innerWidth) {
      el = el.parentElement;
    }
    return { lore, el };
  }

  function overlap(a, b) {
    const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
    const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    return w > 0 && h > 0 ? (w * h) / Math.max(1, Math.min(a.w * a.h, b.w * b.h)) : 0;
  }

  function readCards(table) {
    const found = [];
    for (const el of table.querySelectorAll("img, [role=img]")) {
      if (el.closest("svg") || el.tagName.toLowerCase() === "svg") continue;
      const name = label(el);
      const b = box(el);
      if (!name || /^[-+]?\d+$/.test(name) || b.w < 30 || b.h < 30) continue;
      // a stand-in drawn over the picture while it loads is the same card
      if (found.some((f) => f.name === name && overlap(f, b) > 0.9)) continue;
      found.push({ name, ...b, el });
    }
    // what is stuck on each card ("Drying", "-3", "+2"): the largest element
    // around the picture that holds no other card and is about its size
    const used = new Set();
    for (const c of found) {
      let wrap = c.el;
      const limit = 1.6 * Math.max(c.w, c.h);
      while (wrap.parentElement && wrap.parentElement !== table) {
        const up = wrap.parentElement;
        const r = up.getBoundingClientRect();
        if (r.width > limit || r.height > limit) break;
        if (found.some((o) => o !== c && up.contains(o.el))) break;
        wrap = up;
      }
      c.badges = [];
      for (const p of wrap.querySelectorAll("svg, [role=img]")) {
        const l = label(p);
        if (/^[-+]\d+$/.test(l)) c.badges.push(l);
      }
      for (const t of leafTexts(wrap)) { c.badges.push(t.s); used.add(t.el); }
    }
    return { cards: found.map(({ el, ...c }) => c), used };
  }

  function isBotGame(doc, texts) {
    if (texts.some((t) => /^(Bot assistance|End Bot Game)$/.test(t.s))) return true;
    const dialog = doc.querySelector("[role=dialog]");
    if (!dialog || !/Mulligan/i.test(dialog.textContent)) return false;
    const names = leafTexts(dialog).filter((t) => BOT_NAME.test(t.s));
    return names.length === 1 && leafTexts(dialog).some((t) => /^opponent$/i.test(t.s));
  }

  function readPage(doc) {
    const all = leafTexts(doc.body);
    const bot = all.find((t) => BOT_NAME.test(t.s));
    const frame = {
      v: 1,
      bot_game: isBotGame(doc, all),
      opponent: bot ? bot.s : null,
      view: { w: root.innerWidth, h: root.innerHeight },
      mulligan: false,
      log: readLog(doc),
      cards: [], lore: [], texts: [],
    };
    const dialog = [...doc.querySelectorAll("[role=dialog]")]
      .find((d) => /Mulligan Phase/i.test(d.textContent));
    if (dialog) {
      frame.mulligan = true;
      const first = leafTexts(dialog).find((t) => /^you go (first|second)/i.test(t.s));
      frame.first = first ? /first/i.test(first.s) : null;
    }
    const table = boardRoot(doc);
    if (!table.el) return frame;
    for (const t of table.lore) {
      const n = leafTexts(t.el.parentElement).find((u) => /^\d+$/.test(u.s));
      frame.lore.push({ n: n ? Number(n.s) : null, ...box(t.el) });
    }
    const { cards, used } = readCards(table.el);
    frame.cards = cards;
    frame.texts = leafTexts(table.el).filter((t) => !used.has(t.el))
      .map((t) => ({ s: t.s, ...box(t.el) }));
    return frame;
  }

  root.duelsReadPage = readPage;
})(typeof window !== "undefined" ? window : globalThis);
