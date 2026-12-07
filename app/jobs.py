"""The three jobs: Update prices, Find new products, Fix product details.

Each job has two steps:
  1. search  – read the shop pages and the website, build a list of proposed changes.
               Nothing is written to the website.
  2. write   – only the items the user approved are written, one by one.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app import startech
from app.identity import CHECK, SURE, Catalog
from app import notify
from app.mis_api import MisApi, MisApiError, friendly_error
from app.models import (
    FAILED,
    G_CHANGE,
    G_CHECK,
    G_EXISTS,
    G_MAYBE,
    G_NEW,
    G_NOTFOUND,
    G_SAME,
    G_UPDATE,
    KIND_FIX,
    KIND_NEW,
    KIND_PRICES,
    R_DONE,
    R_FAILED,
    READY,
    SEARCHING,
    WRITING,
    Job,
    JobItem,
)
from app.photos import Download, prepare_images

logger = logging.getLogger(__name__)

SHOP = startech.SHOP


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# One job at a time
# ---------------------------------------------------------------------------

_LOCK = threading.Lock()
_ACTIVE: dict = {"job_id": None}


def active_job_id() -> int | None:
    return _ACTIVE["job_id"]


def try_claim(job_id: int) -> bool:
    with _LOCK:
        if _ACTIVE["job_id"] is not None:
            return False
        _ACTIVE["job_id"] = job_id
        return True


def release(job_id: int) -> None:
    with _LOCK:
        if _ACTIVE["job_id"] == job_id:
            _ACTIVE["job_id"] = None


@dataclass
class Tools:
    """Everything a job needs from the outside world (swapped out in tests)."""

    api: MisApi
    fetch: startech.Fetch = startech.http_fetch
    download: Download | None = None
    delay_s: float = 1.0
    sleep: Callable[[float], None] = field(default=lambda s: __import__("time").sleep(s))


# Percent done for running jobs (this process only): job id -> {"pct", "phase", "started"}.
PERCENT: dict[int, dict] = {}


def _progress(db: Session, job: Job, text: str, pct: float | None = None, *, phase: str = "") -> None:
    job.progress = text
    if pct is not None:
        state = PERCENT.get(job.id)
        if state is None or (phase and state.get("phase") != phase):
            state = PERCENT[job.id] = {"pct": 0.0, "phase": phase, "started": time.monotonic()}
        state["pct"] = max(0.0, min(100.0, float(pct)))
    db.commit()


def percent(job_id: int) -> tuple[float | None, int | None]:
    """(percent done, estimated seconds left) for a running job, or (None, None)."""
    state = PERCENT.get(job_id)
    if not state:
        return None, None
    pct = state["pct"]
    elapsed = time.monotonic() - state["started"]
    eta = int(elapsed * (100 - pct) / pct) if pct >= 3 and elapsed >= 5 else None
    return round(pct, 1), eta


def _done(job: Job) -> None:
    PERCENT.pop(job.id, None)


# ---------------------------------------------------------------------------
# Shared: read shop pages
# ---------------------------------------------------------------------------


def _read_shop(
    db: Session, job: Job, pages: dict[str, str], tools: Tools, span: tuple[float, float] = (3, 95)
) -> tuple[dict[str, startech.Listing], dict[str, int], list[str]]:
    """Listings by shop code, the website category each came from, and page errors.

    Progress moves from span[0] to span[1] percent while the category pages are read.
    """
    lo, hi = span
    total_cats = max(1, len(job.category_ids))
    listings: dict[str, startech.Listing] = {}
    category_of: dict[str, int] = {}
    errors: list[str] = []
    names = dict(zip(job.category_ids, job.category_names))
    for n, cid in enumerate(job.category_ids, start=1):
        url = pages.get(str(cid))
        label = names.get(cid, str(cid))
        _progress(db, job, f"Reading StarTech: {label} (category {n} of {len(job.category_ids)})",
                  lo + (hi - lo) * (n - 1) / total_cats, phase="search")
        if not url:
            errors.append(f"{label}: no StarTech page set")
            continue

        def on_page(page: int, count: int, label=label, n=n) -> None:
            within = min(0.9, page * 0.5)  # pages per category are unknown until the last one
            _progress(db, job, f"Reading StarTech: {label} (category {n} of {len(job.category_ids)}), page {page}, {count} products",
                      lo + (hi - lo) * (n - 1 + within) / total_cats, phase="search")

        try:
            items = startech.list_category(url, fetch=tools.fetch, delay_s=tools.delay_s, on_page=on_page)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: could not read {url} ({exc})")
            continue
        for item in items:
            if item.code not in listings:
                listings[item.code] = item
                category_of[item.code] = cid
    return listings, category_of, errors


def _linked_code(product: dict) -> str | None:
    for src in product.get("sources") or []:
        if src.get("shop") == SHOP and src.get("code"):
            return str(src["code"])
    return None


@dataclass
class Match:
    listing: startech.Listing | None
    level: str  # "linked" | SURE | CHECK | ""
    note: str
    need_link: bool
    candidates: list[dict]


def _match_products(products: list[dict], listings: dict[str, startech.Listing]) -> dict[int, Match]:
    """Match each website product to one StarTech listing."""
    linked_codes = {c for p in products if (c := _linked_code(p))}
    free = [l for code, l in listings.items() if code not in linked_codes]
    catalog = Catalog([{"id": i, "name": l.name, "brand": ""} for i, l in enumerate(free)])

    result: dict[int, Match] = {}
    sure_claims: dict[str, list[int]] = {}
    for p in products:
        pid = int(p["id"])
        code = _linked_code(p)
        if code:
            if code in listings:
                result[pid] = Match(listings[code], "linked", "saved StarTech link", False, [])
            else:
                result[pid] = Match(None, "", "linked StarTech product was not on these pages", False, [])
            continue
        model = str(p.get("model") or "").strip()
        if model and model in listings and model not in linked_codes:
            result[pid] = Match(listings[model], SURE, "StarTech product code saved on the website", True, [])
            sure_claims.setdefault(model, []).append(pid)
            continue
        cands = catalog.candidates(p.get("name", ""), p.get("brand", ""))
        sure = [c for c in cands if c.level == SURE]
        if len(sure) == 1:
            listing = free[sure[0].product_id]
            result[pid] = Match(listing, SURE, "same name on StarTech (remembered once you approve)", True, [])
            sure_claims.setdefault(listing.code, []).append(pid)
        elif cands:
            opts = [
                {"code": free[c.product_id].code, "name": free[c.product_id].name, "note": c.note,
                 "price": free[c.product_id].price, "in_stock": free[c.product_id].in_stock,
                 "status": free[c.product_id].status,
                 "url": free[c.product_id].url, "image": free[c.product_id].image}
                for c in cands[:6]
            ]
            first = free[cands[0].product_id]
            why = "several StarTech products look the same" if len(sure) > 1 else cands[0].note
            result[pid] = Match(first, CHECK, why, True, opts)
        else:
            result[pid] = Match(None, "", "not found on StarTech", False, [])

    # A StarTech product can belong to only one website product.
    for code, pids in sure_claims.items():
        if len(pids) > 1:
            ids = ", ".join(f"#{p}" for p in sorted(pids))
            for pid in pids:
                m = result[pid]
                l = m.listing
                result[pid] = Match(
                    l, CHECK,
                    f"Your website has this product more than once ({ids}). Approve the one to keep "
                    "and delete the other in the website admin.", True,
                    [{"code": l.code, "name": l.name, "note": "shared", "price": l.price,
                      "in_stock": l.in_stock, "status": l.status, "url": l.url, "image": l.image}],
                )
    names = {int(p["id"]): p.get("name", "") for p in products}
    for pid, m in result.items():
        logger.debug(
            "match #%s %r -> %s %s %r (%s)",
            pid, names.get(pid, "")[:80], m.level or "none",
            m.listing.code if m.listing else "-", m.listing.name[:80] if m.listing else "", m.note,
        )
    return result


def _set_data(item: JobItem, **values) -> None:
    item.data = {**(item.data or {}), **values}


def shop_status(item: JobItem) -> str:
    """StarTech availability of a row (older runs only stored in stock yes/no)."""
    st = (item.data or {}).get("shop_status")
    if st:
        return st
    return startech.IN_STOCK if item.shop_in_stock else startech.OUT_OF_STOCK


def mis_status(item: JobItem) -> str:
    st = (item.data or {}).get("mis_status")
    if st:
        return st
    return startech.IN_STOCK if item.mis_in_stock else startech.OUT_OF_STOCK


def _website_status(p: dict) -> str:
    st = str(p.get("stock_status") or "")
    if st in startech.STATUSES:
        return st
    return startech.IN_STOCK if p.get("in_stock") else startech.OUT_OF_STOCK


def _listing_fields(item: JobItem, l: startech.Listing) -> None:
    item.shop = SHOP
    item.shop_code = l.code
    item.shop_url = l.url
    item.shop_name = l.name
    item.shop_price = l.price
    item.shop_regular_price = l.regular_price
    item.shop_in_stock = l.in_stock
    item.shop_image = l.image
    _set_data(item, shop_status=l.status or (startech.IN_STOCK if l.in_stock else startech.OUT_OF_STOCK))


def _mis_fields(item: JobItem, p: dict) -> None:
    item.mis_id = int(p["id"])
    item.mis_name = p.get("name", "")
    item.mis_price = int(round(float(p.get("price") or 0)))
    item.mis_in_stock = bool(p.get("in_stock"))
    _set_data(item, mis_status=_website_status(p))
    item.mis_image = p.get("thumbnail_1") or p.get("image") or ""
    item.category_id = p.get("category_id")


# ---------------------------------------------------------------------------
# Step 1: search
# ---------------------------------------------------------------------------


def search(db: Session, job: Job, pages: dict[str, str], tools: Tools) -> None:
    started = time.monotonic()
    logger.info("job %s %s START categories=%s", job.id, job.kind, list(zip(job.category_ids, job.category_names)))
    try:
        job.status = SEARCHING
        _progress(db, job, "Reading your website's products…", 1, phase="search")
        if job.kind == KIND_PRICES:
            _search_prices(db, job, pages, tools)
        elif job.kind == KIND_NEW:
            _search_new(db, job, pages, tools)
        elif job.kind == KIND_FIX:
            _search_fix(db, job, pages, tools)
        else:
            raise ValueError(f"unknown job kind {job.kind}")
        job.status = READY
        job.searched_at = _now()
        job.progress = ""
        db.commit()
        _done(job)
        logger.info("job %s %s READY in %.1f s summary=%s", job.id, job.kind, time.monotonic() - started, job.summary)
        notify.search_done(job)
    except Exception as exc:  # noqa: BLE001
        logger.exception("job %s search FAILED after %.1f s", job.id, time.monotonic() - started)
        db.rollback()
        job.status = FAILED
        job.error = friendly_error(exc)
        job.progress = ""
        db.commit()
        _done(job)
        notify.search_failed(job)


def _search_prices(db: Session, job: Job, pages: dict[str, str], tools: Tools) -> None:
    products = tools.api.products(job.category_ids)
    listings, _cat, errors = _read_shop(db, job, pages, tools)
    _progress(db, job, "Matching products…", 96, phase="search")
    matches = _match_products(products, listings)
    counts = {"products": len(products), "found": 0, "check": 0, "notfound": 0, "changes": 0,
              "up": 0, "down": 0, "stock": 0, "listings": len(listings)}
    for p in products:
        m = matches[int(p["id"])]
        item = JobItem(job=job, group=G_NOTFOUND, note=m.note)
        _mis_fields(item, p)
        if m.listing is None:
            counts["notfound"] += 1
            db.add(item)
            continue
        _listing_fields(item, m.listing)
        item.need_link = m.need_link
        if m.level == CHECK:
            item.group = G_CHECK
            _set_data(item, candidates=m.candidates)
            counts["check"] += 1
        else:
            counts["found"] += 1
            item.group = _price_group(item, counts)
        db.add(item)
    job.summary = {**counts, "errors": errors}
    db.commit()


def _new_price(item: JobItem) -> int | None:
    """StarTech's price when it is a real selling price (in stock or pre-order)."""
    if shop_status(item) in (startech.IN_STOCK, startech.PRE_ORDER) and item.shop_price:
        return int(item.shop_price)
    return None


