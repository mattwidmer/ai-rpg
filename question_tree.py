#!/usr/bin/env python3
"""question_tree.py — the DM's deterministic question-tree turn.

Two rounds of questions per turn:

  R1               a fixed 23-question sheet: the player's intent in prose,
                   does it realistically play out, what actions are actually
                   taken; per-nature interaction yes/no questions that carry
                   the exact names (harvest, catch, tame, attack, talk,
                   trade, threaten, de-escalate, building, a general chase);
                   player state (move, time, inspect); cell-entity life (the
                   same-area range list, npc reactions, speech, zone moves,
                   item beats, npc-npc pairs, creature beats). The cell table
                   prints location_in_cell for every entity so the presence
                   and range questions can be answered.
  R2               a field dictionary assembled from whatever R1 answers
                   fired — exact move names, gate yes/no calls (an explicit
                   no is a fizzle: the tool does not run), branch judgments,
                   few-word details, and NAME - action lines for world life.
                   Skipped entirely on pure narration turns.
  ROUTE            pathways fire from the answered questions. Range gate: an
                   npc target must exact-match the DB AND be on the R1
                   same-area range list; monster/critter targets must be
                   named in their matching R1 answer and exact-match the DB.
                   A miss on either routes to CLARIFY, never a guess.
  EXECUTE          engine functions activate deterministically in a fixed
                   order. The engine resolves chase speed from stats for ANY
                   chaser and chasee pair (a caught catchable critter chased
                   by the player chains into the catch backend), trade
                   direction from item holders, fight_or_flight after
                   attacks, the catch escape roll, and in-cell flight to a
                   far zone.
  WRITE            the narrator gets the chosen context blocks plus an
                   ordered list of what happened, including the player's
                   choreography line and every world-life beat.

Two model calls per turn. The world is fully pregenerated — its edges are
hard: a move into a missing cell is narrated as the edge of the mapped
world, nothing is ever built on the fly. All state changes happen in code,
through engine.py — the model never writes an argument it was not asked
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

def _row_dict(db, query, params=()):
    cur = db.execute(query, params)
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _cell_block_rows(db, table, key):
    col = "holder" if table in engine.HOLDABLE_TABLES else "cell"
    cur = db.execute(f"SELECT * FROM {table} WHERE {col}=? ORDER BY name", (key,))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def take_snapshot(db):
    """One read of player + cell state, used by prompts and routing."""
    player = _row_dict(db, "SELECT * FROM npcs WHERE is_player=1")
    if player is None:
        raise StageFailed("no player row found (npcs.is_player=1)")
    x, y = player["x"], player["y"]
    key = f"{x},{y}"
    cell = _row_dict(db, "SELECT * FROM cells WHERE x=? AND y=?", (x, y))
    if cell is None:
        raise StageFailed(f"no cell row at ({x},{y})")
    npcs = [dict(zip([d[0] for d in db.execute("SELECT * FROM npcs").description], r))
            for r in db.execute("SELECT * FROM npcs WHERE x=? AND y=? ORDER BY name", (x, y))]
    others = [n for n in npcs if not n.get("is_player")]
    return {
        "player": player, "x": x, "y": y, "key": key, "cell": cell,
        "npcs": npcs, "others": others,
        "buildings": _cell_block_rows(db, "buildings", key),
        "monsters": _cell_block_rows(db, "monsters", key),
        "critters": _cell_block_rows(db, "critters", key),
        "plants": _cell_block_rows(db, "plants", key),
        "clutter": _cell_block_rows(db, "ground_clutter", key),
        "floor": [r for t in engine.HOLDABLE_TABLES
                  for r in _cell_block_rows(db, t, key)],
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
    c = _row_dict(db, "SELECT * FROM cells WHERE x=? AND y=?", (x, y))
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


def _edge_target_block(db, snap, name):
    """When an attack target resolves to a monster/critter in an ADJACENT
    cell, render it for R2 — the scene table only shows the current cell,
    so without this the model adjudicates attacks on things it cannot see.
    Returns a short block string, or None when the target is in-scene."""
    key = snap["key"]
    for table, extra in (("monsters", "max_hp, current_hp"), ("critters", "agility, catchable, tameable")):
        row = _row_dict(db, f"SELECT name, cell, location_in_cell, {extra} FROM {table} WHERE name=?",
                        (name,))
        if row is None:
            continue
        if row.get("cell") == key:
            return None
        c = _row_dict(db, "SELECT * FROM cells WHERE x=? AND y=?",
                      tuple(int(v) for v in (row.get("cell") or "0,0").split(",")))
        bits = [f"{name} ({table[:-1]}"]
        if "current_hp" in row:
            bits.append(f", {row.get('current_hp')}/{row.get('max_hp')} hp")
        if row.get("agility") is not None:
            bits.append(f", agi {row.get('agility')}")
        if row.get("catchable"):
            bits.append(", catchable")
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

R1_QUESTIONS = [
    # player questions
    ("intent",        "What is the player's intent? (one line of prose, no commas)"),
    ("achieved",      "Do they realistically achieve it? (y or n) — answer y unless something in the scene specifically prevents it; do not hedge on routine actions just because outcomes can vary"),
    ("actions-taken", "What action(s) do they actually take? (one line of prose, no commas; blank if none)"),
    # player interactions — each y/n plus the exact names
    ("harvest",       "Is the player harvesting from a plant? (y/n; exact plant name(s) after a semicolon)"),
    ("catch",         "Is the player catching a critter? (y/n; exact critter name)"),
    ("tame",          "Is the player taming or befriending a critter? (y/n; exact critter name)"),
    ("attack",        "Is the player attacking someone, or casting something at them? (y/n; exact name)"),
    ("talk",          "Is the player talking to an NPC? A response to an NPC who spoke last turn counts as talking. (y/n; exact name)"),
    ("trade",         "Is the player trading with an NPC? (y/n; exact name)"),
    ("threaten",      "Is the player threatening, intimidating, or forcing an NPC? (y/n; exact name)"),
    ("de-escalate",   "Is the player trying to end, avoid, or talk down a fight? (y/n; exact name)"),
    ("building",      "Is the player entering or leaving a building? (y/n; exact name)"),
    ("chase",         "Is anyone chasing someone? (y/n; then chaser - chasee, exact names)"),
    ("quest-step",    "Does the player's action fulfill a quest step listed in the CELL above? (y/n; exact quest name; step number)"),
    # player state
    ("move",          "Is the player moving to an adjacent cell? (y/n; the direction N, S, E, or W toward the target neighbor)"),
    ("time",          "Is the player resting, waiting, or letting time pass? (y/n)"),
    ("inspect",       "Is the player inspecting a specific person, thing, or place by name? (y/n; exact name)"),
    # cell entities
    ("range-npcs",    "Are there any NPCs present in the same area within the cell as the player? (y/n; their exact names after a semicolon)"),
    ("npc-react",     "Do any NPCs need to react to the player's action? (y/n; exact names)"),
    ("npc-speak",     "Do any NPCs need to speak to the player? (y/n; exact names)"),
    ("npc-move",      "Do any NPCs need to move to a new area within the cell? (y/n; exact names)"),
    ("items",         "Are any items being exchanged, picked up, or dropped? (y/n; then one line of prose describing it)"),
    ("npc-npc",       "Should NPCs be interacting with other NPCs? (y/n; then a NAME - NAME line for each pair)"),
    ("creature-beat", "Should any monsters or critters move, hunt, or interact with each other? (y/n; exact names)"),
]


# --- R2 field dictionary ----------------------------------------------------------
# Each entry: (bank, key, text). A bank's fields are appended when its R1
# question answered y. Formats: [N] exact name · gw gate y/n (explicit n =
# fizzle, no tool) · br branch y/n · t few words · tl NAME - action lines ·
# p one paragraph no commas.

def build_r2_fields(db, a):
    """Assemble the R2 fields from the parsed R1 answers `a` (key -> value).

    An npc interaction whose target is not on the R1 same-area range list
    gets no detail fields — the engine will CLARIFY it, so asking for talk
    lines or trade items would be wasted questions."""
    fields = []

    def add(bank, key, text):
        fields.append((bank, key, text))

    range_list = _names_from(a.get("range-npcs"))

    def npc_in_range(question_key):
        names = _names_from(a.get(question_key))
        if not names:
            return False
        who = names[0].strip()
        row = engine._row(db, "npcs", who)
        return row is not None and who in range_list

    if _affirm(a.get("attack")) is True:
        # npc targets must be in range; monster/critter targets are not gated
        names = _names_from(a.get("attack"))
        if names and (npc_in_range("attack") or
                      engine._row(db, "npcs", names[0].strip()) is None):
            add("ATTACK", "attack.move", "With which attack move or spell exactly? (exact name)")
            add("ATTACK", "attack.landed",
                "Given the positions — including targets at the edge of an adjacent cell — "
                "do they realistically land it? (y/n)")
            enemy = None
            for et in ("npcs", "monsters", "critters"):
                enemy = engine._row(db, et, names[0].strip())
                if enemy is not None:
                    break
            if enemy is not None and (enemy.get("current_hp") or 0) > 0:
                emoves = json.loads(enemy.get("attack_moves") or "[]")
                add("ATTACK", "enemy.counter",
                    "Will the enemy attack back THIS turn? (y/n; after a semicolon, a few words of reason). "
                    "Counter rules: a seated or stationary boss takes the first one or two blows without "
                    "rising — answer n until it is roused (a heavy hit landed, repeated assaults, or your "
                    "own blow fizzled this turn). Once it is standing and fighting, it attacks back most "
                    "turns. A gravely wounded enemy may forgo its attack to protect itself. Never let a "
                    "dead enemy act.")
                add("ATTACK", "enemy.move",
                    f"With which of its moves does it strike? (one exact name from: {', '.join(emoves) or 'none'}; "
                    "if none fits, write: first)")
    if _affirm(a.get("talk")) is True and npc_in_range("talk"):
        who = _names_from(a.get("talk"))[0]
        add("TALK", "talk.said", "What does the player say? (a few words, no commas)")
        add("TALK", "talk.response",
            f"What does {who} say in reply, in their own voice and personality? (1-2 sentences of natural dialogue; "
            f"reflect their disposition traits from the scene; if they do not speak, write exactly: no reply)")
    if _affirm(a.get("trade")) is True and npc_in_range("trade"):
        add("TRADE", "trade.item", "Which item exactly is bought or sold? (exact name)")
        add("TRADE", "trade.has-it", "Does the npc have it and want to trade it right now? (y/n)")
    if _affirm(a.get("threaten")) is True and npc_in_range("threaten"):
        add("THREATEN", "threaten.backs-down", "Given their nature (fight_or_flight) and personality, will they back down? (y/n)")
    if _affirm(a.get("de-escalate")) is True and npc_in_range("de-escalate"):
        add("DE-ESCALATE", "deesc.stands-down", "Given their personality and situation, will they stand down? (y/n)")
    if _affirm(a.get("catch")) is True:
        add("CATCH", "catch.setup", "Is the catch set up plausibly — close enough, not spooked? (y/n)")
    if _affirm(a.get("tame")) is True:
        add("TAME", "tame.reqs", "Does the player have what the critter's tame requirements ask for? (y/n)")
        add("TAME", "tame.how", "How are they winning its trust? (a few words, no commas)")
    if _affirm(a.get("harvest")) is True:
        add("HARVEST", "harvest.reach", "Is the plant in reach and safe to pick from where they stand? (y/n)")
    if _affirm(a.get("quest-step")) is True:
        add("QUEST", "quest.how", "How exactly does the player complete this step? (a few words, no commas)")
        add("QUEST", "quest.confirmed",
            "Does the scene support that this step is genuinely done — right action, right place, right time? (y/n)")
    if _affirm(a.get("building")) is True:
        add("BUILDING", "building.dir", "Entering (1) or leaving (0)?")
        add("BUILDING", "building.open", "Is it open and accessible right now? (y/n)")
    if _affirm(a.get("move")) is True:
        add("MOVE", "move.clear",
            "Is there any clear and obvious reason the player can't move into this cell? (y/n) — "
            "n means no such reason, so the player moves")
    if _affirm(a.get("time")) is True:
        add("TIME", "time.how-long", "Roughly how long? (one phrase, no commas)")
    if _affirm(a.get("inspect")) is True:
        add("INSPECT", "inspect.why", "Why are they checking it? (a few words, no commas)")
    if _affirm(a.get("items")) is True:
        add("ITEM", "item.names", "Which item(s) exactly? (exact name(s); more than one separated by semicolons)")
        add("ITEM", "item.consume", "Is one of them being eaten, drunk, or used up — and is it usable as-is? (y/n)")
    # NPC-Life: one field per named entity, so each line names its subject
    for n in _names_from(a.get("npc-react")):
        add("NPC-LIFE", f"life.react.{n}", f"What exactly is {n} doing? (one line: NAME - action)")
    for n in _names_from(a.get("npc-speak")):
        add("NPC-LIFE", f"life.speak.{n}", f"What does {n} say, and to whom? (one line: NAME - what they say)")
    for n in _names_from(a.get("npc-move")):
        add("NPC-LIFE", f"life.move.{n}", f"To which new area of the cell does {n} move? (one line: NAME - the area)")
    for p1, p2 in _pair_lines(a.get("npc-npc")):
        add("NPC-LIFE", f"life.pair.{p1}-{p2}",
            f"What are {p1} and {p2} doing together? (one line: {p1} - {p2} - action)")
    if _affirm(a.get("creature-beat")) is True:
        add("NPC-LIFE", "life.creatures",
            "What are the monsters or critters in the cell doing? (one per line: NAME - action)")
    return fields


# --- compact context blocks --------------------------------------------------------

def _recent_turns_block(db, max_turns=RECENT_TURNS):
    """The last few turns VERBATIM — player input and final narration,
    unsummarized — so the model can play off the established wording."""
    rows = db.execute("SELECT player_input, narration FROM turn_history ORDER BY id DESC LIMIT ?",
                     (max_turns,)).fetchall()
    if not rows:
        return "(No previous turns yet.)"
    out = []
    for pi, na in reversed(rows):
        out.append(f"PLAYER: {pi}\nDM: {na or ''}")
    return "\n\n".join(out)


def _player_line(db, s):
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


def _cell_table_r1(db, s):
    """Light cell context for R1 routing. Names + roles only — enough to
    identify who/what is present and route the player's action."""
    c = s["cell"]
    out = [f"Cell ({s['key']}) — {c.get('region')}, {c.get('terrain')}"]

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

    # NPCs (light: name + role only)
    npcs_light = [r for r in s["npcs"] if not r.get("is_player")]
    if npcs_light:
        out.append("\n## NPCs")
        for n in npcs_light:
            role = "hostile" if n.get("is_hostile") else (n.get("role") or "npc")
            out.append(f"- {n['name']} ({role}) — {n.get('location_in_cell') or 'the cell'}")

    # Critters
    if s["critters"]:
        out.append("\n## Critters")
        for cr in s["critters"]:
            tags = []
            if cr.get("catchable"): tags.append("catchable")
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
        n = _row_dict(db, "SELECT * FROM cells WHERE x=? AND y=?", (nx, ny))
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


