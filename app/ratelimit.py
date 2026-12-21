import math
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.config import get_settings


class SlidingWindowRateLimiter:
    """Process-local rate limiter keyed by client IP and auth action.

    Each hit keeps a sliding window of monotonic timestamps. This is enough for
    a single Uvicorn worker; for multiple workers or hosts, also add throttling
    at the reverse proxy (see backend/README.md).
    """

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> int:
        """Record an attempt and return 0 if allowed, or Retry-After seconds."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return max(1, math.ceil(events[0] + window_seconds - now))
            events.append(now)
            return 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


def _enforce(request: Request, scope: str, label: str, limit: int, window_seconds: int) -> None:
    settings = get_settings()
    if not settings.auth_rate_limit_enabled:
        return
    host = request.client.host if request.client else "unknown"
    limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
    retry_after = limiter.check(f"{scope}:{host}", limit, window_seconds)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many {label} attempts. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )


def enforce_login_rate_limit(request: Request) -> None:
    settings = get_settings()
    _enforce(
        request,
        "login",
        "login",
        settings.login_rate_limit_attempts,
        settings.login_rate_limit_window_seconds,
    )


def enforce_register_rate_limit(request: Request) -> None:
    settings = get_settings()
    _enforce(
        request,
        "register",
        "registration",
        settings.register_rate_limit_attempts,
        settings.register_rate_limit_window_seconds,
    )
