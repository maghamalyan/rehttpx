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
    High-level configuration object for Rehttpx caching middleware.

    Instantiate this dataclass and pass it to :class:`rehttpx.ReClient` via the
    ``cache`` kwarg.  It wires together the four pluggable caching
    components:

    1. **Backend** – where bytes are stored (:pymod:`memory`, :pymod:`redis`, …)
    2. **Strategy** – when/for how long to cache (see
       :class:`rehttpx.cache.strategy.CacheStrategy`)
    3. **Key builder** – how to derive a lookup key from a request
    4. **Compression** – optional on-the-fly body compression

    Each field accepts **either** a fully-constructed instance **or** a
    corresponding *Config* object that will be resolved lazily using the
    ``*.factory.from_config`` helpers.

    Examples
    --------
    In-memory backend with defaults::

        >>> from rehttpx import ReClient
        >>> from rehttpx.cache import CacheConfig
        >>> client = ReClient(cache=CacheConfig())

    Redis backend, gzip compression, custom key builder::

        >>> from rehttpx import ReClient
        >>> from rehttpx.cache import CacheConfig
        >>> from rehttpx.cache.backend.config import RedisCacheBackendConfig, RedisConnectionConfig
        >>> from rehttpx.cache.compression.config import CacheCompressionConfig
        >>> from rehttpx.cache.key_builder import KeyBuilderConfig
        >>> from rehttpx.util.secret import Secret

        >>> backend_cfg = RedisCacheBackendConfig(
        ...     connection=RedisConnectionConfig(password=Secret("s3cr3t")),
        ...     key_prefix="api:"
        ... )
        >>> compression_cfg = CacheCompressionConfig(compression_level=6)
        >>> key_cfg = KeyBuilderConfig(include_headers=True, cache_headers=["Accept"])
        >>> cache_cfg = CacheConfig(
        ...     backend=backend_cfg,
        ...     compression_strategy=compression_cfg,
        ...     key_builder=key_cfg,
        ... )
        >>> client = ReClient(cache=cache_cfg)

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
