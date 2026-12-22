"""Clean-room free public-data tools.

Only official/public APIs and user-supplied RSS/Atom feeds are used.
No login, paywall, or platform-terms bypass. Stdlib only.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import re
import socket
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

USER_AGENT = "OpenDataMCP/0.1.0 (+https://github.com/thehackdesk/OpenDataMCP)"
TIMEOUT = 15
MAX_BYTES = 2_000_000
MIN_INTERVAL = 0.35  # seconds between requests to same host (politeness)


class DataError(RuntimeError):
    pass


def _assert_public_ip(address: str) -> None:
    ip = ipaddress.ip_address(address)
    # is_global is False for private/loopback/link-local/reserved AND
    # shared CGNAT space 100.64.0.0/10.
    if not ip.is_global or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        raise DataError("Feed URL resolves to a non-public address; refused (SSRF guard).")


class _PeerCheck:
    """Check the address actually connected to, so DNS rebinding cannot slip past."""

    def connect(self):
        super().connect()
        try:
            _assert_public_ip(self.sock.getpeername()[0])
        except DataError:
            self.close()
            raise


class _GuardedHTTPConnection(_PeerCheck, http.client.HTTPConnection):
    pass


class _GuardedHTTPSConnection(_PeerCheck, http.client.HTTPSConnection):
    pass


# Through a configured proxy the peer is the proxy itself, so it is not checked.
class _GuardedHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        cls = http.client.HTTPConnection if req.has_proxy() else _GuardedHTTPConnection
        return self.do_open(cls, req)


class _GuardedHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        cls = http.client.HTTPSConnection if req.has_proxy() else _GuardedHTTPSConnection
        return self.do_open(cls, req)


def _parse_xml(raw: bytes):
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise DataError(f"Source returned invalid XML: {e}") from e


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-run the SSRF guard on every redirect hop."""
    def __init__(self, guard):
        self._guard = guard
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._guard(newurl)  # raises DataError for non-public targets
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass
class Client:
    cache_ttl: int = 300
    cache_max: int = 128  # max cached responses (oldest evicted)
    _cache: dict = field(default_factory=dict)
    _last: dict = field(default_factory=dict)
    use_github_token: bool = True  # hosted mode turns this off
    opener: object = None  # injectable for tests: callable(url, headers) -> bytes

    def fetch(self, url: str, accept: str = "application/json", guard=None) -> bytes:
        now = time.monotonic()
        hit = self._cache.get(url)
        if hit and now - hit[0] < self.cache_ttl:
            return hit[1]
        host = urllib.parse.urlparse(url).hostname or ""
        wait = MIN_INTERVAL - (now - self._last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()
        headers = {"User-Agent": USER_AGENT, "Accept": accept}
        if self.use_github_token and host == "api.github.com" and os.environ.get("GITHUB_TOKEN"):
            # Optional BYOK: raises GitHub rate limit. Never logged.
            headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        try:
            if self.opener is not None:
                raw = self.opener(url, headers)
            else:
                req = urllib.request.Request(url, headers=headers)
                opener = (urllib.request.build_opener(_GuardedRedirectHandler(guard), _GuardedHTTP, _GuardedHTTPS)
                          if guard else urllib.request.build_opener())
                with opener.open(req, timeout=TIMEOUT) as r:
                    raw = r.read(MAX_BYTES + 1)
        except DataError:
            raise
        except Exception as e:  # network / HTTP errors -> actionable message
            raise DataError(f"Request failed for {host}: {e}. Check network or retry later (rate limits apply).") from e
        if len(raw) > MAX_BYTES:
            raise DataError("Response too large (>2 MB); narrow the query.")
        self._cache[url] = (time.monotonic(), raw)
        while len(self._cache) > self.cache_max:
            self._cache.pop(next(iter(self._cache)))  # evict oldest
        return raw

    def get_json(self, url: str):
        try:
            return json.loads(self.fetch(url).decode("utf-8", "replace"))
        except json.JSONDecodeError as e:
            raise DataError(f"Source returned non-JSON data: {e}") from e


def _q(params: dict) -> str:
    return urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})


def _limit(n, default=10, cap=50):
    try:
        return max(1, min(int(n), cap))
    except (TypeError, ValueError):
        return default


# --- Sources ---------------------------------------------------------------

