"""In-process publish/subscribe used by the Server-Sent-Events endpoint (/api/events)."""
from __future__ import annotations

import itertools
import queue
import threading


class EventBus:
    def __init__(self):
        self._subs: set[queue.Queue] = set()
        self._lock = threading.Lock()
        self._seq = itertools.count(1)
        self.last: dict | None = None

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._subs.discard(q)

    def publish(self, kind: str, **payload) -> dict:
        ev = dict(id=next(self._seq), kind=kind, **payload)
        self.last = ev
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:                 # a stalled client must never block a writer
                pass
        return ev
