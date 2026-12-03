#!/usr/bin/env python3
"""question_tree.py — the DM's deterministic question-tree turn.

Three question sheets per action turn (two on pure-narration turns):

  SET 1            a fixed 10-question sheet: yes/no per category with exact
                   names (npc, critter, plant, move, combat, building, item,
                   time, quest) plus Q10 — a SECOND, separate action, which is
                   merged into that category's answer so the rest of the
                   pipeline sees a normal multi-name intent. The cell table
                   prints location_in_cell for every entity so the presence
                   and range questions can be answered.
  SET 2            keyed routing fields for every category that fired in
                   Set 1 (interaction type, exact names, move names, chase
                   pair). Names here are confirmations: one that does not
                   resolve falls back to the Set 1 answer. Skipped entirely
                   on pure narration turns.
  SET 3            execution fields for the PRIMARY pathway only: gate yes/no
                   calls (an explicit no is a fizzle: the tool does not run),
                   branch judgments, few-word details. Co-firing pathways
                   without their own gate get no free pass — they fizzle with
                   an in-fiction beat instead of acting.
  ROUTE            pathways fire from the answered questions. Range gate: an
                   npc target must exact-match the DB AND be on the same-area
                   range list; monster/critter/plant targets must exact-match
                   the DB. A miss on either routes to CLARIFY, never a guess.
  EXECUTE          engine functions activate deterministically in a fixed
                   order; multi-target pathways (combat, harvest, tame,
                   talk) loop over every named target. The engine resolves
                   chase speed from stats for ANY chaser and chasee pair
                   (critters are never caught — a faster chaser corners them;
                   attacking a critter is a fiction beat — it always escapes
                   harm), trade direction from item holders, fight_or_flight
                   after attacks, and in-cell flight to a far zone.
  WRITE            the narrator gets CORE_PROMPT, the scene chunks for every
                   yes-pathway (full rows), the cell's mermaid layout, the
                   player's choreography line, and an ordered list of what
                   happened. One story reaction per actor; no rehashing.

Up to four model calls per action turn. The world is fully pregenerated — its
edges are hard: a move into a missing cell is narrated as the edge of the
mapped world, nothing is ever built on the fly. All state changes happen in
code, through engine.py — the model never writes an argument it was not asked
for.

Failure policy: each stage gets exactly one retry with the parse error
appended; after that StageFailed is raised and run_turn.py reports it.
"""

import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import context
import engine
import llm                # the one shared client

CORE_PROMPT = (HERE / "prompts" / "dm_core.txt").read_text()
RECENT_TURNS = 5          # turns of verbatim history fed to R1 and the writer

class StageFailed(Exception):
    """A stage's output was unparseable after one retry."""


# --- snapshot: everything rendering and routing need, read once ---------------

def _fetch_first_row(db, query, params=()):
    cur = db.execute(query, params)
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _list_cell_rows(db, table, key):
    col = "holder" if table in engine.HOLDABLE_TABLES else "cell"
    cur = db.execute(f"SELECT * FROM {table} WHERE {col}=? ORDER BY name", (key,))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def take_snapshot(db):
    """One read of player + cell state, used by prompts and routing."""
    player = _fetch_first_row(db, "SELECT * FROM npcs WHERE is_player=1")
    if player is None:
        raise StageFailed("no player row found (npcs.is_player=1)")
    x, y = player["x"], player["y"]
    key = f"{x},{y}"
    cell = _fetch_first_row(db, "SELECT * FROM cells WHERE x=? AND y=?", (x, y))
    if cell is None:
        raise StageFailed(f"no cell row at ({x},{y})")
    npcs = [dict(zip([d[0] for d in db.execute("SELECT * FROM npcs").description], r))
            for r in db.execute("SELECT * FROM npcs WHERE x=? AND y=? ORDER BY name", (x, y))]
    others = [n for n in npcs if not n.get("is_player")]
    return {
        "player": player, "x": x, "y": y, "key": key, "cell": cell,
        "npcs": npcs, "others": others,
        "buildings": _list_cell_rows(db, "buildings", key),
        "monsters": _list_cell_rows(db, "monsters", key),
        "critters": _list_cell_rows(db, "critters", key),
        "plants": _list_cell_rows(db, "plants", key),
        "clutter": _list_cell_rows(db, "ground_clutter", key),
        "floor": [r for t in engine.HOLDABLE_TABLES
                  for r in _list_cell_rows(db, t, key)],
    }


def _move_target(db, snap, tokens):
    """R1 move answer -> (x, y) of the adjacent target cell, or None.

    Accepts the coordinates as printed in the neighbors lines ("0,2") or a
    direction letter ("N"). Coordinates must be exactly one step away."""
    if not tokens:
        return None
    t = str(tokens[0]).strip().upper()
    dirs = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0),
            "NORTH": (0, 1), "SOUTH": (0, -1), "EAST": (1, 0), "WEST": (-1, 0)}
    if t in dirs:
        dx, dy = dirs[t]
        return (snap["x"] + dx, snap["y"] + dy)
    m = re.match(r"(-?\d+)\s*,\s*(-?\d+)", t)
    if m:
        x, y = int(m.group(1)), int(m.group(2))
        if abs(x - snap["x"]) + abs(y - snap["y"]) == 1:
            return (x, y)
    return None


def _move_target_block(db, x, y):
    """Slim scene block for the cell the player is moving into — fed to R2
    so the move gate judges a concrete cell, not a direction."""
    c = _fetch_first_row(db, "SELECT * FROM cells WHERE x=? AND y=?", (x, y))
    if c is None:
        return f"({x},{y}): WORLD EDGE — no cell exists there."
    key = f"{x},{y}"
    out = [f"Cell ({key}) — {c.get('region')}, {c.get('terrain')}"]
    npcs = db.execute("SELECT name, role FROM npcs WHERE x=? AND y=? AND is_player=0",
                      (x, y)).fetchall()
    if npcs:
        out.append("npcs: " + "; ".join(f"{n} ({r})" if r else n for n, r in npcs))
    for label, table in (("buildings", "buildings"), ("monsters", "monsters"),
                          ("critters", "critters"), ("plants", "plants")):
        rows = [r[0] for r in db.execute(f"SELECT name FROM {table} WHERE cell=?", (key,))]
        out.append(f"{label}: " + ("; ".join(rows) if rows else "(none)"))
    floor = [r[0] for t in engine.HOLDABLE_TABLES
             for r in db.execute(f"SELECT name FROM {t} WHERE holder=?", (key,))]
    out.append("floor: " + ("; ".join(floor) if floor else "(none)"))
    return "\n".join(out)


def _inspect_block(db, name):
    """Render the inspected entity's row as a short block for the narrator."""
    for t in ("critters", "plants", "buildings", "ground_clutter", "npcs", "monsters"):
        row = engine._get_row_by_name(db, t, name)
        if row is not None:
            bits = [f"{name} ({t[:-1]})"]
            for f in ("description", "location_in_cell"):
                if row.get(f):
                    bits.append(str(row[f]))
            if t == "plants":
                bits.append("ready to harvest" if row.get("harvest_ready")
                            else f"on cooldown ({row.get('current_cooldown') or 0} turns)")
            if t == "critters":
                bits.append("tamed companion" if row.get("tamed")
                            else ("tameable" if row.get("tameable") else "not tameable"))
            return "\n".join(bits)
    table, row = engine._find_item(db, name)
    if row is not None:
        return f"{name} ({table}): {row.get('description') or ''} (value {row.get('value')} gold)"
    return f"{name} — no details on file."


def _edge_target_block(db, snap, name):
    """When an attack target resolves to a monster/critter in an ADJACENT
    cell, render it for R2 — the scene table only shows the current cell,
    so without this the model adjudicates attacks on things it cannot see.
    Returns a short block string, or None when the target is in-scene."""
    key = snap["key"]
    for table, extra in (("monsters", "max_hp, current_hp"), ("critters", "tameable")):
        row = _fetch_first_row(db, f"SELECT name, cell, location_in_cell, {extra} FROM {table} WHERE name=?",
                        (name,))
        if row is None:
            continue
        if row.get("cell") == key:
            return None
        c = _fetch_first_row(db, "SELECT * FROM cells WHERE x=? AND y=?",
                      tuple(int(v) for v in (row.get("cell") or "0,0").split(",")))
        bits = [f"{name} ({table[:-1]}"]
        if "current_hp" in row:
            bits.append(f", {row.get('current_hp')}/{row.get('max_hp')} hp")
        if row.get("tameable"):
            bits.append(", tameable")
        bits.append(f") at {row.get('location_in_cell') or 'the cell'}")
        terrain = f"{c.get('terrain')}" if c else "an unmapped area"
        return (f"The named target is NOT in the player's cell — it is in the adjacent "
                f"cell {row.get('cell')} ({terrain}), across the boundary:\n" + "".join(bits))
    return None


# --- R1 sheet: fixed 23 questions ------------------------------------------------
# Per-nature granularity lives in R1 (owner call — keeps exactly two rounds).
# Answer contract: one line of id:value pairs, comma-separated between
# questions; multiple names inside ONE answer are semicolon-separated
# ("7:y;Bram;Old Fen"); y/n for yes/no; blank = not applicable; no commas
# inside any value.

