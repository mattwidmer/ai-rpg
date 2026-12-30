#!/usr/bin/env python3
"""Generate compendium names in batches, dropping duplicates.

Usage:  python3 database/generation/compendium/generate.py <bin> [--count N] [--target N]

Reuses the shared llm.py client (Radiance-Omni, http://127.0.0.1:8000).
Only bins whose rules have been confirmed are defined below; other bins
refuse to run. Phase 1 is names only.
"""
import argparse, json, os, re, sqlite3, sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent.parent  # project root
sys.path.insert(0, str(ROOT))
import llm  # shared Radiance-Omni client; key from .env

# llm.py defaults to a model that is not currently served; use the
# model actually loaded on the Radiance-Omni server.
MODEL = "muse-glimmer-1.5-30b-superquant-16gb-v1"

# Concrete, physical modifiers allowed as the first part of a critter
# name, per biome. Abstract/conceptual modifiers (Open, Deep, Dream,
# Whisper, Murk) and other animal kinds (Gull) are excluded: a modifier
# must denote an element, color, material, texture, habitat, or light.
CRITTER_MODIFIERS = {
    "Blackstone Foothills": {"slate", "granite", "ember", "boulder",
                             "ashen", "stone", "coal", "iron", "rust",
                             "cinder", "pebble", "flint"},
    "Cliffs of Aethelgard": {"cliff", "ridge", "sky", "wind", "stone",
                             "salt", "foam", "spray", "rocky", "azure",
                             "silver", "storm"},
    "Fire Opal Caverns": {"fire", "opal", "ember", "glow", "crystal",
                          "pyre", "flame", "lava", "coal", "cinder",
                          "amber", "ruby", "scarlet", "gold"},
    "Frostglass Mountain": {"frost", "ice", "crystal", "snow", "glacier",
                            "winter", "white", "silver", "pale", "blue",
                            "mist", "stone"},
    "Moonfern Marsh": {"moon", "fern", "moss", "mist", "tide", "dew",
                       "green", "emerald", "jade", "silver", "reed",
                       "bog"},
    "Silverwood Forest": {"silver", "leaf", "acorn", "velvet", "moss",
                          "glimmer", "green", "amber", "oak", "pine",
                          "fern", "gold", "brown", "hazel"},
    "Sunken Forest": {"sunken", "drowned", "mist", "tide", "moss",
                      "fern", "green", "silver", "stone", "root", "bog",
                      "reed", "mud", "swamp"},
    "Sunstone Desert": {"sun", "sand", "amber", "dune", "solar",
                        "copper", "gold", "red", "scarlet", "stone",
                        "rock", "dust", "bone", "ivory"},
    "Windswept Plains": {"wind", "meadow", "russet", "grass", "sky",
                         "gold", "green", "brown", "stone", "dust",
                         "storm", "sun", "amber", "wheat"},
}

# Magical modifiers usable in any biome: they denote light or a magical
# effect (not abstract/conceptual states like Dream or Whisper).
CRITTER_MAGIC_MODIFIERS = {
    "glimmer", "shimmer", "starlit", "moonlit", "luminous", "rune",
    "ethereal", "crystal", "mana", "teleporting", "firetail",
    "windwing", "glacial",
}

# Trait modifiers from the user's example set: gemstones, materials,
# habitat/place, diet, pattern/marking, behavior/movement, body-part
# compounds, and size. Hyphenated modifiers (Jade-Backed) draw both
# parts from this pool (or the biome/magic pools).
CRITTER_TRAIT_MODIFIERS = {
    "sapphire", "ruby", "emerald", "jade", "iron", "ironbark",
    "ironclad", "ore", "giant", "striped", "spotted", "banded",
    "leafeater", "fluttering", "burrowing", "climbing", "gliding",
    "silverwood", "foothill", "backed", "tailed", "winged", "maned",
    "crested",
}

# Abstract/conceptual modifier parts are banned (Open, Deep, Dream,
# Whisper, Murk). Concrete compounds built from physical/magical roots
# (Pebbleback, Crystalwing, Ruby-Eyed, Mana-Charged) are welcome.
BANNED_MODIFIERS = {"open", "deep", "dream", "whisper", "murk",
                    "mysterious", "gloomy", "dreary", "lonely", "sad",
                    "happy", "angry", "quiet", "silent", "hidden",
                    "secret", "eternal", "endless", "infinite",
                    "boundless", "limitless", "nameless"}

