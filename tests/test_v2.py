"""Price Lagbe v2: matching, StarTech reading, the three runs, approval and pages."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path

import pytest
from PIL import Image

from app import startech
from app.identity import CHECK, DIFFERENT, SURE, compare, find_candidates, signature
from app.models import Job, JobItem

from .conftest import card, category_page, png_bytes, product_page

FIX = Path(__file__).parent / "fixtures_v2"
GPU = "https://www.startech.com.bd/component/graphics-card"
MINI = "https://www.startech.com.bd/desktops/portable-mini-pc"


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

REAL_CASES = [
    ("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", "MSI GeForce RTX 5050 8G VENTUS 2X OC 8GB GDDR6 Graphics Card", DIFFERENT),
    ("OCPC GeForce GTX 1660 Ti XM 6GB GDDR6 Graphics Card", "ARKTEK GeForce GTX 1660 Ti 6GB GDDR6 Graphics Card", DIFFERENT),
    ("MacBook Pro M5 Max Chip 16-inch (40 core GPU)", "Apple Mac Mini M5 Pro Chip", DIFFERENT),
    ('AOC B911 Core i5 8th Gen 27" Full HD All in One PC', 'AOC B911 Core i5 8th Gen 23.8" Full HD All in One PC', DIFFERENT),
    ("Asus NUC 13 Pro Core i3 13th Gen Portable Mini Pc", "Asus NUC 14 Pro Core i3 13th Gen Portable Mini Pc", DIFFERENT),
    ("Intel 12th Gen Core i5-12400 Desktop PC", "Intel 12th Gen Core i5-12400 Alder Lake Processor", DIFFERENT),
    # Variants and kinds seen in a real run (2026-12-07): never the same product.
    ("ZOTAC GAMING GeForce RTX 5060 Ti Twin Edge 8GB GDDR7 Graphics Card", "ZOTAC GeForce RTX 5060 Twin Edge 8GB GDDR7 Graphics Card", DIFFERENT),
    ("Sapphire PULSE AMD Radeon RX 9070 Gaming 16GB GDDR6 Graphics Card", "Sapphire Pulse AMD Radeon RX 9070 XT Gaming 16GB GDDR6 Graphics Card", DIFFERENT),
    ("MSI GeForce RTX 5060 8G SHADOW 2X OC 8GB GDDR7 Graphics Card", "MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", DIFFERENT),
    ("ASUS PRIME GeForce RTX 5070 12GB GDDR7 OC Edition Graphics Card", "ASUS Dual GeForce RTX 5070 12GB GDDR7 OC Edition Graphics Card", DIFFERENT),
    ("AMD Ryzen 5 5600 Processor", "AMD Ryzen 5 5600 Desktop PC", DIFFERENT),
    ("AMD Ryzen 5 7500F Processor", "AMD Ryzen 5 7500F Processor Gaming PC", DIFFERENT),
    ("AMD Ryzen 3 3200G Budget Desktop PC With Monitor", "AMD Ryzen 3 3200G Desktop PC", DIFFERENT),  # bundle
    ("ASUS TUF Gaming F16 FX608JHI Core i7 RTX 5050 8GB Graphics Laptop", "ASUS TUF Gaming F16 FX608JHI Core i7 RTX 5050 8GB Graphics Gaming Laptop", SURE),
    ("Laptop Battery For Lenovo Yoga 900", "Laptop Battery For Toshiba L-900", DIFFERENT),
    ("Laptop Battery For HP Omen 15-AX Pavilion 15-BC", "Laptop Keyboard For HP 15-AB", DIFFERENT),
    ("Apple Vision Pro (M5)", "Apple Mac Mini M5 Pro Chip", DIFFERENT),
    ("Laptop Power Charger Adapter 6.32A for Asus", "Laptop Power Charger Adapter for Asus", DIFFERENT),
    ("AFOX NVIDIA GeForce GT 710 2GB GDDR3 Graphics Card with Fan", "AFOX NVIDIA GeForce GT 710 2GB GDDR3 Graphics Card with Fan", SURE),
    ("Cote Networking Toolbox Set", "Cote Networking Toolbox Set", SURE),
    ("Asus ExpertCenter PN53 Mini PC", "Asus Expert Center PN53 Mini PC", CHECK),
    ("AMD Athlon PRO 300GE Desktop PC", "AMD Athlon PRO 300GE Budget Desktop PC", CHECK),
    ("AMD Ryzen 7 7700 Budget Gaming Desktop PC", "AMD Ryzen 7 7700 Budget Desktop PC", CHECK),
    ("Gigabyte RTX 3050 WINDFORCE OC 6G", "GIGABYTE GeForce RTX 3050 WINDFORCE OC 6GB", CHECK),
    ('Lenovo LOQ 15IAX9E Core i5 12th Gen RTX 2050 4GB 15.6" FHD Gaming Laptop', 'lenovo loq 15iax9e core i5 12th gen rtx 2050 4 GB 15.6 inch fhd gaming laptop', SURE),
    ("Dell OptiPlex 7020 Core i5 12th Gen Tower Brand PC", "Dell OptiPlex 7020 Core i5-12th Gen Tower Brand PC", SURE),
]


@pytest.mark.parametrize("a,b,expected", REAL_CASES)
def test_compare_real_cases(a, b, expected):
    assert compare(signature(a), signature(b)).level == expected


def test_no_model_number_is_never_sure():
    assert compare(signature("Logitech Wireless Mouse"), signature("Logitech Wireless Mouse")).level == SURE  # identical
    assert compare(signature("Logitech Wireless Mouse"), signature("Logitech Gaming Mouse")).level == DIFFERENT


def test_find_candidates_uses_name_when_brand_field_is_wrong():
    products = [{"id": 1, "name": "MSI Katana 15 HX B14WEK Core i7 Laptop", "brand": "Intel"}]
    c = find_candidates("MSI Katana 15 HX B14WEK Core i7 Laptop", "", products)
    assert c and c[0].level == SURE


# ---------------------------------------------------------------------------
# StarTech pages (real saved pages)
# ---------------------------------------------------------------------------


def test_parse_real_category_page():
    items, nxt = startech.parse_category_page((FIX / "startech_category.html").read_text(encoding="utf-8"), GPU + "?limit=90")
    assert len(items) == 90
    assert nxt and "page=2" in nxt
    first = items[0]
    assert first.code.isdigit() and first.price and first.url.startswith("https://www.startech.com.bd/")
    discounted = [i for i in items if i.regular_price and i.price and i.regular_price > i.price]
    assert discounted, "sale price and regular price are read separately"


def test_parse_real_product_page():
    d = startech.parse_product_page((FIX / "startech_product.html").read_text(encoding="utf-8"), "https://www.startech.com.bd/x")
    assert d.brand == "AFOX"
    assert len(d.images) == 4 and all("-500x500" in u for u in d.images)
    assert d.specs.get("Size") == "1GB" and len(d.specs) > 5


def test_out_of_stock_and_pagination():
    web_pages = {
        MINI + "?limit=90": category_page([card("1", "Asus PN41 N4505 Mini PC", None, stock="Out Of Stock")], MINI + "?limit=90&page=2"),
        MINI + "?limit=90&page=2": category_page([card("2", "Asus PN64 i5-12500H Mini PC", 50000)]),
    }
    items = startech.list_category(MINI, fetch=lambda u: web_pages[u], delay_s=0)
    assert [(i.code, i.in_stock, i.price) for i in items] == [("1", False, None), ("2", True, 50000)]


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


def _run(env, kind, categories):
    r = env.client.post(f"/start/{kind}", data={"shop": "startech", "category": [str(c) for c in categories]})
    assert r.status_code == 200, r.text
    s = env.session()
    job = s.query(Job).order_by(Job.id.desc()).first()
    s.close()
    return job, r


def _items(env, job_id, group=None):
    s = env.session()
    q = s.query(JobItem).filter(JobItem.job_id == job_id)
    if group:
        q = q.filter(JobItem.group == group)
    out = q.order_by(JobItem.id).all()
    s.expunge_all()
    s.close()
    return out


def _gpu_shop(env):
    env.set_pages({36: GPU, 22: MINI})
    env.web.pages[GPU + "?limit=90"] = category_page(
        [
            card("501", "MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 41000, old=43000),
            card("502", "MSI GeForce RTX 5050 8G VENTUS 2X OC 8GB GDDR6 Graphics Card", 33000),
            card("503", "ASUS Dual GeForce RTX 3050 V2 8GB GDDR6 Graphics Card", 29500),
            card("504", "GIGABYTE GeForce RTX 3050 WINDFORCE OC 6GB GDDR6 Graphics Card", None, stock="Out Of Stock"),
            card("505", "ZOTAC GAMING GeForce RTX 5070 Twin Edge 12GB GDDR7 Graphics Card", 70000, highlights=["Memory: 12GB"]),
            card("506", "Colorful iGame GeForce RTX 5050 Ultra W DUO OC 8GB-V GDDR6 Graphics Card", 34000),
        ],
        GPU + "?limit=90&page=2",
    )
    env.web.pages[GPU + "?limit=90&page=2"] = category_page(
        [card("507", "PNY GeForce RTX 4060 8GB VERTO Dual Fan Graphics Card", 38000)]
    )
    env.web.pages[MINI + "?limit=90"] = category_page([card("601", "Asus NUC 14 Pro Core i5 13th Gen Mini PC", 60000)])


def test_update_prices_flow(env):
    _gpu_shop(env)
    a = env.api
    p_5060 = a.add("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 45000, 36, brand="MSI")
    p_5050 = a.add("MSI GeForce RTX 5050 8G VENTUS 2X OC 8GB GDDR6 Graphics Card", 33000, 36, brand="MSI")
    p_3050 = a.add("GIGABYTE GeForce RTX 3050 WINDFORCE OC 6GB GDDR6 Graphics Card", 27000, 36, brand="GIGABYTE")
    p_col = a.add("Colorful iGame GeForce RTX 5050 Ultra W DUO OC 8GB-V GDDR6 Gaming Card", 32000, 36, brand="Colorful")
    p_linked = a.add("Some renamed card", 30000, 36, link="503")
    p_gone = a.add("ARKTEK GeForce GTX 1660 Ti 6GB GDDR6 Graphics Card", 20000, 36, brand="ARKTEK")
    p_other_cat = a.add("Asus NUC 14 Pro Core i5 13th Gen Mini PC", 1, 22)

    job, r = _run(env, "prices", [36])
    assert "Summary" in r.text
    assert job.status == "ready", job.error
    s = job.summary
    assert s["products"] == 6, "only products in the chosen category"
    assert s["listings"] == 7, "both StarTech pages were read"
    by = {i.mis_id: i for i in _items(env, job.id)}
    assert by[p_5060].group == "change" and by[p_5060].shop_price == 41000 and by[p_5060].need_link
    assert by[p_5050].group == "same"
    assert by[p_3050].group == "change" and by[p_3050].shop_in_stock is False
    assert by[p_col].group == "check", "same brand, numbers and variant; only descriptive words differ → you decide"
    assert by[p_linked].group == "change" and not by[p_linked].need_link and by[p_linked].shop_code == "503"
    assert by[p_gone].group == "notfound"
    assert p_other_cat not in by
    assert s["changes"] == 3 and s["down"] == 2 and s["stock"] == 1

    # Nothing written yet.
    assert a.calls == []

    # Approve two of the three changes.
    r = env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "item": [by[p_5060].id, by[p_3050].id]})
    assert r.status_code == 200
    assert a.products_db[p_5060]["price"] == 41000
    assert a.links[("startech", "501")] == p_5060, "approved match is remembered"
    assert a.products_db[p_3050]["in_stock"] is False and a.products_db[p_3050]["price"] == 27000
    assert a.products_db[p_linked]["price"] == 30000, "not approved → untouched"
    done = {i.mis_id: i for i in _items(env, job.id) if i.result == "done"}
    assert set(done) == {p_5060, p_3050}
    assert "41,000" in done[p_5060].result_message

    # Next run: the remembered link is used directly.
    job2, _ = _run(env, "prices", [36])
    by2 = {i.mis_id: i for i in _items(env, job2.id)}
    assert by2[p_5060].group == "same" and not by2[p_5060].need_link


def test_check_group_lets_user_pick_the_product(env):
    _gpu_shop(env)
    pid = env.api.add("Intel GeForce RTX 3050 thing", 1, 36)  # no candidates
    pid2 = env.api.add("ZOTAC GeForce RTX 5070 Twin Edge 12GB GDDR7 Graphics Card", 75000, 36)  # words differ → check
    job, _ = _run(env, "prices", [36])
    item = next(i for i in _items(env, job.id) if i.mis_id == pid2)
    assert item.group == "check" and item.data["candidates"][0]["code"] == "505"
    r = env.client.post(
        f"/jobs/{job.id}/approve", data={"group": "check", "item": [item.id], f"choice_{item.id}": "505"}
    )
    assert r.status_code == 200
    assert env.api.products_db[pid2]["price"] == 70000
    assert env.api.links[("startech", "505")] == pid2
    assert pid in env.api.products_db


def test_link_conflict_is_reported_not_overwritten(env):
    _gpu_shop(env)
    a = env.api
    p1 = a.add("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 45000, 36)
    job, _ = _run(env, "prices", [36])
    item = next(i for i in _items(env, job.id) if i.mis_id == p1)
    a.links[("startech", "501")] = 999  # someone linked it meanwhile
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "item": [item.id]})
    item = next(i for i in _items(env, job.id) if i.mis_id == p1)
    assert item.result == "failed" and "#999" in item.result_message
    assert a.products_db[p1]["price"] == 45000


def test_two_website_products_same_shop_product_go_to_check(env):
    _gpu_shop(env)
    a = env.api
    name = "MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card"
    p1 = a.add(name, 45000, 36)
    p2 = a.add(name + " ", 44000, 36)
    job, _ = _run(env, "prices", [36])
    by = {i.mis_id: i for i in _items(env, job.id)}
    assert by[p1].group == "check" and by[p2].group == "check"


def test_approve_all_and_failure_is_shown(env):
    _gpu_shop(env)
    a = env.api
    p1 = a.add("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 45000, 36)
    p2 = a.add("PNY GeForce RTX 4060 8GB VERTO Dual Fan Graphics Card", 39000, 36)
    job, _ = _run(env, "prices", [36])
    a.fail_on = {"price"}
    r = env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "scope": "all"})
    assert "Failed" in r.text and "The website had an error" in r.text
    a.fail_on = set()
    r = env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "scope": "all"})
    assert a.products_db[p1]["price"] == 41000 and a.products_db[p2]["price"] == 38000
    assert all(i.result == "done" for i in _items(env, job.id, "change"))


def test_find_new_products_flow(env):
    _gpu_shop(env)
    a = env.api
    a.add("MSI GeForce RTX 5050 8G VENTUS 2X OC 8GB GDDR6 Graphics Card", 33000, 36)  # exists by name
    a.add("Renamed", 1, 18, link="503")  # exists by link, other category
    a.add("ZOTAC GeForce RTX 5070 Twin Edge 12GB GDDR7 Graphics Card", 75000, 36)  # maybe

    job, r = _run(env, "new", [36])
    assert job.status == "ready", job.error
    s = job.summary
    assert s["listings"] == 7 and s["exists"] == 2 and s["maybe"] == 1 and s["new"] == 4
    assert s["new_no_price"] == 1
    page = env.client.get(f"/jobs/{job.id}?group=new").text
    assert "Approve all 4" in page, "products without a price are added too (with their availability)"
    assert page.index("PNY GeForce") < page.index("GIGABYTE GeForce RTX 3050 WINDFORCE"), "no-price rows listed last"
    new = {i.shop_code: i for i in _items(env, job.id, "new")}
    assert set(new) == {"501", "504", "506", "507"}
    assert "StarTech has <strong>7</strong>" in r.text
    assert a.calls == []

    # Product page + photos for the one we add.
    url = new["501"].shop_url
    photos = ["https://www.startech.com.bd/img/a-500x500.webp", "https://www.startech.com.bd/img/b-500x500.webp"]
    env.web.pages[url] = product_page(
        "MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", "MSI",
        {"Model": "RTX 5060 8G VENTUS 2X OC", "Memory Size": "8GB", "Buy from": "x"}, photos,
    )
    env.web.images[photos[0]] = png_bytes()
    env.web.images[photos[1]] = png_bytes((0, 0, 200))
    r = env.client.post(f"/jobs/{job.id}/approve", data={"group": "new", "item": [new["501"].id]})
    created = [p for p in a.products_db.values() if p.get("created_body")]
    assert len(created) == 1
    body = created[0]["created_body"]
    assert body["brand"] == "MSI" and body["category_id"] == 36 and body["price"] == 41000
    assert body["regular_price"] == 43000
    assert body["specs"] == {"Model": "RTX 5060 8G VENTUS 2X OC", "Memory Size": "8GB"}
    assert body["model"] == "RTX 5060 8G VENTUS 2X OC"
    assert body["source"] == {"shop": "startech", "code": "501", "url": url}
    assert len(body["images"]) == 2
    img = Image.open(io.BytesIO(base64.b64decode(body["images"][0]["base64"])))
    assert img.format == "WEBP" and max(img.size) <= 1000, "photos are shrunk before upload"

    # Approving again (e.g. double click) does not create a duplicate.
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "exists", "item": [new["501"].id]})
    assert len([p for p in a.products_db.values() if p.get("created_body")]) == 1

    # A new run now sees it as existing.
    job2, _ = _run(env, "new", [36])
    assert job2.summary["exists"] == 3 and job2.summary["new"] == 3


def test_new_product_without_photo_is_refused_and_out_of_stock_is_added(env):
    _gpu_shop(env)
    job, _ = _run(env, "new", [36])
    new = {i.shop_code: i for i in _items(env, job.id, "new")}
    env.web.pages[new["507"].shop_url] = product_page("PNY RTX 4060", "PNY", {"Size": "8GB"}, ["https://x/404.webp"])
    env.web.pages[new["504"].shop_url] = product_page(
        "GIGABYTE GeForce RTX 3050 WINDFORCE OC 6GB GDDR6 Graphics Card", "GIGABYTE", {"Memory": "6GB"},
        ["https://www.startech.com.bd/image/cache/catalog/gpu/504-1-500x500.webp"],
    )
    env.web.images["https://www.startech.com.bd/image/cache/catalog/gpu/504-1-500x500.webp"] = png_bytes()
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "new", "item": [new["507"].id, new["504"].id]})
    after = {i.shop_code: i for i in _items(env, job.id)}
    assert after["507"].result == "failed" and "photo" in after["507"].result_message
    assert after["504"].result == "done" and "Out of stock" in after["504"].result_message
    body = next(p["created_body"] for p in env.api.products_db.values() if p.get("created_body"))
    assert body["stock_status"] == "out_of_stock" and body["price"] == 0 and body["in_stock"] is False


def test_maybe_duplicate_can_be_linked_instead(env):
    _gpu_shop(env)
    pid = env.api.add("ZOTAC GeForce RTX 5070 Twin Edge 12GB GDDR7 Graphics Card", 75000, 36)
    job, _ = _run(env, "new", [36])
    maybe = _items(env, job.id, "maybe")[0]
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "maybe", "item": [maybe.id], "action": "link"})
    assert env.api.links[("startech", "505")] == pid
    assert len(env.api.products_db) == 1


def test_fix_details_flow(env):
    env.set_pages({22: MINI})
    env.web.pages[MINI + "?limit=90"] = category_page(
        [card("601", "ASUS NUC 15 Pro Core 5 210H Portable Mini PC", 63000),
         card("602", "Lenovo IdeaCentre Mini 01IRH10R Core 5 210H Brand PC", 70000)]
    )
    pid = env.api.add(
        "ASUS NUC 15 Pro Core 5 210H Portable Mini PC", 63500, 22, brand="",
        specs={"processor-brand": "Intel Core 5 210H 8 Cores 12 Threads"}, photos=["/uploads/admin/old.webp"],
    )
    pid2 = env.api.add("Lenovo IdeaCentre Mini 01IRH10R Core 5 210H Brand PC", 70000, 22, brand="Lenovo",
                       specs={"Processor": "Core 5 210H"}, photos=[])
    photos = ["https://www.startech.com.bd/img/nuc-500x500.webp"]
    specs = {"Processor": "Intel Core 5 210H", "RAM": "16GB DDR5", "Storage": "512GB SSD"}
    env.web.pages["https://www.startech.com.bd/asus-nuc-15-pro-core-5-210h-portable-mini-pc"] = product_page(
        "ASUS NUC 15 Pro", "ASUS", specs, photos)
    env.web.pages["https://www.startech.com.bd/lenovo-ideacentre-mini-01irh10r-core-5-210h-brand-pc"] = product_page(
        "Lenovo", "Lenovo", {"Processor": "Core 5 210H"}, photos)
    env.web.images[photos[0]] = png_bytes()

    job, r = _run(env, "fix", [22])
    assert job.status == "ready", job.error
    assert "<strong>2</strong> have different specs" in r.text and "built-in" not in r.text
    by = {i.mis_id: i for i in _items(env, job.id)}
    assert by[pid].group == "update"
    assert by[pid].data["proposed"]["brand"] == "ASUS"
    assert by[pid2].group == "update", "same specs but not linked yet → still offered (to save the link)"
    assert env.api.calls == []

    env.client.post(f"/jobs/{job.id}/approve", data={"group": "update", "item": [by[pid].id, by[pid2].id]})
    p = env.api.products_db[pid]
    assert p["brand"] == "ASUS" and p["specifications"] == specs
    assert p["photos"] == ["/uploads/admin/old.webp"], "existing photos kept unless asked"
    assert env.api.products_db[pid2]["photos"], "product without photos gets them"
    assert env.api.links[("startech", "601")] == pid

    # With "Also replace photos"
    job2, _ = _run(env, "fix", [22])
    item = next(i for i in _items(env, job2.id) if i.mis_id == pid)
    assert item.group == "same"


def test_fix_replace_photos_option(env):
    env.set_pages({22: MINI})
    env.web.pages[MINI + "?limit=90"] = category_page([card("601", "ASUS NUC 15 Pro Core 5 210H Portable Mini PC", 63000)])
    pid = env.api.add("ASUS NUC 15 Pro Core 5 210H Portable Mini PC", 63500, 22, photos=["/uploads/admin/old.webp"])
    photos = ["https://www.startech.com.bd/img/nuc-500x500.webp"]
    env.web.pages["https://www.startech.com.bd/asus-nuc-15-pro-core-5-210h-portable-mini-pc"] = product_page(
        "ASUS NUC 15 Pro", "ASUS", {"RAM": "16GB"}, photos)
    env.web.images[photos[0]] = png_bytes()
    job, _ = _run(env, "fix", [22])
    item = _items(env, job.id, "update")[0]
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "update", "item": [item.id], "replace_photos": "1"})
    assert env.api.products_db[pid]["photos"] == ["/uploads/admin/pl-0.webp"]


# ---------------------------------------------------------------------------
# Pages and guards
# ---------------------------------------------------------------------------


def test_pages_render(env):
    env.set_pages({36: GPU})
    for url in ["/", "/start/prices", "/start/new", "/start/fix", "/history", "/setup", "/setup?tab=categories", "/setup?tab=shops"]:
        r = env.client.get(url)
        assert r.status_code == 200, url
    start = env.client.get("/start/prices").text
    assert "Graphics Card" in start and 'value="99" disabled' in start, "category without a StarTech page is greyed out"
    assert "Ryans" in env.client.get("/start/new").text


def test_start_needs_categories_and_shop(env):
    env.set_pages({36: GPU})
    env.client.get("/start/prices")  # reads categories
    r = env.client.post("/start/prices", data={"shop": "startech"})
    assert "Tick at least one category" in r.text
    r = env.client.post("/start/prices", data={"category": "36"})
    assert "Tick StarTech" in r.text
    r = env.client.post("/start/prices", data={"shop": "startech", "category": "99"})
    assert "Tick at least one category" in r.text


def test_only_one_run_at_a_time(env):
    from app import jobs

    _gpu_shop(env)
    env.client.get("/start/prices")
    s = env.session()
    busy = Job(kind="new", status="searching", category_ids=[36], category_names=["Graphics Card"])
    s.add(busy)
    s.commit()
    jobs._ACTIVE["job_id"] = busy.id
    s.close()
    r = env.client.post("/start/prices", data={"shop": "startech", "category": "36"})
    assert "Another run is still working" in r.text
    s = env.session()
    assert s.query(Job).count() == 1, "no second run was created"
    s.close()
    jobs._ACTIVE["job_id"] = None


def test_page_read_error_is_reported(env):
    env.set_pages({36: GPU, 22: "https://www.startech.com.bd/missing"})
    env.web.pages[GPU + "?limit=90"] = category_page([card("1", "MSI RTX 5060 8GB", 1000)])
    job, r = _run(env, "prices", [36, 22])
    assert job.status == "ready"
    assert any("could not read" in e for e in job.summary["errors"])
    assert "could not be read" in r.text


def test_website_unreachable_fails_cleanly(env):
    _gpu_shop(env)
    env.client.get("/start/prices")

    def boom(*a, **k):
        import httpx

        raise httpx.ConnectError("connection refused")

    env.api.products = boom
    job, r = _run(env, "prices", [36])
    assert job.status == "paused", "no connection: the run waits for you instead of failing"
    assert "Internet connection lost" in job.state["paused_reason"]
    assert "Resume" in r.text


def test_paging_and_search(env):
    env.set_pages({36: GPU})
    cards = [card(str(1000 + i), f"MSI GeForce RTX {4000 + i} 8GB Graphics Card", 1000 + i) for i in range(120)]
    env.web.pages[GPU + "?limit=90"] = category_page(cards)
    job, _ = _run(env, "new", [36])
    assert job.summary["new"] == 120
    r = env.client.get(f"/jobs/{job.id}?group=new&page=3")
    assert "Page 3 of 3" in r.text and r.text.count('class="row-box"') == 20
    r = env.client.get(f"/jobs/{job.id}?group=new&q=RTX 4007")
    assert "1 row" in r.text


def test_names_are_escaped(env):
    env.set_pages({36: GPU})
    env.web.pages[GPU + "?limit=90"] = category_page([card("1", "<script>alert(1)</script> RTX 9999", 1000)])
    job, _ = _run(env, "new", [36])
    html = env.client.get(f"/jobs/{job.id}?group=new").text
    assert "<script>alert(1)</script>" not in html


def test_setup_pages_saved_and_non_startech_rejected(env):
    env.client.get("/setup?tab=categories")
    env.client.post("/setup/categories/refresh")
    r = env.client.post("/setup/pages", data={"page_36": GPU, "page_22": "https://evil.example/x", "page_18": ""})
    assert "not StarTech pages" in r.text
    from app.settings_store import get_pages

    s = env.session()
    pages = get_pages(s)["startech"]
    s.close()
    assert pages["36"] == GPU and "18" not in pages
    assert pages["22"].startswith("https://www.startech.com.bd/"), "a rejected link keeps the previous page"


def test_setup_website_and_test(env):
    r = env.client.post("/setup/website", data={"base_url": "ftp://x"})
    assert "must start with https://" in r.text
    env.client.post("/setup/website", data={"base_url": "https://example.com/"})
    env.api.add("x", 1, 36)
    r = env.client.post("/setup/test")
    assert "Connected. Your website has 1 products." in r.text
    r = env.client.post("/setup/website", data={"base_url": "https://example.com", "access_key": "k2", "then_test": "1"})
    assert "access key saved. Connected. Your website has 1 products." in r.text


def test_missing_key_gives_clear_message():
    import httpx

    from app.mis_api import MisApi, MisApiError

    sent = []
    api = MisApi("http://site", "  ", client=httpx.Client(transport=httpx.MockTransport(lambda r: sent.append(r))))
    with pytest.raises(MisApiError, match="No access key is saved"):
        api.products()
    assert not sent, "nothing is sent without a key"


def test_old_website_api_is_refused():
    import httpx

    from app.mis_api import MisApi, MisApiError

    def handler(request):
        return httpx.Response(200, json={"success": True, "count": 0, "products": []})

    api = MisApi("http://old-site", "t", client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(MisApiError, match="too old"):
        api.products()

    def handler2(request):
        assert request.headers["Authorization"] == "Bearer t"
        assert request.url.params["category_ids"] == "36,22"
        return httpx.Response(200, json={"success": True, "api_version": 3, "products": [{"id": 1}]})

    api = MisApi("http://new-site", "t", client=httpx.Client(transport=httpx.MockTransport(handler2)))
    assert api.products([36, 22]) == [{"id": 1}]


def test_debug_log_records_run_and_hides_secrets(env):
    from app.logsetup import LOG_FILE, tail

    _gpu_shop(env)
    pid = env.api.add("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 45000, 36)
    job, _ = _run(env, "prices", [36])
    item = next(i for i in _items(env, job.id) if i.mis_id == pid)
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "item": [item.id]})
    log = tail(2000)
    assert f"job {job.id} prices START" in log and f"job {job.id} prices READY" in log
    assert "startech page https://www.startech.com.bd/component/graphics-card?limit=90 -> 6 products" in log
    assert f"match #{pid}" in log and "WRITE end: 1 done, 0 failed" in log
    assert "test-token" not in LOG_FILE.read_text(encoding="utf-8")
    r = env.client.get("/setup?tab=log")
    assert "Debug log" in r.text and "WRITE end" in r.text
    assert "WRITE end" in env.client.get("/setup/log.txt").text


def test_api_log_hides_photos_and_token():
    import logging

    import httpx

    from app.mis_api import MisApi

    records = []

    class H(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    h = H()
    logging.getLogger("app.mis_api").addHandler(h)
    try:
        api = MisApi("http://site", "secret-token-xyz", client=httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(201, json={"success": True, "id": 5, "created": True}))))
        api.create_product({"name": "X", "images": [{"base64": "A" * 40000, "ext": ".webp"}], "specs": {"a": "1"}})
    finally:
        logging.getLogger("app.mis_api").removeHandler(h)
    text = "\n".join(records)
    assert "POST /api/store/products" in text and "<1 photos, 29 KB>" in text and "<1 specs>" in text
    assert "AAAA" not in text and "secret-token-xyz" not in text


def test_link_with_trailing_space_is_cleaned():
    html = category_page([card("9", "Prolink 1500VA Offline UPS", 9000)]).replace(
        'href="https://www.startech.com.bd/prolink-1500va-offline-ups"', 'href="https://www.startech.com.bd/prolink-1500va-offline-ups "')
    items, _ = startech.parse_category_page(html, "https://www.startech.com.bd/ups")
    assert items[0].url == "https://www.startech.com.bd/prolink-1500va-offline-ups"
    seen = []
    startech.fetch_product("https://www.startech.com.bd/x ", fetch=lambda u: seen.append(u) or "<html></html>")
    assert seen == ["https://www.startech.com.bd/x"]


def test_access_key_saved_in_setup_never_logged_and_support_file_is_clean(env, monkeypatch):
    import io
    import json
    import zipfile

    from app.logsetup import LOG_FILE
    from app.mis_api import MisApi
    from app.paths import key_file, read_saved_key

    monkeypatch.delenv("STORE_API_TOKEN", raising=False)
    r = env.client.post("/setup/website", data={"base_url": "https://missolution.com.bd", "access_key": " super-secret-key-123 "})
    assert "access key saved" in r.text
    assert read_saved_key() == "super-secret-key-123"
    assert MisApi.from_settings({"base_url": "x"}).token == "super-secret-key-123"
    assert "saved on this computer" in env.client.get("/setup?tab=website").text
    assert "super-secret-key-123" not in env.client.get("/setup?tab=website").text

    # Empty field keeps it; "remove" deletes it.
    env.client.post("/setup/website", data={"base_url": "https://missolution.com.bd", "access_key": ""})
    assert read_saved_key() == "super-secret-key-123"

    # Even if the key ever got into the log, the support file removes it.
    import logging
    logging.getLogger("app.test").warning("oops super-secret-key-123 leaked")
    r = env.client.get("/support/file")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "info.json" in names and "recent-runs.json" in names and "logs/price-lagbe.log" in names
    everything = "".join(z.read(n).decode() for n in names)
    assert "super-secret-key-123" not in everything and "[access key removed]" in everything
    info = json.loads(z.read("info.json"))
    assert info["access_key_set"] is True and info["app_version"]
    assert "super-secret-key-123" not in LOG_FILE.read_text(encoding="utf-8").replace("oops super-secret-key-123 leaked", "")

    env.client.post("/setup/website", data={"base_url": "https://missolution.com.bd", "clear_key": "1"})
    assert read_saved_key() == "" and not key_file().exists()


def test_log_tab_has_support_buttons_and_footer_version(env):
    from app import __version__

    html = env.client.get("/setup?tab=log").text
    assert "Save support file" in html and "Open log folder" in html
    assert f"Price Lagbe {__version__}" in html


def test_unexpected_error_page(env, monkeypatch):
    from fastapi.testclient import TestClient

    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(env.main, "get_categories", boom)
    client = TestClient(env.main.app, raise_server_exceptions=False)
    r = client.get("/start/prices")
    assert r.status_code == 500 and "save the support file" in r.text and "kaboom" not in r.text


@pytest.mark.skipif(__import__("os").name == "nt", reason="fakes Linux paths")
def test_data_folder_per_user_when_packaged(monkeypatch, tmp_path):
    import sys

    from app import paths

    monkeypatch.delenv("PRICE_LAGBE_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(paths.os, "name", "posix")
    assert paths.data_dir() == tmp_path / "pricelagbe"


def test_dhaka_time_zone_available():
    from zoneinfo import ZoneInfo

    assert ZoneInfo("Asia/Dhaka").key == "Asia/Dhaka"


def test_dropped_connection_is_tried_again():
    import httpx

    from app.mis_api import MisApi

    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, json={"success": True, "id": 350, "linked": True})

    api = MisApi("http://site", "k", client=httpx.Client(transport=httpx.MockTransport(handler)))
    api.sleep = lambda s: None
    assert api.link(350, "startech", "51615", "https://x")["linked"] is True
    assert len(calls) == 2


def test_dropped_connection_twice_fails():
    import httpx

    from app.mis_api import MisApi

    def handler(request):
        raise httpx.RemoteProtocolError("gone")

    api = MisApi("http://site", "k", client=httpx.Client(transport=httpx.MockTransport(handler)))
    api.sleep = lambda s: None
    with pytest.raises(httpx.RemoteProtocolError):
        api.products()


def test_file_manager_gets_system_libraries(monkeypatch):
    import sys

    from app.support import system_env

    monkeypatch.setenv("LD_LIBRARY_PATH", "/opt/pricelagbe/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/local/lib")
    assert system_env()["LD_LIBRARY_PATH"] == "/usr/local/lib"
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert "LD_LIBRARY_PATH" not in system_env()


def test_progress_percent_and_status(env):
    from app import jobs
    from app.models import Job

    s = env.session()
    job = Job(kind="prices", category_ids=[36], category_names=["Graphics Card"], status="searching")
    s.add(job); s.commit()
    jobs._progress(s, job, "Reading", 40, phase="search")
    pct, eta = jobs.percent(job.id)
    assert pct == 40 and eta is None  # no estimate in the first seconds
    jobs.PERCENT[job.id]["started"] -= 60
    pct, eta = jobs.percent(job.id)
    assert 80 <= eta <= 100  # 60 s for 40 % -> about 90 s left
    r = env.client.get(f"/jobs/{job.id}/status").json()
    assert r["percent"] == 40 and r["status"] == "searching"
    jobs._done(job)
    assert jobs.percent(job.id) == (None, None)
    s.close()


def test_run_sends_notifications(env, monkeypatch):
    from app import notify

    sent = []
    monkeypatch.setattr(notify, "send", lambda title, body, path="/": sent.append((title, body, path)))
    _gpu_shop(env)
    env.api.add("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 40000, 36)
    env.client.get("/start/prices")
    env.client.post("/start/prices", data={"shop": "startech", "category": "36"})
    assert [t for t, _b, _p in sent] == ["Update prices: search finished"]
    assert "1 price/stock change(s) to review" in sent[0][1] and sent[0][2].startswith("/jobs/")


def test_notification_text_for_writes(monkeypatch):
    from types import SimpleNamespace

    from app import notify

    sent = []
    monkeypatch.setattr(notify, "send", lambda title, body, path="/": sent.append((title, body)))
    notify.write_done(SimpleNamespace(kind="new", id=3), 5, 1)
    notify.write_done(SimpleNamespace(kind="prices", id=4), 7, 0)
    assert sent[0] == ("Find new products: done", "5 written to your website, 1 failed. Click to see which.")
    assert sent[1] == ("Update prices: done", "All 7 written to your website.")


@pytest.mark.parametrize(
    "price,stock,expected",
    [
        (5000, "", "in_stock"),
        (None, "Out Of Stock", "out_of_stock"),
        (None, "Up Coming", "upcoming"),
        (None, "Call for Price", "contact_for_price"),
        (None, "Pre Order", "pre_order"),
    ],
)
def test_startech_card_status(price, stock, expected):
    html = category_page([card("1", "Test Brand X100 Thing", price, stock=stock)])
    if stock and price is None:
        html = html.replace("<span>Out Of Stock</span>", f"<span>{stock}</span>")
    items, _ = startech.parse_category_page(html, GPU)
    assert items[0].status == expected
    assert items[0].in_stock is (expected == "in_stock")
    assert (items[0].price is None) == (expected != "in_stock")


def test_status_change_is_written(env):
    env.set_pages({36: GPU})
    env.web.pages[GPU + "?limit=90"] = category_page(
        [card("801", "MSI GeForce RTX 5090 32G SUPRIM 32GB GDDR7 Graphics Card", None, stock="Up Coming")]
    )
    env.web.pages[GPU + "?limit=90"] = env.web.pages[GPU + "?limit=90"].replace("<span>Out Of Stock</span>", "<span>Up Coming</span>")
    pid = env.api.add("MSI GeForce RTX 5090 32G SUPRIM 32GB GDDR7 Graphics Card", 400000, 36, brand="MSI")
    job, _ = _run(env, "prices", [36])
    row = _items(env, job.id, "change")[0]
    assert row.mis_id == pid
    page = env.client.get(f"/jobs/{job.id}?group=change").text
    assert "In stock" in page and "Upcoming" in page
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "item": [row.id]})
    assert env.api.products_db[pid]["stock_status"] == "upcoming"
    assert env.api.products_db[pid]["price"] == 400000, "no StarTech price: your price is kept"
    assert "In stock → Upcoming" in _items(env, job.id)[0].result_message



# ---------------------------------------------------------------------------
# Pause / resume / stop, lost connection, shutdown
# ---------------------------------------------------------------------------


def _price_run_with_changes(env):
    _gpu_shop(env)
    a = env.api
    ids = [
        a.add("MSI GeForce RTX 5060 8G VENTUS 2X OC 8GB GDDR7 Graphics Card", 45000, 36, brand="MSI"),
        a.add("ASUS Dual GeForce RTX 3050 V2 8GB GDDR6 Graphics Card", 30000, 36, brand="ASUS"),
        a.add("ZOTAC GAMING GeForce RTX 5070 Twin Edge 12GB GDDR7 Graphics Card", 80000, 36, brand="ZOTAC"),
    ]
    job, _ = _run(env, "prices", [36])
    rows = _items(env, job.id, "change")
    assert len(rows) == 3
    return job, rows, ids


def _job(env, job_id):
    s = env.session()
    job = s.get(Job, job_id)
    s.expunge_all()
    s.close()
    return job


def test_pause_during_write_and_resume(env):
    from app import jobs

    job, rows, ids = _price_run_with_changes(env)
    real = env.api.set_price
    calls = {"n": 0}

    def set_price(pid, price):
        calls["n"] += 1
        if calls["n"] == 1:
            jobs.request_control(job.id, "pause")  # you press Pause while the first row is written
        return real(pid, price)

    env.api.set_price = set_price
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "scope": "all"})
    j = _job(env, job.id)
    assert j.status == "paused" and j.state["phase"] == "write" and "Paused by you" in j.state["paused_reason"]
    done = [r for r in _items(env, job.id) if r.result == "done"]
    assert len(done) == 1, "the row in progress finished; the rest waits"
    page = env.client.get(f"/jobs/{job.id}").text
    assert "Resume" in page and "Paused while writing" in page

    r = env.client.post(f"/jobs/{job.id}/resume")
    j = _job(env, job.id)
    assert j.status == "ready" and not j.state
    assert all(r.result == "done" for r in _items(env, job.id, "change"))
    assert calls["n"] == 3, "each row written once: the finished row is not written again"


def test_lost_connection_while_writing_pauses_and_nothing_fails(env):
    import httpx

    job, rows, ids = _price_run_with_changes(env)
    real = env.api.set_price
    down = {"on": True}

    def set_price(pid, price):
        if down["on"]:
            raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution")
        return real(pid, price)

    env.api.set_price = set_price
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "scope": "all"})
    j = _job(env, job.id)
    assert j.status == "paused" and "Internet connection lost" in j.state["paused_reason"]
    assert not [r for r in _items(env, job.id) if r.result == "failed"], "rows are not marked failed"
    down["on"] = False
    env.client.post(f"/jobs/{job.id}/resume")
    assert _job(env, job.id).status == "ready"
    assert all(r.result == "done" for r in _items(env, job.id, "change"))


def test_stop_while_paused_keeps_what_was_written(env):
    from app import jobs

    job, rows, ids = _price_run_with_changes(env)
    real = env.api.set_price

    def set_price(pid, price):
        jobs.request_control(job.id, "pause")
        return real(pid, price)

    env.api.set_price = set_price
    env.client.post(f"/jobs/{job.id}/approve", data={"group": "change", "scope": "all"})
    env.client.post(f"/jobs/{job.id}/stop")
    j = _job(env, job.id)
    assert j.status == "ready" and not j.state
    results = [r.result for r in _items(env, job.id, "change")]
    assert results.count("done") == 1 and results.count("") == 2


def test_search_pauses_on_lost_connection_and_continues_with_the_next_category(env):
    import httpx

    _gpu_shop(env)
    env.set_pages({36: GPU, 22: MINI})
    env.web.pages[MINI + "?limit=90"] = category_page([card("701", "ASUS NUC 15 Pro Core 5 210H Portable Mini PC", 63000)])
    env.api.add("ASUS NUC 15 Pro Core 5 210H Portable Mini PC", 60000, 22, brand="ASUS")
    real_fetch = env.web.fetch
    down = {"on": True}

    def fetch(url):
        if "portable-mini-pc" in url and down["on"]:
            raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution")
        return real_fetch(url)

    env.web.fetch = fetch
    env.client.get("/start/prices")
    r = env.client.post("/start/prices", data={"shop": "startech", "category": ["36", "22"]})
    s = env.session()
    job = s.query(Job).order_by(Job.id.desc()).first()
    s.expunge_all(); s.close()
    assert job.status == "paused" and job.state["phase"] == "search"
    assert job.state["done_cats"] == [36], "the graphics card pages are saved"
    gpu_reads = sum(1 for u in env.web.fetched if "graphics-card" in u)

    down["on"] = False
    env.client.post(f"/jobs/{job.id}/resume")
    j = _job(env, job.id)
    assert j.status == "ready", j.error
    assert sum(1 for u in env.web.fetched if "graphics-card" in u) == gpu_reads, "finished categories are not read again"
    assert j.summary["listings"] == 8 and j.summary["products"] == 1


def test_closing_the_app_pauses_running_jobs(env):
    from app.main import pause_interrupted_runs

    s = env.session()
    a = Job(kind="new", category_ids=[36], category_names=["Graphics Card"], status="searching",
            state={"phase": "search", "pages": {}, "done_cats": [36]})
    b = Job(kind="prices", category_ids=[36], category_names=["Graphics Card"], status="writing",
            state={"phase": "write", "pending": [1, 2], "options": {}})
    c = Job(kind="prices", category_ids=[36], category_names=["Graphics Card"], status="searching", state={})
    s.add_all([a, b, c]); s.commit()
    ids = (a.id, b.id, c.id)
    s.close()
    pause_interrupted_runs()
    ja, jb, jc = (_job(env, i) for i in ids)
    assert ja.status == "paused" and "closed" in ja.state["paused_reason"]
    assert jb.status == "paused" and jb.state["pending"] == [1, 2]
    assert jc.status == "failed", "runs from older versions without a saved place can't continue"


def test_stop_a_paused_search(env):
    s = env.session()
    j = Job(kind="new", category_ids=[36], category_names=["Graphics Card"], status="paused",
            state={"phase": "search", "pages": {}, "done_cats": [], "paused_reason": "x"})
    s.add(j); s.commit(); jid = j.id; s.close()
    env.client.post(f"/jobs/{jid}/stop")
    assert _job(env, jid).status == "stopped"
    assert "was stopped" in env.client.get(f"/jobs/{jid}").text


def test_photo_falls_back_to_the_original_when_the_500px_copy_is_missing():
    from app.photos import prepare_images

    got = []

    def download(url):
        got.append(url)
        if "-500x500" in url:
            raise RuntimeError("Client error '403 Forbidden'")
        return png_bytes()

    out = prepare_images(["https://www.startech.com.bd/image/cache/catalog/battery/asus f9/asus-f9-500x500.webp"],
                         download=download)
    assert len(out) == 1
    assert got[1] == "https://www.startech.com.bd/image/catalog/battery/asus f9/asus-f9.webp"


def test_photo_download_raises_when_the_internet_is_gone():
    import httpx

    from app.photos import prepare_images

    def download(url):
        raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution")

    with pytest.raises(httpx.ConnectError):
        prepare_images(["https://www.startech.com.bd/image/cache/catalog/x-500x500.webp"], download=download)


def test_status_has_live_details(env):
    from app import jobs

    s = env.session()
    j = Job(kind="new", category_ids=[36], category_names=["Graphics Card"], status="searching", state={})
    s.add(j); s.commit()
    jobs._progress(s, j, "Reading", 10, phase="search", stage="Reading StarTech category pages",
                   category="Graphics Card", category_n=1, category_total=3, page=2)
    d = env.client.get(f"/jobs/{j.id}/status").json()["details"]
    assert d["category"] == "Graphics Card" and d["page"] == 2 and d["category_total"] == 3
    jobs._done(j)
    s.close()



def test_website_filter_values_are_not_a_difference():
    from app.jobs import _details_same

    cur = {"brand": "ASUS", "specs": {"Capacity": "1TB", "capacity__filter": "1TB", "interface__filter": "SATA"}}
    new = {"brand": "ASUS", "specs": {"Capacity": "1TB"}}
    assert _details_same(cur, new)