def _cell_table_r2(db, s, focus_names=None):
    """Full cell context for R2. Light base + detailed profiles for focused NPCs."""
    out = [_cell_table_r1(db, s)]

    if focus_names:
        out.append("\n## Focus NPC Details")
        for name in focus_names:
            row = engine._row(db, "npcs", name)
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


# --- the two sheets -----------------------------------------------------------------

def build_r1_prompt(db, snap, player_input):
    lines = [
        "You are a dungeon master's assistant for a text RPG. Read the scene and the player's input, "
        "then answer every numbered question below. Give y or n where asked; exact names as written "
        "in the scene for name questions; separate more than one name inside an answer with "
        "semicolons (y;Name1;Name2); leave a question blank (id:) when it does not apply. "
        "No commas inside any answer. Answer y to a question ONLY when the player's input "
        "explicitly involves that exact action — related or adjacent actions do not count, "
        "and talking about buying is not trading. "
        "CONVERSATION CONTINUITY: If an NPC spoke to the player in the previous turn (check LAST TURNS) "
        "and the player's input is a response to that NPC (an answer, a question, an agreement, a refusal), "
        "then it IS talking to that NPC — answer y to the talk question with their name.",
        "",
        "=== LAST TURNS (verbatim — history for continuity only; never copy this wording into your answers) ===",
        _recent_turns_block(db), "",
        "=== PLAYER ===", _player_line(db, snap), "",
        "=== CELL ===", _cell_table_r1(db, snap), "",
        f"=== PLAYER INPUT ===\n{player_input}", "",
    ]
    n = len(R1_QUESTIONS)
    lines.append("QUESTIONS:")
    for i, (_key, text) in enumerate(R1_QUESTIONS, 1):
        lines.append(f"{i}: {text}")
    # DEBUG: a reason field per question — the model states why it decided
    # what it did; filled only for questions it answered y
    lines.append("REASONS (a few words each; fill ONLY for the questions you answered y, "
                 "leave the rest blank):")
    for i, (_key, _text) in enumerate(R1_QUESTIONS, 1):
        lines.append(f"{n + i}: Why did you answer that to question {i}?")
    n_total = 2 * n
    lines += ["", "OUTPUT — one line of comma-separated pairs covering EVERY number 1-"
               f"{n_total}, e.g. 1:talk to Bram about swords,2:y,3:point at the ledger,4:,5:,. Nothing else."]
    return "\n".join(lines), n_total


