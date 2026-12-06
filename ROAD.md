> **Superseded.** This roadmap describes Price Lagbe v9 (weekly automatic sync). Version 2 (approve-before-write) is described in README.md. The old code is in `backups/2026-12-05_price-lagbe-before-v2.tgz`.

# ROAD — Price Lagbe development history & handoff

This file is the full project memory. When you move this folder next to (or inside) your company website repo, start here. It explains the goal, every major decision, what was built, how it works, what is still empty for you to fill, and how to connect it to your live store.

Related docs:
- [RULES.md](RULES.md) — business rules v9.2 (source of truth for matching/pricing)
- [README.md](README.md) — install / run / demo shortcuts

---

## 1. The goal

You run a company website with many products. Competitor and importer prices move every week or two, and new products appear in named categories. You do not have enough people to check by hand.

**Success means all of this is true:**

1. A weekly (or on-demand) run reads only the sites you configure.
2. For a product you already sell, the run finds it on those sites and writes the new price to your website (when the store API is connected).
3. For a new product in a category you named, the run creates it on your website (with the rules below).
4. When a write fails, or the store API is not filled in yet, nothing is skipped silently. The run reports product, old price, new price, source link, and reason.
5. You can see the same report in the admin and, once email is configured, receive it by email.
6. Filling in API, sites, categories, and rules does **not** require a code rebuild.

**Non-goals (explicitly rejected):**
- No AI / embeddings / fuzzy matching for identity.
- No login, cookies, captcha solving, proxy rotation, or blocking evasion.
- No full approval queue for every price and every new product (only uncertain identity).
- Never invent a price or a match.

---

## 2. Target websites and roles (final)

| Slot | Site | Role |
|------|------|------|
| `a` | https://www.startech.com.bd/ | **price_peer** — retail price + retail new products |
| `b` | https://www.ryans.com/ | **price_peer** — retail price + retail new products |
| `c` | https://www.globalbrand.com.bd/ | **discovery** — new assortment (importer) |
| `d` | http://smartbd.com/ | **discovery** — new assortment (importer) |

**Why not “all four for lowest price”?**  
StarTech/Ryans behave like retail competitors. Global/Smart behave more like importer/brand catalogs. Using importer prices as “always undercut this” can destroy margin and chase wrong numbers. Discovery and pricing are different jobs.

---

## 3. Decision history (what we argued, what we kept)

### Phase 1 — Build the empty runnable system
- Empty repo → full FastAPI app on port **8741**.
- Stack locked: Python 3.12+, FastAPI, Jinja, PostgreSQL/SQLite, SQLAlchemy, Alembic, Playwright (with httpx fallback), APScheduler.
- First version: **two** equal sources, match by URL → shop code → exact title, lower price wins, store API shipped **disabled**, demo fixtures, pytest green.

### Phase 2 — Strategy for four BD sites
- Rated “all four as min price” as weaker.
- Recommended: peers for price, importers for discovery.
- Your refined design scored **8.5 → 9.2** after clarification.

### Phase 3 — Real product research (HP ProBook 440 G11)
We looked up the same laptop family on all four sites and learned:

- Titles differ a lot between shops → **exact title alone fails**.
- Shop codes differ (`42996` vs `33.01.020.1635`) → **must not be identity**.
- The shared factory ID is **MPN / Part No** (example: `B7PE1PT`).
- Same family name can be different sellable SKUs (Ultra 5 vs Ultra 7 → `B7PE1PT` vs `B7PE2PT`; 8GB vs 16GB configs).
- Therefore identity became: **URL → MPN → MPN+config → exact title**.

### Phase 4 — Sticky primary source vs always-lowest
- Sticky primary (update from one source until OOS) is **faster** (one fetch).
- Always-lowest of StarTech/Ryans is **better for competitive pricing**.
- Expert choice kept: **always lowest of in-stock peers (9.2)**. Weekly job can afford two peer listing scrapes; being overpriced for weeks is the worse failure.
- Speed compromise: prefer **category listing cards**, avoid extra detail-page fetches when cards already have MPN/price/stock.

### Phase 5 — Uncertain identity
- Original product brief: no approval queue (no time).
- Final compromise: **`needs_review` only when identity is unclear** (conflicting MPN/config/title). Clear matches still auto-write.

### Phase 6 — Upgrade codebase to RULES v9.2
Implemented four role-aware sources, MPN matching, discovery holds, review UI, stock/content store templates, expanded demo/tests. **pytest: 22 passed.**

