-- ============================================================================
-- schema.sql — DDL emitted 1:1 from database/schema_design.json (the locked
-- standard). If the JSON and this file disagree, the JSON wins; re-emit.
--
-- Invariants:
--   * Every content table is keyed by name (TEXT PRIMARY KEY). No id columns —
--     except the quest system (quests/quest_steps), which uses integer
--     surrogate ids on purpose (see schema_design.json).
--   * Cross-references are plain name strings — resolved in code, not FKs.
--     (PRAGMA foreign_keys is irrelevant here: there are no FK columns.)
--   * x,y lives in exactly four places: cells (identity), npcs (current
--     position), holder fields, and the block tables' cell field — always as
--     "x,y" strings. In-cell placement is the zone name on location_in_cell —
--     every entity, living or static, is placed by name in one of the cell's
--     charted zones (cells.layout).
--   * Movers carry their own position: items/weapons/crafting_materials
--     use holder ("npc_name" or "x,y").
--   * JSON-array fields are TEXT holding JSON; parse in Python.
--   * turn_history is engine-only (written by run_turn.py, read by prompts).
--   * The world is fully pregenerated before play; nothing is created in play.
-- ============================================================================

-- cells — the one table whose identity IS coordinates
CREATE TABLE cells (
    x          INTEGER NOT NULL,     -- -22 to 22
    y          INTEGER NOT NULL,     -- -22 to 22
    region     TEXT NOT NULL,            -- → regions.name
    terrain   TEXT,                      -- dominant ground, word or two
    cell_type  TEXT,                     -- market|residential|quest|wilderness|monsters|dungeon|ruins|crossroads|water|sacred
    discovered INTEGER NOT NULL DEFAULT 0,   -- 0|1, set on the player's first arrival (visited)
    seen       INTEGER NOT NULL DEFAULT 0,   -- 0|1, fog of war: adjacent to a visited cell
    layout     TEXT,                     -- mermaid flowchart of in-cell zones (see cells.md)
    zone_descriptions TEXT,              -- JSON object {zone name: one-sentence environment description}
    PRIMARY KEY (x, y)
);

-- npcs — any humanoid sentient creature that speaks: actual NPCs, bandits, goblins, vampires... player is a row here too
CREATE TABLE npcs (
    name             TEXT PRIMARY KEY,   -- proper name
    is_player        INTEGER NOT NULL DEFAULT 0,  -- 0|1 — 1 marks the player's row; drives discovery, border handling, defeat
    known            INTEGER NOT NULL DEFAULT 0,  -- 0|1 — 0 = name hidden from player until first interaction
    race             TEXT NOT NULL,      -- → npc_races.name
    sex              TEXT,               -- male | female — the pronoun the prose uses; the description must match it
    x                INTEGER,            -- current position (moving things carry their own)
    y                INTEGER,
    location_in_cell TEXT,               -- in-cell position prose — a zone or group, never an exact pin
    description      TEXT,               -- looks
    personality      TEXT,               -- disposition/tics/wants — the conversation fuel
    talking_style    TEXT,               -- voice: rhythm, vocabulary, sentence length, how much they say — brief an actor, not a trait sheet; feeds the npc-engine SPEAKING NPC block
    role             TEXT,               -- what they're here for; NULL for passersby (shopkeepers carry "shopkeeper")
    is_hostile       INTEGER NOT NULL DEFAULT 0,   -- 0|1
    fight_or_flight  INTEGER NOT NULL DEFAULT 1,   -- 0|1 — reaction to being attacked while passive: 1 = they fight back, 0 = they run
    idle_state       TEXT,               -- idle animations
    strength         INTEGER,            -- 1-10 — extra melee damage per hit: +10%/point; multiplier = 1 + strength/10
    wisdom           INTEGER,            -- 1-10 — extra spell damage per cast: +10%/point; multiplier = 1 + wisdom/10
    vitality         INTEGER,            -- 1-10, max HP = 100 + 10*vitality
    fortitude        INTEGER,            -- 1-10, incoming damage reduced 0% to 50%, linear
    arcana           INTEGER,            -- 1-10, max MP = 100 + 10*arcana
    agility          INTEGER,            -- 1-10 — dodge = 10% basal + 5% per point; TOTAL DODGE CAPPED AT 95%
    charisma         INTEGER,            -- 1-10, prices 0% to 50% cheaper, linear
    current_hp       INTEGER,            -- start at max HP (100 + 10*vitality)
    current_mp       INTEGER,            -- start at max MP (100 + 10*arcana)
    gold             INTEGER,
    attack_moves     TEXT NOT NULL DEFAULT '[]',   -- JSON array of embedded move objects {name, description, damage}
    spells_known     TEXT NOT NULL DEFAULT '[]',   -- JSON array of names → spells
    equipped_weapon  TEXT,               -- → weapons.name | NULL
    armor_head       TEXT,               -- → armor.name | NULL
    armor_chest      TEXT,
    armor_shoulders  TEXT,
    armor_arms       TEXT,
    armor_hands      TEXT,
    armor_legs       TEXT,
    armor_feet       TEXT,
    necklace         TEXT,               -- → items.name | NULL
    ring             TEXT,
    bracelet         TEXT,
    face             TEXT,
    active           INTEGER NOT NULL DEFAULT 0   -- 0|1 — 1 = this NPC companion travels with the player now; only one is active at a time (/companion switches)
);

