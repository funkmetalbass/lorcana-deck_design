"""Deckbuilder: evolve a legal 60-card deck from a larger card pool, scored by
win rate against a FIELD of opponent decks.

Why a GA (and not gauntlet-style single-card tweaks)
----------------------------------------------------
With ~100 pool cards and a 4-copy limit the space of legal 60-card decks is on
the order of 10^40 -- unenumerable, and unreachable by one-card hill climbing
because card value is deeply interactive (a card is good *because of* the shell
around it). A population-based search with crossover recombines whole synergy
blocks, which is what you need to escape local optima.

The binding constraint is EVALUATION COST, not search cleverness: an MCTS game
costs ~20s, so a full-MCTS GA is infeasible (thousands of decks x hundreds of
games). Hence a two-tier fitness:
    * `greedy` policy (~10ms/game) drives the GA loop -- thousands of decks
    * `mcts` re-scores only the finalists -- correcting greedy's blind spots
Greedy systematically undervalues decks needing clever sequencing (it will, for
instance, ink away location payoffs it can't plan around). The MCTS verification
pass exists precisely to catch that bias; it is not optional if you intend to
trust the winner.

Genome & legality
-----------------
An individual is a dict {card_name: copies}, copies in 1..4, summing to exactly
60, using at most 2 ink colors. Mutation/crossover may violate this; rather than
rejecting offspring (wasteful) we REPAIR them back into legality, which keeps
selection pressure on quality instead of on constraint satisfaction.
"""
import json
import os
import random
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool

from ..cards import CardDB, parse_decklist
from .gauntlet import _play, make_policy
from .. import pilot

DECK_SIZE = 60
MAX_COPIES = 4
MAX_INKS = 2

# The run's deck constraints. evolve() sets them from its arguments (run.py
# deckbuild --force / --min-songs / --min-one-drops) through configure(); by
# default nothing is forced and there are no quotas. (Until Dec 16 the defaults
# forced 4x Powerline - World's Greatest Rock Star and 4x Max Goof - Chart
# Topper, with 12 songs and 4 one-drops, into every search.)
#
# FORCE: cards every genome must contain, at the given minimum copy count.
# Enforced in repair(), which is the single chokepoint all genomes pass through
# (random, seeded, crossover, mutate all end by calling it). The name must
# match the DB card name EXACTLY or the force does nothing (with a warning).
FORCE = {}

# --- CATEGORY QUOTAS -------------------------------------------------------
# Minimum COPIES (not distinct names) of a whole category, enforced in repair()
# alongside FORCE. 0 disables a quota.
#
# Why these exist: fitness is measured by a greedy policy that evaluates one
# turn at a time, so it systematically undervalues cards whose payoff is
# structural rather than immediate. A song is only good if you have a singer
# two turns later; a 1-cost body is only good because it makes turn-3 singing
# possible at all. Greedy inks both away, and the GA then never explores the
# region of deck-space where the archetype works. A hard floor is a blunt fix
# for a biased signal -- expect fitness to push back, i.e. these floors will
# sit exactly AT their minimum rather than finding their own level.
MIN_SONGS = 0        # song copies (Actions with the Song classification)
MIN_ONE_DROPS = 0    # 1-cost Character/Location/Item copies (NOT actions)

# Ceiling on copies of cards that can't be put into the inkwell. None = no cap
# (the library default, so existing callers are unchanged); run.py deckbuild
# --max-uninkable defaults to 12, i.e. 20% of a deck. Forced copies always
# count in full; when the cap and a quota floor conflict, the cap wins and the
# report marks the quota SHORT.
MAX_UNINKABLE = None

_FORCE_WARNED = {}   # warn-once per missing/illegal forced card or unmeetable quota


def configure(force=None, min_songs=0, min_one_drops=0, max_uninkable=None):
    """Set the run's deck constraints: {card name: minimum copies}, the song
    and 1-cost-permanent copy floors (0 = none), and the ceiling on uninkable
    copies (None = none)."""
    global FORCE, MIN_SONGS, MIN_ONE_DROPS, MAX_UNINKABLE
    FORCE = dict(force or {})
    MIN_SONGS = min_songs
    MIN_ONE_DROPS = min_one_drops
    MAX_UNINKABLE = max_uninkable


def parse_force(specs):
    """["NAME:N", ...] -> {NAME: N}. The count follows the LAST colon, so card
    names containing colons work. "A|B|C:N" is an either/or floor: at least N
    copies of ONE of the names (see _pick_alternative)."""
    force = {}
    for f in specs:
        name, _, n = f.rpartition(":")
        force[name.strip()] = int(n)
    return force


_SEED_LINE = re.compile(r"^\s*(\d+)\s+(.+?)\s*$")


def read_seed_deck(path):
    """A decklist file as a genome {name: copies} (names not checked)."""
    g = Counter()
    with open(path) as f:
        for raw in f:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            m = _SEED_LINE.match(s)
            if m:
                g[m.group(2)] += int(m.group(1))
    return dict(g)


def _quota_specs(legal):
    """Build the active quota list for an ink-legal card set.

    Returns [(label, members_set, floor)]. Membership is derived from `legal`,
    so a quota can only ever pull in ink-legal pool cards.

    The member sets are only tested for membership or iterated through
    sorted(...) (see repair()): rng.choice over a set's own order would make
    card selection depend on string hashing and break --seed reproducibility."""
    raw = []
    if MIN_SONGS > 0:
        raw.append(("song",
                    set(sorted(c.name for c in legal if c.is_song)),
                    MIN_SONGS))
    if MIN_ONE_DROPS > 0:
        raw.append(("1-cost permanent",
                    set(sorted(c.name for c in legal if c.cost == 1
                               and c.card_type in ("Character", "Location", "Item"))),
                    MIN_ONE_DROPS))
    # Clamp each floor to what the pool can physically supply. An unreachable
    # floor would otherwise mark every member permanently un-trimmable, since
    # the count can never climb to the floor that lifts the protection.
    return [(label, members, min(floor, len(members) * MAX_COPIES))
            for label, members, floor in raw]


# =====================================================================
# Pool loading
# =====================================================================
def load_pool(path, db, ink_pair=None):
    """Read a pool file (a decklist of any size). Returns the list of unique
    Card objects available, filtered to `ink_pair` if given."""
    cards, errors, _ = parse_decklist(path, db)
    if errors:
        for e in errors:
            print("ERROR:", e)
        sys.exit(1)
    uniq = {}
    for c in cards:
        uniq[c.name] = c
    pool = list(uniq.values())
    if ink_pair:
        want = set(i.strip().title() for i in ink_pair)
        # A dual-ink card is on-ink if it shares ANY ink with the requested pair.
        dropped = [c.name for c in pool if c.ink_types.isdisjoint(want)]
        pool = [c for c in pool if not c.ink_types.isdisjoint(want)]
        if dropped:
            print(f"Ink filter {sorted(want)}: dropped {len(dropped)} off-ink card(s): "
                  f"{', '.join(sorted(dropped)[:6])}{'...' if len(dropped) > 6 else ''}")
    return pool


