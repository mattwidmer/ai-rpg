# crafting_materials

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | numbered on duplicates ("Warg Fang 1") |
| description | TEXT | what it is + where it comes from + what it's good for — one sentence |
| value | INTEGER | gold; 1–20 common, 50+ rare |
| effect | TEXT \| NULL | a property the material itself has ("the fang still weeps venom"); NULL most of the time |
| holder | TEXT | "npc_name" or "x,y" — one place only |
| stat_bonuses | TEXT (JSON object) | `{}` at generation; written by enchanting in play |
| enchanted | INTEGER | 0 at generation; set to 1 when enchanted in play |

## Generation Rules

- ~500 rows total (scales with ~900 cells).
- **Every material has exactly one source type:**
  - A specific monster drops it
  - A specific plant yields it when harvested
  - It is mined/ore (tied to a specific terrain feature)
  - (Critters never drop anything — they are display animals or tamable companions.)
- No standalone agricultural goods. No "wheat grain" or "cattle hide" as free-floating items.
- `description`: what it is + where it comes from + what it's good for — one sentence.
- `holder`: mostly `"x,y"` floor in the cells that yield them; some held by gatherers/merchants/shopkeepers.
- These must exist BEFORE any monster `drops` or plant `harvest` references them.

## Cross-References

- Referenced by: `monsters.drops`, `plants.harvest`
