# critters

Animals that live in cells. They are **never combatants and never drop loot**.
There are exactly two tiers, decided by a single flag:

- **Display (tameable = 0)** — animals for the scenery: butterflies, a flock
  of birds, dragonflies over a fen, a heron on a mud flat. They make a cell
  feel alive. The player can inspect them; that is all.
- **Companions (tameable = 1)** — cute or cool animals the player can tame:
  foxes, dogs, cats, wolves, horses, and magical animals (a faun with glowing
  antlers, a lantern-winged moth-lizard). Taming one makes it follow the
  player (`tamed = 1`).

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | descriptive |
| description | TEXT | look + how it behaves around the player |
| cell | TEXT | "x,y" — the cell this critter lives in |
| location_in_cell | TEXT | a zone name from the cell's layout, never an exact pin |
| tameable | INTEGER | 0\|1 — 0 = display animal, 1 = companion-tier |
| tame_requirements | TEXT \| NULL | prose — what food/technique found in the cell is needed (NULL if not tameable) |
| tamed | INTEGER | 0\|1 — start at 0; set to 1 when claimed as a companion |

## Generation Rules

- ~300 rows total (0–3 per cell, wild-leaning cells at the top).
- **Most cells get display animals only** — a handful of butterflies is enough
  life for a field. Companion-tier animals are rarer: a fox in the forest,
  a horse at a stable, one magical beast per region as a treat.
- `description`: what the real (or magical) animal looks like, with a fantasy
  twist where it fits — one or two sentences. Display animals should read as
  *scenery that moves*: "a drift of blue butterflies", "a flock of starlings".
- `tame_requirements` for companion-tier: keep it simple and fun. Usually just
  **"feed it [specific harvestable plant from this cell]"**. The plant should
  be hidden somewhere in the cell for the player to find. Occasionally a simple
  action ("sit near it for a while", "play a tune") but mostly food-based.
- Companion-tier animals are written with charm or character — the player
  should *want* to tame them. Display animals are written with atmosphere.

## Cross-References

- References: `plants.name` (tame_requirements point at plants in the same cell)
