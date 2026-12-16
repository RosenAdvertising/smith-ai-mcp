# Reporting a security issue

Use the [repository security page](https://github.com/RosenAdvertising/smith-ai-mcp/security) to report a vulnerability privately. If private reporting is unavailable, contact [Rosen Advertising](https://rosenadvertising.com/) to arrange a private channel before sending details.

Include the affected version, transport, expected behavior and steps to reproduce with synthetic records. Omit API keys, caller details, phone numbers and raw request logs. If a key was exposed, revoke it in Smith.ai and run setup with a replacement.

Keep the HTTP endpoint on loopback unless you provide an authenticated TLS front end. See the [safety guidance](README.md#safety) for handling receptionist text and outbound requests.
