#!/usr/bin/env python3
"""question_tree.py — the DM's deterministic question-tree turn.

Three question sheets per action turn (two on pure-narration turns):

  SET 1            the R1 worksheet: a fixed set of routing questions, one per
                   decision (npc, critter, plant, combat, command, cast,
                   building, item, puzzle, move, zone, rest, enchant, quest),
                   each mapped to the JSON field it fills. Every question is answered from the player's CURRENT
                   input alone, so an entity that merely sits in the scene or in
                   recent turns is never tagged. The cell table prints
                   location_in_cell for every entity so presence and range can
                   be judged.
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
                   npc target must exact-match the DB AND be on the same-zone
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
import npc_speaker        # NPC speaking turns, under the npc-engine contract

CORE_PROMPT = (HERE / "prompts" / "dm_core.txt").read_text()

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


def _parse_zone_descriptions(cell):
    """cells.zone_descriptions JSON -> {zone name: one-sentence description}."""
    raw = (cell or {}).get("zone_descriptions")
    if not raw:
        return {}
    try:
        descs = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return descs if isinstance(descs, dict) else {}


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
        "npcs": npcs, "others": others, "_db": db,
        "buildings": _list_cell_rows(db, "buildings", key),
        "monsters": _list_cell_rows(db, "monsters", key),
        "critters": _list_cell_rows(db, "critters", key),
        "plants": _list_cell_rows(db, "plants", key),
        "zone_descriptions": _parse_zone_descriptions(cell),
        "puzzles": _list_cell_rows(db, "puzzles", key),
        "floor": [r for t in engine.HOLDABLE_TABLES
                  for r in _list_cell_rows(db, t, key)],
        "inventory": [r for t in engine.HOLDABLE_TABLES
                      for r in _list_cell_rows(db, t, player["name"])],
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


# --- sheet answer contract ------------------------------------------------------
# Every sheet is one server-enforced JSON object (llm.generate json_mode):
# one key per question, names copied exactly from the scene, null/[].
# Parsers reject rather than guess; each stage gets one retry with the error.

def _build_cell_table_light(db, s):
    """Light cell context for R1 routing. Names + roles only — enough to
    identify who/what is present and route the player's action."""
    c = s["cell"]
    out = [f"Cell ({s['key']}) — {c.get('region')}, {c.get('terrain')}"]

    # Zones — the cell's named places, with the player's current zone marked
    zones = engine.zone_names(c.get("layout"))
    if zones:
        descs = s.get("zone_descriptions") or {}
        pz = str((s.get("player") or {}).get("location_in_cell") or "").strip().lower()
        out.append("\n## Zones")
        for z in zones:
            mark = " [PLAYER IS HERE]" if pz and pz == z.lower() else ""
            d = str(descs.get(z) or "").strip()
            out.append(f"- {z}{(' — ' + d) if d else ''}{mark}")

    # In-cell layout (mermaid) — how the zones connect
    if c.get("layout"):
        out.append("\n## Cell Layout (mermaid)\n" + str(c["layout"]))

    # Quest steps (highest priority)
    _qcur = db.execute(
        "SELECT q.name AS quest, s.step, s.description FROM quest_steps s "
        "JOIN quests q ON q.id = s.quest_id "
        "WHERE s.cell=? AND s.completed=0 AND q.status != 'failed' ORDER BY q.name, s.step",
        (s['key'],))
    qsteps = [dict(zip([d[0] for d in _qcur.description], r)) for r in _qcur.fetchall()]
    if qsteps:
        out.append("\n## Quest Steps")
        for q in qsteps:
            out.append(f"- {q['quest']} step {q['step']}: {q['description']}")
        out.append("Quest steps are judged one at a time, in order. A step is "
                   "complete ONLY when its stated task is fully done in this "
                   "scene: kill steps need the target dead or gone; capture "
                   "steps need the target actually taken alive; retrieve steps "
                   "need the item in the player's keeping; deliver steps need "
                   "the item handed over; escort steps need the party alive and "
                   "present; talk/report steps need the conversation to have "
                   "covered the ask. Beginning, wounding, promising, or "
                   "offering is not completion — no matter what the player says.")

    # Monsters (high priority — threat)
    if s["monsters"]:
        out.append("\n## Monsters")
        for m in s["monsters"]:
            agi = f" (agi {m['agility']})" if m.get("agility") is not None else ""
            out.append(f"- {m['name']}{agi} — {m.get('location_in_cell') or 'the cell'}")

    # NPCs (light: name + role only). Unknown NPCs keep their name hidden
    # UNLESS a quest of this cell names them — the giver must be nameable or
    # the player can never route a talk/turn-in to them.
    quest_named = set()
    for qn in {q["quest"] for q in qsteps}:
        qr = db.execute("SELECT source FROM quests WHERE name=?", (qn,)).fetchone()
        if qr and qr[0]:
            quest_named.add(str(qr[0]).strip().lower())
    npcs_light = [r for r in s["npcs"] if not r.get("is_player")]
    if npcs_light:
        out.append("\n## NPCs")
        for n in npcs_light:
            role = "hostile" if n.get("is_hostile") else (n.get("role") or "npc")
            loc = n.get('location_in_cell') or 'the cell'
            named = n.get("known") or str(n.get("name") or "").strip().lower() in quest_named
            with_player = n.get("active") == 1 and not n.get("is_hostile")
            who = f"{n['name']} ({role})" if named else f"An unknown {role}"
            if n.get("sex"):
                who += f", {n['sex']}"
            if with_player:
                who += " — traveling with the player; takes his orders"
            out.append(f"- {who} — {loc}")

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

    # Puzzles — stationary mechanisms; the working attempts judge against
    # these lines (the description carries the fiction, solved the bookkeeping)
    if s.get("puzzles"):
        out.append("\n## Puzzles")
        for pz in s["puzzles"]:
            try:
                worked = json.loads(pz.get("progress") or "[]")
            except (TypeError, ValueError):
                worked = []
            if pz.get("solved") == 1:
                state = "solved"
            elif worked:
                state = "unsolved, worked so far: " + ", ".join(str(w) for w in worked)
            else:
                state = "unsolved"
            out.append(f"- {pz['name']} ({state}) — {pz.get('description') or ''}")
        out.append("A puzzle is worked by the player's own method — spells, items, "
                   "climbing, tools, animals, force. When the player attempts one, "
                   "the attempt is judged against what the description says the "
                   "mechanism is and can withstand; the engine tracks what is solved.")

    # Item holders — who physically keeps items in this cell. Deterministic
    # DB truth: the SET2 quest fact-checks (retrieve/deliver/capture) need it,
    # or the model guesses from the player's inventory line alone and calls a
    # completed hand-over undelivered.
    holder_lines, seen = [], set()
    for r in list(s["npcs"]) + list(s["monsters"]):
        if r.get("is_player"):
            continue
        for t in engine.HOLDABLE_TABLES:
            for row in db.execute(f"SELECT name FROM {t} WHERE holder=?", (r["name"],)):
                if row[0] in seen:
                    continue
                seen.add(row[0])
                holder_lines.append(f"- {row[0]} — kept by {r['name']}")
    if holder_lines:
        out.append("\n## Item Holders")
        out.extend(holder_lines)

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
    p_moves = [m.get("name", "") for m in json.loads(p.get("attack_moves") or "[]")
               if isinstance(m, dict)]
    if p.get("equipped_weapon"):
        _wt, _wr = engine._find_item(db, p["equipped_weapon"])
        if _wr is not None:
            p_moves += [m.get("name", "") for m in json.loads(_wr.get("attack_moves") or "[]")
                        if isinstance(m, dict)]
    moves = ", ".join(n for n in p_moves if n) or "none"
    spells = ", ".join(json.loads(p.get("spells_known") or "[]")) or "none"
    zone = str(p.get("location_in_cell") or "").strip() or "unknown"
    return (f"YOU ({p['name']}) — HP {p.get('current_hp')}, MP {p.get('current_mp')}, gold {p.get('gold')}, "
            f"zone: {zone}, agility {p.get('agility')}, weapon {p.get('equipped_weapon') or 'none'}, armor {armor}, "
            f"moves: {moves}, spells: {spells}, carrying: {', '.join(inv) or 'none'}")


