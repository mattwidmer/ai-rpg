# GAMEPLAN — January Playable Release

The plan of record for wrapping AI_RPG into a **playable release by January**.
Agreed with the team 2026-12-07. This file supersedes any earlier plan notes.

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
7. **Model:** local OpenAI-compatible gateway at `http://127.0.0.1:8090/v1`,
   model `qwen4-35b-a3b` (262k context). **Thinking is OFF.** Sampling:
   temperature 0.7, top_p 0.80, top_k 20, min_p 0.0, presence_penalty 1.5,
   repetition_penalty 1.0. Wired into `llm.py` as of 2026-12-07.
8. **Version control:** GitHub repo `mattwidmer/ai-rpg`, V5 history pushed as
   the active branch. V1–V4 stay on disk untouched as archive.

## Known inconsistencies to fix along the way

- `database/generation/world_generation.md` still documents the OLD scale
  (49 cells, 10 regions); the database holds 2,025 cells / 9 regions. The
  generation-rules refinement (Phase 3) rewrites this document anyway.
- 53 quests exist with **zero quest_steps** — the quest pathway cannot
  complete anything until steps exist (Phase 3).
- README points at `database/schema_design.json` / `database/schema.sql`;
  the files actually live in `database/generation/`.

## Phases

### Phase 0 — Setup (done or in progress)
- [x] `llm.py` pointed at the new gateway with agreed sampling, thinking off.
- [x] GitHub repo `ai-rpg` created, V5 history pushed.
- [x] This plan of record committed.

### Phase 1 — Live-play testing & fixes (now → ~Dec 14)
Play real turns in the browser and fix everything found. Test matrix —
each row exercised live, broken things fixed, then re-played:
- [ ] Movement: all directions, world edges, arrival content, chase entry/exit
- [ ] NPC interactions: talk, threaten (hostility + flight), build relations
- [ ] Combat: attack, dodge, spell casting, deaths, loot transfer, retaliation
- [ ] Critters: chase cornering, tame, companion behavior
- [ ] Economy: trade at charisma prices, equip/unequip, consume, drop/pickup
- [ ] Harvest: plants, respawn/time interaction
- [ ] Buildings: entry/exit staging, shop stock
- [ ] Time & weather: advancement, weather changes
- [ ] Second-action / multi-intent turns and clarification beats
- [ ] Map: minimap accuracy, discovered/seen flags
- Browser UI refinement pass (backlog captured during play sessions)

### Phase 2 — Quest loop (→ ~Dec 20)
- [ ] Generate/repair quest_steps for the 53 quests
- [ ] Verify at least one full quest chain live: accept → steps → complete
- [ ] `complete_quest_step` and quest pathways exercised end-to-end

### Phase 3 — Generation system rebuild (→ ~Jan 10)
- [ ] Refine generation rules; rewrite `world_generation.md` for the new system
- [ ] Stage A: prompt + run the pool pregeneration (names/modifiers batches)
- [ ] Stage B: write the deterministic cell assembler (cell-type randomization,
      neighbor dedupe, per-type parameters) and bulk-fill all 2,025 cells
- [ ] Spot-check assembled shells region by region

### Phase 4 — Prose pass & release (→ ~Jan 25)
- [ ] Stage C: LLM prose pass over shells (cells, npcs, items, flavor)
- [ ] Final live playtest sessions covering the full loop
- [ ] Release candidate: `run_game.sh` on a fully generated world

## Handoff log
- 2026-12-07: Plan of record created. Model swapped to qwen4-35b-a3b gateway
  (thinking off, new sampling). Repo pushed to mattwidmer/ai-rpg. Next: start
  Phase 1 live-play sessions.