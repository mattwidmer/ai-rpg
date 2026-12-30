# Docs

- `NOTES.md` — living audit log (2026-12-23 onward). Fixed findings are
  deleted from it, not annotated; gaps in numbering are intentional.
- `archive/` — completed plans and handoffs, preserved as written with an
  ARCHIVED banner. Do not treat them as current plans:
  - `GAMEPLAN.md` — January playable-release plan (agreed 2026-12-07,
    status 2026-12-23). Phases 0–2 landed, Phase 3 partial; its 2,025-cell
    husk claim is stale after the 2026-12-28 DB wipe.
  - `QUEST_SYSTEM_HANDOFF.md` — integer-id quest migration, DONE 2026-12-16.
  - `NPC_DIALOGUE_INTEGRATION.md` — talk pathway wired 2026-12-15/23;
    only the optional item 4 (`dm_core.txt` staged-speech guidance) was
    still open at archive time.

Generation rules live in `../database/generation/` (per-table guides,
`BRIEF.md`, `COMPENDIUM.md`, `schema_design.json` / `schema.sql`).
