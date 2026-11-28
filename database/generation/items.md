# items

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | duplicates numbered ("Iron Shortsword 1") |
| description | TEXT | what it looks like |
| value | INTEGER | gold; trinkets 1–10, fine goods 20–60, treasures 100+ |
| slot | TEXT \| NULL | jewelry slot: necklace \| ring \| bracelet \| face; NULL for non-jewelry |
| enchantments | TEXT (JSON array) | → enchantments.name; empty list = unenchanted |
| holder | TEXT | "npc_name" or "x,y" — one place only |

## Generation Rules

- ~120 rows total.
- Everything else that can be held: tools, food, treasure, jewelry, clothing, oddities.
- Jewelry rows set `slot` (necklace/ring/bracelet/face); everything else NULL.
- Some jewelry carries the stat enchantments (vitality, strength, etc. — 1–5 range).
- `holder`: shopkeepers' stock (10–15 per shop), carried by npcs who'd plausibly own it, or floor in fitting cells.
- If an npc has this item in a jewelry slot (`necklace`, `ring`, `bracelet`, `face`), the `holder` must be that npc's name.

## Cross-References

- References: `enchantments.name`
- Referenced by: `npcs.necklace/ring/bracelet/face`, npc `holder`
