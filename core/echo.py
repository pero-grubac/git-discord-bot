import threading
import time
from collections.abc import Hashable


class EchoFilter:
    """Remembers changes the bot just made on GitHub, so their webhook echo is not announced twice.

    Entries expire, so nothing piles up when the webhook is not configured or a delivery is lost.
    Thread-safe: the bot's event loop adds, the webhook thread consumes.
    """

    def __init__(self, ttl: float = 300, clock=time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self._expected: dict[Hashable, float] = {}
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        for key in [k for k, at in self._expected.items() if now - at > self.ttl]:
            del self._expected[key]

    def expect(self, key: Hashable) -> None:
        with self._lock:
            now = self.clock()
            self._prune(now)
            self._expected[key] = now

    def forget(self, key: Hashable) -> None:
        with self._lock:
            self._expected.pop(key, None)

    def consume(self, key: Hashable) -> bool:
        """True (once) if the bot made this change itself."""
        with self._lock:
            self._prune(self.clock())
            return self._expected.pop(key, None) is not None

    def __len__(self) -> int:
        with self._lock:
            self._prune(self.clock())
            return len(self._expected)
