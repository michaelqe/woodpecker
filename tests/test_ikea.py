"""IKEA lookups, offline: fixtures are trimmed copies of real ikea.com/ee responses (2026-11-21).
Set WOODPECKER_LIVE=1 to also run one real search and import."""
import json
import os
import shutil
from pathlib import Path

import pytest

from woodpecker import catalog, ikea, store
from woodpecker.model import DesignError

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
PIP_URL = "https://www.ikea.com/ee/en/p/kallax-shelving-unit-white-20275814/"


@pytest.fixture()
def home(tmp_path, monkeypatch):
    shutil.copytree(REPO / "designs", tmp_path / "designs")
    shutil.copytree(REPO / "catalog", tmp_path / "catalog")
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(store, "DESIGNS", tmp_path / "designs")
    monkeypatch.setattr(store, "STATE", tmp_path / ".woodpecker")
    return tmp_path


@pytest.fixture()
def offline(monkeypatch):
    """Serve fixtures instead of the network; anything else fails the test."""
    pages = {PIP_URL: (FIX / "ikea_pip_kallax_202.758.14.html").read_bytes()}

    def fake_get(url):
        if url in pages:
            return pages[url]
        if "search-result-page" in url:
            return (FIX / "ikea_search.json").read_bytes()
        if url.endswith("/products/814/20275814.json"):
            return json.dumps({"pipUrl": PIP_URL}).encode()
        raise DesignError(f"IKEA returned 404 for {url}")

    monkeypatch.setattr(ikea, "_get", fake_get)


def test_item_numbers():
    assert ikea.item_no("202.758.14") == "20275814"
    assert ikea.item_no("s99552177") == "99552177"
    assert ikea.item_no(PIP_URL) == "20275814"
    assert ikea.item_no("https://www.ikea.com/ee/en/p/kallax-tv-bench-white-s99552177/") == "99552177"
    assert ikea.article("20275814") == "202.758.14"
    with pytest.raises(DesignError):
        ikea.item_no("kallax")


def test_size_label():
    assert ikea.size_from_text("147x39x78 cm") == [1470, 390, 780]
    assert ikea.size_from_text("147x77 cm") is None  # no depth


def test_search_parses(home, offline):
    hits = ikea.search("kallax")
    assert hits[0]["article"] == "995.521.77" and hits[0]["combination"]
    assert hits[0]["size_mm"] == [1470, 390, 780]
    assert hits[0]["price"] == {"amount": 84.99, "currency": "EUR"}


def test_product_page_parses(offline):
    d = ikea.details("202.758.14")
    assert d["page_data"] and d["name"] == "KALLAX" and d["type"] == "Shelving unit" and d["variant"] == "white"
    assert d["measurements"]["Width"] == 765 and d["measurements"]["Depth"] == 390
    assert d["loads"]["Max. load/shelf"] == 13
    assert d["packages"][0]["weight"] == 11.78
    assert any("25 kg on the top" in n for n in d["notes"])


def test_mismatched_page_data_is_ignored():
    """IKEA's combination pages sometimes embed another product's data."""
    page = (FIX / "ikea_pip_kallax_202.758.14.html").read_text()
    d = ikea.parse_product_page(page, "x", "99552177")
    assert not d["page_data"] and d["measurements"] == {}


def test_to_catalog_item_keeps_published_and_lists_guesses(offline):
    it = ikea.to_catalog_item(ikea.details("202.758.14"))
    assert it["size"] == [765, 390, 765]
    assert it["load"] == {"per_shelf_kg": 13, "wall_cabinet_kg": 20, "top_kg": 25}
    assert it["package_kg"] == 11.78 and it["price"]["amount"] == 34.99
    assert it["geometry"] == {"generator": "cube_grid", "cols": 2, "rows": 2, "panel": 38}
    assert any("38 mm" in a for a in it["assumed"])
    assert "honeycomb" in it["construction"]
    assert len(catalog.generate(it, {})) == 7


def test_import_keeps_existing_article(home, offline):
    r = ikea.import_product("202.758.14")  # already curated as ikea-kallax-77x77
    assert r["id"] == "ikea-kallax-77x77" and r["already_in_catalog"]


