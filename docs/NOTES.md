> **Moved to `docs/` 2026-12-29** (was root `NOTES.md`). Living audit log —
> still active; fixed findings are deleted from it, not annotated. Paths in
> the body below are as written on 2026-12-23; tools moved to `tools/` and
> plan/handoff docs to `docs/archive/` on 2026-12-29 (see `docs/README.md`).

# V5 Audit Notes

Autonomous review of documentation + code for bugs, oversights, improvements.
Started 2026-12-23. Each finding: severity (BUG / OVERSIGHT / IMPROVE), location, description.
Order: appended as work progresses.

---

## Findings

### High-confidence bugs found in first pass (llm.py, question_tree.py, engine.py, web_server.py)

1. **BUG (engine.py, move_player): variable `d` clobbered.** In `move_player`, `d` holds the direction letter ("N"), but the escort-follow loop rebinds `d = str(desc or "").lower()` inside `for (desc,) in db.execute(...)`. Python keeps the last binding, so after any escort-step query the loop variable is an escort description, not the direction. Harmless *today* only because `d` is not used after the loop — but it's a latent bug and a trap for the next edit. Rename the loop variable.

2. **RETRACTED (was: engine.py attack() string/table confusion).** Re-verified:
   in `attack()`, `attacker, arow = _find_combatant(...)` — `_find_combatant`
   returns `(table, row)`, so `attacker`/`target` ARE table names ("npcs"/
   "monsters") and the `== "npcs"` comparisons are CORRECT. Empirical test on
   a DB copy: strength 1→7 dmg, 4→9, 10→14 (multiplier 1+str/10 works);
   weapon bonus path also fine. No bug. (Keep this note as the record of the
   false alarm — the naming is confusing enough to misread twice.)

