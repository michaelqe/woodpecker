"""The plot and the outdoor services from the 2019 as-built survey (HOUSE-10).

Data: scripts/site_survey_data.py (extracted from G617_Tiskre3c.dxf by scripts/dxf_extract.py,
L-EST97 metres, x = easting, y = northing; heights are EH-2000 and are not used here).

fit() finds the rigid transform (rotation + translation, no scale) from L-EST97 to Woodpecker's
site frame (garage_options.py: north up, origin = house SE corner = pad SW corner, +x east,
+y north) by least squares over the 8 corners of the surveyed house outline against the 8 outer
corners of the traced footprint. Its per-corner residuals are a check of the traced house against a
measured one. site_parts() draws the plot boundary, the surveyed outline and each service in
the site frame; to_house_frame() turns them into house.json's frame (house_model.to_site, inverted).
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import house_layers as layers  # noqa: E402
import site_survey_data as S  # noqa: E402

# Outer corners of the traced footprint in the site frame (mm), in the survey outline's order.
# Long north wall 14450 (plan east wall), short east wall 5700, bay 2750 deep (house_model.WALLS).
MODEL_CORNERS = [(-14450, 5700), (0, 5700), (0, 0), (-4300, 0), (-4300, -2750), (-10700, -2750),
                 (-10700, 0), (-14450, 0)]
CORNER_NAMES = ["north-west", "north-east", "south-east", "bay east end, north side",
                "bay south-east", "bay south-west", "bay west end, north side", "west"]
SOUTH_WEST = 2750  # house_model.SOUTH_WEST: site y 0 is plan x 2750

# Fit tolerance: the survey's house line is the wall face at ground level, the trace comes from
# photos of floor plans. 0.30 m is the stated limit; the actual residuals are in fit()["residuals"].
FIT_TOLERANCE_MM = 300
PLOT_MARGIN_MM = 5000  # services may lie this far outside the plot (they run just north of it)

# Depth of cover to the pipe top (m). Gas: the surveyor's long profile (gas as-built
# 14Tiskre_tee_3c_GAAS_TJ.dxf, page 132 file 823): ground height minus pipe-top height at the six
# points of GTRASS. Water, sewer, cables: not on the survey: GUESS.
# (the 3-point stub of GTRASS toward the west has no profile: 0.8 m is used there)
GAS_COVER_M = [0.85, 0.82, 0.85, 0.81, 0.75, 0.35]  # 0.35 where it reaches the foundation
WATER_COVER_M = 1.5   # GUESS (frost depth); no depth on the survey
SEWER_COVER_M = 1.5   # GUESS
CABLE_COVER_M = 0.7   # GUESS
TELECOM_COVER_M = 0.5  # GUESS
PIPE_D = {"gas": 32, "water": 32, "sewer": 110, "cable_lv": 40, "cable_mv": 40, "telecom": 25}
# gas: PE 32x3.0 (gas as-built table). water, sewer, cables: GUESS (typical)


def _mm(p):
    return (p[0] * 1000.0, p[1] * 1000.0)


def fit():
    """Rigid fit L-EST97 -> site frame. Returns dict(angle_deg, origin, residuals, rms, max)."""
    outline = S.HOUSE[0]["points"][:8]
    assert len(outline) == 8
    src = [_mm(p) for p in outline]
    dst = [(float(x), float(y)) for x, y in MODEL_CORNERS]
    n = len(src)
    sc = (sum(p[0] for p in src) / n, sum(p[1] for p in src) / n)
    dc = (sum(p[0] for p in dst) / n, sum(p[1] for p in dst) / n)
    a = b = 0.0  # best rotation angle: atan2(sum cross, sum dot) of centred vectors
    for (sx, sy), (dx, dy) in zip(src, dst):
        sx, sy, dx, dy = sx - sc[0], sy - sc[1], dx - dc[0], dy - dc[1]
        a += sx * dx + sy * dy
        b += sx * dy - sy * dx
    th = math.atan2(b, a)
    c, s = math.cos(th), math.sin(th)
    # site = R * (p - sc) + dc
    res = []
    for (sx, sy), (dx, dy) in zip(src, dst):
        x, y = sx - sc[0], sy - sc[1]
        px, py = c * x - s * y + dc[0], s * x + c * y + dc[1]
        res.append({"dx": px - dx, "dy": py - dy, "dist": math.hypot(px - dx, py - dy)})
    d = [r["dist"] for r in res]
    return {"theta": th, "angle_deg": math.degrees(th), "src_centre": sc, "dst_centre": dc,
            "residuals": res, "rms": math.sqrt(sum(v * v for v in d) / n), "max": max(d)}


_FIT = fit()


def to_site(p, z=0.0):
    """L-EST97 point (metres) -> site frame (mm)."""
    f = _FIT
    c, s = math.cos(f["theta"]), math.sin(f["theta"])
    x, y = _mm(p)
    x, y = x - f["src_centre"][0], y - f["src_centre"][1]
    return (c * x - s * y + f["dst_centre"][0], s * x + c * y + f["dst_centre"][1])


def residual_report():
    f = _FIT
    lines = [f"Fit L-EST97 -> site frame: rotation {f['angle_deg']:.3f} deg, "
             f"RMS {f['rms'] / 10:.1f} cm, max {f['max'] / 10:.1f} cm (tolerance {FIT_TOLERANCE_MM / 10:.0f} cm)"]
    for nm, r in zip(CORNER_NAMES, f["residuals"]):
        lines.append(f"  {nm:<28} dx {r['dx'] / 10:+5.1f} cm  dy {r['dy'] / 10:+5.1f} cm  off {r['dist'] / 10:4.1f} cm")
    return lines


# ---------------------------------------------------------------- parts
def _rot(x, y, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return c * x - s * y, s * x + c * y


def _segment(pid, name, group, material, a, b, d, role):
    """A round bar from a=(x,y,z) to b (mm, centre line) as a cylinder along local x."""
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    horiz = math.hypot(dx, dy)
    length = math.hypot(horiz, dz)
    heading = math.degrees(math.atan2(dy, dx))
    pitch = math.degrees(math.atan2(dz, horiz))
    # local origin = centre line start moved back by (0, d/2, d/2) under the same rotations
    p = math.radians(-pitch)
    ox, oz = (d / 2) * math.sin(p), (d / 2) * math.cos(p)   # Ry(-pitch) applied to (0, d/2, d/2)
    oy = d / 2
    rx, ry = _rot(ox, oy, heading)
    part = {"id": pid, "name": name, "group": group, "material": material, "shape": "cylinder", "axis": "x",
            "size": [round(length, 1), d, d],
            "at": [round(a[0] - rx, 1), round(a[1] - ry, 1), round(a[2] - oz, 1)],
            "rotate": [{"axis": "y", "deg": round(-pitch, 4)}, {"axis": "z", "deg": round(heading, 4)}],
            "underground": True, "role": role}
    if abs(pitch) < 1e-6:
        part["rotate"] = [{"axis": "z", "deg": round(heading, 4)}]
    return part


def _flat_bar(pid, name, group, material, a, b, w, h, z, role):
    """A flat box of width w and height h along a-b (plan), its top at z + h."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    heading = math.degrees(math.atan2(dy, dx))
    rx, ry = _rot(0, w / 2, heading)
    return {"id": pid, "name": name, "group": group, "material": material,
            "size": [round(length, 1), w, h], "at": [round(a[0] - rx, 1), round(a[1] - ry, 1), z],
            "rotate": {"axis": "z", "deg": round(heading, 4)}, "role": role}


