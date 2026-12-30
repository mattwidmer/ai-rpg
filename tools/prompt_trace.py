"""prompt_trace.py — run ONE turn against a throwaway DB copy and print
every LLM call's full input (system + prompt) in order.

Usage: python3 tools/prompt_trace.py "look around" > /tmp/prompt_trace.txt
"""
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent  # project root (tools/ is one level down)
sys.path.insert(0, str(ROOT))
DBFILE = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/v5trace.db")
if not DBFILE.exists():
    shutil.copy(ROOT / "database" / "world.db", DBFILE)

import llm as llm_mod
import run_turn as rt

COUNT = [0]
_ORIG = llm_mod.generate

def traced_generate(prompt, *args, **kwargs):
    COUNT[0] += 1
    n = COUNT[0]
    system = kwargs.get("system")
    print(f"\n{'=' * 90}\n"
          f"### LLM CALL {n} ###   prompt={len(prompt)} chars, "
          f"system={len(system) if system else 0} chars, "
          f"reasoning={kwargs.get('use_reasoning', True)}\n", file=sys.stdout)
    if system:
        print(f"--- SYSTEM PROMPT (call {n}) ---\n{system}\n", file=sys.stdout)
    print(f"--- PROMPT (call {n}) ---\n{prompt}\n", file=sys.stdout)
    res = _ORIG(prompt, *args, **kwargs)
    print(f"--- REPLY (call {n}, text={len(res['text'])} chars, "
          f"thinking={'yes' if res['thinking'] else 'no'}) ---\n{res['text']}\n",
          file=sys.stdout)
    return res

llm_mod.generate = traced_generate

db = sqlite3.connect(DBFILE)
db.row_factory = sqlite3.Row
player_input = sys.argv[1] if len(sys.argv) > 1 else "look around"

print(f"### TURN TRACE — input: {player_input!r}\n", file=sys.stdout)
final = rt.run_turn(player_input, db)   # wrapper also logs + commits turn_history
print(f"\n{'=' * 90}\n### FINAL NARRATION ({len(final)} chars)\n{final}\n")
db.close()
