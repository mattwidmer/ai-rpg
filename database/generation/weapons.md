# weapons

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | |
| description | TEXT | 1–2 sentences, material and wear |
| value | INTEGER | gold; common 10–40, fine 50–150, legendary 300+ |
| attack_moves | TEXT (JSON array of objects) | embedded moves `{name, description, damage}` — the moves a wielder would have (see `attack_moves.md`) |
| holder | TEXT | "npc_name" or "x,y" — one place only |
| enchantment_damage | INTEGER \| NULL | damage bonus an enchantment adds in play; NULL at generation |
| stat_bonuses | TEXT (JSON object) | `{}` at generation; written by enchanting in play |
| enchanted | INTEGER | 0 at generation; set to 1 when enchanted in play |

## Generation Rules

- ~80 rows total.
- Stock for forge shops + carried by fighters.
- `attack_moves`: embedded move objects; a plain club lists basic moves.
- `enchantment_damage` / `stat_bonuses` / `enchanted`: leave at generation defaults (NULL / `{}` / 0) — enchanting happens in play, never at generation time.
- `holder`: shopkeepers (stock), npcs (carried), or `"x,y"` floor loot in fitting cells (a dungeon's fallen guard).
- If an npc has this weapon as `equipped_weapon`, the `holder` must be that npc's name.

## Cross-References

- References: nothing by name — attack moves are embedded on the row; enchanting happens in play
- Referenced by: `npcs.equipped_weapon`, npc `holder`
