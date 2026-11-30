"""Price Lagbe FastAPI application — one process on port 8741."""

from __future__ import annotations

import csv
import io
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload

from app.config import get_env
from app.db import SessionLocal, engine, get_db
from app.demo import load_demo_and_run
from app.models import (
    SOURCE_SLOTS,
    IdentityReview,
    NewProductResult,
    PriceChange,
    Product,
    ProductSourceLink,
    Run,
    Source,
    SourceCategory,
)
from app.money import Money, major_to_minor
from app.pipeline import push_pending, run_sync
from app.scheduler import reload_schedule, shutdown_scheduler, start_scheduler
from app.settings_store import (
    get_email,
    get_price_rule,
    get_schedule,
    get_store_api,
    seed_defaults,
    set_setting,
)
from app.store_adapter import StoreAdapter, format_money_label

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=str(BASE / "templates"))
TEMPLATES.env.globals["money"] = format_money_label


def _scheduled_run() -> None:
    db = SessionLocal()
    try:
        run_sync(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create tables if needed (also support alembic); seed defaults
    from app.db import Base
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_defaults(db)
        schedule = get_schedule(db)
    finally:
        db.close()
    start_scheduler(_scheduled_run, schedule)
    yield
    shutdown_scheduler()


app = FastAPI(title="Price Lagbe", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")
app.mount(
    "/demo",
    StaticFiles(directory=str(BASE / "fixtures")),
    name="demo",
)


def _redirect(url: str, flash: str = "", flash_type: str = "") -> RedirectResponse:
    if flash:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}flash={quote(flash)}&flash_type={quote(flash_type)}"
    return RedirectResponse(url, status_code=303)


def _flash_from_request(request: Request) -> dict[str, str]:
    return {
        "flash": request.query_params.get("flash", ""),
        "flash_type": request.query_params.get("flash_type", ""),
    }


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    last_run = db.query(Run).order_by(Run.id.desc()).first()
    counts = dict(last_run.counts or {}) if last_run else {}
    not_written = (
        counts.get("pending_store", 0)
        + counts.get("new_pending", 0)
        + counts.get("write_failed", 0)
        + counts.get("new_failed", 0)
        + counts.get("not_updated", 0)
        + counts.get("held_pending_peer_price", 0)
        + counts.get("needs_review", 0)
        + counts.get("out_of_stock", 0)
    )
    return TEMPLATES.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "nav": "dashboard",
            "last_run": last_run,
            "counts": counts,
            "not_written": not_written,
            **_flash_from_request(request),
        },
    )


@app.post("/actions/run-now")
def action_run_now(db: Session = Depends(get_db)):
    run = run_sync(db)
    return _redirect("/", f"Run #{run.id} finished with status {run.status}", "ok")


@app.post("/actions/load-demo")
def action_load_demo(request: Request, db: Session = Depends(get_db)):
    env = get_env()
    # Prefer request base URL so fixture links resolve; file fetcher does not need network
    base = str(request.base_url).rstrip("/") or env.demo_base_url
    run = load_demo_and_run(db, base)
    return _redirect("/", f"Demo run #{run.id} finished with status {run.status}", "ok")


@app.post("/actions/push-pending")
def action_push_pending(db: Session = Depends(get_db)):
    store = get_store_api(db)
    if not store.get("enabled"):
        return _redirect("/", "Store API is not enabled — nothing was pushed", "error")
    counts = push_pending(db)
    return _redirect("/", f"Push pending complete: {counts}", "ok")


@app.get("/sources", response_class=HTMLResponse)
def sources_page(request: Request, db: Session = Depends(get_db)):
    sources = db.query(Source).order_by(Source.slot).all()
    categories: dict[int, list] = {}
    for s in sources:
        categories[s.id] = (
            db.query(SourceCategory).filter_by(source_id=s.id).order_by(SourceCategory.id).all()
        )
    return TEMPLATES.TemplateResponse(
        "sources.html",
        {
            "request": request,
            "nav": "sources",
            "sources": sources,
            "categories": categories,
            **_flash_from_request(request),
        },
    )


