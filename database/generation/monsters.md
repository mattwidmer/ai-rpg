# Monsters

Mob-like fantasy creatures. They stay in their cell, fight when engaged, and
drop materials on death. Field rules live in `schema_design.json`; this
document covers monster design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — descriptive (`<a tunnel-dwelling monster>`, `<a named brute>`, `<a ghoul>`). The name says what it is; plain, functional. |
| `description` | Look + how it moves/hunts. One or two sentences: what a stranger sees and what it does. |
| `cell` | "x,y" — the cell this monster lives in. Monsters never move cells on their own. |
| `location_in_cell` | A zone name from the cell's layout. Groups of the same kind share a zone so encounters stay independent. |
| `max_hp` | INTEGER — the monster's full health. |
| `current_hp` | Start at max_hp. |
| `attack_moves` | JSON array of embedded move objects `{name, description, damage}` — one or two moves. Damage is raw per-hit before any multiplier. |
| `drops` | JSON array of → `crafting_materials.name` — what the monster yields on death. The killer receives them. |
| `agility` | 1-10, default 4 — dodge and chase speed. |
| `gold` | Coin the creature carries; transfers to the killer on death. Most are 0. |

## Design rules

- **Damage comes from attack_moves, not a stat.** There is no strength column
  here — the move's `damage` number is the hit. One or two moves; a move with
  no description still works (description is optional flavor).
- **HP scales with threat.** A lone slime is 30–40; a named quest guardian
  runs 60–120; a dungeon boss exceeds that. Keep numbers round and modest —
  the engine's damage math (stats, dodge, armor) does the rest.
- **Drops must exist.** Every name in `drops` must be a real
  `crafting_materials` row — the death handler skips dangling names silently,
  which means a typo is a missing reward, not an error.
- **Monsters stay put.** They never change cells; place them where the
  encounter should happen. A monster in a cell the player never visits is
  decoration.
- **Agility default 4.** Only raise it for genuinely fast monsters; chase and
  dodge read it.

## Runtime notes

- Kill steps fact-check against `current_hp`: a step that says "kill X" is
  refused while X lives in the cell. The engine will not mark a kill step done
  on a living target — write kill steps with exact monster names.
- On death, drops move to the killer and `gold` transfers; the monster's
  `current_hp` stays at 0 (the row persists as a corpse fact).
- Monsters are attackable by name in combat; the engine validates the name
  against the cell's monsters.

## Common mistakes

- **Drops pointing at nothing** — verify every drop name against
  `crafting_materials`.
- **current_hp ≠ max_hp at generation** — they start equal.
- **Monsters placed in visited-free cells** — a monster the player can never
  meet is wasted content; place on paths quests and exploration actually walk.
- **Move damage that outpaces HP** — a 40-HP monster with a 30-damage move is
  a one-hit kill; keep moves a fraction of max_hp.
