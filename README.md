# Price Lagbe

Weekly price sync for your store, following [RULES.md](RULES.md) v9.2.

One Python process scrapes up to four public sites, updates prices and stock from **StarTech + Ryans**, discovers new products from **Global Brand + Smart**, and reports every write that did not happen.

## Requirements

- Python 3.12+ (3.13 works)
- PostgreSQL 16 via Docker Compose (recommended). For a local try without Docker: `DATABASE_URL=sqlite:///./price_sync.db`
- Playwright Chromium for live sites (`playwright install chromium`); the demo uses local HTML fixtures

## Quick start

```bash
docker compose up -d
cp .env.example .env
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium   # optional for live sites
alembic upgrade head
python -m uvicorn app.main:app --host 0.0.0.0 --port 8741
```

Open http://127.0.0.1:8741

## Demo

**Load demo and run** proves:

- Lower of StarTech/Ryans prices → `pending_store` (API off)
- Content taken from the cheaper peer
- Peer-only new product (LED Desk Lamp) → `pending_store`
- Discovery dock on Global/Smart with no peer price → `held_pending_peer_price`
- Headphones missing from peers → `not_updated`
- Second run does not duplicate new products

## Where to configure (no rebuild)

| What | Where |
|------|--------|
| Four sources, roles, selectors, categories | **Sources** |
| Catalog / CSV (`sku,mpn,config_key,name,price,cost,category,source_url_a..d`) | **Catalog** |
| Uncertain identity only | **Review** |
| Store API (price, stock, content, create) | **Settings** |
| Schedule / email / price floors | **Settings** |
| Token | `.env` → `STORE_API_TOKEN` |

## Matching (RULES B)

1. Saved source URL  
2. Manufacturer MPN (shop codes ignored)  
3. MPN + config (CPU|RAM|storage)  
4. Exact normalized title (last resort)  
5. Conflicting signals → **Review** (not auto-merged)

## Tests

```bash
pytest
```

## Docs

- [RULES.md](RULES.md) — business rules v9.2 (source of truth)
