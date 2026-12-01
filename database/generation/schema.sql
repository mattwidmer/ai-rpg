-- ============================================================================
-- schema.sql — DDL emitted 1:1 from database/schema_design.json (the locked
-- standard). If the JSON and this file disagree, the JSON wins; re-emit.
--
-- Invariants:
--   * Every content table is keyed by name (TEXT PRIMARY KEY). No id columns.
--   * Cross-references are plain name strings — resolved in code, not FKs.
--     (PRAGMA foreign_keys is irrelevant here: there are no FK columns.)
--   * x,y lives in exactly four places: cells (identity), npcs (current
--     position), holder fields, and the block tables' cell field — always as
--     "x,y" strings. In-cell placement is per-row prose on location_in_cell —
--     living things (npcs, monsters, critters) get a zone or group, never an
--     exact pin; static things (buildings, plants, ground_clutter) get their
--     exact spot.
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
    layout     TEXT,                     -- mermaid flowchart of in-cell areas (see cells.md)
    PRIMARY KEY (x, y)
);

-- npcs — any humanoid sentient creature that speaks: actual NPCs, bandits, goblins, vampires... player is a row here too
CREATE TABLE npcs (
    name             TEXT PRIMARY KEY,   -- proper name
    is_player        INTEGER NOT NULL DEFAULT 0,  -- 0|1 — 1 marks the player's row; drives discovery, border handling, defeat
    known            INTEGER NOT NULL DEFAULT 0,  -- 0|1 — 0 = name hidden from player until first interaction
    race             TEXT NOT NULL,      -- → npc_races.name
    x                INTEGER,            -- current position (moving things carry their own)
    y                INTEGER,
    location_in_cell TEXT,               -- in-cell position prose — a zone or group, never an exact pin
    description      TEXT,               -- looks
    personality      TEXT,               -- disposition/tics/wants — the conversation fuel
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
    attack_moves     TEXT NOT NULL DEFAULT '[]',   -- JSON array of → attack_moves.name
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
    face             TEXT
);

-- items — made/usable things: tools, treasure, jewelry, clothing. An enchantment's effect is data on the enchantments row, not here.
CREATE TABLE items (
    name          TEXT PRIMARY KEY,      -- duplicates numbered ("Iron Shortsword 1")
    description   TEXT,                  -- what it looks like
    value         INTEGER,              -- int — gold
    slot          TEXT,                  -- jewelry slot: necklace | ring | bracelet | face; NULL for non-jewelry
    enchantments  TEXT NOT NULL DEFAULT '[]',   -- JSON array of → enchantments.name, empty list = unenchanted
    holder        TEXT                   -- "npc_name" or "x,y" — in exactly one person's keeping OR on the ground in one cell
);

-- buildings — enterable structures
CREATE TABLE buildings (
    name         TEXT PRIMARY KEY,
    description  TEXT,                  -- what it looks like FROM OUTSIDE
    interior     TEXT,                  -- what you see/experience WHEN YOU'RE INSIDE (rooms, layout, who works there)
    cell         TEXT,                  -- "x,y" — the cell this building sits in
    location_in_cell TEXT,              -- exact in-cell position — a static thing has one true spot
    owner        TEXT                   -- → npcs.name | NULL
);

-- turn_history — one row per completed DM turn, written by the engine. ENGINE-ONLY — the LLM reads it (recent-turns block) but never writes it.
CREATE TABLE turn_history (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,  -- append anchor; row order IS story order
    ts           TEXT,                          -- ISO timestamp
    x            INTEGER,                       -- coordinate where the turn occurred
    y            INTEGER,
    player_input TEXT,                          -- verbatim
    narration    TEXT                           -- verbatim
);

-- npc_races — the peoples of the world; stat bonuses deferred until actually specced
CREATE TABLE npc_races (
    name         TEXT PRIMARY KEY,      -- "Elves", "Snow-Golems", "Birdmen"
    description  TEXT                   -- what they look like + how they live and behave — every member is written from this field
);

-- random_events — mundane everyday flavor, zero consequence. Cell-specific.
CREATE TABLE random_events (
    name         TEXT PRIMARY KEY,      -- "Starling Flock"
    description  TEXT,                  -- a complete small scene — who's involved, what happens, how it ends harmlessly
    cell         TEXT                   -- "x,y" — the cell where this event can fire
);

