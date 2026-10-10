from brisage.ui.format import parse_kamas


def test_parse_kamas():
    assert parse_kamas("30000") == 30_000
    assert parse_kamas("30 000") == parse_kamas("30 000 kamas") == 30_000
    assert parse_kamas("30k") == parse_kamas("30 K") == 30_000
    assert parse_kamas("1,5M") == parse_kamas("1.5m") == 1_500_000
    assert parse_kamas("") is None
    assert parse_kamas("abc") is None and parse_kamas("1,5") is None