def _price_group(item: JobItem, counts: dict | None = None) -> str:
    """change when the price or availability on the website differs from StarTech."""
    new_price = _new_price(item)
    price_differs = new_price is not None and new_price != item.mis_price
    stock_differs = shop_status(item) != mis_status(item)
    if counts is not None:
        if price_differs:
            counts["changes"] += 1
            counts["up" if new_price > (item.mis_price or 0) else "down"] += 1
        elif stock_differs:
            counts["changes"] += 1
        if stock_differs:
            counts["stock"] += 1
    return G_CHANGE if (price_differs or stock_differs) else G_SAME


def _search_new(db: Session, job: Job, pages: dict[str, str], tools: Tools) -> None:
    products = tools.api.products()  # all of them: a product may sit in another category
    listings, category_of, errors = _read_shop(db, job, pages, tools, span=(3, 85))
    _progress(db, job, "Checking which products are already on your website…", 85, phase="search")
    catalog = Catalog(products)
    by_id = {int(x["id"]): x for x in products}
    total = max(1, len(listings))
    by_code = {c: p for p in products if (c := _linked_code(p))}
    by_model = {str(p.get("model") or "").strip(): p for p in products if p.get("model")}
    counts = {"listings": len(listings), "exists": 0, "new": 0, "maybe": 0, "new_no_price": 0}
    for n, (code, l) in enumerate(listings.items(), start=1):
        if n % 250 == 0:
            _progress(db, job, f"Checking which products are already on your website: {n:,} of {total:,}…",
                      85 + 14 * n / total, phase="search")
        item = JobItem(job=job, group=G_NEW, category_id=category_of.get(code))
        _listing_fields(item, l)
        _set_data(item, highlights=l.highlights)
        existing = by_code.get(code) or (by_model.get(code) if code in by_model else None)
        if existing:
            item.group = G_EXISTS
            item.mis_id = int(existing["id"])
            item.mis_name = existing.get("name", "")
            item.note = "already on your website (linked)"
            counts["exists"] += 1
        else:
            cands = catalog.candidates(l.name, "")
            sure = [c for c in cands if c.level == SURE]
            if sure:
                p = by_id[sure[0].product_id]
                item.group = G_EXISTS
                item.mis_id = int(p["id"])
                item.mis_name = p.get("name", "")
                item.need_link = True
                item.note = "already on your website (same name)"
                counts["exists"] += 1
            elif cands:
                p = by_id[cands[0].product_id]
                item.group = G_MAYBE
                item.mis_id = int(p["id"])
                item.mis_name = p.get("name", "")
                item.mis_image = p.get("thumbnail_1") or ""
                item.mis_price = int(round(float(p.get("price") or 0)))
                item.note = "a similar product is on your website: " + cands[0].note
                counts["maybe"] += 1
            else:
                counts["new"] += 1
                if not l.price:
                    counts["new_no_price"] += 1
        logger.debug("new-check %s %r -> %s%s", code, l.name[:80], item.group,
                     f" #{item.mis_id} ({item.note})" if item.mis_id else "")
        db.add(item)
    job.summary = {**counts, "errors": errors}
    db.commit()


