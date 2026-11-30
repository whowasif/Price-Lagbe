"""Public-page scraper: robots.txt, delay, listing-first (Playwright/httpx)."""

from __future__ import annotations

import logging
import re
import time
import urllib.robotparser
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.matching import build_config_key
from app.money import parse_price

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 PriceLagbe/1.0"
)

OOS_PATTERNS = re.compile(
    r"out\s*of\s*stock|stock\s*out|unavailable|sold\s*out|not\s*available",
    re.I,
)
IN_STOCK_PATTERNS = re.compile(r"\bin\s*stock\b|\bavailable\b", re.I)


@dataclass
class ScrapedProduct:
    name: str
    price_minor: int | None
    product_code: str  # shop-local
    mpn: str
    config_key: str
    url: str
    image_url: str
    category: str
    specs: str = ""
    in_stock: bool | None = None
    cpu: str = ""
    ram: str = ""
    storage: str = ""


@dataclass
class PageResult:
    url: str
    products: list[ScrapedProduct] = field(default_factory=list)
    error: str | None = None
    skipped_robots: bool = False


def robots_allows(page_url: str, user_agent: str = USER_AGENT) -> bool:
    parsed = urlparse(page_url)
    if parsed.scheme in ("", "file"):
        return True
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    try:
        with httpx.Client(timeout=15.0, headers={"User-Agent": user_agent}, follow_redirects=True) as client:
            resp = client.get(robots_url)
            if resp.status_code == 404:
                return True
            if resp.status_code >= 400:
                logger.warning("robots.txt fetch failed %s: %s", robots_url, resp.status_code)
                return True
            rp.parse(resp.text.splitlines())
    except Exception as exc:  # noqa: BLE001
        logger.warning("robots.txt error for %s: %s", robots_url, exc)
        return True
    return rp.can_fetch(user_agent, page_url)