def test_import_saves_new_item(home, offline):
    (home / "catalog/ikea/ikea-kallax-77x77.json").unlink()
    r = ikea.import_product("202.758.14")
    assert r["id"] == "ikea-kallax-shelving-unit-20275814"
    assert (home / "catalog/ikea/ikea-kallax-shelving-unit-20275814.json").exists()
    store.add_part("tv-cart", {"id": "k2", "name": "KALLAX", "component": r["id"], "at": [2000, 0, 0], "role": "test"})
    assert store.load("tv-cart").part("k2/top")


def test_table_and_shelf_measurements():
    table = {"item_no": "30514791", "article": "305.147.91", "url": "u", "name": "LACK", "type": "Side table",
             "variant": "white", "measurements": {"Length": 550, "Width": 550, "Height": 450},
             "loads": {"Max. load": 10}, "packages": [], "notes": [], "materials": []}
    it = ikea.to_catalog_item(table)
    assert it["size"] == [550, 550, 450] and it["geometry"]["generator"] == "table"
    assert it["load"] == {"max_load_kg": 10}
    assert len(catalog.generate(it, {})) == 5
    shelf = {**table, "type": "Shelf", "measurements": {"Width": 830, "Depth": 300, "Thickness": 18}}
    assert ikea.to_catalog_item(shelf)["size"] == [830, 300, 18]


def test_no_depth_is_an_error_not_a_guess():
    d = {"item_no": "69552942", "article": "695.529.42", "url": "u", "name": "KALLAX", "type": "Shelving unit",
         "measurements": {}, "loads": {}, "packages": [], "notes": [], "materials": [], "size_text": "147x77 cm"}
    with pytest.raises(DesignError, match="plain unit"):
        ikea.to_catalog_item(d)


@pytest.mark.skipif(not os.environ.get("WOODPECKER_LIVE"), reason="set WOODPECKER_LIVE=1 to hit ikea.com")
def test_live(home):
    assert ikea.search("billy bookcase")
    (home / "catalog/ikea/ikea-billy-80x28x106.json").unlink()
    r = ikea.import_product("302.638.44")
    assert catalog.get(r["id"])["size"] == [800, 280, 1060]


def test_sofa_max_measurements_give_the_bounding_box():
    kivik = {"Max. width": 3180.0, "Height": 830.0, "Min. depth": 950.0, "Max. depth": 1630.0,
             "Min. seat depth": 600.0, "Seat height": 450.0}
    assert ikea.wdh(kivik) == (3180.0, 1630.0, 830.0)
    assert ikea.wdh({"Width": 770, "Depth": 390, "Height": 1470}) == (770, 390, 1470)
    assert ikea.wdh({"Height": 830.0, "Seat height": 450.0}) is None


def _blank(no, url, meas=None):
    return {"item_no": no, "article": ikea.article(no), "url": url, "measurements": meas or {}, "loads": {},
            "packages": [], "notes": [], "materials": [], "page_data": True, "name": "KIVIK",
            "type": "4-seat sofa with chaise longue", "variant": "Tibbleby beige/grey", "size_text": None,
            "price": {"amount": 619.0, "currency": "EUR"}}


def test_measurements_come_from_another_market_when_home_has_none(monkeypatch):
    ee, fi = "https://www.ikea.com/ee/en/p/kivik-s99440585/", "https://www.ikea.com/fi/en/p/kivik-s99440585/"
    monkeypatch.setattr(ikea, "_get", lambda url: url.encode())
    monkeypatch.setattr(ikea, "_pip_url", lambda no, cc=None, lang=None, search_fallback=True:
                        {None: ee, "fi": fi}.get(cc) or (_ for _ in ()).throw(DesignError("IKEA returned 404")))
    pages = {ee: _blank("99440585", ee), fi: _blank("99440585", fi, {"Max. width": 3180.0, "Height": 830.0, "Max. depth": 1630.0})}
    monkeypatch.setattr(ikea, "parse_product_page", lambda page, url, no: json.loads(json.dumps(pages[url])))
    d = ikea.details("99440585")
    assert d["measurements_from"] == fi and ikea.wdh(d["measurements"]) == (3180.0, 1630.0, 830.0)
    item = ikea.to_catalog_item(d)
    assert item["size"] == [3180.0, 1630.0, 830.0] and item["url"] == ee
    assert any("another country" in a for a in item["assumed"])


