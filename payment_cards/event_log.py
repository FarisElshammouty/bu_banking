"""
In-memory ring buffer of recent payment-network events.

Used by `RecentEventsView` to broadcast just-happened payments to the
admin Network Directory's TransactionFlow visualisation, so a green/
purple pulse can fire instantly when money moves — even when the
viewer's browser tab is in a *different context* than the payer's
(incognito vs regular, two different machines, etc.) where client-
side BroadcastChannel and localStorage can't reach.

Design notes
============
* **Process-local.** The buffer is a module-level deque so it lives
  for the lifetime of the worker process. With our single-process
  ``runserver --noreload`` setup that's fine. If we ever scale to
  multiple Gunicorn workers we'll swap this for Redis pub/sub — the
  shape of ``record_payment`` / ``get_since`` won't change.
* **Capped.** The deque has ``maxlen=200`` so an attacker can't
  exhaust memory by spamming low-value transactions. Older events
  drop off the back.
* **Thread-safe.** A ``threading.Lock`` guards the deque. Reads
  return a snapshot list so the consumer can iterate without
  re-locking.
* **Self-pruning.** ``get_since`` walks back to the cutoff and
  returns only events newer than ``since_ms``. Old events still
  sit in the deque but are filtered out of every response.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from typing import Deque, List, Optional

# Public event shape — keep small. Frontend uses bank IDs to find the
# matching node in the visualisation.
#
#   id            short uuid; lets the client de-dupe across polls
#   ts_ms         server epoch in ms; client uses this for the
#                 ``?since=`` cursor on subsequent polls
#   from_bank_id  payer's bank (None for unknown / self-credits)
#   to_bank_id    recipient's bank
#   amount        decimal as string (we never want float drift)

_BUFFER_MAX = 200
_buffer: Deque[dict] = deque(maxlen=_BUFFER_MAX)
_lock = threading.Lock()


def record_payment(
    from_bank_id: Optional[str],
    to_bank_id: Optional[str],
    amount,
) -> dict:
    """Append a payment event to the buffer. Returns the recorded entry."""
    event = {
        'id': uuid.uuid4().hex[:12],
        'type': 'payment',
        'ts_ms': int(time.time() * 1000),
        'from_bank_id': str(from_bank_id) if from_bank_id else None,
        'to_bank_id': str(to_bank_id) if to_bank_id else None,
        'amount': str(amount) if amount is not None else None,
    }
    with _lock:
        _buffer.append(event)
    return event


def get_since(since_ms: int = 0, limit: int = 50) -> List[dict]:
    """Return events strictly newer than ``since_ms``, oldest first.

    A ``since_ms`` of 0 returns the most recent ``limit`` events —
    useful for first-poll bootstrap so the visualisation can pick up
    a payment that landed just before the page mounted.
    """
    with _lock:
        snapshot = list(_buffer)

    if since_ms <= 0:
        # Bootstrap path — return the most recent N, but only those
        # within the last 6 seconds to avoid replaying ancient events
        # that would confuse the user. The same window the frontend
        # uses for its localStorage replay.
        cutoff = int(time.time() * 1000) - 6_000
        snapshot = [e for e in snapshot if e['ts_ms'] >= cutoff]
        return snapshot[-limit:]

    fresh = [e for e in snapshot if e['ts_ms'] > since_ms]
    return fresh[-limit:]


def server_now_ms() -> int:
    """Helper so the API can return the server's clock alongside events,
    letting the client use the server timestamp as their next ``since``
    cursor (avoids client-clock drift entirely)."""
    return int(time.time() * 1000)