def _build_cell_table_light(db, s):
    """Light cell context for R1 routing. Names + roles only — enough to
    identify who/what is present and route the player's action."""
    c = s["cell"]
    out = [f"Cell ({s['key']}) — {c.get('region')}, {c.get('terrain')}"]

    # In-cell layout (mermaid) — areas and how they connect
    if c.get("layout"):
        out.append("\n## Cell Layout (mermaid)\n" + str(c["layout"]))

    # Quest steps (highest priority)
    qsteps = [dict(zip([d[0] for d in db.execute("SELECT * FROM quest_steps").description], r))
              for r in db.execute("SELECT * FROM quest_steps WHERE cell=? AND completed=0 ORDER BY quest, step", (s['key'],))]
    if qsteps:
        out.append("\n## Quest Steps")
        for q in qsteps:
            out.append(f"- {q['quest']} step {q['step']}: {q['prompt']}")

    # Monsters (high priority — threat)
    if s["monsters"]:
        out.append("\n## Monsters")
        for m in s["monsters"]:
            agi = f" (agi {m['agility']})" if m.get("agility") is not None else ""
            out.append(f"- {m['name']}{agi} — {m.get('location_in_cell') or 'the cell'}")

    # NPCs (light: name + role only; unknown NPCs shown without name)
    npcs_light = [r for r in s["npcs"] if not r.get("is_player")]
    if npcs_light:
        out.append("\n## NPCs")
        for n in npcs_light:
            role = "hostile" if n.get("is_hostile") else (n.get("role") or "npc")
            loc = n.get('location_in_cell') or 'the cell'
            if n.get("known"):
                out.append(f"- {n['name']} ({role}) — {loc}")
            else:
                out.append(f"- An unknown {role} — {loc}")

    # Critters
    if s["critters"]:
        out.append("\n## Critters")
        for cr in s["critters"]:
            tags = []

            if cr.get("tameable"): tags.append("tameable")
            tag_str = f" ({', '.join(tags)})" if tags else ""
            out.append(f"- {cr['name']}{tag_str} — {cr.get('location_in_cell') or 'the cell'}")

    # Plants
    if s["plants"]:
        out.append("\n## Plants")
        for p in s["plants"]:
            state = "ready" if p.get("harvest_ready") else f"cooldown {p.get('current_cooldown')}"
            out.append(f"- {p['name']} ({state}) — {p.get('location_in_cell') or 'the cell'}")

    # Buildings
    if s["buildings"]:
        out.append("\n## Buildings")
        for b in s["buildings"]:
            out.append(f"- {b['name']} — {b.get('location_in_cell') or 'the cell'}")

    # Floor items
    if s["floor"]:
        out.append("\n## Floor Items")
        out.append(", ".join(r["name"] for r in s["floor"]))

    # Adjacent cells
    out.append("\n## Adjacent Cells")
    for label, nx, ny in [("north", s["x"], s["y"] + 1), ("south", s["x"], s["y"] - 1),
                          ("east", s["x"] + 1, s["y"]), ("west", s["x"] - 1, s["y"])]:
        n = _fetch_first_row(db, "SELECT * FROM cells WHERE x=? AND y=?", (nx, ny))
        if n is None:
            out.append(f"- {label} ({nx},{ny}): WORLD EDGE")
            continue
        desc = f"{n.get('region')}, {n.get('terrain')}"
        bits = []
        for rows in (db.execute("SELECT name FROM buildings WHERE cell=? ORDER BY name LIMIT 3", (f"{nx},{ny}",)),
                     db.execute("SELECT name FROM npcs WHERE x=? AND y=? AND is_player=0 ORDER BY name LIMIT 4",
                                (nx, ny)),
                     db.execute("SELECT name FROM critters WHERE cell=? ORDER BY name LIMIT 3", (f"{nx},{ny}",))):
            names = [r[0] for r in rows]
            if names:
                bits.append(", ".join(names))
        if bits:
            desc += " — " + "; ".join(bits)
        out.append(f"- {label} ({nx},{ny}): {desc}")

    return "\n".join(out)


def _build_cell_table_full(db, s, focus_names=None):
    """Full cell context for R2. Light base + detailed profiles for focused NPCs."""
    out = [_build_cell_table_light(db, s)]

    if focus_names:
        out.append("\n## Focus NPC Details")
        for name in focus_names:
            row = engine._get_row_by_name(db, "npcs", name)
            if row is None:
                continue
            r = dict(row) if not isinstance(row, dict) else row
            lines = [f"### {name}"]
            lines.append(f"- Role: {r.get('role') or 'none'}")
            lines.append(f"- Location: {r.get('location_in_cell') or 'the cell'}")
            lines.append(f"- Appearance: {r.get('description') or 'unknown'}")
            lines.append(f"- Personality: {r.get('personality') or 'unknown'}")
            lines.append(f"- Currently: {r.get('idle_state') or 'idle'}")
            # Equipment
            gear = []
            if r.get("equipped_weapon"): gear.append(f"weapon: {r['equipped_weapon']}")
            for slot in ("armor_head","armor_chest","armor_shoulders","armor_arms","armor_hands","armor_legs","armor_feet"):
                if r.get(slot): gear.append(f"{slot.replace('armor_','')}: {r[slot]}")
            if gear:
                lines.append(f"- Gear: {', '.join(gear)}")
            # Held items (shop stock)
            held = []
            for t in ("items", "weapons", "armor", "crafting_materials"):
                for h in db.execute(f"SELECT name FROM {t} WHERE holder=?", (name,)):
                    held.append(h[0])
            if held:
                lines.append(f"- Holding: {', '.join(held)}")
            out.append("\n".join(lines))

    return "\n".join(out)



def _build_player_line(db, s):
    p = s["player"]
    armor = "yes" if any(p.get(c) for c in ("armor_head", "armor_chest", "armor_shoulders",
                                            "armor_arms", "armor_hands", "armor_legs", "armor_feet")) else "no"
    # carrying = everything the item rows say is in the player's keeping
    inv = []
    for t in engine.HOLDABLE_TABLES:
        inv += [r[0] for r in db.execute(f"SELECT name FROM {t} WHERE holder=?", (p["name"],))]
    moves = ", ".join(json.loads(p.get("attack_moves") or "[]")) or "none"
    spells = ", ".join(json.loads(p.get("spells_known") or "[]")) or "none"
    return (f"YOU ({p['name']}) — HP {p.get('current_hp')}, MP {p.get('current_mp')}, gold {p.get('gold')}, "
            f"agility {p.get('agility')}, weapon {p.get('equipped_weapon') or 'none'}, armor {armor}, "
            f"moves: {moves}, spells: {spells}, carrying: {', '.join(inv) or 'none'}")


def parse_pairs(text, n):
    """Round reply -> {number: value string}. Missing ids and 'none' = blank.

    Handles both numbered format (1:val,2:val) and bare values (val1 val2 val3)
    when the model drops the number prefixes."""
    text = re.sub(r"[;\n](?=\d+\s*:)" , ", ", text)
    pairs = dict((int(k), v) for k, v in re.findall(r"(\d+)\s*:\s*([^,]*)", text))
    # Fallback: if no numbered pairs found, split bare values
    if not pairs:
        # Try comma, then semicolon, then space-separated
        raw = text.strip().strip('"')
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if len(parts) < n:
            parts = [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]
        if len(parts) < n:
            parts = [p.strip() for p in raw.split() if p.strip()]
        for i, v in enumerate(parts[:n], 1):
            pairs[i] = v
    out = {}
    for i in range(1, n + 1):
        v = (pairs.get(i, "") or "").strip().strip('"').rstrip(".")
        out[i] = "" if v.lower() == "none" else v
    return out


def _parse_yes_no(value):
    """Three-state y/n read: y/1/yes -> True, n/0/no -> False, else None."""
    v = str(value or "").strip().lower()
    if v in ("y", "1", "yes"):
        return True
    if v in ("n", "0", "no"):
        return False
    return None


def _parse_gate_answer(value):
    """Gate read with inline reason: 'n;why it fizzles' -> (False, 'why...').

    The R2 gate fields ask the model to append a few words after a
    semicolon whenever it answers n — DEBUG: so every veto is explained."""
    v = str(value or "").strip()
    if not v:
        return None, ""
    parts = re.split(r"[;\n]", v, maxsplit=1)
    first = parts[0].strip().lower()
    reason = parts[1].strip() if len(parts) > 1 else ""
    # The small model drops the semicolon: "n not in range" means
    # "n;not in range". A bare y/n followed by a space decides; anything
    # else (e.g. a whole sentence starting with 'no'/'now') stays unadjudicated.
    m = re.match(r"^([yn])\s+(.*)$", first)
    if m:
        return (m.group(1) == "y"), (reason or m.group(2).strip())
    if first in ("y", "1", "yes"):
        return True, reason
    if first in ("n", "0", "no"):
        return False, reason
    return None, reason


def _normalize_yes_no_prefix(value):
    """The model sometimes writes 'y:Name' instead of 'y;Name' — normalize."""
    v = str(value or "").strip()
    return re.sub(r"^[yn]:", lambda m: m.group(0)[0] + ";", v, flags=re.I)


def _parse_affirmation(value):
    """R1 question read: the first token decides — 'y;Bram' -> True, 'n' ->
    False. Pure y/n answers work the same way."""
    v = _normalize_yes_no_prefix(value).strip()
    if not v:
        return None
    first = re.split(r"[;\n]", v)[0].strip().lower()
    if first in ("y", "1", "yes"):
        return True
    if first in ("n", "0", "no"):
        return False
    return None


def _extract_names(value):
    """'y;Bram;Old Fen' -> ['Bram', 'Old Fen']; leading y/n dropped."""
    parts = [p.strip().strip('"') for p in _normalize_yes_no_prefix(value).split(";")]
    if parts and parts[0].lower() in ("y", "n", "yes", "no", "1", "0"):
        parts = parts[1:]
    return [p for p in parts if p and p.lower() != "none"]


def _parse_name_pairs(value):
    """Q npc-npc value -> list of (name1, name2) pairs from NAME - NAME lines."""
    v = str(value or "").strip()
    parts = re.split(r"[\n;]", v)
    if parts and parts[0].strip().lower() in ("y", "n", "yes", "no", "1", "0"):
        parts = parts[1:]
    out = []
    for p in parts:
        p = p.strip()
        if " - " in p:
            a, b = (s.strip() for s in p.split(" - ", 1))
            if a and b and " - " not in b:
                out.append((a, b))
    return out


