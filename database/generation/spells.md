# spells

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Magic Arrow", "Levitate" |
| description | TEXT | 1) what it looks like when cast, 2) how it looks as it exists, 3) how it fades/settles; notes on target materials/entities |
| damage | INTEGER | attack spells only: 1–100 (most 1–15, competent 16–40, expert 40–80, legendary 80+); NULL for utility |
| mp_cost | INTEGER | most 0–20, mid 20–60, expert 60–100, legendary 100+ |

## Generation Rules

- ~20 rows total.
- Mix utility and attack. Attack: `damage` set. Utility: `damage: null`.
- `description`: three beats — cast, exists, fades. Plus target notes ("fails on stone and iron").
- One legendary row (80+ damage) maximum.

## Cross-References

- Referenced by: `npcs.spells_known`