Full business rules live in [RULES.md](RULES.md). Do not fork rules in code comments without updating that file.

---

## 4. Final rules (summary — see RULES.md for full text)

### A. Source roles
- StarTech + Ryans = price peers.
- Global + Smart = discovery only.
- Global wins over Smart on discovery duplicates.
- Never use Global/Smart price to overwrite an existing retail SKU’s peer-based price.

### B. Same product?
1. Saved source URL  
2. MPN (normalize; strip suffixes like `#UUF`)  
3. MPN + config (`cpu|ram|storage`)  
4. Exact normalized title  
5. Conflict → Review  

### C. Price updates (existing catalog)
- Lower **in-stock** peer price.
- Name / image / specs / URL from the **cheaper** peer listing.
- Min price / margin floors from Settings.
- Ignore delta &lt; 0.01.
- Store off → `pending_store` with explicit reason.

### D. New from peers
- Unmatched StarTech/Ryans listing → new product.
- On both → one product, cheaper listing wins content + price.

### E. New from discovery
- Unmatched Global/Smart → candidate.
- Global preferred over Smart for content.
- Price only if same MPN/config exists on peers → use peer lowest.
- Else → **`held_pending_peer_price`** (do not write final retail price).

### F. Out of stock
- Ignore OOS / missing-price peers for min.
- Both peers unavailable → mark your site **Not in stock** (when stock API configured).

### G. Review
- Only uncertain identity.
- Actions: Same product / Create as new / Dismiss.

### H. Reporting
- Every skip/fail/hold/write: product, old/new price, link(s), status, reason.
- Missing SMTP does not fail the run.

---

## 5. What we built (system map)

### Runtime
- **One process:** FastAPI + Jinja admin + APScheduler.
- **Port:** `8741`.
- **DB:** `DATABASE_URL` (Postgres preferred; SQLite works for local).
- **Money:** integer **minor units** + currency code (never float in DB).

### Package layout

```
Price Lagbe/
  ROAD.md                 ← this handoff document
  RULES.md                ← business rules v9.2
  README.md               ← quick start
  requirements.txt
  docker-compose.yml      ← Postgres 16, db name price_sync
  .env.example
  alembic/ + alembic.ini
  app/
    main.py               ← HTTP routes, admin pages, lifespan
    config.py             ← env + default store/schedule/email/rule/sources
    db.py                 ← engine / session
    models.py             ← all tables
    settings_store.py     ← seed 4 sources + settings JSON
    money.py              ← parse en/eu formats → minor units
    matching.py           ← URL / MPN / config / title / needs_review
    rules.py              ← cheaper in-stock peer + floors
    scraper.py            ← robots.txt, delay, listing scrape
    pipeline.py           ← weekly run orchestration
    store_adapter.py      ← generic HTTP: list / price / stock / content / create
    mailer.py             ← SMTP report (optional)
    scheduler.py          ← APScheduler, reloadable without restart
    demo.py               ← local fixture shops + catalog seed
    fixtures/shop_a..d/   ← demo HTML (no network)
    templates/            ← Dashboard, Sources, Catalog, Activity, Review, Runs, Report, Settings
    static/style.css
  tests/                  ← money, matching, rules, demo pipeline, fake store
```

### Database tables
| Table | Purpose |
|-------|---------|
| `sources` | 4 slots, role, selectors (card/title/price/link/image/code/mpn/stock/cpu/ram/storage/specs), delay, page_limit |
| `source_categories` | category name + category URL or search URL with `{query}` |
| `products` | catalog: sku, mpn, config_key, price_minor, cost, stock, specs, external_id, paused |
| `product_source_links` | saved URL per product per source |
| `listings` | scraped rows upserted by source + canonical URL |
| `runs` | start/finish/status/counts/report_html |
| `price_changes` | price/stock outcomes per run |
| `new_product_results` | new/discovery outcomes (`pending_store`, `held_pending_peer_price`, …) |
| `identity_reviews` | uncertain identity queue |
| `page_errors` | failed/skipped pages |
| `app_settings` | store_api, schedule, email, price_rule as JSON |

### Admin screens
Reorganised 2026-12-02 into five tabs with plain-language labels (`app/ui.py` holds every status label):

