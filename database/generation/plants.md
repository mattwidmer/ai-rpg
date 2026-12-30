# Plants

Growing things — the world's gathering system. Plants stay in their cell, yield
crafting materials when harvested, and regrow on a cooldown. Field rules live
in `schema_design.json`; this document covers plant design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — descriptive (`<a thistle>`, `<a glowing flower>`, `<a mint herb>`). The plant's real name, plain and botanical. |
| `description` | Look + what it does in the light. One or two sentences: what it looks like and its one characteristic behavior. |
| `cell` | "x,y" — the cell this plant grows in. |
| `location_in_cell` | A zone name from the cell's layout — a static thing has one true spot. |
| `harvest` | JSON array (ONE entry) of → `crafting_materials.name` — what picking/gathering it yields. |
| `cooldown` | Regrow time in turns — how long after harvest before it is ready again. |
| `current_cooldown` | Live counter; start at 0. |
| `harvest_ready` | 0\|1 — start at 1. |

## Design rules

- **One harvest entry.** The `harvest` array holds exactly one material name —
  a plant yields one thing. (Numbered duplicates of that material can exist as
  separate rows, but one plant row harvests one material.)
- **Harvest must exist.** The name in `harvest` must be a real
  `crafting_materials` row — the harvest handler skips dangling names, so a
  typo is a plant that yields nothing.
- **Cooldown is turns, and the world is turn-based.** A short cooldown (3–6)
  means a herb the player can revisit; a long one (20+) means a rare regrowth.
  `advance_time` decrements `current_cooldown` and flips `harvest_ready` when
  it reaches 0.
- **Description carries the characteristic.** "A soft thistle that does not prick; its seeds drift like slow snow when the wind stirs" — the look
  plus the one behavior that makes it this plant and not another.
- **Placement follows ecology.** Marsh plants by water, forest plants under
  trees, meadow herbs in open ground. Read the cell's terrain and zones.

## Runtime notes

- The HARVEST pathway's Set 3 gate (`harvest.reach`) asks whether the plant is
  in reach and safe to pick from where the player stands.
- On harvest, the material moves to the collector's holding and the plant goes
  on cooldown (`harvest_ready=0`, `current_cooldown=cooldown`).
- Retrieve/collect quest steps fact-check against the material's holder — a
  "gather X" step is refused until X is in the player's keeping.

## Common mistakes

- **harvest pointing at nothing** — verify every material name.
- **harvest_ready=0 at generation** — plants start ready; a ready-0 plant is
  unharvestable until time passes, which confuses first-time players.
- **Multiple harvest entries** — one material per plant row.
- **Plants with no material purpose** — if a plant yields nothing the game or
  a quest uses, it is decoration; that is allowed, but know it.
