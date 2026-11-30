# Price Lagbe — Business Rules (v9.2)

Agreed operating rules for weekly sync. Keep this file as the source of truth when configuring sources, matching, and pricing.

---

## A. Source roles

1. **StarTech** (`startech.com.bd`) and **Ryans** (`ryans.com`) are **price peers** and retail catalog sources.
2. **Global Brand** (`globalbrand.com.bd`) and **Smart Technologies** (`smartbd.com`) are **discovery sources** only (new products / assortment).
3. If Global and Smart show the same item → keep **Global**’s listing (name, image, specs, URL).
4. Never use Global/Smart price to update an existing product that already has a StarTech/Ryans retail price path.

---

## B. What “same product” means (match order)

Never invent a match. Prefer stronger IDs over titles.

1. **Saved source URL** (link already stored for that product + source).
2. **Manufacturer part / MPN** (e.g. `B7PE1PT`).
   - Ignore shop-local codes (e.g. StarTech `42996`, Ryans `33.01.020.1635`).
3. If MPN alone is ambiguous (same MPN, different sellable config) → **MPN + config**:
   - Config key example: `B7PE1PT|125u|8gb|512gb` (CPU + RAM + storage).
4. **Exact normalized title** — last resort only.
   - Normalize: lowercase, strip punctuation, collapse whitespace.
   - Not fuzzy. Not AI. Word order must match after normalization.
5. No clear match → treat as different / new (or Rule G if uncertain).

**Example:** “HP ProBook 440 G11” is a family name. Sameness across shops is **`B7PE1PT`** (plus config), not the marketing title alone.

---

## C. Price updates (product already on your site)

1. Resolve the product on StarTech and/or Ryans.
2. Use the **lower** in-stock retail price of the two.
3. Take **name, image, specs, and source URL** from the site that had that lower price.
4. Apply min price / margin floor from Settings (if set).
5. Ignore deltas smaller than **0.01** (1 minor unit).
6. If store API is enabled → write automatically.
7. If store API is off → mark `pending_store` and report that the website was not changed because the API is not connected.
8. Prefer speed by using **category listing cards** from both peers when enough; avoid extra detail fetches when not needed.

---

## D. New products from StarTech / Ryans

1. Listing on StarTech/Ryans that does not match the catalog (Rule B) → **new product**.
2. If on both peers → create **one** product:
   - price = lower of the two;
   - name, image, specs, URL = from the cheaper listing.
3. Write when store API is on; else `pending_store` with full reason.

---

## E. New products from Global / Smart

1. Listing on Global/Smart that does not match the catalog (Rule B) → discovery candidate.
2. Global vs Smart duplicate → keep **Global** content.
3. **Price for discovery items:**
   - Look up the same MPN/config on StarTech/Ryans.
   - If found → use **lowest StarTech/Ryans** price (and prefer retail content from that cheaper peer when writing the sellable offer).
   - If **not** found on either peer → **hold pending**, do **not** write a final retail price; report: discovered, waiting for StarTech/Ryans price.
4. Do not silently treat importer price as final retail.

---

## F. Out of stock / missing price

1. If a peer listing has no price or is out of stock, ignore that peer for the min-price choice.
2. If **both** StarTech and Ryans are missing price or out of stock for a catalog product → update your website to **Not in stock** (when store API supports it) and report the reason with source links attempted.
3. Global/Smart stock alone must not keep a retail SKU “in stock” without a peer price path.

---

## G. Uncertain identity → review only

1. **Auto** when identity is clear: saved URL, exact MPN, or MPN+config.
2. **Hold for review** only when identity is unclear (conflicting or weak signals — e.g. title-only near miss).
3. On `needs_review`: do **not** merge, do **not** update price as the same SKU, do **not** auto-create as a duplicate of an existing product.
4. Report both candidates, links, scraped codes/MPNs, and why it was uncertain.
5. This is **not** a full approval queue for every price or every clear new product.

---

## H. Reporting (always)

Every skip, hold, fail, or successful write must record:

- product (name / code / MPN when known)
- old price
- new price (or —)
- source link(s)
- result status
- reason

Nothing is skipped silently. Missing email/SMTP must not fail the run; missing store API marks `pending_store` with an explicit reason.

---

## I. Defaults that stay in Settings (no rebuild)

| Setting | Default intent |
|---------|----------------|
| Store API | Off until connected |
| Schedule | Weekly, Sunday 02:00, Asia/Dhaka |
| Currency | BDT (integer minor units) |
| Price rule | Lower of StarTech/Ryans; floors if set; ignore delta &lt; 0.01 |
| Matching | URL → MPN → MPN+config → exact title |
| Discovery | Global preferred over Smart; retail price from peers |

---

## One-line summary

**Match by MPN (+ config); price and sellable content from the cheaper in-stock StarTech/Ryans listing; Global/Smart only for discovery (Global wins duplicates); hold when no retail peer price; review only uncertain identity; report everything.**
