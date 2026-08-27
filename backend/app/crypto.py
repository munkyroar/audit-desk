"""At-rest encryption for secrets we have to store (currently: the SMTP
mailbox password in MailConfig). Symmetric, keyed by MAIL_ENCRYPTION_KEY.

Generate a key once with:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
and set it as MAIL_ENCRYPTION_KEY in the environment. Losing/rotating the key
means existing stored mail passwords must be re-entered via Mail Config.

Falls back to AUTH_SECRET_KEY-derived key only for throwaway local dev so the
app doesn't hard-fail when someone hasn't set up mail yet; production should
always set MAIL_ENCRYPTION_KEY explicitly.
"""
import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken


def _fernet() -> Fernet:
    key = os.environ.get("MAIL_ENCRYPTION_KEY")
    if key:
        return Fernet(key.encode() if isinstance(key, str) else key)
    # Derive a stable 32-byte key from AUTH_SECRET_KEY so dev setups that only
    # set AUTH_SECRET_KEY still work; this is NOT a substitute for a real,
    # independently-rotatable MAIL_ENCRYPTION_KEY in production.
    seed = os.environ.get("AUTH_SECRET_KEY", "dev-only-insecure-fallback")
    derived = base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest())
    return Fernet(derived)


def encrypt(plaintext: str) -> str:
    if not plaintext:
        return plaintext
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt(token: str) -> str:
    if not token:
        return token
    try:
        return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        # Value was stored before encryption was introduced (plaintext) --
        # return as-is so existing mail configs keep working until re-saved.
        return token
