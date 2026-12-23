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
SIGNIN_PER_EMAIL = (5, 15 * 60)     # 5 wrong passwords for one account in 15 minutes, then wait
SIGNIN_PER_IP = (20, 15 * 60)       # 20 failed sign-ins from one address in 15 minutes
# 30 new accounts from one address in an hour: stops scripted sign-ups, while an office, a workshop on one
# Wi-Fi, or mobile users behind a carrier's shared address can still register
REGISTER_PER_IP = (30, 60 * 60)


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


def hit(kind: str, key: str | None) -> None:
    """Count one attempt (a failed sign-in, an account created)."""
    if not key:
        return
    with _lock:
        _hits.setdefault((kind, key), deque()).append(time.monotonic())
        if len(_hits) > 50_000:  # never grow without bound: drop the oldest keys
            for k in list(_hits)[:10_000]:
                _hits.pop(k, None)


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