- **Live/Safe mode bar** (every page) — shows whether syncs may write to the website (`store_api.enabled`), with a one-click switch.
- **Home** (`/`) — next automatic sync, last sync, clickable result cards, waiting changes, cleanup for syncs that stopped before finishing. **Run sync now** runs in the background and asks for confirmation in live mode.
- **Changes** (`/changes`) — replaces Activity, Runs and Latest report. Sync list on the left; filter chips (Important / Updated / Ready, not sent / Waiting for a price / Problems / Not found); search; paging. "Email version" = old report page (`/runs/{id}/report`).
- **Products** (`/products`) — replaces Catalog and Review. Search, category and status filters, shop prices from the last sync, Pause; **Needs your decision** tab = uncertain identity reviews. CSV import/export in the CSV menu.
- **Shops** (`/shops`) — replaces Sources. On/off switch per shop, category table with the MIS category each maps to, duplicate and Star PC warnings, one-click duplicate removal. Selectors are under "Reading settings → Page structure".
- **Setup** (`/setup`) — replaces Settings. Tabs: Live mode, Schedule, Price rules (in taka), Email report, Category matching, Website connection (Test connection), Tools (send waiting changes, CSV, demo).
- **Demo** is in Setup → Tools and needs the word ERASE: it deletes the whole catalog and replaces the shop settings.

Old URLs (`/activity`, `/runs`, `/report`, `/catalog`, `/review`, `/sources`, `/settings`) redirect to the new pages.

### Store API (shipped disabled)
Configured in Settings / `app_settings.store_api`:
- enabled switch (default **off**)
- base URL, auth none/bearer/custom header, token env var (`STORE_API_TOKEN`)
- list / update price / create product / **update stock** / **update content** method+path+JSON body templates

Until enabled: results stay `pending_store` and the report says the website was not changed because the API is not connected. After enable: use **Push pending** or the next run.

---

## 6. How a run works (pipeline)

```text
Create run
  → scrape enabled sources (peers + discovery), respect robots + delay, paginate
  → upsert listings
  → match peer listings to catalog (URL/MPN/config/title)
       · needs_review → IdentityReview (no auto merge)
       · matched → decide cheaper in-stock peer price + copy content
            · write price/content/stock to store if API on else pending_store
            · both peers OOS → out_of_stock path
       · unmatched peers → new product (deduped by MPN/config), cheaper content
  → discovery listings
       · match existing → skip (do not overwrite peer price)
       · Global vs Smart dup → keep Global content
       · peer price found by MPN → create with peer price/content
       · no peer price → held_pending_peer_price
  → retry earlier pending_store if API on
  → catalog products never seen on peers → not_updated
  → save HTML report; email if SMTP complete
```

**Performance notes:**
- Bottleneck is network + delay (`O(sources × categories × pages × delay)`), not matching (`O(N + L)`).
- Matching is dictionary lookups after index build — intentional for scale.
- Prefer listing-card scrape; detail pages only if you later add them for missing MPN/specs.

---

## 7. How we did it (engineering steps)

1. Scaffolded empty repo: requirements, docker-compose, Alembic, models, money/matching/rules.
2. Built scraper (Playwright + httpx fallback), pipeline, store adapter, mailer, scheduler.
3. Built Jinja admin + responsive CSS.
4. Shipped demo fixtures + fake store tests; original suite green.
5. Wrote RULES.md after strategy + ProBook research.
6. Upgraded to v9.2: migration `002`, four sources/roles, MPN pipeline split, review UI, stock/content adapter, demo shops C/D, expanded tests (22 passing).

Migrations:
- `alembic/versions/001_initial.py` — original schema  
- `alembic/versions/002_rules_v92.py` — roles, MPN, stock, specs, identity_reviews  

App lifespan also calls `Base.metadata.create_all` + `seed_defaults` so empty DBs get four named sources and default settings.

---

## 8. How to run (Windows notes)

This machine often has no `python` / `alembic` on PATH and no Docker. Use the venv:

```powershell
cd "D:\Office\Price Lagbe"   # or your new website-adjacent path
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL = "sqlite:///./price_sync.db"   # or Postgres URL when ready
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8741
```

Without activate:

```powershell
$env:DATABASE_URL = "sqlite:///./price_sync.db"
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8741
```

If port 8741 is busy, stop the old process or change port.  
If Alembic says “table already exists” on an old SQLite file created by `create_all`, delete that `.db` file once and migrate fresh (or `alembic stamp` carefully).

Postgres (when Docker/Postgres is available):

```powershell
docker compose up -d
# DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/price_sync
```

