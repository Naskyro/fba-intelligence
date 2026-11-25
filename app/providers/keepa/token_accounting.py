"""Keepa token budget enforcement and accounting.

Design
------
- A BudgetLedger tracks the hard cap set before each session.
- Tokens are reserved before a request and confirmed/released after.
- In-flight reservations count against the budget so a crash cannot
  silently exceed the cap by losing track of pending requests.
- If a request fails after potentially consuming tokens, the
  uncertainty is recorded; the caller must decide how to proceed.
- Live requests are blocked unless KEEPA_LIVE_MODE=true AND budget > 0 AND key set.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


class BudgetExceededError(Exception):
    """Raised when a request would exceed the configured token budget."""


class LiveModeDisabledError(Exception):
    """Raised when a live request is attempted without live mode enabled."""


@dataclass
class BudgetLedger:
    """Thread-safe token budget tracker for a single session / run."""
    total_budget: int
    """Hard cap. Must be set before any live call. 0 = no calls permitted."""
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _confirmed_consumed: int = field(default=0, init=False)
    _reserved: int = field(default=0, init=False)
    _uncertain: int = field(default=0, init=False)
    """Tokens from failed requests where consumption is unknown."""
    _entries: list[dict] = field(default_factory=list, init=False)

    @property
    def confirmed_consumed(self) -> int:
        return self._confirmed_consumed

    @property
    def total_reserved(self) -> int:
        return self._reserved

    @property
    def uncertain_consumed(self) -> int:
        return self._uncertain

    @property
    def conservative_used(self) -> int:
        """Confirmed + uncertain + currently reserved (worst-case used)."""
        return self._confirmed_consumed + self._uncertain + self._reserved

    @property
    def available(self) -> int:
        return max(0, self.total_budget - self.conservative_used)

    def reserve(self, estimated_tokens: int, description: str = "") -> int:
        """Reserve tokens before making a request.

        Returns the reservation ID. Raises BudgetExceededError if insufficient budget.
        """
        with self._lock:
            if self.conservative_used + estimated_tokens > self.total_budget:
                raise BudgetExceededError(
                    f"Requesting {estimated_tokens} tokens would exceed budget "
                    f"({self.conservative_used}/{self.total_budget} used). "
                    f"Description: {description}"
                )
            reservation_id = len(self._entries)
            self._entries.append({
                "id": reservation_id,
                "state": "reserved",
                "estimated": estimated_tokens,
                "confirmed": None,
                "description": description,
                "reserved_at": datetime.now(timezone.utc).isoformat(),
            })
            self._reserved += estimated_tokens
            return reservation_id

    def confirm(self, reservation_id: int, actual_tokens: int) -> None:
        """Confirm that a request consumed ``actual_tokens``.

        Call this after a successful response with the ``tokensConsumed`` value.
        """
        with self._lock:
            entry = self._entries[reservation_id]
            if entry["state"] != "reserved":
                raise ValueError(f"Reservation {reservation_id} is not in reserved state.")
            estimated = entry["estimated"]
            self._reserved -= estimated
            self._confirmed_consumed += actual_tokens
            entry["state"] = "confirmed"
            entry["confirmed"] = actual_tokens
            entry["confirmed_at"] = datetime.now(timezone.utc).isoformat()

    def release_uncertain(self, reservation_id: int, max_possible_tokens: Optional[int] = None) -> None:
        """Mark a reservation as uncertain after a failed request.

        ``max_possible_tokens``: the highest plausible consumption; defaults to the reservation estimate.
        Uses the max to be conservative.
        """
        with self._lock:
            entry = self._entries[reservation_id]
            if entry["state"] != "reserved":
                return
            estimated = entry["estimated"]
            worst_case = max_possible_tokens if max_possible_tokens is not None else estimated
            self._reserved -= estimated
            self._uncertain += worst_case
            entry["state"] = "uncertain"
            entry["uncertain_max"] = worst_case

    def release(self, reservation_id: int) -> None:
        """Release a reservation without consuming any tokens (e.g. request not sent)."""
        with self._lock:
            entry = self._entries[reservation_id]
            if entry["state"] != "reserved":
                return
            self._reserved -= entry["estimated"]
            entry["state"] = "released"

    def summary(self) -> dict:
        return {
            "total_budget": self.total_budget,
            "confirmed_consumed": self._confirmed_consumed,
            "uncertain_consumed": self._uncertain,
            "currently_reserved": self._reserved,
            "conservative_used": self.conservative_used,
            "available": self.available,
            "entry_count": len(self._entries),
        }
