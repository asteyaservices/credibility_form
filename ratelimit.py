"""Limits on repeated attempts (sign-in, registration), kept in the server's memory. No Streamlit here.

The app runs as one server process, so memory is enough; a restart clears the counters. Each limit is a
sliding window: at most `limit` attempts per `window` seconds for one key (an email ID or an IP address).
"""

from __future__ import annotations

import threading
import time
from collections import deque

_lock = threading.Lock()
_hits: dict[tuple[str, str], deque] = {}

# (attempts, window in seconds)
SIGNIN_PER_EMAIL = (5, 15 * 60)     # 5 wrong passwords for one account from one address in 15 minutes
# ...and from all addresses together. Counting per account AND address means a stranger guessing from their
# own address locks out only themselves, not the account's owner; this wider cap still stops a spread-out
# attack on one account.
SIGNIN_PER_ACCOUNT = (50, 15 * 60)
SIGNIN_PER_IP = (20, 15 * 60)       # 20 failed sign-ins from one address in 15 minutes
# 30 new accounts from one address in an hour: stops scripted sign-ups, while an office, a workshop on one
# Wi-Fi, or mobile users behind a carrier's shared address can still register
REGISTER_PER_IP = (30, 60 * 60)
EMAIL_CODE_PER_USER = (3, 60 * 60)  # email confirmation codes for one account in an hour
GUIDED_PER_IP = (5, 24 * 60 * 60)   # Expert-Guided requests from one address in a day (call slots are scarce)
MAX_KEYS = 50_000


def _prune(q: deque, window: int, now: float) -> None:
    while q and now - q[0] > window:
        q.popleft()


def blocked_for(kind: str, key: str | None, rule: tuple[int, int]) -> int:
    """Seconds until another attempt is allowed (0 if allowed now)."""
    if not key:
        return 0
    limit, window = rule
    now = time.monotonic()
    with _lock:
        q = _hits.get((kind, key))
        if not q:
            return 0
        _prune(q, window, now)
        return int(window - (now - q[0])) + 1 if len(q) >= limit else 0


def _evict(now: float) -> None:
    """Never grow without bound. First forget keys with nothing left inside their window; then, in a flood of
    new keys, the oldest keys that are NOT locked out. A key at its limit is a lockout in force: keep it."""
    if len(_hits) <= MAX_KEYS:
        return
    rules = {"signin_email": SIGNIN_PER_EMAIL, "signin_account": SIGNIN_PER_ACCOUNT, "signin_ip": SIGNIN_PER_IP, "register_ip": REGISTER_PER_IP,
             "email_code": EMAIL_CODE_PER_USER, "guided_ip": GUIDED_PER_IP}
    longest = max(w for _, w in rules.values())
    locked = set()
    for k, q in list(_hits.items()):
        limit, window = rules.get(k[0], (0, longest))
        _prune(q, window, now)
        if not q:
            del _hits[k]
        elif limit and len(q) >= limit:
            locked.add(k)
    if len(_hits) > MAX_KEYS:
        free = sorted((k for k in _hits if k not in locked), key=lambda k: _hits[k][-1])
        for k in free[:len(_hits) - MAX_KEYS + MAX_KEYS // 5]:
            del _hits[k]


def hit(kind: str, key: str | None) -> None:
    """Count one attempt (a failed sign-in, an account created)."""
    if not key:
        return
    now = time.monotonic()
    with _lock:
        _hits.setdefault((kind, key), deque()).append(now)
        _evict(now)


def attempt(*checks: tuple[str, str | None, tuple[int, int]]) -> int:
    """Check every (kind, key, rule) and count the attempt on each in one locked step, so many requests at
    the same moment cannot all pass the check before any is counted. Returns the seconds to wait (and counts
    nothing) when any key is over its limit, else 0."""
    now = time.monotonic()
    with _lock:
        wait = 0
        for kind, key, (limit, window) in checks:
            q = _hits.get((kind, key)) if key else None
            if q:
                _prune(q, window, now)
                if len(q) >= limit:
                    wait = max(wait, int(window - (now - q[0])) + 1)
        if wait:
            return wait
        for kind, key, _ in checks:
            if key:
                _hits.setdefault((kind, key), deque()).append(now)
        _evict(now)
        return 0


def release(kind: str, key: str | None) -> None:
    """Take back the newest counted attempt (a sign-in that turned out to be right)."""
    with _lock:
        q = _hits.get((kind, key))
        if q:
            q.pop()


def clear(kind: str, key: str | None) -> None:
    """Forget the failures of this key (after a successful sign-in)."""
    with _lock:
        _hits.pop((kind, key), None)


def reset() -> None:
    with _lock:
        _hits.clear()


def wait_text(seconds: int) -> str:
    minutes = max(1, (seconds + 59) // 60)
    return f"{minutes} minute{'s' if minutes != 1 else ''}"
