#!/usr/bin/env python3
"""Import a generated cell (JSON) into world.db — validated.

Usage:
    python3 tools/import_cell.py <path_to_json_file> [--dry-run]

The JSON file has top-level keys matching table names:
    cells, buildings, npcs, critters, plants, monsters, puzzles,
    weapons, armor, items, crafting_materials, spells, weather,
    random_events, npc_races, regions, quests, quest_steps

Each value is an array of row objects. Fields not present are set to NULL
(or the defaults below). JSON fields are stored as JSON strings:
    name arrays  — spells_known, drops, harvest
    object arrays — attack_moves (embedded {name, description, damage})
    JSON objects  — stat_bonuses, zone_descriptions
Enchanting is not part of generation: item rows import with
stat_bonuses {} and enchanted 0.

The importer validates before writing anything (duplicate names, zone
names, holders, races, harvest/drop targets, quest sources and steps,
exactly one final step per quest) and aborts on any error. It computes
NPC current_hp/current_mp from vitality/arcana, defaults monster
current_hp to max_hp, and resolves quest_steps.quest_name to quest_id.
With --dry-run it validates and reports without writing.
"""

import argparse
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # project root (tools/ is one level down)
DB_PATH = os.environ.get("V5_DB") or os.path.join(ROOT, "database", "world.db")
SCHEMA_PATH = os.path.join(ROOT, "database", "generation", "schema.sql")

JSON_FIELDS = {
    "npcs": {"attack_moves", "spells_known"},
    "monsters": {"attack_moves", "drops"},
    "plants": {"harvest"},
    "weapons": {"attack_moves"},
    "items": {"stat_bonuses"},
    "armor": {"stat_bonuses"},
    "crafting_materials": {"stat_bonuses"},
    "cells": {"zone_descriptions"},
    "quests": {"reward", "punishment"},
    "quest_steps": {"reward", "punishment"},
}

# Insert order: references before referrers where it matters.
ORDER = ["npc_races", "regions", "cells", "npcs", "buildings", "critters",
         "plants", "monsters", "puzzles", "crafting_materials", "items",
         "weapons", "armor", "spells", "weather", "random_events",
         "quests", "quest_steps"]

ZONE_RE = re.compile(r"\[([^\]]+)\]")


def ensure_db():
    if not os.path.exists(DB_PATH):
        conn = sqlite3.connect(DB_PATH)
        with open(SCHEMA_PATH) as f:
            conn.executescript(f.read())
        conn.close()
        print(f"Created {DB_PATH} from schema.")


