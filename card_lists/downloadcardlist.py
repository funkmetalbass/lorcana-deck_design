#!/usr/bin/env python3
"""Build the engine's master card lists from the Lorcast API.

Pipeline
  1. DOWNLOAD  raw set lists      https://api.lorcast.com/v0/sets/<code>/cards
                                  -> raw/lorcast_setNN.json
  2. FIX       filter / editor    card_fixes.py + card_corrections.json
                                  -> fixed/lorcast_setNN.json, fix_log.txt
  3. COMBINE   engine format      -> master_list-infinity.json  (every set)
                                  -> master_list-core.json      (Core sets)

Usage (from anywhere):
  python3 card_lists/downloadcardlist.py              # download + build
  python3 card_lists/downloadcardlist.py --offline    # rebuild from raw/ cache
  python3 card_lists/downloadcardlist.py --core-sets 9-14 --sets 1-14

Output format matches what lorcana/cards.py::CardDB reads (same as the old
reformatter.py output), so either master list can be passed as --db.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

import card_fixes

HERE = os.path.dirname(os.path.abspath(__file__))
API = "https://api.lorcast.com/v0"
REQUEST_DELAY = 0.1          # Lorcast asks for 50-100 ms between requests
DEFAULT_CORE_SETS = "9-14"   # Constructed Core Standard rotation


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def parse_range(spec):
    """'9-14' or '1,2,5-7' -> [9, 10, ...]"""
    out = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return sorted(set(out))


def raw_path(raw_dir, n):
    return os.path.join(raw_dir, f"lorcast_set{n:02}.json")


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)   # never leave a half-written file behind


def http_json(url, retries=3):
    req = urllib.request.Request(url, headers={
        "User-Agent": "lorcana-deck_design/downloadcardlist",
        "Accept": "application/json",
    })
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if attempt == retries:
                raise
            print(f"   retry {attempt} for {url}: {e}")
            time.sleep(2 * attempt)


# --------------------------------------------------------------------------
# 1. download
# --------------------------------------------------------------------------
def available_sets():
    """Main-set numbers Lorcast knows about (promo sets like 'P1' skipped)."""
    data = http_json(f"{API}/sets")
    sets = data.get("results", data) if isinstance(data, dict) else data
    return sorted(int(s["code"]) for s in sets if str(s.get("code", "")).isdigit())


def download(set_numbers, raw_dir):
    os.makedirs(raw_dir, exist_ok=True)
    try:
        known = set(available_sets())
        time.sleep(REQUEST_DELAY)
    except Exception as e:
        print(f"!! could not list sets ({e}); trying requested sets anyway")
        known = set(set_numbers)
    if set_numbers is None:
        set_numbers = sorted(known)
    for n in set_numbers:
        if n not in known:
            print(f"   set {n:02}: not on Lorcast yet, skipped")
            continue
        try:
            cards = http_json(f"{API}/sets/{n}/cards")
        except Exception as e:
            print(f"!! set {n:02}: download failed ({e}); keeping cached copy if any")
            continue
        # Guard against error bodies / empty lists overwriting a good cache
        if not isinstance(cards, list) or not cards or "name" not in cards[0]:
            print(f"!! set {n:02}: unexpected response, cache not overwritten")
            continue
        write_json(raw_path(raw_dir, n), cards)
        print(f"   set {n:02}: {len(cards)} printings downloaded")
        time.sleep(REQUEST_DELAY)
    return set_numbers


def cached_sets(raw_dir):
    nums = []
    for fn in os.listdir(raw_dir) if os.path.isdir(raw_dir) else []:
        m = re.fullmatch(r"lorcast_set(\d+)\.json", fn)
        if m:
            nums.append(int(m.group(1)))
    return sorted(nums)


def load_raw(raw_dir, n):
    path = raw_path(raw_dir, n)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"!! set {n:02}: no usable raw file ({e.__class__.__name__}), skipped")
        return None
    if not isinstance(data, list) or not data:
        print(f"!! set {n:02}: raw file is not a card list, skipped")
        return None
    return data


# --------------------------------------------------------------------------
# 3. transform to engine format (successor of reformatter.py)
# --------------------------------------------------------------------------
SYMBOLS = {"{IW}": "Inkwell", "{I}": "Ink", "{S}": "Strength", "{L}": "Lore",
           "{W}": "Willpower", "{E}": "[Exert]"}
KEYWORDS = ["Alert", "Adventurous", "Bodyguard", "Boost", "Challenger",
            "Combo Shift", "Duo Shift", "Floodborn Shift", "Evasive",
            "Madrigal Shift", "Potato Shift", "Reckless", "Resist", "Rush",
            "Singer", "Support", "Sing Together", "Shift",
            "Temporary Red Panda Shift", "Temporary Shift", "Vanish", "Ward"]
_KW_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, KEYWORDS), key=len, reverse=True)) + r")\b")


def format_description(text):
    if not text:
        return None
    for sym, word in SYMBOLS.items():           # {IW} before {I}
        text = text.replace(sym, word)
    text = text.replace("\n", "<br>\n")
    # ABILITY NAME in caps at the start of a line -> bold tag
    text = re.sub(r"(?:^|(?<=<br>\n))([A-Z][A-Z0-9\s'!?,.&\-]*[A-Z0-9!?])\s+(?=[A-Z][a-z]|\[)",
                  lambda m: f"<strong>[{m.group(1).upper()}]</strong> ", text)
    text = re.sub(r"(\(.*?\))", r"<em>\1</em>", text)       # reminder text
    text = _KW_RE.sub(r"<strong>\1</strong>", text)          # one pass: no nested tags
    return text


def to_engine(card):
    out = {}
    rarity = card.get("rarity")
    if rarity:
        out["Rarity"] = rarity.replace("_", " ").title()
    desc = format_description(card.get("text"))
    if desc:
        out["Description"] = desc
    if card.get("cost") is not None:
        out["Cost Ink"] = str(card["cost"])
    if card.get("version"):
        out["Character Version"] = card["version"]
    out["InkwellIcononCard"] = "Yes" if card.get("inkwell") else "No"
    inks = card.get("inks") or ([card["ink"]] if card.get("ink") else [])
    if inks:
        out["InkType"] = ";".join(inks)
    types = card.get("type") or []
    if types:
        out["CardType"] = types[0]
    classes = [c for c in (card.get("classifications") or []) + types[1:] if c]
    if classes:
        out["Classification"] = ";".join(classes)
    for src, dst in (("strength", "Strength"), ("willpower", "Willpower"),
                     ("lore", "Lore Value"), ("move_cost", "Move Cost")):
        if card.get(src) is not None:
            out[dst] = str(card[src])
    out["Set"] = str(card.get("set", {}).get("code", ""))
    out["Collector Number"] = str(card.get("collector_number", ""))
    return out


def combine(fixed_by_set, set_numbers, fmt):
    """Merge sets oldest -> newest; a reprint takes the newest printing."""
    master, reprints, banned = {}, 0, []
    for n in set_numbers:
        for card in fixed_by_set.get(n, []):
            key = card_fixes.card_key(card)
            if (card.get("legalities") or {}).get(fmt) == "banned":
                banned.append(key)
                master.pop(key, None)
                continue
            if key in master:
                reprints += 1
                del master[key]          # re-insert so order follows newest set
            master[key] = to_engine(card)
    # Same card, different capitalization across sets -> keep newest spelling
    seen, collisions = {}, []
    for key in list(master):
        low = key.lower()
        if low in seen:
            collisions.append((seen[low], key))
            del master[seen[low]]
        seen[low] = key
    return master, reprints, sorted(set(banned)), collisions


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="skip download; use cached raw/ files")
    ap.add_argument("--sets", help="set numbers to include, e.g. 1-14 (default: every main set)")
    ap.add_argument("--core-sets", default=DEFAULT_CORE_SETS, help=f"Core-legal sets (default {DEFAULT_CORE_SETS})")
    ap.add_argument("--raw-dir", default=os.path.join(HERE, "raw"))
    ap.add_argument("--fixed-dir", default=os.path.join(HERE, "fixed"))
    ap.add_argument("--out-dir", default=HERE)
    ap.add_argument("--corrections", default=os.path.join(HERE, "card_corrections.json"))
    ap.add_argument("-v", "--verbose", action="store_true", help="print every fix, not just warnings")
    args = ap.parse_args(argv)

    wanted = parse_range(args.sets) if args.sets else None
    core_sets = parse_range(args.core_sets)

    # 1. download ---------------------------------------------------------
    if args.offline:
        print("1. DOWNLOAD skipped (--offline)")
    else:
        print("1. DOWNLOAD from Lorcast")
        download(wanted, args.raw_dir)
    set_numbers = [n for n in (wanted or cached_sets(args.raw_dir)) if n >= 1]
    if not set_numbers:
        sys.exit(f"No raw set files in {args.raw_dir}")

    # 2. fix --------------------------------------------------------------
    print(f"2. FIX with {os.path.relpath(args.corrections)}")
    corrections = card_fixes.load_corrections(args.corrections)
    used, full_log, fixed_by_set = set(), [], {}
    os.makedirs(args.fixed_dir, exist_ok=True)
    for n in set_numbers:
        raw = load_raw(args.raw_dir, n)
        if raw is None:
            continue
        cards, log = card_fixes.fix_set(raw, corrections, used)
        fixed_by_set[n] = cards
        write_json(os.path.join(args.fixed_dir, f"lorcast_set{n:02}.json"), cards)
        warns = [l for l in log if l.startswith("WARNING")]
        print(f"   set {n:02}: {len(raw)} printings -> {len(cards)} cards, "
              f"{len(log) - len(warns)} fixes, {len(warns)} warnings")
        for line in (log if args.verbose else warns):
            print("      " + line)
        full_log += [f"## set {n:02}"] + log
    stale = card_fixes.unused_corrections(corrections, used)
    for c in stale:
        msg = f"STALE correction #{c['_id']} matched nothing: {json.dumps(c['match'])}"
        print("   " + msg)
        full_log.append(msg)

    # 3. combine ----------------------------------------------------------
    print("3. COMBINE")
    outputs = [("infinity", set_numbers), ("core", [n for n in set_numbers if n in core_sets])]
    missing_core = sorted(set(core_sets) - set(fixed_by_set))
    if missing_core:
        print(f"!! Core sets missing from data: {missing_core}")
    for fmt, sets in outputs:
        master, reprints, banned, collisions = combine(fixed_by_set, sets, fmt)
        path = os.path.join(args.out_dir, f"master_list-{fmt}.json")
        write_json(path, master)
        print(f"   {os.path.relpath(path)}: {len(master)} cards from sets "
              f"{sets[0]:02}-{sets[-1]:02} ({reprints} reprints merged)")
        if banned:
            print(f"      banned in {fmt}, excluded: {', '.join(banned)}")
        for old, new in collisions:
            msg = f"WARNING {fmt}: '{old}' vs '{new}' differ only in case; kept '{new}'. Add a correction."
            print("      " + msg)
            full_log.append(msg)

    log_path = os.path.join(args.out_dir, "fix_log.txt")
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("\n".join(full_log) + "\n")
    print(f"Done. Full change log: {os.path.relpath(log_path)}")


if __name__ == "__main__":
    main()
