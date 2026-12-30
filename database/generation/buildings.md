# Buildings

Enterable structures. Field rules live in `schema_design.json`; this document
covers building design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — plain functional name (what it is, e.g. `<a named general store>`). The name says what it is. |
| `description` | What it looks like FROM OUTSIDE — one or two concrete sentences. |
| `interior` | What you see/experience WHEN YOU'RE INSIDE: room names, layout, who works there. One or two sentences. |
| `cell` | "x,y" — the cell this building sits in. |
| `location_in_cell` | A zone name from the cell's layout — a static thing has one true spot. |
| `owner` | → `npcs.name` \| NULL — who owns/runs it. |

## Design rules

- **Outside and inside are different jobs.** `description` is the facade —
  what a stranger sees from the lane. `interior` is the payoff — what the room
  is, who is in it, what it is used for. Write both; a building with only an
  exterior is a wall.
- **owner links to a real NPC.** If a building has an owner, that NPC exists
  in `npcs` and is usually stationed inside it (`location_in_cell` matches the
  building's zone). A shop's owner is its shopkeeper.
- **location_in_cell is a zone, not an address.** Use a zone name from the
  cell's layout (`<a chart zone>`), never a street address or a pin.
- **Plain names.** a plain store name, not "The Gilded Coffer of Whimsies". The
  building is named for what it is.

## Runtime notes

- The BUILDING pathway routes enter/leave; the Set 3 gate (`building.open`)
  asks whether the building is open and accessible right now.
- `building_entry` is staging — it reports the player is entering/leaving;
  the interior is narrated from the `interior` field and the owner's presence.
- A shop's stock is items/weapons/armor held by the owner NPC's name — the
  ITEM Holders scene section shows them.

## Common mistakes

- **owner pointing at a nonexistent NPC** — verify every owner.
- **interior that restates the exterior** — the interior must show something
  new (the room, the worker, the goods).
- **location_in_cell not a chart zone** — use a zone from the cell's layout.
