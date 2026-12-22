#!/usr/bin/env python3
"""play.py — launch the V5 RPG game loop.

Usage:
    python3 play.py              # start or continue a session
    python3 play.py --new        # reset player to (0,0) fresh start
    python3 play.py --stats      # show player state and exit
    python3 play.py --cell X Y   # show cell contents and exit

The DB file (world.db) IS the save file. All state persists automatically:
position, HP/MP, gold, equipment, inventory, turn history, harvested plants,
tamed critters, everything. Close the terminal, come back, run again —
you continue where you left off.
"""

import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import engine
import context
import question_tree
from run_turn import run_turn

DB_PATH = HERE / "database" / "world.db"


def get_player(db):
    cur = db.execute("SELECT * FROM npcs WHERE is_player=1")
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    return dict(zip(cols, row)) if row else None


def show_startup(db):
    """Display the player's state when the game launches."""
    p = get_player(db)
    if p is None:
        print("No player found in the database.")
        return

    x, y = p["x"], p["y"]
    eff_hp = engine._get_effective_max_hp(db, p)
    eff_mp = engine._get_effective_max_mp(db, p)

    print()
    print("=" * 56)
    print("  WINDSWEPT PLAINS")
    print("=" * 56)
    print()
    print(f"  {p['name']} the Outsider")
    print(f"  Location: ({x},{y})")
    print(f"  HP: {p['current_hp']}/{eff_hp}   MP: {p['current_mp']}/{eff_mp}")
    print(f"  Gold: {p['gold']}")
    print(f"  Weapon: {p['equipped_weapon'] or 'none'}")
    chest = p.get('armor_chest')
    if chest:
        print(f"  Armor: {chest}")
    print()

    # Show what's around
    summary = context.get_compact_cell_summary(db, x, y)
    for line in summary.split("\n"):
        print(f"  {line}")
    print()

    # Show recent turns
    recent = db.execute(
        "SELECT ts, x, y, player_input, narration FROM turn_history ORDER BY id DESC LIMIT 5"
    ).fetchall()
    if recent:
        print("  RECENT TURNS:")
        for ts, rx, ry, pi, na in reversed(recent):
            print(f"  [{rx},{ry}] You: {pi}")
            # Truncate narration to 2 lines for brevity
            na_lines = (na or "").split("\n")
            if len(na_lines) > 3:
                na_show = "\n            ".join(na_lines[:3]) + "\n            ..."
            else:
                na_show = "\n            ".join(na_lines)
            print(f"        DM: {na_show}")
        print()

    print("  Type 'help' for commands. Type an action to begin.")
    print("=" * 56)
    print()


def show_stats(db):
    """Quick stats display."""
    p = get_player(db)
    if p is None:
        print("No player found.")
        return
    eff_hp = engine._get_effective_max_hp(db, p)
    eff_mp = engine._get_effective_max_mp(db, p)
    print()
    print(f"  {p['name']} @ ({p['x']},{p['y']})")
    print(f"  HP: {p['current_hp']}/{eff_hp}   MP: {p['current_mp']}/{eff_mp}")
    print(f"  Gold: {p['gold']}")
    print(f"  STR:{engine._get_effective_stat(db,p,'strength')} AGI:{engine._get_effective_stat(db,p,'agility')} "
          f"WIS:{engine._get_effective_stat(db,p,'wisdom')} ARC:{engine._get_effective_stat(db,p,'arcana')}")
    print(f"  FORT:{engine._get_effective_stat(db,p,'fortitude')} VIT:{engine._get_effective_stat(db,p,'vitality')} "
          f"CHA:{engine._get_effective_stat(db,p,'charisma')}")
    print(f"  Dodge: {engine._get_dodge_percent(db,p,'npcs')}%   WpnBonus: {engine._get_weapon_damage_bonus(db,p)}   "
          f"ArmorRed: {engine._get_armor_damage_reduction(db,p)}%")
    print(f"  Weapon: {p['equipped_weapon'] or 'none'}")
    slots = ['head','chest','shoulders','arms','hands','legs','feet']
    armor_worn = [p.get(f'armor_{s}') for s in slots if p.get(f'armor_{s}')]
    if armor_worn:
        print(f"  Armor: {', '.join(armor_worn)}")
    trinkets = [p.get(s) for s in ['necklace','ring','bracelet','face'] if p.get(s)]
    if trinkets:
        print(f"  Trinkets: {', '.join(trinkets)}")

    # Inventory (items held by player)
    inv = []
    for table in ["weapons", "armor", "items", "crafting_materials"]:
        rows = db.execute(f"SELECT name FROM {table} WHERE holder=?", (p['name'],)).fetchall()
        for r in rows:
            inv.append(r[0])
    if inv:
        print(f"  Carrying: {', '.join(inv)}")
    print()


