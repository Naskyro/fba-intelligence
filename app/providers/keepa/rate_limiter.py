"""Keepa API rate limiter.

Keepa uses a continuous token bucket.
- Tokens refill at ``plan_rate`` tokens/minute continuously.
- Unused tokens expire after 60 minutes (max bucket = plan_rate × 60).
- We pace outgoing requests so we never overwhelm the bucket.

This limiter tracks the last known server state (tokensLeft, refillRate)
and estimates available tokens at any moment, sleeping when needed.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class RateLimiterState:
    """Mutable state updated after each server response."""
    tokens_left: int
    refill_rate: int  # tokens/minute
    last_synced_at: float = field(default_factory=time.monotonic)

    def estimated_tokens_now(self) -> float:
        """Estimate current tokens accounting for refill since last sync."""
        elapsed_minutes = (time.monotonic() - self.last_synced_at) / 60.0
        max_bucket = self.refill_rate * 60  # 60-minute expiry cap
        return min(self.tokens_left + elapsed_minutes * self.refill_rate, max_bucket)

    def update(self, tokens_left: int, refill_rate: int) -> None:
        self.tokens_left = tokens_left
        self.refill_rate = refill_rate
        self.last_synced_at = time.monotonic()


class KeepaRateLimiter:
    """Thread-safe rate limiter for Keepa API requests.

    Usage:
        limiter.wait_for_tokens(estimated_cost)
        # make the request
        limiter.record_response(tokens_left, refill_rate)
    """

    def __init__(self, plan_rate: int = 20, initial_tokens: Optional[int] = None) -> None:
        self._plan_rate = plan_rate
        initial = initial_tokens if initial_tokens is not None else plan_rate
        self._state = RateLimiterState(tokens_left=initial, refill_rate=plan_rate)
        self._lock = threading.Lock()

    def wait_for_tokens(self, needed: int, timeout_seconds: float = 300.0) -> None:
        """Block until an estimated ``needed`` tokens are available, or raise TimeoutError."""
        deadline = time.monotonic() + timeout_seconds
        while True:
            with self._lock:
                available = self._state.estimated_tokens_now()
                if available >= needed:
                    return
                deficit = needed - available
                # Time to refill the deficit at plan_rate tokens/minute
                wait_seconds = (deficit / self._plan_rate) * 60.0 + 1.0
            if time.monotonic() + wait_seconds > deadline:
                raise TimeoutError(
                    f"Timed out waiting for {needed} tokens "
                    f"(estimated available: {available:.1f})."
                )
            time.sleep(min(wait_seconds, 10.0))

    def record_response(self, tokens_left: int, refill_rate: int) -> None:
        """Update state from a Keepa API response."""
        with self._lock:
            self._state.update(tokens_left, refill_rate)

    def estimated_tokens(self) -> float:
        with self._lock:
            return self._state.estimated_tokens_now()
