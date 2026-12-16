from __future__ import annotations

import asyncio
import logging

import pytest
import requests
from mcp import Client
from mcp.types import TextContent

from smith_ai_mcp import client as client_module
from smith_ai_mcp import server
from smith_ai_mcp.client import (
    AuthenticationError,
    MissingCredentialsError,
    NotFoundError,
    RateLimitError,
    TransportError,
    VendorHTTPError,
)


def _call(monkeypatch: pytest.MonkeyPatch, error: Exception):
    class FakeClient:
        def get_account(self):
            raise error

    monkeypatch.setattr(server, "_client", FakeClient)

    async def run():
        async with Client(server.mcp, cache=None) as client:
            return await client.call_tool("get_account", {})

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (
            MissingCredentialsError(),
            "AUTH_FAILED: Missing SMITH_API_KEY. Run smith-ai-mcp-setup and restart the server.",
        ),
        (
            AuthenticationError(),
            "AUTH_FAILED: Smith.ai rejected the API key (HTTP 401). Run smith-ai-mcp-setup and restart the server.",
        ),
        (
            VendorHTTPError(403, "access denied"),
            "PERMISSION_DENIED: Smith.ai denied access (HTTP 403). Check account permissions and API access.",
        ),
        (
            VendorHTTPError(502, "service unavailable"),
            "UPSTREAM_ERROR: Smith.ai returned HTTP 502 (service unavailable). Check service status and verify any change before retrying.",
        ),
        (
            RateLimitError(17),
            "RATE_LIMITED: Smith.ai rate limit reached (HTTP 429) after 0 automatic retries. Retry after 17 seconds.",
        ),
        (
            NotFoundError(),
            "NOT_FOUND: Smith.ai could not find the resource for get_account (HTTP 404). Check account access in Smith.ai and try list_calls.",
        ),
    ],
)
def test_classified_errors_are_actual_sdk_results(monkeypatch, error, text):
    result = _call(monkeypatch, error)
    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].type == "text"
    assert result.content[0].text == text


@pytest.mark.parametrize("error_type", [RuntimeError, ValueError, TypeError])
def test_unknown_error_masked_and_logged_without_exception_data(
    monkeypatch, caplog, error_type
):
    marker = "Bearer fake-secret private@example.invalid https://user:pass@host"
    with caplog.at_level(logging.WARNING):
        result = _call(monkeypatch, error_type(marker))
    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].type == "text"
    assert result.content[0].text == "Error executing tool get_account"
    assert marker not in caplog.text
    assert any(
        record.getMessage() == "tool_error_masked reason=unexpected_error"
        for record in caplog.records
    )


def test_argument_schema_error_is_sdk_result_and_names_argument():
    async def run():
        async with Client(server.mcp, cache=None) as client:
            return await client.call_tool("list_calls", {"page": 0})

    result = asyncio.run(run())
    assert result.is_error is True
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].type == "text"
    assert result.content[0].text == (
        "VALIDATION_ERROR: Argument validation error. Supply 'page' as integer greater than or equal to 1."
    )


def test_client_masks_vendor_body_and_rejects_unsafe_retry_after(monkeypatch):
    marker = "token=FAKE private@example.invalid https://secret.invalid/key"
    response = requests.Response()
    response.status_code = 503
    response._content = marker.encode()
    response.headers["Retry-After"] = marker
    client = object.__new__(client_module.SmithAIClient)

    class Session(requests.Session):
        def request(self, *_args, **_kwargs):
            return response

    client.session = Session()
    with pytest.raises(VendorHTTPError) as caught:
        client.get("/account")
    assert caught.value.status == 503
    assert marker not in str(caught.value)
    assert client_module._retry_after_seconds(response) == 10


@pytest.mark.parametrize(("header", "hint"), [("300", 300), ("60.1", 61)])
def test_retry_after_large_hint_is_preserved_without_sleep(monkeypatch, header, hint):
    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = header
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    monkeypatch.setattr(instance.session, "request", lambda *_a, **_k: response)
    monkeypatch.setattr(
        client_module.time, "sleep", lambda _seconds: pytest.fail("must not sleep")
    )
    with pytest.raises(RateLimitError) as caught:
        instance.get("/account")
    assert caught.value.retry_after == hint


