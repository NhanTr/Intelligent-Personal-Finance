"""Atomic sliding-window admission for one local demo worker."""

from collections import deque
from collections.abc import Callable
from math import ceil
from threading import Lock
import time


class LoginLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._pairs: dict[tuple[str, str], deque[float]] = {}
        self._ips: dict[str, deque[float]] = {}
        self._lock = Lock()
        self._clock = clock

    def admit(self, user_id: str, ip: str, now: float | None = None) -> int | None:
        """Return Retry-After on denial; only admitted attempts occupy the window."""
        with self._lock:
            # Sample after acquiring the lock: concurrent requests cannot append
            # timestamps out of order. Explicit instants support boundary tests.
            now = self._clock() if now is None else now
            # Also discard inactive keys so old IDs/IPs don't accumulate forever.
            for buckets in (self._pairs, self._ips):
                for key in list(buckets):
                    while buckets[key] and buckets[key][0] <= now - 60:
                        buckets[key].popleft()
                    if not buckets[key]:
                        del buckets[key]
            pair = self._pairs.get((user_id, ip), deque())
            source = self._ips.get(ip, deque())
            waits = []
            if len(pair) >= 5:
                waits.append(pair[0] + 60 - now)
            if len(source) >= 30:
                waits.append(source[0] + 60 - now)
            if waits:
                return max(1, ceil(max(waits)))
            pair.append(now)
            source.append(now)
            self._pairs[(user_id, ip)] = pair
            self._ips[ip] = source
            return None