def _extract_json(text):
    """Pull one JSON object out of a model reply. Returns (obj, error).

    Strict: no positional fallbacks. A reply without a parseable object is
    an error the caller retries with — never guessed into values."""
    t = str(text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end <= start:
        return None, "no JSON object in the reply"
    try:
        obj = json.loads(t[start:end + 1])
    except json.JSONDecodeError as e:
        return None, f"invalid JSON: {e}"
    if not isinstance(obj, dict):
        return None, "the reply is not a JSON object"
    return obj, None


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


# --- player-facing notices ---------------------------------------------------------
# Engine results that report a real state change (tamed, slain, quest step done,
# item moved) are surfaced to the player as short chat notices, separate from
# the narration. Transient beats (chases, dodges, refusals, staged speech) are
# narration material, not notices.
_NOTICE_PREFIXES = ("TAMED", "KILL", "QUEST COMPLETE", "STEP DONE", "REVEAL",
                    "HARVESTED", "EQUIPPED", "CONSUMED", "SOLD", "DROPPED",
                    "ENCHANTED", "CONFIRM REQUIRED", "CAN'T AFFORD", "HEALED",
                    "SOLVED", "Moved ", "PET SET", "COMPANION SET", "AMBUSH",
                    "COMMAND")


def _extract_notice(result):
    """The state-change line of an engine result, or None for narration-only results."""
    text = str(result or "").strip()
    for pre in _NOTICE_PREFIXES:
        if text.startswith(pre):
            line = text.split("\n")[0]
            # engine-internal detail in parentheses stays out of the chat notice
            cut = line.find(" (")
            return line[:cut] if cut != -1 else line
    return None


def _consumable(table, row):
    """True when a holdable row is plausibly something to use up. The schema
    has no consumable flag: weapons/armor and jewelry (items with a slot) are
    worn, not consumed (#5/#138). Mirrors engine.consume_item's guard — keep
    the two in step."""
    if table in ("weapons", "armor", "crafting_materials"):
        return False
    if table == "items" and (row.get("slot") or "") in engine.JEWELRY_SLOTS:
        return False
    return True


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
            # non-consumable (weapon/armor/jewelry/material): no deterministic
            # beat — the writer narrates the attempt instead (#5)
            return "CONSUME" if _consumable(table, row) else None
        return "PICKUP"
    if player_holds:
        if mentions(("drop", "put down", "set down", "leave", "doff", "take off", "unequip")):
            return "DROPOFF"
        if mentions(("eat", "drink", "use", "quaff", "consume", "swallow")):
            return "CONSUME" if _consumable(table, row) else None
        if mentions(("equip", "wear", "put on", "don")) and wearable and not equipped:
            return "EQUIP"
    return None


def resolve_name(db, kind, value):
    """Resolve a name-kind answer to its row. Returns (ok, row_or_None)."""
    if not value:
        return False, None
    if kind == "move":
        # moves are embedded per-combatant now; validation lives in the caller
        return False, None
    table = {"npc": "npcs", "building": "buildings", "spell": "spells",
             "plant": "plants"}.get(kind)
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
        for t in ("npcs", "monsters", "critters", "buildings", "puzzles"):
            row = engine._get_row_by_name(db, t, value)
            if row is not None:
                return True, row
        return False, None
    return True, None


def parse_chase_pair(value):
    """'y;Pell - Gutter Cat' -> ('Pell', 'Gutter Cat') — any two entity names."""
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


FLED_ZONE = "the far side of the cell"


# =============================================================================
# SET 1 — Scene Categorization
# =============================================================================

SET1_ENTITY_KEYS = ("npc", "critter", "plant", "combat", "building", "item", "puzzle")

SET1_RULES = """## Routing contract
Answer with ONLY a JSON object with exactly these keys:
{"npc": [], "critter": [], "plant": [], "combat": [], "building": [], "item": [], "puzzle": [], "move": null, "time": false, "enchant": false, "cast": null, "quest": null, "zone": null, "command": null}
A "no" answer leaves its field empty: [] for a list, null for move/quest/zone/cast/command, false for time/enchant. An order to the companion is never the player's own attack: when the COMMAND question fires, combat stays empty. Names are copied exactly from the scene — never invented. Each entity appears under exactly one key — the one whose scene section lists it. A stationary mechanism (a puzzle) is a "puzzle", never an item. Several actions in one input are fine: list every entity under its own key. "zone" is a zone name from the scene's Zones list — never a place that is not listed there.
"command" is the player issuing an order to one of the NPC companions marked with him in the scene (an attack, a spell, fetching or holding an item, to stay or follow); the order is never aimed at an ordinary NPC. "what" carries the order exactly as the player said it. When the input is an order to the companion, the companion is the actor of that order — it is NOT also an npc the player interacts with; leave the npc list empty for that same person."""

# R1 worksheet: every routing decision is its own question, each mapped to the
# JSON field it fills. The model works top to bottom and answers each from the
# player's CURRENT input alone — this is the forcing function that stops it from
# tagging entities that merely happen to be present in the scene or recent turns.
SET1_WORKSHEET = [
    ("NPC",      "is the player acting on an NPC (talking, trading, threatening, inspecting)? who?",                            '"npc"'),
    ("CRITTER",  "is the player acting on a critter (touching, pushing, shooing, chasing, taming)? which?",                     '"critter"'),
    ("PLANT",    "is the player harvesting or interacting with a plant (picking, inspecting)? which?",                          '"plant"'),
    ("COMBAT",   "is the player attacking, or in combat? whom? (an order the PLAYER gives the companion is the COMMAND question's, not this one — this is only the player's own blow)", '"combat"'),
    ("COMMAND",  "is the player issuing an ORDER to an NPC companion — an attack or spell they cast, fetching or holding an item, staying or following? only a companion marked as traveling with the player takes orders — an order aimed at an ordinary npc (talking to them, trading, threatening) is NOT a command; answer null for command and let the NPC question carry it. Copy the order exactly as the player said it — never rewrite or add to it.", '"command": {"who": "<companion name>", "what": "<the order, verbatim>"} else null'),
    ("CAST",     "is the player casting a spell that is NOT an attack (healing, light, utility magic) at a PERSON or CREATURE? which spell? copy the exact name from the player's spells list; null when not casting, when the spell is an attack, or when the spell is aimed at a puzzle/mechanism (that is the PUZZLE question)", '"cast": "<spell name>", else null'),
    ("BUILDING", "is the player entering or leaving a building? which?",                                                        '"building"'),
    ("ITEM",     "is the player handling an item (pick up, drop, use, equip, unequip, examine)? which, and is it the target?",  '"item"'),
    ("PUZZLE",   "is the player working a stationary mechanism/puzzle (pushing, twisting, pouring, spell-cast-at, item-in, climb, knock, lure, pry — anything aimed at a Puzzles entry rather than an item or an entity)? which?", '"puzzle"'),
    ("MOVE",     "is the player moving to another cell? which direction?",                                                      '"move": "N"/"S"/"E"/"W", else null'),
    ("ZONE",     "which zone of this cell is the player in? answer every turn: the zone they move to within the cell if the input does, else the zone marked PLAYER IS HERE in the scene; null only when the input is leaving the cell",  '"zone": "<zone name>", else null'),
    ("REST",     "is the player resting, waiting, or letting time pass?",                                                       '"time": true/false'),
    ("ENCHANT",  "is the player enchanting an item (imbuing magic, reforging, an enchantment rite)?",                           '"enchant": true/false'),
    ("QUEST",    "is the player completing a quest step? which quest, which step? the quest name must be copied exactly from the scene's Quest Steps list; when two quests share the same giver and step, pick the one the player's words actually match — never guess",  '"quest": {"name": ..., "step": N}, else null'),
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
    """Set 1: light context, then the R1 worksheet of routing questions."""
    has_zones = bool(engine.zone_names((snap.get("cell") or {}).get("layout")))
    preamble = ("Answer each question from the player's CURRENT input alone. Fill a "
                "field only when the input actually acts on that entity — never because "
                "it sits in the scene, is worn or carried, or came up in the recent "
                "turns. (One exception: if an NPC spoke last turn and the input "
                "responds to them, that IS an interaction with that NPC.)")
    if has_zones:
        preamble += (" The ZONE question is different: it is an orientation question — "
                     "answer it from the scene every turn, even when the input names "
                     "no zone.")
    lines = [
        "You route one player action in a text RPG. Read the scene, the recent turns, "
        "and the player's input, then work through the R1 worksheet and answer with "
        "a single JSON object.",
        "",
        SET1_RULES,
        "",
        "## Recent Turns",
        _recent_turns_block(db), "",
        "## Player",
        _build_player_line(db, snap), "",
        "## Scene",
        _build_cell_table_light(db, snap), "",
        f"## Player Input\n{player_input}",
        "",
        "## R1 worksheet",
        preamble,
    ]
    worksheet = SET1_WORKSHEET if has_zones else [
        q for q in SET1_WORKSHEET if q[0] != "ZONE"]
    for i, (label, question, field) in enumerate(worksheet, 1):
        lines.append(f"{i:2}. {label:<9} — {question}  →  {field}")
    return "\n".join(lines)


def _canon_name(value, allowed):
    """Case-insensitive match of a model name against the scene's names."""
    for name in allowed:
        if name.lower() == str(value).strip().lower():
            return name
    return None


def _scene_name_set(snap):
    names = set()
    for group in ("npcs", "buildings", "monsters", "critters", "plants",
                  "puzzles", "floor", "inventory"):
        names.update(r.get("name") for r in snap.get(group, ()) if r.get("name"))
    names.discard(snap["player"].get("name"))
    # items held by an NPC standing in this cell are part of the scene too —
    # quest items live on their holder until the player takes them
    for n in snap.get("npcs", ()):
        if n.get("is_player"):
            continue
        for t in engine.HOLDABLE_TABLES:
            for (iname,) in db_names_for_holder(snap, t, n.get("name")):
                names.add(iname)
    return names


def db_names_for_holder(snap, table, holder):
    """Names of `table` rows held by `holder`, read from the live DB."""
    return [(r[0],) for r in snap["_db"].execute(
        f"SELECT name FROM {table} WHERE holder=?", (holder,))]


def _normalize_set1(obj):
    """Set 1 JSON -> (names_by_key, move, resting, enchanting, quest, zone, casting, errors).

    Shape-checks every key; unknown entity names are the CALLER's job (it has
    the scene). Errors describe what to fix, for the retry message."""
    errors = []
    names = {}
    for key in SET1_ENTITY_KEYS:
        val = obj.get(key)
        if val is None:
            names[key] = []
        elif isinstance(val, str):
            names[key] = [val.strip()] if val.strip() else []
        elif isinstance(val, list):
            names[key] = [str(v).strip() for v in val if str(v).strip()]
        else:
            errors.append(f"'{key}' must be a list of names or null")
            names[key] = []
    move = obj.get("move")
    if move is not None:
        move = str(move).strip().upper()
        if move not in ("N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST"):
            errors.append(f"'move' must be N, S, E, W, or null (got {move!r})")
            move = None
    resting = bool(obj.get("time"))
    enchanting = bool(obj.get("enchant"))
    casting = obj.get("cast")
    if casting is not None:
        casting = str(casting).strip() or None
        if casting is None and "cast" in obj and obj["cast"] not in (None, "", "null"):
            errors.append("'cast' must be a spell name string or null")
    quest = obj.get("quest")
    if quest is not None:
        if not isinstance(quest, dict) or not str(quest.get("name") or "").strip():
            errors.append("'quest' must be null or {\"name\": ..., \"step\": ...}")
            quest = None
        else:
            # step is optional: when the input does not say which step, the
            # executor resolves it from the cell's active steps — and refuses
            # to guess when several are active there (ambiguity -> CLARIFY)
            quest = {"name": str(quest["name"]).strip(),
                     "step": str(quest.get("step") or "").strip()}
    zone = obj.get("zone")
    if zone is not None:
        zone = str(zone).strip() or None
    command = obj.get("command")
    if command is not None:
        if not isinstance(command, dict) or not str(command.get("who") or "").strip():
            errors.append("'command' must be null or {\"who\": \"<companion name>\", \"what\": \"<the order>\"}")
            command = None
        else:
            command = {"who": str(command["who"]).strip(),
                       "what": str(command.get("what") or "").strip()}
    return names, move, resting, enchanting, quest, zone, casting, command, errors


def _run_set1(db, snap, player_input):
    """Set 1 stage: JSON call, scene validation, one strict retry.

    Unknown names get one chance to be corrected, then are dropped (the
    remaining valid intents still play). An all-empty sheet that ignores a
    scene entity named in the input also gets one retry. Returns the legacy
    s1 dict: entity categories 'y;Name;Name', move 'y;N', time 'y',
    quest 'y;Quest name;step', zone '<zone name or empty>'."""
    prompt = build_set1_prompt(db, snap, player_input)
    allowed = _scene_name_set(snap)
    low_input = player_input.lower()
    zone_names = engine.zone_names((snap.get("cell") or {}).get("layout"))

    def attempt(reply_text):
        obj, err = _extract_json(reply_text)
        if obj is None:
            return None, err
        names, move, resting, enchanting, quest, zone, casting, command, errors = _normalize_set1(obj)
        unknown = []
        for key in SET1_ENTITY_KEYS:
            good = []
            for n in names[key]:
                canon = _canon_name(n, allowed)
                if canon is None:
                    unknown.append(n)
                elif canon not in good:
                    good.append(canon)
            names[key] = good
        if unknown:
            errors.append("unknown entity names: " + ", ".join(unknown)
                          + " — use only names listed in the scene, or []")
        if zone is not None:
            if not zone_names:
                zone = None                    # no chart — nothing to validate against
            else:
                canon = _canon_name(zone, zone_names)
                if canon is None:
                    errors.append("unknown zone: " + repr(zone) + " — use a zone "
                                  "name from the scene's Zones list, or null")
                    zone = None
                else:
                    zone = canon
        if command is not None:
            canon = _canon_name(command["who"], allowed)
            if canon is None:
                errors.append("unknown companion: " + command["who"]
                              + " — use only names listed in the scene, or null")
                command = None
            else:
                command["who"] = canon
        empty = (not any(names.values()) and not move and not resting
                 and not enchanting and not casting and not quest and not zone
                 and command is None)
        if empty and any(nm.lower() in low_input for nm in allowed):
            errors.append("every answer is empty, but the input names an entity "
                          "from the scene — re-read the scene and the input")
        return (names, move, resting, enchanting, quest, zone, casting, command), ("; ".join(errors) if errors else None)

    result, err = None, None
    for attempt_number in range(2):
        text = prompt
        if attempt_number:
            text = prompt + (f"\n\nYour previous reply was rejected: {err}. "
                             "Reply with ONLY the JSON object.")
        reply = llm.generate(text, use_reasoning=False, json_mode=True)
        result, err = attempt(reply["text"])
        if err is None:
            break
        if attempt_number == 1:
            # second rejection: keep what parsed, minus the rejected names
            print(f"[question_tree] Set 1 degraded — {err}", file=sys.stderr)
    if result is None:
        raise StageFailed("Set 1 unparseable after retry")

    names, move, resting, enchanting, quest, zone, casting, command = result
    s1 = {}
    for key in SET1_ENTITY_KEYS:
        s1[key] = "y;" + ";".join(names[key]) if names[key] else ""
    s1["move"] = f"y;{move}" if move else ""
    s1["time"] = "y" if resting else ""
    s1["enchant"] = "y" if enchanting else ""
    s1["cast"] = f"y;{casting}" if casting else ""
    s1["quest"] = f"y;{quest['name']};{quest['step']}" if quest else ""
    s1["zone"] = zone or ""
    s1["command"] = ({"who": command["who"], "what": command["what"]}
                     if command else None)
    print(f"[question_tree] SET1: {json.dumps(s1)}", file=sys.stderr)
    return s1



# =============================================================================
# SET 2 — Per-Category Routing
# =============================================================================

SET2_CATEGORY_SCHEMA = {
    "npc":      '{"action": "talk | trade | threaten | de-escalate | inspect"}',
    "critter":  '{"action": "tame | inspect"}',
    "command":  '{"kind": "combat | spell | fetch | hand | hold | stay | follow | unclear", "target": "<exact name of the person or creature the order is aimed at, or null>", "move": "<exact attack move or attack spell name the companion would use, or null>", "spell": "<exact known spell name, or null>", "item": "<exact item name, or null>"}',
    "plant":    '{"action": "harvest | inspect"}',
    "combat":   '{"move": "the exact attack move or spell name the player would use, or \\"first\\""}',
    "cast":     '{"target": "<exact name of the person or creature the spell affects, or null when it affects the caster or nothing in particular>"}',
    "building": '{"action": "enter | leave"}',
    "item":     '{"actions": {"<exact item name>": "pick-up | drop | use | equip | unequip | take-from | give-to"}}',
    "item.from": "<when an action is take-from: the exact NPC name holding the item, or null>",
    "item.to":   "<when an action is give-to: the exact NPC name receiving the item, or null>",
    "puzzle":    '{"solution": "<the player\'s method, one or two sentences — what they actually do and with what>", "creative": true | false, "why": "<when creative is true: one line why the method plausibly works in the fiction; else null>"}',
    "move":     '{"chasing": true | false, "chaser": "<exact name or null>", "chasee": "<exact name or null>"}',
    "time":     '{"duration": "a short phrase"}',
    "quest":    '{"done": true | false, "how": "a few words"}',
    # quest.done doctrine lives in SET2_RULES: kill steps need the target dead/gone,
    # talk steps need the conversation to have covered the ask; when in doubt, false.
    "enchant":  '{"item": "<exact name of the item being enchanted>", "new-name": "<new name, or null to keep the current one>", "new-description": "<1-2 sentences describing the enchanted item>", "enchantment-damage": <integer damage bonus for weapons, or null>, "stat-bonuses": {"<stat>": <integer>, ...}, "overwrite": true | false}',
}

ENCHANT_GUIDELINES = """Enchantment guidelines (for the "enchant" category):
- item: the exact name of an item the player carries, wears, or has on the ground in this cell.
- new-name: an evocative name fitting the enchantment's theme. It may keep the item's base noun (an enchanted shortsword may still be called a shortsword) or rename it outright. No numbers, no "+", no stat words like "strong" or "greater".
- new-description: 1-2 sentences of physical description of the enchanted item — what visibly changed (a glow, an etching, a color, a cold or warm touch). No numbers or stats in the description.
- enchantment-damage: weapons only; null for anything else. How much extra damage the enchantment adds: 1-3 for a minor enchantment, 4-6 for a major one. 0 means the damage does not change.
- stat-bonuses: an object mapping stat names to integers, chosen to fit the item's kind: weapons suit strength or agility; armor suits fortitude, vitality, damage_reduction, or spell_damage_reduction (spell absorption); tools and trinkets suit their use (arcana for a casting focus, charisma for a showpiece). Keep each value modest — usually 1 to 3.
- overwrite: true only when the item is already enchanted AND the player has explicitly confirmed overwriting the old enchantment. Otherwise false."""

COMMAND_GUIDELINES = """Command guidelines (for the "command" category — the player orders the npc companion marked as traveling with him):
- The command names WHO takes the order. Orders aimed at anyone else — an ordinary npc, a pet, a monster — are not commands.
- kind is what the companion does next:
  * "combat": the companion attacks. Fill target with the exact enemy name; fill move with the exact attack move or attack spell the companion would use, copied from its scene entry — null to let it pick its own.
  * "spell": the companion casts a known spell. Fill spell with the exact spell name and target with the exact person or creature it affects (null when it affects the companion itself or nothing in particular).
  * "fetch": the companion goes and takes a specific item into their keeping. Fill item with the exact item name.
  * "hand": the companion hands the player a specific item they already hold. Fill item with the exact item name.
  * "hold": the companion takes or carries a specific item from the player. Fill item with the exact item name.
  * "stay" / "follow": positioning only — the companion waits where it stands or falls in behind the player. No other fields.
  * "unclear": the input does not amount to one clear order. Leave the other fields empty.
- The companion only acts on what it could plausibly do: it must be able to see or reach the target, the item, or the spell. An order that names something out of reach still gets the kind — the Set 3 judge rules whether the companion can carry it out."""

SET2_RULES = """Rules:
- Include one key per fired category, using exactly the shapes above — no other keys.
- Names copied exactly from the scene; never invent names.
- item.actions: one entry per item the player's input acts on. "take-from" = the player takes an item off an NPC who is giving it up (a quest turn-in or a demanded hand-over); "give-to" = the player hands an item they carry to an NPC. Set item.from / item.to to the exact NPC name for those two actions.
- puzzle: one entry per puzzle the player's input acts on. "solution" describes what the player actually does; "creative" is true when the input's method is not among the mechanism's apparent solutions — judge creatively: a method the player invented still counts when it plausibly works within the fiction (the mechanism's material, weight, height, and the tools and magic the player has). Set puzzle.why to one line explaining why. When in doubt whether the method could work, set creative=false. A method that advances only part of a multi-part mechanism is still a valid attempt — describe it in "solution" and let the Set 3 judge rule how far it got.
- command: the player gives one order to the npc companion marked as traveling with him. kind is what the companion does: "combat" (attack a target with moves or attack spells), "spell" (cast a known spell), "fetch" (go take a specific item into their keeping), "hand" (hand the player a specific item they hold), "hold" (take or carry a specific item from the player), "stay" (wait here), "follow" (fall in behind the player), "unclear" (no order can be told from the input). Fill the subfields the kind needs and null the rest: target = the exact name of the person or creature the order is aimed at (combat, spell); move = the exact attack move or attack spell name the companion would use (combat); spell = the exact known spell name (spell); item = the exact item name (fetch, hand, hold).
- move.chasing: true only when the input has one entity chasing another.
- quest.done: does the scene genuinely support the step being complete — right action, right place, right time? Judge by the step's stated task, never by the player's claim alone:
  * KILL/SLAY/DEFEAT: done=true ONLY when the target is dead or gone from the scene (a KILL notice, or the target absent). Wounding, driving off, or mid-fight is NOT done.
  * CAPTURE/CATCH/SEIZE/ARREST (alive): done=true ONLY when the scene shows the target actually taken — a tamed critter is claimed, a person is in the player's custody or delivered. Dead is NOT captured; wild-at-large is NOT captured.
  * BRING BACK / RETRIEVE / COLLECT an item: done=true ONLY when the item is genuinely in the player's keeping in this scene. Promised, spotted, or on its way is NOT brought back.
  * DELIVER / HAND OVER / RETURN an item: done=true ONLY when the scene shows the item actually changing hands to the recipient. Still carried, or dropped nearby, is NOT delivered. Once the recipient holds it, NOT being carried by the player any more is proof of delivery, not a reason to say false.
  * ESCORT / GUIDE: done=true ONLY when the escorted party is alive and present with the player at the destination.
  * TALK / REPORT / INSPECT: done=true only when the conversation or inspection actually covered what the step asks — beginning, offering, or half-listening is not completing.
  * EXPLORE / FIND: done=true only when the scene shows the place actually reached or the thing actually found.
  When in doubt, done=false. The engine fact-checks kill, capture, escort, retrieve, and deliver steps against the database and refuses steps whose facts do not hold — a wrong done=true is rejected, so never guess."""


def build_set2_prompt(db, snap, player_input, s1):
    """Set 2: one JSON category object per category that fired in Set 1.
    Returns (prompt, active_categories) or (None, []) on narration turns."""
    active = [key for key in SET1_ENTITY_KEYS if s1.get(key)]
    for key in ("move", "time", "quest", "enchant", "cast", "command"):
        if s1.get(key):
            active.append(key)
    if not active:
        return None, []

    lines = [
        "You route the fired categories of one player action in a text RPG. "
        "Answer with ONLY a JSON object.",
        "",
        "## Category Shapes",
    ]
    for key in active:
        lines.append(f'- "{key}": {SET2_CATEGORY_SCHEMA[key]}')
    lines += ["", SET2_RULES, ""]
    if "enchant" in active:
        lines += [ENCHANT_GUIDELINES, ""]
    if "command" in active:
        lines += [COMMAND_GUIDELINES, ""]
    lines += ["## Scene",
              _build_cell_table_light(db, snap), "",
              "## Player",
              _build_player_line(db, snap), "",
              f"## Player Input\n{player_input}", "",
              "## Set 1 Answers"]
    for key in active:
        lines.append(f"- {key}: {s1[key]}")
    return "\n".join(lines), active


def _parse_set2(db, obj, active, snap):
    """Set 2 JSON -> flat legacy-key dict + error string (or None).

    Chase names are canonicalized against the scene; unknown ones are errors
    (the retry fixes them; a second rejection keeps chasing=false)."""
    errors = []
    s2 = {}

    def section(key):
        val = obj.get(key)
        if val is None:
            return {}
        if isinstance(val, dict):
            return val
        errors.append(f"'{key}' must be an object")
        return {}

    if "npc" in active:
        s2["npc.action"] = str(section("npc").get("action") or "").strip().lower()
    if "critter" in active:
        s2["critter.action"] = str(section("critter").get("action") or "").strip().lower()
    if "plant" in active:
        s2["plant.action"] = str(section("plant").get("action") or "").strip().lower()
    if "combat" in active:
        s2["combat.move"] = str(section("combat").get("move") or "").strip()
    if "cast" in active:
        s2["cast.target"] = str(section("cast").get("target") or "").strip()
    if "command" in active:
        cmd = section("command")
        kind = str(cmd.get("kind") or "").strip().lower()
        if kind not in ("combat", "spell", "fetch", "hand", "hold", "stay",
                        "follow", "unclear"):
            kind = "unclear"
        s2["command.kind"] = kind
        s2["command.target"] = str(cmd.get("target") or "").strip()
        s2["command.move"] = str(cmd.get("move") or "").strip()
        s2["command.spell"] = str(cmd.get("spell") or "").strip()
        s2["command.item"] = str(cmd.get("item") or "").strip()
    if "building" in active:
        s2["building.action"] = str(section("building").get("action") or "").strip().lower()
    if "item" in active:
        actions = section("item").get("actions")
        if not isinstance(actions, dict):
            errors.append("'item.actions' must be an object mapping item names to actions")
            actions = {}
        flat, from_hint, to_hint = {}, None, None
        for k, v in actions.items():
            k = str(k).strip()
            if isinstance(v, dict):
                # nested shape: {"Stolen Ledger": {"action": "give-to", "to": "Edda"}}
                act = str(v.get("action") or v.get("act") or "").strip().lower()
                frm = str(v.get("from") or "").strip() or None
                to = str(v.get("to") or v.get("recipient") or "").strip() or None
            else:
                # string shape — may itself be a stringified dict
                raw = str(v).strip()
                act = raw.lower()
                frm = to = None
                if raw.startswith("{") and raw.endswith("}"):
                    try:
                        nested = json.loads(raw.replace("'", '"'))
                        if isinstance(nested, dict):
                            act = str(nested.get("action") or "").strip().lower()
                            frm = str(nested.get("from") or "").strip() or None
                            to = str(nested.get("to") or nested.get("recipient") or "").strip() or None
                    except (ValueError, TypeError):
                        pass
            flat[k] = act
            if k.lower() not in ("to", "recipient", "give-to", "hand-to", "to_npc"):
                from_hint = from_hint or frm
                to_hint = to_hint or to
        s2["item.actions"] = flat
        s2["item.from"] = str(section("item").get("from") or "").strip() or from_hint
        s2["item.to"] = str(section("item").get("to") or "").strip() or to_hint
    if "move" in active:
        chase = section("move")
        chasing = bool(chase.get("chasing"))
        chaser = _canon_name(chase.get("chaser"), _scene_name_set(snap)) if chasing else None
        chasee = _canon_name(chase.get("chasee"), _scene_name_set(snap)) if chasing else None
        dropped = False
        if chasing and (chaser is None or chasee is None):
            # scene-foreign chase pair: the chase does not happen; the writer
            # gets a CLARIFY beat instead of a guessed pair
            chasing, dropped = False, True
        s2["move.chasing"] = chasing
        s2["move.chaser"] = chaser or ""
        s2["move.chasee"] = chasee or ""
        s2["move.chase_dropped"] = dropped
    if "time" in active:
        s2["time.duration"] = str(section("time").get("duration") or "").strip()
    if "quest" in active:
        quest = section("quest")
        s2["quest.done"] = bool(quest.get("done"))
        s2["quest.how"] = str(quest.get("how") or "").strip()
    if "puzzle" in active:
        pz = section("puzzle")
        sol = str(pz.get("solution") or "").strip()
        creative = bool(pz.get("creative"))
        why = str(pz.get("why") or "").strip() if not isinstance(pz.get("why"), bool) else ""
        if not sol:
            errors.append("'puzzle.solution' must describe what the player does")
        s2["puzzle.solution"] = sol
        s2["puzzle.creative"] = creative
        s2["puzzle.why"] = why
    if "enchant" in active:
        ench = section("enchant")
        item = str(ench.get("item") or "").strip()
        table, row = engine._find_item(db, item) if item else (None, None)
        if row is None:
            errors.append(f"'{item or '?'}' is not a known item — the enchantment "
                          f"needs the exact name of a real item")
        elif not _enchant_target_reachable(db, snap, row, item):
            # real item, but not something the player can enchant right now
            s2["enchant.dropped"] = (f"{row['name']} is not something the player "
                                     f"carries, wears, or has in this cell")
        else:
            stats = ench.get("stat-bonuses")
            if not isinstance(stats, dict):
                stats = {}
            clean_stats = {}
            for k, v in stats.items():
                try:
                    clean_stats[str(k).strip()] = int(v)
                except (TypeError, ValueError):
                    errors.append(f"stat bonus '{k}' must be a whole number")
            dmg = ench.get("enchantment-damage")
            if dmg is not None:
                try:
                    dmg = int(dmg)
                except (TypeError, ValueError):
                    errors.append("'enchantment-damage' must be a whole number or null")
                    dmg = None
            s2["enchant.data"] = {
                "item": row["name"],
                "new-name": str(ench.get("new-name") or "").strip() or None,
                "new-description": str(ench.get("new-description") or "").strip() or None,
                "damage": dmg,
                "stat-bonuses": clean_stats,
                "overwrite": bool(ench.get("overwrite")),
            }
    return s2, ("; ".join(errors) if errors else None)


def _enchant_target_reachable(db, snap, row, item_name):
    """True when the player carries, wears, or has the item on the ground here."""
    p = snap["player"]
    holder = str(row.get("holder") or "")
    if holder == p["name"] or holder == snap["key"]:
        return True
    return any((p.get(col) or "") == item_name for col in engine.SLOT_COLUMNS)



# =============================================================================
# SET 3 — Execution Fields + Writer Context
# =============================================================================

def build_set3_fields(pathway, db, snap, target):
    """Execution field spec for the primary pathway: (key, kind, question).

    kind 'gate'  -> the model answers {"passed": bool, "reason": str}
    kind 'value' -> the model answers the value itself (a string)
    `target` is the pathway's primary entity name (first named target), or
    None. Pathways with no execution fields (MOVE has one, TIME/QUEST/ITEM
    route entirely from Set 2) return an empty list."""
    fields = []
    def gate(key, question):
        fields.append((key, "gate", question))
    def value(key, question):
        fields.append((key, "value", question))

    if pathway == "TRADE":
        value("trade.item", "Which item exactly is bought or sold? (exact name)")
        gate("trade.has-it", f"Does {target} have it and want to trade it right now?")
    elif pathway == "THREATEN":
        gate("threaten.backs-down",
             f"Given {target}'s nature and personality, will they back down?")
    elif pathway == "DE-ESCALATE":
        gate("deesc.stands-down",
             f"Given {target}'s personality and situation, will they stand down?")
    elif pathway == "TAME":
        gate("tame.reqs", f"Does the player have what {target}'s tame requirements ask for?")
        value("tame.how", f"How are they winning {target}'s trust? (a few words)")
    elif pathway == "HARVEST":
        gate("harvest.reach",
             f"Is {target} in reach and safe to pick from where the player stands?")
    elif pathway == "CAST":
        value("cast.how", "How is the spell being cast? (a few words)")
    elif pathway == "PUZZLE":
        gate("puzzle.solved",
             "Does this attempt solve the puzzle COMPLETELY — given the parts "
             "the scene's Puzzles list already records as worked, does the "
             "whole mechanism yield now? passed=true only when it does. Judge "
             "the method against the mechanism's nature and the player's "
             "means; a method not on the obvious list still passes when it "
             "plausibly works in the fiction. A method that works only part "
             "of it is NOT passed=true — answer passed=false and name the "
             "part in puzzle.part.")
        value("puzzle.part",
              "Which part (pit, lock, mechanism) does this attempt advance, if "
              "it does not solve the whole puzzle? A few words; null when it "
              "solves everything or works nothing.")
    elif pathway == "MOVE":
        gate("move.blocked",
             "Is there a clear, in-fiction reason the player cannot move that way "
             "right now? (passed true = there IS a reason, the move is refused)")
    elif pathway == "COMBAT":
        gate("attack.landed",
             "Does the player's blow land? (position, awareness, the target's dodging)")
        row, table = None, None
        for t in ("npcs", "monsters"):
            row = engine._get_row_by_name(db, t, target)
            if row is not None:
                table = t
                break
        if row is not None and table == "monsters":
            emoves = [m.get("name") for m in engine._combatant_moves(db, target, row)
                      if m.get("name")]
            value("enemy.move",
                  f"With which of its moves does {target} strike? "
                  f"(exact name from: {', '.join(emoves) or 'none'}; if none fits: first)")
        if row is not None:
            gate("enemy.counter", f"Does {target} get a counter-attack this turn?")
    elif pathway == "COMMAND":
        kind = str(target or "").strip().lower()
        if kind in ("combat", "spell"):
            gate("command.reach",
                 "Can the companion actually reach the target and carry the "
                 "order out from where they stand? passed=false when the target "
                 "is out of reach, behind the companion, or otherwise beyond "
                 "them this turn.")
        elif kind == "fetch":
            gate("command.fetch",
                 "Can the companion reach the item and take it into their "
                 "keeping from where they stand? passed=false when the item is "
                 "held or worn by someone, out of reach, or not in this cell.")
        elif kind == "hold":
            gate("command.hold",
                 "Is the item in the player's keeping right now, so the "
                 "companion can take it? passed=false when the player does not "
                 "have it.")
        elif kind == "hand":
            gate("command.hand",
                 "Does the companion already hold the item, so they can hand "
                 "it over? passed=false when they do not.")
    elif pathway == "BUILDING":
        gate("building.open", f"Is {target} open and accessible right now?")
    elif pathway == "INSPECT":
        value("inspect.detail", "What do they find or notice? (1-2 sentences)")
    return fields


def build_set3_prompt(db, snap, player_input, pathway, fields, focus_names=None):
    """Set 3: execution fields as one JSON object — the keyed gate/value
    contract. TALK no longer passes through here: the npc-engine owns the
    NPC's voice (see npc_speaker.speak_turn)."""
    lines = [
        "You adjudicate one player action in a text RPG. Answer each question as "
        "one key of a single JSON object — no other keys.",
        "",
        "Gate questions answer: {\"passed\": true or false, \"reason\": \"a few words\"}",
        "Value questions answer with the value itself, as a string.",
        "Names copied exactly from the scene; never invent names.",
        "",
        "## Scene",
        _build_cell_table_full(db, snap, focus_names), "",
        f"## Player Input\n{player_input}", "",
        "## Questions",
    ]
    for i, (key, kind, text) in enumerate(fields, 1):
        shape = '{"passed": ..., "reason": "..."}' if kind == "gate" else "a string"
        lines.append(f"{i}. {key} ({shape}): {text}")
    lines.append("\nAnswer with ONLY the JSON object.")
    return "\n".join(lines), fields


def _parse_set3(obj, fields):
    """Set 3 JSON -> legacy r2 strings + error string (or None).

    Gates serialize to the executor's 'y;reason' / 'n;reason' form so
    _parse_gate_answer and every executor branch stay unchanged."""
    r2 = {}
    errors = []
    if (len(fields) == 1 and not any(k in obj for k, _kind, _q in fields)
            and isinstance(obj, dict) and "passed" in obj):
        # the single-gate collapse: the model answered the one question
        # without nesting it under its key
        obj = {fields[0][0]: obj}
    for key, kind, _question in fields:
        if key not in obj:
            continue
        val = obj[key]
        if kind == "gate":
            if isinstance(val, dict):
                passed = bool(val.get("passed"))
                reason = str(val.get("reason") or "").strip()
                r2[key] = ("y" if passed else "n") + (f";{reason}" if reason else "")
            elif isinstance(val, bool):
                r2[key] = "y" if val else "n"
            else:
                errors.append(f"'{key}' must be an object with 'passed' and 'reason'")
        elif val is None:
            r2[key] = ""          # JSON null = no value; downstream reads empty
        elif isinstance(val, (str, int, float)):
            r2[key] = str(val).strip()
        else:
            errors.append(f"'{key}' must be a string value")
    return r2, ("; ".join(errors) if errors else None)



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


_ZONE_ENTITY_TABLES = (("npcs", "npc"), ("monsters", "monster"),
                       ("critters", "critter"), ("plants", "plant"),
                       ("buildings", "building"), ("puzzles", "puzzle"))


def _entity_full_line(db, table, label, row):
    """One entity's full-detail block for the writer's expanded zone."""
    name = row["name"]
    tags = []
    if table == "npcs":
        tags.append("hostile" if row.get("is_hostile") else (row.get("role") or "npc"))
        if row.get("sex"):
            tags.append(str(row["sex"]))
        if row.get("active") == 1 and not row.get("is_hostile"):
            tags.append("travels with the player")
        if row.get("current_hp") is not None:
            # npcs have no max_hp column — their max is 100+10*vitality
            # (engine._base_max_hp); rendering row.get('max_hp') told the
            # writer "hp 130/None" for every npc (#205)
            tags.append(f"hp {row.get('current_hp')}/{engine._base_max_hp(row)}")
    elif table == "monsters":
        if row.get("current_hp") is not None:
            tags.append(f"hp {row.get('current_hp')}/{row.get('max_hp')}")
        if row.get("agility") is not None:
            tags.append(f"agi {row.get('agility')}")
    elif table == "critters":
        if row.get("tamed"):
            tags.append("tamed")
        elif row.get("tameable"):
            tags.append("tameable")
    elif table == "plants":
        tags.append("harvest ready" if row.get("harvest_ready")
                    else f"cooldown {row.get('current_cooldown') or 0}")
    elif table == "puzzles":
        tags.append("solved" if row.get("solved") == 1 else "unsolved")
    head = f"- {name} ({label}" + (f" — {', '.join(tags)})" if tags else ")")
    lines = [head]
    desc = str(row.get("description") or "").strip()
    if desc:
        lines.append(f"    {desc}")
    if table == "npcs":
        if row.get("personality"):
            lines.append(f"    personality: {row['personality']}")
        gear = []
        if row.get("equipped_weapon"):
            gear.append(f"weapon: {row['equipped_weapon']}")
        for slot in ("head", "chest", "shoulders", "arms", "hands", "legs", "feet"):
            worn = row.get(f"armor_{slot}")
            if worn:
                gear.append(f"{slot}: {worn}")
        if gear:
            lines.append(f"    gear: {', '.join(gear)}")
        held = [r2[0] for t in engine.HOLDABLE_TABLES
                for r2 in db.execute(f"SELECT name FROM {t} WHERE holder=?", (name,))]
        if held:
            lines.append(f"    holding: {', '.join(held)}")
    return "\n".join(lines)


def _build_writer_scene(db, snap, detail_zones=()):
    """Zone-grouped scene for the narrator: every zone with its description,
    entities grouped under the zone they belong to. Zones in detail_zones (the
    player's zone + the zones the action touched this turn) get full detail;
    the others get one line each. Cells without a zone chart fall back to the
    flat compact summary."""
    cell = snap["cell"]
    zones = engine.zone_names(cell.get("layout"))
    if not zones:
        # no zone chart: the flat summary is all there is — say so, so the
        # writer knows the list is complete and nothing may be added to it
        return (context.get_compact_cell_summary(db, snap["x"], snap["y"])
                + "\n(That is the whole cell. Nothing else is here.)")
    descs = snap.get("zone_descriptions") or {}
    pz = str((snap.get("player") or {}).get("location_in_cell") or "").strip()
    detail = {z.lower() for z in detail_zones}
    if pz:
        detail.add(pz.lower())

    out = [f"Cell ({snap['key']}) — {cell.get('region')}, {cell.get('terrain')}"]
    zone_line = ", ".join(z + (" [PLAYER IS HERE]" if pz.lower() == z.lower() else "")
                          for z in zones)
    out.append(f"Zones: {zone_line}")
    if cell.get("layout"):
        out.append("Connections:")
        out.append(str(cell["layout"]))

    # group the cell's entities by their location_in_cell
    groups = {}
    for table, label in _ZONE_ENTITY_TABLES:
        for row in snap.get(table) or []:
            if table == "npcs" and row.get("is_player"):
                continue
            loc = str(row.get("location_in_cell") or "").strip()
            groups.setdefault(loc, []).append((table, label, row))

    for z in zones:
        ents = []
        for loc in list(groups):
            if loc.lower() == z.lower():
                ents += groups.pop(loc)
        d = str(descs.get(z) or "").strip()
        head = f"### {z}" + (f" — {d}" if d else "")
        if pz.lower() == z.lower():
            head += "  [PLAYER IS HERE]"
        out.append(head)
        if not ents:
            out.append("(nothing here)")
        elif z.lower() in detail:
            for table, label, row in ents:
                out.append(_entity_full_line(db, table, label, row))
        else:
            for table, label, row in ents:
                out.append(f"- {row['name']} ({label})")
    for loc, ents in groups.items():
        out.append(f"### {loc or '(unplaced)'}")
        for table, label, row in ents:
            out.append(f"- {row['name']} ({label})")
    if snap.get("floor"):
        out.append("Items on the floor: "
                   + "; ".join(str(r["name"]) for r in snap["floor"]))
    return "\n".join(out)


def build_write_prompt(db, snap, player_input, events, detail_zones=()):
    lines = [CORE_PROMPT.rstrip(), ""]
    p_name = str((snap.get("player") or {}).get("name") or "").strip()
    if p_name:
        lines += [f"The player character is named {p_name}. Any engine line or "
                  f"scene entry that uses this name means the player: render it "
                  f"as \"you\"/\"your\" in the prose, never as a third person, "
                  f"and never invent another character to be the one it happens to.\n"]
    if any("WORLD EDGE" in e for e in events):
        lines += ["IMPORTANT: a WORLD EDGE result is in the list below. The player's position did"
                  " NOT change this turn. Describe only the blocked edge of the mapped world, never"
                  " a new scene.\n"]
    lines.append("=== THIS TURN'S EVENTS, IN ORDER ===")
    if not events:
        lines += ["(Nothing happened this turn.)",
                  f"AMBIENT FOCUS for this turn: {_ambient_seed(db, snap)}",
                  "Write one fresh ambient beat along the focus — advance the light, sound, weather, "
                  "or passing activity. Previously described elements may evolve (the light moves, a "
                  "stall closes); they may not be restated unchanged."]
    for e in events:
        lines += [e, ""]
    prev = db.execute("SELECT player_input, narration, x, y FROM turn_history ORDER BY id DESC LIMIT 1").fetchone()
    if prev:
        # verbatim, so the writer plays off the established wording and
        # never restates what was already narrated. The cell coordinates ride
        # along: when they differ from the current cell, the writer can SEE
        # that the scene changed instead of guessing from the prose.
        same = f"{prev[2]},{prev[3]}" == snap["key"]
        head = ("=== PREVIOUS TURN (verbatim — a wording reference only; never repeat it) ==="
                if same else
                f"=== PREVIOUS TURN (verbatim — the player was in cell ({prev[2]},{prev[3]}), "
                f"NOT here; its people and scenery are gone. Wording reference only.) ===")
        lines += [head, f"PLAYER: {prev[0]}", f"DM: {prev[1] or ''}", ""]
    lines.append(context.render_chunk(db, "player"))
    lines.append("")
    lines.append("=== SCENE — THE CELL'S ZONES ===")
    lines.append("Every zone of the cell is listed with its description. Entities are "
                   "grouped under the zone they belong to: the player's zone and the zones "
                   "the action touched this turn carry full detail, the others one line "
                   "each. Zone names are the cell's place names — use them in your prose.")
    lines.append(_build_writer_scene(db, snap, detail_zones))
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


def _call_stage_json(prompt, parse_fn, stage):
    """One JSON-mode model call plus one strict retry.

    parse_fn(obj) -> (result, error). The retry shows the model the exact
    rejection reason. A second rejection raises StageFailed — a malformed
    sheet is never coerced into values."""
    _report_stage(stage)
    result, err = None, "no attempt yet"
    for attempt_number in range(2):
        text = prompt
        if attempt_number:
            text = prompt + (f"\n\nYour previous reply was rejected: {err}. "
                             "Reply with ONLY the JSON object.")
        reply = llm.generate(text, use_reasoning=False, json_mode=True)
        obj, jerr = _extract_json(reply["text"])
        if obj is None:
            result, err = None, jerr
        else:
            result, err = parse_fn(obj)
        if err is None:
            return result
        print(f"[question_tree] {stage} rejected — retrying once ({err})", file=sys.stderr)
    raise StageFailed(f"{stage} unparseable after retry: {err}")


def run_turn(player_input, db, extra_events=()):
    """Run the 3-set DM turn. Returns narration text. Raises StageFailed.

    `extra_events` are plain-text facts the caller already resolved (a
    companion swap, say) that the writer must stage but not decide — they
    are appended to this turn's events before the WRITE stage."""
    snap = take_snapshot(db)
    p_name = snap["player"]["name"]

    # === SET 1 — Entity Routing ===
    s1 = _run_set1(db, snap, player_input)

    # The R1 zone answer is where the player stands within the cell (in-cell
    # movement). A MOVE later in the turn overrides it with the destination
    # cell's entry zone — UNLESS the zone answer names a zone of the CURRENT
    # cell, in which case the player is moving within this cell, not leaving
    # it, and a same-turn cell MOVE is a misroute to suppress.
    _cell_zones = {str(z).strip().lower() for z in engine.zone_names(snap["cell"].get("layout"))}
    _in_cell_zone = bool(s1.get("zone")) and str(s1["zone"]).strip().lower() in _cell_zones
    if s1.get("zone"):
        db.execute("UPDATE npcs SET location_in_cell=? WHERE is_player=1",
                   (s1["zone"],))
        snap["player"] = dict(snap["player"], location_in_cell=s1["zone"])
    if _in_cell_zone and s1.get("move"):
        print(f"[question_tree] zone '{s1['zone']}' is in this cell — suppressing "
              f"the cell MOVE in the same turn (in-cell move, not a new cell).",
              file=sys.stderr)
        s1["move"] = ""

    # A command owns its item for this turn: the player is not handling it,
    # so the item category must not fire alongside it. The order's words are
    # all Set 1 has of the item name — scan them for the tagged items.
    _cmd = s1.get("command")
    if _cmd and s1.get("item"):
        _what = str(_cmd.get("what") or "").lower()
        _kept = [n for n in _extract_names(s1["item"])
                 if n.strip().lower() not in _what]
        if len(_kept) != len(_extract_names(s1["item"])):
            s1["item"] = "y;" + ";".join(_kept) if _kept else ""

    # === SET 2 — Per-Category Routing ===
    s2_prompt, s2_active = build_set2_prompt(db, snap, player_input, s1)
    s2 = {}
    if s2_prompt is not None:
        s2 = _call_stage_json(s2_prompt,
                              lambda obj: _parse_set2(db, obj, s2_active, snap), "Set 2")
        print(f"[question_tree] SET2: {json.dumps(s2)}", file=sys.stderr)

    # === Map Set 1+2 into the executor-compatible dict `a` ===
    # Set 1 names are scene-validated already; Set 2 carries the routing detail.
    a = {}
    events = []
    a["move"] = s1.get("move", "")
    a["time"] = s1.get("time", "")
    a["building"] = s1.get("building", "")
    a["item"] = s1.get("item", "")
    a["items"] = s1.get("item", "")          # executor checks both keys
    a["quest-step"] = s1.get("quest", "")
    a["cast"] = s1.get("cast", "")
    a["puzzle"] = s1.get("puzzle", "")

    # NPC interaction → type from Set 2, names from validated Set 1
    if s1.get("npc"):
        type_map = {"talk": "talk", "trade": "trade", "threaten": "threaten",
                    "de-escalate": "de-escalate", "inspect": "inspect"}
        exec_key = type_map.get(s2.get("npc.action", ""), "talk")
        a[exec_key] = "y;" + s1["npc"][2:]

    # Critter interaction → action from Set 2
    if s1.get("critter"):
        cri_type = s2.get("critter.action", "")
        if cri_type == "tame":
            a["tame"] = "y;" + s1["critter"][2:]
        elif cri_type == "inspect":
            a["inspect"] = "y;" + s1["critter"][2:]
        else:
            events.append(f"CLARIFY — the intent with {s1['critter'][2:]} is unclear "
                          f"({cri_type or 'no action named'}); "
                          f"only taming and inspecting apply to critters.")

    # Plant interaction → action from Set 2
    if s1.get("plant"):
        if s2.get("plant.action", "") == "harvest":
            a["harvest"] = "y;" + s1["plant"][2:]
        else:
            a["inspect"] = "y;" + s1["plant"][2:]

    # Command → the companion order: Set 1 names the companion and the order,
    # Set 2 shapes what it is; the executor runs it
    if s1.get("command"):
        a["command"] = s1["command"]
        if s2.get("command.kind"):
            a["command.kind"] = s2["command.kind"]
        if s2.get("command.target"):
            a["command.target"] = s2["command.target"]
        if s2.get("command.move"):
            a["command.move"] = s2["command.move"]
        if s2.get("command.spell"):
            a["command.spell"] = s2["command.spell"]
        if s2.get("command.item"):
            a["command.item"] = s2["command.item"]

    # Combat → targets from Set 1, move/spell from Set 2
    if s1.get("combat"):
        a["attack"] = "y;" + s1["combat"][2:]
        if s2.get("combat.move"):
            a["attack.move"] = s2["combat.move"]

    # Enchantment → item + new values, both from Set 2
    if s1.get("enchant"):
        data = s2.get("enchant.data")
        if data:
            a["enchant"] = "y;" + data["item"]
            a["enchant.data"] = data
        else:
            events.append(f"CLARIFY — {s2.get('enchant.dropped') or 'no item was named'}; "
                          f"the enchantment does not happen.")

    # Chase from Set 2 (if move was active)
    if s2.get("move.chasing"):
        a["chase"] = f"y;{s2['move.chaser']} - {s2['move.chasee']}"
    elif s2.get("move.chase_dropped"):
        events.append("CLARIFY — a chase was named but the chaser or chasee is not "
                      "in this scene; no chase happens.")

    # Range list: all NPCs in the cell (for validation)
    a["range-npcs"] = "y;" + ";".join(
        r["name"] for r in snap["npcs"] if not r.get("is_player"))

    # === MOVE TARGET ===
    move_target = None
    if _parse_affirmation(a.get("move")) is True:
        move_target = _move_target(db, snap, _extract_names(a.get("move")))

    # === SET 3 — Execution Fields (primary pathway only) ===
    primary_pw = None
    for key in ("talk", "trade", "threaten", "de-escalate"):
        if _parse_affirmation(a.get(key)) is True:
            primary_pw = key.upper()
            break
    if primary_pw is None and _parse_affirmation(a.get("puzzle")) is True:
        primary_pw = "PUZZLE"
    if primary_pw is None and _parse_affirmation(a.get("attack")) is True:
        primary_pw = "COMBAT"
    if primary_pw is None and isinstance(a.get("command"), dict):
        primary_pw = "COMMAND"
    if primary_pw is None and _parse_affirmation(a.get("cast")) is True:
        primary_pw = "CAST"
    if primary_pw is None and _parse_affirmation(a.get("harvest")) is True:
        primary_pw = "HARVEST"
    if primary_pw is None and _parse_affirmation(a.get("tame")) is True:
        primary_pw = "TAME"
    if primary_pw is None and _parse_affirmation(a.get("move")) is True:
        primary_pw = "MOVE"
    if primary_pw is None and _parse_affirmation(a.get("quest-step")) is True:
        primary_pw = "QUEST"

    # r2 carries Set 3 results plus the Set 2 values the executor reads
    r2 = {}
    if s2.get("time.duration"):
        r2["time.duration"] = s2["time.duration"]
    if s2.get("building.action"):
        r2["building.action"] = s2["building.action"]
    if s2.get("cast.target"):
        r2["cast.target"] = s2["cast.target"]
    if s2.get("puzzle.solution"):
        r2["puzzle.solution"] = s2["puzzle.solution"]
        if s2.get("puzzle.creative"):
            r2["puzzle.creative"] = "y"
        if s2.get("puzzle.why"):
            r2["puzzle.why"] = s2["puzzle.why"]
    if s2.get("item.actions"):
        r2["item.actions"] = s2["item.actions"]
        if s2.get("item.from"):
            r2["item.from"] = s2["item.from"]
        if s2.get("item.to"):
            r2["item.to"] = s2["item.to"]
    if s1.get("quest"):
        r2["quest.confirmed"] = "y" if s2.get("quest.done") else "n"
        if s2.get("quest.how"):
            r2["quest.how"] = s2["quest.how"]

    # the pathway's primary target name (first named entity), for Set 3 questions
    focus = None
    target = None
    primary_key = {"TALK": "talk", "TRADE": "trade", "THREATEN": "threaten",
                   "DE-ESCALATE": "de-escalate", "COMBAT": "attack",
                   "HARVEST": "harvest", "TAME": "tame"}.get(primary_pw or "")
    if primary_key:
        names = _extract_names(a.get(primary_key))
        if names:
            target = names[0]
        if primary_pw in ("TALK", "TRADE", "THREATEN", "DE-ESCALATE"):
            focus = names
    if primary_pw == "COMMAND":
        target = str(a.get("command.kind") or "").strip().lower()

    fields = build_set3_fields(primary_pw, db, snap, target) if primary_pw else []

    if primary_pw == "TALK" and focus:
        # The npc-engine owns the NPC's voice: context in, one speaking turn out.
        # A corpse has no voice — skip the speaking turn entirely (#91);
        # the executor below reports the absence instead.
        _focus_row = engine._get_row_by_name(db, "npcs", focus[0])
        if _focus_row is not None and (_focus_row.get("current_hp") or 0) <= 0:
            focus = None
    if primary_pw == "TALK" and focus:
        resp = npc_speaker.speak_turn(db, snap, focus[0], player_input)
        r2["talk.response"] = resp if resp.lower() not in ("no reply", "no response", "") else ""
        print(f"[question_tree] SET3 (npc_speaker): {r2['talk.response'][:120]!r}", file=sys.stderr)
    elif fields:
        s3_prompt, s3_fields = build_set3_prompt(db, snap, player_input, primary_pw, fields, focus)

        def _parse_with_required_gate(obj, fields, required):
            r, err = _parse_set3(obj, fields)
            missing = [k for k in required if not str(r.get(k, "")).strip()]
            if missing and not err:
                err = (f"the reply is missing the required question(s): "
                       f"{', '.join(missing)} — answer every question, "
                       f"including {missing[0]}")
            return r, err

        required = ["puzzle.solved"] if primary_pw == "PUZZLE" else []
        if required:
            r2.update(_call_stage_json(
                s3_prompt,
                lambda obj: _parse_with_required_gate(obj, s3_fields, required),
                "Set 3"))
        else:
            r2.update(_call_stage_json(s3_prompt,
                                       lambda obj: _parse_set3(obj, s3_fields), "Set 3"))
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
            events.append(f"CLARIFY — {who} is not in the same zone as the player; "
                          f"the player would have to get closer first.")
            return None
        return who

    # per-nature routing (R1 y + validated names + R2 details)
    if _parse_affirmation(a.get("cast")) is True:
        spell_names = _extract_names(a.get("cast"))
        spell = spell_names[0] if spell_names else ""
        known_spells = [str(s) for s in
                        json.loads(snap["player"].get("spells_known") or "[]")]
        canon = _canon_name(spell, known_spells)
        if canon is None:
            events.append(f"CLARIFY — '{spell or '?'}' is not one of "
                          f"{snap['player']['name']}'s known spells "
                          f"({', '.join(known_spells) or 'none'}); nothing is cast.")
        else:
            a["cast"] = f"y;{canon}"
            fired.append("CAST")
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
    if _parse_affirmation(a.get("puzzle")) is True:
        names = [n for n in _extract_names(a.get("puzzle")) if n]
        good = []
        for n in names:
            row = engine._get_row_by_name(db, "puzzles", n)
            if row is None:
                events.append(f"CLARIFY — '{n}' does not match any puzzle in this scene.")
            else:
                good.append(row["name"])
        if good:
            fired.append("PUZZLE")
    if isinstance(a.get("command"), dict):
        kind = str(a.get("command.kind") or "unclear").strip().lower()
        if kind == "unclear":
            events.append("CLARIFY — the companion's order is unclear; nothing "
                          "happens.")
        else:
            a["command.kind"] = kind
            fired.append("COMMAND")
            # the companion is the actor of the order, not an npc the player
            # interacts with: a same-name npc entry is the same beat, not a
            # second one — drop it from the fired set
            cname = str(a["command"].get("who") or "").strip().lower()
            if cname and s1.get("npc"):
                kept = [n for n in _extract_names(a.get("npc", ""))
                        if n.strip().lower() != cname]
                if len(kept) != len(_extract_names(a.get("npc", ""))):
                    a["npc"] = "y;" + ";".join(kept) if kept else ""
                    for k in ("talk", "trade", "threaten", "de-escalate", "inspect"):
                        names = _extract_names(a.get(k, ""))
                        if any(n.strip().lower() == cname for n in names):
                            a[k] = ""
            # an item named in the order belongs to the companion's beat, not
            # the player's own hands: drop it from the item entry
            item_name = str(a.get("command.item") or "").strip().lower()
            if item_name and s1.get("item"):
                kept = [n for n in _extract_names(a.get("items", ""))
                        if n.strip().lower() != item_name]
                if len(kept) != len(_extract_names(a.get("items", ""))):
                    a["items"] = "y;" + ";".join(kept) if kept else ""
                    a["item"] = a["items"]
    if _parse_affirmation(a.get("attack")) is True:
        names = _extract_names(a.get("attack"))
        if names:
            tgt = names[0].strip()
            # the move/spell must be a real move or spell of the caster — a
            # named-but-unknown "attack" is a failed cast, not a free swing
            mv = str(a.get("attack.move") or "").strip()
            known_moves = [m.get("name") for m in engine._combatant_moves(db, p_name)]
            known_spells = [str(s) for s in
                            json.loads(snap["player"].get("spells_known") or "[]")]
            if mv and mv.lower() != "first" and mv not in known_moves \
                    and not any(mv.lower() == s.lower() for s in known_spells):
                events.append(f"CLARIFY — '{mv}' is not one of "
                              f"{p_name}'s moves or known spells "
                              f"({', '.join(known_moves + known_spells) or 'none'}); "
                              f"the blow is not struck.")
                names = []
        if names:
            tgt = names[0].strip()
            row_npc = engine._get_row_by_name(db, "npcs", tgt)
            row_mon = engine._get_row_by_name(db, "monsters", tgt)
            row_cri = engine._get_row_by_name(db, "critters", tgt)
            if row_npc is not None and not row_npc.get("is_player"):
                if not in_range(tgt):
                    events.append(f"CLARIFY — {tgt} is not in the same zone as the player; "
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
    if _parse_affirmation(a.get("enchant")) is True:
        # gate: enchanting requires magic the player knows, or an enchanter
        # NPC in the cell who performs it for a fee — otherwise nothing happens
        known_spells = [str(s).lower() for s in
                        json.loads(snap["player"].get("spells_known") or "[]")]
        if any("enchant" in s for s in known_spells):
            fired.append("ENCHANT")
        else:
            enchanter = next((r for r in snap["npcs"]
                              if not r.get("is_player") and
                              any("enchant" in str(r.get(k) or "").lower()
                                  for k in ("name", "race", "description"))), None)
            if enchanter is not None:
                a["enchant.enchanter"] = enchanter["name"]
                fired.append("ENCHANT")
            else:
                events.append("CLARIFY — the player knows no enchantment magic and "
                              "there is no enchanter here; nothing can be enchanted.")
    if _parse_affirmation(a.get("inspect")) is True:
        names = _extract_names(a.get("inspect"))
        if names and (resolve_name(db, "any-entity", names[0])[0]
                      or resolve_name(db, "item", names[0])[0]
                      or resolve_name(db, "plant", names[0])[0]):
            fired.append("INSPECT")
    if _parse_affirmation(a.get("items")) is True:
        fired.append("ITEM")

    print(f"[question_tree] routed: {fired}", file=sys.stderr)

    # Reveal unknown NPCs on first interaction
    for pw in ("TALK", "TRADE", "THREATEN", "DE-ESCALATE"):
        if pw in fired:
            key = pw.lower()
            names = _extract_names(a.get(key))
            for nm in names:
                row = engine._get_row_by_name(db, "npcs", nm)
                if row is not None and not row["known"]:
                    events.append(engine.mark_npc_known(db, name=nm))

    # mutual exclusions per turn
    if "CHASE" in fired:
        ch, ce = parse_chase_pair(a.get("chase"))
        if "TAME" in fired and ce in _extract_names(a.get("tame")):
            fired.remove("CHASE")               # chasing the very thing being tamed

    # EXECUTE — deterministic tool activation in fixed order
    PATHWAY_ORDER = ["TIME", "MOVE", "CHASE", "COMBAT", "COMMAND", "CAST", "PUZZLE", "DE-ESCALATE", "THREATEN",
                     "TALK", "TRADE", "BUILDING", "HARVEST", "TAME",
                     "INSPECT", "ENCHANT", "ITEM", "QUEST"]
    calls = []
    enemy_retal = None             # COMBAT retaliation state, executed post-loop
    gate_reasons = {}              # DEBUG: key -> the model's inline reason
    for pw in PATHWAY_ORDER:
        if pw not in fired:
            continue
        v = lambda k: str(a.get(k, "")).strip()
        if pw == "TIME":
            calls.append({"fn": engine.advance_time, "args": {"turns": 1}})
            if v2("time.duration"):
                events.append(f"engine -> time passes: {v2('time.duration')}.")
        elif pw == "MOVE":
            tx, ty = move_target
            d = {(0, 1): "N", (0, -1): "S", (1, 0): "E", (-1, 0): "W"}[(tx - snap["x"], ty - snap["y"])]
            # a missing target cell is the edge of the pregenerated world —
            # narrate the blocked edge, no move happens
            if _fetch_first_row(db, "SELECT * FROM cells WHERE x=? AND y=?", (tx, ty)) is None:
                events.append(f"engine -> WORLD EDGE — the mapped world ends to the {d} "
                              f"at ({tx},{ty}); the player does not move.")
                continue
            # the gate asks whether a clear reason EXISTS to refuse the move:
            # passed true = decline (with the model's stated reason);
            # passed false or unanswered = the player moves
            ok, why = _parse_gate_answer(v2("move.blocked"))
            gate_reasons["move.blocked"] = why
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
            calls.append({"fn": engine.resolve_chase,
                          "args": {"chaser": ch, "chasee": ce}})
        elif pw == "COMBAT":
            tgts = [t for t in _extract_names(v("attack")) if t]
            # a co-firing pathway without its own Set 3 gate gets no free pass
            if pw != primary_pw and not str(v2("attack.landed")).strip():
                events.append(f"engine -> the blow never settles; {', '.join(tgts)} are unharmed and the moment passes.")
                continue
            move_or_spell = v2("attack.move") or str(a.get("attack.move", "")).strip()
            if not move_or_spell or move_or_spell.lower() == "first":
                # unspecified / "first" -> the player's first named attack move
                pmoves = [m.get("name") for m in engine._combatant_moves(db, p_name)]
                move_or_spell = pmoves[0] if pmoves else ""
            else:
                # a named move that is neither a real move nor a known spell
                # is refused here too — the fired-block check is the first
                # line, this is the second (Set 3 can rewrite attack.move)
                pmoves = [m.get("name") for m in engine._combatant_moves(db, p_name)]
                known_spells = [str(s) for s in
                                json.loads(snap["player"].get("spells_known") or "[]")]
                if move_or_spell not in pmoves and \
                        not any(move_or_spell.lower() == s.lower() for s in known_spells):
                    events.append(f"engine -> the named move '{move_or_spell}' is not "
                                  f"{p_name}'s to use; the blow is not struck.")
                    continue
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
            ok_move = any(m.get("name") == move_or_spell
                          for m in engine._combatant_moves(db, p_name))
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
        elif pw == "COMMAND":
            # the player orders their NPC companion. The engine owns the state
            # (blows, casts, custody, position); the writer narrates the order,
            # the companion's manner, and what came back.
            cmd = a.get("command") or {}
            cname = str(cmd.get("who") or "").strip()
            kind = str(a.get("command.kind") or "unclear").strip().lower()
            crow = engine._get_row_by_name(db, "npcs", cname)
            if crow is None or crow.get("active") != 1 or crow.get("is_hostile"):
                events.append(f"engine -> {cname or 'the companion'} does not "
                              f"take orders; nothing happens.")
                continue
            if kind == "stay":
                calls.append({"fn": engine.companion_stay,
                              "args": {"companion": cname}})
                continue
            if kind == "follow":
                calls.append({"fn": engine.companion_follow,
                              "args": {"companion": cname}})
                continue
            # combat / spell orders resolve against the companion's own kit
            if kind in ("combat", "spell"):
                ok, why = _parse_gate_answer(v2("command.reach"))
                if ok is False:
                    events.append(f"engine -> the companion cannot reach the "
                                  f"target this turn."
                                  + (f" Model's reason: {why}." if why else ""))
                    continue
                tgt = str(a.get("command.target") or "").strip()
                trow = (engine._get_row_by_name(db, "monsters", tgt)
                        or engine._get_row_by_name(db, "npcs", tgt))
                if trow is None:
                    events.append(f"CLARIFY — '{tgt or '?'}' is not anything "
                                  f"attackable in this scene; the order is not "
                                  f"carried out.")
                    continue
                cmoves = [m.get("name") for m in engine._combatant_moves(db, cname, crow)
                          if m.get("name")]
                cspells = [str(s) for s in engine._get_json_list(crow, "spells_known") if s]
                if kind == "combat":
                    pick = str(a.get("command.move") or "").strip()
                    if not pick or pick.lower() == "first":
                        pick = cmoves[0] if cmoves else ""
                    if pick and pick not in cmoves:
                        events.append(f"CLARIFY — '{pick}' is not one of "
                                      f"{cname}'s attack moves "
                                      f"({', '.join(cmoves) or 'none'}); the "
                                      f"blow is not struck.")
                        continue
                    if not pick:
                        events.append(f"engine -> {cname} has no attack moves; "
                                      f"the order is not carried out.")
                        continue
                    calls.append({"fn": engine.attack,
                                  "args": {"attacker": cname, "target": trow["name"],
                                           "move_name": pick}})
                else:
                    pick = str(a.get("command.spell") or "").strip()
                    canon = _canon_name(pick, cspells) if pick else None
                    if pick and canon is None:
                        events.append(f"CLARIFY — '{pick}' is not one of "
                                      f"{cname}'s known spells "
                                      f"({', '.join(cspells) or 'none'}); nothing "
                                      f"is cast.")
                        continue
                    calls.append({"fn": engine.cast_spell,
                                  "args": {"caster": cname, "spell_name": canon or "",
                                           "target": trow["name"]}})
                continue
            # fetch / hand / hold orders resolve against the item rows
            iname = str(a.get("command.item") or "").strip()
            itable, irow = (engine._find_item(db, iname) if iname else (None, None))
            if irow is None:
                events.append(f"CLARIFY — '{iname or '?'}' does not match any "
                              f"item in this scene; the order is not carried out.")
                continue
            holder = str(irow.get("holder") or "")
            if kind == "fetch":
                ok, why = _parse_gate_answer(v2("command.fetch"))
                if ok is not True:
                    events.append(f"engine -> the companion cannot take "
                                  f"{irow['name']} "
                                  f"(held by '{holder}')."
                                  + (f" Model's reason: {why}." if why else ""))
                    continue
                calls.append({"fn": engine.move_item,
                              "args": {"item": irow["name"], "from": holder,
                                       "to": cname}})
            elif kind == "hold":
                ok, why = _parse_gate_answer(v2("command.hold"))
                if ok is not True:
                    events.append(f"engine -> {cname} cannot take "
                                  f"{irow['name']} "
                                  f"(held by '{holder}')."
                                  + (f" Model's reason: {why}." if why else ""))
                    continue
                calls.append({"fn": engine.move_item,
                              "args": {"item": irow["name"], "from": holder,
                                       "to": cname}})
            elif kind == "hand":
                ok, why = _parse_gate_answer(v2("command.hand"))
                if ok is not True:
                    events.append(f"engine -> {cname} does not hold "
                                  f"{irow['name']} "
                                  f"(held by '{holder}')."
                                  + (f" Model's reason: {why}." if why else ""))
                    continue
                calls.append({"fn": engine.move_item,
                              "args": {"item": irow["name"], "from": holder,
                                       "to": p_name}})
        elif pw == "CAST":
            # a spell cast that is not an attack: the engine resolves the spell
            # against the caster's known list and applies its effect (heal, or
            # the CAST description for pure-utility magic)
            spell_names = _extract_names(v("cast"))
            if not spell_names:
                events.append("engine -> the spell dies on the caster's lips; nothing happens.")
                continue
            target = str(v2("cast.target") or "").strip()
            calls.append({"fn": engine.cast_spell,
                          "args": {"caster": p_name, "spell_name": spell_names[0],
                                   "target": target or ""}})
            if v2("cast.how"):
                events.append(f"engine -> the spell is cast: {v2('cast.how')}.")
        elif pw == "PUZZLE":
            # the player works a mechanism: the Set 3 judge answers whether
            # the attempt solves it (fully or for this part); the engine keeps
            # the bookkeeping — solved=1 flips here, never before
            names = [n for n in _extract_names(v("puzzle")) if n]
            if not names:
                events.append("engine -> the attempt misses; nothing is worked.")
                continue
            # an already-solved mechanism: no new attempt, but a step still
            # waiting on it completes — the solve is what the step needed
            solved_row = engine._get_row_by_name(db, "puzzles", names[0])
            if solved_row is not None and solved_row.get("solved") == 1:
                st = engine.puzzle_step_for(db, names[0], snap["key"])
                if st:
                    events.append(f"engine -> {names[0]} is already solved; the step "
                                  f"waiting on it completes now.")
                    calls.append({"fn": engine.complete_quest_step,
                                  "args": {"quest": st[0], "step": str(st[1]),
                                           "player": p_name,
                                           "player_words": str(player_input).strip()}})
                else:
                    events.append(f"engine -> {names[0]} stands solved; there is "
                                  f"nothing left to work.")
                continue
            if pw != primary_pw and not str(v2("puzzle.solved")).strip():
                events.append(f"engine -> the attempt never settles; {names[0]} is "
                              f"not worked.")
                continue
            sol = v2("puzzle.solution")
            why = v2("puzzle.why")
            part = v2("puzzle.part")
            ok, greason = _parse_gate_answer(v2("puzzle.solved"))
            gate_reasons["puzzle.solved"] = greason
            if ok is None:
                events.append(f"engine -> the attempt at {names[0]} hangs undecided; "
                              f"the mechanism neither yields nor refuses."
                              + (f" {sol}" if sol else ""))
                continue
            verdict = "solved" if ok else ("partial" if part else "unsolved")
            args = {"name": names[0], "verdict": verdict,
                    "part": part or "", "how": sol or ""}
            if ok is False and greason:
                args["how"] = (sol + " — " + greason) if sol else greason
            calls.append({"fn": engine.attempt_puzzle, "args": args})
            if ok:
                # a creative success gets the reasoning line into the events so
                # the writer can narrate WHY it worked, not just that it did
                if v2("puzzle.creative"):
                    events.append(f"engine -> the method is creative but sound: "
                                  f"{why or sol}")
                # the puzzle's pass condition IS the step's pass condition:
                # when the mechanism yields, the quest step built on it
                # completes in the same beat (the judge already ruled)
                st = engine.puzzle_step_for(db, names[0], snap["key"])
                if st:
                    calls.append({"fn": engine.complete_quest_step,
                                  "args": {"quest": st[0], "step": str(st[1]),
                                           "player": p_name,
                                           "player_words": str(player_input).strip()}})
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
                calls.append({"fn": engine.set_hostility,
                              "args": {"name": who, "hostile": 1}})
                events.append(f"engine -> {who} refuses to back down; the situation turns hostile."
                              + (f" Model's reason: {why}." if why else ""))
            elif g is False:              # no + flight nature: they run, in-cell
                calls.append({"fn": engine.relocate_npc,
                              "args": {"name": who, "location": FLED_ZONE}})
                events.append(f"engine -> {who} bolts to {FLED_ZONE}, staying out of reach."
                              + (f" Model's reason: {why}." if why else ""))
            else:
                events.append(f"engine -> {who} is unsettled by the threat.")
        elif pw == "TALK":
            said = str(player_input).strip()   # the player's own words are what they said
            resp = v2("talk.response")
            for who in [w for w in _extract_names(v("talk")) if w]:
                _trow = engine._get_row_by_name(db, "npcs", who)
                if _trow is None:
                    continue          # an unknown name is no beat, not a claim
                if (_trow.get("current_hp") or 0) <= 0:
                    # dead rows persist (#91): no conversation with a corpse
                    events.append(f"CLARIFY — {who} is dead; there is no one "
                                  f"left to talk to.")
                    continue
                if said:
                    events.append(f"engine -> TALK — {p_name} says to {who}: {said}")
                if resp:
                    if resp.lower() in ("no reply", "no response"):
                        events.append(f"engine -> {who} does not reply.")
                    else:
                        # The npc-engine's turn is final prose: the writer
                        # places it verbatim instead of rewriting it.
                        events.append(f"engine -> {who} speaks — this turn is final; "
                                      f"place it verbatim in the narration, do not rewrite it:\n{resp}")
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
            d = v2("building.action")
            ok, why = _parse_gate_answer(v2("building.open"))
            gate_reasons["building.open"] = why
            if ok is False:
                events.append(f"engine -> {b} is not open or accessible right now."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            kind = "entering" if d.strip().lower() in ("enter", "entering") else "leaving"
            calls.append({"fn": engine.building_entry,
                          "args": {"name": b, "direction": kind}})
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
            # "stays wild" is a claim about DB state: it is only true of a
            # critter that is not yet tamed. An already-tamed companion
            # following the player must never be told it stays wild.
            _tame_named = [c for c in _extract_names(v("tame")) if c]
            _all_tamed = bool(_tame_named) and all(
                (engine._get_row_by_name(db, "critters", c) or {}).get("tamed") == 1
                for c in _tame_named)
            if pw != primary_pw and not str(v2("tame.reqs")).strip():
                if _all_tamed:
                    continue
                events.append(f"engine -> the taming attempt hangs in the air; {_extract_names(v('tame'))[0] if _extract_names(v('tame')) else 'the critter'} stays wild.")
                continue
            ok, why = _parse_gate_answer(v2("tame.reqs"))
            gate_reasons["tame.reqs"] = why
            if ok is False:
                if _all_tamed:
                    continue
                events.append(f"engine -> the taming requirements are not met; the critter stays wild."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            how = v2("tame.how")
            for critter in [c for c in _extract_names(v("tame")) if c]:
                calls.append({"fn": engine.tame_critter, "args": {"name": critter, "tamer": p_name}})
                if how:
                    events.append(f"engine -> TAME — the player wins {critter}'s trust: {how}")
        elif pw == "QUEST":
            # R1 format: "y;QuestName;step" or "y;QuestName step N"; the step
            # may be empty — then it is resolved from the cell's active steps
            parts = [p.strip() for p in v("quest-step").split(";")]
            qname = parts[1] if len(parts) > 1 else ""
            snum = parts[2] if len(parts) > 2 else ""
            # If only 2 parts, try to split on " step "
            if len(parts) <= 2 and " step " in qname:
                qname, snum = qname.rsplit(" step ", 1)
            if not qname:
                continue
            if not str(snum).strip().isdigit():
                # resolve the active step for this quest in this cell: the
                # lowest incomplete one. Several active -> refuse to guess.
                active = [r[0] for r in db.execute(
                    "SELECT s.step FROM quest_steps s JOIN quests q ON q.id=s.quest_id "
                    "WHERE q.name=? AND s.cell=? AND s.completed=0 "
                    "AND q.status NOT IN ('completed','failed') ORDER BY s.step",
                    (qname, snap["key"]))]
                if len(active) == 1:
                    snum = str(active[0])
                elif not active:
                    # the named quest has no open step here. It may simply be
                    # done — or the model may have substituted a DIFFERENT
                    # quest (same giver, same cell shape). Either way nothing
                    # is marked: a step is never completed on a guess.
                    named = db.execute("SELECT status FROM quests WHERE name=?",
                                       (qname,)).fetchone()
                    if named is not None and named[0] in ("completed", "failed"):
                        events.append(f"engine -> '{qname}' is already "
                                      f"{named[0]}; nothing is marked complete.")
                    else:
                        events.append(f"CLARIFY — '{qname}' has no open step in this cell; "
                                      f"nothing is marked complete.")
                    continue
                else:
                    events.append(f"CLARIFY — '{qname}' has several open steps here "
                                  f"({', '.join(str(a) for a in active)}); the player "
                                  f"must say which step they finished.")
                    continue
            # the quest must be one of the cell's open quests — a name the
            # scene does not list is a substitution, never a completion
            listed = db.execute(
                "SELECT 1 FROM quest_steps s JOIN quests q ON q.id=s.quest_id "
                "WHERE q.name=? AND s.cell=? AND s.completed=0 "
                "AND q.status NOT IN ('completed','failed') LIMIT 1",
                (qname, snap["key"])).fetchone()
            if listed is None:
                events.append(f"engine -> '{qname}' is not an open quest step in this "
                              f"cell; nothing is marked complete.")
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
                "quest": qname, "step": snum, "player": p_name,
                "player_words": player_input}})
            if how:
                events.append(f"engine -> QUEST — the player completes the step: {how}")
        elif pw == "INSPECT":
            tgt = _extract_names(v("inspect"))[0]
            detail = v2("inspect.detail")
            calls.append({"fn": engine.inspect_entity, "args": {"name": tgt}})
            if detail:
                events.append(f"engine -> inspecting {tgt}: {detail}")
        elif pw == "ITEM":
            actions = r2.get("item.actions") or {}
            action_map = {"pick-up": "PICKUP", "pickup": "PICKUP", "take": "PICKUP",
                          "drop": "DROPOFF", "put-down": "DROPOFF",
                          "unequip": "DROPOFF", "use": "CONSUME", "equip": "EQUIP"}
            for n in _extract_names(v("items")):
                table, row = engine._find_item(db, n)
                if row is None:
                    events.append(f"CLARIFY — '{n}' does not match any item in this scene.")
                    continue
                raw_act = str(actions.get(n, "")).lower()
                act = action_map.get(raw_act)
                holder = row.get("holder")
                # NPC hand-over: take-from / give-to resolve the counterparty
                # and the item's real holder before the move
                if raw_act in ("take-from", "give-to"):
                    cell_npcs = [r.get("name") for r in snap["npcs"]
                                 if not r.get("is_player")]
                    if raw_act == "take-from":
                        # the counterparty is the item's holder, if it is an NPC
                        # in this cell; item.from only corroborates
                        who = holder if (holder in cell_npcs) else _canon_name(
                            v2("item.from"), cell_npcs)
                        if who is None or holder != who:
                            events.append(f"CLARIFY — '{n}' is not held by an NPC in "
                                          f"this scene (held by '{holder}'); nothing "
                                          f"changes hands.")
                            continue
                        calls.append({"fn": engine.move_item,
                                      "args": {"item": n, "from": who, "to": p_name}})
                        continue
                    # give-to: the recipient must be an NPC in this cell.
                    # The small model buries the recipient in unpredictable
                    # places (item.to, a "to"/"recipient" key inside the action,
                    # or even the wrong slot like "from") — so scan the whole
                    # action payload for any cell-NPC name before giving up.
                    def _npc_in(val):
                        for cand in re.findall(r"[A-Za-z][A-Za-z' .-]*", str(val or "")):
                            hit = _canon_name(cand, cell_npcs)
                            if hit:
                                return hit
                        return None
                    to_hint = v2("item.to") or _npc_in(actions.get(n))
                    if not to_hint:
                        for val in actions.values():
                            to_hint = _npc_in(val)
                            if to_hint:
                                break
                    if not to_hint:
                        # the routed NPC target itself is a natural recipient —
                        # the small model often puts the name only in the npc slot
                        for slot in ("talk", "trade", "de-escalate"):
                            cand = [w for w in _extract_names(v(slot)) if w]
                            if cand:
                                to_hint = cand[0]
                                break
                    who = _canon_name(to_hint, cell_npcs)
                    if who is None:
                        events.append(f"CLARIFY — no NPC in this scene matches the "
                                      f"recipient for '{n}'; nothing changes hands.")
                        continue
                    if holder != p_name:
                        events.append(f"CLARIFY — '{n}' is not in the player's keeping "
                                      f"(held by '{holder}'); nothing changes hands.")
                        continue
                    calls.append({"fn": engine.move_item,
                                  "args": {"item": n, "from": p_name, "to": who}})
                    continue
                if act is None:
                    # no usable Set 2 action — classify from the input prose
                    act = _classify_item_action(v("items"), row, table,
                                                snap["player"], snap)
                if act == "PICKUP":
                    calls.append({"fn": engine.move_item, "args": {"item": n,
                                                                "from": snap["key"], "to": p_name}})
                elif act == "CONSUME":
                    p_row = snap["player"]
                    if holder not in (p_row["name"], snap["key"]):
                        events.append(f"CLARIFY — '{n}' is not in the player's "
                                      f"keeping (held by '{holder}'); nothing "
                                      f"is used.")
                        continue
                    calls.append({"fn": engine.consume_item, "args": {"item": n}})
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
        elif pw == "ENCHANT":
            data = a.get("enchant.data") or {}
            args = {
                "item": data.get("item"),
                "new_name": data.get("new-name"),
                "new_description": data.get("new-description"),
                "enchantment_damage": data.get("damage"),
                "stat_bonuses": data.get("stat-bonuses") or None,
                "confirm": bool(data.get("overwrite")),
            }
            if a.get("enchant.enchanter"):
                args["paid_to"] = a["enchant.enchanter"]
                args["payer"] = p_name
            calls.append({"fn": engine.enchant_item, "args": args})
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

    results = []
    notices = []                                    # player-facing state-change lines
    attack_results = []                              # (target, result) for fight_or_flight
    for c in calls:
        result = c["fn"](db, **c["args"])
        results.append(result)
        notice = _extract_notice(result)
        if notice:
            notices.append(notice)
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
            emoves = [m.get("name") for m in engine._combatant_moves(db, et_name, et_row)
                      if m.get("name")]
            pick = str(enemy_retal["move"] or "").strip()
            if not pick or pick.lower() == "first" or pick not in emoves:
                pick = emoves[0] if emoves else ""        # deterministic leniency
            if pick:
                rargs = {"attacker": et_name, "target": p_name, "move_name": pick}
                res = engine.attack(db, **rargs)
                results.append(res)
                notice = _extract_notice(res)
                if notice:
                    notices.append(notice)
                events.append(f"attack {json.dumps(rargs)} ->\n{res}")
                print(f"[question_tree] attack {json.dumps(rargs)} -> {res[:120]}", file=sys.stderr)
            else:
                events.append(f"engine -> {et_name} has no named moves; it does not attack.")

    # HOSTILE INITIATIVE — a nearby monster or hostile npc may act on its own
    # volition on a calm turn. Proximity-gated (same zone as the player), at
    # most one strikes per turn, on a per-enemy cooldown. The strike is a real
    # engine.attack; its result rides into the events for the writer to stage.
    strike = engine.maybe_hostile_initiative(db, fired=fired, snap=snap)
    if strike is not None:
        res = strike["result"]
        results.append(res)
        notice = _extract_notice(res)
        if notice:
            notices.append(notice)
        # the AMBUSH marker is the engine's cooldown record, not a player
        # notice: run_turn.py strips it from the player view (like EVENT —)
        notices.append(f"AMBUSH — {strike['name']} strikes")
        events.append(f"attack {json.dumps({'attacker': strike['name'], 'target': p_name, 'move_name': strike['move']})} ->\n{res}")
        print(f"[question_tree] initiative {strike['name']} -> {res[:120]}", file=sys.stderr)

    # RANDOM EVENT — the ambient roll on a finished turn. Calm turns only
    # (the engine checks the fired pathways); the fired event is one more
    # event for the writer to weave in, never a notice and never a state
    # change of its own.
    ambient_event = engine.maybe_random_event(db, cell=snap["key"], fired=fired)
    if ambient_event is not None:
        events.append(f"RANDOM EVENT — {ambient_event['name']}: "
                      f"{ambient_event['description']}\nWeave this into the "
                      f"narration as part of the scene. It leaves no record in "
                      f"the world's rows — its traces live in the story; play "
                      f"any aftermath in later turns as the fiction allows.")
        # the marker goes into the turn's notices (the engine's own record,
        # the cooldown source); run_turn.py strips it from the player view
        notices.append(f"EVENT — {ambient_event['name']}")
        print(f"[question_tree] random event: {ambient_event['name']}", file=sys.stderr)

    # caller-resolved facts (companion swaps) ride into the same events list
    for ee in extra_events:
        events.append(str(ee))

    # WRITE — the narrator. Re-read the world after execution: a move changed
    # the player's cell and zone, and the writer describes what IS, not what was.
    snap = take_snapshot(db)
    detail_zones = set()
    pz = str(snap["player"].get("location_in_cell") or "").strip()
    if pz:
        detail_zones.add(pz)
    for key, tables in (("npc", ("npcs",)), ("critter", ("critters",)),
                        ("plant", ("plants",)), ("building", ("buildings",)),
                        ("puzzle", ("puzzles",)),
                        ("combat", ("npcs", "monsters", "critters"))):
        for nm in _extract_names(s1.get(key, "")):
            for t in tables:
                row = engine._get_row_by_name(db, t, nm)
                if row is not None:
                    loc = str(row.get("location_in_cell") or "").strip()
                    if loc:
                        detail_zones.add(loc)
                    break
    _report_stage("Writing your story...")
    write_prompt = build_write_prompt(db, snap, player_input, events, detail_zones)
    narration = llm.generate(write_prompt, use_reasoning=False)["text"].strip()
    if not narration:
        narration = "(The DM produced no narration this turn.)"
    return narration, notices


if __name__ == "__main__":
    path = HERE / "database" / "world.db"
    conn = sqlite3.connect(path)
    text = sys.argv[1] if len(sys.argv) > 1 else "I look around."
    try:
        narration, notices = run_turn(text, conn)
        print(narration)
        for n in notices:
            print(f"[{n}]")
    except StageFailed as e:
        print(f"[question_tree] {e}", file=sys.stderr)
    conn.close()
