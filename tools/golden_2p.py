"""2-player regression check: replays seeded greedy (and a few MCTS) games
between the sample and meta decks and compares each game's full log hash with
tools/golden_2p.json.

  python3 tools/golden_2p.py            # check (exit 1 on any difference)
  python3 tools/golden_2p.py record     # re-record after an intended change

Recorded before the multiplayer refactor: every 2-player game still plays out
identically (only some log wording changed). Run from the repo root.
tools/golden_trace.py is the bigger check (859 games, every decision)."""
import sys, os, json, hashlib, random, glob
sys.path.insert(0, os.getcwd())
from lorcana.cards import CardDB, parse_decklist
from lorcana.cli import run_game, make_policy
db = CardDB("card_lists/master_list-infinity.json")
# The frozen copies in test/decks/meta/, so editing meta_decks/ never moves
# a golden result.
decks = ["sample:A", "sample:B"] + sorted(glob.glob("test/decks/meta/*.txt"))
D = {d: parse_decklist(d, db)[0] for d in decks}
res = {}
pairs = []
for i in range(len(decks)):
    pairs.append((decks[i], decks[(i + 1) % len(decks)]))
    pairs.append((decks[i], decks[(i + 5) % len(decks)]))
for k, (a, b) in enumerate(pairs):
    for s in range(2):
        seed = 100 + 7 * k + s
        log = []
        g = run_game(D[a], D[b], make_policy("greedy", 0, 1), make_policy("greedy", 0, 2), seed=seed, log=log)
        res[f"{a}|{b}|{seed}"] = [g.winner, g.turn, g.players[0].lore, g.players[1].lore,
                                  hashlib.sha1("\n".join(log).encode()).hexdigest()]
for k, (a, b) in enumerate(pairs[:4]):
    seed = 900 + k; log = []
    g = run_game(D[a], D[b], make_policy("mcts", 30, 5), make_policy("greedy", 0, 2), seed=seed, log=log)
    res[f"mcts|{a}|{b}|{seed}"] = [g.winner, g.turn, g.players[0].lore, g.players[1].lore,
                                   hashlib.sha1("\n".join(log).encode()).hexdigest()]
mode = sys.argv[1] if len(sys.argv) > 1 else "check"
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "golden_2p.json")
if mode == "record":
    json.dump(res, open(out, "w"), indent=1); print("recorded", len(res))
else:
    ref = json.load(open(out)); bad = [k for k in ref if ref[k] != res.get(k)]
    print(f"golden: {len(ref)-len(bad)}/{len(ref)} identical")
    for k in bad[:10]: print(" DIFF", k, ref[k], res.get(k))
    sys.exit(1 if bad else 0)
