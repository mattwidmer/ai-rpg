#!/usr/bin/env python3
"""generate_world.py — pregeneration: a stronger model reads the schema and the
full generation instructions, and writes the complete world into an empty DB.

  prompt = world_generation.md (the contract) + schema_design.json (every field)
  -> one llm.generate call (model override at GENERATOR_MODEL below)
  -> extract the JSON object
  -> insert every row, table by table, with a reference audit
  -> commit; print per-table counts

The DB must be empty before running (fresh from schema.sql). If the target
model's output limit is smaller than a whole world, stage the call: same
contract, one region (or one cell) per call — references resolve against rows
already in the DB.

Usage: python generate_world.py [DB_PATH]
"""

import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import llm

DB_PATH = HERE / "database" / "world.db"
SCHEMA_JSON = HERE / "database" / "schema_design.json"
INSTRUCTIONS_MD = HERE / "database" / "world_generation.md"

# The stronger model that builds the world. Empty string = the shared default.
GENERATOR_MODEL = ""

INSERT_ORDER = ["npc_races", "regions", "cells", "attack_moves", "spells",
                "enchantments", "random_events", "weather", "buildings",
                "npcs", "monsters", "critters", "plants", "ground_clutter",
                "items", "weapons", "armor", "crafting_materials"]

# field -> (table, is_array) for the reference audit
REF_FIELDS = {
    "npcs": {"race": ("npc_races", False)},
    "cells": {"region": ("regions", False)},
    "buildings": {"cell": ("cells", False), "owner": ("npcs", False)},
    "monsters": {"cell": ("cells", False),
                 "attack_moves": ("attack_moves", True), "drops": ("crafting_materials", True)},
    "critters": {"cell": ("cells", False), "drops": ("crafting_materials", True)},
    "plants": {"cell": ("cells", False), "harvest": ("crafting_materials", True)},
    "ground_clutter": {"cell": ("cells", False)},
    "items": {"holder": ("npcs|cells", False), "enchantments": ("enchantments", True)},
    "weapons": {"holder": ("npcs|cells", False), "enchantments": ("enchantments", True),
                "attack_moves": ("attack_moves", True)},
    "armor": {"holder": ("npcs|cells", False), "enchantments": ("enchantments", True)},
    "crafting_materials": {"holder": ("npcs|cells", False)},
}


def build_prompt():
    schema = json.dumps(json.loads(SCHEMA_JSON.read_text()), indent=1)
    return (
        "You are the world generator for a text-based RPG. The database is empty; "
        "your output is the entire world, including the player.\n\n"
        "=== FULL SCHEMA (every table and field) ===\n" + schema + "\n\n"
        "=== GENERATION INSTRUCTIONS (follow exactly) ===\n"
        + INSTRUCTIONS_MD.read_text()
    )


def extract_json(text):
    """First balanced { ... } span in the reply — robust to fences/trailing junk."""
    cleaned = re.sub(r"```(?:json)?\s*", "", text)
    start = cleaned.find("{")
    if start == -1:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(cleaned[start:i + 1])
                except ValueError:
                    return None
    return None


def audit_refs(payload, warnings):
    """Dangling cross-references -> stderr warnings (insertion still proceeds)."""
    names = {t: {r["name"] for r in rows} for t, rows in payload.items() if isinstance(rows, list)}
    cells_keys = {f"{r.get('x')},{r.get('y')}" for r in payload.get("cells", [])}
    for table, fields in REF_FIELDS.items():
        for row in payload.get(table, []):
            for field, (target, is_array) in fields.items():
                val = row.get(field)
                if val is None:
                    continue
                vals = json.loads(val) if is_array and isinstance(val, str) else ([val] if not isinstance(val, list) else val)
                for v in vals:
                    if v is None:
                        continue
                    ok = True
                    for t in target.split("|"):
                        if t == "cells":
                            ok = ok or v in cells_keys
                        elif t in names:
                            ok = ok or v in names[t]
                    if not ok:
                        warnings.append(f"{table}.{row.get('name')}: {field} -> '{v}' has no target row")


def insert_all(db, payload):
    counts = {}
    for table in INSERT_ORDER:
        rows = payload.get(table)
        if not isinstance(rows, list):
            continue
        cols = [c[1] for c in db.execute(f"PRAGMA table_info({table})")]
        n = 0
        for row in rows:
            if not isinstance(row, dict) or "name" not in row and table != "cells":
                continue
            keys = [k for k in row.keys() if k in cols]
            vals = []
            for k in keys:
                v = row[k]
                if isinstance(v, (list, dict)):
                    v = json.dumps(v)
                vals.append(v)
            ph = ",".join("?" * len(keys))
            db.execute(f"INSERT OR IGNORE INTO {table} ({','.join(keys)}) VALUES ({ph})", vals)
            n += 1
        counts[table] = n
    return counts


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DB_PATH
    db = sqlite3.connect(path)

    existing = db.execute("SELECT COUNT(*) FROM npcs").fetchone()[0]
    if existing:
        print(f"Refusing: {path} already has {existing} npc rows. Point this at an empty DB.", file=sys.stderr)
        sys.exit(1)

    prompt = build_prompt()
    print(f"[generate_world] prompt is {len(prompt)} chars — calling generator", file=sys.stderr)
    reply = llm.generate(prompt, model=GENERATOR_MODEL or None, use_reasoning=False)
    payload = extract_json(reply["text"])
    if payload is None:
        print("[generate_world] no JSON object found in the generator reply.", file=sys.stderr)
        sys.exit(1)

    warnings = []
    audit_refs(payload, warnings)
    for w in warnings:
        print(f"[generate_world] WARNING {w}", file=sys.stderr)

    counts = insert_all(db, payload)
    db.commit()
    for t in INSERT_ORDER:
        if t in counts:
            print(f"  {t:22s} {counts[t]}")
    print(f"[generate_world] world written to {path}")


if __name__ == "__main__":
    main()
