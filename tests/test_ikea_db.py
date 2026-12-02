"""The local IKEA database and the sync that fills it, offline (the network is faked)."""
import json
from pathlib import Path

import pytest

from woodpecker import catalog, ikea, ikea_db, ikea_sync, store
from woodpecker.model import DesignError

REPO = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
PIP_URL = "https://www.ikea.com/ee/en/p/kallax-shelving-unit-white-20275814/"

KIVIK_URL = "https://www.ikea.com/ee/en/p/kivik-4-seat-sofa-with-chaise-longue-tibbleby-beige-grey-s99440585/"
SITEMAP_INDEX = """<sitemapindex>
<sitemap><loc>https://www.ikea.com/sitemaps/prod-en-EE_1.xml</loc></sitemap>
<sitemap><loc>https://www.ikea.com/sitemaps/prod-et-EE_1.xml</loc></sitemap>
<sitemap><loc>https://www.ikea.com/sitemaps/prod-en-DE_1.xml</loc></sitemap></sitemapindex>"""
SITEMAP_EE = """<urlset>
<url><loc>https://www.ikea.com/ee/en/p/kallax-shelving-unit-white-20275814/</loc></url>
<url><loc>https://www.ikea.com/ee/en/p/kivik-4-seat-sofa-with-chaise-longue-tibbleby-beige-grey-s99440585/</loc></url>
<url><loc>https://www.ikea.com/ee/en/p/kallax-shelving-unit-white-20275814/</loc></url>
<url><loc>https://www.ikea.com/ee/et/p/kallax-riiul-valge-20275814/</loc></url></urlset>"""


@pytest.fixture()
def home(tmp_path, monkeypatch):
    import shutil
    shutil.copytree(REPO / "catalog", tmp_path / "catalog")
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(store, "DESIGNS", tmp_path / "designs")
    monkeypatch.setattr(store, "STATE", tmp_path / ".woodpecker")
    return tmp_path


def fake_net(monkeypatch, calls=None, block_pages=False):
    def fake_get(url, cache=True):
        if calls is not None:
            calls.append(url)
        if url == ikea_sync.SITEMAP_INDEX:
            return SITEMAP_INDEX.encode()
        if url.endswith("prod-en-EE_1.xml"):
            return SITEMAP_EE.encode()
        if "search-result-page" in url:
            return (FIX / "ikea_search.json").read_bytes()
        if url.endswith("/products/814/20275814.json"):
            return json.dumps({"pipUrl": PIP_URL}).encode()
        if url == KIVIK_URL:  # IKEA's combination pages sometimes embed another product's data
            return (FIX / "ikea_pip_kallax_202.758.14.html").read_bytes()
        if url == PIP_URL:
            if block_pages:
                raise DesignError(f"IKEA returned 403 for {url}")
            return (FIX / "ikea_pip_kallax_202.758.14.html").read_bytes()
        raise DesignError(f"IKEA returned 404 for {url}")
    monkeypatch.setattr(ikea, "_get", fake_get)


def test_sitemap_rows_only_this_market_and_language(monkeypatch):
    fake_net(monkeypatch)
    rows = ikea_sync.sitemap_rows()
    assert [(n, comb) for n, _, comb in rows] == [("20275814", False), ("99440585", True)]  # no duplicates, no /et/


def test_sitemap_rows_are_searchable_by_series_and_article(monkeypatch):
    fake_net(monkeypatch)
    assert ikea_sync.sync_urls() == 2 and ikea_sync.sync_urls() == 0  # second run adds nothing
    hit = ikea_db.search("kivik sofa")[0]
    assert hit["item_no"] == "99440585" and hit["name"] == "KIVIK" and hit["combination"]
    assert ikea_db.search("994.405.85")[0]["item_no"] == "99440585"
    assert ikea_db.search("99440585")[0]["item_no"] == "99440585"
    assert ikea_db.search("kivik bookcase") == []


def test_search_answers_from_the_database_without_ikea(home, monkeypatch):
    fake_net(monkeypatch)
    ikea.search("kallax")  # live once: stored
    calls = []
    fake_net(monkeypatch, calls)
    hits = ikea.search("kallax")
    assert hits and hits[0]["price"] and calls == []  # no request at all
    assert hits[0]["in_catalog"] is None or isinstance(hits[0]["in_catalog"], str)