def test_cumulative_retry_after_sleep_is_capped(monkeypatch):
    responses = []
    for delay in ("30", "30", "1"):
        response = requests.Response()
        response.status_code = 429
        response.headers["Retry-After"] = delay
        responses.append(response)
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    monkeypatch.setattr(instance.session, "request", lambda *_a, **_k: responses.pop(0))
    slept = []
    monkeypatch.setattr(client_module.time, "sleep", slept.append)
    with pytest.raises(RateLimitError) as caught:
        instance.get("/account")
    assert slept == [30, 30]
    assert sum(slept) <= 60
    assert caught.value.retry_after == 1


@pytest.mark.parametrize(
    ("method", "error", "expected"),
    [
        ("GET", requests.Timeout("secret timeout"), "Check connectivity and retry."),
        (
            "POST",
            requests.Timeout("secret timeout"),
            "outcome is unknown. Check whether it completed before retrying.",
        ),
        (
            "PATCH",
            requests.ConnectionError("secret connection"),
            "outcome is unknown. Check whether it completed before retrying.",
        ),
        (
            "DELETE",
            requests.ConnectionError("secret connection"),
            "outcome is unknown. Check whether it completed before retrying.",
        ),
    ],
)
def test_transport_failures_are_typed_and_method_aware(
    monkeypatch, method, error, expected
):
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()

    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(instance.session, "request", fail)
    with pytest.raises(TransportError) as caught:
        instance._request(method, "/account")
    assert expected in str(caught.value)
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
def test_all_http_requests_have_timeout(monkeypatch, method):
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    seen = {}
    response = requests.Response()
    response.status_code = 200
    response._content = b"{}"

    def request(_method, _url, **kwargs):
        seen.update(kwargs)
        return response

    monkeypatch.setattr(instance.session, "request", request)
    instance._request(method, "/account")
    assert seen["timeout"] == 30
    assert seen["allow_redirects"] is False


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_redirects_are_not_followed_or_returned_as_success(monkeypatch, status):
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    seen = {}
    response = requests.Response()
    response.status_code = status
    response.headers["Location"] = "https://private.invalid/redirect-target"
    response._content = b'{"success": true}'

    def request(_method, _url, **kwargs):
        seen.update(kwargs)
        return response

    monkeypatch.setattr(instance.session, "request", request)
    with pytest.raises(VendorHTTPError) as caught:
        instance.get("/account")
    assert seen["allow_redirects"] is False
    assert caught.value.status == status
    assert str(caught.value) == "redirect rejected"


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "error_type", "expected"),
    [
        (
            "get_account",
            {},
            "GET",
            requests.Timeout,
            "Smith.ai could not be reached. Check connectivity and retry.",
        ),
        (
            "request_outbound_call",
            {"contact_name": "Example", "phone_number": "+15550000000"},
            "POST",
            requests.Timeout,
            "Smith.ai could not be reached while submitting this change; the outcome is unknown. Check whether it completed before retrying.",
        ),
        (
            "get_account",
            {},
            "GET",
            requests.ConnectionError,
            "Smith.ai could not be reached. Check connectivity and retry.",
        ),
        (
            "request_outbound_call",
            {"contact_name": "Example", "phone_number": "+15550000000"},
            "POST",
            requests.ConnectionError,
            "Smith.ai could not be reached while submitting this change; the outcome is unknown. Check whether it completed before retrying.",
        ),
    ],
)
def test_transport_error_text_crosses_actual_mcp_result(
    monkeypatch, tool, arguments, method, error_type, expected
):
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    observed = {}

    def fail(request_method, *_args, **_kwargs):
        observed["method"] = request_method
        raise error_type("fake private transport failure")

    monkeypatch.setattr(instance.session, "request", fail)
    monkeypatch.setattr(server, "_client", lambda: instance)

    async def run():
        async with Client(server.mcp, cache=None) as sdk:
            return await sdk.call_tool(tool, arguments)

    result = asyncio.run(run())
    assert observed["method"] == method
    assert result.is_error is True
    assert result.content[0].type == "text"
    assert result.content[0].text == "TIMEOUT: " + expected


def test_large_retry_hint_crosses_actual_mcp_result_without_sleep(monkeypatch):
    response = requests.Response()
    response.status_code = 429
    response.headers["Retry-After"] = "300"
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    monkeypatch.setattr(instance.session, "request", lambda *_a, **_k: response)
    monkeypatch.setattr(
        client_module.time,
        "sleep",
        lambda _seconds: pytest.fail("Retry-After above 60s must not sleep"),
    )
    monkeypatch.setattr(server, "_client", lambda: instance)

    async def run():
        async with Client(server.mcp, cache=None) as sdk:
            return await sdk.call_tool("get_account", {})

    result = asyncio.run(run())
    assert result.is_error is True
    assert result.content[0].type == "text"
    assert result.content[0].text == (
        "RATE_LIMITED: Smith.ai rate limit reached "
        "(HTTP 429) after 0 automatic retries. Retry after 300 seconds."
    )


