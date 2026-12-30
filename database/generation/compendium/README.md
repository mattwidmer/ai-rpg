# Compendium generation

One folder per bin: `bins/<bin>/rules.md` (the confirmed rules) and
`bins/<bin>/names.json` (the filled names). Status 2026-12-29:
`first_names`/`surnames` filled (502 each); `critter_names` confirmed,
not yet filled; all other bins unconfirmed and empty.

`generate.py` is the only generator. It reuses the shared `llm.py`
client (Radiance-Omni at `http://127.0.0.1:8000`, key from `.env`),
requests batches of names (16 for first_names) in JSON mode, validates each name against
the bin's baked-in rules, drops duplicates (within the batch, against
the bin, against other bins, and against names already in the DB),
and appends only the survivors. Unconfirmed bins refuse to run.

Phase 1 is names only. Descriptions and stats are phase 2.
