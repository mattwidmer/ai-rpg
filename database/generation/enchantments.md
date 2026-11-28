# enchantments

## Schema

| Field | Type | Notes |
|-------|------|-------|
| name | TEXT PK | "attack_boost", "lesser_sturdiness" |
| description | TEXT | what it looks like on the object + how it activates — one or two sentences of visible effect |
| damage | INTEGER | weapons: 1–50 added to normal attacks (most 1–15, legendary up to 50) \| NULL |
| defense | INTEGER | armor: 1–50 added to normal armor (most 1–15, legendary up to 50) \| NULL |
| speed | INTEGER | boots with speed enchantments / heavy armor with lightness; 1–5 \| NULL |
| vitality | INTEGER | jewelry; 1–5 \| NULL |
| strength | INTEGER | jewelry; 1–5 \| NULL |
| wisdom | INTEGER | jewelry; 1–5 \| NULL |
| fortitude | INTEGER | jewelry; 1–5 \| NULL |
| arcana | INTEGER | jewelry; 1–5 \| NULL |
| agility | INTEGER | jewelry; 1–5 \| NULL |
| charisma | INTEGER | jewelry; 1–5 \| NULL |

## Generation Rules

- ~15 rows total.
- Most have exactly ONE stat modifier in the 1–5 range.
- A few legendary weapon/armor pieces carry damage/defense 20–50.
- `description`: visible effect on the object + activation ("the steel drinks the light; edges leave a faint blue seam").
- Stat modifiers are mechanical: they add to the wearer's effective stat (see engine equipment stacking).

## Cross-References

- Referenced by: `items.enchantments`, `weapons.enchantments`, `armor.enchantments`
