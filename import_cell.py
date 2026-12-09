#!/usr/bin/env python3
"""Import a generated cell (JSON) into world.db.

Usage:
    python3 import_cell.py <path_to_json_file>

The JSON file should have top-level keys matching table names:
    cells, buildings, npcs, critters, plants, monsters,
    weapons, armor, items, crafting_materials,
    spells, weather, random_events

Each value is an array of row objects. Fields not present in a row are set to NULL.
JSON fields are stored as JSON strings:
    name arrays  — spells_known, drops, harvest
    object arrays — attack_moves (embedded move objects, see attack_moves.md)
    JSON objects  — stat_bonuses (item tables), zone_descriptions (cells)
Enchanting is not part of generation: item rows import with stat_bonuses {}
and enchanted 0; enchantments are written in play.
"""

import json
import sqlite3
import sys
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "database", "world.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "database", "generation", "schema.sql")

# Fields that hold JSON and must be stored as JSON strings.
# attack_moves is an array of embedded move objects {name, description, damage};
# stat_bonuses and zone_descriptions are JSON objects.
JSON_FIELDS = {
    "npcs": {"attack_moves", "spells_known"},
    "monsters": {"attack_moves", "drops"},
    "plants": {"harvest"},
    "weapons": {"attack_moves"},
    "items": {"stat_bonuses"},
    "armor": {"stat_bonuses"},
    "crafting_materials": {"stat_bonuses"},
    "cells": {"zone_descriptions"},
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
            vals.append(json.dumps(v) if isinstance(v, (list, dict)) else v)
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
