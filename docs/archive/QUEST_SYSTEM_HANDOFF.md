> **ARCHIVED 2026-12-29 — task DONE 2026-12-16.** The integer-id quest
> migration described below was carried out and verified against the live DB.
> This is a historical handoff/spec, not an open task. Current quest rules:
> `database/generation/quests.md`, `database/generation/quest_steps.md`,
> and the fact-checks in `engine.py`. Body below is preserved as written.

# Quest System Redesign — Implementation Handoff

> **STATUS: DONE (2026-12-16).** The migration described below has been
> carried out and verified against the live DB (2026-12-23): `quests` and
> `quest_steps` match the §5 DDL exactly, all live quests carry exactly one
> `is_final` step, and fresh content (6 quests / 17 steps) replaced the
> discarded 53. **Do not re-run the migration in §8.** This document is kept
> as the design record for the locked decisions (§3) and the reward format
> (§6). The follow-up content phase (§9) also landed (batches 01-08).

**For:** the incoming agent taking over this task.
**Read this whole doc before touching anything.** It is written to be fully self-contained: it assumes you know nothing about what came before. Every design decision below is **locked** (settled with the stakeholder across 10 rounds of Q&A). Your job is **implementation, not re-design.** If something here looks wrong, flag it — do not silently change it.

---

## 1. Project context (what this codebase is)

- **Project:** `AI_RPG` — a turn-based text RPG. The world is **fully pregenerated** into a SQLite database before play; nothing is created during play.
- **Live database:** `V5/database/world.db` (SQLite).
- **Schema source of truth:** `V5/database/generation/schema_design.json` — called "the locked standard." The file `V5/database/generation/schema.sql` is **emitted 1:1 from that JSON**. If the two ever disagree, **the JSON wins** and schema.sql is re-emitted. Keep both in sync when you change the schema.
- **General table convention (most tables):** every content table is keyed by `name TEXT PRIMARY KEY`, there are **no id columns**, and cross-references are plain name strings resolved in code (not FKs). `PRAGMA foreign_keys` is irrelevant because there are no FK columns.
- **⚠️ The quest system deliberately breaks that convention.** Per the stakeholder, `quests` and `quest_steps` now use **integer surrogate ids**. Other tables keep name-keys for now (the stakeholder may add ids to them later, but that is explicitly out of scope — do not retrofit ids onto other tables).

---

## 2. The task

Redesign the `quests` and `quest_steps` tables to support a step-by-step quest system with:
- an ordered list of **steps** per quest, each DM-judged for completion;
- **per-step minor rewards/punishments** (mostly concrete game objects);
- a quest-level **main reward** and **main punishment**;
- a **quest giver** ("source") per quest line;
- a quest **lifecycle status** including a **failed** state that triggers the punishment.

The existing **53 quests are discarded** — the stakeholder explicitly chose to "start fresh and lose the old quests," and new content will be generated from scratch in a **later phase** (see §9). Your phase is **schema + migration only**.

---

## 3. Locked design decisions (the 10 Q&A outcomes)

