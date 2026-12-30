# V5 — AI Dungeonmaster Open World Text RPG

A local-LLM text RPG. A fully **pregenerated** world lives in SQLite; a DM agent
runs turns over it with a deterministic engine. No on-the-fly generation, no
admin mode — the database is built before play and only ever changed by play.

## Layout

```
run_turn.py          entry point: one turn = question tree + history row
play.py              terminal game loop: /pet, /companion, /stats, /reset
question_tree.py     the turn engine: Set 1 (14 routing questions) -> route ->
                     Set 2 routing fields -> Set 3 execution fields -> narrator
engine.py            all deterministic game rules: movement, combat math,
                     trade gold, equip slots, harvest/tame, time, quests
context.py           DB renderers: scene, player state, world backdrop,
                     recent turns (last n=5 verbatim pairs)
npc_speaker.py       the NPC dialogue engine call (talk pathway)
llm.py               the one shared LLM client (config at top)
prompts/dm_core.txt  DM role + contract + narrator doctrine
prompts/npc_speaker_system.txt  the NPC engine's system prompt (vendored)
web_server.py        FastAPI server: GET /state, POST /action, GET /stage
web/index.html       three-column play UI (player panel, transcript, map)
run_game.sh          one-command launcher (server on :8765)
view_map.py          terminal/HTML map viewer for the whole world
prompt_trace.py      prints every prompt of a turn (prompt auditing)
import_cell.py       imports a generated cell/batch JSON into world.db
database/
  generation/
    schema_design.json   the locked schema — every table and field
    schema.sql           DDL emitted 1:1 from the JSON (JSON wins)
    *.md                 per-table generation guides (cells, npcs, quests, ...)
    world_theme.md       style/tone rules for all generated content
  batches/             applied generation batches (JSON) + tooling
  world.db             the game state (2,025 cells; gitignored)
```

## How a turn works

1. Player input + scene + last 5 turns go to the model as the **Set 1 sheet**:
   a fixed worksheet of routing questions (npc, critter, plant, combat,
   command, cast, building, item, puzzle, move, zone, rest, enchant, quest),
   each answered from the player's CURRENT input alone so scene bystanders
   are never tagged.
2. The engine routes pathways from the answers, validating every target
   against the database (range gates, name resolution). Misses become
   in-fiction clarification beats — never a guess.
3. Fired categories get **Set 2 fields** (interaction types, exact names,
   move names, chase pairs); the primary pathway gets **Set 3 execution
   fields** (gate calls with inline reasons — an explicit no is a fizzle).
4. The engine executes in fixed order through `engine.py`: movement, chase
   speed from stats, attacks/dodges/deaths/loot, trades at charisma-adjusted
   prices, equip, harvest, tame, time, quest-step fact-checks. Multi-target
   pathways loop over every named target; critters are never caught — they
   always escape harm.
5. The narrator writes one story reaction per actor (player, companions) from
   the event list — no rehashing of previous scenery. The finished turn
   (input + narration) is appended to `turn_history` by the engine.

Up to four model calls per action turn (two on pure-narration turns; a talk
turn adds the NPC engine's speaking call). World edges are hard: a move into
a missing cell is narrated as the edge of the mapped world.

## Running it

1. Build an empty DB from the schema:
   `sqlite3 database/world.db < database/generation/schema.sql`
2. Generate the world in reviewable batches: an external agent works from
   `database/generation/schema_design.json` + the per-table guides in
   `database/generation/`, writing batch JSON into the DB for review
   (`python3 import_cell.py <batch.json>`); `database/batches/make_husks.py`
   pre-fills the 45×45 cell grid.
3. Play:
   `./run_game.sh`                          # browser game on :8765
   `python3 play.py`                        # terminal loop (/pet, /companion)
   `python3 run_turn.py "I look around."`   # terminal, one shot

## Design decisions (V4 -> V5)

- **Pregeneration, not on-the-fly.** The world is built before play in
  reviewable batches from `schema_design.json` + the generation guides
  (no generation code lives in the game); play never creates content.
- **One turn architecture.** The question tree is the only path — the staged
  planner/executor and the legacy function-calling loop are gone.
- **No admin mode, no agent tools.** `engine.py` is called directly by code;
  there is no tool registry and no model-authored arguments.
- **One history table.** `turn_history` (one row per turn: input + narration
  pairs) replaces the old game_log/turn_history split; recent turns are a plain
  last-n=5 render — no compaction, no summary state.
- **One LLM client.** A single `llm.py` with a model override for pregeneration.
- **Integer-id quest system.** `quests`/`quest_steps` use surrogate ids and
  typed JSON rewards (the one deliberate break from the name-key convention);
  see `QUEST_SYSTEM_HANDOFF.md` (done) and the quest fact-checks in engine.py.
