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

def _row(db, table, name):
    cur = db.execute(f"SELECT * FROM {table} WHERE name=?", (name,))
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


def _all_tables(db):
    cur = db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = []
    for (t,) in cur.fetchall():
        cols = [c[1] for c in db.execute(f"PRAGMA table_info({t})")]
        if "name" in cols:      # cells and turn_history have no name column
            tables.append(t)
    return tables


def _json_field(row, field):
    v = row.get(field)
    if v is None:
        return []
    try:
        out = json.loads(v)
        return out if isinstance(out, list) else []
    except (ValueError, TypeError):
        return []


def _set_holder(db, item_table, name, holder):
    db.execute(f"UPDATE {item_table} SET holder=? WHERE name=?", (holder, name))


def _find_item(db, name):
    """Return (table, row) for a holdable item in any table.

    Exact match first; a case-insensitive fallback catches the small model's
    habit of lowercasing scene names ("dented steel breastplate")."""
    for t in HOLDABLE_TABLES:
        r = _row(db, t, name)
        if r is not None:
            return t, r
    for t in HOLDABLE_TABLES:
        cur = db.execute(f"SELECT * FROM {t} WHERE lower(name)=lower(?)", (name,))
        cols = [d[0] for d in cur.description]
        r = cur.fetchone()
        if r is not None:
            return t, dict(zip(cols, r))
    return None, None


def _max_hp(row):
    if "max_hp" in row and row["max_hp"] is not None:
        return row["max_hp"]
    vit = row.get("vitality") or 0
    return 100 + 10 * vit


def _dodge_pct(row, table):
    """Monsters have no stats — basal dodge only."""
    if table != "npcs":
        return 10
    agi = row.get("agility") or 0
    return min(10 + 5 * agi, 95)


def _find_combatant(db, name):
    """Return (table, row) for an npc or monster."""
    for t in ("npcs", "monsters"):
        r = _row(db, t, name)
        if r is not None:
            return t, r
    return None, None


def _handle_death(db, atable, arow, ttable, trow):
    """Move the victim's drops/loot to the attacker. Returns loot names."""
    loot = []
    victim_name = trow["name"]
    if ttable == "monsters":
        for d in _json_field(trow, "drops"):
            r = _row(db, "crafting_materials", d)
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
    return loot


def _cell_summary(db, x, y):
    """One compact line per kind of content in a cell: the cell row, npcs
    (x,y), block tables (cell = "x,y"), and floor holdables (holder = "x,y")."""
    r = _row_by_coords(db, x, y)
    if r is None:
        return f"No cell at ({x},{y})."
    key = f"{x},{y}"
    lines = [f"Cell ({key}) — {r.get('region', '?')}, {r.get('terrain', '?')}"]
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
    cur = db.execute("SELECT name FROM ground_clutter WHERE cell=?", (key,))
    lines.append(f"Clutter: {', '.join(n for (n,) in cur.fetchall()) or 'none'}")
    floor = []
    for t in HOLDABLE_TABLES:
        cur = db.execute(f"SELECT name FROM {t} WHERE holder=?", (key,))
        floor.extend(n for (n,) in cur.fetchall())
    lines.append(f"Floor items: {', '.join(floor) or 'none'}")
    return "\n".join(lines)


def _row_by_coords(db, x, y):
    cur = db.execute("SELECT * FROM cells WHERE x=? AND y=?", (x, y))
    cols = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(cols, r)) if r else None


# --- the engine functions --------------------------------------------------------

# Each function takes the open DB connection first, then its arguments as
# kwargs. Returns a plain-text result; never raises.

# === search_db ================================================================

def search_db(db, **args):
    words = [w.lower() for w in re.split(r"\W+", str(args.get("terms", ""))) if w]
    if not words:
        return "No search terms given."
    scored = []
    for table in _all_tables(db):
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
        label = f"{row.get('x')},{row.get('y')}" if "name" not in row else row["name"]
        fields = ", ".join(sorted({c for cs in hits.values() for c in cs}))
        lines.append(f"{table}.{label}: matched {', '.join(hits)} in {fields}")
    return "\n".join(lines)


