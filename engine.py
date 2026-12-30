#!/usr/bin/env python3
"""engine.py — the deterministic game engine.

All state changes in V5 happen here, in code. question_tree.py routes each
turn's answered R1/R2 sheets to the right functions below; the model never
writes an argument it was not asked for, and never does damage math, gold
arithmetic, or coordinate tracking itself. Every function returns a short
plain-text result the narrator can use directly — never JSON, never an
exception: bad arguments and impossible actions come back as one-line
complaints.

Usage (debug CLI): python engine.py <function-name> '<json-args>' [DB_PATH]
"""

import json
import random
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
DB_PATH = HERE / "database" / "world.db"

HOLDABLE_TABLES = ["items", "weapons", "armor", "crafting_materials"]
ARMOR_SLOTS = ["head", "chest", "shoulders", "arms", "hands", "legs", "feet"]
JEWELRY_SLOTS = ["necklace", "ring", "bracelet", "face"]
SLOT_COLUMNS = (["equipped_weapon"]
               + [f"armor_{s}" for s in ARMOR_SLOTS]
               + JEWELRY_SLOTS)
DIR_DELTA = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}


# --- helpers -----------------------------------------------------------------

def _get_row_by_name(db, table, name):
    # NOCASE: player input is typed freely; names match whatever case they use
    cur = db.execute(f"SELECT * FROM {table} WHERE name=? COLLATE NOCASE", (name,))
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _list_all_tables(db):
    cur = db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = []
    for (t,) in cur.fetchall():
        cols = [c[1] for c in db.execute(f"PRAGMA table_info({t})")]
        if "name" in cols:      # cells and turn_history have no name column
            tables.append(t)
    return tables


def _get_json_list(row, field):
    v = _get_field(row, field)
    if v is None:
        return []
    try:
        out = json.loads(v)
        return out if isinstance(out, list) else []
    except (ValueError, TypeError):
        # Fallback: handle "a, b, c" as a list (generation tolerance)
        if isinstance(v, str) and v.strip():
            parts = [p.strip().strip('"').strip("'") for p in v.split(",")]
            return [p for p in parts if p]
        return []


def _set_holder(db, item_table, name, holder):
    db.execute(f"UPDATE {item_table} SET holder=? WHERE name=?", (holder, name))


def _find_item(db, name):
    """Return (table, row) for a holdable item in any table.

    Exact match first; a case-insensitive fallback catches the small model's
    habit of lowercasing scene names ("dented steel breastplate")."""
    for t in HOLDABLE_TABLES:
        r = _get_row_by_name(db, t, name)
        if r is not None:
            return t, r
    for t in HOLDABLE_TABLES:
        cur = db.execute(f"SELECT * FROM {t} WHERE lower(name)=lower(?)", (name,))
        cols = [d[0] for d in cur.description]
        r = cur.fetchone()
        if r is not None:
            return t, dict(zip(cols, r))
    return None, None


def _base_max_hp(row):
    if "max_hp" in row and row["max_hp"] is not None:
        return row["max_hp"]
    vit = _get_field(row, "vitality") or 0
    return 100 + 10 * vit


# --- equipment stat stacking ---------------------------------------------------

def _get_field(row, key, default=None):
    """Safe get for both dict and sqlite3.Row."""
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except (IndexError, KeyError):
        return default

def _item_stat_bonuses(db, item_name):
    """Parsed stat_bonuses dict of an item row ({} when none)."""
    table, row = _find_item(db, item_name)
    if row is None:
        return {}
    raw = _get_field(row, "stat_bonuses")
    try:
        val = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
    except (ValueError, TypeError):
        return {}
    if not isinstance(val, dict):
        return {}
    # a corrupted row (e.g. {"strength": "strong"}) must not poison every
    # combat calculation that touches this item's holder (#187) — coerce
    # non-numeric values to 0 instead of raising
    clean = {}
    for k, v in val.items():
        try:
            clean[k] = int(v)
        except (TypeError, ValueError):
            clean[k] = 0
    return clean


def _get_equipment_stat_bonus(db, npc_row, stat_name):
    """Sum a stat bonus from all equipped items' own stat_bonuses."""
    total = 0
    for col in SLOT_COLUMNS:
        item_name = _get_field(npc_row, col)
        if not item_name:
            continue
        v = _item_stat_bonuses(db, item_name).get(stat_name)
        if v:
            total += int(v)
    return total


def _get_effective_stat(db, npc_row, stat_name):
    """Base stat + equipment bonuses."""
    return (_get_field(npc_row, stat_name) or 0) + _get_equipment_stat_bonus(db, npc_row, stat_name)


def _get_weapon_damage_bonus(db, npc_row):
    """Flat damage bonus from the equipped weapon's enchantment_damage column."""
    weapon_name = _get_field(npc_row, "equipped_weapon")
    if not weapon_name:
        return 0
    table, row = _find_item(db, weapon_name)
    if row is None or table != "weapons":
        return 0
    return _get_field(row, "enchantment_damage") or 0


def _get_armor_damage_reduction(db, npc_row):
    """Total percentage damage reduction from equipped armor rows."""
    total = 0
    for slot in ARMOR_SLOTS:
        item_name = _get_field(npc_row, f"armor_{slot}")
        if not item_name:
            continue
        table, row = _find_item(db, item_name)
        if row is None or table != "armor":
            continue
        total += (_get_field(row, "damage_reduction") or 0)
        dr = _item_stat_bonuses(db, item_name).get("damage_reduction")
        if dr:
            total += int(dr)
    return total


def _get_spell_damage_reduction(db, npc_row):
    """Percent of spell damage absorbed by equipped items'
    spell_damage_reduction stat bonuses."""
    total = 0
    for col in SLOT_COLUMNS:
        item_name = _get_field(npc_row, col)
        if not item_name:
            continue
        v = _item_stat_bonuses(db, item_name).get("spell_damage_reduction")
        if v:
            total += int(v)
    return total


def _get_speed_bonus(db, npc_row):
    """Speed bonus from equipped items (adds to agility for dodge)."""
    total = 0
    for col in SLOT_COLUMNS:
        item_name = _get_field(npc_row, col)
        if not item_name:
            continue
        v = _item_stat_bonuses(db, item_name).get("speed")
        if v:
            total += int(v)
    return total


def _get_effective_max_hp(db, npc_row):
    """Max HP including vitality jewelry bonuses."""
    vit = _get_effective_stat(db, npc_row, "vitality")
    return 100 + 10 * vit


def _get_effective_max_mp(db, npc_row):
    """Max MP including arcana jewelry bonuses."""
    arc = _get_effective_stat(db, npc_row, "arcana")
    return 100 + 10 * arc


def _cap_current_to_max(db, npc_row):
    """After equipment change, cap current HP/MP to the new effective max."""
    name = npc_row["name"]
    cur_hp = db.execute("SELECT current_hp FROM npcs WHERE name=?", (name,)).fetchone()
    cur_mp = db.execute("SELECT current_mp FROM npcs WHERE name=?", (name,)).fetchone()
    max_hp = _get_effective_max_hp(db, npc_row)
    max_mp = _get_effective_max_mp(db, npc_row)
    if cur_hp and cur_hp[0] is not None and cur_hp[0] > max_hp:
        db.execute("UPDATE npcs SET current_hp=? WHERE name=?", (max_hp, name))
    if cur_mp and cur_mp[0] is not None and cur_mp[0] > max_mp:
        db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (max_mp, name))


def _get_dodge_percent(db, row, table):
    """Monsters have no stats — basal dodge only."""
    if table != "npcs":
        return 10
    agi = _get_effective_stat(db, row, "agility") + _get_speed_bonus(db, row)
    return min(10 + 5 * agi, 95)


def _find_combatant(db, name):
    """Return (table, row) for an npc or monster."""
    for t in ("npcs", "monsters"):
        r = _get_row_by_name(db, t, name)
        if r is not None:
            return t, r
    return None, None


def _handle_death(db, atable, arow, ttable, trow):
    """Move the victim's drops/loot/gold to the attacker. Returns (loot names, gold)."""
    loot = []
    victim_name = trow["name"]
    if ttable == "monsters":
        for d in _get_json_list(trow, "drops"):
            r = _get_row_by_name(db, "crafting_materials", d)
            if r is not None:
                if atable == "npcs":
                    _set_holder(db, "crafting_materials", d, arow["name"])
                loot.append(d)
    else:  # npc victim: everything they carry or wear goes to the killer
        for t in HOLDABLE_TABLES:
            cur = db.execute(f"SELECT name FROM {t} WHERE holder=?", (victim_name,))
            for (n,) in cur.fetchall():
                if atable == "npcs":
                    _set_holder(db, t, n, arow["name"])
                loot.append(n)
        # clear the dead row's gear references (holder on the item rows is the truth)
        sets = ", ".join(f"{c}=NULL" for c in SLOT_COLUMNS)
        db.execute(f"UPDATE npcs SET {sets} WHERE name=?", (victim_name,))
    # gold: whatever the victim carries goes to the killer
    vgold = _get_field(trow, "gold") or 0
    if vgold > 0:
        if ttable == "monsters":
            db.execute("UPDATE monsters SET gold=0 WHERE name=?", (victim_name,))
        else:
            db.execute("UPDATE npcs SET gold=0 WHERE name=?", (victim_name,))
        if atable == "npcs":
            agold = _get_field(arow, "gold") or 0
            db.execute("UPDATE npcs SET gold=? WHERE name=?", (agold + vgold, arow["name"]))
    return loot, vgold


