# weapons

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | |
| description | TEXT | 1–2 sentences, material and wear |
| value | INTEGER | gold; common 10–40, fine 50–150, legendary 300+ |
| enchantments | TEXT (JSON array) | → enchantments.name; mostly empty, ~10% one enchantment, 1–2 legendary carry the big ones |
| attack_moves | TEXT (JSON array) | → attack_moves.name; the moves a wielder would have |
| holder | TEXT | "npc_name" or "x,y" — one place only |

## Generation Rules

- ~80 rows total.
- Stock for forge shops + carried by fighters.
- `attack_moves`: reference existing rows; a plain club lists basic moves.
- `enchantments`: mostly empty list; ~10% one enchantment; one or two legendary rows carry the big ones.
- `holder`: shopkeepers (stock), npcs (carried), or `"x,y"` floor loot in fitting cells (a dungeon's fallen guard).
- If an npc has this weapon as `equipped_weapon`, the `holder` must be that npc's name.

## Cross-References

- References: `enchantments.name`, `attack_moves.name`
- Referenced by: `npcs.equipped_weapon`, npc `holder`
