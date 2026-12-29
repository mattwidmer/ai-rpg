# surnames — rules (confirmed)

Proper surnames for NPCs. Bin 2 of 29. Unisex: a surname fits either
sex, but stays flavored for its group.

## Batch shape

- Generate 16 names at a time: exactly 2 per group for each of:
  Humans, Elves, Wizards, Dwarves, Lizardfolk, Frogfolk, Merfolk,
  Birdmen. No sex field.
- Every name is stored with its `group`, so a surname is never used
  for the wrong group. `sorted.json` groups them as
  `{group: [names sorted]}`.

## Shape

- One word, two words separated by a single space, or two parts
  joined by a hyphen.
- Each part is Title case, ASCII letters only, 2 to 15 letters.
  Total letter count at most 24.
- No apostrophe, number, title, or trailing punctuation.

## Variety, not bans

- Common real-world surnames are allowed. Repetition is the problem,
  not commonness: exact and case-insensitive duplicates are dropped.
- Distinctive, fantasy-flavored surnames are welcome, especially for
  non-Human groups, as long as they are readable and pronounceable.
  No name copied from a guideline example or a previous batch.
- Must not collide with the `first_names` bin or with first/last
  names already in the `npcs` table (checked case-insensitively).

## Batching and dedupe

- Generate in batches of 16, JSON mode, through the shared `llm.py`.
- After each batch: validate every entry (shape and the 2-per-group
  quota), drop invalid entries and duplicates (within the batch,
  against this bin, against other bins, against `pruned.json`, and
  against first/last names in `npcs`), plus prefix variants of names already in this bin;
  keep the rest.
- Log how many were dropped and why; never silently retry a dropped
  name in the same batch.
- Stop at the bin target (500) or when `--count` is reached.