-- items — made/usable things: tools, treasure, jewelry, clothing. Enchanting writes onto the item row itself (stat_bonuses + enchanted); the pre-enchantment row is preserved in item_backups.
CREATE TABLE items (
    name          TEXT PRIMARY KEY,      -- duplicates numbered (`<a plain blade> 1`)
    description   TEXT,                  -- what it looks like
    value         INTEGER,              -- int — gold
    slot          TEXT,                  -- jewelry slot: necklace | ring | bracelet | face; NULL for non-jewelry
    holder        TEXT,                  -- "npc_name" or "x,y" — in exactly one person's keeping OR on the ground in one cell
    stat_bonuses  TEXT NOT NULL DEFAULT '{}',   -- JSON object {stat: bonus} written by enchanting; {} = none
    enchanted     INTEGER NOT NULL DEFAULT 0    -- 0|1 — set when an enchantment has been written onto this row
);

-- buildings — enterable structures
CREATE TABLE buildings (
    name         TEXT PRIMARY KEY,
    description  TEXT,                  -- what it looks like FROM OUTSIDE
    interior     TEXT,                  -- what you see/experience WHEN YOU'RE INSIDE (rooms, layout, who works there)
    cell         TEXT,                  -- "x,y" — the cell this building sits in
    location_in_cell TEXT,              -- a zone name from the cell's layout
    owner        TEXT                   -- → npcs.name | NULL
);

-- turn_history — one row per completed DM turn, written by the engine. ENGINE-ONLY — the LLM reads it (recent-turns block) but never writes it.
CREATE TABLE turn_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,  -- append anchor; row order IS story order
    ts           TEXT,                          -- ISO timestamp
    x            INTEGER,                       -- coordinate where the turn occurred
    y            INTEGER,
    player_input TEXT,                          -- verbatim
    narration    TEXT,                          -- verbatim
    notices      TEXT                           -- JSON array of engine-derived notice strings shown to the player; NULL on older turns
);

-- npc_races — the peoples of the world; stat bonuses deferred until actually specced
CREATE TABLE npc_races (
    name         TEXT PRIMARY KEY,      -- `<a race>` (fixed list in npc_races.md)
    description  TEXT                   -- what they look like + how they live and behave — every member is written from this field
);