# Small, harmless animal kinds allowed as the second part of a critter
# name. Insects are limited to larger, charismatic kinds (dragonflies,
# scarabs, beetles); birds are real species. No kind may appear more
# than rule["kind_cap"] times in a bin.
CRITTER_KINDS = {
    # mammals
    "fox", "cat", "dog", "otter", "weasel", "mink", "ferret",
    "chipmunk", "squirrel", "rabbit", "hare", "mouse", "rat", "vole",
    "shrew", "mole", "bat", "hedgehog", "skunk", "raccoon", "opossum",
    "gopher", "marmot", "badger", "groundhog", "hamster", "gerbil",
    "cavy", "porcupine", "armadillo",
    # insects and invertebrates (large, charismatic, or distinctive)
    "dragonfly", "damselfly", "beetle", "scarab", "butterfly",
    "swallowtail", "moth", "grasshopper", "mantis", "cicada",
    "katydid", "ladybug", "roach", "snail",
    # birds (real species)
    "finch", "wren", "sparrow", "robin", "chickadee", "titmouse",
    "warbler", "thrush", "goldfinch", "grosbeak", "towhee",
    "mockingbird", "hummingbird", "swallow", "swift", "dove", "jay",
    "nuthatch", "kinglet", "bunting", "canary", "bluebird", "starling",
    "owl", "cardinal", "oriole", "crow", "raven", "magpie",
    "woodpecker", "flicker", "kingfisher", "sunbird", "lorikeet",
    "parakeet", "budgerigar", "cockatoo", "parrot", "pigeon", "duck",
    "teal", "heron", "egret", "ibis", "puffin", "tern", "gull",
    "petrel", "lark", "pipit", "wagtail", "vireo", "shrike",
    "nutcracker", "toucan",
    # amphibians and reptiles
    "frog", "bullfrog", "toad", "newt", "salamander", "axolotl",
    "gecko", "skink", "anole", "lizard", "turtle", "tortoise",
    "chameleon", "treefrog",
}

