#!/usr/bin/env python3
"""context.py — renders the database sections that go into DM prompts.

  get_static_world_info   races, regions, weather — the fixed backdrop
  get_cell_contents       EVERY row placed in a cell, in full
  get_player_state        the player's full row + neighbor-cell hints
  get_recent_turns_block  the last n turns VERBATIM (player input + narration pairs)
  render_chunk            one context chunk by id, for the narrator's chosen blocks
  get_compact_cell_summary one line per kind — the writer's compact scene view

The recent-turns block is plain and unsummarized: n=5 (RECENT_TURNS) pairs from
turn_history. No compaction, no summary state.

Usage: python context.py [DB_PATH]   # prints the assembled sections
"""

import sqlite3
from pathlib import Path

HERE = Path(__file__).parent
DB_PATH = HERE / "database" / "world.db"

HOLDABLE_TABLES = ["items", "weapons", "armor", "crafting_materials"]
RECENT_TURNS = 5          # turns of verbatim history in the recent-turns block


# --- helpers -----------------------------------------------------------------

def _fetch_first_row(cur):
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _format_row(row, indent="  "):
    """One row as readable lines; None values print as (empty)."""
    lines = []
    for k, v in row.items():
        lines.append(f"{indent}{k}: {v if v is not None else '(empty)'}")
    return "\n".join(lines)


def _get_row_by_name(db, table, name):
    return _fetch_first_row(db.execute(f"SELECT * FROM {table} WHERE name=?", (name,)))


def _get_row_by_coords(db, x, y):
    return _fetch_first_row(db.execute("SELECT * FROM cells WHERE x=? AND y=?", (x, y)))


# --- sections ------------------------------------------------------------------

def get_static_world_info(db):
    """Races, regions, weather — the fixed backdrop of the world."""
    out = ["=== RACES ==="]
    for r in db.execute("SELECT name, description FROM npc_races ORDER BY name"):
        out.append(f"{r[0]}: {r[1]}")
    out.append("\n=== REGIONS ===")
    for r in db.execute("SELECT * FROM regions ORDER BY name"):
        out.append(_format_row(dict(zip(["name", "ruling_race", "environment", "climate",
                                      "major_export", "player_relations",
                                      "positional_relationships"], r))))
    out.append("\n=== WEATHER ===")
    for r in db.execute("SELECT name, description, region FROM weather ORDER BY name"):
        out.append(f"{r[0]} ({r[2]}): {r[1]}")
    return "\n".join(out)


def get_cell_contents(db, x, y):
    """EVERY row placed in the cell, in full — all fields of each."""
    cell = _get_row_by_coords(db, x, y)
    if cell is None:
        return f"Cell ({x},{y}) does not exist."
    key = f"{x},{y}"
    out = [f"=== CELL ({key}) — {cell.get('region')}, {cell.get('terrain')} ==="]

    def block(table, label, where, params):
        rows = [dict(zip([d[0] for d in db.execute(f"SELECT * FROM {table}").description], r))
                for r in db.execute(f"SELECT * FROM {table} {where}", params)]
        if not rows:
            return
        out.append(f"\n--- {label} ---")
        for row in rows:
            out.append(row["name"])
            out.append(_format_row({k: v for k, v in row.items() if k != "name"}))

    block("npcs", "NPCS", "WHERE x=? AND y=? ORDER BY name", (x, y))
    for table, label in [("buildings", "BUILDINGS"), ("monsters", "MONSTERS"),
                         ("critters", "CRITTERS"), ("plants", "PLANTS"),
                         ("ground_clutter", "GROUND CLUTTER")]:
        block(table, label, "WHERE cell=? ORDER BY name", (key,))

    for table in HOLDABLE_TABLES:
        rows = [dict(zip([d[0] for d in db.execute(f"SELECT * FROM {table}").description], r))
                for r in db.execute(f"SELECT * FROM {table} WHERE holder=? ORDER BY name", (key,))]
        if not rows:
            continue
        label = "FLOOR " + table.upper() + "S"
        out.append(f"\n--- {label} ---")
        for row in rows:
            out.append(row["name"])
            out.append(_format_row({k: v for k, v in row.items() if k != "name"}))
    return "\n".join(out)


