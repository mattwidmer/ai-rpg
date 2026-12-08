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
- **JSON array fields** (`spells_known`, `drops`, `harvest`) MUST be valid JSON
  arrays of name strings: `["backhand", "overhead swing"]`. Never a
  comma-separated string. **`attack_moves` is different**: a JSON array of embedded
  move objects `{name, description, damage}` on the npc/monster/weapon's own row —
  see `attack_moves.md`.
- **Enchanting is not generated.** Every item, weapon, and armor row starts
  unenchanted: `stat_bonuses` `{}`, `enchanted` `0`. Enchantments happen in play
  (Enchant spell or an enchanter NPC) and write onto the row then.
- `x,y` rules — coordinates appear in exactly four places:
  - `cells`: identity `(x, y)` integers
  - `npcs`: current position `x`, `y` integers
  - block tables (`buildings`, `monsters`, `critters`, `plants`):
    a `cell` field as the string `"x,y"`
  - movable rows (`items`, `weapons`, `armor`, `crafting_materials`): a `holder`
    field — either an exact npc name OR `"x,y"` (on the floor). One place only.
- `location_in_cell` is always a **zone name from the cell's layout** — the cell's
  2–3 named zones (defined by the mermaid chart in `cells.layout`) are the only
  valid place references for every entity.

## WORLD SCALE

- **9 regions:** 1 center (Windswept Plains) + 8 surrounding (N, NE, E, SE, S, SW, W, NW).
- **225 cells per region** (15×15, exact borders). 2,025 cells total on a 45×45 grid,
  `x[-22..22], y[-22..22]`. Home region: `x[-7..7], y[-7..7]`.
- Husk cells (region + generic terrain, no cell_type) stand in for regions not yet
  generated; vetted generation replaces them one batch at a time.
- **12 races:** 8 ruling + 4 scattered (Beastmen, Mushroom Men, Scarabs, Forgeborn).

## PROGRESSION

Danger and loot scale as a **smooth gradient with distance from the origin `(0,0)`**.
Distance is Chebyshev: `d = max(|x|, |y|)`. Bands are square rings around the
center; content at band edges is transitional, not a wall. The player will never
meet something over-powered for their position in the journey.

| Band | d range | Danger | Loot power (1–50) | Typical content |
|---|---|---|---|---|
| 0 | 0–2 | 1 | 0–3 | City core: no monsters; criminals, strays, hostile NPCs only |
| 1 | 3–5 | 1–2 | 1–6 | Home outskirts; inner edges of surrounding regions; tier-1 camps & bosses (Hare, Brack) |
| 2 | 6–9 | 2–3 | 4–12 | Regional standard; forward camps; occupied garrisons begin (E/SE) |
| 3 | 10–12 | 3–4 | 8–20 | Elites, heavy camp strikes, officer bosses (Vane, Merren) |
| 4 | 13–15 | 4–5 | 15–30 | Far-edge deep zones, guardian lairs, war beasts, the fortress |
| 5 | 16–19 | 5 | 20–35 | Deep outer regions; elite camps, warlord lieutenants |
| 6 | 20–22 | 5 | 30–50 | World edges; final approach to the Viceroy's fortress, legendary tier |

Legendary loot (power 30–50) exists in exactly four places: the three legendary
dungeons — Sunring Hollow, Sealed Mine Levels, Frozen Core, all in band-4 deep
zones — and the Viceroy's final drop.

**Modifiers (regional character on top of the gradient):**
- Occupied regions (E Sunken Forest, SE Moonfern Marsh): +1 danger tier across the region, cap 5.
- Hearth cells (hub market + adjacent residential): −1 tier, floor 1 — safe pockets mid-band.
- Dungeons scale by floor internally: upper floors at band baseline, deep floors elite;
  the three legendary dungeons reach tier 5.
- Enemy camps sit at chokepoints (bridges, fords, passes, ferry crossings), never randomly in open ground.

**Per-cell density:**
  - buildings: 0–3
  - npcs: 0–4
  - monsters: 0–2
  - critters: 0–3
  - plants: 0–3
  - random events: 1-4

## GENERATION ORDER

### Per-Cell Generation Order (biggest first, outside-in)

Generate in this order. Each step references only what was created in earlier steps.

1. **Cell** — the cell itself: x, y, region, terrain, cell_type, discovered,
   its mermaid `layout` chart (2–3 named zones), and the `zone_descriptions`
   JSON (one sentence of environment per zone). This sets the theme and bounds
   for everything else.

2. **Buildings** — the static things placed IN the cell.
   What structures are here?
   (Buildings note who will own them by name; the actual NPC is created in step 3.)

3. **Entities** — all living things placed IN the cell:
   NPCs, critters, plants, monsters.
   Who is here? What grows here? What hunts here?
   This includes the shopkeeper who owns the building from step 2.
   NPCs carry embedded attack moves and may know `spells` (foundation table).
   NPCs reference equipment by name (generated in step 4).

4. **Items** — everything that goes INSIDE or is held BY the entities and buildings:
   weapons, armor, items, crafting_materials.
   What do the entities hold/wear? What's on the ground?
   What do plants yield? What do critters drop? What do monsters drop?
   What stock does the shopkeeper have?
   Crafting materials are defined HERE, tied to their specific source.
   Every item referenced in an NPC's equipment slot MUST have a row here.
   Generated rows start unenchanted — enchanting happens in play.

### Per-Region Additions (after all cells in the region are done)

**Weather** — 4–7 weather conditions for the region. Varying severity.

## QUALITY BAR
- Prose fields are 1–4 sentences, concrete and sensory.
- No two cells read from the same template: vary names, layouts, who stands where.
- Every region feels like a different place: its race, goods, weather, attitude.
- Numbers stay inside schema ranges. Most of the world is ordinary; rare things are rare.
- The world must be playable as generated: walk every path, buy from shopkeepers,
  fight what hunts, harvest what grows, tame what follows, reach hard borders.
