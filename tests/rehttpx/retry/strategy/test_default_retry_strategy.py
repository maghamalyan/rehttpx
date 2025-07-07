from rehttpx.retry.strategy.default import DefaultRetryStrategy
from rehttpx.retry.config import RetryConfig
from rehttpx.errors.exceptions import HTTPError


class DummyHTTPError(HTTPError):
    def __init__(self, retryable=True):
        self._retryable = retryable
        super().__init__("Dummy error")

    def is_retryable(self):
        return self._retryable


class DummyRequest:
    def __init__(self, method):
        self.method = method


class DummyResponse:
    def __init__(self, method="GET", headers=None):
        self.request = DummyRequest(method)
        self.headers = headers or {}


def make_strategy(**kwargs):
    config = RetryConfig(**kwargs)
    return DefaultRetryStrategy(config)


def test_should_retry_max_retries():
    strategy = make_strategy(max_retries=2)
    assert strategy.should_retry(0)
    assert strategy.should_retry(1)
    assert not strategy.should_retry(2)


def test_should_retry_on_method():
    strategy = make_strategy(max_retries=3, retry_methods=["GET", "POST"])
    resp = DummyResponse(method="GET")
    assert strategy.should_retry(1, response=resp)
    resp2 = DummyResponse(method="DELETE")
    assert not strategy.should_retry(1, response=resp2)


def test_should_retry_on_exception():
    strategy = make_strategy(max_retries=3)
    err = DummyHTTPError(retryable=True)
    assert strategy.should_retry(1, exception=err)
    err2 = DummyHTTPError(retryable=False)
    assert not strategy.should_retry(1, exception=err2)


def test_should_retry_with_custom_retry_on():
    def retry_on_fn(exc):
        return isinstance(exc, ValueError)

    strategy = make_strategy(max_retries=2, retry_on=retry_on_fn)
    assert strategy.should_retry(0, exception=ValueError())
    assert not strategy.should_retry(0, exception=TypeError())


def test_get_delay_respects_retry_after(monkeypatch):
    class DummyParser:
        def parse(self, response):
            return 42.0

    config = RetryConfig(max_retries=2, respect_retry_after_header=True)
    strategy = DefaultRetryStrategy(config)
    monkeypatch.setattr(strategy, "_header_parser", DummyParser())
    resp = DummyResponse()
    delay = strategy.get_delay(1, response=resp)
    assert delay == 42.0


def test_get_delay_falls_back_to_backoff(monkeypatch):
    config = RetryConfig(max_retries=2, respect_retry_after_header=True)
    strategy = DefaultRetryStrategy(config)
    monkeypatch.setattr(strategy, "_header_parser", None)
    monkeypatch.setattr(strategy._backoff, "next_delay", lambda attempt: 3.14)
    resp = DummyResponse()
    delay = strategy.get_delay(1, response=resp)
    assert delay == 3.14