def _classify_item_action(prose, row, table, player_row, snap):
    """Item answer prose (+ Set 2 action hint) -> one deterministic item beat:
    'PICKUP' / 'EQUIP' / 'CONSUME' / 'DROPOFF', or None when the intent is
    ambiguous — the writer narrates it from the prose instead."""
    p = re.sub(r"\s+", " ", str(prose or "").lower())

    def mentions(words):
        return re.search(r"\b(" + "|".join(words) + r")\b", p) is not None

    name = row.get("name")
    holder = row.get("holder")
    on_floor = holder == snap["key"]
    player_holds = holder == (player_row or {}).get("name")
    wearable = table in ("weapons", "armor", "items")   # items = jewelry
    equipped = any((player_row or {}).get(c) == name for c in engine.SLOT_COLUMNS)

    if on_floor:
        if mentions(("equip", "wear", "put on", "don")) and wearable:
            return "EQUIP"
        if mentions(("eat", "drink", "use", "quaff", "consume", "swallow")):
            return "CONSUME"
        return "PICKUP"
    if player_holds:
        if mentions(("drop", "put down", "set down", "leave", "doff", "take off", "unequip")):
            return "DROPOFF"
        if mentions(("eat", "drink", "use", "quaff", "consume", "swallow")):
            return "CONSUME"
        if mentions(("equip", "wear", "put on", "don")) and wearable and not equipped:
            return "EQUIP"
    return None


def _build_npc_action_calls(db, val):
    """'Name - action' lines -> engine.npc_action calls, one per named npc.
    Lines that do not resolve to an npc are dropped — those beats stay
    narration for the writer."""
    out = []
    for line in re.split(r"[\n;]", str(val or "")):
        if " - " not in line:
            continue
        name, action = (s.strip() for s in line.split(" - ", 1))
        if not name or not action:
            continue
        if engine._get_row_by_name(db, "npcs", name) is not None:
            out.append({"fn": engine.npc_action,
                        "args": {"name": name, "action": action}})
    return out


def resolve_name(db, kind, value):
    """Resolve a name-kind answer to its row. Returns (ok, row_or_None)."""
    if not value:
        return False, None
    table = {"npc": "npcs", "building": "buildings", "spell": "spells",
             "move": "attack_moves", "plant": "plants"}.get(kind)
    if table:
        row = engine._get_row_by_name(db, table, value)
        return row is not None, row
    if kind == "item":
        table, row = engine._find_item(db, value)
        return row is not None, row
    if kind == "critter":
        row = engine._get_row_by_name(db, "critters", value)
        return row is not None, row
    if kind == "any-entity":
        for t in ("npcs", "monsters", "critters", "buildings"):
            row = engine._get_row_by_name(db, t, value)
            if row is not None:
                return True, row
        return False, None
    return True, None


def parse_chase_pair(value):
    """'y;Matthias - Gutter Cat' -> ('Matthias', 'Gutter Cat')."""
    v = str(value or "").strip()
    parts = [p.strip() for p in re.split(r"[\n;]", v)]
    if parts and parts[0].lower() in ("y", "n", "yes", "no", "1", "0"):
        parts = parts[1:]
    for p in parts:
        if " - " in p:
            a, b = (s.strip() for s in p.split(" - ", 1))
            if a and b:
                return a, b
        elif "-" in p:   # lenient fallback: the model sometimes drops the spaces
            a, b = (s.strip() for s in p.split("-", 1))
            if a and b:
                return a, b
    if len(parts) == 2:  # last resort: two bare names, no separator at all
        return parts[0], parts[1]
    return None, None


def _get_agility(db, name):
    """Chase speed for any entity: npcs use effective agility (base +
    equipment enchantments + speed bonuses); monsters use their basal
    agility column; critters carry no stats — None. Unknown names: None."""
    row = engine._get_row_by_name(db, "npcs", name)
    if row is not None:
        return ((engine._get_effective_stat(db, row, "agility") or 0)
                + engine._get_speed_bonus(db, row))
    row = engine._get_row_by_name(db, "monsters", name)
    if row is not None:
        return row.get("agility") or 0
    row = engine._get_row_by_name(db, "critters", name)
    if row is not None:
        return None
    return None


def chase_outcome(db, snap, chaser, chasee):
    """General speed comparison from stats — any chaser and chasee pair.
    Returns (token, text) where token is CAUGHT / LOST / GAINING, or
    (None, None) when a party has no agility to compare."""
    c_agi, e_agi = _get_agility(db, chaser), _get_agility(db, chasee)
    if c_agi is None or e_agi is None:
        return None, None
    if c_agi > e_agi:
        return "CAUGHT", f"CHASE CAUGHT — {chaser} catches up to {chasee}."
    if c_agi < e_agi:
        return "LOST", f"CHASE LOST — {chasee} pulls away; {chaser} cannot keep up."
    return "GAINING", f"CHASE GAINING — {chaser} is gaining on {chasee}, closing the gap."


FLED_ZONE = "the far side of the cell"


# =============================================================================
# SET 1 — Scene Categorization
# =============================================================================

SET1_QUESTIONS = [
    ("npc",        "Is the player interacting with an NPC? (y/n; exact name)"),
    ("critter",    "Is the player interacting with a critter? (y/n; exact name)"),
    ("plant",      "Is the player harvesting from or interacting with a plant? (y/n; exact name)"),
    ("move",       "Is the player moving to another cell? (y/n; direction N/S/E/W)"),
    ("combat",     "Is the player attacking or in combat? (y/n; target name)"),
    ("building",   "Is the player entering or leaving a building? (y/n; exact name)"),
    ("item",       "Is the player picking up, dropping, using, equipping, or unequipping an item (weapon, armor, or other)? (y/n)"),
    ("time",       "Is the player resting, waiting, or letting time pass? (y/n)"),
    ("quest",      "Is the player completing a quest step? (y/n; exact quest name; step number)"),
    ("second",     "Is the player attempting a SECOND, separate action alongside the main one? (y/n; category; exact name) — category must be one of: npc, critter, plant, combat, building, item"),
]


def _recent_turns_block(db, limit=5):
    """Last N turns from turn_history for continuity context."""
    rows = db.execute(
        "SELECT player_input, narration FROM turn_history ORDER BY id DESC LIMIT ?",
        (limit,)).fetchall()
    if not rows:
        return "(no previous turns)"
    lines = []
    for pinput, narr in reversed(rows):
        if pinput:
            lines.append(f"PLAYER: {pinput}")
        if narr:
            lines.append(f"DM: {narr}")
    return "\n".join(lines)


def build_set1_prompt(db, snap, player_input):
    """Set 1: light context + simple categorization questions."""
    lines = [
        "You are a dungeon master's assistant. Read the scene and the player's input, "
        "then answer each numbered question. Give y or n; exact names from the scene; "
        "separate multiple names with semicolons. No commas inside answers. "
        "CONVERSATION CONTINUITY: If an NPC spoke to the player in the previous turn "
        "(check LAST TURNS) and the player's input is a response to that NPC, "
        "it IS interacting with that NPC. "
        "MULTI-ACTION: If the player's input clearly contains two distinct intents "
        "(e.g. 'I strike X and pick up Y'), answer y to BOTH the matching category "
        "question AND #10, putting the SECOND intent (category; exact name) in #10. "
        "Never put move, time, or quest in #10 — one step, one rest, one quest thread per turn.",
        "",
        "## Recent Turns",
        _recent_turns_block(db), "",
        "## Player",
        _build_player_line(db, snap), "",
        "## Scene",
        _build_cell_table_light(db, snap), "",
        f"## Player Input\n{player_input}", "",
    ]
    lines.append("QUESTIONS:")
    for i, (_key, text) in enumerate(SET1_QUESTIONS, 1):
        lines.append(f"{i}: {text}")
    n = len(SET1_QUESTIONS)
    lines.append(f"\nOUTPUT — one line of comma-separated pairs covering EVERY number 1-{n}, e.g. 1:y;Aldric,2:,3:,. Nothing else.")
    return "\n".join(lines), n


# =============================================================================
# SET 2 — Per-Category Routing
# =============================================================================

