# Price Lagbe v2

Keeps missolution.com.bd in line with StarTech — **only with your approval**.

Three jobs, all with the same steps: **choose → run → review → approve**.
Nothing is written to the website until you approve rows on a run's page.

| Job | What it does |
|---|---|
| **Update prices** | Compares your products' prices and stock with StarTech in the chosen categories. |
| **Find new products** | Lists StarTech products your website doesn't have. Approved ones are added with all photos and the full spec table. |
| **Fix product details** | Shows StarTech's specs, brand and photos next to yours; approved ones are updated. |

## How matching works (no guessing)

1. **Saved link first.** Once you approve a match, the website stores
   “this product = StarTech product code N” (table `product_sources`). Later runs use that link directly.
2. **Strict rule for products not linked yet.** Same brand **and every model number identical**
   (RTX 5060 ≠ RTX 5050, 27" ≠ 23.8", NUC 13 ≠ NUC 14, 16GB ≠ 32GB).
   * Same words too → *sure* (shown ready to approve).
   * Only words differ (“Budget”, “Expert Center” vs “ExpertCenter”) → **Please check**: you pick.
   * Two of your products matching one StarTech product (duplicates on your site) → **Please check**.
3. **No duplicates on the website.** The website refuses to create a product when the same StarTech
   product, the same MPN or the same name already exists (checked inside one database transaction;
   a unique key on `product_sources(shop, shop_code)` makes it impossible twice).

No AI model is used: the rules are exact, and anything uncertain is shown to you.

## Prices

* New price = StarTech's current (sale) price when the product is in stock.
* StarTech out of stock → your product is marked out of stock; the price is left alone.
* `regular_price` is never lowered (so a sale shows as a discount on your site).
* Availability follows StarTech: in stock, out of stock, upcoming, pre-order or contact for price.
  Without a StarTech price your price is kept, and the website shows the status instead.

## Shops

* **StarTech** — on. Reads up to 90 products per page, waits 1 s between pages.
* **Ryans** — off. Ryans blocks automatic reading (Cloudflare). Price Lagbe does not try to get around that.

## Light on the website server

All heavy work happens on this computer: reading StarTech, matching, downloading photos and
shrinking them to WebP (max 1000 px, typically 5–60 KB). The website only receives small,
approved writes, one product at a time.

## Install (Windows / Linux)

Ready-made programs are in `release/` (or built by GitHub Actions, see below). See `packaging/USER-GUIDE.md`.

| System | File |
|---|---|
| Windows 10/11 | `PriceLagbe-Setup-<v>.exe` (installer, from the GitHub build) or `PriceLagbe-<v>-windows-portable.zip` |
| Ubuntu 24.04+ / Debian 13 / Kali | `pricelagbe_<v>_amd64.deb` or `PriceLagbe-<v>-linux-x86_64.tar.gz` |
| Older Linux (Ubuntu 22.04) | the Linux files from the GitHub build |

The program keeps its data per user: `%APPDATA%\PriceLagbe` (Windows) or `~/.local/share/pricelagbe` (Linux).
The access key is entered once in **Setup → Website**. **Setup → Log → Save support file** makes a zip to send for help.

## Build the programs

* Linux: `bash packaging/build_linux.sh` → `release/*.deb`, `release/*.tar.gz`
* Windows and Linux on GitHub: Actions → **Build Price Lagbe** → *Run workflow* (or push a tag `v2.0.1`).
  Produces the Windows installer + portable zip and Linux packages built on Ubuntu 22.04.

## Run from source (developers)

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env      # or enter the access key in Setup → Website
.venv/bin/python pricelagbe.py          # desktop mode (control window + browser)
# or: .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8741
```

Open http://127.0.0.1:8741 → **Setup** to check the website address and test the connection.
**Setup → Categories** lists the StarTech page for each of your website's categories (109 pre-filled).

Price Lagbe needs the website's Store API **version 3** (MIS Frontend branch `price-lagbe-v2`).
Against an older website it refuses to run, because the old API would ignore photos and links.

## Tests

```bash
.venv/bin/python -m pytest -q
```

## Files

| File | Purpose |
|---|---|
| `app/startech.py` | Reads StarTech category and product pages |
| `app/identity.py` | The matching rule |
| `app/jobs.py` | The three jobs: search, then write approved rows |
| `app/mis_api.py` | Talks to the website's Store API |
| `app/photos.py` | Downloads and shrinks photos |
| `app/main.py`, `app/templates/` | The web pages |

The previous version (weekly automatic sync) is in `backups/2026-12-05_price-lagbe-before-v2.tgz`.