def _build_cell_summary(db, x, y):
    """One compact line per kind of content in a cell: the cell row, npcs
    (x,y), block tables (cell = "x,y"), and floor holdables (holder = "x,y")."""
    r = _get_row_by_coords(db, x, y)
    if r is None:
        return f"No cell at ({x},{y})."
    key = f"{x},{y}"
    lines = [f"Cell ({key}) — {_get_field(r, 'region', '?')}, {_get_field(r, 'terrain', '?')}"]
    cur = db.execute("SELECT name, role FROM npcs WHERE x=? AND y=?", (x, y))
    npcs = [f"{n}" + (f" ({role})" if role else "") for n, role in cur.fetchall()]
    lines.append(f"Npcs: {', '.join(npcs) or 'none'}")
    cur = db.execute("SELECT name FROM buildings WHERE cell=?", (key,))
    lines.append(f"Buildings: {', '.join(n for (n,) in cur.fetchall()) or 'none'}")
    cur = db.execute("SELECT name FROM monsters WHERE cell=?", (key,))
    lines.append(f"Monsters: {', '.join(n for (n,) in cur.fetchall()) or 'none'}")
    cur = db.execute("SELECT name FROM critters WHERE cell=?", (key,))
    lines.append(f"Critters: {', '.join(n for (n,) in cur.fetchall()) or 'none'}")
    cur = db.execute("SELECT name, harvest_ready FROM plants WHERE cell=?", (key,))
    plants = [f"{n}" + ("" if ready else " (on cooldown)") for n, ready in cur.fetchall()]
    lines.append(f"Plants: {', '.join(plants) or 'none'}")
    floor = []
    for t in HOLDABLE_TABLES:
        cur = db.execute(f"SELECT name FROM {t} WHERE holder=?", (key,))
        floor.extend(n for (n,) in cur.fetchall())
    lines.append(f"Floor items: {', '.join(floor) or 'none'}")
    return "\n".join(lines)


def _get_row_by_coords(db, x, y):
    cur = db.execute("SELECT * FROM cells WHERE x=? AND y=?", (x, y))
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def zone_names(layout):
    """The zone names in a cell's mermaid chart, in chart order."""
    return re.findall(r"\[([^\]]+)\]", str(layout or ""))


def entry_zone(layout):
    """The zone the chart's 'player enters' edge points at, or None."""
    m = re.search(r"player\s+enters\s+-->\s*(?:\S+?)?\[([^\]]+)\]", str(layout or ""))
    if m:
        return m.group(1).strip()
    m = re.search(r"player\s+enters\s+-->\s*([^\n\[]+)", str(layout or ""))
    return m.group(1).strip() if m else None


# --- the engine functions, grouped by table type ---------------------------

# Each function takes the open DB connection first, then its arguments as
# kwargs. Returns a plain-text result; never raises. Groups follow the tables
# each function primarily touches; shared helpers live in the section above.

# --- all tables — search & inspection-----------------------------------


def search_db(db, **args):
    words = [w.lower() for w in re.split(r"\W+", str(args.get("terms", ""))) if w]
    if not words:
        return "No search terms given."
    scored = []
    for table in _list_all_tables(db):
        cur = db.execute(f"SELECT * FROM {table}")
        cols = [d[0] for d in cur.description]
        for r in cur.fetchall():
            row = dict(zip(cols, r))
            hits = {}
            for w in words:
                for c, v in row.items():
                    if v is not None and w in str(v).lower():
                        hits.setdefault(w, []).append(c)
            if len(hits) == len(words):
                scored.append((len(hits), table, row, hits))
    scored.sort(key=lambda s: -s[0])
    if not scored:
        return f"No matches for {words} in any table."
    lines = []
    for _, table, row, hits in scored[:8]:
        label = f"{_get_field(row, 'x')},{_get_field(row, 'y')}" if "name" not in row.keys() else row["name"]
        fields = ", ".join(sorted({c for cs in hits.values() for c in cs}))
        lines.append(f"{table}.{label}: matched {', '.join(hits)} in {fields}")
    return "\n".join(lines)


