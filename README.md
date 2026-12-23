<p align="center">
  <img src="assets/banner-animated.svg?v=2" alt="OpenDataMCP — free public-data tools for AI agents" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-2dd4bf" alt="MIT license">
  <img src="https://img.shields.io/badge/python-3.10%2B-38bdf8" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/MCP-stdio-2dd4bf" alt="MCP stdio server">
  <img src="https://img.shields.io/badge/API_key-not_required-38bdf8" alt="No API key required">
  <img src="https://img.shields.io/badge/dependencies-none-94a3b8" alt="No dependencies">
  <img src="https://img.shields.io/badge/tests-29%2F29-2dd4bf" alt="Tests 29/29">
</p>

<p align="center">
  <strong>Fetch public data from your AI agent — free, legal, and with no API key.</strong>
</p>

<p align="center">
  <sub>Every public source is a signal in one constellation — your agent just tunes in.</sub>
</p>

OpenDataMCP is an MCP server and CLI built only on official/public APIs and
user-supplied RSS/Atom feeds. **No login, no paywall or terms-of-service
bypass, no scraping of platforms that prohibit it.** Python standard library
only — nothing to install beyond Python itself.

It is a clean-room, legal alternative for the common agent job "fetch some
public data". It does **not** clone any paid scraper service and does not
cover login-walled social platforms (TikTok, Instagram, Amazon, …). If you
need that data, use the platform's official API or a provider you pay for.

<p align="center">
  <img src="assets/architecture.svg?v=2" alt="How OpenDataMCP works" width="100%">
</p>

## Contents