# === get_entry_info ===========================================================

def get_entry_info(db, **args):
    name = str(args.get("name", "")).strip()
    if not name:
        return "No name given."
    blocks = []
    for table in _all_tables(db):
        row = _row(db, table, name)
        if row is None:
            continue
        lines = [f"--- {table} ---"]
        for c, v in row.items():
            lines.append(f"{c}: {v}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) if blocks else f"No entry named '{name}' in any table."


# === move_player ==============================================================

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
    cell = _row_by_coords(db, nx, ny)
    if cell is None:
        return (f"WORLD EDGE — the mapped world ends to the {d} at ({nx},{ny}). "
                f"The player does not move.")
    db.execute("UPDATE npcs SET x=?, y=? WHERE name=?", (nx, ny, player["name"]))
    if cell["discovered"] != 1:
        db.execute("UPDATE cells SET discovered=1 WHERE x=? AND y=?", (nx, ny))
    return _cell_summary(db, nx, ny)


# === speak_as_npc ==============================================================

def speak_as_npc(db, **args):
    name = str(args.get("name", "")).strip()
    line = str(args.get("line", "")).strip()
    row = _row(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    if not line:
        return "No line given."
    return f"Staged — {name} spoke: {line}"


# === npc_action ================================================================

def npc_action(db, **args):
    name = str(args.get("name", "")).strip()
    action = str(args.get("action", "")).strip()
    row = _row(db, "npcs", name) or _row(db, "monsters", name) or _row(db, "critters", name)
    if row is None:
        return f"No entity named '{name}'."
    if not action:
        return "No action given."
    return f"Staged — {name}: {action}"


# === set_hostility ==============================================================

def set_hostility(db, **args):
    name = str(args.get("name", "")).strip()
    h = args.get("hostile")
    try:
        h = int(h)
    except (TypeError, ValueError):
        return "hostile must be 0 or 1."
    if h not in (0, 1):
        return "hostile must be 0 or 1."
    row = _row(db, "npcs", name)
    if row is None:
        return f"No npc named '{name}'."
    db.execute("UPDATE npcs SET is_hostile=? WHERE name=?", (h, name))
    state = "HOSTILE — they initiate combat against the player" if h else "friendly"
    return f"{name} is now {state}."


# === attack ====================================================================

def attack(db, **args):
    attacker, arow = _find_combatant(db, str(args.get("attacker", "")).strip())
    target, trow = _find_combatant(db, str(args.get("target", "")).strip())
    move_name = str(args.get("move_name", "")).strip()
    if attacker is None:
        return f"No combatant named '{args.get('attacker')}'."
    if target is None:
        return f"No combatant named '{args.get('target')}'."
    moves = [str(m) for m in _json_field(arow, "attack_moves")]
    move_row = _row(db, "attack_moves", move_name)
    if move_row is None or move_name not in moves:
        return f"'{move_name}' is not one of {arow['name']}'s attack_moves: {moves}."
    dodge = _dodge_pct(trow, target)
    if random.randint(1, 100) <= dodge:
        return f"DODGED — {trow['name']} avoids {move_name} ({dodge}% chance)."
    base = move_row["damage"] or 0
    mult = 1 + (arow.get("strength") or 0) / 10 if attacker == "npcs" else 1
    dmg = base * mult
    fort = trow.get("fortitude") or 0
    dmg *= 1 - (fort / 2) / 100
    dmg = max(1, int(dmg))
    hp = (trow.get("current_hp") or _max_hp(trow)) - dmg
    db.execute(f"UPDATE {target} SET current_hp=? WHERE name=?", (hp, trow["name"]))
    if hp <= 0:
        loot = _handle_death(db, attacker, arow, target, trow)
        extra = f" Loot to {arow['name']}: {', '.join(loot)}." if loot else ""
        return f"KILL — {trow['name']} dies from {move_name} ({dmg} damage).{extra}"
    mx = _max_hp(trow)
    return (f"HIT — {arow['name']}'s {move_name} hits {trow['name']} for {dmg}. "
            f"{trow['name']} is at {hp}/{mx}.")


# === cast_spell ================================================================

def cast_spell(db, **args):
    caster = _row(db, "npcs", str(args.get("caster", "")).strip())
    spell_name = str(args.get("spell_name", "")).strip()
    target_name = str(args.get("target", "")).strip()
    if caster is None:
        return f"No npc named '{args.get('caster')}'."
    known = _json_field(caster, "spells_known")
    spell = _row(db, "spells", spell_name)
    if spell is None or (known and spell_name not in [str(k) for k in known]):
        return f"'{spell_name}' is not in {caster['name']}'s spells_known: {known}."
    cost = spell.get("mp_cost") or 0
    mp = caster.get("current_mp") or 0
    if mp < cost:
        return f"Not enough MP — {caster['name']} has {mp}, the spell costs {cost}."
    db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp - cost, caster["name"]))
    if spell.get("damage") is None:
        return (f"CAST — {caster['name']} casts {spell_name} (MP now {mp - cost}). "
                f"{spell.get('description', '')}")
    target, trow = _find_combatant(db, target_name)
    if target is None:
        db.execute("UPDATE npcs SET current_mp=? WHERE name=?", (mp, caster["name"]))  # refund
        return f"No valid target named '{target_name}' — MP refunded."
    dodge = _dodge_pct(trow, target)
    if random.randint(1, 100) <= dodge:
        return f"DODGED — {trow['name']} avoids {spell_name} ({dodge}% chance)."
    dmg = (spell["damage"] or 0) * (1 + (caster.get("wisdom") or 0) / 10)
    fort = trow.get("fortitude") or 0
    dmg = max(1, int(dmg * (1 - (fort / 2) / 100)))
    hp = (trow.get("current_hp") or _max_hp(trow)) - dmg
    db.execute(f"UPDATE {target} SET current_hp=? WHERE name=?", (hp, trow["name"]))
    if hp <= 0:
        loot = _handle_death(db, "npcs", caster, target, trow)
        extra = f" Loot to {caster['name']}: {', '.join(loot)}." if loot else ""
        return f"KILL — {trow['name']} dies from {spell_name} ({dmg} damage).{extra}"
    mx = _max_hp(trow)
    return (f"HIT — {caster['name']}'s {spell_name} hits {trow['name']} for {dmg}. "
            f"{trow['name']} is at {hp}/{mx}.")


