# Changelog

## 0.2.0

- Added the four standard MCP hints to each tool. Outbound requests, campaign creation and field updates describe their distinct effects.
- Added registry, workflow and safety resources. Both data resources and the previous safety URI remain available.
- Clarified that campaign reads send no status filter and Smith.ai determines which statuses appear. The call summary now pages to a short page and reports the number of calls read.
- Added `meta.returned`, `meta.requested_limit`, `meta.has_more` and `meta.next_page` to list results. A full page requires another read to check for more data.
- Expected tool errors now start with a stable error code and give a recovery step. Call priority accepts `normal` or `urgent`, and campaign contacts must be objects.
- Added setup instructions for four clients and offline checks for discovery, workflow coverage and error handling.

## 0.1.0

- Introduced account, call and campaign tools, three workflows and reference data over stdio and Streamable HTTP.
