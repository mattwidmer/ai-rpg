# Spells

One table for every spell. The true power lives in the description (the DM
references it whenever cast); `damage` is optional — NULL for non-attack
spells. Field rules live in `schema_design.json`; this document covers spell
design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — plain functional name ("Spark", "Mend", "Levitate"). The name says what it does. |
| `description` | Three parts: 1) what it looks like when cast, 2) how it looks as it exists, 3) how it fades out or settles in. Notes on target materials/entities. This is the DM's casting material — the fiction the CAST pathway narrates. |
| `damage` | Attack spells only: INTEGER 1-100. NULL for utility spells. Tiered (see below). |
| `heal` | Heal spells only: INTEGER — HP restored on cast (capped at the target's effective max). NULL for damage and utility spells. |
| `mp_cost` | INTEGER — deducted from current_mp to cast. Tiered (see below). |

## Tiers (the locked standard)

**Attack damage** (`damage`):
- cantrip: 1-15
- competent: 16-40
- expert: 40-80
- legendary: 80+

**MP cost** (`mp_cost`):
- most spells: 0-20
- mid: 20-60
- expert: 60-100
- legendary: 100+

Damage and cost rise together: a legendary 85-damage spell costs 100+ MP; a
cantrip 8-damage spell costs ~4. A spell's tier should be consistent across
both columns.

## Design rules

- **Exactly one of damage / heal / neither.** An attack spell has `damage`
  and NULL `heal`. A heal spell has `heal` and NULL `damage`. A utility spell
  has NULL for both. Never both damage and heal on one spell.
- **Utility is real magic, not filler.** A utility spell (Levitate, Light,
  Quagmire) has a description the DM can narrate and a place in the fiction —
  it is not "a spell that does nothing". Levitate lifts, Light illuminates,
  Quagmire bogs down.
- **heal is a flat HP amount.** Mend restores a fixed number of HP (capped at
  the target's max). It is not a percentage and not a formula.
- **mp_cost is the gate.** The engine refuses a cast when current_mp < cost
  (and refunds on a bad target). Cost must be payable by a reasonable caster —
  a 100-MP spell is legendary-tier and rare.
- **The description IS the spell.** There is no effect-code table; the DM
  reads the description and narrates accordingly. Write it so the effect is
  unambiguous from the fiction.

## Existing spells (the established ladder)

Attack: Spark 8/4, Frost Lash 16/10, Ember Burst 28/20, Stone Spear 42/35,
Wind Cutter 58/50, Ruin Ray 85/100. Utility: Mend (heal 30/12), Levitate 8,
Light 2, Quagmire 15, Enchant 15. The player's starter kit is Spark + Mend.
See `SELECT * FROM spells` for the live rows.

## Runtime notes

- The CAST pathway routes non-attack casts; COMBAT routes attack casts. A
  spell aimed at a puzzle/mechanism is the PUZZLE attempt, not a cast.
- Spell names are validated against the caster's `spells_known` (npcs table) —
  an unknown spell name is refused, not defaulted.
- Heal targets: the caster by default, or a named npc/monster; MP is refunded
  on a bad target name.
- Quest rewards can hand out spells (`{"type":"spell","name":...}`) — the
  reward adds the name to the recipient's `spells_known`.

## Common mistakes

- **damage and heal both set** — pick one, or neither (utility).
- **Cost/damage tier mismatch** — a 5-damage spell costing 80 MP, or an
  85-damage spell costing 5.
- **Utility spell with no describable effect** — if the DM cannot narrate what
  it does, it is not a spell.
- **spells_known pointing at nothing** — every name in an NPC's spells_known
  must be a real `spells.name`.
