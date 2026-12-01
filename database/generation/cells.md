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
| layout | TEXT | mermaid flowchart of the cell's in-cell areas (see LAYOUT below) |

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

## LAYOUT — MERMAID IN-CELL CHARTS

Every cell gets a `layout`: a small mermaid flowchart of the **2–5 separate areas**
inside the cell and how you travel between them. The DM reads this fresh each turn
to route the player through the cell, so keep it simple enough for a small model
to parse in one read.

Grammar:
- First line is exactly `graph LR`.
- **Areas**: square brackets `[Area Name]`, max 3–4 words. 2–5 per cell.
- **Entry/exit stubs**: stadium brackets `([from ...])` — where you arrive from or
  leave to a neighboring cell. Not counted toward the 2–5 area limit.
- **Open two-way access**: `A --- B`.
- **Conditional or one-way travel**: `A -->|condition| B` — the label is a short
  plain-English condition ("ford at low water", "ladder down only", "sentry, guarded").

Rules of thumb:
- Edge labels are plain English, never abstract codes — the DM anchors on the prose.
- One-way routes get a directed edge only; do not also draw the reverse `---`.
- Even an open field gets at least 2 nodes (the area + an entry stub).
- Water cells: banks/edges are areas; crossings are labeled edges (ford, bridge, ferry).
- Dungeon cells: floors/readings are areas; stairs get directed edges.

Example — market cell `(0,0)`:
```
graph LR
  W([west road]) --- A[Market Square]
  N([north lane]) --- A
  S([south lanes]) --- A
  E([east road]) --- A
  A --- B[River Bridge]
  B -->|ford at low water| C[East Bank]
```

Example — ruins cell `(4,1)`:
```
graph LR
  W([from the meadow]) --- A[Tower Base]
  A -->|ladder up| B[Broken Gallery]
  B -->|collapsed stair, down only| A
  A --- C[Ruin Yard]
  C -->|gap in the wall| E([track to the east road])
```

## Cross-References

- References: `regions.name`
