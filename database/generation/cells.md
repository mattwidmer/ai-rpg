# cells

## Schema

| Field | Type | Notes |
|-------|------|-------|
| x | INTEGER PK (with y) | -22 to 22 |
| y | INTEGER PK (with x) | -22 to 22 |
| region | TEXT | → regions.name |
| terrain | TEXT | dominant ground, word or two |
| cell_type | TEXT | market \| residential \| quest \| wilderness \| monsters \| dungeon \| ruins \| crossroads \| water \| sacred |
| discovered | INTEGER | 0\|1 — 0 at generation; set to 1 on player's first arrival (**visited**) |
| seen | INTEGER | 0\|1 — fog of war: set when the cell is adjacent to a visited cell (the player has looked at it). Seen cells show a terrain-only glimpse; only visited cells reveal contents |
| layout | TEXT | mermaid flowchart of the cell's 2–3 zones (see LAYOUT below) |
| zone_descriptions | TEXT | JSON object {zone name: one-sentence environment description} — see ZONE DESCRIPTIONS below |

## FOG OF WAR

- **Seen** (`seen=1`): the cell is the player's current cell or adjacent to one. Set by `engine.move_player` on every move for the destination's 3×3 neighborhood; persisted in `cells.seen`, so walk-past cells stay visible forever.
- **Visited** (`discovered=1`): the player has stood in the cell. Only visited cells unlock their deeper contents (NPCs, buildings, monsters, floor items).
- Hidden cells (seen=0, discovered=0) are never sent to the client and render nothing on the map.

## Generation Rules

- 2,025 rows: nine 15×15 region blocks on a 45×45 grid. The home region
  (Windswept Plains) is `x[-7..7], y[-7..7]`.
- Cell `(0,0)` is the **starter cell**: market square, home region, `discovered: 1`. All others `discovered: 0`.
- The home region (containing `(0,0)`) is a river city.
- `terrain`: a word or two that fits the region's environment and the cell_type.
- `cell_type` must match what you actually fill the cell with:
  - market → shops, shoppers
  - dungeon → monsters, treasure
  - wilderness → critters, plants
  - sacred → shrine-like building
  - water → no buildings, aquatic critters

## LAYOUT — MERMAID ZONE CHARTS

Every cell gets a `layout`: a small mermaid flowchart of the **2–3 zones** inside
the cell and how you travel between them. The DM reads this fresh each turn to
route the player through the cell, so keep it simple enough for a small model to
parse in one read. The zone names in this chart are the cell's **canonical place
names** — every entity placed in the cell (`location_in_cell`) is named after one
of these zones, so the chart is the single source of truth for where things are.

Grammar:
- First line is exactly `graph LR`.
- **Zones**: square brackets `[Zone Name]`, max 3–4 words. Exactly 2–3 per cell.
- **Entry**: exactly one bare node `player enters` with a single edge to the zone
  the player arrives in: `player enters --> A[Main Gate]`. No exit stubs — where
  you leave TO is the neighboring cell's business, not this chart's.
- **Relationships**: every pair of zones gets exactly one edge, stated once:
  - `A --> B` — passable between the two (two-way travel).
  - `A -X-> B` — no passage; the two zones cannot be reached from each other.
- Optional short plain-English condition on a passable edge for special cases:
  `A -->|ford at low water| B`.

Rules of thumb:
- No direction letters, no codes — zones are named by what they are ("Boulder Edge",
  "Drying Yard"), and every label is plain English the DM can anchor on.
- Even an open field gets 2 zones (the ground + something distinct in it).
- Water cells: banks/shores are zones; where one bank cannot be reached from the
  other, that pair is `-X->`.
- Dungeon cells: floors/rooms are zones; sealed or collapsed routes are `-X->`.
- Pick zone names that read naturally as a place ("in the Mossy Clearing"), because
  they are reused verbatim as `location_in_cell` values by everything in the cell.

Example — market cell:
```
graph LR
  player enters --> A[Market Square]
  A --> B[River Bridge]
  A --> C[Fountain Court]
  B -X-> C
```

Example — ruins cell:
```
graph LR
  player enters --> A[Tower Base]
  A --> B[Broken Gallery]
  A --> C[Ruin Yard]
  B -X-> C
```

## ZONE DESCRIPTIONS

`zone_descriptions` is a JSON object giving every zone in the chart **one sentence
about its environment** — what it looks and feels like standing there:

```json
{"Market Square": "Cobbles and low stone houses around the town's busiest open square.",
 "Ferry Steps": "Stone steps down to the river, worn smooth where the ferrymen climb up and down.",
 "Harbor Lane": "A narrow lane along the water where boats moor and the air smells of rope and fish."}
```

Rules:
- One key per zone in the chart — the names must match the chart exactly.
- One sentence each: environment only (ground, light, sound, weather, what grows
  or stands there). No entities, no mechanics, no directions to other cells.
- Plain, filmable prose. The DM sees every zone's description every turn and the
  narrator draws on it; a zone with no description reads as an empty room.

## Cross-References

- References: `regions.name`