def pool_capacity(pool):
    return len(pool) * MAX_COPIES


# =====================================================================
# Genome: {card_name: copies}
# =====================================================================
def genome_size(g):
    return sum(g.values())


def genome_inks(g, by_name):
    return set().union(*(by_name[n].ink_types for n in g)) if g else set()


def _pick_alternative(names, g, rng):
    """Which card of an either/or floor carries it in this genome: the one the
    deck already plays most, ties (including "none yet") broken at random. So a
    deck that meets the floor is left alone, and the search is free to move
    between the alternatives."""
    top = max(g.get(n, 0) for n in names)
    return rng.choice([n for n in names if g.get(n, 0) == top])


def repair(g, pool, rng, ink_pair=None):
    """Force a genome back into legality: <=2 inks, 1..4 copies, exactly 60."""
    by_name = {c.name: c for c in pool}
    g = {n: max(0, min(MAX_COPIES, k)) for n, k in g.items() if k > 0 and n in by_name}

    # --- ink legality: keep the 2 inks with the most copies, drop the rest ---
    if ink_pair:
        keep_inks = set(i.strip().title() for i in ink_pair)
    else:
        counts = Counter()
        for n, k in g.items():
            # Credit each ink a (possibly dual-ink) card belongs to.
            for ink in by_name[n].ink_types:
                counts[ink] += k
        if not counts:
            # An EMPTY genome credits no inks, which left keep_inks empty and
            # made every pool card "off-ink" -- so repair() raised and
            # `deckbuild` without --inks died before generation 0
            # (random_genome() starts from {}). Fall back to the inks best
            # represented in the pool itself.
            for c in pool:
                for ink in c.ink_types:
                    counts[ink] += 1
        keep_inks = set(i for i, _ in counts.most_common(MAX_INKS))
    # A card is legal if it shares any ink with the kept inks.
    g = {n: k for n, k in g.items() if not by_name[n].ink_types.isdisjoint(keep_inks)}

    legal = [c for c in pool if not c.ink_types.isdisjoint(keep_inks)]
    if not legal:
        raise ValueError("no pool cards match the requested ink pair")
    if len(legal) * MAX_COPIES < DECK_SIZE:
        raise ValueError(
            f"pool too small: {len(legal)} legal cards x {MAX_COPIES} copies "
            f"= {len(legal)*MAX_COPIES} < {DECK_SIZE} required")

    # --- forced minimums: guarantee required cards at their floor ---
    # Applied after ink-legality so a forced card must be a legal pool card that
    # survives the ink filter; a forced card absent from `legal` is skipped
    # (with a one-time warning) rather than silently reintroduced as illegal.
    forced = {}
    for name, floor in FORCE.items():
        if "|" in name:   # either/or floor
            alts = [n.strip() for n in name.split("|")]
            ok = [n for n in alts if any(c.name == n for c in legal)]
            if len(ok) < len(alts) and not _FORCE_WARNED.get(name):
                print(f"WARNING: not in the pool or off-ink, so not available "
                      f"for the either/or floor: "
                      f"{', '.join(n for n in alts if n not in ok)}")
                _FORCE_WARNED[name] = True
            if not ok:
                continue
            name = _pick_alternative(ok, g, rng)
        if name in by_name and any(c.name == name for c in legal):
            fl = max(forced.get(name, 0), min(MAX_COPIES, max(1, floor)))
            forced[name] = fl
            g[name] = max(g.get(name, 0), fl)
        elif name in by_name and not _FORCE_WARNED.get(name):
            print(f"WARNING: forced card {name!r} is not ink-legal for this "
                  f"pool/inks; not forcing it.")
            _FORCE_WARNED[name] = True
        elif name not in by_name and not _FORCE_WARNED.get(name):
            print(f"WARNING: forced card {name!r} not found in pool; "
                  f"not forcing it.")
            _FORCE_WARNED[name] = True

    # --- uninkable ceiling (MAX_UNINKABLE) ---
    # Every step below that ADDS copies asks _room() first; the pass after the
    # quotas trims any excess. Forced uninkable copies always count in full,
    # so the effective cap is never below them.
    _uk = set(sorted(c.name for c in legal if not c.inkable))
    _ucap = None
    if MAX_UNINKABLE is not None:
        _forced_uk = sum(fl for n, fl in forced.items() if n in _uk)
        _ucap = max(MAX_UNINKABLE, _forced_uk)
        if _forced_uk > MAX_UNINKABLE and not _FORCE_WARNED.get("_ucap"):
            print(f"WARNING: forced uninkable copies ({_forced_uk}) exceed "
                  f"MAX_UNINKABLE={MAX_UNINKABLE}; capping at {_forced_uk}.")
            _FORCE_WARNED["_ucap"] = True
        _ink_copies = sum(MAX_COPIES for c in legal if c.inkable)
        if _ink_copies + _ucap < DECK_SIZE and not _FORCE_WARNED.get("_ucap_pool"):
            print(f"WARNING: pool has {_ink_copies} inkable copies + cap "
                  f"{_ucap} uninkable < {DECK_SIZE}; decks will break the cap.")
            _FORCE_WARNED["_ucap_pool"] = True
            _ucap = DECK_SIZE - _ink_copies

    def _ucount(gg):
        return sum(k for n, k in gg.items() if n in _uk)

    def _room(name, add=1):
        """May `add` more copies of `name` go in without passing the cap?"""
        return _ucap is None or name not in _uk or _ucount(g) + add <= _ucap

    # --- category quotas: songs, 1-cost permanents ---
    # Placed after ink-legality and after FORCE, so a forced card that happens
    # to be a quota member already counts toward its floor.
    _quotas = _quota_specs(legal)

    def _qcount(gg, members):
        return sum(k for n, k in gg.items() if n in members)

    def _protected(gg, reduce_by=1):
        """Names that must not lose `reduce_by` copies right now, because doing
        so would push some quota below its floor.

        `reduce_by` matters: the re-normalize pass below can delete a 2-of
        outright, which removes TWO copies. Protecting only at `count <= floor`
        would let a quota sitting one copy above its floor be knocked two
        copies below it."""
        out = set()
        for _label, members, floor in _quotas:
            if _qcount(gg, members) - reduce_by < floor:
                out |= members
        return out

    for _label, _members, _floor in _quotas:
        if len(_members) * MAX_COPIES < _floor and not _FORCE_WARNED.get("_q:" + _label):
            print(f"WARNING: pool has {len(_members)} ink-legal {_label}(s) "
                  f"({len(_members) * MAX_COPIES} copies) < floor {_floor}; "
                  f"that quota cannot be met and will be left short.")
            _FORCE_WARNED["_q:" + _label] = True
        qguard = 0
        while _qcount(g, _members) < _floor and qguard < 10000:
            qguard += 1
            # Prefer topping up a member the genome ALREADY chose. Sprinkling a
            # fresh random member on every repair would make these slots pure
            # noise that selection never gets to act on -- the floor would be
            # met, but WHICH songs / 1-drops would be re-rolled every generation.
            present = [n for n in sorted(_members)
                       if 0 < g.get(n, 0) < MAX_COPIES and _room(n)]
            if present:
                pick = rng.choice(present)
                g[pick] = g[pick] + 1
            else:
                newc = [n for n in sorted(_members) if n not in g and _room(n, 2)]
                if not newc:
                    break
                # Enter at 2, never 1: the no-singleton fixup below resolves a
                # 1-of by promoting OR dropping, and a drop would undo the quota.
                g[rng.choice(newc)] = 2

    # --- enforce the uninkable ceiling ---
    # Trim the excess from uninkable cards above their forced floor, sparing
    # quota-protected ones while any other choice exists. As in the
    # re-normalize pass below: drop a 2-of whole before shaving a 3/4-of, so
    # the cut doesn't fall on the deck's most-played cards first. The size
    # pass then refills the deck, with inkable cards once the cap is reached.
    uguard = 0
    while _ucap is not None and _ucount(g) > _ucap and uguard < 10000:
        uguard += 1
        over = [n for n in sorted(g) if n in _uk and g[n] > forced.get(n, 0)]
        if not over:
            break
        prot = _protected(g, 1)
        free = [n for n in over if n not in prot] or over
        twos = [n for n in free if g[n] == 2 and forced.get(n, 0) == 0]
        big = [n for n in free if g[n] >= 3]
        if twos:
            del g[rng.choice(twos)]
        elif big:
            g[rng.choice(big)] -= 1
        else:
            pick = rng.choice(free)
            g[pick] -= 1
            if g[pick] == 0:
                del g[pick]

    # --- size: add or remove copies until exactly 60 ---
    size = genome_size(g)
    guard = 0
    while size < DECK_SIZE and guard < 10000:
        guard += 1
        # Top up cards the deck already plays before adding new ones. Drawing
        # from the whole pool almost always picked a card NOT in the deck,
        # which the no-singleton fixup then turned into a new 2-of; with no
        # selection at all, that drifted any list to ~28 cards / ~1 four-of
        # within 30 generations. New cards still enter through mutate().
        cands = [n for n in sorted(g) if g[n] < MAX_COPIES and _room(n)]
        if not cands:
            cands = [c.name for c in legal
                     if g.get(c.name, 0) < MAX_COPIES and _room(c.name)]
        if not cands:
            break
        pick = rng.choice(cands)
        g[pick] = g.get(pick, 0) + 1
        size += 1
    while size > DECK_SIZE and guard < 20000:
        guard += 1
        # trim, but never below a forced floor or a quota floor
        _prot = _protected(g, 1)
        cands = [n for n, k in g.items()
                 if k > forced.get(n, 0) and n not in _prot]
        if not cands:
            # Nothing unprotected left. A legal 60 is a hard game rule; a quota
            # is only a search bias, so the quota yields. _format_report marks
            # the result SHORT so this never passes unnoticed.
            cands = [n for n, k in g.items() if k > forced.get(n, 0)]
        if not cands:
            break
        pick = rng.choice(cands)
        g[pick] -= 1
        if g[pick] == 0:
            del g[pick]
        size -= 1

    # --- no singletons: every included card must be 2..4 copies ---
    # Resolve each 1-of by either promoting it to 2 or dropping it, chosen so the
    # deck can still reach exactly 60. Iterate because each change shifts size.
    fixup_guard = 0
    while fixup_guard < 20000:
        fixup_guard += 1
        singles = [n for n, k in g.items() if k == 1 and forced.get(n, 0) <= 1]
        # forced cards with floor 1 could legitimately be a 1-of; if you want
        # forced floors to also obey no-singleton, raise their floor to 2 in FORCE.
        if not singles:
            break
        size = genome_size(g)
        n = rng.choice(singles)
        # A quota member at its floor must be PROMOTED even when the deck is
        # oversize; dropping it is what would break the floor. The re-normalize
        # pass below absorbs the extra copy from somewhere unprotected.
        # An uninkable 1-of with no room under the cap is dropped, never
        # promoted; the re-normalize pass refills with an inkable card.
        if (size <= DECK_SIZE or n in _protected(g, 1)) and _room(n):
            g[n] = 2            # promote (adds 1 to size)
        else:
            del g[n]            # drop (removes 1 from size)

    # After singleton fixup the size may be off by a little; re-normalize WITHOUT
    # creating new singletons: only add to cards already >=1 (making them >=2),
    # and only trim cards that are >=3 (so they stay >=2), or drop a 2 to 0.
    # ONE convergent loop, not grow-then-trim. Both directions move in steps of
    # 2 sometimes (adding a new card as a 2-of; deleting a 2-of outright), so
    # either can overshoot -- e.g. trimming 61 by deleting a 2-of lands on 59.
    # Sequential grow-then-trim has no way back from that overshoot and returns
    # a 59-card deck. Looping until size == DECK_SIZE self-corrects instead.
    size = genome_size(g)
    guard = 0
    while size != DECK_SIZE and guard < 60000:
        guard += 1
        if size < DECK_SIZE:
            # prefer topping up an existing card (keeps it >=2); else add a NEW
            # card as a 2-of to avoid creating a transient singleton.
            present = [n for n in g if g[n] < MAX_COPIES and _room(n)]
            if present:
                pick = rng.choice(present)
                g[pick] += 1
                size += 1
            else:
                newc = [c.name for c in legal
                        if c.name not in g and _room(c.name, 2)]
                if not newc:
                    break
                g[rng.choice(newc)] = 2
                size += 2
        else:
            # Drop a 2-of entirely, else trim a card that stays >=2 (never leave
            # a 1). Strict priority: EVERY unprotected option is exhausted
            # before a quota is allowed to yield. Falling back to a protected
            # 3-of merely because no unprotected 3-of exists would breach the
            # floor while unprotected 2-ofs were still sitting there.
            # deleting a 2-of removes TWO copies, so test the quota at depth 2.
            _prot1 = _protected(g, 1)
            _prot2 = _protected(g, 2)
            threes = [n for n, k in g.items()
                      if k >= 3 and k - 1 >= forced.get(n, 0)]
            twos = [n for n, k in g.items()
                    if k == 2 and forced.get(n, 0) < 2]
            free3 = [n for n in threes if n not in _prot1]
            free2 = [n for n in twos if n not in _prot2]
            # Drop a 2-of before shaving a 3- or 4-of: the other order cut
            # the deck's most-played cards first and was the second source
            # of the drift toward piles of 2-ofs.
            pick2 = rng.choice(free2) if free2 else None
            # One over, and once that 2-of is gone nothing could grow back by
            # a single copy (every other card at 4, or capped by
            # MAX_UNINKABLE): dropping it would land on 59, the grow branch
            # could only add a new 2-of, and the loop would bounce 59 <-> 61
            # until its guard ran out on an illegal 61. Shave a 3/4-of instead.
            bounce = (pick2 is not None and size == DECK_SIZE + 1 and free3
                      and not any(g[n] < MAX_COPIES and _room(n)
                                  for n in g if n != pick2))
            if free2 and not bounce:
                del g[pick2]; size -= 2
            elif free3:
                pick = rng.choice(free3); g[pick] -= 1; size -= 1
            elif threes:                 # quota yields; a legal 60 is a hard rule
                pick = rng.choice(threes); g[pick] -= 1; size -= 1
            elif twos:
                pick = rng.choice(twos); del g[pick]; size -= 2
            else:
                break
    return g


