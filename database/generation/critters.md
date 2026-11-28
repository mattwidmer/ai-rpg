# critters

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | descriptive |
| description | TEXT | look + how it behaves around the player |
| cell | TEXT | "x,y" — the cell this critter lives in |
| location_in_cell | TEXT | zone or group, never an exact pin |
| agility | INTEGER | 1–10 (2–8 typical); escape chance = 10% per point above catcher's agility, capped 50% |
| catchable | INTEGER | 0\|1 |
| drops | TEXT (JSON array) | → crafting_materials.name; what catching one yields (1 material) |
| tameable | INTEGER | 0\|1 |
| tame_requirements | TEXT \| NULL | prose — what food/technique found in the cell is needed (NULL if not tameable) |
| tamed | INTEGER | 0\|1 — start at 0; set to 1 when claimed as a companion |

## Generation Rules

- ~300 rows total (1–4 per cell, wild-leaning cells at top).
- **Mix of:** fantasy-modified real creatures (a rabbit with crystal-tipped ears), pure fantasy small creatures
  (a puffball sprite, a coin-sized water newt), and some real animals (dogs, cats, crows, ravens, parrots)
  where they fit the region ecology.
- `catchable`/`tameable`: mix them — about half catchable, a third tameable.
- `tame_requirements`: keep it simple and fun. Usually just **"feed it [specific harvestable plant from this cell]"**.
  The plant should be hidden somewhere in the cell for the player to find. Occasionally a simple
  action ("sit near it for a while", "play a tune") but mostly food-based.
- `drops` for catchable ones: 1 crafting_material. These are a primary source of materials.
- `agility`: 2–8.

## Cross-References

- References: `crafting_materials.name` (drops)
