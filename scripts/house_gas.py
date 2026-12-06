"""Indoor gas in the house model: RMA entry, fittings, copper to boiler and hob (HOUSE-13).

Magpie: House > Digital Twin (HOUSE-8 systems). Sources:
- House > Documents > Gas installation design 010307/018 G (2007), page 126 (G-3, G-4, G-5, G-6)
- Installed meter and filter from photos: Utilities > Gas > Gas supply (page 112)
- Outdoor PE 32 is already drawn by scripts/site_survey.py (measured 2007 as-built 231-07-GD)

EVERYTHING HERE IS DRAWN (2007 design), NOT AS BUILT, except the meter and filter names which
follow the photos of 5 Dec 2026 where they differ from the design. Positions are GUESSES read
off the plans (no dimensions for the fittings). The terrace grill point is on the design with
its final place left open for installation.
"""
import math
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
import house_layers as layers  # noqa: E402

GROUND = 0
DEPTH = 14450  # same as house_model.DEPTH (plan y flips into Woodpecker y)
DRAWN = "Drawn (2007 design), not checked as built."
SRC = ("Gas installation design 010307/018 G (OÜ Gaasikasutuskoolituse, 01.03.2007), "
       "sheets G-3, G-4, G-5, G-6; House > Documents page 126.")
PHOTO = "Installed equipment from photos 5 Dec 2026 (Utilities > Gas > Gas supply, page 112)."

# Drawn diameters (mm OD). Steel OD from the design note (33.7 x 2.9; materials list also has 26.9 x 3.2).
STEEL_D = 33.7
CU22_D = 22.0
CU15_D = 15.0
RUN_Z = 1500  # horizontal distribution height on G-4 (150 cm above the floor)

MATERIALS = {
    "sys-gas-pipe": {"name": "Gas pipe (drawn)", "kind": "reference", "color": "#e8872b"},
    "sys-gas-fit": {"name": "Gas fitting (drawn)", "kind": "reference", "color": "#c46a1a"},
}


