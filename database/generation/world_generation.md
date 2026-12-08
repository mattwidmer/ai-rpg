# WORLD GENERATION INSTRUCTIONS

> **SUPERSEDED — historical reference only.** This document specifies the original
> 49-cell prototype world and the retired catalog design (an `enchantments` table and
> an `attack_moves` table). The shipped world is **2,025 cells across 9 regions** —
> `world.db` and `world_theme.md` are the source of truth. Attack moves are now
> embedded JSON on each row (see `attack_moves.md`), and enchanting happens in play,
> never at generation time. The current generation reference is **`generation_readme.md`**
> plus the per-table docs (`<table>.md`) and `schema.sql` / `schema_design.json`.
> Do not generate against this file.

Read this together with `schema_design.json`. You will produce the **complete world**
of a text-based RPG as data. The schema defines every field; these instructions
define what to put in them, how many rows to make, and how the tables must interlock.
The database starts empty — your output is the entire world, including the player.

## OUTPUT CONTRACT

- One JSON object. Top-level keys are table names (the 18 content tables below).
  Each value is an array of row objects for that table. `turn_history` is never
  generated — it is written by the engine during play.
- Use EXACTLY the field names from the schema. No extra fields, no invented fields,
  no missing required fields. Fields the schema allows to be NULL may be omitted.
- Every cross-reference must be an **exact name string** of a row in this same
  output (or `null` where allowed). A building's `owner` must be an npc you define;
  an item's `enchantments` must list enchantments you define; an npc's
  `attack_moves` / `spells_known` must list rows you define. Never reference a name
  that does not exist in the output.
- Names are unique within their table. If two similar things exist, number them:
  "Iron Shortsword", "Iron Shortsword 1", "Iron Shortsword 2".
- `x,y` rules — coordinates appear in exactly four places:
  - `cells`: identity `(x, y)` integers.
  - `npcs`: current position `x`, `y` integers.
  - block tables (`buildings`, `monsters`, `critters`, `plants`):
    a `cell` field as the string `"x,y"`.
  - movable rows (`items`, `weapons`, `armor`, `crafting_materials`): a `holder`
    field that is either an exact npc name (carried/owned) or `"x,y"` (lying on
    the floor of that cell). Every movable row is in exactly ONE place.
- `location_in_cell` is always a **zone name from the cell's layout** — the mermaid
  chart in `cells.layout` defines the cell's 2–3 zones, and every entity (living or
  static) is placed in one of them by name.
- JSON-array fields are JSON arrays of name strings, serialized in the row.

## WORLD SCALE (default — follow exactly)

- **10 races, 10 regions.**
- **cells: 49**, a connected 7×7 block from `(-3,-3)` to `(3,3)`. Every interior cell
  has four neighbors; edge cells face the world's hard borders. Cell `(0,0)` is the
  **starter cell** — a market square in the home region, `discovered: 1`. All other
  cells are `discovered: 0`. The 49 cells are partitioned into the 10 regions as
  connected territories of roughly 4–6 cells each; the home region (containing
  `(0,0)`) is a river city.
- **Per-cell content density:**
  - buildings: 1–3 (city cells 2–3, wilderness cells 0–1 shelters/wayside structures)
  - npcs: 2–5 per cell, plus the player row
  - monsters: only in fitting cells (monsters/dungeon/ruins/wilderness types):
    0–2 each; most urban cells have none — roughly 30 across the whole world
  - critters: 1–4 (wild-leaning cells at the top of the range)
  - plants: 2–5
  - floor items (holder = the cell): 0–3 movable rows scattered on the ground
- **Catalogs:** attack_moves ~40, spells ~20, enchantments ~15, weather 2–3 per
  region, random_events 2–3 per region, crafting_materials ~120, weapons ~80,
  armor ~60, items ~120.
- **Player:** one row in `npcs` named **"Matthias"**, `is_player: 1`, race a common
  playable race, at `(0,0)` "standing in the center of the market square", stats in
  the middle of every range (4–6), max HP/MP set from vitality/arcana, ~5 gold, one
  simple weapon equipped and held, light armor equipped, 1–2 attack moves, no spells,
  not hostile, fight_or_flight 1.

## CONSISTENCY WEB (how the tables interlock)

- `regions.ruling_race` → a race you defined. The region's npc population is drawn
  from its ruling race first, then neighbors' races in smaller numbers.
- `regions.environment` / `climate` shape that region's cells: terrain words,
  plants, critters, weather rows, and what the buildings are made of.
- `regions.major_export` drives what that region's merchants stock (a forge city
  stocks weapons; a marsh region stocks fish and reeds).
