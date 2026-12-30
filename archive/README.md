# Archive

Deprecated code, preserved for history — do not run or revive without
reworking it against the current schema.

- `setup_quest.py` — seeder for the retired name-keyed quest schema
  (`quests.reward_gold`, `quest_steps.quest/step/cell/prompt`). It exits
  immediately with a deprecation warning. Fresh quest content goes
  through `database/batches/*.json` + `tools/import_cell.py`; the
  migration record is `docs/archive/QUEST_SYSTEM_HANDOFF.md`.