def test_blocked_server_imports_from_search_or_explains(home, monkeypatch):
    hit = {"item_no": "20275814", "name": "KALLAX", "type": "Shelving unit", "variant": "white",
           "size_text": "77x39x147 cm", "size_mm": [770, 390, 1470], "price": {"amount": 39.99, "currency": "EUR"},
           "url": PIP_URL, "category": "shelving", "combination": False}
    monkeypatch.setattr(ikea, "_safe_search", lambda q: [hit])

    def blocked(ref):
        raise DesignError("IKEA returned 403 for https://www.ikea.com/...")
    monkeypatch.setattr(ikea, "details", blocked)
    monkeypatch.setattr(catalog, "by_article", lambda a: None)
    r = ikea.import_product("202.758.14")
    item = catalog.get(r["id"])
    assert item["size"] == [770, 390, 1470]
    assert any("refused the product page" in a for a in item["assumed"])

    monkeypatch.setattr(ikea, "_safe_search", lambda q: [{**hit, "size_text": "", "size_mm": None}])
    with pytest.raises(DesignError, match="blocks its product pages from this server"):
        ikea.import_product("202.758.14")


# ---------------------------------------------------------------- sectionals (KIVIK 994.405.85, published 2026-11-23)

SOFA_FRAME = {"item_no": "00519361", "article": "005.193.61", "name": "KIVIK", "type": "3-seat sofa frame", "url": "u1",
              "measurements": {"Depth": 950.0, "Height": 830.0, "Seat depth": 600.0, "Seat height": 450.0,
                               "Seat width": 1800.0, "Width": 2280.0}}
CHAISE = {"item_no": "40519378", "article": "405.193.78", "name": "KIVIK", "type": "Frame chaise longue section", "url": "u2",
          "measurements": {"Depth": 1630.0, "Height": 830.0, "Seat depth": 1240.0, "Seat height": 450.0,
                           "Width": 900.0}}
COVER = {"item_no": "00526899", "article": "005.268.99", "name": "KIVIK", "type": "Cover for chaise longue", "url": "u3",
         "measurements": {}}
TOTAL = (3180.0, 1630.0, 830.0)
PARENT = {"Max. width": 3180.0, "Height": 830.0, "Min. depth": 950.0, "Max. depth": 1630.0}


def _solid_bounds(item, options=None):
    from woodpecker import model
    from woodpecker import geometry as g
    out = []
    for p in catalog.generate(item, options or {}):
        s, _, _ = model._shape_solid(p, {}, tuple(p["size"]) if "size" in p else None)
        out.append((p, s.transformed(g.translate(*p.get("at", (0, 0, 0)))).bounds()))
    return out


def test_sectional_is_modules_not_a_box():
    geo, assumed, contains, size = ikea.plan_combination([CHAISE, COVER, SOFA_FRAME], *TOTAL, PARENT)
    assert geo["generator"] == "assembly"
    m1, m2 = geo["modules"]
    # the chaise goes last, to the right, back-aligned with the sofa part
    assert m1["size"] == [2280.0, 950.0, 830.0] and m1["at"] == [0, 680.0, 0] and m1["geometry"]["arms"] == "left"
    assert m2["size"] == [900.0, 1630.0, 830.0] and m2["at"] == [2280.0, 0.0, 0] and m2["geometry"]["arms"] == "right"
    assert m1["geometry"]["arm_w"] == 240 and m2["geometry"]["seats"] == 1  # arm width from the published seat width
    assert [c["article"] for c in contains] == ["005.193.61", "405.193.78"]  # the cover is not a module
    assert any("inferred" in a for a in assumed)


def test_sectional_fills_published_size_and_flips():
    geo, assumed, contains, size = ikea.plan_combination([SOFA_FRAME, CHAISE], *TOTAL, PARENT)
    item = {"id": "t", "size": list(TOTAL), "geometry": geo, "color": "#9a9a96"}
    panels = _solid_bounds(item)
    assert len(panels) > 15  # arms, cushions, feet, ... not one block
    lo = [min(b[0][k] for _, b in panels) for k in range(3)]
    hi = [max(b[1][k] for _, b in panels) for k in range(3)]
    assert lo == pytest.approx([0, 0, 0], abs=0.01) and hi == pytest.approx(TOTAL, abs=0.1)
    chaise_x = [b[0][0] for p, b in panels if p["sub"].startswith("m2_seat")]
    assert min(chaise_x) > 2280  # chaise cushion is right of the sofa part
    flipped = _solid_bounds(item, {"flip": True})
    chaise_x = [b[1][0] for p, b in flipped if p["sub"].startswith("m2_seat")]
    assert max(chaise_x) < 900 + 1  # now on the left
    arms = {p["sub"] for p, _ in flipped if "_arm_" in p["sub"]}
    assert arms == {"m1_arm_r", "m2_arm_l"}