def _marker(pid, name, group, material, c, d, h, z, role):
    return {"id": pid, "name": name, "group": group, "material": material, "shape": "cylinder", "axis": "z",
            "size": [d, d, h], "at": [round(c[0] - d / 2, 1), round(c[1] - d / 2, 1), z], "role": role}


def _service(kind, label, group, material, lines, covers, source, guess, measured=None):
    out = []
    d = PIPE_D[kind]
    for li, line in enumerate(lines):
        pts = line["points"]
        pc = covers if isinstance(covers, list) and len(covers) == len(pts) else None
        for i in range(len(pts) - 1):
            cv = (pc[i], pc[i + 1]) if pc else ((0.8, 0.8) if isinstance(covers, list) else (covers, covers))
            za = -(1000 * cv[0] + d / 2)
            zb = -(1000 * cv[1] + d / 2)
            a = (*to_site(pts[i]), za)
            b = (*to_site(pts[i + 1]), zb)
            if measured:
                role = (f"{label}, {measured} (segment {i + 1} of {len(pts) - 1}), "
                        f"{d} mm {'(GUESS: diameter) ' if guess else ''}centre line placed through the fitted "
                        f"survey transform. {source}")
            else:
                role = (f"{label} from the 2019 as-built survey 19-G617 (segment {i + 1} of {len(pts) - 1}), "
                        f"{d} mm {'(GUESS: diameter) ' if guess else ''}centre line placed through the fitted "
                        f"survey transform. {source}")
            out.append(_segment(f"{kind}-{li + 1}-{i + 1}", f"{label} {li + 1}.{i + 1}", group, material, a, b, d, role))
    return out


