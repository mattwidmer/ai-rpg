"""make_husks.py — grow the world from 30x30 to 45x45 with husk cells.

Every coordinate in x[-22..22], y[-22..22] that has no cells row yet gets a
husk: correct region, a short generic terrain line for that region's
environment, cell_type left NULL until vetted generation fills it in.

Idempotent: re-running only inserts what is missing. Existing cells (all 100
Windswept Plains cells) are never touched.

Usage: python3 database/batches/make_husks.py
"""
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "world.db"

REGIONS = {
    "C": "Windswept Plains",
    "N": "Frostglass Mountain",
    "NE": "Cliffs of Aethelgard",
    "E": "Sunken Forest",
    "SE": "Moonfern Marsh",
    "S": "Sunstone Desert",
    "SW": "Fire Opal Caverns",
    "W": "Blackstone Foothills",
    "NW": "Silverwood Forest",
}

# Short generic terrain lines per region — husks only, replaced by vetted
# generation later. Rotated deterministically so the map has variety.
TERRAIN = {
    "Windswept Plains": ["open fields, hedgerows", "rolling fields",
                        "grassy meadow, stone fence line"],
    "Frostglass Mountain": ["glaciated slopes, scree", "ice-slicked pass",
                           "snowfield, wind-carved rock"],
    "Cliffs of Aethelgard": ["sea cliffs, nesting ledges",
                            "grass ridge above the surf",
                            "chalk headland, gull rookeries"],
    "Sunken Forest": ["dense forest, river channels", "sunless undergrowth",
                     "drowned woodland, boardwalks"],
    "Moonfern Marsh": ["marsh grass, hidden channels", "fen pools, reed beds",
                      "mud flats, heron perches"],
    "Sunstone Desert": ["rolling dunes, dry washes", "sun-baked flats",
                       "stone outcrops, scrub"],
    "Fire Opal Caverns": ["rocky badlands, cave mouths", "mined hillsides",
                         "hot springs, steam vents"],
    "Blackstone Foothills": ["foothill slopes, black stone veins",
                            "barren ridgeline", "stony pasture, dry gullies"],
    "Silverwood Forest": ["old-growth forest, silver bark",
                         "mossy glade, fallen giants", "brook-side woodland"],
}


def region_of(x, y):
    col = "W" if x <= -8 else ("E" if x >= 8 else "C")
    row = "N" if y >= 8 else ("S" if y <= -8 else "C")
    if col == "C" and row == "C":
        key = "C"
    elif col == "C":
        key = row          # N / S center strips
    elif row == "C":
        key = col          # W / E middle strips
    else:
        key = row + col    # NE / SE / SW / NW corners
    return REGIONS[key]


def main():
    db = sqlite3.connect(DB)
    existing = {(r[0], r[1]) for r in db.execute("SELECT x, y FROM cells")}
    inserts = []
    for y in range(-22, 23):
        for x in range(-22, 23):
            if (x, y) in existing:
                continue
            region = region_of(x, y)
            pool = TERRAIN[region]
            terrain = pool[(x * 7 + y * 13) % len(pool)]
            inserts.append((x, y, region, terrain))
    with db:
        db.executemany(
            "INSERT INTO cells (x, y, region, terrain, cell_type, discovered, seen)"
            " VALUES (?, ?, ?, ?, NULL, 0, 0)", inserts)
    total = db.execute("SELECT COUNT(*) FROM cells").fetchone()[0]
    print(f"inserted {len(inserts)} husk cells; total now {total}")
    for r in db.execute("SELECT region, COUNT(*) FROM cells GROUP BY region ORDER BY region"):
        print(f"  {r[0]}: {r[1]}")
    db.close()


if __name__ == "__main__":
    main()