def test_combination_that_does_not_add_up_is_not_drawn_wrong():
    # pieces whose sizes do not sum to the published size: no assembly, the caller falls back
    assert ikea.plan_combination([SOFA_FRAME, CHAISE], 4000.0, 1630.0, 830.0, PARENT) is None
    assert ikea.plan_combination([SOFA_FRAME], *TOTAL, PARENT) is None


def test_l_shaped_sofa_without_parts_stays_a_labelled_block():
    geo, assumed = ikea.guess_geometry("KIVIK", "4-seat sofa with chaise longue", "u", *TOTAL, PARENT)
    assert geo == {"generator": "block"} and "L-shaped" in assumed[0]


def test_plain_sofa_is_a_sofa_module():
    geo, assumed = ikea.guess_geometry("KIVIK", "3-seat sofa frame", "u", 2280, 950, 830, SOFA_FRAME["measurements"])
    assert geo["generator"] == "sofa" and geo["arms"] == "both" and geo["arm_w"] == 240
    assert geo["seat_height"] == 450 and geo["seat_depth"] == 600


def test_sofa_generator_rejects_impossible_recipes():
    item = {"id": "x", "size": [1000, 500, 800], "geometry": {"generator": "sofa", "seat_depth": 480}}
    with pytest.raises(DesignError):
        catalog.generate(item, {})
    item["geometry"] = {"generator": "sofa", "arms": "sideways"}
    with pytest.raises(DesignError):
        catalog.generate(item, {})


def test_subproducts_are_read_from_the_page():
    page = ('<script>var utag_data = {"product_ids":["99440585"],"subproducts":"00519361,40519378,00526899"}</script>')
    d = ikea.parse_product_page(page, "x", "99440585")
    assert d["subproducts"] == ["00519361", "40519378", "00526899"]
    other = ikea.parse_product_page(page, "x", "12345678")  # a page about some other product
    assert "subproducts" not in other


def test_import_refresh_replaces(home, offline):
    first = ikea.import_product("202.758.14")
    path = next((home / "catalog").rglob(f"{first['id']}.json"))
    before = len(list((home / "catalog").rglob("*.json")))
    path.write_text(path.read_text().replace('"retrieved"', '"stale": 1, "retrieved"'))
    assert ikea.import_product("202.758.14")["already_in_catalog"]
    assert "stale" in path.read_text()
    again = ikea.import_product("202.758.14", refresh=True)
    assert "stale" not in path.read_text() and again["id"] == first["id"]
    assert len(list((home / "catalog").rglob("*.json"))) == before  # replaced, not duplicated


def test_unknown_page_layout_is_no_data_not_a_crash():
    odd = '<script type="text/hydrate">{"0": {"loaderData": {"productInformationSectionProps": {}}}}</script>'
    d = ikea.parse_product_page(odd, "x", "20275814")
    assert not d["page_data"] and d["measurements"] == {}


# ---------------------------------------------------------------- modular sofas with separate armrests (JÄTTEBO-like)

def _piece(no, typ, w, d, h, **extra):
    return {"item_no": no, "article": ikea.article(no), "name": "JAETTEBO", "type": typ, "url": f"u{no}",
            "measurements": {"Width": w, "Depth": d, "Height": h, **extra}}


def test_untyped_pieces_take_their_type_from_the_page_list():
    nameless = {**SOFA_FRAME, "type": ""}
    sub = {"00519361": {"type": "3-seat sofa", "qty": 1}, "40519378": {"type": "chaise longue section", "qty": 1}}
    # the combination's own type says it is seating; a piece with no type is still a module
    plan = ikea.plan_combination([nameless, CHAISE], *TOTAL, PARENT, sub, "4-seat sofa with chaise longue")
    assert plan and [m["size"][0] for m in plan[0]["modules"]] == [2280.0, 900.0]


