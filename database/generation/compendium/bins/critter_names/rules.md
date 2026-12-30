# critter_names — confirmed (example-derived modifiers)

Magical creature types for the `critters` table — small, harmless animals
tied into the magical environment. These are kind names, not proper pet
names: a named individual is still a type (e.g. "Mana Beetle"), and
descriptions and tame requirements are filled in later (phase 2).

## Semantic features (from the user's example set)

- **Modifier = a salient, visible property** of the animal: element,
  color/gemstone, material, habitat/place, diet, pattern/marking,
  behavior/movement, body-part compound, size, or magical substance or
  power. Never abstract/conceptual (`Open`, `Deep`, `Dream`, `Whisper`,
  `Murk`) and never another animal.
- **Compounds are first-class:** one-word compounds (`Ironbark`,
  `Firetail`, `Windwing`, `Leafeater`, `Silverwood`) and hyphenated
  two-part modifiers (`Jade-Backed Turtle`) are allowed.
- **Kinds are real and recognizable**, often specific subtypes
  (`Swallowtail`, `Bullfrog`, `Puffin`), not just generic kinds.
- **Magic comes from the modifier**; the kind stays a real animal.
  At least half the batch uses a magical or gemstone modifier.
- **Form:** `<Modifier> <Kind>`, Title case, ASCII letters only, each
  part 2–12 letters, total letter count at most 24. The modifier may be
  one word or a hyphenated two-part modifier. No apostrophe, number,
  title, or single-word name. Validator:
  `[A-Z][a-z]{1,11}(?:-[A-Z][a-z]{1,11})? [A-Z][a-z]{1,11}` with the
  kind in the whitelist and every modifier part in `MODIFIER_PARTS`
  (biome lists + magic + trait pools in `generate.py`).
- **Kinds (113):** 30 mammals, 14 insects/invertebrates (large,
  charismatic, or distinctive — dragonfly, damselfly, beetle, scarab,
  butterfly, swallowtail, moth, grasshopper, mantis, cicada, katydid,
  ladybug, roach, snail), 55 real bird species, 14 amphibians/reptiles
  (including bullfrog, axolotl, chameleon, treefrog). No larger or
  dangerous kinds (wolf, bear, snake, dragon, etc.). **No kind may
  appear more than 4 times in the bin** (enforced by the generator).
- **Biomes (the nine seeded regions):** Blackstone Foothills, Cliffs of
  Aethelgard, Fire Opal Caverns, Frostglass Mountain, Moonfern Marsh,
  Silverwood Forest, Sunken Forest, Sunstone Desert, Windswept Plains.
  **Batches of 36: exactly 4 per biome**, non-alphabetical, varied
  modifiers and kinds. **Full target: 216** (24 per biome, 6 batches).
- **Storage:** `{name, biome}` only — no sex or group (the `critters`
  table has neither). `sorted.json` is grouped: `{biome: [names sorted]}`.
- **Uniqueness:** exact/case-insensitive dedupe against all bins and DB
  names. Within this bin: no prefix variants and no pairs differing by
  at most 2 letters (edit distance). Sharing a modifier with a different
  kind or a kind with a different modifier is fine. Cross-bin
  near-duplicates are fine.
- **Names only** — no descriptions, species notes, or tame requirements.