def _focus_from_r1(a):
    """Extract NPC names to focus on from R1 answers for R2 detail."""
    names = set()
    for key in ("talk", "trade", "threaten", "de-escalate"):
        val = str(a.get(key, "")).strip()
        if val.lower().startswith("y"):
            parts = [p.strip() for p in val.split(";")][1:]
            names.update(p for p in parts if p)
    return list(names) if names else None


def build_r2_prompt(db, snap, player_input, a, fields, move_target=None,
                    edge_target=None):
    """The R2 sheet: scene + what R1 answered + the fired detail fields.

    `move_target` (x, y) — when set, the destination cell is rendered and
    handed to the model so the move gate judges a concrete cell.
    `edge_target` (block string) — an attack target living in an adjacent
    cell, rendered so combat is adjudicated against visible data."""
    lines = [
        "You are a dungeon master's assistant for a text RPG. This is ROUND 2 of the turn. "
        "Read the scene and your round-1 answers, then answer every numbered field below. "
        "Give y or n where asked; exact names as written in the scene; leave a field blank (id:) "
        "when it does not apply. No commas inside any answer.",
        "",
        "=== PLAYER ===", _player_line(db, snap), "",
        "=== CELL ===", _cell_table_r2(db, snap, _focus_from_r1(a)), "",
    ]
    if move_target is not None:
        lines += ["=== MOVE TARGET ===",
                  "The player is attempting to move to the following cell:",
                  _move_target_block(db, *move_target), ""]
    if edge_target is not None:
        lines += ["=== EDGE TARGET ===", edge_target, ""]
    lines += [
        f"=== PLAYER INPUT ===\n{player_input}", "",
        "=== YOUR ROUND 1 ANSWERS ===",
    ]
    for i, (key, _text) in enumerate(R1_QUESTIONS, 1):
        v = str(a.get(key, "")).strip()
        if v:
            lines.append(f"{i} {key}: {v}")
    n = len(fields)
    lines += ["", "ROUND 2 FIELDS (fill only what applies):"]
    for i, (_bank, _key, text) in enumerate(fields, 1):
        # DEBUG: every gate field carries its own inline reason when the
        # model answers n — no unexplained vetoes
        if text.endswith("(y/n)"):
            text += " — after a semicolon, state your reason in a few words (no commas)"
        lines.append(f"{i}: {text}")
    lines += ["", "OUTPUT — one line of comma-separated pairs covering EVERY field number 1-"
               f"{n}, e.g. 1:short blade,2:y,3:. Nothing else."]
    return "\n".join(lines)


