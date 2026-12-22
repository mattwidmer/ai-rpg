# Item Backups

Engine-written: the pre-enchantment row of every item, preserved as JSON when
`enchant_item` overwrites an existing enchantment. ENGINE-ONLY — never
generated. Field rules live in `schema_design.json`; this document is a short
note, because nothing about this table is generated.

## Columns

| Column | Rules |
|--------|-------|
| `id` | INTEGER PK AUTOINCREMENT. |
| `ts` | ISO timestamp — when the backup was taken. |
| `item_table` | items \| weapons \| armor — which table the backed-up row came from. |
| `item_name` | The item's name at backup time. |
| `old_row` | JSON — the full pre-enchantment row. |
| `note` | Free text — e.g. who enchanted it, what was paid. |

## Rules

- **Never generated, never hand-edited.** `enchant_item` writes a backup
  before it overwrites a row, so the original is always recoverable.
- **One backup per enchantment event.** The first enchantment of an item
  backs it up with note "first enchantment"; an overwrite backs it up with
  note "enchantment overwrite".
- **The backup is the truth of the pre-enchantment state.** If an enchantment
  goes wrong or a player wants the original back, `old_row` holds it.

## Common mistakes

- **Generating rows here** — there is nothing to generate; the engine writes
  backups during play.
