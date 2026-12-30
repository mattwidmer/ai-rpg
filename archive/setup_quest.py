"""setup_quest.py — DEPRECATED, DO NOT RUN (2026-12-23).

This script targets the RETIRED quest schema: it writes `quests(reward_gold)`
and `quest_steps(quest, step, cell, prompt)` — the pre-2026-12-16 shape. The
live schema is integer-id keyed (quests.id / quest_steps.quest_id, see
docs/archive/QUEST_SYSTEM_HANDOFF.md); running this against world.db raises
OperationalError on the first quests INSERT (no column 'reward_gold').
Kept only as a historical example of quest seeding. For fresh quest content
use database/batches/*.json + tools/import_cell.py.
"""
import sqlite3, json
import sys

print("setup_quest.py is deprecated — it writes the retired quest schema "
      "and will fail against the live DB. See docs/archive/QUEST_SYSTEM_HANDOFF.md.",
      file=sys.stderr)
sys.exit(1)

db = sqlite3.connect('world.db')

# Create the skeleton monster in (0,1)
db.execute(
    "INSERT OR REPLACE INTO monsters (name, description, cell, location_in_cell, max_hp, current_hp, agility, attack_moves, drops) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
    ("Gravehand Skeleton",
     "A skeleton standing upright in the forest edge, ribcage exposed, holding a rusted sword arm. Its eye sockets glow faint blue. It does not move until you approach within three paces, then it lurches forward with a grinding swish.",
     "0,1",
     "in the forest edge, behind the Tangled Roots, facing the creek",
     60, 60, 4,
     json.dumps(["bone slash", "rusty stab"]),
     json.dumps(["Bone Shard", "Rusted Blade"])))
db.commit()
print("Created monster: Gravehand Skeleton at (0,1)")

# Create attack moves
db.execute("INSERT OR IGNORE INTO attack_moves (name, damage, description) VALUES ('bone slash', 8, 'A sweeping arc of the bone sword')")
db.execute("INSERT OR IGNORE INTO attack_moves (name, damage, description) VALUES ('rusty stab', 6, 'A thrust with the rusted blade')")
db.commit()
print("Created attack moves: bone slash, rusty stab")

# Create crafting materials for drops
db.execute("INSERT OR REPLACE INTO crafting_materials (name, description, value, effect, holder) VALUES ('Bone Shard', 'A fragment of skeleton bone, clean and white, heavy for its size.', 5, NULL, '0,1')")
db.execute("INSERT OR REPLACE INTO crafting_materials (name, description, value, effect, holder) VALUES ('Rusted Blade', 'A rusted short blade, still sharp along one edge. The grip is wrapped in rotting leather.', 8, NULL, '0,1')")
db.commit()
print("Created materials: Bone Shard, Rusted Blade")

# Create the quest
db.execute(
    "INSERT OR REPLACE INTO quests (name, description, reward, reward_gold) VALUES (?, ?, ?, ?)",
    ("The Gravehand",
     "A skeleton has been seen in the forest edge north of the square. Gennet wants it dealt with before it starts taking livestock.",
     "20 gold from the town guard fund.",
     20))

# Create quest steps
db.execute("DELETE FROM quest_steps WHERE quest='The Gravehand'")
db.execute("INSERT INTO quest_steps (quest, step, cell, prompt, completed) VALUES ('The Gravehand', 1, '0,0', 'Talk to Gennet about the skeleton in the north woods.', 0)")
db.execute("INSERT INTO quest_steps (quest, step, cell, prompt, completed) VALUES ('The Gravehand', 2, '0,1', 'Slay the Gravehand Skeleton in the forest edge.', 0)")
db.execute("INSERT INTO quest_steps (quest, step, cell, prompt, completed) VALUES ('The Gravehand', 3, '0,0', 'Report back to Gennet that the skeleton is dealt with.', 0)")
db.commit()
print("\nCreated quest: 'The Gravehand'")
print("  Step 1: (0,0) Talk to Gennet")
print("  Step 2: (0,1) Slay the skeleton")
print("  Step 3: (0,0) Report back to Gennet")
print("  Reward: 20 gold")

db.close()
