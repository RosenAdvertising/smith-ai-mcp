"""Exercise the real MCP server with synthetic Smith.ai HTTP responses."""

import json
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Literal
from urllib.parse import urlsplit

import pytest
import requests
from mcp import Client
from mcp.types import TextContent

# Prevent credential lookup when test modules first import the server.
os.environ["SMITH_API_KEY"] = "synthetic-key"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject_request(*args, **kwargs):
        pytest.fail("Unexpected external HTTP request")

    monkeypatch.setattr(requests.Session, "send", reject_request)


class Vendor:
    def __init__(self):
        self.calls = [{"id": "call-1", "outcome": "connected"}]
        self.campaigns = [{"id": "demo-1", "name": "Follow-up", "status": "inactive"}]
        self.reads = []
        self.mutations = []
        self.failure: tuple[int | Literal["timeout"], str] | None = None

    def request(self, method, url, *, params, json, **kwargs):
        path = urlsplit(url).path
        if method == "GET":
            self.reads.append((path, params))
        else:
            self.mutations.append((method, path, json))
        if self.failure:
            status, marker = self.failure
            if status == "timeout":
                raise requests.Timeout(marker)
            return self.response(status, {"message": marker})
        if method != "GET":
            return self.response(200, {"id": "submitted"})
        if path in ("/calls", "/campaigns"):
            rows = self.calls if path == "/calls" else self.campaigns
            limit = params["limit"]
            start = (params["page"] - 1) * limit
            return self.response(200, {path[1:]: rows[start : start + limit]})
        data = {
            "/account": {"name": "Example"},
            "/calls/call-1": self.calls[0],
            "/campaigns/demo-1": self.campaigns[0],
            "/campaigns/demo-1/stats": {"connected": 1},
        }
        return self.response(200, data[path])

    @staticmethod
    def response(status, body):
        response = requests.Response()
        response.status_code = status
        response.headers["Retry-After"] = "90"
        response._content = json.dumps(body).encode()
        return response


@pytest.fixture
def vendor(monkeypatch):
    vendor = Vendor()
    monkeypatch.setattr(requests.Session, "request", vendor.request)
    return vendor


@pytest.fixture
def gold_adapter(vendor):
    from smith_ai_mcp.server import TOOL_METADATA, mcp

    @asynccontextmanager
    async def factory(contract):
        async with Client(mcp, cache=None) as client:

            async def error_probe(code, marker):
                if code == "VALIDATION_ERROR":
                    result = await client.call_tool("list_calls", {"page": marker})
                else:
                    status = {
                        "AUTH_FAILED": 401,
                        "PERMISSION_DENIED": 403,
                        "NOT_FOUND": 404,
                        "RATE_LIMITED": 429,
                        "UPSTREAM_ERROR": 503,
                        "TIMEOUT": "timeout",
                        "UNSUPPORTED": 405,
                    }[code]
                    vendor.failure = status, marker
                    try:
                        result = await client.call_tool("get_account", {})
                    finally:
                        vendor.failure = None
                assert result.is_error
                assert isinstance(result.content[0], TextContent)
                return result.content[0].text

            yield SimpleNamespace(
                server=mcp,
                client=client,
                metadata=TOOL_METADATA,
                mutations=vendor.mutations,
                error_probe=error_probe,
                stdio="smith_ai_mcp.server:main",
                stdio_env={
                    "SMITH_API_KEY": "synthetic-key",
                    "SMITH_AI_MCP_USE_KEYRING": "0",
                },
                prompt_samples={
                    "receptionist_call_brief": {
                        "contact_name": "Example",
                        "purpose": "Intake callback",
                    },
                    "campaign_launch_checklist": {"campaign_name": "Follow-up"},
                    "call_outcome_summary": {
                        "date_from": "2026-09-01",
                        "date_to": "2026-09-07",
                    },
                },
                tool_samples={
                    "get_account": {},
                    "list_calls": {"page": 1, "limit": 100},
                    "get_call": {"call_id": "call-1"},
                    "list_campaigns": {"page": 1, "limit": 25},
                    "get_campaign": {"campaign_id": "demo-1"},
                    "get_campaign_stats": {"campaign_id": "demo-1"},
                },
            )
            assert not vendor.mutations

    return factory
