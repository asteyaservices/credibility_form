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
    """A plain address: no spaces, line breaks or control characters (so it is safe in an email header), at
    most 190 characters, and ASCII only. MySQL's email column ignores accents and letter width, so 'josé@'
    and 'jose@' would otherwise be one account to the database but two to the sign-in limit."""
    return (len(email) <= 190 and email.isascii()
            and bool(re.fullmatch(r"[^\s@<>,;\"\x00-\x1f\x7f]+@[^\s@<>,;\"\x00-\x1f\x7f]+\.[^\s@<>,;\"\x00-\x1f\x7f]+",
                                  email)))


MIN_PASSWORD, MAX_PASSWORD = 8, 128
# Passwords people pick most often (with an 8-character minimum). Checked case-insensitively.
_COMMON = {"password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123",
           "qwertyuiop", "11111111", "00000000", "abcd1234", "iloveyou", "welcome1", "welcome123", "admin123",
           "letmein1", "sunshine", "princess", "football", "baseball", "india123", "india@123", "password@123",
           "passw0rd", "p@ssw0rd", "p@ssword", "asdfghjkl", "1q2w3e4r", "zaq12wsx", "abc12345", "test1234",
           "changeme", "default1", "asteya123", "ngo12345"}


def password_problem(password: str, email: str = "", org: str = "") -> str | None:
    """None if the password is acceptable, else what to change (shown to the user)."""
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters."
    low = password.lower()
    if low in _COMMON or len(set(low)) <= 2:
        return "This password is too easy to guess. Choose another."
    local = email.lower().split("@")[0]
    if (len(local) >= 4 and local in low) or (org and org.lower().replace(" ", "") == low.replace(" ", "")):
        return "Do not use your email ID or organisation name in the password."
    return None


# Compared against when the email ID is not registered, so a wrong email takes as long as a wrong password
# (the time taken does not reveal which email IDs have accounts).
_DUMMY_HASH = hash_password(secrets.token_hex(16))


def verify_or_dummy(password: str, stored: str | None) -> bool:
    if not stored:
        verify_password(password, _DUMMY_HASH)
        return False
    return verify_password(password, stored)
