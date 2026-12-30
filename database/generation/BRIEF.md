# Generation Brief — read this instead of the full docs

For filling one cell shell, this brief replaces reading all 21 per-table
docs + `schema.sql` (~19k tokens). Read the full doc only for a feature
this brief does not cover (puzzles, spells, weather, random events,
dungeons with bosses). The shell (region / terrain / cell_type / zones)
already exists — do not rewrite it.

## Workflow (do not write SQL by hand)

1. Draw names **only** from the compendium (`database/generation/COMPENDIUM.md` /
   `compendium_bins.json`). Never invent or reuse names. Parents/shopkeepers count as NPCs.
2. Write **one JSON batch** (see `import_cell.py` docstring for shape).
3. `python3 tools/import_cell.py batch.json --dry-run` — fix every error it
   reports, then run without `--dry-run`. It validates zones, holders,
   races, harvests/drops, quest links, and duplicate names, and computes
   NPC HP/MP for you. Do not hand-write `current_hp`/`current_mp`.

## Hard rules

- **Zones:** every `location_in_cell` is exactly a zone name from the
  cell's layout, or NULL for flat cells. Never an activity or pin.
- **Holder rule:** every items/weapons/armor/crafting_materials row has
  exactly one holder: an NPC name or `"x,y"`. Harvest-only materials may
  have holder NULL (the plant is the source).
- **Stats:** 1–10, civilians 2–4, specialists 5–7. HP = 100+10×vitality,
  MP = 100+10×arcana (the importer sets these). `known=1` only in the
  starter cell (0,0); `discovered`/`seen` always 0 at generation.
- **Unenchanted:** `stat_bonuses {}`, `enchanted 0`, weapon
  `enchantment_damage` NULL. Enchantment is play-time only.
- **References must exist:** `race` → `npc_races`, `spells_known` →
  `spells`, building `owner` → `npcs`, plant `harvest` (exactly one) →
  `crafting_materials`, monster `drops` → `crafting_materials`,
  quest `source` → `npcs`. Do not invent races or spells.
- **Prose:** plain, concrete, 1–2 sentences. Terrain is ground, not mood.
  `description` = first sight; `personality` = wants/tics;
  `talking_style` = voice; `idle_state` = one placeable action.
  Pronouns must match `sex`.

## Per-table essentials

- **npcs:** one `attack_moves` entry (fighters: two), `{"name","description","damage"}`.
  Shopkeepers: charisma 6–7, stock held by their name. `fight_or_flight`
  0 for civilians, 1 for hostiles.
- **buildings:** `description` = outside, `interior` = inside (different
  jobs), `owner` = a real NPC stationed in the same zone.
- **critters:** no combat. `tameable=1` needs `tame_requirements` naming
  something obtainable in the cell (a plant harvest or an action);
  `tamed`/`active` start 0.
- **plants:** `harvest` = one material name, `cooldown` 3–6 common,
  `current_cooldown` 0, `harvest_ready` 1.
- **monsters:** `current_hp` = `max_hp`, 1–2 moves, move damage a fraction
  of HP. Starter villages: none.
- **items/weapons/armor:** plain names, numbered duplicates
  (`<an item> 2`). Weapon moves 4–8 starter, 8–14 good. Armor
  `damage_reduction` 0–20 light, ~40 heavy; `slot` one of the seven
  armor slots / four jewelry slots only.
- **quests:** `status` `available`, reward + punishment always present
  (typed entries: gold/item/weapon/armor/spell/crafting_material/prose).
  Steps: sequential, **exactly one `is_final=1`**, `cell` = where it
  happens, `completed` 0. Use fact-check verbs with exact names:
  TALK / COLLECT / CATCH / KILL / DELIVER / ESCORT / PUZZLE.
- **crafting_materials:** every row needs a source (monster drop, plant
  harvest, or critter). Common 3–8 gold, rare 10+.

## Cell-type checklist (Village example)

Homes + fields + pens; parents in the entry zone; starter gear on the
cell floor (`holder "x,y"`); one shopkeeper with stock; one tameable
animal whose requirement is a plant in the cell; one small side quest
(2–3 steps, all in this cell). Vary type/terrain against neighbours;
no two identical neighbours.

## Batch JSON shape

Top-level keys = table names, values = arrays of row objects. Use
`quest_name` (not `quest_id`) on quest_steps — the importer resolves it.
`attack_moves`/`harvest`/`drops`/`spells_known` may be arrays or JSON
strings. Fields you omit default sensibly; fields you get wrong are
rejected by `--dry-run` before anything is written.