def _player_name(db):
    p = get_player(db)
    return p["name"] if p else ""


def _narrate_swap(db, result, cmd_text):
    """One DM turn for a companion swap. The engine result (PET SET /
    COMPANION SET — ...) is the fact of the change, handed to the writer as
    this turn's event; it stages the swap — the outgoing one leaves, the
    incoming one arrives — and changes nothing itself. The input names no
    critter or npc: a named target would route the turn to TAME/TALK. The
    turn is still recorded as the command the player typed."""
    return run_turn("(Scene direction: narrate the companion change below.)",
                    db, extra_events=[result], log_input=cmd_text)


def handle_pet(db, cmd):
    """/pet — list unlocked pets; /pet <name> switches the traveling one.
    The DM narrates the swap as a DM turn (the old pet leaves, the new one
    arrives) so the change is part of the story, not a menu line."""
    arg = cmd[3:].strip() if cmd.startswith("pet ") else ""
    if not arg:
        print()
        print(engine.list_companions(db, player=_player_name(db)))
        print()
        return
    result = engine.set_active_pet(db, name=arg, player=_player_name(db))
    print()
    print(f"  {result}")
    print()
    # one DM turn so the swap is narrated: the outgoing pet leaves, the
    # incoming one shows up. The engine result is the fact of the swap —
    # the writer stages it, never decides it.
    try:
        narration, notices = _narrate_swap(db, result, cmd)
        print(narration)
        for n in notices:
            print(f"[{n}]")
    except Exception as e:
        print(f"  [the swap happened, but the DM could not narrate it: {e}]")
    print()


def handle_companion(db, cmd):
    """/companion — list companions; /companion <name> switches; /companion
    none stands the current one down. Narrated as a DM turn like /pet."""
    arg = cmd[len("companion"):].strip() if cmd.startswith("companion") else ""
    if not arg:
        print()
        print(engine.list_companions(db, player=_player_name(db)))
        print()
        return
    result = engine.set_active_companion(db, name=arg, player=_player_name(db))
    print()
    print(f"  {result}")
    print()
    if arg.lower() in ("none", "off"):
        return
    try:
        narration, notices = _narrate_swap(db, result, cmd)
        print(narration)
        for n in notices:
            print(f"[{n}]")
    except Exception as e:
        print(f"  [the swap happened, but the DM could not narrate it: {e}]")
    print()


def show_help():
    print()
    print("  COMMANDS:")
    print("  ┌─────────────────────────────────────────────────────┐")
    print("  │  (any text)     — give it to the DM as your action  │")
    print("  │  help           — show this help                    │")
    print("  │  stats          — show your character stats         │")
    print("  │  look           — describe the current cell         │")
    print("  │  inv            — show what you're carrying         │")
    print("  │  pet [name]     — list pets / switch active pet     │")
    print("  │  companion [name] — list / switch NPC companion     │")
    print("  │  quit           — save and exit                     │")
    print("  └─────────────────────────────────────────────────────┘")
    print()
    print("  ACTIONS (natural language):")
    print("  • \"Look around\" / \"Look at the [thing]\"")
    print("  • \"Talk to [name]\" / \"Ask [name] about [topic]\"")
    print("  • \"Walk north/south/east/west\"")
    print("  • \"Buy [item] from [shopkeeper]\"")
    print("  • \"Pick the [plant]\" / \"Harvest [plant]\"")
    print("  • \"Tame the [critter]\"")
    print("  • \"Attack [target] with [move]\" / \"Cast [spell] at [target]\"")
    print("  • \"Equip [item]\" / \"Unequip [slot]\"")
    print("  • \"Enter [building]\" / \"Leave\"")
    print()


