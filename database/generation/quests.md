# Quests

Quest lines — integer-id keyed (the quest system breaks the name-key rule on
purpose). One row per quest; carries the giver, the main reward/punishment,
and lifecycle status. Field rules live in `schema_design.json`; this document
covers quest design. Read `quest_steps.md` alongside — a quest is only as
good as its steps.

## Columns

| Column | Rules |
|--------|-------|
| `id` | INTEGER PK AUTOINCREMENT — surrogate id. The quest system uses ids, not names. Generation does not set this. |
| `name` | TEXT NOT NULL UNIQUE — human-readable quest name (a label, not the key): a plain, evocative title. Plain, evocative, no articles-as-titles. |
| `description` | What the quest is about — 1-2 sentences of prose. |
| `source` | → `npcs.name` — who gives the quest and takes it on turn-in. MUST be a real NPC. |
| `reward` | JSON array of typed entries — the MAIN reward, paid when the final step completes. Always present (NOT NULL, default `[]`). |
| `punishment` | JSON array of typed entries — the MAIN punishment, applied when status = 'failed'. Always present. |
| `status` | available \| active \| completed \| failed — DM/engine-set lifecycle. Generation writes 'available'. |

## Reward / punishment format

A JSON array; each element is one entry; every entry has a `type`:

| `type` | Payload | Points at |
|--------|---------|-----------|
| `gold` | `{"type":"gold","amount":<int>}` | gold quantity |
| `item` | `{"type":"item","name":"<items.name>","qty":<int, opt, default 1>}` | `items` |
| `weapon` | `{"type":"weapon","name":"<weapons.name>","qty":<int, opt>}` | `weapons` |
| `armor` | `{"type":"armor","name":"<armor.name>","qty":<int, opt>}` | `armor` |
| `spell` | `{"type":"spell","name":"<spells.name>","qty":<int, opt>}` | `spells` (adds to spells_known) |
| `crafting_material` | `{"type":"crafting_material","name":"<crafting_materials.name>","qty":<int, opt>}` | `crafting_materials` (qty>1 makes numbered duplicates) |
| `prose` | `{"type":"prose","text":"<free text the DM narrates>"}` | nothing (narration only) |

Examples:
```jsonc
[{"type":"gold","amount":40}, {"type":"prose","text":"the giver's regard"}]
[{"type":"weapon","name":"<a named weapon>","qty":1}]
[{"type":"prose","text":"the village's gratitude"}]
```

## Design rules

- **source is the contract.** The quest giver gives it and takes it on
  turn-in. Every quest has exactly one source, and that NPC must exist. The
  giver's personality and role shape how the quest is offered and received.
- **reward and punishment are always present.** Even a quest with no material
  reward carries a prose entry (a regard, an invitation, a refusal). Never
  leave reward/punishment NULL or empty without reason — the schema defaults
  them to `[]`, but a quest should pay for its work.
- **status starts 'available'.** The engine moves it to 'active' on first
  progress, 'completed' on final step, 'failed' on abandonment/anger/timeout.
  Generation never writes anything but 'available'.
- **One quest, one line.** A quest is a single thread with ordered steps
  (see quest_steps.md). Do not bundle unrelated goals into one quest.
- **Punishment is a real consequence.** It applies when the quest fails — a
  lost relationship, a closed door, a marked outlaw. Write it so failure costs
  something, but stays within PG-13.

## Runtime notes

- The engine derives the active step as the lowest-numbered incomplete step;
  "all steps complete (including the final)" triggers the main reward and
  status='completed'.
- `complete_quest_step` pays the step's minor reward on each step and the
  quest's main reward on the final one, via `_pay_entries`.
- The giver learns the player is "their person" once the quest starts
  (marked known); NPCs named in a step become known too.
- Quest steps fact-check against the DB (kill/capture/escort/retrieve/deliver/
  talk/puzzle) — a step whose facts do not hold is refused.

## Common mistakes

- **source that is not a real NPC** — verify every giver exists.
- **reward referencing a nonexistent item/spell** — every typed entry must
  resolve; dangling references are skipped silently.
- **status written as anything but 'available'** at generation.
- **A quest with no steps** — a quest line requires at least one step, and
  exactly one final step (see quest_steps.md).
