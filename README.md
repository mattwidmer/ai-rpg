# V5 — AI Dungeonmaster Open World Text RPG

A local-LLM text RPG. A fully **pregenerated** world lives in SQLite; a DM agent
runs turns over it with a deterministic engine. No on-the-fly generation, no
admin mode — the database is built before play and only ever changed by play.

## Layout

```
run_turn.py          entry point: one turn = question tree + history row
question_tree.py     the turn engine: R1 sheet (23 questions) -> route ->
                     R2 field dictionary -> fixed-order execution -> narrator
engine.py            all deterministic game rules: movement, combat math,
                     trade gold, equip slots, harvest/catch/tame, time
context.py           DB renderers: scene, player state, world backdrop,
                     recent turns (last n=5 verbatim pairs)
llm.py               the one shared LLM client (config at top)
prompts/dm_core.txt  DM role + contract + narrator doctrine
generate_world.py    pregeneration harness: schema + instructions -> stronger
                     model -> complete world into an empty DB
database/
  schema_design.json   the locked schema — every table and field
  schema.sql           DDL emitted 1:1 from the JSON (JSON wins)
  world_generation.md  full generation instructions for all tables
  world.db             the game state (empty until pregenerated; gitignored)
```

## How a turn works

1. Player input + scene + last 5 turns go to the model as the **R1 sheet**:
   23 numbered yes/no questions with exact names.
2. The engine routes pathways from the answers, validating every target
   against the database (range gates, name resolution). Misses become
   in-fiction clarification beats — never a guess.
3. Fired pathways get **R2 fields** (exact move names, gate calls with inline
   reasons, dialogue lines) — one more model call.
4. The engine executes in fixed order through `engine.py`: movement, chase
   speed from stats, attacks/dodges/deaths/loot, trades at charisma-adjusted
   prices, equip, harvest, catch escape rolls, tame, time.
5. The narrator writes 2–4 sentences from the event list. The finished turn
   (input + narration) is appended to `turn_history` by the engine.

Two model calls per turn. World edges are hard: a move into a missing cell is
narrated as the edge of the mapped world.

## Running it

1. Build an empty DB from the schema:
   `sqlite3 database/world.db < database/schema.sql`
2. Pregenerate the world (set `GENERATOR_MODEL` in `generate_world.py` to the
   stronger model; the game's default model is configured in `llm.py`):
   `python generate_world.py`
3. Play:
   `python run_turn.py`            # interactive
   `python run_turn.py "I look around."`   # one shot

## Design decisions (V4 -> V5)

- **Pregeneration, not on-the-fly.** A stronger model builds the whole world
  from `schema_design.json` + `world_generation.md`; play never creates content.
- **One turn architecture.** The question tree is the only path — the staged
  planner/executor and the legacy function-calling loop are gone.
- **No admin mode, no agent tools.** `engine.py` is called directly by code;
  there is no tool registry and no model-authored arguments.
- **One history table.** `turn_history` (one row per turn: input + narration
  pairs) replaces the old game_log/turn_history split; recent turns are a plain
  last-n=5 render — no compaction, no summary state.
- **One LLM client.** A single `llm.py` with a model override for pregeneration.
