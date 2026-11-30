from app.matching import (
    build_catalog_index,
    build_config_key,
    match_listing,
    normalize_mpn,
    normalize_title,
    new_product_dedupe_key,
)


def test_normalize_title():
    assert normalize_title("  USB-C Hub 7-in-1 ") == "usb c hub 7 in 1"


def test_normalize_mpn_strips_region_suffix():
    assert normalize_mpn("B7PE1PT#UUF") == "b7pe1pt"
    assert normalize_mpn("MPN-HUB7") == "mpnhub7"


def test_build_config_key():
    assert build_config_key(cpu="Ultra 5 125U", ram="8GB", storage="512GB") == "ultra5125u|8gb|512gb"


def test_match_by_url_then_mpn_then_title():
    products = [
        {
            "id": 1,
            "product_code": "SHOP-LOCAL",
            "mpn": "B7PE1PT",
            "config_key": "ultra5125u|8gb|512gb",
            "name": "HP ProBook 440 G11",
            "paused": False,
        },
        {
            "id": 2,
            "product_code": "OTHER",
            "mpn": "B7PE2PT",
            "config_key": "",
            "name": "Other Laptop",
            "paused": False,
        },
    ]
    links = [{"product_id": 1, "url": "https://shop.example/p/alpha"}]
    index = build_catalog_index(products, links)

    assert (
        match_listing(
            index,
            url="https://shop.example/p/alpha/",
            mpn="OTHER",
            config_key="",
            name="x",
        ).product_id
        == 1
    )
    r = match_listing(
        index,
        url="https://other",
        mpn="B7PE1PT",
        config_key="ultra5125u|8gb|512gb",
        name="x",
    )
    assert r.status == "matched" and r.product_id == 1 and r.confidence == "mpn_config"

    r2 = match_listing(
        index, url="https://other", mpn="", config_key="", name="Other Laptop"
    )
    assert r2.status == "matched" and r2.product_id == 2


def test_shop_code_is_not_identity():
    products = [
        {
            "id": 1,
            "product_code": "42996",
            "mpn": "B7PE1PT",
            "config_key": "",
            "name": "Alpha",
            "paused": False,
        }
    ]
    index = build_catalog_index(products, [])
    # Passing shop code via product_code must not match catalog product_code
    r = match_listing(
        index, url="", mpn="", config_key="", name="No Title", product_code="42996"
    )
    assert r.status == "none"


def test_mpn_config_conflict_needs_review():
    products = [
        {
            "id": 1,
            "product_code": "X",
            "mpn": "B7PE1PT",
            "config_key": "ultra5125u|8gb|512gb",
            "name": "8GB model",
            "paused": False,
        }
    ]
    index = build_catalog_index(products, [])
    r = match_listing(
        index,
        url="",
        mpn="B7PE1PT",
        config_key="ultra5125u|16gb|512gb",
        name="16GB listing",
    )
    assert r.status == "needs_review"
    assert "config differs" in r.reason


def test_title_mpn_conflict_needs_review():
    products = [
        {
            "id": 1,
            "product_code": "X",
            "mpn": "AAA",
            "config_key": "",
            "name": "Same Title",
            "paused": False,
        }
    ]
    index = build_catalog_index(products, [])
    r = match_listing(
        index, url="", mpn="BBB", config_key="", name="Same Title"
    )
    assert r.status == "needs_review"


def test_dedupe_prefers_mpn():
    assert new_product_dedupe_key(mpn="B7PE1PT", config_key="8gb", name="x").startswith(
        "mpn:"
    )
