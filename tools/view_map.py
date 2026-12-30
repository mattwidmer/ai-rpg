#!/usr/bin/env python3
"""Render the world map from database/world.db as a text grid.

Usage:
    python3 tools/view_map.py                 # full 30x30 grid + legend (terminal)
    python3 tools/view_map.py --cell 3 0      # inspect one cell (full row)
    python3 tools/view_map.py --block 2 -1    # list the 9 cells of a 3x3 block
    python3 tools/view_map.py --html          # write map.html (browser view)
    python3 tools/view_map.py --html --pending database/batches/02d_plains_se.json
                                       # overlay a pending batch in dashed outline
"""
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # project root (tools/ is one level down)
DB_PATH = os.path.join(ROOT, "database", "world.db")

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

X0, X1, Y0, Y1 = -22, 22, -22, 22  # full planned extent (45x45)
# nine 10x10 region blocks: center is x[-5..4], y[-5..4]
VSEP_X = {-8, 7}   # vertical separators after these columns (left/right edge of C)
HSEP_Y = {8, -8}   # horizontal separators below these rows (top/bottom edge of C)


def load_cells():
    conn = sqlite3.connect(DB_PATH)
    rows = conn.execute(
        "SELECT x, y, region, terrain, cell_type, discovered FROM cells"
    ).fetchall()
    conn.close()
    return {(x, y): (region, terrain, ctype, disc) for x, y, region, terrain, ctype, disc in rows}


def render(cells):
    out = []
    ncol = X1 - X0 + 1
    width = ncol * 2 + len(VSEP_X)
    # x ruler
    ruler = [" "] * (ncol * 2)
    for x in range(X0, X1 + 1):
        if x % 5 == 0:
            start = (x - X0) * 2
            ruler[start:start + 2] = list(f"{x:>2}")
    out.append("     " + "".join(ruler))
    out.append("     +" + "-" * width + "+")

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
            out.append("     +" + "-" * width + "+")

    out.append("     +" + "-" * width + "+")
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
    out.append(f"Planned cells: {len(cells)} of {(X1 - X0 + 1) * (Y1 - Y0 + 1)}")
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


HTML_COLORS = {
    "market": "#e8b93c",
    "residential": "#d9c09a",
    "crossroads": "#b8b8b8",
    "wilderness": "#7fa864",
    "water": "#5b9bd5",
    "dungeon": "#8e6bb8",
    "quest": "#c0504d",
    "ruins": "#a89070",
    "sacred": "#f2e8b0",
    "monsters": "#8b3a3a",
}


def render_html(cells, pending=None):
    pending = pending or set()
    cellsize = 26
    W = (X1 - X0 + 1) * cellsize
    divs = []
    for y in range(Y1, Y0 - 1, -1):
        row = []
        for x in range(X0, X1 + 1, 1):
            c = cells.get((x, y))
            cls = []
            if x == X1:  # right edge of grid
                cls.append("edge-r")
            if y == Y0:  # bottom edge of grid
                cls.append("edge-b")
            if x in VSEP_X:
                cls.append("sep-v")
            if y in HSEP_Y:
                cls.append("sep-h")
            if (x, y) in pending:
                cls.append("pending")
            if c is None:
                bg = "#f4f4f2"
                tip = f"({x},{y}) — unplanned"
            else:
                bg = HTML_COLORS.get(c[2], "#cccccc")
                tip = f"({x},{y}) — {c[2]} — {c[1]} [region: {c[0]}]"
            row.append(
                f'<div class="cell {" ".join(cls)}" style="background:{bg}" '
                f'title="{tip.replace(chr(34), chr(39))}"></div>'
            )
        divs.append('<div class="row">' + "".join(row) + "</div>")

    by_region = {}
    for (region, _, _, _) in cells.values():
        by_region[region] = by_region.get(region, 0) + 1
    legend = " ".join(
        f'<span class="sw" style="background:{col}"></span>{name}'
        for name, col in HTML_COLORS.items()
    )
    counts = " ".join(f"{r}: {n}" for r, n in sorted(by_region.items()))
    pend_note = (f"<p>Pending batch overlay: {len(pending)} cells (dashed)</p>"
                if pending else "")
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>World Map</title>
<style>
  body {{ font-family: monospace; background: #2b2b2b; color: #ddd; padding: 16px; }}
  .grid {{ display: inline-block; border: 3px solid #888; }}
  .row {{ display: flex; }}
  .cell {{ width: {cellsize}px; height: {cellsize}px; box-sizing: border-box; cursor: default; }}
  .sep-v {{ border-right: 2px solid #555; }}
  .sep-h {{ border-bottom: 2px solid #555; }}
  .edge-r {{ border-right: 3px solid #888; }}
  .edge-b {{ border-bottom: 3px solid #888; }}
  .pending {{ outline: 3px dashed #ff5555; outline-offset: -3px; }}
  .sw {{ display: inline-block; width: 12px; height: 12px; margin: 0 4px 0 12px;
         vertical-align: middle; border: 1px solid #666; }}
  h1 {{ font-size: 18px; }} p {{ margin: 6px 0; }}
</style></head><body>
<h1>World Map — {len(cells)}/{(X1 - X0 + 1) * (Y1 - Y0 + 1)} cells planned</h1>
<p>{counts}</p>
{pend_note}
<div class="grid">{"".join(divs)}</div>
<p>{legend} &nbsp;·&nbsp; dashed red = pending batch · thick lines = region-block boundaries</p>
</body></html>"""
    out_path = os.path.join(ROOT, "map.html")
    with open(out_path, "w") as f:
        f.write(html)
    return out_path


def main():
    cells = load_cells()
    args = sys.argv[1:]
    if len(args) >= 1 and args[0] == "--html":
        pending = set()
        if "--pending" in args:
            i = args.index("--pending")
            batch = json.load(open(os.path.join(ROOT, args[i + 1])))
            pending = {(r["x"], r["y"]) for r in batch.get("cells", [])}
        path = render_html(cells, pending)
        print(f"wrote {path} — open it in a browser")
    elif len(args) == 3 and args[0] == "--cell":
        inspect_cell(cells, int(args[1]), int(args[2]))
    elif len(args) == 3 and args[0] == "--block":
        list_block(cells, int(args[1]), int(args[2]))
    else:
        print(render(cells))


if __name__ == "__main__":
    main()