def show_look(db):
    """Show the current cell in detail."""
    p = get_player(db)
    if p is None:
        print("No player found.")
        return
    x, y = p["x"], p["y"]
    print()
    print(context.get_compact_cell_summary(db, x, y))
    print()


def show_inventory(db):
    """Show what the player is carrying."""
    p = get_player(db)
    if p is None:
        print("No player found.")
        return
    print()
    print(f"  {p['name']} is carrying:")
    for table, label in [("weapons", "Weapons"), ("armor", "Armor"),
                         ("items", "Items"), ("crafting_materials", "Materials")]:
        rows = db.execute(f"SELECT name, value FROM {table} WHERE holder=? ORDER BY name",
                          (p['name'],)).fetchall()
        if rows:
            print(f"  {label}:")
            for name, value in rows:
                v = f" ({value}g)" if value else ""
                print(f"    • {name}{v}")
    # Equipped
    eq = []
    if p['equipped_weapon']:
        eq.append(p['equipped_weapon'])
    for slot in ['head','chest','shoulders','arms','hands','legs','feet']:
        if p.get(f'armor_{slot}'):
            eq.append(p[f'armor_{slot}'])
    for slot in ['necklace','ring','bracelet','face']:
        if p.get(slot):
            eq.append(p[slot])
    if eq:
        print(f"  Equipped: {', '.join(eq)}")
    print()


def reset_player(db):
    """Reset player to (0,0) with starting stats."""
    db.execute("""UPDATE npcs SET x=0, y=0, current_hp=150, current_mp=130, gold=5,
                  equipped_weapon='Worn Shortsword', armor_chest='Linen Tunic'
                  WHERE is_player=1""")
    db.execute("DELETE FROM turn_history")
    db.commit()
    print("  Player reset to (0,0). Fresh start.")


def main():
    # Parse args
    args = sys.argv[1:]
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row

    if "--stats" in args:
        show_stats(db)
        db.close()
        return

    if "--cell" in args:
        idx = args.index("--cell")
        try:
            cx, cy = int(args[idx+1]), int(args[idx+2])
            print(context.get_compact_cell_summary(db, cx, cy))
        except (IndexError, ValueError):
            print("Usage: play.py --cell X Y")
        db.close()
        return

    if "--new" in args:
        reset_player(db)

    # Startup
    show_startup(db)

    # Main loop
    turn_count = db.execute("SELECT COUNT(*) FROM turn_history").fetchone()[0]

    while True:
        try:
            inp = input(f"[{turn_count}] You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Session saved. Goodbye.")
            break

        if not inp:
            continue

        cmd = inp.lower().strip()
        if cmd.startswith("/"):
            cmd = cmd[1:].strip()   # "/pet Pebble" behaves like "pet Pebble"

        if cmd in ("quit", "exit", "q"):
            print("  Session saved. Goodbye.")
            break
        elif cmd == "help":
            show_help()
            continue
        elif cmd == "stats":
            show_stats(db)
            continue
        elif cmd == "look":
            show_look(db)
            continue
        elif cmd == "inv" or cmd == "inventory":
            show_inventory(db)
            continue
        elif cmd == "pet" or cmd.startswith("pet "):
            handle_pet(db, cmd)
            continue
        elif cmd == "companion" or cmd.startswith("companion "):
            handle_companion(db, cmd)
            continue

        # DM turn
        try:
            narration, notices = run_turn(inp, db)
            turn_count += 1
            print()
            print(narration)
            for n in notices:
                print(f"[{n}]")
            print()
        except question_tree.StageFailed as e:
            print(f"\n  [ERROR] {e}\n")
        except Exception as e:
            print(f"\n  [ERROR] {type(e).__name__}: {e}\n")

    db.close()


if __name__ == "__main__":
    main()
