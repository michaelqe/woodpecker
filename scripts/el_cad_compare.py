"""Compare the electrical layer (scripts/house_electrical.py) with the as-built CAD (HOUSE-11).

    python3 -I scripts/el_cad_compare.py Elekter_Tiskri_3C.dxf [--md]

Frame: the four sheets lie in one model space, plan turned 90 degrees against house_model.py:
model x = CAD y - oy, model y = CAD x - ox, with (ox, oy) per sheet in ORIGIN. Each origin is the outer
face of the 284 mm exterior wall on that sheet (the layer-0 wall lines); the 8 450 x 14 450 mm outline
agrees on all four sheets. The circuit labels (11P5, 9P4, ...) agree with the model to about 220 mm,
the accuracy of the traced model.
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import el_dxf_extract as X  # noqa: E402

# (CAD x of model y=0, CAD y of model x=0) per sheet: the outer face of the exterior wall, found from the
# layer-0 wall lines. The lighting sheets carry the plan a little differently from the power sheets.
ORIGIN = {"EX-01": (77525.0, 44747.0), "EX-02": (101778.0, 44747.0),
          "EE-01": (79227.0, 28545.0), "EE-02": (100218.0, 28720.0)}
FLOOR_OF = {"EX-01": 0, "EE-01": 0, "EX-02": 1, "EE-02": 1}
HOUSE = (-300, 8750, -300, 14750)   # model x0, x1, y0, y1 incl. a little outside: legend items fall outside

# CAD block -> (class, kind, legend/meaning)
BLOCK_KIND = {
    "ET1321": ("socket", "socket", "Earthed socket, flush (legend)"),
    "ET1341": ("socket", "socket-ip44", "Earthed socket with lid, flush (legend)"),
    "ET1363": ("socket", "socket", "3-phase socket, flush (legend)"),
    "ET1372": ("outlet", "phone", "Telephone outlet (legend)"),
    "ET1374": ("outlet", "antenna", "Antenna outlet (legend)"),
    "ET1432": ("switch", "switch", "Single-pole switch (symbol: one stroke; legend row not matched)"),
    "ET1442": ("switch", "switch", "Group switch (legend)"),
    "ET1531": ("light", "light-recessed", "Recessed ceiling light IP20 (legend)"),
    "ET1552": ("light", "light-sauna", "Sauna wall light IP55 (legend)"),
    "CRPS_3204102": ("light", "light-wall", "Wall light IP55 (legend)"),
    "ET1853": ("light", "light-wall", "Wall light with switch? (symbol only, not in the legend)"),
    "ET1626": ("light", "light-wall", "Wall light? (symbol only, not in the legend)"),
    "CRPS_3207014": ("panel", "panel", "Surface-mounted electrical panel (legend)"),
}
IGNORED_BLOCKS = {"ET1877": "cable ticks (Kaablisooned)", "ET1873": "cable ticks", "ET1878": "cable ticks",
                  "CRPS_3207002": "junction box (harutoos), not modelled",
                  "A$C11C72750": "text/line frame, not a fixture", "ET1482": "junction dot",
                  "ET1572": "cable stub", "ET1862": "unclassified marker (circle + stub)"}


def to_model(sheet, x, y):
    ox, oy = ORIGIN[sheet]
    return y - oy, x - ox


def drawn_extra(path):
    """Exploded light symbols (ellipse/circle) on VALGUSTUS: ceiling lights and cornice strips."""
    ell, circ = defaultdict(list), []
    for k, g in X.entities(path):
        if (g.get(8) or [""])[0] != "VALGUSTUS" or k not in ("CIRCLE", "ELLIPSE"):
            continue
        x, y = float(g[10][0]), float(g[20][0])
        s = X.sheet_of(x, y)
        if not s:
            continue
        r = round(float(g[40][0])) if k == "CIRCLE" else round((float(g[11][0]) ** 2 + float(g[21][0]) ** 2) ** .5)
        ell[(s, k, r)].append((x, y))
    out = []
    for (s, k, r), pts in ell.items():
        if (k, r) == ("CIRCLE", 177):
            out += [(s, "light-ceiling", "Ceiling light IP20 (circle)", p) for p in pts]
        elif (k, r) == ("ELLIPSE", 113):
            out += [(s, "light-ceiling-ip44", "Ceiling light IP44 (ellipse)", p) for p in pts]
        elif (k, r) in (("ELLIPSE", 80),):
            cl = []
            for p in pts:
                for c in cl:
                    if abs(c[0] - p[0]) < 60 and abs(c[1] - p[1]) < 60:
                        break
                else:
                    cl.append(p)
            out += [(s, "light-cornice", "Cornice strip light IP44 (8 ellipses, 1 200 mm)", p) for p in cl]
    return out


def cad_fixtures(path):
    data = X.extract(path)
    items = []
    in_legend = []
    X.legend(data, in_legend)
    for i in data["inserts"]:
        if i["block"] in BLOCK_KIND and i["layer"] != "RAAM" and not any(i is u for u in in_legend):
            cls, kind, why = BLOCK_KIND[i["block"]]
            items.append({"sheet": i["sheet"], "block": i["block"], "cls": cls, "kind": kind, "why": why,
                          "x": i["x"], "y": i["y"], "rot": i["rot"]})
    for s, kind, why, (x, y) in drawn_extra(path):
        items.append({"sheet": s, "block": kind, "cls": "light", "kind": kind, "why": why, "x": x, "y": y, "rot": 0})
    labels = [t for t in data["texts"] if t["layer"] == "P.PESAD" and re.fullmatch(r"\d+P\d*(/[\d,]+)?", t["text"])]
    out = []
    for it in items:
        mx, my = to_model(it["sheet"], it["x"], it["y"])
        it["mx"], it["my"] = round(mx), round(my)
        it["floor"] = FLOOR_OF[it["sheet"]]
        if not (HOUSE[0] <= mx <= HOUSE[1] and HOUSE[2] <= my <= HOUSE[3]):
            continue                    # legend, title block
        it["circuit"] = it["height"] = it["label"] = None
        if it["cls"] == "socket" and it["sheet"].startswith("EX"):
            near = [(((t["x"] - it["x"]) ** 2 + (t["y"] - it["y"]) ** 2) ** .5, t) for t in labels if t["sheet"] == it["sheet"]]
            near = [n for n in near if n[0] < 450]
            if near:
                t = min(near, key=lambda n: n[0])[1]["text"]
                m = re.match(r"(\d+)P(\d*)(?:/([\d,]+))?", t)
                it["label"], it["circuit"] = t, int(m.group(1))
                it["height"] = round(float(m.group(3).replace(",", ".")) * 1000) if m.group(3) else None
        out.append(it)
    # a multi-gang switch is one plate drawn as several strokes at one spot
    merged = []
    for it in out:
        if it["cls"] == "switch" and any(m["cls"] == "switch" and m["sheet"] == it["sheet"] and
                                         abs(m["mx"] - it["mx"]) < 200 and abs(m["my"] - it["my"]) < 200 for m in merged):
            next(m for m in merged if m["cls"] == "switch" and m["sheet"] == it["sheet"] and
                 abs(m["mx"] - it["mx"]) < 200 and abs(m["my"] - it["my"]) < 200)["strokes"] += 1
            continue
        it["strokes"] = 1
        merged.append(it)
    return merged, data


def model_fixtures():
    import house_electrical as E
    import house_model as H
    placed = E.placed(H.WALLS, H.BLOCKS, H.ROOMS, H.LEVEL)
    out = []
    for fx, x0, y0, z0, x1, y1, z1 in placed:
        kind = fx[3]
        cls = ("socket" if kind in ("socket", "socket-ip44") else "outlet" if kind in ("data", "phone", "antenna")
               else "switch" if kind in ("switch", "sensor") else "light" if kind.startswith("light")
               else kind)
        out.append({"id": fx[0], "floor": fx[1], "room": fx[2], "kind": kind, "cls": cls, "label": fx[9],
                    "circuit": fx[7], "height": fx[6], "sheet": fx[8], "nx": fx[4], "ny": fx[5],
                    "x": round((x0 + x1) / 2), "y": round((y0 + y1) / 2)})
    return out


def _label_ok(c, m):
    """Numbered sockets pair by label (11P5 with 11P5) when both sides carry one."""
    base = (c["label"] or "").split("/")[0]
    return not (base and re.fullmatch(r"\d+P\d*", m["label"] or "") and base != m["label"])


def match(cad, mod, limit=1500):
    """Greedy nearest-first pairing inside a class and floor. Returns pairs, cad_only, model_only."""
    pairs, used_c, used_m = [], set(), set()
    cand = []
    for ci, c in enumerate(cad):
        for mi, m in enumerate(mod):
            if c["cls"] == m["cls"] and c["floor"] == m["floor"] and \
                    (c["circuit"] is None or m["circuit"] is None or c["circuit"] == m["circuit"]) and \
                    _label_ok(c, m):
                d = ((c["mx"] - m["x"]) ** 2 + (c["my"] - m["y"]) ** 2) ** .5
                if d <= limit:
                    cand.append((d, ci, mi))
    for d, ci, mi in sorted(cand):
        if ci in used_c or mi in used_m:
            continue
        used_c.add(ci), used_m.add(mi)
        pairs.append((cad[ci], mod[mi], round(d)))
    return (pairs, [c for i, c in enumerate(cad) if i not in used_c], [m for i, m in enumerate(mod) if i not in used_m])


if __name__ == "__main__":
    cad, _ = cad_fixtures(sys.argv[1])
    mod = model_fixtures()
    pairs, cad_only, mod_only = match(cad, mod)
    print("CAD fixtures in the house outline:", Counter((c["floor"], c["cls"]) for c in cad))
    print("model fixtures:", Counter((m["floor"], m["cls"]) for m in mod))
    print("pairs", len(pairs), "cad only", len(cad_only), "model only", len(mod_only))
    ds = sorted(p[2] for p in pairs)
    print("distance quartiles", ds[len(ds) // 4], ds[len(ds) // 2], ds[3 * len(ds) // 4])
    print(Counter((p[0]["cls"]) for p in pairs))
    print("circuit disagree:", [(p[1]["id"], p[1]["label"], p[1]["circuit"], p[0]["label"], p[0]["circuit"]) for p in pairs if p[0]["circuit"] and p[1]["circuit"] != p[0]["circuit"]])
    print("CAD only:", Counter((c["floor"], c["cls"], c["block"]) for c in cad_only))
    print("model only:", Counter((m["floor"], m["cls"], m["kind"]) for m in mod_only))
