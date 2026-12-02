"""Fill the local IKEA database (ikea_db.py) from ikea.com. Run it on a machine IKEA answers (the Mac),
then deploy: the server reads the database and never needs IKEA.

Three steps, each resumable (what is already stored is skipped), all rate limited:

  urls     IKEA's public product sitemap for the market: every article and its page URL. ~1 request per
           10,000 products. Gives names to search by, nothing else.
  sweep    IKEA's search, 200 per request: size label, price, type, category. By default the furniture
           words below, plus (--series) one query per product line seen in the sitemap.
  details  The product pages themselves (about 1 MB each, one request each): measurements, loads,
           packages, materials, and the pieces of a combination. Only for products you name
           (--details sofa, --details 994.405.85): the full catalogue would be some 10 GB.

Be polite: the default pause between requests is 1 s for pages and 0.4 s for search.
"""
from __future__ import annotations

import json
import re
import time

from . import ikea, ikea_db
from .model_errors import DesignError

SITEMAP_INDEX = "https://www.ikea.com/sitemaps/sitemap.xml"

DEFAULT_SWEEP = (
    "sofa", "corner sofa", "armchair", "chaise longue", "footstool", "sofa bed", "bookcase", "shelving unit",
    "tv bench", "tv unit", "sideboard", "cabinet", "chest of drawers", "wardrobe", "desk", "dining table",
    "coffee table", "side table", "bench", "bed frame", "bedside table", "storage unit", "shoe cabinet",
    "kitchen island", "workbench", "trestle", "tabletop", "table leg", "cube", "drawer unit",
)


class Blocked(DesignError):
    pass


def _say(msg: str) -> None:
    print(msg, flush=True)


def sitemap_rows(cc: str | None = None, lang: str | None = None) -> list[tuple[str, str, bool]]:
    """(item_no, url, combination) for every product in the market's sitemap."""
    cc0, lang0 = ikea.market()
    cc, lang = (cc or cc0).upper(), (lang or lang0).lower()
    index = ikea._get(SITEMAP_INDEX, cache=False).decode("utf-8", "replace")
    files = [u for u in re.findall(r"<loc>([^<]+)</loc>", index) if re.search(rf"/prod-{lang}-{cc}_\d+\.xml$", u)]
    if not files:
        raise DesignError(f"no product sitemap for {lang}-{cc} in {SITEMAP_INDEX}")
    rows, seen = [], set()
    for f in files:
        xml = ikea._get(f, cache=False).decode("utf-8", "replace")
        for u in re.findall(r"<loc>([^<]+)</loc>", xml):
            m = re.search(rf"/{cc.lower()}/{lang}/p/.*?-(s?)(\d{{8}})/?$", u)
            if m and m.group(2) not in seen:
                seen.add(m.group(2))
                rows.append((m.group(2), u, m.group(1) == "s"))
    return rows


def sync_urls() -> int:
    rows = sitemap_rows()
    new = ikea_db.add_urls(rows)
    _say(f"sitemap: {len(rows)} products, {new} new")
    return new


def sweep(queries, delay: float = 0.4, size: int = 200, force: bool = False) -> int:
    """Search IKEA for each query and store every result. Returns how many queries ran."""
    ran, bad = 0, 0
    for q in queries:
        if not force and ikea_db.swept(q):
            continue
        try:
            hits = ikea.parse_search(json.loads(ikea._get(_search_url(q, size), cache=False)))
        except DesignError as e:
            bad += 1
            _say(f"  search {q!r}: {e}")
            if bad >= 3:
                raise Blocked("IKEA is refusing searches from this machine; run the sync from the Mac") from None
            continue
        bad = 0
        ikea_db.upsert_hits(hits)
        ikea_db.mark_swept(q, len(hits))
        ran += 1
        _say(f"  search {q!r}: {len(hits)}{' (capped; try narrower words)' if len(hits) >= size else ''}")
        time.sleep(delay)
    return ran


def _search_url(q: str, size: int) -> str:
    import urllib.parse
    cc, lang = ikea.market()
    return ikea.SEARCH.format(cc=cc, lang=lang) + "?" + urllib.parse.urlencode(
        {"q": q, "types": "PRODUCT", "size": size, "c": "sr", "v": "20240110"})


def sweep_series(delay: float = 0.4, limit: int | None = None) -> int:
    names = [n for n in ikea_db.series_names() if n and not ikea_db.swept(n)]
    if limit:
        names = names[:limit]
    _say(f"series sweep: {len(names)} product lines to ask IKEA about")
    return sweep(names, delay)


def fetch_pages(query: str = "", limit: int | None = 25, delay: float = 1.0, max_age_days: float | None = None) -> int:
    """Fetch and store the product page of products matching `query` that have none yet."""
    todo = ikea_db.missing_pages(query, limit, max_age_days=max_age_days)
    _say(f"pages: {len(todo)} to fetch for {query!r}" + (f" (limit {limit})" if limit else ""))
    done = bad = 0
    for h in todo:
        try:
            d = ikea.details(h["url"] if h.get("url") else h["item_no"], fresh=True)
        except DesignError as e:
            bad += 1
            _say(f"  {h['article']} {h['name']}: {e}")
            if "403" in str(e) or "429" in str(e) or bad >= 5:
                raise Blocked("IKEA is refusing product pages from this machine (a data-centre address?); "
                              "run the sync from the Mac") from None
            continue
        bad = 0
        done += 1
        n = len(d.get("parts") or [])
        _say(f"  {h['article']} {h['name']} {h['type'] or ''}".rstrip() + (f" (+{n} parts)" if n else "")
             + ("" if d.get("page_data") else " [no product data on page]"))
        time.sleep(delay)
    return done
