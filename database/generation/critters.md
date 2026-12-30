# Critters

Small animals. They stay in their cell, have no combat columns, and can be
tamed into companions. Field rules live in `schema_design.json`; this
document covers critter design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — descriptive: a kind-name for a generic animal, or a compendium name for a named one (see `COMPENDIUM.md`). Plain, functional; named critters get proper names, generic ones get kind names. |
| `description` | Look + how it behaves around the player. One or two sentences: what it is and what it does. |
| `cell` | "x,y" — the cell this critter lives in. |
| `location_in_cell` | A zone name from the cell's layout — never an exact pin. |
| `tameable` | 0\|1 — can this critter be tamed at all? |
| `tame_requirements` | Prose — what food or technique, found in the cell, is needed to tame it. NULL if not tameable. This is the DM's judging material for the TAME pathway; the Set 3 gate reads it. |
| `tamed` | 0\|1 — set to 1 when claimed as a companion. This is the UNLOCK record: a tamed critter stays unlocked forever. Generation writes 0 (or 1 for a critter that starts claimed — rare). |
| `active` | 0\|1 — 1 = this pet travels with the player NOW. Only one pet is active at a time; the player switches with `/pet`. Taming sets it to 1 (the new pet is the one that follows). Generation writes 0. |

## Design rules

- **No combat.** Critters have no HP, no moves, no drops. They are animals,
  not fights. (The engine never lets the player catch or harm them — they
  always escape.)
- **tame_requirements is the contract.** It names what the player must DO or
  BRING, and it must be obtainable in the cell or nearby: "feed it
  dreamthistle seed", "wait until it trusts you by the stream". If the
  requirement names something the player cannot get, the critter is
  untameable in practice.
- **Behavior is the description's job.** "A russet fox kit with one white
  tail-tip; it barks at the other critter from behind its front paws" tells the writer
  how to stage it. "Friendly" tells nothing.
- **The ACTIVE pet follows the player.** A tamed critter with `active=1` moves
  cells with the player automatically; its `location_in_cell` becomes the
  player's zone on taming. Tamed-but-inactive pets stay where they are — they
  are unlocked, not lost. Generation writes `active=0`; play sets it.
- **Wild is the default.** `tamed=0` at generation unless the critter is
  deliberately a claimed animal (a pack-beast, a barn cat).

## Runtime notes

- Tame steps fact-check against `tamed`: a step that says "tame X" or "win
  its trust" is refused while X is still wild. The engine will not mark a tame
  step done on an untamed critter.
- The TAME pathway's Set 3 gate (`tame.reqs`) asks whether the player has what
  the requirements ask for — the judge reads `tame_requirements` from the
  scene.
- Tamed status is permanent; there is no release mechanic. Switching the
  active pet (`/pet`) is not a release — the resting pet keeps its row and
  its home cell, and can be called back at any time.
- **One pet travels at a time.** The player may unlock as many pets as he
  tames, but only one is `active`. Design tameable critters as individually
  worth unlocking — the reward is the choice, not a single upgrade.

## Common mistakes

- **Requirements the player cannot meet** — verify the food/technique exists
  as a plant, item, or action in reach.
- **Combat stats on critters** — there are none; a "fighting" critter is a
  monster.
- **tamed=1 at generation without reason** — a tamed critter starts as a
  companion with no quest to earn it.
- **active=1 at generation** — only play sets the traveling pet; generation
  leaves every critter at home.
