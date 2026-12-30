#!/usr/bin/env python3
"""run_turn.py — the Dungeon Master's turn loop (V5 entry point).

Flow:
  1. question_tree.run_turn(db, player_input) — the deterministic question
     tree: R1 yes/no sheet -> engine routes pathways -> R2 value sheet ->
     engine executes in fixed order -> narrator writes the turn.
  2. the finished turn — player input and final narration — is appended to
     turn_history (engine-only; the LLM never writes it), so the next turn's
     recent-turns section sees it. One row per turn: a verbatim pair.

Usage: python run_turn.py [DB_PATH]         # interactive play
       python run_turn.py "input" [DB_PATH]  # one shot
"""

import datetime
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import question_tree

DB_PATH = HERE / "database" / "world.db"


def _log_turn(db, player_input, narration, notices):
    """Engine-side bookkeeping: the finished turn goes into turn_history."""
    cur = db.execute("SELECT x, y FROM npcs WHERE is_player=1")
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    r = dict(zip(cols, row)) if row else {}
    ts = datetime.datetime.now().isoformat()
    db.execute("INSERT INTO turn_history (ts, x, y, player_input, narration, notices) VALUES (?,?,?,?,?,?)",
               (ts, r.get("x"), r.get("y"), player_input, narration,
                json.dumps(notices) if notices else None))


def run_turn(player_input, db, extra_events=(), log_input=None):
    """Run one DM turn to completion. Returns (narration, notices).

    `notices` is the list of player-facing state-change lines (tamed, slain,
    quest step done) the engine reported this turn.

    `db` is an open sqlite3 connection (the caller owns it).
    `extra_events` are caller-resolved facts for the writer to stage.
    `log_input` overrides what the turn is recorded as in turn_history —
    used when the routed input is a neutral scene direction but the player
    really typed a command (e.g. a companion swap)."""
    try:
        narration, notices = question_tree.run_turn(player_input, db,
                                                    extra_events=extra_events)
    except BaseException:
        # A failed turn must never leave its partial engine changes in an
        # open transaction - otherwise the NEXT turn commits them, applying
        # state from a turn that never narrated anything (docs/NOTES.md #130).
        # Roll back and re-raise; the caller reports the error and the world
        # stays as it was before this turn.
        try:
            db.rollback()
        except sqlite3.Error:
            pass
        raise
    with db:
        _log_turn(db, log_input or player_input, narration, notices)
    # the EVENT and AMBUSH markers are the engine's cooldown records, not
    # player notices: they are logged above (turn_history) and stripped from
    # what the player sees
    player_notices = [n for n in notices
                      if not str(n).startswith(("EVENT — ", "AMBUSH — "))]
    return narration, player_notices


if __name__ == "__main__":
    path = DB_PATH
    one_shot = None
    for a in sys.argv[1:]:
        if a.endswith(".db"):
            path = Path(a)
        else:
            one_shot = a
    conn = sqlite3.connect(path)
    if one_shot is not None:
        narration, notices = run_turn(one_shot, conn)
        print(narration)
        for n in notices:
            print(f"[{n}]")
        conn.close()
    else:
        print("=== RPG engine — interactive DM (type 'quit' to stop) ===")
        while True:
            try:
                inp = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not inp:
                continue
            if inp.lower() in ("quit", "exit"):
                break
            print()
            print(run_turn(inp, conn))
            print()
        conn.close()
