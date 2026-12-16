"""Check the advertised Smith.ai workflows at the MCP and HTTP boundaries."""

import asyncio
import json
import re
from pathlib import Path

import pytest
from mcp import Client
from mcp.types import ContentBlock, TextContent, TextResourceContents

from smith_ai_mcp.server import mcp

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
DATES = {"date_from": "2026-09-01", "date_to": "2026-09-07"}


def text(content: ContentBlock) -> str:
    assert isinstance(content, TextContent)
    return content.text


async def call(client: Client, tool_name, **arguments):
    result = await client.call_tool(tool_name, arguments)
    assert not result.is_error, result.content
    data = json.loads(text(result.content[0]))
    if tool_name.startswith(("get_", "list_")):
        assert result.structured_content == data
    return data


async def prompt(client: Client, name, **arguments):
    result = await client.get_prompt(name, arguments)
    return text(result.messages[0].content)


def test_worked_read_preserves_returned_campaign_status_without_filtering(vendor):
    async def run():
        async with Client(mcp, cache=None) as client:
            example = re.search(
                r"```python\nlist_campaigns\(page=(\d+), limit=(\d+)\)\n```"
                r".*?```json\n(.*?)\n```",
                README,
                re.DOTALL,
            )
            assert example and len(README[: example.end()].split()) <= 150
            page, limit = map(int, example.group(1, 2))
            assert (page, limit) == (1, 25)
            data = await call(client, "list_campaigns", page=page, limit=limit)
            assert data == json.loads(example.group(3))
            assert data["campaigns"][0]["status"] == "inactive"
            # Leave the inactive row on page one and force a second page.
            vendor.campaigns.extend(
                {"id": str(i), "status": "active"} for i in range(25)
            )
            uri = "smith-ai://campaigns"
            resources = (await client.list_resources()).resources
            desc = next(r.description for r in resources if str(r.uri) == uri)
            scope = "No status filter is sent. Returned statuses depend on Smith.ai."
            assert desc is not None and "25" in desc and scope in desc
            tools = (await client.list_tools()).tools
            tool_desc = next(t.description for t in tools if t.name == "list_campaigns")
            assert tool_desc is not None and scope in tool_desc
            assert scope in README
            resource = (await client.read_resource(uri)).contents[0]
            assert isinstance(resource, TextResourceContents)
            snapshot = json.loads(resource.text)
            assert snapshot["campaigns"] == vendor.campaigns[:25]
            assert snapshot["meta"] == {
                "returned": 25,
                "requested_limit": 25,
                "has_more": None,
                "next_page": 2,
            }
            next_page = await call(client, "list_campaigns", page=2)
            assert next_page["campaigns"] == vendor.campaigns[25:]
            assert next_page["meta"]["has_more"] is False
            checklist = await prompt(
                client, "campaign_launch_checklist", campaign_name="Follow-up"
            )
            assert scope in checklist
            assert "Match names locally" in checklist
            assert "increment page until a short page" in checklist
            assert "partial" in checklist

    asyncio.run(run())
    assert vendor.reads == [
        ("/campaigns", {"page": page, "limit": 25}) for page in [1, 1, 2]
    ]
    assert vendor.mutations == []


@pytest.mark.parametrize(
    "size,expected_counts",
    [(0, [0]), (101, [100, 1]), (200, [100, 100, 0]), (201, [100, 100, 1])],
)
def test_outcome_report_uses_records_read_through_short_page(
    vendor, size, expected_counts
):
    vendor.calls = [
        {"id": str(i), "outcome": "connected" if i % 3 else None} for i in range(size)
    ]

    async def run():
        async with Client(mcp, cache=None) as client:
            report = await prompt(client, "call_outcome_summary", **DATES)
            assert "list_calls(page=1, limit=100" in report
            assert all(value in report for value in DATES.values())
            assert (
                "Increment page by one until a short page returns fewer than 100"
                in report
            )
            assert "calls actually read as the denominator, including unknown" in report
            assert "numerator and denominator" in report and "report no rate" in report
            assert "complete or partial" in report
            assert "Do not submit request_outbound_call" in report
            page, counts, rows = 1, [], []
            while page is not None:
                assert page <= len(expected_counts)
                data = await call(client, "list_calls", page=page, limit=100, **DATES)
                meta = data["meta"]
                rows.extend(data["calls"])
                counts.append(meta["returned"])
                assert meta["returned"] == len(data["calls"])
                assert meta["requested_limit"] == 100
                page = meta["next_page"]
            assert rows == vendor.calls
            assert counts == expected_counts
            assert sum(counts) == size
            if size == 201:
                connected = sum(row["outcome"] == "connected" for row in rows)
                assert (connected, sum(counts)) == (134, 201)

    asyncio.run(run())
    assert vendor.reads == [
        ("/calls", {"page": i, "limit": 100, **DATES})
        for i in range(1, len(expected_counts) + 1)
    ]
    assert not vendor.mutations


def test_interrupted_report_preserves_partial_denominator(vendor):
    vendor.calls = [{"id": str(i)} for i in range(124)]

    async def run():
        async with Client(mcp, cache=None) as client:
            report = await prompt(client, "call_outcome_summary", **DATES)
            assert "mark coverage and figures partial" in report
            assert "State where to resume" in report
            first = await call(client, "list_calls", page=1, limit=100, **DATES)
            assert first["meta"]["returned"] == 100
            assert first["meta"]["next_page"] == 2
            vendor.failure = 503, "private"
            result = await client.call_tool(
                "list_calls", {"page": 2, "limit": 100, **DATES}
            )
            assert result.is_error
            assert text(result.content[0]).startswith("UPSTREAM_ERROR:")

    asyncio.run(run())
    assert not vendor.mutations