def get_player_state(db):
    """The player's full row plus one-line hints about neighboring cells.

    Empty equipment/trinket slots and blank fields are omitted — they add
    a kilobyte of identical noise to every narrator prompt."""
    r = _fetch_first_row(db.execute("SELECT * FROM npcs WHERE is_player=1"))
    if r is None:
        return "No player row found (npcs.is_player=1)."
    out = ["=== PLAYER ===", r["name"]]
    slim = {k: v for k, v in r.items()
            if k != "name" and v is not None
            and not (isinstance(v, str) and v.strip() in ("", "[]", "{}"))}
    out.append(_format_row(slim))
    x, y = r.get("x"), r.get("y")
    out.append("\n=== ADJACENT CELLS ===")
    for label, nx, ny in [("North", x, y + 1), ("South", x, y - 1),
                          ("East", x + 1, y), ("West", x - 1, y)]:
        c = _get_row_by_coords(db, nx, ny)
        if c is None:
            out.append(f"{label} ({nx},{ny}): WORLD EDGE")
        else:
            disc = "discovered" if c["discovered"] else "undiscovered"
            out.append(f"{label} ({nx},{ny}): {c.get('region')}, {c.get('terrain')} [{disc}]")
    return "\n".join(out)


def get_recent_turns_block(db, n=RECENT_TURNS):
    """The last n finished turns VERBATIM — player input and narration pairs."""
    rows = db.execute("SELECT ts, x, y, player_input, narration FROM turn_history "
                     "ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    if not rows:
        return "(No previous turns yet.)"
    out = [f"=== LAST {len(rows)} TURNS (verbatim) ==="]
    for ts, x, y, pi, na in reversed(rows):
        out.append(f"[{ts} @ {x},{y}]")
        out.append(f"PLAYER: {pi}")
        out.append(f"DM: {na or ''}")
    return "\n".join(out)


# --- chunk rendering (the narrator's chosen context) ----------------------------

def player_coords(db):
    r = _fetch_first_row(db.execute("SELECT x, y FROM npcs WHERE is_player=1"))
    return (r["x"], r["y"]) if r else None


def get_compact_cell_summary(db, x, y):
    """One line per kind — the writer's compact scene view."""
    cell = _get_row_by_coords(db, x, y)
    if cell is None:
        return f"Cell ({x},{y}) does not exist."
    key = f"{x},{y}"
    disc = "discovered" if cell.get("discovered") else "undiscovered"
    out = [f"Cell ({key}) — {cell.get('region')}, {cell.get('terrain')} [{disc}]"]

    def line(label, rows, fmt):
        if not rows:
            out.append(f"{label}: (none)")
        else:
            out.append(f"{label}: " + "; ".join(fmt(r) for r in rows))

    npcs = [dict(zip([d[0] for d in db.execute("SELECT * FROM npcs").description], r))
            for r in db.execute("SELECT * FROM npcs WHERE x=? AND y=? ORDER BY name", (x, y))]
    def fmt_npc(r):
        if r.get("is_player"):
            return f"YOU ({r['name']})"
        who = "hostile" if r.get("is_hostile") else r.get("role") or "npc"
        return f"{r['name']} ({who})"
    line("npcs", npcs, fmt_npc)

    def block_rows(table):
        return [dict(zip([d[0] for d in db.execute(f"SELECT * FROM {table}").description], r))
                for r in db.execute(f"SELECT * FROM {table} WHERE cell=? ORDER BY name", (key,))]
    line("buildings", block_rows("buildings"), lambda r: (
        r["name"] + (f" [interior: {(r.get('interior') or '')[:60].rstrip()}...]" if r.get("interior") else "")))
    line("monsters", block_rows("monsters"),
         lambda r: f"{r['name']} ({'hp ' + str(r.get('current_hp'))}/{r.get('max_hp')})")
    c = block_rows("critters")
    def fmt_critter(r):
        tags = []
        if r.get("tamed"):
            tags.append("tamed")
        return f"{r['name']}" + (f" ({', '.join(tags)})" if tags else "")
    line("critters", c, fmt_critter)
    p = block_rows("plants")
    def fmt_plant(r):
        state = "ready" if r.get("harvest_ready") else f"cooldown {r.get('current_cooldown')}"
        return f"{r['name']} ({state})"
    line("plants", p, fmt_plant)
    line("clutter", block_rows("ground_clutter"), lambda r: r["name"])

    # Quest steps active in this cell
    qsteps = [dict(zip([d[0] for d in db.execute("SELECT * FROM quest_steps").description], r))
              for r in db.execute("SELECT * FROM quest_steps WHERE cell=? AND completed=0 ORDER BY quest, step", (key,))]
    line("quest steps", qsteps, lambda r: f"{r['quest']} step {r['step']}: {r['prompt']}")

    floor = []
    for table in HOLDABLE_TABLES:
        floor += [dict(zip([d[0] for d in db.execute(f"SELECT * FROM {table}").description], r))
                  for r in db.execute(f"SELECT * FROM {table} WHERE holder=? ORDER BY name", (key,))]
    line("floor items", floor, lambda r: r["name"])
    return "\n".join(out)


def render_chunk(db, chunk_id):
    """Render one context chunk by id. Raises KeyError for unknown ids."""
    x, y = player_coords(db) or (0, 0)
    key = f"{x},{y}"
    if chunk_id == "player":
        return get_player_state(db)
    if chunk_id == "recent-turns":
        return get_recent_turns_block(db)
    if chunk_id == "weather":
        out = ["=== WEATHER ==="]
        for r in db.execute("SELECT name, description, region FROM weather ORDER BY name"):
            out.append(f"{r[0]} ({r[2]}): {r[1]}")
        return "\n".join(out)
    if chunk_id.startswith("region:"):
        r = _get_row_by_name(db, "regions", chunk_id.split(":", 1)[1])
        return f"=== REGION: {r['name']} ===\n{r['description']}" if r else f"Region '{chunk_id}' not found."
    if chunk_id.startswith("race:"):
        r = _get_row_by_name(db, "npc_races", chunk_id.split(":", 1)[1])
        return f"=== RACE: {r['name']} ===\n{r['description']}" if r else f"Race '{chunk_id}' not found."
    table_map = {
        "cell:npcs": ("npcs", "WHERE x=? AND y=?", (x, y)),
        "cell:buildings": ("buildings", "WHERE cell=?", (key,)),
        "cell:monsters": ("monsters", "WHERE cell=?", (key,)),
        "cell:critters": ("critters", "WHERE cell=?", (key,)),
        "cell:plants": ("plants", "WHERE cell=?", (key,)),
        "cell:clutter": ("ground_clutter", "WHERE cell=?", (key,)),
    }
    if chunk_id in table_map:
        table, where, params = table_map[chunk_id]
        rows = [dict(zip([d[0] for d in db.execute(f"SELECT * FROM {table}").description], r))
                for r in db.execute(f"SELECT * FROM {table} {where} ORDER BY name", params)]
        if chunk_id == "cell:npcs":
            # the player already has his own PLAYER chunk — no duplicate row
            rows = [r for r in rows if not r.get("is_player")]
        if not rows:
            return f"(No {table[:-1]} in this cell.)"
        out = [f"=== {chunk_id.upper()} ==="]
        for row in rows:
            out.append(row["name"])
            out.append(_format_row({k: v for k, v in row.items() if k != "name"}))
            if chunk_id == "cell:npcs":
                # held items (shop stock, gear, carried goods) — the floor
                # chunk never shows these, so this is how the writer sees them
                held = []
                for t in HOLDABLE_TABLES:
                    for r2 in db.execute(f"SELECT name FROM {t} WHERE holder=?", (row["name"],)):
                        held.append(r2[0])
                if held:
                    out.append(f"  holding: {'; '.join(held)}")
        return "\n".join(out)
    if chunk_id == "cell:floor":
        out = ["=== CELL FLOOR ITEMS ==="]
        found = False
        for table in HOLDABLE_TABLES:
            rows = [dict(zip([d[0] for d in db.execute(f"SELECT * FROM {table}").description], r))
                    for r in db.execute(f"SELECT * FROM {table} WHERE holder=? ORDER BY name", (key,))]
            for row in rows:
                found = True
                out.append(row["name"])
                out.append(_format_row({k: v for k, v in row.items() if k != "name"}))
        return "\n".join(out) if found else "(Nothing on the cell floor.)"
    raise KeyError(f"unknown chunk id: {chunk_id}")


if __name__ == "__main__":
    import sys
    db = sqlite3.connect(sys.argv[1] if len(sys.argv) > 1 else DB_PATH)
    for fn in (get_static_world_info, get_player_state, get_recent_turns_block):
        print(fn(db))
        print()