| # | Topic | Decision |
|---|-------|----------|
| 1 | **Keying** | Integer ids for the quest system. `quests` gets `id INTEGER PRIMARY KEY`; `quest_steps` gets its own `id` plus a `quest_id` integer linking to `quests.id`. `quests.name` is kept as a **unique human-readable label**, not the key. Other tables unchanged. |
| 2 | **Source** | `quests.source` = an **NPC name** (`→ npcs.name`): the single character who gives the quest and takes it on turn-in. |
| 3 | **Two-table split** | `quests` carries: quest giver (source), main reward, main punishment. `quest_steps` carries: minor rewards/punishments (mostly concrete objects). Most steps have **no** minor reward/punishment; some do. **Every** quest has a main reward + punishment tied to finishing the final step. |
| 4 | **Reward storage** | Rewards/punishments are stored as a **JSON array of typed entries** (see §6). |
| 5 | **Completion** | **DM-judged** (via the project's "R1 question set"), not engine-auto-detected. One prose `description` field per step covers "what it is and how to pass." No structured pass-condition. |
| 6 | **Reward/punishment format** | A **combination of prose and items in one JSON structure**: each entry is either a concrete reference (item/gold/spell/weapon/armor/crafting_material) or a `prose` entry. Quest-level reward+punishment are always present; step-level are mostly empty. |
| 7 | **Status / failure** | `quests` gets a `status` field: `available \| active \| completed \| failed`. DM/engine sets it. When it becomes `failed`, the main punishment applies. Failure is **judged** (abandonment, angering the giver, timeout) — not a hard engine rule. |
| 8 | **Progress tracking** | Per-step `completed` 0\|1 flags **only** — no pointer column. The engine derives the active step as the **lowest-numbered incomplete step**; "all steps complete (including the final)" triggers the main reward. |
| 9 | **Migration** | **Start fresh:** drop both tables and recreate with the new schema. The old 53 quests are discarded. **Back up the DB first** (safety net). |
| 10 | **Scope of this phase** | **Schema + migration only.** Generating the actual new quest/step content is a separate follow-up phase (§9). This handoff doc must let the next agent proceed with zero prior context. |

---

## 4. Current state (before your work)

Live DB `V5/database/world.db`:

- `quests` — **53 rows**, old shape:
  ```sql
  CREATE TABLE quests (
      name        TEXT PRIMARY KEY,
      description TEXT NOT NULL,
      reward      TEXT
  );
  ```
- `quest_steps` — **0 rows**, old shape:
  ```sql
  CREATE TABLE quest_steps (
      quest     TEXT NOT NULL,   -- references quests.name
      step      INTEGER NOT NULL,
      cell      TEXT NOT NULL,
      prompt    TEXT NOT NULL,
      completed INTEGER DEFAULT 0,
      PRIMARY KEY (quest, step)
  );
  ```
- `schema_design.json` and `schema.sql` still describe the **old** shape — both must be updated.
- **Git:** branch `main`, ahead of `origin/main` by 2 commits. There is **one unrelated uncommitted change**: `database/generation/cell_generation_overview.md`. **Leave it alone** — it is not part of this task. Commit only your quest-system files.
- `database/generation/quests.md` and `database/generation/quest_steps.md` are **empty (0 bytes)** — they are content-generation guides meant to be filled during the content phase (§9). Not your concern this phase.
- Reference tables you'll point rewards at (all keyed by `name TEXT PRIMARY KEY`): `items`, `weapons`, `armor`, `spells`, `crafting_materials`. `npcs.name` is the source of quest givers.

---

## 5. Target schema (exact DDL)

This is the agreed end state. Apply it to the live DB, to `schema.sql`, and mirror it in `schema_design.json` (§8).

```sql
-- quests — one row per quest line. The quest system uses integer ids (breaks the
-- name-key rule on purpose). Carries the giver, the main reward/punishment, and
-- the lifecycle status.
CREATE TABLE quests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,  -- surrogate id (quest system uses ids)
    name       TEXT NOT NULL UNIQUE,               -- human-readable quest name (a label, not the key)
    description TEXT NOT NULL,                     -- what the quest is about (1-2 sentences, prose)
    source     TEXT NOT NULL,                      -- → npcs.name — who gives the quest / takes it on turn-in
    reward     TEXT NOT NULL DEFAULT '[]',         -- JSON array of typed entries — MAIN reward, paid when the final step completes
    punishment TEXT NOT NULL DEFAULT '[]',         -- JSON array of typed entries — MAIN punishment, applied when status = 'failed'
    status     TEXT NOT NULL DEFAULT 'available'   -- available | active | completed | failed (DM/engine-set)
);

-- quest_steps — ordered steps of a quest. The DM judges each step's completion
-- (R1 question set) and marks it complete; the step's minor reward pays on
-- completion, and the quest's main reward pays when the final step (and all
-- steps) are complete.
CREATE TABLE quest_steps (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- surrogate id for the step
    quest_id    INTEGER NOT NULL,                   -- → quests.id (resolved in code, no FK — project convention)
    step        INTEGER NOT NULL,                   -- step index within the quest (1, 2, 3...); UNIQUE with quest_id
    is_final    INTEGER NOT NULL DEFAULT 0,         -- 0|1 — 1 marks the LAST step of the quest (exactly one per quest)
    description TEXT NOT NULL,                      -- what this step is and how to pass it (prose; DM judges completion)
    cell        TEXT,                               -- "x,y" — the cell where this step takes place (nullable)
    reward      TEXT,                               -- JSON array of typed minor-reward entries; NULL or [] if none (most steps)
    punishment  TEXT,                               -- JSON array of typed minor-punishment entries; NULL or [] if none
    completed   INTEGER NOT NULL DEFAULT 0,         -- 0|1 — DM marks complete; triggers payout of this step's reward
    UNIQUE (quest_id, step)
);

-- Integrity guard: at most one "final" step per quest. ("Exactly one" is enforced
-- at generation time; this index prevents zero-or-multiple bugs where two are flagged.)
CREATE UNIQUE INDEX ux_quest_steps_one_final
    ON quest_steps(quest_id)
    WHERE is_final = 1;
```

**Notes on the DDL:**
- **No FK constraints** on `quest_id` or `source`, per project convention ("cross-references resolved in code, not FKs"). If the stakeholder later wants FKs now that ids exist, that's a one-line change — see §10.
- `reward`/`punishment` on `quests` are `NOT NULL DEFAULT '[]'` because every quest has a main reward + punishment. Step-level ones are nullable (most steps have none).
- `quests.name` stays `UNIQUE` so it can still be used for display/lookup, but `id` is the key.

---

## 6. Reward / punishment JSON format

A reward or punishment field is a **JSON array**. Each element is one entry. Every entry has a `type`:

| `type` | Payload | Points at |
|--------|---------|-----------|
| `gold` | `{"type":"gold","amount":<int>}` | gold quantity |
| `item` | `{"type":"item","name":"<items.name>","qty":<int, opt, default 1>}` | `items` |
| `weapon` | `{"type":"weapon","name":"<weapons.name>","qty":<int, opt>}` | `weapons` |
| `armor` | `{"type":"armor","name":"<armor.name>","qty":<int, opt>}` | `armor` |
| `spell` | `{"type":"spell","name":"<spells.name>","qty":<int, opt>}` | `spells` |
| `crafting_material` | `{"type":"crafting_material","name":"<crafting_materials.name>","qty":<int, opt>}` | `crafting_materials` |
| `prose` | `{"type":"prose","text":"<free text the DM narrates>"}` | nothing (narration only) |

**Examples**

```jsonc
// Quest main reward (paid on final-step completion)
[{"type":"item","name":"Daybreak","qty":1},
 {"type":"prose","text":"the desert's respect"}]

// Quest main punishment (applied when status = 'failed')
[{"type":"prose","text":"the Forgeborn mark you an outlaw"}]

// Step minor reward (only some steps have one)
[{"type":"gold","amount":200}]

// Step minor punishment
[{"type":"prose","text":"your contact turns hostile"}]

// No reward / no punishment
[]            // or NULL for step-level fields
```

Parse these in Python with `json.loads` (the project stores JSON as TEXT and parses in code — same convention as `drops`, `harvest`, `attack_moves`).

---

## 7. Completion & payout logic (how the engine/DM uses the tables)

This is the runtime behavior the schema is built to support. You don't implement the DM here, but the schema must make this possible:

1. **Active step** = the row for that quest with the **lowest `step` where `completed = 0`**. (No pointer column — derived.)
2. The DM presents the active step's `description` and **judges completion via the R1 question set**.
3. On a pass, the DM sets that step's `completed = 1` and **pays out that step's `reward`** (and applies its `punishment` if that specific step is failed/abandoned).
4. When the step with `is_final = 1` is completed **and all of the quest's steps are `completed = 1`** → pay the quest's **main `reward`** and set `status = 'completed'`.
5. If the quest is **failed** (DM-judged: abandonment, angering the giver, timeout) → set `status = 'failed'` and apply the quest's **main `punishment`**.

Status lifecycle: `available` (exists, not yet taken) → `active` (taken, steps in progress) → `completed` (all steps + final done) **or** `failed`.

---

## 8. Implementation plan (do these in order)

1. **Back up the DB first** (the stakeholder OK'd losing the old quests, but keep a safety net):
   ```bash
   cp V5/database/world.db V5/database/world.db.pre_quest_redesign.bak
   ```
   (Or use a timestamped backup under `V5/../backups/` if that's the project habit.)

2. **Drop the old tables** (child first; no FKs, so order is cosmetic):
   ```sql
   DROP TABLE IF EXISTS quest_steps;
   DROP TABLE IF EXISTS quests;
   ```

3. **Create the new tables** using the exact DDL in §5 (including the `ux_quest_steps_one_final` index).

4. **Update `database/generation/schema_design.json`** — replace the `quests` and `quest_steps` entries under `"tables"` with the new shape. Suggested new entries:
   ```json
   "quests": {
     "_note": "quest lines — integer-id keyed (the quest system breaks the name-key rule on purpose). One row per quest; carries the giver, the main reward/punishment, and lifecycle status.",
     "id": "INTEGER PK AUTOINCREMENT — surrogate id (quest system uses ids, not names)",
     "name": "TEXT NOT NULL UNIQUE — human-readable quest name (a label, not the key)",
     "description": "what the quest is about (1-2 sentences, prose)",
     "source": "→ npcs.name — who gives the quest and takes it on turn-in",
     "reward": "JSON array of typed reward entries (§reward format) — the MAIN reward, paid when the final step completes",
     "punishment": "JSON array of typed punishment entries — the MAIN punishment, applied when status = 'failed'",
     "status": "available | active | completed | failed — DM/engine-set lifecycle state"
   },
   "quest_steps": {
     "_note": "ordered steps of a quest; integer-id keyed. The DM judges each step's completion (R1 question set) and marks it complete; step rewards pay on completion, the quest's main reward pays when the final step (and all steps) are complete.",
     "id": "INTEGER PK AUTOINCREMENT — surrogate id for the step",
     "quest_id": "→ quests.id — the quest this step belongs to (resolved in code, no FK)",
     "step": "step index within the quest (1, 2, 3...); UNIQUE with quest_id",
     "is_final": "0|1 — 1 marks the LAST step of the quest (exactly one per quest; guarded by ux_quest_steps_one_final)",
     "description": "what this step is and how to pass it (prose; DM judges completion)",
     "cell": "\"x,y\" — the cell where this step takes place (nullable)",
     "reward": "JSON array of typed minor-reward entries; NULL/[] if none (most steps have none)",
     "punishment": "JSON array of typed minor-punishment entries; NULL/[] if none",
     "completed": "0|1 — DM marks complete; triggers payout of this step's reward"
   }
   ```
   Also consider adding the reward/punishment JSON entry format to the JSON's `_rules` or a note so future agents know the shape.

5. **Update `database/generation/schema.sql`** — replace the old `quests` and `quest_steps` DDL (and add the index) to match §5 exactly. Remember: schema.sql is emitted from the JSON, so keep them consistent (JSON wins on any disagreement).

6. **Verify** on the live DB:
   - `PRAGMA table_info(quests)` and `PRAGMA table_info(quest_steps)` show the new columns.
   - Insert a throwaway quest + two steps (one `is_final=1`), confirm the JSON defaults (`reward='[]'`), confirm `UNIQUE(quest_id, step)` rejects a duplicate, confirm the partial unique index rejects a second `is_final=1` for the same quest, then delete the throwaway rows (or keep one as a sample if the stakeholder wants it).
   - Confirm `quests` and `quest_steps` are back to 0 rows after cleanup (fresh start).

7. **Commit** only the quest-system files (`world.db`, `schema.sql`, `schema_design.json`, and this handoff doc). **Do not** stage the unrelated `cell_generation_overview.md` change. Suggested message: `Quest system: integer-id quests + stepped quest_steps with typed rewards/punishments and status`.

---

## 9. Follow-up phase (NOT this task — for awareness)

After the schema lands, the stakeholder will want **new quest content generated from scratch** to replace the discarded 53:
- Write fresh `quests` rows (name, description, source NPC, main reward/punishment JSON, status `available`).
- Write their `quest_steps` (ordered, one `is_final=1`, mostly no minor rewards, DM-judgeable descriptions).
- Fill the empty `database/generation/quests.md` and `database/generation/quest_steps.md` generation guides so the content is produced consistently.
This is a separate effort; do not start it unless asked.

---

## 10. Open items to confirm with the stakeholder (flag, don't assume)

These are judgment calls I made to keep things moving. Confirm before/while implementing:

1. **`cell` on `quest_steps`:** I kept it but made it **nullable** (the old table had it `NOT NULL`; the stakeholder's step spec didn't mention it). Some steps are conversation-only and may have no cell. Confirm nullable is desired.
2. **FK constraints:** I used **no FKs** (project convention). Now that ids exist, the stakeholder may want `quest_id INTEGER REFERENCES quests(id)` and/or `source REFERENCES npcs(name)`. One-line change if so.
3. **`status` enum + default:** I used `available | active | completed | failed`, default `available`. Confirm these exact strings and that `available` is the right initial state (vs. a "hidden/undiscovered" state — the project has a `known` concept for NPCs that quests might eventually mirror).
4. **`source` NOT NULL:** I made it `NOT NULL` per "each quest line needs a source." Confirm no quest should be discoverable without a giver.
5. **Discarded quests:** confirm the stakeholder truly wants the old 53 gone (the backup in §8.1 is the recovery path if they change their mind).

---

## 11. Quick reference — file map

| Path | Role |
|------|------|
| `V5/database/world.db` | Live SQLite DB (the thing you're migrating) |
| `V5/database/generation/schema_design.json` | Locked schema standard (source of truth) — **update** |
| `V5/database/generation/schema.sql` | DDL emitted from the JSON — **update** |
| `V5/database/generation/quests.md`, `quest_steps.md` | Empty content-gen guides — follow-up phase |
| `V5/database/batches/01_quests.json` | The old 53-quest batch (being discarded; useful as lore reference only) |
| `V5/QUEST_SYSTEM_HANDOFF.md` | This document |