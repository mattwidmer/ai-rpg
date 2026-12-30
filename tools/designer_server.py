#!/usr/bin/env python3
"""designer_server.py — web app for designing map cells.

A visual editor for the `cells` table: click a cell on the map, set its
region / terrain / cell_type, lay out its zones on a mermaid-style graph,
tick the events it promises, and save. Saves write straight to
database/world.db (the cells table only) and mirror to
database/cells_design/<name>.json spec files.

Run:  python3 tools/designer_server.py [port]      (default 8766)
      V5_DB=<path> overrides the database (used for testing on copies).

Plugged into home-hub as the "cell-designer" app (port 8766).
"""

import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

HERE = Path(__file__).parent
ROOT = HERE.parent  # project root (tools/ is one level down)
DB_PATH = Path(os.environ.get("V5_DB") or (ROOT / "database" / "world.db"))
WEB_DIR = ROOT / "web"
DESIGN_DIR = ROOT / "database" / "cells_design"

X0, X1 = -22, 22          # world extent (45x45)
Y0, Y1 = -22, 22

# zone name characters safe for mermaid labels
_ZONE_RE = re.compile(r"[^A-Za-z0-9 '’\-]")

app = FastAPI()


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ------------------------------------------------------------ meta API ---


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "designer.html")


@app.get("/api/meta")
def meta():
    """Everything the editor needs up front: regions, type colors, defaults."""
    db = connect()
    try:
        regions = [r["name"] for r in db.execute("SELECT name FROM regions ORDER BY name")]
        have = {r["cell_type"] for r in db.execute(
            "SELECT DISTINCT cell_type FROM cells")} - {None, ""}
    finally:
        db.close()
    return {"regions": regions, "db_types": sorted(have),
            "x0": X0, "x1": X1, "y0": Y0, "y1": Y1}


# ------------------------------------------------------------ cell API ---


def _cell_row(db, x, y):
    r = db.execute("SELECT * FROM cells WHERE x=? AND y=?", (x, y)).fetchone()
    return dict(r) if r else None


def _spec_extras():
    """Map (x, y) -> (notes, events) from saved design spec files.

    Notes and events live only in the spec JSON (the cells table has no
    column for them), so merge them back in on load or they look lost
    when a cell is reopened. Default-named specs win over custom names."""
    extras = {}
    if DESIGN_DIR.is_dir():
        for path in sorted(DESIGN_DIR.glob("*.json")):
            try:
                spec = json.loads(path.read_text())
                cell = spec.get("cell") or {}
                key = (cell.get("x"), cell.get("y"))
                if key[0] is None or key[1] is None:
                    continue
                notes = (spec.get("notes") or {}).get("notes") or ""
                events = spec.get("events") or []
                if path.name == f"cell_{key[0]}_{key[1]}.json":
                    extras[key] = (notes, events)
                elif key not in extras:
                    extras[key] = (notes, events)
            except (OSError, json.JSONDecodeError):
                continue
    return extras


@app.get("/api/cells")
def cells():
    """Every cell row for the map, with spec-file notes/events merged in."""
    db = connect()
    try:
        rows = [dict(r) for r in db.execute(
            "SELECT x, y, region, terrain, cell_type, discovered, seen, "
            "layout, zone_descriptions FROM cells ORDER BY y, x")]
    finally:
        db.close()
    extras = _spec_extras()
    for r in rows:
        notes, events = extras.get((r["x"], r["y"]), ("", []))
        r["notes"] = notes
        r["events"] = events
    return {"cells": rows}