def hn_top(c: Client, limit=10) -> list:
    ids = c.get_json("https://hacker-news.firebaseio.com/v0/topstories.json")[: _limit(limit)]
    out = []
    for i in ids:
        it = c.get_json(f"https://hacker-news.firebaseio.com/v0/item/{int(i)}.json") or {}
        out.append({"id": it.get("id"), "title": it.get("title"), "url": it.get("url"),
                    "score": it.get("score"), "by": it.get("by"), "comments": it.get("descendants")})
    return out


def hn_search(c: Client, query: str, limit=10) -> list:
    data = c.get_json("https://hn.algolia.com/api/v1/search?" + _q({"query": query, "hitsPerPage": _limit(limit)}))
    return [{"title": h.get("title"), "url": h.get("url"), "points": h.get("points"),
             "author": h.get("author"), "created_at": h.get("created_at")} for h in data.get("hits", [])]


def github_repo(c: Client, owner: str, repo: str) -> dict:
    if not re.fullmatch(r"[\w.-]+", owner or "") or not re.fullmatch(r"[\w.-]+", repo or ""):
        raise DataError("owner/repo must be plain GitHub names.")
    d = c.get_json(f"https://api.github.com/repos/{owner}/{repo}")
    return {k: d.get(k) for k in ("full_name", "description", "html_url", "stargazers_count",
            "forks_count", "language", "license", "pushed_at", "archived") if k != "license"} | \
           {"license": (d.get("license") or {}).get("spdx_id")}


def github_search_repos(c: Client, query: str, limit=10) -> list:
    d = c.get_json("https://api.github.com/search/repositories?" +
                   _q({"q": query, "per_page": _limit(limit), "sort": "stars"}))
    return [{"full_name": r.get("full_name"), "stars": r.get("stargazers_count"),
             "language": r.get("language"), "url": r.get("html_url"),
             "description": r.get("description")} for r in d.get("items", [])]


def wikipedia_summary(c: Client, title: str, lang: str = "en") -> dict:
    if not re.fullmatch(r"[a-z-]{2,12}", lang or ""):
        raise DataError("lang must be a Wikipedia language code, e.g. en, bn.")
    t = urllib.parse.quote(title.replace(" ", "_"), safe="")
    d = c.get_json(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{t}")
    return {"title": d.get("title"), "extract": d.get("extract"),
            "url": (d.get("content_urls") or {}).get("desktop", {}).get("page")}


def arxiv_search(c: Client, query: str, limit=10) -> list:
    url = "https://export.arxiv.org/api/query?" + _q(
        {"search_query": f"all:{query}", "max_results": _limit(limit), "sortBy": "relevance"})
    root = _parse_xml(c.fetch(url, "application/atom+xml"))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in root.findall("a:entry", ns):
        txt = lambda tag: " ".join((e.findtext(f"a:{tag}", "", ns) or "").split())
        out.append({"title": txt("title"), "summary": txt("summary")[:500],
                    "published": txt("published"), "url": txt("id"),
                    "authors": [a.findtext("a:name", "", ns) for a in e.findall("a:author", ns)]})
    return out


def openalex_search(c: Client, query: str, limit=10) -> list:
    d = c.get_json("https://api.openalex.org/works?" + _q({"search": query, "per-page": _limit(limit)}))
    return [{"title": w.get("title"), "year": w.get("publication_year"),
             "cited_by": w.get("cited_by_count"), "doi": w.get("doi"),
             "url": w.get("id")} for w in d.get("results", [])]


def crossref_search(c: Client, query: str, limit=10) -> list:
    d = c.get_json("https://api.crossref.org/works?" + _q({"query": query, "rows": _limit(limit)}))
    items = (d.get("message") or {}).get("items", [])
    return [{"title": (i.get("title") or [None])[0], "doi": i.get("DOI"),
             "publisher": i.get("publisher"), "type": i.get("type"),
             "url": i.get("URL")} for i in items]


def weather_forecast(c: Client, place: str) -> dict:
    g = c.get_json("https://geocoding-api.open-meteo.com/v1/search?" +
                   _q({"name": place, "count": 1, "language": "en", "format": "json"}))
    res = g.get("results") or []
    if not res:
        raise DataError(f"Place not found: {place!r}. Try a city name.")
    p = res[0]
    w = c.get_json("https://api.open-meteo.com/v1/forecast?" + _q(
        {"latitude": p["latitude"], "longitude": p["longitude"],
         "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
         "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
         "forecast_days": 3, "timezone": "auto"}))
    return {"place": p.get("name"), "country": p.get("country"),
            "latitude": p["latitude"], "longitude": p["longitude"],
            "current": w.get("current"), "daily": w.get("daily")}


def _assert_public_url(url: str) -> None:
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise DataError("Feed URL must be http(s).")
    try:
        infos = socket.getaddrinfo(u.hostname, None)
    except socket.gaierror as e:
        raise DataError(f"Cannot resolve feed host: {e}") from e
    for info in infos:
        _assert_public_ip(info[4][0])


def rss_fetch(c: Client, url: str, limit=10, _check=_assert_public_url) -> list:
    _check(url)
    root = _parse_xml(c.fetch(url, "application/rss+xml, application/atom+xml, text/xml",
                                 guard=_check))
    out = []
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] in ("item", "entry"):
            get = lambda name: next((" ".join((ch.text or "").split()) for ch in item
                                     if ch.tag.rsplit("}", 1)[-1] == name), None)
            link = get("link")
            if not link:  # Atom link href
                link = next((ch.get("href") for ch in item
                             if ch.tag.rsplit("}", 1)[-1] == "link" and ch.get("href")), None)
            out.append({"title": get("title"), "link": link,
                        "published": get("pubDate") or get("published") or get("updated")})
            if len(out) >= _limit(limit):
                break
    if not out:
        raise DataError("No RSS/Atom items found at that URL.")
    return out


