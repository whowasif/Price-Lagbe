"""Test setup: temporary SQLite database, fake website API and fake StarTech pages."""

from __future__ import annotations

import io
import os

import pytest
from PIL import Image

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ.setdefault("STORE_API_TOKEN", "test-token")
import tempfile  # noqa: E402

os.environ["PRICE_LAGBE_LOG_DIR"] = tempfile.mkdtemp(prefix="pl-test-logs-")
os.environ["PRICE_LAGBE_DATA_DIR"] = tempfile.mkdtemp(prefix="pl-test-data-")


# ---------------------------------------------------------------------------
# Fake StarTech
# ---------------------------------------------------------------------------


def card(code, name, price=None, old=None, stock="", highlights=()):
    slug = name.lower().replace(" ", "-").replace('"', "")
    if price is None:
        price_html = "<span>Out Of Stock</span>"
    elif old:
        price_html = f'<span class="price-new">{price:,}৳</span> <span class="price-old">{old:,}৳</span>'
    else:
        price_html = f"<span>{price:,}৳</span>"
    stock_html = f'<span class="st-btn stock-status">{stock}</span>' if stock else ""
    lis = "".join(f"<li>{h}</li>" for h in highlights)
    return f"""
<div class="p-item"><div class="p-item-inner">
  <div class="p-item-img"><a href="https://www.startech.com.bd/{slug}"><img src="https://www.startech.com.bd/image/cache/{slug}-228x228.webp"></a></div>
  <div class="p-item-details">
    <h4 class="p-item-name"><a href="https://www.startech.com.bd/{slug}">{name}</a></h4>
    <div class="short-description"><ul>{lis}</ul></div>
    <div class="p-item-price">{price_html}</div>
    <div class="actions">{stock_html}<span class="btn-add-cart" onclick="cart.add('{code}', '1');">Buy Now</span></div>
  </div></div></div>"""


def category_page(cards, next_url=None):
    nav = f'<ul class="pagination"><li><a href="{next_url}">NEXT</a></li></ul>' if next_url else ""
    return "<html><body>" + "".join(cards) + nav + "</body></html>"


def product_page(name, brand, specs, images, price=1000):
    rows = "".join(f'<tr><td class="name">{k}</td><td class="value">{v}</td></tr>' for k, v in specs.items())
    imgs = "".join(f'<a href="{u}"><img src="{u}"></a>' for u in images)
    return f"""<html><head>
<meta property="product:brand" content="{brand}">
<meta property="product:price:amount" content="{price}.0000">
<meta property="product:availability" content="In Stock">
</head><body><h1 class="product-name">{name}</h1>
<div class="product-images"><div class="product-img-holder">{imgs}</div></div>
<section id="specification"><table class="data-table"><tbody>{rows}</tbody></table></section>
</body></html>"""


class FakeWeb:
    """URL -> HTML / image bytes."""

    def __init__(self):
        self.pages: dict[str, str] = {}
        self.images: dict[str, bytes] = {}
        self.fetched: list[str] = []

    def fetch(self, url: str) -> str:
        self.fetched.append(url)
        if url in self.pages:
            return self.pages[url]
        base = url.split("?")[0]
        if base in self.pages:
            return self.pages[base]
        raise RuntimeError(f"404 {url}")

    def download(self, url: str) -> bytes:
        if url in self.images:
            return self.images[url]
        raise RuntimeError(f"404 {url}")