@app.get("/api/cell/{x}/{y}/contents")
def cell_contents(x: int, y: int):
    """Read-only view of everything generated for one cell: people, buildings,
    critters, plants, monsters, puzzles, holdables (on the ground or held by
    a resident), and quests given here or stepped here. Slim fields only."""
    if not (X0 <= x <= X1 and Y0 <= y <= Y1):
        raise HTTPException(400, "coordinates out of range")
    coord = f"{x},{y}"
    db = connect()
    try:
        def q(sql, params=()):
            try:
                return [dict(r) for r in db.execute(sql, params)]
            except sqlite3.Error:
                return []  # a missing table must never break the view
        npcs = q("SELECT name, location_in_cell, role, description, gold, "
                 "current_hp, is_player, known, is_hostile FROM npcs "
                 "WHERE x=? AND y=? ORDER BY is_player DESC, name", (x, y))
        resident_names = [n["name"] for n in npcs]
        out = {
            "x": x, "y": y, "npcs": npcs,
            "buildings": q("SELECT name, location_in_cell, description, interior, owner "
                           "FROM buildings WHERE cell=? ORDER BY name", (coord,)),
            "critters": q("SELECT name, location_in_cell, description, tameable, "
                          "tame_requirements, tamed FROM critters WHERE cell=? ORDER BY name", (coord,)),
            "plants": q("SELECT name, location_in_cell, description, harvest, cooldown, "
                        "harvest_ready FROM plants WHERE cell=? ORDER BY name", (coord,)),
            "monsters": q("SELECT name, location_in_cell, description, max_hp, current_hp, "
                          "gold, drops, agility FROM monsters WHERE cell=? ORDER BY name", (coord,)),
            "puzzles": q("SELECT name, location_in_cell, description, solved, progress "
                         "FROM puzzles WHERE cell=? ORDER BY name", (coord,)),
        }
        for tbl, cols in {
            "items": "name, description, value, slot, holder",
            "weapons": "name, description, value, attack_moves, holder",
            "armor": "name, description, value, slot, damage_reduction, holder",
            "crafting_materials": "name, description, value, effect, holder",
        }.items():
            if resident_names:
                ph = ",".join("?" * len(resident_names))
                out[tbl] = q(f"SELECT {cols} FROM {tbl} WHERE holder=? OR holder IN ({ph}) ORDER BY name",
                             (coord, *resident_names))
            else:
                out[tbl] = q(f"SELECT {cols} FROM {tbl} WHERE holder=? ORDER BY name", (coord,))
        # harvest-only materials have holder NULL; surface them via the
        # plants growing in this cell so the view is complete
        seen_cm = {r["name"] for r in out["crafting_materials"]}
        harvest_names = []
        for plant in out["plants"]:
            try:
                harvest_names += json.loads(plant.get("harvest") or "[]")
            except (TypeError, ValueError):
                pass
        for hn in dict.fromkeys(harvest_names):
            if hn not in seen_cm:
                out["crafting_materials"].extend(q(
                    "SELECT name, description, value, effect, holder "
                    "FROM crafting_materials WHERE name=?", (hn,)))
        quests = []
        if resident_names:
            ph = ",".join("?" * len(resident_names))
            qrows = q(f"SELECT * FROM quests WHERE source IN ({ph}) OR id IN "
                      f"(SELECT quest_id FROM quest_steps WHERE cell=?) ORDER BY id",
                      (*resident_names, coord))
        else:
            qrows = q("SELECT * FROM quests WHERE id IN "
                      "(SELECT quest_id FROM quest_steps WHERE cell=?) ORDER BY id", (coord,))
        for qr in qrows:
            qr["steps"] = q("SELECT step, is_final, description, cell, completed "
                            "FROM quest_steps WHERE quest_id=? ORDER BY step", (qr["id"],))
            quests.append(qr)
        out["quests"] = quests
        out["summary"] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
        return out
    finally:
        db.close()


class Zone(BaseModel):
    name: str
    description: str = ""


class CellSpec(BaseModel):
    x: int
    y: int
    region: str
    terrain: str = ""
    cell_type: str = ""
    zones: list[Zone] = []
    edges: list[list[str]] = []       # pairs of zone names (walkable)
    blocked: list[list[str]] = []     # pairs of zone names (blocked)
    entry: str | None = None          # zone name the player enters
    events: list[str] = []
    notes: str = ""
    design_name: str = ""             # optional spec-file name


def _validate(spec: CellSpec):
    if not (X0 <= spec.x <= X1 and Y0 <= spec.y <= Y1):
        raise HTTPException(400, f"coordinates out of range (-22..22): {spec.x},{spec.y}")
    if not spec.region:
        raise HTTPException(400, "region is required")
    names = [z.name.strip() for z in spec.zones]
    if any(not n for n in names):
        raise HTTPException(400, "zone names cannot be empty")
    if len(set(names)) != len(names):
        raise HTTPException(400, "duplicate zone name")
    if len(names) > 3:
        raise HTTPException(400, "at most 3 zones per cell")
    for pair in list(spec.edges) + list(spec.blocked):
        if len(pair) != 2 or pair[0] not in names or pair[1] not in names:
            raise HTTPException(400, f"edge references unknown zone: {pair}")
    if spec.entry and spec.entry not in names:
        raise HTTPException(400, f"entry zone unknown: {spec.entry}")


def _build_layout(names, entry, edges, blocked):
    """Mermaid graph LR from the zone graph. Entry edge first; every zone is
    reachable from the entry zone (chain fallback keeps the graph connected)."""
    def node(i):
        return f"{chr(65 + i)}[{names[i]}]"

    idx = {n: i for i, n in enumerate(names)}
    lines = ["graph LR"]
    if entry:
        lines.append(f"  player enters --> {node(idx[entry])}")
    else:
        lines.append(f"  player enters --> {node(0)}")

    emitted = set()
    for a, b in edges:
        i, j = idx[a], idx[b]
        key = tuple(sorted((i, j)))
        if key in emitted:
            continue
        emitted.add(key)
        lines.append(f"  {node(i)} --> {node(j)}")
    for a, b in blocked:
        i, j = idx[a], idx[b]
        key = tuple(sorted((i, j)))
        if key in emitted:
            continue
        emitted.add(key)
        lines.append(f"  {node(i)} -X-> {node(j)}")

    # connectivity: attach any zone not yet touched by an edge to the entry
    # zone (or zone A) so the chart is never disconnected
    if names:
        anchor = idx.get(entry, 0)
        touched = {anchor}
        for key in emitted:
            touched.update(key)
        for i, n in enumerate(names):
            if i not in touched and i != idx.get(entry, -1):
                lines.append(f"  {node(anchor)} --> {node(i)}")
                emitted.add(tuple(sorted((anchor, i))))
    return "\n".join(lines)


