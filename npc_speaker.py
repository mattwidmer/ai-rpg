"""npc_speaker.py — the NPC's speaking turn, under the npc-engine contract.

The game owns *when* an NPC speaks (routing decides the TALK pathway); this
module owns *what* they say. It assembles the engine's context from the world
database — the SPEAKING NPC block from the npcs row, the SCENE from the
snapshot, the TRANSCRIPT from recent turn history — and makes one llm.generate
call with the bundled system prompt. Returns one string: the NPC's complete
speaking turn, story prose and quoted speech, ready for the narrator.

Context contract: the sections are `== NAME ==` blocks in canonical order,
followed by an instruction line naming the speaker (see
../../npc-engine/schema/context_format.md). The system prompt is vendored at
prompts/npc_speaker_system.txt — keep it in sync with npc-engine's copy.
"""

import sys
from pathlib import Path

import engine
import llm

HERE = Path(__file__).parent
SYSTEM_PROMPT_PATH = HERE / "prompts" / "npc_speaker_system.txt"
RECENT_TURNS = 4          # transcript depth: turns shown before the current input

_system_prompt = None


def load_system_prompt():
    """The bundled NPC-speaker system prompt, read once and cached."""
    global _system_prompt
    if _system_prompt is None:
        _system_prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()
    return _system_prompt


def _npc_block(row):
    """SPEAKING NPC section: the identity every word must pass through."""
    lines = []
    for field in ("name", "race", "sex", "role", "description", "personality", "talking_style"):
        value = str(row.get(field) or "").strip()
        if value:
            lines.append(f"{field}: {value}")
    return "\n".join(lines)


def _scene_block(snap, speaker_name):
    """SCENE section: where the turn happens and who is present.

    Every character gets named — the engine invents names for unnamed
    characters, and an invented name can collide with a real NPC."""
    cell = snap["cell"]
    player = snap["player"]
    lines = [f"cell: {snap['key']}"]
    region = str(cell.get("region") or "").strip()
    if region:
        lines.append(f"region: {region}")
    terrain = str(cell.get("terrain") or "").strip()
    if terrain:
        lines.append(f"terrain: {terrain}")
    zone = str(player.get("location_in_cell") or "").strip()
    if zone:
        lines.append(f"player_location: {zone}")
    present = [f"{player.get('name')} (the player)"]
    for other in snap.get("others") or []:
        name = str(other.get("name") or "").strip()
        if not name or name == speaker_name:
            continue
        role = str(other.get("role") or "").strip()
        idle = str(other.get("idle_state") or "").strip()
        details = [d for d in (role, f"currently: {idle}" if idle else "") if d]
        present.append(f"{name} ({', '.join(details)})" if details else name)
    lines.append("present: " + "; ".join(present))
    return "\n".join(lines)


def _transcript_block(db, player_input):
    """TRANSCRIPT section: recent exchanges oldest-first, current input last."""
    rows = db.execute(
        "SELECT player_input, narration FROM turn_history ORDER BY id DESC LIMIT ?",
        (RECENT_TURNS,)).fetchall()
    lines = []
    for pinput, narration in reversed(rows):
        if pinput:
            lines.append(f"Player: {pinput}")
        if narration:
            lines.append(f"(narration) {narration}")
    if player_input:
        lines.append(f"Player: {player_input}")
    if not lines:
        lines.append("(the scene is quiet; the player has just addressed you)")
    return "\n".join(lines)


def _quest_state_block(db, row):
    """QUEST STATE section: what this NPC knows about the player's quest
    work, read straight from the rows. An NPC who gave a quest knows the
    player is working on it and what stage they are at — that is why a
    giver greets a returning player as someone expected, not a stranger."""
    name = str(row.get("name") or "").strip()
    if not name:
        return ""
    lines = []
    for r in db.execute(
            "SELECT q.name, q.status, q.description FROM quests q "
            "WHERE q.source = ? ORDER BY q.id", (name,)):
        quest, status, qdesc = r
        if status in ("completed", "failed"):
            continue
        lines.append(f"- quest '{quest}' ({status}), given by this NPC: {qdesc}")
        nxt = db.execute(
            "SELECT s.step, s.description FROM quest_steps s "
            "WHERE s.quest_id = (SELECT id FROM quests WHERE name = ?) "
            "AND s.completed = 0 ORDER BY s.step LIMIT 1", (quest,)).fetchone()
        if nxt:
            lines.append(f"  the player's next task on it, step {nxt[0]}: {nxt[1]}")
    if not lines:
        return ""
    player = db.execute("SELECT name FROM npcs WHERE is_player=1").fetchone()
    pname = str(player[0]) if player else "the player"
    lines.append(f"The player on this quest is {pname}. Names in the quest text "
                 f"(other than {pname}) belong to other people or creatures — never "
                 f"call the player by one of those names.")
    lines.append("You are the one who set them on this quest and you know what "
                 "they were sent to do. When you meet, greet them as someone you "
                 "are expecting — ask after the work, in your own voice.")
    return "\n".join(lines)


def build_context(db, snap, row, player_input):
    """Assemble the full context the engine contract expects, as one string."""
    sections = [
        ("SPEAKING NPC", _npc_block(row)),
        ("SCENE", _scene_block(snap, row.get("name"))),
        ("QUEST STATE", _quest_state_block(db, row)),
        ("TRANSCRIPT", _transcript_block(db, player_input)),
    ]
    parts = [f"== {name} ==\n{body}" for name, body in sections if body.strip()]
    name = str(row.get("name") or "").strip()
    if name:
        parts.append(f"Write {name}'s turn now, as {name}. Begin with the turn itself.")
    else:
        parts.append("Write the NPC's turn now. Begin with the turn itself.")
    return "\n\n".join(parts)


def _validate(row):
    """Warn (never refuse) over missing identity fields, engine-style."""
    name = row.get("name")
    for field in ("name", "personality", "talking_style"):
        if not str(row.get(field) or "").strip():
            print(f"[npc_speaker] warning: npcs.{field} is empty for "
                  f"'{name}' — the turn will lean on the remaining fields",
                  file=sys.stderr)


def speak_turn(db, snap, npc_name, player_input, *, use_reasoning=False):
    """One NPC's complete speaking turn, as one string.

    Raises ValueError for an unknown NPC name; LLM failures propagate like
    every other game call (the turn fails loudly, like the rest of the game).
    """
    cur = db.execute("SELECT * FROM npcs WHERE name = ?", (npc_name,))
    row = cur.fetchone()
    if row is None:
        raise ValueError(f"no npc named '{npc_name}'")
    if not isinstance(row, dict):
        row = dict(zip([d[0] for d in cur.description], row))
    _validate(row)
    context = build_context(db, snap, row, player_input)
    reply = llm.generate(context, system=load_system_prompt(),
                         use_reasoning=use_reasoning)
    return (reply["text"] or "").strip()