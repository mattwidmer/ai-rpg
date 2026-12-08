# buildings

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | |
| description | TEXT | what it looks like FROM OUTSIDE, 1–2 sentences with material and wear |
| interior | TEXT | what you see/experience WHEN INSIDE: room names, layout, who works there, smells/sounds; 2–4 sentences |
| cell | TEXT | "x,y" — the cell this building sits in |
| location_in_cell | TEXT | a zone name from the cell's layout (the zone the building occupies) |
| owner | TEXT \| NULL | → npcs.name; the shopkeeper in that cell (NULL for temples, ruins, unowned shelters) |

## Generation Rules

- ~400 rows total (1–3 per city cell, 0–1 per wilderness, scales with ~900 cells).
- Every building with an interior has an **owner** — an npc in the same cell whose `role` is "shopkeeper".
- The owner must be generated BEFORE this building (same batch, earlier in the sub-order).
- `location_in_cell`: a zone name from the cell's layout (the zone the building occupies).
- **Architecture matches the ruling race:** Humans = timber-and-stone medieval. Elves = grown living wood.
  Dwarves = carved stone and forge-iron. Birdmen = perched structures and rope-bridges.
  Fishmen = kelp and shell underwater. Lizardmen = sun-baked adobe and glass.
  Frogmen = root-woven and moss-covered. Snow-golems = packed ice and glacial stone.
  Beastmen = dug-out and fur-lined. Mushroom Men = hollowed fungal caps. Scarabs = sand-vaulted.
  Forgeborn = standing stone and metal, not built but assembled.

## Cross-References

- References: `npcs.name` (owner)
- Must be in the same cell as its owner npc
