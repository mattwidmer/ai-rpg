# Cells

One row per map square. The cell is the world's unit of place: regions group
cells, entities live in cells, and the player moves cell to cell. Field rules
live in `schema_design.json` (locked standard) and `schema.sql`; this document
covers cell design. `cell_generation_overview.md` covers cell TYPES — read it
first; this sheet covers the table.

## Columns

| Column | Rules |
|--------|-------|
| `x`, `y` | INTEGER, PK together. The coordinate IS the identity — cells are the one table with no name. Range: -22..22 (45×45). |
| `region` | → `regions.name`. Every cell belongs to exactly one region. |
| `terrain` | Dominant ground, a word or two: "gravel pits worked for road stone", "a slow oxbow of the creek". What the ground IS, never the weather or mood. |
| `cell_type` | Theme label from the overview's list (market, residential, quest, wilderness, monsters, dungeon, ruins, crossroads, water, sacred, ...). Drives the narrator's coloring, not engine behavior. |
| `discovered` | 0 at generation; the engine sets 1 on the player's first arrival. Never write 1 at generation. |
| `seen` | 0\|1 fog of war: 1 = adjacent to a visited cell. The engine sets these on arrival; generation writes 0. |
| `layout` | Mermaid flowchart of the cell's zones — see below. NULL for flat cells. |
| `zone_descriptions` | JSON object `{zone name: one-sentence environment description}` — one entry per zone in the layout. |

## Zones and the mermaid layout

A cell may have 2–3 named zones. The layout is a mermaid flowchart:

```
graph LR
  player enters --> A[Market Square]
  A --> B[Ferry Steps]
  A --> C[Harbor Lane]
  B -X-> C
```

- `graph LR` — always left-to-right.
- `player enters --> A[Zone]` — the entry edge. The engine reads this to know
  which zone the player arrives in (`entry_zone`). Exactly one per layout.
- `A --> B` — zones connect. Connections should be walkable in-fiction.
- `B -X-> C` — a BLOCKED edge: the zones are adjacent in the chart but not
  passable (a wall, a drop, locked). Use sparingly; the engine does not
  enforce in-cell movement, it is fiction only.
- Zone names are plain place names ("Stream Crossing", "Drying Yard") — never
  actions, postures, or activities. Every entity's `location_in_cell` must be
  one of the chart's zone names, exactly.

`zone_descriptions` gives each zone one sentence of environment — what the
ground, structures, and light are like. The writer uses these to place prose.

**Flat cells are valid.** Most shell cells have no layout: the player simply
stands "in the cell", no ZONE routing question fires, and entities carry no
`location_in_cell`. Zones are for cells worth the detail — settlements,
landmarks, quest sites. Do not invent zone charts for empty ground.

## Design rules

- **Terrain is ground, not scene.** "reedy lowland between the creeks" — not
  "a melancholy marsh where sorrow took root". Save mood for zone descriptions.
- **cell_type drives content, not just color.** A dungeon cell expects a
  guardian and loot; a market cell expects shopkeepers and stock; a landmark
  cell expects something visible from far off. Match the type's promise.
- **Neighbor coherence.** Adjacent cells in the same region should share a
  feel (same region row) and their terrain should connect plausibly — a water
  cell next to a market cell implies a riverfront, not a contradiction.
- **No two identical neighbors.** Same cell_type twice in a row is a pattern
  the eye catches; vary type and terrain across a cell's four neighbors.
- **Coordinates are permanent.** Nothing moves a cell. Plan the map before
  writing rows.

## Runtime notes

- Arrival sets `discovered=1` on the destination and `seen=1` on everything
  within one cell — saved permanently, so walked-past cells stay hoverable.
- The ZONE routing question only exists for cells with a layout; flat cells
  skip it entirely.
- The writer's scene groups entities under zones; a cell without zones gets
  the flat compact summary instead.

## Common mistakes

- **`location_in_cell` on entities that is not a chart zone name** — the
  writer can't place it; use a zone from the layout or leave it NULL.
- **Two `player enters` edges** — the engine reads the first; a second is a
  bug.
- **zone_descriptions missing a zone** — every chart zone needs its sentence.
- **Mood in terrain** — terrain is what the ground is; mood belongs in zone
  descriptions and prose.
