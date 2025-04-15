from dataclasses import dataclass, InitVar, field
from typing import Optional

from rehttpx.cache.backend import (
    RedisCacheBackendConfig,
    MemoryCacheBackendConfig,
    CacheBackend,
)
from rehttpx.cache.compression import (
    CacheCompressionStrategy,
    CacheCompressionConfig,
    DefaultCacheCompressionStrategy,
)
from rehttpx.cache.key_builder import (
    CacheKeyBuilder,
    KeyBuilderConfig,
    DefaultCacheKeyBuilder,
)
from rehttpx.cache.strategy import CacheStrategy, DefaultCacheStrategy
from rehttpx.cache.strategy.config import CacheStrategyConfig

CacheBackendConfig = RedisCacheBackendConfig | MemoryCacheBackendConfig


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
            Default: DefaultCacheStrategy()
            Note: Controls caching policies such as which responses to cache and for how long.
            Can be a CacheStrategy instance or a CacheStrategyConfig.

        key_builder: Cache key builder or key builder configuration.
            Default: DefaultCacheKeyBuilder()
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

    backend_or_config: InitVar[CacheBackend | CacheBackendConfig]
    strategy_or_config: InitVar[Optional[CacheStrategy | CacheStrategyConfig]] = field(
        default=None
    )
    key_builder_or_config: InitVar[Optional[CacheKeyBuilder | KeyBuilderConfig]] = (
        field(default=None)
    )
    compression_strategy_or_config: InitVar[
        Optional[CacheCompressionStrategy | CacheCompressionConfig]
    ] = field(default=None)

    backend: CacheBackend = field(init=False)
    strategy: CacheStrategy = field(init=False)
    key_builder: CacheKeyBuilder = field(init=False)
    compression_strategy: Optional[CacheCompressionStrategy] = field(init=False)

    def __post_init__(
        self,
        backend_or_config: CacheBackend | CacheBackendConfig,
        strategy_or_config: Optional[CacheStrategy | CacheStrategyConfig],
        key_builder_or_config: Optional[CacheKeyBuilder | KeyBuilderConfig],
        compression_strategy_or_config: Optional[
            CacheCompressionStrategy | CacheCompressionConfig
        ],
    ):
        """Validate configuration values after initialization."""

        if strategy_or_config is None:
            self.strategy = DefaultCacheStrategy(CacheStrategyConfig())
        elif isinstance(strategy_or_config, CacheStrategyConfig):
            self.strategy = DefaultCacheStrategy(strategy_or_config)
        elif isinstance(strategy_or_config, CacheStrategy):
            self.strategy = strategy_or_config

        if key_builder_or_config is None:
            self.key_builder = DefaultCacheKeyBuilder(KeyBuilderConfig())
        elif isinstance(key_builder_or_config, KeyBuilderConfig):
            self.key_builder = DefaultCacheKeyBuilder(key_builder_or_config)
        elif isinstance(key_builder_or_config, CacheKeyBuilder):
            self.key_builder = key_builder_or_config

        if compression_strategy_or_config is None:
            self.compression_strategy = None
        elif isinstance(compression_strategy_or_config, CacheCompressionConfig):
            self.compression_strategy = DefaultCacheCompressionStrategy(
                compression_strategy_or_config
            )
        elif isinstance(compression_strategy_or_config, CacheCompressionStrategy):
            self.compression_strategy = compression_strategy_or_config

        if isinstance(backend_or_config, MemoryCacheBackendConfig):
            from rehttpx.cache.backend.memory import MemoryCacheBackend

            self.backend = MemoryCacheBackend(backend_or_config)
        elif isinstance(backend_or_config, RedisCacheBackendConfig):
            from rehttpx.cache.backend.redis import RedisCacheBackend

            self.backend = RedisCacheBackend(backend_or_config)
        elif isinstance(backend_or_config, CacheBackend):
            self.backend = backend_or_config
