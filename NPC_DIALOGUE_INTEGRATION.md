# NPC Dialogue Engine — Integration Notes

Status: 2026-12-15. The `npcs` schema now carries `talking_style` (added to
`database/generation/schema.sql`, `database/generation/schema_design.json`,
and the live `world.db`; Pell and Maren backfilled with engine-tested values).
The standalone engine lives in `../../npc-engine` — its context contract is
`npc-engine/schema/context_format.md`, and its design decisions are in
`npc-engine/ARCHITECTURE.md`.

Everything below still needs a human decision or a code change.

## 1. llm.py points at a dead endpoint — game LLM calls fail today

`V5/llm.py` is configured for `http://127.0.0.1:8090`, model
`qwen4-35b-a3b`, API key `e11309...`. That server is not running. The live
gateway is **radiance on `http://127.0.0.1:8000`**, model **`qwen4-35b`**,
API key `c5428bf9...` (the one `npc-engine/llm_client.py` uses). Radiance
2.8.0 accepts the game's full payload shape (`id_slot`,
`chat_template_kwargs`) unchanged, so this is a three-line config fix —
but it may be deliberate (8090 might run on the play machine), so it is
flagged, not changed.

## 2. question_tree.py — the talk pathway integration point

The talk pathway currently has an inline role-play frame (~line 945:
"You are {npc_name}. You are in your own voice.") where the DM speaks as the
NPC. Two options:

- **Replace** the inline frame with an engine call: assemble the context per
  `npc-engine/schema/context_format.md`, call `npc_engine.speak(context)`,
  route the returned turn to the narrator.
- **Feed** the engine's turn to the DM as source material instead of letting
  it improvise the same NPC's line.

Three rendering sites already print `personality` and should print
`talking_style` alongside it (whether or not the engine is wired in):

- `question_tree.py:267` — Focus NPC Details block
- `question_tree.py:954` — role-play frame "Who You Are" block
- `question_tree.py:1063` — entity detail lines (`personality: ...`)

## 3. dm_core.txt — avoid double ventriloquism

`prompts/dm_core.txt:41` tells the DM to write NPC dialogue lines itself.
Once the engine owns NPC speech, the DM prompt must say so — otherwise the
DM improvises a line for an NPC the engine just spoke for.

## 4. Timing is game-side

The engine never decides *when* an NPC speaks. Either hardcode the trigger
rules in the talk pathway, or use
`npc-engine/prompts/timing_gate_for_game.txt` (JSON verdict:
`{"speaks": bool, "reason": str}`). Benchmark data in npc-engine:
`reasoning_effort=low` costs ~0.4s average; `none` is fine for ambient turns.

## 5. Context assembly rules (from engine testing)

- **Name every character the scene might reference.** The engine is
  stateless and invents names for unnamed characters — a test run gave
  Hennet's unnamed daughter the name "Maren", colliding with the shopkeeper.
- Include SCENE (location, who is present, recent events) and TRANSCRIPT
  (player input + narration so far). The engine keeps no memory.
- **Do not pass `npc_races.description` into the context.** Engine design
  decision #8: race-level generalizations homogenize voices. The npc_races
  table stays useful for DM worldbuilding — just not for engine context.

## 6. Future NPC generation must fill talking_style

`database/generation/npcs.md` is empty (0 bytes) — the Stage C prose-pass
guidance (GAMEPLAN.md line 86) has no NPC section yet. When written, it
needs the talking_style spec:

> **talking_style** — brief an actor, not a trait sheet. Rhythm, vocabulary,
> sentence length, how much they say at once, and one or two signature
> behaviors. "Clipped and dry. A deadpan joke in every third exchange,
> delivered flat." Not "she is funny."

The player row (Matthias) is intentionally NULL — no talking style needed.

## 7. Backups

`V5/backups/` snapshots predate the ALTER TABLE. Restoring an old backup
drops the column — re-run the ALTER (and the two backfills) after any
restore from before 2026-12-15.