def get_entry_info(db, **args):
    name = str(args.get("name", "")).strip()
    if not name:
        return "No name given."
    blocks = []
    for table in _list_all_tables(db):
        row = _get_row_by_name(db, table, name)
        if row is None:
            continue
        lines = [f"--- {table} ---"]
        for c, v in row.items():
            lines.append(f"{c}: {v}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) if blocks else f"No entry named '{name}' in any table."


def inspect_entity(db, **args):
    name = str(args.get("name", "")).strip()
    prow = _get_row_by_name(db, "puzzles", name)
    if prow is not None:
        bits = [f"{name} (puzzle)"]
        for f in ("description", "location_in_cell"):
            if prow.get(f):
                bits.append(str(prow[f]))
        bits.append("solved" if _get_field(prow, "solved") == 1
                    else "unsolved — the mechanism is as yet untouched")
        return "\n".join(bits)
    for t in ("critters", "plants", "buildings", "npcs", "monsters"):
        row = _get_row_by_name(db, t, name)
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
    table, row = _find_item(db, name)
    if row is not None:
        return f"{name} ({table}): {row.get('description') or ''} (value {row.get('value')} gold)"
    return f"{name} — no details on file."

# --- cells & world------------------------------------------------------


def move_player(db, **args):
    d = str(args.get("direction", "")).strip().upper()
    if d not in DIR_DELTA:
        return "Direction must be N, S, E, or W."
    cur = db.execute("SELECT * FROM npcs WHERE is_player=1")
    cols = [c[0] for c in cur.description]
    r = cur.fetchone()
    player = dict(zip(cols, r)) if r else None
    if player is None:
        return "No player row found (npcs.is_player=1)."
    x, y = player["x"], player["y"]
    nx, ny = x + DIR_DELTA[d][0], y + DIR_DELTA[d][1]
    cell = _get_row_by_coords(db, nx, ny)
    if cell is None:
        return (f"WORLD EDGE — the mapped world ends to the {d} at ({nx},{ny}). "
                f"The player does not move.")
    # the player arrives in the destination cell's entry zone — the zone the
    # cell's mermaid chart has 'player enters' pointing at
    new_zone = entry_zone(cell["layout"])
    db.execute("UPDATE npcs SET x=?, y=?, location_in_cell=? WHERE name=?",
               (nx, ny, new_zone, player["name"]))
    # the active pet follows the player between cells (one at a time)
    for (cn,) in db.execute("SELECT name FROM critters WHERE active=1 AND cell=?",
                            (f"{x},{y}",)):
        db.execute("UPDATE critters SET cell=?, location_in_cell=? WHERE name=?",
                   (f"{nx},{ny}", new_zone, cn))
    # the active NPC companion follows between cells too
    for (nn,) in db.execute("SELECT name FROM npcs WHERE active=1 AND is_player=0"):
        db.execute("UPDATE npcs SET x=?, y=?, location_in_cell=? WHERE name=?",
                   (nx, ny, new_zone, nn))
    # Escort follow: only the NPC(s) the player is actively escorting move
    # with them. An escort target is any NPC named in an incomplete escort
    # step (a step whose description carries an escort verb). This is what
    # makes an escort step possible at all, without dragging every friendly
    # NPC out of their post. The step's registered cell is the destination,
    # so following keys on the escort target being in the player's CURRENT
    # cell, not on the step's cell.
    escort_names = set()
    # only the quest's NEXT incomplete step counts — a locked escort step
    # must not drag its target along before the escort has been agreed
    for (desc,) in db.execute(
            "SELECT s.description FROM quest_steps s "
            "JOIN quests q ON q.id = s.quest_id "
            "WHERE s.completed = 0 AND q.status NOT IN ('completed','failed') "
            "AND s.step = (SELECT MIN(s2.step) FROM quest_steps s2 "
            "               WHERE s2.quest_id = s.quest_id AND s2.completed = 0)"):
        d = str(desc or "").lower()
        if any(v in d for v in _ESCORT_VERBS):
            escort_names.update(_names_in(db, "npcs", d))
    for en in escort_names:
        erow = _get_row_by_name(db, "npcs", en)
        if erow is None or erow.get("is_player") == 1:
            continue
        if (erow.get("x"), erow.get("y")) != (x, y):
            continue  # not standing with the player right now
        db.execute("UPDATE npcs SET x=?, y=?, location_in_cell=? WHERE name=?",
                   (nx, ny, new_zone, en))
    if cell["discovered"] != 1:
        db.execute("UPDATE cells SET discovered=1 WHERE x=? AND y=?", (nx, ny))
    # fog of war: everything the player can see from here is SEEN — saved
    # permanently, so walk-past cells stay hoverable for a glimpse forever
    db.execute("UPDATE cells SET seen=1 "
               "WHERE ABS(x-?)<=1 AND ABS(y-?)<=1", (nx, ny))
    return _build_cell_summary(db, nx, ny)

# --- npcs---------------------------------------------------------------


def speak_as_npc(db, **args):
    name = str(args.get("name", "")).strip()
    line = str(args.get("line", "")).strip()
    row = _get_row_by_name(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    if not line:
        return "No line given."
    return f"Staged — {name} spoke: {line}"


def npc_action(db, **args):
    name = str(args.get("name", "")).strip()
    action = str(args.get("action", "")).strip()
    row = _get_row_by_name(db, "npcs", name) or _get_row_by_name(db, "monsters", name) or _get_row_by_name(db, "critters", name)
    if row is None:
        return f"No entity named '{name}'."
    if not action:
        return "No action given."
    return f"Staged — {name}: {action}"


def set_hostility(db, **args):
    name = str(args.get("name", "")).strip()
    h = args.get("hostile")
    try:
        h = int(h)
    except (TypeError, ValueError):
        return "hostile must be 0 or 1."
    if h not in (0, 1):
        return "hostile must be 0 or 1."
    row = _get_row_by_name(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    db.execute("UPDATE npcs SET is_hostile=? WHERE name=?", (h, name))
    state = "HOSTILE — they initiate combat against the player" if h else "friendly"
    return f"{name} is now {state}."


def relocate_npc(db, **args):
    name = str(args.get("name", "")).strip()
    location = str(args.get("location", "")).strip()
    row = _get_row_by_name(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    if not location:
        return "No location given."
    db.execute("UPDATE npcs SET location_in_cell=? WHERE name=?", (location, name))
    # the active pet follows the player within the cell too
    prow = db.execute("SELECT x, y FROM npcs WHERE is_player=1").fetchone()
    if prow is not None and _get_field(row, "x") == prow[0] and _get_field(row, "y") == prow[1]:
        for (cn,) in db.execute("SELECT name FROM critters WHERE active=1"):
            db.execute("UPDATE critters SET location_in_cell=? WHERE name=?", (location, cn))
    return f"RELOCATED — {name} moves to {location}, staying in the cell."


def mark_npc_known(db, **args):
    name = str(args.get("name", "")).strip()
    row = _get_row_by_name(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    if row.get("known") == 1:
        return f"{name} is already known to the player."
    db.execute("UPDATE npcs SET known=1 WHERE name=?", (name,))
    return f"REVEAL — {name} is now known to the player."

# --- combat — npcs, monsters, spells------------------------------------


def _combatant_moves(db, attacker, arow=None):
    """The move dicts a combatant can use: their own embedded attack_moves
    plus, for NPCs holding a weapon, that weapon's embedded moves."""
    if arow is None:
        arow = _get_row_by_name(db, "npcs", attacker)
    moves = list(_get_json_list(arow, "attack_moves"))
    if arow.get("equipped_weapon"):
        wtable, wrow = _find_item(db, arow["equipped_weapon"])
        if wrow is not None and wtable == "weapons":
            moves.extend(_get_json_list(wrow, "attack_moves"))
    return [m for m in moves if isinstance(m, dict) and m.get("name")]


ENCHANTER_FEE_GOLD = 25   # what an enchanter NPC charges per enchantment


def enchant_item(db, item, new_name=None, new_description=None,
                 enchantment_damage=None, stat_bonuses=None, confirm=False,
                 paid_to=None, payer=None):
    """Apply an enchantment directly to an item row.

    Saves a backup of the old row to item_backups first, then writes the new
    name, description, enchantment_damage (weapons), and stat_bonuses.
    Overwriting an existing enchantment requires confirm=True — otherwise the
    engine asks the player to confirm and changes nothing.

    paid_to/payer: when an enchanter NPC performs the enchantment, the fee
    (ENCHANTER_FEE_GOLD) moves from the payer to the enchanter; an
    enchantment the player cannot pay for is refused."""
    table, row = _find_item(db, item)
    if row is None:
        return f"No item named '{item}' anywhere."
    old_name = row["name"]
    already = row.get("enchanted")

    if already and not confirm:
        return (f"CONFIRM REQUIRED — {old_name} is already enchanted. "
                f"Enchanting it again overwrites the old enchantment; its current "
                f"values are kept in the backup record. Ask the player to confirm "
                f"the overwrite before trying again.")

    # enchanter fee: refused outright when the payer cannot cover it
    fee = ENCHANTER_FEE_GOLD if paid_to else 0
    payer_gold = 0
    if paid_to:
        prow = _get_row_by_name(db, "npcs", payer) if payer else None
        payer_gold = (prow.get("gold") or 0) if prow is not None else 0
        if payer_gold < fee:
            return (f"CAN'T AFFORD — {paid_to} charges {fee} gold for the "
                    f"enchantment; the player has {payer_gold}.")

    # uniqueness check when renaming
    if new_name and new_name != old_name:
        ntable, nrow = _find_item(db, new_name)
        if nrow is not None:
            return f"An item named '{new_name}' already exists — the enchantment needs an unused name."

    backup = {k: row[k] for k in row.keys()}
    db.execute(
        "INSERT INTO item_backups (ts, item_table, item_name, old_row, note) VALUES (?, ?, ?, ?, ?)",
        (time.strftime("%Y-%m-%dT%H:%M:%S"), table, old_name,
         json.dumps(backup), "enchantment overwrite" if already else "first enchantment"))

    sets, vals = [], []
    if new_name and new_name != old_name:
        sets.append("name=?"); vals.append(new_name)
    if new_description:
        sets.append("description=?"); vals.append(new_description)
    if table == "weapons":
        sets.append("enchantment_damage=?")
        vals.append(int(enchantment_damage) if enchantment_damage is not None else 0)
    if stat_bonuses is not None:
        if not isinstance(stat_bonuses, dict):
            return "stat_bonuses must be an object like {\"strength\": 2}."
        clean = {k: int(v) for k, v in stat_bonuses.items()}
        sets.append("stat_bonuses=?"); vals.append(json.dumps(clean))
    sets.append("enchanted=1")
    db.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE name=?", (*vals, old_name))

    # keep equipment references pointing at the renamed item
    if new_name and new_name != old_name:
        slot_cols = ", ".join(SLOT_COLUMNS)
        for nrow in db.execute(f"SELECT name, {slot_cols} FROM npcs").fetchall():
            nname, slots = nrow[0], nrow[1:]
            slot_updates = {c: new_name for c, v in zip(SLOT_COLUMNS, slots)
                            if (v or "") == old_name}
            if slot_updates:
                setclause = ", ".join(f"{c}=?" for c in slot_updates)
                db.execute(f"UPDATE npcs SET {setclause} WHERE name=?",
                           (*slot_updates.values(), nname))

    if paid_to and payer:
        db.execute("UPDATE npcs SET gold=? WHERE name=?", (payer_gold - fee, payer))
        erow = _get_row_by_name(db, "npcs", paid_to)
        if erow is not None:
            db.execute("UPDATE npcs SET gold=? WHERE name=?",
                       ((erow.get("gold") or 0) + fee, paid_to))

    shown = new_name if new_name and new_name != old_name else old_name
    line = f"ENCHANTED — {shown} was enchanted!"
    if paid_to:
        line += f" Paid {fee} gold to {paid_to}."
    return line


def attack(db, **args):
    attacker, arow = _find_combatant(db, str(args.get("attacker", "")).strip())
    # Critters are display animals or companions — never combatants.
    target_name = str(args.get("target", "")).strip()
    tcrit = _get_row_by_name(db, "critters", target_name)
    if tcrit is not None:
        if _get_field(tcrit, "tamed") == 1:
            return f"'{target_name}' is {arow['name']}'s companion; it does not fight."
        return (f"The blow misses entirely — {target_name} slips free, completely unhurt. "
                f"It looks back at the player, and there is sadness in its eyes.")
    target, trow = _find_combatant(db, target_name)
    move_name = str(args.get("move_name", "")).strip()
    if attacker is None:
        return f"No combatant named '{args.get('attacker')}'."
    if target is None:
        return f"No combatant named '{args.get('target')}'."
    # dead rows persist for npcs (no deletion); re-attacking one is not combat
    thp = _get_field(trow, "current_hp")
    if thp is not None and thp <= 0:
        return f"{trow['name']} is already dead — there is nothing left to strike."
    moves = _combatant_moves(db, attacker, arow)
    move_row = next((m for m in moves if m.get("name") == move_name), None)
    if move_row is None:
        names = [m.get("name") for m in moves]
        return (f"'{move_name}' is not one of {arow['name']}'s moves: {names}.")
    dodge = _get_dodge_percent(db, trow, target)
    if random.randint(1, 100) <= dodge:
        return f"DODGED — {trow['name']} avoids {move_name} ({dodge}% chance)."
    base = move_row["damage"] or 0
    str_eff = _get_effective_stat(db, arow, "strength") if attacker == "npcs" else 0
    mult = 1 + str_eff / 10
    weapon_bonus = _get_weapon_damage_bonus(db, arow) if attacker == "npcs" else 0
    dmg = base * mult + weapon_bonus
    fort_eff = _get_effective_stat(db, trow, "fortitude") if target == "npcs" else (_get_field(trow, "fortitude") or 0)
    armor_red = _get_armor_damage_reduction(db, trow) if target == "npcs" else 0
    total_reduction = min((fort_eff / 2) + armor_red, 80)
    dmg *= (1 - total_reduction / 100)
    dmg = max(1, int(dmg))
    # explicit None check: current_hp of exactly 0 is falsy and must NOT be
    # read as "full HP" — an hp-0 target gets hit, not resurrected (#203)
    thp = _get_field(trow, "current_hp")
    hp = (thp if thp is not None else _base_max_hp(trow)) - dmg
    db.execute(f"UPDATE {target} SET current_hp=? WHERE name=?", (hp, trow["name"]))
    if hp <= 0:
        loot, vgold = _handle_death(db, attacker, arow, target, trow)
        # death is absence: the row goes, and any stale hp reference is cleared
        db.execute("UPDATE monsters SET current_hp=0 WHERE name=?", (trow["name"],))
        db.execute("DELETE FROM monsters WHERE name=?", (trow["name"],))
        bits = list(loot) + ([f"{vgold} gold"] if vgold else [])
        extra = f" Loot to {arow['name']}: {', '.join(bits)}." if bits else ""
        return f"KILL — {trow['name']} dies from {move_name} ({dmg} damage).{extra}"
    mx = _get_effective_max_hp(db, trow) if target == "npcs" else _base_max_hp(trow)
    return (f"HIT — {arow['name']}'s {move_name} hits {trow['name']} for {dmg}. "
            f"{trow['name']} is at {hp}/{mx}.")


def cast_spell(db, **args):
    caster = _get_row_by_name(db, "npcs", str(args.get("caster", "")).strip())
    spell_name = str(args.get("spell_name", "")).strip()
    target_name = str(args.get("target", "")).strip()
    if caster is None:
        return f"No npc named '{args.get('caster')}'."
    known = _get_json_list(caster, "spells_known")
    spell = _get_row_by_name(db, "spells", spell_name)
    # an empty spells_known list means the caster knows NO spells — the
    # old `known and ...` guard let a [] caster cast anything (#74)
    if spell is None or spell_name not in [str(k) for k in known]:
        return f"'{spell_name}' is not in {caster['name']}'s spells_known: {known}."
    cost = _get_field(spell, "mp_cost") or 0
    mp = _get_field(caster, "current_mp") or 0
    if mp < cost:
        return f"Not enough MP — {caster['name']} has {mp}, the spell costs {cost}."
    db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp - cost, caster["name"]))
    heal = _get_field(spell, "heal")
    if heal:
        # a heal spell restores HP to its target (the caster by default, or the
        # named target when one is given) — capped at the target's effective max
        tname = str(args.get("target", "")).strip()
        ttable, trow = "npcs", caster
        if tname and tname != caster["name"]:
            ttable, trow = _find_combatant(db, tname)
            if trow is None:
                db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp, caster["name"]))
                return f"No valid target named '{tname}' — MP refunded."
        tcur = _get_field(trow, "current_hp") or 0
        tmax = (_get_effective_max_hp(db, trow) if ttable == "npcs"
                else _base_max_hp(trow))
        # a corpse cannot be healed back to life — "dead" is current_hp<=0
        # and nothing else records it (#204)
        if tcur <= 0 and trow is not caster:
            db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp, caster["name"]))
            return (f"NO EFFECT — {caster['name']} casts {spell_name}, but "
                    f"{trow['name']} is already dead; the wound does not close "
                    f"(MP refunded).")
        new_hp = min(tcur + int(heal), tmax)
        if new_hp < tcur:
            new_hp = tcur              # a heal never lowers HP (odd state guard)
        healed = new_hp - tcur
        if healed > 0:
            db.execute(f"UPDATE {ttable} SET current_hp=? WHERE name=?",
                       (new_hp, trow["name"]))
        return (f"HEALED — {caster['name']} casts {spell_name}, "
                f"{trow['name']} recovers {healed} HP "
                f"({new_hp}/{tmax}, MP now {mp - cost}). "
                f"{_get_field(spell, 'description', '')}")
    if _get_field(spell, "damage") is None:
        return (f"CAST — {caster['name']} casts {spell_name} (MP now {mp - cost}). "
                f"{_get_field(spell, 'description', '')}")
    target, trow = _find_combatant(db, target_name)
    if target is None:
        db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp, caster["name"]))  # refund
        return f"No valid target named '{target_name}' — MP refunded."
    thp = _get_field(trow, "current_hp")
    if thp is not None and thp <= 0:   # corpses are not spell targets (#91)
        db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp, caster["name"]))
        return f"{trow['name']} is already dead — the spell finds no living target (MP refunded)."
    dodge = _get_dodge_percent(db, trow, target)
    if random.randint(1, 100) <= dodge:
        return f"DODGED — {trow['name']} avoids {spell_name} ({dodge}% chance)."
    wis_eff = _get_effective_stat(db, caster, "wisdom")
    fort_eff = _get_effective_stat(db, trow, "fortitude") if target == "npcs" else (_get_field(trow, "fortitude") or 0)
    armor_red = _get_armor_damage_reduction(db, trow) if target == "npcs" else 0
    spell_red = _get_spell_damage_reduction(db, trow) if target == "npcs" else 0
    total_reduction = min((fort_eff / 2) + armor_red + spell_red, 80)
    dmg = (spell["damage"] or 0) * (1 + wis_eff / 10)
    dmg *= (1 - total_reduction / 100)
    dmg = max(1, int(dmg))
    thp = _get_field(trow, "current_hp")   # explicit None: 0 HP stays 0 (#203)
    hp = (thp if thp is not None else _base_max_hp(trow)) - dmg
    db.execute(f"UPDATE {target} SET current_hp=? WHERE name=?", (hp, trow["name"]))
    if hp <= 0:
        loot, vgold = _handle_death(db, "npcs", caster, target, trow)
        # melee deletes the monster row; a spell kill must leave the same
        # absence, or the corpse persists with negative hp and the writer
        # narrates it as alive (#202)
        if target == "monsters":
            db.execute("UPDATE monsters SET current_hp=0 WHERE name=?", (trow["name"],))
            db.execute("DELETE FROM monsters WHERE name=?", (trow["name"],))
        bits = list(loot) + ([f"{vgold} gold"] if vgold else [])
        extra = f" Loot to {caster['name']}: {', '.join(bits)}." if bits else ""
        return f"KILL — {trow['name']} dies from {spell_name} ({dmg} damage).{extra}"
    mx = _get_effective_max_hp(db, trow) if target == "npcs" else _base_max_hp(trow)
    return (f"HIT — {caster['name']}'s {spell_name} hits {trow['name']} for {dmg}. "
            f"{trow['name']} is at {hp}/{mx}.")

