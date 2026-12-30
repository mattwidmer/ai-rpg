# Armor

Worn protection — one row per physical suit or piece. Position rules identical
to items. Field rules live in `schema_design.json`; this document covers armor
design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — plain functional name (a material + a slot, e.g. `<cloth chest armor>`). Duplicates numbered. |
| `description` | What it looks like — one or two concrete sentences. |
| `value` | INTEGER — gold. |
| `slot` | The armor slot it fits: `head` \| `chest` \| `shoulders` \| `arms` \| `hands` \| `legs` \| `feet`. |
| `damage_reduction` | INTEGER — % of incoming damage absorbed (same shape as the fortitude bracket: linear, capped). |
| `holder` | "npc_name" or "x,y" — same one-place rule as items. |
| `stat_bonuses` | JSON object `{stat: bonus}` written by enchanting in play; `{}` = none. |
| `enchanted` | 0\|1 — set in play; 0 at generation. |

## Design rules

- **One slot per piece.** Each armor row fits exactly one of the seven slots.
  A "chest" piece goes in `armor_chest`; a "feet" piece in `armor_feet`. The
  engine reads `slot` to know which column it fills.
- **damage_reduction is a percentage, modest.** 0–20% for light gear (a tunic,
  reed mail), up to ~40% for heavy plate. It stacks with the wearer's
  fortitude in the engine's reduction math (capped so no one is invulnerable).
  Keep numbers honest — a plain cloth chest piece at 8% is good for cloth.
- **The holder rule is absolute** (see items.md).
- **Generated unenchanted.** `stat_bonuses` `{}`, `enchanted` 0.

## The seven slots

`head`, `chest`, `shoulders`, `arms`, `hands`, `legs`, `feet` — these map to
the player's/NPC's `armor_head` … `armor_feet` columns. An NPC wearing a full
set has all seven filled; a lightly-dressed civilian may wear one or two.

## Runtime notes

- `equip_to` / `unequip_from` move armor between a holder and the matching
  `armor_<slot>` column; the engine checks the holder and the slot.
- Armor reduction feeds the engine's damage math on both melee and spells
  (spell_reduction is separate — armor does not absorb spell damage beyond its
  reduction share).
- On an NPC's death, worn armor transfers to the killer.

## Common mistakes

- **slot not one of the seven** — only head/chest/shoulders/arms/hands/legs/feet.
- **damage_reduction out of range** — keep it a sane percentage (0–40).
- **holder that is not a real NPC or cell** — verify every holder.
- **Pre-set stat_bonuses** — generation writes `{}`.