-- regions — the designed countries; cells point here by name
CREATE TABLE regions (
    name                      TEXT PRIMARY KEY,   -- "Moonfern Marsh"
    ruling_race               TEXT,              -- → npc_races.name
    environment               TEXT,              -- the lay of the land, a few sentences
    climate                   TEXT,              -- standing baseline — what the air is like, not a specific storm
    major_export              TEXT,              -- what it trades out — drives what its merchants stock
    player_relations          TEXT,              -- attitude to the player: friendly | neutral | revered | worshipped | hated | kill on site ...
    positional_relationships  TEXT               -- where this region sits relative to its neighbors, in prose
);

-- weather — catalog of conditions per region; a future weather system assigns current_weather
CREATE TABLE weather (
    name         TEXT PRIMARY KEY,      -- "Fog Bank"
    description  TEXT,                  -- what it looks/feels like + what it does to travel and scenes — prose, no numbers
    region       TEXT                   -- → regions.name — the region this weather can appear in
);

-- enchantments — added powers given to items (jewelry), weapons, and armor; power lives in the prose, stat modifiers tacked on only if it fits; held in lists by items/weapons/armor
CREATE TABLE enchantments (
    name         TEXT PRIMARY KEY,      -- "attack_boost", "lesser_sturdiness"
    description  TEXT,                  -- what it looks like on the object + as it activates — the power lives here in prose
    damage       INTEGER,              -- weapons: 1-50 added to normal attacks (most 1-15, legendary up to 50) | NULL
    defense      INTEGER,              -- armor: 1-50 added to normal armor (most 1-15, legendary up to 50) | NULL
    speed        INTEGER,              -- boots with speed enchantments / heavy armor with lightness; 1-5 | NULL
    vitality     INTEGER,              -- jewelry; 1-5 | NULL
    strength     INTEGER,              -- jewelry; 1-5 | NULL
    wisdom       INTEGER,              -- jewelry; 1-5 | NULL
    fortitude    INTEGER,              -- jewelry; 1-5 | NULL
    arcana       INTEGER,              -- jewelry; 1-5 | NULL
    agility      INTEGER,              -- jewelry; 1-5 | NULL
    charisma     INTEGER               -- jewelry; 1-5 | NULL
);

-- spells — one table for every spell; the true power lives in the description (referenced by the DM whenever cast); damage optional — NULL for non-attack spells
CREATE TABLE spells (
    name         TEXT PRIMARY KEY,      -- "Magic Arrow", "Levitate"
    description  TEXT,                  -- 1) what it looks like when cast, 2) how it looks as it exists, 3) how it fades out or settles in; notes on target materials/entities
    damage       INTEGER,              -- attack spells only: 1-100 (most 1-15, competent 16-40, expert 40-80, legendary 80+); NULL for utility spells
    mp_cost      INTEGER               -- deducted from current_mp to cast; most 0-20, mid 20-60, expert 60-100, legendary 100+
);

-- armor — worn protection — one row per physical suit/plate; position rules identical to items
CREATE TABLE armor (
    name               TEXT PRIMARY KEY,   -- "Reed Mail"
    description        TEXT,               -- what it looks like
    value              INTEGER,            -- int — gold
    slot               TEXT,               -- the armor slot it fits: head | chest | shoulders | arms | hands | legs | feet
    enchantments       TEXT NOT NULL DEFAULT '[]',   -- JSON array of → enchantments.name, empty list = unenchanted
    damage_reduction   INTEGER,            -- % of incoming damage absorbed (same shape as the fortitude bracket)
    holder             TEXT               -- "npc_name" or "x,y" — same one-place rule as items
);

-- weapons — delivery tools — moves own the damage, weapons add none; position rules identical to items
CREATE TABLE weapons (
    name          TEXT PRIMARY KEY,
    description   TEXT,                  -- what it looks like
    value         INTEGER,               -- int — gold
    enchantments  TEXT NOT NULL DEFAULT '[]',   -- JSON array of → enchantments.name, empty list = unenchanted
    attack_moves  TEXT NOT NULL DEFAULT '[]',   -- JSON array of → attack_moves.name
    holder        TEXT                   -- "npc_name" or "x,y" — same one-place rule as items
);

