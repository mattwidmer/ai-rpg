# Regions

The designed countries. Cells point here by name; the region is the backdrop
that gives a group of cells its identity — who rules it, what the land is
like, what it trades, and how it treats outsiders. Field rules live in
`schema_design.json`; this document covers region design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — the region's real name ("Windswept Plains", "Moonfern Marsh"). Plain and geographic or plain and characterful; never a title with articles ("The Realm of..."). |
| `ruling_race` | → `npc_races.name`. The race that holds the region's seat of power. Every region has one. |
| `environment` | The lay of the land, a few sentences: what dominates, what grows, what the land does to people. Concrete geography, not poetry. |
| `climate` | The standing baseline — what the air is like on an average day, not a specific storm. "Hot, dry; dust in the air by noon" is climate; "yesterday's thunderstorm" is weather (that goes in `weather.md`). |
| `major_export` | What the region trades out — this drives what its merchants stock. "Enchanted Silverwood Bows", "Spell tomes and magic baubles". One line, concrete goods. |
| `player_relations` | The region's attitude to the player, from the vocabulary: friendly \| neutral \| revered \| worshipped \| hated \| kill on site (or a plain prose variant of the same stance). This is the first reaction an outsider gets — the world's welcome mat. |
| `positional_relationships` | Where the region sits relative to its neighbors, in prose: "north of the Plains, across the Frostglass from the Cliffs". Helps the DM reason about travel and rumors. |

## Design rules

- **One identity per region.** The theme guide's rule: two cells in the same
  region share a feel; two cells in different regions never do. If a region's
  cells could belong to two different regions, the region is too broad.
- **ruling_race shapes the people, not the plot.** The race colors customs,
  speech, and who holds power — it does not explain the region's history.
  Local history stays local and practical ("mining tunnel, collapsed two
  generations ago"), per the world theme.
- **player_relations is a stance, not a script.** "hated" means doors close
  and roads are risky; "revered" means help arrives unasked. Write the stance
  so the DM can play it without a rulebook.
- **major_export drives the economy sheet.** When generating shop stock for
  this region's merchants, the export list is the first drawer they pull from.
- **Nine regions, no gaps.** Every region name used by a cell must exist here.
  Check `cells.region` values against this table before committing a batch.

## Runtime notes

- The whole table renders into the DM's static world backdrop (races, regions,
  weather) — every turn's prompts see it. Keep rows tight; this is read often.
- `weather.region` points here; a region with no weather rows gets generic
  ambient beats instead.

## Common mistakes

- **climate as a weather forecast** — climate is the baseline, not an event.
- **ruling_race as lore-dump** — one race name, not a history lesson.
- **player_relations invented mid-batch** — decide the stance before writing
  cells; it changes how every NPC in the region greets the player.
- **Orphan regions** — a region row no cell points at is dead weight; every
  region should hold at least a few cells.
