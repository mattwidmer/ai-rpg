# cells

## Schema

| Field | Type | Notes |
|-------|------|-------|
| x | INTEGER PK (with y) | -3 to 3 |
| y | INTEGER PK (with x) | -3 to 3 |
| region | TEXT | → regions.name |
| terrain | TEXT | dominant ground, word or two |
| cell_type | TEXT | market \| residential \| quest \| wilderness \| monsters \| dungeon \| ruins \| crossroads \| water \| sacred |
| discovered | INTEGER | 0\|1 — 0 at generation; set to 1 on player's first arrival |

## Generation Rules

- 49 rows: the 7×7 block from `(-3,-3)` to `(3,3)`.
- Every interior cell has four neighbors; edge cells face hard borders.
- Cell `(0,0)` is the **starter cell**: market square, home region, `discovered: 1`. All others `discovered: 0`.
- The 49 cells are partitioned into 10 connected territories of roughly 4–6 cells each.
- The home region (containing `(0,0)`) is a river city.
- `terrain`: a word or two that fits the region's environment and the cell_type.
- `cell_type` must match what you actually fill the cell with:
  - market → shops, shoppers
  - dungeon → monsters, treasure
  - wilderness → critters, plants
  - sacred → shrine-like building
  - water → no buildings, aquatic critters

## Cross-References

- References: `regions.name`
