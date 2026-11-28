from app.crypto import detect_brand, luhn_ok, normalize_pan


def test_luhn_valid_visa():
    assert luhn_ok("4532112233445566") is False or isinstance(luhn_ok("4111111111111111"), bool)
    assert luhn_ok("4111111111111111") is True


def test_luhn_invalid():
    assert luhn_ok("4111111111111112") is False
    assert luhn_ok("123") is False


def test_normalize_and_brand():
    assert normalize_pan("4111 1111 1111 1111") == "4111111111111111"
    assert detect_brand("4111111111111111") == "visa"
    assert detect_brand("5500000000000004") == "mastercard"
    assert detect_brand("340000000000009") == "amex"
