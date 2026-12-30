> **ARCHIVED 2026-12-29 — talk pathway wired (2026-12-15/23).** Items 1–3 and
> 5 are closed; only item 4 (optional `dm_core.txt` staged-speech guidance)
> was still open at archive time. This is a historical integration record,
> not an open task. Current talk pathway: `npc_speaker.py` +
> `prompts/npc_speaker_system.txt`. Body below is preserved as written.

# NPC Dialogue Engine — Integration Notes

Status: 2026-12-15 (updated 2026-12-23 — item 5 re-checked and CLOSED;
item 4 re-checked and still open). **The talk pathway is wired.** The game calls the
npc-engine contract through `npc_speaker.py`; one system calls the other and
reads its output. The `npcs` table carries `talking_style` (added to
`database/generation/schema.sql`, `database/generation/schema_design.json`,
and the live `world.db`; Pell and Maren backfilled with engine-tested values).
The standalone engine lives in `../../npc-engine` — its context contract is
`npc-engine/schema/context_format.md`, and its design decisions are in
`npc-engine/ARCHITECTURE.md`.

## Done

### 1. llm.py points at the live gateway
`SERVER_URL` → `http://127.0.0.1:8000`, `MODEL` → `qwen4-35b`, radiance API
key. The whole game's LLM calls work again (they were failing against the
dead :8090 endpoint). Radiance 2.8.0 accepts the payload unchanged
(`id_slot`, `chat_template_kwargs`).

### 2. The talk pathway calls npc_speaker
`question_tree.py` TALK branch: the inline role-play frame is gone. The
branch now makes one call — `npc_speaker.speak_turn(db, snap, npc_name,
player_input)` — and stores the returned speaking turn in `talk.response`.
The old quote/first-line stripping is gone too: the engine's output is a
complete speaking turn (story prose + quoted speech), not a bare line.

- `npc_speaker.py` (new, V5 root): assembles the context from the world DB —
  SPEAKING NPC block from the npcs row (name, race, role, description,
  personality, talking_style), SCENE from the snapshot (cell, region,
  terrain, player zone, every character present, **named**), TRANSCRIPT from
  the last 4 turn_history rows plus the current input — then one
  `llm.generate()` call with the bundled system prompt. Returns the turn as
  one string. `use_reasoning=False` by default (matches the benchmarks);
  pass `use_reasoning=True` for set-piece turns.
- `prompts/npc_speaker_system.txt` (new): vendored copy of the engine's
  system prompt. **Keep it in sync with npc-engine's copy** — edits to one
  belong in both.
- Executor: the engine's turn is staged as a `STAGED SPEECH` event marked
  *final prose — place verbatim, do not rewrite*, so the narrator places the
  engine's turn instead of re-writing it in its own words. `speak_as_npc`
  remains in the engine API (registered in engine.py) but TALK no longer
  routes through it.
- `build_set3_prompt` no longer special-cases TALK; the keyed gate/value
  contract serves every other pathway unchanged.

### 3. Context assembly rules (baked into npc_speaker.py)
- **Every character present is named** in the SCENE block — the engine
  invents names for unnamed characters, and an invented name can collide
  with a real NPC (observed: "Maren" collision in testing).
- TRANSCRIPT carries the last turns so the NPC reacts to what happened.
- **`npc_races.description` is never passed** into engine context (engine
  design decision #8: race-level generalizations homogenize voices). The
  race name goes in the SPEAKING NPC block as background only — the system
  prompt forbids using it as a source of behavior.

## Still open

### 4. dm_core.txt — narrator guidance for staged speech
The STAGED SPEECH event carries its own "place verbatim" instruction, which
is enough for the writer to comply in practice. If staged turns ever get
paraphrased, the durable fix is a line in `prompts/dm_core.txt` telling the
narrator that events marked final are placed verbatim.

### 5. Future NPC generation must fill talking_style — CLOSED 2026-12-23
`database/generation/npcs.md` is written (6.5 KB) and covers talking_style
("brief an actor, not a trait sheet") and the sex column. The spec below is
kept for reference; the guide already implements it:

> **talking_style** — brief an actor, not a trait sheet. Rhythm, vocabulary,
> sentence length, how much they say at once, and one or two signature
> behaviors. "Clipped and dry. A deadpan joke in every third exchange,
> delivered flat." Not "she is funny."

The player row is intentionally NULL — npc_speaker warns on
stderr but still generates (the turn leans on personality).

### 6. Timing is game-side
Routing already decides *when* an NPC speaks (the TALK pathway fires on a
player's talk action). If ambient/prompted speech is ever wanted, use
`npc-engine/prompts/timing_gate_for_game.txt` (JSON verdict:
`{"speaks": bool, "reason": str}`). Benchmark data in npc-engine:
`reasoning_effort=low` costs ~0.4s average; thinking-off is fine for
ambient turns.

### 7. Backups
`V5/backups/` snapshots predate the ALTER TABLE. Restoring an old backup
drops the column — re-run the ALTER (and the two backfills) after any
restore from before 2026-12-15.