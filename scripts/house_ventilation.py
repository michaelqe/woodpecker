"""Ventilation in the house model: Flexit S7 unit SV-1, ducts and terminals (HOUSE-14).

Magpie: House > Digital Twin (HOUSE-8 systems). Source: passport 0749 in House > Documents >
Ventilation system file (2007), page 97 (PDF file 709): measured airflows p. 19, equipment p. 20,
two-floor plan p. 21 (image file 710). Working summary on House > Ventilation (page 98).

EVERYTHING HERE IS DRAWN (2007 passport plan), NOT AS BUILT. Terminal numbers, types and measured
airflows (NORM, 06.07.2007) come from the passport tables. Positions and duct routes are read off
the schematic plan (no dimensions on it) and marked GUESS. Ignore the undated Variant 2 plans
(page 129): they are probably not what was built.

Supply terminals and ducts are group "Ventilation, supply"; extract are "Ventilation, extract";
the unit and the shared riser sit in "Ventilation" so each side can be shown on its own.
"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
import house_layers as layers  # noqa: E402

GROUND, UPPER = 0, 1
CEILING = 2700  # above the floor, assumed (same as house_electrical)
DRAWN = "Drawn (2007 passport plan), not checked as built."
SRC = "Passport 0749 (Ventilatsiooni Ekspert OÜ, 09.07.2007; measured 06.07.2007), House > Documents > Ventilation system file."

MATERIALS = {
    "vent-unit": {"name": "Ventilation unit (drawn)", "kind": "reference", "color": "#3a9e86"},
    "vent-duct": {"name": "Ventilation duct (drawn)", "kind": "reference", "color": "#4fb39a"},
    "vent-supply": {"name": "Supply terminal (drawn)", "kind": "reference", "color": "#6bc4ad"},
    "vent-extract": {"name": "Extract terminal (drawn)", "kind": "reference", "color": "#2d8a72"},
}

# Terminals: (id, floor, room, side, type, airflow_l_s, cx, cy, face_w, face_d, note)
# cx, cy = plan centre in drawing mm (same frame as house_model). Face size from the type code
# (KTS/KSO n ≈ Øn; Airflow 235x285 as printed). Side is supply or extract.
TERMINALS = [
    ("vt-101", GROUND, "elutuba", "supply", "Airflow 235x285", 23, 3200, 6900, 285, 235,
     "Plan also labels SV-2 200x100+TG; the measurement table lists point 101 under SV-1."),
    ("vt-102", GROUND, "kook", "extract", "KSO 125", 20, 4800, 1500, 125, 125, "Setting 10."),
    ("vt-103", GROUND, "esik", "extract", "KSO 100", 6, 5200, 5600, 100, 100, "Setting -10."),
    ("vt-104", GROUND, "wc0", "extract", "KSO 100", 12, 7200, 9300, 100, 100, "Setting 0."),
    ("vt-105", GROUND, "pesuruum", "extract", "KSO 125", 18, 6900, 11050, 125, 125, "Setting 0."),
    ("vt-106", GROUND, "kabinet", "supply", "KTS 125", 10, 4300, 12100, 125, 125, "Setting 9."),
    ("vt-201", UPPER, "mag1", "supply", "KTS 125", 20, 4200, 1200, 125, 125, "Setting 9, 180°."),
    ("vt-202", UPPER, "mag1", "extract", "KSO 100", 5, 6600, 3000, 100, 100, "Setting -10."),
    ("vt-203", UPPER, "mag2", "supply", "KTS 125", 15, 2300, 5450, 125, 125, "Setting 6, 180°."),
    ("vt-204", UPPER, "mag3", "supply", "KTS 125", 15, 2300, 8400, 125, 125, "Setting 6, 180°."),
    ("vt-205", UPPER, "mag4", "supply", "KTS 125", 15, 4000, 12000, 125, 125, "Setting 6, 180°."),
    ("vt-206", UPPER, "mag4", "extract", "KSO 100", 5, 5400, 12800, 100, 100, "Setting -12."),
    ("vt-207", UPPER, "leil", "extract", "Airflow 235x285", 6, 7400, 13150, 285, 235,
     "Plan also labels RK-PK-100 A3 by the sauna."),
    ("vt-208", UPPER, "vann2", "extract", "KSO 125", 22, 7000, 11050, 125, 125, "Setting 10."),
    ("vt-209", UPPER, "wc1", "extract", "KSO 100", 11, 7560, 7030, 100, 100, "Setting 5."),
]

# Unit SV-1: Flexit S7, 950 x 935 x 458 mm (manual drawing p. 8). Position GUESS in the plant room.
UNIT = ("vt-sv1", GROUND, "tehnoruum", [6200, 12450, 7150, 13385], [2200, 2658],
        "SV-1 Flexit S7 plate heat exchanger (passport: type S7, manufacturer Flexit; manual cover S7 XE). "
        "Serves both floors. Filters F7/G3. Duct connections 200 mm. "
        f"{SRC}")

# Main duct runs as schematic centre-line boxes (drawing x0,y0,x1,y1), diameter mm, floor, side.
# side: supply | extract | shared. Routes GUESS from the plan (schematic, not dimensioned).
DUCTS = [
    # ground: from the unit toward the wet rooms and hall
    ("vt-d-g-main", GROUND, "shared", 200, 6700, 12450, 6700, 11050,
     "Main run from SV-1 toward the sink room. Route GUESS (plan is schematic)."),
    ("vt-d-g-hall", GROUND, "shared", 160, 6700, 11050, 6700, 9300,
     "Continuation past the WC toward the hall. Route GUESS."),
    ("vt-d-g-hall-w", GROUND, "shared", 160, 6700, 5600, 5200, 5600,
     "Branch into the hall toward terminal 103. Route GUESS."),
    ("vt-d-g-kit", GROUND, "extract", 160, 6700, 1500, 4800, 1500,
     "Kitchen extract branch toward terminal 102. Route GUESS."),
    ("vt-d-g-kit-riser", GROUND, "extract", 160, 6700, 5600, 6700, 1500,
     "North run toward the kitchen. Route GUESS."),
    ("vt-d-g-liv", GROUND, "supply", 160, 5200, 6900, 3200, 6900,
     "Living-room supply branch toward terminal 101 (plan SV-2). Route GUESS."),
    ("vt-d-g-liv-feed", GROUND, "supply", 160, 5200, 5600, 5200, 6900,
     "Feed from the hall run up to the living-room branch. Route GUESS."),
    ("vt-d-g-office", GROUND, "supply", 125, 6700, 12100, 4300, 12100,
     "Office supply branch toward terminal 106. Route GUESS."),
    ("vt-d-g-wc", GROUND, "extract", 100, 6700, 9300, 7200, 9300,
     "WC extract stub to terminal 104. Route GUESS."),
    ("vt-d-g-sink", GROUND, "extract", 125, 6700, 11050, 6900, 11050,
     "Sink-room extract stub to terminal 105. Route GUESS."),
    # riser (shared) in the plant-room / bathroom stack area, plan grid D-4
    ("vt-d-riser", GROUND, "shared", 200, 7000, 12800, 7100, 12900,
     "Vertical riser SV-1 to the upper floor (plan near grid D-4). Drawn as a short stub on each floor; "
     "true vertical is the z extent. Route GUESS."),
    # upper: trunk along the east / bathroom side, then west to the bedrooms
    ("vt-d-u-trunk", UPPER, "shared", 200, 7000, 12800, 7000, 7000,
     "Upper-floor trunk from the riser along the bathroom / WC strip. Route GUESS."),
    ("vt-d-u-west", UPPER, "supply", 160, 7000, 5450, 2300, 5450,
     "West trunk feeding bedroom supplies 203 then 204. Route GUESS."),
    ("vt-d-u-mag1", UPPER, "supply", 160, 4200, 5450, 4200, 1200,
     "Bedroom 1 supply branch to terminal 201. Route GUESS."),
    ("vt-d-u-mag1e", UPPER, "extract", 100, 6600, 5450, 6600, 3000,
     "Bedroom 1 extract to terminal 202. Route GUESS."),
    ("vt-d-u-mag3", UPPER, "supply", 160, 2300, 5450, 2300, 8400,
     "Bedroom 3 supply continuation to terminal 204. Route GUESS."),
    ("vt-d-u-mag4", UPPER, "supply", 160, 7000, 12000, 4000, 12000,
     "Bedroom 4 supply branch to terminal 205. Route GUESS."),
    ("vt-d-u-mag4e", UPPER, "extract", 100, 7000, 12800, 5400, 12800,
     "Bedroom 4 extract to terminal 206. Route GUESS."),
    ("vt-d-u-sauna", UPPER, "extract", 125, 7000, 12800, 7400, 13150,
     "Sauna extract to terminal 207. Route GUESS."),
    ("vt-d-u-bath", UPPER, "extract", 125, 7000, 12800, 7000, 11050,
     "Bathroom extract drop from the trunk to terminal 208. Route GUESS."),
    ("vt-d-u-wc", UPPER, "extract", 100, 7000, 7030, 7560, 7030,
     "Upper WC extract to terminal 209. Route GUESS."),
]


def _group(side):
    if side == "supply":
        return layers.VENTILATION_SUPPLY
    if side == "extract":
        return layers.VENTILATION_EXTRACT
    return layers.VENTILATION


def _mat(side):
    if side == "supply":
        return "vent-supply"
    if side == "extract":
        return "vent-extract"
    return "vent-duct"


def _room_name(rooms, rid):
    return next(r[3] for r in rooms if r[0] == rid)


def _terminal_rect(t):
    _, _, _, _, _, _, cx, cy, w, d, _ = t
    return (cx - w / 2, cy - d / 2, cx + w / 2, cy + d / 2)


def _duct_boxes(d, z_lo, z_hi):
    """One or two axis-aligned boxes covering an L-shaped centre-line run."""
    _, _, _, dia, x0, y0, x1, y1, _ = d
    half = dia / 2
    out = []
    if abs(x0 - x1) < 1e-6:
        out.append((x0 - half, min(y0, y1), x0 + half, max(y0, y1), z_lo, z_hi))
    elif abs(y0 - y1) < 1e-6:
        out.append((min(x0, x1), y0 - half, max(x0, x1), y0 + half, z_lo, z_hi))
    else:
        # L via (x1, y0)
        out.append((min(x0, x1), y0 - half, max(x0, x1), y0 + half, z_lo, z_hi))
        out.append((x1 - half, min(y0, y1), x1 + half, max(y0, y1), z_lo, z_hi))
    return out


def ventilation_parts(rooms_table, level, box):
    parts = []
    # unit
    pid, f, rid, (x0, y0, x1, y1), (h0, h1), role = UNIT
    z = level[f]["z"]
    parts.append(box(pid, "SV-1 Flexit S7", layers.VENTILATION, "vent-unit",
                     x0, y0, z + h0, x1, y1, z + h1,
                     f"{role} {DRAWN}",
                     f"{DRAWN} Position GUESS inside the plant room; size from the Flexit S7 manual drawing "
                     f"(950 x 935 x 458 mm). {_room_name(rooms_table, rid)}."))

    # riser as a vertical box spanning both floors (shared)
    rz0 = level[GROUND]["z"] + CEILING - 200
    rz1 = level[UPPER]["z"] + CEILING
    parts.append(box("vt-d-riser-v", "SV-1 riser", layers.VENTILATION, "vent-duct",
                     6950, 12750, rz0, 7150, 12950, rz1,
                     f"Vertical duct riser between the plant room and the upper floor (plan near D-4). {DRAWN}",
                     f"{DRAWN} Route and exact size GUESS; plan is schematic. {SRC}"))

    for duct in DUCTS:
        did, f, side, dia, x0, y0, x1, y1, note = duct
        if did == "vt-d-riser":
            continue  # covered by the vertical riser part
        z_mid = level[f]["z"] + CEILING - 100
        z_lo, z_hi = z_mid - dia / 2, z_mid + dia / 2
        boxes = _duct_boxes(duct, z_lo, z_hi)
        for i, (bx0, by0, bx1, by1, bz0, bz1) in enumerate(boxes):
            suffix = "" if len(boxes) == 1 else f"-{i + 1}"
            floor = "ground" if f == GROUND else "upper"
            name = f"Ventilation duct Ø{dia} ({floor})"
            role = f"{side.capitalize()} duct Ø{dia} mm, {floor} floor. {DRAWN}"
            parts.append(box(f"{did}{suffix}", name, _group(side), _mat(side) if side != "shared" else "vent-duct",
                             bx0, by0, bz0, bx1, by1, bz1, role,
                             f"{DRAWN} {note} {SRC}"))

    for t in TERMINALS:
        tid, f, rid, side, typ, q, cx, cy, w, d, note = t
        z1 = level[f]["z"] + CEILING
        z0 = z1 - 40
        x0, y0, x1, y1 = _terminal_rect(t)
        floor = "ground" if f == GROUND else "upper"
        where = _room_name(rooms_table, rid).lower()
        airflow = f"Measured {q} l/s supply" if side == "supply" else f"Measured {q} l/s extract"
        name = f"{tid[-3:]} {typ} ({'+' if side == 'supply' else '-'}{q} l/s)"
        role = (f"Ventilation {side} terminal {tid[-3:]}: {typ}, {airflow} at NORM "
                f"({where}, {floor} floor). {DRAWN}")
        parts.append(box(tid, name, _group(side), _mat(side), x0, y0, z0, x1, y1, z1, role,
                         f"{DRAWN} {airflow} (passport p. 19). Position GUESS from the plan (p. 21, no dimensions). "
                         f"{note} {SRC}".strip()))
    return parts
