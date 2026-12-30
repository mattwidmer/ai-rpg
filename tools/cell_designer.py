#!/usr/bin/env python3
"""Cell designer — design a map cell's frame from choices or free text.

Run it, answer the prompts (type a number, or 'w' to write your own), and
finish with a spec JSON you can hand to an implementer. Output goes to
database/cells_design/<name>.json.

Field rules this tool encodes live in database/generation/cells.md and
cell_generation_overview.md.
"""

import json
import os
import re
import sqlite3
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # project root (tools/ is one level down)
DB_PATH = os.path.join(ROOT, "database", "world.db")
DESIGN_DIR = os.path.join(ROOT, "database", "cells_design")

# ---------------------------------------------------------------- lists ---

CELL_TYPES = [
    ("Village", "small farming community: homes, fields, pens; side quests, stray pets"),
    ("City", "region's largest settlement: walls, districts, markets, wealth and poverty"),
    ("Trading Post", "routes meet: stalls, storehouses, an inn; news travels with wagons"),
    ("Bandit Camp", "hidden fortified camp of outlaws: palisade, tents, hoarded goods"),
    ("Wilderness", "untamed frontier: rough, dangerous; monsters may appear"),
    ("Dungeon", "underground halls: traps, guardians, a boss, enchanted loot stash"),
    ("Landmark", "one prominent feature visible from afar; hidden loot or quest tied to it"),
    ("Monster Den", "creature's territory: den, lair, burrow; the beast defends it"),
    ("Shrine", "small sacred site: altars, offerings, a quiet weight in the air"),
    ("Wizard's Tower", "mage's home and workshop: tomes, reagents; spells or tomes to learn"),
    ("Portal", "a magical gateway: arch, veil, or rune-stone onto somewhere else"),
    ("Rich Harvest", "unusual bounty: lush growth, plentiful game, harvestable everywhere"),
    ("Mine", "earth opened up: shafts and tunnels for ore or worse; something wakes"),
    ("Bridge", "spanning an obstacle: crossing, chokepoint, often a toll"),
    ("Guard Post", "military presence: soldiers, a gate, a watchtower; outsiders watched"),
    ("Witch Hut", "weathered hut and grounds: strange garden, potions, quests"),
    ("Bug Nest", "giant insect colony: hive, swarm, or burrow network; the sting"),
    ("Old Battlefield", "broken weapons, rusted armor, bones; old weapons may be hidden"),
    ("Fortress", "major stronghold: siege-built walls, garrison, a lootable vault"),
    ("Island", "land ringed by water: own ecology, own people, own secrets"),
    ("Caravan", "a caravan set down: exotic goods, magical animals; trade and talk"),
]

TERRAIN_PRESETS = {
    "Plains / grassland": [
        "rolling grass fields, worn cart tracks",
        "tall prairie grass to the shoulder, low hills",
        "open meadow, wildflowers, weathered fence rails",
        "grassy hillside, scattered boulders",
    ],
    "Forest": [
        "dense oak woodland, leaf mold underfoot",
        "pine forest, resin and needle duff",
        "mixed woods with a clear creek run",
        "copse of young trees, ferns at the edges",
    ],
    "Wetland": [
        "reed-choked marsh edges, peat and standing water",
        "slow oxbow of the creek, mudbanks",
        "spongy ground, alder and willow",
        "tidal mudflat, brackish pools",
    ],
    "Hills": [
        "rocky ridge, wind-scoured stone",
        "grassy knolls, dry-stone walls",
        "quarry scars and scree slopes",
        "plateau edge, sheer drop to the valley",
    ],
    "Mountains": [
        "stone scree below a cliff face",
        "snow-dusted pass between crags",
        "glacial moraine, tarn water",
        "sheer basalt walls, goat paths",
    ],
    "Desert": [
        "red sand, wind-rippled",
        "dry wash between stone mesas",
        "salt flat crust, bleached bones",
        "scattered dunes over hardpan",
    ],
    "Water": [
        "riverbank, grassy shore",
        "wide shallow reach, ford stones",
        "lake shore, sandy bottom",
        "old causeway across the water",
    ],
    "Settlement ground": [
        "cobbles and low stone houses",
        "packed-dirt streets, market stalls",
        "farmsteads around a well-green",
        "mill town by the creek, cart stop",
    ],
    "Underground": [
        "tunnel mouth in a rocky face",
        "collapsed mine gallery, timber props",
        "damp caves, dripstone",
        "cut stone passages, old mortar",
    ],
    "Ruined ground": [
        "weathered cellar stones in a meadow",
        "ruined watchtower on a low rise",
        "toppled columns, foundation stones",
        "burnt timbers and roofless walls",
    ],
}