def _rot(x, y, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return c * x - s * y, s * x + c * y


def _to_wp(p):
    """Drawing (x, y_plan_down, z) -> Woodpecker (x, y_back, z)."""
    return (p[0], DEPTH - p[1], p[2])


def _segment(pid, name, a, b, d, role, notes=""):
    """Round bar from a to b in drawing coords (centre line), diameter d mm."""
    ax, ay, az = _to_wp(a)
    bx, by, bz = _to_wp(b)
    dx, dy, dz = bx - ax, by - ay, bz - az
    horiz = math.hypot(dx, dy)
    length = math.hypot(horiz, dz)
    if length < 1:
        return None
    heading = math.degrees(math.atan2(dy, dx))
    pitch = math.degrees(math.atan2(dz, horiz)) if horiz > 1e-6 or abs(dz) > 1e-6 else 0.0
    p = math.radians(-pitch)
    ox, oz = (d / 2) * math.sin(p), (d / 2) * math.cos(p)
    oy = d / 2
    rx, ry = _rot(ox, oy, heading)
    part = {
        "id": pid, "name": name, "group": layers.GAS, "material": "sys-gas-pipe",
        "shape": "cylinder", "axis": "x",
        "size": [round(length, 1), d, d],
        "at": [round(ax - rx, 1), round(ay - ry, 1), round(az - oz, 1)],
        "rotate": [{"axis": "y", "deg": round(-pitch, 4)}, {"axis": "z", "deg": round(heading, 4)}],
        "role": role,
    }
    if abs(pitch) < 1e-6:
        part["rotate"] = [{"axis": "z", "deg": round(heading, 4)}]
    if notes:
        part["notes"] = notes
    return part


def _box(pid, name, material, x0, y0, z0, x1, y1, z1, role, notes=""):
    """Axis-aligned box in drawing coords."""
    p = {
        "id": pid, "name": name, "group": layers.GAS, "material": material,
        "size": [round(x1 - x0, 1), round(y1 - y0, 1), round(z1 - z0, 1)],
        "at": [round(x0, 1), round(DEPTH - y1, 1), round(z0, 1)],
        "role": role,
    }
    if notes:
        p["notes"] = notes
    return p


def _cyl_z(pid, name, material, cx, cy, z0, z1, d, role, notes=""):
    """Upright cylinder; (cx, cy) in drawing coords."""
    r = d / 2
    p = {
        "id": pid, "name": name, "group": layers.GAS, "material": material,
        "shape": "cylinder", "axis": "z",
        "size": [d, d, round(z1 - z0, 1)],
        "at": [round(cx - r, 1), round(DEPTH - cy - r, 1), round(z0, 1)],
        "role": role,
    }
    if notes:
        p["notes"] = notes
    return p


# Centre-line waypoints for the copper-15 run after the meter, drawing (x, y, z).
# Route GUESS: plant room south/east → through the plant-room door wall → east side of the
# sink room and hall → kitchen → hob → west wall → terrace grill point.
CU15_ROUTE = [
    (7850, 13650, RUN_Z),   # after meter / filter train
    (7850, 12100, RUN_Z),   # north to the plant-room door wall
    (7850, 10080, RUN_Z),   # through the sink room
    (7850, 6400, RUN_Z),    # hall / stair strip
    (7850, 3900, RUN_Z),    # kitchen south wall
    (6200, 3900, RUN_Z),    # west toward the hob
    (6200, 1520, RUN_Z),    # hob area (kitchen design hob ~ drawing 6206, 1519)
    (2900, 1520, RUN_Z),    # west wall (terrace doors)
    (2600, 1520, 1100),     # through the wall to the terrace grill point
]


def gas_parts(rooms_table, level, box):
    """Indoor Gas-layer parts. `box` is unused (cylinders need their own helper); kept for parity."""
    del rooms_table, box
    z0 = level[GROUND]["z"]
    P = []
    note = f"{DRAWN} Position GUESS from G-3/G-4/G-5 (no fitting dimensions). {SRC}"

    # --- RMA entry through the foundation (connects to outdoor PE 32 at survey point 6) ---
    # Outdoor end is just outside the east wall near plan-south of the plant room (~8484, 13832).
    entry_out = (8480, 13820, -366)   # matches outdoor cover ~0.35 m at the wall
    entry_in = (8100, 13820, 200)     # inside the plant room, low
    P.append(_segment(
        "gas-rma", "RMA house entry DN25",
        entry_out, entry_in, STEEL_D,
        f"Rigid RMA house entry DN25 through the foundation into the plant room (G-6 item 9). "
        f"Continues from the outdoor PE 32 at as-built point 6. {DRAWN}",
        note + " Steel OD 33.7 mm from the design note (materials list also gives 26.9 x 3.2)."))
    P[-1]["underground"] = True  # the outdoor half is below grade

    # Rise from the entry to the fitting height
    rise_top = (8100, 13820, 1100)
    P.append(_segment(
        "gas-steel-rise", "Gas steel riser Ø33.7",
        entry_in, rise_top, STEEL_D,
        f"Steel pipe from the RMA entry up to the shut-off train (design note: 33.7 x 2.9 to the meter). {DRAWN}",
        note))

    # Fitting train along the east wall of the plant room, south end (order from G-6 / ticket).
    # Centre line along -y at x=8000, z≈1100.
    train_y = [13780, 13680, 13560, 13440, 13280, 13100]
    train_x, train_z = 8000, 1100
    # connecting steel between fittings
    for i in range(len(train_y) - 1):
        a = (train_x, train_y[i], train_z)
        b = (train_x, train_y[i + 1], train_z)
        P.append(_segment(
            f"gas-steel-train-{i + 1}", "Gas steel Ø33.7",
            a, b, STEEL_D,
            f"Steel pipe in the boiler-room fitting train (G-3/G-4). {DRAWN}",
            note))

    # 1. Ball valve DN25
    P.append(_box(
        "gas-ball-entry", "Gas ball valve DN25", "sys-gas-fit",
        train_x - 40, train_y[0] - 50, train_z - 40,
        train_x + 40, train_y[0] + 50, train_z + 40,
        f"Gas ball valve DN25 at the indoor entry (G-6 item 1), first in the train. {DRAWN}",
        note))
    # 2. Solenoid valve DN20
    P.append(_box(
        "gas-solenoid", "Gas solenoid valve DN20", "sys-gas-fit",
        train_x - 45, train_y[1] - 55, train_z - 45,
        train_x + 45, train_y[1] + 55, train_z + 55,
        f"Solenoid valve with gas alarm DN20 (G-6 item 2; design: Dungs + Ecomatic). "
        f"Photos show a small black coil valve below the filter. {DRAWN}",
        f"{note} {PHOTO}"))
    # 3. Regulator DN20
    P.append(_box(
        "gas-regulator", "Gas regulator DN20", "sys-gas-fit",
        train_x - 50, train_y[2] - 60, train_z - 50,
        train_x + 50, train_y[2] + 60, train_z + 50,
        f"Pressure regulator DN20 with safety shut-off (G-6 item 3): inlet up to 100 mbar, "
        f"outlet 18-22 mbar. Not identified in the photos of 5 Dec 2026. {DRAWN}",
        note))
    # 4. Filter — photos: Dungs GF 507/1 (design: DN20)
    P.append(_cyl_z(
        "gas-filter", "Gas filter Dungs GF 507/1", "sys-gas-fit",
        train_x, train_y[3], train_z - 80, train_z + 80, 120,
        f"Gas filter: installed Dungs GF 507/1 (pmax 500 mbar) from the photos of 5 Dec 2026; "
        f"design listed a DN20 filter (G-6 item 4). {DRAWN}",
        f"{PHOTO} Size assumed for a DN20-class filter body. {note}"))
    # 5. Meter — photos: Intergaz BK-G4MT (design: Elster G-4)
    P.append(_box(
        "gas-meter", "Gas meter Intergaz BK-G4MT", "sys-gas-fit",
        train_x - 110, train_y[4] - 90, train_z - 220,
        train_x + 110, train_y[4] + 90, train_z + 20,
        f"Gas meter: installed Intergaz BK-G4MT no. 01340510 (photos 5 Dec 2026); "
        f"design listed Elster G-4 (G-6 item 5). {DRAWN}",
        f"{PHOTO} Size assumed for a G-4 membrane meter. {note}"))

    # Copper 22 from after the meter up to the boiler (ht-boiler ~ [7500,13750]-[8000,14100], z 1100-1900)
    meter_out = (train_x, train_y[5], train_z)
    boiler_in = (7750, 13925, 1200)
    P.append(_segment(
        "gas-cu22-boiler", "Gas copper Ø22 to boiler",
        meter_out, (7850, 13650, RUN_Z), CU22_D,
        f"Copper Ø22 x 1 to the boiler branch (G-6 item 10). {DRAWN}",
        note))
    P.append(_segment(
        "gas-cu22-boiler-2", "Gas copper Ø22 to boiler",
        (7850, 13650, RUN_Z), (7750, 13925, RUN_Z), CU22_D,
        f"Copper Ø22 x 1 toward the gas condensing boiler (G-6 item 11). {DRAWN}",
        note))
    P.append(_segment(
        "gas-cu22-boiler-3", "Gas copper Ø22 to boiler",
        (7750, 13925, RUN_Z), boiler_in, CU22_D,
        f"Copper Ø22 x 1 into the boiler connection. {DRAWN}",
        note))
    P.append(_box(
        "gas-ball-boiler", "Gas ball valve DN20 at boiler", "sys-gas-fit",
        7710, 13885, 1160, 7790, 13965, 1240,
        f"Gas ball valve DN20 before the boiler (G-6 item 7). {DRAWN}",
        note))

    # Copper 15 run to kitchen hob and terrace grill
    for i in range(len(CU15_ROUTE) - 1):
        a, b = CU15_ROUTE[i], CU15_ROUTE[i + 1]
        P.append(_segment(
            f"gas-cu15-{i + 1}", "Gas copper Ø15",
            a, b, CU15_D,
            f"Copper Ø15 x 1 indoor gas pipe to the hob / terrace (G-6 item 12). Segment {i + 1}. {DRAWN}",
            note + " Route GUESS along the east side of the ground floor then into the kitchen (G-3)."))

    # Hob shut-off and stub down to hob height (~900, island hob)
    hob = (6200, 1520, RUN_Z)
    hob_drop = (6200, 1520, 900)
    P.append(_segment(
        "gas-cu15-hob", "Gas copper Ø15 to hob",
        hob, hob_drop, CU15_D,
        f"Copper Ø15 drop to the kitchen gas hob (G-6 item 15). {DRAWN}",
        note + " Hob plan position from the kitchen design (~ drawing 6206, 1519); drop height assumed."))
    P.append(_box(
        "gas-ball-hob", "Gas ball valve DN15 at hob", "sys-gas-fit",
        6160, 1480, 860, 6240, 1560, 940,
        f"Gas ball valve DN15 at the hob (G-6 item 13). {DRAWN}",
        note))

    # Terrace grill point (design places it; final spot left for installation)
    grill = CU15_ROUTE[-1]
    P.append(_box(
        "gas-ball-grill", "Gas ball valve DN15 terrace grill", "sys-gas-fit",
        grill[0] - 40, grill[1] - 40, grill[2] - 40,
        grill[0] + 40, grill[1] + 40, grill[2] + 40,
        f"Terrace gas grill point with DN15 shut-off (G-6 item 13/14). Design: position to be fixed "
        f"during installation. {DRAWN}",
        note + " Drawn near the kitchen west / terrace doors as a GUESS."))
    P.append(_cyl_z(
        "gas-grill-point", "Terrace gas grill point", "sys-gas-fit",
        grill[0], grill[1], grill[2] - 20, grill[2] + 80, 40,
        f"Terrace gas grill termination (G-3/G-5). Position GUESS; design left it for installation. {DRAWN}",
        note))

    return [p for p in P if p is not None]
