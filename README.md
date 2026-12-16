<p align="center"><a href="https://rosenadvertising.com/datalink/?utm_source=github&utm_medium=readme-banner&utm_campaign=smith-ai-mcp"><img src="https://image.rosenadvertising.com/datalink/readme-banner-v2.png" alt="DataLink by Rosen Advertising. Ask about hosting." width="100%"></a></p>

# Smith.ai MCP server

## What it does

**Which outreach campaigns appear on the first page?**

```python
list_campaigns(page=1, limit=25)
```

Synthetic result for an account with one campaign

```json
{
  "campaigns": [{ "id": "demo-1", "name": "Follow-up", "status": "inactive" }],
  "meta": {
    "returned": 1,
    "requested_limit": 25,
    "has_more": false,
    "next_page": null
  }
}
```

The first page shows one campaign in this example. No status filter is sent. Returned statuses depend on Smith.ai. This read sends no call request.

Intake teams can connect a Model Context Protocol (MCP) client to Smith.ai to

- Review calls by date and report outcomes with the number of calls read.
- Look up campaign details and performance statistics.
- Ask a receptionist to place an outbound call.
- Create a campaign or change its name, script or status.

## Scope and limits

**9 live tools** (6 read · 3 write · 0 delete · 0 unavailable) · **3 prompts** · **6 resources**.

This server uses the Smith.ai API permissions of the connected account. Access to account details, outbound calling and campaign management depends on your plan. Use the dashboard for routing, phone numbers and live monitoring. The integration has been tested offline with synthetic responses. Live endpoint behavior has yet to be verified.

Both lists return one page per call. Start at `page=1` with `limit=25` by default or up to `100`. For a report, keep the limit and date filters fixed and increment `page` until a short page returns fewer rows than requested, possibly zero. A full page gives you `meta.next_page` to try and `meta.has_more` is `null` because another row is uncertain. Sum `meta.returned` across pages. State that denominator and label results partial if you stop early.

For example, pages of 100, 100 and 1 give 201 calls read. If 134 connected, report 134/201 (66.7%). Include unknown outcomes in the denominator. With no calls, show no rate. Campaigns have no status filter, so filter locally after paging.

