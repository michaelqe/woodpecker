"""Stdlib reader for the as-built electrical CAD (HOUSE-11): fixture inserts, labels, legend.

Source: House > Documents > Electrical as-built drawings 050607TP (Magpie page 133), file 824
Elekter_Tiskri_3C.dxf (power and lighting, both floors), converted with LibreDWG. Units are
millimetres at 1:1 (the four sheets are 19 750 x 14 350 mm frames, the house is 14 450 mm deep on them).
Four sheets lie in one model space: EE-01/EE-02 (lighting, floors 1/2, y ~ 23 655) and EX-01/EX-02
(sockets, floors 1/2, y ~ 40 776), floor 1 at x ~ 75 889 and floor 2 at x ~ 99 511.

    python3 -I scripts/el_dxf_extract.py Elekter_Tiskri_3C.dxf          # tables
    python3 -I scripts/el_dxf_extract.py Elekter_Tiskri_3C.dxf --json   # data

Nothing reads a DXF at runtime; scripts/el_cad_compare.py uses this once to produce the report and
scripts/house_electrical.py keeps the resulting positions as data. Files are text in cp1252-ish
bytes (Baltic code page): read as cp1257, so layer NÕRKVOOL and the Estonian legend come out right.
"""
import json
import sys

SHEETS = {"EE-01": (75889, 23655), "EE-02": (99511, 23655),
          "EX-01": (75889, 40776), "EX-02": (99511, 40776)}
SHEET_W, SHEET_H = 19750, 14350
FIXTURE_LAYERS = ("P.PESAD", "VALGUSTUS", "EL.SEADMED")


def _is_lowcurrent(layer):
    return layer.startswith("N") and layer.endswith("RKVOOL")


def sheet_of(x, y):
    for name, (x0, y0) in SHEETS.items():
        if x0 <= x <= x0 + SHEET_W and y0 <= y <= y0 + SHEET_H:
            return name
    return None


def entities(path):
    """Yield (type, {code: [values]}) for each ENTITIES-section entity (ATTRIB/SEQEND included)."""
    lines = open(path, encoding="cp1257", errors="replace").read().split("\n")
    pairs = []
    for i in range(0, len(lines) - 1, 2):
        code = lines[i].strip()
        if code.lstrip("-").isdigit():
            pairs.append((int(code), lines[i + 1].strip()))
    start = next(k for k, (c, v) in enumerate(pairs) if c == 2 and v == "ENTITIES")
    cur = None
    for c, v in pairs[start + 1:]:
        if c == 0:
            if cur:
                yield cur
            if v == "ENDSEC":
                return
            cur = (v, {})
        elif cur:
            cur[1].setdefault(c, []).append(v)


def _f(g, code, default=None):
    v = g.get(code)
    return float(v[0]) if v else default


def extract(path):
    """{'inserts': [...], 'texts': [...]} with sheet names, only on the four sheets."""
    inserts, texts = [], []
    for kind, g in entities(path):
        layer = (g.get(8) or [""])[0]
        if kind == "INSERT" and (layer in FIXTURE_LAYERS or _is_lowcurrent(layer) or layer == "RAAM"):
            x, y = _f(g, 10), _f(g, 20)
            sheet = sheet_of(x, y)
            if sheet:
                inserts.append({"sheet": sheet, "layer": "NORKVOOL" if _is_lowcurrent(layer) else layer,
                                "block": g[2][0], "x": round(x, 1), "y": round(y, 1),
                                "scale": round(_f(g, 41, 1.0), 3), "rot": round(_f(g, 50, 0.0), 1)})
        elif kind == "TEXT" and layer in ("P.PESAD", "VALGUSTUS", "RAAM", "EL.SEADMED") or \
                kind == "TEXT" and _is_lowcurrent(layer):
            x, y = _f(g, 10), _f(g, 20)
            sheet = sheet_of(x, y)
            if sheet:
                texts.append({"sheet": sheet, "layer": layer, "x": round(x, 1), "y": round(y, 1),
                              "text": g.get(1, [""])[0]})
    return {"inserts": inserts, "texts": texts}


def legend(data, used=None):
    """block -> legend text (Estonian): the legend row is a symbol insert left of its text, same y.
    `used`, if a list, receives the legend inserts themselves (they lie on the sheet, over the plan)."""
    out = {}
    for t in data["texts"]:
        if t["layer"] != "RAAM" or len(t["text"]) < 8:
            continue
        best = None
        for i in data["inserts"]:
            if i["sheet"] != t["sheet"] or i["layer"] == "RAAM":
                continue
            dx, dy = t["x"] - i["x"], abs(t["y"] - i["y"])
            if 0 < dx < 900 and dy < 120 and (best is None or dy < best[0]):
                best = (dy, i["block"], i)
        if best:
            out.setdefault(best[1], t["text"])
            if used is not None:
                used.append(best[2])
    return out


if __name__ == "__main__":
    data = extract(sys.argv[1])
    if "--json" in sys.argv:
        json.dump(data, sys.stdout)
    else:
        import collections
        print(collections.Counter((i["sheet"], i["layer"], i["block"]) for i in data["inserts"]))
        for b, t in sorted(legend(data).items()):
            print(b, t)