# Baked-in rules per bin. Add a bin only after its rules are confirmed.
BIN_RULES = {
    "first_names": {
        "target": 500,
        "batch": 16,
        "sexed": True,
        "quota": 1,  # per (group, sex) per batch
        "groups": ["Humans", "Elves", "Wizards", "Dwarves",
                   "Lizardfolk", "Frogfolk", "Merfolk", "Birdmen"],
        "system": (
            "You generate first names for NPCs in a "
            "fantasy RPG. Output only JSON: {\"names\": [{\"name\": \"<first name>\", "
            "\"sex\": \"male\" or \"female\", \"group\": \"<group>\"}, ...]} "
            "with exactly 16 entries: 8 male and 8 female, and exactly 2 "
            "per group (1 male and 1 female) for each of: Humans, Elves, "
            "Wizards, Dwarves, Lizardfolk, Frogfolk, Merfolk, Birdmen. "
            "Each name is one word, Title case, ASCII letters only, 3 to "
            "14 letters. Flavor each name for its group: distinctive, "
            "fantasy-flavored names are welcome, especially for "
            "non-Human groups, as long as the name is readable and "
            "pronounceable. Common real-world first names are allowed "
            "too; do not repeat a name you have already given. No "
            "titles, numbers, hyphens, or apostrophes."
        ),
        "validate": lambda n: bool(re.fullmatch(r"[A-Z][a-z]{2,13}", n)),
    },
    "surnames": {
        "target": 500,
        "batch": 16,
        "sexed": False,
        "quota": 2,  # per group per batch
        "groups": ["Humans", "Elves", "Wizards", "Dwarves",
                   "Lizardfolk", "Frogfolk", "Merfolk", "Birdmen"],
        "system": (
            "You generate surnames for NPCs in a fantasy RPG. Output only "
            "JSON: {\"names\": [{\"name\": \"<surname>\", \"group\": \"<group>\"}, ...]} "
            "with exactly 16 entries and exactly 2 per group for each of: "
            "Humans, Elves, Wizards, Dwarves, Lizardfolk, Frogfolk, "
            "Merfolk, Birdmen. Do not include a sex field. A surname may "
            "be one word, two parts joined by a hyphen, or a person-of-"
            "place form: a part, then \" of the \", then a part. Never "
            "use a space-separated two-word surname. Each part is Title "
            "case, ASCII letters only, 2 to 15 letters, and the total "
            "letter count is at most 24. The second part of a hyphenated "
            "surname must be person-flavored (occupation, trait, "
            "ancestry, nature, material) and never a bare place noun "
            "such as vale, grove, hollow, pond, reef, tide, brook, "
            "marsh, meadow, lane, forest, wood, shore, bay, cliff, "
            "peak, ridge, valley, garden, orchard, mill, field, glen, "
            "dell, fen, moor, heath, coast, harbor, haven, port, cove, "
            "inlet, lagoon, swamp, or bog; place nouns belong only in "
            "the \" of the \" form. Flavor each surname for its group: "
            "distinctive, fantasy-flavored surnames are welcome, "
            "especially for non-Human groups, as long as the surname is "
            "readable and pronounceable. Common real-world surnames "
            "are allowed too; do not repeat a surname you have already "
            "given, do not reuse the same first part or opening root, "
            "and do not list the batch in alphabetical order. Mix the "
            "forms in every batch: several one-word surnames, several "
            "hyphenated surnames, and several \" of the \" surnames. "
            "Vary the opening letters and the naming pattern "
            "(occupation, trait, ancestry, nature, material). No "
            "titles, numbers, or apostrophes."
        ),
        "place_parts": {
            "vale", "grove", "hollow", "pond", "reef", "tide", "brook",
            "marsh", "meadow", "lane", "forest", "wood", "woods", "shore",
            "bay", "cliff", "peak", "ridge", "valley", "garden", "orchard",
            "mill", "field", "glen", "dell", "fen", "moor", "heath",
            "coast", "harbor", "haven", "port", "cove", "inlet", "lagoon",
            "swamp", "bog",
        },
        "validate": lambda n: bool(re.fullmatch(
            r"[A-Z][a-z]{1,15}(?:-[A-Z][a-z]{1,15}| of the [A-Z][a-z]{1,15})?", n))
            and sum(ch.isalpha() for ch in n) <= 24,
    },
    "critter_names": {
        "target": 216,
        "modifiers": CRITTER_MODIFIERS,
        "batch": 36,
        "sexed": False,
        "quota": 4,  # per biome per batch
        "kind_cap": 4,  # no animal kind more than 4 times in the bin
        "field": "biome",
        "biomes": ["Blackstone Foothills", "Cliffs of Aethelgard",
                   "Fire Opal Caverns", "Frostglass Mountain",
                   "Moonfern Marsh", "Silverwood Forest",
                   "Sunken Forest", "Sunstone Desert",
                   "Windswept Plains"],
        "same_first_part": False,  # Ember Fox / Ember Cat share a modifier fine
        "vary": "biome, modifier, and animal kind",
        "system": (
            "You generate names for small magical creature types in a "
            "fantasy RPG. Output only JSON: {\"names\": [{\"name\": "
            "\"<Modifier> <Kind>\", \"biome\": \"<biome>\"}, ...]} "
            "with exactly 36 entries and exactly 4 per biome for each "
            "of: Blackstone Foothills, Cliffs of Aethelgard, Fire Opal "
            "Caverns, Frostglass Mountain, Moonfern Marsh, Silverwood "
            "Forest, Sunken Forest, Sunstone Desert, Windswept Plains. "
            "Each name is exactly two words, Title case, ASCII letters "
            "only, each part 2 to 12 letters, total at most 24 letters. "
            "Compound modifiers built from concrete roots are "
            "welcome (Pebbleback, Stoneclaw, Glacierwing, Ruby-Eyed, "
            "Mana-Charged). The first word is a modifier describing a "
            "salient, "
            "visible property of the animal: an element, a color or "
            "gemstone, a material, a habitat or place, a diet, a "
            "pattern or marking, a behavior or movement, a body-part "
            "compound (one word, or hyphenated: Firetail, Windwing, "
            "Jade-Backed), a size, or a magical substance or power. "
            "Never use an abstract or conceptual modifier (Open, Deep, "
            "Dream, Whisper, Murk) and never use another animal as a "
            "modifier. At least half of the entries (18 or more of 36) "
            "must use a magical or gemstone modifier: Mana, Glimmer, "
            "Shimmer, Starlit, Moonlit, Luminous, Rune, Ethereal, "
            "Crystal, Firetail, Windwing, Teleporting, Sapphire, Ruby, "
            "Emerald, Jade, Opal, Amber. Favor modifiers that fit the "
            "entry's biome, but any family may be used. The second "
            "word must be one of these small, harmless animal kinds, "
            "chosen for variety (no kind more than twice in this "
            "batch): mammals: fox, cat, dog, otter, weasel, mink, "
            "ferret, chipmunk, squirrel, rabbit, hare, mouse, rat, "
            "vole, shrew, mole, bat, hedgehog, skunk, raccoon, "
            "opossum, gopher, marmot, badger, groundhog, hamster, "
            "gerbil, cavy, porcupine, armadillo; insects and "
            "invertebrates (large, charismatic, or distinctive): "
            "dragonfly, damselfly, beetle, scarab, butterfly, "
            "swallowtail, moth, grasshopper, mantis, cicada, "
            "katydid, ladybug, roach, snail; birds (real species): "
            "finch, wren, sparrow, robin, chickadee, titmouse, "
            "warbler, thrush, goldfinch, grosbeak, towhee, "
            "mockingbird, hummingbird, swallow, swift, dove, jay, "
            "nuthatch, kinglet, bunting, canary, bluebird, starling, "
            "owl, cardinal, oriole, crow, raven, magpie, woodpecker, "
            "flicker, kingfisher, sunbird, lorikeet, parakeet, "
            "budgerigar, cockatoo, parrot, pigeon, duck, teal, "
            "heron, egret, ibis, puffin, tern, gull, petrel, lark, "
            "pipit, wagtail, vireo, shrike, nutcracker, toucan; "
            "amphibians and reptiles: frog, bullfrog, toad, newt, "
            "salamander, axolotl, gecko, skink, anole, lizard, "
            "turtle, tortoise, chameleon, treefrog. No larger or "
            "dangerous kinds. These are creature types, not proper "
            "pet names: no single-word names, no human first names, "
            "no titles, numbers, or apostrophes. Do not repeat a "
            "name, and do not list the batch in alphabetical "
        ),
        "validate": lambda n: bool(re.fullmatch(
            r"[A-Z][a-z]{1,11}(?:-[A-Z][a-z]{1,11})? [A-Z][a-z]{1,11}", n))
            and sum(ch.isalpha() for ch in n) <= 24
            and n.rsplit(" ", 1)[-1].lower() in CRITTER_KINDS,
    },
}

