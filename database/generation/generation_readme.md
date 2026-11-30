# WORLD GENERATION — MASTER REFERENCE

This is the single source of truth for pregenerating the world. Each table's
schema fields and generation rules live in `database/generation/<table>.md`.
Read the relevant file(s) before generating a batch.

## OUTPUT CONTRACT

- One JSON object per batch. Top-level keys are table names.
  Each value is an array of row objects for that table.
- `turn_history` is never generated — engine-only.
- Use EXACTLY the field names from the schema files. No extra, no missing.
  Fields allowed NULL may be omitted.
- Every cross-reference is an **exact name string** of a row in this output
  or already in the database. Never reference a name that does not exist.
- Names are unique within their table. Duplicates get numbered suffixes:
  "Iron Shortsword", "Iron Shortsword 1", "Iron Shortsword 2".
- **JSON array fields** (`attack_moves`, `spells_known`, `enchantments`,
  `drops`, `harvest`) MUST be valid JSON arrays: `["backhand", "overhead swing"]`.
  Never a comma-separated string.
- `x,y` rules — coordinates appear in exactly four places:
  - `cells`: identity `(x, y)` integers
  - `npcs`: current position `x`, `y` integers
  - block tables (`buildings`, `monsters`, `critters`, `plants`, `ground_clutter`):
    a `cell` field as the string `"x,y"`
  - movable rows (`items`, `weapons`, `armor`, `crafting_materials`): a `holder`
    field — either an exact npc name OR `"x,y"` (on the floor). One place only.
- `location_in_cell` is always prose: living things get a **zone or group**;
  static things get their **exact spot**.

## WORLD SCALE

- **9 regions:** 1 center (Windswept Plains) + 8 surrounding (N, NE, E, SE, S, SW, W, NW).
- **~100 cells per region** (roughly 10×10, borders not perfectly straight). ~900 cells total.
- **12 races:** 8 ruling + 4 scattered (Beastmen, Mushroom Men, Scarabs, Forgeborn).

## PROGRESSION

Danger does NOT scale with distance from the center. It scales by **front** and **depth**:

1. **Fronts (region level):**
   - Tier 1 — Windswept Plains: safe daily life; threats are criminals, strays, small beasts.
   - Tier 2 — free borderlands (Frostglass Mountain, Cliffs of Aethelgard, Blackstone Foothills, Silverwood Forest, Sunstone Desert, Fire Opal Caverns): wild but unoccupied. Each region sets its own baseline from character (weather, predators, local grudges). Forgeborn presence is limited to small forward camps.
   - Tier 3 — occupied (Sunken Forest E, Moonfern Marsh SE): garrison soldiers everywhere, officer-grade gear, war beasts. Steady high threat.

2. **Depth within a region:** every region reads hearth → wilds → deep from its hub/entry roads to its far edge:
   - Hearth: hub market + adjacent residential cells; daily life, shops, light threats.
   - Wilds: the region's middle; standard regional monsters; enemy camps sit here at chokepoints (bridges, fords, passes, ferry crossings), never randomly in open ground.
   - Deep: the far edge/corner away from roads and hubs; elite native monsters, dungeon guardian lairs, legendary loot sites.

3. **Dungeons** scale by floor: upper floors mid-tier, deep floors elite guardian + signature loot. The three legendary dungeons (Sunring Hollow, Sealed Mine Levels, Frozen Core) are the hardest content on the map, in their regions' deep zones.

4. **Gear tiers tied to sources:**
   - Unenchanted → enchant 1–5: home shops, Tier 1 camps/dungeons.
   - 6–15: free-region deep zones; the dwarf forge after Free the Mines.
   - 16–25: occupied strongholds; campaign boss officer kits (Brack, Vane, Merren).
   - 30–50 legendary: only the three legendary dungeons + the Viceroy's final drop.

5. **Campaign order is the real gate:** main quests enforce pacing (rivermouth → anchorage → Perchfall); far deep-zones are gated by travel and narrative hooks.
- **cells: 49** — connected 7×7 block from `(-3,-3)` to `(3,3)`.
  Cell `(0,0)` is the starter cell (market square, home region, `discovered: 1`).
  All others `discovered: 0`. Partitioned into 10 connected regions of ~4–6 cells.
  The home region (containing `(0,0)`) is a river city.
- **Per-cell density:**
  - buildings: 1–3 (city 2–3, wilderness 0–1)
  - npcs: 2–5 per cell, plus the player row
  - monsters: 0–2 in fitting cells only; ~30 total
  - critters: 1–4 (wild cells at top)
  - plants: 2–5
  - ground_clutter: 4–8
  - floor items: 0–3 movable rows on the ground
