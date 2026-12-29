#limiting the number of counts an intsance happens e.g login, requesting code to avoid exploitation and brute force
import time
from collections import defaultdict


class FailureLimiter:
    """Allow `limit` failures per key in `window` seconds. In memory, so it resets on restart."""
    def __init__(self, limit=5, window=900):
        self.limit, self.window, self.hits = limit, window, defaultdict(list)

    def _prune(self, key):
        cutoff = time.time() - self.window
        self.hits[key] = [t for t in self.hits[key] if t > cutoff]

    def blocked(self, key) -> bool:
        self._prune(key)
        return len(self.hits[key]) >= self.limit

    def fail(self, key):
        self.hits[key].append(time.time())

#
login_limiter = FailureLimiter()

# counts every "send me a code" request per IP, to stop SMS-bombing and SMS cost abuse
otp_limiter = FailureLimiter(limit=10, window=900)