def test_quantities_armrests_and_chaise_side():
    seat = _piece("60000001", "1-seat module", 950, 950, 710, **{"Seat height": 460})
    chaise = _piece("60000002", "chaise longue module, left", 950, 1600, 710, **{"Seat depth": 1340, "Seat height": 460})
    arm = _piece("60000003", "Armrest", 250, 950, 690)
    cover = _piece("60000004", "Cover chaise longue module, left", 0, 0, 0)
    cover["measurements"] = {}
    sub = {"60000001": {"type": "1-seat module", "qty": 2}, "60000002": {"type": "chaise longue module, left", "qty": 1},
           "60000003": {"type": "armrest", "qty": 1}, "60000004": {"type": "cover chaise longue module, left", "qty": 1}}
    # two seats + chaise (left) + one armrest: 950 * 3 + 250 = 3100 wide, 1600 deep
    geo, assumed, contains, size = ikea.plan_combination(
        [seat, chaise, arm, cover], 3100, 1600, 710, {}, sub, "4-seat modular sofa with chaise longue")
    mods = geo["modules"]
    assert size == [3100.0, 1600.0, 710.0]
    assert [m["size"][0] for m in mods] == [950.0, 950.0, 1200.0]  # chaise first (left); the armrest joins the last seat
    assert [m["geometry"]["arms"] for m in mods] == ["none", "none", "right"]
    assert mods[2]["geometry"]["arm_w"] == 250 and mods[0]["at"][1] == 0 and mods[1]["at"][1] == 650.0
    assert [c["qty"] for c in contains] == [2, 1, 1] or sorted(c["qty"] for c in contains) == [1, 1, 2]
    # the same pieces with the wrong overall size are not drawn
    assert ikea.plan_combination([seat, chaise, arm], 2900, 1600, 710, {}, sub, "sofa") is None
    # a catalog entry made of it is valid and fills its size
    geo2 = ikea.plan_combination([seat, chaise, arm], 3100, 1600, 710, {}, sub, "sofa")
    item = {"id": "t", "size": [3100, 1600, 710], "geometry": geo2[0], "color": "#9a9a96"}
    hi = [max(b[1][k] for _, b in _solid_bounds(item)) for k in range(3)]
    assert hi == pytest.approx([3100, 1600, 710], abs=0.1)


def test_non_seating_parent_is_never_planned():
    assert ikea.plan_combination([SOFA_FRAME, CHAISE], *TOTAL, PARENT, None, "shelving unit") is None


def test_page_list_of_pieces_is_parsed():
    props = {"product": {"itemNo": "99607735", "subProducts": [
        {"itemNo": "60528923", "typeName": "chaise longue module, left", "quantity": 1},
        {"itemNo": "60528918", "typeName": "armrest", "quantity": 2}]}}
    page = '<script type="text/hydrate">' + json.dumps(
        {"0": {"loaderData": {"pageProps": {**props, "productInformationSectionProps": {}}}}}) + "</script>"
    d = ikea.parse_product_page(page, "x", "99607735")
    assert d["sub_info"]["60528918"] == {"type": "armrest", "qty": 2}
    assert d["subproducts"] == ["60528923", "60528918"]


def test_no_published_size_means_no_guessed_layout():
    seat = _piece("60000001", "1-seat module", 950, 950, 710)
    chaise = _piece("60000002", "chaise longue module, left", 950, 1600, 710)
    sub = {"60000001": {"type": "1-seat module", "qty": 2}, "60000002": {"type": "chaise longue module, left", "qty": 1}}
    assert ikea.plan_combination([seat, chaise], None, None, None, {}, sub, "3-seat sofa") is None
    assert ikea.plan_combination([seat, chaise], 2850, 1600, 710, {}, sub, "3-seat sofa")  # a published size checks it
    mattress = _piece("60000009", "Foam mattress", 2000, 1400, 120)
    frame = _piece("60000010", "Frame 2-seat sofa-bed", 1820, 930, 820)
    sub2 = {"60000009": {"type": "foam mattress", "qty": 1}, "60000010": {"type": "frame 2-seat sofa-bed", "qty": 1}}
    # the mattress is not a seat module; one piece is left, which is not a combination
    assert ikea.plan_combination([frame, mattress], 1820, 930, 820, {}, sub2, "2-seat sofa-bed") is None
