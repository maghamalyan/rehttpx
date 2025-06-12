import pytest
from unittest.mock import AsyncMock, patch

from rehttpx import Client
from rehttpx.retry.middleware import RetryMiddleware
from rehttpx.retry.config import RetryConfig
from rehttpx.retry.strategy.default import DefaultRetryStrategy
from rehttpx.errors import HTTPError, RequestTimeoutError, RetryLimitExceeded
from rehttpx.client import Response, Request
from rehttpx.middleware.context import RequestContext
from rehttpx.config import ClientConfig
from pydantic import HttpUrl

from rehttpx.retry.strategy.interface import ShouldRetryResult


@pytest.fixture
def retry_config():
    return RetryConfig(max_retries=3)


@pytest.fixture
def retry_strategy(retry_config):
    return DefaultRetryStrategy(retry_config)


@pytest.fixture
def retry_middleware(retry_config):
    return RetryMiddleware(retry_config)


@pytest.fixture
def mock_context():
    ctx = RequestContext(
        client=Client(config=ClientConfig(base_url="http://example.com")),
        request=Request(method="GET", url="http://example.com"),
        config=ClientConfig(base_url="http://example.com"),
    )
    return ctx


def mock_response(status_code, headers=None, request=None):
    if headers is None:
        headers = {}
    return Response(status_code=status_code, headers=headers, request=request)


@pytest.mark.asyncio
async def test_non_retryable_error(retry_middleware, mock_context):
    error_to_raise = ValueError("Non-retryable error")
    mock_context.error = error_to_raise
    call_next = AsyncMock(side_effect=error_to_raise)
    with pytest.raises(ValueError) as exc_info:
        await retry_middleware(mock_context, call_next)
    assert exc_info.value is error_to_raise
    assert call_next.call_count == 1


@patch("asyncio.sleep", return_value=None)
@pytest.mark.asyncio
async def test_successful_retry(async_sleep, mock_context, retry_config):
    middleware = RetryMiddleware(retry_config)
    error_to_raise = HTTPError(
        message="Temporary Server Error",
        response=Response(status_code=503, request=mock_context.request),
        request=mock_context.request,
    )
    success_response = RequestContext(
        config=ClientConfig(base_url=HttpUrl("http://example.com")),
        request=mock_context.request,
        response=mock_response(200, request=mock_context.request),
        client=mock_context.client,
    )
    call_next = AsyncMock(
        side_effect=[error_to_raise, error_to_raise, success_response]
    )
    result_context = await middleware(mock_context, call_next)
    assert result_context.response is success_response.response
    assert result_context.error is None
    assert call_next.call_count == 3


@patch("asyncio.sleep", return_value=None)
@pytest.mark.asyncio
async def test_retry_with_custom_strategy(async_sleep, mock_context):
    # Custom strategy that retries once, then stops
    class CustomStrategy:
        def __init__(self):
            self.calls = 0

        def should_retry(self, attempt, exception=None, response=None):
            self.calls += 1
            return ShouldRetryResult(attempt < 2, attempt >= 2)

        def get_delay(self, attempt, exception=None, response=None):
            return 0.01

    strategy = CustomStrategy()
    middleware = RetryMiddleware(strategy)
    error_to_raise = HTTPError("fail", request=mock_context.request)
    call_next = AsyncMock(side_effect=[error_to_raise, error_to_raise, error_to_raise])
    with pytest.raises(RetryLimitExceeded):
        await middleware(mock_context, call_next)
    assert strategy.calls == 3
    assert call_next.call_count == 3


@patch("asyncio.sleep", return_value=None)
@pytest.mark.asyncio
async def test_retry_with_retry_after(
    async_sleep, mock_context, retry_config, monkeypatch
):
    # Patch DefaultRetryStrategy to always return a fixed retry-after
    class DummyParser:
        def parse(self, response):
            return 1.5

    config = RetryConfig(max_retries=2, respect_retry_after_header=True)
    strategy = DefaultRetryStrategy(config)
    monkeypatch.setattr(strategy, "_header_parser", DummyParser())
    middleware = RetryMiddleware(strategy)
    error_response = mock_response(
        429, headers={"Retry-After": "1.5"}, request=mock_context.request
    )
    error_to_raise = HTTPError(
        message="Rate Limited", response=error_response, request=mock_context.request
    )
    success_response = RequestContext(
        config=ClientConfig(base_url=HttpUrl("http://example.com")),
        request=mock_context.request,
        response=mock_response(200, request=mock_context.request),
        client=mock_context.client,
    )
    call_next = AsyncMock(side_effect=[error_to_raise, success_response])
    result_context = await middleware(mock_context, call_next)
    assert result_context.response is success_response.response
    assert call_next.call_count == 2


@patch("asyncio.sleep", return_value=None)
@pytest.mark.asyncio
async def test_max_retries_reached(async_sleep, retry_config, mock_context):
    middleware = RetryMiddleware(retry_config)
    max_retries = retry_config.max_retries
    error_to_raise = RequestTimeoutError("Timeout")
    call_next = AsyncMock(side_effect=error_to_raise)
    with pytest.raises(RetryLimitExceeded) as exc_info:
        await middleware(mock_context, call_next)
    assert call_next.call_count == max_retries + 1
    assert exc_info.value.original_error is error_to_raise
