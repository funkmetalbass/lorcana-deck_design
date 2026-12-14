#!/usr/bin/env python3
"""Write the top-K decks of a deckbuild checkpoint as decklist files.

Uses the final-scoring block (written after the last generation) when present,
plus the best-ever genome; otherwise dumps the first K of the population (the
elites are carried at the front of each generation).

    python3 tools/ck_top.py stage.ck out_prefix [K]
    -> out_prefix_1.txt ... out_prefix_K.txt, out_prefix_best.txt
"""
import json
import sys


def write(g, path):
    with open(path, "w") as f:
        for n, k in sorted(g.items(), key=lambda x: (-x[1], x[0])):
            f.write(f"{k} {n}\n")


def main():
    ck, prefix = sys.argv[1], sys.argv[2]
    k = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    st = json.load(open(ck))
    pop = st["population"]
    fin = st.get("final") or {}
    fits = fin.get("fits")
    order = (sorted(range(len(pop)), key=lambda i: -fits[i])
             if fits and len(fits) == len(pop) else list(range(len(pop))))
    seen = set()
    n = 0
    for i in order:
        key = tuple(sorted(pop[i].items()))
        if key in seen:
            continue
        seen.add(key)
        n += 1
        write(pop[i], f"{prefix}_{n}.txt")
        print(f"{prefix}_{n}.txt  fitness={fits[i]:.3f}" if fits else f"{prefix}_{n}.txt")
        if n >= k:
            break
    if fin.get("best_g"):
        write(fin["best_g"], f"{prefix}_best.txt")
        print(f"{prefix}_best.txt  best-ever greedy fitness={fin.get('best_f', 0):.3f}")


if __name__ == "__main__":
    main()