def _search_fix(db: Session, job: Job, pages: dict[str, str], tools: Tools) -> None:
    products = tools.api.products(job.category_ids, full=True)
    listings, _cat, errors = _read_shop(db, job, pages, tools, span=(3, 25))
    _progress(db, job, "Matching products…", 27, phase="search")
    matches = _match_products(products, listings)
    counts = {"products": len(products), "to_update": 0, "check": 0, "notfound": 0, "unchanged": 0}
    to_detail: list[JobItem] = []
    for p in products:
        m = matches[int(p["id"])]
        item = JobItem(job=job, group=G_NOTFOUND, note=m.note)
        _mis_fields(item, p)
        item.data = {
            **(item.data or {}),
            "current": {
                "brand": p.get("brand") or "",
                "specs": p.get("specifications") or {},
                "photos": p.get("photos") or ([p["thumbnail_1"]] if p.get("thumbnail_1") else []),
            }
        }
        if m.listing is None:
            counts["notfound"] += 1
        else:
            _listing_fields(item, m.listing)
            item.need_link = m.need_link
            if m.level == CHECK:
                item.group = G_CHECK
                item.data = {**item.data, "candidates": m.candidates}
                counts["check"] += 1
            else:
                item.group = G_UPDATE
                to_detail.append(item)
        db.add(item)
    db.commit()
    for n, item in enumerate(to_detail, start=1):
        _progress(db, job, f"Reading StarTech product details {n} of {len(to_detail)}…",
                  28 + 71 * (n - 1) / max(1, len(to_detail)), phase="search")
        if n > 1 and tools.delay_s:
            tools.sleep(tools.delay_s)
        try:
            d = startech.fetch_product(item.shop_url, fetch=tools.fetch)
        except Exception as exc:  # noqa: BLE001
            item.note = f"could not read the StarTech page ({exc})"
            item.group = G_NOTFOUND
            continue
        proposed = {"brand": d.brand, "specs": d.specs, "photos": d.images, "model": d.model, "mpn": d.mpn}
        item.data = {**item.data, "proposed": proposed}
        current = item.data["current"]
        if not d.specs and not d.images:
            item.group = G_NOTFOUND
            item.note = "StarTech page has no details"
        elif _details_same(current, proposed) and not item.need_link:
            item.group = G_SAME
            counts["unchanged"] += 1
        else:
            counts["to_update"] += 1
        db.commit()
    counts["notfound"] = sum(1 for i in job.items if i.group == G_NOTFOUND)
    job.summary = {**counts, "errors": errors}
    db.commit()


