"""Write designs/kitchen.json ONCE from the measured kitchen (scripts/house_measurements.json).

After that the kitchen is an ordinary design, edited with the Woodpecker tools (or from Talk) and
placed live into the generated house through FURNITURE in scripts/house_model.py. This script
refuses to overwrite an existing kitchen.json unless you pass --force (which discards edits).

Run: python3 scripts/kitchen_seed.py designs/
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import house_model as house  # noqa: E402

DEPTH = house.DEPTH
EAST_INNER = 8166   # inner face of the east wall (plan x)
NORTH_INNER = 284   # inner face of the north wall (plan y)
SOUTH_INNER = 3840  # kitchen / stair wall face (plan y)


def rects(m):
    """Plan rectangles [x0, y0, x1, y1, z0, z1] for each kitchen piece, from the measurements."""
    k = m["kitchen"]
    depth, h = k["counter_depth"]["value"], k["counter_height"]["value"]
    e = [NORTH_INNER + v for v in k["window_run_edges"]["value"]]
    front = EAST_INNER - depth
    iw, il = k["island_size"]["value"]
    ix1 = front - k["island_gap_to_window_counter"]["value"]
    ix0, iy0 = ix1 - iw, NORTH_INNER
    hb = k["hob_in_island"]["value"]
    hx0, hx1 = ix0 + hb["from_dining_side"], ix1 - hb["from_counter_side"]
    hy0, hy1 = iy0 + hb["from_north_end"], iy0 + il - hb["from_open_end"]
    assert hy1 - hy0 == 870 and hx1 - hx0 == 520, "hob size changed: revisit the seed"
    ret = k["return_counter"]["value"]
    fr = k["fridge"]["value"]
    fx1 = EAST_INNER - fr["from_east_wall"]
    out = {
        "island": [ix0, iy0, ix1, iy0 + il, 0, h],
        "hob": [hx0, hy0, hx1, hy1, h, h + 15],
    }
    names = ["oven_cabinet", "window_counter_1", "sink", "window_counter_2", "drainer", "window_counter_3", "corner_counter"]
    for n, a, b in zip(names, e, e[1:]):
        out[n] = [front, a, EAST_INNER, b, 0, h]
    out["return_counter"] = [EAST_INNER - ret["from_east_wall"], e[-2], front, SOUTH_INNER, 0, h]
    out["fridge"] = [fx1 - fr["width"], SOUTH_INNER - fr["depth"], fx1, SOUTH_INNER, 0, fr["height_guess"]]
    return out


PART = {  # id -> (name in HJ's words, material, role)
    "island": ("Island", "fixture", "Island from the north wall, parallel to the window counter, 1050 clear gap to the front of the window counter (HJ, 2 Dec 2026). Height 900."),
    "hob": ("Hob", "appliance", "Hob in the island: 800 from the north end, 340 from the open end, 330 of counter behind it on the dining side (HJ, 2 Dec 2026). GUESS: 520 deep."),
    "oven_cabinet": ("Oven cabinet", "fixture", "Window-wall run, 600 deep, first 620 from the north wall. Facing the window, left (HJ, 2 Dec 2026)."),
    "window_counter_1": ("Window counter", "fixture", "Window-wall counter, 620-1260 from the north wall (HJ, 2 Dec 2026)."),
    "sink": ("Sink", "fixture", "Sink basin 340 wide, 1260-1600; lines up with the kitchen window (HJ, 2 Dec 2026). A plain block."),
    "window_counter_2": ("Window counter strip", "fixture", "Strip of counter between the sink and the drainer, 1600-1645 (HJ, 2 Dec 2026)."),
    "drainer": ("Drainer", "fixture", "Mini drainer 160 wide, 1645-1805 (HJ, 2 Dec 2026). A plain block."),
    "window_counter_3": ("Window counter", "fixture", "Counter from the drainer toward the corner, 1805-2925; the run goes on to the south wall (HJ, 2 Dec 2026)."),
    "corner_counter": ("Corner counter", "fixture", "Corner where the window counter meets the return along the south wall (HJ, 2 Dec 2026)."),
    "return_counter": ("Counter return", "fixture", "Counter along the south wall, 635 deep, 0-1105 from the east wall; 50 further out than the window counter. Overlap with the corner left out (HJ, 2 Dec 2026)."),
    "fridge": ("Fridge", "appliance", "Free-standing fridge 910 wide x 720 deep, 1105-2015 from the east wall (HJ, 2 Dec 2026). GUESS: height 1800."),
}


def origin(rs):
    """Where the design's bounding-box min corner sits in the house (Woodpecker frame)."""
    return [min(r[0] for r in rs.values()), min(DEPTH - r[3] for r in rs.values()), 0]


def build(m):
    rs = rects(m)
    ox, oy, oz = origin(rs)
    parts = []
    for pid, (name, mat, role) in PART.items():
        x0, y0, x1, y1, z0, z1 = rs[pid]
        parts.append({"id": pid, "name": name, "group": "Kitchen", "material": mat,
                      "size": [x1 - x0, y1 - y0, z1 - z0], "at": [x0 - ox, DEPTH - y1 - oy, z0 - oz], "role": role})
    return {
        "title": "Kitchen",
        "description": ("Our kitchen as measured by HJ (HOUSE-3, HOUSE-4): window counter run with oven cabinet, sink and drainer, "
                        "the island with the hob, the counter return along the south wall and the fridge. Placed live into the "
                        "house design (FURNITURE in scripts/house_model.py), so move things here, not there. Written once by "
                        "scripts/kitchen_seed.py; edit with the Woodpecker tools. Keep the island's min corner (the part nearest "
                        "the north-west of the room) in place, or move the placement in the house with it: the house puts this "
                        "design's bounding-box min corner at a fixed spot."),
        "units": "mm",
        "anchored": "Fitted kitchen: nothing to tip over.",
        "params": {},
        "materials": {k: dict(v) for k, v in house.MATERIALS.items() if k in ("fixture", "appliance")},
        "parts": parts,
        "joints": [],
        "hardware": [],
    }


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0] if args else "designs") / "kitchen.json"
    if out.exists() and "--force" not in sys.argv:
        sys.exit(f"{out} exists: the kitchen is edited with the tools now. Use --force to discard those edits.")
    d = build(house.MEASUREMENTS)
    out.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {out}: {len(d['parts'])} parts; house placement at {origin(rects(house.MEASUREMENTS))}")