@app.post("/sources")
async def sources_save(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    for slot in SOURCE_SLOTS:
        sid = form.get(f"source_id_{slot}")
        source = db.get(Source, int(sid)) if sid else None
        if not source:
            continue
        source.name = str(form.get(f"name_{slot}") or "")
        source.role = str(form.get(f"role_{slot}") or "price_peer")
        source.enabled = form.get(f"enabled_{slot}") == "1"
        source.currency = str(form.get(f"currency_{slot}") or "BDT")
        source.number_format = str(form.get(f"number_format_{slot}") or "en")
        source.delay_ms = int(form.get(f"delay_ms_{slot}") or 0)
        source.page_limit = int(form.get(f"page_limit_{slot}") or 1)
        source.sel_card = str(form.get(f"sel_card_{slot}") or "")
        source.sel_title = str(form.get(f"sel_title_{slot}") or "")
        source.sel_price = str(form.get(f"sel_price_{slot}") or "")
        source.sel_link = str(form.get(f"sel_link_{slot}") or "")
        source.sel_image = str(form.get(f"sel_image_{slot}") or "")
        source.sel_code = str(form.get(f"sel_code_{slot}") or "")
        source.sel_mpn = str(form.get(f"sel_mpn_{slot}") or "")
        source.sel_stock = str(form.get(f"sel_stock_{slot}") or "")
        source.sel_cpu = str(form.get(f"sel_cpu_{slot}") or "")
        source.sel_ram = str(form.get(f"sel_ram_{slot}") or "")
        source.sel_storage = str(form.get(f"sel_storage_{slot}") or "")
        source.sel_specs = str(form.get(f"sel_specs_{slot}") or "")
        source.sel_next_page = str(form.get(f"sel_next_page_{slot}") or "")

        # existing categories
        idx = 0
        while True:
            cid = form.get(f"cat_id_{slot}_{idx}")
            if cid is None:
                break
            cat = db.get(SourceCategory, int(cid))
            if cat and form.get(f"cat_delete_{slot}_{idx}") == "1":
                db.delete(cat)
            elif cat:
                cat.name = str(form.get(f"cat_name_{slot}_{idx}") or "")
                cat.category_url = str(form.get(f"cat_url_{slot}_{idx}") or "")
                cat.search_url = str(form.get(f"cat_search_{slot}_{idx}") or "")
            idx += 1

        new_name = str(form.get(f"cat_name_{slot}_new") or "").strip()
        new_url = str(form.get(f"cat_url_{slot}_new") or "").strip()
        new_search = str(form.get(f"cat_search_{slot}_new") or "").strip()
        if new_name or new_url or new_search:
            db.add(
                SourceCategory(
                    source_id=source.id,
                    name=new_name,
                    category_url=new_url,
                    search_url=new_search,
                )
            )
    db.commit()
    return _redirect("/sources", "Sources saved", "ok")


@app.get("/catalog", response_class=HTMLResponse)
def catalog_page(request: Request, db: Session = Depends(get_db)):
    products = (
        db.query(Product)
        .options(joinedload(Product.source_links).joinedload(ProductSourceLink.source))
        .order_by(Product.id)
        .all()
    )
    return TEMPLATES.TemplateResponse(
        "catalog.html",
        {
            "request": request,
            "nav": "catalog",
            "products": products,
            **_flash_from_request(request),
        },
    )


@app.post("/catalog/{product_id}/pause")
def catalog_pause(product_id: int, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if product:
        product.paused = not product.paused
        db.commit()
    return _redirect("/catalog", "Product pause updated", "ok")


@app.get("/catalog/export")
def catalog_export(db: Session = Depends(get_db)):
    products = (
        db.query(Product)
        .options(joinedload(Product.source_links))
        .order_by(Product.id)
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "sku",
            "mpn",
            "config_key",
            "name",
            "price",
            "cost",
            "category",
            "source_url_a",
            "source_url_b",
            "source_url_c",
            "source_url_d",
        ]
    )
    for p in products:
        urls = {slot: "" for slot in SOURCE_SLOTS}
        for link in p.source_links:
            src = db.get(Source, link.source_id)
            if src and src.slot in urls:
                urls[src.slot] = link.url
        price = Money(p.price_minor, p.currency).format_major().replace(",", "")
        cost = (
            Money(p.cost_minor, p.currency).format_major().replace(",", "")
            if p.cost_minor is not None
            else ""
        )
        writer.writerow(
            [
                p.product_code,
                p.mpn,
                p.config_key,
                p.name,
                price,
                cost,
                p.category,
                urls["a"],
                urls["b"],
                urls["c"],
                urls["d"],
            ]
        )
    data = buf.getvalue().encode("utf-8")
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=catalog.csv"},
    )