def random_genome(pool, rng, ink_pair=None):
    g = {}
    return repair(g, pool, rng, ink_pair)


def seeded_genomes(pool, rng, n, ink_pair=None, seed_decks=()):
    """Generation 0's seeded half: every seed deck first (repaired), then two
    rounds of light mutants of them, so each seed's region of deck-space is
    explored rather than a single point, then cluster seeds for the rest. When
    the slots run out it is mutants that are left out, not seed decks. (Until
    Dec 25 each seed was followed by its mutants, so with 8 slots the last 2 of
    5 seed decks never played.)

    seed_decks: [(path, genome)], e.g. from read_seed_deck. Repaired, so the
    forced floors and the ink limits still apply."""
    names = {c.name for c in pool}
    seeds = []
    for p, g in seed_decks:
        base = os.path.basename(p)
        miss = [k for k in g if k not in names]
        if miss:
            print(f"seed deck {base}: "
                  f"{len(miss)} card(s) not in pool, dropped: "
                  f"{', '.join(miss[:5])}")
        fixed = repair(dict(g), pool, rng, ink_pair)
        if fixed in seeds:
            print(f"seed deck {base}: same as an earlier seed deck, skipped")
            continue
        lost = sum(max(0, k - fixed.get(c, 0)) for c, k in g.items())
        print(f"seed deck {base}: "
              + (f"{lost} of its {genome_size(g)} cards replaced to fit the "
                 f"pool and the deck constraints" if lost else
                 "enters the search unchanged"))
        seeds.append(fixed)
    if len(seeds) > n:
        print(f"WARNING: {len(seeds)} seed decks but only {n} seeded slots "
              f"(half of --pop); the last {len(seeds) - n} are left out.")
    out = seeds + [mutate(dict(g), pool, rng, 0.15, ink_pair)
                   for _ in range(2) for g in seeds]
    out = out[:n]
    return out + _cluster_genomes(pool, rng, n - len(out), ink_pair)


