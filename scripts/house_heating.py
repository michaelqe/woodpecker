"""Heating in the house model: boiler, manifolds, radiators and underfloor loop areas (HOUSE-12).

Magpie: House > Digital Twin (HOUSE-8 systems). Source: the March 2007 heating design (House >
Documents > Heating design, page 125), A3 sheets KV-1 (ground floor), KV-2 (upstairs, issue A),
KV-3 (diagram); A4 sheets KV-2 / KV-4 (issue B, radiators); loop table and photos of 5 Dec 2026 on
House > Heating (page 130). Scanned paper only.

EVERYTHING HERE IS DRAWN (2007 design), NOT AS BUILT. Every part says so. Loops are flat areas per
room (the room's floor, inset), not pipe runs; loop number, pitch, W/m2 and pipe length are in the
notes. Which room a loop serves is read off the drawings and is approximate where marked.

Two issues of the upstairs design exist, both dated 03.2007. Issue B (underfloor only in the
bathroom area, radiators in the bedrooms) was confirmed by the household for the bedrooms on
5 Dec 2026, so it is group "Heating". Issue A's upstairs loops are group "Heating, alternative
design", hidden by default (design key `hidden_groups`).

Positions of boiler and manifolds are GUESSES inside the right room (the drawings are not dimensioned
for them); radiator positions are GUESSES on an outer wall of the right room.
"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
import house_layers as layers  # noqa: E402

GROUND, UPPER = 0, 1
DRAWN = "Drawn (2007 design), not checked as built."
ACTUATORS = ("Open question: the photos of 5 Dec 2026 show 6 actuators on the boiler-room underfloor "
             "manifold, the design has 7 loops (K.1-K.7); not explained.")
INSET = 150

MATERIALS = {
    "heat-loop": {"name": "Underfloor loop area (drawn)", "kind": "reference", "color": "#f0a090"},
    "heat-loop-alt": {"name": "Underfloor loop area, alternative design", "kind": "reference", "color": "#c9a0e0"},
}

# Loops: (id, floor, group, loop, pitch mm, W/m2, length m, [(room id, rect index or None)], sheet, note)
G, A, B = layers.HEATING, layers.HEATING_ALT, layers.HEATING
KV1, KV2A, KV2B = "KV-1 (scan p. 12)", "KV-2 issue A (scan p. 13)", "KV-2 issue B (scan p. 8)"
LOOPS = [
    ("ht-g-k1", GROUND, G, 1, 200, 73, 34, [("pesuruum", None)], KV1, ""),
    ("ht-g-k2", GROUND, G, 2, 150, 86, 58, [("esik", None), ("wc0", None)], KV1,
     "Served area read from the drawing: hall by the stairs and WC."),
    ("ht-g-k3", GROUND, G, 3, 200, 91, 68, [("kook", "w")], KV1, "Kitchen shared with K.4; the split into west/east halves is a GUESS."),
    ("ht-g-k4", GROUND, G, 4, 200, 89, 64, [("kook", "e")], KV1, "Kitchen shared with K.3; the split is a GUESS."),
    ("ht-g-k5", GROUND, G, 5, 200, 75, 66, [("elutuba", 0)], KV1, "Living room shared with K.6; the split is a GUESS."),
    ("ht-g-k6", GROUND, G, 6, 200, 75, 64, [("elutuba", 1)], KV1, "Living room shared with K.5; the split is a GUESS."),
    ("ht-g-k7", GROUND, G, 7, 150, 81, 36, [("kabinet", None)], KV1,
     "Printed 'Elutuba 10.22 m2' on the heating drawing: the office (Kabinet). " + ACTUATORS),
    # upstairs, issue B (built, at least the radiators): bathroom area only
    ("ht-u-k1", UPPER, B, 1, None, 62, 64, [("vann2", None), ("leil", None)], KV2B,
     "Issue B. Bathroom (bath side) and sauna area; which rooms the loop covers is a GUESS."),
    ("ht-u-k2", UPPER, B, 2, None, 64, 58, [("vann1", None), ("wc1", None)], KV2B,
     "Issue B. Bathroom (basins) and WC; which rooms the loop covers is a GUESS."),
    # upstairs, issue A: underfloor in every room
    ("ht-alt-k1", UPPER, A, 1, 200, 75, 68, [("vann2", None)], KV2A, "Issue A. Bathroom, sauna side."),
    ("ht-alt-k2", UPPER, A, 2, 200, 75, 68, [("vann1", None), ("wc1", None)], KV2A, "Issue A. Bathroom, WC side."),
    ("ht-alt-k3", UPPER, A, 3, 200, 81, 96, [("mag1", None)], KV2A, "Issue A. Bedroom 1 (15.09 m2 'with wardrobe'; wardrobe not drawn as covered)."),
    ("ht-alt-k4", UPPER, A, 4, 200, 76, 104, [("mag2", None)], KV2A, "Issue A. Bedroom 2 (11.97 m2)."),
    ("ht-alt-k5", UPPER, A, 5, 200, 75, 98, [("mag3", None)], KV2A, "Issue A. Bedroom 3 (11.98 m2)."),
    ("ht-alt-k6", UPPER, A, 6, 150, 78, 52, [("mag4", None)], KV2A, "Issue A. Bedroom 4 (12.76 m2)."),
]

# Radiators, issue B (KV-2 p. 8): (id, room, type, length mm, watts, wall side, offset along wall from room's low end, note)
# Panel radiators 500 high; depth is ASSUMED from the type (PP11 ~66, PP22 ~100), not on the drawing.
RADIATORS = [
    ("ht-rad-mag1-a", "mag1", "PP22-500-1400", 1400, 1470, "front", 400, ""),
    ("ht-rad-mag1-b", "mag1", "PP11-500-400", 400, 300, "front", 2200, ""),
    ("ht-rad-mag2", "mag2", "PP22-500-1200", 1200, 1070, "west", 800, ""),
    ("ht-rad-mag3", "mag3", "PP22-500-1200", 1200, 1080, "west", 800, ""),
    ("ht-rad-mag4", "mag4", "PP22-500-1400", 1400, 1570, "back", 600, ""),
]
DEPTH_OF = {"PP11": 66, "PP22": 100}


def _rects(rooms, rid):
    return next(r[5] for r in rooms if r[0] == rid)


def _room_name(rooms, rid):
    return next(r[3] for r in rooms if r[0] == rid)


def _sub(rect, which):
    x0, y0, x1, y1 = rect
    mid = (x0 + x1) / 2
    return (x0, y0, mid, y1) if which == "w" else (mid, y0, x1, y1)


def loop_regions(rooms, loop):
    """Plan rectangles (x0, y0, x1, y1), inset from the room walls, for one LOOPS row."""
    out = []
    for rid, pick in loop[7]:
        rects = _rects(rooms, rid)
        if pick is None:
            chosen = list(rects)
        elif isinstance(pick, int):
            chosen = [rects[pick]]
        else:
            chosen = [_sub(rects[0], pick)]
        for i, r in enumerate(chosen):
            x0, y0, x1, y1 = r
            out.append((rid, (x0 + INSET, y0 + INSET, x1 - INSET, y1 - INSET)))
    return out


def radiator_rect(rooms, rad):
    rid, typ, length, side, off = rad[1], rad[2], rad[3], rad[5], rad[6]
    x0, y0, x1, y1 = _rects(rooms, rid)[0]
    d = DEPTH_OF[typ.split("-")[0]]
    gap = 20
    if side == "front":
        return (x0 + off, y0 + gap, x0 + off + length, y0 + gap + d)
    if side == "back":
        return (x0 + off, y1 - gap - d, x0 + off + length, y1 - gap)
    return (x0 + gap, y0 + off, x0 + gap + d, y0 + off + length)  # west


# Equipment: (id, floor, room, name, [x0, y0, x1, y1], [z0, z1] above the floor, role, note)
EQUIPMENT = [
    ("ht-boiler", GROUND, "tehnoruum", "Gas condensing boiler", [7500, 13750, 8000, 14100], [1100, 1900],
     "Gas condensing boiler, heating and hot water. Designs say Viessmann Vitodens 300, 32 kW (gas design), 'about 32 kW' (heating note), '24 kW' (issue B diagram). "
     "The boiler photographed on 5 Dec 2026 is a newer Viessmann wall boiler (rating not read), so not the 2007 unit.",
     "Position GUESS inside the boiler room; size assumed for a wall boiler. Separate hot-water tank beside it is not drawn."),
    ("ht-manifold-1", GROUND, "tehnoruum", "Underfloor manifold no. 1", [5646, 12300, 5766, 12900], [200, 400],
     "Jaotuskollektor nr. 1, about 0.2 m above the floor, 7 circuits (KV-1), ground-floor loops K.1-K.7. Underfloor system: Wirsbo pePEX 20 x 2.0.",
     ACTUATORS + " Position GUESS inside the boiler room."),
    ("ht-manifold-rad", GROUND, "tehnoruum", "Radiator manifold (4 outlets)", [5646, 13000, 5766, 13450], [200, 400],
     "Separate 4-outlet radiator manifold (PEALE flow / TAGASI return) next to the underfloor manifold, seen in the photos of 5 Dec 2026; radiator circuit 70/50 C, evalPEX 16 x 2.0 (issue B).",
     "Not in the 2007 drawings as a manifold; from the photos only (drawn from them, not from the design). Position GUESS."),
    ("ht-manifold-2", UPPER, "vann2", "Underfloor manifold no. 2", [5878, 11800, 6338, 11920], [200, 400],
     "Manifold no. 2 by the sauna, about 0.2 m above the floor, 6 outlets (KV-2 issue A), riser DN32 from the boiler room. In issue B only K.1 and K.2 (bathroom area) hang on it.",
     "Position GUESS: the drawing puts it by the sauna; the exact spot and whether it is in a cupboard are not known. Issue B's drawing does not show where the bathroom loops' manifold is."),
]


def heating_parts(rooms_table, level, box):
    parts = []
    for pid, f, rid, name, (x0, y0, x1, y1), (h0, h1), role, note in EQUIPMENT:
        z = level[f]["z"]
        parts.append(box(pid, name, layers.HEATING, "sys-heating", x0, y0, z + h0, x1, y1, z + h1,
                         f"{role} {DRAWN}", f"{DRAWN} {note}"))
    for rad in RADIATORS:
        pid, rid, typ, length, watts, side, off, note = rad
        x0, y0, x1, y1 = radiator_rect(rooms_table, rad)
        z = level[UPPER]["z"]
        name = f"Radiator {typ}"
        role = (f"Panel radiator {typ} ({watts} W), {_room_name(rooms_table, rid).lower()}. Issue B, KV-2 (scan p. 8); "
                f"70/50 C. {DRAWN}")
        parts.append(box(pid, name, layers.HEATING, "sys-heating", x0, y0, z + 150, x1, y1, z + 650, role,
                         f"{DRAWN} Size from the type code (500 high, {length} long); depth assumed from the type; "
                         "position GUESS on an outer wall of the room (not dimensioned on the drawing). "
                         "Household confirmed radiators in each bedroom on 5 Dec 2026."))
    for loop in LOOPS:
        lid, f, group, n, pitch, wm2, length, _, sheet, note = loop
        z = level[f]["z"]
        mat = "heat-loop-alt" if group == layers.HEATING_ALT else "heat-loop"
        pitch_s = f"pitch {pitch} mm, " if pitch else "pitch not read, "
        regs = loop_regions(rooms_table, loop)
        for i, (rid, (x0, y0, x1, y1)) in enumerate(regs):
            suffix = "" if len(regs) == 1 else f"-{i + 1}"
            floor = "ground" if f == GROUND else "upper"
            name = f"Underfloor loop K.{n}" + (" (alternative)" if group == layers.HEATING_ALT else "")
            role = (f"Underfloor loop K.{n}, {_room_name(rooms_table, rid).lower()} ({floor} floor): {pitch_s}{wm2} W/m2, "
                    f"{length} m of pipe (whole loop). Sheet {sheet}. {DRAWN}")
            parts.append(box(f"{lid}{suffix}", name, group, mat, x0, y0, z + 20, x1, y1, z + 30, role,
                             f"{DRAWN} Drawn as an area (the room's floor inset {INSET} mm), not as pipe runs. {note}".strip()))
    return parts