ZONE_IDEAS = [
    "Market Square", "Town Green", "Main Street", "Inn Yard", "Tavern",
    "Smithy", "Storehouse", "Docks", "Ferry Steps", "Harbor Lane",
    "Farm Fields", "Animal Pens", "Windmill", "Well Green", "Mill House",
    "Town Wall Gate", "Barracks", "Watchtower", "Shrine Nook", "Graveyard",
    "Tavern Cellar", "Back Alleys", "Tannery Row", "Cider Press Yard",
    "Main Hall", "Guardroom", "Vault Stair", "Prison Cells", "Armory",
    "Great Tree", "Broken Spire", "Rune Stone", "Standing Arch",
    "Hut Porch", "Herb Garden", "Drying Yard", "Cauldron Patch",
    "Nest Entrance", "Hive Throat", "Burrow Warren",
    "Old Entrenchment", "Shattered Standard", "Battlefield Deadfall",
    "Toll House", "Checkpoint", "Palisade Gate", "Campfire Circle",
    "Lair Mouth", "Bone Pit", "Hoard Shelf", "Treasure Vault",
    "Entry Gallery", "Miners' Walk", "Ore Lift", "Flooded Shaft",
    "River Crossing", "Rope Bridge", "Stone Span", "Far Bank",
    "Boiling Springs", "Sulphur Pools",
    "Stream Crossing", "Boulder Edge", "Sapling Hollow", "Old Oak Glade",
    "Waystone Circle", "Offering Alcove", "Pilgrim's Rest",
]

EVENTS = [
    "quest-giver (someone here offers a quest)",
    "boss encounter (a powerful enemy; rare loot on defeat)",
    "hidden loot or secret tied to the cell",
    "rare item find (weapons or gear here)",
    "shoptalk: a merchant or caravan with stock",
    "traveler rumor (news that points elsewhere)",
    "hazard (trap, quicksand, cold, predators)",
    "tameable critter (pet or mount here)",
    "harvest site (notable plants or materials)",
]

# ------------------------------------------------------------ helpers ---


def ask(prompt, default=None, validator=None, err="Not valid. Try again."):
    """Prompt until the answer is usable. Returns the validated value."""
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = input(f"{prompt}{suffix}: ").strip()
        if not raw and default is not None:
            raw = str(default)
        if validator:
            ok, val = validator(raw)
            if ok:
                return val
            print(f"  {err}")
        else:
            return raw


def yes_no(prompt, default="no"):
    def v(s):
        s = s.lower()
        if s in ("yes", "no", "y", "n"):
            return True, s in ("yes", "y")
        return False, None
    return ask(prompt, default, v, "type yes or no.")