-- random_events — mundane everyday flavor, zero consequence. Cell-specific.
CREATE TABLE random_events (
    name         TEXT PRIMARY KEY,      -- `<an event name>`
    description  TEXT,                  -- a complete small scene — who's involved, what happens, how it ends harmlessly
    cell         TEXT                   -- "x,y" — the cell where this event can fire
);

-- regions — the designed countries; cells point here by name
CREATE TABLE regions (
    name                      TEXT PRIMARY KEY,   -- `<a region>` (fixed list in regions.md)
    ruling_race               TEXT,              -- → npc_races.name
    environment               TEXT,              -- the lay of the land, a few sentences
    climate                   TEXT,              -- standing baseline — what the air is like, not a specific storm
    major_export              TEXT,              -- what it trades out — drives what its merchants stock
    player_relations          TEXT,              -- attitude to the player: friendly | neutral | revered | worshipped | hated | kill on site ...
    positional_relationships  TEXT               -- where this region sits relative to its neighbors, in prose
);

-- weather — catalog of conditions per region; a future weather system assigns current_weather
CREATE TABLE weather (
    name         TEXT PRIMARY KEY,      -- `<a weather condition>`
    description  TEXT,                  -- what it looks/feels like + what it does to travel and scenes — prose, no numbers
    region       TEXT                   -- → regions.name — the region this weather can appear in
);

-- spells — one table for every spell; the true power lives in the description (referenced by the DM whenever cast); damage optional — NULL for non-attack spells
CREATE TABLE spells (
    name         TEXT PRIMARY KEY,      -- `<a spell>` (fixed list in spells.md)
    description  TEXT,                  -- 1) what it looks like when cast, 2) how it looks as it exists, 3) how it fades out or settles in; notes on target materials/entities
    damage       INTEGER,              -- attack spells only: 1-100 (most 1-15, competent 16-40, expert 40-80, legendary 80+); NULL for utility spells
    heal         INTEGER,              -- heal spells only: HP restored on cast (capped at the target's max); NULL for everything else
    mp_cost      INTEGER               -- deducted from current_mp to cast; most 0-20, mid 20-60, expert 60-100, legendary 100+
);

-- armor — worn protection — one row per physical suit/plate; position rules identical to items
CREATE TABLE armor (
    name               TEXT PRIMARY KEY,   -- `<a chest armor>`
    description        TEXT,               -- what it looks like
    value              INTEGER,            -- int — gold
    slot               TEXT,               -- the armor slot it fits: head | chest | shoulders | arms | hands | legs | feet
    damage_reduction   INTEGER,            -- % of incoming damage absorbed (same shape as the fortitude bracket)
    holder             TEXT,               -- "npc_name" or "x,y" — same one-place rule as items
    stat_bonuses       TEXT NOT NULL DEFAULT '{}',   -- JSON object {stat: bonus} written by enchanting; {} = none
    enchanted          INTEGER NOT NULL DEFAULT 0    -- 0|1 — set when an enchantment has been written onto this row
);

-- weapons — delivery tools — the weapon's own embedded moves carry its damage; an enchantment adds enchantment_damage and stat bonuses on top; position rules identical to items
CREATE TABLE weapons (
    name          TEXT PRIMARY KEY,
    description   TEXT,                  -- what it looks like
    value         INTEGER,               -- int — gold
    attack_moves  TEXT NOT NULL DEFAULT '[]',   -- JSON array of embedded move objects {name, description, damage}
    holder        TEXT,                  -- "npc_name" or "x,y" — same one-place rule as items
    enchantment_damage INTEGER,          -- integer damage bonus the enchantment adds | NULL
    stat_bonuses  TEXT NOT NULL DEFAULT '{}',   -- JSON object {stat: bonus} written by enchanting; {} = none
    enchanted     INTEGER NOT NULL DEFAULT 0    -- 0|1 — set when an enchantment has been written onto this row
);

