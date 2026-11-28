#!/usr/bin/env python3
"""Import a generated cell (JSON) into world.db.

Usage:
    python3 import_cell.py <path_to_json_file>

The JSON file should have top-level keys matching table names:
    cells, buildings, ground_clutter, npcs, critters, plants, monsters,
    weapons, armor, items, crafting_materials, enchantments,
    attack_moves, spells, weather, random_events

Each value is an array of row objects. Fields not present in a row are set to NULL.
JSON array fields (attack_moves, spells_known, enchantments, drops, harvest)
are stored as JSON strings.
"""

import json
import sqlite3
import sys
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "world.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "database", "schema.sql")

# Fields that should be stored as JSON strings
JSON_FIELDS = {
    "npcs": {"attack_moves", "spells_known"},
    "monsters": {"attack_moves", "drops"},
    "critters": {"drops"},
    "plants": {"harvest"},
    "weapons": {"enchantments", "attack_moves"},
    "armor": {"enchantments"},
    "items": {"enchantments"},
}


def ensure_db():
    if not os.path.exists(DB_PATH):
        conn = sqlite3.connect(DB_PATH)
        with open(SCHEMA_PATH) as f:
            conn.executescript(f.read())
        conn.close()
        print(f"Created {DB_PATH} from schema.")


def prepare_row(table, row):
    """Convert a row dict to (columns, values) for INSERT."""
    cols = []
    vals = []
    json_fields = JSON_FIELDS.get(table, set())
    for k, v in row.items():
        cols.append(k)
        if k in json_fields and v is not None:
            vals.append(json.dumps(v) if isinstance(v, list) else v)
        else:
            vals.append(v)
    return cols, vals


def import_json(path):
    ensure_db()

    with open(path) as f:
        data = json.load(f)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    total = 0

    for table, rows in data.items():
        if not isinstance(rows, list):
            print(f"  SKIP {table}: not a list")
            continue
        if not rows:
            continue

        count = 0
        for row in rows:
            cols, vals = prepare_row(table, row)
            placeholders = ", ".join("?" for _ in cols)
            col_str = ", ".join(cols)
            sql = f"INSERT OR REPLACE INTO {table} ({col_str}) VALUES ({placeholders})"
            try:
                cur.execute(sql, vals)
                count += 1
            except Exception as e:
                print(f"  ERROR in {table}: {e}")
                print(f"    row: {row.get('name', row)}")
        if count:
            print(f"  {table}: {count} row(s)")
            total += count

    conn.commit()
    conn.close()
    print(f"Done. {total} row(s) imported into {DB_PATH}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(f"Usage: python3 {sys.argv[0]} <path_to_json_file>")
        sys.exit(1)
    import_json(sys.argv[1])
