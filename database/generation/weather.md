# Weather

The catalog of conditions per region. Weather is flavor material for the DM —
ambient beats, scene color — not a simulation. Field rules live in
`schema_design.json`; this document covers weather design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — the condition's plain name (`<a calm condition>`, `<a river condition>`, `<a dry condition>`). Named for what it is, never for a mood ("Melancholy Drizzle" is out). |
| `description` | What it looks/feels like + what it does to travel and scenes. Prose, no numbers. One or two sentences: the sensory beat and the practical consequence. |
| `region` | → `regions.name` — the region this weather can appear in. Every weather row belongs to exactly one region. |

## Design rules

- **Conditions, not events.** A named standing condition is a standing condition the region
  can be in; "the storm that flooded the mill" is an event (and events belong
  to `random_events.md` or quest prose, not this table).
- **Every condition has a consequence.** What does it do to travel, to crops,
  to tempers, to the road? "Soft rain patters on leaves and cobbles; the
  stream runs noisier and the air smells washed" — sight, sound, and the
  practical note that the crossing is slick.
- **Match the region's climate baseline.** A desert region's catalog is heat,
  dust, and wind; a marsh region's is fog, rain, and still air. Read
  `regions.climate` first.
- **Four to six per region is plenty.** The ambient-beat rotation cycles
  through them; more rows dilute than enrich. Cover the range: calm, wind,
  rain or snow, fog, heat or cold, one unusual.
- **No numbers, no mechanics.** No "reduces visibility by 30%", no temperature
  figures. The DM reads this for color and consequence, and nothing else.

## Runtime notes

- The whole catalog renders into the DM's static world backdrop.
- The ambient-beat seed for quiet turns rotates through the CURRENT region's
  weather rows (`question_tree._ambient_seed`) — a region with no rows falls
  back to generic angles (light, sounds, sky, passersby, time of day).

## Common mistakes

- **Weather as forecast** — one condition per row, no timeline.
- **Numbers in descriptions** — prose consequences only.
- **One condition for all regions** — the catalog is per region; a region
  with no rows gets bland ambient beats.