def _zone_descriptions(zones):
    return {z.name.strip(): z.description.strip() for z in zones if z.description.strip()}


@app.post("/api/cell")
def save_cell(spec: CellSpec):
    _validate(spec)
    db = connect()
    try:
        region_ok = db.execute("SELECT 1 FROM regions WHERE name=?",
                               (spec.region,)).fetchone()
        if not region_ok:
            raise HTTPException(400, f"unknown region: {spec.region}")

        has_zones = bool(spec.zones)
        layout = (_build_layout([z.name.strip() for z in spec.zones],
                                spec.entry.strip() if spec.entry else None,
                                spec.edges, spec.blocked)
                  if has_zones else None)
        zdesc = _zone_descriptions(spec.zones) if has_zones else None
        zdesc_json = json.dumps(zdesc) if zdesc else None

        # entities pinned to zones would dangle if zones changed; flag it
        old = _cell_row(db, spec.x, spec.y)
        warned_zones = []
        if old and old.get("layout"):
            try:
                old_names = set(re.findall(r"\[([^\]]+)\]", old["layout"] or ""))
            except Exception:
                old_names = set()
            new_names = {z.name.strip() for z in spec.zones}
            if old_names != new_names:
                # only npcs carry x,y; the rest carry cell ("x,y")
                pos = {"npcs": "x=? AND y=?", "plants": "cell=?",
                       "critters": "cell=?", "monsters": "cell=?"}
                for tbl, where in pos.items():
                    try:
                        params = (spec.x, spec.y) if "x=?" in where else (f"{spec.x},{spec.y}",)
                        n = db.execute(
                            f"SELECT COUNT(*) FROM {tbl} WHERE {where} "
                            "AND location_in_cell IS NOT NULL", params
                        ).fetchone()[0]
                    except sqlite3.Error:
                        continue  # a warning check must never block a save
                    if n:
                        warned_zones.append(
                            f"{n} {tbl[:-1] if tbl != 'monsters' else 'monster'} rows "
                            f"at this cell carry location_in_cell")

        db.execute(
            "INSERT OR REPLACE INTO cells (x, y, region, terrain, cell_type, "
            "discovered, seen, layout, zone_descriptions) VALUES (?,?,?,?,?,?,?,?,?)",
            (spec.x, spec.y, spec.region, spec.terrain.strip() or None,
             spec.cell_type.strip() or None,
             old["discovered"] if old else 0,
             old["seen"] if old else 0,
             layout, zdesc_json))
        db.commit()

        # mirror as a design spec file
        name = re.sub(r"[^A-Za-z0-9_\-]", "_", spec.design_name.strip()) \
            or f"cell_{spec.x}_{spec.y}"
        DESIGN_DIR.mkdir(parents=True, exist_ok=True)
        spec_path = DESIGN_DIR / f"{name}.json"
        payload = {
            "cell": {"x": spec.x, "y": spec.y, "region": spec.region,
                     "terrain": spec.terrain.strip(), "cell_type": spec.cell_type.strip()},
            "layout": layout,
            "zone_descriptions": zdesc,
            "events": spec.events,
            "notes": {"neighbors": None, "notes": spec.notes.strip() or None},
            "designed_on": __import__("datetime").date.today().isoformat(),
        }
        spec_path.write_text(json.dumps(payload, indent=2))

        return {"ok": True, "cell": _cell_row(db, spec.x, spec.y),
                "spec": str(spec_path), "warnings": warned_zones}
    finally:
        db.close()


@app.delete("/api/cell/{x}/{y}")
def clear_cell(x: int, y: int):
    """Reset a cell to an unplanned empty row (region kept, everything else cleared)."""
    if not (X0 <= x <= X1 and Y0 <= y <= Y1):
        raise HTTPException(400, "coordinates out of range")
    db = connect()
    try:
        row = _cell_row(db, x, y)
        if not row:
            raise HTTPException(404, "no such cell")
        db.execute("UPDATE cells SET terrain=NULL, cell_type=NULL, layout=NULL, "
                   "zone_descriptions=NULL WHERE x=? AND y=?", (x, y))
        db.commit()
        return {"ok": True, "cell": _cell_row(db, x, y)}
    finally:
        db.close()


if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    print(f"Cell Designer — http://localhost:{port}")
    host = os.environ.get("DESIGNER_HOST", "0.0.0.0")
    uvicorn.run(app, host=host, port=port, log_level="warning")
