"""Price Lagbe v2 — approve-before-write admin.

Pages:  Home · Update prices · Find new products · Fix product details · History · Setup
Nothing is written to the website until you approve it on a run's page.
"""

from __future__ import annotations

import logging
import math
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import __version__
from app import db as dbmod
from app import jobs, startech
from app.db import Base, get_db
from app.mis_api import MisApi, friendly_error
from app.paths import read_saved_key, save_key
from app.models import (
    FAILED,
    G_CHECK,
    G_EXISTS,
    G_MAYBE,
    G_NEW,
    KIND_FIX,
    KIND_NEW,
    KIND_PRICES,
    PAUSED,
    R_DONE,
    READY,
    SEARCHING,
    STOPPED,
    WRITING,
    Job,
    JobItem,
)
from app.settings_store import (
    get_categories,
    get_pages,
    get_shops,
    get_website,
    save_categories,
    set_setting,
)
from app.logsetup import LOG_FILE, setup_logging, tail
from app.ui import GROUP_ORDER, GROUPS, KINDS, age_hours, register

setup_logging()
logger = logging.getLogger(__name__)
BASE = Path(__file__).parent
PAGE_SIZE = 50


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Price Lagbe starting (database %s)", dbmod.engine.url.render_as_string(hide_password=True))
    Base.metadata.create_all(bind=dbmod.engine)
    dbmod.upgrade_schema(dbmod.engine)
    pause_interrupted_runs()
    yield


def pause_interrupted_runs() -> None:
    """Runs cut off by closing the app or a shutdown: pause them so they can be resumed."""
    s = dbmod.SessionLocal()
    try:
        for job in s.query(Job).filter(Job.status.in_([SEARCHING, WRITING])).all():
            state = dict(job.state or {})
            if state.get("phase") in ("search", "write"):
                job.status = PAUSED
                state["paused_reason"] = (
                    "Price Lagbe was closed (or the computer shut down) while this was running. "
                    "Press Resume to continue where it stopped."
                )
                job.state = state
                logger.info("job %s was interrupted during %s - now paused", job.id, state["phase"])
            elif job.status == SEARCHING:
                job.status = FAILED
                job.error = "Stopped before finishing (the app was closed). Start a new run."
            else:
                job.status = READY
            job.progress = ""
        s.commit()
    finally:
        s.close()


app = FastAPI(title="Price Lagbe", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")
register(templates.env)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    logger.exception("unexpected error on %s %s", request.method, request.url.path)
    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Something went wrong</title>"
        "<link rel='stylesheet' href='/static/style.css?v=12'></head><body><main class='shell'>"
        "<h1>Something went wrong</h1><p class='lead'>Price Lagbe hit an unexpected error. Nothing was written "
        "to your website by this page.</p><p>The details are in the log. Please "
        "<a class='btn btn-primary' href='/support/file'>save the support file</a> and send it.</p>"
        "<p><a href='/'>Back to Home</a></p></main></body></html>"
    )
    return HTMLResponse(html, status_code=500)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    import time as _t

    path = request.url.path
    if path.startswith("/static") or path.endswith("/status"):
        return await call_next(request)
    started = _t.monotonic()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("page %s %s CRASHED", request.method, path)
        raise
    level = logging.WARNING if response.status_code >= 500 else logging.DEBUG
    logger.log(level, "page %s %s%s -> %s (%.0f ms)", request.method, path,
               "?" + request.url.query if request.url.query else "", response.status_code,
               (_t.monotonic() - started) * 1000)
    return response


def make_tools(db: Session) -> jobs.Tools:
    """Replaced in tests."""
    shops = get_shops(db)
    return jobs.Tools(
        api=MisApi.from_settings(get_website(db)),
        delay_s=float(shops["startech"].get("delay_s", 1.0)),
    )


app.state.make_tools = make_tools
app.state.run_inline = False  # tests run jobs in the request thread


def _page(request: Request, db: Session, name: str, **ctx):
    active = jobs.active_job_id()
    return templates.TemplateResponse(
        request,
        name,
        {
            "active_job": db.get(Job, active) if active else None,
            "flash": request.query_params.get("msg", ""),
            "flash_type": request.query_params.get("type", "ok"),
            "site_url": get_website(db)["base_url"],
            "app_version": __version__,
            **ctx,
        },
    )