- [Quickstart](#quickstart)
- [Demo](#demo)
- [Tools](#tools-12)
- [Use as an MCP server](#use-as-an-mcp-server-stdio)
- [Optional AI summarize — BYOK free key](#optional-ai-summarize--bring-your-own-free-key-byok)
- [Hosted mode with free API keys](#hosted-mode-with-free-api-keys-optional)
- [Sources, keys, and limits](#sources-keys-and-limits)
- [Legal note](#legal-note)
- [Tests](#tests)
- [Contributing](#contributing)
- [License](#license)

## Quickstart

```bash
git clone https://github.com/thehackdesk/OpenDataMCP
cd OpenDataMCP
pip install .            # optional; or just use PYTHONPATH=src

opendata weather_forecast place=Paris
opendata hn_top limit=5
opendata wikipedia_summary title=Paris
```

Requires Python 3.10+. No dependencies, no API key.

## Demo

<p align="center">
  <img src="assets/demo-animated.svg?v=2" alt="Animated terminal demo: weather, Wikipedia and source-list commands running with no API key" width="100%">
</p>

Example output shape from `opendata weather_forecast place=Paris` (values vary):

```json
{
  "place": "Paris",
  "country": "France",
  "latitude": 48.8566,
  "longitude": 2.3522,
  "current": {
    "time": "<current local time>",
    "temperature_2m": 22.8,
    "relative_humidity_2m": 57,
    "wind_speed_10m": 5.2
  }
}
```

## Tools (12)

| Tool | What it does | Source |
| --- | --- | --- |
| `hn_top` | Top Hacker News stories | Hacker News Firebase API |
| `hn_search` | Search Hacker News | HN Algolia API |
| `github_repo` | Public repository info | GitHub public API |
| `github_search_repos` | Search public repositories | GitHub public API |
| `wikipedia_summary` | Article summary (`lang` supported, e.g. `fr`) | Wikipedia REST API |
| `arxiv_search` | Search papers | arXiv API |
| `openalex_search` | Search scholarly works | OpenAlex API |
| `crossref_search` | Search publications / DOIs | Crossref API |
| `weather_forecast` | Current weather + 3-day forecast for a place | Open-Meteo |
| `rss_fetch` | Items from a public RSS/Atom feed URL you supply | Your feed |
| `list_sources` | Sources, key needs, and limits | — |
| `llm_summarize` | Optional summarize/analyze (BYOK, see below) | Your free OpenRouter/Ollama key |

## Use as an MCP server (stdio)

```json
{
  "mcpServers": {
    "opendata": {
      "command": "opendatamcp"
    }
  }
}
```

Without installing: `"command": "python3", "args": ["-m", "opendatamcp.server"]`
with `PYTHONPATH` set to this repo's `src/` folder.

## Use as a CLI

```bash
opendata list
opendata hn_top limit=5
opendata github_repo owner=python repo=cpython
opendata wikipedia_summary title=Paris
opendata weather_forecast place=Paris
opendata rss_fetch url=https://example.com/feed.xml limit=5
```

## Optional AI summarize — bring your own free key (BYOK)

The 11 public-data tools need **no key**. One extra tool, `llm_summarize`,
uses **your own** free LLM key if you set one. Your key stays in your
environment — it is never committed, logged, or sent anywhere except the
provider you configured.

**OpenRouter (free models):**
1. Create a free account and API key at https://openrouter.ai/keys
2. Pick a model whose name ends in `:free` at https://openrouter.ai/models
   (free models have daily/per-minute rate limits that change over time —
   check the model page).
3. Set the environment:

```bash
export OPENROUTER_API_KEY='sk-or-...'          # your key, keep it secret
export OPENROUTER_MODEL='openrouter/free'      # default; or a specific :free model
opendata llm_summarize text='Paste a long article here...'
```

**Ollama Cloud:** create a key at https://ollama.com (Settings → API keys),
then `export OLLAMA_API_KEY='...'` and optionally `OLLAMA_MODEL='...'`
(free-tier cloud limits apply per Ollama's plan page).

**Ollama local (no key):** run Ollama on your machine, then
`export OLLAMA_HOST='http://127.0.0.1:11434'` and `OLLAMA_MODEL='llama3.2'`.

Priority when several are set: OpenRouter → Ollama Cloud → Ollama local.
No key set? `llm_summarize` returns a clear setup message and every other
tool keeps working.

## Hosted mode with free API keys (optional)

Local MCP/CLI use needs no key. If you host this for other people, you can
issue **your own free API keys** — there is no shared/public key, and keys
are never committed to this repo. Keys are shown once and stored only as
SHA-256 hashes, each with its own per-minute rate limit and revoke switch.

```bash
# 1. Issue a free key (plaintext shown once — give it to that user)
opendata keys create alice --rate 60
opendata keys list
opendata keys revoke 1

# 2. Run the hosted HTTP API (localhost by default; put HTTPS in front
#    before exposing it publicly)
OPENDATAMCP_ADMIN_TOKEN='choose-a-long-random-secret' \
  opendata serve --port 8765

# 3. Users call it with their key
curl -X POST http://127.0.0.1:8765/tools/call \
  -H 'X-API-Key: fpdm_...' -H 'Content-Type: application/json' \
  -d '{"name": "hn_top", "arguments": {"limit": 5}}'

# Or issue keys over HTTP (admin token required)
curl -X POST http://127.0.0.1:8765/admin/keys \
  -H 'X-Admin-Token: choose-a-long-random-secret' \
  -H 'Content-Type: application/json' -d '{"name": "bob", "rate_limit": 30}'
```

Responses: `401` for a missing/invalid key, `429` when a key exceeds its
per-minute limit. **`llm_summarize` is disabled in hosted mode by
default** — it would spend the server's own BYOK key. The host can opt in
with `OPENDATAMCP_HOSTED_LLM=1`. Keep the keys database (`opendatamcp-keys.db`) out of
git — it is already in `.gitignore`.

## Sources, keys, and limits

| Source | API key | Notes |
| --- | --- | --- |
| Hacker News (Firebase + Algolia) | None | Public API; be polite |
| GitHub public API | None (optional `GITHUB_TOKEN` env raises the limit; sent only to api.github.com, never logged) | 60 requests/hour per IP unauthenticated |
| Wikipedia REST | None | Descriptive User-Agent sent |
| arXiv API | None | Keep calls spaced (≥3 s recommended by arXiv) |
| OpenAlex | None | Polite pool |
| Crossref | None | Polite pool |
| Open-Meteo | None | Free tier is for non-commercial use |
| RSS/Atom (your URL) | None | Public feeds only; private/loopback addresses are refused (SSRF guard) |

Built-in politeness: per-host request spacing, 5-minute in-memory cache,
15 s timeouts, 2 MB response cap, and a descriptive User-Agent.

## Legal note

Only fetch data you are allowed to use. Respect each source's terms and
rate limits, attribute where required (e.g. Wikipedia content is CC BY-SA),
and do not use this tool to harvest personal data. Weather data by
[Open-Meteo](https://open-meteo.com) (CC BY 4.0).

## Tests

```bash
python3 -m unittest discover -s tests -v   # mocked network, no key needed
```

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
New sources must be official/public APIs with clear free-use terms;
no login-walled scraping, no paywall or ToS bypass. Security reports:
see [SECURITY.md](SECURITY.md).

## License

MIT — see [LICENSE](LICENSE).

<sub>README artwork is animated SVG (CSS/SMIL, no JavaScript) and respects
`prefers-reduced-motion`; static versions are `assets/banner.svg?v=2` and
`assets/architecture.svg?v=2`.</sub>
