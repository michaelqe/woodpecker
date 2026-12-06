"""Read the panel PJK group schedule (EK-01) from El.kilp_Tiskri_3C.dxf (HOUSE-11).

    python3 -I scripts/el_cad_schedule.py El.kilp_Tiskri_3C.dxf

Two columns of rows on one sheet: left rows 1-24 (RV1 block), right rows 26-35 (RV2 block). Columns:
Nr, Gr. (drawing group), consumer, P kVA, breaker (Ik column), cable. Rows are text lines at one y.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import el_dxf_extract as X  # noqa: E402

LEFT = dict(nr=(133500, 134800), gr=(134800, 135800), desc=(135800, 141000), kva=(141000, 142400),
            brk=(142400, 143700), cable=(143550, 148000))
SHIFT = 21075          # right-hand column set is the left one moved right
COLS = {"L": LEFT, "R": {k: (a + SHIFT, b + SHIFT) for k, (a, b) in LEFT.items()}}


def fix(t):
    return t.replace("�", "?")


def rows(path):
    texts = []
    for k, g in X.entities(path):
        if k == "TEXT" and (g.get(8) or [""])[0] == "EL.KILP":
            texts.append((float(g[10][0]), float(g[20][0]), fix(g.get(1, [""])[0])))
    out = []
    for side, cols in COLS.items():
        nr = [t for t in texts if cols["nr"][0] <= t[0] < cols["nr"][1] and re.fullmatch(r"\d{1,2}", t[2]) and t[1] < 51000]
        for x, y, n in sorted(nr, key=lambda t: -t[1]):
            row = {"row": int(n), "side": side}
            for name, (a, b) in cols.items():
                if name == "nr":
                    continue
                cell = [t for t in texts if a <= t[0] < b and abs(t[1] - y) < 60]
                row[name] = " ".join(t[2] for t in sorted(cell))
            out.append(row)
    for r in out:
        if "MCMK" in r["brk"]:       # the cable text starts inside the breaker column on the right side
            r["brk"], r["cable"] = r["brk"].split(" ", 1)[0], r["brk"].split(" ", 1)[1]
    return out


def extras(path):
    """Unnumbered text in the right-hand block (HL twilight switch, switch, sensor) for the report."""
    return sorted((round(y), fix(t)) for x, y, t in
                  ((float(g[10][0]), float(g[20][0]), g.get(1, [""])[0]) for k, g in X.entities(path)
                   if k == "TEXT" and (g.get(8) or [""])[0] == "EL.KILP") if 156000 <= x < 160000 and 40000 < y < 42000)


if __name__ == "__main__":
    for r in rows(sys.argv[1]):
        print(r)
