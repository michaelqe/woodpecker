"""Minimal stdlib DXF reader and extractor for the 2019 as-built survey (HOUSE-10).

Reads only what the survey needs: LWPOLYLINE vertices and INSERT points, by layer. No DXF library
(Woodpecker takes no such dependency); the result is written once as data into
scripts/site_survey_data.py and nothing reads a DXF at runtime.

    python3 -I scripts/dxf_extract.py G617_Tiskre3c.dxf > scripts/site_survey_data.py

Source: House > Documents > As-built survey 19-G617 (Magpie page 134, file 821), the surveyor's DWG
converted with LibreDWG. Coordinates L-EST97: DXF x (group 10) = easting, y (group 20) = northing.
"""
import sys

POLY_LAYERS = {
    "HOONE": "house", "PIIR": "plot", "VTRASS": "water", "KTRASS": "sewer", "GTRASS": "gas",
    "SITRASS": "telecom", "MPKAABEL": "cable_lv", "KPKAABEL": "cable_mv",
}
INSERT_LAYERS = {"VKAEV": "water_fitting", "KKAEV": "sewer_fitting", "GKAEV": "gas_fitting",
                 "SIKAEV": "telecom_fitting", "ELRAJATISMP": "cabinet"}


def entities(path):
    """Yield (type, [(group code, value), ...]) for each entity in the ENTITIES section."""
    lines = open(path, errors="replace").read().split("\n")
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
            cur = (v, [])
        elif cur:
            cur[1].append((c, v))


def extract(path):
    out = {name: [] for name in [*POLY_LAYERS.values(), *INSERT_LAYERS.values()]}
    for kind, g in entities(path):
        layer = next((v for c, v in g if c == 8), None)
        if kind == "LWPOLYLINE" and layer in POLY_LAYERS:
            xs = [float(v) for c, v in g if c == 10]
            ys = [float(v) for c, v in g if c == 20]
            closed = any(c == 70 and int(v) & 1 for c, v in g)
            pts = [(round(x, 3), round(y, 3)) for x, y in zip(xs, ys)]
            out[POLY_LAYERS[layer]].append({"closed": closed, "points": pts})
        elif kind == "INSERT" and layer in INSERT_LAYERS:
            x = float(next(v for c, v in g if c == 10))
            y = float(next(v for c, v in g if c == 20))
            block = next(v for c, v in g if c == 2)
            out[INSERT_LAYERS[layer]].append({"block": block, "point": (round(x, 3), round(y, 3))})
    return out


if __name__ == "__main__":
    data = extract(sys.argv[1])
    print('"""Survey coordinates extracted from G617_Tiskre3c.dxf by scripts/dxf_extract.py (HOUSE-10).\n'
          'L-EST97 metres: (easting, northing). Data only; regenerate, do not edit."""')
    for k, v in data.items():
        print(f"\n{k.upper()} = [")
        for item in v:
            print(f"    {item!r},")
        print("]")
