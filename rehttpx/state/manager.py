import enum
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Hashable, Generic, Any, Optional, AsyncIterator


from ..middleware.context import RequestContext
from .backend.interface import StorageBackendProtocol, StateFactory, StateType
from .backend.in_memory import InMemoryStorageBackend


class StateScopeType(enum.Enum):
    GLOBAL = "global"
    CLIENT_CLASS = "client_class"
    CLIENT = "client"
    HOST = "host"
    ENDPOINT = "endpoint"
    REQUEST = "request"


@dataclass(frozen=True)
class StateScope:
    type: StateScopeType
    key: Hashable

    @classmethod
    def from_context(cls, scope: StateScopeType, context: RequestContext):
        key: Any
        if scope == StateScopeType.GLOBAL:
            key = "global"
        elif scope == StateScopeType.CLIENT_CLASS:
            key = context.client.__class__
        elif scope == StateScopeType.CLIENT:
            key = context.client.id
        elif scope == StateScopeType.HOST:
            key = context.request.url.host
        elif scope == StateScopeType.ENDPOINT:
            key = f"{context.request.method} {context.request.url.host}{context.request.url.path}"
        elif scope == StateScopeType.REQUEST:
            key = str(context.request.id)
        else:
            raise ValueError(f"Invalid scope: {scope}")
        return cls(type=scope, key=key)


class ScopedState(Generic[StateType]):
    backend: StorageBackendProtocol[StateType]

    def __init__(
        self, backend: Optional[StorageBackendProtocol[StateType]] = None
    ) -> None:
        self.backend = backend or InMemoryStorageBackend()

    async def ensure_scope(
        self, scope: StateScope, state_factory: StateFactory
    ) -> None:
        await self.backend.ensure_scope(scope, state_factory)

    @asynccontextmanager
    async def get(self, scope: StateScope) -> AsyncIterator[StateType]:
        async with self.backend.get(scope) as state:
            if state is None:
                raise ValueError(f"State not found for scope {scope}")
            yield state

    async def set(self, scope: StateScope, value: StateType) -> None:
        await self.backend.set(scope, value)

    async def increment(self, scope: StateScope, key: Hashable) -> int:
        async with self.backend.get(scope) as state:
            if isinstance(state, dict):
                if key not in state:
                    state[key] = 0
                state[key] += 1
                return state[key]
            if isinstance(key, str) and hasattr(state, key):
                setattr(state, key, getattr(state, key) + 1)
                return getattr(state, key)
            raise ValueError(f"Key {key} not found in state")

    async def decrement(self, scope: StateScope, key: Hashable) -> int:
        async with self.backend.get(scope) as state:
            if isinstance(state, dict):
                if key not in state:
                    state[key] = 0
                state[key] -= 1
                return state[key]
            if isinstance(key, str) and hasattr(state, key):
                setattr(state, key, getattr(state, key) - 1)
                return getattr(state, key)
            raise ValueError(f"Key {key} not found in state")

    async def reset(self, scope: StateScope, state_factory: StateFactory) -> None:
        await self.backend.reset(scope, state_factory)

    async def reset_full(self) -> None:
        await self.backend.reset_full()

    async def delete(self, scope: StateScope) -> None:
        await self.backend.delete(scope)