- `regions.player_relations` shapes npc disposition in that region: friendly/neutral
  regions start with `is_hostile: 0`; hostile relations may include a few
  `is_hostile: 1` npcs or monsters at the region's edge.
- Every building with an interior has an **owner** — an npc in the same cell whose
  `role` is `"shopkeeper"` (or similar). Shopkeepers HOLD their stock: their
  items/weapons/armor rows have `holder` = the shopkeeper's name, and the player
  can buy them by trade.
- Every npc and monster references existing `attack_moves`. NPCs with `arcana >= 5`
  may reference a few existing `spells`.
- Every monster `drops` and every plant `harvest` reference existing
  `crafting_materials` rows. (Critters never drop anything.)
- `weather.region` and `random_events.region` must be regions you defined, fitting
  the region's climate and life.
- Cell `cell_type` matches the cell's actual content: a market type has shops and
  shoppers; a dungeon type has monsters and treasure; wilderness has critters and
  plants; sacred has a shrine-like building.

## TABLE BY TABLE

### npc_races (10 rows)
The peoples of the world. `description` is the only fuel for writing every member:
look + how they live, talk, dress, and behave — 2–4 sentences, concrete, with a
cultural tell or quirk each. Make the ten races genuinely distinct in build,
culture, and temperament so their regions feel different at a glance.

### regions (10 rows)
The ten countries partitioning the cell block. `environment`: 2–3 sentences of lay
of the land specific enough to generate terrain from. `climate`: standing baseline
(air, light, season), not a storm. `major_export`: one tradable good or craft that
its merchants actually stock in your items/weapons/armor rows. `player_relations`:
one word-phrase attitude — mix it across the ten (some friendly, some neutral, one
or two openly hostile). `positional_relationships`: where this region sits relative
to its neighbors ("north of the marshes, east of the mountain pass") so the 7×7
block reads as one contiguous land.

### cells (49 rows)
The 7×7 block per the scale. `terrain`: a word or two of dominant ground that fits
the region's environment and the cell_type. `cell_type` picked from the schema list
and matching what you actually fill the cell with.

### npcs (~130 rows + player)
Every person in every cell. `description`: 1–2 sentences of looks, distinct per npc.
`personality`: disposition/tics/wants — this is the conversation fuel, 1–2 sentences
with a concrete want or habit. `role`: what they're here for ("blacksmith",
"shopkeeper", "fishmonger", "soldier", NULL for passersby). `idle_state`: one line
of what they do when unobserved ("hums while polishing the same blade over and over").
`is_hostile`: 0 except where region relations or a cell's menace demand it (a cell's
bandits, a shrine's zealots). `fight_or_flight`: set by personality — braves and
soldiers fight back; cowards and traders run. Stats: ordinary folk 1–4 in every stat;
soldiers/blacksmiths higher strength/fortitude; healers/scholars higher wisdom/arcana;
nobody maxed. `gold`: passersby 0–3, shopkeepers 20–80, nobles more. Attack moves:
every npc gets one common move; fighters get two. Spells only for arcana ≥ 5.
Equipment: most carry nothing; workers and fighters carry their trade/weapon; the
richer carry jewelry or a second blade.

### buildings (~75 rows)
`description`: what it looks like from outside, 1–2 sentences with material and wear.
`interior`: 2–4 sentences — room names, layout, who works there, what smells/sounds
define it; this is what the player experiences entering. `location_in_cell`: a zone
name from the cell's layout. `owner`: the shopkeeper npc standing in that cell (NULL for
temples, ruins, unowned shelters).

### monsters (~30 rows)
Only in cells whose type fits. `description`: look + how it moves/hunts — 1–2
sentences with a hunting tell. `location_in_cell`: a zone name from the cell's
layout; put groups of the same kind in one zone so they don't scatter across the cell. `max_hp`/`current_hp`:
small beasts 40–80, serious threats 100–200, a single boss-level threat 300+ (at most
one such row in the world). `attack_moves`: one or two existing moves whose damage
matches the tier. `drops`: 1–2 materials that fit the creature ("Warg Fang",
"Golem Chunk"). `agility`: fast creatures 6–9, slow brutes 1–4.

### critters (~100 rows)
Small animals per region ecology; they are never combatants and never drop loot.
Two tiers by a single flag:
- **Display (`tameable = 0`)** — scenery that moves: butterflies, a flock of
  birds, dragonflies over a fen. Most cells get these only.
