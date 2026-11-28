# regions

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "Moonfern Marsh" |
| ruling_race | TEXT | → npc_races.name |
| environment | TEXT | the lay of the land, a few sentences |
| climate | TEXT | standing baseline — what the air is like, not a specific storm |
| major_export | TEXT | what it trades out — drives what its merchants stock |
| player_relations | TEXT | attitude: friendly \| neutral \| revered \| worshipped \| hated \| kill on site ... |
| positional_relationships | TEXT | where this region sits relative to neighbors, in prose |

## Generation Rules

- 9 rows total: 1 center + 8 surrounding (N, NE, E, SE, S, SW, W, NW).
- `environment`: 2–3 sentences, specific enough to generate terrain from.
- `climate`: standing baseline (air, light, season), not a storm.
- `major_export`: one tradable good or craft that its merchants actually stock in your items/weapons/armor rows.
- `player_relations`: one word-phrase. Mix across the ten — some friendly, some neutral, one or two openly hostile.
- `positional_relationships`: where it sits relative to neighbors ("north of the marshes, east of the mountain pass") so the 7×7 block reads as one contiguous land.

## Cross-References

- References: `npc_races.name` (ruling_race)
- Referenced by: `cells.region`, `weather.region`