def parse_pairs(text, n):
    """Round reply -> {number: value string}. Missing ids and 'none' = blank.

    Pairs are comma-separated by contract; a model that separates them with
    newlines OR semicolons instead is normalized to commas first (a newline
    or semicolon that precedes a 'number:' pair is a separator — safe
    because no legitimate value contains a digit-colon sequence — while
    internal newlines inside a value, e.g. multi-line NAME - action lists,
    are kept)."""
    text = re.sub(r"[;\n](?=\d+\s*:)" , ", ", text)
    pairs = dict((int(k), v) for k, v in re.findall(r"(\d+)\s*:\s*([^,]*)", text))
    out = {}
    for i in range(1, n + 1):
        v = (pairs.get(i, "") or "").strip().strip('"').rstrip(".")
        out[i] = "" if v.lower() == "none" else v
    return out


# --- answer reading helpers ----------------------------------------------------------

def _yn(value):
    """Three-state y/n read: y/1/yes -> True, n/0/no -> False, else None."""
    v = str(value or "").strip().lower()
    if v in ("y", "1", "yes"):
        return True
    if v in ("n", "0", "no"):
        return False
    return None


def _gate(value):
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


def _yn_prefix_normalize(value):
    """The model sometimes writes 'y:Name' instead of 'y;Name' — normalize."""
    v = str(value or "").strip()
    return re.sub(r"^[yn]:", lambda m: m.group(0)[0] + ";", v, flags=re.I)


def _affirm(value):
    """R1 question read: the first token decides — 'y;Bram' -> True, 'n' ->
    False. Pure y/n answers work the same way."""
    v = _yn_prefix_normalize(value).strip()
    if not v:
        return None
    first = re.split(r"[;\n]", v)[0].strip().lower()
    if first in ("y", "1", "yes"):
        return True
    if first in ("n", "0", "no"):
        return False
    return None