3. **RETRACTED (follow-on of #2).** Same resolution: `target == "npcs"` is a
   table comparison and works. NPC victims get fort/armor reduction; monsters
   get their fortitude column. No bug.

4. **BUG (engine.py, _handle_death): `DELETE FROM monsters` on death, but `UPDATE monsters SET current_hp=0` runs first — fine — yet the *retaliation/initiative* code and `_check_kill` re-query by name.** Deleting the row means a quest kill-step check ("alive monsters in cell") works, but the KILL loot for monster drops only moves `crafting_materials` rows that exist in that table; `drops` referencing anything else is silently skipped (documented behavior, but worth noting: `setup_quest.py` seeds drops "Bone Shard"/"Rusted Blade" — those only transfer if they exist as crafting_materials rows).


6. **BUG (engine.py, _pay_entries crafting_material qty>1): inserts with hard-coded column list** `(name, description, value, effect, holder, stat_bonuses, enchanted)` — if the crafting_materials schema gains a column this INSERT breaks; also `enchanted` literal 0 placed in the wrong positional slot? Check: columns list has 7 names, VALUES has 7 placeholders — OK. But ` enchanted` default 0 with `stat_bonuses="{}"` assumes those columns exist in every deployment (they were added later via ALTER — schema.sql must match).

7. **BUG (engine.py, equip_to old-item return): `_set_holder(db, old_table, old, npc_n)` puts the *replaced* item back into the NPC's inventory rather than to the floor** — that's deliberate ("back to inventory"), fine, but note `old` is matched by name only; if the slot holds a stale name (item renamed by enchantment without slot update), `_find_item` misses and the old item is orphaned. enchant_item does update slot refs, but only for `npcs` rows — items held *by other holders* referencing the old name are not updated (holder rows keep stale names).

8. **BUG (question_tree.py, TALK focus): `resp.lower()` crash risk.** In run_turn TALK branch: `r2["talk.response"] = resp if resp.lower() not in (...)` — if `speak_turn` returns None (llm returns None text), `.lower()` raises AttributeError. npc_speaker returns `(reply["text"] or "").strip()` so it's "" not None — OK, but the comparison list includes `""` and the guard then sets "" — fine. Minor.

9. **BUG (question_tree.py, `_build_player_line`): `json.loads(p.get("spells_known") or "[]")` unguarded.** If spells_known contains invalid JSON (generation tolerance), this raises and kills the whole turn (Set 1 build). engine._get_json_list has a tolerant fallback; the prompt builders don't. Same for `attack_moves` (guarded by isinstance filter but not by JSON parse — actually `json.loads(p.get("attack_moves") or "[]")` is unguarded too).

10. **BUG (question_tree.py, SET1 zone update): `db.execute("UPDATE npcs SET location_in_cell=? ...")` runs BEFORE any pathway executes, and is not rolled back if the turn later fails** (e.g. StageFailed in Set 2/3, or the write stage). The zone move persists even though the turn aborted. Also autocommit: sqlite3 default isolation means each execute in autocommit-off mode needs a commit — run_turn.py commits only `_log_turn` via `with db:`; but engine functions like move_player do db.execute without commit... check: python sqlite3 in default mode opens a transaction on INSERT/UPDATE and the `with db:` in run_turn._log_turn commits everything. So engine changes DO get committed when _log_turn's `with db:` block exits. But if Set 2 raises StageFailed, no commit happens → the zone update is lost? Actually connection stays open; uncommitted changes remain in the transaction; the next `with db:` commits them. So a failed turn's zone update leaks into the *next* successful turn's commit. Messy transaction semantics worth documenting/fixing: engine relies on the caller's commit.


12. **BUG (web_server.py): npc_comps lists ALL non-hostile NPCs as companion choices**, not just ones eligible/known — `SELECT name, active FROM npcs WHERE is_player=0 AND is_hostile=0` — that's every NPC in the world (the whole table). The suggestion list will be flooded. Probably intended to be scoped (e.g., known or same-cell or already-active). Also /companion <name> can activate any NPC anywhere in the world.

13. **BUG (engine.py set_active_companion): activates ANY npc regardless of cell** — the companion teleports to the player's cell (x,y set) from anywhere in the world. Possibly intended ("starts in the player's cell"), but combined with #12 lets the player summon any NPC. Flag for stakeholder.

14. **BUG (run_turn.py `_log_turn`): reads player x,y AFTER the turn** — fine (records final position), but `notices` JSON contains AMBUSH/EVENT markers that _events_last_fired/_hostile_cooldowns parse from turn_history.notices. If narration fails but log succeeds... ordering is fine. However `_log_turn` is called with `with db:` — if the engine already left an open transaction with partial changes and the write stage raised, nothing is committed (see #10).

15. **OVERSIGHT (engine.py): `advance_time` only ticks plants in the player's cell.** Cooldowns elsewhere in the world never advance — plants in other cells stay on cooldown forever unless the player stands there. GAMEPLAN lists "Harvest: plants, respawn/time interaction" as a test row; this design means world-wide time doesn't tick. Also `turns` arg is always 1 from the router; Set 2's `time.duration` phrase is narration-only.

16. **OVERSIGHT (engine.py): no HP/MP regeneration anywhere.** No rest mechanic heals; `HEALED` only from spells. Death is permanent per world_theme, but there's no revive or healing item effect (`consume_item` deletes the row and does nothing with `effect`).

17. **OVERSIGHT (engine.py building_entry): returns "STAGED" only — no interior/exit state.** The player's x,y never change when entering a building; interior is prose only. README claims "Buildings: entry/exit staging" works — it's staging, no state. Also `interior` text is truncated to 60 chars in context.get_compact_cell_summary with a hardcoded "..." even when shorter (`.rstrip()` then `...` appended unconditionally when truthy — check: `f"[interior: {...[:60].rstrip()}...]"` always appends "..." — cosmetic bug).

18. **OVERSIGHT (question_tree.py): `_parse_gate_answer` on `v2(...)` for non-primary pathways** — co-firing pathways without gates fizzle by design (documented), fine.

19. **BUG (question_tree.py QUEST branch): `parts[2]` step parse.** `s1["quest"] = f"y;{name};{step}"` — if the quest *name* contains a semicolon or the step string contains spaces, split breaks. Model output "y;Quest;3" is fine; "y;Quest name;step 3" → snum="step 3" not isdigit → falls to active-step resolution which requires exactly one open step in cell. Acceptable but fragile.

20. **BUG (question_tree.py): QUEST fired check `_parse_affirmation(a.get("quest-step"))`** — quest pathway fires even when `quest.confirmed` gate is absent because QUEST has no Set 3 fields (build_set3_fields returns [] for QUEST) → `v2("quest.confirmed")` is "" → `_parse_gate_answer("")` returns (None, "") → `ok is False` is False → proceeds to complete the step with only Set 2's quest.done. Wait — Set 2 has quest.done; r2["quest.confirmed"] set from s2. OK so quest.confirmed comes from Set 2. Fine.

21. **BUG (engine.py complete_quest_step): step-order check uses `step_n - 1` existence** — if steps are numbered 1,2,3 and step 2 missing, `prev` for step 1 is None → allowed. Minor.

22. **BUG (engine.py complete_quest_step): `_check_report` requires the giver's name in the player's words** — "return to" markers include generic phrases; a talk-step whose giver is never named in the player's input is refused even when the player is talking TO the giver (Set 1 routes talk by scene name, but player_words is raw input). If the player says "I tell him about the skeleton", the step is refused although the TALK pathway addressed the giver. Real friction point.

23. **IMPROVE: `_names_in` substring matching** — NPC/monster/item names shorter than or contained in common words cause false positives ("Ash" in "crash", "Tom" in "tomorrow"). Quest fact-checks will mis-detect. Use word-boundary matching.

24. **BUG (engine.py _check_kill): refuses when ANY alive monster is in the cell even if the step names a different target** — "clean out" style steps OK, but a kill step naming monster A while monster B lives in the cell is refused ("A still stands" only if named; else "…still stands in this cell" generic refusal listing all). Actually if the named target is dead but another lives, `named` is empty → falls to generic refusal. That makes multi-monster cells block all kill steps until the cell is clear. May be intended ("clean out") but contradicts per-target kill steps.


26. **BUG (llm.py): no retry/timeout handling** — a 300s timeout or 5xx raises and kills the turn mid-pipeline (engine changes may be half-applied, see #10). At minimum the web server should return a clean error; currently a requests exception propagates as 500 with the engine transaction left open.

27. **OVERSIGHT (context.py get_static_world_info): hard-coded 7-column unpack for regions** — `dict(zip(["name","ruling_race",...], r))` breaks if regions table column order changes. Same pattern in several places; fragile but consistent.

28. **BUG (question_tree.py `_scene_name_set`): includes inventory items of player?** — discards player name but includes `snap["inventory"]` names; fine. But `names.update(r.get("name") for r in snap.get(group, ()))` — `floor` group rows are item dicts; ok.

29. **IMPROVE (question_tree.py): SET1 "empty sheet" retry heuristic** `any(nm.lower() in low_input for nm in allowed)` — substring match again ("cat" in "concatenate"); false positives cause pointless retries.

30. **BUG (engine.py resolve_chase): no positional/state change** — chase result is pure text; a "CHASE CAUGHT" doesn't move the chasee or start combat. Documented as fiction beat? README says "critters are never caught — a faster chaser corners them" — consistent. But caught *NPCs/monsters* also don't change state. Possibly intended.

31. **OVERSIGHT (engine.py): `speak_as_npc`/`npc_action` are dead code** (TALK no longer routes through them) — kept per NPC_DIALOGUE_INTEGRATION notes; fine but flagged.

32. **BUG (engine.py FUNCTIONS registry missing `attempt_puzzle`, `puzzle_step_for`, `maybe_random_event`, `maybe_hostile_initiative`, `puzzle_solved`)** — debug CLI can't call them; also `resolve_name`... not engine. Minor.

33. **README drift:** README says schema files live at `database/schema_design.json`/`schema.sql`; actual location `database/generation/`. GAMEPLAN already notes this. Also README's turn description ("10 questions ... nine categories") is stale vs current SET1_WORKSHEET (14 rows incl. command/cast/zone/puzzle/enchant). README "Up to four model calls" — TALK turns make 3 (Set1, Set2, npc_speaker) + write = 4; ok.

34. **BUG (setup_quest.py): stale — inserts into OLD quests schema** (`reward, reward_gold` columns, `quest_steps.quest` text key, `attack_moves` table). After the quest redesign (integer ids), this script fails. It's also run from wrong cwd (`sqlite3.connect('world.db')` — relative path; file lives in database/). Dead/misleading tool.

35. **BUG (play.py reset_player): sets `equipped_weapon='Worn Shortsword'` and `armor_chest='Linen Tunic'`** — hard-coded item names that may not exist; also doesn't reset inventory/quest state; "--new" wipes turn_history (cooldown records) but leaves tamed critters, hostility, dead monsters dead. "Fresh start" is not fresh.

36. **BUG (play.py show_startup): hard-coded "WINDSWEPT PLAINS" banner** — world has 9 regions; banner lies.

37. **IMPROVE (run_turn.py arg parsing): `if a.endswith(".db")`** — an input string ending in ".db" is treated as a path. Edge case.

38. **BUG (web_server.py /action): `question_tree.stage_hook` set/reset without lock** — TURN_LOCK serializes actions so OK; but stage_hook is module-global and the finally sets None even on error — fine.

39. **OVERSIGHT (engine.py maybe_hostile_initiative): cooldown keyed by striker name parsed from notice "AMBUSH — {name} strikes"** — a name containing " strikes" breaks parsing; also names are not sanitized. Minor.

40. **BUG (engine.py _events_last_fired parses event name via split(":",1)[0])** — event names containing " — " or ":" misparse; same class as #39.

41. **CONFIRMED (engine.py trade — one-sided charisma):** verified on a DB
    copy: buying a 20g tonic from Maren costs 19g at her charisma 1 and
    10g at charisma 10 — but when the PLAYER sells, the price is the same
    19g regardless of the player's charisma (19g at cha 1 AND cha 10; the
    buyer NPC's charisma is irrelevant to what the player receives...
    actually the buyer's charisma sets the price the SELLER receives —
    the player-as-seller got 19g with player cha 1; the formula always
    keys on the seller's charisma). Net effect: the player's own charisma
    never improves prices in either direction. README's "charisma-adjusted
    prices" is only half-true. Decide the intended model (e.g. min of both
    sides, or player-charisma discount on buys / markup on sells) and fix
    or document.


42. **BUG (engine.py _cap_current_to_max): `if cur_hp and cur_hp[0] is not None`** — `cur_hp` is a row tuple; truthiness of a 1-tuple is always True; harmless but sloppy. If current_hp is 0, `cur_hp` row is truthy (tuple non-empty) — fine.

43. **OVERSIGHT (no tests, no CI)** — GAMEPLAN explicitly chose live-play testing; note as accepted risk but static issues above show value of a small smoke-test harness on a DB copy.

44. **BUG (question_tree.py build_set2_prompt): `active` includes "command" key but SET2_CATEGORY_SCHEMA has "command" — ok. But `cast` category shape uses `target` while SET1 cast question says "at a PERSON or CREATURE" — attack spells routed through combat; ok.

45. **BUG (engine.py attack: dodge check `random.randint(1,100) <= dodge`** — dodge 10% → hits 90%? randint 1..100 ≤ 10 → 10% dodge. Correct.

46. **IMPROVE (engine.py _get_dodge_percent): monsters flat 10 regardless of agility column** — monsters HAVE an agility column (setup_quest seeds agility 4) but `_get_dodge_percent` ignores it for non-npcs ("Monsters have no stats — basal dodge only"). Comment is wrong; monsters do have agility. Use it.

47. **BUG (question_tree.py `_build_cell_table_light` quest givers: `SELECT source FROM quests WHERE name=?` uses exact match while quest names are matched elsewhere case-insensitively (engine._get_row_by_name uses NOCASE)** — inconsistent casing rules can fail to name a giver.

48. **OVERSIGHT (designer_server.py / cell_designer.py are untracked, unreviewed in git)** — note only.

49. **BUG (engine.py enchant_item: `int(enchantment_damage)` when stat_bonuses invalid returns error AFTER backup row already inserted** — backup written before validation of stat_bonuses; a failed enchant leaves an orphan backup row. Also the `stat_bonuses` type check happens after `sets.append("enchantment_damage=?")` built — returns error string but DB already has backup insert (uncommitted? db.execute within caller transaction... engine never commits; caller commits later — so orphan only if committed by a later _log_turn `with db:`. Actually the error return means no further executes; the backup INSERT is in the open transaction and WILL be committed by run_turn's `with db:`. So yes, orphan backup rows on bad enchant args.

50. **BUG (question_tree.py ITEM give-to fallback scans `actions.values()` for ANY cell NPC name** — with multiple items in one action map, item A's recipient scan can pick up item B's recipient name. Minor cross-talk.

51. **IMPROVE (context.py get_recent_turns_block / question_tree._recent_turns_block duplicate logic)** — two implementations of "recent turns" with different formats (one includes ts/x/y, one doesn't). Consolidate.

52. **BUG (engine.py move_player: pet follow only moves pets whose `cell` == old player cell AND active=1** — a tamed pet left behind in an earlier cell (set_active_pet keeps old pet where it stands) has active=0 so won't follow — correct. But an active pet whose cell was manually edited desyncs. Fine.

53. **OVERSIGHT (engine.py: no `db.commit()` anywhere in engine functions; all persistence depends on run_turn.py's `with db:` after the whole turn.** A crash mid-turn leaves a partial transaction that the *next* turn commits — state from a failed turn can silently apply later. Recommend explicit per-turn transaction control (BEGIN/COMMIT/ROLLBACK) around run_turn.

54. **BUG (question_tree.py run_turn: `snap = take_snapshot(db)` re-read after execution, but `events` detail_zones loop uses `s1` names resolved against post-execution DB — a moved/killed entity's zone may be wrong; minor.

55. **IMPROVE (llm.py): logs every prompt to llm_log.jsonl unbounded (currently 25MB).** Add rotation or a size cap.

56. **BUG (web_server.py build_state: `p = db.execute(...).fetchone()` then `dict(p)` with row_factory=sqlite3.Row — fine. But `engine._find_item(db, item_name)` returns (None, None) when missing → see #11.

57. **OVERSIGHT (engine.py fail_quest is never wired to any router pathway)** — quest failure is DM-judged per handoff doc §7.5, but nothing in question_tree can fire fail_quest. The punishment path is unreachable in play. Flag: either wire a pathway or document as manual.

58. **BUG (question_tree.py: `_extract_notice` cuts at first " ("** — notices like "CAN'T AFFORD — ..." contain " (25 gold)" etc.; cut is intended. But "Moved X from A to B" notice includes parentheses? fine.

59. **IMPROVE (engine.py search_db/get_entry_info scan EVERY table fully per call** — O(world) scans; dead code in V5 (no tool registry) but still in FUNCTIONS for CLI.

60. **BUG (engine.py `attack` when attacker is a monster/npc and target is player: `_handle_death` for player death** — player HP ≤ 0: `ttable == "npcs"` branch moves ALL player inventory/gold to the killer and deletes nothing (no player delete) — player row stays with current_hp ≤ 0, gear transferred to the monster. No death/respawn handling for the player at all. GAMEPLAN says death is permanent; there's no game-over flow. Major oversight.


### Verified against live DB (2026-12-23)

- Quest schema in world.db matches QUEST_SYSTEM_HANDOFF §5 exactly (integer ids,
  ux_quest_steps_one_final index present). 6 quests, 17 open steps, all status
  'available'. Puzzle (1), random_events (31) tables populated. Player row:
  Matthias @ (0,-1).
- **BUG (web_server.py, confirmed #11):** `found = engine._find_item(...)`;
  `if found is None: continue` never fires because _find_item returns a tuple;
  `_, irow = found` then `irow.get(...)` → AttributeError → /state 500 whenever
  an equipped slot references a missing item row. Fix: `if not found[1]: continue`.
- **BUG (designer_server.py): serves `web/designer.html` which does not exist**
  (web/ contains only index.html). The cell-designer web app 404s at `/`.
  Also `database/cells_design/` does not exist (cell_designer.py writes there —
  presumably created on demand; check os.makedirs in the rest of the file).
- **CONFIRMED (#57):** `fail_quest` is never referenced by question_tree.py,
  play.py, or web_server.py — quest failure/punishment is unreachable in play.
- **CONFIRMED (#34):** setup_quest.py writes the OLD quests schema
  (reward/reward_gold columns, quest_steps.quest text key, attack_moves table)
  — it now fails against the live DB. Delete or rewrite.
- **Note (web/index.html):** companion suggestions come from
  `state.companions.npcs`, which web_server builds from ALL non-hostile NPCs
  in the world (see #12/#13) — the suggestion pool and /companion can summon
  any NPC anywhere. Confirm intent with stakeholder.

### Second pass (docs, schema, designer tools, world content)

61. **OVERSIGHT (world content vs GAMEPLAN Phase 3/4):** the DB holds 2,025
    cells but only 7 npcs, 4 monsters, 12 critters, 8 plants, 10 items,
    3 weapons, 2 armor, 6 quests/17 steps, 1 puzzle, 31 random events.
    Phase 1 live-play testing is effectively running on a near-empty world —
    consistent with the plan's order, but worth tracking so test feedback
    isn't over-fit to empty cells.
62. **OK (verified):** schema.sql and schema_design.json quest entries match
    the live DB and QUEST_SYSTEM_HANDOFF §5 exactly. GAMEPLAN's "known
    inconsistencies" list (old scale doc, 53 zero-step quests, README schema
    paths) is partly stale: quests.md/quest_steps.md/npcs.md are now filled,
    and the DB has the new quest schema. GAMEPLAN should be updated to
    reflect Phase 2 progress (quest steps exist now).
63. **BUG (cell_designer.py, name validator inverted):** the validator for the
    design file name is
    `lambda s: (bool(re.sub(r"[^a-zA-Z0-9_\-]", "", s.strip())), re.sub(...))`
    — `bool(...)` of the *cleaned* string: a name of only invalid chars
    ("!!!") cleans to "" → False → rejected (good), but any name with at
    least one valid char passes even if it needs cleaning (intended), while
    the error message never shows. Actually the real bug: a name like
    "my design!" is accepted and cleaned — fine; but the *default* path:
    `ask(..., f"cell_{x}_{y}", validator)` — if the user types nothing,
    default is used WITHOUT validation (ask returns default when raw empty
    and default is not None, skipping the validator). Harmless here since the
    default is already clean. Low severity, but the validator/return pair is
    confusing and the first tuple element is meaningless.
64. **BUG (designer_server.py /api/cell):** `INSERT OR REPLACE INTO cells`
    on an existing cell row **wipes columns not in the column list** —
    REPLACE deletes the old row and inserts a new one; any cells column
    outside (x,y,region,terrain,cell_type,discovered,seen,layout,
    zone_descriptions) is lost. Today cells has exactly those columns, so
    it's safe *now*, but it's a landmine if a column is ever added (and the
    schema is "locked" but evolving). Use UPDATE-then-INSERT instead.
65. **OVERSIGHT (designer_server.py):** `_build_layout` uses `chr(65+i)` node
    ids — with >26 zones it would collide, but zones are capped at 3, fine.
    The `blocked` handling marks `-X->` edges; `zone_names()` in
    question_tree/engine parses ALL `[...]` labels including the entry node —
    consistent.
66. **IMPROVE (designer_server.py):** no auth/binding beyond 127.0.0.1 —
    fine for local, note only.
67. **BUG (import_cell.py):** `INSERT OR REPLACE` per row — re-importing a
    cell JSON silently REPLACES live rows, wiping play-modified state
    (holder, current_hp, tamed, solved...). For a pregeneration tool that is
    run again after play started, this is data loss. Add a --dry-run or
    refuse when the DB has play state (turn_history non-empty).
68. **IMPROVE (import_cell.py):** errors per row are printed but the import
    continues and commits the rest — partial imports leave cells
    half-populated with no summary of failures at the end. Collect and
    report; consider one transaction.
69. **BUG (prompt_trace.py):** `rt.run_turn(player_input, db)` returns a
    TUPLE `(narration, notices)`; the script prints `final` — prints the
    tuple repr, and `len(final)` counts both strings. Cosmetic but wrong.
    Also the usage line says `python3 prompt_trace.py "look around"` but
    argv[1] is the input and argv[2] is the DB — matches docstring, fine.
70. **BUG (play.py):** `--new` resets position/HP/gold but NOT: quest
    status/steps, tamed critters, hostile flags, dead monsters (rows are
    deleted — unrecoverable), harvested plants, moved items, turn
    timestamps. "Fresh start" misleads. Also reset_player hard-codes
    equipment names that must exist in weapons/armor tables.
71. **OVERSIGHT (engine.py): no death/defeat handling for the player**
    (see #60 above — player HP can go ≤ 0; nothing happens; game continues
    with negative HP; `_check_kill`-style queries treat ≤0 as dead for NPC
    checks but the player row persists). GAMEPLAN says "death is permanent"
    but no game-over exists. Decide and implement (or document).
72. **IMPROVE (engine.py attack/cast_spell):** damage formula uses
    `int(dmg)` AFTER reductions with `max(1, ...)` — a 0-damage move still
    deals 1. Fine, but `move_row["damage"] or 0` then max(1,...) means a
    deliberately 0-damage move can't exist. Note only.
73. **BUG (engine.py cast_spell): MP is deducted BEFORE target validation**
    for attack spells — refund path exists for "no valid target", good; but
    if the spell has BOTH heal and damage columns (schema allows both to be
    non-null), heal wins silently. Note.
75. **IMPROVE (engine.py _get_dodge_percent):** monsters ignore their
    `agility` column (schema says agility 1-10 "used by the general chase
    speed comparison" — chase uses it, dodge doesn't). Intended? Comment
    claims monsters have no stats, but the column exists. Reconcile.
76. **OVERSIGHT (question_tree.py): SET1 worksheet says "enchant" question
    checks the player's known spells for "enchant" substring** — a spell
    named e.g. "Enchantment" works, but the enchanter-NPC fallback matches
    "enchant" in name/race/description — a description containing
    "enchantment" makes any NPC an enchanter. Loose matching; tighten to
    role or an explicit column.
77. **BUG (question_tree.py run_turn): `a["attack.move"]` set from Set 2, but
    Set 3 COMBAT fields can also produce `enemy.move`/`enemy.counter` —
    when COMBAT is NOT primary (co-firing), the executor's
    `move_or_spell = v2("attack.move") or a["attack.move"]` reads Set 2's
    value — OK — but `enemy.counter`/`enemy.move` are only asked of the
    PRIMARY combat; co-firing combats fizzle (documented). Consistent.
78. **IMPROVE (question_tree.py): `_run_set1` prints full s1 JSON to stderr
    every turn** — noisy for long sessions; gate behind a debug flag.
79. **BUG (context.py render_chunk "region:"/"race:"):** returns
    `r['description']` but regions table has NO description column (it has
    environment/climate/etc.) — `r['description']` raises sqlite3.IndexError
    for region chunks. Check: regions columns are name, ruling_race,
    environment, climate, major_export, player_relations,
    positional_relationships — no `description`. **Confirmed bug** (would
    crash if any code ever requests a region: chunk; currently unused by
    the turn pipeline, but render_chunk is a public API).
80. **IMPROVE (context.py get_static_world_info):** `SELECT *` + hard-coded
    7-name zip — see #27; also unused by the current pipeline (build_write
    prompt uses render_chunk("player") only). Dead-ish code.
81. **OVERSIGHT (npc_speaker.py):** `_quest_state_block` runs one query per
    quest per speaker — fine at 6 quests; note for scale.
82. **ROBUSTNESS (npc_speaker.py speak_turn):** `SELECT * FROM npcs WHERE
    name = ?` is case-sensitive while the rest of the stack resolves names
    NOCASE. In practice the router canonicalizes names against DB rows
    (_canon_name), so the exact match holds — but any future caller that
    passes a user-typed name raises ValueError mid-turn. Make it NOCASE
    for consistency.
83. **IMPROVE (npc_speaker.py):** RECENT_TURNS=4 vs context.RECENT_TURNS=5 —
    two different transcript depths in two places; consolidate or document.
84. **OVERSIGHT (llm.py):** `id_slot: 0` pins slot 0 — with the web server's
    TURN_LOCK only one turn runs at a time, fine; but prompt_trace or any
    parallel caller would collide. Note.
85. **BUG (llm.py):** `presence_penalty=1.5` is high for JSON-mode sheet
    calls (Set 1/2/3) — repeated key names in a JSON object may be
    discouraged; the model still emits keys (json_mode enforced), but
    presence penalty on structured output is unusual. Consider 0 for
    json_mode calls. (Empirical — flag, don't change.)
86. **OVERSIGHT (run_turn.py):** `with db:` around _log_turn commits the
    whole turn's transaction — including engine changes made even when the
    WRITE stage later fails? No: _log_turn runs after run_turn returns
    (write already done). But engine changes from a turn whose Write stage
    raised are left uncommitted in the open transaction and will be
    committed by the NEXT turn's `with db:` (see #10/#53). Real inconsistency.
87. **IMPROVE (web_server.py):** `/state` builds summaries for every
    discovered cell on every request (get_compact_cell_summary per cell —
    multiple queries each). At 2,025 cells with most discovered this is
    heavy; cache or compute on demand.
88. **BUG (web_server.py build_state):** `npc_comps` includes hostile=0
    filter only — see #12. Also `pets` list shows ALL tamed critters world-
    wide (fine for /pet semantics).
89. **OVERSIGHT (web/index.html):** not reviewed line-by-line; the
    suggestion pool depends on state.companions (see #12). Flag for the UI
    refinement pass.
90. **IMPROVE (engine.py FUNCTIONS):** add attempt_puzzle, puzzle_solved,
    maybe_random_event, maybe_hostile_initiative, resolve_name-adjacent
    debug helpers; the CLI is the only test surface GAMEPLAN allows, so a
    complete registry matters.
92. **OVERSIGHT (engine.py): no way to heal NPCs other than spells**; no
    resting restores HP/MP (advance_time does nothing to HP). Combined with
    #16: attrition death spirals are possible with no recovery path.
93. **IMPROVE (question_tree.py): CLARIFY beats accumulate as events but
    SET2/SET3 stages already ran** — a fully-clarified turn still spends up
    to 4 model calls. Acceptable; note for cost optimization.
94. **BUG (engine.py complete_quest_step): `_pay_entries` for step rewards
    runs BEFORE the completion check** — if the step reward pays and THEN
    the quest completes, both payouts happen (intended). But if
    `_pay_entries` raises (bad JSON in reward), the step is already marked
    completed=1 and the transaction may commit a half-paid step. Wrap
    payout+mark in careful ordering or validate JSON at generation time.
95. **OVERSIGHT (quest generation guides):** quests.md/quest_steps.md exist
    now (4.3k/4.7k bytes) — verify they document the typed reward format
    from HANDOFF §6 (spot-check later).
96. **BUG (question_tree.py): `focus` for TALK uses `names[0]` but TALK can
    name multiple NPCs (`a["talk"] = "y;A;B"`); only focus[0] speaks, yet
    the TALK executor loops over ALL named npcs and stages `said` for each
    — multi-NPC talk gives every NPC the same player-input echo with one
    npc_speaker call.** Look: executor TALK branch loops `for who in
    names` staging each; only focus[0] got a speak_turn. The others get a
    beat with the player's words but no NPC voice. Inconsistent — either
    restrict talk to one target or call speak_turn per target.
97. **IMPROVE (engine.py relocate_npc):** moves the NPC's location_in_cell
    but NOT x,y — correct (in-cell move), but the active-pet relocation
    block uses `_get_field(row, "x") == prow[0]` where row is the NPC —
    fine. Note: FLED_ZONE "the far side of the cell" is not a charted zone
    name — zone-marked scenes will show it under "(unplaced)". Minor.
98. **OVERSIGHT (database/batches/make_husks.py, cells_log.sql):** batch
    tooling not reviewed; check make_husks.py for the same stale-schema
    class of bugs as setup_quest.py.

### Empirical confirmations (run on /tmp copies, live DB untouched)

- **#2/#3 RETRACTED after empirical test:** damage scaled correctly with
  strength (7/9/14 for str 1/4/10). `attacker`/`target` in attack() are
  TABLE names from `_find_combatant`, so the `== "npcs"` guards are correct.
  The code is confusing (a variable named `attacker` holding a table name) —
  rename for clarity, but no behavioral bug.

- **#5 CONFIRMED:** `engine.consume_item(db, item="Worn Shortsword")` →
  "CONSUMED — Worn Shortsword is used up and gone." and the weapon row is
  deleted. Any holdable row is consumable; no effect/consumable check.
- **#11 CONFIRMED:** with `equipped_weapon` pointing at a missing item and
  row_factory=Row (as web_server.connect uses), `build_state` raises
  AttributeError ('NoneType' has no attribute 'get') → /state 500.
- **#74 CONFIRMED — FIXED:** with `spells_known='[]'`, cast_spell casts ANY
  spell (the `known and ...` guard is falsy on empty list). Matthias cast
  "Enchant" (not his spell) successfully. Guard removed in the fix phase:
  an empty list now means knows-nothing (verified).

### More empirical confirmations (DB copies only)

- **#91 CONFIRMED — FIXED (routing guards; rows still kept):** killing an
  NPC leaves the row in `npcs` with current_hp=-8 (Pell test): row persists
  at its cell, gold zeroed, gear cleared. TALK/attack/cast previously routed
  to the corpse. Fix phase added dead-checks: attack/cast_spell refuse an
  hp<=0 target, TALK skips the npc_speaker turn and emits a CLARIFY, and
  heal refuses an hp<=0 target (#204). Rows are deliberately NOT deleted —
  quest givers and scene history need them.
- **#79 CONFIRMED:** `context.render_chunk(db, "region:...")` raises
  KeyError 'description' — regions has no description column. Any caller of
  a region: chunk crashes. (Currently no caller in the turn pipeline.)
- **#22 friction confirmed by reading:** `_check_report` requires the giver's
  name inside the player's raw words; pronoun-based speech ("I tell her")
  is refused even when TALK routed to the giver. Suggested fix: pass the
  routed talk target(s) into complete_quest_step and accept those names too.

### web/index.html review

99. **BUG (web/index.html:272): hard-coded opening line** "You stand in the
    market square of Stonebridge." — prepended to EVERY transcript render,
    regardless of where the player actually is. Same class as play.py's
    "WINDSWEPT PLAINS" banner (#36) and the <title> (#5). All three should
    read from state (region/cell) or be removed.
100. **BUG (web/index.html): map region boundary lines hard-coded at
    x=±8/7, y=±8/-8** — matches make_husks.py's region grid (col/row split
    at ±8), so correct today, but duplicated knowledge; if the grid changes
    the map lies. Also the lines are drawn at px(-8)+CELL and px(7)+CELL —
    verify the off-by-one visually during the UI refinement pass.
101. **IMPROVE (web/index.html): `/state` is refetched only on load and
    after actions**; the "show all planned cells" checkbox refetches — fine.
    No error surface if the server is down at load (loadState throws
    unhandled; page stays blank). Add a try/catch + retry message.
102. **IMPROVE (web/index.html): notices from companion-swap responses** —
    `data.notices` filtered of "EVENT — " but NOT "AMBUSH — " (run_turn.py
    strips AMBUSH for normal turns; the swap path in web_server returns
    notices unfiltered for AMBUSH). Check: web_server's swap branch filters
    only "EVENT — ". Minor inconsistency; AMBUSH can't fire on a scene-
    direction turn in practice (no pathways fire), so latent only.
103. **IMPROVE (web/index.html): XSS-safe** — all interpolations go through
    esc(); TIP content is esc'd at build. Good. One gap: `itemTip` builds
    `h` with esc for description/slot/effect but `enchantMods` interpolates
    raw stat keys/values into TIP html — stat keys come from the DB
    (enchant writes them from model output via Set 2 int coercion — keys are
    `str(k).strip()` unvalidated). A malicious/corrupt stat key like
    `<img onerror=...>` would inject. Low risk (local single-player), but
    esc() the mods or validate keys to [a-z_]+ in engine.enchant_item.
104. **OVERSIGHT (web/index.html): no way to see quest log/state in the UI**
    — quests are core to the loop (Phase 2) but the left panel shows no
    quest section; quest facts only reach the player through narration.
    Candidate for the UI refinement pass.
105. **IMPROVE (web/index.html): the dev checkbox "show all planned cells"
    ships in the release UI** — GAMEPLAN says the browser UI is the release
    surface; hide or gate dev affordances.

### Quest content vs engine behavior (live DB cross-check)

106. **BUG (engine.py): `is_final` is never read by any code.** Grep shows
    zero references in engine.py/question_tree.py. Completion is derived
    from "all steps completed" (unfinished == 0), which works, but the
    schema's integrity column is decorative — a quest whose final step is
    missed mid-list still completes when all steps are done. Either wire
    is_final into complete_quest_step (pay main reward only when the
    is_final step completes) or drop the column from docs' emphasis. Low
    priority; current behavior is safe.
107. **FRICTION (verified against live step text):**
    - "The Faun of the Sacred Glade" step 3: "Feed the dreamthistle seed to
      the Glade Faun and win its trust - tame it." — `_CAPTURE_VERBS`
      includes "tame"/"win its trust" → `_check_capture` runs; the Glade
      Faun is a critter (presumably); tamed check OK. But step 4 "Lead the
      tamed Glade Faun to Curran" contains "Lead" — not in any verb family;
      DM-judged only, and `_check_escort` only fires on escort verbs. A
      step that is mechanically an escort but worded "lead" bypasses the
      escort fact-check AND the move_player escort-follow (which also keys
      on _ESCORT_VERBS) — the faun will NOT follow the player between
      cells. **Real gameplay blocker for this quest chain**: verify the
      Glade Faun can actually be led to Curran. Either add "lead"/"bring
      with you" style verbs or reword steps to use escort verbs.
    - "The Rustler of the Rain Pond" step 2: "Capture Brannok alive ... and
      take the Stolen Ledger from him." — `_check_capture` on Brannok (an
      NPC): no custody field, so only the dead-check applies — OK.
      `_check_item_step`: "take the Stolen Ledger" — "take the" is in
      _RETRIEVE_MARKERS → retrieve check demands the ledger be in the
      player's keeping; but the step ALSO has capture intent... the check
      order runs kill→capture→escort→item; item check applies regardless —
      correct here (both must hold). OK.
    - "The Tunnel Below the Hill" step 2: "Explore the old tunnel at the
      hillside and find out what has been coming out of it." — no verb
      family; DM-judged. The cell check requires the step's cell (1,-1);
      fine.
    - "The Long Way to Stonebridge" step 2: "Escort Pell to the Market
      Square" — escort verbs present; move_player's escort-follow keys on
      the NEXT incomplete step's description — works.
108. **FRICTION (quest step 1 pattern):** every quest's step 1 is "Speak
    with <giver> ..." — `_REPORT_MARKERS` includes "speak with" →
    `_check_report` requires the giver's name in the player's words.
    Combined with #22: saying "I ask her about the faun" fails the check.
    The player must literally say the giver's name. Document for testers;
    consider accepting the routed TALK target.
109. **NOTE:** step cells use "x,y" strings consistent with the schema;
    puzzle step ("The Slab at the Old Tree" step 2) names the Three Hollows
    puzzle — verify the puzzle row exists at cell 0,0 (DB has 1 puzzle —
    check its name/cell matches).

### Documentation drift (docs vs reality)

110. **DOC (GAMEPLAN.md:34):** says the model gateway is `http://127.0.0.1:8090/v1`,
    model `qwen4-35b-a3b`. llm.py actually points at `http://127.0.0.1:8000`,
    model `qwen4-35b` (changed 2026-12-15 per NPC_DIALOGUE_INTEGRATION.md).
    GAMEPLAN's decision #7 is stale; sampling params listed there also
    predate the current llm.py defaults (they match, but the endpoint/model
    do not). Update GAMEPLAN or add a handoff-log line.
111. **DOC (GAMEPLAN.md:43-47 "Known inconsistencies"):** all three listed
    items are stale — world_generation.md no longer exists (replaced by
    per-table guides + cell_generation_overview.md), the 53 old quests are
    gone (6 new quests with 17 steps exist), and README's schema paths are
    still wrong but the listed files now live in database/generation/
    (README still says database/). Refresh this section.
112. **DOC (README.md:27,60,70):** points at `database/schema_design.json`,
    `database/schema.sql`, `database/world_generation.md` — none exist at
    those paths (they are in `database/generation/`, and
    world_generation.md is gone). README also describes the turn as "10
    questions ... nine categories" — the current SET1 worksheet has 14
    rows (npc, critter, plant, combat, command, cast, building, item,
    puzzle, move, zone, rest/time, enchant, quest). README predates
    puzzles, commands, casts, zones, enchantment, random events, hostile
    initiative, companions. Worth a rewrite pass before the January
    release (GAMEPLAN Phase 4).
113. **DOC (README "Up to four model calls per action turn (two on
    pure-narration turns)"):** still accurate for action turns; TALK turns
    are Set1+Set2+npc_speaker+write = 4. Pure-narration turns: Set1+write
    = 2. OK.
114. **DOC (NPC_DIALOGUE_INTEGRATION.md §7):** "backups/ snapshots predate
    the ALTER TABLE" — the backups dir now has post-redesign snapshots
    (2026-12-21/22); the warning is about pre-2026-12-15 restores only.
    Fine as written.
115. **DOC (QUEST_SYSTEM_HANDOFF.md):** fully implemented and matches the
    live DB (verified). The doc's §10 open items (nullable cell, no FKs,
    status enum, source NOT NULL, discarded quests) were evidently
    accepted — worth a line in the doc marking them resolved, or move the
    doc to an archive folder so future agents don't re-implement it.
116. **OBSERVATION (llm_log.jsonl):** 3,207 entries / 25 MB and growing
    (gitignored). No rotation. See #55.
117. **DOC (GAMEPLAN Phase 2 checklist):** "Generate/repair quest_steps
    for the 53 quests" is obsolete (new schema, 6 quests); "Verify at
    least one full quest chain live" — not yet evidenced in the handoff
    log; turn_history has 71 turns. Update the plan's checkboxes.

### Cell-type taxonomy drift

118. **DOC/DB MISMATCH (cell_type):** the DB uses the OLD 10-value taxonomy
    (market, residential, quest, wilderness, monsters, dungeon, ruins,
    crossroads, water, sacred — schema.sql comment + web/index.html COLORS +
    view_map.py SYMBOLS all encode it). `cell_generation_overview.md` and
    `cell_designer.py` document a NEW 21-type taxonomy (Village, City,
    Trading Post, Bandit Camp, ...). The two systems do not share names:
    a designer-saved cell with cell_type "Village" renders as the default
    gray on the map (COLORS miss) and "." -less in view_map (SYMBOLS miss).
    1,925 of 2,025 cells still have NULL cell_type. Reconcile before the
    generation rebuild (Phase 3), or the map tooling silently misrenders.
119. **DOC (view_map.py:34):** comment says "nine 10x10 region blocks" —
    with 45x45 and 9 regions the blocks are 15x15 (225 cells each, verified
    in DB). Comment is stale from the 30x30 era (make_husks.py docstring
    also says "grow the world from 30x30"). Cosmetic.
120. **NOTE (view_map.py SYMBOLS):** missing symbols for the new types and
    for cell_type values like "stronghold"/"fortress" if the new taxonomy
    lands — same class as #118.

### Schema rules check

121. **DOC (schema_design.json _rules[0]):** "No id columns anywhere." —
    contradicted by the quest tables (integer ids, deliberate) and by
    turn_history.id / item_backups.id (autoincrement anchors). The quest
    exception is documented in the quests entry's _note, but the blanket
    rule line should say "except the quest system and engine-written
    bookkeeping tables". Small doc fix to prevent a future agent from
    "correcting" the quest ids.
122. **OK:** reward/punishment JSON format is documented consistently in
    _rules, quests.md, quest_steps.md, and matches engine._pay_entries.

### fight_or_flight / retaliation gaps

123. **BUG (question_tree.py:2509-2519):** `attack_results` is collected
    ("(target, result) for fight_or_flight") but NEVER consumed — dead
    code. The schema/generation docs (npcs.md) promise: "reaction to being
    attacked while passive: 1 fights back, 0 runs" — but nothing in the
    engine or router implements a passive NPC's reaction to being attacked.
    When the player attacks a non-hostile NPC, the NPC does not fight back
    (only the model-judged `enemy.counter` gate on the SAME turn, and only
    for the FIRST target), does not flee (relocate_npc exists but is only
    wired to THREATEN), and does not turn hostile. A "threaten a peaceful
    villager" beat works; "attack a peaceful villager" has no consequence
    beyond that one blow. Either wire fight_or_flight into the attack
    executor (on a hit against a non-hostile npc: counter-attack or flee
    per the column) or correct the docs. The module docstring (line 34)
    also claims the engine resolves "fight_or_flight after attacks" — it
    does not.
124. **NOTE (question_tree.py THREATEN branch):** `fight_or_flight` IS
    used here (backs-down=false → fight if 1, flee if 0) — so the column
    works for threats but not for attacks. Inconsistent coverage.

### Companion command paths + name-leak findings

125. **BUG (web_server.py `_do_command` + play.py `handle_pet`):** the PET
    path narrates a swap for ANY result, including refusals.
    `set_active_pet` can return "No critter named 'X'.", "'X' has not been
    tamed yet.", or "'X' is already at Y's side." — both the web and CLI
    paths still fire a full narrated DM turn with that refusal as the
    staged event, and record the turn in history. The companion path
    correctly gates on `result.startswith("COMPANION SET")`; the pet path
    has no such gate. Fix: only narrate when the result starts with
    "PET SET".
126. **LEAK (context.get_compact_cell_summary via web /state):** the
    `known` flag hides unknown NPC names from the DM prompts, but
    `cell_summary` (shown in the web UI transcript header and play.py
    startup) prints EVERY npc name in the cell, known or not — the fog of
    names leaks through the UI. Either filter by `known` in the summary
    for player-facing renders, or accept the leak deliberately.
127. **NOTE (question_tree.py reveal loop):** mark_npc_known fires on
    TALK/TRADE/THREATEN/DE-ESCALATE — good — but NOT on COMBAT (attacking
    reveals the name implicitly; the KILL/HIT notice names them anyway)
    and not on CAST. Minor inconsistency; probably fine.

128. **BUG (run_turn.py:92): interactive mode prints the raw tuple.**
    `print(run_turn(inp, conn))` outputs `("narration...", ['notice'])` —
    Python repr with quotes, not the formatted one-shot output a few lines
    above. Cosmetic but ugly for the documented "terminal, interactive"
    entry point. Also the interactive loop does not catch StageFailed /
    general exceptions (play.py does); a mid-session LLM failure kills the
    loop with a traceback.

129. **COSMETIC (context.py:147):** the buildings block appends "..." to
    every interior snippet even when it was NOT truncated (slice of 60
    chars, then unconditional "..."). Only affects the writer's compact
    scene view. Fix: append "..." only when len(interior) > 60.

### Transaction / state-machine observations (deeper pass)

131. **NOTE (zone parsing verified OK):** live mermaid layouts parse
    correctly (zone_names, entry_zone tested on 6 real cells; -X-> blocked
    edges carry no brackets so they don't pollute the zone list).
132. **NOTE (plant cooldowns verified):** cooldown/current_cooldown/harvest_
    ready columns live and consistent; advance_time only ticks the player's
    cell (see #15) — Meadowmint/Cloverbloom at 4/4 confirm the design.

133. **FRICTION (TRADE branch):** the `trade.has-it` gate is asked only of
    the PRIMARY trade target; a shopkeeper decline is overridden by the
    "owner rule" (sale goes through anyway when the NPC is a shopkeeper and
    not troubling). So a model "no" from the shopkeeper is ignored by
    design — documented in-code, but it means Set 3's gate answer for
    shopkeepers is decorative. Also: buying price uses the SELLER's
    charisma only (#41) — when the player sells, the player's charisma is
    irrelevant. Decide the intended economy model and document it.
134. **NOTE (TRADE multi-item):** Set 2's item actions support multiple
    items, but trade.item is a single value — "buy the sword AND the
    potion from Bram" trades one item (whichever the model names). Multi-
    item trades route through ITEM give-to/take-from instead. Acceptable;
    note for testers.

135. **MINOR (question_tree.py _parse_set3 collapse):** the single-gate
    collapse only rescues GATE questions; a model that collapses a VALUE
    question into {"passed": ...} produces "'trade.item' must be a string
    value" → one retry → StageFailed if repeated. Rare; acceptable.

### World-state observations (live DB)

136. **DATA (known flags):** only Elenya (the player's cell neighbor) is
    known=1; all 6 quest givers and every other NPC start unknown — matches
    npcs.md ("Starter-cell NPCs start at 1; everyone else starts at 0")
    except the player's own cell has just Elenya. Consistent enough; note
    for the generation pass.
137. **DATA:** Brannok (rustler, hostile) is the "capture alive" quest
    target at (2,2) — hostile + capture-alive is a deliberate tension;
    `_check_capture` only blocks dead targets, so killing him first then
    "capturing" is correctly refused. Good.

140. **CONFIRMED (escort mechanics work for the live quest):** the
    "Escort Pell" step matches _ESCORT_VERBS and _names_in finds Pell;
    move_player's escort-follow will move him once the step is the quest's
    next incomplete step. The Faun-quest "Lead" wording gap (#107) stands.
141. **DATA (critters):** Glade Faun (tameable, at 0,0) exists for the faun
    quest. Sorrel is tamed+active at (0,1); Pebble is tamed but not active —
    exactly one active pet, consistent with the schema. (Earlier note of a
    double-active pet was a misread of the tameable column — retracted.)

142. **BUG (engine.py tame_critter): "win its trust" capture steps can pass
    without taming.** `_check_capture` only verifies critters whose NAMES
    appear in the step text. The live faun step says "Feed the dreamthistle
    seed to the Glade Faun and win its trust - tame it" — the name IS in
    the text, fine — but a step wording like "win the fox's trust" (no
    exact critter name) skips the check entirely, and the TAME pathway may
    never have fired. DM-judged fallback is doing the work; the "hard
    fact" guard has a naming hole. Same class as #23 (name matching).
143. **BUG (engine.py _KILL_VERBS too loose):** "finish" and "end " match
    innocuous prose ("finish the delivery", "end the conversation at the
    inn") — any step description containing those words runs `_check_kill`
    and gets refused while ANY monster lives in the cell, even if the step
    has nothing to do with killing. Narrow the verb list or require a
    target name nearby.
144. **BUG (engine.py complete_quest_step cell check): a step whose cell is
    NULL skips the cell check entirely** — `if _get_field(step_row,"cell")
    and ... != pcell` — a NULL-cell step can be completed from anywhere in
    the world (only the fact-checks apply). quest_steps.md says NULL is for
    "wherever" steps (rare) — confirm that's intended for ALL step types,
    including kill steps (a NULL-cell kill step could be completed while a
    monster lives in a DIFFERENT cell — `_check_kill` only scans the
    player's cell).
145. **RISK (web_server.py): sync FastAPI endpoints block the event loop.**
    /action holds TURN_LOCK and runs the whole multi-LLM turn inside a
    threadpool worker (FastAPI runs sync endpoints in a threadpool — OK),
    but /state and /stage are also sync — with a long turn in flight,
    /stage polling still works (separate worker). Acceptable; note only.
146. **IMPROVE (llm.py): no max_tokens on write/narration calls** — an
    unbounded generation could run to the 262k context or the 300s timeout.
    The dm_core length budget (160 words) is a prompt-level constraint
    only. Consider max_tokens ~600 for narration calls.
147. **NOTE (run_turn.py): `with db:` commits the turn — but engine
    changes made BEFORE the write stage are in the same transaction; if
    the WRITE llm call times out (300s), the whole turn's engine changes
    are left uncommitted (see #130) AND the player gets an exception with
    no narration. The CLI loop in run_turn.py does not catch it (#128).

148. **CONFIRMED (no player death path, extends #60/#71):** the only
    `hp <= 0` branches are in attack/cast_spell for the TARGET; when the
    target is the player (hostile initiative or retaliation), the player
    row goes to negative HP and nothing else happens — no defeat, no
    respawn, no game-over, no notice to the player beyond the HIT line.
    web/index.html's tooltip even says "At 0 you are defeated" — a promise
    the engine does not keep. Decide: defeat flow (reset to a healing spot,
    lose gold, wake in town) or at minimum a prominent notice.

149. **CONFIRMED (notice filtering consistent, retracts #102 concern):**
    run_turn.run_turn strips BOTH "EVENT — " and "AMBUSH — " markers for
    all callers (web and CLI) before returning notices. The web_server's
    extra "EVENT — " filter on the swap path is redundant but harmless.
    However: question_tree._NOTICE_PREFIXES includes "AMBUSH" (line 458)
    so an engine result starting with AMBUSH would be surfaced as a notice
    — no engine function emits one, dead entry. Also "COMMAND" prefix:
    companion_stay/follow return "COMMAND — ..." lines which ARE shown to
    the player — intended.
150. **NOTE (turn_history.notices as engine state):** cooldown records for
    random events and hostile initiative live in the notices JSON column —
    a clever but fragile channel: any change to the marker strings
    ("EVENT — ", "AMBUSH — ") silently resets all cooldowns (old rows stop
    parsing). Keep the strings stable or move cooldowns to a proper table.

151. **DATA CHECK (2026-12-23):** scanned every JSON-valued column in the
    live DB (npcs.attack_moves/spells_known, monsters.attack_moves/drops,
    plants.harvest, weapons.attack_moves, cells.zone_descriptions, all
    stat_bonuses, puzzles.progress, quest reward/punishment fields) —
    zero malformed values. Generation discipline is holding.
152. **RISK (engine._get_json_list fallback): the comma-split fallback
    parses "a, b" as a list — but for attack_moves it returns STRINGS,
    while _combatant_moves filters `isinstance(m, dict)`. A comma-list
    attack_moves field silently yields NO moves (the attacker cannot
    fight). The fallback helps spell lists and hurts move lists. Make the
    fallback type-aware or drop it.

153. **CONFIRMED (render_chunk callers):** only `render_chunk(db,
    "player")` is called in the turn pipeline (question_tree.py:1401).
    The "region:"/"race:"/table chunks (#79 crash) are unused API surface —
    the crash is real but latent. Fix or delete the dead chunk ids.

154. **BUG (question_tree.py: `a["inspect"]` overwrite):** NPC-inspect,
    critter-inspect, and plant-inspect all write the SAME key
    `a["inspect"]` — a turn that inspects an NPC AND a plant keeps only
    the LAST assignment (plant wins if both fire; order-dependent). Same
    for `a["tame"]` vs any future key. The executor's INSPECT branch then
    inspects only one target. Multi-entity inspect turns silently drop
    all but one. Fix: accumulate into a list.
155. **BUG (question_tree.py: unknown npc action defaults to TALK):**
    `type_map.get(s2.get("npc.action",""), "talk")` — if Set 2 answers an
    unrecognized action ("examine", "argue", ""), the NPC interaction
    silently becomes a TALK (a full npc_speaker call). A mis-set action
    field should CLARIFY, not default to conversation. Compare with the
    critter branch, which correctly CLARIFIES on unknown actions.

156. **BUG (question_tree.py INSPECT executor): single target only.**
    `_extract_names(v("inspect"))[0]` — even if multiple names survived
    the mapping (#154), the executor inspects only the first. inspect
    claims to loop multi-target pathways (module docstring: "multi-target
    pathways (combat, harvest, tame, talk) loop over every named target"
    — inspect is not listed, so this is by design; but combined with
    #154 the user-visible behavior is lossy). Also: `v("inspect")` can be
    empty when the INSPECT pathway fired via a name that resolve_name
    accepted — `_extract_names(...)[0]` would IndexError if empty. The
    fired-check requires a name, so latent only.

157. **BUG (question_tree.py: CHASE fires without MOVE):** the chase pair
    comes from Set 2's "move" category, but Set 2's move category is only
    asked when Set 1's MOVE fired (build_set2_prompt: active includes
    "move" only if s1["move"]). So a chase REQUIRES the player to also be
    moving to another cell this turn — "chase the fox into the thicket"
    works only if the model also answers a direction; an in-cell chase
    ("chase the cat across the yard") has no route unless the model fills
    move anyway (which would then ALSO move the player to the next cell —
    or be suppressed by the in-cell zone rule). The README claims "chase
    speed from stats" and "in-cell flight" work; in-cell chasing is at
    best incidental. Verify in live play (GAMEPLAN Phase 1 chase row).
158. **CORRECTION (MOVE suppression vs CHASE):** re-read the order —
    suppression happens BEFORE Set 2 is built, so Set 2 never asks the
    move/chase category when the move was suppressed. CHASE therefore can
    only fire when a cell MOVE also fires (see #157). The in-cell-chase
    case has no route at all; the earlier "chase-without-move is possible"
    claim is retracted.


### Pipeline smoke tests (stubbed LLM, DB copies only — live DB untouched)

159. **PASS:** pure-narration turn ("I look around.") — Set 1 → no
    pathways → write → turn_history row appended. Full pipeline works
    end-to-end with a stub.
160. **PASS:** MOVE turn — Set 3 move.blocked gate parsed, move_player
    executed, player at (0,-1) → (0,0), entry zone "Mossy Clearing"
    applied from the mermaid chart. Notices empty (move is not a notice —
    by design).
161. **PASS:** TALK turn — Set 2 npc.action=talk, npc_speaker context
    assembled (SPEAKING NPC block present), staged speech returned, routed
    TALK, write called. Pipeline intact.
162. **OBSERVED:** Set 3 retry message prints twice then raises
    "Set 3 unparseable after retry" — the retry loop's error message
    ("rejected — retrying once") prints even on the FINAL attempt
    (_call_stage_json line: prints before checking attempt_number), so
    the log says "retrying once" twice. Cosmetic logging bug: the message
    should only print when a retry will actually follow.

163. **CONFIRMED (#162):** `_call_stage_json` prints "rejected — retrying
    once" unconditionally after each failed attempt, including the last —
    the log claims a retry that never comes. Move the print inside
    `if attempt_number == 0`.

164. **MEASURED (extends #87):** get_compact_cell_summary is cheap at
    current world scale — 2,025 summaries in 0.07s total. The /state
    concern is negligible until content grows 100x (npcs/monsters per
    cell); keep an eye on it during Phase 3 bulk generation, no action
    needed now.

165. **DEAD BRANCH (question_tree.py:2218):** the TALK executor checks
    `resp.lower() in ("no reply", "no response")` — but nothing can
    produce that sentinel: npc_speaker always returns the model's text
    (or ""), and the system prompt never instructs the NPC to refuse to
    speak. The "" case is handled at 1662 (mapped to empty). The
    "does not reply" beat is unreachable; either document it as a future
    hook or drop it. Harmless.

166. **GAP (dm_core.txt vs quest flow):** the narrator prompt has no
    doctrine for QUEST/STEP DONE/QUEST COMPLETE events beyond "answer
    state questions" — no guidance on how to narrate a reward payout
    ("Reward: 40 gold, Redblade") or a step completion without system
    wording. The events carry the raw engine lines; the writer must infer
    the rendering rules. A short doctrine section ("quest events: render
    payouts as in-world receipt, never as list items") would stabilize
    output. Same for the "STAGED —" building lines and REVEAL lines
    (mark_npc_known's "REVEAL — X is now known" is a notice AND an event;
    the narrator should not read it aloud).
167. **NOTE (dm_core.txt line 46):** "answer ... quests ... using only
    the numbers and names in the PLAYER and SCENE sections" — but the
    writer's scene does NOT include the player's quest log (only "Quest
    work here" steps at the cell, and QUEST STATE only inside npc_speaker
    context). The player asking "what quests do I have?" can only be
    answered for quests with steps in the current cell. Decide whether to
    add a quest-log block to the write prompt.

168. **NOTICE COVERAGE MAP (engine result prefixes vs _NOTICE_PREFIXES):**
    surfaced: TAMED, KILL, QUEST COMPLETE, STEP DONE, REVEAL, HARVESTED,
    EQUIPPED, CONSUMED, SOLD, DROPPED, ENCHANTED, CONFIRM REQUIRED,
    CAN'T AFFORD, HEALED, SOLVED, "Moved ", PET SET, COMPANION SET,
    AMBUSH, COMMAND. NOT surfaced (narration-only, mostly correct):
    CHASE, DODGED, HIT, CAST, TIME, STAGED, ATTEMPT (puzzle), NOT READY,
    REFUSED (trade), RELOCATED, WORLD EDGE, "COMPANION STOOD" (stay/follow
    DO start with COMMAND — surfaced, correct), QUEST FAILED (**see
    below**), EVENT (cooldown marker, stripped).
    **QUEST FAILED is not in _NOTICE_PREFIXES** — a failed quest's
    punishment would be narration-only, never a player notice. Since
    fail_quest is unreachable anyway (#57), this is latent; fix together
    when fail_quest gets wired.
169. **NOTE (engine "STAGED —" results):** speak_as_npc/npc_action/
    building_entry return STAGED lines that are neither notices nor real
    state changes — the writer must render them as fiction. building_entry
    is live (BUILDING pathway); the other two are dead code (#31).

170. **DOC (turn_history.md):** says the table is "written by the engine
    after each turn" — actually written by run_turn.py (`_log_turn`), with
    engine.py never touching it. Minor wording; also the doc does not
    mention that `notices` doubles as the cooldown store for random events
    and hostile initiative (#150) — worth a line so nobody "cleans" the
    notices column.

171. **NOTE (run_turn._log_turn):** records the player's POST-turn
    position (after any move) — so a turn that moved the player is logged
    at the destination, while the narration describes the arrival. The
    writer's "PREVIOUS TURN" block carries those coords and compares them
    to the new cell — consistent. But `get_recent_turns_block` shows
    "[ts @ x,y]" as where the turn happened; for move-turns that is the
    arrival cell, which can mislead the model about where the conversation
    started. Minor; consider logging the pre-turn cell or both.

172. **BUG (question_tree.py:1480 — zone update has no validation against
    the chart at write time):** the R1 zone answer IS canonized against
    zone_names in _run_set1 (errors if unknown → zone=None), so the UPDATE
    only fires with a valid zone name... but the UPDATE runs for ANY
    non-empty s1["zone"] — including a zone name that matched a DIFFERENT
    cell's chart? No: _canon_name validates against THIS cell's zone_names
    only. OK — safe. But note the UPDATE happens even when the zone equals
    the current zone (no-op write every turn a zone is answered) — harmless.
173. **ODDITY (engine.py relocate_npc:522-528):** the comment says "the
    active pet follows the player within the cell too" but the code moves
    the pet to the FLEEING NPC's new zone whenever the fleeing NPC shares
    the player's cell — the pet is dragged to "the far side of the cell"
    along with the NPC being threatened. Whether the pet should follow the
    player (stay put) or the NPC is unclear; as written it follows the
    threatened NPC, which looks unintended. Decide and fix the comment
    or the code.


174. **DATA (weather coverage):** only Windswept Plains has weather rows
    (5); the other 8 regions have none — ambient beats fall back to the
    generic AMBIENT_ANGLES rotation there. Fine for now; the Phase 3
    generation pass should fill weather for all regions (weather.md guide
    exists).
175. **NOTE (_ambient_seed rotation):** `n % len(rows)` over turn_history
    COUNT — the seed advances once per turn regardless of which cell the
    player is in; two calm turns in different regions can share a seed if
    counts align. Harmless flavor.

176. **BUG (dm_core.txt references a section the write prompt does not
    include):** the core prompt cites "the ADJACENT CELLS terrain lines"
    three times (lines 30, 33, 54) as permitted scenery source — but
    `build_write_prompt` includes only: CORE_PROMPT, player-name note,
    WORLD EDGE note, events, PREVIOUS TURN, `render_chunk("player")`
    (PLAYER + ADJACENT CELLS subsection — actually get_player_state DOES
    append "=== ADJACENT CELLS ==="), SCENE zones, PLAYER INPUT. Verified:
    get_player_state ends with the ADJACENT CELLS block, so the reference
    IS satisfied via the player chunk. NOT a bug — retracted after
    verification. (Keeping the note so the next reviewer does not
    re-chase it.)

177. **OBSERVATION (recent-turns duplication, extends #51):** three
    separate implementations of "recent turns":
    - `context.get_recent_turns_block` (n=5, with ts/x/y) — used only by
      render_chunk("recent-turns"), which NOTHING calls in the pipeline.
    - `question_tree._recent_turns_block` (n=5, no coords) — Set 1 prompt.
    - `npc_speaker._transcript_block` (n=4, + current input) — speaker.
    The write prompt sees only the PREVIOUS turn (by design). Consolidate
    or at least document why the depths differ (5 for routing, 4+current
    for the speaker, 1 for the writer).
178. **NOTE (write prompt has no recent-turns block):** the narrator sees
    only the immediately preceding turn — deliberate ("no rehashing"),
    but a player referencing something from 3 turns ago gets no context
    for it. The PREVIOUS TURN block is the only continuity. Acceptable
    design; flag for live-play feedback (GAMEPLAN Phase 1).

179. **HEALTH CHECK (2026-12-23):** `PRAGMA integrity_check` = ok on
    world.db; journal_mode=delete (default); no stray -wal/-journal
    files. DB is healthy.
180. **NOTE (DB path handling):** 13 modules hard-code
    `database/world.db` relative to their own file location (consistent),
    but only web_server.py and designer_server.py honor `V5_DB` env
    overrides. engine.py/context.py/question_tree.py/play.py take DB
    connections from callers, so tests on copies work — good. setup_quest.py
    uses a bare relative 'world.db' (breaks from any cwd — see #34).

181. **BUG (view_map.py:93): "Planned cells: {len(cells)} of 900"** —
    hard-coded 900 (the old 30x30 world). The planned extent is 45x45 =
    2,025. Also the docstring says "full 30x30 grid". Stale constants
    from the pre-expansion era (same class as #119).

182. **STALE CONSTANTS SWEEP:** "of 900" appears twice in view_map.py
    (line 88 terminal, line 192 HTML title) — both should be 2,025 (or
    computed from X0/X1/Y0/Y1). make_husks.py docstring "30x30 to 45x45"
    is historical (fine). engine.py's 100+10*stat formulas match the
    schema docs (max HP = 100 + 10*vitality) — correct.

183. **MINOR (view_map.py render_html):** the tooltip interpolates raw
    terrain/region/type strings into an HTML title attribute (quotes are
    swapped to single quotes — adequate for local tooling). cell_type
    colors come from HTML_COLORS with a "#cccccc" fallback — new-taxonomy
    types will render gray (same class as #118).

---

## Priority summary (what I would fix first)

**P0 — correctness, affects play now:**
- #148 no player defeat flow at all (UI promises "At 0 you are defeated").
- #11 /state 500s when an equipped slot names a missing item
  (`found is None` check never fires on the tuple).
- #5/#138/#139 consume_item deletes ANY holdable row with no custody or
  consumability check — an NPC's stock or the player's weapon can be
  destroyed by a misroute.
- #154/#155 inspect key overwrite; unknown npc action defaults to TALK.
- #12/#13 /companion can activate ANY npc in the world; suggestion list
  lists every non-hostile NPC.

**P1 — gameplay correctness / plan blockers:**
- #123 fight_or_flight never implemented for being attacked (docs promise
  it; dead attack_results list is the leftover).
- #107 "Lead the tamed Glade Faun" step has no escort routing — quest
  chain may be uncompletable as written.
- #22/#108 _check_report requires the giver's name in raw player words.
- #57 fail_quest unreachable — quest punishment system is dead code.
- #15 #16 no world-wide time tick, no HP/MP recovery path.
- #157 in-cell chase has no route (chase requires a cell MOVE).
- #118 cell_type taxonomy split (old 10 vs new 21) breaks map rendering
  for designer output — live DB + cells_log.sql use the OLD 10 types
  (#216); the overview is the outlier.
- #185 payout robustness: non-integer reward amount raises AFTER
  completed=1 (empirically confirmed).
- #206 _check_kill is a cell-clear check: in a multi-monster cell a kill
  step is refused even when its named target is dead (verified).

**P2 — docs/tooling/hygiene:**
- README/GAMEPLAN drift (#110-#117), setup_quest.py stale schema (#34),
  view_map 900 constants (#181), designer.html missing (#64-class),
  import_cell OR REPLACE data-loss risk (#67),
  llm_log growth (#55/#116), retry log message (#162/#163).
- #197 stale quest batches (quest_name shape) — archive or resolve.
- #201 monsters.md promises a corpse row melee kills delete.
- #207 four engine functions DO db.commit() mid-turn (/pet, /companion,
  companion_follow) — documents the #53/#130 exception.
- #208 TIME always ticks 1 turn; Set 2 duration is narration-only.
- #209 hostile initiative fires on TIME turns (undocumented).
- #211 map.html stale (re-run `view_map.py --html`).
- #213 enchant backup written before stat validation (orphan rows);
  #214 ENCHANT is the only state-changing pathway with no Set 3 gate;
  #215 monster-vs-monster kills move no loot (atable=='npcs' guard).
- #219 planning-doc staleness: GAMEPLAN.md (gateway/dates/phases stale),
  QUEST_SYSTEM_HANDOFF.md (migration done — mark it), NPC_DIALOGUE_INTEGRATION.md
  item 5 (npcs.md no longer empty), README (already #110-#117).

**Verified-OK / retracted:** #2/#3 (damage math correct), #79 latent-only,
#102 (notice filtering consistent), #159-161 (pipeline smoke tests pass),
#176 (ADJACENT CELLS present via player chunk), DB integrity ok,
#198/#212 (spells table matches spells.md tiers; Mend resolves; make_husks
region grid matches all 2,025 live cells; remaining 14 generation guides
clean except #201/#212 deviations).

### Transaction leak — EMPIRICALLY CONFIRMED (#130)

Test on /tmp copy: a turn whose Set 1 answered zone "Boulder Edge" but
whose Set 2 failed (StageFailed):
- via a second connection immediately after the failure: zone still
  "Slime Glade" (the failed turn's UPDATE is uncommitted — good);
- after the NEXT successful turn: zone is "Boulder Edge" — **the failed
  turn's state change was committed by the next turn's `with db:`**.
The zone move from a turn that never narrated anything silently applied
one turn later. This is the concrete mechanism behind #130; any engine
change made before a stage failure (zone updates, and in a live turn:
anything executed before the failing stage) leaks into the next commit.
Fix: wrap run_turn in explicit BEGIN/COMMIT with ROLLBACK on exception
(run_turn.py + web_server.py action handler), or rollback in the
exception path before re-raising.

### Companion summoning — EMPIRICALLY CONFIRMED (#12/#13)

On a DB copy: `/companion Edda Tolliver` (village head at (2,3), never
met, unknown=0) succeeds — she teleports to the player's cell, becomes
active=1 AND known=1. Any non-hostile NPC in the world is summonable,
including quest givers, from anywhere, with no distance, relationship, or
discovery gate. Hostiles are correctly refused. Whether "summon any
friendly NPC" is the intended design is a stakeholder question — but at
minimum the web suggestion list (which offers every non-hostile NPC as a
`companion <name>` choice) turns it into a one-keystroke exploit.
Recommend: restrict to NPCs already known/seen, or in the player's cell,
or add an explicit in-fiction acquisition step.

184. **VERIFIED (crafting_material qty payout works):** qty=3 creates
    "cloverbloom petal", "cloverbloom petal 2", "cloverbloom petal 3",
    all held by the player; notice line "cloverbloom petal x3". The
    hard-coded INSERT column list (#6) matches the live schema. One
    subtlety: re-paying the same material later finds "name 2"/"name 3"
    already existing and skips creating them, but still moves the BASE
    row's holder — acceptable.

185. **CONFIRMED (#94):** a step reward with a non-integer gold amount
    (`"amount":"lots"`) makes `complete_quest_step` raise ValueError
    AFTER `UPDATE quest_steps SET completed=1` — the step is marked
    complete, the payout crashed, and in a live turn the exception
    propagates (turn fails; the completed flag commits with the next
    turn's transaction per #130). The engine's own contract ("never an
    exception") is broken here. Fix: validate/int-coerce reward entries
    before marking complete, or pay first and mark after, or catch per
    entry. Generation discipline reduces the risk, but the engine should
    honor its no-exception contract.

186. **UNGUARDED int() SWEEP (engine.py):** conversions that can raise on
    bad DB data: line 1128 (`gold += int(e.get("amount") or 0)` — the
    confirmed #185), 1139 (qty), 614/618 (enchant args — reachability
    checked upstream in Set 2, but the debug CLI can pass anything),
    132/165/179/192 (stat_bonuses values from item rows — NOW GUARDED:
    _item_stat_bonuses coerces non-numeric values to 0, so a corrupted
    enchantment row no longer breaks combat math), 727 (spell heal),
    1587 (step — guarded by try/except above it). The stat-bonus class
    was the scary one: one bad enchanted item poisoned all damage math
    that touches its holder. Coerce with a try/except returning 0, or validate at
    enchant time (Set 2 already coerces ints — the CLI/generation paths
    do not).

---

## Fix sketches (for when fixing is asked for — NOT applied)

- **A. Transaction control (run_turn.py): DONE** — question_tree.run_turn
  is wrapped in try/except; on exception `db.rollback()` then re-raise, so
  a failed turn leaves no uncommitted engine state. The `with db:` around
  _log_turn then starts a fresh transaction for the log row only. Web server
  gets the same via the shared choke point.
- **B. Stat-bonus coercion (engine._item_stat_bonuses): DONE** — non-numeric
  stat values are coerced with `int(v)` (falling back to 0), covering every
  caller at once. Verified on a /tmp copy: a `{"strength": "strong"}` weapon
  no longer breaks `engine.attack`; floats floor, junk JSON still returns {}.
- **C. consume_item custody: DONE** — engine.consume_item refuses unless
  holder == player name or the player's cell key; question_tree's CONSUME
  branch emits a CLARIFY instead of calling the engine. Consumability: the
  schema has no flag, so only generic `items` rows are consumable —
  weapons/armor/jewelry are "worn, not consumed", crafting_materials are
  "stock, not consumed". `_classify_item_action` mirrors the same rule via
  `_consumable()`; "use" prose on non-consumables now classifies as None
  (writer narrates) rather than CONSUME or PICKUP. Verified end-to-end with
  a stubbed LLM: an NPC-in-cell-held tonic survives a "use" beat (CLARIFY),
  a floor tonic is consumed, weapons/armor/materials are refused.
- **D. web_server #11: DONE** — build_state checks `irow is None` after
  unpacking `_find_item`'s tuple. Verified: a stale `equipped_weapon`
  ("Ghost Blade") no longer 500s; effects list simply omits it.
- **E. Dead npcs:** in _handle_death's npc branch, after moving loot,
  `DELETE FROM npcs WHERE name=?` — but that deletes quest sources too;
  safer: keep the row, add routing guards (attack/talk/target checks skip
  current_hp <= 0), and let the writer narrate absence.
- **F. cast_spell empty-known:** change `known and spell_name not in ...`
  to `spell_name not in known` (empty list = knows nothing).
- **G. _check_report:** accept the routed TALK target names (pass them
  from the executor) in addition to the giver's name in player_words.
- **H. inspect accumulation:** make a["inspect"] a list like combat.
- **I. falsy-0 guards (#203): DONE** — both damage sites in attack and
  cast_spell now use an explicit `is None` check; an hp-0 target is hit,
  not resurrected (verified). The broader `or <default>` audit (#185/#74
  family) beyond these sites is still open.
- **J. unified kill handling (#202): DONE (inline)** — cast_spell's death
  branch now deletes the monster row exactly like attack does (verified:
  Spark-kill leaves no row). The full `_kill_and_delete` helper refactor
  was not done; the two branches are now behaviorally identical.
- **K. heal-dead guard (#204): DONE** — cast_spell's heal branch refuses
  an hp<=0 target with MP refund (verified: Mend on a corpse leaves it
  dead; living targets still heal).
- **L. hp/None render (#205): DONE** — `_entity_full_line`'s npc branch
  uses `engine._base_max_hp(row)`. Note: context.py:149 turned out to be
  the MONSTERS block, which has a real max_hp column — no change needed
  there (the finding's second site was a misread).
- **M. refresh map.html (#211):** `python3 view_map.py --html`.

188. **NOTE (plant action default, sibling of #155):** a plant whose Set 2
    action is anything but "harvest" silently becomes INSPECT (line
    1542-1544) — same default-to-a-real-pathway pattern as npc→talk. For
    plants the fallback is benign (inspect is a real, safe action); for
    npcs it produces an unintended full npc_speaker turn. Fix the npc
    case; the plant case can stay.

189. **CHECK (name collisions):** no case-insensitive duplicate names
    across any content table in the live DB — the NOCASE lookups are safe
    today. If generation ever creates two names differing only by case,
    `_get_row_by_name` returns an arbitrary one (fetchone). Worth a
    uniqueness guard at import time (import_cell.py).

190. **CHECK (cross-table item names):** no name exists in two of
    items/weapons/armor/crafting_materials — `_find_item`'s first-table
    wins order is unambiguous today. Same guard-worthy invariant as #189.

191. **NOTE (move_player companion follow, line 434):** the active NPC
    companion follows between cells with NO cell check (`WHERE active=1
    AND is_player=0` — every active companion, wherever it stands, is
    teleported to the destination). Since set_active_companion always
    places the companion in the player's cell, this is equivalent in
    practice — but if a companion's x,y is ever edited independently (or
    a bug leaves one behind), it silently follows anyway. The pet follow
    (line 431) DOES check `cell=?` (old player cell) — inconsistent
    filtering between pets and npcs. Align them.
192. **NOTE (_handle_death monster drops):** monster drops only transfer
    if the drop name exists as a crafting_materials row; anything else in
    `drops` is silently skipped (no loot line, no error). Generation
    should be checked to only reference real materials — a spot-check of
    the 4 live monsters' drops vs crafting_materials would confirm.

193. **CHECK (monster drops):** all 4 live monsters' drops resolve to
    real crafting_materials rows — no dangling references today.

194. **CHECK (all live cross-references):** plant harvests, quest
    rewards/punishments, step rewards, and quest sources all resolve
    against their target tables — zero dangling references in the live
    DB. (Quest steps' `cell` values and puzzle names were spot-checked
    earlier — also consistent.) The generation discipline is good; the
    engine's silent-skip behavior (#192) remains a latent risk for future
    batches.

195. **CHECK (equipment + holders):** every equipped slot across all npcs
    resolves to a real item row; every holder value is a real npc name or
    a real "x,y" cell. Clean.

196. **RETRACTED (was: DATA BUG — Bram's zone wrong).** Owner
    clarification (2026-12-23): zones within a cell are loose tracking for
    groups/things; NPCs, the player, monsters, and critters may move between
    zones freely. Bram's 'Slime Glade' tag is therefore not a defect — no
    row edit made. (The phantom-zone grouping quirk in the writer scene is
    a cosmetic consequence of the same loose model, not a bug.)

197. **BATCH FILES (database/batches/):** quest batch JSONs (03-06, 08)
    use `quest_steps.quest_name` — the OLD text-key shape; the live schema
    wants `quest_id`. They also carry `_note` / `player_kit` top-level
    keys that are not tables. These batches are already applied (the 6
    live quests match them), so they are historical artifacts — but
    re-importing any of them via import_cell.py would fail or corrupt
    (import_cell has no quest_id resolution). Mark them archived or add
    a name→id resolver if they are ever re-run. 07_spells.json's
    `player_kit` key is similarly non-table.

198. **CHECK (player kit):** the player row's spells_known (Spark, Mend)
    matches batch 07's player_kit. NOTE: "Mend" must exist in the spells
    table for cast_spell to resolve it — verify below.

199. **DOC (cells.md cell_type line):** cites the OLD 10-type list
    "(market, residential, quest, wilderness, monsters, dungeon, ruins,
    crossroads, water, sacred, ...)" as "the overview's list" — but
    cell_generation_overview.md now documents 21 NEW types (Village,
    City, ...). The two guides contradict each other; this is the doc
    face of #118. Reconcile: either cells.md points at the new list or
    the overview reverts. One source of truth for cell_type.
200. **OK (npcs.md):** covers talking_style, sex, active, fight_or_flight,
    and the companion-kit guidance — current with the schema and the
    companion system. No gaps found.

---

## Pass 7 — remaining generation guides, batches tooling, engine deep-dive (2026-12-23, continued)

201. **DOC (monsters.md): "the monster's `current_hp` stays at 0 (the row
    persists as a corpse fact)" is FALSE for melee kills.** `engine.attack`
    deletes the monster row on death (`DELETE FROM monsters`, line ~689) —
    there is no corpse row after a melee kill. Only `cast_spell` kills leave
    the row behind (see #202), and even those go away on a follow-up melee
    hit. The guide tells writers to count on a corpse fact that melee does
    not create. Either the code or the doc is wrong; the doc's sentence
    should go or the delete should go.

206. **BUG (engine.py `_check_kill`, EMPIRICALLY CONFIRMED): kill steps
    are cell-clear checks, not target checks — in a multi-monster cell the
    step is unclearable until EVERY monster in the cell is dead.**
    Logic: `alive = monsters in cell with current_hp > 0`; if any alive,
    the step is refused — whether or not the step's named target is among
    them. Verified on a copy: Ringstead Ghoul dead + Ghoul Matron alive in
    (-4,2), step "kill the ringstead ghoul at the old mill" -> refused
    with "Ghoul Matron still stands in this cell" even though the named
    target IS dead. The live quests escape this only by luck: Grull (2,2)
    and Tunnel Nest-Mare (1,-1) are each alone in their cells. Any future
    multi-monster quest cell (or a monster spawned/moved in) makes the
    kill step a cell-clear requirement the prose never stated. Fix: if
    the step text names a monster, check ONLY that name's hp; fall back to
    cell-clear only when no alive monster is named (the "clean out" case).

207. **NOTE (engine.py `db.commit()` inside set_active_pet /
    set_active_companion / companion_follow / engine CLI main):** these
    four call `db.commit()` directly (lines 842, 863, 879, 907, 1744).
    #53/#130 say "engine functions never commit" — that is now inaccurate:
    the pet/companion commands DO commit mid-turn. Effect: a /pet or
    /companion swap is durable even if the turn later fails (the narration
    is not), and it splits the turn's transaction — a failed turn after a
    /pet commit leaves the pet switch applied and the rest of the turn's
    changes in the open transaction (#130's leak). CLI main's commit is
    fine (it is the script's own connection). Align: either commit
    everywhere or nowhere; the /pet commands are play.py-driven (not
    turn-driven) so their commit is arguably correct — document the split.

208. **NOTE (question_tree.py TIME pathway): `advance_time` always ticks
    exactly 1 turn regardless of `time.duration`.** The Set 2 duration
    string is narration-only (line 1900-1901: it is appended to events as
    flavor text; the engine call is hardcoded `{"turns": 1}`). A player
    who says "wait three days" gets one turn of plant cooldown. Extends
    #15 (already notes the turns-arg-is-always-1 fact); the duration field
    gives the model a place to WRITE a duration that the engine ignores —
    either parse it or drop the field from the Set 2 spec.

209. **NOTE (engine.py `maybe_hostile_initiative` fires on TIME turns):**
    TIME is not in `_CALM_ABSENE`, so a "wait/listen/rest" turn is a calm
    turn and a nearby hostile can strike during it (25% chance, per-enemy
    3-turn cooldown). This is defensible design (waiting in a monster's
    zone is risky) but undocumented in engine.py's comment, which says
    "on a calm turn (no combat/interaction pathway fired)" — TIME is an
    interaction pathway in spirit. One-line doc fix.

210. **CHECK (make_husks.py): verified correct against the live DB.**
    2,025 cells = 45x45; all 1,925 husk cells match `region_of()` exactly
    (0 mismatches); the script is idempotent (skips existing coordinates);
    terrain rotation is deterministic. Its docstring "30x30 to 45x45" and
    "all 100 Windswept Plains cells" are stale (#98-class) but the code is
    sound. `cells_log.sql` is a consistent paper trail using the OLD
    10-type cell_type vocabulary (residential/wilderness/water/quest/...)
    — same as the live DB's actual cell_type values (verified: live DB
    uses exactly the old 10 types, NOT the new 21 from
    cell_generation_overview.md — see #118/#199; the DB and cells_log
    agree with each other, the overview disagrees with both).

211. **DOC (map.html): stale generated artifact.** Shows "100/900 cells
    planned", Windswept Plains only, all cells "unplanned" — generated
    before the husk expansion. `view_map.py --html` regenerates it
    (line 198 writes map.html); re-run to refresh. Cosmetic, but it is a
    committed-looking file that misrepresents the world.

212. **CHECK (generation guides, remaining):** items.md, weapons.md,
    armor.md, spells.md, monsters.md, critters.md, plants.md, buildings.md,
    regions.md, npc_races.md, puzzles.md, crafting_materials.md,
    item_backups.md, turn_history.md — all read. Quality is high and they
    match schema.sql and the engine closely. Deviations found:
    - monsters.md corpse claim (#201).
    - plants.md says "advance_time decrements current_cooldown" — true,
      but only for the player's cell (#15); the guide does not mention
      the limitation.
    - weapons.md "On an NPC's death, everything they carry or wear
      transfers to the killer" — true for npc-on-npc and npc-on-player
      kills; when a MONSTER is killed by an npc, monster drops transfer
      but an attacking npc's own gear is untouched (correct); when the
      PLAYER kills an npc, `_handle_death` moves holdables to the player —
      but the dead npc's EQUIPPED slot values are cleared to NULL while
      the item rows keep holder=npc-name only if they were in inventory;
      equipped items keep `holder=<dead npc>` — verified by code read:
      `_handle_death` moves `WHERE holder=victim_name` rows, and
      equip_to sets holder to the npc name, so equipped items DO transfer.
      OK — guide is accurate.
    - puzzles.md binding rule ("step must name the puzzle exactly") matches
      `puzzle_row` implementation. OK.
    - spells.md tier table matches the live spells table exactly
      (verified: Spark 8/4 ... Ruin Ray 85/100, Mend heal 30/12 — all
      present; the player's "Mend" resolves). Closes #198's open question.
    - npc_races.md: 12 races claimed, 12 live. OK.

213. **NOTE (engine.py enchant_item — backup-before-validate, extends
    #49):** the item_backups INSERT happens BEFORE the stat_bonuses type
    check and BEFORE the fee payment, so a rejected enchant (bad stats,
    rename collision — no, rename collision returns before backup; bad
    stats returns AFTER backup) leaves an orphan backup row that gets
    committed by the next turn's `with db:` (#130). Also: when `paid_to`
    is set but `payer` row is missing, `payer_gold` stays 0 and the
    CAN'T-AFFORD refusal fires — fine. And `enchantment_damage` for a
    NON-weapon table is silently dropped (the `if table == "weapons"`
    guard) — a model passing damage for an armor enchant gets no error,
    just a ignored field. Minor.

214. **NOTE (question_tree.py ENCHANT has no Set 3 gate):** every other
    state-changing pathway (COMBAT, TRADE, TAME, PUZZLE, MOVE, THREATEN,
    DE-ESCALATE, COMMAND, BUILDING, HARVEST) has at least one gate or
    value in `build_set3_fields`; ENCHANT, CAST, ITEM, QUEST, INSPECT,
    TIME route entirely from Set 2 with no judge pass. For ENCHANT this
    means the model's Set 2 stat-bonuses/description are applied without
    any adjudication of whether the enchantment is thematically warranted
    this turn — the only gate is the Set 1 "knows Enchant spell or
    enchanter present" check. Given Set 2 coerces ints (#186 covers the
    poisoning class), the remaining risk is balance (model grants +5
    strength) not correctness. Worth a `enchant.warranted` gate if
    enchantment becomes a bigger system.

215. **NOTE (engine.py `_handle_death` gold transfer is attacker-table
    gated):** gold and holdables transfer only `if atable == "npcs"` —
    a monster killing a monster (or a pet order gone wrong) moves nothing;
    loot vanishes. No live path does this today (retaliation targets the
    player; initiative targets the player), but the guard means ANY
    future monster-vs-monster combat silently eats loot. One-line doc or
    decision: monsters never loot, by design or by oversight?

216. **CHECK (live DB cell_type):** the live cells use exactly the OLD
    10-type vocabulary (crossroads, dungeon, market, monsters, quest,
    residential, ruins, sacred, water, wilderness) — consistent with
    cells_log.sql and view_map.py's legend, inconsistent with
    cell_generation_overview.md's new 21-type list (#118/#199). The
    overview is the outlier; map rendering and generation history agree
    on the old list. Strengthens #199's recommendation: update the
    overview (or migrate the DB deliberately), not the code.

217. **CONFIRMED (#173 relocate_npc pet drag, empirically verified):**
    with the player and Bram both at (0,-1) and an active pet (Sorrel) in
    the same cell, `relocate_npc(name='Bram', location='the far side of
    the cell')` moved Sorrel's location_in_cell to 'the far side of the
    cell' too — the pet is dragged to wherever a threatened NPC flees,
    not to follow the player. The pet's cell coordinate is unchanged, so
    the damage is zone-only, but the behavior contradicts the function's
    own comment ("the active pet follows the player within the cell too")
    and the critters.md rule ("tamed-but-inactive pets stay where they
    are"; the ACTIVE pet should track the PLAYER). Fix: drop the drag, or
    move the pet to the player's zone instead. Note the live DB already
    has a desynced pet: Sorrel (active=1) has cell='0,1' while Pebble
    (active=0, tamed=1) also sits at '0,1' — both tamed critters share a
    cell that is not the player's (0,-1); harmless under current rules
    (only active pets move) but shows tamed pets accumulate in old cells.

218. **DOC SWEEP COMPLETE (2026-12-23):** every file in the repo has now
    been read at least once — all 15 .py modules, all 21 generation
    guides + schema.sql + schema_design.json, world_theme.md, README,
    GAMEPLAN, QUEST_SYSTEM_HANDOFF, NPC_DIALOGUE_INTEGRATION, prompts/
    (both), web/index.html, map.html, database/batches (13 JSON +
    make_husks.py + cells_log.sql). Findings #1-#218 stand as the
    record. Remaining known-stale artifacts (all noted, none fixed per
    audit-only mode): README lines 27/60/70, GAMEPLAN line 34, view_map
    "of 900" (#181/#182), setup_quest.py retired schema (#34),
    designer_server.py -> web/designer.html missing (#64-class),
    map.html stale (#211), batches 03-06/08 old quest_name shape (#197).
219. **DOC STALENESS SWEEP (planning documents, 2026-12-23, on request):**
    inventoried every planning/handoff document against the live repo.
    Verdicts:
    - **GAMEPLAN.md (plan of record, 2026-12-07) — MOSTLY STALE.**
      Stale specifics: (a) item 7 says the gateway is `:8090` /
      `qwen4-35b-a3b` — llm.py now points at `:8000` / `qwen4-35b`
      (NPC_DIALOGUE_INTEGRATION item 1 records the swap; GAMEPLAN was
      never updated); (b) "Known inconsistencies" says world_generation.md
      documents 49 cells/10 regions — that file no longer exists at all
      (replaced by database/generation/ + its guides); (c) "53 quests with
      zero quest_steps" — long obsolete (6 quests, 17 steps, live); (d)
      Phase 0-4 checkboxes were never ticked though Phase 1/2 work plainly
      happened (quest batches 01-10 applied, hostile initiative, companion
      commands, puzzles, random events all landed Dec 16-22); (e) the
      plan's own dates ("now → ~Dec 14", "→ ~Dec 20", "→ ~Jan 10", "→ ~Jan
      25") have all passed with no status update. The DECISIONS section
      (45x45 scale, test order, browser release surface) is still valid;
      the phases/handoff-log sections need a rewrite or an "as of" stamp.
    - **QUEST_SYSTEM_HANDOFF.md (2026-12-16) — COMPLETE, HISTORICAL.**
      The migration it orders is done and verified: live quests/quest_steps
      match the §5 DDL exactly (id/name/source/reward/punishment/status;
      quest_id/is_final/UNIQUE(quest_id,step)), all 6 quests have exactly
      one is_final step. Its §4 "current state" (53 old quests, 0 steps)
      and §8 commit instructions are spent. Its §10 open items appear
      resolved in the live schema (cell nullable, no FKs, status enum as
      specified). Keep as a design record; mark it DONE at the top or move
      it to an archive folder so no agent re-runs the migration.
    - **NPC_DIALOGUE_INTEGRATION.md (2026-12-15) — MOSTLY CURRENT, two
      stale items:** (a) item 5 says `database/generation/npcs.md` is
      empty (0 bytes) — it is now 6,507 bytes and current (verified in
      pass 6, finding #200); (b) item 7's backup warning is accurate but
      the backups/ layout changed since (each backup is now a DIRECTORY
      containing database/world.db, and the pre-2026-12-15 ones indeed
      lack talking_style — verified: 2026-12-01 backup has no
      talking_style and still holds the old 53-quest shape; the 2026-12-16
      backup has the column). Items 1-4, 6 remain accurate.
    - **README.md — stale as already recorded** (#110-#117): schema paths,
      "10 questions"/nine-category Set 1 description (the tree now has
      more categories incl. puzzle/command/enchant/zone), world_generation.md
      reference (file gone), "empty until pregenerated" world.db (it holds
      2,025 cells), missing run_game.sh from the layout block (it exists
      and works — verified).
    - **database/world_theme.md, prompts/*.txt — current** (style guide and
      live prompts; reviewed in earlier passes, no staleness found).
    - **backups/ hygiene:** all 11 real backup directories verified
      present, each containing database/world.db. (A 0-byte file
      `backups/2026-12-22T19-45-world.db-pre-hostile-initiative` turned up
      during the sweep — it was an artifact of my own sqlite3 probe
      opening a nonexistent path; deleted. No pre-existing stray files.)
    - No other planning documents exist in the repo (checked: only the
      five .md docs above + NOTES.md + database/*.md guides + V1-V4 are
      outside V5).
220. **DOC CLEANUP APPLIED (2026-12-23, on request):** the stale planning
    documents and references found by #219 have been cleaned up. Changes:
    - **GAMEPLAN.md** — status header added; decision 7 corrected to the
      live gateway (:8000 / qwen4-35b, with the 12-15 swap noted); "Known
      inconsistencies" rewritten (world_generation.md gone, 53-quests gone,
      README paths fixed, cell_type split flagged); Phases 0-3 re-marked to
      match reality (Phase 2 done; Phase 3 partially done ahead of plan —
      husks landed); handoff log extended through 2026-12-23. Team decisions
      1-6 untouched.
    - **README.md** — rewritten: schema paths point at database/generation/;
      layout block adds play.py, npc_speaker.py, import_cell.py, prompts/,
      batches/; Set 1 description matches the 14-question worksheet; running
      section uses play.py/run_turn.py and import_cell.py; design-decisions
      gains the integer-id quest entry. World-db description no longer says
      "empty until pregenerated".
    - **QUEST_SYSTEM_HANDOFF.md** — DONE banner at the top (migration
      verified 2026-12-23; do-not-re-run warning); body otherwise untouched
      (it is the design record).
    - **NPC_DIALOGUE_INTEGRATION.md** — status line notes the 12-23
      re-check; item 5 marked CLOSED (npcs.md written, 6.5 KB, covers
      talking_style + sex). Items 1-4, 6-7 untouched (still accurate; item 4
      remains open by design).
    - **view_map.py** — the two hard-coded "of 900" (#181/#182) now compute
      `(X1-X0+1)*(Y1-Y0+1)` = 2,025. Verified: terminal prints "2025 of
      2025"; `--html` regenerates map.html with "2025/2025 cells planned"
      and all nine regions at 225 (map.html is gitignored, so the refresh
      is local-only).
    - **setup_quest.py** — deprecation banner + `sys.exit(1)` guard before
      any DB access (#34): it writes the retired quest schema and would
      raise on the first INSERT; now it refuses to run with an explanation.
      The dead code below the guard is left in place as the historical
      example (removing it is a delete-the-file decision for the owner).
    - **question_tree.py** — module docstring's Set 1 list updated from the
      old 10 questions to the current 14 (command, cast, puzzle, zone added;
      REST renamed from "time"). Docstring-only; no behavior change; file
      compiles.
    - **Left alone deliberately:** designer_server.py / cell_designer.py
      (untracked, owner's in-progress work — designer.html is still missing,
      but that file is theirs to finish); database/generation/
      cell_generation_overview.md (owner's uncommitted edit); the cell_type
      taxonomy decision (#118/#199/#216 — a design choice, not a doc fix);
      README's historical "V4 -> V5" section (still true as history).
    - All .py files compile after the edits. Live DB untouched. No commits.

### Fix phase (2026-12-23) — five triaged fixes, applied one by one

- **Fixed & removed: #25 (API key in llm.py source).** `API_KEY` now reads
  `os.environ.get("AI_RPG_API_KEY", "")`; a small `_load_dotenv()` helper
  (called at import, no new dependency) reads `KEY=VALUE` lines from `.env`
  next to llm.py without overriding existing env vars. The original key was
  moved to `.env` (`AI_RPG_API_KEY=...`, chmod 600, value never displayed);
  `.env` added to `.gitignore`. Verified: `import llm` loads the key
  (length 48, value not shown), `git check-ignore .env` succeeds. NOTE: the
  old key remains in git history — it should be rotated by the owner; the
  file is still tracked and the history rewrite is out of scope.
- **Fixed & removed: #130 (failed-turn transaction leak).** `run_turn.py`
  wraps the `question_tree.run_turn(...)` call in `try/except BaseException:`
  that rolls back (swallowing `sqlite3.Error` on rollback failure) and
  re-raises before the `with db: _log_turn(...)` block — all three entry
  points (CLI, play.py, web_server.py) share this choke point. Verified on
  a /tmp DB copy with a stubbed `question_tree.run_turn` whose first call
  writes `location_in_cell='Phantom Zone'` then raises: a separate
  connection reads the unchanged zone after the failed turn AND after the
  next successful turn. Pre-fix behavior (confirmed earlier in this audit)
  was that the next turn's `with db:` committed the failed turn's writes.
- **Fixed & removed: #5/#138/#139 (consume_item destroyed any holdable
  row; no custody check; prose classifier mis-consumed).** engine.consume_item
  now refuses non-consumables (weapons/armor/jewelry = worn; crafting_materials
  = stock; only generic `items` rows are consumable) and requires custody
  (holder == player name or the player's cell key). question_tree's CONSUME
  branch emits a CLARIFY when the player doesn't hold the item, and
  `_classify_item_action` gained a `_consumable()` mirror so "use" prose on
  equipment classifies as None (writer narrates) instead of a destructive
  beat. Verified on a /tmp copy: unit cases for all four tables, plus a
  stubbed-LLM end-to-end turn where an NPC-in-cell-held tonic survives the
  beat while a floor tonic is consumed. Design decision recorded: with no
  consumable flag in the schema, "use" on a crafting material is refused —
  if the owner wants materials consumable later, that needs a schema flag.
- **Fixed & removed: #11 (/state 500 on stale equipped item).** web_server
  build_state now checks the unpacked `irow` instead of the tuple. Verified:
  a stale `equipped_weapon` slot yields a clean state payload.
- **Fixed & removed: #187 (corrupted stat_bonuses poisons combat math).**
  `_item_stat_bonuses` coerces each value with `int(v)`, falling back to 0
  on TypeError/ValueError. Verified on a /tmp copy: a weapon with
  `{"strength": "strong"}` no longer breaks `engine.attack` (real call,
  "HIT ... for 7"); floats floor to int; junk JSON still returns {}.
- **Fixed & removed: #203 (falsy-0 HP resurrection).** Both damage sites
  (attack, cast_spell) now use an explicit `is None` check instead of
  `current_hp or _base_max_hp`; an hp-0 target is hit, not treated as full
  HP. Verified on a /tmp copy: hitting an hp-0 target is refused as
  "already dead" (the #91 guard lands first) and the old resurrect path is
  gone from the code.
- **Fixed & removed: #74 (empty spells_known = omniscient caster).** The
  `known and ...` guard is gone: an empty list now means knows-nothing.
  Verified: Pell (`[]`) refused Spark; control — the player still casts
  Mend. Live-DB check: no caster other than the player has spells, so the
  tightening breaks nobody.
- **Fixed & removed: #202 (spell-kill corpse asymmetry).** cast_spell's
  death branch now zeroes + deletes the monster row exactly like attack.
  Verified: Spark-kill leaves no row; no more negative-hp walking corpses
  or duplicate KILL notices from re-hits.
- **Fixed & removed: #204 (heal on a corpse).** cast_spell's heal branch
  refuses an hp<=0 target (MP refunded): "already dead; the wound does not
  close". Verified: Mend on a corpse leaves it dead; living targets heal.
- **Fixed & removed: #91 (dead NPCs stay routable) — routing guards.**
  attack and cast_spell refuse an hp<=0 target ("already dead"); the TALK
  pathway skips the npc_speaker turn for a dead focus and emits a CLARIFY
  ("there is no one left to talk to") that reaches the writer's prompt.
  Verified end-to-end with a stubbed LLM: dead Bram gets no speaking turn
  and the CLARIFY appears in the writer prompt; living Bram still speaks.
  Design decision: rows are NOT deleted (quest givers, scene history);
  "dead" remains `current_hp<=0`, now checked everywhere it matters.
  TRADE to a corpse is still possible in principle — left open (trades
  need a willing seller; a CLARIFY there is the natural follow-up).
- **Fixed: #205 (writer told `hp 130/None` for every NPC).**
  `_entity_full_line`'s npc branch now uses `engine._base_max_hp(row)`.
  The finding's second site (context.py:149) was a misread — that is the
  Monsters block, and monsters DO have max_hp. Verified: npc lines render
  `hp 140/140`.
- **Retracted per owner clarification: #196 (Bram's zone).** Zones within
  a cell are loose tracking for groups/things — NPCs, the player, monsters,
  and critters may move between zones freely. Bram's 'Slime Glade' tag is
  not a bug; no row edit made.
- Numbering note: fixed findings are DELETED from this file, not annotated;
  gaps in the numbering are intentional (#25, #130, #5/#138/#139, #11,
  #187, #74, #91, #202, #203, #204, #205).

