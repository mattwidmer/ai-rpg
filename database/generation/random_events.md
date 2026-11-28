# random_events

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Starling Flock" |
| description | TEXT | a complete small scene — who's involved, what happens, how it ends harmlessly |
| cell | TEXT | "x,y" — the cell where this event can fire |

## Generation Rules

- 1–3 per cell (~900–2700 rows total, scales with ~900 cells).
- **Mix of:** ambient background scenes (two merchants haggling, a dog chasing a cat across the square)
  AND lightly interactive moments (a stranger asks for directions, a child's hat blows into the player's arms,
  a bird lands on their shoulder). The player CAN engage but doesn't have to.
- `description`: a complete small scene. Reference real npcs/critters of that cell where it reads better.
- No rewards, no threats, no plot hooks, no quest triggers. Flavor and interaction only.
- **Narrative collision rule:** if the event's subject is currently the target of an active
  player interaction (talk, threaten, trade, attack, inspect), the event is suppressed this turn.
- Per-cell cooldown: once fired, the same event does not fire again in that cell for at least 10 turns.

## Cross-References

- References (in prose): `npcs.name`, `critters.name` of that cell
- Located by: `cell` field matching a specific cell's `"x,y"`