- **Companions (`tameable = 1`)** — cute or cool animals the player can tame:
  foxes, dogs, cats, wolves, horses, magical beasts. Rarer — one per region
  as a treat, at most. Concrete `tame_requirements` naming food or technique
  found in that same cell ("the dried fish on the market stall", "a steady hand
  and the seed pods from its thicket").

### plants (~130 rows)
Per region ecology, matching terrain. `description`: look + what it does in the
light — 1–2 sentences. `location_in_cell`: a zone name from the cell's layout ("East Thicket").
`harvest`: one material that fits ("Moonfern Foliage", "Clay Shards" for mineral veins).
`cooldown`: 3–8 turns; `current_cooldown: 0`; `harvest_ready: 1`.

### attack_moves (~40 rows)
The damage engine — all damage numbers live here. Mix: common humanoid moves
("backhand", "overhead swing", "shield bash" — damage 3–12), specialty moves for
fighters ("two-handed cleave" 15–25), and creature moves per species you populated
the world with ("claw rake", "venom spit", "bone spike" — damage scaled to the
creature tier). `description`: how the move looks in play, one line, narratable.

### spells (~20 rows)
Mix utility and attack. Attack spells: `damage` 1–40 for common casters, 80+ reserved
for a single legendary row. Utility spells: `damage: null`. `mp_cost`: 0–20 common,
40+ expert. `description`: three beats — what it looks like when cast, while it exists,
and how it fades; plus target notes ("fails on stone and iron").

### enchantments (~15 rows)
Most with exactly ONE stat modifier in the 1–5 range; a few legendary weapon/armor
pieces with damage/defense 20–50. `description`: what it looks like on the object +
how it activates — one or two sentences of visible effect ("the steel drinks the
light; edges leave a faint blue seam").

### weapons (~80 rows)
Stock for forge shops + carried by fighters. `description`: 1–2 sentences, material
and wear. `value`: common 10–40, fine 50–150, legendary 300+. `attack_moves`: the
moves a wielder would have — reference existing rows; a plain club lists basic moves.
`enchantments`: mostly empty; ~10% one enchantment; one or two legendary rows carry
the big ones. `holder`: shopkeepers (stock), npcs (carried), or `"x,y"` floor loot in
fitting cells (a dungeon cell's fallen guard).

### armor (~60 rows)
Same shape as weapons: one row per physical suit/plate, slot from the schema list,
`damage_reduction` 5–30 common, 40+ legendary. Stock in armories, worn by soldiers,
floor loot where it fits.

### items (~120 rows)
Everything else that can be held: tools, food, treasure, jewelry, clothing, oddities.
Jewelry rows set `slot` (necklace/ring/bracelet/face); everything else NULL.
`value`: trinkets 1–10, fine goods 20–60, treasures 100+. Some jewelry carries the
stat enchantments. `holder`: shopkeepers' stock, carried by npcs who'd plausibly own
it, or floor in fitting cells.

### crafting_materials (~120 rows)
The yield of the world: monster drops, plant harvests, plus
gathered raw goods (clay, reeds, ore, fiber) that regions produce and trade.
`description`: what it is + where it comes from + what it's good for — one sentence.
`value`: 1–20 common, 50+ rare. `effect`: only when the material itself has a property
("the fang still weeps venom"); NULL most of the time. `holder`: mostly `"x,y"` floor
in the cells that yield them, some held by gatherers/merchants.

### weather (~25 rows)
2–3 conditions per region, fitting its climate. `description`: what it looks/feels like
+ what it does to travel and scenes — prose, no numbers ("the fog thickens until the
road is a rumor; voices carry flat and far").

### random_events (~25 rows)
2–3 mundane, zero-consequence flavor events per region. `description`: a complete small
scene — who's involved (reference real npcs of that region where it reads better), what
happens, how it ends harmlessly. No rewards, no threats, no plot hooks: pure life in the
streets/fields/water of that region.

## QUALITY BAR

- Prose fields are 1–4 sentences, concrete and sensory — a reader should be able to
  picture the thing without knowing any game mechanics.
- No two cells should read from the same template: vary names, layouts, and
  who stands where.
- Every region must feel like a different place to stand in: its race, its goods, its
  weather, its attitude toward the player.
- Numbers stay inside the schema's ranges. Nothing legendary more than the schema
  allows; most of the world is ordinary — the rare things are rare because there are
  few of them.
- The world must be playable as generated: the player can walk every interior path,
  buy from shopkeepers, fight what hunts him, harvest what grows, tame what follows,
  and reach a hard border at the block's edge without the world ending.

The whole world is built in batches (region by region, or cell by cell): each
batch outputs the rows for its slice as one JSON object under the same table
keys, and every cross-reference resolves to a row already in the database or
in the current batch. References never point forward at ungenerated content.

OUTPUT — the requested batch of world content as one JSON object, nothing else.