def _redirect(url: str, msg: str = "", kind: str = "ok") -> RedirectResponse:
    if msg:
        url += ("&" if "?" in url else "?") + urlencode({"msg": msg, "type": kind})
    return RedirectResponse(url, status_code=303)


def _start_thread(job_id: int, work) -> None:
    def runner():
        s = dbmod.SessionLocal()
        try:
            job = s.get(Job, job_id)
            work(s, job)
        except Exception:  # noqa: BLE001
            logger.exception("background job %s crashed", job_id)
        finally:
            s.close()
            jobs.release(job_id)

    if app.state.run_inline:
        runner()
    else:
        threading.Thread(target=runner, daemon=True).start()


def _category_tree(db: Session) -> list[dict]:
    cats = get_categories(db)
    pages = get_pages(db).get("startech", {})
    parents = sorted([c for c in cats if not c.get("parent_id")], key=lambda c: (c["display_order"], c["name"]))
    tree = []
    for p in parents:
        kids = sorted(
            [c for c in cats if c.get("parent_id") == p["id"]], key=lambda c: (c["display_order"], c["name"])
        )
        tree.append(
            {
                **p,
                "page": pages.get(str(p["id"]), ""),
                "children": [{**k, "page": pages.get(str(k["id"]), "")} for k in kids],
            }
        )
    return tree


def _refresh_categories(db: Session) -> tuple[bool, str]:
    api = app.state.make_tools(db).api
    try:
        items = api.categories()
    except Exception as exc:  # noqa: BLE001
        return False, friendly_error(exc)
    finally:
        api.close()
    if not items:
        return False, "The website returned no categories."
    save_categories(db, items)
    return True, f"Read {len(items)} categories from the website."


# ---------------------------------------------------------------------------
# Home / history
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    recent = db.query(Job).order_by(Job.id.desc()).limit(6).all()
    website = get_website(db)
    api = MisApi.from_settings(website)
    return _page(request, db, "home.html", nav="home", recent=recent, website=website, has_token=bool(api.token))


@app.get("/history", response_class=HTMLResponse)
def history(request: Request, db: Session = Depends(get_db)):
    runs = db.query(Job).order_by(Job.id.desc()).limit(200).all()
    return _page(request, db, "history.html", nav="history", runs=runs)


@app.get("/status")
def status(db: Session = Depends(get_db)):
    active = jobs.active_job_id()
    job = db.get(Job, active) if active else None
    return JSONResponse({"busy": bool(active), "job_id": active, "progress": job.progress if job else ""})


# ---------------------------------------------------------------------------
# Start a run
# ---------------------------------------------------------------------------


@app.get("/start/{kind}", response_class=HTMLResponse)
def start_form(kind: str, request: Request, db: Session = Depends(get_db)):
    if kind not in KINDS:
        return _redirect("/", "Unknown action.", "error")
    error = ""
    if not get_categories(db):
        ok, message = _refresh_categories(db)
        if not ok:
            error = "Could not read your website's categories: " + message
    return _page(
        request, db, "start.html", nav=kind, kind=kind, tree=_category_tree(db), shops=get_shops(db), error=error
    )


@app.post("/start/{kind}")
async def start_run(kind: str, request: Request, db: Session = Depends(get_db)):
    if kind not in KINDS:
        return _redirect("/", "Unknown action.", "error")
    form = await request.form()
    pages = get_pages(db).get("startech", {})
    if not get_categories(db):
        _refresh_categories(db)
    names = {c["id"]: c["name"] for c in get_categories(db)}
    ids: list[int] = []
    for raw in form.getlist("category"):
        try:
            cid = int(raw)
        except ValueError:
            continue
        if cid in names and str(cid) in pages and cid not in ids:
            ids.append(cid)
    # Read sub-categories before main categories, so a product listed in both
    # is filed under its sub-category.
    parent_of = {c["id"]: c.get("parent_id") for c in get_categories(db)}
    ids.sort(key=lambda i: 0 if parent_of.get(i) else 1)
    if not ids:
        return _redirect(f"/start/{kind}", "Tick at least one category that has a StarTech page.", "error")
    if "startech" not in form.getlist("shop"):
        return _redirect(f"/start/{kind}", "Tick StarTech as the source.", "error")
    if jobs.active_job_id():
        return _redirect(f"/jobs/{jobs.active_job_id()}", "Another run is still working. Wait for it to finish.", "error")

    job = Job(kind=kind, status=SEARCHING, shops=["startech"], category_ids=ids, category_names=[names[i] for i in ids])
    db.add(job)
    db.commit()
    if not jobs.try_claim(job.id):
        job.status = FAILED
        job.error = "Another run started at the same time."
        db.commit()
        return _redirect(f"/jobs/{job.id}")
    pages_snapshot = dict(pages)

    def work(s: Session, j: Job) -> None:
        tools = app.state.make_tools(s)
        try:
            jobs.search(s, j, pages_snapshot, tools)
        finally:
            tools.api.close()

    _start_thread(job.id, work)
    return _redirect(f"/jobs/{job.id}")


