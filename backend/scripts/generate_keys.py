"""Generate production secrets. Run: python scripts/generate_keys.py"""
from cryptography.fernet import Fernet
import secrets

print("SECRET_KEY=" + secrets.token_urlsafe(64))
print("CARD_ENCRYPTION_KEY=" + Fernet.generate_key().decode())
print("RECEIPT_HMAC_SECRET=" + secrets.token_urlsafe(64))
print("POSTGRES_PASSWORD=" + secrets.token_urlsafe(24))