def _spec_key(label: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "-", label.strip().lower()).strip("-")[:120]


def _details_same(current: dict, proposed: dict) -> bool:
    cur = {(_spec_key(k)): str(v).strip() for k, v in (current.get("specs") or {}).items()}
    new = {(_spec_key(k)): str(v).strip() for k, v in (proposed.get("specs") or {}).items()}
    return cur == new and (current.get("brand") or "") == (proposed.get("brand") or "")


# ---------------------------------------------------------------------------
# Step 2: write what the user approved
# ---------------------------------------------------------------------------


def choose_candidate(item: JobItem, code: str) -> None:
    for c in (item.data or {}).get("candidates") or []:
        if str(c.get("code")) == str(code):
            item.shop_code = str(c["code"])
            item.shop_name = c.get("name", "")
            item.shop_price = c.get("price")
            item.shop_in_stock = c.get("in_stock")
            _set_data(item, shop_status=c.get("status") or (startech.IN_STOCK if c.get("in_stock") else startech.OUT_OF_STOCK))
            item.shop_url = c.get("url", "")
            item.shop_image = c.get("image", "")
            item.need_link = True
            return
    raise ValueError("unknown candidate")


def write(db: Session, job: Job, item_ids: list[int], tools: Tools, options: dict | None = None) -> None:
    options = options or {}
    job.status = WRITING
    db.commit()
    items = (
        db.query(JobItem)
        .filter(JobItem.job_id == job.id, JobItem.id.in_(item_ids))
        .order_by(JobItem.id)
        .all()
    )
    total = len(items)
    logger.info("job %s WRITE start: %d item(s) options=%s", job.id, total, options)
    ok = bad = 0
    for n, item in enumerate(items, start=1):
        _progress(db, job, f"Writing to your website: {n} of {total}…", 100 * (n - 1) / max(1, total), phase="write")
        if item.result == R_DONE:
            continue
        try:
            if job.kind == KIND_PRICES:
                msg = _write_price(item, tools)
            elif job.kind == KIND_NEW:
                msg = _write_new(item, tools, options)
            else:
                msg = _write_fix(item, tools, options)
            item.result = R_DONE
            item.result_message = msg
            ok += 1
            logger.info("job %s item %s (#%s %r) DONE: %s", job.id, item.id, item.mis_id, (item.shop_name or item.mis_name)[:70], msg)
        except Exception as exc:  # noqa: BLE001
            logger.warning("job %s item %s (#%s %r) FAILED: %s", job.id, item.id, item.mis_id,
                           (item.shop_name or item.mis_name)[:70], exc, exc_info=not isinstance(exc, (MisApiError, ValueError)))
            item.result = R_FAILED
            item.result_message = friendly_error(exc)
            bad += 1
        db.commit()
    logger.info("job %s WRITE end: %d done, %d failed", job.id, ok, bad)
    job.status = READY
    job.written_at = _now()
    job.progress = ""
    db.commit()
    _done(job)
    notify.write_done(job, ok, bad)


