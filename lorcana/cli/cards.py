"""CLI commands about cards: `manifest` and `coverage`."""
from .. import abilities
from ..card_coverage import COVERAGE_MAX_UNIMPL_PCT, card_sources, deck_coverage
from ..runner import load


def cmd_manifest(args):
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    print("=" * 70)
    print("IMPLEMENTED CARDS (audit ability translations against real cards)")
    seen = set()
    for label, deck in (("DECK A", deckA), ("DECK B", deckB)):
        print(f"\n--- {label} ---")
        for c in deck:
            if c.name in seen: continue
            seen.add(c.name)
            flag = "  ** PLACEHOLDER STATS **" if c.placeholder else ""
            print(f"  {c.name} [{c.card_type} {c.cost}ink"
                  + (f" {c.strength}/{c.willpower} L{c.lore}" if c.is_character else "")
                  + (f" W{c.willpower} L{c.lore} move{c.move_cost}" if c.is_location else "")
                  + ("" if c.inkable else " NONINKABLE") + "]" + flag)
    print("\n" + "=" * 70)
    print("ASSUMPTIONS & HEURISTIC SIMPLIFICATIONS")
    for i, a in enumerate(abilities.ASSUMPTIONS, 1):
        print(f"\n{i}. {a}")



def cmd_coverage(args):
    """Per-card implementation-source report for both decks; the gate that
    keeps unimplemented cards visible (Phase 2/4 of the generalization)."""
    db, deckA, deckB = load(args.db, args.deck_a, args.deck_b)
    any_unimpl = False
    for label, deck in (("DECK A", deckA), ("DECK B", deckB)):
        print(f"\n=== {label} ===")
        seen = set()
        for c in deck:
            if c.name in seen:
                continue
            seen.add(c.name)
            sources, covered = card_sources(c)
            status = "ok          " if covered else "UNIMPLEMENTED"
            if not covered:
                any_unimpl = True
            print(f"  [{status}] {c.name[:44]:44s} {' + '.join(sources) or '-'}")
            if not covered:
                print(f"                unhandled text: {c.residual[:90]}")
    print()
    for label, deck in (("DECK A", deckA), ("DECK B", deckB)):
        n_bad, total, pct, _ = deck_coverage(deck)
        verdict = "PASS" if pct <= COVERAGE_MAX_UNIMPL_PCT else "FAIL"
        print(f"  {label}: {n_bad}/{total} copies unimplemented ({pct:.0f}%)  "
              f"[gate {COVERAGE_MAX_UNIMPL_PCT:.0f}%: {verdict}]")
    if any_unimpl:
        print("\nWARNING: deck(s) contain UNIMPLEMENTED cards -- simulation "
              "results will silently ignore that text. Add schema entries or "
              "Python logic before trusting win rates.")
    else:
        print("\nAll deck cards covered (python / schema / keywords / vanilla).")



def register(sub):
    sub.add_parser("manifest").set_defaults(func=cmd_manifest)
    sub.add_parser("coverage").set_defaults(func=cmd_coverage)
