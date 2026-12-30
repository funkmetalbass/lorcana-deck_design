"""Stop a turn that never ends, and say what it was (Dec 30).

A real turn takes a few dozen actions at most. If some card interaction lets a
player act forever without passing (a free action that can repeat), an MCTS
rollout or a whole game would never finish: a deck-search worker once sat on
one game for over an hour. The loops below count actions per turn. Past the cap,
they stop and call `report()`:
  - a rollout (mcts.rollout) is scored as it stands, cap ROLLOUT_CAP;
  - a real game (gauntlet._play, runner.run_game) ends as at the turn cap,
    cap GAME_CAP.
A loop is a bug to fix, so `report()` prints the turn's last actions, hands and
boards to stderr (console.log in a deck search), which is enough to find the
card. Games that never reach a cap are unchanged.
"""
import sys

ROLLOUT_CAP = 500
GAME_CAP = 1000
_REPORTS = 0
_MAX_REPORTS = 5          # per process; the rest are counted, not printed


def _name(g, x):
    for zone in (g.chars, g.locs):
        o = zone.get(x) if isinstance(x, int) else None
        if o is not None:
            return o.card.name
    if isinstance(x, int):
        for q in range(g.n):
            for it in g.items[q]:
                if it.uid == x:
                    return it.card.name
    return x


def _readable(g, act):
    return "(" + ", ".join(str(_name(g, x)) for x in act) + ")"


def report(where, g, n, history):
    """Print one LOOP-GUARD report (where: 'rollout' or 'game')."""
    global _REPORTS
    _REPORTS += 1
    if _REPORTS > _MAX_REPORTS:
        if _REPORTS in (10, 100, 1000):
            print(f"LOOP-GUARD: {_REPORTS} loops stopped in this process so far",
                  file=sys.stderr, flush=True)
        return
    lines = [f"LOOP-GUARD ({where}): player {g.active} took {n} actions in turn "
             f"{g.turn} without passing; stopped it. Last actions:"]
    for q, act in list(history)[-12:]:
        lines.append(f"    p{q} {_readable(g, act)}")
    for q in range(g.n):
        pl = g.players[q]
        lines.append(f"  p{q}: lore {pl.lore}, ink {pl.ink_ready}/{pl.ink_total}, "
                     f"hand {[c.name for c in pl.hand]}")
        lines.append(f"      characters {[(c.card.name, 'ex' if c.exerted else 'rd', _name(g, c.location) if c.location is not None else '-') for c in g.my_chars(q)]}")
        lines.append(f"      locations {[l.card.name for l in g.my_locs(q)]}  "
                     f"items {[i.card.name for i in g.items[q]]}")
    print("\n".join(lines), file=sys.stderr, flush=True)