def _link(item: JobItem, tools: Tools) -> None:
    if item.need_link and item.mis_id:
        try:
            tools.api.link(item.mis_id, SHOP, item.shop_code, item.shop_url)
        except MisApiError as exc:
            if exc.status == 409:
                other = exc.data.get("existing_id")
                raise MisApiError(f"This StarTech product is already linked to website product #{other}.") from exc
            raise
        item.need_link = False


def _write_price(item: JobItem, tools: Tools) -> str:
    if not item.mis_id or not item.shop_code:
        raise ValueError("No StarTech product chosen.")
    _link(item, tools)
    parts = []
    new_price = _new_price(item)
    if new_price is not None and new_price != item.mis_price:
        tools.api.set_price(item.mis_id, new_price)
        parts.append(f"price {item.mis_price:,} → {new_price:,}")
        item.mis_price = new_price
    want, have = shop_status(item), mis_status(item)
    if want != have:
        tools.api.set_status(item.mis_id, want)
        parts.append(f"{startech.STATUS_LABELS.get(have, have)} → {startech.STATUS_LABELS.get(want, want)}")
        item.mis_in_stock = want == startech.IN_STOCK
        _set_data(item, mis_status=want)
    return ("Updated: " + ", ".join(parts)) if parts else "Linked; nothing else to change."


