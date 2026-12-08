# items

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | duplicates numbered ("Iron Shortsword 1") |
| description | TEXT | what it looks like |
| value | INTEGER | gold; trinkets 1–10, fine goods 20–60, treasures 100+ |
| slot | TEXT \| NULL | jewelry slot: necklace \| ring \| bracelet \| face; NULL for non-jewelry |
| holder | TEXT | "npc_name" or "x,y" — one place only |
| stat_bonuses | TEXT (JSON object) | `{}` at generation; written by enchanting in play |
| enchanted | INTEGER | 0 at generation; set to 1 when enchanted in play |

## Generation Rules

- ~120 rows total.
- Everything else that can be held: tools, food, treasure, jewelry, clothing, oddities.
- Jewelry rows set `slot` (necklace/ring/bracelet/face); everything else NULL.
- Jewelry is a prime enchantment target in play (stat bonuses land here), but generated rows start unenchanted (`stat_bonuses` `{}`, `enchanted` 0).
- `holder`: shopkeepers' stock (10–15 per shop), carried by npcs who'd plausibly own it, or floor in fitting cells.
- If an npc has this item in a jewelry slot (`necklace`, `ring`, `bracelet`, `face`), the `holder` must be that npc's name.

## Cross-References

- References: nothing by name — enchanting happens in play
- Referenced by: `npcs.necklace/ring/bracelet/face`, npc `holder`
