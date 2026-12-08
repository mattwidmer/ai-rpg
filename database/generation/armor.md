# armor

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Reed Mail" |
| description | TEXT | what it looks like |
| value | INTEGER | gold |
| slot | TEXT | head \| chest \| shoulders \| arms \| hands \| legs \| feet |
| damage_reduction | INTEGER | % of incoming damage absorbed (5–30 common, 40+ legendary) |
| holder | TEXT | "npc_name" or "x,y" — one place only |
| stat_bonuses | TEXT (JSON object) | `{}` at generation; written by enchanting in play |
| enchanted | INTEGER | 0 at generation; set to 1 when enchanted in play |

## Generation Rules

- ~60 rows total.
- One row per physical suit/plate. `slot` from the schema list.
- `damage_reduction`: 5–30 common, 40+ legendary. This is a mechanical value — it reduces incoming damage by that percentage (combined with fortitude, capped at 80% total reduction).
- Stock in armories, worn by soldiers, floor loot where it fits.
- `stat_bonuses` / `enchanted`: leave at generation defaults (`{}` / 0) — enchanting happens in play, never at generation time.
- If an npc has this armor in an `armor_*` slot, the `holder` must be that npc's name.

## Cross-References

- References: nothing by name — enchanting happens in play
- Referenced by: `npcs.armor_head/chest/shoulders/arms/hands/legs/feet`, npc `holder`