def fetch_html_httpx(url: str, timeout: float = 30.0) -> str:
    with httpx.Client(
        timeout=timeout,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text


def fetch_html_playwright(url: str, timeout_ms: int = 30000) -> str:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(user_agent=USER_AGENT)
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            return page.content()
        finally:
            browser.close()


def _attr_or_text(el, attr: str | None = None) -> str:
    if el is None:
        return ""
    if attr:
        return (el.get(attr) or "").strip()
    return el.get_text(" ", strip=True)


def parse_stock(text: str) -> bool | None:
    if not text:
        return None
    if OOS_PATTERNS.search(text):
        return False
    if IN_STOCK_PATTERNS.search(text):
        return True
    return None


def parse_products_html(
    html: str,
    *,
    page_url: str,
    category: str,
    number_format: str,
    selectors: dict[str, str],
) -> list[ScrapedProduct]:
    sel_card = selectors.get("card", "")
    if not sel_card:
        return []
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select(sel_card)
    products: list[ScrapedProduct] = []
    for card in cards:
        title_el = card.select_one(selectors["title"]) if selectors.get("title") else None
        price_el = card.select_one(selectors["price"]) if selectors.get("price") else None
        link_el = card.select_one(selectors["link"]) if selectors.get("link") else None
        image_el = card.select_one(selectors["image"]) if selectors.get("image") else None
        code_el = card.select_one(selectors["code"]) if selectors.get("code") else None
        mpn_el = card.select_one(selectors["mpn"]) if selectors.get("mpn") else None
        stock_el = card.select_one(selectors["stock"]) if selectors.get("stock") else None
        cpu_el = card.select_one(selectors["cpu"]) if selectors.get("cpu") else None
        ram_el = card.select_one(selectors["ram"]) if selectors.get("ram") else None
        storage_el = card.select_one(selectors["storage"]) if selectors.get("storage") else None
        specs_el = card.select_one(selectors["specs"]) if selectors.get("specs") else None

        name = _attr_or_text(title_el)
        price_text = _attr_or_text(price_el)
        href = _attr_or_text(link_el, "href") if link_el else ""
        img = ""
        if image_el is not None:
            img = image_el.get("src") or image_el.get("data-src") or ""
        code = _attr_or_text(code_el)
        mpn = _attr_or_text(mpn_el)
        cpu = _attr_or_text(cpu_el)
        ram = _attr_or_text(ram_el)
        storage = _attr_or_text(storage_el)
        specs = _attr_or_text(specs_el)
        stock_text = _attr_or_text(stock_el)
        in_stock = parse_stock(stock_text) if stock_text else None
        # If price missing and no stock text, leave in_stock unknown; OOS often has no price
        if in_stock is None and not price_text:
            in_stock = False

        abs_url = urljoin(page_url, href) if href else page_url
        abs_img = urljoin(page_url, img) if img else ""
        price_minor = parse_price(price_text, number_format) if price_text else None
        config_key = build_config_key(cpu=cpu, ram=ram, storage=storage)

        if not name and not abs_url:
            continue
        products.append(
            ScrapedProduct(
                name=name,
                price_minor=price_minor,
                product_code=code,
                mpn=mpn,
                config_key=config_key,
                url=abs_url,
                image_url=abs_img,
                category=category,
                specs=specs,
                in_stock=in_stock,
                cpu=cpu,
                ram=ram,
                storage=storage,
            )
        )
    return products


def find_next_page_url(html: str, page_url: str, sel_next: str) -> str | None:
    if not sel_next:
        return None
    soup = BeautifulSoup(html, "lxml")
    el = soup.select_one(sel_next)
    if el is None:
        return None
    href = el.get("href") if el.name == "a" else None
    if not href:
        nested = el.select_one("a[href]")
        href = nested.get("href") if nested else None
    if not href:
        return None
    return urljoin(page_url, href)


Fetcher = Callable[[str], str]


def scrape_category(
    *,
    start_url: str,
    category: str,
    number_format: str,
    delay_ms: int,
    page_limit: int,
    selectors: dict[str, str],
    fetcher: Fetcher | None = None,
    check_robots: bool = True,
) -> tuple[list[ScrapedProduct], list[PageResult]]:
    fetch = fetcher or fetch_html_httpx
    all_products: list[ScrapedProduct] = []
    page_results: list[PageResult] = []
    seen_urls: set[str] = set()
    url: str | None = start_url
    pages = 0

    while url and pages < page_limit:
        if url in seen_urls:
            break
        seen_urls.add(url)
        pages += 1

        if check_robots and not robots_allows(url):
            page_results.append(
                PageResult(url=url, error="robots.txt disallows this page", skipped_robots=True)
            )
            break

        try:
            if delay_ms > 0:
                time.sleep(delay_ms / 1000.0)
            html = fetch(url)
            products = parse_products_html(
                html,
                page_url=url,
                category=category,
                number_format=number_format,
                selectors=selectors,
            )
            page_results.append(PageResult(url=url, products=products))
            all_products.extend(products)
            next_url = find_next_page_url(html, url, selectors.get("next_page", ""))
            url = next_url
        except Exception as exc:  # noqa: BLE001
            page_results.append(PageResult(url=url, error=str(exc)))
            break

    return all_products, page_results


def default_fetcher(use_playwright: bool = False) -> Fetcher:
    if not use_playwright:
        return fetch_html_httpx

    def fetch(url: str) -> str:
        try:
            return fetch_html_playwright(url)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Playwright fetch failed for %s (%s); falling back to httpx", url, exc)
            return fetch_html_httpx(url)

    return fetch


def source_selectors(source) -> dict[str, str]:
    return {
        "card": source.sel_card or "",
        "title": source.sel_title or "",
        "price": source.sel_price or "",
        "link": source.sel_link or "",
        "image": source.sel_image or "",
        "code": source.sel_code or "",
        "mpn": getattr(source, "sel_mpn", "") or "",
        "stock": getattr(source, "sel_stock", "") or "",
        "cpu": getattr(source, "sel_cpu", "") or "",
        "ram": getattr(source, "sel_ram", "") or "",
        "storage": getattr(source, "sel_storage", "") or "",
        "specs": getattr(source, "sel_specs", "") or "",
        "next_page": source.sel_next_page or "",
    }