def _cluster_genomes(pool, rng, n, ink_pair=None):
    """Structure-aware seeds: build around synergy clusters (shared
    classifications and named-card dependencies) rather than pure noise, so the
    GA doesn't burn its budget climbing out of incoherent decks."""
    seeds = []
    # cluster by classification
    by_cls = defaultdict(list)
    for c in pool:
        # sorted: classifications is a set, whose order follows Python's
        # per-process string hashing; unsorted, the clusters (and so the whole
        # search) differed between runs with the same --seed
        for cl in sorted(c.classifications or {"_none"}):
            by_cls[cl].append(c)
    clusters = [v for k, v in by_cls.items() if len(v) >= 4]
    rng.shuffle(clusters)
    for i in range(n):
        g = {}
        if clusters:
            core = clusters[i % len(clusters)]
            for c in core:
                g[c.name] = rng.randint(2, MAX_COPIES)
        seeds.append(repair(g, pool, rng, ink_pair))
    return seeds


def genome_to_deck(g, by_name):
    """Expand a genome into a flat list of Card objects (what the engine wants)."""
    deck = []
    for name, k in g.items():
        deck.extend([by_name[name]] * k)
    return deck


def genome_to_text(g):
    return "\n".join(f"{k} {n}" for n, k in sorted(g.items(), key=lambda x: -x[1]))


# =====================================================================
# Fitness (parallel, paired seeds against the field)
# =====================================================================
_W = {}


def _init_fit(db_path, field_paths):
    """Worker setup. Deliberately does NOT capture the policy or iteration
    count: those travel with each task instead, so a single Pool can serve
    both the greedy GA phase and the MCTS verification phase. Re-creating a
    Pool per generation meant every worker re-parsed the ~500KB card DB
    (~95ms each) and paid process-spawn cost, per generation."""
    db = CardDB(db_path)
    _W["db"] = db
    _W["field"] = [parse_decklist(p, db)[0] for p in field_paths]


def _fit_task(args):
    """(gid, serialized_genome, opp_idx, seed, seat0, pol, iters)
    -> (gid, opp_idx, seat0, won). Seat 0 goes first, so seat0 = the genome
    was on the play."""
    gid, gser, opp_idx, seed, seat0, pol_name, iters = args
    db = _W["db"]
    by_name = db.cards
    deck = []
    for name, k in gser:
        deck.extend([by_name[name]] * k)
    deckO = _W["field"][opp_idx]
    polU = pilot.make_pilot(pol_name, iters, seed=seed * 2 + 1)   # the genome's seat
    polO = make_policy(pol_name, iters, seed=seed * 2 + 2)
    won = _play(deck, deckO, polU, polO, seed, seat0)
    return (gid, opp_idx, seat0, won)


# Each matchup plays its own block of seeds (as in tools/field_eval.py). A game
# seed fixes the deck's shuffle whatever the opponent, so with the same seeds in
# every matchup (until Dec 25) a deck scored on 2 games x 15 opponents had only
# 2 different draws, and its score was mostly the luck of those two.
SEED_STRIDE = 100003