def test_sitemap_only_rows_do_not_hide_a_live_answer(home, monkeypatch):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()  # rows with no price or size
    calls = []
    fake_net(monkeypatch, calls)
    hits = ikea.search("kallax")
    assert any("search-result-page" in c for c in calls)  # asked IKEA, because the database only knew URLs
    assert any(h["price"] for h in hits)


def test_search_falls_back_to_sitemap_rows_when_ikea_is_down(home, monkeypatch):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()

    def down(url, cache=True):
        raise DesignError("could not reach IKEA")
    monkeypatch.setattr(ikea, "_get", down)
    assert ikea.search("kivik")[0]["item_no"] == "99440585"
    with pytest.raises(DesignError, match="woodpecker ikea sync"):
        ikea.search("nonexistent thing")


def test_page_is_stored_then_served_without_ikea(home, monkeypatch):
    fake_net(monkeypatch)
    d = ikea.details("202.758.14")
    assert ikea_db.get_details("20275814")["measurements"] == d["measurements"]
    calls = []
    fake_net(monkeypatch, calls, block_pages=True)  # the server's situation: pages refused
    again = ikea.details("202.758.14")
    assert again["measurements"]["Width"] == 765 and calls == []


def test_import_works_for_a_blocked_server_once_the_page_is_stored(home, monkeypatch):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()
    ikea_sync.fetch_pages("kallax", limit=5, delay=0)
    fake_net(monkeypatch, block_pages=True)
    item = catalog.get(ikea.import_product("202.758.14")["id"])
    assert item["size"] == [765.0, 390.0, 765.0] or item["size"][0] == 765.0
    assert not any("refused the product page" in a for a in item["assumed"])  # real page data, not the fallback


def test_pages_that_are_not_about_the_product_are_never_served(home, monkeypatch):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()
    ikea_sync.fetch_pages("kivik", limit=5, delay=0)  # the fixture page embeds a different product
    assert ikea_db.get_details("99440585") is None
    assert ikea_db.missing_pages("kivik") == []  # but sync does not keep retrying it


def test_sync_stops_when_ikea_refuses_pages(home, monkeypatch):
    fake_net(monkeypatch, block_pages=True)
    ikea_sync.sync_urls()
    with pytest.raises(ikea_sync.Blocked):
        ikea_sync.fetch_pages("kallax", limit=5, delay=0)


def test_sweep_is_resumable(home, monkeypatch):
    calls = []
    fake_net(monkeypatch, calls)
    assert ikea_sync.sweep(["kallax", "billy"], delay=0) == 2
    assert ikea_sync.sweep(["kallax", "billy"], delay=0) == 0  # already done
    assert ikea_sync.sweep(["kallax"], delay=0, force=True) == 1
    assert sum("search-result-page" in c for c in calls) == 3


def test_markets_do_not_mix(home, monkeypatch):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()
    monkeypatch.setenv("WOODPECKER_IKEA_COUNTRY", "fi")
    assert ikea_db.search("kivik") == []


def test_export_is_a_working_copy(home, monkeypatch, tmp_path):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()
    ikea.details("202.758.14")
    out = ikea_db.export(tmp_path / "out" / "copy.sqlite")
    monkeypatch.setenv("WOODPECKER_IKEA_DB", str(out))
    assert ikea_db.search("kivik")[0]["item_no"] == "99440585"
    assert ikea_db.get_details("20275814")["name"] == "KALLAX"
    assert ikea_db.stats()["pages"] == {"ee/en": 1}


def test_combination_pages_from_an_older_parser_are_fetched_again(home, monkeypatch):
    fake_net(monkeypatch)
    ikea_sync.sync_urls()
    old = {"item_no": "99440585", "article": "994.405.85", "page_data": True, "subproducts": ["00519361"]}
    ikea_db.put_details(old)
    con = ikea_db.connect()
    with con:
        con.execute("UPDATE pages SET v = 1")
    con.close()
    assert [h["item_no"] for h in ikea_db.missing_pages("kivik")] == ["99440585"]
    ikea_db.put_details(old)  # stored by the current parser
    assert ikea_db.missing_pages("kivik") == []
    plain = {"item_no": "20275814", "article": "202.758.14", "page_data": True}
    ikea_db.put_details(plain)
    con = ikea_db.connect()
    with con:
        con.execute("UPDATE pages SET v = 1 WHERE item_no = '20275814'")
    con.close()
    assert ikea_db.missing_pages("kallax") == []  # a page with no pieces list has nothing new to learn
