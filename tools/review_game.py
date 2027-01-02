#!/usr/bin/env python3
"""Review a game log: the engine's best line for each of your turns, and how
much win chance each turn cost you.

    python3 tools/review_game.py game_log.txt
    python3 tools/review_game.py game_log.txt --deck my_decks/deck.txt
    python3 tools/review_game.py game_log.txt --deck my_decks/deck.txt \\
        --opp-deck meta_decks/set14meta_amber-steel_aggro.txt --out review.md
    python3 tools/review_game.py live_log.txt --deck my_decks/deck.txt --turns last

Reads finished logs ("--- Turn 3 ---", "Player 1 played ...") and in-progress
logs ("Turn 3", "You played ... · 3m"); an in-progress log's last turn gets a
recommendation even though it isn't finished.

Without --deck / --opp-deck, each side's deck is the deck file that best
matches the cards it showed (my_decks/, meta_decks/, opponent_decks/); if
none holds 60% of them, the cards it showed, padded to 60, stand in for it.
You are Player 1 unless --me says otherwise or --deck matches Player 2.

Costs are estimates from the MCTS search (lorcana/mcts.py). By default it
uses 2-half-turn rollouts scored by the learned evaluator, which plays far
stronger than the original search at equal time; --rollout-cap 25 --eval
basic --iters 600 gives the original. Expect a few points of noise; raise
--iters for steadier numbers, at the cost of run time.
"""
import argparse
import glob
import json
import multiprocessing as mp
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lorcana.cards import CardDB, parse_decklist  # noqa: E402
from lorcana.review import logclean, logparse, tracker, advisor  # noqa: E402
from lorcana.review.position import DeckModel  # noqa: E402

DEFAULT_CARDS = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
OPP_DECK_DIRS = ("meta_decks", "opponent_decks")
MY_DECK_DIRS = ("my_decks", "meta_decks", "opponent_decks")
MATCH = 0.6   # a deck file is used when it holds this share of the cards seen

_G = {}   # shared with worker processes (fork)


def load_deck(path, db):
    cards, errors, warnings = parse_decklist(path, db)
    for e in errors:
        print(f"{path}: {e}", file=sys.stderr)
    if errors:
        sys.exit(1)
    return cards


def seen_cards(events, label):
    """Every card `label` showed this game, name -> copies (at most 4).
    Counts cards entering the hand (starting hand, mulligan, draws) and,
    for logs that hide draws, cards played or inked."""
    entered, used = Counter(), Counter()
    for ev, _, _ in events:
        k = ev[0]
        if k == "hand" and ev[1] == label:
            entered.update(ev[2])
        elif k == "mulligan" and ev[1] == label and ev[3]:
            entered.update(ev[3])
        elif k == "draw" and ev[1] == label:
            entered.update(ev[2])
        elif k in ("ink", "play", "shift", "sing", "discard") and ev[1] == label:
            used[ev[2]] += 1
    names = set(entered) | set(used)
    return Counter({n: min(4, max(entered[n], used[n])) for n in names})


_DECKS = {}   # path -> cards, for deck files that are whole decks


def rank_decks(seen, db, dirs):
    """[(score, path, cards, coverage)] of the deck files, best fit to `seen`
    first."""
    out = []
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(ROOT, d, "*.txt"))):
            key = (path, os.path.getmtime(path), id(db))
            if key not in _DECKS:
                try:
                    cards, errors, _ = parse_decklist(path, db)
                except Exception:
                    cards, errors = [], True
                # pools and partial lists aren't decks
                _DECKS[key] = None if errors or not 40 <= len(cards) <= 70 else cards
            cards = _DECKS[key]
            if cards is None:
                continue
            have = Counter(c.name.lower() for c in cards)
            hit = sum(min(k, have[n.lower()]) for n, k in seen.items())
            miss = sum(k for n, k in seen.items() if have[n.lower()] == 0)
            out.append((hit - 2 * miss, path, cards, hit / max(1, sum(seen.values()))))
    out.sort(key=lambda t: -t[0])          # stable: the first file wins a tie
    return out