-- crafting_materials — raw parts the world yields: monster drops, plant harvests, critter catches; feed crafting. Position rules identical to items.
CREATE TABLE crafting_materials (
    name          TEXT PRIMARY KEY,      -- numbered on duplicates (`<a drop> 1`)
    description   TEXT,                  -- what it is, where it came from, what it's good for
    value         INTEGER,               -- int — gold
    effect        TEXT,                  -- optional | NULL — a property the material itself has
    holder        TEXT,                  -- "npc_name" or "x,y" — in exactly one person's keeping OR on the ground in one cell
    stat_bonuses  TEXT NOT NULL DEFAULT '{}',   -- JSON object {stat: bonus} written by enchanting; {} = none
    enchanted     INTEGER NOT NULL DEFAULT 0    -- 0|1 — set when an enchantment has been written onto this row
);

-- item_backups — engine-written: the pre-enchantment row of every item, preserved as JSON when enchant_item overwrites an existing enchantment
CREATE TABLE item_backups (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,         -- when the backup was taken
    item_table   TEXT NOT NULL,         -- items | weapons | armor
    item_name    TEXT NOT NULL,         -- the item's name at backup time
    old_row      TEXT NOT NULL,         -- JSON — the full pre-enchantment row
    note         TEXT                   -- free text — e.g. who enchanted it, what was paid
);

-- monsters — mob-like fantasy creatures; stay in their cell; damage comes from their attack_moves
CREATE TABLE monsters (
    name          TEXT PRIMARY KEY,      -- descriptive
    description   TEXT,                  -- look + how it moves/hunts
    cell          TEXT,                  -- "x,y" — the cell this monster lives in
    location_in_cell TEXT,              -- a zone name from the cell's layout
    max_hp        INTEGER,
    current_hp    INTEGER,              -- start at max_hp
    attack_moves  TEXT NOT NULL DEFAULT '[]',   -- JSON array of embedded move objects {name, description, damage}, one or two
    drops         TEXT NOT NULL DEFAULT '[]',    -- JSON array of → crafting_materials names
    agility       INTEGER NOT NULL DEFAULT 4,   -- 1-10; used by the general chase speed comparison
    gold          INTEGER NOT NULL DEFAULT 0    -- coin the creature carries; transfers to the killer on death
);

-- critters — animals; stay in their cell; no combat, no loot. Two tiers:
-- display (tameable=0: butterflies, bird flocks) and companions (tameable=1).
CREATE TABLE critters (
    name         TEXT PRIMARY KEY,      -- descriptive
    description  TEXT,                  -- look + how it behaves around the player
    cell         TEXT,                  -- "x,y" — the cell this critter lives in
    location_in_cell TEXT,              -- a zone name from the cell's layout
    tameable     INTEGER NOT NULL DEFAULT 0,   -- 0|1 — 0 = display animal, 1 = companion-tier
    tame_requirements TEXT,             -- prose — what food or technique is needed to tame it (NULL if not tameable)
    tamed        INTEGER NOT NULL DEFAULT 0,  -- 0|1 — set to 1 when claimed as a companion (the unlock record)
    active       INTEGER NOT NULL DEFAULT 0   -- 0|1 — 1 = this pet travels with the player now; only one pet is active at a time (/pet switches)
);

-- attack moves are not a table: every combatant and weapon carries its moves as embedded JSON on its own row (see attack_moves.md)

-- plants — growing things; stay in their cell; the world's gathering system
CREATE TABLE plants (
    name               TEXT PRIMARY KEY,   -- descriptive (`<a plant>`)
    description        TEXT,               -- look + what it does in the light
    cell               TEXT,               -- "x,y" — the cell this plant grows in
    location_in_cell   TEXT,            -- a zone name from the cell's layout
    harvest            TEXT NOT NULL DEFAULT '[]',   -- JSON array (one entry) of → crafting_materials.name — what picking/gathering it yields
    cooldown           INTEGER,            -- regrow time in turns
    current_cooldown   INTEGER,            -- live counter; start at 0
    harvest_ready      INTEGER NOT NULL DEFAULT 0   -- 0|1 — start at 1
);

