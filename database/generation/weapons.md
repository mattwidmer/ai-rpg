# Weapons

Delivery tools. A weapon's own embedded moves carry its damage; an enchantment
adds `enchantment_damage` and stat bonuses in play. Generated unenchanted.
Field rules live in `schema_design.json`; this document covers weapon design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — plain functional name (`<a worn blade>`, `<a named blade>`). Duplicates numbered. |
| `description` | What it looks like — one or two concrete sentences. |
| `value` | INTEGER — gold. |
| `attack_moves` | JSON array of embedded move objects `{name, description, damage}` — the moves a wielder has. This is the weapon's damage source. |
| `holder` | "npc_name" or "x,y" — same one-place rule as items. |
| `enchantment_damage` | Integer damage bonus an enchantment adds in play; NULL at generation. |
| `stat_bonuses` | JSON object `{stat: bonus}` written by enchanting in play; `{}` = none. |
| `enchanted` | 0\|1 — set in play; 0 at generation. |

## Design rules

- **Damage lives in attack_moves.** A weapon has no single "damage" number —
  it has one or more moves, each with its own `damage`. A fighter's weapon
  carries two moves; a plain blade one or two. Damage is raw per-hit before
  the wielder's strength multiplier.
- **Move damage scales with the weapon's tier.** A worn shortsword's moves run
  4–8; a good blade 8–14; a legendary weapon higher. Keep moves a fraction of
  the monsters they fight (a 40-HP slime should not one-shot from a 30-damage
  move).
- **Moves are named and described.** `{name, description, damage}` — the name
  is what combat routes on ("overhead swing", "stab"); the description is
  flavor the writer can use. Every move needs a name; description is optional
  but recommended.
- **The holder rule is absolute** (see items.md). At generation, every weapon
  sits on a real NPC or a real cell floor.
- **Generated unenchanted.** `enchantment_damage` NULL, `stat_bonuses` `{}`,
  `enchanted` 0.

## Equipment

`npcs.equipped_weapon` points at a weapon's name. A wielder gains the weapon's
moves as additional combat options on top of their own — the engine merges
them. An NPC with `equipped_weapon` set should have moves that match it.

## Runtime notes

- Combat validates the move/spell name against the attacker's known moves
  (own moves + equipped weapon's moves + known spells). A named-but-unknown
  move is refused, not defaulted to a free swing.
- `equip_to` / `unequip_from` move weapons between a holder and the
  `equipped_weapon` slot; the engine checks the holder before equipping.
- On an NPC's death, everything they carry or wear (including the equipped
  weapon) transfers to the killer.

## Common mistakes

- **A weapon with no moves** — it cannot be used in combat; give it at least
  one.
- **Move damage that outpaces target HP** — keep moves proportional.
- **holder that is not a real NPC or cell** — verify every holder.
- **Pre-set enchantment_damage** — generation writes NULL.
