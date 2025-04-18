from typing import (
    Hashable,
    Optional,
    Protocol,
    TypeVar,
    runtime_checkable,
    Callable,
    AsyncContextManager,
)

StateScope = Hashable
StateType = TypeVar("StateType")
StateFactory = Callable[[], StateType]


@runtime_checkable
class StorageBackendProtocol(Protocol[StateType]):
    def get(self, scope: StateScope) -> AsyncContextManager[Optional[StateType]]: ...

    async def set(self, scope: StateScope, value: StateType) -> None: ...

    async def delete(self, scope: StateScope) -> None: ...

    async def reset(self, scope: StateScope, state_factory: StateFactory) -> None: ...

    async def reset_full(self) -> None: ...

    async def ensure_scope(
        self, scope: StateScope, state_factory: StateFactory
    ) -> None: ...