# --- critters & chases--------------------------------------------------


def tame_critter(db, **args):
    crit_n = str(args.get("name", "")).strip()
    tamer = str(args.get("tamer", "")).strip()
    crit = _get_row_by_name(db, "critters", crit_n)
    if crit is None:
        return f"No critter named '{crit_n}'."
    if _get_field(crit, "tameable") != 1:
        return f"'{crit_n}' cannot be tamed."
    npc = _get_row_by_name(db, "npcs", tamer)
    if npc is None:
        return f"No npc named '{tamer}'."
    # taming unlocks the critter AND makes it the active pet: the player just
    # earned it, so it is the one that follows now (the old pet rests at home)
    db.execute("UPDATE critters SET tamed=1, active=0 WHERE tamed=1")
    db.execute("UPDATE critters SET tamed=1, active=1 WHERE name=?", (crit_n,))
    # a tamed companion starts its life with its tamer
    pz = _get_field(npc, "location_in_cell")
    if pz:
        db.execute("UPDATE critters SET location_in_cell=? WHERE name=?", (pz, crit_n))
    req = _get_field(crit, "tame_requirements")
    return f"TAMED — {crit_n} follows {tamer} now." + (f" (Requirements were: {req})" if req else "")


def list_companions(db, **args):
    """The player's unlocked companions and which one travels now. Used by
    the /pet and /companion commands; plain text, one line per animal."""
    p = _get_row_by_name(db, "npcs", str(args.get("player", "")).strip())
    if p is None:
        return "No player found."
    lines = []
    pets = [dict(zip([d[0] for d in db.execute("SELECT * FROM critters").description], r))
            for r in db.execute("SELECT * FROM critters WHERE tamed=1 ORDER BY name")]
    if not pets:
        lines.append("Pets: none tamed yet.")
    else:
        lines.append("Pets:")
        for c in pets:
            mark = "*" if c.get("active") else " "
            lines.append(f"  {mark} {c['name']}")
    comps = [dict(zip([d[0] for d in db.execute("SELECT * FROM npcs").description], r))
             for r in db.execute("SELECT * FROM npcs WHERE is_player=0 AND active=1 ORDER BY name")]
    if comps:
        lines.append("Companions:")
        for n in comps:
            lines.append(f"  * {n['name']}")
    else:
        lines.append("Companions: none traveling.")
    return "\n".join(lines)


def set_active_pet(db, **args):
    """/pet <name> — switch which tamed pet travels with the player. The
    outgoing pet stays where it stands (it does not vanish); the incoming one
    starts in the player's cell. Returns the swap for the narrator."""
    want = str(args.get("name", "")).strip()
    crit = _get_row_by_name(db, "critters", want)
    if crit is None:
        return f"No critter named '{want}'."
    if _get_field(crit, "tamed") != 1:
        return f"'{want}' has not been tamed yet."
    player = _get_row_by_name(db, "npcs", str(args.get("player", "")).strip())
    if player is None:
        return "No player found."
    cur = db.execute("SELECT name FROM critters WHERE tamed=1 AND active=1").fetchone()
    old_name = cur[0] if cur else None
    if old_name == crit["name"]:
        return f"{crit['name']} is already at {player['name']}'s side."
    px, py = _get_field(player, "x"), _get_field(player, "y")
    pz = _get_field(player, "location_in_cell")
    db.execute("UPDATE critters SET active=0 WHERE tamed=1")
    db.execute("UPDATE critters SET active=1, cell=?, location_in_cell=? WHERE name=?",
               (f"{px},{py}", pz, crit["name"]))
    db.commit()
    line = f"PET SET — {crit['name']} is at {player['name']}'s side now."
    if old_name:
        line += f" {old_name} stays behind."
    return line


def set_active_companion(db, **args):
    """/companion <name> — switch which NPC companion travels with the player.
    'none' stands the current one down. The companion starts in the player's
    cell; the outgoing one stays where it stands."""
    want = str(args.get("name", "")).strip()
    player = _get_row_by_name(db, "npcs", str(args.get("player", "")).strip())
    if player is None:
        return "No player found."
    current = db.execute("SELECT name FROM npcs WHERE is_player=0 AND active=1").fetchone()
    current_name = current[0] if current else None
    if want.lower() in ("none", "off", ""):
        if current_name is None:
            return "No companion is traveling."
        db.execute("UPDATE npcs SET active=0 WHERE name=?", (current_name,))
        db.commit()
        return f"COMPANION SET — {current_name} is stood down."
    npc = _get_row_by_name(db, "npcs", want)
    if npc is None:
        return f"No npc named '{want}'."
    if npc.get("is_player"):
        return "The player is not a companion."
    if npc.get("is_hostile"):
        return f"'{want}' is hostile; it will not travel with anyone."
    if current_name == want:
        return f"{want} is already at {player['name']}'s side."
    px, py = _get_field(player, "x"), _get_field(player, "y")
    pz = _get_field(player, "location_in_cell")
    db.execute("UPDATE npcs SET active=0 WHERE is_player=0")
    db.execute("UPDATE npcs SET active=1, x=?, y=?, location_in_cell=?, known=1 WHERE name=?",
               (px, py, pz, want))
    db.commit()
    line = f"COMPANION SET — {want} is at {player['name']}'s side now."
    if current_name:
        line += f" {current_name} stays behind."
    return line