Tests:

```powershell
.\.venv\Scripts\python -m pytest -q
```

---

## 9. What you still fill in (no rebuild)

These are **settings / Sources admin / `.env`**, not code changes:

1. **Sources** — enable StarTech/Ryans/Global/Smart; paste category URLs; CSS selectors for card, title, price, link, image, shop code, **MPN**, stock, cpu/ram/storage, specs; delay; page limit; number format (`en` vs `eu`).
2. **Catalog** — import CSV or grow via sync; keep MPNs accurate; save source URLs when known.
3. **Settings → Store API** — your website base URL, auth, list/update/create/stock/content templates; set `STORE_API_TOKEN` in `.env`; flip **Enabled**.
4. **Settings → Schedule** — weekday/time/timezone (default Sunday 02:00 Asia/Dhaka).
5. **Settings → Email** — SMTP when ready.
6. **Settings → Price rule** — min price / margin if needed.

**Test connection** calls list-products. **Push pending** flushes `pending_store` after API enable.

---

## 10. Moving this folder next to your website

Suggested mental model:

```text
YourCompany/
  website/          ← your storefront / CMS / API
  price-lagbe/      ← this project (moved)
```

### Integration path
1. Move the whole `Price Lagbe` folder (keep `.venv` or recreate it in the new path).
2. Point Store API settings at your website’s product API (or a thin adapter you already have).
3. Map body templates to your API’s JSON (`{price}`, `{external_id}`, `{name}`, `{mpn}`, `{in_stock}`, …).
4. Ensure every catalog product that should update has an **`external_id`** matching your website’s product id (import/API sync).
5. Keep Price Lagbe on **8741** (or behind your reverse proxy) as an internal admin tool; it does not need to be public.
6. Prefer Postgres in production; SQLite is for local demos only.
7. After move: `pip install -r requirements.txt`, set `.env`, `alembic upgrade head`, run uvicorn, **Load demo and run** once to verify, then fill real selectors.

### What “best performing” means here
- Correct competitive prices (always min of in-stock peers).
- Safe identity (MPN-first; review on conflict).
- Bounded scrape cost (categories + page_limit + delay).
- No silent failures (report everything).
- No code change to reconfigure sites/API.

---

## 11. Current status checklist

| Item | Status |
|------|--------|
| Runnable admin on 8741 | Done |
| 4 sources + roles | Done |
| RULES v9.2 in code | Done |
| MPN + config matching | Done |
| Discovery hold without peer price | Done |
| Identity review UI | Done |
| Store price/stock/content templates | Wired to MIS `/api/store/*` |
| Demo + pytest | Done |
| StarTech selectors + starter categories | Filled in `app/live_sources.py` (StarTech enabled; Ryans/Global/Smart presets exist, sources still off) |
| Store API | Live `https://missolution.com.bd`, token in `.env` `STORE_API_TOKEN`. Writes are toggled per run — do not leave Enabled on by accident |
| Laptop / component / accessories / monitor / UPS / router creates | Done earlier (~mass create). Specs + local images on create path |
| **Desktop tree sync** | **Not finished.** See §15 |

---

## 15. Resume here — Desktop update (stopped mid-run, 2026-12-01)

Asked: update **everything under MIS Desktop**, including all Desktop subcategories (prices on existing products, create missing StarTech products, specs, images hosted on MIS).

**Do not scrape or create Star PC.** That category is StarTech-only (`https://www.startech.com.bd/desktops/star-pc`). MIS has no Star PC leaf. It was briefly added to the scrape list and then removed. Do not alias it onto Desktop Offer or any other MIS category.

### MIS Desktop tree (live)

Parent: Desktop id **1**. Subs that exist on the site:

| Sub | id | In scrape list |
|-----|----|----------------|
| Desktop Offer | 16 | yes — `https://www.startech.com.bd/special-pc` |
| Gaming PC | 18 | yes — `/desktops/gaming-pc` |
| Brand PC | 19 | yes — `/desktops/brand-pc` |
| All-in-One PC | 20 | yes — `/desktops/all-in-one-pc` |
| AI PC | 21 | yes — `/ai-pc` |
| Portable Mini PC | 22 | yes — `/desktops/portable-mini-pc` |
| Apple Mac Mini | 23 | yes — `/apple-mac-mini` |
| Apple iMac | 24 | yes — `/apple-imac` |
| Apple Mac Studio | 25 | yes — `/apple-mac-studio` |
| Apple Mac Pro | 26 | yes — `/apple-mac-pro` |
| MIS Custom Desktop | 140 | no — ours, not a StarTech category |
| Star PC | — | **no** |