# === move_item =================================================================

def move_item(db, **args):
    name = str(args.get("item", "")).strip()
    src = str(args.get("from", "")).strip()
    dst = str(args.get("to", "")).strip()
    table, row = _find_item(db, name)
    if row is None:
        return f"No item named '{name}' in items, weapons, armor, or crafting_materials."
    holder = row.get("holder")
    if holder != src:
        return f"'{name}' is held by '{holder}', not '{src}'."
    _set_holder(db, table, name, dst)
    return f"Moved {name} from {src} to {dst}."


# === trade =====================================================================

def trade(db, **args):
    name = str(args.get("item", "")).strip()
    buyer_n = str(args.get("buyer", "")).strip()
    seller_n = str(args.get("seller", "")).strip()
    table, row = _find_item(db, name)
    if row is None:
        return f"No item named '{name}'."
    if row.get("holder") != seller_n:
        return f"'{name}' is not in {seller_n}'s keeping (held by '{row.get('holder')}')."
    buyer = _row(db, "npcs", buyer_n)
    seller = _row(db, "npcs", seller_n)
    if buyer is None or seller is None:
        return f"Buyer and seller must both be npcs."
    value = row.get("value") or 0
    price = max(0, round(value * (1 - (seller.get("charisma") or 0) / 20)))
    bgold = buyer.get("gold") or 0
    if bgold < price:
        return f"REFUSED — {buyer_n} has {bgold} gold; the price is {price}."
    db.execute("UPDATE npcs SET gold=? WHERE name=?", (bgold - price, buyer_n))
    sgold = seller.get("gold") or 0
    db.execute("UPDATE npcs SET gold=? WHERE name=?", (sgold + price, seller_n))
    _set_holder(db, table, name, buyer_n)
    return f"SOLD — {buyer_n} buys {name} from {seller_n} for {price} gold."