def pick_deck(seen, db, dirs):
    """(path, cards, coverage) of the deck file that best explains `seen`."""
    ranked = rank_decks(seen, db, dirs)
    return ranked[0][1:] if ranked else (None, None, 0.0)


def deck_model(given, seen, db, dirs, who):
    """DeckModel for one side: the given file, else the best match, else the
    cards seen."""
    if given:
        return DeckModel(load_deck(given, db), seen, os.path.relpath(given))
    path, cards, cov = pick_deck(seen, db, dirs)
    if path and cov >= MATCH:
        return DeckModel(cards, seen,
                         f"{os.path.relpath(path, ROOT)} (best match: {100 * cov:.0f}% "
                         f"of the cards {who} showed)")
    return DeckModel(None, seen,
                     f"the {sum(seen.values())} cards {who} showed this game, padded to "
                     f"60 (no deck file matched"
                     + (f"; closest was {os.path.relpath(path, ROOT)} at "
                        f"{100 * cov:.0f}%" if path else "") + ")")


def _work(i):
    mt = _G["turns"][i]
    warns = []
    res = advisor.review_turn(mt, _G["db"], _G["mine"], _G["opp"],
                              worlds_k=_G["worlds"], iterations=_G["iters"],
                              seed=_G["seed"] + mt.turn, warn=warns.append,
                              search_kw=_G["search_kw"])
    res["warnings"] = sorted(set(warns))
    res["my_n"] = _G["my_n"][mt.turn]
    return res


def pct(v):
    return "-" if v is None else f"{100 * v:.0f}%"


def my_lines(lines, me):
    return [ln for ln in lines if ln.startswith(me)]


