# attack_moves (embedded — not a table)

Attack moves are **not a table**. There is no `attack_moves` table. Every combatant
and weapon carries its moves as a JSON array of embedded move objects on its own row:

```json
[{"name": "punch", "description": "A straight, honest blow to the jaw.", "damage": 5},
 {"name": "overhead swing", "description": "A wide, committed arc from above.", "damage": 8}]
```

## Move object

| Field | Type | Notes |
|-------|------|-------|
| name | string | the move ("backhand", "claw rake") |
| description | string | how the move looks in play — narratable, one line |
| damage | int | the value the move applies |

## Generation Rules

- Mix by tier:
  - Common humanoid moves ("backhand", "overhead swing", "shield bash") — damage 3–12
  - Specialty fighter moves ("two-handed cleave", "spin kick") — damage 15–25
  - Creature moves per species you populated ("claw rake", "venom spit", "bone spike") — scaled to creature tier
- `description`: one line, narratable. What it looks like in the moment of impact.
- Moves own all damage numbers. Weapons are delivery tools: a weapon's embedded moves
  carry its damage; an enchantment adds `enchantment_damage` on top.
- Counts: every npc gets 1 common move, fighters get 2; monsters get one or two whose
  damage matches their tier; weapons list the moves a wielder would have (a plain club
  lists basic moves).

## Where moves live

- `npcs.attack_moves` — embedded on the npc's row
- `monsters.attack_moves` — embedded on the monster's row
- `weapons.attack_moves` — embedded on the weapon's row

Never reference a move by name from another table — there is no moves table to
reference.
