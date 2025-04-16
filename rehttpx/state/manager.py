import asyncio
import enum
from dataclasses import dataclass
from typing import Hashable, Dict, Callable, TypeVar, Generic, Optional, Any

from rehttpx import RequestContext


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
            key = context.client_id
        elif scope == StateScopeType.HOST:
            key = context.request.url.host
        elif scope == StateScopeType.ENDPOINT:
            key = f"{context.request.method} {context.request.url.host}{context.request.url.path}"
        elif scope == StateScopeType.REQUEST:
            key = context.request_id
        else:
            raise ValueError(f"Invalid scope: {scope}")
        return cls(type=scope, key=key)


StateType = TypeVar("StateType")


class LockedState(Generic[StateType]):
    state: "ScopedState"[StateType]
    data: StateType
    key: StateScope
    locked: bool

    def __init__(self, key: StateScope, state: "ScopedState"[StateType]):
        self.key = key
        self.state = state
        self.data = state.data[key]
        self.locked = False

    def set(self, data: StateType) -> None:
        self.data = data

    def __getattr__(self, item):
        assert self.locked
        return getattr(self.data, item)

    def __setattr__(self, key, value):
        assert self.locked
        setattr(self.data, key, value)

    def __getitem__(self, item):
        assert self.locked
        return self.data[item]

    def __setitem__(self, key, value):
        assert self.locked
        self.data[key] = value

    async def __aenter__(self):
        await self.state.lock.acquire()
        self.locked = True
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        self.state.data[self.key] = self.data
        self.state.lock.release()
        self.locked = False


class ScopedState(Generic[StateType]):
    data: Dict[StateScope, StateType]
    state_factory: Callable[[], StateType]
    lock: asyncio.Lock

    def __init__(self, state_factory: Callable[[], StateType]) -> None:
        self.data = {}
        self.state_factory = state_factory
        self.lock = asyncio.Lock()

    async def _ensure_scope(self, scope: StateScope) -> None:
        async with self.lock:
            if scope not in self.data:
                self.data[scope] = self.state_factory()

    async def get(self, scope: StateScope) -> LockedState[StateType]:
        await self._ensure_scope(scope)
        return LockedState(scope, self)

    async def try_get(self, scope: StateScope) -> Optional[StateType]:
        return self.data.get(scope)

    async def set(self, scope: StateScope, value: StateType) -> None:
        async with self.lock:
            self.data[scope] = value

    async def increment(self, scope: StateScope, key: Hashable) -> int:
        """Increment a counter in the state and return the new value."""
        await self._ensure_scope(scope)
        async with self.lock:
            state = self.data[scope]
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
        """Decrement a counter in the state and return the new value."""
        await self._ensure_scope(scope)
        async with self.lock:
            state = self.data[scope]
            if isinstance(state, dict):
                if key not in state:
                    state[key] = 0
                state[key] -= 1
                return state[key]

            if isinstance(key, str) and hasattr(state, key):
                setattr(state, key, getattr(state, key) - 1)
                return getattr(state, key)

            raise ValueError(f"Key {key} not found in state")

    async def reset(self, scope: StateScope) -> None:
        async with self.lock:
            if scope in self.data:
                self.data[scope] = self.state_factory()

    async def delete(self, scope: StateScope) -> None:
        async with self.lock:
            if scope in self.data:
                del self.data[scope]
