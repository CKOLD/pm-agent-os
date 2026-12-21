from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque, Dict

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60


class LoginLimiter:
    """
    Slows down password guessing: after MAX_FAILURES wrong passwords for one
    email within the window, further tries are refused until it has passed.
    Kept in memory, so it is per process and gone on restart.
    """

    def __init__(self) -> None:
        self._failures: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, email: str, now: float) -> Deque[float]:
        q = self._failures.get(email) or deque()
        while q and q[0] <= now - WINDOW_SECONDS:
            q.popleft()
        return q

    def try_acquire(self, email: str) -> bool:
        """Counts a try before the password is checked, so parallel tries count too."""
        now = time.monotonic()
        with self._lock:
            # Forget emails whose window has passed, so the table stays small.
            if len(self._failures) > 10_000:
                self._failures = {e: q for e in list(self._failures) if (q := self._recent(e, now))}
            q = self._recent(email, now)
            if len(q) >= MAX_FAILURES:
                return False
            q.append(now)
            self._failures[email] = q
            return True

    def clear(self, email: str) -> None:
        """A right password starts the count over."""
        with self._lock:
            self._failures.pop(email, None)


login_limiter = LoginLimiter()
