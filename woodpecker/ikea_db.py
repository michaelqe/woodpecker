"""Local copy of IKEA's product data, so nothing depends on IKEA answering the server.

IKEA refuses product pages to data-centre addresses (the droplet). The copy is filled from a
machine IKEA does answer (the Mac: `woodpecker ikea sync`), and every live fetch is written
through, then the file is shipped to the server by deploy/deploy.sh. One SQLite file, stdlib only:

- products: one row per article and market: name, type, size label, price, url, category.
            Rows come from IKEA's sitemap (url only) and its search (everything else).
- pages:    the parsed product page (`ikea.details()` output, with the pieces of a combination)
            as JSON. Importing a product into the catalog reads this, not ikea.com.

Location: $WOODPECKER_IKEA_DB, else <state dir>/ikea.sqlite.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sqlite3
from pathlib import Path

PARSER_VERSION = 2  # 2: sub_info (piece types and quantities) for combinations

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
  item_no TEXT NOT NULL, market TEXT NOT NULL,
  article TEXT, name TEXT, type TEXT, variant TEXT, size_text TEXT, size_mm TEXT,
  price REAL, currency TEXT, url TEXT, image TEXT, category TEXT, combination INTEGER DEFAULT 0,
  haystack TEXT NOT NULL DEFAULT '', from_search INTEGER NOT NULL DEFAULT 0, seen TEXT,
  PRIMARY KEY (item_no, market)
);
CREATE TABLE IF NOT EXISTS pages (
  item_no TEXT NOT NULL, market TEXT NOT NULL, details TEXT NOT NULL, fetched TEXT NOT NULL,
  ok INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (item_no, market)
);
CREATE TABLE IF NOT EXISTS sweeps (
  q TEXT NOT NULL, market TEXT NOT NULL, at TEXT NOT NULL, found INTEGER NOT NULL,
  PRIMARY KEY (q, market)
);
CREATE INDEX IF NOT EXISTS products_market ON products(market);
"""


def path() -> Path:
    env = os.environ.get("WOODPECKER_IKEA_DB")
    if env:
        return Path(env)
    from . import store  # late import: store owns the state dir (tests repoint it)
    return store.STATE / "ikea.sqlite"


def connect(p: Path | None = None) -> sqlite3.Connection:
    p = p or path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=20)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    if "v" not in {r[1] for r in con.execute("PRAGMA table_info(pages)")}:
        con.execute("ALTER TABLE pages ADD COLUMN v INTEGER NOT NULL DEFAULT 1")
        con.commit()
    return con


def _market() -> str:
    from . import ikea
    cc, lang = ikea.market()
    return f"{cc}/{lang}"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hay(*parts) -> str:
    return re.sub(r"[^a-z0-9.]+", " ", " ".join(str(p) for p in parts if p).lower()).strip()


# ---------------------------------------------------------------- products

def upsert_hits(hits: list[dict], market: str | None = None) -> int:
    """Rows from ikea.parse_search() (full facts). Replaces the sitemap-only row for the article."""
    market = market or _market()
    con = connect()
    with con:
        for h in hits:
            price = h.get("price") or {}
            con.execute(
                "INSERT OR REPLACE INTO products (item_no, market, article, name, type, variant, size_text, size_mm,"
                " price, currency, url, image, category, combination, haystack, from_search, seen)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)",
                (h["item_no"], market, h.get("article"), h.get("name"), h.get("type"), h.get("variant"),
                 h.get("size_text"), json.dumps(h["size_mm"]) if h.get("size_mm") else None,
                 price.get("amount"), price.get("currency"), h.get("url"), h.get("image"), h.get("category"),
                 1 if h.get("combination") else 0,
                 _hay(h.get("name"), h.get("type"), h.get("variant"), h.get("article"), h.get("item_no"),
                      h.get("category")), _now()))
    con.close()
    return len(hits)


def add_urls(rows: list[tuple[str, str, bool]], market: str | None = None) -> int:
    """Sitemap rows (item_no, url, combination). Never overwrites a row that search filled in.
    The name is the series (first word of the URL), the rest of the URL is kept as searchable text."""
    market = market or _market()
    con = connect()
    new = 0
    with con:
        for item_no, url, comb in rows:
            slug = re.sub(r"-s?\d{8}/?$", "", url.rstrip("/").rsplit("/", 1)[-1])
            article = f"{item_no[:3]}.{item_no[3:6]}.{item_no[6:]}"
            words = slug.split("-")
            name = words[0].upper() if words else ""
            kind = " ".join(words[1:])
            cur = con.execute(
                "INSERT OR IGNORE INTO products (item_no, market, article, name, type, url, combination, haystack,"
                " from_search, seen) VALUES (?,?,?,?,?,?,?,?,0,?)",
                (item_no, market, article, name, kind, url,
                 1 if comb else 0, _hay(slug, article, item_no), _now()))
            new += cur.rowcount
    con.close()
    return new


def search(q: str, size: int = 24, market: str | None = None) -> list[dict]:
    """Products whose name/type/variant/article/category contain every word of q. Rows IKEA's search
    described (size, price) come before sitemap-only rows; series-name matches come first."""
    terms = [t for t in re.split(r"[^a-z0-9.]+", q.lower()) if t]
    if not terms:
        return []
    market = market or _market()
    where = " AND ".join("haystack LIKE ?" for _ in terms)
    args = [market] + [f"%{t}%" for t in terms]
    con = connect()
    rows = con.execute(
        f"SELECT * FROM products WHERE market = ? AND {where} "
        "ORDER BY (lower(name) = ?) DESC, from_search DESC, (size_mm IS NOT NULL) DESC, name, type LIMIT ?",
        args + [terms[0], size]).fetchall()
    con.close()
    return [_hit(r) for r in rows]