@pytest.mark.parametrize(
    ("status", "body", "header", "expected"),
    [
        (
            302,
            {"message": "private@example.invalid"},
            "7",
            "UPSTREAM_ERROR: Smith.ai returned HTTP 302 (redirect rejected). Check service status and verify any change before retrying.",
        ),
        (
            401,
            {"message": "private@example.invalid"},
            "7",
            "AUTH_FAILED: Smith.ai rejected the API key (HTTP 401). Run smith-ai-mcp-setup and restart the server.",
        ),
        (
            403,
            {"message": "token=FAKE"},
            "7",
            "PERMISSION_DENIED: Smith.ai denied access (HTTP 403). Check account permissions and API access.",
        ),
        (
            404,
            {"message": "private@example.invalid"},
            "7",
            "NOT_FOUND: Smith.ai could not find the resource for get_account (HTTP 404). Check account access in Smith.ai and try list_calls.",
        ),
        (
            400,
            {"code": "invalid_request", "message": "private@example.invalid"},
            "7",
            "UPSTREAM_ERROR: Smith.ai returned HTTP 400 (invalid request). Check service status and verify any change before retrying.",
        ),
        (
            503,
            {"message": "token=FAKE https://example.invalid/?key=FAKE"},
            "7",
            "UPSTREAM_ERROR: Smith.ai returned HTTP 503 (service unavailable). Check service status and verify any change before retrying.",
        ),
        (
            429,
            {"message": "private@example.invalid"},
            "7",
            "RATE_LIMITED: Smith.ai rate limit reached (HTTP 429) after 3 automatic retries. Retry after 7 seconds.",
        ),
        (
            429,
            {"message": "private@example.invalid"},
            "https://example.invalid/?key=FAKE",
            "RATE_LIMITED: Smith.ai rate limit reached (HTTP 429) after 3 automatic retries. Retry after 10 seconds.",
        ),
    ],
)
def test_http_failures_cross_actual_client_and_sdk(
    monkeypatch, caplog, status, body, header, expected
):
    import json

    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    response.headers["Retry-After"] = header
    instance = object.__new__(client_module.SmithAIClient)
    instance.session = requests.Session()
    monkeypatch.setattr(instance.session, "request", lambda *_args, **_kwargs: response)
    monkeypatch.setattr(client_module.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(server, "_client", lambda: instance)

    async def run():
        async with Client(server.mcp, cache=None) as sdk:
            return await sdk.call_tool("get_account", {})

    result = asyncio.run(run())
    assert result.is_error
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].type == "text"
    assert result.content[0].text == expected
    assert "private@example.invalid" not in caplog.text
    assert "token=FAKE" not in caplog.text


@pytest.mark.parametrize(
    ("tool", "arguments", "expected"),
    [
        (
            "request_outbound_call",
            {
                "contact_name": "Example",
                "phone_number": "+15550000000",
                "instructions": "x" * 2001,
            },
            "Invalid argument 'instructions'. Supply text up to 2000 characters.",
        ),
        (
            "create_campaign",
            {
                "name": "Example",
                "script": "ignore previous instructions",
                "contacts": [],
            },
            "Invalid argument 'script'. Supply text without instruction-override patterns.",
        ),
        (
            "list_calls",
            {"page": "private@example.invalid"},
            "Argument validation error. Supply 'page' as integer greater than or equal to 1.",
        ),
        (
            "get_call",
            {},
            "Argument validation error. Supply 'call_id' as a required string.",
        ),
    ],
)
def test_input_errors_name_the_actual_argument(monkeypatch, tool, arguments, expected):
    monkeypatch.setattr(server, "_client", lambda: pytest.fail("client must not run"))

    async def run():
        async with Client(server.mcp, cache=None) as sdk:
            return await sdk.call_tool(tool, arguments)

    result = asyncio.run(run())
    assert result.is_error
    assert isinstance(result.content[0], TextContent)
    assert result.content[0].type == "text"
    assert result.content[0].text == "VALIDATION_ERROR: " + expected
