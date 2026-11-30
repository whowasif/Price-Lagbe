"""Weekly sync pipeline — RULES.md v9.2."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy.orm import Session

from app.mailer import send_report_email
from app.matching import (
    build_catalog_index,
    match_listing,
    new_product_dedupe_key,
    normalize_mpn,
    normalize_url,
)
from app.models import (
    ROLE_PRICE_PEER,
    IdentityReview,
    Listing,
    NewProductResult,
    PageError,
    PriceChange,
    Product,
    ProductSourceLink,
    Run,
    Source,
)
from app.rules import PeerOffer, decide_price
from app.scraper import Fetcher, default_fetcher, scrape_category, source_selectors
from app.settings_store import get_email, get_price_rule, get_store_api
from app.store_adapter import StoreAdapter, format_money_label

logger = logging.getLogger(__name__)

API_OFF_REASON = "website was not changed because the store API is not connected"
HELD_PEER_REASON = "discovered, waiting for StarTech/Ryans price"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_sync(
    db: Session,
    *,
    is_demo: bool = False,
    fetcher: Fetcher | None = None,
    check_robots: bool = True,
    store_client=None,
) -> Run:
    run = Run(status="running", is_demo=is_demo, counts={}, started_at=_now())
    db.add(run)
    db.commit()
    db.refresh(run)

    counts: dict[str, int] = defaultdict(int)
    store_cfg = get_store_api(db)
    rule = get_price_rule(db)
    currency_default = rule.get("currency") or "BDT"
    adapter = StoreAdapter(store_cfg, client=store_client)
    store_on = adapter.enabled
    active_fetcher = fetcher or default_fetcher(use_playwright=True)

    try:
        sources = db.query(Source).filter(Source.enabled.is_(True)).order_by(Source.slot).all()
        collected_peer: list[tuple[Source, Any]] = []
        collected_discovery: list[tuple[Source, Any]] = []

        for source in sources:
            for cat in source.categories:
                start_url = ""
                if cat.category_url.strip():
                    start_url = cat.category_url.strip()
                elif cat.search_url.strip():
                    start_url = cat.search_url.strip().replace(
                        "{query}", quote_plus(cat.name or "")
                    )
                if not start_url:
                    continue
                products, page_results = scrape_category(
                    start_url=start_url,
                    category=cat.name or "",
                    number_format=source.number_format or "en",
                    delay_ms=source.delay_ms or 0,
                    page_limit=source.page_limit or 1,
                    selectors=source_selectors(source),
                    fetcher=active_fetcher,
                    check_robots=check_robots,
                )
                for pr in page_results:
                    if pr.error or pr.skipped_robots:
                        db.add(
                            PageError(
                                run_id=run.id,
                                source_id=source.id,
                                url=pr.url,
                                reason=pr.error or "skipped",
                            )
                        )
                        counts["pages_failed"] += 1
                for sp in products:
                    _upsert_listing(db, source, sp, run.id)
                    counts["listings_seen"] += 1
                    if (source.role or ROLE_PRICE_PEER) == ROLE_PRICE_PEER:
                        collected_peer.append((source, sp))
                    else:
                        collected_discovery.append((source, sp))
        db.commit()

        products = db.query(Product).all()
        links = db.query(ProductSourceLink).all()
        index = build_catalog_index(
            [
                {
                    "id": p.id,
                    "product_code": p.product_code,
                    "mpn": p.mpn,
                    "config_key": p.config_key,
                    "name": p.name,
                    "paused": p.paused,
                }
                for p in products
            ],
            [{"product_id": l.product_id, "url": l.url} for l in links],
        )
        product_by_id = {p.id: p for p in products}

        # --- peer match ---
        matched_peers: dict[int, list[tuple[Source, Any]]] = defaultdict(list)
        unmatched_peer: list[tuple[Source, Any]] = []
        matched_product_ids: set[int] = set()

        for source, sp in collected_peer:
            result = match_listing(
                index,
                url=sp.url,
                mpn=sp.mpn,
                config_key=sp.config_key,
                name=sp.name,
            )
            if result.status == "needs_review":
                cand = product_by_id.get(result.product_id) if result.product_id else None
                db.add(
                    IdentityReview(
                        run_id=run.id,
                        status="open",
                        reason=result.reason,
                        listing_name=sp.name,
                        listing_mpn=sp.mpn or "",
                        listing_config_key=sp.config_key or "",
                        listing_url=sp.url,
                        source_id=source.id,
                        candidate_product_id=result.product_id,
                        candidate_name=cand.name if cand else "",
                        candidate_mpn=cand.mpn if cand else "",
                        price_minor=sp.price_minor,
                    )
                )
                counts["needs_review"] += 1
                continue
            if result.status == "matched" and result.product_id is not None:
                matched_peers[result.product_id].append((source, sp))
                matched_product_ids.add(result.product_id)
                _ensure_source_link(db, result.product_id, source.id, sp.url)
            else:
                unmatched_peer.append((source, sp))

        # --- price updates from peers only ---
        for pid, pairs in matched_peers.items():
            product = product_by_id.get(pid)
            if not product or product.paused:
                continue
            offers = [
                PeerOffer(
                    price_minor=sp.price_minor,
                    in_stock=sp.in_stock if sp.in_stock is not None else (sp.price_minor is not None),
                    url=sp.url,
                    name=sp.name,
                    image_url=sp.image_url,
                    specs=sp.specs or "",
                    source_id=source.id,
                    mpn=sp.mpn or "",
                    config_key=sp.config_key or "",
                    product_code=sp.product_code or "",
                    category=sp.category or "",
                )
                for source, sp in pairs
            ]
            decision = decide_price(
                current_price_minor=product.price_minor,
                offers=offers,
                cost_minor=product.cost_minor,
                rule=rule,
            )

            if decision.all_peers_unavailable:
                status, reason = _write_stock(
                    adapter, store_on=store_on, product=product, in_stock=False
                )
                product.in_stock = False
                db.add(
                    PriceChange(
                        run_id=run.id,
                        product_id=product.id,
                        product_code=product.product_code,
                        product_name=product.name,
                        old_price_minor=product.price_minor,
                        new_price_minor=None,
                        currency=product.currency or currency_default,
                        source_url="; ".join(o.url for o in offers if o.url),
                        status="out_of_stock" if status != "failed" else "failed",
                        reason=reason or decision.reason,
                    )
                )
                counts["out_of_stock"] += 1
                continue

            if not decision.applied or decision.new_price_minor is None:
                if decision.new_price_minor is None:
                    db.add(
                        PriceChange(
                            run_id=run.id,
                            product_id=product.id,
                            product_code=product.product_code,
                            product_name=product.name,
                            old_price_minor=product.price_minor,
                            new_price_minor=None,
                            currency=product.currency or currency_default,
                            source_url=decision.chosen.url if decision.chosen else "",
                            status="not_updated",
                            reason=decision.reason,
                        )
                    )
                    counts["not_updated"] += 1
                else:
                    counts["ignored_delta"] += 1
                continue

            chosen = decision.chosen
            old_price = product.price_minor
            new_price = decision.new_price_minor
            product.price_minor = new_price
            product.in_stock = True
            if chosen:
                if chosen.name:
                    product.name = chosen.name
                if chosen.image_url:
                    product.image_url = chosen.image_url
                if chosen.specs:
                    product.specs = chosen.specs
                if chosen.mpn and not product.mpn:
                    product.mpn = chosen.mpn
                if chosen.config_key and not product.config_key:
                    product.config_key = chosen.config_key
                if chosen.source_id:
                    _ensure_source_link(db, product.id, chosen.source_id, chosen.url)

            status, reason = _write_price(
                adapter, store_on=store_on, product=product, new_price=new_price
            )
            if store_on and product.external_id and chosen:
                adapter.update_content(
                    external_id=product.external_id,
                    name=product.name,
                    image=product.image_url,
                    specs=product.specs,
                    source_url=chosen.url,
                )
                adapter.update_stock(external_id=product.external_id, in_stock=True)

            db.add(
                PriceChange(
                    run_id=run.id,
                    product_id=product.id,
                    product_code=product.product_code,
                    product_name=product.name,
                    old_price_minor=old_price,
                    new_price_minor=new_price,
                    currency=product.currency or currency_default,
                    source_url=chosen.url if chosen else "",
                    status=status,
                    reason=reason or decision.reason,
                )
            )
            if status == "written":
                counts["prices_written"] += 1
            elif status == "pending_store":
                counts["pending_store"] += 1
            else:
                counts["write_failed"] += 1

        # --- new products from peers (dedupe across StarTech/Ryans by MPN) ---
        _process_peer_new_products(
            db,
            run=run,
            adapter=adapter,
            store_on=store_on,
            unmatched_peer=unmatched_peer,
            currency_default=currency_default,
            counts=counts,
            index=index,
        )

        # Rebuild index after peer news may have added products
        products = db.query(Product).all()
        links = db.query(ProductSourceLink).all()
        index = build_catalog_index(
            [
                {
                    "id": p.id,
                    "product_code": p.product_code,
                    "mpn": p.mpn,
                    "config_key": p.config_key,
                    "name": p.name,
                    "paused": p.paused,
                }
                for p in products
            ],
            [{"product_id": l.product_id, "url": l.url} for l in links],
        )
        product_by_id = {p.id: p for p in products}

        # --- discovery (Global/Smart) ---
        _process_discovery(
            db,
            run=run,
            adapter=adapter,
            store_on=store_on,
            collected_discovery=collected_discovery,
            collected_peer=collected_peer,
            index=index,
            product_by_id=product_by_id,
            currency_default=currency_default,
            counts=counts,
        )

        # --- retry pending ---
        retry_pending(db, adapter, store_on=store_on, run_id=run.id, counts=counts)

        # --- catalog products not found on any price peer ---
        for product in products:
            if product.paused:
                continue
            if product.id in matched_product_ids:
                continue
            # Skip products created this run as pending new (already reported)
            db.add(
                PriceChange(
                    run_id=run.id,
                    product_id=product.id,
                    product_code=product.product_code,
                    product_name=product.name,
                    old_price_minor=product.price_minor,
                    new_price_minor=None,
                    currency=product.currency or currency_default,
                    source_url="",
                    status="not_updated",
                    reason="product was not found on any price peer source",
                )
            )
            counts["not_updated"] += 1

        db.commit()

        report_html = build_report_html(db, run.id)
        run.report_html = report_html
        run.counts = dict(counts)
        run.status = "ok"
        run.finished_at = _now()
        db.commit()

        email_cfg = get_email(db)
        ok, msg = send_report_email(
            email_cfg,
            subject=f"Price Lagbe report — run #{run.id}",
            html_body=report_html,
        )
        if not ok and "not configured" not in msg:
            run.error_summary = (run.error_summary or "") + f"\n{msg}"
            db.commit()

    except Exception as exc:  # noqa: BLE001
        logger.exception("Run failed")
        run.status = "error"
        run.error_summary = str(exc)
        run.finished_at = _now()
        run.counts = dict(counts)
        db.commit()
    finally:
        if store_client is None:
            adapter.close()

    db.refresh(run)
    return run


def _process_peer_new_products(
    db: Session,
    *,
    run: Run,
    adapter: StoreAdapter,
    store_on: bool,
    unmatched_peer: list[tuple[Source, Any]],
    currency_default: str,
    counts: dict[str, int],
    index,
) -> None:
    """Dedupe unmatched peer listings by MPN/config; pick cheaper content."""
    existing_keys = {
        r.dedupe_key
        for r in db.query(NewProductResult)
        .filter(NewProductResult.status.in_(["pending_store", "written", "held_pending_peer_price"]))
        .all()
    }
    groups: dict[str, list[tuple[Source, Any]]] = defaultdict(list)
    for source, sp in unmatched_peer:
        key = new_product_dedupe_key(
            url=sp.url, mpn=sp.mpn, config_key=sp.config_key, name=sp.name
        )
        groups[key].append((source, sp))

    seen: set[str] = set()
    for key, pairs in groups.items():
        if key in existing_keys or key in seen:
            source, sp = pairs[0]
            db.add(
                NewProductResult(
                    run_id=run.id,
                    dedupe_key=key,
                    name=sp.name,
                    product_code=sp.product_code,
                    mpn=sp.mpn or "",
                    config_key=sp.config_key or "",
                    price_minor=sp.price_minor,
                    currency=source.currency or currency_default,
                    image_url=sp.image_url,
                    category=sp.category,
                    specs=sp.specs or "",
                    source_url=sp.url,
                    source_id=source.id,
                    status="skipped_duplicate",
                    reason="new product already prepared or written in an earlier run",
                )
            )
            counts["new_skipped_duplicate"] += 1
            continue
        seen.add(key)

        offers = [
            PeerOffer(
                price_minor=sp.price_minor,
                in_stock=sp.in_stock if sp.in_stock is not None else True,
                url=sp.url,
                name=sp.name,
                image_url=sp.image_url,
                specs=sp.specs or "",
                source_id=source.id,
                mpn=sp.mpn or "",
                config_key=sp.config_key or "",
                product_code=sp.product_code or "",
                category=sp.category or "",
            )
            for source, sp in pairs
        ]
        decision = decide_price(current_price_minor=0, offers=offers, rule={"ignore_delta_minor": 0})
        chosen = decision.chosen or offers[0]
        source = next(
            (
                s
                for s, sp in pairs
                if s.id == chosen.source_id
                or normalize_url(sp.url) == normalize_url(chosen.url)
            ),
            pairs[0][0],
        )

        status, reason, catalog_id = _write_new_product(
            db,
            adapter,
            store_on=store_on,
            source=source,
            name=chosen.name,
            price_minor=chosen.price_minor or 0,
            product_code=chosen.product_code,
            mpn=chosen.mpn,
            config_key=chosen.config_key,
            image=chosen.image_url,
            category=chosen.category,
            specs=chosen.specs,
            source_url=chosen.url,
            currency=source.currency or currency_default,
        )
        db.add(
            NewProductResult(
                run_id=run.id,
                dedupe_key=key,
                name=chosen.name,
                product_code=chosen.product_code,
                mpn=chosen.mpn,
                config_key=chosen.config_key,
                price_minor=chosen.price_minor,
                currency=source.currency or currency_default,
                image_url=chosen.image_url,
                category=chosen.category,
                specs=chosen.specs,
                source_url=chosen.url,
                source_id=source.id,
                status=status,
                reason=reason,
                catalog_product_id=catalog_id,
            )
        )
        if status == "written":
            counts["new_written"] += 1
        elif status == "pending_store":
            counts["new_pending"] += 1
        else:
            counts["new_failed"] += 1


def _process_discovery(
    db: Session,
    *,
    run: Run,
    adapter: StoreAdapter,
    store_on: bool,
    collected_discovery: list[tuple[Source, Any]],
    collected_peer: list[tuple[Source, Any]],
    index,
    product_by_id: dict,
    currency_default: str,
    counts: dict[str, int],
) -> None:
    """Global preferred over Smart; price only from peers; else hold."""
    # Index peer offers by mpn / mpn+config
    peer_by_mpn: dict[str, list[PeerOffer]] = defaultdict(list)
    for source, sp in collected_peer:
        m = normalize_mpn(sp.mpn)
        if not m:
            continue
        offer = PeerOffer(
            price_minor=sp.price_minor,
            in_stock=sp.in_stock if sp.in_stock is not None else (sp.price_minor is not None),
            url=sp.url,
            name=sp.name,
            image_url=sp.image_url,
            specs=sp.specs or "",
            source_id=source.id,
            mpn=sp.mpn or "",
            config_key=sp.config_key or "",
            product_code=sp.product_code or "",
            category=sp.category or "",
        )
        peer_by_mpn[m].append(offer)
        if sp.config_key:
            peer_by_mpn[f"{m}|{(sp.config_key or '').casefold()}"].append(offer)

    # Group discovery by dedupe key; prefer Global (slot c) over Smart (slot d)
    groups: dict[str, list[tuple[Source, Any]]] = defaultdict(list)
    for source, sp in collected_discovery:
        result = match_listing(
            index, url=sp.url, mpn=sp.mpn, config_key=sp.config_key, name=sp.name
        )
        if result.status == "needs_review":
            cand = product_by_id.get(result.product_id) if result.product_id else None
            db.add(
                IdentityReview(
                    run_id=run.id,
                    status="open",
                    reason=result.reason,
                    listing_name=sp.name,
                    listing_mpn=sp.mpn or "",
                    listing_config_key=sp.config_key or "",
                    listing_url=sp.url,
                    source_id=source.id,
                    candidate_product_id=result.product_id,
                    candidate_name=cand.name if cand else "",
                    candidate_mpn=cand.mpn if cand else "",
                    price_minor=sp.price_minor,
                )
            )
            counts["needs_review"] += 1
            continue
        if result.status == "matched":
            # Already in catalog — discovery must not overwrite retail price
            counts["discovery_skipped_existing"] += 1
            continue
        key = new_product_dedupe_key(
            url=sp.url, mpn=sp.mpn, config_key=sp.config_key, name=sp.name
        )
        groups[key].append((source, sp))

    existing_keys = {
        r.dedupe_key
        for r in db.query(NewProductResult)
        .filter(
            NewProductResult.status.in_(
                ["pending_store", "written", "held_pending_peer_price"]
            )
        )
        .all()
    }

    for key, pairs in groups.items():
        # Prefer Global (slot c) content
        pairs_sorted = sorted(pairs, key=lambda t: 0 if t[0].slot == "c" else 1)
        source, sp = pairs_sorted[0]

        if key in existing_keys:
            db.add(
                NewProductResult(
                    run_id=run.id,
                    dedupe_key=key,
                    name=sp.name,
                    product_code=sp.product_code,
                    mpn=sp.mpn or "",
                    config_key=sp.config_key or "",
                    price_minor=sp.price_minor,
                    currency=source.currency or currency_default,
                    image_url=sp.image_url,
                    category=sp.category,
                    specs=sp.specs or "",
                    source_url=sp.url,
                    source_id=source.id,
                    status="skipped_duplicate",
                    reason="discovery item already prepared earlier",
                )
            )
            counts["new_skipped_duplicate"] += 1
            continue

        m = normalize_mpn(sp.mpn)
        peer_offers: list[PeerOffer] = []
        if m and sp.config_key:
            peer_offers = peer_by_mpn.get(f"{m}|{sp.config_key.casefold()}", [])
        if not peer_offers and m:
            peer_offers = peer_by_mpn.get(m, [])

        decision = decide_price(
            current_price_minor=0,
            offers=peer_offers,
            rule={"ignore_delta_minor": 0},
        )

        if decision.chosen is None or decision.new_price_minor is None:
            db.add(
                NewProductResult(
                    run_id=run.id,
                    dedupe_key=key,
                    name=sp.name,
                    product_code=sp.product_code,
                    mpn=sp.mpn or "",
                    config_key=sp.config_key or "",
                    price_minor=None,
                    currency=source.currency or currency_default,
                    image_url=sp.image_url,
                    category=sp.category,
                    specs=sp.specs or "",
                    source_url=sp.url,
                    source_id=source.id,
                    status="held_pending_peer_price",
                    reason=HELD_PEER_REASON,
                )
            )
            counts["held_pending_peer_price"] += 1
            continue

        # Have peer price — use peer content for sellable offer when available
        chosen_peer = decision.chosen
        sell_name = chosen_peer.name or sp.name
        sell_image = chosen_peer.image_url or sp.image_url
        sell_specs = chosen_peer.specs or sp.specs or ""
        sell_url = chosen_peer.url or sp.url
        # Still record Global as discovery origin; retail URL from peer
        peer_source = (
            db.get(Source, chosen_peer.source_id) if chosen_peer.source_id else source
        )

        status, reason, catalog_id = _write_new_product(
            db,
            adapter,
            store_on=store_on,
            source=peer_source or source,
            name=sell_name,
            price_minor=decision.new_price_minor,
            product_code=chosen_peer.product_code or sp.product_code,
            mpn=sp.mpn or chosen_peer.mpn,
            config_key=sp.config_key or chosen_peer.config_key,
            image=sell_image,
            category=sp.category or chosen_peer.category,
            specs=sell_specs,
            source_url=sell_url,
            currency=currency_default,
            also_link_source=(source, sp.url),
        )
        db.add(
            NewProductResult(
                run_id=run.id,
                dedupe_key=key,
                name=sell_name,
                product_code=chosen_peer.product_code or sp.product_code,
                mpn=sp.mpn or "",
                config_key=sp.config_key or "",
                price_minor=decision.new_price_minor,
                currency=currency_default,
                image_url=sell_image,
                category=sp.category,
                specs=sell_specs,
                source_url=sell_url,
                source_id=source.id,
                status=status,
                reason=reason + "; discovery content from Global/Smart with peer price",
                catalog_product_id=catalog_id,
            )
        )
        if status == "written":
            counts["new_written"] += 1
        elif status == "pending_store":
            counts["new_pending"] += 1
        else:
            counts["new_failed"] += 1


def _upsert_listing(db: Session, source: Source, sp, run_id: int) -> Listing:
    url = normalize_url(sp.url) or sp.url
    listing = (
        db.query(Listing)
        .filter(Listing.source_id == source.id, Listing.canonical_url == url)
        .one_or_none()
    )
    if listing is None:
        listing = Listing(source_id=source.id, canonical_url=url)
        db.add(listing)
    listing.name = sp.name
    listing.price_minor = sp.price_minor
    listing.product_code = sp.product_code or ""
    listing.mpn = sp.mpn or ""
    listing.config_key = sp.config_key or ""
    listing.image_url = sp.image_url or ""
    listing.category = sp.category or ""
    listing.specs = sp.specs or ""
    listing.in_stock = sp.in_stock
    listing.last_seen_run_id = run_id
    return listing


def _ensure_source_link(db: Session, product_id: int, source_id: int, url: str) -> None:
    link = (
        db.query(ProductSourceLink)
        .filter_by(product_id=product_id, source_id=source_id)
        .one_or_none()
    )
    if link is None:
        db.add(ProductSourceLink(product_id=product_id, source_id=source_id, url=url or ""))
    elif url and not link.url:
        link.url = url


def _write_price(adapter, *, store_on: bool, product: Product, new_price: int) -> tuple[str, str]:
    if not store_on:
        return "pending_store", API_OFF_REASON
    if not product.external_id:
        return "failed", "store write failed: product has no external_id"
    result = adapter.update_price(
        external_id=product.external_id,
        price_minor=new_price,
        currency=product.currency or "BDT",
        product_code=product.product_code,
        name=product.name,
    )
    if result.ok:
        return "written", f"store update ok (HTTP {result.status_code})"
    return "failed", f"store write failed: HTTP {result.status_code}: {result.message}"


def _write_stock(adapter, *, store_on: bool, product: Product, in_stock: bool) -> tuple[str, str]:
    if not store_on:
        return "pending_store", API_OFF_REASON + "; would set out of stock"
    if not product.external_id:
        return "failed", "stock write failed: product has no external_id"
    result = adapter.update_stock(external_id=product.external_id, in_stock=in_stock)
    if result.ok:
        return "written", f"store stock update ok (HTTP {result.status_code})"
    return "failed", f"store stock failed: HTTP {result.status_code}: {result.message}"


def _write_new_product(
    db: Session,
    adapter: StoreAdapter,
    *,
    store_on: bool,
    source: Source,
    name: str,
    price_minor: int,
    product_code: str,
    mpn: str,
    config_key: str,
    image: str,
    category: str,
    specs: str,
    source_url: str,
    currency: str,
    also_link_source: tuple[Source, str] | None = None,
) -> tuple[str, str, int | None]:
    product = None
    if mpn:
        product = db.query(Product).filter(Product.mpn == mpn).one_or_none()
    if product is None:
        product = Product(
            product_code=product_code or "",
            mpn=mpn or "",
            config_key=config_key or "",
            name=name,
            price_minor=price_minor or 0,
            currency=currency,
            category=category or "",
            image_url=image or "",
            specs=specs or "",
            in_stock=True,
        )
        db.add(product)
        db.flush()
    db.add(
        ProductSourceLink(product_id=product.id, source_id=source.id, url=source_url or "")
    )
    if also_link_source:
        src, url = also_link_source
        _ensure_source_link(db, product.id, src.id, url)

    if not store_on:
        return "pending_store", API_OFF_REASON, product.id

    result = adapter.create_product(
        name=name,
        price_minor=price_minor or 0,
        product_code=product_code or "",
        image=image or "",
        category=category or "",
        source_url=source_url or "",
        currency=currency,
        mpn=mpn or "",
        specs=specs or "",
    )
    if result.ok:
        ext = (result.data or {}).get("external_id")
        if ext:
            product.external_id = str(ext)
        return "written", f"store create ok (HTTP {result.status_code})", product.id
    return (
        "failed",
        f"store create failed: HTTP {result.status_code}: {result.message}",
        product.id,
    )


def retry_pending(
    db: Session,
    adapter: StoreAdapter,
    *,
    store_on: bool,
    run_id: int,
    counts: dict[str, int],
) -> None:
    if not store_on:
        return

    for pc in (
        db.query(PriceChange)
        .filter(PriceChange.status == "pending_store")
        .filter(PriceChange.run_id != run_id)
        .all()
    ):
        product = db.get(Product, pc.product_id) if pc.product_id else None
        if not product:
            pc.status = "failed"
            pc.reason = "pending price push failed: catalog product missing"
            counts["write_failed"] += 1
            continue
        if pc.new_price_minor is not None:
            product.price_minor = pc.new_price_minor
        status, reason = _write_price(
            adapter, store_on=True, product=product, new_price=product.price_minor
        )
        pc.status = status
        pc.reason = reason
        if status == "written":
            counts["prices_written"] += 1
            counts["pending_retried"] = counts.get("pending_retried", 0) + 1
        else:
            counts["write_failed"] += 1

    for np in (
        db.query(NewProductResult)
        .filter(NewProductResult.status == "pending_store")
        .filter(NewProductResult.run_id != run_id)
        .all()
    ):
        result = adapter.create_product(
            name=np.name,
            price_minor=np.price_minor or 0,
            product_code=np.product_code or "",
            image=np.image_url or "",
            category=np.category or "",
            source_url=np.source_url or "",
            currency=np.currency or "BDT",
            mpn=np.mpn or "",
            specs=np.specs or "",
        )
        if result.ok:
            np.status = "written"
            np.reason = f"store create ok (HTTP {result.status_code})"
            ext = (result.data or {}).get("external_id")
            if ext and np.catalog_product_id:
                product = db.get(Product, np.catalog_product_id)
                if product:
                    product.external_id = str(ext)
            counts["new_written"] += 1
            counts["pending_retried"] = counts.get("pending_retried", 0) + 1
        else:
            np.status = "failed"
            np.reason = f"store create failed: HTTP {result.status_code}: {result.message}"
            counts["new_failed"] += 1


def push_pending(db: Session, store_client=None) -> dict[str, Any]:
    store_cfg = get_store_api(db)
    adapter = StoreAdapter(store_cfg, client=store_client)
    counts: dict[str, Any] = defaultdict(int)
    if not adapter.enabled:
        if store_client is None:
            adapter.close()
        return {"error": 1, "message": "store API is not enabled"}

    run = Run(status="running", counts={}, started_at=_now())
    db.add(run)
    db.commit()
    db.refresh(run)
    retry_pending(db, adapter, store_on=True, run_id=run.id, counts=counts)
    run.counts = dict(counts)
    run.status = "ok"
    run.finished_at = _now()
    run.report_html = (
        "<h1>Push pending</h1><p>Flushed pending_store items to the store API.</p>"
        + f"<pre>{dict(counts)}</pre>"
    )
    db.commit()
    if store_client is None:
        adapter.close()
    return dict(counts)


def build_report_html(db: Session, run_id: int) -> str:
    run = db.get(Run, run_id)
    if not run:
        return "<p>Run not found.</p>"
    changes = db.query(PriceChange).filter_by(run_id=run_id).order_by(PriceChange.id).all()
    news = (
        db.query(NewProductResult).filter_by(run_id=run_id).order_by(NewProductResult.id).all()
    )
    reviews = (
        db.query(IdentityReview).filter_by(run_id=run_id).order_by(IdentityReview.id).all()
    )
    errors = db.query(PageError).filter_by(run_id=run_id).all()

    def row_price(pc: PriceChange) -> str:
        return (
            f"<tr><td>{_esc(pc.product_name)}</td><td>{_esc(pc.product_code)}</td>"
            f"<td>{format_money_label(pc.old_price_minor, pc.currency)}</td>"
            f"<td>{format_money_label(pc.new_price_minor, pc.currency)}</td>"
            f"<td><a href=\"{_esc(pc.source_url)}\">{_esc(pc.source_url) or '—'}</a></td>"
            f"<td>{_esc(pc.status)}</td><td>{_esc(pc.reason)}</td></tr>"
        )

    def row_new(np: NewProductResult) -> str:
        return (
            f"<tr><td>{_esc(np.name)}</td><td>{_esc(np.mpn or np.product_code)}</td>"
            f"<td>{format_money_label(np.price_minor, np.currency)}</td>"
            f"<td><a href=\"{_esc(np.source_url)}\">{_esc(np.source_url) or '—'}</a></td>"
            f"<td>{_esc(np.status)}</td><td>{_esc(np.reason)}</td></tr>"
        )

    parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Price Lagbe Report</title>",
        "<style>body{font-family:system-ui,sans-serif;margin:1.5rem} table{border-collapse:collapse;width:100%}"
        "th,td{border:1px solid #ccc;padding:.4rem .5rem;text-align:left;font-size:.9rem}"
        "th{background:#f4f4f4}</style></head><body>",
        f"<h1>Price Lagbe — Run #{run.id}</h1>",
        f"<p>Started: {run.started_at} · Finished: {run.finished_at} · Status: {_esc(run.status)}</p>",
        f"<p>Counts: {_esc(str(run.counts))}</p>",
        "<h2>Price changes</h2>",
    ]
    if not changes:
        parts.append("<p>No price change rows.</p>")
    else:
        parts.append(
            "<table><thead><tr><th>Product</th><th>Code</th><th>Old price</th>"
            "<th>New price</th><th>Source link</th><th>Result</th><th>Reason</th></tr></thead><tbody>"
        )
        parts.extend(row_price(pc) for pc in changes)
        parts.append("</tbody></table>")

    parts.append("<h2>New products / discovery</h2>")
    if not news:
        parts.append("<p>No new product rows.</p>")
    else:
        parts.append(
            "<table><thead><tr><th>Name</th><th>MPN/Code</th><th>Price</th>"
            "<th>Source link</th><th>Result</th><th>Reason</th></tr></thead><tbody>"
        )
        parts.extend(row_new(n) for n in news)
        parts.append("</tbody></table>")

    parts.append("<h2>Identity review</h2>")
    if not reviews:
        parts.append("<p>No uncertain identity rows.</p>")
    else:
        parts.append("<ul>")
        for r in reviews:
            parts.append(
                f"<li>{_esc(r.listing_name)} ({_esc(r.listing_mpn)}) vs "
                f"{_esc(r.candidate_name)} ({_esc(r.candidate_mpn)}) — {_esc(r.reason)} "
                f"<a href=\"{_esc(r.listing_url)}\">link</a></li>"
            )
        parts.append("</ul>")

    parts.append("<h2>Page errors</h2>")
    if not errors:
        parts.append("<p>No page errors.</p>")
    else:
        parts.append("<ul>")
        for e in errors:
            parts.append(f"<li>{_esc(e.url)} — {_esc(e.reason)}</li>")
        parts.append("</ul>")

    parts.append("</body></html>")
    return "\n".join(parts)


def _esc(text: str | None) -> str:
    if text is None:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