def site_parts():
    """Everything the survey adds, in the site frame (mm): plot, outline, services, fittings."""
    P = []
    outdoor, mat_o = layers.OUTDOOR_SERVICES, "sys-outdoor-services"
    # plot boundary (cadastral 78406:610:0126, Tiskre tee 3c) and the house line as surveyed
    for ring, pid, label, w, role in (
            (S.PLOT[0]["points"], "plot", "Plot boundary", 120,
             "Plot boundary of Tiskre tee 3c (78406:610:0126) from the survey, via the fitted transform."),
            (S.HOUSE[0]["points"], "outline", "House outline as surveyed (reference only)", 80,
             "The house outline as the 2019 surveyor measured it, placed through the fitted transform. "
             "Compare with the traced walls: the corner residuals are on the Digital Twin page.")):
        pts = [to_site(p) for p in ring]
        if pts[0] != pts[-1] and math.dist(pts[0], pts[-1]) > 1:
            pts.append(pts[0])
        for i in range(len(pts) - 1):
            P.append(_flat_bar(f"{pid}-{i + 1}", f"{label} {i + 1}", outdoor, mat_o, pts[i], pts[i + 1], w, 30, 0, role))
    gas_src = ("Route matches the 2019 survey GTRASS and the 2007 as-built 231-07-GD points 1-6; "
               "cover 0.35-0.85 m from the 2007 long profile (PROFIIL). PE 32 x 3.0.")
    P += _service("gas", "Gas pipe PE 32", layers.GAS, "sys-gas", S.GAS, GAS_COVER_M, gas_src, False,
                  measured="measured 2007")
    P += _service("water", "Water pipe", layers.WATER, "sys-water", S.WATER, WATER_COVER_M,
                  "GUESS: depth (1.5 m cover) and diameter, neither is on the survey.", True)
    P += _service("sewer", "Sewer pipe", layers.SEWER, "sys-sewer", S.SEWER, SEWER_COVER_M,
                  "GUESS: depth (1.5 m cover) and diameter, neither is on the survey.", True)
    cable_note = "GUESS: depth (0.7 m) and diameter, not on the survey."
    P += _service("cable_lv", "Low-voltage cable", outdoor, mat_o, S.CABLE_LV, CABLE_COVER_M, cable_note, True)
    P += _service("cable_mv", "Medium-voltage cable", outdoor, mat_o, S.CABLE_MV, CABLE_COVER_M, cable_note, True)
    P += _service("telecom", "Telecom cable", outdoor, mat_o, S.TELECOM, TELECOM_COVER_M,
                  "GUESS: depth (0.5 m) and diameter, not on the survey.", True)
    # fittings: small markers standing on the ground
    for key, label, group, mat, dia, h in (
            ("water_fitting", "Water valve (VESIIB)", layers.WATER, "sys-water", 300, 400),
            ("sewer_fitting", "Sewer manhole (KAKAEV)", layers.SEWER, "sys-sewer", 600, 300),
            ("gas_fitting", "Gas shut-off (GAKAPE)", layers.GAS, "sys-gas", 300, 400),
            ("telecom_fitting", "Telecom well (SIKAEV)", outdoor, mat_o, 500, 300),
            ("cabinet", "Electrical cabinet (ELKAPP)", outdoor, mat_o, 600, 1200)):
        for i, ins in enumerate(getattr(S, key.upper())):
            P.append(_marker(f"{key}-{i + 1}", label, group, mat, to_site(ins["point"]), dia, h, 0,
                             f"{label}, block {ins['block']} at its surveyed position (2019 survey), ground level assumed 0."))
    return P


def to_house_frame(parts):
    """Site frame -> house.json frame: the inverse of house_model.to_site (a 90 degree turn).

    Boxes and cylinders are rotated about z by 90 degrees: the footprint of each part is carried by
    its `rotate` angle, so only `at` and the heading change, not the sizes."""
    out = []
    for p in parts:
        q = dict(p)
        sx, sy, z = p["at"]
        # site (x, y) -> house (hx, hy) = (y + SOUTH_WEST, -x); a vector turns the same way
        if p.get("shape") == "cylinder" and p.get("axis") == "z":  # upright marker: turn about its centre
            r = p["size"][0] / 2
            q["at"] = [round(sy + r + SOUTH_WEST - r, 1), round(-(sx + r) - r, 1), z]
            out.append(q)
            continue
        q["at"] = [round(sy + SOUTH_WEST, 1), round(-sx, 1), z]
        rot = p.get("rotate")
        lst = [dict(r) for r in ([rot] if isinstance(rot, dict) else rot or [])]
        if lst and lst[-1]["axis"] == "z":
            lst[-1]["deg"] = round(lst[-1]["deg"] - 90, 4)
        else:
            lst.append({"axis": "z", "deg": -90})
        if lst:
            q["rotate"] = lst
        out.append(q)
    return out


if __name__ == "__main__":
    print("\n".join(residual_report()))