def companion_stay(db, **args):
    """Stay here for now — the companion holds its position. The engine's
    only state change is the scene line the writer stages; nothing moves."""
    name = str(args.get("companion", "")).strip()
    row = _get_row_by_name(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    loc = _get_field(row, "location_in_cell") or "this spot"
    return f"COMMAND — {name} stays here for now, at {loc}."


def companion_follow(db, **args):
    """Follow me — the companion falls in beside the player in this cell.
    It keeps following between cells while active; this is the in-cell step."""
    name = str(args.get("companion", "")).strip()
    row = _get_row_by_name(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    player = db.execute("SELECT location_in_cell FROM npcs WHERE is_player=1").fetchone()
    pz = (player[0] if player else None) or "the player's side"
    db.execute("UPDATE npcs SET location_in_cell=? WHERE name=?", (pz, name))
    db.commit()
    return f"COMMAND — {name} falls in beside the player at {pz}."


def _get_agility(db, name):
    """Chase speed for any entity: npcs use effective agility (base +
    equipment enchantments + speed bonuses); monsters use their basal
    agility column; critters carry no stats — None. Unknown names: None."""
    row = _get_row_by_name(db, "npcs", name)
    if row is not None:
        return ((_get_effective_stat(db, row, "agility") or 0)
                + _get_speed_bonus(db, row))
    row = _get_row_by_name(db, "monsters", name)
    if row is not None:
        return row.get("agility") or 0
    row = _get_row_by_name(db, "critters", name)
    if row is not None:
        return None
    return None


def resolve_chase(db, **args):
    chaser = str(args.get("chaser", "")).strip()
    chasee = str(args.get("chasee", "")).strip()
    c_agi, e_agi = _get_agility(db, chaser), _get_agility(db, chasee)
    # Critters are never caught — a chaser with any speed data corners a
    # statless critter; it stops and watches. No state change.
    if e_agi is None and c_agi is not None:
        return f"CHASE CORNERED — {chaser} closes in; {chasee} stops running and watches."
    if c_agi is None or e_agi is None:
        # a party with no agility data — cannot be compared; the writer
        # narrates the beat
        return (f"CHASE HANGS OPEN — {chaser} and {chasee} circle each other; "
                f"neither gains ground this turn.")
    if c_agi > e_agi:
        return f"CHASE CAUGHT — {chaser} catches up to {chasee}."
    if c_agi < e_agi:
        return f"CHASE LOST — {chasee} pulls away; {chaser} cannot keep up."
    return f"CHASE GAINING — {chaser} is gaining on {chasee}, closing the gap."

# --- items & equipment — items, weapons, armor, crafting_materials------


def move_item(db, **args):
    name = str(args.get("item", "")).strip()
    src = str(args.get("from", "")).strip()
    dst = str(args.get("to", "")).strip()
    table, row = _find_item(db, name)
    if row is None:
        return f"No item named '{name}' in items, weapons, armor, or crafting_materials."
    holder = _get_field(row, "holder")
    if holder != src:
        return f"'{name}' is held by '{holder}', not '{src}'."
    _set_holder(db, table, name, dst)
    return f"Moved {name} from {src} to {dst}."


def trade(db, **args):
    name = str(args.get("item", "")).strip()
    buyer_n = str(args.get("buyer", "")).strip()
    seller_n = str(args.get("seller", "")).strip()
    table, row = _find_item(db, name)
    if row is None:
        return f"No item named '{name}'."
    if _get_field(row, "holder") != seller_n:
        return f"'{name}' is not in {seller_n}'s keeping (held by '{_get_field(row, 'holder')}')."
    buyer = _get_row_by_name(db, "npcs", buyer_n)
    seller = _get_row_by_name(db, "npcs", seller_n)
    if buyer is None or seller is None:
        return f"Buyer and seller must both be npcs."
    value = _get_field(row, "value") or 0
    charisma_eff = min(_get_effective_stat(db, seller, "charisma"), 10)
    price = max(0, round(value * (1 - charisma_eff / 20)))
    bgold = _get_field(buyer, "gold") or 0
    if bgold < price:
        return f"REFUSED — {buyer_n} has {bgold} gold; the price is {price}."
    db.execute("UPDATE npcs SET gold=? WHERE name=?", (bgold - price, buyer_n))
    sgold = _get_field(seller, "gold") or 0
    db.execute("UPDATE npcs SET gold=? WHERE name=?", (sgold + price, seller_n))
    _set_holder(db, table, name, buyer_n)
    return f"SOLD — {buyer_n} buys {name} from {seller_n} for {price} gold."


def equip_to(db, **args):
    npc_n = str(args.get("npc", "")).strip()
    item_n = str(args.get("item", "")).strip()
    npc = _get_row_by_name(db, "npcs", npc_n)
    if npc is None:
        return f"No npc named '{npc_n}'."
    table, row = _find_item(db, item_n)
    if row is None or table == "crafting_materials":
        return f"'{item_n}' is not a weapon, armor piece, or jewelry item."
    if table == "weapons":
        slot_col = "equipped_weapon"
    else:
        slot = (_get_field(row, "slot") or "").strip()
        if table == "armor" and slot not in ARMOR_SLOTS:
            return f"'{item_n}' has no valid armor slot (got '{slot}')."
        if table == "items" and slot not in JEWELRY_SLOTS:
            return f"'{item_n}' has no jewelry slot field — it is not wearable."
        # armor rows carry the bare slot name ("chest") — the npc column
        # is prefixed ("armor_chest"); jewelry slots are already columns
        slot_col = f"armor_{slot}" if table == "armor" else slot
    floor = f"{_get_field(npc, 'x')},{_get_field(npc, 'y')}"
    if _get_field(row, "holder") not in (npc_n, floor):
        return f"'{item_n}' is not in {npc_n}'s inventory or on their cell floor (held by '{_get_field(row, 'holder')}')."
    old = _get_field(npc, slot_col)
    if old:
        old_table, _ = _find_item(db, old)
        if old_table:
            _set_holder(db, old_table, old, npc_n)  # back to inventory
    db.execute(f"UPDATE npcs SET {slot_col}=? WHERE name=?", (item_n, npc_n))
    _set_holder(db, table, item_n, npc_n)
    fresh = _get_row_by_name(db, "npcs", npc_n)
    _cap_current_to_max(db, fresh)
    return f"EQUIPPED — {npc_n} wears {item_n} in {slot_col}" + (f"; {old} returned to inventory." if old else ".")


def unequip_from(db, **args):
    npc_n = str(args.get("npc", "")).strip()
    slot = str(args.get("slot", "")).strip()
    npc = _get_row_by_name(db, "npcs", npc_n)
    if npc is None:
        return f"No npc named '{npc_n}'."
    col = f"armor_{slot}" if slot in ARMOR_SLOTS else slot
    if col not in SLOT_COLUMNS:
        return f"'{slot}' is not a valid slot: {', '.join(SLOT_COLUMNS)}."
    item_n = _get_field(npc, col)
    if not item_n:
        return f"{npc_n} has nothing equipped in {col}."
    table, _ = _find_item(db, item_n)
    floor = f"{_get_field(npc, 'x')},{_get_field(npc, 'y')}"
    db.execute(f"UPDATE npcs SET {col}=NULL WHERE name=?", (npc_n,))
    if table:
        _set_holder(db, table, item_n, floor)
    fresh = _get_row_by_name(db, "npcs", npc_n)
    _cap_current_to_max(db, fresh)
    return f"DROPPED — {item_n} lies on the floor of ({floor})."


def consume_item(db, **args):
    name = str(args.get("item", "")).strip()
    table, row = _find_item(db, name)
    if row is None:
        return f"No item named '{name}' in items, weapons, armor, or crafting_materials."
    # consumability: the schema has no consumable flag. Weapons/armor and
    # jewelry are WORN (equip/unequip are their beats), and crafting_materials
    # are stock for future crafting — consuming either is a data-loss trap,
    # not a use (#5). Only generic `items` rows are consumable.
    if table == "crafting_materials":
        return f"'{name}' is a crafting material — it is stock, not consumed."
    if table in ("weapons", "armor"):
        return f"'{name}' is equipment — it is worn, not consumed."
    if table == "items" and (_get_field(row, "slot") or "") in JEWELRY_SLOTS:
        return f"'{name}' is jewelry — it is worn, not consumed."
    # custody: only the player's own items may be consumed (#138) — an item
    # on the player's cell floor counts (pick up and use in one beat)
    prow = db.execute("SELECT name, x, y FROM npcs WHERE is_player=1").fetchone()
    if prow is None:
        return "No player row found — cannot check keeping."
    holder = _get_field(row, "holder")
    if holder not in (prow[0], f"{prow[1]},{prow[2]}"):
        return f"'{name}' is not in your keeping (held by '{holder}')."
    db.execute(f"DELETE FROM {table} WHERE name=?", (name,))
    return f"CONSUMED — {name} is used up and gone."

# --- plants & time------------------------------------------------------


def harvest(db, **args):
    plant_n = str(args.get("plant_name", "")).strip()
    collector = str(args.get("collector", "")).strip()
    plant = _get_row_by_name(db, "plants", plant_n)
    if plant is None:
        return f"No plant named '{plant_n}'."
    if _get_field(plant, "harvest_ready") != 1:
        return (f"NOT READY — {plant_n} is on cooldown "
                f"({_get_field(plant, 'current_cooldown')} turns remaining).")
    npc = _get_row_by_name(db, "npcs", collector)
    if npc is None:
        return f"No npc named '{collector}'."
    got = []
    for m in _get_json_list(plant, "harvest"):
        if _get_row_by_name(db, "crafting_materials", m) is not None:
            _set_holder(db, "crafting_materials", m, collector)
            got.append(m)
    db.execute("UPDATE plants SET current_cooldown=?, harvest_ready=0 WHERE name=?",
               (_get_field(plant, "cooldown") or 0, plant_n))
    return f"HARVESTED — {collector} gathers {', '.join(got) or 'nothing'}; {plant_n} regrows in {_get_field(plant, 'cooldown')} turns."


def advance_time(db, **args):
    try:
        turns = int(args.get("turns"))
    except (TypeError, ValueError):
        return "turns must be a number."
    if turns < 1:
        return "turns must be at least 1."
    # only the plants in the player's cell are reported: a cooldown list from
    # elsewhere in the world is routing data the writer must never see, and
    # naming distant plants in the prose is how they leak into the scene
    px, py = db.execute("SELECT x, y FROM npcs WHERE is_player=1").fetchone()
    key = f"{px},{py}"
    ready_now = []
    cur = db.execute("SELECT name, current_cooldown FROM plants WHERE cell=? AND current_cooldown > 0", (key,))
    for name, cd in cur.fetchall():
        new_cd = max(0, cd - turns)
        db.execute("UPDATE plants SET current_cooldown=?, harvest_ready=? WHERE name=?",
                   (new_cd, 1 if new_cd == 0 else 0, name))
        if new_cd == 0:
            ready_now.append(name)
    return (f"TIME — {turns} turn(s) pass."
            + (f" Ready to harvest: {', '.join(ready_now)}." if ready_now else ""))

# --- buildings----------------------------------------------------------


def building_entry(db, **args):
    name = str(args.get("name", "")).strip()
    direction = str(args.get("direction", "")).strip().lower()
    row = _get_row_by_name(db, "buildings", name)
    if row is None:
        return f"No building named '{name}'."
    if direction not in ("entering", "leaving"):
        return "direction must be entering or leaving."
    return f"STAGED — the player is {direction} {name}."

# --- quests-------------------------------------------------------------


def _pay_entries(db, entries, npc_row):
    """Apply parsed reward/punishment entries to an NPC. Returns narrator lines."""
    lines = []
    gold = 0
    for e in entries:
        if not isinstance(e, dict):
            continue
        t = str(e.get("type", ""))
        if t == "gold":
            gold += int(e.get("amount") or 0)
        elif t == "prose":
            txt = str(e.get("text") or "").strip()
            if txt:
                lines.append(txt)
        else:  # item / weapon / armor / spell / crafting_material
            name = str(e.get("name") or "").strip()
            table = {"item": "items", "weapon": "weapons", "armor": "armor",
                     "spell": "spells", "crafting_material": "crafting_materials"}.get(t)
            if table is None:
                continue
            qty = max(1, int(e.get("qty") or 1))
            row = _get_row_by_name(db, table, name)
            if row is None:
                continue  # dangling reference — skip, never crash the payout
            if t == "spell":
                known = _get_json_list(npc_row, "spells_known")
                if name not in known:
                    known.append(name)
                    db.execute("UPDATE npcs SET spells_known=? WHERE name=?",
                               (json.dumps(known), npc_row["name"]))
            elif t == "crafting_material":
                # qty>1 of a named material = numbered duplicates ("Slime Core 2")
                for i in range(qty):
                    nm = name if i == 0 else f"{name} {i + 1}"
                    if _get_row_by_name(db, table, nm) is None:
                        desc = _get_field(row, "description")
                        db.execute(f"INSERT INTO {table} (name, description, value, effect, holder, stat_bonuses, enchanted) "
                                   f"VALUES (?,?,?,?,?,?,0)",
                                   (nm, desc, _get_field(row, "value"), None,
                                    npc_row["name"], "{}"))
                _set_holder(db, table, name, npc_row["name"])
            else:
                _set_holder(db, table, name, npc_row["name"])
            if table != "spells":
                lines.append(f"{name}" + (f" x{qty}" if qty > 1 else ""))
    if gold:
        db.execute("UPDATE npcs SET gold=? WHERE name=?",
                   ((_get_field(npc_row, "gold") or 0) + gold, npc_row["name"]))
        lines.append(f"{gold} gold")
    return lines


# --- random events ----------------------------------------------------------------
# Mundane everyday flavor (the random_events table): a small scene the engine
# rolls on calm turns and the writer weaves into the narration. The roll is
# deterministic odds — a calm turn (no combat, no staged speech, no move) has
# a 1-in-12 chance to fire one of the cell's events, with a per-cell cooldown
# so the same event never repeats back-to-back. Events change nothing in the
# DB: they are narration beats whose aftermath lives in the story (the writer
# plays the traces forward in later turns). No custody fields, no per-event
# code — the table is the whole system.

EVENT_CHANCE_PCT = 8          # ~1 in 12 calm turns (stakeholder: rare)
EVENT_COOLDOWN_TURNS = 12     # a fired event rests this many turns

_CALM_ABSENE = ("COMBAT", "COMMAND", "CAST", "PUZZLE", "TALK", "TRADE",
                "THREATEN", "DE-ESCALATE", "TAME", "BUILDING", "HARVEST",
                "ENCHANT", "INSPECT", "ITEM", "QUEST", "MOVE", "CHASE")


def _events_last_fired(db):
    """{(cell, event name): turn-id} of the last firing of each event, from
    the notices column of turn_history (the engine's own record). Keyed by
    cell too: the same event name in two cells cools down separately."""
    out = {}
    for r in db.execute("SELECT id, x, y, notices FROM turn_history ORDER BY id"):
        if not r[3]:
            continue
        try:
            notices = json.loads(r[3])
        except (TypeError, ValueError):
            continue
        if not isinstance(notices, list):
            continue
        cell = f"{r[1]},{r[2]}"
        for n in notices:
            s = str(n)
            if s.startswith("EVENT — "):
                out[(cell, s.split(" — ", 1)[1].split(":", 1)[0].strip())] = r[0]
    return out


def maybe_random_event(db, **args):
    """Roll the cell's ambient-event chance for one finished turn. Returns
    the event row dict when one fires, else None. The roll happens BEFORE
    the writer runs; the caller folds the fired event into the events list
    so the narrator weaves it in."""
    fired = list(args.get("fired") or [])
    if any(pw in _CALM_ABSENE for pw in fired):
        return None                      # a busy turn gets no ambient beat
    cell = str(args.get("cell") or "").strip()
    if not cell:
        return None
    rows = [dict(zip([d[0] for d in db.execute("SELECT * FROM random_events").description], r))
            for r in db.execute("SELECT * FROM random_events WHERE cell=? ORDER BY name", (cell,))]
    if not rows:
        return None
    last = _events_last_fired(db)
    cur_turn = db.execute("SELECT COALESCE(MAX(id), 0) FROM turn_history").fetchone()[0]
    fresh = [r for r in rows
             if cur_turn - int(last.get((cell, r["name"]), 0)) >= EVENT_COOLDOWN_TURNS]
    if not fresh:
        return None                      # every event here is still resting
    if random.randint(1, 100) > EVENT_CHANCE_PCT:
        return None
    return random.choice(fresh)


# --- hostile initiative ------------------------------------------------------
# Monsters and hostile npcs act on their own volition — not only as
# retaliation. The gate is PROXIMITY: a hostile only strikes when it stands in
# the player's current zone (location_in_cell matches the player's). One on
# the far side of the cell is a different zone and never acts. On a calm turn
# (no combat/interaction pathway fired) each nearby hostile gets a chance to
# strike; at most one does per turn, so a group never gangs the player. The
# strike is a real engine.attack — damage, dodge, death, and loot are the
# engine's, not the model's. A per-hostile cooldown keeps one enemy from
# machine-gunning the player every turn they linger.

HOSTILE_CHANCE_PCT = 25        # ~1 in 4 calm turns a nearby hostile acts
HOSTILE_COOLDOWN_TURNS = 3     # after striking, it rests this many turns

# pathways that mean the player is already engaging someone: on those turns
# the fight is the player's to drive, so nothing adds a surprise blow on top
_HOSTILE_CALM_ABSENE = _CALM_ABSENE


def _hostile_cooldowns(db):
    """{hostile name: turn-id} of its last initiative strike, from the
    notices column of turn_history (the engine's own record)."""
    out = {}
    for r in db.execute("SELECT id, notices FROM turn_history ORDER BY id"):
        if not r[1]:
            continue
        try:
            notices = json.loads(r[1])
        except (TypeError, ValueError):
            continue
        if not isinstance(notices, list):
            continue
        for n in notices:
            s = str(n)
            if s.startswith("AMBUSH — "):
                out[s.split(" — ", 1)[1].split(" strikes", 1)[0].strip()] = r[0]
    return out


def maybe_hostile_initiative(db, **args):
    """Roll the nearby hostiles' volition for one finished turn. Returns a
    strike dict {name, move, result} when one fires, else None. Proximity is
    the gate: only a hostile in the player's current zone can act. The caller
    folds the strike into the events/notices so the writer narrates it."""
    fired = list(args.get("fired") or [])
    if any(pw in _HOSTILE_CALM_ABSENE for pw in fired):
        return None                       # a busy turn is already a fight
    snap = args.get("snap")
    if not snap:
        return None
    pz = str((snap.get("player") or {}).get("location_in_cell") or "").strip().lower()
    p_name = str((snap.get("player") or {}).get("name") or "").strip()
    if not pz or not p_name:
        return None
    # every hostile in the player's cell AND zone: monsters, and hostile npcs
    candidates = []
    for m in snap.get("monsters") or []:
        loc = str(m.get("location_in_cell") or "").strip().lower()
        if loc == pz and (m.get("current_hp") or 0) > 0:
            candidates.append(m["name"])
    for n in snap.get("npcs") or []:
        if n.get("is_player") or not n.get("is_hostile"):
            continue
        loc = str(n.get("location_in_cell") or "").strip().lower()
        if loc == pz and (n.get("current_hp") or 0) > 0:
            candidates.append(n["name"])
    if not candidates:
        return None
    last = _hostile_cooldowns(db)
    cur_turn = db.execute("SELECT COALESCE(MAX(id), 0) FROM turn_history").fetchone()[0]
    # a hostile that has never struck (absent from last) is always fresh;
    # one that has must rest HOSTILE_COOLDOWN_TURNS turns before acting again
    fresh = [c for c in candidates
             if c not in last
             or cur_turn - int(last[c]) >= HOSTILE_COOLDOWN_TURNS]
    if not fresh:
        return None                       # every nearby hostile is resting
    striker = random.choice(fresh)
    if random.randint(1, 100) > HOSTILE_CHANCE_PCT:
        return None
    srow = _get_row_by_name(db, "monsters", striker) or _get_row_by_name(db, "npcs", striker)
    moves = [m.get("name") for m in _combatant_moves(db, striker, srow) if m.get("name")]
    if not moves:
        return None                       # no named moves: it cannot strike
    move = random.choice(moves)
    result = attack(db, attacker=striker, target=p_name, move_name=move)
    return {"name": striker, "move": move, "result": result}


# --- puzzles ------------------------------------------------------------------
# A puzzle is a stationary mechanism in a cell (the puzzles table): a vaguely
# described object the player works on. Solutions are LLM-judged — the DM
# route (Set 1/2/3) judges the attempt against the puzzle's prose description
# and its spirit (creative solutions count when they plausibly work in the
# fiction); the engine owns the bookkeeping: what the puzzle is, whether it
# is solved, and the fact that a step built on the puzzle cannot complete
# before the puzzle itself is solved. No custody fields, no per-puzzle code.

def puzzle_row(db, description, pcell):
    """The puzzle a step description points at: a step mentioning 'puzzle'
    whose prose names a puzzles-table row in this cell. Returns the row or
    None (a step that is not a puzzle step)."""
    text = str(description or "").lower()
    if "puzzle" not in text:
        return None
    for (n,) in db.execute("SELECT name FROM puzzles WHERE cell=? ORDER BY name", (pcell,)):
        if str(n).lower() in text:
            row = _get_row_by_name(db, "puzzles", n)
            if row is not None:
                return row
    return None


def puzzle_step_for(db, pname, cell):
    """The quest step built on a puzzle: the lowest incomplete step of an open
    quest, in this cell, whose description names this puzzle. Returns
    (quest_name, step) or None. Used to complete the step in the same beat as
    the solve — the puzzle's pass condition is the step's pass condition."""
    row = _get_row_by_name(db, "puzzles", pname)
    if row is None:
        return None
    best = None
    for r in db.execute(
            "SELECT q.name AS qname, s.step, s.description FROM quest_steps s "
            "JOIN quests q ON q.id = s.quest_id "
            "WHERE s.cell=? AND s.completed=0 AND q.status NOT IN ('completed','failed') "
            "ORDER BY s.step", (cell,)):
        # only the quest's CURRENT (lowest incomplete) step counts — a locked
        # later step must not be completed out of order
        cur = db.execute("SELECT MIN(step) FROM quest_steps WHERE quest_id="
                         "(SELECT id FROM quests WHERE name=?) AND completed=0",
                         (r["qname"],)).fetchone()[0]
        if cur != r["step"]:
            continue
        desc = str(r["description"] or "").lower()
        if "puzzle" in desc and str(pname).lower() in desc:
            if best is None or r["step"] < best[1]:
                best = (r["qname"], r["step"])
    return best


def puzzle_solved(db, **args):
    """Report a puzzle's solved state. A fact read, not a state change."""
    row = _get_row_by_name(db, "puzzles", str(args.get("name", "")).strip())
    if row is None:
        return f"No puzzle named '{args.get('name')}'."
    return (f"{row['name']} is {'solved' if _get_field(row, 'solved') == 1 else 'unsolved'}."
            f" {_get_field(row, 'description', '')}")


def attempt_puzzle(db, **args):
    """Record a puzzle attempt. The judge's verdict (the DM route's Set 3)
    arrives with the call; the engine checks the puzzle exists and is unsolved,
    persists partial progress (the 'worked so far' list) across turns, and
    flips solved=1 on a passed verdict — the step built on the puzzle follows
    the mechanism, not the other way round."""
    name = str(args.get("name", "")).strip()
    row = _get_row_by_name(db, "puzzles", name)
    if row is None:
        return f"No puzzle named '{args.get('name')}'."
    if _get_field(row, "solved") == 1:
        return f"{name} is already solved — it stands as it is."
    verdict = str(args.get("verdict", "")).strip().lower()
    how = str(args.get("how", "")).strip()
    part = str(args.get("part", "")).strip()
    if verdict != "solved":
        if verdict == "partial" and part:
            try:
                worked = json.loads(_get_field(row, "progress") or "[]")
            except (TypeError, ValueError):
                worked = []
            if not isinstance(worked, list):
                worked = []
            if part not in worked:
                worked.append(part)
                db.execute("UPDATE puzzles SET progress=? WHERE name=?",
                           (json.dumps(worked), name))
            tail = f" {how}" if how else ""
            return (f"ATTEMPT — {name} gives this way: {part} answers. "
                    f"The rest of the mechanism holds."
                    f"{tail} Worked so far: {', '.join(worked)}.")
        tail = f" {how}" if how else ""
        return (f"ATTEMPT — the player works {name}, but the mechanism does not yield."
                f"{tail}")
    db.execute("UPDATE puzzles SET solved=1 WHERE name=?", (name,))
    tail = f" The player works it: {how}." if how else ""
    return (f"SOLVED — {name} yields to the player's solution.{tail} "
            f"The mechanism stands open.")


# --- quest step fact-checks ------------------------------------------------
# The DM judges prose; the engine checks facts. Each quest-step type has a
# deterministic check against the DB; a step whose facts do not hold is
# refused no matter what the DM claims. Detection is verb-family + DB-name
# matching, so content just needs clear verbs and exact entity names.

_KILL_VERBS = ("kill", "slay", "defeat", "destroy", "finish", "bring down",
               "put down", "take out", "clean out", "end ")
_CAPTURE_VERBS = ("capture", "catch", "seize", "arrest", "apprehend",
                  "take alive", "bring in alive", "alive",
                  "tame", "win its trust", "win the trust", "earn its trust",
                  "befriend")
_ESCORT_VERBS = ("escort", "guide", "accompany", "bring with", "keep company")
# a step description that asks for a conversation/report with someone
_REPORT_MARKERS = ("speak with", "talk to", "talk with", "report to",
                   "report back", "return to", "come back", "meet ")
_DELIVER_MARKERS = ("deliver", "hand over", "hand to", "give to", "return to",
                    "present to", "bring to", "carry to")
_RETRIEVE_MARKERS = ("bring back", "retrieve", "fetch", "recover", "collect",
                     "gather", "take back", "get back", "return with",
                     "pick up", "bring along", "take the", "take him",
                     "take her", "take it", "take them", "bring the",
                     "bring him", "bring her", "bring it", "bring them",
                     "seize the", "grab the", "pocket the")
_HOLDABLE = ("items", "weapons", "armor", "crafting_materials")


def _names_in(db, table, text):
    """Names from `table` appearing in text (case-insensitive substring)."""
    out = []
    for (n,) in db.execute(f"SELECT name FROM {table}"):
        if str(n).lower() in text:
            out.append(n)
    return out


def _check_kill(db, text, pcell):
    alive = [r[0] for r in db.execute(
        "SELECT name FROM monsters WHERE cell=? AND current_hp > 0", (pcell,))]
    if not alive:
        return None  # nothing alive in the cell — the kill clause holds
    named = [t for t in alive if t.lower() in text]
    if named:
        return (f"Step refused — the engine will not mark this step done: "
                f"{named[0]} is still alive in this cell.")
    return (f"Step refused — the engine will not mark this step done: "
            f"{', '.join(alive)} still stands in this cell.")


def _check_capture(db, text, player):
    """Capture steps: verify what the DB can prove.

    A dead target can never be captured (hard fact). A tamed critter IS the
    capture (tamed=1 is the custody field critters have). An NPC has no
    custody field in this schema, so 'taken alive' stays DM-judged — the
    engine only refuses the one thing it can prove false: a dead target."""
    for n in _names_in(db, "monsters", text) + _names_in(db, "npcs", text):
        row = _get_row_by_name(db, "monsters", n) or _get_row_by_name(db, "npcs", n)
        if row is not None and (_get_field(row, "current_hp") or 0) <= 0:
            return (f"Step refused — the engine will not mark this step done: "
                    f"{n} is dead; a dead target cannot be captured.")
    for n in _names_in(db, "critters", text):
        row = _get_row_by_name(db, "critters", n)
        if row is not None and _get_field(row, "tamed") != 1:
            return (f"Step refused — the engine will not mark this step done: "
                    f"{n} is not captured (still wild).")
    return None


def _check_escort(db, text, player):
    px, py = _get_field(player, "x"), _get_field(player, "y")
    for n in _names_in(db, "npcs", text):
        row = _get_row_by_name(db, "npcs", n)
        if row is None or _get_field(row, "is_player") == 1:
            continue
        if (_get_field(row, "current_hp") or 0) <= 0:
            return (f"Step refused — the engine will not mark this step done: "
                    f"{n} is dead; an escort must arrive alive.")
        if (_get_field(row, "x"), _get_field(row, "y")) != (px, py):
            return (f"Step refused — the engine will not mark this step done: "
                    f"{n} is not with the player ({_get_field(row, 'x')},"
                    f"{_get_field(row, 'y')} vs {px},{py}).")
    return None


def _check_item_step(db, text, player):
    """Retrieve: the named item must be in the player's keeping.
    Deliver: the named item must have changed hands (held by an NPC)."""
    deliver = any(m in text for m in _DELIVER_MARKERS)
    retrieve = any(m in text for m in _RETRIEVE_MARKERS)
    if not (deliver or retrieve):
        return None  # item named but no retrieval/delivery intent — DM judges
    pname = _get_field(player, "name")
    for t in _HOLDABLE:
        for n in _names_in(db, t, text):
            row = _get_row_by_name(db, t, n)
            if row is None:
                continue
            holder = _get_field(row, "holder")
            if deliver:
                if holder == pname:
                    return (f"Step refused — the engine will not mark this step "
                            f"done: {n} is still with the player, not delivered.")
                if _get_row_by_name(db, "npcs", str(holder)) is None:
                    return (f"Step refused — the engine will not mark this step "
                            f"done: {n} has not been handed over "
                            f"(held by '{holder}').")
            else:
                if holder != pname:
                    return (f"Step refused — the engine will not mark this step "
                            f"done: {n} is not in the player's keeping "
                            f"(held by '{holder}').")
    return None


def _check_report(db, text, giver):
    """Talk/report steps aimed at the quest's giver: the conversation must
    have actually taken place with that NPC this turn. The engine sees the
    player's own words, so a claim without the giver in them is not a talk —
    this is what stops a step being marked done from across the map (or
    mid-sentence elsewhere in the cell)."""
    giver = str(giver or "").strip()
    if not giver or giver.lower() not in str(text or "").lower():
        return (f"Step refused — the engine will not mark this step done: "
                f"this step is a talk with {giver}, and the player's turn does "
                f"not address {giver}.")
    return None


def _step_fact_check(db, description, pcell, player):
    """Deterministic verification of a step description against the DB.

    Returns a one-line refusal when the step's stated task does not hold in
    the facts (target alive when it must be dead/gone/captured, item not in
    the right hands, escort not present), or None when it checks out. Talk/
    report/explore steps have no DB-checkable fact and stay DM-judged."""
    text = str(description or "").lower()
    if "puzzle" in text:
        # a puzzle step's pass condition is the puzzle's solved flag — the
        # puzzle gate judges the attempt; the generic verb checks stay out
        return None
    for check in (
        lambda: (_check_kill(db, text, pcell)
                 if any(v in text for v in _KILL_VERBS)
                 and not any(v in text for v in _CAPTURE_VERBS + _RETRIEVE_MARKERS
                             + _DELIVER_MARKERS + _ESCORT_VERBS)
                 else None),
        lambda: _check_capture(db, text, player) if any(v in text for v in _CAPTURE_VERBS) else None,
        lambda: _check_escort(db, text, player) if any(v in text for v in _ESCORT_VERBS) else None,
        lambda: _check_item_step(db, text, player),
    ):
        why = check()
        if why:
            return why
    return None


def complete_quest_step(db, **args):
    quest_n = str(args.get("quest", "")).strip()
    try:
        step_n = int(args.get("step", 0))
    except (TypeError, ValueError):
        return "step must be a number."
    player = _get_row_by_name(db, "npcs", str(args.get("player", "")).strip())
    if player is None:
        return f"No player named '{args.get('player')}'."
    quest = _get_row_by_name(db, "quests", quest_n)
    if quest is None:
        return f"No quest named '{quest_n}'."
    qid = quest["id"]
    step_row = db.execute("SELECT * FROM quest_steps WHERE quest_id=? AND step=?",
                          (qid, step_n)).fetchone()
    if step_row is None:
        return f"Quest '{quest_n}' has no step {step_n}."
    scols = [d[0] for d in db.execute("SELECT * FROM quest_steps LIMIT 1").description]
    step_row = dict(zip(scols, step_row))
    # Check player is in the right cell. A puzzle step is special: it is only
    # completable when the player stands at the puzzle's own cell and the
    # puzzle is solved — so the puzzle is located first, in the player's cell.
    pcell = f"{player['x']},{player['y']}"
    puzzle = puzzle_row(db, step_row["description"], pcell)
    if puzzle is None:
        if "puzzle" in str(step_row["description"] or "").lower():
            return (f"Step refused — the engine will not mark this step done: "
                    f"this step is a puzzle step, but no puzzle it names is here "
                    f"({pcell}).")
        if _get_field(step_row, "cell") and _get_field(step_row, "cell") != pcell:
            return f"Step {step_n} of '{quest_n}' takes place at {_get_field(step_row, 'cell')}, not {pcell}."
    # Fact-check: if the step's description names a kill/defeat, the engine
    # verifies it against the DB — the DM judges prose, the engine checks facts.
    # (Deterministic guard against marking a step done while the target lives.)
    if puzzle is None:
        why = _step_fact_check(db, _get_field(step_row, "description") or "",
                               pcell, player)
        if why:
            return why
    # a puzzle step's pass condition is the puzzle's solved flag — the judge
    # ruled on the attempt upstream; the engine refuses the step while the
    # mechanism is unsolved (no done-early, same discipline as the kill check)
    if puzzle is not None and _get_field(puzzle, "solved") != 1:
        return (f"Step refused — the engine will not mark this step done: "
                f"{puzzle['name']} is not solved yet.")
    # talk/report steps: the giver must be present and actually addressed
    text = str(_get_field(step_row, "description") or "").lower()
    giver = quest["source"]
    if any(v in text for v in _REPORT_MARKERS):
        grow = _get_row_by_name(db, "npcs", giver)
        if grow is not None and (grow["x"], grow["y"]) != (player["x"], player["y"]):
            return (f"Step refused — the engine will not mark this step done: "
                    f"{giver} is not here ({grow['x']},{grow['y']} vs "
                    f"{player['x']},{player['y']}).")
        why = _check_report(db, str(args.get("player_words") or ""), giver)
        if why:
            return why
    # the giver learns the player is their person once the quest starts
    grow = _get_row_by_name(db, "npcs", giver)
    if grow is not None and grow.get("known") != 1:
        mark_npc_known(db, name=giver)
    # NPCs the step itself names (an escort target, a contact to find) are
    # worked with, not strangers — they become known too, so later turns can
    # route to them by name
    for n in _names_in(db, "npcs", str(_get_field(step_row, "description") or "").lower()):
        nrow = _get_row_by_name(db, "npcs", n)
        if nrow is not None and nrow.get("is_player") != 1 and nrow.get("known") != 1:
            mark_npc_known(db, name=n)
    # Check it's the next incomplete step (in order)
    if _get_field(step_row, "completed") == 1:
        return f"Step {step_n} of '{quest_n}' is already complete."
    prev = db.execute("SELECT completed FROM quest_steps WHERE quest_id=? AND step=?",
                      (qid, step_n - 1)).fetchone()
    if prev is not None and prev[0] != 1:
        return f"Step {step_n} is locked — complete step {step_n - 1} first."
    # Mark complete
    db.execute("UPDATE quest_steps SET completed=1 WHERE id=?", (step_row["id"],))
    # First progress on a not-yet-taken quest -> the quest becomes active
    if quest["status"] == "available":
        db.execute("UPDATE quests SET status='active' WHERE id=?", (qid,))
    lines = _pay_entries(db, _get_json_list(step_row, "reward"), player)
    payout = f" Reward: {', '.join(lines)}." if lines else ""
    # All steps complete (including the final one)? -> main reward, quest completed
    unfinished = db.execute("SELECT COUNT(*) FROM quest_steps WHERE quest_id=? AND completed=0",
                            (qid,)).fetchone()[0]
    if unfinished == 0:
        db.execute("UPDATE quests SET status='completed' WHERE id=?", (qid,))
        player = _get_row_by_name(db, "npcs", player["name"])  # fresh gold/spells
        main = _pay_entries(db, _get_json_list(quest, "reward"), player)
        extra = f" The village gives: {', '.join(main)}." if main else ""
        return (f"QUEST COMPLETE — '{quest_n}' is finished.{payout}"
                f"{extra} Status: completed.")
    nxt = db.execute("SELECT step, cell FROM quest_steps WHERE quest_id=? AND step=? AND completed=0 "
                     "ORDER BY step LIMIT 1", (qid, step_n + 1)).fetchone()
    next_bit = f" Next: step {nxt[0]} at {nxt[1]}." if nxt else ""
    return f"STEP DONE — Step {step_n} of '{quest_n}' complete.{payout}{next_bit}"


def fail_quest(db, **args):
    """DM/engine-set quest failure: status -> 'failed', main punishment applies."""
    quest_n = str(args.get("quest", "")).strip()
    player = _get_row_by_name(db, "npcs", str(args.get("player", "")).strip())
    if player is None:
        return f"No player named '{args.get('player')}'."
    quest = _get_row_by_name(db, "quests", quest_n)
    if quest is None:
        return f"No quest named '{quest_n}'."
    if quest["status"] in ("completed", "failed"):
        return f"'{quest_n}' is already {quest['status']}."
    db.execute("UPDATE quests SET status='failed' WHERE id=?", (quest["id"],))
    lines = _pay_entries(db, _get_json_list(quest, "punishment"), player)
    extra = f" Consequence: {', '.join(lines)}." if lines else ""
    return f"QUEST FAILED — '{quest_n}' has failed.{extra}"


# --- debug CLI -------------------------------------------------------------------

FUNCTIONS = {
    "search_db": search_db,
    "get_entry_info": get_entry_info,
    "inspect_entity": inspect_entity,
    "move_player": move_player,
    "speak_as_npc": speak_as_npc,
    "npc_action": npc_action,
    "set_hostility": set_hostility,
    "relocate_npc": relocate_npc,
    "mark_npc_known": mark_npc_known,
    "attack": attack,
    "enchant_item": enchant_item,
    "cast_spell": cast_spell,
    "tame_critter": tame_critter,
    "list_companions": list_companions,
    "set_active_pet": set_active_pet,
    "set_active_companion": set_active_companion,
    "companion_stay": companion_stay,
    "companion_follow": companion_follow,
    "resolve_chase": resolve_chase,
    "move_item": move_item,
    "trade": trade,
    "equip_to": equip_to,
    "unequip_from": unequip_from,
    "consume_item": consume_item,
    "harvest": harvest,
    "advance_time": advance_time,
    "building_entry": building_entry,
    "complete_quest_step": complete_quest_step,
    "fail_quest": fail_quest,
}


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        sys.exit(2)
    name, args_json = sys.argv[1], sys.argv[2]
    if name not in FUNCTIONS:
        print(f"Unknown function '{name}'. Available: {', '.join(FUNCTIONS)}")
        sys.exit(1)
    db = sqlite3.connect(sys.argv[3] if len(sys.argv) == 4 else DB_PATH)
    print(FUNCTIONS[name](db, **json.loads(args_json)))
    db.commit()
