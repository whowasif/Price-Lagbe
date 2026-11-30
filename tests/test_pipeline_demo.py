from app.demo import _file_fetcher, load_demo_and_run
from app.models import NewProductResult, PriceChange, Product
from app.pipeline import run_sync


def test_demo_run_pending_store_and_not_updated(db_session):
    base = "http://127.0.0.1:8741"
    run = load_demo_and_run(db_session, base)
    assert run.status == "ok"

    pending_prices = (
        db_session.query(PriceChange)
        .filter_by(run_id=run.id, status="pending_store")
        .all()
    )
    assert len(pending_prices) >= 4
    for pc in pending_prices:
        assert "not connected" in pc.reason
        assert pc.old_price_minor is not None
        assert pc.new_price_minor is not None
        assert pc.source_url

    hub = db_session.query(Product).filter_by(mpn="MPN-HUB7").one()
    assert hub.price_minor == 129900  # lower peer (Shop B eu format)

    # Peer-only new product (lamp)
    news = (
        db_session.query(NewProductResult)
        .filter_by(run_id=run.id, status="pending_store")
        .all()
    )
    assert any("Desk Lamp" in n.name for n in news)

    # Discovery dock with no peer price → held
    held = (
        db_session.query(NewProductResult)
        .filter_by(run_id=run.id, status="held_pending_peer_price")
        .all()
    )
    assert any("Dock" in h.name for h in held)
    assert any("waiting for StarTech/Ryans" in h.reason for h in held)

    missing = (
        db_session.query(PriceChange)
        .filter_by(run_id=run.id, status="not_updated")
        .all()
    )
    assert any("Headphones" in m.product_name for m in missing)


def test_second_run_does_not_duplicate_new_product(db_session):
    base = "http://127.0.0.1:8741"
    load_demo_and_run(db_session, base)
    fetcher = _file_fetcher(base)
    run2 = run_sync(db_session, is_demo=True, fetcher=fetcher, check_robots=False)
    assert run2.status == "ok"
    news2 = (
        db_session.query(NewProductResult)
        .filter_by(run_id=run2.id, status="pending_store")
        .all()
    )
    assert news2 == []
