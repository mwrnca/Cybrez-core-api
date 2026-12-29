"""
In-memory sliding-window rate limiter for CYBREZ.

IMPORTANT — Deployment note:
    This implementation stores rate-limit counters in the process's local
    memory. It is appropriate for the current single-instance beta deployment.

    A distributed production deployment running multiple API processes or
    instances (behind a load balancer) will need shared rate-limit storage,
    e.g. Redis with a INCR+EXPIRE strategy. Migrate app/core/rate_limit.py
    when horizontal scaling is introduced.
"""

import threading
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import Depends, HTTPException, Request, status

from app.config.settings import settings

class RateLimiter:
    def __init__(self, max_calls: int, period_seconds: int):
        self.max_calls = max_calls
        self._default_max_calls = max_calls
        self.period_seconds = period_seconds
        self._calls: defaultdict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._next_cleanup = 0.0

    def is_allowed(self, key: str) -> tuple[bool, int]:
        """
        Record a call attempt for ``key``.

        Returns:
            (True, 0)  – request is within limit; the call is recorded.
            (False, N) – limit exceeded; N is the seconds to wait before
                         the oldest in-window call expires.
        """
        now = time.monotonic()
        window_start = now - self.period_seconds

        with self._lock:
            if now >= self._next_cleanup:
                self._forget_idle_keys(window_start)
                self._next_cleanup = now + self.period_seconds

            timestamps = self._calls[key]

            # Evict timestamps that have left the window
            while timestamps and timestamps[0] <= window_start:
                timestamps.popleft()

            if len(timestamps) >= self.max_calls:
                # With a limit of 0 there is no earlier call to wait for.
                oldest = timestamps[0] if timestamps else now
                retry_after = max(1, int(oldest - window_start) + 1)
                return False, retry_after

            timestamps.append(now)
            return True, 0

    def _forget_idle_keys(self, window_start: float) -> None:
        """Drop visitors with no recent calls, so memory cannot grow forever."""
        idle = [
            key
            for key, timestamps in self._calls.items()
            if not timestamps or timestamps[-1] <= window_start
        ]
        for key in idle:
            del self._calls[key]

    def clear(self) -> None:
        with self._lock:
            self._calls.clear()
            self.max_calls = self._default_max_calls


# ---------------------------------------------------------------------------
# Registry — all active limiters so tests can reset them as a group
# ---------------------------------------------------------------------------

_registry: list[RateLimiter] = []


def _new(max_calls: int, period_seconds: int = 60) -> RateLimiter:
    limiter = RateLimiter(max_calls, period_seconds)
    _registry.append(limiter)
    return limiter


def clear_all_limiters() -> None:
    """Reset all limiter state.  Call this between test cases."""
    for limiter in _registry:
        limiter.clear()


# ---------------------------------------------------------------------------
# Named limiter instances (values driven by settings / env vars)
# ---------------------------------------------------------------------------

login_limiter = _new(settings.RATE_LIMIT_LOGIN_PER_MINUTE)
register_limiter = _new(settings.RATE_LIMIT_REGISTER_PER_MINUTE)
refresh_limiter = _new(settings.RATE_LIMIT_REFRESH_PER_MINUTE)
logout_limiter = _new(settings.RATE_LIMIT_LOGOUT_PER_MINUTE)
invite_create_limiter = _new(settings.RATE_LIMIT_INVITE_CREATE_PER_MINUTE)
invite_resend_limiter = _new(settings.RATE_LIMIT_INVITE_RESEND_PER_MINUTE)
search_limiter = _new(settings.RATE_LIMIT_SEARCH_PER_MINUTE)
guest_read_limiter = _new(settings.RATE_LIMIT_GUEST_READ_PER_MINUTE)
guest_write_limiter = _new(settings.RATE_LIMIT_GUEST_WRITE_PER_MINUTE)
guest_booking_limiter = _new(settings.RATE_LIMIT_GUEST_BOOKING_PER_MINUTE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_client_ip(request: Request) -> str:
    """
    Extract the originating client IP address.

    Each proxy adds the address it saw to the end of X-Forwarded-For. Anything
    before our own proxies' entries was sent by the visitor and can be fake, so
    count from the right and use only what TRUSTED_PROXY_COUNT allows.
    """
    trusted = settings.TRUSTED_PROXY_COUNT
    if trusted > 0:
        addresses = [
            address.strip()
            for value in request.headers.getlist("X-Forwarded-For")
            for address in value.split(",")
            if address.strip()
        ]
        if len(addresses) >= trusted:
            return addresses[-trusted]
    if request.client:
        return request.client.host
    return "unknown"


def _reject(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many requests. Please try again later.",
        headers={"Retry-After": str(retry_after)},
    )


# ---------------------------------------------------------------------------
# Dependency factories
# ---------------------------------------------------------------------------

def ip_rate_limit(limiter: RateLimiter) -> Callable:
    """
    Return a FastAPI dependency that rate-limits by client IP address.

    Usage::

        @router.post("/login", dependencies=[Depends(ip_rate_limit(login_limiter))])
        def login(...):
            ...
    """

    async def dependency(request: Request) -> None:
        key = _get_client_ip(request)
        allowed, retry_after = limiter.is_allowed(key)
        if not allowed:
            raise _reject(retry_after)

    return dependency


def user_rate_limit(limiter: RateLimiter) -> Callable:
    """
    Return a FastAPI dependency that rate-limits by authenticated user ID.

    The dependency resolves the current user internally; FastAPI will
    deduplicate the get_current_user call when the endpoint also declares
    ``current_user`` as a parameter.

    Usage::

        @router.post("/invite", dependencies=[Depends(user_rate_limit(invite_create_limiter))])
        def invite_user(current_user: User = Depends(get_current_user), ...):
            ...
    """
    # Import here to avoid circular imports at module load time.
    from app.api.dependencies import get_current_user  # noqa: PLC0415
    from app.models.user import User  # noqa: PLC0415

    async def dependency(
        current_user: User = Depends(get_current_user),
    ) -> None:
        key = str(current_user.public_id)
        allowed, retry_after = limiter.is_allowed(key)
        if not allowed:
            raise _reject(retry_after)

    return dependency
