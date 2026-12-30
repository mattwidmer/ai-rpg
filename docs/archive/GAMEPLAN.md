> **ARCHIVED 2026-12-29 — historical plan, not the current plan of record.**
> January plan agreed 2026-12-07, status last updated 2026-12-23. Phases 0–2
> landed; Phase 3 was partial. Do not treat the 2026-12-23 husk claim
> (2,025 cells) as current: `database/world.db` was wiped 2026-12-28 and
> currently holds only the starter cell (0,0). Current state: see
> `../NOTES.md` and the root `README.md`. Body below is preserved as written.

# GAMEPLAN — January Playable Release

The plan of record for wrapping AI_RPG into a **playable release by January**.
Agreed with the team 2026-12-07. This file supersedes any earlier plan notes.
**Status updated 2026-12-23** to reflect what has actually landed (see the
handoff log at the bottom); the decisions below are unchanged.

## The decisions (team-agreed)

1. **World scale stays complete: 45×45 = 2,025 cells across 9 regions.**
   No shrinking. But nothing new gets generated until the existing functions
   and gameplay are thoroughly tested and fixed.
2. **Test order is fixed:** live-play testing and optimization first → refine
   generation rules → then bulk generation.
3. **New generation system** (replaces direct LLM world-writing):
   - **Stage A — pools:** the LLM generates large pre-made sets of names and
     modifiers (npc names, monster names, town names, building names, item
     names, flavor fragments, etc.) in batches.
   - **Stage B — assembly (deterministic code):** for each cell, check the
     surrounding cells to prevent duplicate cell types, randomize the cell
     type (town, dungeon, enemy camp, monster den, landmark, stronghold, …),
     then randomize that type's parameters (a town gets #npcs, #buildings;
     a monster encounter gets a monster name from the pools and a count, etc.).
     This fills the 2,025 cells with *shells* — structure and names, no prose.
   - **Stage C — prose pass:** the LLM fills descriptions and deeper content
     into the shells in a second pass (cell descriptions, npc personalities,
     item flavor text).
4. **Full-loop playable:** at least one complete quest chain (steps +
   completion working end-to-end) plus movement, combat, trade, equip,
   harvest, tame, buildings, and time — all verified working. Some of these
   are known not to work properly and need thorough testing and optimization.
5. **Testing style: live turns only.** The player plays real turns, reports
   what is wrong, and we fix it. No offline unit-test suite.
6. **Release surface: the browser UI** (`run_game.sh` → :8765). It ships in
   need of a refinement pass. Terminal (`play.py`) stays as a debug tool.
7. **Model:** local OpenAI-compatible gateway at `http://127.0.0.1:8000/v1`,
   model `qwen4-35b`. **Thinking is OFF.** Sampling:
   temperature 0.7, top_p 0.80, top_k 20, min_p 0.0, presence_penalty 1.5,
   repetition_penalty 1.0. Wired into `llm.py` as of 2026-12-07; the gateway
   URL and model name were swapped to the live endpoint on 2026-12-15 (the
   old :8090/`qwen4-35b-a3b` pair is dead).

## Known inconsistencies (updated 2026-12-23)

- ~~`world_generation.md` documents the OLD scale~~ — that file is gone;
  generation rules now live in `database/generation/` (per-table guides +
  `schema_design.json` + `schema.sql`). Phase 3's "rewrite" became "replace".
- ~~53 quests with zero quest_steps~~ — the old 53 were discarded in the
  quest-system redesign (see `QUEST_SYSTEM_HANDOFF.md`, now marked DONE);
  the live DB holds 6 fresh quests with 17 steps.
- README still pointed at `database/schema_design.json` / `database/schema.sql`
  — fixed 2026-12-23 (README now points at `database/generation/`).
