"""Outdoor services and plot from the 2019 survey (HOUSE-10): fit residuals, placement, layers."""
import importlib.util
import math
from pathlib import Path

from woodpecker import model

REPO = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(REPO / "scripts"))
    spec.loader.exec_module(mod)
    return mod


survey = _load("site_survey")
extract = _load("dxf_extract")


def test_fit_residuals_within_tolerance():
    f = survey.fit()
    assert len(f["residuals"]) == 8
    assert f["max"] <= survey.FIT_TOLERANCE_MM, survey.residual_report()
    assert f["rms"] < 100  # the trace matches the measured outline to a few cm
    assert abs(f["angle_deg"] + 19.94) < 0.2  # house is turned about 20 degrees from north


def test_services_lie_near_the_plot():
    plot = [survey.to_site(p) for p in survey.S.PLOT[0]["points"]]
    xs, ys = [p[0] for p in plot], [p[1] for p in plot]
    m = survey.PLOT_MARGIN_MM
    for p in survey.site_parts():
        x, y, _ = p["at"]
        assert min(xs) - m <= x <= max(xs) + m and min(ys) - m <= y <= max(ys) + m, p["id"]


def test_house_has_each_service_on_its_layer():
    d = model.load(REPO / "designs" / "house.json")
    assert not d.issues
    groups = {}
    for p in d.parts:
        groups.setdefault(p.group, []).append(p)
    for g, prefix in (("Gas", "gas-"), ("Water", "water-"), ("Sewer", "sewer-")):
        assert any(p.id.startswith(prefix) for p in groups[g]), g
    out = {p.id.split("-")[0].split("_")[0] for p in groups["Outdoor services"]}
    assert {"plot", "outline", "cable", "telecom", "cabinet"} <= out
    buried = [p for p in d.parts if p.underground]
    assert buried and all(p.group in ("Gas", "Water", "Sewer", "Outdoor services") for p in buried)
    assert not [i for i in model.check(d) if "below the floor" in i["message"]]
    # outdoor gas PE 32 is attributed measured 2007 (HOUSE-13)
    gas_pipe = [p for p in groups["Gas"] if p.id.startswith("gas-1-") or p.id.startswith("gas-2-")]
    assert gas_pipe and all("measured 2007" in p.role for p in gas_pipe)


def test_surveyed_outline_sits_on_the_traced_walls():
    d = model.load(REPO / "designs" / "house.json")
    out = [p for p in d.parts if p.id.startswith("outline-")]
    assert len(out) == 8
    xs = [v for p in out for v in (p.at[0], p.max[0])]
    ys = [v for p in out for v in (p.at[1], p.max[1])]
    # house.json frame: x 0..8450 along plan x, y 0..14450 (house_model.DEPTH)
    assert abs(min(xs) + 0) < 300 and abs(max(xs) - 8450) < 300
    assert abs(min(ys)) < 300 and abs(max(ys) - 14450) < 300


def test_pipe_runs_through_its_surveyed_end_points():
    d = model.load(REPO / "designs" / "house.json")
    seg = next(p for p in d.parts if p.id == "water-1-1")
    a, b = survey.S.WATER[0]["points"][:2]
    ax, ay = survey.to_site(a)
    bx, by = survey.to_site(b)
    # to house frame: (x, y) -> (y + 2750, -x)
    cx, cy = ((ay + by) / 2 + survey.SOUTH_WEST, -(ax + bx) / 2)
    lo, hi = seg.at, seg.max
    assert lo[0] - 20 <= cx <= hi[0] + 20 and lo[1] - 20 <= cy <= hi[1] + 20
    length = math.dist((ax, ay), (bx, by))
    assert max(hi[0] - lo[0], hi[1] - lo[1]) >= length * 0.5


def test_dxf_reader_reads_polylines_and_inserts(tmp_path):
    f = tmp_path / "t.dxf"
    f.write_text("0\nSECTION\n2\nENTITIES\n0\nLWPOLYLINE\n8\nPIIR\n70\n1\n10\n1.5\n20\n2.5\n10\n3\n20\n4\n"
                 "0\nINSERT\n8\nVKAEV\n2\nVESIIB\n10\n5\n20\n6\n30\n0\n0\nENDSEC\n0\nEOF\n")
    data = extract.extract(f)
    assert data["plot"] == [{"closed": True, "points": [(1.5, 2.5), (3.0, 4.0)]}]
    assert data["water_fitting"] == [{"block": "VESIIB", "point": (5.0, 6.0)}]