def png_bytes(color=(200, 30, 30), size=(1600, 1200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Fake website (same rules as MIS Frontend lib/server/store-api.js)
# ---------------------------------------------------------------------------


class FakeApi:
    def __init__(self):
        self.products_db: dict[int, dict] = {}
        self.links: dict[tuple[str, str], int] = {}
        self.cats = [
            {"id": 1, "parent_id": None, "name": "Desktop", "display_order": 1},
            {"id": 18, "parent_id": 1, "name": "Gaming PC", "display_order": 2},
            {"id": 22, "parent_id": 1, "name": "Portable Mini PC", "display_order": 3},
            {"id": 3, "parent_id": None, "name": "Component", "display_order": 2},
            {"id": 36, "parent_id": 3, "name": "Graphics Card", "display_order": 1},
            {"id": 99, "parent_id": 3, "name": "No Page Category", "display_order": 9},
        ]
        self.calls: list[tuple] = []
        self.next_id = 100
        self.fail_on: set[str] = set()
        self.token = "test-token"
        self.base_url = "http://fake"

    def add(self, name, price, category_id, *, brand="", model="", in_stock=True, specs=None, photos=None, link=None):
        pid = self.next_id
        self.next_id += 1
        self.products_db[pid] = {
            "id": pid, "name": name, "brand": brand, "model": model, "mpn": "", "price": price,
            "regular_price": price, "in_stock": in_stock, "stock_qty": 1 if in_stock else 0,
            "category_id": category_id, "thumbnail_1": (photos or [""])[0], "specifications": specs or {},
            "photos": photos or [], "is_active": True,
        }
        if link:
            self.links[("startech", link)] = pid
        return pid

    def _sources(self, pid):
        return [{"shop": s, "code": c} for (s, c), p in self.links.items() if p == pid]

    def close(self):
        pass

    def categories(self):
        return list(self.cats)

    def products(self, category_ids=None, *, full=False):
        out = []
        for p in self.products_db.values():
            if category_ids and p["category_id"] not in category_ids:
                continue
            row = {k: v for k, v in p.items() if full or k not in ("specifications", "photos")}
            row["sources"] = self._sources(p["id"])
            out.append(row)
        return out

    def _check(self, op):
        self.calls.append((op,))
        if op in self.fail_on:
            from app.mis_api import MisApiError

            raise MisApiError("The website had an error (boom).", 500)

    def set_price(self, pid, price):
        self._check("price")
        self.products_db[pid]["price"] = price
        return {"id": pid}

    def set_stock(self, pid, in_stock):
        self._check("stock")
        self.products_db[pid]["in_stock"] = in_stock
        return {"id": pid}

    def set_status(self, pid, status):
        self._check("stock")
        self.products_db[pid]["stock_status"] = status
        self.products_db[pid]["in_stock"] = status == "in_stock"
        return {"id": pid, "stock_status": status}

    def link(self, pid, shop, code, url=""):
        self._check("link")
        from app.mis_api import MisApiError

        other = self.links.get((shop, code))
        if other and other != pid:
            raise MisApiError("already linked", 409, {"existing_id": other})
        for key in [k for k, v in self.links.items() if v == pid and k[0] == shop]:
            del self.links[key]
        self.links[(shop, code)] = pid
        return {"id": pid, "linked": True}

    def update_content(self, pid, body):
        self._check("content")
        p = self.products_db[pid]
        if "brand" in body:
            p["brand"] = body["brand"]
        if "specs" in body:
            p["specifications"] = body["specs"]
        if "images" in body:
            p["photos"] = [f"/uploads/admin/pl-{i}.webp" for i, _ in enumerate(body["images"])]
            p["thumbnail_1"] = p["photos"][0]
        p["last_content"] = body
        return {"id": pid, "updated": True}

    def create_product(self, body):
        self._check("create")
        src = body["source"]
        key = (src["shop"], src["code"])
        if key in self.links:
            return {"id": self.links[key], "created": False, "matched": "source"}
        for p in self.products_db.values():
            if p["name"].strip().lower() == body["name"].strip().lower():
                return {"id": p["id"], "created": False, "matched": "name"}
        if not body.get("images"):
            from app.mis_api import MisApiError

            raise MisApiError("At least one product photo is required", 400)
        pid = self.add(body["name"], body["price"], body["category_id"], brand=body.get("brand", ""),
                       in_stock=body.get("stock_status", "in_stock") == "in_stock",
                       specs=body.get("specs"), photos=["/uploads/admin/pl-x.webp"] * len(body["images"]))
        self.products_db[pid]["created_body"] = body
        self.links[key] = pid
        return {"id": pid, "created": True, "images": len(body["images"])}


@pytest.fixture()
def env(monkeypatch):
    """App wired to a fresh SQLite DB, FakeApi and FakeWeb. Jobs run inline."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app import db as dbmod
    from app.db import Base

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    monkeypatch.setattr(dbmod, "engine", engine)
    monkeypatch.setattr(dbmod, "SessionLocal", sessionmaker(bind=engine, autoflush=False, autocommit=False))
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    from fastapi.testclient import TestClient

    from app import jobs, main

    api = FakeApi()
    web = FakeWeb()

    def make_tools(db):
        return jobs.Tools(api=api, fetch=web.fetch, download=web.download, delay_s=0, sleep=lambda s: None)

    def get_db():
        s = dbmod.SessionLocal()
        try:
            yield s
        finally:
            s.close()

    main.app.dependency_overrides[main.get_db] = get_db
    monkeypatch.setattr(main.app.state, "make_tools", make_tools, raising=False)
    monkeypatch.setattr(main.app.state, "run_inline", True, raising=False)
    jobs._ACTIVE["job_id"] = None

    class Env:
        pass

    e = Env()
    e.api, e.web, e.session, e.main = api, web, dbmod.SessionLocal, main

    def set_pages(mapping):
        from app.settings_store import set_setting

        s = dbmod.SessionLocal()
        set_setting(s, "shop_pages", {"startech": {str(k): v for k, v in mapping.items()}})
        s.close()

    e.set_pages = set_pages
    with TestClient(main.app, follow_redirects=True) as client:
        e.client = client
        yield e
    main.app.dependency_overrides.clear()
    jobs._ACTIVE["job_id"] = None
