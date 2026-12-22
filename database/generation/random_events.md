# Random Events

Mundane everyday flavor with zero consequence: a small scene that fires in a
cell and changes nothing permanent. Field rules live in
`schema_design.json`; this document covers event design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — the event's plain name: "Starling Flock", "Meadow Hum", "Trout Leap". Names the scene, not a mood. |
| `description` | A COMPLETE small scene — who's involved, what happens, how it ends harmlessly. One or two sentences that the DM can place verbatim into a turn. |
| `cell` | "x,y" — the cell where this event can fire. |

## Design rules

- **Zero consequence, always.** No loot, no damage, no state change, no quest
  link. If the event changes anything the player can keep, it is not a random
  event — it is a scene, a quest, or a monster.
- **A complete scene, not a fragment.** "Sorrel and Pebble lock horns over the
  half-buried bone — snapping, huffing, circling each other until the badger
  cub decides the bone is not worth it and lumbers off." Who, what, resolution.
- **Named entities only from the cell.** An event that names Sorrel, Pebble,
  or Pell only makes sense in the cell those rows live in — the `cell` column
  and the named entities must agree. Generic events (a wind, a bird) need no
  names.
- **Harmless endings.** Every event resolves with nothing lost: the quarrel
  ends, the fish slips away, the wren darts off. Tension is allowed; payoff is
  always nil.
- **Cell-specific flavor.** An event for a market cell involves stalls and
  passersby; for a water cell, fish and herons. Read the cell's terrain and
  entities before writing.

## Runtime notes

- **Currently a flavor catalog with no runtime consumer.** The schema notes
  odds and cooldown are engine-handled, but no engine code fires these rows
  yet — they exist as reviewed, ready material for the ambient system. Write
  them as if they will fire; the DM may also draw on them by hand.
- Events that DO involve a named creature's behavior should match that
  creature's description and idle_state — a slime does not leap like a trout.

## Common mistakes

- **Consequence creep** — an event that gives an item, wounds anyone, or
  advances a quest belongs elsewhere.
- **Fragment scenes** — "birds circle overhead" with no who/what/end is not
  placeable prose.
- **Cell mismatch** — an event naming cell-A entities filed under cell-B.
