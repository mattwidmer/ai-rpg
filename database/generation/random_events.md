# Random Events

Mundane everyday flavor with zero consequence: a small scene that fires in a
cell and changes nothing permanent. Field rules live in
`schema_design.json`; this document covers event design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — the event's plain name (`<a flock scene>`, `<a meadow sound>`, `<a fish leap>`). Names the scene, not a mood. |
| `description` | A COMPLETE small scene — who's involved, what happens, how it ends harmlessly. One or two sentences that the DM can place verbatim into a turn. |
| `cell` | "x,y" — the cell where this event can fire. |

## Design rules

- **Zero consequence in the rows.** No loot, no damage, no state change, no quest
  link — the event touches no table. If it changes anything the player can keep,
  it is not a random event. A LASTING TRACE IS ALLOWED: the aftermath (a
  trampled patch, damp tracks, a crooked stake) may live in the story and be
  played in later narration, but it is never a row, an item, or a stat.
- **A complete scene, not a fragment.** "Two named critters lock horns over the
  half-buried bone — snapping, huffing, circling each other until the badger
  cub decides the bone is not worth it and lumbers off." Who, what, resolution.
- **Named entities only from the cell.** An event that names critters or people only makes sense in the cell those rows live in — the `cell` column
  and the named entities must agree. Generic events (a wind, a bird) need no
  names.
- **Harmless endings.** Every event resolves with nothing lost: the quarrel
  ends, the fish slips away, the wren darts off. Tension is allowed; payoff in
  the rows is always nil — a trace in the story is the most an event may leave.
- **Cell-specific flavor.** An event for a market cell involves stalls and
  passersby; for a water cell, fish and herons. Read the cell's terrain and
  entities before writing.

## Runtime notes

- **The engine fires these rows.** On a calm turn (no combat, no staged
  speech, no move) the engine rolls an 8% chance per calm turn and hands the
  fired event to the writer, who weaves it into the narration. Each event
  rests for 12 turns after firing, keyed per cell, so the same scene never
  repeats back-to-back. Write them as if they will fire — they do.
- Events that DO involve a named creature's behavior should match that
  creature's description and idle_state — a slime does not leap like a trout.

## Common mistakes

- **Consequence creep** — an event that gives an item, wounds anyone, or
  advances a quest belongs elsewhere.
- **Fragment scenes** — "birds circle overhead" with no who/what/end is not
  placeable prose.
- **Cell mismatch** — an event naming cell-A entities filed under cell-B.
