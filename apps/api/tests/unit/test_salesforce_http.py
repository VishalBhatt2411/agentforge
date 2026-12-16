from __future__ import annotations

import httpx
import pytest

from agentforge.integrations.salesforce import http
from agentforge.integrations.salesforce.errors import (
    SalesforceAuthError,
    SalesforceRateLimited,
    SalesforceUnavailable,
    UnsafeInstanceUrl,
)
from agentforge.integrations.salesforce.hosts import validate_instance_url


def _client(*responses: httpx.Response | Exception) -> tuple[httpx.Client, list[float]]:
    queue = list(responses)
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    http.set_transport(httpx.MockTransport(handler), sleep=sleeps.append)
    return http.new_client(), sleeps


@pytest.fixture(autouse=True)
def _reset():
    yield
    http.set_transport(None)


def test_retries_5xx_with_exponential_backoff_then_succeeds() -> None:
    client, sleeps = _client(httpx.Response(503), httpx.Response(502), httpx.Response(200, json={"ok": 1}))
    assert http.request_with_retry(client, "GET", "https://a.my.salesforce.com/x").json() == {"ok": 1}
    assert sleeps == [0.5, 1.0]


def test_retries_network_errors() -> None:
    client, sleeps = _client(httpx.ConnectError("down"), httpx.Response(200, json={}))
    assert http.request_with_retry(client, "GET", "https://a.my.salesforce.com/x").status_code == 200
    assert len(sleeps) == 1


def test_gives_up_after_bounded_retries() -> None:
    client, sleeps = _client(*[httpx.Response(500)] * 4)
    with pytest.raises(SalesforceUnavailable):
        http.request_with_retry(client, "GET", "https://a.my.salesforce.com/x")
    assert len(sleeps) == 3


def test_429_honours_retry_after_and_surfaces_rate_limit() -> None:
    client, sleeps = _client(httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={}))
    assert http.request_with_retry(client, "GET", "https://a.my.salesforce.com/x").status_code == 200
    assert sleeps == [7.0]
    client, _ = _client(*[httpx.Response(429)] * 4)
    with pytest.raises(SalesforceRateLimited):
        http.request_with_retry(client, "GET", "https://a.my.salesforce.com/x")


def test_client_errors_are_not_retried() -> None:
    client, sleeps = _client(httpx.Response(400, json=[{"errorCode": "MALFORMED_QUERY"}]))
    resp = http.request_with_retry(client, "GET", "https://a.my.salesforce.com/x")
    assert resp.status_code == 400 and sleeps == []


def test_401_maps_to_auth_error() -> None:
    with pytest.raises(SalesforceAuthError):
        http.raise_for_status(httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID"}]))


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.my.salesforce.com",
        "https://acme--uat.sandbox.my.salesforce.com",
        "https://acme.lightning.force.com",
        "https://na1.salesforce.com/",
    ],
)
def test_valid_instance_urls(url: str) -> None:
    assert validate_instance_url(url).startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "http://acme.my.salesforce.com",
        "https://evil.example.com",
        "https://salesforce.com.evil.io",
        "https://evilsalesforce.com",
        "https://user:pw@acme.my.salesforce.com",
        "https://acme.my.salesforce.com:8443",
        "https://acme.my.salesforce.com/path",
        "https://acme.my.salesforce.com?x=1",
        "https://127.0.0.1",
        "https://localhost",
        "",
        "javascript:alert(1)",
    ],
)
def test_unsafe_instance_urls_are_rejected(url: str) -> None:
    with pytest.raises(UnsafeInstanceUrl):
        validate_instance_url(url)