def load_bin(name):
    p = HERE / "bins" / name / "names.json"
    return json.loads(p.read_text()) if p.exists() else {"bin": name, "names": []}

def save_bin(name, data):
    (HERE / "bins" / name / "names.json").write_text(json.dumps(data, indent=1) + "\n")

def write_sorted(name, data):
    """Grouped view: {group: {sex: [names]}} if sexed, else {group: [names]};
    a flat sorted list for name-only bins (no group/sex)."""
    if data["names"] and all(isinstance(e, dict) and "group" not in e
                             and "biome" not in e for e in data["names"]):
        (HERE / "bins" / name / "sorted.json").write_text(
            json.dumps(sorted(entry_name(e) for e in data["names"]),
                       indent=1) + "\n")
        return
    grouped = {}
    for e in data["names"]:
        if isinstance(e, dict):
            key = e.get("group") or e.get("biome")
            if "sex" in e:
                grouped.setdefault(key, {}).setdefault(e["sex"], []).append(e["name"])
            else:
                grouped.setdefault(key, []).append(e["name"])
    for v in grouped.values():
        if isinstance(v, dict):
            for names in v.values():
                names.sort()
        else:
            v.sort()
    (HERE / "bins" / name / "sorted.json").write_text(
        json.dumps(grouped, indent=1) + "\n")

def entry_name(e):
    return e["name"] if isinstance(e, dict) else e

def used_names():
    """Lowercased names already taken: every bin, and first/last names in the DB."""
    taken = set()
    for d in (HERE / "bins").iterdir():
        if d.is_dir():
            taken.update(entry_name(e).lower() for e in load_bin(d.name)["names"])
            pruned = d / "pruned.json"
            if pruned.exists():
                taken.update(e["name"].lower() for e in
                             json.loads(pruned.read_text())["dropped"])
    db_path = Path(os.environ.get("V5_DB") or (ROOT / "database" / "world.db"))
    try:
        db = sqlite3.connect(db_path)
        for (n,) in db.execute("SELECT name FROM npcs"):
            parts = n.split()
            if parts:
                taken.add(parts[0].lower())
                taken.add(parts[-1].lower())
    except sqlite3.Error:
        pass
    return taken

def build_prompt(rule, taken):
    return (
        f"Generate the next batch of {rule['batch']} names. "
        f"Do not reuse any of these names, and do not reuse the same "
        f"opening root or stem as any of them: {sorted(taken)}. "
        f"Vary the opening letters and the naming pattern "
        f"({rule.get('vary', 'place, occupation, trait, ancestry, nature, material')}) "
        f"from batch to batch. Do not list the batch in alphabetical order."
    )

