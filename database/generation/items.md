# Items

Made/usable things: tools, treasure, jewelry, clothing. Generated
unenchanted — enchanting writes onto the row in play; the pre-enchantment row
is preserved in `item_backups`. Field rules live in `schema_design.json`; this
document covers item design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — plain functional name (`<a navigation tool>`, `<a coin container>`). Duplicates numbered (`<a plain blade> 1`, `<a plain blade> 2`). |
| `description` | What it looks like — one or two concrete sentences. |
| `value` | INTEGER — gold. The trade price base; charisma adjusts it at sale time. |
| `slot` | Jewelry slot: `necklace` \| `ring` \| `bracelet` \| `face`; NULL for non-jewelry. |
| `holder` | "npc_name" or "x,y" — in exactly ONE person's keeping OR on the ground in ONE cell. Never both, never nowhere. |
| `stat_bonuses` | JSON object `{stat: bonus}` written by enchanting in play; `{}` = none at generation. |
| `enchanted` | 0\|1 — set to 1 when an enchantment is written onto this row in play; 0 at generation. |

## Design rules

- **The holder rule is absolute.** Every holdable row (items, weapons, armor,
  crafting_materials) has exactly one holder: an NPC name or a cell coordinate.
  At generation, place every item on a real NPC or a real cell floor. An item
  with holder NULL or a nonsense holder is unreachable.
- **Plain names, numbered duplicates.** a plain container name, not "Vial of Unseen
  Sorrows". Two of the same thing are `<a coin container>` and `<a coin container> 2` —
  the engine numbers duplicates, generation should too.
- **value drives the economy.** It is the gold the item is worth; trade prices
  scale from it (charisma discounts up to 50%). Keep values proportional to
  usefulness — a trinket 10–30, a good tool 30–60, a prized object 100+.
- **slot only for jewelry.** A ring, necklace, bracelet, or face piece carries
  its slot; everything else (tools, tonics, purses, keys) is NULL. The engine
  reads `slot` to know which equip column an item fills.
- **Generated unenchanted.** `stat_bonuses` is `{}` and `enchanted` is 0.
  Enchantment is a play-time event (the ENCHANT pathway), not generation.

## Jewelry slots

`necklace`, `ring`, `bracelet`, `face` — these four map to the player's/NPC's
matching columns. A jewelry item's `slot` must be one of these four; the
engine's `equip_to` places it in the matching column.

## Runtime notes

- Pick-up/drop/use/equip all resolve against `holder`. The ITEM pathway moves
  rows between holders; the engine validates the current holder before moving.
- Quest retrieve/deliver steps fact-check against holder — "bring back X" is
  refused until X is in the player's keeping; "deliver X" is refused until X
  has changed hands.
- Enchanting overwrites the row and preserves the old one in `item_backups`
  (engine-only, never generated). Renaming during enchant keeps equipment
  references pointing at the new name.

## Common mistakes

- **holder that is not a real NPC or cell** — verify every holder resolves.
- **value out of proportion** — a 5-gold item that is clearly a treasure.
- **slot on a non-jewelry item** — only the four jewelry slots are valid.
- **Pre-enchanted rows** — generation writes `{}` / 0; enchantment is play-time.
