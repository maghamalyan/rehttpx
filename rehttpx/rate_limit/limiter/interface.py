from typing import Protocol, runtime_checkable

from ...state.manager import StateScope


@runtime_checkable
class RateLimiter(Protocol):
    async def consume(
        self, scope: StateScope, tokens: int = 1, raise_on_limit: bool = False
    ) -> float: ...

    def get_name(self, scope: StateScope) -> str: ...

    async def reset(self, scope: StateScope) -> None: ...

    async def reset_full(self) -> None: ...