def _names_from(value):
    """'y;Bram;Old Fen' -> ['Bram', 'Old Fen']; leading y/n dropped."""
    parts = [p.strip().strip('"') for p in _yn_prefix_normalize(value).split(";")]
    if parts and parts[0].lower() in ("y", "n", "yes", "no", "1", "0"):
        parts = parts[1:]
    return [p for p in parts if p and p.lower() != "none"]


def _pair_lines(value):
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


# --- name resolution & validation --------------------------------------------------

def resolve_name(db, kind, value):
    """Resolve a name-kind answer to its row. Returns (ok, row_or_None)."""
    if not value:
        return False, None
    table = {"npc": "npcs", "building": "buildings", "spell": "spells",
             "move": "attack_moves", "plant": "plants"}.get(kind)
    if table:
        row = engine._row(db, table, value)
        return row is not None, row
    if kind == "item":
        table, row = engine._find_item(db, value)
        return row is not None, row
    if kind == "critter":
        row = engine._row(db, "critters", value)
        return row is not None, row
    if kind == "any-entity":
        for t in ("npcs", "monsters", "critters", "buildings"):
            row = engine._row(db, t, value)
            if row is not None:
                return True, row
        return False, None
    return True, None


# --- engine resolutions (no model involved) ----------------------------------------

# Where a fleeing npc goes: a zone within their own cell, never outside it.
FLED_ZONE = "the far side of the cell"


def post_attack_reaction(db, snap, target_name, result):
    """fight_or_flight: a passive NPC just attacked reacts per their column."""
    row = engine._row(db, "npcs", target_name)
    if row is None or row.get("is_player") or "KILL" in result:
        return None
    was_hostile = bool(row.get("is_hostile"))
    fof = row.get("fight_or_flight", 1)
    if fof == 1:
        if not was_hostile:
            db.execute("UPDATE npcs SET is_hostile=1 WHERE name=?", (target_name,))
            return f"{target_name} turns on the player and fights."
    else:
        db.execute("UPDATE npcs SET location_in_cell=? WHERE name=?",
                   (FLED_ZONE, target_name))
        return f"{target_name} bolts to {FLED_ZONE}, staying out of reach."
    return None


def _agi_of(db, snap, name):
    """Agility for any participant: the player's stat or the entity row."""
    if name == snap["player"]["name"]:
        return snap["player"].get("agility") or 0
    for t in ("npcs", "monsters", "critters"):
        row = engine._row(db, t, name)
        if row is not None:
            return row.get("agility")
    return None


def chase_outcome(db, snap, chaser, chasee):
    """General speed comparison from stats — any chaser and chasee pair.
    Returns (token, text) where token is CAUGHT / LOST / GAINING."""
    c_agi, e_agi = _agi_of(db, snap, chaser), _agi_of(db, snap, chasee)
    if c_agi is None or e_agi is None:
        return None, None
    if c_agi > e_agi:
        return "CAUGHT", f"CHASE CAUGHT — {chaser} catches up to {chasee}."
    if c_agi < e_agi:
        return "LOST", f"CHASE LOST — {chasee} pulls away; {chaser} cannot keep up."
    return "GAINING", f"CHASE GAINING — {chaser} is gaining on {chasee}, closing the gap."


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


def entity_move_calls(text):
    """Parse 'NAME - action' lines into npc-action calls."""
    calls = []
    for line in (text or "").splitlines():
        line = line.strip(" -.")
        if " - " not in line:
            continue
        name, action = line.split(" - ", 1)
        name, action = name.strip(), action.strip()
        if name and action:
            calls.append({"fn": engine.npc_action, "args": {"name": name, "action": action}})
    return calls


def _item_action_from_prose(prose, row, table, player, snap):
    """Route an item beat from the Q22 prose: pickup / consume / equip / drop."""
    p_name = player["name"]
    holder = row.get("holder")
    if holder == snap["key"]:
        return "PICKUP"
    if holder != p_name:
        return None                      # someone else's item — not the player's beat
    low = (prose or "").lower()
    if any(k in low for k in ("eat", "drinking", "drink ", "consume", "use up", "used up")):
        return "CONSUME"
    if any(k in low for k in ("equip", "put on", "puts on", "strap on", "belt on",
                               "wear", "wearing", "don ")):
        if table in ("weapons", "armor"):
            return "EQUIP"
        return None
    if any(k in low for k in ("drop", "leave", "take off", "takes off", "remove", "set down")):
        return "DROPOFF"
    return None                          # ambiguous — the writer narrates it


# --- writer prompt -----------------------------------------------------------------

def _inspect_block(db, value):
    for t in ("npcs", "monsters", "critters", "buildings", "plants", "items",
              "weapons", "armor", "ground_clutter", "crafting_materials"):
        row = engine._row(db, t, value)
        if row is not None:
            return context._fmt_row(row)
    return f"(Nothing named '{value}' found.)"


# Context chunks the writer gets for each pathway (rendered via context.render_chunk).
PATHWAY_CHUNKS = {
    "COMBAT": ["cell:npcs", "cell:monsters"], "DE-ESCALATE": ["cell:npcs"],
    "THREATEN": ["cell:npcs"], "TALK": ["cell:npcs"],
    "TRADE": ["cell:npcs", "cell:floor"], "BUILDING": ["cell:buildings"],
    "HARVEST": ["cell:plants"], "CATCH": ["cell:critters"], "TAME": ["cell:critters"],
    "ITEM": ["cell:floor", "player"], "CHASE": ["cell:npcs", "cell:monsters", "cell:critters"],
    "NPC-LIFE": ["cell:npcs"],
}


