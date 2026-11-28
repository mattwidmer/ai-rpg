# armor

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Reed Mail" |
| description | TEXT | what it looks like |
| value | INTEGER | gold |
| slot | TEXT | head \| chest \| shoulders \| arms \| hands \| legs \| feet |
| enchantments | TEXT (JSON array) | → enchantments.name; empty list = unenchanted |
| damage_reduction | INTEGER | % of incoming damage absorbed (5–30 common, 40+ legendary) |
| holder | TEXT | "npc_name" or "x,y" — one place only |

## Generation Rules

- ~60 rows total.
- One row per physical suit/plate. `slot` from the schema list.
- `damage_reduction`: 5–30 common, 40+ legendary. This is a mechanical value — it reduces incoming damage by that percentage (combined with fortitude, capped at 80% total reduction).
- Stock in armories, worn by soldiers, floor loot where it fits.
- If an npc has this armor in an `armor_*` slot, the `holder` must be that npc's name.

## Cross-References

- References: `enchantments.name`
- Referenced by: `npcs.armor_head/chest/shoulders/arms/hands/legs/feet`, npc `holder`
