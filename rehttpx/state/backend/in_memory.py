import asyncio
from contextlib import asynccontextmanager
from typing import Dict, Optional, Generic, AsyncIterator


from .interface import StorageBackendProtocol, StateScope, StateType, StateFactory


class InMemoryStorageBackend(StorageBackendProtocol[StateType], Generic[StateType]):
    data: Dict[StateScope, StateType]
    lock: asyncio.Lock

    def __init__(self):
        self.data = {}
        self.lock = asyncio.Lock()

    async def init(self, scope: StateScope, state_factory: StateFactory) -> None:
        pass

    async def ensure_scope(
        self, scope: StateScope, state_factory: StateFactory
    ) -> None:
        async with self.lock:
            if scope not in self.data:
                self.data[scope] = state_factory()

    @asynccontextmanager
    async def get(self, scope: StateScope) -> AsyncIterator[Optional[StateType]]:
        async with self.lock:
            yield self.data.get(scope)

    async def set(self, scope: StateScope, value: StateType) -> None:
        async with self.lock:
            self.data[scope] = value

    async def delete(self, scope: StateScope) -> None:
        async with self.lock:
            if scope in self.data:
                del self.data[scope]

    async def reset(self, scope: StateScope, state_factory: StateFactory) -> None:
        async with self.lock:
            self.data[scope] = state_factory()

    async def reset_full(self) -> None:
        async with self.lock:
            self.data.clear()
