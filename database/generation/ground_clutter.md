# ground_clutter

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | what you'd point at and say ("the crooked well", "a child's abandoned cart") |
| description | TEXT | what it actually is / looks like — one sentence with a concrete detail (wear, rust, moss, use-wear) |
| cell | TEXT | "x,y" — the cell this clutter sits in |
| location_in_cell | TEXT | a zone name from the cell's layout (the zone it sits in) |

## Generation Rules

- ~250 rows total (4–8 per cell).
- The decoration that makes a cell readable.
- `name`: what you'd point at and say.
- `description`: one sentence with a concrete detail (wear, rust, moss, use-wear).
- Match clutter to the building/terrain around it; no cell should feel furnished from the same kit as its neighbor.

## Cross-References

- None (pure decoration, not takeable, never changes)