- **Catalogs:** attack_moves ~40, spells ~20, enchantments ~15, weather 2–3/region,
  random_events 1–3/cell, crafting_materials ~120, weapons ~80, armor ~60, items ~120.
- **Player:** one row in `npcs` named **"Matthias"**, `is_player: 1`, at `(0,0)`,
  stats 4–6 in every stat, max HP/MP from vitality/arcana, ~5 gold,
  one simple weapon equipped, light armor equipped, 1–2 attack moves, no spells.

## GENERATION ORDER

Batches must follow this order. All content for a cell is generated in one JSON output,
but the model THINKS in this order to keep things coherent:

### Per-Cell Generation Order (biggest first, outside-in)

Generate in this order. Each step references only what was created in earlier steps.

1. **Cell** — the cell itself: x, y, region, terrain, cell_type, discovered.
   This sets the theme and bounds for everything else.

2. **Buildings + Ground Clutter** — the static things placed IN the cell.
   What structures are here? What decoration makes it feel lived-in?
   (Buildings note who will own them by name; the actual NPC is created in step 3.)

3. **Entities** — all living things placed IN the cell:
   NPCs, critters, plants, monsters.
   Who is here? What grows here? What hunts here?
   This includes the shopkeeper who owns the building from step 2.
   NPCs reference `attack_moves` and `spells` (foundation tables).
   NPCs reference equipment by name (generated in step 4).

4. **Items** — everything that goes INSIDE or is held BY the entities and buildings:
   weapons, armor, items, crafting_materials.
   What do the entities hold/wear? What's on the ground?
   What do plants yield? What do critters drop? What do monsters drop?
   What stock does the shopkeeper have?
   Crafting materials are defined HERE, tied to their specific source.
   Every item referenced in an NPC's equipment slot MUST have a row here.

5. **Enchantments** — any enchantments ON the items from step 4.
   Defined here, referenced by the items' `enchantments` field.

### Per-Region Additions (after all cells in the region are done)

6. **Weather** — 2–3 conditions for the region.
7. **Random Events** — 1–3 per cell.

### Foundation Tables (generated once, referenced by all cells)

- `npc_races` — generated first, before any cells
- `regions` — generated before any cells
- `attack_moves` — introduced as needed. Basic humanoid moves defined in the first cells;
  creature/exotic moves added when the first cells with those creatures are generated.
- `spells` — same approach. Basic cantrips first; advanced spells added with later regions.

## CONSISTENCY WEB

- `regions.ruling_race` → a race you defined. Region population drawn from it first.
- `regions.environment` / `climate` shape terrain, plants, critters, weather, building materials.
- `regions.major_export` drives what merchants stock.
- `regions.player_relations` shapes npc disposition (friendly → `is_hostile: 0`; hostile → some `is_hostile: 1`).
- Every building with an interior has an **owner** — an npc in the same cell with `role: "shopkeeper"`.
- Shopkeepers HOLD their stock: items/weapons/armor rows have `holder` = shopkeeper name. Max 10–15 items per shopkeeper.
- Every npc and monster references existing `attack_moves`. NPCs with `arcana >= 5` may reference `spells`.
- Every monster `drops`, plant `harvest`, catchable critter `drops` → existing `crafting_materials`.
- `weather.region` and `random_events.cell` must match cells/regions you defined.
- Cell `cell_type` matches actual content: market has shops, dungeon has monsters, wilderness has critters/plants.

## RANDOM EVENTS — NARRATIVE COLLISION RULE

Random events are cell-specific (1–3 per cell). They fire at a low rate during play.
**Collision rule:** if a random event's subject (an npc, critter, or object named in
the event) is currently the target of an active player interaction this turn
(talk, threaten, trade, attack, inspect), the event is suppressed — the DM narrates
only ambient scene detail instead. This prevents "the child falls down" from firing
while the player is mid-conversation with that child.

Events also have an implicit per-cell cooldown: once fired, the same event does not
fire again in that cell for at least 10 turns.

## QUALITY BAR

- Prose fields are 1–4 sentences, concrete and sensory.
- No two cells read from the same template: vary names, layouts, clutter, who stands where.
- Every region feels like a different place: its race, goods, weather, attitude.
- Numbers stay inside schema ranges. Most of the world is ordinary; rare things are rare.
- The world must be playable as generated: walk every path, buy from shopkeepers,
  fight what hunts, harvest and catch what grows and lives, reach hard borders.

## PER-TABLE SCHEMA FILES

Each file in `database/generation/` contains the schema fields + generation rules
for one table. Read the relevant file(s) before generating that table's rows.
