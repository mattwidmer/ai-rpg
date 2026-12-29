#!/usr/bin/env python3
"""Prune near-duplicate first_names, keeping the earliest form of each family.

Two names are similar only if the shorter is a prefix of the longer
(single-linkage clustering, so a chain of suffix variants lands in one
family). The shortest name in a family is kept (the base form, not a
suffixed derivative); ties go to the first generated. This removes the degeneration seen in later batches
(Falcon -> Falconry -> Falconrynn) while keeping the original, and
does not merge distinct names that merely share a first syllable.

Usage:  python3 database/generation/compendium/prune_similar.py [--apply]
Dry-run by default; --apply rewrites names.json and sorted.json and writes
pruned.json with the dropped clusters.
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).parent
BIN = HERE / "bins" / "first_names"

def lev(a, b):
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1]

def main():
    data = json.loads((BIN / "names.json").read_text())
    entries = data["names"]
    parent = list(range(len(entries)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(a, b):
        parent[find(a)] = find(b)
    def similar(a, b):
        a, b = a.lower(), b.lower()
        short, long_ = (a, b) if len(a) <= len(b) else (b, a)
        return len(short) >= 3 and long_.startswith(short)
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            if similar(entries[i]["name"], entries[j]["name"]):
                union(i, j)
    families = {}
    for i, e in enumerate(entries):
        families.setdefault(find(i), []).append(e)
    kept, dropped = [], []
    for fam in families.values():
        best = min(fam, key=lambda e: (len(e["name"]), entries.index(e)))
        kept.append(best)
        dropped.extend(e for e in fam if e is not best)
    print(f"{len(entries)} names -> {len(kept)} kept, {len(dropped)} pruned, "
          f"{len([f for f in families.values() if len(f) > 1])} families")
    for fam in sorted([f for f in families.values() if len(f) > 1],
                      key=lambda f: -len(f)):
        best = min(fam, key=lambda e: (len(e["name"]), entries.index(e)))
        print(f"  keep {best['name']} ({best['group']}/{best['sex']}) "
              f"drop {[e['name'] for e in fam if e is not best]}")
    if "--apply" in sys.argv:
        data["names"] = kept
        (BIN / "names.json").write_text(json.dumps(data, indent=1) + "\n")
        grouped = {}
        for e in kept:
            grouped.setdefault(e["group"], {}).setdefault(e["sex"], []).append(e["name"])
        for sexes in grouped.values():
            for names in sexes.values():
                names.sort()
        (BIN / "sorted.json").write_text(json.dumps(grouped, indent=1) + "\n")
        (BIN / "pruned.json").write_text(json.dumps(
            {"kept": [e["name"] for e in kept],
             "dropped": [{"name": e["name"], "group": e["group"], "sex": e["sex"]}
                         for e in dropped]}, indent=1) + "\n")
        print("applied: names.json, sorted.json, pruned.json rewritten")

if __name__ == "__main__":
    main()
