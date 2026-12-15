#!/usr/bin/env python3
"""Extract the union of all cards across a checkpoint's final population and
write them as a pool file (decklist format: `1 <card name>` per line).

Usage:  python3 tools/union_from_checkpoint.py  <checkpoint.ck>  <out_pool.txt>

Exits non-zero (halting a && chain) if the checkpoint is missing/unreadable or
the union is empty, so an unattended chain fails loudly instead of feeding a
bad pool into the next stage.
"""
import json
import sys


def main():
    if len(sys.argv) != 3:
        print("usage: union_from_checkpoint.py <checkpoint.ck> <out_pool.txt>",
              file=sys.stderr)
        return 2
    ckpt, out = sys.argv[1], sys.argv[2]
    try:
        with open(ckpt) as f:
            st = json.load(f)
    except Exception as e:
        print(f"ERROR: cannot read checkpoint {ckpt}: {e}", file=sys.stderr)
        return 1

    pop = st.get("population") or []
    if not pop:
        print(f"ERROR: checkpoint {ckpt} has no population", file=sys.stderr)
        return 1

    # Union across the WHOLE population (not just the top decks): a good card
    # that got unlucky in the best decks may still survive in a weaker one, and
    # keeping it here is the insurance against a noisy stage dropping it forever.
    cards = set()
    for g in pop:
        cards.update(g.keys())
    if not cards:
        print(f"ERROR: union is empty for {ckpt}", file=sys.stderr)
        return 1

    with open(out, "w") as f:
        for name in sorted(cards):
            f.write(f"1 {name}\n")

    print(f"UNION: {ckpt}: {len(pop)} decks -> {len(cards)} unique cards "
          f"-> {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