@app.post("/catalog/import")
async def catalog_import(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw))
    sources = {s.slot: s for s in db.query(Source).all()}
    count = 0
    for row in reader:
        sku = (row.get("sku") or "").strip()
        name = (row.get("name") or "").strip()
        if not sku and not name:
            continue
        price_s = (row.get("price") or "0").strip() or "0"
        cost_s = (row.get("cost") or "").strip()
        try:
            price_minor = major_to_minor(price_s, "en")
        except ValueError:
            price_minor = 0
        cost_minor = None
        if cost_s:
            try:
                cost_minor = major_to_minor(cost_s, "en")
            except ValueError:
                cost_minor = None
        product = None
        if sku:
            product = db.query(Product).filter_by(product_code=sku).one_or_none()
        if product is None:
            product = Product(product_code=sku)
            db.add(product)
            db.flush()
        product.name = name
        product.mpn = (row.get("mpn") or "").strip()
        product.config_key = (row.get("config_key") or "").strip()
        product.price_minor = price_minor
        product.cost_minor = cost_minor
        product.category = (row.get("category") or "").strip()
        product.currency = "BDT"
        for slot in SOURCE_SLOTS:
            src = sources.get(slot)
            if not src:
                continue
            url = (row.get(f"source_url_{slot}") or "").strip()
            link = (
                db.query(ProductSourceLink)
                .filter_by(product_id=product.id, source_id=src.id)
                .one_or_none()
            )
            if url:
                if link is None:
                    db.add(
                        ProductSourceLink(
                            product_id=product.id, source_id=src.id, url=url
                        )
                    )
                else:
                    link.url = url
            elif link is not None:
                db.delete(link)
        count += 1
    db.commit()
    return _redirect("/catalog", f"Imported {count} rows", "ok")


@app.get("/review", response_class=HTMLResponse)
def review_page(request: Request, db: Session = Depends(get_db)):
    reviews = (
        db.query(IdentityReview)
        .filter_by(status="open")
        .order_by(IdentityReview.id.desc())
        .all()
    )
    return TEMPLATES.TemplateResponse(
        "review.html",
        {
            "request": request,
            "nav": "review",
            "reviews": reviews,
            **_flash_from_request(request),
        },
    )


@app.post("/review/{review_id}/same")
def review_same(review_id: int, db: Session = Depends(get_db)):
    from datetime import datetime, timezone

    r = db.get(IdentityReview, review_id)
    if r and r.status == "open" and r.candidate_product_id and r.source_id:
        _ensure = __import__("app.pipeline", fromlist=["_ensure_source_link"])._ensure_source_link
        _ensure(db, r.candidate_product_id, r.source_id, r.listing_url)
        product = db.get(Product, r.candidate_product_id)
        if product:
            if r.listing_mpn and not product.mpn:
                product.mpn = r.listing_mpn
            if r.listing_config_key and not product.config_key:
                product.config_key = r.listing_config_key
        r.status = "resolved_same"
        r.resolved_at = datetime.now(timezone.utc)
        db.commit()
    return _redirect("/review", "Linked as same product", "ok")


