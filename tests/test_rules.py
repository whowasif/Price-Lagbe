from app.rules import PeerOffer, decide_price


def test_lower_of_two():
    d = decide_price(
        current_price_minor=150000,
        source_prices=[145000, 129900],
        rule={"ignore_delta_minor": 1},
    )
    assert d.applied
    assert d.new_price_minor == 129900


def test_ignore_oos_peer():
    d = decide_price(
        current_price_minor=150000,
        offers=[
            PeerOffer(price_minor=100000, in_stock=False, url="a"),
            PeerOffer(price_minor=129900, in_stock=True, url="b"),
        ],
        rule={"ignore_delta_minor": 1},
    )
    assert d.applied
    assert d.new_price_minor == 129900
    assert d.chosen and d.chosen.url == "b"


def test_all_peers_unavailable():
    d = decide_price(
        current_price_minor=150000,
        offers=[
            PeerOffer(price_minor=None, in_stock=False, url="a"),
            PeerOffer(price_minor=None, in_stock=False, url="b"),
        ],
        rule={"ignore_delta_minor": 1},
    )
    assert d.all_peers_unavailable
    assert not d.applied


def test_min_price_floor():
    d = decide_price(
        current_price_minor=200000,
        source_prices=[50000],
        rule={"ignore_delta_minor": 1, "min_price_minor": 100000},
    )
    assert d.applied
    assert d.new_price_minor == 100000


def test_margin_floor():
    d = decide_price(
        current_price_minor=200000,
        source_prices=[100000],
        cost_minor=100000,
        rule={"ignore_delta_minor": 1, "margin_percent": 20},
    )
    assert d.applied
    assert d.new_price_minor == 120000


def test_ignore_tiny_delta():
    d = decide_price(
        current_price_minor=100000,
        source_prices=[100000],
        rule={"ignore_delta_minor": 1},
    )
    assert not d.applied