def test_reading_records_and_drafting_never_submit_an_outbound_request(vendor):
    async def run():
        async with Client(mcp, cache=None) as client:
            await call(client, "get_call", call_id="call-1")
            await client.read_resource("smith-ai://recent_calls")
            brief = await prompt(
                client,
                "receptionist_call_brief",
                contact_name="Example",
                purpose="Intake",
            )
            assert "For a brief alone, stop here" in brief
            assert "outbound request is a write" in brief
            assert vendor.mutations == []
            number = "+12025550123"
            await call(
                client,
                "request_outbound_call",
                contact_name="Example",
                phone_number=number,
            )
            await call(
                client, "create_campaign", name="Example", script="Hello", contacts=[]
            )
            await call(client, "update_campaign", campaign_id="demo-1", status="paused")

    asyncio.run(run())
    assert vendor.reads == [
        ("/calls/call-1", None),
        ("/calls", {"page": 1, "limit": 25}),
    ]
    assert vendor.mutations == [
        (
            "POST",
            "/calls/outbound",
            {
                "contact_name": "Example",
                "phone_number": "+12025550123",
                "priority": "normal",
            },
        ),
        ("POST", "/campaigns", {"name": "Example", "script": "Hello", "contacts": []}),
        ("PATCH", "/campaigns/demo-1", {"status": "paused"}),
    ]


def test_discovery_matches_documented_names_counts_and_effects():
    async def run():
        async with Client(mcp, cache=None) as client:
            tools = (await client.list_tools()).tools
            prompts = (await client.list_prompts()).prompts
            resources = (await client.list_resources()).resources
            for section, names in (
                ("tools", {t.name for t in tools}),
                ("prompts", {p.name for p in prompts}),
                ("resources", {str(r.uri) for r in resources}),
            ):
                table = README.split(f"<!-- {section}:start -->")[1].split(
                    f"<!-- {section}:end -->"
                )[0]
                documented = re.findall(r"^\| `([^`]+)` +\|", table, re.MULTILINE)
                assert sorted(documented) == sorted(names)
                assert f"{len(names)} {section}" in README.replace("live ", "")
            for item in [*tools, *prompts, *resources]:
                assert item.title and item.description
            for entry in prompts:
                assert entry.arguments is not None
                assert all(arg.description for arg in entry.arguments)
            writes = {
                "request_outbound_call": (True, False),
                "create_campaign": (False, False),
                "update_campaign": (True, True),
            }
            for tool in tools:
                fields = tool.input_schema["properties"]
                assert "confirm" not in fields
                assert all(field["description"] for field in fields.values())
                hints = tool.annotations
                assert hints is not None
                assert hints.open_world_hint is True
                assert hints.read_only_hint is (tool.name not in writes)
                assert (hints.destructive_hint, hints.idempotent_hint) == writes.get(
                    tool.name, (False, True)
                )
                effect = "Read" if hints.read_only_hint else "Write"
                assert re.search(
                    rf"^\| `{re.escape(tool.name)}` +\| {effect} +\|",
                    README,
                    re.MULTILINE,
                )
            body = await client.read_resource("smith-ai://capabilities")
            assert isinstance(body.contents[0], TextResourceContents)
            inventory = json.loads(body.contents[0].text)
            assert inventory["counts"] == {
                "R": 6,
                "W": 3,
                "D": 0,
                "U": 0,
                "prompts": 3,
                "resources": 6,
            }
            assert inventory["tools"]["list_calls"]["pagination"]["class"] == "PG-A"
            assert inventory["tools"]["list_campaigns"]["pagination"]["class"] == "PG-B"

    asyncio.run(run())


def test_pagination_preserves_vendor_fields_and_counts_only_this_page(monkeypatch):
    from smith_ai_mcp.client import SmithAIClient

    payload = {
        "items": [{"id": "last"}],
        "totalCount": 101,
        "totalPages": 2,
        "meta": {"source": "example"},
    }
    monkeypatch.setattr(SmithAIClient, "list_calls", lambda self, **kwargs: payload)

    async def run():
        async with Client(mcp, cache=None) as client:
            return await call(client, "list_calls", page=2, limit=100)

    result = asyncio.run(run())
    assert result["items"] == payload["items"]
    assert result["totalCount"] == 101 and result["totalPages"] == 2
    assert result["meta"] == {
        "source": "example",
        "returned": 1,
        "requested_limit": 100,
        "has_more": False,
        "next_page": None,
    }


@pytest.mark.parametrize(
    "payload",
    [{"unexpected": []}, {"calls": ["private"]}, {"calls": [], "meta": "private"}],
)
def test_invalid_page_is_never_reported_as_a_complete_empty_result(
    monkeypatch, payload
):
    from smith_ai_mcp.client import SmithAIClient

    monkeypatch.setattr(SmithAIClient, "list_calls", lambda self, **kwargs: payload)

    async def run():
        async with Client(mcp, cache=None) as client:
            return await client.call_tool("list_calls", {})

    result = asyncio.run(run())
    assert result.is_error
    assert text(result.content[0]).startswith("UPSTREAM_ERROR:")
    assert "private" not in text(result.content[0])


def test_live_resource_uses_same_safe_vendor_error_as_list(vendor):
    from mcp.server.mcpserver.exceptions import ResourceError

    vendor.failure = 403, "private"

    async def run():
        async with Client(mcp, cache=None) as client:
            return await client.call_tool("list_campaigns", {})

    result = asyncio.run(run())
    assert result.is_error
    with pytest.raises(ResourceError) as failure:
        asyncio.run(mcp.read_resource("smith-ai://campaigns"))
    assert str(failure.value) == text(result.content[0])
    assert str(failure.value).startswith("PERMISSION_DENIED:")
    assert "private" not in str(failure.value)
    assert not vendor.mutations
