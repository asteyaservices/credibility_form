"""Password hashing with scrypt (Python standard library, no extra package)."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

N, R, P = 2**14, 8, 1  # scrypt cost settings (about 16 MB memory per hash)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        check = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(check.hex(), digest)


_TEMP_CHARS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/l/I: easy to read out


def temp_password(length: int = 12) -> str:
    """A random temporary password an admin gives to a user (who must replace it at sign-in)."""
    return "".join(secrets.choice(_TEMP_CHARS) for _ in range(length))


def valid_email(email: str) -> bool:
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email))