@app.post("/review/{review_id}/new")
def review_new(review_id: int, db: Session = Depends(get_db)):
    from datetime import datetime, timezone

    r = db.get(IdentityReview, review_id)
    if r and r.status == "open":
        product = Product(
            name=r.listing_name,
            mpn=r.listing_mpn or "",
            config_key=r.listing_config_key or "",
            price_minor=r.price_minor or 0,
            currency="BDT",
            in_stock=True,
        )
        db.add(product)
        db.flush()
        if r.source_id:
            db.add(
                ProductSourceLink(
                    product_id=product.id,
                    source_id=r.source_id,
                    url=r.listing_url or "",
                )
            )
        r.status = "resolved_new"
        r.resolved_at = datetime.now(timezone.utc)
        db.commit()
    return _redirect("/review", "Created as new product", "ok")


@app.post("/review/{review_id}/dismiss")
def review_dismiss(review_id: int, db: Session = Depends(get_db)):
    from datetime import datetime, timezone

    r = db.get(IdentityReview, review_id)
    if r and r.status == "open":
        r.status = "dismissed"
        r.resolved_at = datetime.now(timezone.utc)
        db.commit()
    return _redirect("/review", "Review dismissed", "ok")


@app.get("/activity", response_class=HTMLResponse)
def activity_page(request: Request, db: Session = Depends(get_db)):
    rows: list[dict[str, Any]] = []
    for pc in db.query(PriceChange).order_by(PriceChange.id.desc()).limit(200).all():
        rows.append(
            {
                "when": pc.created_at,
                "kind": "price",
                "name": pc.product_name,
                "code": pc.product_code,
                "old_price": format_money_label(pc.old_price_minor, pc.currency),
                "new_price": format_money_label(pc.new_price_minor, pc.currency),
                "source_url": pc.source_url,
                "status": pc.status,
                "reason": pc.reason,
            }
        )
    for np in db.query(NewProductResult).order_by(NewProductResult.id.desc()).limit(200).all():
        rows.append(
            {
                "when": np.created_at,
                "kind": "new product",
                "name": np.name,
                "code": np.product_code,
                "old_price": "—",
                "new_price": format_money_label(np.price_minor, np.currency),
                "source_url": np.source_url,
                "status": np.status,
                "reason": np.reason,
            }
        )
    rows.sort(key=lambda r: r["when"] or "", reverse=True)
    return TEMPLATES.TemplateResponse(
        "activity.html",
        {
            "request": request,
            "nav": "activity",
            "rows": rows[:300],
            **_flash_from_request(request),
        },
    )


@app.get("/runs", response_class=HTMLResponse)
def runs_page(request: Request, db: Session = Depends(get_db)):
    runs = db.query(Run).order_by(Run.id.desc()).limit(100).all()
    return TEMPLATES.TemplateResponse(
        "runs.html",
        {"request": request, "nav": "runs", "runs": runs, **_flash_from_request(request)},
    )


@app.get("/runs/{run_id}", response_class=HTMLResponse)
def run_report(run_id: int, request: Request, db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    return TEMPLATES.TemplateResponse(
        "report.html",
        {"request": request, "nav": "report", "run": run, **_flash_from_request(request)},
    )


@app.get("/report", response_class=HTMLResponse)
def latest_report(request: Request, db: Session = Depends(get_db)):
    run = db.query(Run).order_by(Run.id.desc()).first()
    return TEMPLATES.TemplateResponse(
        "report.html",
        {"request": request, "nav": "report", "run": run, **_flash_from_request(request)},
    )


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)):
    return TEMPLATES.TemplateResponse(
        "settings.html",
        {
            "request": request,
            "nav": "settings",
            "store": get_store_api(db),
            "schedule": get_schedule(db),
            "email": get_email(db),
            "rule": get_price_rule(db),
            "test_result": None,
            **_flash_from_request(request),
        },
    )


def _opt_int(val: str | None):
    if val is None or str(val).strip() == "":
        return None
    return int(val)


def _opt_float(val: str | None):
    if val is None or str(val).strip() == "":
        return None
    return float(val)