def evaluate_population(genomes, db_path, field_paths, games, pol, iters,
                        workers, seed0, pool_obj=None, label=None, robust=None):
    """Play every genome against the field and return one dict per genome:
        score     what the search ranks by (see robust)
        win_rate  over all its games (0..1)
        on_play   win rate of the games it went first in
        on_draw   win rate of the games it went second in
    on_play / on_draw are None when there were no such games. Seats alternate
    game by game within a matchup, and the first game's seat alternates by
    opponent, so odd game counts balance out over the field.

    Every genome faces the SAME seeds, so comparisons between genomes are paired.

    robust=(T, L) with L > 0 scores a genome by
        mean - L * mean(max(0, T - wr_vs_each_opponent)),
    which pushes the search toward decks with no losing matchup rather than
    decks that farm the easy ones (formerly tools/deckbuild_plus.py). Otherwise
    the score is the plain win rate.

    If `label` is set, emit a throttled PROGRESS line as games complete (used by
    the verification phase to show games-done / total). Unlabeled calls (the GA
    generations) stay quiet here and keep their per-generation logging."""
    tasks = []
    for gid, g in enumerate(genomes):
        gser = tuple(sorted(g.items()))
        for opp_idx in range(len(field_paths)):
            for gi in range(games):
                tasks.append((gid, gser, opp_idx,
                              seed0 + opp_idx * SEED_STRIDE + gi,
                              (gi + opp_idx) % 2 == 0, pol, iters))

    wins = Counter()        # by (gid, opponent, on the play?)
    played = Counter()
    initargs = (db_path, field_paths)

    # Progress logging (only when labeled). Log ~1% increments, at least every
    # game if the batch is tiny, so a long verification phase shows a live count
    # and ETA without flooding the log.
    _pg_total = len(tasks)
    _pg_done = 0
    _pg_start = time.time()
    _pg_every = max(1, _pg_total // 100)

    def _record(result):
        nonlocal _pg_done
        gid, oi, seat0, won = result
        wins[(gid, oi, seat0)] += won
        played[(gid, oi, seat0)] += 1
        _pg_done += 1
        if label and (_pg_done % _pg_every == 0 or _pg_done == _pg_total):
            _el = time.time() - _pg_start
            _rate = _pg_done / _el if _el > 0 else 0.0
            _eta = (_pg_total - _pg_done) / _rate / 60 if _rate > 0 else 0.0
            _log("PROGRESS", event="games", phase=label,
                 done=_pg_done, of=_pg_total,
                 pct=f"{100*_pg_done/_pg_total:.1f}",
                 games_per_s=f"{_rate:.2f}", eta_min=f"{_eta:.0f}")

    # chunksize: the GA phase dispatches thousands of ~10ms greedy games, where
    # one-task-at-a-time IPC is a large fraction of the cost. MCTS verification
    # tasks run for seconds each, so those stay at chunksize=1 to avoid a
    # ragged tail (one worker grinding a batch while the others idle).
    _chunk = 1
    if pol == "greedy" and len(tasks) > workers * 4:
        _chunk = max(1, len(tasks) // (workers * 4))
    if workers == 1:
        if "db" not in _W:
            _init_fit(*initargs)
        for t in tasks:
            _record(_fit_task(t))
    elif pool_obj is not None:
        # Reuse the caller's long-lived Pool (see evolve()).
        for r in pool_obj.imap_unordered(_fit_task, tasks, chunksize=_chunk):
            _record(r)
    else:
        with Pool(workers, initializer=_init_fit, initargs=initargs) as pool_:
            for r in pool_.imap_unordered(_fit_task, tasks, chunksize=_chunk):
                _record(r)

    opps = range(len(field_paths))

    def _rate_of(gid, opponents, seats=(True, False)):
        n = sum(played[(gid, oi, st)] for oi in opponents for st in seats)
        w = sum(wins[(gid, oi, st)] for oi in opponents for st in seats)
        return w / n if n else None

    out = []
    for gid in range(len(genomes)):
        mean = _rate_of(gid, opps) or 0.0
        score = mean
        if robust is not None and robust[1] > 0:
            T, L = robust
            wr = [_rate_of(gid, [oi]) or 0.0 for oi in opps]
            mean = sum(wr) / len(wr)
            score = mean - L * sum(max(0.0, T - w) for w in wr) / len(wr)
        out.append({"score": score, "win_rate": mean,
                    "on_play": _rate_of(gid, opps, (True,)),
                    "on_draw": _rate_of(gid, opps, (False,))})
    return out


def _pct(x, digits=0):
    return "-" if x is None else f"{100 * x:.{digits}f}%"


def _mean_stat(stats, key):
    xs = [st[key] for st in stats if st[key] is not None]
    return sum(xs) / len(xs) if xs else None


# =====================================================================
# Genetic operators
# =====================================================================
def crossover(a, b, pool, rng, ink_pair=None):
    """Blend two decks: cards in both keep ~the average count (the shared core),
    cards in one are inherited with 50% probability. This recombines whole
    synergy blocks rather than shuffling individual slots."""
    child = {}
    # sorted, not the set's own order: one rng.random() per name, so the
    # iteration order must not depend on string hashing (see _cluster_genomes)
    for name in sorted(set(a) | set(b)):
        ka, kb = a.get(name, 0), b.get(name, 0)
        if ka and kb:
            child[name] = max(1, round((ka + kb) / 2))
        elif rng.random() < 0.5:
            child[name] = ka or kb
    return repair(child, pool, rng, ink_pair)


def mutate(g, pool, rng, rate, ink_pair=None):
    """Three mutation kinds: adjust a copy count, swap a card for a pool card,
    and introduce/remove a card entirely.

    Swaps are type-aware in ONE direction: a song leaving must be replaced by a
    song, but a non-song may be replaced by anything, songs included. The
    asymmetry is the point -- it lets the song count drift UP under selection
    while MIN_SONGS stops it drifting down. Without it, a song swapped out for
    an arbitrary card gets replaced by an arbitrary DIFFERENT song by the quota
    fill in repair(), so the song slots are re-randomized every generation and
    selection never accumulates pressure on which songs the deck actually wants."""
    g = dict(g)
    by_name = {c.name: c for c in pool}
    legal = [c.name for c in pool]
    songs = [c.name for c in pool if c.is_song]
    n_mut = max(1, int(len(g) * rate))
    for _ in range(n_mut):
        r = rng.random()
        if r < 0.45 and g:                        # tweak a count
            n = rng.choice(list(g))
            g[n] = max(0, min(MAX_COPIES, g[n] + rng.choice([-1, 1])))
            if g[n] == 0:
                del g[n]
        elif r < 0.85:                            # swap one card for another
            if g:
                out = rng.choice(list(g))
                k = g.pop(out)
                _c_out = by_name.get(out)
                src = songs if (_c_out is not None and _c_out.is_song) else legal
                cands = [n for n in src if n not in g]
                if cands:
                    g[rng.choice(cands)] = k
                else:
                    g[out] = k
        else:                                     # introduce a new card
            cands = [n for n in legal if n not in g]
            if cands:
                g[rng.choice(cands)] = rng.randint(1, MAX_COPIES)
    return repair(g, pool, rng, ink_pair)


def tournament_select(pop, fits, rng, k=3):
    idx = max(rng.sample(range(len(pop)), min(k, len(pop))), key=lambda i: fits[i])
    return pop[idx]


# =====================================================================
# Structured progress logging
# =====================================================================
def _log(prefix, **fields):
    """One structured, flushed log line: `PREFIX  t=...  k=v  k=v ...`.

    Timestamped, greppable, and flushed so it survives redirection to a file
    or `nohup` (unflushed stdout buffers into silent bursts). Reconstruct a
    run's trace with `grep '^PROGRESS' log`.
    """
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    body = "  ".join(f"{k}={v}" for k, v in fields.items())
    print(f"{prefix}  t={ts}  {body}", flush=True)


# =====================================================================
# The GA loop
# =====================================================================
def evolve(db_path, pool_path, field_paths, ink_pair,
           generations=15, pop_size=24, games=8, elite=4,
           mut_rate=0.25, pol="greedy", iters=1, workers=None,
           seed=0, checkpoint=None, verify_games=40, verify_iters=100,
           verify_top=3, out_path=None, force=None, min_songs=0,
           min_one_drops=0, seed_decks=(), robust_target=0.55,
           robust_lambda=0.0, max_uninkable=None):
    """Run the GA and the MCTS verification; returns (champion, verified
    fitness, report). force / min_songs / min_one_drops: deck constraints
    (see configure). seed_decks: decklist paths injected into generation 0.
    robust_target / robust_lambda: robust fitness when lambda > 0 (see
    evaluate_population); 0 scores by the plain mean over the field.
    verify_games=0 skips the verification: the champion is then the last
    population's best-scoring deck."""
    configure(force, min_songs, min_one_drops, max_uninkable)
    seeds = [(p, read_seed_deck(p)) for p in seed_decks]
    robust = (robust_target, robust_lambda) if robust_lambda > 0 else None
    rng = random.Random(seed)
    db = CardDB(db_path)
    pool = load_pool(pool_path, db, ink_pair)
    by_name = {c.name: c for c in pool}
#    workers = workers or os.cpu_count() or 1
    workers = workers or 6# or 1

    cap = pool_capacity(pool)
    print(f"Pool: {len(pool)} unique legal cards (capacity {cap} >= {DECK_SIZE} required)")
    if cap < DECK_SIZE:
        print("ERROR: pool cannot make a legal 60-card deck.")
        sys.exit(1)

    # Over-constraint guard. If the mandatory minimums exceed the deck size,
    # repair()'s trim loops run out of unprotected candidates and return an
    # ILLEGAL genome of >60 cards, silently. Fail loudly instead.
    # Conservative: FORCE and the quotas may overlap (a forced song counts
    # toward MIN_SONGS), so this can reject a configuration that would in fact
    # just barely fit. Loosen it only if you hit that case for real.
    _mandatory = sum(FORCE.values()) + MIN_SONGS + MIN_ONE_DROPS
    if _mandatory > DECK_SIZE:
        print(f"ERROR: mandatory minimums total {_mandatory} > {DECK_SIZE} "
              f"(FORCE={sum(FORCE.values())}, MIN_SONGS={MIN_SONGS}, "
              f"MIN_ONE_DROPS={MIN_ONE_DROPS}). Lower one of them.")
        sys.exit(1)

    # Report what the quotas can actually draw on, before burning hours on a
    # run whose floors can never be met.
    for _label, _members, _floor in _quota_specs(pool):
        print(f"Quota {_label}: floor {_floor}, pool has {len(_members)} "
              f"ink-legal name(s) = {len(_members) * MAX_COPIES} copies available")

    _log("CONFIG",
         pool_cards=len(pool),
         field_decks=len(field_paths),
         field=";".join(os.path.basename(p) for p in field_paths),
         inks=",".join(ink_pair) if ink_pair else "auto",
         pop=pop_size, generations=generations, elite=elite,
         games=games, policy=pol, fit_iters=iters,
         verify_top=verify_top, verify_games=verify_games,
         verify_iters=verify_iters, workers=workers, seed=seed,
         min_songs=MIN_SONGS, min_one_drops=MIN_ONE_DROPS,
         max_uninkable=MAX_UNINKABLE if MAX_UNINKABLE is not None else "none",
         forced=";".join(f"{k}:{v}" for k, v in sorted(FORCE.items())) or "none",
         games_per_gen=pop_size * len(field_paths) * games,
         **({"robust": f"target={robust_target};lambda={robust_lambda}"}
            if robust else {}),
         **({"pilot": pilot.describe()} if pilot.active() else {}),
         **({"seed_decks": ";".join(os.path.basename(p) for p, _ in seeds)}
            if seeds else {}))
    _run_start = time.time()

    # --- resume? ---
    start_gen = 0
    pop = None
    cached_final = None   # {"sig":..., "fits":[...], "stats":[...],
                          #  "best_g":{...}, "best_f":float, "best_stats":{...}}
    # Signature of the settings that determine the final-scoring result. A cached
    # final block is only reused when this matches, so changing the field, games,
    # policy or fit-iters correctly forces a recompute (mirrors gauntlet's guard).
    # The deck CONSTRAINTS are part of this too: a cached score computed for
    # unconstrained decks says nothing about a run that now floors songs and
    # 1-drops, and reusing it would hand back a champion scored under the old
    # rules without a word of warning.
    final_sig = "|".join(str(x) for x in (
        os.path.abspath(pool_path),
        ";".join(os.path.abspath(p) for p in field_paths),
        games, pol, iters, seed,
        MIN_SONGS, MIN_ONE_DROPS,
        ";".join(f"{k}:{v}" for k, v in sorted(FORCE.items())))
        # robust scoring changes every score; plain-mean runs keep the
        # signature they always had, so their checkpoints still match
        + ((f"robust:{robust_target}:{robust_lambda}",) if robust else ())
        # likewise the uninkable cap: only runs that set one sign it
        + ((f"max_uninkable:{MAX_UNINKABLE}",) if MAX_UNINKABLE is not None else ())
        # scores from before each matchup had its own seeds don't compare
        + (f"seed_stride:{SEED_STRIDE}",)
        # a weaker pilot for the studied deck changes every score
        + ((pilot.describe(),) if pilot.active() else ()))
    if checkpoint and os.path.exists(checkpoint):
        try:
            with open(checkpoint) as f:
                st = json.load(f)
            if st.get("pool_path") == os.path.abspath(pool_path):
                # Re-repair on load. Elites are carried forward each generation
                # as dict(pop[i]) WITHOUT a repair call, so a genome checkpointed
                # before these constraints existed would otherwise survive every
                # generation untouched while only its offspring obeyed the floors.
                pop = [repair(dict(g), pool, rng, ink_pair)
                       for g in st["population"]]
                start_gen = st["generation"]
                print(f"Resuming deckbuild from generation {start_gen} "
                      f"(population re-repaired against current constraints)")
                # Reuse a previously-computed final-scoring pass only when it was
                # produced for THIS population and THESE settings.
                fin = st.get("final")
                if (fin and fin.get("sig") == final_sig
                        and len(fin.get("fits", [])) == len(pop)):
                    cached_final = fin
                    print("  (found matching cached final scores; the "
                          "final-scoring pass will be skipped)")
        except Exception:
            pop = None
            cached_final = None

    if pop is None:
        pop = seeded_genomes(pool, rng, pop_size // 2, ink_pair, seed_decks=seeds)
        pop += [random_genome(pool, rng, ink_pair) for _ in range(pop_size - len(pop))]

    # One Pool for the entire run: the GA generations, the final scoring pass
    # and the MCTS verification all share it. Workers load the card DB once
    # instead of once per generation.
    _pool = None
    if workers > 1:
        _pool = Pool(workers, initializer=_init_fit,
                     initargs=(db_path, field_paths))
    try:
        best_g, best_f, best_stats = None, -1.0, None
        for gen in range(start_gen, generations):
            _gen_start = time.time()
            _games_this_gen = len(pop) * len(field_paths) * games
            _log("PROGRESS", event="gen_start", gen=gen, of=generations,
                 pop=len(pop), games_this_gen=_games_this_gen)

            stats = evaluate_population(pop, db_path, field_paths, games, pol, iters,
                                        workers, seed0=seed + gen * 1000,
                                        pool_obj=_pool, robust=robust)
            fits = [st["score"] for st in stats]
            _elapsed = time.time() - _gen_start

            order = sorted(range(len(pop)), key=lambda i: -fits[i])
            if fits[order[0]] > best_f:
                best_f, best_g = fits[order[0]], dict(pop[order[0]])
                best_stats = stats[order[0]]
            mean_f = sum(fits) / len(fits)

            top = stats[order[0]]

            # convergence signals
            _spread = statistics.pstdev(fits) if len(fits) > 1 else 0.0
            _distinct_genomes = len({tuple(sorted(g.items())) for g in pop})
            _distinct_cards = len({n for g in pop for n in g})
            # self-correcting ETA from this generation's real duration
            _gens_left = generations - gen - 1
            _eta_min = (_gens_left * _elapsed) / 60.0
            _gps = _games_this_gen / _elapsed if _elapsed > 0 else 0.0

            _log("PROGRESS", event="gen_end", gen=gen, of=generations,
                 elapsed_s=f"{_elapsed:.0f}", games_per_s=f"{_gps:.2f}",
                 best=f"{100*fits[order[0]]:.1f}", mean=f"{100*mean_f:.1f}",
                 best_so_far=f"{100*best_f:.1f}", spread=f"{100*_spread:.1f}",
                 best_win_rate=_pct(top["win_rate"], 1),
                 best_on_play=_pct(top["on_play"], 1),
                 best_on_draw=_pct(top["on_draw"], 1),
                 mean_win_rate=_pct(_mean_stat(stats, "win_rate"), 1),
                 mean_on_play=_pct(_mean_stat(stats, "on_play"), 1),
                 mean_on_draw=_pct(_mean_stat(stats, "on_draw"), 1),
                 distinct_genomes=_distinct_genomes, distinct_cards=_distinct_cards,
                 eta_min=f"{_eta_min:.0f}")

            print(f"  gen {gen:2d}/{generations}  "
                  + (f"best score {100*fits[order[0]]:.0f}, wins "
                     if robust else "best wins ")
                  + f"{_pct(top['win_rate'])} (play {_pct(top['on_play'])}, "
                    f"draw {_pct(top['on_draw'])})  |  "
                  + (f"average score {100*mean_f:.0f}, wins "
                     if robust else "average wins ")
                  + f"{_pct(_mean_stat(stats, 'win_rate'))}  "
                    f"(pop {len(pop)}, {games} games/matchup)",
                  flush=True)

            # next generation: elites + offspring
            nxt = [dict(pop[i]) for i in order[:elite]]
            while len(nxt) < pop_size:
                pa = tournament_select(pop, fits, rng)
                pb = tournament_select(pop, fits, rng)
                child = crossover(pa, pb, pool, rng, ink_pair)
                child = mutate(child, pool, rng, mut_rate, ink_pair)
                nxt.append(child)
            pop = nxt

            if checkpoint:
                tmp = checkpoint + ".tmp"
                with open(tmp, "w") as f:
                    json.dump({"pool_path": os.path.abspath(pool_path),
                               "generation": gen + 1,
                               "population": pop}, f)
                os.replace(tmp, checkpoint)
                _log("PROGRESS", event="checkpoint", gen_saved=gen + 1,
                     path=checkpoint)

        # --- final scoring of the last population, then MCTS verification ---
        # On a verify-only resume (no generations ran this invocation) with a
        # matching cached block, skip the ~1-generation final-scoring pass and
        # reuse the stored scores. Any evolution this run makes the cache invalid.
        reuse_final = (cached_final is not None and start_gen >= generations)
        if reuse_final:
            fits = list(cached_final["fits"])
            stats = list(cached_final["stats"])
            if cached_final.get("best_g") is not None:
                best_g = cached_final["best_g"]
                best_f = cached_final.get("best_f", best_f)
                best_stats = cached_final.get("best_stats")
            _log("PROGRESS", event="final_scoring", status="skipped_cached")
            print("Skipping final-scoring pass; using cached scores from checkpoint.")
        else:
            stats = evaluate_population(pop, db_path, field_paths, games, pol, iters,
                                        workers, seed0=seed + 999999, pool_obj=_pool,
                                        robust=robust)
            fits = [st["score"] for st in stats]
            # Persist the final-scoring result so a later verify-only resume can
            # skip this pass. Best-effort: a write failure never fails the run.
            if checkpoint and os.path.exists(checkpoint):
                try:
                    with open(checkpoint) as f:
                        _st = json.load(f)
                    _st["final"] = {"sig": final_sig, "fits": fits,
                                    "stats": stats, "best_g": best_g,
                                    "best_f": best_f, "best_stats": best_stats}
                    tmp = checkpoint + ".tmp"
                    with open(tmp, "w") as f:
                        json.dump(_st, f)
                    os.replace(tmp, checkpoint)
                    _log("PROGRESS", event="final_scoring", status="computed_cached")
                except Exception:
                    pass
        order = sorted(range(len(pop)), key=lambda i: -fits[i])
        finalists = [pop[i] for i in order[:max(1, verify_top)]]
        if verify_games > 0:
            if best_g is not None and not any(g == best_g for g in finalists):
                finalists.append(best_g)

            print(f"\nVerifying {len(finalists)} finalist(s) with MCTS "
                  f"({verify_games} games/opponent, {verify_iters} iters)... this is the slow part.")
            _verify_start = time.time()
            _log("VERIFY", event="start", finalists=len(finalists),
                 games_per_opp=verify_games, iters=verify_iters,
                 total_games=len(finalists) * len(field_paths) * verify_games)
            vstats = evaluate_population(finalists, db_path, field_paths, verify_games,
                                         "mcts", verify_iters, workers, seed0=seed + 7,
                                         pool_obj=_pool, label="verify", robust=robust)
            _log("VERIFY", event="done",
                 elapsed_min=f"{(time.time() - _verify_start) / 60:.1f}",
                 run_total_min=f"{(time.time() - _run_start) / 60:.1f}")
        else:
            # no verification: the last population's own scores stand
            vstats = [stats[i] for i in order[:len(finalists)]]
    finally:
        if _pool is not None:
            _pool.close()
            _pool.join()
    vorder = sorted(range(len(finalists)), key=lambda i: -vstats[i]["score"])
    champion = finalists[vorder[0]]

    report = _format_report(finalists, vstats, vorder, by_name, field_paths,
                            pol, games, verify_games, verify_iters, robust)
    print(report)
    if out_path:
        with open(out_path, "w") as f:
            f.write(genome_to_text(champion) + "\n")
        print(f"\nChampion decklist written to {out_path}")
    return champion, vstats[vorder[0]]["score"], report


def _format_report(finalists, vstats, vorder, by_name, field_paths,
                   pol, games, vgames, viters, robust=None):
    L = []
    L.append("\n" + "=" * 74)
    L.append("DECKBUILD RESULT " + ("(MCTS-verified)" if vgames > 0
                                    else "(not verified)"))
    L.append("=" * 74)
    L.append(f"\nSearch fitness: {pol} @ {games} games/opponent")
    L.append(f"Verification:   mcts @ {vgames} games/opponent, {viters} iters"
             if vgames > 0 else
             "Verification:   none. The numbers below are from the search's own games, "
             "so the top\n                decks look better than they are.")
    L.append(f"Field:          {', '.join(os.path.basename(p) for p in field_paths)}")
    n_games = len(field_paths) * (vgames if vgames > 0 else games)
    L.append(f"\nFinalists vs. the field ({n_games} games each):")
    L.append("      " + ("score  " if robust else "")
             + "win rate  on the play  on the draw")
    for rank, i in enumerate(vorder, 1):
        st = vstats[i]
        L.append(f"  {rank}. " + (f"{100*st['score']:6.1f}  " if robust else " ")
                 + f"{_pct(st['win_rate'], 1):>8s}  {_pct(st['on_play'], 1):>11s}  "
                   f"{_pct(st['on_draw'], 1):>11s}   "
                   f"({len(finalists[i])} unique cards)")
    if robust:
        L.append(f"  score = win rate minus {robust[1]:g} x the average shortfall below "
                 f"{robust[0]:.0%} per matchup.")
        L.append("  The search ranks decks by it. It is not a win rate.")
    champ = finalists[vorder[0]]
    L.append("\nCHAMPION DECKLIST (60 cards):")
    for name, k in sorted(champ.items(), key=lambda x: (-x[1], x[0])):
        c = by_name[name]
        L.append(f"  {k} {name}  [{c.ink_type} {c.cost}]")
    L.append(f"\n  total: {sum(champ.values())} cards, "
             f"inks: {sorted(set().union(*(by_name[n].ink_types for n in champ)) if champ else set())}")
    # Composition vs. the configured floors: a quota that ended up SHORT means
    # the pool could not supply it (repair() warns once); a quota sitting exactly
    # at its floor means fitness is pushing against the constraint.
    _songs = sum(k for n, k in champ.items() if by_name[n].is_song)
    _ones = sum(k for n, k in champ.items()
                if by_name[n].cost == 1
                and by_name[n].card_type in ("Character", "Location", "Item"))
    L.append(f"  songs: {_songs} (floor {MIN_SONGS})"
             f"{'  << SHORT' if _songs < MIN_SONGS else ''}")
    L.append(f"  1-cost permanents: {_ones} (floor {MIN_ONE_DROPS})"
             f"{'  << SHORT' if _ones < MIN_ONE_DROPS else ''}")
    _unink = sum(k for n, k in champ.items() if not by_name[n].inkable)
    L.append(f"  uninkable: {_unink}"
             + (f" (max {MAX_UNINKABLE})"
                f"{'  << OVER' if _unink > MAX_UNINKABLE else ''}"
                if MAX_UNINKABLE is not None else ""))
    _curve = Counter(by_name[n].cost for n, k in champ.items() for _ in range(k))
    L.append("  curve: " + "  ".join(f"{c}:{_curve[c]}"
                                     for c in sorted(_curve)))
    L.append("\nCAVEATS")
    if pol == "greedy":
        L.append("  * The GA searched with a WEAK policy; greedy undervalues decks that")
        L.append("    need clever sequencing. The MCTS pass re-ranks finalists but cannot")
        L.append("    recover a strong deck the search never explored.")
    L.append("  * This is a local optimum tuned to THIS field. A deck that beats these")
    L.append("    opponents may fold to a different one. Re-run with a wider field.")
    L.append("  * Confirm the champion with `gauntlet` before trusting it, and use")
    L.append("    `analyze` to check its curve and loss patterns.")
    return "\n".join(L)
