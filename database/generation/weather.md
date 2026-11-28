# weather

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Fog Bank" |
| description | TEXT | what it looks/feels like + what it does to travel and scenes — prose, no numbers |
| region | TEXT | → regions.name — the region this weather can appear in |

## Generation Rules

- 2–3 conditions per region (~20 rows total).
- Fit the region's climate.
- **Purely atmospheric.** Changes the scene description and travel feel. No mechanical effect on gameplay.
- `description`: sensory — what it looks, sounds, smells, feels like. How it changes the light, the air, the mood.
  ("the fog comes off the creek in a low white bank; the world past twenty paces is a smear").

## Cross-References

- References: `regions.name`
