# first_names — rules (updated, awaiting confirmation)

Proper first names for NPCs. One bin at a time: this is bin 1 of 29.

## Batch shape

- Generate 16 names at a time: 8 male and 8 female.
- Exactly 2 per group — 1 male and 1 female for each of:
  Humans, Elves, Wizards, Dwarves, Lizardfolk, Frogfolk, Merfolk,
  Birdmen.
- Every name is stored with its `sex` (`male` or `female`) and its
  `group`, so a name is never used for the wrong sex or group.
- Names are flavored for their group, but stay plain and human-scale;
  a group label is a naming style, not a new race — the 12 fixed
  races in `npc_races.md` still govern `npcs.race`.

## Shape

- Exactly one word, Title case, ASCII letters only.
- 3 to 14 letters. No hyphen, apostrophe, number, title, or compound.
- No trailing punctuation.

## Variety, not bans

- Common real-world first names are allowed. Repetition is the problem,
  not commonness: exact and case-insensitive duplicates are dropped.
- No "AI-sounding" fantasy markers: no names built from a small set of
  fantasy suffixes or alliterative invented-sounding patterns, and no
  name copied from a guideline example or a previous batch.
- Must not collide with the `surnames` bin (checked case-insensitively
  once that bin exists; checked against the DB in the meantime).
- Human-scale and plain, not heroic, royal, or legendary-sounding.

## Batching and dedupe

- Generate in batches of 16, JSON mode, through the shared `llm.py`.
- After each batch: validate every entry (shape, sex, group, and the
  1-male/1-female-per-group quota), drop invalid entries and
  duplicates (within the batch, against this bin, against other bins,
  and against first names already in the `npcs` table), keep the rest.
- Log how many were dropped and why; never silently retry a dropped
  name in the same batch.
- Stop at the bin target (500) or when `--count` is reached.