# ---------------------------------------------------------------------------
# A run: results and approval
# ---------------------------------------------------------------------------


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(
    job_id: int,
    request: Request,
    group: str = "",
    q: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if not job:
        return _redirect("/history", "That run no longer exists.", "error")
    order = GROUP_ORDER[job.kind]
    counts = dict(
        db.query(JobItem.group, func.count(JobItem.id)).filter(JobItem.job_id == job.id).group_by(JobItem.group).all()
    )
    if group not in order:
        group = next((g for g in order if counts.get(g) and GROUPS[g][2]), order[0])
    query = db.query(JobItem).filter(JobItem.job_id == job.id, JobItem.group == group)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter((JobItem.shop_name.ilike(like)) | (JobItem.mis_name.ilike(like)))
    total = query.count()
    pages_n = max(1, math.ceil(total / PAGE_SIZE))
    page = min(max(page, 1), pages_n)
    # Products StarTech shows without a price can't be added; list them last.
    rows = (
        query.order_by(JobItem.result.asc(), JobItem.shop_price.is_(None).asc(), JobItem.id.asc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
        .all()
    )
    done = db.query(func.count(JobItem.id)).filter(JobItem.job_id == job.id, JobItem.result == R_DONE).scalar() or 0
    failed = (
        db.query(func.count(JobItem.id)).filter(JobItem.job_id == job.id, JobItem.result == "failed").scalar() or 0
    )
    pending_in_group = _approvable(db, job, group).count()
    return _page(
        request,
        db,
        "job.html",
        nav=job.kind,
        job=job,
        group=group,
        order=order,
        counts=counts,
        rows=rows,
        total=total,
        q=q,
        page=page,
        pages_n=pages_n,
        done=done,
        failed=failed,
        pending_in_group=pending_in_group,
        stale=job.kind == KIND_PRICES and age_hours(job.searched_at) > 24,
        can_approve=GROUPS[group][2] and job.status == READY,
    )


def _approvable(db: Session, job: Job, group: str):
    """Rows in a list that "Approve all" would write."""
    q = db.query(JobItem).filter(JobItem.job_id == job.id, JobItem.group == group, JobItem.result != R_DONE)
    return q


@app.get("/jobs/{job_id}/status")
def job_status(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        return JSONResponse({"status": "missing"}, status_code=404)
    from app.jobs import CONTROL, details, percent

    pct, eta = percent(job.id)
    return JSONResponse({
        "status": job.status, "progress": job.progress, "percent": pct, "eta_s": eta,
        "details": details(job.id), "requested": CONTROL.get(job.id, ""),
    })


@app.post("/jobs/{job_id}/pause")
def pause_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job and job.status in (SEARCHING, WRITING) and jobs.active_job_id() == job.id:
        jobs.request_control(job.id, "pause")
        return _redirect(f"/jobs/{job_id}", "Pausing after the current step…")
    return _redirect(f"/jobs/{job_id}", "This run isn't running.", "error")


@app.post("/jobs/{job_id}/stop")
def stop_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        return _redirect("/history", "That run no longer exists.", "error")
    if job.status in (SEARCHING, WRITING) and jobs.active_job_id() == job.id:
        jobs.request_control(job.id, "stop")
        return _redirect(f"/jobs/{job_id}", "Stopping after the current step…")
    if job.status == PAUSED:
        phase = (job.state or {}).get("phase")
        if phase == "write":
            job.status = READY
            msg = "Stopped. What was written stays; the rest is not written (you can approve it again)."
        else:
            job.status = STOPPED
            job.error = "Stopped by you."
            jobs.clear_checkpoint(job.id)
            msg = "Search stopped."
        job.state = {}
        db.commit()
        logger.info("job %s stopped while paused (%s)", job.id, phase)
        return _redirect(f"/jobs/{job_id}", msg)
    return _redirect(f"/jobs/{job_id}", "This run isn't running.", "error")


@app.post("/jobs/{job_id}/resume")
def resume_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job or job.status != PAUSED:
        return _redirect(f"/jobs/{job_id}", "This run isn't paused.", "error")
    if not jobs.try_claim(job.id):
        return _redirect(f"/jobs/{job_id}", "Another run is working. Pause or finish it first.", "error")
    state = dict(job.state or {})
    phase = state.get("phase")
    logger.info("job %s RESUME (%s)", job.id, phase)
    if phase == "write":
        ids, options = list(state.get("pending") or []), dict(state.get("options") or {})

        def work(s: Session, j: Job) -> None:
            tools = app.state.make_tools(s)
            try:
                jobs.write(s, j, ids, tools, options)
            finally:
                tools.api.close()
    else:
        pages_snapshot = dict(state.get("pages") or get_pages(db))

        def work(s: Session, j: Job) -> None:
            tools = app.state.make_tools(s)
            try:
                jobs.search(s, j, pages_snapshot, tools)
            finally:
                tools.api.close()

    job.status = WRITING if phase == "write" else SEARCHING
    db.commit()
    _start_thread(job.id, work)
    return _redirect(f"/jobs/{job_id}", "Resumed.")


@app.post("/jobs/{job_id}/approve")
async def approve(job_id: int, request: Request, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        return _redirect("/history", "That run no longer exists.", "error")
    form = await request.form()
    group = str(form.get("group") or "")
    back = f"/jobs/{job.id}?" + urlencode({"group": group, "q": form.get("q") or "", "page": form.get("page") or 1})
    if job.status == PAUSED:
        return _redirect(back, "This run is paused. Resume it or stop it first.", "error")
    if job.status != READY:
        return _redirect(back, "This run is busy. Wait until it finishes.", "error")
    if group not in GROUPS or not GROUPS[group][2]:
        return _redirect(back, "Nothing in this list can be approved.", "error")

    action = str(form.get("action") or "apply")
    scope = str(form.get("scope") or "selected")
    if scope == "all":
        items = _approvable(db, job, group).all()
    else:
        wanted = [int(v) for v in form.getlist("item") if str(v).isdigit()]
        items = (
            db.query(JobItem).filter(JobItem.job_id == job.id, JobItem.group == group, JobItem.id.in_(wanted)).all()
            if wanted
            else []
        )
    if not items:
        return _redirect(back, "Tick at least one row first.", "error")

    # "Please check" rows: use the StarTech product the user picked in that row.
    for item in items:
        choice = form.get(f"choice_{item.id}")
        if choice and item.group == G_CHECK:
            try:
                jobs.choose_candidate(item, str(choice))
            except ValueError:
                pass
    db.commit()

    if job.kind == KIND_NEW and action == "link" and group != G_MAYBE:
        return _redirect(back, "Linking is only for “Maybe duplicates”.", "error")
    if not jobs.try_claim(job.id):
        return _redirect(back, "Another run is still working. Wait for it to finish.", "error")
    ids = [i.id for i in items]
    options = {"action": action, "replace_photos": form.get("replace_photos") == "1"}

    def work(s: Session, j: Job) -> None:
        tools = app.state.make_tools(s)
        try:
            jobs.write(s, j, ids, tools, options)
        finally:
            tools.api.close()

    _start_thread(job.id, work)
    return _redirect(back, f"Approved {len(ids)} item(s). The Result column shows what was written.")


@app.post("/jobs/{job_id}/delete")
def delete_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job and job.status in (READY, FAILED, PAUSED, STOPPED) and jobs.active_job_id() != job.id:
        jobs.clear_checkpoint(job.id)
        db.delete(job)
        db.commit()
        return _redirect("/history", "Run removed from history.")
    return _redirect("/history", "That run can't be removed now.", "error")


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


@app.get("/setup", response_class=HTMLResponse)
def setup(request: Request, tab: str = "website", db: Session = Depends(get_db)):
    if tab not in ("website", "categories", "shops", "log"):
        tab = "website"
    website = get_website(db)
    api = MisApi.from_settings(website)
    return _page(
        request,
        db,
        "setup.html",
        nav="setup",
        tab=tab,
        website=website,
        has_token=bool(api.token),
        key_source=_key_source(),
        tree=_category_tree(db),
        shops=get_shops(db),
        log_text=tail(400) if tab == "log" else "",
        log_file=str(LOG_FILE),
    )


def _key_source() -> str:
    if os.environ.get("STORE_API_TOKEN"):
        return "env"
    return "saved" if read_saved_key() else ""


@app.get("/support/file")
def support_file(db: Session = Depends(get_db)):
    from datetime import datetime

    from app.support import build_zip

    data = build_zip(db)
    name = f"price-lagbe-support-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
    logger.info("support file created (%d KB)", len(data) // 1024)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename={name}"})


@app.post("/support/open-log-folder")
def support_open_folder(request: Request):
    from app.support import open_folder

    if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        return _redirect("/setup?tab=log", "The log folder can only be opened on this computer.", "error")
    ok = open_folder(LOG_FILE.parent)
    return _redirect("/setup?tab=log", "Opened the log folder." if ok else f"Could not open it. The folder is {LOG_FILE.parent}", "ok" if ok else "error")


@app.get("/setup/log.txt")
def setup_log_download():
    return PlainTextResponse(tail(5000), headers={"Content-Disposition": "attachment; filename=price-lagbe-log.txt"})


@app.post("/setup/website")
def setup_website(
    base_url: str = Form(""),
    access_key: str = Form(""),
    clear_key: str = Form(""),
    then_test: str = Form(""),
    db: Session = Depends(get_db),
):
    url = base_url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        return _redirect("/setup?tab=website", "The address must start with https://", "error")
    set_setting(db, "website", {**get_website(db), "base_url": url})
    if clear_key == "1":
        save_key("")
        logger.info("access key removed from this computer")
        return _redirect("/setup?tab=website", "Website address saved. Access key removed from this computer.")
    saved = "Website address saved."
    if access_key.strip():
        save_key(access_key)
        logger.info("access key saved on this computer (%d characters)", len(access_key.strip()))
        saved = "Website address and access key saved."
    if then_test == "1":
        msg, kind = _test_connection(db)
        return _redirect("/setup?tab=website", f"{saved} {msg}", kind)
    return _redirect("/setup?tab=website", saved)


def _test_connection(db: Session) -> tuple[str, str]:
    api = app.state.make_tools(db).api
    try:
        n = len(api.products())
        return f"Connected. Your website has {n:,} products.", "ok"
    except Exception as exc:  # noqa: BLE001
        return "Could not connect: " + friendly_error(exc), "error"
    finally:
        api.close()


@app.post("/setup/test")
def setup_test(db: Session = Depends(get_db)):
    msg, kind = _test_connection(db)
    return _redirect("/setup?tab=website", msg, kind)


@app.post("/setup/categories/refresh")
def setup_refresh(db: Session = Depends(get_db)):
    ok, message = _refresh_categories(db)
    return _redirect("/setup?tab=categories", message, "ok" if ok else "error")


@app.post("/setup/pages")
async def setup_pages(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    pages = get_pages(db)
    st = dict(pages.get("startech", {}))
    bad = []
    for key, value in form.items():
        if not key.startswith("page_"):
            continue
        cid = key[5:]
        url = str(value).strip()
        if not url:
            st.pop(cid, None)
        elif startech.is_startech_url(url):
            st[cid] = url
        else:
            bad.append(url)
    pages["startech"] = st
    set_setting(db, "shop_pages", pages)
    if bad:
        return _redirect("/setup?tab=categories", f"Saved, but {len(bad)} link(s) were not StarTech pages and were ignored.", "error")
    return _redirect("/setup?tab=categories", "Category pages saved.")
