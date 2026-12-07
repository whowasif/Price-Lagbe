"""Read StarTech (startech.com.bd) public category and product pages.

Category pages give, per product: StarTech's own product code, name, link, image,
price (sale price when discounted) and stock. Product pages give the brand, every
photo and the full specification table.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

SHOP = "startech"
SHOP_NAME = "StarTech"
HOST = "www.startech.com.bd"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 PriceLagbe/2.0"
)
PAGE_SIZE = 90  # StarTech allows up to 90 products per category page
MAX_PAGES = 40

Fetch = Callable[[str], str]

# Availability, as StarTech shows it on its cards and product pages.
IN_STOCK = "in_stock"
OUT_OF_STOCK = "out_of_stock"
UPCOMING = "upcoming"
PRE_ORDER = "pre_order"
CONTACT = "contact_for_price"
STATUSES = (IN_STOCK, OUT_OF_STOCK, UPCOMING, PRE_ORDER, CONTACT)
STATUS_LABELS = {
    IN_STOCK: "In stock",
    OUT_OF_STOCK: "Out of stock",
    UPCOMING: "Upcoming",
    PRE_ORDER: "Pre-order",
    CONTACT: "Contact for price",
}


def status_from_text(text: str, has_price: bool) -> str:
    t = (text or "").lower()
    if re.search(r"out\s*of\s*stock|discontinued|stock\s*out", t):
        return OUT_OF_STOCK
    if re.search(r"up\s*-?\s*coming|tba|coming\s*soon", t):
        return UPCOMING
    if re.search(r"pre\s*-?\s*order|pre\s*-?\s*book", t):
        return PRE_ORDER
    if re.search(r"call\s*for\s*price|contact\s*for\s*price|request\s*price", t):
        return CONTACT
    return IN_STOCK if has_price else OUT_OF_STOCK


_OOS = re.compile(r"out\s*of\s*stock|up\s*coming|discontinued|call\s*for\s*price|tba|pre\s*order", re.I)
_CODE = re.compile(r"\.add\(\s*'(\d+)'")
_COMPETITOR = re.compile(r"star\s*tech|startech|ryans|buy\s+from|order\s+online", re.I)


@dataclass
class Listing:
    code: str
    name: str
    url: str
    image: str
    price: int | None  # taka; None when the shop shows no price
    regular_price: int | None
    in_stock: bool
    highlights: list[str] = field(default_factory=list)
    status: str = ""  # one of STATUSES


@dataclass
class Detail:
    name: str = ""
    brand: str = ""
    code: str = ""
    model: str = ""
    mpn: str = ""
    price: int | None = None
    regular_price: int | None = None
    in_stock: bool | None = None
    status: str = ""
    images: list[str] = field(default_factory=list)
    specs: dict[str, str] = field(default_factory=dict)  # label -> value, in page order


def http_fetch(url: str, timeout: float = 30.0) -> str:
    with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text


def is_startech_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in {HOST, "startech.com.bd"}


def parse_taka(text: str | None) -> int | None:
    if not text:
        return None
    digits = re.sub(r"[^\d.]", "", text.replace(",", ""))
    if not digits:
        return None
    try:
        value = int(round(float(digits)))
    except ValueError:
        return None
    return value if value > 0 else None


def _with_query(url: str, **params) -> str:
    parts = urlparse(url)
    query = dict(parse_qsl(parts.query))
    query.update({k: str(v) for k, v in params.items()})
    return urlunparse(parts._replace(query=urlencode(query)))


def clean_url(url: str) -> str:
    """Product URL without query/fragment, used as a stable link."""
    parts = urlparse(url.strip())
    return urlunparse(parts._replace(path=parts.path.strip(), query="", fragment="")).rstrip("/")


def parse_category_page(html: str, page_url: str) -> tuple[list[Listing], str | None]:
    soup = BeautifulSoup(html or "", "lxml")
    out: list[Listing] = []
    for card in soup.select(".p-item"):
        link = card.select_one(".p-item-name a")
        if not link or not link.get("href"):
            continue
        name = link.get_text(" ", strip=True)
        url = clean_url(urljoin(page_url, link["href"].strip()))
        onclick = " ".join(node.get("onclick", "") for node in card.select("[onclick]"))
        m = _CODE.search(onclick)
        code = m.group(1) if m else "url:" + urlparse(url).path.strip("/")
        img_el = card.select_one(".p-item-img img")
        image = urljoin(page_url, (img_el.get("src") or img_el.get("data-src") or "")) if img_el else ""
        price_box = card.select_one(".p-item-price")
        price_text = price_box.get_text(" ", strip=True) if price_box else ""
        new_el = card.select_one(".price-new")
        old_el = card.select_one(".price-old")
        price = parse_taka(new_el.get_text() if new_el else price_text)
        regular = parse_taka(old_el.get_text()) if old_el else price
        stock_el = card.select_one(".stock-status")
        stock_text = (stock_el.get_text(" ", strip=True) if stock_el else "") + " " + price_text
        status = status_from_text(stock_text, price is not None)
        if status in (OUT_OF_STOCK, UPCOMING, CONTACT):
            price = None if status != OUT_OF_STOCK else price  # StarTech shows no real price for these
        in_stock = status == IN_STOCK
        highlights = [
            li.get_text(" ", strip=True)
            for li in card.select(".short-description li")
            if li.get_text(strip=True) and not _COMPETITOR.search(li.get_text())
        ]
        out.append(
            Listing(
                code=code,
                name=name,
                url=url,
                image=image,
                price=price,
                regular_price=regular,
                in_stock=in_stock,
                highlights=highlights,
                status=status,
            )
        )
    next_url = None
    for a in soup.select("ul.pagination a"):
        if a.get_text(strip=True).upper() == "NEXT" and a.get("href"):
            next_url = urljoin(page_url, a["href"])
            break
    return out, next_url


def list_category(
    url: str,
    *,
    fetch: Fetch | None = None,
    delay_s: float = 1.0,
    max_pages: int = MAX_PAGES,
    on_page: Callable[[int, int], None] | None = None,
) -> list[Listing]:
    """All products of one StarTech category page (follows pagination)."""
    fetch = fetch or http_fetch
    page_url: str | None = _with_query(url, limit=PAGE_SIZE)
    seen_pages: set[str] = set()
    seen_codes: set[str] = set()
    out: list[Listing] = []
    pages = 0
    while page_url and page_url not in seen_pages and pages < max_pages:
        seen_pages.add(page_url)
        if pages and delay_s:
            time.sleep(delay_s)
        started = time.monotonic()
        current = page_url
        try:
            html = fetch(page_url)
        except Exception as exc:
            logger.warning("startech page FAILED %s: %s", current, exc)
            raise
        pages += 1
        items, page_url = parse_category_page(html, page_url)
        logger.debug(
            "startech page %s -> %d products (%d in stock, %d no price), next=%s (%.0f ms)",
            current, len(items), sum(i.in_stock for i in items), sum(i.price is None for i in items),
            "yes" if page_url else "no", (time.monotonic() - started) * 1000,
        )
        if not items and pages == 1:
            logger.warning("startech page %s had no products — page layout changed or wrong link?", current)
        for item in items:
            if item.code in seen_codes:
                continue
            seen_codes.add(item.code)
            out.append(item)
        if on_page:
            on_page(pages, len(out))
    return out


def _clean_value(text: str) -> str:
    value = re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()
    if _COMPETITOR.search(value) and ("http" in value.lower() or "order online" in value.lower()):
        return ""
    return value[:2000]


def _full_size(url: str) -> str:
    # Gallery thumbnails end in -74x74; the product photo size is -500x500.
    return re.sub(r"-\d+x\d+(?=\.(?:jpe?g|png|webp|gif)$)", "-500x500", url, flags=re.I)


def parse_product_page(html: str, page_url: str = "") -> Detail:
    soup = BeautifulSoup(html or "", "lxml")
    d = Detail()
    h1 = soup.select_one("h1.product-name, h1[itemprop='name'], .product-short-info h1, h1")
    d.name = h1.get_text(" ", strip=True) if h1 else ""
    brand_meta = soup.select_one("meta[property='product:brand']")
    d.brand = (brand_meta.get("content") or "").strip() if brand_meta else ""
    price_meta = soup.select_one("meta[property='product:price:amount']")
    d.price = parse_taka(price_meta.get("content")) if price_meta else None
    stock_meta = soup.select_one("meta[property='product:availability']")
    if stock_meta:
        d.in_stock = not _OOS.search(stock_meta.get("content") or "")
    status_el = soup.select_one(".product-status")
    if status_el:
        d.status = status_from_text(status_el.get_text(" ", strip=True), d.price is not None)
        d.in_stock = d.status == IN_STOCK

    for item in soup.select(".product-info-item, .product-info-group td"):
        text = item.get_text(" ", strip=True)
        m = re.match(r"Product Code\s*:?\s*(\S+)", text, re.I)
        if m:
            d.code = m.group(1)

    images: list[str] = []
    for el in soup.select(".product-img-holder a[href], .product-images a[href]"):
        images.append(_full_size(urljoin(page_url, el["href"])))
    if not images:
        for el in soup.select(".product-images img, .product-img-holder img"):
            src = el.get("src") or el.get("data-src")
            if src:
                images.append(_full_size(urljoin(page_url, src)))
    if not images:
        og = soup.select_one("meta[property='og:image']")
        if og and og.get("content"):
            images.append(_full_size(og["content"]))
    seen: set[str] = set()
    d.images = [u for u in images if u and not (u in seen or seen.add(u))][:8]

    table = soup.select_one("#specification table.data-table, section.specification-tab table")
    if table:
        for row in table.select("tr"):
            name_el = row.select_one("td.name")
            value_el = row.select_one("td.value")
            if not name_el or not value_el:
                continue
            label = name_el.get_text(" ", strip=True)
            if not label or re.match(r"^(buy\s+from|similar|related|share)", label, re.I):
                continue
            if value_el.select("li"):
                value = "; ".join(li.get_text(" ", strip=True) for li in value_el.select("li"))
            else:
                value = "; ".join(t.strip() for t in value_el.get_text("\n").split("\n") if t.strip())
            value = _clean_value(value)
            if value and label not in d.specs:
                d.specs[label] = value
    for label, value in d.specs.items():
        key = label.strip().lower()
        if key in {"model", "model no", "model number"} and not d.model:
            d.model = value
        if key in {"mpn", "part no", "part number", "p/n"} and not d.mpn:
            d.mpn = value
    if not d.brand:
        d.brand = d.specs.get("Brand", "")
    return d


def fetch_product(url: str, *, fetch: Fetch | None = None) -> Detail:
    fetch = fetch or http_fetch
    url = url.strip()  # some StarTech links end with a space
    started = time.monotonic()
    try:
        html = fetch(url)
    except Exception as exc:
        logger.warning("startech product FAILED %s: %s", url, exc)
        raise
    d = parse_product_page(html, url)
    logger.debug(
        "startech product %s -> brand=%r specs=%d photos=%d model=%r mpn=%r (%.0f ms)",
        url, d.brand, len(d.specs), len(d.images), d.model, d.mpn, (time.monotonic() - started) * 1000,
    )
    if not d.specs or not d.images:
        logger.warning("startech product %s is missing %s", url, "specs" if not d.specs else "photos")
    return d
