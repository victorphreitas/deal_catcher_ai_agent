"""
EventBus — asyncio.Queue-based SSE event distribution.

One Queue per active scan. Background tasks (running in a thread pool) push
events via event_bus.emit(), which is thread-safe via loop.call_soon_threadsafe().
The SSE endpoint consumes via event_bus.subscribe(), an async generator.

Lifecycle per scan:
  1. scans_router calls  event_bus.create(scan_id)     — allocates the queue
  2. scan_runner calls   event_bus.emit(scan_id, ...)  — appends events (thread-safe)
  3. scans_router        event_bus.subscribe(scan_id)  — yields SSE strings to client
  4. scan_runner calls   event_bus.close(scan_id)      — sends sentinel; subscribe() exits
  5. subscribe() finally block calls _queues.pop()     — frees the queue
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import AsyncGenerator

logger = logging.getLogger(__name__)


class EventBus:
    def __init__(self) -> None:
        self._queues: dict[str, asyncio.Queue] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Capture the running event loop once at app startup."""
        self._loop = loop

    def create(self, scan_id: str) -> None:
        """Allocate a queue for a new scan before the background task starts."""
        self._queues[scan_id] = asyncio.Queue()

    def emit(self, scan_id: str, event_type: str, data: dict) -> None:
        """Thread-safe event push. Call from sync background-task threads."""
        if not self._loop or scan_id not in self._queues:
            return
        event = {"type": event_type, "data": data}
        # call_soon_threadsafe schedules put_nowait() on the event-loop thread,
        # which is the only correct way to write to an asyncio.Queue from a thread.
        self._loop.call_soon_threadsafe(self._queues[scan_id].put_nowait, event)

    def close(self, scan_id: str) -> None:
        """Push the sentinel (None) so subscribe() knows to stop yielding."""
        if not self._loop or scan_id not in self._queues:
            return
        self._loop.call_soon_threadsafe(self._queues[scan_id].put_nowait, None)

    async def subscribe(self, scan_id: str) -> AsyncGenerator[str, None]:
        """
        Async generator that yields SSE-formatted strings.

        Sends a ': keepalive' comment every 30 s while waiting so proxies
        don't close the connection. Cleans up the queue on exit (normal or
        via client disconnect / GeneratorExit).
        """
        queue = self._queues.get(scan_id)
        if queue is None:
            yield f"event: error\ndata: {json.dumps({'message': 'Scan not found.'})}\n\n"
            return
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:   # sentinel — scan finished
                    break
                yield f"event: {event['type']}\ndata: {json.dumps(event['data'])}\n\n"
        finally:
            self._queues.pop(scan_id, None)


# Module-level singleton shared by scan_runner and scans_router.
event_bus = EventBus()
