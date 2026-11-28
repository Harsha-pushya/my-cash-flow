from collections import defaultdict
from typing import Any
from uuid import UUID

from fastapi import WebSocket


class LiveHub:
    def __init__(self) -> None:
        self._rooms: dict[UUID, set[WebSocket]] = defaultdict(set)

    async def connect(self, user_id: UUID, ws: WebSocket) -> None:
        await ws.accept()
        self._rooms[user_id].add(ws)

    def disconnect(self, user_id: UUID, ws: WebSocket) -> None:
        self._rooms[user_id].discard(ws)
        if not self._rooms[user_id]:
            self._rooms.pop(user_id, None)

    async def push(self, user_id: UUID, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._rooms.get(user_id, set())):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(user_id, ws)


hub = LiveHub()
