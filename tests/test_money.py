from app.money import Money, major_to_minor, parse_price


def test_parse_en_format():
    assert major_to_minor("1,299.00", "en") == 129900
    assert major_to_minor("1299.5", "en") == 129950
    assert major_to_minor("10", "en") == 1000


def test_parse_eu_format():
    assert major_to_minor("1.299,00", "eu") == 129900
    assert major_to_minor("950,00", "eu") == 95000
    assert major_to_minor("2.950,00", "eu") == 295000


def test_parse_price_from_text():
    assert parse_price("BDT 1,450.00", "en") == 145000
    assert parse_price("1.299,00 tk", "eu") == 129900


def test_money_never_float():
    m = Money(129900, "BDT")
    assert isinstance(m.minor, int)
    assert m.format_major("en") == "1,299.00"
    assert m.format_major("eu") == "1.299,00"