# === equip_to ==================================================================

def equip_to(db, **args):
    npc_n = str(args.get("npc", "")).strip()
    item_n = str(args.get("item", "")).strip()
    npc = _row(db, "npcs", npc_n)
    if npc is None:
        return f"No npc named '{npc_n}'."
    table, row = _find_item(db, item_n)
    if row is None or table == "crafting_materials":
        return f"'{item_n}' is not a weapon, armor piece, or jewelry item."
    if table == "weapons":
        slot_col = "equipped_weapon"
    else:
        slot = (row.get("slot") or "").strip()
        if table == "armor" and slot not in ARMOR_SLOTS:
            return f"'{item_n}' has no valid armor slot (got '{slot}')."
        if table == "items" and slot not in JEWELRY_SLOTS:
            return f"'{item_n}' has no jewelry slot field — it is not wearable."
        # armor rows carry the bare slot name ("chest") — the npc column
        # is prefixed ("armor_chest"); jewelry slots are already columns
        slot_col = f"armor_{slot}" if table == "armor" else slot
    floor = f"{npc.get('x')},{npc.get('y')}"
    if row.get("holder") not in (npc_n, floor):
        return f"'{item_n}' is not in {npc_n}'s inventory or on their cell floor (held by '{row.get('holder')}')."
    old = npc.get(slot_col)
    if old:
        old_table, _ = _find_item(db, old)
        if old_table:
            _set_holder(db, old_table, old, npc_n)  # back to inventory
    db.execute(f"UPDATE npcs SET {slot_col}=? WHERE name=?", (item_n, npc_n))
    _set_holder(db, table, item_n, npc_n)
    return f"EQUIPPED — {npc_n} wears {item_n} in {slot_col}" + (f"; {old} returned to inventory." if old else ".")


# === unequip_from ==============================================================

def unequip_from(db, **args):
    npc_n = str(args.get("npc", "")).strip()
    slot = str(args.get("slot", "")).strip()
    npc = _row(db, "npcs", npc_n)
    if npc is None:
        return f"No npc named '{npc_n}'."
    col = f"armor_{slot}" if slot in ARMOR_SLOTS else slot
    if col not in SLOT_COLUMNS:
        return f"'{slot}' is not a valid slot: {', '.join(SLOT_COLUMNS)}."
    item_n = npc.get(col)
    if not item_n:
        return f"{npc_n} has nothing equipped in {col}."
    table, _ = _find_item(db, item_n)
    floor = f"{npc.get('x')},{npc.get('y')}"
    db.execute(f"UPDATE npcs SET {col}=NULL WHERE name=?", (npc_n,))
    if table:
        _set_holder(db, table, item_n, floor)
    return f"DROPPED — {item_n} lies on the floor of ({floor})."


# === harvest ===================================================================

def harvest(db, **args):
    plant_n = str(args.get("plant_name", "")).strip()
    collector = str(args.get("collector", "")).strip()
    plant = _row(db, "plants", plant_n)
    if plant is None:
        return f"No plant named '{plant_n}'."
    if plant.get("harvest_ready") != 1:
        return (f"NOT READY — {plant_n} is on cooldown "
                f"({plant.get('current_cooldown')} turns remaining).")
    npc = _row(db, "npcs", collector)
    if npc is None:
        return f"No npc named '{collector}'."
    got = []
    for m in _json_field(plant, "harvest"):
        if _row(db, "crafting_materials", m) is not None:
            _set_holder(db, "crafting_materials", m, collector)
            got.append(m)
    db.execute("UPDATE plants SET current_cooldown=?, harvest_ready=0 WHERE name=?",
               (plant.get("cooldown") or 0, plant_n))
    return f"HARVESTED — {collector} gathers {', '.join(got) or 'nothing'}; {plant_n} regrows in {plant.get('cooldown')} turns."


