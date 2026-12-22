# Security Policy

## Supported versions

The latest release on the `main` branch is supported.

## Reporting a vulnerability

Please report security issues privately through GitHub's
**Report a vulnerability** flow (Security tab of this repository) instead
of opening a public issue. Include steps to reproduce and the impact you
observed.

## Scope notes

- Hosted mode issues API keys that are stored only as SHA-256 hashes, with
  per-key rate limits and revocation. There is no shared/public key.
- BYOK LLM keys are read from environment variables and sent only to the
  provider you configured. They are never logged or committed.
- `rss_fetch` refuses private/loopback addresses (SSRF guard). Reports of
  guard bypasses are especially welcome.
- Put HTTPS in front of hosted mode before exposing it publicly; the
  built-in server binds to localhost by default.
