"""Running games: load decks, build policies, play a 2-player game, and
format actions and boards for people. Used by the CLI, the analysis tools,
the tests and tools/.
"""
import collections
import random
import sys

from .cards import CardDB, parse_decklist
from .engine import Game
from .policies import default_mulligan, random_policy, greedy_policy
from . import loopguard, mcts


def load(db_path, a_path, b_path):
    db = CardDB(db_path)
    deckA, errA, warnA = parse_decklist(a_path, db)
    deckB, errB, warnB = parse_decklist(b_path, db)
    for e in errA + errB:
        print("ERROR:", e); sys.exit(1)
    for w in warnA + warnB:
        print("WARNING:", w)
    used = {c.name for c in deckA + deckB}
    for kept, dups in sorted(db.name_collisions.items()):
        if kept in used:
            print(f"WARNING: {db_path} contains duplicate entries differing only "
                  f"by case: '{kept}' and {dups}. Using '{kept}'; remove the "
                  f"duplicate from the JSON.")
    return db, deckA, deckB


def fmt_action(game, a):
    if len(a) > 1 and isinstance(a[-1], tuple) and a[-1] and a[-1][0] == "siphon":
        return fmt_action(game, a[:-1]) + " [don't pay for Source of the Vine]"
    if len(a) > 1 and isinstance(a[-1], tuple) and a[-1] and a[-1][0] == "decline":
        names = sorted({i.split("#")[0] for i in a[-1][1]})
        return _fmt_action(game, a[:-1]) + f" [decline: {'; '.join(names)}]"
    return _fmt_action(game, a)


def _fmt_action(game, a):
    k = a[0]
    if k == "pass": return "End turn"
    if k == "ink": return f"Ink {a[1]}"
    if k == "quest":
        ch = game.chars[a[1]]
        s = f"Quest {ch.card.name} (+{game.eff_lore(ch)} lore)"
        if len(a) > 2 and a[2] == "sh_banish":
            s += " [banish Sleepy Hollow: +2 lore & Evasive]"
        elif len(a) > 2 and a[2] == "sh_keep":
            s += " [keep Sleepy Hollow]"
        return s
    if k == "challenge":
        att = game.chars[a[1]]
        tgt = (game.chars.get(a[3]) or game.locs.get(a[3]))
        return f"Challenge: {att.card.base_name} -> {tgt.card.name if tgt else '?'}"
    if k == "move":
        s = f"Move {game.chars[a[1]].card.base_name} -> {game.locs[a[2]].card.base_name}"
        if len(a) > 3 and a[3] == "zoo_draw":
            s += " [Zootopia: draw then discard]"
        elif len(a) > 3 and a[3] == "zoo_skip":
            s += " [Zootopia: no draw]"
        return s
    if k == "play_discard": return f"Play {a[1]} from discard (Remember Me, enters exerted)"
    if k == "sing": return f"Sing {a[1]}"
    if k == "sing_together": return f"Sing Together {a[1]}"
    if k == "cast": return f"Cast {a[1]}"
    if k == "play":
        s = f"Play {a[1]}"
        pd = dict(a[2]) if len(a) > 2 and a[2] else {}
        bits = []
        for key, v in pd.items():
            if v in (None, False): continue
            if key == "shift": bits.append(f"shift onto #{v}")
            elif key == "exerted": bits.append("enter exerted")
            elif key == "scheme": bits.append("draw (opp +2 lore)")
            elif key == "ret": bits.append(f"return {v}")
            elif key == "free": bits.append(f"free-play {v}")
            elif key == "loc_id": bits.append(f"protect {game.locs[v].card.base_name}" if v in game.locs else "")
            elif key == "loc" and isinstance(v, int): bits.append(f"to {game.locs[v].card.base_name}" if v in game.locs else "")
            elif key == "loc": bits.append(f"from discard: {v}")
            elif key == "char": bits.append(f"move {game.chars[v].card.base_name}" if v in game.chars else "")
        if bits: s += " [" + ", ".join(b for b in bits if b) + "]"
        return s
    return str(a)


def show_board(game, viewer):
    for p in (0, 1):
        pl = game.players[p]
        tag = "YOU" if p == viewer else "OPP"
        print(f"\n[{tag}] P{p}  lore {pl.lore}/20  ink {pl.ink_well}/{pl.ink_total}" + (f" +{pl.ink_drops} drop(s)" if pl.ink_drops else "") + "  "
              f"hand {len(pl.hand)}  deck {len(pl.deck)}  discard {len(pl.discard)}")
        for loc in game.my_locs(p):
            occupants = [c.card.base_name for c in game.chars.values() if c.location == loc.uid]
            print(f"   LOC #{loc.uid} {loc.card.name}  W{loc.card.willpower - loc.damage}/"
                  f"{loc.card.willpower}  lore/turn {game.loc_lore(loc)}"
                  + (f"  <{', '.join(occupants)}>" if occupants else ""))
        for ch in game.my_chars(p):
            st = []
            if ch.exerted: st.append("EXERTED")
            if not game.is_dry(ch): st.append("drying")
            if ch.location: st.append(f"@{game.locs[ch.location].card.base_name}" if ch.location in game.locs else "")
            print(f"   #{ch.uid} {ch.card.name}  {game.eff_strength(ch)}/"
                  f"{game.eff_willpower(ch) - ch.damage}(of {game.eff_willpower(ch)}) "
                  f"L{game.eff_lore(ch)} {' '.join(st)}")
    pl = game.players[viewer]
    print(f"\nYour hand: " + ", ".join(
        f"{c.name}({game.play_cost(viewer, c)}{'' if c.inkable else ',NI'})" for c in pl.hand))



def make_policy(name, iters, seed):
    if name == "random":
        return lambda g, rng: random_policy(g, rng)
    if name == "greedy":
        return lambda g, rng: greedy_policy(g, rng)
    if name == "mcts":
        return mcts.mcts_policy_factory(iterations=iters, seed=seed)
    raise ValueError(name)


def run_game(deckA, deckB, polA, polB, seed=None, log=None, turn_cap=120, first=None):
    g = Game(deckA, deckB, seed=seed, log=log)
    if first is not None and first == 1:
        # swap seats so 'first' player starts; simpler: Game always starts P0,
        # so alternate by swapping decks & policies outside. Here: no-op.
        pass
    g.start(mulligan_fn=lambda game, p: default_mulligan(game, p))
    rng = random.Random(seed)
    turn, n, hist = g.turn, 0, collections.deque(maxlen=12)
    while g.winner is None and g.turn < turn_cap:
        pol = polA if g.active == 0 else polB
        a = pol(g, rng)
        if log is not None:
            log.append(f"P{g.active}: {fmt_action(g, a)}")
        q = g.active
        g.apply(a)
        if g.turn != turn:
            turn, n = g.turn, 0
            continue
        n += 1
        hist.append((q, a))
        if n >= loopguard.GAME_CAP:          # a turn that never ends: stop as at the turn cap
            loopguard.report("game", g, n, hist)
            break
    if g.winner is None:  # turn cap (or a stopped loop): decide on lore
        if g.players[0].lore != g.players[1].lore:
            g.winner = 0 if g.players[0].lore > g.players[1].lore else 1
    return g