def choose_list(title, options):
    """Show options; return the chosen option object, or free text on 'w'."""
    print(f"\n=== {title} ===")
    for i, opt in enumerate(options, 1):
        if isinstance(opt, tuple):
            print(f"  {i}. {opt[0]} — {opt[1]}")
        else:
            print(f"  {i}. {opt}")
    print("  w. write your own")
    while True:
        raw = input("choice (number, or w): ").strip()
        if raw.lower() == "w":
            return input("  your text: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print("  pick a number from the list, or w.")


def int_in(lo, hi):
    """Validator: answer must be an integer in [lo, hi]; returns the int."""
    def v(s):
        if s.lstrip("-").isdigit() and lo <= int(s) <= hi:
            return True, int(s)
        return False, None
    return v


def parse_coords(raw):
    m = re.search(r"(-?\d+)\s*,\s*(-?\d+)", raw)
    if not m:
        return False, None
    x, y = int(m.group(1)), int(m.group(2))
    if not (-22 <= x <= 22 and -22 <= y <= 22):
        return False, None
    return (x, y), None


def pick_zone_names(n):
    """Suggest n zone names, avoiding names already used in the world's cells."""
    existing = set()
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            for (ld,) in conn.execute("SELECT layout FROM cells WHERE layout IS NOT NULL"):
                existing.update(re.findall(r"\[([^\]]+)\]", ld))
            conn.close()
        except sqlite3.Error:
            pass
    pool = [z for z in ZONE_IDEAS if z not in existing]
    picks, seen = [], set()
    for z in pool:
        if len(picks) >= n:
            break
        if z.lower() not in seen:
            picks.append(z)
            seen.add(z.lower())
    while len(picks) < n:  # pool exhausted — fall back to the full list
        z = ZONE_IDEAS[len(picks) % len(ZONE_IDEAS)]
        if z.lower() not in seen:
            picks.append(z)
            seen.add(z.lower())
        else:
            picks.append(f"{z} {len(picks)}")
    return picks


def build_layout(zone_names, entry_idx, blocked=False):
    """Mermaid layout: entry zone connects to every other zone; optionally
    one edge between the two non-entry zones is marked blocked."""
    def L(i):
        return chr(65 + i)
    lines = ["graph LR", f"  player enters --> {L(entry_idx)}[{zone_names[entry_idx]}]"]
    others = [i for i in range(len(zone_names)) if i != entry_idx]
    for i in others:
        lines.append(f"  {L(entry_idx)} --> {L(i)}[{zone_names[i]}]")
    if blocked and len(others) == 2:
        a, b = sorted(others)
        lines.append(f"  {L(a)} -X-> {L(b)}")
    return "\n".join(lines)


# --------------------------------------------------------------- main ---


def main():
    print("Cell Designer — frame a map cell, then hand the spec to the implementer.")
    print("Pick from the lists, or type 'w' at any choice to write your own.")

    # 1. coordinates
    print("\n=== Location ===")
    coords = None
    while coords is None:
        raw = input("coordinates x,y  (-22..22, e.g. 3,-7): ").strip()
        ok, pair = parse_coords(raw)
        if ok:
            coords = ok
        else:
            print("  use x,y numbers in -22..22 (e.g. 3,-7)")
    x, y = coords
    print(f"  cell ({x},{y})")

    # 2. region
    regions = []
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            regions = [r for (r,) in conn.execute("SELECT name FROM regions ORDER BY name")]
            conn.close()
        except sqlite3.Error:
            pass
    print("\n=== Region ===")
    if regions:
        region = choose_list("region (from the world DB)", regions)
    else:
        region = input("region name (world.db not found — type one): ").strip()

    # 3. cell type
    cell_type = choose_list("cell type", CELL_TYPES)
    if isinstance(cell_type, tuple):
        cell_type = cell_type[0]

    # 4. terrain
    print("\n=== Terrain (the ground itself — no mood, no weather) ===")
    terrain_cat = choose_list("terrain presets by ground type", list(TERRAIN_PRESETS))
    if isinstance(terrain_cat, str) and terrain_cat in TERRAIN_PRESETS:
        terrain = choose_list("preset terrain lines", TERRAIN_PRESETS[terrain_cat])
    else:
        terrain = terrain_cat

    # 5. zones
    print("\n=== Zones ===")
    print("Flat cells are valid — most cells have no zones at all.")
    want_zones = yes_no("add zones? (yes/no)")
    layout, zone_descriptions = None, None
    if want_zones:
        n = int(ask("how many zones? (2-3)", "3", int_in(2, 3), "type 2 or 3."))
        zone_names = pick_zone_names(n)
        print("suggested zone names:")
        for i, z in enumerate(zone_names, 1):
            print(f"  {i}. {z}")
        custom = input("keep these? (enter to keep, w to rewrite, or comma-separated list): ").strip()
        if custom.lower() == "w":
            zone_names = [s.strip() for s in input("  zone names, comma-separated: ").split(",") if s.strip()]
            n = len(zone_names)
        elif custom:
            zone_names = [s.strip() for s in custom.split(",") if s.strip()]
            n = len(zone_names)

        entry_idx = int(ask("which zone does the player enter? (number)", "1",
                            int_in(1, n), f"type a number 1-{n}.")) - 1

        blocked = False
        if n >= 3:
            others = [z for i, z in enumerate(zone_names) if i != entry_idx]
            blocked = yes_no(f"mark '{others[0]}' <-> '{others[1]}' as blocked (wall/drop/lock)? (yes/no)")

        layout = build_layout(zone_names, entry_idx, blocked)
        print("\nlayout:")
        print(layout)
        zone_descriptions = {}
        for z in zone_names:
            zone_descriptions[z] = ask(f"one-sentence environment for '{z}'", "")

    # 6. events / hooks
    print("\n=== Events & hooks (what the cell promises) ===")
    chosen = []
    print("pick any that apply:")
    for i, ev in enumerate(EVENTS, 1):
        print(f"  {i}. {ev}")
    print("  (enter with no numbers for none)")
    raw = input("numbers, comma-separated: ").strip()
    if raw:
        for part in raw.split(","):
            part = part.strip()
            if part.isdigit() and 1 <= int(part) <= len(EVENTS):
                ev = EVENTS[int(part) - 1]
                if ev not in chosen:
                    chosen.append(ev)

    # 7. notes
    print("\n=== Notes (optional) ===")
    neighbors = ask("nearby cells this must connect to or echo (terrain, road, river)?", "")
    notes = ask("anything else for the implementer?", "")

    # 8. file name
    name = ask("\nname for this design (file name)", f"cell_{x}_{y}",
               lambda s: (bool(re.sub(r"[^a-zA-Z0-9_\-]", "", s.strip())),
                          re.sub(r"[^a-zA-Z0-9_\-]", "_", s.strip())))

    # ---------------------------------------------------------- output ---
    spec = {
        "cell": {"x": x, "y": y, "region": region, "terrain": terrain, "cell_type": cell_type},
        "layout": layout,
        "zone_descriptions": zone_descriptions,
        "events": chosen,
        "notes": {"neighbors": neighbors or None, "notes": notes or None},
        "designed_on": str(date.today()),
    }

    os.makedirs(DESIGN_DIR, exist_ok=True)
    path = os.path.join(DESIGN_DIR, f"{name}.json")
    with open(path, "w") as f:
        json.dump(spec, f, indent=2)

    print(f"\nSaved: {path}")
    print("\n--- spec preview ---")
    print(json.dumps(spec, indent=2))
    print("\nHand this file to the implementer; they'll turn it into cells (and")
    print("npcs/monsters/items) rows per database/generation/cells.md.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\ncancelled.")
        sys.exit(130)