-- quests — one row per quest line. The quest system uses integer ids (breaks the
-- name-key rule on purpose). Carries the giver, the main reward/punishment, and
-- the lifecycle status.
CREATE TABLE quests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,  -- surrogate id (quest system uses ids)
    name       TEXT NOT NULL UNIQUE,               -- human-readable quest name (a label, not the key)
    description TEXT NOT NULL,                     -- what the quest is about (1-2 sentences, prose)
    source     TEXT NOT NULL,                      -- → npcs.name — who gives the quest / takes it on turn-in
    reward     TEXT NOT NULL DEFAULT '[]',         -- JSON array of typed entries — MAIN reward, paid when the final step completes
    punishment TEXT NOT NULL DEFAULT '[]',         -- JSON array of typed entries — MAIN punishment, applied when status = 'failed'
    status     TEXT NOT NULL DEFAULT 'available'   -- available | active | completed | failed (DM/engine-set)
);

-- quest_steps — ordered steps of a quest. The DM judges each step's completion
-- (R1 question set) and marks it complete; the step's minor reward pays on
-- completion, and the quest's main reward pays when the final step (and all
-- steps) are complete.
CREATE TABLE quest_steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- surrogate id for the step
    quest_id    INTEGER NOT NULL,                   -- → quests.id (resolved in code, no FK — project convention)
    step        INTEGER NOT NULL,                   -- step index within the quest (1, 2, 3...); UNIQUE with quest_id
    is_final    INTEGER NOT NULL DEFAULT 0,         -- 0|1 — 1 marks the LAST step of the quest (exactly one per quest)
    description TEXT NOT NULL,                      -- what this step is and how to pass it (prose; DM judges completion)
    cell        TEXT,                               -- "x,y" — the cell where this step takes place (nullable)
    reward      TEXT,                               -- JSON array of typed minor-reward entries; NULL or [] if none (most steps)
    punishment  TEXT,                               -- JSON array of typed minor-punishment entries; NULL or [] if none
    completed   INTEGER NOT NULL DEFAULT 0,         -- 0|1 — DM marks complete; triggers payout of this step's reward
    UNIQUE (quest_id, step)
);

-- Integrity guard: at most one "final" step per quest. ("Exactly one" is enforced
-- at generation time; this index prevents zero-or-multiple bugs where two are flagged.)
CREATE UNIQUE INDEX ux_quest_steps_one_final
    ON quest_steps(quest_id)
    WHERE is_final = 1;

-- puzzles — stationary mechanisms the player can work (a spire-top chest, a
-- door with three pits, a locked mechanism). Keyed by name like every content
-- table. Solutions are LLM-judged: the DM route (Set 1 PUZZLE question -> Set 3
-- puzzle.solved/puzzle.part gate+value) judges the player's attempt against the
-- mechanism's description and its spirit; the engine owns the bookkeeping —
-- what is solved (solved 0|1) and the worked-so-far list (progress, a JSON
-- array of strings for multi-part mechanisms). A quest step whose description
-- names a puzzle completes when the puzzle is solved — the puzzle's pass
-- condition is the step's pass condition.
CREATE TABLE puzzles (
    name            TEXT PRIMARY KEY,              -- plain functional name
    description     TEXT NOT NULL,                 -- what it looks like and how it works — the fiction attempts are judged against
    cell            TEXT NOT NULL,                 -- "x,y" — where the mechanism sits
    location_in_cell TEXT,                         -- zone name from the cell's layout
    solved          INTEGER NOT NULL DEFAULT 0,    -- 0|1 — engine-set when an attempt is judged to solve it
    progress        TEXT DEFAULT '[]'              -- JSON array of worked-so-far strings; [] = nothing worked yet
);
