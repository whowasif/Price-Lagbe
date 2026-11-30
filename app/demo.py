"""Load local fixture shops and catalog for the demo run (RULES v9.2)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from app.models import (
    ROLE_DISCOVERY,
    ROLE_PRICE_PEER,
    IdentityReview,
    Listing,
    NewProductResult,
    PriceChange,
    Product,
    ProductSourceLink,
    Source,
    SourceCategory,
)
from app.pipeline import run_sync
from app.scraper import Fetcher

FIXTURES = Path(__file__).resolve().parent / "fixtures"

PEER_SELECTORS_A = {
    "sel_card": ".product-card",
    "sel_title": ".product-title",
    "sel_price": ".product-price",
    "sel_link": ".product-link",
    "sel_image": ".product-image",
    "sel_code": ".product-code",
    "sel_mpn": ".product-mpn",
    "sel_stock": ".product-stock",
    "sel_cpu": ".product-cpu",
    "sel_ram": ".product-ram",
    "sel_storage": ".product-storage",
    "sel_specs": ".product-specs",
}

PEER_SELECTORS_B = {
    "sel_card": ".item",
    "sel_title": ".title",
    "sel_price": ".price",
    "sel_link": ".link",
    "sel_image": ".img",
    "sel_code": ".code",
    "sel_mpn": ".mpn",
    "sel_stock": ".stock",
    "sel_cpu": ".cpu",
    "sel_ram": ".ram",
    "sel_storage": ".storage",
    "sel_specs": ".specs",
}


def _file_fetcher(base_url: str) -> Fetcher:
    def fetch(url: str) -> str:
        if "/demo/" in url:
            rel = url.split("/demo/", 1)[1]
            file_path = FIXTURES / rel
        else:
            file_path = FIXTURES / url.lstrip("/")
        if not file_path.exists():
            raise FileNotFoundError(f"fixture not found for {url} -> {file_path}")
        return file_path.read_text(encoding="utf-8")

    return fetch


def configure_demo_sources(db: Session, base_url: str) -> None:
    base = base_url.rstrip("/")
    configs = [
        ("a", "Demo StarTech", ROLE_PRICE_PEER, "en", f"{base}/demo/shop_a/electronics.html", PEER_SELECTORS_A),
        ("b", "Demo Ryans", ROLE_PRICE_PEER, "eu", f"{base}/demo/shop_b/electronics.html", PEER_SELECTORS_B),
        ("c", "Demo Global Brand", ROLE_DISCOVERY, "en", f"{base}/demo/shop_c/electronics.html", PEER_SELECTORS_A),
        ("d", "Demo Smart", ROLE_DISCOVERY, "en", f"{base}/demo/shop_d/electronics.html", PEER_SELECTORS_A),
    ]
    for slot, name, role, fmt, url, sels in configs:
        src = db.query(Source).filter_by(slot=slot).one()
        src.name = name
        src.role = role
        src.enabled = True
        src.currency = "BDT"
        src.number_format = fmt
        src.delay_ms = 0
        src.page_limit = 1
        for k, v in sels.items():
            setattr(src, k, v)
        src.sel_next_page = ""
        db.query(SourceCategory).filter_by(source_id=src.id).delete()
        db.add(
            SourceCategory(
                source_id=src.id,
                name="Electronics",
                category_url=url,
                search_url="",
            )
        )
    db.commit()


def seed_demo_catalog(db: Session, base_url: str = "http://127.0.0.1:8741") -> None:
    src_a = db.query(Source).filter_by(slot="a").one()
    src_b = db.query(Source).filter_by(slot="b").one()
    base = base_url.rstrip("/")

    db.query(ProductSourceLink).delete()
    db.query(PriceChange).delete()
    db.query(NewProductResult).delete()
    db.query(IdentityReview).delete()
    db.query(Listing).delete()
    db.query(Product).delete()
    db.commit()

    catalog = [
        (
            "USB-C Hub 7-in-1",
            "SKU-HUB7",
            "MPN-HUB7",
            "hub|na|na",
            150000,
            100000,
            f"{base}/demo/shop_a/products/usb-hub.html",
            f"{base}/demo/shop_b/products/usb-hub.html",
        ),
        (
            "Wireless Mouse Pro",
            "SKU-MOUSE",
            "MPN-MOUSE",
            "na|na|na",
            100000,
            60000,
            f"{base}/demo/shop_a/products/wireless-mouse.html",
            f"{base}/demo/shop_b/products/wireless-mouse.html",
        ),
        (
            "Mechanical Keyboard RGB",
            "SKU-KB-RGB",
            "MPN-KB-RGB",
            "na|na|na",
            350000,
            250000,
            f"{base}/demo/shop_a/products/keyboard.html",
            f"{base}/demo/shop_b/products/keyboard.html",
        ),
        (
            "1080p Webcam",
            "SKU-CAM1080",
            "MPN-CAM1080",
            "na|na|na",
            220000,
            150000,
            f"{base}/demo/shop_a/products/webcam.html",
            f"{base}/demo/shop_b/products/webcam.html",
        ),
        (
            "Noise Cancelling Headphones",
            "SKU-HEADPHONES",
            "MPN-HEADPHONES",
            "",
            500000,
            350000,
            "",
            "",
        ),
    ]

    for name, code, mpn, cfg, price, cost, url_a, url_b in catalog:
        p = Product(
            name=name,
            product_code=code,
            mpn=mpn,
            config_key=cfg,
            price_minor=price,
            cost_minor=cost,
            currency="BDT",
            category="Electronics",
            paused=False,
            in_stock=True,
            external_id=f"ext-{code}",
        )
        db.add(p)
        db.flush()
        if url_a:
            db.add(ProductSourceLink(product_id=p.id, source_id=src_a.id, url=url_a))
        if url_b:
            db.add(ProductSourceLink(product_id=p.id, source_id=src_b.id, url=url_b))
    db.commit()


def load_demo_and_run(db: Session, base_url: str) -> object:
    configure_demo_sources(db, base_url)
    seed_demo_catalog(db, base_url=base_url)
    fetcher = _file_fetcher(base_url)
    return run_sync(db, is_demo=True, fetcher=fetcher, check_robots=False)
