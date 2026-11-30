#!/usr/bin/env python3
"""Render the world map from database/world.db as a text grid.

Usage:
    python view_map.py                 # full 30x30 grid + legend
    python view_map.py --cell 3 0      # inspect one cell (full row)
    python view_map.py --block 2 -1    # list the 9 cells of a 3x3 block
                                       # (top-left coordinate given)
"""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "database", "world.db")

SYMBOLS = {
    "market": "#",
    "residential": "h",
    "crossroads": "+",
    "wilderness": ".",
    "water": "~",
    "dungeon": "D",
    "quest": "Q",
    "ruins": "r",
    "sacred": "*",
    "monsters": "!",
}

X0, X1, Y0, Y1 = -15, 14, -15, 14  # full planned extent
# region block edges (center block is x[-5..4], y[-5..4])
VSEP_X = {4}   # draw a vertical separator after this column
HSEP_Y = {4}   # draw a horizontal separator below this row


def load_cells():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT x, y, region, terrain, cell_type, discovered FROM cells"
    ).fetchall()
    conn.close()
    return {(x, y): (region, terrain, ctype, disc) for x, y, region, terrain, ctype, disc in rows}


def render(cells):
    out = []
    # x ruler
    ruler = [" "] * ((X1 - X0 + 1) * 2)
    for x in range(X0, X1 + 1):
        if x % 5 == 0:
            label = str(x).rjust(2)
            start = (x - X0) * 2
            ruler[start:start + 2] = list(label[:2])
    out.append("     " + "".join(ruler))
    out.append("     +" + "-" * ((X1 - X0 + 1) * 2 - 1) + "+")

    for y in range(Y1, Y0 - 1, -1):
        row = [f"{y:>3} |"]
        for x in range(X0, X1 + 1):
            c = cells.get((x, y))
            if c is None:
                row.append("  ")
            else:
                sym = SYMBOLS.get(c[2], "?")
                row.append(f"{sym} ")
            if x in VSEP_X:
                row.append("|")
        out.append("".join(row) + "|")
        if y in HSEP_Y:
            out.append("     +" + "-" * 60 + "+")

    out.append("     +" + "-" * ((X1 - X0 + 1) * 2 - 1) + "+")
    out.append("")
    out.append("Legend:  # market   h residential   + crossroads   . wilderness")
    out.append("         ~ water    D dungeon       Q quest/camp   r ruins")
    out.append("         * sacred   ! monsters      ? unknown type   (blank = unplanned)")
    out.append("         | and - mark region-block boundaries")

    # per-region counts
    out.append("")
    by_region = {}
    for (region, _, _, _) in cells.values():
        by_region[region] = by_region.get(region, 0) + 1
    out.append(f"Planned cells: {len(cells)} of 900")
    for region in sorted(by_region):
        out.append(f"  {region:22} {by_region[region]:3}")
    return "\n".join(out)


def inspect_cell(cells, x, y):
    c = cells.get((x, y))
    if c is None:
        print(f"({x},{y}): no cell planned")
        return
    region, terrain, ctype, disc = c
    print(f"({x},{y})")
    print(f"  region:     {region}")
    print(f"  type:       {ctype}")
    print(f"  terrain:    {terrain}")
    print(f"  discovered: {disc}")


def list_block(cells, bx, by):
    print(f"Block with top-left ({bx},{by}) — x[{bx}..{bx+2}], y[{by}..{by+2}]:")
    for y in range(by + 2, by - 1, -1):
        parts = []
        for x in range(bx, bx + 3):
            c = cells.get((x, y))
            if c is None:
                parts.append(f"({x},{y}) -- unplanned")
            else:
                parts.append(f"({x},{y}) [{c[2]}] {c[1]}")
        print("  " + " | ".join(parts))


def main():
    cells = load_cells()
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--cell":
        inspect_cell(cells, int(args[1]), int(args[2]))
    elif len(args) == 3 and args[0] == "--block":
        list_block(cells, int(args[1]), int(args[2]))
    else:
        print(render(cells))


if __name__ == "__main__":
    main()
