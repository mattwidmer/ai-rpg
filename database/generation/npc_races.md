# npc_races

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Elves", "Snow-Golems", "Birdmen" |
| description | TEXT | look + how they live and behave — every member is written from this field |

## Generation Rules

- 12 rows total: 8 ruling + 4 scattered (Beastmen, Mushroom Men, Scarabs, Forgeborn).
- `description`: 2–4 sentences, concrete. Look + culture + temperament. Include a cultural tell or quirk.
- Make the ten races genuinely distinct in build, culture, and temperament so their regions feel different at a glance.
- This field is the ONLY fuel for writing every npc of that race — be specific enough to generate 10+ distinct individuals from it.

## Cross-References

- Referenced by: `regions.ruling_race`, `npcs.race`