def _as_list(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return None
    return v if isinstance(v, list) else None


def _zones_of(layout):
    return set(ZONE_RE.findall(layout or ""))


def _db_names(conn, table):
    try:
        return {r[0] for r in conn.execute(f"SELECT name FROM {table}")}
    except sqlite3.Error:
        return set()


def _db_cells(conn):
    try:
        return {(r[0], r[1]): r[2] for r in conn.execute(
            "SELECT x, y, layout FROM cells")}
    except sqlite3.Error:
        return {}


def validate(data, conn):
    """Collect all errors; return (errors, quest_name_to_id_map)."""
    errors = []
    batch_names = {}
    for tbl in ORDER:
        rows = data.get(tbl)
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict) and row.get("name"):
                    batch_names.setdefault(tbl, set()).add(row["name"])
    existing = {tbl: _db_names(conn, tbl) for tbl in ORDER}
    db_cells = _db_cells(conn)
    batch_cells = {}
    for row in data.get("cells") or []:
        if isinstance(row, dict) and "x" in row and "y" in row:
            batch_cells[(row["x"], row["y"])] = row.get("layout")
    cell_zones = {k: _zones_of(v) for k, v in db_cells.items()}
    cell_zones.update({k: _zones_of(v) for k, v in batch_cells.items()})

    def check_dup(tbl, row):
        name = row.get("name")
        if not name:
            errors.append(f"{tbl}: row without a name: {row}")
            return
        if name in existing.get(tbl, set()):
            errors.append(f"{tbl}: '{name}' already exists in the DB")
        if list(data.get(tbl) or []).count(row) > 1:
            errors.append(f"{tbl}: '{name}' appears more than once in the batch")

    def check_zone(tbl, row, key):
        loc = row.get("location_in_cell")
        if loc in (None, ""):
            return
        if tbl == "npcs":
            key = (row.get("x"), row.get("y"))
        elif isinstance(key, str) and "," in key:
            try:
                key = tuple(int(v) for v in key.split(",", 1))
            except ValueError:
                pass
        zones = cell_zones.get(key)
        if zones is None:
            errors.append(f"{tbl} '{row.get('name')}': no cell {key} in DB or batch")
        elif loc not in zones:
            errors.append(f"{tbl} '{row.get('name')}': location_in_cell '{loc}' "
                          f"is not a zone of {key} (zones: {sorted(zones) or 'none — flat cell'})")

    def check_holder(tbl, row):
        holder = row.get("holder")
        if holder in (None, ""):
            if tbl == "crafting_materials":
                return  # harvest-only materials may have no holder
            errors.append(f"{tbl} '{row.get('name')}': holder is required")
            return
        if "," in holder:
            try:
                xy = tuple(int(v) for v in holder.split(",", 1))
            except ValueError:
                errors.append(f"{tbl} '{row.get('name')}': bad holder '{holder}'")
                return
            if xy not in db_cells and xy not in batch_cells:
                errors.append(f"{tbl} '{row.get('name')}': holder cell {holder} does not exist")
        elif holder not in existing.get("npcs", set()) and holder not in batch_names.get("npcs", set()):
            errors.append(f"{tbl} '{row.get('name')}': holder '{holder}' is not a known NPC")

    for row in data.get("npcs") or []:
        check_dup("npcs", row)
        if row.get("race") not in existing.get("npc_races", set()) and row.get("race") not in batch_names.get("npc_races", set()):
            errors.append(f"npcs '{row.get('name')}': unknown race '{row.get('race')}'")
        check_zone("npcs", row, None)
        for s in _as_list(row.get("spells_known")) or []:
            if s not in existing.get("spells", set()) and s not in batch_names.get("spells", set()):
                errors.append(f"npcs '{row.get('name')}': unknown spell '{s}'")
    for tbl in ("buildings", "critters", "plants", "monsters", "puzzles"):
        for row in data.get(tbl) or []:
            check_dup(tbl, row)
            check_zone(tbl, row, row.get("cell"))
            if tbl == "buildings" and row.get("owner"):
                if row["owner"] not in existing.get("npcs", set()) and row["owner"] not in batch_names.get("npcs", set()):
                    errors.append(f"buildings '{row.get('name')}': owner '{row['owner']}' is not a known NPC")
            if tbl == "plants":
                h = _as_list(row.get("harvest"))
                if not h or len(h) != 1:
                    errors.append(f"plants '{row.get('name')}': harvest must hold exactly one material")
                elif h[0] not in existing.get("crafting_materials", set()) and h[0] not in batch_names.get("crafting_materials", set()):
                    errors.append(f"plants '{row.get('name')}': harvest '{h[0]}' is not a known crafting_material")
            if tbl == "monsters":
                for d in _as_list(row.get("drops")) or []:
                    if d not in existing.get("crafting_materials", set()) and d not in batch_names.get("crafting_materials", set()):
                        errors.append(f"monsters '{row.get('name')}': drop '{d}' is not a known crafting_material")
    for tbl in ("items", "weapons", "armor", "crafting_materials"):
        for row in data.get(tbl) or []:
            check_dup(tbl, row)
            check_holder(tbl, row)
    for row in data.get("quests") or []:
        check_dup("quests", row)
        if row.get("source") not in existing.get("npcs", set()) and row.get("source") not in batch_names.get("npcs", set()):
            errors.append(f"quests '{row.get('name')}': source '{row.get('source')}' is not a known NPC")
        for f in ("reward", "punishment"):
            if row.get(f) is not None and _as_list(row[f]) is None and not isinstance(row[f], str):
                errors.append(f"quests '{row.get('name')}': {f} is not a JSON array")
    # quest_steps: resolve by quest_name, exactly one final per quest
    quest_names = existing.get("quests", set()) | batch_names.get("quests", set())
    finals = {}
    for row in data.get("quest_steps") or []:
        qn = row.get("quest_name")
        if qn not in quest_names:
            errors.append(f"quest_steps: unknown quest_name '{qn}'")
        if row.get("is_final"):
            finals[qn] = finals.get(qn, 0) + 1
        if row.get("cell") and row["cell"] not in {f"{x},{y}" for x, y in db_cells} and row["cell"] not in {f"{x},{y}" for x, y in batch_cells}:
            errors.append(f"quest_steps ({qn} step {row.get('step')}): cell '{row['cell']}' does not exist")
    for qn, n in finals.items():
        if n != 1:
            errors.append(f"quest_steps: quest '{qn}' has {n} final steps (exactly one required)")
    return errors