-- crafting_materials — raw parts the world yields: monster drops, plant harvests, critter catches; feed crafting. Position rules identical to items.
CREATE TABLE crafting_materials (
    name          TEXT PRIMARY KEY,      -- numbered on duplicates ("Warg Fang 1")
    description   TEXT,                  -- what it is, where it came from, what it's good for
    value         INTEGER,               -- int — gold
    effect        TEXT,                  -- optional | NULL — a property the material itself has
    holder        TEXT                   -- "npc_name" or "x,y" — in exactly one person's keeping OR on the ground in one cell
);

-- monsters — mob-like fantasy creatures; stay in their cell; damage comes from their attack_moves
CREATE TABLE monsters (
    name          TEXT PRIMARY KEY,      -- descriptive
    description   TEXT,                  -- look + how it moves/hunts
    cell          TEXT,                  -- "x,y" — the cell this monster lives in
    location_in_cell TEXT,              -- zone or group; splits encounters into separate parts of the cell
    max_hp        INTEGER,
    current_hp    INTEGER,              -- start at max_hp
    attack_moves  TEXT NOT NULL DEFAULT '[]',   -- JSON array of → attack_moves.name, one or two
    drops         TEXT NOT NULL DEFAULT '[]',    -- JSON array of → crafting_materials names
    agility       INTEGER NOT NULL DEFAULT 4    -- 1-10; used by the general chase speed comparison
);

-- critters — small animals; stay in their cell; no combat columns
CREATE TABLE critters (
    name         TEXT PRIMARY KEY,      -- descriptive
    description  TEXT,                  -- look + how it behaves around the player
    cell         TEXT,                  -- "x,y" — the cell this critter lives in
    location_in_cell TEXT,              -- in-cell position prose — a zone or group, never an exact pin
    agility      INTEGER,               -- 1-10 — escape chance when caught: 10% per point above the catcher's agility (capped at 50%)
    catchable    INTEGER NOT NULL DEFAULT 0,   -- 0|1
    drops        TEXT NOT NULL DEFAULT '[]',   -- JSON array of → crafting_materials names — what catching one yields
    tameable     INTEGER NOT NULL DEFAULT 0,   -- 0|1
    tame_requirements TEXT,             -- prose — what food or technique is needed to tame it (NULL if not tameable)
    tamed        INTEGER NOT NULL DEFAULT 0   -- 0|1 — set to 1 when claimed as a companion
);

-- attack_moves — the damage engine — moves own all damage numbers; weapons are delivery tools and add none
CREATE TABLE attack_moves (
    name         TEXT PRIMARY KEY,      -- the move ("backhand", "claw rake")
    description  TEXT,                  -- how the move looks in play — narratable, goes in combat context
    damage       INTEGER                -- the value the move applies
);

-- plants — growing things; stay in their cell; the world's gathering system
CREATE TABLE plants (
    name               TEXT PRIMARY KEY,   -- descriptive ("Moonfern Thicket")
    description        TEXT,               -- look + what it does in the light
    cell               TEXT,               -- "x,y" — the cell this plant grows in
    location_in_cell   TEXT,               -- exact in-cell position — a static thing has one true spot
    harvest            TEXT NOT NULL DEFAULT '[]',   -- JSON array (one entry) of → crafting_materials.name — what picking/gathering it yields
    cooldown           INTEGER,            -- regrow time in turns
    current_cooldown   INTEGER,            -- live counter; start at 0
    harvest_ready      INTEGER NOT NULL DEFAULT 0   -- 0|1 — start at 1
);

-- ground_clutter — decoration, never changes, not takeable
CREATE TABLE ground_clutter (
    name         TEXT PRIMARY KEY,      -- what you'd point at and say
    description  TEXT,                  -- what it actually is / looks like
    cell         TEXT,                  -- "x,y" — the cell this clutter sits in
    location_in_cell TEXT               -- exact in-cell position — a static thing has one true spot
);

CREATE TABLE quests (
    name         TEXT PRIMARY KEY,      -- quest name
    description  TEXT NOT NULL,         -- what the quest is about (1-2 sentences)
    reward       TEXT                   -- what the player gets on completion (text, DM narrates)
);

CREATE TABLE quest_steps (
    quest        TEXT NOT NULL,         -- references quests.name
    step         INTEGER NOT NULL,      -- step number (1, 2, 3...)
    cell         TEXT NOT NULL,         -- "x,y" — the cell where this step takes place
    prompt       TEXT NOT NULL,         -- what the player must do (shown in context)
    completed    INTEGER DEFAULT 0,     -- 0 = not done, 1 = done
    PRIMARY KEY (quest, step)
);
