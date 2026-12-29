# NPC Races

The peoples of the world. One row per race; every member of the race is
written from its description. Field rules live in `schema_design.json`; this
document covers race design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — the race's plain plural name: "Humans", "Elves", "Snow-Golems", "Birdmen". No articles, no titles. |
| `description` | What they look like + how they live and behave. This is the ONLY field — every individual NPC of the race inherits from it, so it must carry the race's whole identity in a few sentences. |

## Design rules

- **The description is the whole race.** It answers: what do they look like
  (bodies, bearing, gear), how do they live (settlement, work, food), and how
  do they behave (temperament, speech, values). A few sentences, concrete —
  the world theme's plain-style rules apply in full.
- **Behavior is tendency, not destiny.** "Courtly and courteous, slow to
  anger" is a tendency an individual can violate; "all elves are X" is a
  species. Write tendencies the DM can bend per-character.
- **No stat bonuses yet.** The schema defers racial stat modifiers until
  they are specced — do not write numbers into descriptions ("Snow-Golems get
  +2 vitality") and do not expect the engine to read any.
- **Races cross region lines.** A race is not one region's property; the same
  race appears in several regions with different local flavors. The region
  row (`regions.ruling_race`) says who holds power WHERE; the race row says
  what the people ARE.
- **Eight exist; keep them distinct.** If two race descriptions could be
  swapped without noticing, one of them is wrong.

## Reference

Existing rows: Humans, Elves, Snow-Golems, Birdmen, Dwarves, Frogmen,
Lizardmen, Fishmen — see
`SELECT name, description FROM npc_races` in the live DB for the established
voices before adding one.

## Common mistakes

- **Description as trait list** — prose, not a stat sheet. "Winged, perch-born
  people whose rank is measured in nest height" beats "Agility +2, proud".
- **Race = culture = region** — a race's behavior travels with it; only the
  region row localizes it.
- **Inventing stats** — none are read by the engine; stat talk belongs in
  `npcs.md` individual rows, and even there only within the 1-10 ranges.

Forgeborn, Mushroom Men, Scarabs, and Beastmen are removed. Wizards
is a role, not a race. Names are generated for all but Snow-Golems.
