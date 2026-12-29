#!/usr/bin/env python3
"""Generate compendium names in batches, dropping duplicates.

Usage:  python3 database/generation/compendium/generate.py <bin> [--count N] [--target N]

Reuses the shared llm.py client (Radiance-Omni, http://127.0.0.1:8000).
Only bins whose rules have been confirmed are defined below; other bins
refuse to run. Phase 1 is names only.
"""
import argparse, json, os, re, sqlite3, sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent.parent  # project root
sys.path.insert(0, str(ROOT))
import llm  # shared Radiance-Omni client; key from .env

# llm.py defaults to a model that is not currently served; use the
# model actually loaded on the Radiance-Omni server.
MODEL = "muse-glimmer-1.5-30b-superquant-16gb-v1"

# Baked-in rules per bin. Add a bin only after its rules are confirmed.
BIN_RULES = {
    "first_names": {
        "target": 500,
        "batch": 16,
        "groups": ["Humans", "Elves", "Wizards", "Dwarves",
                   "Lizardfolk", "Frogfolk", "Merfolk", "Birdmen"],
        "system": (
            "You generate first names for NPCs in a "
            "fantasy RPG. Output only JSON: {\"names\": [{\"name\": \"<first name>\", "
            "\"sex\": \"male\" or \"female\", \"group\": \"<group>\"}, ...]} "
            "with exactly 16 entries: 8 male and 8 female, and exactly 2 "
            "per group (1 male and 1 female) for each of: Humans, Elves, "
            "Wizards, Dwarves, Lizardfolk, Frogfolk, Merfolk, Birdmen. "
            "Each name is one word, Title case, ASCII letters only, 3 to "
            "14 letters. Flavor each name for its group: distinctive, "
            "fantasy-flavored names are welcome, especially for "
            "non-Human groups, as long as the name is readable and "
            "pronounceable. Common real-world first names are allowed "
            "too; do not repeat a name you have already given. No "
            "titles, numbers, hyphens, or apostrophes."
        ),
        "validate": lambda n: bool(re.fullmatch(r"[A-Z][a-z]{2,13}", n)),
    },
}

def load_bin(name):
    p = HERE / "bins" / name / "names.json"
    return json.loads(p.read_text()) if p.exists() else {"bin": name, "names": []}

def save_bin(name, data):
    (HERE / "bins" / name / "names.json").write_text(json.dumps(data, indent=1) + "\n")

def write_sorted(name, data):
    """Grouped view for later use: {group: {sex: [names sorted]}}."""
    grouped = {}
    for e in data["names"]:
        if isinstance(e, dict):
            grouped.setdefault(e["group"], {}).setdefault(e["sex"], []).append(e["name"])
    for sexes in grouped.values():
        for names in sexes.values():
            names.sort()
    (HERE / "bins" / name / "sorted.json").write_text(
        json.dumps(grouped, indent=1) + "\n")

def entry_name(e):
    return e["name"] if isinstance(e, dict) else e

def used_names():
    """Lowercased names already taken: every bin, and first names in the DB."""
    taken = set()
    for d in (HERE / "bins").iterdir():
        if d.is_dir():
            taken.update(entry_name(e).lower() for e in load_bin(d.name)["names"])
            pruned = d / "pruned.json"
            if pruned.exists():
                taken.update(e["name"].lower() for e in
                             json.loads(pruned.read_text())["dropped"])
    db_path = Path(os.environ.get("V5_DB") or (ROOT / "database" / "world.db"))
    try:
        db = sqlite3.connect(db_path)
        for (n,) in db.execute("SELECT name FROM npcs"):
            taken.add(n.split()[0].lower())
    except sqlite3.Error:
        pass
    return taken

def build_prompt(rule, taken):
    return (
        f"Generate the next batch of {rule['batch']} names. "
        f"Do not reuse any of these: {sorted(taken)[:200]}"
    )

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--target", type=int, default=None)
    a = ap.parse_args()
    if a.bin not in BIN_RULES:
        sys.exit(f"bin '{a.bin}' has no confirmed rules yet — propose it first")
    rule = BIN_RULES[a.bin]
    want = a.count or a.target or rule["target"]
    data = load_bin(a.bin)
    bad_streak = 0
    print(f"{a.bin}: {len(data['names'])} existing, generating up to {want}")
    while len(data["names"]) < want:
        taken = used_names()
        resp = llm.generate(build_prompt(rule, taken), system=rule["system"],
                            model=MODEL, json_mode=True, use_reasoning=False,
                            temperature=0.9, max_tokens=2000)
        try:
            entries = json.loads(resp["text"])["names"]
        except (ValueError, KeyError, TypeError):
            bad_streak += 1
            print(f"bad JSON batch, skipping ({bad_streak} in a row)")
            if bad_streak >= 5:
                sys.exit(f"aborting after {bad_streak} bad batches — check llm_log.jsonl")
            continue
        bad_streak = 0
        kept, dropped, seen_quota = [], [], set()
        for e in entries:
            name = e.get("name", "") if isinstance(e, dict) else ""
            prefix_variant = any(
                len(name) >= 3 and (t.startswith(name.lower())
                                    or name.lower().startswith(t))
                for t in taken)
            ok = (isinstance(e, dict) and rule["validate"](name)
                  and e.get("sex") in ("male", "female")
                  and e.get("group") in rule["groups"]
                  and name.lower() not in taken
                  and not prefix_variant
                  and (e["group"], e["sex"]) not in seen_quota)
            if ok:
                kept.append(e); taken.add(e["name"].lower())
                seen_quota.add((e["group"], e["sex"]))
            else:
                dropped.append(e)
        print(f"batch: kept {len(kept)}, dropped {len(dropped)}: {dropped}")
        data["names"].extend(kept)
        save_bin(a.bin, data)
        write_sorted(a.bin, data)
    print(f"{a.bin}: done, {len(data['names'])} names")

if __name__ == "__main__":
    main()