def lev(a, b):
    """Edit distance, capped at 3 (only <=2 matters for dedupe)."""
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--target", type=int, default=None)
    a = ap.parse_args()
    if a.bin not in BIN_RULES:
        sys.exit(f"bin '{a.bin}' has no confirmed rules yet — propose it first")
    rule = BIN_RULES[a.bin]
    want = a.count or a.target or rule["target"]
    data = load_bin(a.bin)
    bad_streak = 0
    print(f"{a.bin}: {len(data['names'])} existing, generating up to {want}")
    while len(data["names"]) < want:
        taken = used_names()
        resp = llm.generate(build_prompt(rule, taken), system=rule["system"],
                            model=MODEL, json_mode=True, use_reasoning=False,
                            temperature=0.9, max_tokens=2000)
        try:
            entries = json.loads(resp["text"])["names"]
        except (ValueError, KeyError, TypeError):
            bad_streak += 1
            print(f"bad JSON batch, skipping ({bad_streak} in a row)")
            if bad_streak >= 5:
                sys.exit(f"aborting after {bad_streak} bad batches — check llm_log.jsonl")
            continue
        bad_streak = 0
        # Prefix variants are only rejected within this bin: a surname
        # sharing a root with a first name (e.g. Lily / Lilypad) is fine,
        # but a derivative of an already-kept surname is not.
        same_bin_taken = {entry_name(e).lower() for e in data["names"]}
        same_bin_names = [entry_name(e) for e in data["names"]]
        kind_counts = {}
        for _n in same_bin_names:
            _k = _n.rsplit(" ", 1)[-1].lower()
            kind_counts[_k] = kind_counts.get(_k, 0) + 1
        pruned_p = HERE / "bins" / a.bin / "pruned.json"
        if pruned_p.exists():
            for e in json.loads(pruned_p.read_text())["dropped"]:
                same_bin_taken.add(e["name"].lower())
                same_bin_names.append(e["name"])
        kept, dropped, seen_quota = [], [], {}
        for e in entries:
            name = e.get("name", "") if isinstance(e, dict) else ""
            prefix_variant = any(
                len(name) >= 3 and (t.startswith(name.lower())
                                    or name.lower().startswith(t))
                for t in same_bin_taken)
            # Near-duplicates within this bin: same first part or
            # edit distance <= 2 (e.g. stem variants differing by a
            # letter or two).
            near_duplicate = any(
                (rule.get("same_first_part", True)
                 and re.split(r"[- ]", name)[0].lower()
                 == re.split(r"[- ]", t)[0].lower())
                or lev(name.lower(), t.lower()) <= 2
                for t in same_bin_names)
            field = rule.get("field", "group")
            quota_key = ((e.get("group"), e.get("sex")) if rule.get("sexed", True)
                         else e.get(field)) if (rule.get("groups")
                         or rule.get("biomes")) else None
            ok = (isinstance(e, dict) and rule["validate"](name)
                  and (e.get("sex") in ("male", "female") if rule.get("sexed", True) else True)
                  and not (rule.get("place_parts") and "-" in name
                           and name.rsplit("-", 1)[-1].lower() in rule["place_parts"])
                  and (not (rule.get("groups") or rule.get("biomes"))
                       or e.get(field) in (rule.get("groups")
                                           or rule.get("biomes")))
                  and (not rule.get("modifiers")
                       or all(part.lower() not in BANNED_MODIFIERS
                              for part in
                              name.split(" ", 1)[0].split("-")))
                  and (not rule.get("kind_cap")
                       or kind_counts.get(name.rsplit(" ", 1)[-1].lower(),
                                          0) < rule["kind_cap"])
                  and name.lower() not in taken
                  and not prefix_variant and not near_duplicate
                  and seen_quota.get(quota_key, 0) < rule.get("quota", 1))
            if ok:
                kept.append({"name": name, "sex": e["sex"], "group": e["group"]}
                            if rule.get("sexed", True)
                            else {"name": name, field: e[field]}
                            if (rule.get("groups") or rule.get("biomes"))
                            else {"name": name})
                taken.add(name.lower())
                same_bin_taken.add(name.lower())
                same_bin_names.append(name)
                _k = name.rsplit(" ", 1)[-1].lower()
                kind_counts[_k] = kind_counts.get(_k, 0) + 1
                seen_quota[quota_key] = seen_quota.get(quota_key, 0) + 1
            else:
                dropped.append(e)
        print(f"batch: kept {len(kept)}, dropped {len(dropped)}: {dropped}")
        data["names"].extend(kept)
        save_bin(a.bin, data)
        write_sorted(a.bin, data)
    print(f"{a.bin}: done, {len(data['names'])} names")

if __name__ == "__main__":
    main()
