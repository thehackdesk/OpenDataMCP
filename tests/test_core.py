import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opendatamcp.core import Client, DataError, call_tool, rss_fetch
from opendatamcp.server import handle, tool_defs


def fake_client(routes):
    def opener(url, headers):
        for key, payload in routes.items():
            if key in url:
                return payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        raise AssertionError(f"unexpected URL {url}")
    return Client(opener=opener)


class ToolsTest(unittest.TestCase):
    def test_hn_top(self):
        c = fake_client({"topstories": [1, 2], "item/1": {"id": 1, "title": "A", "score": 9},
                         "item/2": {"id": 2, "title": "B", "score": 5}})
        self.assertEqual([x["title"] for x in call_tool("hn_top", {"limit": 2}, c)], ["A", "B"])

    def test_github_repo_and_validation(self):
        c = fake_client({"api.github.com/repos/o/r": {"full_name": "o/r", "stargazers_count": 3,
                                                       "license": {"spdx_id": "MIT"}}})
        self.assertEqual(call_tool("github_repo", {"owner": "o", "repo": "r"}, c)["license"], "MIT")
        with self.assertRaises(DataError):
            call_tool("github_repo", {"owner": "../x", "repo": "r"}, c)

    def test_wikipedia(self):
        c = fake_client({"wikipedia.org": {"title": "Dhaka", "extract": "Capital.",
                                           "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Dhaka"}}}})
        self.assertEqual(call_tool("wikipedia_summary", {"title": "Dhaka"}, c)["extract"], "Capital.")

    def test_arxiv(self):
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Paper</title>
        <summary>Sum</summary><published>2026-01-01</published><id>http://arxiv.org/abs/1</id>
        <author><name>Ada</name></author></entry></feed>"""
        c = fake_client({"arxiv.org": xml})
        out = call_tool("arxiv_search", {"query": "agents"}, c)
        self.assertEqual(out[0]["authors"], ["Ada"])

    def test_weather(self):
        c = fake_client({"geocoding-api": {"results": [{"name": "Dhaka", "country": "Bangladesh",
                                                         "latitude": 23.7, "longitude": 90.4}]},
                         "api.open-meteo": {"current": {"temperature_2m": 30}, "daily": {}}})
        self.assertEqual(call_tool("weather_forecast", {"place": "Dhaka"}, c)["place"], "Dhaka")

    def test_rss_and_ssrf_guard(self):
        xml = b"""<rss><channel><item><title>Post</title><link>https://example.com/1</link>
        <pubDate>Mon</pubDate></item></channel></rss>"""
        c = fake_client({"example.com/feed": xml})
        out = rss_fetch(c, "https://example.com/feed", _check=lambda u: None)
        self.assertEqual(out[0]["title"], "Post")
        with self.assertRaises(DataError):  # loopback refused by real guard
            rss_fetch(c, "http://127.0.0.1/feed")

    def test_unknown_tool(self):
        with self.assertRaises(DataError):
            call_tool("nope", {}, fake_client({}))

    def test_mcp_protocol(self):
        c = fake_client({"topstories": [], })
        init = handle({"jsonrpc": "2.0", "id": 1, "method": "initialize"}, c)
        self.assertEqual(init["result"]["serverInfo"]["name"], "OpenDataMCP")
        names = [t["name"] for t in tool_defs()]
        self.assertEqual(len(names), 12)
        call = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                       "params": {"name": "list_sources", "arguments": {}}}, c)
        self.assertFalse(call["result"]["isError"])
        self.assertIn("Open-Meteo", call["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
