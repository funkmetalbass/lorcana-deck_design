#!/usr/bin/env python3
"""Registry snapshot: what implements what, so code moves can't silently
change it.

Records, in test/registry_snapshot.json:
  effects     every schema effect type   -> the function that runs it
  conditions  every schema condition type -> the function that checks it
  functions   every module-level function and class method in the lorcana
              package -> hash of its source (decorators excluded)
  cards       every card in the master list -> how it is implemented
              (python / manual / auto / keywords / vanilla), a hash of its
              merged ability entries, which of its triggers schema actually
              runs (Python cards suppress auto entries), and its Sets 1-8 gate
              keys

Functions are identified by name and source hash, not by module, so moving a
function to another module is not a change; editing it, renaming it, or
pointing an effect type at a different function is.

It also fails if any lorcana module defines the same top-level function twice
(the later one silently wins; that is how Tod - Clever Fox drew 1 card
instead of 2).

    python3 tools/registry_snapshot.py          # check (exit 1 on a change)
    python3 tools/registry_snapshot.py record   # re-record after an intended change
    python3 tools/registry_snapshot.py check --all   # list every change, not just 40
"""
import ast
import collections
import hashlib
import inspect
import json
import os
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT_PATH = os.path.join(ROOT, "test", "registry_snapshot.json")
DB_PATH = os.path.join(ROOT, "card_lists", "master_list-infinity.json")
FORMAT_VERSION = 1



def engine_modules():
    """Every module in the lorcana package, subpackages included, so a
    function moved into a new module is still found."""
    import pkgutil
    import lorcana
    return sorted(m.name for m in pkgutil.walk_packages(lorcana.__path__, "lorcana.")
                  if not m.ispkg) + sorted(
        m.name for m in pkgutil.walk_packages(lorcana.__path__, "lorcana.")
        if m.ispkg)


def _h(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def src_hash(fn):
    """Hash of a function's source, dedented, without decorator lines or
    trailing whitespace. Same on every Python version."""
    fn = inspect.unwrap(fn)
    try:
        src = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError):
        return "?"
    lines = src.splitlines()
    while lines and not lines[0].lstrip().startswith(("def ", "async def ")):
        lines.pop(0)               # decorators (possibly multi-line)
    return _h("\n".join(ln.rstrip() for ln in lines))


def fn_id(fn):
    fn = inspect.unwrap(fn)
    return f"{getattr(fn, '__qualname__', repr(fn))} {src_hash(fn)}"


def duplicate_defs():
    """Top-level functions (and class methods) defined twice in one module."""
    out = []
    import importlib.util
    for mod in engine_modules():
        path = importlib.util.find_spec(mod).origin
        tree = ast.parse(open(path, encoding="utf-8").read())
        scopes = [("", tree.body)] + [(n.name + ".", n.body) for n in tree.body
                                      if isinstance(n, ast.ClassDef)]
        def accessor(n):           # @x.setter / @x.deleter reuse the name
            return any(isinstance(d, ast.Attribute)
                       and d.attr in ("setter", "getter", "deleter")
                       for d in n.decorator_list)
        for prefix, body in scopes:
            names = collections.Counter(
                n.name for n in body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and not accessor(n))
            out += [f"{mod}: {prefix}{n} defined {c} times"
                    for n, c in names.items() if c > 1]
    return out


def functions():
    """name -> sorted list of source hashes (a name can exist in several
    modules, e.g. small private helpers)."""
    import importlib
    seen = collections.defaultdict(set)
    for modname in engine_modules():
        mod = importlib.import_module(modname)
        for name, obj in vars(mod).items():
            if getattr(obj, "__module__", None) != modname:
                continue
            if inspect.isfunction(obj):
                seen[name].add(src_hash(obj))
            elif inspect.isclass(obj):
                for mname, m in vars(obj).items():
                    if isinstance(m, property):
                        for part, f in (("get", m.fget), ("set", m.fset),
                                        ("del", m.fdel)):
                            if f is not None:
                                seen[f"{name}.{mname}.{part}"].add(src_hash(f))
                    elif inspect.isfunction(m):
                        seen[f"{name}.{mname}"].add(src_hash(m))
    return {k: sorted(v) for k, v in sorted(seen.items())}


def cards():
    from lorcana.cards import CardDB
    from lorcana import abilities, schema
    db = CardDB(DB_PATH)
    raw = json.load(open(DB_PATH, encoding="utf-8"))
    reg = schema.registry()
    manual = schema.registry_manual_names()
    auto_path = schema.AUTO_PATH
    auto = json.load(open(auto_path)) if os.path.exists(auto_path) else {}
    out = {}
    for name in sorted(raw):
        c = db.get(name)
        if c is None:
            continue
        layers = []
        if name in abilities.HAND_IMPLEMENTED:
            layers.append("python")
        if name in manual:
            layers.append("manual")
        if any(isinstance(e, dict) and e.get("trigger") for e in auto.get(name, [])):
            layers.append("auto")
        if c.keywords:
            layers.append("keywords")
        if not c.residual:
            layers.append("vanilla")
        ents = reg.get(name) or []
        trig = sorted({e["trigger"] for e in ents
                       if isinstance(e, dict) and e.get("trigger")})
        runs = [f"{t}:{len(schema.entries_for(name, t))}" for t in trig]
        gate = sorted(schema.active_keys({name}))
        out[name] = " | ".join([
            ",".join(layers) or "-",
            _h(json.dumps(ents, sort_keys=True)),
            " ".join(runs) or "-",
            _h(" ".join(gate)),
        ])
    return out


def snapshot():
    from lorcana import schema
    return {
        "format": FORMAT_VERSION,
        "effects": {k: fn_id(f) for k, f in sorted(schema._EFFECTS.items())},
        "conditions": {k: fn_id(f) for k, f in sorted(schema._CONDITIONS.items())},
        "functions": functions(),
        "cards": cards(),
    }


def diff(old, new):
    lines = []
    for section in ("effects", "conditions", "functions", "cards"):
        a, b = old.get(section, {}), new.get(section, {})
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                lines.append(f"  {section}[{k!r}]\n      was: {a.get(k, '(absent)')}"
                             f"\n      now: {b.get(k, '(absent)')}")
    return lines


def main():
    args = [a for a in sys.argv[1:] if a != "--all"]
    show_all = "--all" in sys.argv[1:]      # list every change, not just 40
    mode = args[0] if args else "check"
    path = args[1] if len(args) > 1 else OUT_PATH
    os.chdir(ROOT)
    dups = duplicate_defs()
    for d in dups:
        print(f"DUPLICATE DEFINITION {d}")
    snap = snapshot()
    if mode == "record":
        with open(path, "w", encoding="utf-8") as f:
            json.dump(snap, f, indent=1, sort_keys=True)
            f.write("\n")
        print(f"recorded {len(snap['effects'])} effects, {len(snap['conditions'])}"
              f" conditions, {len(snap['functions'])} functions,"
              f" {len(snap['cards'])} cards")
        sys.exit(1 if dups else 0)
    with open(path, encoding="utf-8") as f:
        ref = json.load(f)
    changes = diff(ref, snap)
    n = sum(len(snap[s]) for s in ("effects", "conditions", "functions", "cards"))
    print(f"registry snapshot: {n - len(changes)}/{n} unchanged"
          + (f", {len(dups)} duplicate definition(s)" if dups else ""))
    for ln in (changes if show_all else changes[:40]):
        print(ln)
    if len(changes) > 40 and not show_all:
        print(f"  ... and {len(changes) - 40} more")
    sys.exit(1 if (changes or dups) else 0)


if __name__ == "__main__":
    main()
