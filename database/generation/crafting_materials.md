# Crafting Materials

Raw parts the world yields: monster drops, plant harvests, critter catches.
They feed crafting. Position rules identical to items. Field rules live in
`schema_design.json`; this document covers material design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — descriptive, often lowercase-plain ("slime core", "glowpollen", "dreamthistle seed"). Duplicates numbered ("Warg Fang 1"). |
| `description` | What it is, where it came from, what it's good for. One or two sentences. |
| `value` | INTEGER — gold. |
| `effect` | Optional \| NULL — a property the material itself has (prose, e.g. "chewed before sleep, grants a night of sweet and healing dreams"). |
| `holder` | "npc_name" or "x,y" — same one-place rule as items. |
| `stat_bonuses` | JSON object `{stat: bonus}` written by enchanting in play; `{}` = none. |
| `enchanted` | 0\|1 — set in play; 0 at generation. |

## Design rules

- **Every material has a source.** A `crafting_materials` row exists because
  something yields it: a monster's `drops`, a plant's `harvest`, or a critter.
  Write the material and its source together — a drop with no monster, or a
  harvest with no plant, is a dangling reference.
- **description says what it's for.** "Fine golden pollen from glowblossom;
  stays warm to the touch for hours" — what it is, where it comes from, and
  its one practical property. This is the crafter's and the writer's material.
- **effect is optional prose, not mechanics.** A material's `effect` is a
  flavor property the DM can narrate; there is no engine hook that reads it
  automatically. NULL is fine for inert materials.
- **value scales with rarity.** Common drops (slime core) 3–8; quest-specific
  or rare materials (dreamthistle seed) 10+.
- **The holder rule is absolute** (see items.md). At generation, materials sit
  on a real NPC, a real cell floor, or nowhere yet (a drop that has not been
  collected) — but a generated material that a quest needs must have a holder.

## Naming

Materials are named for what they are, plainly: "slime core", "meadowmint
leaf", "cloverbloom petal", "Bone Shard". The engine numbers duplicates
("Slime Core 2") when a payout hands out more than one of a named material.

## Runtime notes

- Monster `drops` and plant `harvest` arrays point here by name — every entry
  must resolve to a real material row or the drop/harvest is silently skipped.
- On a monster's death, its drops move to the killer's holding.
- Quest retrieve steps fact-check against holder — "collect X" is refused
  until X is in the player's keeping.
- `_pay_entries` can hand out materials as quest rewards (qty>1 creates
  numbered duplicates).

## Common mistakes

- **Material with no source** — every material should trace to a drop, harvest,
  or critter.
- **Dangling references** — monster/plant arrays pointing at names that do not
  exist here.
- **effect as a stat** — effect is prose; numbers belong in `value` or
  `stat_bonuses`.