def build_write_prompt(db, snap, player_input, events, fired):
    lines = [CORE_PROMPT.rstrip(), ""]
    if any("WORLD EDGE" in e for e in events):
        lines += ["IMPORTANT: a WORLD EDGE result is in the list below. The player's position did"
                  " NOT change this turn. Describe only the blocked edge of the mapped world, never"
                  " a new scene.\n"]
    lines.append("=== THIS TURN'S EVENTS, IN ORDER ===")
    if not events:
        lines.append("(Nothing happened this turn — narrate only the scene.)")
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
    lines += [f"=== PLAYER INPUT ===\n{player_input}"]
    return "\n".join(lines)


# --- the turn ------------------------------------------------------------------------

def _call_with_retry(prompt, parser, stage):
    # non-thinking mode for every call (owner decision): thinking made the
    # model drop the numbered format — it reasoned through the questions and
    # emitted bare values only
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
    """Run the question-tree DM turn. Returns narration text. Raises StageFailed."""
    snap = take_snapshot(db)
    p_name = snap["player"]["name"]

    # R1 — the fixed question sheet + a reason field per question
    r1_prompt, n_total = build_r1_prompt(db, snap, player_input)

    def r1_parser(text):
        p = parse_pairs(text, n_total)
        # a reply with only reason fields filled is still a blank sheet —
        # the check must cover the question numbers alone
        if not any(p.get(i) for i in range(1, len(R1_QUESTIONS) + 1)):
            return None          # no question answers — the model dropped the format
        return p

    raw = _call_with_retry(r1_prompt, r1_parser, "R1 sheet")
    a = {key: raw.get(i, "") for i, (key, _t) in enumerate(R1_QUESTIONS, 1)}
    print(f"[question_tree] R1: {json.dumps(a)}", file=sys.stderr)
    # the model's own explanation of each decision it made — to stderr and
    # into llm_log.jsonl with the full reply; the adjudication reason is
    # also surfaced to the writer when a turn is blocked
    reasons = {key: raw.get(len(R1_QUESTIONS) + i, "").strip()
               for i, (key, _t) in enumerate(R1_QUESTIONS, 1)
               if raw.get(len(R1_QUESTIONS) + i, "").strip()}
    if reasons:
        print(f"[question_tree] R1 REASONS: {json.dumps(reasons)}", file=sys.stderr)

    # the move target resolved from R1: the coordinates as printed in the
    # neighbors lines, or a direction letter — None when unresolvable
    move_target = None
    if _affirm(a.get("move")) is True:
        move_target = _move_target(db, snap, _names_from(a.get("move")))

    # an attack target living in an adjacent cell — rendered into R2 so the
    # model can see what it is adjudicating
    edge_target = None
    atk_names = _names_from(a.get("attack"))
    if _affirm(a.get("attack")) is True and atk_names:
        edge_target = _edge_target_block(db, snap, atk_names[0].strip())

    events = []
    # the player's choreography line — always to the writer when present
    if a.get("actions-taken", "").strip():
        events.append(f"PLAYER CHOREOGRAPHY — {a['actions-taken'].strip()}")

    # R2 — the field dictionary for whatever fired (skipped on pure narration)
    fields = build_r2_fields(db, a)
    r2 = {}
    if fields:
        r2_prompt = build_r2_prompt(db, snap, player_input, a, fields,
                                    move_target=move_target,
                                    edge_target=edge_target)
        raw2 = _call_with_retry(r2_prompt, lambda t: parse_pairs(t, len(fields)), "R2 sheet")
        r2 = {key: raw2.get(i, "") for i, (_b, key, _t) in enumerate(fields, 1)}
        print(f"[question_tree] R2: {json.dumps(r2)}", file=sys.stderr)

    # route pathways from the answered questions
    range_list = _names_from(a.get("range-npcs"))          # THE RANGE LIST (Q18)
    fired = []
    v2 = lambda k: str(r2.get(k, "")).strip()

    def in_range(name):
        return name.strip() in range_list

    def npc_target(question_key):
        """Validate one npc target: exact DB match AND on the range list."""
        names = _names_from(a.get(question_key))
        if not names:
            return None
        who = names[0].strip()
        row = engine._row(db, "npcs", who)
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
    if _affirm(a.get("time")) is True:
        fired.append("TIME")
    if _affirm(a.get("move")) is True:
        if move_target is not None:
            fired.append("MOVE")
        else:
            events.append("CLARIFY — the move target is not an adjacent cell.")
    if _affirm(a.get("chase")) is True:
        ch, ce = parse_chase_pair(a.get("chase"))
        if ch and ce:
            fired.append("CHASE")
    if _affirm(a.get("attack")) is True:
        names = _names_from(a.get("attack"))
        if names:
            tgt = names[0].strip()
            row_npc = engine._row(db, "npcs", tgt)
            row_mon = engine._row(db, "monsters", tgt)
            row_cri = engine._row(db, "critters", tgt)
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
    if _affirm(a.get("building")) is True:
        names = _names_from(a.get("building"))
        if names and resolve_name(db, "building", names[0])[0]:
            fired.append("BUILDING")
    if _affirm(a.get("harvest")) is True:
        names = [n for n in _names_from(a.get("harvest"))]
        good = []
        for n in names:
            ok, row = resolve_name(db, "plant", n)
            if not ok:
                events.append(f"CLARIFY — '{n}' does not match any plant in this scene.")
            elif row is not None:
                good.append(row["name"])
        if good:
            fired.append("HARVEST")
    if _affirm(a.get("catch")) is True:
        names = _names_from(a.get("catch"))
        if names:
            ok, row = resolve_name(db, "critter", names[0])
            if not ok:
                events.append(f"CLARIFY — '{names[0]}' does not match any critter in this scene.")
            elif row is None or not row.get("catchable"):
                events.append(f"CLARIFY — {names[0]} cannot be caught.")
            else:
                fired.append("CATCH")
    if _affirm(a.get("tame")) is True:
        names = _names_from(a.get("tame"))
        if names:
            ok, row = resolve_name(db, "critter", names[0])
            if not ok:
                events.append(f"CLARIFY — '{names[0]}' does not match any critter in this scene.")
            elif row is None or not row.get("tameable"):
                events.append(f"CLARIFY — {names[0]} cannot be tamed.")
            else:
                fired.append("TAME")
    if _affirm(a.get("quest-step")) is True:
        fired.append("QUEST")
    if _affirm(a.get("inspect")) is True:
        names = _names_from(a.get("inspect"))
        if names and (resolve_name(db, "any-entity", names[0])[0]
                      or resolve_name(db, "item", names[0])[0]):
            fired.append("INSPECT")
    if _affirm(a.get("items")) is True:
        fired.append("ITEM")

    # world life: any npc/creature beat question opens the NPC-LIFE pathway
    if any(_affirm(a.get(k)) is True for k in
           ("npc-react", "npc-speak", "npc-move", "npc-npc", "creature-beat")):
        fired.append("NPC-LIFE")

    print(f"[question_tree] routed: {fired}", file=sys.stderr)

    # mutual exclusions per turn
    if "CATCH" in fired and "TAME" in fired:
        ca, ta = _names_from(a.get("catch")), _names_from(a.get("tame"))
        if ca and ta and ca[0] == ta[0]:
            fired.remove("TAME")                    # a caught critter is gone — no taming it
    if "CHASE" in fired:
        ch, ce = parse_chase_pair(a.get("chase"))
        for other in ("CATCH", "TAME"):
            if other in fired and ce in _names_from(a.get(other)):
                fired.remove("CHASE")               # chasing the very thing being caught
                break

    # the global adjudication answer: an explicit n means the intent does not
    # play out — tool pathways are blocked, narration and world life continue
    NARRATION_ONLY = {"TALK", "INSPECT", "BUILDING", "THREATEN", "DE-ESCALATE", "NPC-LIFE"}
    if _affirm(a.get("achieved")) is False:
        keep = set(NARRATION_ONLY)
        # the R2 gate is the movement-specific judgement — a clear way
        # overrides the global achieved-n (the model answers achieved n
        # and move y in the same turn; an explicit n there means no reason
        # to stop the move)
        if "MOVE" in fired and _gate(str(r2.get("move.clear", "")))[0] is False:
            keep.add("MOVE")
        # commerce is deterministic: a shopkeeper who holds the named item
        # and has no reason to refuse (hostile, or being attacked/threatened
        # this turn) still sells — owner rule
        if "TRADE" in fired:
            t_npc = _names_from(a.get("trade"))
            t_item = str(r2.get("trade.item", "")).strip()
            if t_npc and t_item:
                nrow = engine._row(db, "npcs", t_npc[0])
                _t, irow = engine._find_item(db, t_item)
                troubling = bool(nrow and nrow.get("is_hostile")) or \
                    any(_names_from(a.get(k))[:1] == [t_npc[0]] for k in ("attack", "threaten"))
                if (nrow is not None and "shopkeeper" in (nrow.get("role") or "").lower()
                        and not troubling and irow is not None
                        and irow.get("holder") == t_npc[0]):
                    keep.add("TRADE")
        # PATHWAY GATE OVERRIDES (owner): a pathway whose own R2 gate passed
        # affirmatively is not blocked by the global achieved hedge — the
        # specific judgement beats the global one (the small model hedges
        # achieved:n while its own reason says nothing prevents the action)
        for pw, g in (("CATCH", "catch.setup"), ("HARVEST", "harvest.reach"),
                      ("COMBAT", "attack.landed"), ("TAME", "tame.reqs"),
                      ("TRADE", "trade.has-it")):
            if pw in fired and _gate(v2(g))[0] is True:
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
            if _row_dict(db, "SELECT * FROM cells WHERE x=? AND y=?", (tx, ty)) is None:
                events.append(f"engine -> WORLD EDGE — the mapped world ends to the {d} "
                              f"at ({tx},{ty}); the player does not move.")
                continue
            # polarity: the question asks for a REASON they can't move —
            # y = a reason exists (decline, with the model's stated reason);
            # n or blank = no such reason, so the player moves
            ok, why = _gate(v2("move.clear"))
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
            events.append(text)
            # CHAIN RULE: the player catches up to a catchable critter — run the
            # catch backend in the same turn; drops go to the player's inventory.
            if token == "CAUGHT" and ch == p_name:
                row = engine._row(db, "critters", ce)
                if row is not None and row.get("catchable"):
                    calls.append({"fn": engine.catch_critter, "args": {"name": ce, "catcher": p_name}})
                    events.append(f"engine -> CAPTURE — {ce} is caught up and captured on the spot.")
        elif pw == "COMBAT":
            tgt = _names_from(v("attack"))[0]
            move_or_spell = v2("attack.move")
            ok, why = _gate(v2("attack.landed"))
            gate_reasons["attack.landed"] = why
            # RETALIATION: the model rules whether the enemy strikes back this
            # turn; the engine executes it after the player's blow resolves.
            counter_ok, counter_why = _gate(v2("enemy.counter"))
            if v2("enemy.counter"):
                gate_reasons["enemy.counter"] = counter_why
            enemy_retal = {"target": tgt, "counter": counter_ok is True,
                           "move": v2("enemy.move")}
            if ok is False:
                events.append(f"engine -> the blow does not land; {tgt} is not hit."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            ok_move, move_row = resolve_name(db, "move", move_or_spell)
            ok_spell, spell_row = resolve_name(db, "spell", move_or_spell)
            if ok_move:
                calls.append({"fn": engine.attack, "args": {"attacker": p_name, "target": tgt,
                                                         "move_name": move_or_spell}})
            elif ok_spell:
                calls.append({"fn": engine.cast_spell, "args": {"caster": p_name,
                                                             "spell_name": move_or_spell,
                                                             "target": tgt}})
            else:
                events.append(f"CLARIFY — '{move_or_spell}' is not a known attack move or spell.")
        elif pw == "DE-ESCALATE":
            who = _names_from(v("de-escalate"))[0]
            row = engine._row(db, "npcs", who)
            if row is not None and row.get("is_hostile"):
                ok, why = _gate(v2("deesc.stands-down"))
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
            who = _names_from(v("threaten"))[0]
            row = engine._row(db, "npcs", who)
            if row is None or row.get("is_hostile"):
                continue
            g, why = _gate(v2("threaten.backs-down"))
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
            who = _names_from(v("talk"))[0]
            if v2("talk.said"):
                events.append(f"engine -> TALK — {p_name} says to {who}: {v2('talk.said')}")
            resp = v2("talk.response")
            if resp:
                if resp.lower() in ("no reply", "no response"):
                    events.append(f"engine -> {who} does not reply.")
                else:
                    events.append(f'engine -> {who} replies: "{resp}"')
        elif pw == "TRADE":
            npc = _names_from(v("trade"))[0]
            item = v2("trade.item")
            if not item:
                events.append("engine -> no item was named; no trade happens.")
                continue
            ok, why = _gate(v2("trade.has-it"))
            gate_reasons["trade.has-it"] = why
            if ok is False:
                # a shopkeeper declines only when the player is causing them
                # trouble — otherwise the sale goes through (owner rule)
                npc_row = engine._row(db, "npcs", npc)
                role = (npc_row or {}).get("role") or ""
                troubling = bool(npc_row and npc_row.get("is_hostile")) or \
                    any(_names_from(a.get(k))[:1] == [npc] for k in ("attack", "threaten"))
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
            b = _names_from(v("building"))[0]
            d = v2("building.dir")
            ok, why = _gate(v2("building.open"))
            gate_reasons["building.open"] = why
            if ok is False:
                events.append(f"engine -> {b} is not open or accessible right now."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            kind = "entering" if d.strip().rstrip(".").lower() in ("1", "enter", "entering") else "leaving"
            events.append(f"engine -> BUILDING — the player is {kind} {b}.")
        elif pw == "HARVEST":
            ok, why = _gate(v2("harvest.reach"))
            gate_reasons["harvest.reach"] = why
            if ok is False:
                events.append("engine -> out of reach or unsafe; nothing is harvested."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            for n in _names_from(v("harvest")):
                row = engine._row(db, "plants", n)
                if row is None:
                    continue
                if not row.get("harvest_ready"):
                    events.append(f"engine -> {n} is not ready to harvest (cooldown).")
                    continue
                calls.append({"fn": engine.harvest, "args": {"plant_name": n, "collector": p_name}})
        elif pw == "CATCH":
            critter = _names_from(v("catch"))[0]
            ok, why = _gate(v2("catch.setup"))
            gate_reasons["catch.setup"] = why
            if ok is False:
                events.append(f"engine -> the catch is not set up; {critter} gets away."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            calls.append({"fn": engine.catch_critter, "args": {"name": critter, "catcher": p_name}})
        elif pw == "TAME":
            critter = _names_from(v("tame"))[0]
            ok, why = _gate(v2("tame.reqs"))
            gate_reasons["tame.reqs"] = why
            if ok is False:
                events.append(f"engine -> the taming requirements are not met; {critter} stays wild."
                              + (f" Model's reason: {why}." if why else ""))
                continue
            how = v2("tame.how")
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
            ok, why = _gate(v2("quest.confirmed"))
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
            tgt = _names_from(v("inspect"))[0]
            why = v2("inspect.why")
            events.append("=== INSPECTED ENTRY ===\n" + _inspect_block(db, tgt))
            if why:
                events.append(f"engine -> the player checks {tgt} because: {why}")
        elif pw == "ITEM":
            prose = v("items")
            consume = _gate(v2("item.consume"))[0] is True
            for n in _names_from(v2("item.names")):
                table, row = engine._find_item(db, n)
                if row is None:
                    events.append(f"CLARIFY — '{n}' does not match any item in this scene.")
                    continue
                act = _item_action_from_prose(prose, row, table, snap["player"], snap)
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

    # dedupe: a chase-capture and a direct catch of the same critter is one beat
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
                calls.extend(entity_move_calls(val))
                events.append(f"engine -> {val}")
            else:
                # react / speak / move lines: an npc named takes the tool call;
                # anything else is narration
                made = False
                for c in entity_move_calls(val):
                    if engine._row(db, "npcs", c["args"]["name"]) is None:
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
            et_row = engine._row(db, et, et_name)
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

    # combat follow-up: fight_or_flight reactions, in attack order
    for tgt, res in attack_results:
        reaction = post_attack_reaction(db, snap, tgt, res)
        if reaction:
            events.append("engine -> " + reaction)

    # WRITE — the narrator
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