@app.post("/settings")
async def settings_save(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    store = get_store_api(db)
    store.update(
        {
            "enabled": form.get("store_enabled") == "1",
            "base_url": str(form.get("store_base_url") or ""),
            "auth_type": str(form.get("store_auth_type") or "none"),
            "header_name": str(form.get("store_header_name") or "Authorization"),
            "token_env": str(form.get("store_token_env") or "STORE_API_TOKEN"),
            "list_method": str(form.get("store_list_method") or "GET"),
            "list_path": str(form.get("store_list_path") or "/products"),
            "list_json_path": str(form.get("store_list_json_path") or "products"),
            "map_code": str(form.get("store_map_code") or "sku"),
            "map_name": str(form.get("store_map_name") or "name"),
            "map_price": str(form.get("store_map_price") or "price"),
            "map_cost": str(form.get("store_map_cost") or "cost"),
            "map_external_id": str(form.get("store_map_external_id") or "id"),
            "update_method": str(form.get("store_update_method") or "PUT"),
            "update_path": str(form.get("store_update_path") or "/products/{external_id}/price"),
            "update_body": str(form.get("store_update_body") or '{"price": {price}}'),
            "create_method": str(form.get("store_create_method") or "POST"),
            "create_path": str(form.get("store_create_path") or "/products"),
            "create_body": str(form.get("store_create_body") or ""),
            "stock_method": str(form.get("store_stock_method") or "PUT"),
            "stock_path": str(form.get("store_stock_path") or "/products/{external_id}/stock"),
            "stock_body": str(form.get("store_stock_body") or '{"in_stock": {in_stock}}'),
            "content_method": str(form.get("store_content_method") or "PUT"),
            "content_path": str(form.get("store_content_path") or "/products/{external_id}"),
            "content_body": str(form.get("store_content_body") or ""),
        }
    )
    set_setting(db, "store_api", store)

    schedule = {
        "weekday": str(form.get("sched_weekday") or "sun"),
        "hour": int(form.get("sched_hour") or 2),
        "minute": int(form.get("sched_minute") or 0),
        "timezone": str(form.get("sched_timezone") or "Asia/Dhaka"),
    }
    set_setting(db, "schedule", schedule)
    reload_schedule(schedule)

    email = {
        "enabled": form.get("email_enabled") == "1",
        "smtp_host": str(form.get("email_smtp_host") or ""),
        "smtp_port": int(form.get("email_smtp_port") or 587),
        "smtp_user": str(form.get("email_smtp_user") or ""),
        "smtp_password_env": str(form.get("email_smtp_password_env") or "SMTP_PASSWORD"),
        "from_address": str(form.get("email_from_address") or ""),
        "to_address": str(form.get("email_to_address") or ""),
        "use_tls": form.get("email_use_tls") == "1",
    }
    set_setting(db, "email", email)

    rule = {
        "currency": str(form.get("rule_currency") or "BDT"),
        "ignore_delta_minor": int(form.get("rule_ignore_delta_minor") or 1),
        "min_price_minor": _opt_int(str(form.get("rule_min_price_minor") or "")),
        "margin_percent": _opt_float(str(form.get("rule_margin_percent") or "")),
    }
    set_setting(db, "price_rule", rule)

    return _redirect("/settings", "Settings saved", "ok")


@app.post("/settings/test-store")
def settings_test_store(request: Request, db: Session = Depends(get_db)):
    cfg = get_store_api(db)
    adapter = StoreAdapter(cfg)
    result = adapter.test_connection()
    adapter.close()
    return TEMPLATES.TemplateResponse(
        "settings.html",
        {
            "request": request,
            "nav": "settings",
            "store": cfg,
            "schedule": get_schedule(db),
            "email": get_email(db),
            "rule": get_price_rule(db),
            "test_result": result,
            "flash": "Test connection finished",
            "flash_type": "ok" if result.ok else "error",
        },
    )


@app.get("/health")
def health():
    return {"ok": True, "service": "price-lagbe"}


def create_app() -> FastAPI:
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=get_env().app_port, reload=False)
