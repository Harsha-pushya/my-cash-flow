import hashlib
import hmac
import re
from datetime import UTC, datetime

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

PAN_RE = re.compile(r"^\d{13,19}$")
CVV_RE = re.compile(r"^\d{3,4}$")


def _fernet() -> Fernet:
    key = get_settings().card_encryption_key.encode("utf-8")
    if len(key) < 32:
        raise RuntimeError("CARD_ENCRYPTION_KEY is missing or invalid. Generate one with scripts/generate_keys.py")
    return Fernet(key)


def pan_hash(pan: str) -> str:
    secret = get_settings().secret_key.encode("utf-8")
    return hmac.new(secret, pan.encode("utf-8"), hashlib.sha256).hexdigest()


def encrypt_pan(pan: str) -> str:
    return _fernet().encrypt(pan.encode("utf-8")).decode("utf-8")


def decrypt_pan(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt card data") from exc


def luhn_ok(pan: str) -> bool:
    digits = [int(c) for c in pan if c.isdigit()]
    if len(digits) < 13:
        return False
    checksum = 0
    parity = len(digits) % 2
    for i, d in enumerate(digits):
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def normalize_pan(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


def detect_brand(pan: str) -> str:
    if pan.startswith("4"):
        return "visa"
    two = int(pan[:2]) if len(pan) >= 2 and pan[:2].isdigit() else 0
    four = int(pan[:4]) if len(pan) >= 4 and pan[:4].isdigit() else 0
    if 51 <= two <= 55 or 2221 <= four <= 2720:
        return "mastercard"
    if pan.startswith(("34", "37")):
        return "amex"
    if pan.startswith(("60", "65", "81", "508")):
        return "rupay"
    return "unknown"


def mask_pan(last4: str) -> str:
    return f"**** **** **** {last4}"


def format_expiry(month: int, year: int) -> str:
    return f"{month:02d}/{str(year)[-2:]}"


def expiry_valid(month: int, year: int) -> bool:
    if month < 1 or month > 12:
        return False
    now = datetime.now(UTC)
    return year > now.year or (year == now.year and month >= now.month)


def receipt_signature(receipt_number: str, amount: str, user_id: str) -> str:
    payload = f"{receipt_number}|{amount}|{user_id}".encode("utf-8")
    secret = get_settings().receipt_hmac_secret.encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def verify_receipt_signature(receipt_number: str, amount: str, user_id: str, signature: str) -> bool:
    expected = receipt_signature(receipt_number, amount, user_id)
    return hmac.compare_digest(expected, signature or "")
