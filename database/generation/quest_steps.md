# Quest Steps

Ordered steps of a quest; integer-id keyed. The DM judges each step's
completion and marks it complete; step rewards pay on completion, the quest's
main reward pays when the final step completes. Field rules live in
`schema_design.json`; this document covers step design. Read `quests.md`
alongside.

## Columns

| Column | Rules |
|--------|-------|
| `id` | INTEGER PK AUTOINCREMENT — surrogate id for the step. Generation does not set this. |
| `quest_id` | → `quests.id` — the quest this step belongs to (resolved in code, no FK). |
| `step` | Step index within the quest (1, 2, 3...); UNIQUE with quest_id. |
| `is_final` | 0\|1 — 1 marks the LAST step (exactly one per quest; guarded by a unique index). |
| `description` | What this step is and how to pass it (prose; DM judges completion). |
| `cell` | "x,y" — the cell where this step takes place (nullable). |
| `reward` | JSON array of typed minor-reward entries; NULL or [] if none (most steps). |
| `punishment` | JSON array of typed minor-punishment entries; NULL or [] if none. |
| `completed` | 0\|1 — DM/engine marks complete; triggers payout of this step's reward. Generation writes 0. |

## Design rules

- **Exactly one final step per quest.** `is_final=1` on the last step, 0 on
  all others. The engine pays the quest's main reward when the final step
  (and all steps) complete. A quest with zero or multiple final steps is a
  bug (the unique index blocks multiple).
- **Steps are ordered and gated.** The engine derives the active step as the
  lowest-numbered incomplete one; a later step is locked until the earlier
  ones are done. Write steps so each follows naturally from the last.
- **description states the task AND how to pass it.** The DM judges completion
  from this prose plus the scene. Be concrete about the goal ("Kill Grull in
  the sunken mill") so the judge and the fact-check agree.
- **cell is where the step happens.** The player must be in this cell for the
  step to complete (the engine checks). A puzzle step's cell must equal the
  puzzle's cell. Nullable for steps that happen "wherever" (rare).
- **reward/punishment are usually empty.** Most steps carry no minor reward;
  the quest's main reward pays at the end. Give a step a minor reward only
  when the step itself deserves a payout mid-quest.

## Step types and their fact-checks

The engine fact-checks certain step types against the DB — a step whose facts
do not hold is refused no matter what the DM claims. Detection is verb-family
+ exact entity names, so content just needs clear verbs and exact names:

- **KILL/SLAY/DEFEAT** — the named target must be dead or gone (current_hp 0
  or absent) in the step's cell. A living target refuses the step.
- **CAPTURE/CATCH/SEIZE (alive)** — a tamed critter is claimed (tamed=1); a
  dead target cannot be captured; an NPC has no custody field, so "taken
  alive" stays DM-judged (the engine only refuses a dead target).
- **ESCORT/GUIDE** — the escorted NPC must be alive and present with the
  player at the destination.
- **RETRIEVE/BRING BACK/COLLECT** — the named item must be in the player's
  keeping (holder = player).
- **DELIVER/HAND OVER/RETURN** — the named item must have changed hands (held
  by an NPC, not the player).
- **TALK/REPORT** — the giver must be present and actually addressed this
  turn (the player's words must name the giver).
- **EXPLORE/FIND** — DM-judged; no DB fact.
- **PUZZLE** — the step's description must contain "puzzle" and name a real
  puzzle in the step's cell; the step completes only when that puzzle is
  solved (see puzzles.md).

Write step descriptions with the exact entity names and the verb family that
matches the fact-check you want.

## Reward / punishment format

Same typed-entry format as quests.md (gold/item/weapon/armor/spell/
crafting_material/prose). Step-level entries are usually NULL or [].

## Runtime notes

- `complete_quest_step` validates: player in the right cell, the step is the
  next incomplete one, the fact-check passes, then marks completed and pays.
- First progress on a not-yet-taken quest flips it to 'active'.
- A completed final step (with all others done) flips the quest to 'completed'
  and pays the main reward.

## Common mistakes

- **Zero or multiple final steps** — exactly one `is_final=1`.
- **Step descriptions that miss the fact-check verbs/names** — a kill step
  without the monster's exact name cannot be verified.
- **cell that the player cannot reach, or a puzzle step whose cell differs
  from the puzzle's** — the engine refuses completion.
- **Out-of-order steps** — a step that depends on a later one breaks the
  lowest-incomplete gating.
