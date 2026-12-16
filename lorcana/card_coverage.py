"""Card coverage: which source implements each card (Python, schema JSON,
keywords, vanilla), and the gate that refuses to simulate decks whose text
the engine would silently ignore.
"""
import sys

from . import abilities, schema


COVERAGE_MAX_UNIMPL_PCT = 0.0   # gate: refuse to simulate above this


def card_sources(card):
    """Return (list_of_sources, covered_bool) for one Card."""
    sources = []
    if card.name in abilities.HAND_IMPLEMENTED:
        sources.append("python")
    if card.name in schema.registry_manual_names():
        sources.append("schema-manual")
    elif schema.has_schema_entry(card.name) and \
            any(e.get("trigger") for e in schema.registry().get(card.name, [])):
        sources.append("schema-auto")
    if card.keywords:
        sources.append("keywords:" + ",".join(sorted(card.keywords)))
    if not card.text.strip():
        sources.append("vanilla")
    covered = ("python" in sources or "schema-manual" in sources
               or "schema-auto" in sources or not card.residual)
    return sources, covered


def deck_coverage(deck):
    """(unimplemented_copies, total_copies, pct, {name: copies}) for a decklist."""
    total = len(deck)
    bad = {}
    for c in deck:
        _, covered = card_sources(c)
        if not covered:
            bad[c.name] = bad.get(c.name, 0) + 1
    n_bad = sum(bad.values())
    pct = (100.0 * n_bad / total) if total else 0.0
    return n_bad, total, pct, bad


def enforce_coverage(named_decks, max_pct=None, override=False):
    """Refuse to run simulations on decks whose unimplemented share exceeds the
    gate. named_decks: list of (label, path_or_name, deck_cards)."""
    limit = COVERAGE_MAX_UNIMPL_PCT if max_pct is None else max_pct
    failures = []
    for label, name, deck in named_decks:
        n_bad, total, pct, bad = deck_coverage(deck)
        if pct > limit:
            failures.append((label, name, n_bad, total, pct, bad))
    if not failures:
        return
    print("\n" + "=" * 78)
    print(f"COVERAGE GATE FAILED (limit: {limit:.0f}% of copies unimplemented)")
    print("=" * 78)
    for label, name, n_bad, total, pct, bad in failures:
        print(f"\n  {label}: {name}")
        print(f"    {n_bad}/{total} copies ({pct:.0f}%) have text the engine ignores:")
        for cname, cnt in sorted(bad.items(), key=lambda kv: -kv[1]):
            print(f"      {cnt}x {cname}")
    print("\nSimulating these decks would silently ignore that text and produce")
    print("win rates that do not reflect the real cards. Implement the abilities")
    print("(abilities.py / abilities_manual.json), or re-run with --allow-unimplemented")
    print("if you understand the results are unreliable.")
    if not override:
        sys.exit(2)
    print("\n--allow-unimplemented set: continuing anyway. RESULTS ARE UNRELIABLE.\n")

