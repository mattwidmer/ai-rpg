# Compendium — bins (phase 1: names only)

The old name pools are wiped: `name_pool.json`, `names.md`, and
`pick_names.py` are gone. This replaces them with a reusable compendium:
show a cell template, ask for e.g. 15 flame spiders and a spell as loot in
a chest, and the entries are drawn from here instead of invented fresh.

**Status (updated 2026-12-29): partially filled.** `first_names` and
`surnames` are filled (502 each, target 500) and `critter_names` rules
are confirmed (target 216, names not yet filled). All other bins are
unconfirmed and empty. The source of truth is each bin's
`compendium/bins/<bin>/names.json`; `compendium_bins.json` is only a
skeleton index (its `"names"` arrays stay empty).

## Rules

- **No example names anywhere in this file** — `<placeholders>` only, so
  no name seeds later generation. This was the failure mode of the old
  pool and of the guideline docs.
- **Template vs instance.** A compendium entry is a reusable template.
  A row placed in a cell gets a unique name (numbered duplicates), so
  15 copies of one kind are 15 distinct DB rows.
- **No banned list.** Uniqueness is checked against the DB and against
  already-filled bins, not against a hand-kept ban list.
- **Phase 1 is names only.** Descriptions and stats come in phase 2,
  after the bins are filled and reviewed.
- **Generated gear stays unenchanted** (`stat_bonuses {}`, `enchanted 0`);
  enchantments are applied in play.
- **Fixed vocabularies are not bins:** the 8 races and 9 regions stay
  as-is. Spells are bins, but `spells_known` / quest rewards must still
  reference an existing `spells.name`.

## Bins

### People and creatures

| Bin | Target | Maps to |
|---|---|---|
| `first_names` | 500 | npcs |
| `surnames` | 500 | npcs |
| `critter_names` | 216 | critters (named companions only) |
| `monster_kinds` | 200 | monsters (reusable kind templates) |
| `plant_names` | 200 | plants |
| `building_names` | 200 | buildings |
| `quest_titles` | 200 | quests |
| `puzzle_names` | 100 | puzzles |

### Materials and gear

| Bin | Target | Maps to |
|---|---|---|
| `metals` | 30 | naming component for weapons/armor/items |
| `other_materials` | 60 | naming component / crafting source |
| `weapon_forms` | 40 | naming component |
| `weapon_names` | 300 | weapons (with embedded `attack_moves`) |
| `armor_materials` | 40 | naming component |
| `armor_pieces` | 300 | armor, one per slot |
| `armor_sets` | 50 | armor, up to seven pieces sharing a theme |
| `clothing` | 200 | items, slot NULL (not armor) |
| `jewelry` | 200 | items, slot necklace/ring/bracelet/face |
| `tools_and_treasure` | 300 | items, slot NULL |
| `containers_and_keys` | 100 | items, slot NULL |
| `healing_items` | 150 | items |
| `spell_tomes` | 100 | items teaching a `spells` entry |
| `crafting_materials` | 300 | crafting_materials, by source |

### Magic and abilities

| Bin | Target | Maps to |
|---|---|---|
| `enchantments` | 150 | play-time only; name + effect templates |
| `spells_attack` | 150 | spells, `damage` set, `heal` NULL |
| `spells_heal` | 80 | spells, `heal` set, `damage` NULL |
| `spells_utility` | 150 | spells, both NULL |
| `skills_and_moves` | 200 | `attack_moves` embedded JSON — **no skills table exists yet** |

### Catalogs

| Bin | Target | Maps to |
|---|---|---|
| `weather_names` | 60 | weather |
| `random_event_names` | 100 | random_events |

## Next step

Confirm (or revise) each bin's rules one at a time, then fill that bin's
`compendium/bins/<bin>/names.json` with `compendium/generate.py`, then
write descriptions and stats for each entry (phase 2).