def render(results, meta):
    out = [f"# Game review: {meta['log']}", ""]
    out.append(f"- **You:** {meta['me']}, deck: {meta['deck']}")
    out.append(f"- **Opponent's deck:** {meta['opp_source']}")
    out.append(f"- **Search:** {meta['iters']} iterations over {meta['worlds']} "
               f"sampled worlds per decision; {meta.get('engine', '')}")
    out.append("")
    scored = [r for r in results if r.get("cost") is not None]
    if scored:
        out.append("## Turns that cost the most")
        out.append("")
        out.append("| Turn | Your line | Engine's line | Cost | What the engine's line does that you didn't |")
        out.append("|---|---|---|---|---|")
        for r in sorted(scored, key=lambda r: -r["cost"])[:8]:
            out.append(f"| {r['turn']} | {pct(r['your_value'])} | {pct(r['best_value'])} "
                       f"| {100 * r['cost']:+.0f} pts | "
                       f"{', '.join(dict.fromkeys(r.get('unused_in_line') or [])) or '-'} |")
        out.append("")
        out.append("Values are estimated win chances one move into the opponent's next "
                   "turn. Costs under about 5 points are within the search's noise.")
        out.append("")
    out.append("## Turn by turn")
    for k, r in enumerate(results):
        out.append("")
        tag = f"your turn {r.get('my_n', k + 1)}"
        if r.get("cost") is not None:
            tag += f", cost {100 * r['cost']:+.0f} pts"
        elif "best_value" in r:
            tag += ", in progress"
        head = f"### Turn {r['turn']} ({tag})"
        out.append(head)
        if "board" not in r:
            out.append("No position to rebuild for this turn.")
            continue
        out.append("")
        out.append("```")
        out.extend(r["board"])
        out.append("```")
        yours = my_lines(r["lines"], meta["me"])
        out.append("")
        out.append("**What you did:**")
        out.extend([f"- {ln}" for ln in yours] or ["- (nothing logged yet)"])
        out.append("")
        out.append(("**Engine's line from here**" if r.get("from_now") else "**Engine's line**")
                   + f" (ends at {pct(r.get('best_value'))}):")
        for k, st in enumerate(r["recommended"], 1):
            out.append(f"{k}. {st['text']}" + (f" ({pct(st['value'])})"
                                               if st["value"] is not None else ""))
            eff = st.get("effects") or []
            for e in eff:
                out.append(f"   - {e}")
            if st.get("rule_picked"):
                out.append("   - *(target chosen by the card's built-in rule, "
                           "not by the search)*")
        if r.get("won"):
            out.append("")
            out.append("You won this turn.")
        elif r.get("your_value") is not None:
            out.append("")
            out.append(f"Your line ends at {pct(r['your_value'])}.")
        alts = r.get("first_choices") or []
        if len(alts) > 1:
            out.append("")
            out.append("First moves the search weighed:")
            out.append("")
            out.append("| Move | Visits | Value |")
            out.append("|---|---|---|")
            for text, n, v in alts:
                out.append(f"| {text} | {n} | {pct(v)} |")
        if r.get("warnings"):
            out.append("")
            out.append("<details><summary>Rebuild warnings</summary>\n")
            out.extend(f"- {w}" for w in r["warnings"])
            out.append("\n</details>")
    if meta["tracker_warnings"] or meta["unparsed"]:
        out.append("")
        out.append("## Log lines the reviewer couldn't use")
        out.append("")
        out.append("These can leave a rebuilt position slightly off "
                   "(a missing lore gain, a card that moved zones).")
        out.append("")
        out.extend(f"- {w}" for w in meta["tracker_warnings"][:40])
        out.extend(f"- line {n}: `{t}`" for n, t in meta["unparsed"][:40])
    out.append("")
    out.append("## What the rebuild leaves out")
    out.append("")
    out.append("Effects that last a turn or more (\"this turn\", \"until your next turn\") "
               "aren't rebuilt. Targets and choices inside "
               "abilities (who Hades - Looking for a Deal names, where damage goes) are "
               "picked by each card's built-in rule in the engine, not searched; the line "
               "shows what the rule picked, so check it against the board yourself. Cards you never "
               "revealed are sampled from your deck, and the opponent's hand is sampled "
               "from their deck, so the engine doesn't see their real hand.")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--deck", help="your decklist (default: the best-matching file "
                                   "in my_decks/ or meta_decks/, else the cards you showed)")
    ap.add_argument("--opp-deck", help="the opponent's decklist (default: best match)")
    ap.add_argument("--me", help='"Player 1" or "Player 2" (default: the one whose '
                                 "cards match --deck, else Player 1)")
    ap.add_argument("--cards", default=DEFAULT_CARDS)
    ap.add_argument("--turns", default="all",
                    help='"all", "last", or turn numbers like 5,7,9')
    ap.add_argument("--iters", type=int, default=2400,
                    help="MCTS iterations per decision, split across worlds "
                         "(600 is a 4x faster, noisier pass)")
    ap.add_argument("--rollout-cap", type=int, default=2,
                    help="half-turns an MCTS rollout plays before the position is "
                         "scored (the original search: 25)")
    ap.add_argument("--eval", default="learned",
                    help='position score at the end of a rollout: "learned" (default; '
                         'lorcana/eval_weights.json), "learned:PATH", "plan" or "basic" '
                         '(the original search: basic)')
    ap.add_argument("--worlds", type=int, default=3,
                    help="hidden-card samples per position")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--hand", help='your hand on the last turn, ";"-separated, '
                    "for cards the log never shows (live games)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", help="write the markdown report here (default: stdout)")
    ap.add_argument("--json", help="also write the raw results as JSON")
    args = ap.parse_args()

    db = CardDB(args.cards)
    my_deck = load_deck(args.deck, db) if args.deck else None
    with open(args.log, encoding="utf-8") as f:
        text = f.read()
    if not logparse.is_partial(text.splitlines()):
        text, undone = logclean.clean(text, args.me or "Player 1", db)
        for turn, lines in undone:
            print(f"turn {turn}: left out a move that was taken back: "
                  + "; ".join(ln for ln in lines if ln.startswith("Player")), file=sys.stderr)
    events, partial = logparse.parse(text, name_ok=lambda n: db.get(n) is not None)
    if args.me:
        me = args.me
    elif partial or my_deck is None:
        me = "Player 1"
    else:
        me = tracker.guess_me(events, [c.name for c in my_deck])
    opp_label = "Player 2" if me == "Player 1" else "Player 1"

    def ctype(name):
        c = db.get(name)
        return c.card_type if c else None

    def ctext(name):
        c = db.get(name)
        return c.text if c else ""

    tracker.MOVE_COST[0] = lambda n: (db.get(n).move_cost or 0) if db.get(n) else 0
    t = tracker.track(events, me, ctype, ctext)
    mine = deck_model(args.deck, seen_cards(events, me), db, MY_DECK_DIRS, "you")
    opp = deck_model(args.opp_deck, seen_cards(events, opp_label), db,
                     OPP_DECK_DIRS, "the opponent")
    turns = [mt for mt in t.my_turns if mt.start is not None]
    my_n = {mt.turn: k for k, mt in enumerate(turns, 1)}
    if args.hand and turns:
        names = [n.strip() for n in args.hand.split(";") if n.strip()]
        bad = [n for n in names if db.get(n) is None]
        if bad:
            sys.exit(f"--hand: not in the card list: {', '.join(bad)}")
        names = [db.get(n).name for n in names]
        last = turns[-1]
        for snap in (last.start, last.now, last.end):
            if snap is not None:
                extra = tracker.name_hand(snap, names)
        if extra > 0:
            print(f"--hand: {extra} more card(s) than unrevealed slots; extras ignored",
                  file=sys.stderr)
    if args.turns == "last":
        turns = turns[-1:]
    elif args.turns != "all":
        want = {int(x) for x in args.turns.split(",") if x.strip()}
        turns = [mt for mt in turns if mt.turn in want]
    if not turns:
        sys.exit("no turns of yours found in the log (check --me)")

    search_kw = {"rollout_cap": args.rollout_cap, "evaluator": args.eval}
    _G.update(search_kw=search_kw)
    _G.update(turns=turns, my_n=my_n, db=db, mine=mine, opp=opp, iters=args.iters,
              worlds=args.worlds, seed=args.seed)
    print(f"reviewing {len(turns)} turn(s) as {me}\n  your deck: {mine.source}\n"
          f"  opponent's deck: {opp.source}", file=sys.stderr)
    idx = list(range(len(turns)))
    if args.workers > 1 and len(turns) > 1:
        ctx = mp.get_context("fork")
        with ctx.Pool(min(args.workers, len(turns))) as pool:
            results = []
            for r in pool.imap(_work, idx):
                results.append(r)
                print(f"  turn {r['turn']} done", file=sys.stderr)
    else:
        results = []
        for i in idx:
            results.append(_work(i))
            print(f"  turn {results[-1]['turn']} done", file=sys.stderr)

    meta = {"log": os.path.basename(args.log), "me": me,
            "deck": mine.source, "opp_source": opp.source,
            "iters": args.iters, "worlds": args.worlds,
            "engine": f"rollouts of {args.rollout_cap} half-turns, {args.eval} evaluator",
            "tracker_warnings": t.warnings, "unparsed": t.unparsed}
    text = render(results, meta)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    if args.json:
        def clean(r):
            r = dict(r)
            r["recommended"] = [{k: v for k, v in st.items() if k != "action"}
                                for st in r.get("recommended", [])]
            return r
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "turns": [clean(r) for r in results]}, f, indent=2)


if __name__ == "__main__":
    main()
