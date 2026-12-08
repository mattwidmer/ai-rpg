# npcs

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | proper name |
| is_player | INTEGER | 0\|1 — 1 marks the player's row |
| known | INTEGER | 0\|1 — 0 = name hidden from player until first interaction. Starter cell NPCs start at 1; all others start at 0. |
| race | TEXT | → npc_races.name |
| x | INTEGER | current position |
| y | INTEGER | current position |
| location_in_cell | TEXT | **location only** — one of the zone names from the cell's layout (e.g. "Market Square", "River Bank"). NEVER an action, posture, or activity. |
| description | TEXT | looks, 1–2 sentences, distinct per npc |
| personality | TEXT | **disposition traits only** — 3–6 adjectives/short phrases. "Quick-tongued, practical, generous." "Gruff, proud, loyal." "Quiet, observant, patient." NOT a list of actions, wants, or habits. Those belong in `idle_state` and the DM's interpretation. |
| role | TEXT \| NULL | what they're here for ("blacksmith", "shopkeeper"); NULL for passersby |
| is_hostile | INTEGER | 0\|1 |
| fight_or_flight | INTEGER | 0\|1 — 1 = fights back when attacked, 0 = runs |
| idle_state | TEXT | **Short, simple, present-tense.** One brief action — 3–8 words max. "Whistles to himself." "Paces back and forth." "Hums while mending a sock." NOT a paragraph. NOT multiple actions. The DM expands it naturally in narration; the data just gives a seed. |
| strength | INTEGER | 1–10 |
| wisdom | INTEGER | 1–10 |
| vitality | INTEGER | 1–10, max HP = 100 + 10*vitality |
| fortitude | INTEGER | 1–10, incoming damage reduced 0–50% linear |
| arcana | INTEGER | 1–10, max MP = 100 + 10*arcana |
| agility | INTEGER | 1–10, dodge = 10% + 5%/point, capped 95% |
| charisma | INTEGER | 1–10, prices 0–50% cheaper linear |
| current_hp | INTEGER | start at max HP (100 + 10*vitality) |
| current_mp | INTEGER | start at max MP (100 + 10*arcana) |
| gold | INTEGER | passersby 0–3, shopkeepers 20–80, nobles more |
| attack_moves | TEXT (JSON array of objects) | embedded moves `{name, description, damage}` — every npc gets 1 common, fighters get 2 (see `attack_moves.md`) |
| spells_known | TEXT (JSON array) | → spells.name; only for arcana ≥ 5 |
| equipped_weapon | TEXT \| NULL | → weapons.name |
| armor_head | TEXT \| NULL | → armor.name |
| armor_chest | TEXT \| NULL | → armor.name |
| armor_shoulders | TEXT \| NULL | → armor.name |
| armor_arms | TEXT \| NULL | → armor.name |
| armor_hands | TEXT \| NULL | → armor.name |
| armor_legs | TEXT \| NULL | → armor.name |
| armor_feet | TEXT \| NULL | → armor.name |
| necklace | TEXT \| NULL | → items.name |
| ring | TEXT \| NULL | → items.name |
| bracelet | TEXT \| NULL | → items.name |
| face | TEXT \| NULL | → items.name |

## Generation Rules

- ~130 rows + the player (scales with ~900 cells).
- **Player:** named "Matthias", `is_player: 1`, at `(0,0)` "standing in the center of the market square",
  stats 4–6 in every stat, max HP/MP set from vitality/arcana, ~5 gold,
  one simple weapon equipped and held, light armor equipped, 1–2 attack moves, no spells,
  `is_hostile: 0`, `fight_or_flight: 1`. Player starts with minimal gear — they need to buy/earn better equipment.
- **Role distribution:** Most NPCs are non-combat flavor: shopkeepers, farmers, travelers, craftsmen, children.
  Only 1–2 per cell are actual fighters/guards. In starter cells (Ring 1), almost nobody is combat-ready.
- **Leveling** comes from combat and exploration, NOT from NPC interactions. NPCs are shops and flavor.
- **Stats:** ordinary folk 1–4; soldiers/blacksmiths higher strength/fortitude;
  healers/scholars higher wisdom/arcana; nobody maxed (no 10s).
- **`is_hostile`:** 0 in Ring 1. Some 1s in Ring 2+ (bandits, aggressors). Region relations shape outer rings.
- **`fight_or_flight`:** braves and soldiers fight (1); cowards and traders run (0).
- **`idle_state`:** 3–8 words. One simple present-tense action. "Whistles to himself." "Paces the fence line." "Hums off-key." No paragraphs, no multiple clauses, no secondary details. The DM fills in the color.
- **Equipment:** most carry nothing; workers/fighters carry their trade/weapon;
  the richer carry jewelry or a second blade.
- **Equipped items:** if `equipped_weapon` is set, that weapon's `holder` must be this npc's name.
  Same for armor slots and jewelry slots.
- **Shopkeepers:** `role: "shopkeeper"`. They hold their stock (10–15 items max).
  Starter cells have 1–2 shops (general goods/potions, weapon/armor).

## Cross-References

- References: `npc_races.name`, `spells.name`, `weapons.name`, `armor.name`, `items.name` (attack moves are embedded on the row, not referenced)
- Referenced by: `buildings.owner`, item `holder` fields, `random_events` (in prose)