def build_set2_prompt(db, snap, player_input, s1):
    """Set 2: focused routing questions for categories that fired in Set 1.
    Returns (prompt, n_fields) or (None, 0) if no categories fired."""
    # Determine which categories are active
    active = []
    for key, _t in SET1_QUESTIONS:
        val = str(s1.get(key, "")).strip()
        if val.lower().startswith("y"):
            active.append(key)

    if not active:
        return None, []

    fields = []   # (key, text) — keyed so mixed-category sheets never shift positions
    def q(key, text):
        fields.append((key, text))

    # NPC routing
    if "npc" in active:
        who = _extract_names(str(s1.get("npc", "")))
        name = who[0] if who else "the npc"
        q("npc.type", f"What type of NPC interaction? (talk / trade / threaten / de-escalate / inspect)")
        q("npc.name", f"Which NPC exactly? (exact name from scene; expected: {name})")
        q("npc.quest", "Is this interaction quest-related? (y/n; quest name; step number)")

    # Critter routing
    if "critter" in active:
        who = _extract_names(str(s1.get("critter", "")))
        name = who[0] if who else "the critter"
        q("cri.action", f"What action with the critter? (tame / inspect)")
        q("cri.name", f"Which critter exactly? (exact name; expected: {name})")

    # Plant routing
    if "plant" in active:
        who = _extract_names(str(s1.get("plant", "")))
        name = who[0] if who else "the plant"
        q("pl.action", f"What action with the plant? (harvest / inspect)")
        q("pl.name", f"Which plant exactly? (exact name; expected: {name})")

    # Movement routing
    if "move" in active:
        q("move.dir", "Confirm direction. (N / S / E / W)")
        q("move.chase", "Is anyone chasing anyone? (y/n; chaser - chasee)")

    # Combat routing
    if "combat" in active:
        who = _extract_names(str(s1.get("combat", "")))
        name = who[0] if who else "the target"
        q("combat.kind", f"Melee attack or spell? (melee / spell)")
        q("combat.move", f"Which specific move or spell? (exact name; if unsure write: first)")
        q("combat.target", f"Confirm target. (exact name; expected: {name})")

    # Building routing
    if "building" in active:
        who = _extract_names(str(s1.get("building", "")))
        name = who[0] if who else "the building"
        q("bld.action", "Entering or leaving? (enter / leave)")
        q("bld.name", f"Which building exactly? (exact name; expected: {name})")

    # Item routing
    if "item" in active:
        q("item.action", "What item action? (pick-up / drop / use / equip / unequip)")
        q("item.name", "Which item(s) exactly? (exact name(s); weapons, armor, or other; separate with semilcolons")

    # Time routing
    if "time" in active:
        q("time.howlong", "Roughly how long? (one phrase)")

    # Quest routing
    if "quest" in active:
        val = str(s1.get("quest", ""))
        parts = [p.strip() for p in val.split(";")]
        qname = parts[1] if len(parts) > 1 else ""
        snum = parts[2] if len(parts) > 2 else "0"
        if len(parts) <= 2 and " step " in qname:
            qname, snum = qname.rsplit(" step ", 1)
        q("quest.confirm", f"Confirm quest and step. (quest name; step number; expected: {qname} step {snum})")
        q("quest.how", "How exactly does the player complete this step? (a few words)")
        q("quest.supported", "Does the scene support that this step is genuinely done — right action, right place? (y/n)")

    if not fields:
        return None, []

    lines = [
        "You are a dungeon master's assistant. Answer each numbered question based on the scene and player input. "
        "Exact names from the scene. No commas inside answers.",
        "",
        "## Scene",
        _build_cell_table_light(db, snap), "",
        f"## Player Input\n{player_input}", "",
        "## Set 1 Answers",
    ]
    for key, _t in SET1_QUESTIONS:
        val = str(s1.get(key, "")).strip()
        if val.lower().startswith("y"):
            lines.append(f"- {key}: {val}")
    lines.append("")
    lines.append("QUESTIONS:")
    for i, (_key, text) in enumerate(fields, 1):
        lines.append(f"{i}: {text}")
    n = len(fields)
    lines.append(f"\nOUTPUT — one line of comma-separated pairs covering EVERY number 1-{n}. Nothing else.")
    return "\n".join(lines), fields


# =============================================================================
# SET 3 — Execution Fields + Writer Context
# =============================================================================

def build_set3_fields(pathway, db, snap, s2):
    """Generate the execution field list for the resolved pathway.
    Returns list of (block, key, text) tuples."""
    fields = []
    def add(block, key, text):
        fields.append((block, key, text))

    if pathway == "TALK":
        # Get the NPC name from set2
        npc_name = _get_set_two_value(s2, "npc.name") or "the npc"
        add("TALK", "talk.response",
            f"What does {npc_name} say in reply, in their own voice and personality? "
            f"(1-2 sentences of natural dialogue reflecting their disposition; if they do not speak, write exactly: no reply)")

    elif pathway == "TRADE":
        npc_name = _get_set_two_value(s2, "npc.name") or "the npc"
        add("TRADE", "trade.item", "Which item exactly is bought or sold? (exact name)")
        add("TRADE", "trade.has-it", f"Does {npc_name} have it and want to trade it right now? (y/n)")

    elif pathway == "THREATEN":
        npc_name = _get_set_two_value(s2, "npc.name") or "the npc"
        add("THREATEN", "threaten.backs-down",
            f"Given {npc_name}'s nature and personality, will they back down? (y/n)")

    elif pathway == "DE-ESCALATE":
        npc_name = _get_set_two_value(s2, "npc.name") or "the npc"
        add("DE-ESCALATE", "deesc.stands-down",
            f"Given {npc_name}'s personality and situation, will they stand down? (y/n)")

    elif pathway == "TAME":
        cri_name = _get_set_two_value(s2, "cri.name") or "the critter"
        add("TAME", "tame.reqs", f"Does the player have what {cri_name}'s tame requirements ask for? (y/n)")
        add("TAME", "tame.how", "How are they winning its trust? (a few words)")

    elif pathway == "HARVEST":
        pl_name = _get_set_two_value(s2, "pl.name") or "the plant"
        add("HARVEST", "harvest.reach", f"Is {pl_name} in reach and safe to pick from where they stand? (y/n)")

    elif pathway == "MOVE":
        add("MOVE", "move.clear",
            "Is there any clear and obvious reason the player can't move into this cell? (y/n) — n means no such reason, so the player moves")

    elif pathway == "CHASE":
        add("CHASE", "chase.outcome", "Does the chaser catch the chasee? (y/n)")

    elif pathway == "COMBAT":
        tgt = _get_set_two_value(s2, "combat.target") or "the target"
        # Check if target is a monster/critter (AI) vs NPC
        row_mon = engine._get_row_by_name(db, "monsters", tgt)
        row_cri = engine._get_row_by_name(db, "critters", tgt)
        if row_mon is not None:
            emoves = json.loads(row_mon.get("attack_moves") or "[]")
            add("COMBAT", "enemy.move",
                f"With which of its moves does {tgt} strike? (one exact name from: {', '.join(emoves) or 'none'}; if none fits, write: first)")

    elif pathway == "BUILDING":
        b_name = _get_set_two_value(s2, "bld.name") or "the building"
        add("BUILDING", "building.open", f"Is {b_name} open and accessible right now? (y/n)")

    elif pathway == "ITEM":
        add("ITEM", "item.usable", "Is the item usable/equippable in its current condition? (y/n)")

    elif pathway == "QUEST":
        add("QUEST", "quest.confirmed",
            "Does the scene support that this step is genuinely done — right action, right place, right time? (y/n)")

    elif pathway == "TIME":
        pass  # no gate needed, duration comes from set2

    elif pathway == "INSPECT":
        add("INSPECT", "inspect.detail", "What do they find or notice? (1-2 sentences)")

    return fields


def _get_set_two_value(s2, key):
    """Get a value from the Set 2 answer dict by field key (e.g. 'npc.name')."""
    val = str(s2.get(key, "")).strip()
    return val if val else None


def build_set3_prompt(db, snap, player_input, pathway, s2, fields, focus_names=None):
    """Set 3: execution prompt with full context for the specific action.
    
    TALK uses a direct role-play frame (the model IS the character).
    Other pathways use structured form questions."""
    if pathway == "TALK" and focus_names:
        # Role-play frame: the model speaks AS the NPC
        npc_name = focus_names[0]
        row = engine._get_row_by_name(db, "npcs", npc_name)
        r = dict(row) if row is not None else {}
        lines = [
            f"You are {npc_name}. You are in your own voice. Speak naturally.",
            "",
            f"## Who You Are",
            f"- Role: {r.get('role') or 'unknown'}",
            f"- Personality: {r.get('personality') or 'unknown'}",
            f"- Appearance: {r.get('description') or 'unknown'}",
            f"- Currently doing: {r.get('idle_state') or 'idle'}",
            "",
            "## The Scene",
            _build_cell_table_light(db, snap), "",
            f"## What the Player Said\n{player_input}", "",
            "Respond in character. 1-2 sentences of plain speech. No narration, no action descriptions — just what you say.",
        ]
        return "\n".join(lines), 0  # 0 fields = raw text response, not pairs

    # Structured form for non-TALK pathways
    lines = [
        "You are a dungeon master's assistant. Answer each numbered question. "
        "Exact names from the scene. No commas inside answers.",
        "",
        "## Scene",
        _build_cell_table_full(db, snap, focus_names), "",
        f"## Player Input\n{player_input}", "",
    ]
    if fields:
        lines.append("QUESTIONS:")
        for i, (_b, key, text) in enumerate(fields, 1):
            lines.append(f"{i}: {text}")
        n = len(fields)
        lines.append(f"\nOUTPUT — one line of comma-separated pairs covering EVERY number 1-{n}. Nothing else.")
    return "\n".join(lines), len(fields)


# Every pathway the player yes'd carries its full rows into the writer's
# context, so the target of the action is described from its own data.
PATHWAY_CHUNKS = {
    "COMBAT": ["cell:npcs", "cell:monsters", "cell:critters"],   # a target may be any of these
    "DE-ESCALATE": ["cell:npcs"],
    "THREATEN": ["cell:npcs"], "TALK": ["cell:npcs"],
    "TRADE": ["cell:npcs", "cell:floor"], "BUILDING": ["cell:buildings"],
    "HARVEST": ["cell:plants"], "TAME": ["cell:critters"],
    "INSPECT": ["cell:critters", "cell:plants", "cell:clutter"],   # a target may be any of these
    "MOVE": ["cell:npcs", "cell:critters", "cell:plants", "cell:clutter"],  # arrival turns need the new cell's contents
    "ITEM": ["cell:floor", "player"], "CHASE": ["cell:npcs", "cell:monsters", "cell:critters"],
    "NPC-LIFE": ["cell:npcs"],
}


AMBIENT_ANGLES = ("light and shadow", "sounds", "weather and the sky",
                  "creatures or travelers passing by", "the time of day")