def _write_new(item: JobItem, tools: Tools, options: dict) -> str:
    if options.get("action") == "link":
        if not item.mis_id:
            raise ValueError("There is no website product to link to.")
        item.need_link = True
        _link(item, tools)
        item.group = G_EXISTS
        return f"Linked to website product #{item.mis_id}"
    if not item.category_id:
        raise ValueError("No website category for this product.")
    detail = startech.fetch_product(item.shop_url, fetch=tools.fetch)
    images = prepare_images(detail.images or [item.shop_image], download=tools.download)
    if not images:
        raise ValueError("No photo could be downloaded, so it was not added.")
    status = shop_status(item)
    if status == startech.IN_STOCK and not item.shop_price:
        status = startech.CONTACT  # in stock, but no price shown
    price = _new_price(item) or (detail.price if status == startech.PRE_ORDER and detail.price else 0) or 0
    body = {
        "name": detail.name or item.shop_name,
        "price": int(price),
        "regular_price": int(max(item.shop_regular_price or 0, price)),
        "stock_status": status,
        "category_id": int(item.category_id),
        "brand": detail.brand,
        "model": detail.model,
        "mpn": detail.mpn,
        "specs": detail.specs,
        "short_desc": "\n".join((item.data or {}).get("highlights") or [])[:1000],
        "in_stock": status == startech.IN_STOCK,
        "source": {"shop": SHOP, "code": item.shop_code, "url": item.shop_url},
        "images": images,
    }
    res = tools.api.create_product(body)
    item.mis_id = int(res.get("id"))
    if res.get("created"):
        item.group = G_EXISTS
        label = startech.STATUS_LABELS.get(status, status)
        return f"Added as website product #{item.mis_id} ({label}) with {res.get('images') or len(images)} photo(s)"
    item.group = G_EXISTS
    how = {"source": "same StarTech product", "mpn": "same MPN", "name": "same name"}.get(res.get("matched"), "")
    return f"Not added: already on your website as #{item.mis_id} ({how})"


def _write_fix(item: JobItem, tools: Tools, options: dict) -> str:
    if not item.mis_id or not item.shop_code:
        raise ValueError("No StarTech product chosen.")
    proposed = (item.data or {}).get("proposed")
    if not proposed:
        d = startech.fetch_product(item.shop_url, fetch=tools.fetch)
        proposed = {"brand": d.brand, "specs": d.specs, "photos": d.images, "model": d.model, "mpn": d.mpn}
        item.data = {**(item.data or {}), "proposed": proposed}
    _link(item, tools)
    body: dict = {}
    if proposed.get("brand"):
        body["brand"] = proposed["brand"]
    if proposed.get("specs"):
        body["specs"] = proposed["specs"]
    if proposed.get("mpn"):
        body["mpn"] = proposed["mpn"]
    current_photos = ((item.data or {}).get("current") or {}).get("photos") or []
    photos_done = 0
    if proposed.get("photos") and (options.get("replace_photos") or not current_photos):
        images = prepare_images(proposed["photos"], download=tools.download)
        if images:
            body["images"] = images
            photos_done = len(images)
    if not body:
        return "Linked; StarTech had no details to copy."
    tools.api.update_content(item.mis_id, body)
    parts = []
    if "specs" in body:
        parts.append(f"{len(body['specs'])} specs")
    if "brand" in body:
        parts.append("brand")
    if photos_done:
        parts.append(f"{photos_done} photo(s)")
    return "Updated " + ", ".join(parts)
