# monsters

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | descriptive |
| description | TEXT | look + how it moves/hunts — 1–2 sentences with a hunting tell |
| cell | TEXT | "x,y" — the cell this monster lives in |
| location_in_cell | TEXT | a zone name from the cell's layout; splits encounters into separate zones |
| max_hp | INTEGER | small beasts 40–80, serious threats 100–200, one boss 300+ |
| current_hp | INTEGER | start at max_hp |
| attack_moves | TEXT (JSON array of objects) | embedded moves `{name, description, damage}`; one or two (see `attack_moves.md`) |
| drops | TEXT (JSON array) | → crafting_materials.name; 1–2 materials |
| agility | INTEGER | 1–10, default 4; fast creatures 6–9, slow brutes 1–4 |
| gold | INTEGER | coin the creature carries; transfers to the killer on death. Most are 0; small valuables for a few (slimes 2–3, raiders more) |

## Generation Rules

- ~300 rows total (scales with ~900 cells). Only in cells whose type fits.
- **No monsters in Ring 1** (starter cells). First appearances in Ring 2+.
- **Magical in nature.** Not real animals. Mix of: fantasy-modified real creatures (a wolf with ember-fur),
  pure fantasy creatures (a small storm elemental, a moss-backed newt spirit), and occasionally
  a real animal pushed into uncanny territory (a crow with too many eyes).
- `location_in_cell`: a zone name from the cell's layout; put groups of the same kind in one zone so they don't scatter.
- `max_hp` tiers by ring: Ring 2–3: 40–80, Ring 4–5: 100–200, Ring 6+: 200–300, ONE boss 300+.
- `attack_moves`: one or two embedded move objects whose damage matches the tier.
- `drops`: 1–2 crafting_materials that fit the creature. These are a primary source of materials.

## Cross-References

- References: `crafting_materials.name` (attack moves are embedded on the row, not referenced)