def _hit(r: sqlite3.Row) -> dict:
    price = {"amount": r["price"], "currency": r["currency"] or "EUR"} if r["price"] is not None else None
    return {
        "item_no": r["item_no"], "article": r["article"], "combination": bool(r["combination"]),
        "name": r["name"], "type": r["type"], "variant": r["variant"], "size_text": r["size_text"],
        "size_mm": json.loads(r["size_mm"]) if r["size_mm"] else None, "price": price,
        "url": r["url"], "image": r["image"], "category": r["category"],
    }


def get_product(item_no: str, market: str | None = None) -> dict | None:
    con = connect()
    r = con.execute("SELECT * FROM products WHERE item_no = ? AND market = ?", (item_no, market or _market())).fetchone()
    con.close()
    return _hit(r) if r else None


# ---------------------------------------------------------------- pages

def put_details(d: dict, market: str | None = None) -> None:
    """Store a parsed product page. A page with no product data for this article (covers, pages that
    embed another product) is kept as a miss (ok = 0): never served, but not fetched again by sync."""
    con = connect()
    with con:
        con.execute("INSERT OR REPLACE INTO pages (item_no, market, details, fetched, ok, v) VALUES (?,?,?,?,?,?)",
                    (d["item_no"], market or _market(), json.dumps(d, ensure_ascii=False), _now(),
                     1 if d.get("page_data") else 0, PARSER_VERSION))
    con.close()


def get_details(item_no: str, max_age_days: float | None = None, market: str | None = None) -> dict | None:
    con = connect()
    r = con.execute("SELECT details, fetched FROM pages WHERE item_no = ? AND market = ? AND ok = 1",
                    (item_no, market or _market())).fetchone()
    con.close()
    if not r:
        return None
    if max_age_days is not None:
        age = _dt.datetime.now(_dt.timezone.utc) - _dt.datetime.strptime(
            r["fetched"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
        if age.total_seconds() > max_age_days * 86400:
            return None
    return json.loads(r["details"])


def missing_pages(q: str = "", limit: int | None = None, market: str | None = None,
                  max_age_days: float | None = None) -> list[dict]:
    """Products matching q (all words) that have no stored page (or one older than max_age_days)."""
    terms = [t for t in re.split(r"[^a-z0-9.]+", q.lower()) if t]
    market = market or _market()
    where = "".join(" AND p.haystack LIKE ?" for _ in terms)
    cutoff = ((_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=max_age_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
              if max_age_days is not None else None)
    con = connect()
    # One product per (series, type) first (its colour variants share the geometry), then the rest.
    rows = con.execute(
        "SELECT * FROM (SELECT p.*, (g.item_no IS NOT NULL) AS stale, ROW_NUMBER() OVER (PARTITION BY p.name, p.type ORDER BY p.from_search DESC, p.item_no) AS rk "
        "FROM products p LEFT JOIN pages g ON g.item_no = p.item_no AND g.market = p.market "
        f"WHERE p.market = ?{where} AND p.url IS NOT NULL AND (g.item_no IS NULL"
        # pages stored by an older parser are fetched again if they are combinations (the part that changed)
        f" OR (g.v < {PARSER_VERSION} AND g.details LIKE '%\"subproducts\"%')"
        + (" OR g.fetched < ?" if cutoff else "") + ")) ORDER BY stale DESC, rk, from_search DESC, name, item_no"
        + (" LIMIT ?" if limit else ""),
        [market] + [f"%{t}%" for t in terms] + ([cutoff] if cutoff else []) + ([limit] if limit else [])).fetchall()
    con.close()
    return [_hit(r) for r in rows]


# ---------------------------------------------------------------- housekeeping

def swept(q: str, market: str | None = None) -> bool:
    con = connect()
    r = con.execute("SELECT 1 FROM sweeps WHERE q = ? AND market = ?", (q.lower(), market or _market())).fetchone()
    con.close()
    return r is not None


def mark_swept(q: str, found: int, market: str | None = None) -> None:
    con = connect()
    with con:
        con.execute("INSERT OR REPLACE INTO sweeps (q, market, at, found) VALUES (?,?,?,?)",
                    (q.lower(), market or _market(), _now(), found))
    con.close()


def series_names(market: str | None = None) -> list[str]:
    """Distinct product-line names (KIVIK, KALLAX, ...) seen so far."""
    con = connect()
    rows = con.execute("SELECT DISTINCT name FROM products WHERE market = ? AND name != '' ORDER BY name",
                       (market or _market(),)).fetchall()
    con.close()
    return [r[0] for r in rows]


def stats() -> dict:
    con = connect()
    out = {"path": str(path()), "market": _market()}
    for market, n, with_size, with_price in con.execute(
            "SELECT market, count(*), sum(size_mm IS NOT NULL), sum(price IS NOT NULL) FROM products GROUP BY market"):
        out.setdefault("markets", {})[market] = {"products": n, "with_size_label": with_size, "with_price": with_price}
    out["pages"] = {m: n for m, n in con.execute("SELECT market, count(*) FROM pages WHERE ok = 1 GROUP BY market")}
    out["sweeps"] = {m: n for m, n in con.execute("SELECT market, count(*) FROM sweeps GROUP BY market")}
    con.close()
    return out


def export(dest: Path) -> Path:
    """A consistent copy of the database (safe while the server is writing), for shipping."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    src = connect()
    out = sqlite3.connect(dest)
    src.backup(out)
    out.execute("VACUUM")
    out.close()
    src.close()
    return dest
