from dataclasses import dataclass, field

from .backend import (
    CacheBackendConfig,
    CacheBackend,
)
from .backend.factory import from_config as backend_from_config
from .compression import (
    CacheCompressionStrategy,
    CacheCompressionConfig,
)
from .compression.factory import from_config as compression_from_config
from .key_builder import (
    CacheKeyBuilder,
    KeyBuilderConfig,
)
from .key_builder.factory import from_config as key_builder_from_config
from .strategy.interface import CacheStrategy
from .strategy.config import CacheStrategyConfig
from .strategy.factory import from_config as strategy_from_config
from .backend.config import MemoryCacheBackendConfig


@dataclass
class CacheConfig:
    """
    Configuration for response caching.

    This class configures the caching middleware, which can store and retrieve HTTP responses
    to improve performance and reduce load on backend services. It supports different cache
    backends like in-memory and Redis.

    Attributes:
        backend: The cache backend configuration (Redis or memory).
            Default: None
            Note: If None, caching will be disabled even if enabled=True. Choose MemoryCacheOptions
            for simplicity or RedisCacheOptions for persistence and sharing.

        strategy: Cache strategy or strategy configuration.
            Default: None
            Note: Controls caching policies such as which responses to cache and for how long.
            Can be a CacheStrategy instance or a CacheStrategyConfig.

        key_builder: Cache key builder or key builder configuration.
            Default: None
            Note: Controls how cache keys are generated from requests.
            Can be a CacheKeyBuilder instance or a KeyBuilderConfig.

        compression_strategy: Cache compression strategy.
            Default: None
            Note: Controls compression of cached data. If provided, overrides the default
            compression strategy even if use_compression is True.

    Examples:
        Basic cache configuration with in-memory backend:
        ```python
        cache_config = CacheConfig(
            backend=MemoryCacheOptions(max_size=500)
        )
        ```

        Redis cache configuration with compression:
        ```python
        cache_config = CacheConfig(
            backend=RedisCacheOptions(
                host="redis.example.com",
                port=6379
            ),
            use_compression=True,  # Compress cached responses
            compression_level=6     # Medium compression level
        )
        ```

        Advanced cache configuration with custom strategies:
        ```python
        from rehttpx.cache.compression import DefaultCacheCompressionConfig, DefaultCacheCompressionStrategy

        # Custom compression strategy
        compression_config = DefaultCacheCompressionConfig(
            compression_level=9,  # Maximum compression
            min_size=512,         # Compress from 512 bytes
            min_compression_ratio=0.85  # Keep if at least 15% savings
        )
        compression = DefaultCacheCompressionStrategy(compression_config)

        cache_config = CacheConfig(
            backend=MemoryCacheOptions(),
            compression_strategy=compression,
            use_compression=True
        )
        ```

        Custom cache key builder:
        ```python
        from rehttpx.cache.key_builder import KeyBuilderConfig, DefaultCacheKeyBuilder

        # Custom key builder configuration
        key_config = KeyBuilderConfig(
            include_headers=True,
            cache_headers=["Accept", "Accept-Language"],
            normalize_query=True
        )

        cache_config = CacheConfig(
            backend=MemoryCacheOptions(),
            key_builder=DefaultCacheKeyBuilder(key_config)
        )
        ```
    """

    backend: CacheBackend | CacheBackendConfig = field(
        default_factory=MemoryCacheBackendConfig
    )
    strategy: CacheStrategy | CacheStrategyConfig = field(
        default_factory=CacheStrategyConfig
    )
    key_builder: CacheKeyBuilder | KeyBuilderConfig = field(
        default_factory=KeyBuilderConfig
    )
    compression_strategy: CacheCompressionStrategy | CacheCompressionConfig | None = (
        field(default_factory=CacheCompressionConfig)
    )

    def get_backend(self) -> CacheBackend:
        if isinstance(self.backend, CacheBackend):
            return self.backend
        return backend_from_config(self.backend)

    def get_strategy(self) -> CacheStrategy:
        if isinstance(self.strategy, CacheStrategy):
            return self.strategy
        return strategy_from_config(self.strategy)

    def get_key_builder(self) -> CacheKeyBuilder:
        if isinstance(self.key_builder, CacheKeyBuilder):
            return self.key_builder
        return key_builder_from_config(self.key_builder)

    def get_compression_strategy(self) -> CacheCompressionStrategy | None:
        if self.compression_strategy is None:
            return None
        if isinstance(self.compression_strategy, CacheCompressionStrategy):
            return self.compression_strategy
        return compression_from_config(self.compression_strategy)
