# V5 — AI Dungeonmaster Open World Text RPG

A local-LLM text RPG. A fully **pregenerated** world lives in SQLite; a DM agent
runs turns over it with a deterministic engine. No on-the-fly generation, no
admin mode — the database is built before play and only ever changed by play.

## Layout

```
run_turn.py          entry point: one turn = question tree + history row
question_tree.py     the turn engine: Set 1 (10 questions) -> route ->
                     Set 2 routing fields -> Set 3 execution fields -> narrator
engine.py            all deterministic game rules: movement, combat math,
                     trade gold, equip slots, harvest/tame, time
context.py           DB renderers: scene, player state, world backdrop,
                     recent turns (last n=5 verbatim pairs)
llm.py               the one shared LLM client (config at top)
prompts/dm_core.txt  DM role + contract + narrator doctrine
web_server.py        FastAPI server: GET /state, POST /action, GET /stage
web/index.html       three-column play UI (player panel, transcript, map)
run_game.sh          one-command launcher (server on :8765)
view_map.py          terminal/HTML map viewer for the whole world
prompt_trace.py      prints every prompt of a turn (prompt auditing)
database/
  schema_design.json   the locked schema — every table and field
  schema.sql           DDL emitted 1:1 from the JSON (JSON wins)
  world_generation.md  full generation instructions for all tables
  world.db             the game state (empty until pregenerated; gitignored)
```

## How a turn works

1. Player input + scene + last 5 turns go to the model as the **Set 1 sheet**:
   10 yes/no questions with exact names — nine categories (npc, critter,
   plant, move, combat, building, item, time, quest) plus a second-action
   question that merges into that category's answer for multi-intent turns.
2. The engine routes pathways from the answers, validating every target
   against the database (range gates, name resolution). Misses become
   in-fiction clarification beats — never a guess.
3. Fired categories get **Set 2 fields** (interaction types, exact names,
   move names, chase pairs); the primary pathway gets **Set 3 execution
   fields** (gate calls with inline reasons — an explicit no is a fizzle).
4. The engine executes in fixed order through `engine.py`: movement, chase
   speed from stats, attacks/dodges/deaths/loot, trades at charisma-adjusted
   prices, equip, harvest, tame, time. Multi-target pathways loop over every
   named target; critters are never caught — they always escape harm.
5. The narrator writes one story reaction per actor (player, companions) from
   the event list — no rehashing of previous scenery. The finished turn
   (input + narration) is appended to `turn_history` by the engine.

Up to four model calls per action turn (two on pure-narration turns). World
edges are hard: a move into a missing cell is narrated as the edge of the
mapped world.

## Running it

1. Build an empty DB from the schema:
   `sqlite3 database/world.db < database/schema.sql`
2. Generate the world in reviewable batches: an external agent works from
   `database/schema_design.json` + `database/world_generation.md`, writing
   region-by-region (or cell-by-cell) JSON into the DB for review.
3. Play:
   `./run_game.sh`                          # browser game on :8765
   `python run_turn.py`                      # terminal, interactive
   `python run_turn.py "I look around."`     # terminal, one shot

## Design decisions (V4 -> V5)

- **Pregeneration, not on-the-fly.** The world is built before play in
  reviewable batches from `schema_design.json` + `world_generation.md`
  (no generation code lives in the game); play never creates content.
- **One turn architecture.** The question tree is the only path — the staged
  planner/executor and the legacy function-calling loop are gone.
- **No admin mode, no agent tools.** `engine.py` is called directly by code;
  there is no tool registry and no model-authored arguments.
- **One history table.** `turn_history` (one row per turn: input + narration
  pairs) replaces the old game_log/turn_history split; recent turns are a plain
  last-n=5 render — no compaction, no summary state.
- **One LLM client.** A single `llm.py` with a model override for pregeneration.
