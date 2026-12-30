# Tools

Standalone tools, run from the project root. Each resolves the project
root from its own location, so `database/`, `prompts/` and `web/` paths
keep working after the move into `tools/` (2026-12-29).

- `import_cell.py <batch.json> [--dry-run]` — validate and import a
  generated cell/batch JSON into `database/world.db`.
- `view_map.py [--cell x y | --block x y | --html [--pending <batch>]]` —
  terminal/HTML map viewer; `--html` writes `map.html` at the root.
- `prompt_trace.py "look around" [db-copy]` — run one turn against a
  throwaway DB copy and print every LLM call's full input.
- `cell_designer.py` — interactive cell-frame designer; writes spec JSON
  to `database/cells_design/<name>.json`.
- `designer_server.py [port]` — web cell designer (default :8766);
  serves `web/designer.html`, writes the `cells` table and spec files.
  `V5_DB=<path>` overrides the database.

Core game modules (`engine.py`, `question_tree.py`, `run_turn.py`,
`web_server.py`, …) deliberately stay at the root: they import each other
as top-level modules.
