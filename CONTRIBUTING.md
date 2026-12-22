# Contributing to OpenDataMCP

Thanks for helping keep public data free and legal.

## Ground rules

- **Official/public APIs only.** New sources must have clear free-use terms.
  No login-walled scraping, no paywall or terms-of-service bypass, no
  harvesting personal data.
- **No dependencies.** The project is Python standard library only.
- **No secrets.** Never commit API keys, tokens, or the keys database.
  BYOK keys belong in environment variables only.
- **Be polite to sources.** Keep caching, per-host spacing, timeouts, and
  the descriptive User-Agent. Respect each source's rate limits.

## Development

```bash
git clone https://github.com/thehackdesk/OpenDataMCP
cd OpenDataMCP
PYTHONPATH=src python3 -m opendatamcp.cli list
python3 -m unittest discover -s tests -v   # mocked network, no key needed
```

## Pull requests

1. Keep changes small and focused.
2. Add or update tests for new tools (mock the network — tests must pass
   offline).
3. Document the new source in the README sources table: key needs, limits,
   and attribution.
4. Update `list_sources` so agents can discover the source and its limits.

## Reporting issues

Include the tool name, arguments (without any key), expected vs actual
output, and your Python version.