def _ambient_seed(db, snap):
    """One rotating ambient beat for no-event turns, so each one has fresh
    material to write from. Prefers the region's weather rows when they exist."""
    region = (snap.get("cell") or {}).get("region")
    rows = []
    if region:
        rows = [r[0] for r in db.execute(
            "SELECT description FROM weather WHERE region=? ORDER BY name", (region,))]
    n = db.execute("SELECT COUNT(*) FROM turn_history").fetchone()[0]
    if rows:
        return f"weather — {rows[n % len(rows)]}"
    return AMBIENT_ANGLES[n % len(AMBIENT_ANGLES)]


def build_write_prompt(db, snap, player_input, events, fired):
    lines = [CORE_PROMPT.rstrip(), ""]
    if any("WORLD EDGE" in e for e in events):
        lines += ["IMPORTANT: a WORLD EDGE result is in the list below. The player's position did"
                  " NOT change this turn. Describe only the blocked edge of the mapped world, never"
                  " a new scene.\n"]
    lines.append("=== THIS TURN'S EVENTS, IN ORDER ===")
    if not events:
        lines += ["(Nothing happened this turn.)",
                  f"AMBIENT FOCUS for this turn: {_ambient_seed(db, snap)}",
                  "Write only NEW ambient detail not present in the previous turn's description — "
                  "advance the light, sound, weather, or passing activity. Do NOT restate the "
                  "layout, exits, or objects already described."]
    for e in events:
        lines += [e, ""]
    prev = db.execute("SELECT player_input, narration FROM turn_history ORDER BY id DESC LIMIT 1").fetchone()
    if prev:
        # verbatim, so the writer plays off the established wording and
        # never restates what was already narrated
        lines += ["=== PREVIOUS TURN (verbatim — shown so you do NOT repeat it; write fresh sentences, "
                  "reusing none of these verbatim) ===", f"PLAYER: {prev[0]}", f"DM: {prev[1] or ''}", ""]
    chunks = ["player"]
    for pw in fired:
        chunks += PATHWAY_CHUNKS.get(pw, [])
    lines.append("=== CHOSEN CONTEXT ===")
    seen = set()
    for cid in chunks:
        if cid in seen:
            continue
        seen.add(cid)
        try:
            lines += [context.render_chunk(db, cid), ""]
        except KeyError:
            pass
    x, y = snap["x"], snap["y"]
    lines += ["=== SCENE (compact) ===", context.get_compact_cell_summary(db, x, y), ""]
    layout = (snap.get("cell") or {}).get("layout")
    if layout:
        lines += ["=== CELL LAYOUT (mermaid — the areas of this cell and how they connect) ===",
                  str(layout), ""]
    lines += [f"=== PLAYER INPUT ===\n{player_input}"]
    return "\n".join(lines)


# --- the turn ------------------------------------------------------------------------

# --- stage reporting (UI hook) -------------------------------------------------
# The web server sets `stage_hook` so the loading bar can show which pipeline
# stage is running. CLI leaves it None.
stage_hook = None   # callable(label: str)

_STAGE_LABELS = {
    "Set 1": "Categorizing scene...",
    "Set 2": "Getting specifics...",
    "Set 3": "Resolving the action...",
}


def _report_stage(stage):
    if stage_hook is not None:
        try:
            stage_hook(_STAGE_LABELS.get(stage, f"{stage}..."))
        except Exception:
            pass


def _call_with_retry(prompt, parser, stage):
    # non-thinking mode for every call (owner decision): thinking made the
    # model drop the numbered format — it reasoned through the questions and
    # emitted bare values only
    _report_stage(stage)
    reply = llm.generate(prompt, use_reasoning=False)
    parsed = parser(reply["text"])
    if parsed is not None:
        return parsed
    print(f"[question_tree] {stage} unparseable — retrying once", file=sys.stderr)
    retry = prompt + "\n\nYOUR PREVIOUS ATTEMPT DID NOT FOLLOW THE OUTPUT FORMAT. Reply with only the required line, nothing else."
    reply2 = llm.generate(retry, use_reasoning=False)
    parsed = parser(reply2["text"])
    if parsed is None:
        raise StageFailed(f"{stage} unparseable after retry")
    return parsed


