"""Public MCP failures. Keep vendor payloads and rejected input out of messages."""

from pydantic import ValidationError

from smith_ai_mcp.client import (
    ArgumentValidationError,
    AuthenticationError,
    ContactsValidationError,
    MissingCredentialsError,
    NotFoundError,
    RateLimitError,
    TransportError,
    VendorHTTPError,
)


def validation_message(exc: ValidationError, properties: dict) -> str:
    details = []
    for issue in exc.errors(include_input=False, include_url=False):
        field = (issue.get("loc") or ("arguments",))[0]
        if field not in properties:
            field = "arguments"
        prop = properties.get(field, {})
        shape = prop.get("type", "a value matching the tool schema")
        if "enum" in prop:
            shape = "one of " + ", ".join(prop["enum"])
        if "minimum" in prop:
            shape += f" greater than or equal to {prop['minimum']}"
        if "maximum" in prop:
            shape += f" and less than or equal to {prop['maximum']}"
        if issue["type"] == "missing":
            shape = "a required " + shape
        detail = f"Supply '{field}' as {shape}."
        if detail not in details:
            details.append(detail)
    return "VALIDATION_ERROR: Argument validation error. " + " ".join(details)


def classified_message(error: BaseException | None, name: str) -> str | None:
    if isinstance(error, MissingCredentialsError):
        return "AUTH_FAILED: Missing SMITH_API_KEY. Run smith-ai-mcp-setup and restart the server."
    if isinstance(error, AuthenticationError):
        return "AUTH_FAILED: Smith.ai rejected the API key (HTTP 401). Run smith-ai-mcp-setup and restart the server."
    if isinstance(error, RateLimitError):
        return (
            f"RATE_LIMITED: Smith.ai rate limit reached (HTTP 429) after {error.retries} automatic retries. "
            f"Retry after {error.retry_after} seconds."
        )
    if isinstance(error, NotFoundError):
        if name == "get_call":
            action = "Check the ID with list_calls."
        elif "campaign" in name:
            action = "Check the ID with list_campaigns."
        else:
            action = "Check account access in Smith.ai and try list_calls."
        return f"NOT_FOUND: Smith.ai could not find the resource for {name} (HTTP 404). {action}"
    if isinstance(error, VendorHTTPError):
        if error.status == 403:
            return "PERMISSION_DENIED: Smith.ai denied access (HTTP 403). Check account permissions and API access."
        if error.status in (405, 501):
            return f"UNSUPPORTED: Smith.ai does not offer this operation (HTTP {error.status}). Use the Smith.ai dashboard."
        return (
            f"UPSTREAM_ERROR: Smith.ai returned HTTP {error.status} ({error.reason}). "
            "Check service status and verify any change before retrying."
        )
    if isinstance(error, TransportError):
        return f"TIMEOUT: {error}"
    if isinstance(error, (ArgumentValidationError, ContactsValidationError)):
        return f"VALIDATION_ERROR: Invalid argument '{error.field}'. Supply {error.expected}."
    return None