Before this run the live catalog already had about **101** products on that tree (mostly Brand PC, Gaming PC, All-in-One, Portable Mini PC). Several StarTech pages are multi-page (~20 cards per page, page numbers up to 3). A Desktop run needs `page_limit` of at least **5**.

### What is already in code

`app/live_sources.py` → `STARTECH_CATEGORIES` includes the 10 Desktop leaves above and does **not** include Star PC. The previous non-desktop starter categories (laptop, components, accessories, UPS, router, monitor) are still in that list.

`scripts/run_desktop_sync.py` is the scoped runner:

1. Temporarily replace StarTech source categories with only those 10 Desktop leaves.
2. Set `page_limit = 5` and Store API **Enabled**.
3. Call `run_sync`.
4. Restore the full `STARTECH_CATEGORIES` list, the previous `page_limit`, and the previous store Enabled flag.

It must be started with `PYTHONPATH=.` from the Price Lagbe folder.

### What did not finish

The script was started (`PYTHONPATH=. .venv/bin/python scripts/run_desktop_sync.py`, log `/tmp/pl_desktop_sync.log`). The log only reached:

```text
Desktop-only ready: ['Desktop Offer', 'Gaming PC', 'Brand PC', 'All-in-One PC', 'AI PC', 'Portable Mini PC', 'Apple Mac Mini', 'Apple iMac', 'Apple Mac Studio', 'Apple Mac Pro'] store=on page_limit=5
```

There is no `RUN DONE` and no `restored cats=` line. The session stopped on token limit before the scrape finished. **Restore runs only after `run_sync` returns**, so the SQLite DB may still be in the temporary state:

- StarTech `source_categories` = those 10 Desktop URLs only (other starter categories missing until restore)
- Store API `enabled = true`
- `page_limit = 5`

Backup of the pre-run category list and store settings: `/tmp/pl_desktop_run_backup.json` (14 categories, store enabled false). If that file is gone, rebuild categories from `STARTECH_CATEGORIES` and set store Enabled back to false unless a write is in progress.

An earlier aborted attempt also left Star PC in the DB for a moment; the current preset and script both exclude it. Confirm `Star PC` is absent from `source_categories` before the next run.

### How to resume

```bash
cd Price-Lagbe
# if a previous process is still running, stop it first
PYTHONPATH=. .venv/bin/python scripts/run_desktop_sync.py
```

Watch the log for `RUN DONE` counts (`prices_written`, `new_written` / creates, `write_failed`) and the `restored cats=` line. After that, spot-check a few live products in each Desktop sub (price, specs, image on `/uploads/admin/`, no `startech.com.bd` hotlink). Then continue the same pattern category-by-category for the rest of the catalog — Desktop was the first tree requested.

---

## 12. Demo expectations (proof path)

**Load demo and run** (local HTML only):

- Four catalog products get lower peer prices → `pending_store` while API off.
- Cheaper peer supplies content (e.g. USB hub prefers Shop B’s 1,299.00).
- LED Desk Lamp (peer-only) → new `pending_store`.
- Thunderbolt Dock (Global/Smart only) → `held_pending_peer_price`.
- Headphones (catalog-only) → `not_updated`.
- Second run does not duplicate the new product.

With fake store in tests: enabling API writes prices and creates the new product; forced 500 appears in the report with reason.

---

## 13. Key code entry points (for future you / another developer)

| Concern | Start here |
|---------|------------|
| HTTP + admin | `app/main.py` |
| Weekly logic | `app/pipeline.py` |
| Identity | `app/matching.py` |
| Price choice | `app/rules.py` |
| Scrape | `app/scraper.py` |
| Your website writes | `app/store_adapter.py` |
| Seeded defaults | `app/config.py`, `app/settings_store.py` |
| Schema | `app/models.py`, `alembic/versions/` |
| Business law | `RULES.md` |

---

## 14. One-line north star

**Match by MPN (+ config); price and sellable content from the cheaper in-stock StarTech/Ryans listing; Global/Smart only for discovery (Global wins duplicates); hold when no retail peer price; review only uncertain identity; report everything; configure without rebuild.**

When in doubt, update [RULES.md](RULES.md) first, then change code to match — never the other way around.
