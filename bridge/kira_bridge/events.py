"""In-process fan-out for dashboard events.

Every pipeline stage, transcript line and camera alert goes through here and
out over `WS /ws`. Subscribers are bounded queues: a slow tablet must not grow
memory without limit or block the voice path.
"""

from __future__ import annotations

import asyncio
from typing import Any


class EventBus:
    def __init__(self, queue_size: int = 64) -> None:
        self.queue_size = queue_size
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=self.queue_size)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(self, event: dict[str, Any]) -> None:
        """Non-blocking. Drops the oldest frame for a subscriber that is behind."""
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    pass

    def pipeline(self, stage: str, **fields: Any) -> None:
        self.publish({"type": "pipeline", "stage": stage, **fields})
