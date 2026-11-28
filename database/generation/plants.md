# plants

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | descriptive ("Moonfern Thicket") |
| description | TEXT | look + what it does in the light — 1–2 sentences |
| cell | TEXT | "x,y" — the cell this plant grows in |
| location_in_cell | TEXT | exact in-cell position (static thing has one true spot) |
| harvest | TEXT (JSON array) | one entry → crafting_materials.name |
| cooldown | INTEGER | regrow time in turns (3–8) |
| current_cooldown | INTEGER | live counter; start at 0 |
| harvest_ready | INTEGER | 0\|1 — start at 1 |

## Generation Rules

- ~450 rows total (2–5 per cell, scales with ~900 cells).
- **Each plant is a specific fantasy species** styled after a real-life plant.
  NOT a collection, garden, or generic "herb patch." One row = one species.
  Example: "Emberthistle" (based on thistle), "Gossamerfrond" (based on fern),
  "Caplight Morel" (based on morel mushroom).
- `description`: what the real species looks like, with a fantasy twist. 1–2 sentences.
- `harvest`: one crafting_material — a magical or herbal product yielded when picked.
- If a cell has no monsters or critters, plants make up for it as the material source.
- `location_in_cell`: exact spot ("a patch by the creek bank", "under the elm roots").
- `cooldown`: 3–8 turns. `current_cooldown: 0`. `harvest_ready: 1`.

## Cross-References

- References: `crafting_materials.name` (harvest)
