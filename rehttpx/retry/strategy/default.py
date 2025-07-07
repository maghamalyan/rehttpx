from typing import Optional

from ..config import RetryConfig
from rehttpx.response import Response
from rehttpx.errors.exceptions import HTTPError
from ..header_parser import RetryAfterHeaderParser
from .interface import RetryStrategy, ShouldRetryResult
from rehttpx.logging import get_logger

logger = get_logger(__name__)


class DefaultRetryStrategy(RetryStrategy):
    def __init__(self, config: RetryConfig):
        self._config = config
        self._backoff = config.get_backoff()
        self._header_parser: Optional[RetryAfterHeaderParser] = None
        if config.respect_retry_after_header:
            self._header_parser = RetryAfterHeaderParser()

    def should_retry(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> ShouldRetryResult:
        if attempt >= self._config.max_retries:
            logger.debug(
                "Retry limit reached",
                extra={
                    "event": "retry_limit_reached",
                    "attempt": attempt,
                    "max_retries": self._config.max_retries,
                },
            )
            return ShouldRetryResult(False, True)
        if self._config.retry_methods != "all" and response:
            if response.request.method not in self._config.retry_methods:
                logger.debug(
                    "Method not retryable",
                    extra={
                        "event": "non_retryable_method",
                        "method": response.request.method,
                    },
                )
                return ShouldRetryResult(False, False)

        if exception is not None and self._config.retry_on:
            res = self._config.retry_on(exception)
            logger.debug(
                "Custom retry_on evaluated",
                extra={
                    "event": "retry_on_custom",
                    "attempt": attempt,
                    "result": res,
                    "exception": str(exception),
                },
            )
            return ShouldRetryResult(res, False)
        if isinstance(exception, HTTPError) and exception:
            res = exception.is_retryable()
            logger.debug(
                "HTTPError retryable check",
                extra={
                    "event": "retry_http_error",
                    "attempt": attempt,
                    "result": res,
                    "exception": str(exception),
                },
            )
            return ShouldRetryResult(res, False)
        if exception is None:
            logger.debug(
                "Retry due to response status",
                extra={"event": "retry_response", "attempt": attempt},
            )
            return ShouldRetryResult(True, False)
        logger.debug(
            "Retry not applicable",
            extra={"event": "retry_no", "attempt": attempt},
        )
        return ShouldRetryResult(False, False)

    def get_delay(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> float:
        if self._header_parser and response:
            delay = self._header_parser.parse(response.headers.get("Retry-After"))
            if delay is not None:
                logger.debug(
                    "Delay from Retry-After header",
                    extra={"event": "retry_after_header", "delay": delay},
                )
                return delay
        delay = self._backoff.next_delay(attempt)
        logger.debug(
            "Backoff delay calculated",
            extra={"event": "backoff_delay", "attempt": attempt, "delay": delay},
        )
        return delay
