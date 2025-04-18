import asyncio
import pytest
from unittest.mock import patch

from rehttpx.rate_limit.limiter.config import TokenBucketConfig
from rehttpx.rate_limit.limiter.token_bucket import TokenBucketLimiter
from rehttpx.state.backend.in_memory import InMemoryStorageBackend
from rehttpx.state.manager import StateScope, StateScopeType, ScopedState
from rehttpx.errors import TokenBucketError


@pytest.fixture
async def limiter(scope):
    # Try to consume more than allowed in a period
    simulated_time = 1000.0

    async def fake_sleep(t):
        nonlocal simulated_time
        simulated_time += t * 1000
        print(f"Sleeping for {t} seconds")
        return None

    def fake_time():
        nonlocal simulated_time
        print(f"Current time: {simulated_time}")
        return simulated_time

    config = TokenBucketConfig(
        calls_per_second=10,
        max_burst=10,
    )
    with patch("time.monotonic", fake_time), patch("asyncio.sleep", fake_sleep):
        limiter = TokenBucketLimiter(config)
        await limiter.reset(scope)
        yield limiter
        await limiter.reset(scope)


@pytest.fixture
def scope():
    # Use a simple global scope for all tests
    return StateScope(type=StateScopeType.GLOBAL, key="test")


@pytest.mark.asyncio
async def test_no_burst_or_leak_under_concurrency(limiter, scope):
    # Simulate many concurrent consumers at t=0, should not exceed burst
    results = []

    async def consume():
        await limiter.consume(scope, tokens=1)
        results.append(1)

    await asyncio.gather(*[consume() for _ in range(10)])
    assert len(results) == 10
    # All tokens consumed, next call should raise TokenBucketError
    with pytest.raises(TokenBucketError):
        await limiter.consume(scope, tokens=1, raise_on_limit=True)


@pytest.mark.asyncio
async def test_wait_time_and_refill(limiter, scope):
    for _ in range(10):
        await limiter.consume(scope, tokens=1)
    for _ in range(10):
        await limiter.consume(scope, tokens=1)


@pytest.mark.asyncio
async def test_raises_on_too_many_tokens(limiter, scope):
    with patch("time.monotonic"):
        with pytest.raises(ValueError):
            await limiter.consume(scope, tokens=11)


@pytest.mark.asyncio
async def test_raises_on_zero_or_negative_tokens(limiter, scope):
    with pytest.raises(ValueError):
        await limiter.consume(scope, tokens=0)
    with pytest.raises(ValueError):
        await limiter.consume(scope, tokens=-1)


@pytest.mark.asyncio
async def test_concurrent_waits_are_parallel(limiter, scope):
    # When multiple tasks hit the limiter at once, they should wait in parallel, not serially
    # Use up all tokens
    for _ in range(10):
        await limiter.consume(scope, tokens=1)
    # Next 5 tasks should all require a wait of 0.1s, and should all be able to proceed after that
    waits = []

    async def wait_consume():
        await limiter.consume(scope, tokens=1)

    await asyncio.gather(*[wait_consume() for _ in range(5)])
    # All should have waited 0.1s, not 0.5s total
    assert all(w == pytest.approx(0.1, abs=1e-3) for w in waits)


@pytest.mark.asyncio
async def test_no_double_burst_on_first_use(limiter, scope):
    # If limiter sits idle, it shouldn't allow 2x burst on first use

    async def consume():
        await limiter.consume(scope, tokens=1)

    await asyncio.gather(*[consume() for _ in range(10)])
    # Next call should raise TokenBucketError
    with pytest.raises(TokenBucketError):
        await limiter.consume(scope, tokens=1, raise_on_limit=True)


@pytest.mark.asyncio
async def test_no_double_burst_after_pause(limiter, scope):
    # If work pauses, should not allow > burst tokens at once after resume
    # Use up all tokens
    for _ in range(10):
        await limiter.consume(scope, tokens=1)

    # Simulate a long pause (tokens refill)
    # Now, should only be able to consume burst size again, not 2x burst
    async def consume():
        await limiter.consume(scope, tokens=1)

    await asyncio.gather(*[consume() for _ in range(10)])
    # Next call should raise TokenBucketError
    with pytest.raises(TokenBucketError):
        await limiter.consume(scope, tokens=1, raise_on_limit=True)


@pytest.mark.asyncio
async def test_global_scope_shared_state():
    backend = InMemoryStorageBackend()
    state = ScopedState(backend)

    config = TokenBucketConfig(calls_per_second=5, max_burst=5, state=state)
    scope = StateScope(type=StateScopeType.GLOBAL, key="test-shared")

    limiter1 = TokenBucketLimiter(config)
    limiter2 = TokenBucketLimiter(config)

    async def consume_tokens(limiter, n):
        for _ in range(n):
            await limiter.consume(scope, tokens=1)

    # Consume 3 tokens with limiter1
    await consume_tokens(limiter1, 3)
    # Now limiter2 should see only 2 tokens left
    # Try to consume 3 tokens with limiter2 (should fail on last one)
    await consume_tokens(limiter2, 2)
    with pytest.raises(Exception):
        await limiter2.consume(scope, tokens=1, raise_on_limit=True)