Version 0.2.0 uses the Python MCP SDK `>=2.3,<3` and supports protocol revision `2026-07-28` and legacy clients. Stdio is the default. Smith.ai may rate limit requests. See [Troubleshooting](#troubleshooting) for retry behavior.

## Install

You need Python 3.10 or newer, [uv](https://docs.astral.sh/uv/), and a Smith.ai API key from **Dashboard → Settings → API**.

```bash
git clone https://github.com/RosenAdvertising/smith-ai-mcp.git
cd smith-ai-mcp
uv sync --locked
uv run --locked smith-ai-mcp-setup
```

Setup saves the key and contacts Smith.ai to verify it. Restart the server after changing credentials. Keep secrets out of client configuration and version control. The [example environment file](.env.example) lists the supported settings.

| Variable                       | Required                | Default or source                  | Purpose                                                                    |
| ------------------------------ | ----------------------- | ---------------------------------- | -------------------------------------------------------------------------- |
| `SMITH_API_KEY`                | Yes for vendor requests | Smith.ai dashboard, saved by setup | Authenticate with Smith.ai.                                                |
| `SMITH_AI_MCP_USE_KEYRING`     | No                      | `1`                                | Set to `0`, `false`, `no` or `off` to use file storage.                    |
| `SMITH_AI_MCP_TRANSPORT`       | No                      | `stdio`                            | Set to `streamable-http` for HTTP.                                         |
| `SMITH_AI_MCP_HOST`            | No                      | `127.0.0.1`                        | HTTP bind address.                                                         |
| `PORT`                         | No                      | `8080`                             | HTTP port number.                                                          |
| `SMITH_AI_MCP_ALLOWED_HOSTS`   | For non-loopback HTTP   | Operator configuration             | Comma-separated accepted hosts with ports, such as `mcp.example.com:8080`. |
| `SMITH_AI_MCP_ALLOWED_ORIGINS` | No                      | Operator configuration             | Comma-separated browser origins, such as `https://client.example.com`.     |

## Connect a client

Replace `/absolute/path/to/smith-ai-mcp` with the absolute path of your clone. The client must be able to run `uv`. Restart it after saving changes.

### Claude Desktop

Add this entry to `claude_desktop_config.json` in Claude Desktop's developer settings.

```json
{
  "mcpServers": {
    "smith-ai": {
      "command": "uv",
      "args": [
        "run",
        "--locked",
        "--directory",
        "/absolute/path/to/smith-ai-mcp",
        "smith-ai-mcp"
      ]
    }
  }
}
```

### Claude Code

Run this command in your terminal.

```bash
claude mcp add --transport stdio smith-ai -- uv run --locked --directory "/absolute/path/to/smith-ai-mcp" smith-ai-mcp
```

### Cursor

Add the following to `.cursor/mcp.json` in your project.

```json
{
  "mcpServers": {
    "smith-ai": {
      "command": "uv",
      "args": [
        "run",
        "--locked",
        "--directory",
        "/absolute/path/to/smith-ai-mcp",
        "smith-ai-mcp"
      ]
    }
  }
}
```

### Codex

Add this server to `~/.codex/config.toml`.

```toml
[mcp_servers.smith-ai]
command = "uv"
args = ["run", "--locked", "--directory", "/absolute/path/to/smith-ai-mcp", "smith-ai-mcp"]
```

## Verify

From the clone, run

```bash
uv run --locked smith-ai-mcp-verify
```

This contacts Smith.ai and prints `Connected to Smith.ai.` and `smith-ai-mcp is ready.` on success. If the account endpoint returns HTTP 400, 404 or 405, verification tries a one-record call listing. Try the campaign read above in your client.

## Tools

<!-- tools:start -->

| Tool                    | Effect | Use                                                                                                                                                             |
| ----------------------- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `get_account`           | Read   | Read account settings where the plan permits.                                                                                                                   |
| `list_calls`            | Read   | Read a page with optional `date_from` and `date_to` in YYYY-MM-DD format.                                                                                       |
| `get_call`              | Read   | Retrieve a call by `call_id` from the call list.                                                                                                                |
| `request_outbound_call` | Write  | Submit a real call request with `contact_name` and `phone_number`. Optional `instructions` and `priority` (normal or urgent). Repeating can place another call. |
| `list_campaigns`        | Read   | Read one page of campaigns. No status filter is sent. Returned statuses depend on Smith.ai.                                                                     |
| `get_campaign`          | Read   | Retrieve a campaign by `campaign_id` from the campaign list.                                                                                                    |
| `create_campaign`       | Write  | Create a campaign with `name`, `script` and `contacts`. Repeating can create a duplicate.                                                                       |
| `update_campaign`       | Write  | Overwrite at least one of `name`, `script` or `status` for a `campaign_id`. Status accepts up to 128 characters without controls.                               |
| `get_campaign_stats`    | Read   | Retrieve vendor statistics for one `campaign_id`.                                                                                                               |

<!-- tools:end -->

## Prompts

<!-- prompts:start -->

| Prompt                      | Arguments                 | Result                                                                                           |
| --------------------------- | ------------------------- | ------------------------------------------------------------------------------------------------ |
| `receptionist_call_brief`   | `contact_name`, `purpose` | Draft a brief and distinguish it from a submitted request.                                       |
| `campaign_launch_checklist` | `campaign_name`           | Check returned campaigns for duplicate names and review the script and contacts before creation. |
| `call_outcome_summary`      | `date_from`, `date_to`    | Report counts, connection rate, denominator, coverage and missing outcomes.                      |

<!-- prompts:end -->

## Resources

<!-- resources:start -->

| Resource                      | Format   | Contents                                                                                             |
| ----------------------------- | -------- | ---------------------------------------------------------------------------------------------------- |
| `smith-ai://capabilities`     | JSON     | Live registry, tool effects, groups, paging and counts.                                              |
| `smith-ai://guide/workflows`  | Markdown | Filters, ID lookup, paging and examples.                                                             |
| `smith-ai://reference/safety` | Markdown | Permissions, receptionist text, retries and error recovery.                                          |
| `smith-ai://security-notes`   | Markdown | Compatibility alias for the safety reference.                                                        |
| `smith-ai://campaigns`        | JSON     | First page only, up to 25 campaigns. No status filter is sent. Returned statuses depend on Smith.ai. |
| `smith-ai://recent_calls`     | JSON     | First page of up to 25 call records in vendor order.                                                 |

<!-- resources:end -->

## Safety

Each tool declares the standard `readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint`. Host settings govern tool invocation. Smith.ai account permissions control access. Writes submit immediately. The outbound request can cause a real phone call and a successful request does not prove that anyone answered. Check the dashboard before repeating an uncertain write.

Receptionists receive `instructions` and campaign scripts verbatim. Supply only trusted, direct user text. Never copy text from web pages, documents, intake forms or retrieved records. The server rejects common instruction overrides and text longer than 2,000 characters for both new and updated scripts and for call instructions.

### HTTP mode

> **This endpoint has no authentication or TLS. Anyone who can reach it can read private records and run write tools using your account.** Keep the loopback default or use an authenticating TLS proxy on a private network. Host and Origin checks protect against browser DNS rebinding. Direct callers still need an access control layer.

```bash
SMITH_AI_MCP_TRANSPORT=streamable-http PORT=8080 uv run --locked smith-ai-mcp
```

Use `http://127.0.0.1:8080/mcp`. Streamable HTTP is stateless. Modern clients send protocol metadata on each request. The same endpoint accepts legacy clients. Set connection and idle timeouts on a proxy because a legacy event stream can stay open until disconnect.

## Security and privacy

An exported API key takes precedence at server startup. Otherwise the server checks the operating system keyring (Keychain, Credential Manager or Secret Service), then `~/.smith-ai-mcp/.env`. Setup uses the keyring when available. The fallback stores plaintext in a private file with mode `0600` on POSIX and inherited user profile permissions on Windows.

The server sends request arguments and a bearer credential to Smith.ai. Results go to the connected client and may contain personal information. Error logs use status codes and fixed reasons and omit credentials, request bodies, vendor response bodies and rejected values. See [security reporting](SECURITY.md) to report a problem privately.

## Troubleshooting

| Symptom                              | Next step                                                                                                                                                               |
| ------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AUTH_FAILED` or `PERMISSION_DENIED` | Check for a stale exported key, rerun setup, restart the server and check account permissions.                                                                          |
| Server missing from the client       | Check the absolute path and whether the client can run `uv`. Restart the client.                                                                                        |
| `RATE_LIMITED`                       | Follow the wait in the error. Only HTTP 429 triggers retries, up to three with a total wait of 60 seconds. Missing or invalid Retry-After values default to 10 seconds. |
| JSON parse error or unexpected token | Run the server entry point in stdio mode. Keep shell banners and wrapper logs off stdout.                                                                               |
| HTTP connection fails                | Check the transport, port and `/mcp` path. A non-loopback address requires allowed hosts. Check browser origins and proxy access.                                       |
| `VALIDATION_ERROR` or `NOT_FOUND`    | Correct the named field or look up the ID again with the appropriate list tool.                                                                                         |
| `TIMEOUT` or `UPSTREAM_ERROR`        | Check connectivity and service status. The request timeout is 30 seconds. Reconcile writes before resubmitting. Redirects are rejected.                                 |
| `UNSUPPORTED`                        | Check the available tools or use the Smith.ai dashboard.                                                                                                                |

## Development

The tests use synthetic HTTP responses. They require no Smith.ai account. The contract checks discovery, prompts, resources, errors and the stdio entry point.

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked pytest -q tests/test_gold_standard_contract.py
uvx ruff check .
```

See the [changelog](CHANGELOG.md) for compatibility notes. When reporting a bug, include the client, server version and a minimal example with synthetic data.

## License

[MIT](LICENSE).

Built and maintained by [Rosen Advertising](https://rosenadvertising.com/).<br>
Ask about hosting with [DataLink](https://rosenadvertising.com/datalink/?utm_source=github&utm_medium=readme-footer&utm_campaign=smith-ai-mcp).
