# attack_moves

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | the move ("backhand", "claw rake") |
| description | TEXT | how the move looks in play — narratable, goes in combat context |
| damage | INTEGER | the value the move applies |

## Generation Rules

- ~40 rows total.
- Mix:
  - Common humanoid moves ("backhand", "overhead swing", "shield bash") — damage 3–12
  - Specialty fighter moves ("two-handed cleave", "spin kick") — damage 15–25
  - Creature moves per species you populated ("claw rake", "venom spit", "bone spike") — scaled to creature tier
- `description`: one line, narratable. What it looks like in the moment of impact.
- All damage numbers live here. Weapons add none; moves own the damage.

## Cross-References

- Referenced by: `npcs.attack_moves`, `monsters.attack_moves`, `weapons.attack_moves`