SOURCES = [
    {"name": "Hacker News (Firebase + Algolia)", "key": "none", "limit": "public API, be polite"},
    {"name": "GitHub public API", "key": "none (optional GITHUB_TOKEN env raises limit)",
     "limit": "60 req/hr unauthenticated per IP"},
    {"name": "Wikipedia REST", "key": "none", "limit": "public API, descriptive User-Agent"},
    {"name": "arXiv API", "key": "none", "limit": ">=3s between calls recommended"},
    {"name": "OpenAlex", "key": "none", "limit": "polite pool; optional mailto"},
    {"name": "Crossref", "key": "none", "limit": "polite pool; optional mailto"},
    {"name": "Open-Meteo weather + geocoding", "key": "none", "limit": "free non-commercial tier"},
    {"name": "RSS/Atom feed (user-supplied URL)", "key": "none", "limit": "public feeds only; SSRF-guarded"},
]

TOOLS = {
    "hn_top": (hn_top, "Top Hacker News stories", {"limit": "integer"}),
    "hn_search": (hn_search, "Search Hacker News stories", {"query": "string", "limit": "integer"}),
    "github_repo": (github_repo, "Public GitHub repository info", {"owner": "string", "repo": "string"}),
    "github_search_repos": (github_search_repos, "Search public GitHub repositories", {"query": "string", "limit": "integer"}),
    "wikipedia_summary": (wikipedia_summary, "Wikipedia article summary", {"title": "string", "lang": "string"}),
    "arxiv_search": (arxiv_search, "Search arXiv papers", {"query": "string", "limit": "integer"}),
    "openalex_search": (openalex_search, "Search scholarly works (OpenAlex)", {"query": "string", "limit": "integer"}),
    "crossref_search": (crossref_search, "Search publications (Crossref)", {"query": "string", "limit": "integer"}),
    "weather_forecast": (weather_forecast, "Current weather + 3-day forecast for a place (Open-Meteo)", {"place": "string"}),
    "rss_fetch": (rss_fetch, "Fetch items from a public RSS/Atom feed URL you supply", {"url": "string", "limit": "integer"}),
    "list_sources": (lambda c: SOURCES, "List data sources, key needs and limits", {}),
    "llm_summarize": (lambda c, text, instruction="Summarize clearly in bullet points.":
                      __import__("opendatamcp.llm", fromlist=["llm_summarize"])
                      .llm_summarize(c, text, instruction),
                      "Optional BYOK summarize/analyze with your own free OpenRouter/Ollama key (env)",
                      {"text": "string", "instruction": "string"}),
}


def call_tool(name: str, args: dict | None = None, client: Client | None = None):
    if name not in TOOLS:
        raise DataError(f"Unknown tool {name!r}. Available: {', '.join(sorted(TOOLS))}")
    fn, _desc, params = TOOLS[name]
    if args is not None and not isinstance(args, dict):
        raise DataError("arguments must be an object.")
    args = {k: str(v) if params[k] == "string" and v is not None else v
            for k, v in (args or {}).items() if k in params}
    return fn(client or Client(), **args)
