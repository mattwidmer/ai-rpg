# Puzzles

Stationary mechanisms the player works with their own methods — a chest atop a
spire, three hollows cut in a slab, a locked door with no keyhole in sight.
A puzzle lives in the `puzzles` table, outside the quest tables; a quest step
can be built on one, but a puzzle does not need a quest to exist.

Field-level rules live in `schema_design.json` (the locked standard) and
`schema.sql`; this document covers the design.

## The contract in one paragraph

The player attempts a solution in free-form input. The DM route judges the
attempt (Set 1 routes it to the PUZZLE pathway, Set 2 records the method, Set
3's judge rules whether it works — fully, partially, or not at all). The
engine owns the bookkeeping: `solved` flips to 1 only on a judged solve, and
partial progress persists in `progress` across turns. Nothing is per-puzzle
code: the judge reads the puzzle's `description` and rules against what the
mechanism IS and what the player plausibly has. A creative, invented method
counts when it works within the fiction.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — plain, functional (world style guide): "Three Hollows", "Stone Door Mechanism". Never a riddle-name. |
| `description` | The fiction the judge rules against. Vague about the ANSWER, concrete about the PARTS: material, weight, moving parts, what each part holds or shows. 1–4 sentences (world style guide). Never state or hint the solution outright. |
| `cell` | "x,y" — where the mechanism sits. The player must be able to reach it: place it on a path the quest or exploration actually walks. |
| `location_in_cell` | A zone name from the cell's layout — where in the cell it stands. |
| `solved` | 0\|1 — engine-set only, when an attempt is judged to solve it. Generation writes 0. |
| `progress` | JSON array of worked-so-far strings ("first hollow (ash) cleared"). Engine-written for multi-part mechanisms; `[]` at generation. Partial progress persists across turns, so a player can solve a three-part mechanism over three visits. |

## Designing a puzzle

**Parts must be interactable with what a player plausibly has.** Every part
of the mechanism should answer to something the player can bring or do: a
spell they know (Spark for ash, water for moss), an item in the world, force,
climbing, an animal, fire, light. If a part requires something the player
cannot obtain, the puzzle is unsolvable — check the player's kit and the
cell's items/plants/monsters before writing it.

**Vague about the answer, concrete about the parts.** The description names
what each part IS and SHOWS ("a drift of cold ash", "moss that stays damp
even in dry weeks", "cracks that catch the light wrong") but never what the
answer is. The judge infers the mapping from the fiction; the player infers
it from observation. A description that explains the solution is a broken
puzzle.

**No single intended solution.** The judge accepts ANY method that plausibly
works in the fiction — the listed parts are the obvious route, not the only
route. Write descriptions with enough material (weight, height, texture,
residue) that several approaches are conceivable. Never write "the correct
solution is X" anywhere.

**Multi-part mechanisms need distinct, observable parts.** Each part gets its
own concrete detail so partial progress is legible to the player ("Two down,"
says the keeper). Parts that look identical cannot be tracked separately.

**Hints are the player's to ask for.** The DM never volunteers one. Only when
the player plainly says they cannot solve it and cannot see any other way
does the DM nudge — toward a property of the mechanism, never the answer.
Do not write hint text into the description; the hint comes from the DM's
judgment of the same description.

## Binding a puzzle to a quest step (optional)

A puzzle step is a `quest_steps` row whose description:

1. contains the word **"puzzle"** (this is what marks the step as a puzzle
   step — the engine looks for it), and
2. names the puzzle **exactly** as it appears in `puzzles.name` (the binding
   is a name match in the step's prose), and
3. sits in the puzzle's `cell` (the player must be standing at the mechanism).

When those hold, the engine completes the step in the same beat as the solve
— the puzzle's pass condition IS the step's pass condition. A puzzle step
cannot be marked done before the puzzle is solved (same no-done-early
discipline as kill steps), and a step that says "puzzle" but names no puzzle
in the player's cell is refused outright.

A puzzle with no quest step still works: it is a discoverable object, and
solving it flips `solved` with nothing else attached.

## Runtime routing (what the judge sees)

- **Set 1** — the PUZZLE worksheet question routes mechanism-work to the
  `puzzle` entity key. A spell aimed at a mechanism is the puzzle attempt,
  not a cast; an attack on a mechanism is not combat.
- **Set 2** — records the player's method: `solution` (what they actually
  do, with what), `creative` (true when the method is not among the obvious
  ones), `why` (one line: why it plausibly works in the fiction).
- **Set 3** — the judge: `puzzle.solved` gate (passed=true ONLY when the
  whole mechanism yields now, given what is already worked) plus
  `puzzle.part` value (which part this attempt advances, for a partial).
  A reply missing the gate is re-asked once, never silently skipped.
- **Engine** — `attempt_puzzle` takes the verdict: `solved` flips the flag;
  `partial` appends the part to `progress`; anything else is a plain refusal
  beat. `SOLVED` is a player-facing notice.

## Reference example

`database/batches/08_puzzle.json` — "The Slab at the Old Tree": Bram the
glade-keeper, the Three Hollows puzzle (ash / moss / fractal cracks in a
fallen slab), a talk step then a puzzle step. The batch shape (`npcs`,
`puzzles`, `quests`, `quest_steps` keys) is the insert convention.

## Common mistakes

- **Giving the answer away** — "the hollows must be filled with fire, water,
  and light" in the description. State what each part shows, never the mapping.
- **Unsolvables** — a part that needs an item, spell, or creature the player
  cannot reach. Verify against the player's kit and the cell's contents.
- **Step prose that misses the binding** — a puzzle step must contain "puzzle"
  and the exact puzzle name; "work the slab" alone does not bind.
- **Puzzle and step in different cells** — the step's `cell` must equal the
  puzzle's `cell`, or the completion is refused.
- **Identical parts** — three hollows that all look the same cannot track
  partial progress; give each part its own observable detail.
- **Riddle-names** — "The Gate of Three Sorrows" violates the plain-names
  style rule. Name the mechanism, not the mystery.
