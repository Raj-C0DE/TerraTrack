import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, channel: str) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[channel].add(websocket)

    async def disconnect(self, websocket: WebSocket, channel: str) -> None:
        async with self._lock:
            self._connections[channel].discard(websocket)

    async def broadcast(self, channel: str, message: dict[str, Any]) -> None:
        async with self._lock:
            sockets = list(self._connections[channel])
        stale: list[WebSocket] = []
        for websocket in sockets:
            try:
                await websocket.send_json(message)
            except (RuntimeError, ConnectionError):
                stale.append(websocket)
        if stale:
            async with self._lock:
                for websocket in stale:
                    self._connections[channel].discard(websocket)


manager = ConnectionManager()
