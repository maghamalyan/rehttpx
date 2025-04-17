from .interface import CacheBackend
from .config import (
    CacheBackendConfig,
    MemoryCacheBackendConfig,
    RedisCacheBackendConfig,
)


def from_config(config: CacheBackendConfig) -> CacheBackend:
    if isinstance(config, MemoryCacheBackendConfig):
        from .memory import MemoryCacheBackend

        return MemoryCacheBackend(config)
    elif isinstance(config, RedisCacheBackendConfig):
        from .redis import RedisCacheBackend

        return RedisCacheBackend(config)
    else:
        raise ValueError(f"Unsupported cache backend configuration: {config}")