# === catch_critter ==============================================================

def catch_critter(db, **args):
    crit_n = str(args.get("name", "")).strip()
    catcher = str(args.get("catcher", "")).strip()
    crit = _row(db, "critters", crit_n)
    if crit is None:
        return f"No critter named '{crit_n}'."
    if crit.get("catchable") != 1:
        return f"'{crit_n}' is not catchable."
    npc = _row(db, "npcs", catcher)
    if npc is None:
        return f"No npc named '{catcher}'."
    # Escape roll: 10% per point the critter's agility exceeds the catcher's,
    # capped at 50%. A fail leaves the critter in the cell — it got away.
    catch_agi = npc.get("agility") or 0
    crit_agi = crit.get("agility")
    if crit_agi is None:
        crit_agi = 2   # unlisted critters are at least a little quick
    escape_pct = min(max(0, crit_agi - catch_agi) * 10, 50)
    if escape_pct > 0 and random.randint(1, 100) <= escape_pct:
        return (f"ESCAPED — {crit_n} slips free of {catcher}'s grasp "
                f"({escape_pct}% escape chance). It is still in the cell.")
    got = []
    for d in _json_field(crit, "drops"):
        if _row(db, "crafting_materials", d) is not None:
            _set_holder(db, "crafting_materials", d, catcher)
            got.append(d)
    db.execute("DELETE FROM critters WHERE name=?", (crit_n,))
    return f"CAUGHT — {catcher} catches {crit_n}; it dies. Drops: {', '.join(got) or 'none'}."


# === tame_critter ================================================================

def tame_critter(db, **args):
    crit_n = str(args.get("name", "")).strip()
    tamer = str(args.get("tamer", "")).strip()
    crit = _row(db, "critters", crit_n)
    if crit is None:
        return f"No critter named '{crit_n}'."
    if crit.get("tameable") != 1:
        return f"'{crit_n}' cannot be tamed."
    npc = _row(db, "npcs", tamer)
    if npc is None:
        return f"No npc named '{tamer}'."
    db.execute("UPDATE critters SET tamed=1 WHERE name=?", (crit_n,))
    req = crit.get("tame_requirements")
    return f"TAMED — {crit_n} follows {tamer} now." + (f" (Requirements were: {req})" if req else "")


# === advance_time ================================================================

def advance_time(db, **args):
    try:
        turns = int(args.get("turns"))
    except (TypeError, ValueError):
        return "turns must be a number."
    if turns < 1:
        return "turns must be at least 1."
    ready_now = []
    cur = db.execute("SELECT name, current_cooldown FROM plants WHERE current_cooldown > 0")
    for name, cd in cur.fetchall():
        new_cd = max(0, cd - turns)
        db.execute("UPDATE plants SET current_cooldown=?, harvest_ready=? WHERE name=?",
                   (new_cd, 1 if new_cd == 0 else 0, name))
        if new_cd == 0:
            ready_now.append(name)
    return (f"TIME — {turns} turn(s) pass."
            + (f" Ready to harvest: {', '.join(ready_now)}." if ready_now else ""))


# --- debug CLI -------------------------------------------------------------------

FUNCTIONS = {
    "search_db": search_db,
    "get_entry_info": get_entry_info,
    "move_player": move_player,
    "speak_as_npc": speak_as_npc,
    "npc_action": npc_action,
    "set_hostility": set_hostility,
    "attack": attack,
    "cast_spell": cast_spell,
    "move_item": move_item,
    "trade": trade,
    "equip_to": equip_to,
    "unequip_from": unequip_from,
    "harvest": harvest,
    "catch_critter": catch_critter,
    "tame_critter": tame_critter,
    "advance_time": advance_time,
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
