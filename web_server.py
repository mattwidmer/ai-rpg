#!/usr/bin/env python3
"""web_server.py — browser frontend for the V5 RPG.

Run:  python3 web_server.py [port]      (default 8765)

Serves web/index.html plus a tiny JSON API on top of the existing engine:
  GET  /            -> the game page
  GET  /state       -> player panel data, current cell, map cells, recent turns
  POST /action      -> one DM turn (run_turn), returns narration + fresh state

The DB (database/world.db) is the save file — same as the CLI game.
"""

import json
import sqlite3
import sys
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import engine
import context
from run_turn import run_turn
import question_tree
from question_tree import StageFailed

DB_PATH = HERE / "database" / "world.db"
WEB_DIR = HERE / "web"
TURN_LOCK = threading.Lock()

app = FastAPI()


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def build_state(db, include_all_cells=False):
    """Everything the UI needs in one payload."""
    p = db.execute("SELECT * FROM npcs WHERE is_player=1").fetchone()
    if p is None:
        raise HTTPException(400, "No player row found (npcs.is_player=1).")
    p = dict(p)
    x, y = p["x"], p["y"]

    stats = {}
    for s in ("strength", "wisdom", "vitality", "fortitude", "arcana",
              "agility", "charisma"):
        stats[s] = engine._get_effective_stat(db, p, s)

    def jfield(row, key):
        v = row.get(key)
        if isinstance(v, str):
            try:
                return json.loads(v or "[]")
            except json.JSONDecodeError:
                return []
        return v or []

    # full item rows so the UI can show hover details
    inventory = []
    for table in ("weapons", "armor", "items", "crafting_materials"):
        cur = db.execute(f"SELECT * FROM {table} WHERE holder=?", (p["name"],))
        cols = [d[0] for d in cur.description]
        for r in cur:
            row = dict(zip(cols, r))
            row["enchantments"] = jfield(row, "enchantments")
            row["table"] = table
            inventory.append(row)

    # spell details for the player's known spells
    spells = []
    for name in jfield(p, "spells_known"):
        r = db.execute("SELECT * FROM spells WHERE name=?", (name,)).fetchone()
        if r is not None:
            spells.append(dict(r))

    # active enchantment effects from everything equipped
    effects = []
    equipped = [p.get(k) for k in ("equipped_weapon",
                                   "armor_head", "armor_chest", "armor_shoulders",
                                   "armor_arms", "armor_hands", "armor_legs",
                                   "armor_feet", "necklace", "ring",
                                   "bracelet", "face")]
    for item_name in equipped:
        if not item_name:
            continue
        found = engine._find_item(db, item_name)
        if found is None:
            continue
        _, irow = found
        for en_name in jfield(irow, "enchantments"):
            er = db.execute("SELECT * FROM enchantments WHERE name=?",
                            (en_name,)).fetchone()
            if er is not None:
                e = dict(er)
                e["item"] = item_name
                effects.append(e)

    if include_all_cells:
        rows = db.execute("SELECT * FROM cells ORDER BY y, x").fetchall()
    else:
        # fog of war: every cell ever seen (persisted in cells.seen)
        # plus every visited cell; hidden cells never reach the client
        rows = db.execute(
            "SELECT * FROM cells WHERE seen=1 OR discovered=1 ORDER BY y, x"
        ).fetchall()
    cells = []
    for c in rows:
        c = dict(c)
        if c["discovered"]:
            # visited cells get a contents summary for hover
            c["summary"] = context.get_compact_cell_summary(db, c["x"], c["y"])
        else:
            c.pop("region", None)  # unvisited: landscape only, nothing revealed
        cells.append(c)

    turns = [dict(t) for t in db.execute(
        "SELECT ts, x, y, player_input, narration, notices FROM turn_history "
        "ORDER BY id DESC LIMIT 30").fetchall()][::-1]
    for t in turns:
        try:
            t["notices"] = json.loads(t["notices"]) if t["notices"] else []
        except json.JSONDecodeError:
            t["notices"] = []

    return {
        "player": {
            "name": p["name"],
            "x": x, "y": y,
            "hp": p["current_hp"], "max_hp": engine._get_effective_max_hp(db, p),
            "mp": p["current_mp"], "max_mp": engine._get_effective_max_mp(db, p),
            "gold": p["gold"],
            "stats": stats,
            "dodge_pct": engine._get_dodge_percent(db, p, "npcs"),
            "weapon_bonus": engine._get_weapon_damage_bonus(db, p),
            "armor_reduction": engine._get_armor_damage_reduction(db, p),
            "equipped_weapon": p.get("equipped_weapon"),
            "armor": {k: p.get(k) for k in
                      ("armor_head", "armor_chest", "armor_shoulders",
                       "armor_arms", "armor_hands", "armor_legs", "armor_feet")
                      if p.get(k)},
            "trinkets": {k: p.get(k) for k in
                         ("necklace", "ring", "bracelet", "face") if p.get(k)},
            "inventory": inventory,
            "spells": spells,
            "effects": effects,
        },
        "cell_summary": context.get_compact_cell_summary(db, x, y),
        "cells": cells,
        "enchantments": [dict(e) for e in db.execute(
            "SELECT * FROM enchantments ORDER BY name")],
        "turns": turns,
    }


class Action(BaseModel):
    text: str


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/state")
def state(all: bool = False):
    db = connect()
    try:
        return build_state(db, include_all_cells=all)
    finally:
        db.close()


# which pipeline stage the in-flight turn is in (for the loading bar)
_STAGE_LOCK = threading.Lock()
_CURRENT_STAGE = "Thinking..."


def _stage_reporter(label):
    with _STAGE_LOCK:
        global _CURRENT_STAGE
        _CURRENT_STAGE = label


@app.get("/stage")
def stage():
    with _STAGE_LOCK:
        return {"stage": _CURRENT_STAGE}


@app.post("/action")
def action(a: Action):
    text = a.text.strip()
    if not text:
        raise HTTPException(400, "Empty action.")
    with TURN_LOCK:
        db = connect()
        try:
            question_tree.stage_hook = _stage_reporter
            _stage_reporter("Reading your words...")
            try:
                narration, notices = run_turn(text, db)
            except StageFailed as e:
                raise HTTPException(400, str(e))
            finally:
                question_tree.stage_hook = None
                _stage_reporter("Thinking...")
            return {"narration": narration, "notices": notices, "state": build_state(db)}
        finally:
            db.close()


if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"V5 RPG — http://localhost:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
