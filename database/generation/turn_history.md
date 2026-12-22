# Turn History

One row per completed DM turn, written by the engine after each turn.
ENGINE-ONLY — the LLM reads it (the recent-turns block) but never writes it.
Field rules live in `schema_design.json`; this document is a short note,
because nothing about this table is generated.

## Columns

| Column | Rules |
|--------|-------|
| `id` | INTEGER PK AUTOINCREMENT — append anchor; row order IS story order. |
| `ts` | ISO timestamp. |
| `x`, `y` | Coordinate where the turn occurred. |
| `player_input` | The player's input, verbatim. |
| `narration` | The final narration, verbatim. |
| `notices` | JSON array of engine-derived notice strings shown to the player this turn; NULL on older turns. |

## Rules

- **Never generated, never hand-edited.** This table is written by
  `run_turn.py` after each finished turn. Generation does not touch it; play
  does.
- **The recent-turns block reads it.** The DM prompts show the last 5 turns
  verbatim (player input + narration pairs) so the narrator does not rehash.
- **One row per turn, always.** Input and narration are stored as a pair; the
  engine appends, never updates.

## Common mistakes

- **Generating rows here** — there is nothing to generate; the table fills
  itself during play.
- **Treating it as mutable state** — it is an append-only log.