def run_turn(player_input, db):
    """Run the 3-set DM turn. Returns narration text. Raises StageFailed."""
    snap = take_snapshot(db)
    p_name = snap["player"]["name"]

    # === SET 1 — Scene Categorization ===
    s1_prompt, s1_n = build_set1_prompt(db, snap, player_input)

    def s1_parser(text):
        p = parse_pairs(text, s1_n)
        if not any(p.get(i) for i in range(1, s1_n + 1)):
            return None
        return p

    raw_s1 = _call_with_retry(s1_prompt, s1_parser, "Set 1")
    s1 = {key: raw_s1.get(i, "") for i, (key, _t) in enumerate(SET1_QUESTIONS, 1)}
    print(f"[question_tree] SET1: {json.dumps(s1)}", file=sys.stderr)

    # Q10 SECOND ACTION — merge into that category's answer so the rest of the
    # pipeline sees a normal multi-name intent (S2 fields, firing, executors).
    sec = str(s1.get("second", "")).strip()
    if _parse_affirmation(sec) is True and ";" in sec:
        sparts = [p.strip() for p in sec.split(";")]
        scat = sparts[1].lower() if len(sparts) > 1 else ""
        sname = ";".join(sparts[2:]) if len(sparts) > 2 else ""
        if scat in ("npc", "critter", "plant", "combat", "building", "item") and sname:
            cur = str(s1.get(scat, "")).strip()
            have = [n for n in _extract_names(cur) if n] if _parse_affirmation(cur) is True else []
            for n in _extract_names(sname):
                if n and not any(n.lower() == h.lower() for h in have):
                    have.append(n)
            if have:
                s1[scat] = "y;" + ";".join(have)
                print(f"[question_tree] SECOND merged into {scat}: {s1[scat]}", file=sys.stderr)
    s1.pop("second", None)

    # === SET 2 — Per-Category Routing ===
    s2_prompt, s2_fields = build_set2_prompt(db, snap, player_input, s1)
    s2 = {}
    if s2_prompt is not None:
        raw_s2 = _call_with_retry(s2_prompt, lambda t: parse_pairs(t, len(s2_fields)), "Set 2")
        s2 = {key: raw_s2.get(i, "") for i, (key, _t) in enumerate(s2_fields, 1)}
        print(f"[question_tree] SET2: {json.dumps(s2)}", file=sys.stderr)

    # === Map Set 1+2 into the executor-compatible dict `a` ===
    a = {}
    reasons = {}
    events = []
    # Direct mappings from Set 1
    a["move"] = s1.get("move", "")
    a["time"] = s1.get("time", "")
    a["building"] = s1.get("building", "")
    a["item"] = s1.get("item", "")
    a["items"] = s1.get("item", "")  # executor checks both keys
    a["quest-step"] = s1.get("quest", "")

    # NPC interaction → sub-type from Set 2
    if _parse_affirmation(s1.get("npc")) is True:
        npc_type = str(s2.get("npc.type", "")).strip().lower()
        # Get name: try the Set 2 field, validate it's a real NPC, else fall back to Set 1.
        # If S1 carried several names (a second-action merge) and S2 named the first,
        # carry the full list so every target gets its beat.
        have = [n for n in _extract_names(s1.get("npc")) if n]
        npc_name = str(s2.get("npc.name", "")).strip()
        if len(have) > 1 and (not npc_name or npc_name == have[0]):
            npc_name = ";".join(have)
        if engine._get_row_by_name(db, "npcs", npc_name.split(";")[0]) is None:
            npc_name = have[0] if have else ""
        if not npc_name:
            npc_name = have[0] if have else ""
        # Map the interaction type to the executor key
        type_map = {"talk": "talk", "trade": "trade", "threaten": "threaten",
                    "de-escalate": "de-escalate", "inspect": "inspect"}
        exec_key = type_map.get(npc_type, "talk")
        a[exec_key] = f"y;{npc_name}"
        a["inspect"] = a.get("inspect", "") if exec_key != "inspect" else f"y;{npc_name}"

    # Critter interaction → sub-type from Set 2
    if _parse_affirmation(s1.get("critter")) is True:
        cri_type = str(s2.get("cri.action", "")).strip().lower()
        cri_have = [n for n in _extract_names(s1.get("critter")) if n]
        cri_name = str(s2.get("cri.name", "")).strip()
        # S2 names are confirmations: one that doesn't resolve falls back to Set 1
        if engine._get_row_by_name(db, "critters", cri_name.split(";")[0]) is None:
            cri_name = ";".join(cri_have) if cri_have else ""
        elif len(cri_have) > 1 and cri_name == cri_have[0]:
            cri_name = ";".join(cri_have)
        elif not cri_name:
            cri_name = cri_have[0] if cri_have else ""
        if cri_type == "tame":
            a["tame"] = f"y;{cri_name}"
        elif cri_type == "inspect":
            a["inspect"] = f"y;{cri_name}"
        else:
            events.append(f"CLARIFY — the intent with {cri_name} is unclear ({cri_type or 'no action named'}); "
                          f"only taming and inspecting apply to critters.")

    # Plant interaction → sub-type from Set 2
    if _parse_affirmation(s1.get("plant")) is True:
        pl_type = str(s2.get("pl.action", "")).strip().lower()
        pl_have = [n for n in _extract_names(s1.get("plant")) if n]
        pl_name = str(s2.get("pl.name", "")).strip()
        # S2 names are confirmations: one that doesn't resolve falls back to Set 1
        if engine._get_row_by_name(db, "plants", pl_name.split(";")[0]) is None:
            pl_name = ";".join(pl_have) if pl_have else ""
        elif len(pl_have) > 1 and pl_name == pl_have[0]:
            pl_name = ";".join(pl_have)
        elif not pl_name:
            pl_name = pl_have[0] if pl_have else ""
        if pl_type == "harvest":
            a["harvest"] = f"y;{pl_name}"
        else:
            a["inspect"] = f"y;{pl_name}"

    # Combat → target from Set 1 (full list — second actions merge in here),
    # move/spell from Set 2
    if _parse_affirmation(s1.get("combat")) is True:
        atk = [n for n in _extract_names(s1.get("combat")) if n]
        a["attack"] = "y;" + ";".join(atk) if atk else ""
        move_or_spell = str(s2.get("combat.move", "")).strip()
        if move_or_spell:
            a["attack.move"] = move_or_spell

    # Chase from Set 2 (if move was active)
    if _parse_affirmation(s1.get("move")) is True:
        chase_val = str(s2.get("move.chase", "")).strip()
        if chase_val.lower().startswith("y"):
            a["chase"] = chase_val

    # Range list: all NPCs in the cell (for validation)
    a["range-npcs"] = "y;" + ";".join(
        r["name"] for r in snap["npcs"] if not r.get("is_player"))

    # === MOVE TARGET ===
    move_target = None
    if _parse_affirmation(a.get("move")) is True:
        move_target = _move_target(db, snap, _extract_names(a.get("move")))

    # === EDGE TARGET (combat in adjacent cell) ===
    edge_target = None
    atk_names = _extract_names(a.get("attack"))
    if _parse_affirmation(a.get("attack")) is True and atk_names:
        edge_target = _edge_target_block(db, snap, atk_names[0].strip())

    # === SET 3 — Execution Fields ===
    # Determine primary pathway for Set 3 focus
    primary_pw = None
    for key in ("talk", "trade", "threaten", "de-escalate"):
        if _parse_affirmation(a.get(key)) is True:
            primary_pw = key.upper()
            break
    if primary_pw is None and _parse_affirmation(a.get("attack")) is True:
        primary_pw = "COMBAT"
    if primary_pw is None and _parse_affirmation(a.get("harvest")) is True:
        primary_pw = "HARVEST"
    if primary_pw is None and _parse_affirmation(a.get("tame")) is True:
        primary_pw = "TAME"
    if primary_pw is None and _parse_affirmation(a.get("move")) is True:
        primary_pw = "MOVE"
    if primary_pw is None and _parse_affirmation(a.get("quest-step")) is True:
        primary_pw = "QUEST"

    # Build Set 3 fields for the primary pathway
    fields = build_set3_fields(primary_pw, db, snap, s2) if primary_pw else []
    r2 = {}
    focus = None
    if primary_pw in ("TALK", "TRADE", "THREATEN", "DE-ESCALATE"):
        focus = _extract_names(a.get(primary_pw.lower()))
    
    if primary_pw == "TALK" and focus:
        # Role-play mode: model speaks AS the NPC, raw text response
        s3_prompt, s3_n = build_set3_prompt(db, snap, player_input, primary_pw, s2, fields, focus)
        import llm as _llm
        resp = _llm.generate(s3_prompt, use_reasoning=False)
        dialogue = resp["text"].strip().strip('"').strip("\"")
        # Strip any narration the model adds — keep just the spoken line
        if "\n" in dialogue:
            dialogue = dialogue.split("\n")[0]
        r2["talk.response"] = dialogue if dialogue.lower() not in ("no reply", "no response", "") else ""
        print(f"[question_tree] SET3 (role-play): {json.dumps(r2)}", file=sys.stderr)
    elif fields:
        s3_prompt, s3_n = build_set3_prompt(db, snap, player_input, primary_pw, s2, fields, focus)
        raw_s3 = _call_with_retry(s3_prompt, lambda t: parse_pairs(t, s3_n), "Set 3")
        r2 = {key: raw_s3.get(i, "") for i, (_b, key, _t) in enumerate(fields, 1)}
        print(f"[question_tree] SET3: {json.dumps(r2)}", file=sys.stderr)

    # route pathways from the answered questions
    range_list = _extract_names(a.get("range-npcs"))          # THE RANGE LIST (Q18)
    fired = []
    v2 = lambda k: str(r2.get(k, "")).strip()

    def in_range(name):
        return name.strip() in range_list

    def npc_target(question_key):
        """Validate one npc target: exact DB match AND on the range list."""
        names = _extract_names(a.get(question_key))
        if not names:
            return None
        who = names[0].strip()
        row = engine._get_row_by_name(db, "npcs", who)
        if row is None:
            events.append(f"CLARIFY — '{who}' does not match any npc in this scene; "
                          f"an npc asks the player to be more specific.")
            return None
        if not in_range(who):
            events.append(f"CLARIFY — {who} is not in the same area as the player; "
                          f"the player would have to get closer first.")
            return None
        return who

    # per-nature routing (R1 y + validated names + R2 details)
    if _parse_affirmation(a.get("time")) is True:
        fired.append("TIME")
    if _parse_affirmation(a.get("move")) is True:
        if move_target is not None:
            fired.append("MOVE")
        else:
            events.append("CLARIFY — the move target is not an adjacent cell.")
    if _parse_affirmation(a.get("chase")) is True:
        ch, ce = parse_chase_pair(a.get("chase"))
        if ch and ce:
            fired.append("CHASE")
    if _parse_affirmation(a.get("attack")) is True:
        names = _extract_names(a.get("attack"))
        if names:
            tgt = names[0].strip()
            row_npc = engine._get_row_by_name(db, "npcs", tgt)
            row_mon = engine._get_row_by_name(db, "monsters", tgt)
            row_cri = engine._get_row_by_name(db, "critters", tgt)
            if row_npc is not None and not row_npc.get("is_player"):
                if not in_range(tgt):
                    events.append(f"CLARIFY — {tgt} is not in the same area as the player; "
                                  f"the player would have to get closer first.")
                else:
                    fired.append("COMBAT")
            elif row_mon is None and row_cri is None:
                events.append(f"CLARIFY — '{tgt}' does not match anything attackable in this scene; "
                              f"an npc asks the player to be more specific.")
            else:
                fired.append("COMBAT")
    for key, pw in (("talk", "TALK"), ("trade", "TRADE"), ("threaten", "THREATEN"),
                    ("de-escalate", "DE-ESCALATE")):
        if npc_target(key):
            fired.append(pw)
    if _parse_affirmation(a.get("building")) is True:
        names = _extract_names(a.get("building"))
        if names and resolve_name(db, "building", names[0])[0]:
            fired.append("BUILDING")
    if _parse_affirmation(a.get("harvest")) is True:
        names = [n for n in _extract_names(a.get("harvest"))]
        good = []
        for n in names:
            ok, row = resolve_name(db, "plant", n)
            if not ok:
                events.append(f"CLARIFY — '{n}' does not match any plant in this scene.")
            elif row is not None:
                good.append(row["name"])
        if good:
            fired.append("HARVEST")
    if _parse_affirmation(a.get("tame")) is True:
        names = _extract_names(a.get("tame"))
        if names:
            ok, row = resolve_name(db, "critter", names[0])
            if not ok:
                events.append(f"CLARIFY — '{names[0]}' does not match any critter in this scene.")
            elif row is None or not row.get("tameable"):
                events.append(f"CLARIFY — {names[0]} cannot be tamed.")
            else:
                fired.append("TAME")
    if _parse_affirmation(a.get("quest-step")) is True:
        fired.append("QUEST")
    if _parse_affirmation(a.get("inspect")) is True:
        names = _extract_names(a.get("inspect"))
        if names and (resolve_name(db, "any-entity", names[0])[0]
                      or resolve_name(db, "item", names[0])[0]
                      or resolve_name(db, "plant", names[0])[0]
                      or engine._get_row_by_name(db, "ground_clutter", names[0]) is not None):
            fired.append("INSPECT")
    if _parse_affirmation(a.get("items")) is True:
        fired.append("ITEM")

    # world life: any npc/creature beat question opens the NPC-LIFE pathway
    if any(_parse_affirmation(a.get(k)) is True for k in
           ("npc-react", "npc-speak", "npc-move", "npc-npc", "creature-beat")):
        fired.append("NPC-LIFE")

    print(f"[question_tree] routed: {fired}", file=sys.stderr)

    # Reveal unknown NPCs on first interaction
    for pw in ("TALK", "TRADE", "THREATEN", "DE-ESCALATE"):
        if pw in fired:
            key = pw.lower()
            names = _extract_names(a.get(key))
            for nm in names:
                row = engine._get_row_by_name(db, "npcs", nm)
                if row is not None and not row["known"]:
                    db.execute("UPDATE npcs SET known=1 WHERE name=?", (nm,))
                    events.append(f"REVEAL — {nm} is now known to the player.")

    # mutual exclusions per turn
    if "CHASE" in fired:
        ch, ce = parse_chase_pair(a.get("chase"))
        if "TAME" in fired and ce in _extract_names(a.get("tame")):
            fired.remove("CHASE")               # chasing the very thing being tamed

    # the global adjudication answer: an explicit n means the intent does not
    # play out — tool pathways are blocked, narration and world life continue
    NARRATION_ONLY = {"TALK", "INSPECT", "BUILDING", "THREATEN", "DE-ESCALATE", "NPC-LIFE"}
    if _parse_affirmation(a.get("achieved")) is False:
        keep = set(NARRATION_ONLY)
        # the R2 gate is the movement-specific judgement — a clear way
        # overrides the global achieved-n (the model answers achieved n
        # and move y in the same turn; an explicit n there means no reason
        # to stop the move)
        if "MOVE" in fired and _parse_gate_answer(str(r2.get("move.clear", "")))[0] is False:
            keep.add("MOVE")
        # commerce is deterministic: a shopkeeper who holds the named item
        # and has no reason to refuse (hostile, or being attacked/threatened
        # this turn) still sells — owner rule
        if "TRADE" in fired:
            t_npc = _extract_names(a.get("trade"))
            t_item = str(r2.get("trade.item", "")).strip()
            if t_npc and t_item:
                nrow = engine._get_row_by_name(db, "npcs", t_npc[0])
                _t, irow = engine._find_item(db, t_item)
                troubling = bool(nrow and nrow.get("is_hostile")) or \
                    any(_extract_names(a.get(k))[:1] == [t_npc[0]] for k in ("attack", "threaten"))
                if (nrow is not None and "shopkeeper" in (nrow.get("role") or "").lower()
                        and not troubling and irow is not None
                        and irow.get("holder") == t_npc[0]):
                    keep.add("TRADE")
        # PATHWAY GATE OVERRIDES (owner): a pathway whose own R2 gate passed
        # affirmatively is not blocked by the global achieved hedge — the
        # specific judgement beats the global one (the small model hedges
        # achieved:n while its own reason says nothing prevents the action)
        for pw, g in (("HARVEST", "harvest.reach"),
                      ("COMBAT", "attack.landed"), ("TAME", "tame.reqs"),
                      ("TRADE", "trade.has-it")):
            if pw in fired and _parse_gate_answer(v2(g))[0] is True:
                keep.add(pw)
        blocked = [pw for pw in fired if pw not in keep]
        if blocked:
            fired = [pw for pw in fired if pw in keep]
            r = reasons.get("achieved")
            events.append("ADJUDICATED OUT — the player's intent does not play out this turn. "
                          "Narrate it failing or fizzling; nothing was accomplished by it."
                          + (f" The model's reason: {r}." if r else ""))

    # EXECUTE — deterministic tool activation in fixed order
    PATHWAY_ORDER = ["TIME", "MOVE", "CHASE", "COMBAT", "DE-ESCALATE", "THREATEN",
                     "TALK", "TRADE", "BUILDING", "HARVEST", "CATCH", "TAME",
                     "QUEST", "INSPECT", "ITEM"]
    calls = []
    enemy_retal = None             # COMBAT retaliation state, executed post-loop
    gate_reasons = {}              # DEBUG: key -> the model's inline reason
    for pw in PATHWAY_ORDER:
        if pw not in fired:
            continue
        v = lambda k: str(a.get(k, "")).strip()
        if pw == "TIME":
            calls.append({"fn": engine.advance_time, "args": {"turns": 1}})
            if v2("time.how-long"):
                events.append(f"engine -> time passes: {v2('time.how-long')}.")
        elif pw == "MOVE":
            tx, ty = move_target
            d = {(0, 1): "N", (0, -1): "S", (1, 0): "E", (-1, 0): "W"}[(tx - snap["x"], ty - snap["y"])]
            # a missing target cell is the edge of the pregenerated world —
            # narrate the blocked edge, no move happens
            if _fetch_first_row(db, "SELECT * FROM cells WHERE x=? AND y=?", (tx, ty)) is None:
                events.append(f"engine -> WORLD EDGE — the mapped world ends to the {d} "
                              f"at ({tx},{ty}); the player does not move.")
                continue
            # polarity: the question asks for a REASON they can't move —
            # y = a reason exists (decline, with the model's stated reason);
            # n or blank = no such reason, so the player moves
            ok, why = _parse_gate_answer(v2("move.clear"))
            gate_reasons["move.clear"] = why
            if ok is True:
                events.append("engine -> there is a clear reason the way is not clear; "
                              "the player does not move."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            calls.append({"fn": engine.move_player, "args": {"direction": d}})
        elif pw == "CHASE":
            ch, ce = parse_chase_pair(v("chase"))
            for nm in (ch, ce):
                if nm != p_name and resolve_name(db, "any-entity", nm)[0] is False:
                    events.append(f"CLARIFY — '{nm}' does not match anything in this scene.")
                    ch = None
                    break
            if ch is None:
                continue
            token, text = chase_outcome(db, snap, ch, ce)
            if token is None:
                # a party with no agility data (critters) — the engine cannot
                # compare them; the writer narrates the beat
                events.append(f"CHASE HANGS OPEN — {ch} and {ce} circle each other; "
                              f"neither gains ground this turn.")
                continue
            # critters are never caught — a faster chaser corners them; they
            # stop and watch. No state change.
            if token == "CAUGHT" and engine._get_row_by_name(db, "critters", ce) is not None:
                text = f"CHASE CORNERED — {ch} closes in; {ce} stops running and watches."
            events.append(text)
        elif pw == "COMBAT":
            tgts = [t for t in _extract_names(v("attack")) if t]
            # a co-firing pathway without its own Set 3 gate gets no free pass
            if pw != primary_pw and not str(v2("attack.landed")).strip():
                events.append(f"engine -> the blow never settles; {', '.join(tgts)} are unharmed and the moment passes.")
                continue
            move_or_spell = v2("attack.move") or str(a.get("attack.move", "")).strip()
            if not move_or_spell or move_or_spell.lower() == "first":
                # unspecified / "first" -> the player's first named attack move
                p_row = engine._get_row_by_name(db, "npcs", p_name)
                pmoves = [str(m) for m in json.loads(p_row.get("attack_moves") or "[]")] if p_row else []
                move_or_spell = pmoves[0] if pmoves else ""
            ok, why = _parse_gate_answer(v2("attack.landed"))
            gate_reasons["attack.landed"] = why
            # RETALIATION: the model rules whether the enemy strikes back this
            # turn; the engine executes it after the player's blow resolves.
            # Multi-target: the first target is the one given a chance to retaliate.
            counter_ok, counter_why = _parse_gate_answer(v2("enemy.counter"))
            if v2("enemy.counter"):
                gate_reasons["enemy.counter"] = counter_why
            enemy_retal = {"target": tgts[0], "counter": counter_ok is True,
                           "move": v2("enemy.move")}
            if ok is False:
                events.append(f"engine -> the blow does not land; {', '.join(tgts)} are not hit."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            ok_move, move_row = resolve_name(db, "move", move_or_spell)
            ok_spell, spell_row = resolve_name(db, "spell", move_or_spell)
            if not ok_move and not ok_spell:
                events.append(f"CLARIFY — '{move_or_spell}' is not a known attack move or spell.")
            else:
                for tgt in tgts:
                    if ok_move:
                        calls.append({"fn": engine.attack, "args": {"attacker": p_name, "target": tgt,
                                                                 "move_name": move_or_spell}})
                    elif ok_spell:
                        calls.append({"fn": engine.cast_spell, "args": {"caster": p_name,
                                                                     "spell_name": move_or_spell,
                                                                     "target": tgt}})
        elif pw == "DE-ESCALATE":
            who = _extract_names(v("de-escalate"))[0]
            if pw != primary_pw and not str(v2("deesc.stands-down")).strip():
                events.append(f"engine -> the appeal hangs in the air; {who} says nothing.")
                continue
            row = engine._get_row_by_name(db, "npcs", who)
            if row is not None and row.get("is_hostile"):
                ok, why = _parse_gate_answer(v2("deesc.stands-down"))
                gate_reasons["deesc.stands-down"] = why
                if ok is True:               # an explicit yes clears hostility only
                    calls.append({"fn": engine.set_hostility, "args": {"name": who, "hostile": 0}})
                elif ok is False:
                    events.append(f"engine -> {who} does not stand down; the fight stays on."
                                  + (f" Model's reason: {why}." if why else ""))
                else:                        # no adjudication — no silent default
                    events.append(f"engine -> {who}'s response to the appeal hangs in the air.")
            else:
                events.append(f"engine -> {who} is not hostile; nothing to de-escalate.")
        elif pw == "THREATEN":
            who = _extract_names(v("threaten"))[0]
            row = engine._get_row_by_name(db, "npcs", who)
            if row is None or row.get("is_hostile"):
                continue
            if pw != primary_pw and not str(v2("threaten.backs-down")).strip():
                events.append(f"engine -> the threat hangs in the air; {who}'s answer never comes.")
                continue
            g, why = _parse_gate_answer(v2("threaten.backs-down"))
            gate_reasons["threaten.backs-down"] = why
            if g is True:
                events.append(f"engine -> {who} backs down under the threat.")
            elif g is False and row.get("fight_or_flight", 1) == 1:
                db.execute("UPDATE npcs SET is_hostile=1 WHERE name=?", (who,))
                events.append(f"engine -> {who} refuses to back down; the situation turns hostile."
                              + (f" Model's reason: {why}." if why else ""))
            elif g is False:              # no + flight nature: they run, in-cell
                db.execute("UPDATE npcs SET location_in_cell=? WHERE name=?", (FLED_ZONE, who))
                events.append(f"engine -> {who} bolts to {FLED_ZONE}, staying out of reach."
                              + (f" Model's reason: {why}." if why else ""))
            else:
                events.append(f"engine -> {who} is unsettled by the threat.")
        elif pw == "TALK":
            said = v2("talk.said")
            resp = v2("talk.response")
            for who in [w for w in _extract_names(v("talk")) if w]:
                if engine._get_row_by_name(db, "npcs", who) is None:
                    continue          # an unknown name is no beat, not a claim
                if said:
                    events.append(f"engine -> TALK — {p_name} says to {who}: {said}")
                if resp:
                    if resp.lower() in ("no reply", "no response"):
                        events.append(f"engine -> {who} does not reply.")
                    else:
                        events.append(f'engine -> {who} replies: "{resp}"')
        elif pw == "TRADE":
            if pw != primary_pw and not str(v2("trade.has-it")).strip():
                events.append("engine -> the deal is left unsettled; no trade happens.")
                continue
            npc = _extract_names(v("trade"))[0]
            item = v2("trade.item")
            if not item:
                events.append("engine -> no item was named; no trade happens.")
                continue
            ok, why = _parse_gate_answer(v2("trade.has-it"))
            gate_reasons["trade.has-it"] = why
            if ok is False:
                # a shopkeeper declines only when the player is causing them
                # trouble — otherwise the sale goes through (owner rule)
                npc_row = engine._get_row_by_name(db, "npcs", npc)
                role = (npc_row or {}).get("role") or ""
                troubling = bool(npc_row and npc_row.get("is_hostile")) or \
                    any(_extract_names(a.get(k))[:1] == [npc] for k in ("attack", "threaten"))
                if "shopkeeper" in role.lower() and not troubling:
                    events.append(f"engine -> {npc} keeps the goods — the sale goes through.")
                else:
                    events.append(f"engine -> {npc} will not trade; the deal fizzles."
                                  + (f" Model's reason: {why}." if why else ""))
                    continue
            table, row = engine._find_item(db, item) if item else (None, None)
            if row is None:
                events.append(f"CLARIFY — '{item}' does not match any item in this scene.")
                continue
            holder = row.get("holder")
            if holder == npc:
                calls.append({"fn": engine.trade, "args": {"item": item,
                                                        "buyer": p_name, "seller": npc}})
            elif holder == p_name:
                calls.append({"fn": engine.trade, "args": {"item": item,
                                                        "buyer": npc, "seller": p_name}})
            else:
                events.append(f"engine -> {item} belongs to neither {p_name} nor {npc}; no trade.")
        elif pw == "BUILDING":
            if pw != primary_pw and not str(v2("building.open")).strip():
                events.append(f"engine -> the door question goes unanswered; {_extract_names(v('building'))[0] if _extract_names(v('building')) else 'the building'} stays where it is.")
                continue
            b = _extract_names(v("building"))[0]
            d = v2("building.dir")
            ok, why = _parse_gate_answer(v2("building.open"))
            gate_reasons["building.open"] = why
            if ok is False:
                events.append(f"engine -> {b} is not open or accessible right now."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            kind = "entering" if d.strip().rstrip(".").lower() in ("1", "enter", "entering") else "leaving"
            events.append(f"engine -> BUILDING — the player is {kind} {b}.")
        elif pw == "HARVEST":
            if pw != primary_pw and not str(v2("harvest.reach")).strip():
                events.append("engine -> nothing is gathered — the reach is undecided and the plants stay put.")
                continue
            ok, why = _parse_gate_answer(v2("harvest.reach"))
            gate_reasons["harvest.reach"] = why
            if ok is False:
                events.append("engine -> out of reach or unsafe; nothing is harvested."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            for n in _extract_names(v("harvest")):
                row = engine._get_row_by_name(db, "plants", n)
                if row is None:
                    continue
                if not row.get("harvest_ready"):
                    events.append(f"engine -> {n} is not ready to harvest (cooldown).")
                    continue
                calls.append({"fn": engine.harvest, "args": {"plant_name": n, "collector": p_name}})
        elif pw == "TAME":
            if pw != primary_pw and not str(v2("tame.reqs")).strip():
                events.append(f"engine -> the taming attempt hangs in the air; {_extract_names(v('tame'))[0] if _extract_names(v('tame')) else 'the critter'} stays wild.")
                continue
            ok, why = _parse_gate_answer(v2("tame.reqs"))
            gate_reasons["tame.reqs"] = why
            if ok is False:
                events.append(f"engine -> the taming requirements are not met; the critter stays wild."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            how = v2("tame.how")
            for critter in [c for c in _extract_names(v("tame")) if c]:
                calls.append({"fn": engine.tame_critter, "args": {"name": critter, "tamer": p_name}})
                if how:
                    events.append(f"engine -> TAME — the player wins {critter}'s trust: {how}")
        elif pw == "QUEST":
            # R1 format: "y;QuestName;step" or "y;QuestName step N"
            parts = [p.strip() for p in v("quest-step").split(";")]
            qname = parts[1] if len(parts) > 1 else ""
            snum = parts[2] if len(parts) > 2 else "0"
            # If only 2 parts, try to split on " step "
            if len(parts) <= 2 and " step " in qname:
                qname, snum = qname.rsplit(" step ", 1)
            if not qname:
                continue
            ok, why = _parse_gate_answer(v2("quest.confirmed"))
            gate_reasons["quest.confirmed"] = why
            if ok is False:
                events.append(f"engine -> the quest step is not genuinely complete; "
                              f"the scene does not support it."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            how = v2("quest.how")
            calls.append({"fn": engine.complete_quest_step, "args": {
                "quest": qname, "step": snum, "player": p_name}})
            if how:
                events.append(f"engine -> QUEST — the player completes the step: {how}")
        elif pw == "INSPECT":
            tgt = _extract_names(v("inspect"))[0]
            why = v2("inspect.why")
            events.append("=== INSPECTED ENTRY ===\n" + _inspect_block(db, tgt))
            if why:
                events.append(f"engine -> the player checks {tgt} because: {why}")
        elif pw == "ITEM":
            consume = _parse_gate_answer(v2("item.consume"))[0] is True
            for n in _extract_names(v2("item.names")):
                table, row = engine._find_item(db, n)
                if row is None:
                    events.append(f"CLARIFY — '{n}' does not match any item in this scene.")
                    continue
                act = _classify_item_action(v("items") + " " + v2("item.action"),
                                            row, table, snap["player"], snap)
                if act == "PICKUP":
                    calls.append({"fn": engine.move_item, "args": {"item": n,
                                                                "from": snap["key"], "to": p_name}})
                elif act == "CONSUME" and consume:
                    db.execute(f"DELETE FROM {table} WHERE name=?", (n,))
                    events.append(f"engine -> CONSUMED — {n} is used up and gone.")
                elif act == "EQUIP":
                    calls.append({"fn": engine.equip_to, "args": {"npc": p_name, "item": n}})
                elif act == "DROPOFF":
                    slot_col = next((c for c in engine.SLOT_COLUMNS
                                     if snap["player"].get(c) == n), None)
                    if slot_col:
                        calls.append({"fn": engine.unequip_from, "args": {"npc": p_name, "slot": slot_col}})
                    else:
                        calls.append({"fn": engine.move_item, "args": {"item": n,
                                                                    "from": p_name, "to": snap["key"]}})
                # None — ambiguous beat; the writer narrates it from the prose
    if gate_reasons:
        print(f"[question_tree] R2 GATE REASONS: {json.dumps(gate_reasons)}", file=sys.stderr)

    # dedupe: the same engine call with the same args is one beat
    seen_calls, unique = set(), []
    for c in calls:
        sig = (c["fn"], json.dumps(c["args"], sort_keys=True))
        if sig in seen_calls:
            continue
        seen_calls.add(sig)
        unique.append(c)
    calls = unique

    # world life: R2 NAME - action lines become npc-action calls (npcs only —
    # creature lines are narration); one player action, several events.
    if "NPC-LIFE" in fired:
        for key in sorted(r2):
            if not key.startswith("life."):
                continue
            val = str(r2[key]).strip()
            if not val:
                continue
            if key == "life.creatures":
                # creatures cannot take npc-action tool calls — narration only
                for line in val.splitlines():
                    if line.strip():
                        events.append(f"engine -> creature beat: {line.strip()}")
            elif key.startswith("life.pair."):
                # log the interactor via npc-action; the full line goes to the writer
                calls.extend(_build_npc_action_calls(db, val))
                events.append(f"engine -> {val}")
            else:
                # react / speak / move lines: an npc named takes the tool call;
                # anything else is narration
                made = False
                for c in _build_npc_action_calls(db, val):
                    if engine._get_row_by_name(db, "npcs", c["args"]["name"]) is None:
                        break
                    calls.append(c)
                    made = True
                if not made:
                    events.append(f"engine -> {val}")

    results = []
    attack_results = []                              # (target, result) for fight_or_flight
    for c in calls:
        result = c["fn"](db, **c["args"])
        results.append(result)
        events.append(f"{c['fn'].__name__} {json.dumps(c['args'])} ->\n{result}")
        print(f"[question_tree] {c['fn'].__name__} {json.dumps(c['args'])} -> {result[:120]}", file=sys.stderr)
        if c["fn"] is engine.attack:
            attack_results.append((c["args"].get("target", ""), result))

    # enemy retaliation: the model's counter ruling executes only if the
    # enemy survived the player's turn (a killing blow ends its action).
    if enemy_retal is not None and enemy_retal["counter"]:
        et_name = enemy_retal["target"]
        et_row = None
        for et in ("npcs", "monsters", "critters"):
            et_row = engine._get_row_by_name(db, et, et_name)
            if et_row is not None:
                break
        if et_row is not None and (et_row.get("current_hp") or 0) > 0:
            emoves = [str(m) for m in json.loads(et_row.get("attack_moves") or "[]")]
            pick = str(enemy_retal["move"] or "").strip()
            if not pick or pick.lower() == "first" or pick not in emoves:
                pick = emoves[0] if emoves else ""        # deterministic leniency
            if pick:
                rargs = {"attacker": et_name, "target": p_name, "move_name": pick}
                res = engine.attack(db, **rargs)
                results.append(res)
                events.append(f"attack {json.dumps(rargs)} ->\n{res}")
                print(f"[question_tree] attack {json.dumps(rargs)} -> {res[:120]}", file=sys.stderr)
            else:
                events.append(f"engine -> {et_name} has no named moves; it does not attack.")

    # WRITE — the narrator
    _report_stage("Writing your story...")
    write_prompt = build_write_prompt(db, snap, player_input, events, fired)
    narration = llm.generate(write_prompt, use_reasoning=False)["text"].strip()
    if not narration:
        narration = "(The DM produced no narration this turn.)"
    return narration


if __name__ == "__main__":
    path = HERE.parent / "database" / "world.db"
    conn = sqlite3.connect(path)
    text = sys.argv[1] if len(sys.argv) > 1 else "I look around."
    try:
        print(run_turn(text, conn))
    except StageFailed as e:
        print(f"[question_tree] {e}", file=sys.stderr)
    conn.close()