- `cell_type` taxonomy split: the live DB, `cells_log.sql`, and `view_map.py`
  use the old 10-type vocabulary; `cell_generation_overview.md` documents a
  new 21-type list. One source of truth must be chosen before Stage B
  (tracked in NOTES.md #118/#199/#216).

## Phases

### Phase 0 — Setup (done)
- [x] `llm.py` pointed at the gateway with agreed sampling, thinking off
      (endpoint/model swapped 2026-12-15 — see decision 7).
- [x] GitHub repo `ai-rpg` created, V5 history pushed.
- [x] This plan of record committed.

### Phase 1 — Live-play testing & fixes (started 2026-12-07; ongoing)
Play real turns in the browser and fix everything found. Test matrix —
each row exercised live, broken things fixed, then re-played. Rows marked
✓ have landed work; unchecked rows still need a live session:
- [~] Movement: all directions, world edges, arrival content, chase entry/exit
      (world-edge narration and in-cell zone MOVE landed; full matrix untested)
- [~] NPC interactions: talk, threaten (hostility + flight), build relations
      (threaten/flight + de-escalate landed; full matrix untested)
- [~] Combat: attack, dodge, spell casting, deaths, loot transfer, retaliation
      (retaliation + hostile initiative landed 2026-12-22; known bugs in
      NOTES.md: #202-#206 corpse handling, #187 stat-bonus poisoning)
- [~] Critters: chase cornering, tame, companion behavior
      (companion system + /pet + companion commands landed 2026-12-22)
- [ ] Economy: trade at charisma prices, equip/unequip, consume, drop/pickup
      (known bug: #5/#138/#139 consume_item has no custody check)
- [ ] Harvest: plants, respawn/time interaction
      (known gap: #15 cooldowns only tick in the player's cell)
- [~] Buildings: entry/exit staging, shop stock (staging landed; shop flow untested)
- [~] Time & weather: advancement, weather changes (advance_time + weather
      backdrop landed; #15/#16 gaps remain)
- [ ] Second-action / multi-intent turns and clarification beats
- [ ] Map: minimap accuracy, discovered/seen flags
- [ ] Browser UI refinement pass (backlog captured during play sessions)

### Phase 2 — Quest loop (done 2026-12-22)
- [x] Quest system redesigned on integer ids (QUEST_SYSTEM_HANDOFF.md —
      migration verified against the live DB)
- [x] Fresh quest content generated: 6 quests / 17 steps (batches 01-08)
- [~] `complete_quest_step` and quest pathways exercised end-to-end
      (fact-checks for kill/capture/escort/retrieve/deliver/tame landed;
      known gaps: #57 fail_quest unreachable, #107 escort-routing gap,
      #206 cell-clear kill check)

### Phase 3 — Generation system rebuild (partially done, ahead of plan)
- [x] Generation rules replaced: `database/generation/` per-table guides,
      `schema_design.json` locked standard, 21-type cell overview
- [x] Husk expansion: all 2,025 cells exist (make_husks.py, 45×45,
      verified 2026-12-23 — 1,925 husks with NULL cell_type)
- [ ] Stage A: prompt + run the pool pregeneration (names/modifiers batches)
- [ ] Stage B: write the deterministic cell assembler (cell-type
      randomization, neighbor dedupe, per-type parameters) and fill the
      1,925 husk cells
- [ ] Spot-check assembled shells region by region

### Phase 4 — Prose pass & release
- [ ] Stage C: LLM prose pass over shells (cells, npcs, items, flavor)
- [ ] Final live playtest sessions covering the full loop
- [ ] Release candidate: `run_game.sh` on a fully generated world
- [ ] Fix the P0/P1 bugs listed in NOTES.md before the release candidate

## Handoff log
- 2026-12-07: Plan of record created. Model swapped to qwen4-35b-a3b gateway
  (thinking off, new sampling). Repo pushed to mattwidmer/ai-rpg. Next: start
  Phase 1 live-play sessions.
- 2026-12-15: Gateway swapped to the live :8000 endpoint / `qwen4-35b`
  (NPC_DIALOGUE_INTEGRATION.md). Talk pathway rewired through npc_speaker.
- 2026-12-16: Quest system redesign landed (integer-id quests + stepped
  quest_steps; QUEST_SYSTEM_HANDOFF.md).
- 2026-12-21/22: Quest content batches 01-08, spell batch, puzzle system,
  random events, companion commands, hostile initiative, companion system,
  generation guide sheets (all 18 table docs filled), husk expansion to
  45×45.
- 2026-12-23: Full-repo audit completed (NOTES.md, findings #1-#219);
  stale planning docs cleaned up (this file, README, handoff banners).
