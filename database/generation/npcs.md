# NPCs

Any humanoid sentient creature that speaks — villagers, bandits, shopkeepers,
quest givers. The player is a row here too. Field rules live in
`schema_design.json` (locked standard) and `schema.sql`; this document covers
NPC design.

## Columns

| Column | Rules |
|--------|-------|
| `name` | PRIMARY KEY — proper name. Plain and human-scale (draw from the compendium — see `COMPENDIUM.md`); surnames for people who matter beyond their cell. |
| `is_player` | 0 for every generated NPC. The player's row already exists — never generate another. |
| `known` | 0\|1 — 0 hides the name from the player until first interaction. Starter-cell NPCs start at 1; everyone else starts at 0. |
| `race` | → `npc_races.name`. Every NPC has a race; the race description colors the individual. |
| `sex` | male \| female — the pronoun the prose uses for them. The description, personality, and talking_style must use matching pronouns; the column is what the scene renders, so the two can never drift apart. |
| `x`, `y` | Current position. NPCs carry their own position — an NPC in cell "1,0" has x=1, y=0. |
| `location_in_cell` | A zone name from the cell's layout — NEVER an action, posture, or activity (`<a chart zone>`, not "browsing the stalls"). NULL for cells without a layout. |
| `description` | Looks — one or two sentences of what a stranger sees first. |
| `personality` | Disposition, tics, wants — the conversation fuel. What they care about, what they avoid. |
| `talking_style` | The voice: rhythm, vocabulary, sentence length, how much they say. Brief an actor, not a trait sheet — this feeds the npc-engine's SPEAKING NPC block verbatim. |
| `role` | What they're here for: "shopkeeper", "fisherman", "beast-trader", "rustler". NULL for passersby. |
| `is_hostile` | 0\|1. Hostile NPCs initiate when the player approaches; set at generation only for genuinely dangerous rows (bandits, monsters-in-persona). |
| `fight_or_flight` | 0\|1 — reaction to being attacked while passive: 1 fights back (hostiles are always 1), 0 runs. Civilians and merchants: 0 or 1 per temperament. |
| `idle_state` | Idle animation — what they do while standing around. One line, concrete, placeable ("Dusts a row of jars."). Staging only: it goes stale in play and is hidden from the writer. |
| `strength` | 1-10 — melee damage: +10% per point (multiplier 1 + strength/10). |
| `wisdom` | 1-10 — spell damage: +10% per point (same shape). |
| `vitality` | 1-10 — max HP = 100 + 10×vitality. |
| `fortitude` | 1-10 — incoming damage reduced 0%–50%, linear. |
| `arcana` | 1-10 — max MP = 100 + 10×arcana. |
| `agility` | 1-10 — dodge = 10% basal + 5% per point; total dodge capped at 95%. |
| `charisma` | 1-10 — prices 0%–50% cheaper, linear. Shopkeepers want this high. |
| `current_hp` | Start at max HP (100 + 10×vitality). |
| `current_mp` | Start at max MP (100 + 10×arcana). |
| `gold` | Coin carried. Transfers to the killer on death — keep it modest for civilians. |
| `attack_moves` | JSON array of embedded move objects `{name, description, damage}` — every NPC gets 1 common move; fighters get 2. Damage is the raw per-hit number before the strength multiplier. |
| `spells_known` | JSON array of → `spells.name`. Empty `[]` for most; casters get the spells that fit them. |
| `equipped_weapon` | → `weapons.name` \| NULL. |
| `armor_head/chest/shoulders/arms/hands/legs/feet` | → `armor.name` \| NULL — the seven armor slots. |
| `necklace`, `ring`, `bracelet`, `face` | → `items.name` \| NULL — the four jewelry slots. |
| `active` | 0\|1 — 1 = this NPC travels with the player NOW (one at a time; the player switches with `/companion`). Generation writes 0; only play sets it. An active NPC is the one the player can order about — attack, spell, fetch, hand over, hold, stay, follow. A companion worth ordering needs a real kit: `attack_moves` (or an `equipped_weapon` with moves), `spells_known`, and stats that matter in a fight. |

## Design rules

- **Pronouns are a row fact.** `sex` says male or female; every prose field of the row uses those pronouns, and the writer is told the pronoun outright — never inferred from the description.
- **Description is first sight.** One or two concrete sentences: build, dress,
  the one detail that identifies them ("a tally stick is tucked in her belt").
  No backstory, no stats-in-prose.
- **personality is fuel, talking_style is voice.** Personality says what they
  want and what they avoid; talking_style says how it comes out — rhythm,
  vocabulary, sentence length. Read them as an actor's notes: "Clipped and
  dry. Short declarative sentences. A deadpan joke in every third exchange."
- **idle_state is placeable.** It must be a beat the writer can drop into a
  scene without inventing anything: "Rakes moss off the slab with the broken
  rake, then stops and looks at it." Not a mood, not a habit summary.
- **Stats are linear and modest.** Civilians cluster 2–4; specialists (smiths,
  hedge-mages, captains) run 5–7; legendary figures 8–10 and rare. current_hp
  and current_mp must equal the maxima at generation.
- **Known starts at 0 everywhere except the starter cell.** The player meets
  strangers; the first interaction reveals the name.
- **role is the economy hook.** "shopkeeper" rows are the trade partners;
  give them stock (items held by their name) and charisma.

## Runtime notes

- The engine resolves every name reference against `npcs.name` — quest givers,
  escort targets, trade partners, enchanters. A name typo is a dead reference.
- `known=0` NPCs appear in scenes as "An unknown <role>" until the player
  interacts; quest steps that name them reveal them automatically.
- Tamed companions follow the player between cells; escort targets follow
  only while an escort step is open.
- Hostile NPCs initiate once `is_hostile=1`; fight_or_flight decides what
  happens when a passive NPC is struck.

## Common mistakes

- **location_in_cell as activity** — "sitting by the fire" is not a zone.
  Use a chart zone name or NULL.
- **idle_state as mood** — "contemplative" cannot be narrated; "polishes the
  same jar for the tenth time" can.
- **Stats that don't add up** — current_hp must equal 100 + 10×vitality;
  current_mp must equal 100 + 10×arcana.
- **Inventing races** — race is → `npc_races.name`; a new race needs a race
  row first.
- **Spells that don't exist** — spells_known entries must be exact
  `spells.name` values.