def prepare_row(table, row):
    """Convert a row dict to (columns, values), applying generation defaults."""
    row = dict(row)
    if table == "npcs" and row.get("vitality") is not None and row.get("arcana") is not None:
        row["current_hp"] = 100 + 10 * row["vitality"]
        row["current_mp"] = 100 + 10 * row["arcana"]
    if table == "monsters" and row.get("current_hp") is None and row.get("max_hp") is not None:
        row["current_hp"] = row["max_hp"]
    if table == "cells":
        row.setdefault("discovered", 0)
        row.setdefault("seen", 0)
    if table in ("items", "weapons", "armor", "crafting_materials"):
        row.setdefault("stat_bonuses", {})
        row.setdefault("enchanted", 0)
    if table == "weapons":
        row.setdefault("enchantment_damage", None)
    if table == "quests":
        row.setdefault("status", "available")
    cols, vals = [], []
    json_fields = JSON_FIELDS.get(table, set())
    for k, v in row.items():
        cols.append(k)
        vals.append(json.dumps(v) if k in json_fields and isinstance(v, (list, dict)) else v)
    return cols, vals


def import_json(path, dry_run=False):
    ensure_db()
    with open(path) as f:
        data = json.load(f)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    errors = validate(data, conn)
    if errors:
        for e in errors:
            print(f"  ERROR {e}")
        print(f"Aborted: {len(errors)} validation error(s); nothing written.")
        conn.close()
        return 1
    if dry_run:
        print(f"Dry run: batch is valid ({sum(len(v) for v in data.values() if isinstance(v, list))} rows); nothing written.")
        conn.close()
        return 0
    total = 0
    quest_ids = {}
    for tbl in ORDER:
        rows = data.get(tbl)
        if not isinstance(rows, list) or not rows:
            continue
        count = 0
        for row in rows:
            if tbl == "quest_steps":
                qid = quest_ids.get(row.get("quest_name"))
                if qid is None:
                    r = cur.execute("SELECT id FROM quests WHERE name=?", (row.get("quest_name"),)).fetchone()
                    qid = r[0] if r else None
                if qid is None:
                    print(f"  ERROR quest_steps: cannot resolve quest '{row.get('quest_name')}'")
                    continue
                row = {k: v for k, v in row.items() if k != "quest_name"}
                row["quest_id"] = qid
            cols, vals = prepare_row(tbl, row)
            placeholders = ", ".join("?" for _ in cols)
            cur.execute(f"INSERT INTO {tbl} ({', '.join(cols)}) VALUES ({placeholders})", vals)
            if tbl == "quests":
                quest_ids[row["name"]] = cur.lastrowid
            count += 1
        if count:
            print(f"  {tbl}: {count} row(s)")
            total += count
    conn.commit()
    conn.close()
    print(f"Done. {total} row(s) imported into {DB_PATH}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Import a generated cell JSON batch into world.db")
    ap.add_argument("path")
    ap.add_argument("--dry-run", action="store_true", help="validate only, write nothing")
    args = ap.parse_args()
    sys.exit(import_json(args.path, dry_run=args.dry_run))
