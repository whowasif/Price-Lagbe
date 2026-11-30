from starlette.testclient import TestClient

from app.demo import _file_fetcher, configure_demo_sources, seed_demo_catalog
from app.models import NewProductResult, PriceChange, Product
from app.pipeline import run_sync
from app.settings_store import get_store_api, set_setting
from tests.fake_store import fake_store_app, force_store_error, reset_fake_store


class StoreHttpClient:
    def __init__(self, app, base_url: str = "http://store.test"):
        self._tc = TestClient(app, base_url=base_url)
        self.base_url = base_url

    def request(self, method, url, **kwargs):
        return self._tc.request(method, url, **kwargs)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def put(self, url, **kwargs):
        return self.request("PUT", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def close(self):
        self._tc.close()


def _enable_store(db, client: StoreHttpClient):
    cfg = get_store_api(db)
    cfg.update(
        {
            "enabled": True,
            "base_url": "http://store.test",
            "auth_type": "none",
            "list_path": "/products",
            "list_json_path": "products",
            "update_method": "PUT",
            "update_path": "/products/{external_id}/price",
            "update_body": '{"price": {price}}',
            "stock_method": "PUT",
            "stock_path": "/products/{external_id}/stock",
            "stock_body": '{"in_stock": {in_stock}}',
            "content_method": "PUT",
            "content_path": "/products/{external_id}",
            "content_body": '{"name": "{name}", "image": "{image}", "specs": "{specs}", "source_url": "{source_url}"}',
            "create_method": "POST",
            "create_path": "/products",
            "create_body": (
                '{"name": "{name}", "price": {price}, "sku": "{product_code}", '
                '"mpn": "{mpn}", "image": "{image}", "category": "{category}", '
                '"source_url": "{source_url}", "specs": "{specs}"}'
            ),
            "map_external_id": "id",
        }
    )
    set_setting(db, "store_api", cfg)
    return client


def test_successful_push_through_fake_store(db_session):
    reset_fake_store()
    client = _enable_store(db_session, StoreHttpClient(fake_store_app))

    base = "http://127.0.0.1:8741"
    configure_demo_sources(db_session, base)
    seed_demo_catalog(db_session, base_url=base)
    for p in db_session.query(Product).all():
        if p.external_id:
            client.put(
                f"/products/{p.external_id}/price",
                json={"price": f"{p.price_minor // 100}.{p.price_minor % 100:02d}"},
            )

    fetcher = _file_fetcher(base)
    run = run_sync(
        db_session,
        is_demo=True,
        fetcher=fetcher,
        check_robots=False,
        store_client=client,
    )
    assert run.status == "ok"

    written = (
        db_session.query(PriceChange)
        .filter_by(run_id=run.id, status="written")
        .all()
    )
    assert len(written) >= 4

    created = (
        db_session.query(NewProductResult)
        .filter_by(run_id=run.id, status="written")
        .all()
    )
    assert any("Desk Lamp" in c.name for c in created)

    listed = client.get("/products").json()["products"]
    assert any("Desk Lamp" in (p.get("name") or "") for p in listed)
    client.close()


def test_failed_push_reported(db_session):
    reset_fake_store()
    force_store_error(True)
    client = _enable_store(db_session, StoreHttpClient(fake_store_app))

    base = "http://127.0.0.1:8741"
    configure_demo_sources(db_session, base)
    seed_demo_catalog(db_session, base_url=base)

    fetcher = _file_fetcher(base)
    run = run_sync(
        db_session,
        is_demo=True,
        fetcher=fetcher,
        check_robots=False,
        store_client=client,
    )
    assert run.status == "ok"
    failed_prices = (
        db_session.query(PriceChange).filter_by(run_id=run.id, status="failed").all()
    )
    failed_new = (
        db_session.query(NewProductResult)
        .filter_by(run_id=run.id, status="failed")
        .all()
    )
    assert failed_prices or failed_new
    reasons = [x.reason for x in failed_prices] + [x.reason for x in failed_new]
    assert any("forced store error" in r or "500" in r for r in reasons)
    client.close()
