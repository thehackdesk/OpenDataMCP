"""Regression tests for the 2026-12-22 external review fixes."""
import io
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opendatamcp import cli, server
from opendatamcp.core import (Client, DataError, _GuardedHTTPConnection,
                              _GuardedRedirectHandler, _parse_xml,
                              _assert_public_url, call_tool)
from opendatamcp.http_server import make_handler
from opendatamcp.keys import KeyStore
from opendatamcp.server import tool_defs


class ReviewFixesTest(unittest.TestCase):
    def test_ssrf_cgnat_and_redirect_hop(self):
        # 100.64.0.0/10 shared space must be refused (is_global False).
        with mock.patch("opendatamcp.core.socket.getaddrinfo",
                        return_value=[(2, 1, 6, "", ("100.64.1.2", 0))]):
            with self.assertRaises(DataError):
                _assert_public_url("http://feed.example/x")
        # Redirect to a private target is re-checked and refused.
        handler = _GuardedRedirectHandler(_assert_public_url)
        req = urllib.request.Request("https://example.com/feed")
        with self.assertRaises(DataError):
            handler.redirect_request(req, None, 302, "Found", {},
                                     "http://127.0.0.1/admin")

    def test_hosted_llm_off_by_default(self):
        store = KeyStore(":memory:")
        key = store.create("erin", rate_limit=10)
        srv = ThreadingHTTPServer(("127.0.0.1", 0),
                                  make_handler(store, Client(), "adm"))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        req = urllib.request.Request(
            base + "/tools/call",
            data=json.dumps({"name": "llm_summarize",
                             "arguments": {"text": "hi"}}).encode(),
            headers={"Content-Type": "application/json", "X-API-Key": key})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        srv.shutdown()
        self.assertEqual(code, 403)

    def test_cli_numeric_title_stays_string(self):
        seen = {}
        with mock.patch.object(cli, "call_tool",
                               lambda name, args: seen.update(args) or {}):
            self.assertEqual(cli.main(["wikipedia_summary", "title=2026"]), 0)
        self.assertEqual(seen["title"], "2026")
        seen.clear()
        with mock.patch.object(cli, "call_tool",
                               lambda name, args: seen.update(args) or []):
            cli.main(["hn_top", "limit=5"])
        self.assertEqual(seen["limit"], 5)  # integer schema still coerces

    def test_instruction_not_required(self):
        tool = next(t for t in tool_defs() if t["name"] == "llm_summarize")
        self.assertEqual(tool["inputSchema"]["required"], ["text"])

    def test_keystore_concurrent_and_cache_limit(self):
        store = KeyStore(":memory:")
        row = store.authenticate(store.create("frank", rate_limit=1000))
        errors = []
        def hit():
            try:
                for _ in range(25):
                    store.check_rate(row)
                    store.authenticate("fpdm_nope")
            except Exception as e:  # sqlite thread errors would land here
                errors.append(e)
        threads = [threading.Thread(target=hit) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        c = Client(opener=lambda url, headers: b"{}", cache_max=3)
        for i in range(6):
            c.fetch(f"https://example.com/{i}")
        self.assertLessEqual(len(c._cache), 3)

    def test_admin_bad_rate_limit_400(self):
        store = KeyStore(":memory:")
        srv = ThreadingHTTPServer(("127.0.0.1", 0),
                                  make_handler(store, Client(), "adm"))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        for bad in ("abc", 0, -1, 1.5, True):
            req = urllib.request.Request(
                base + "/admin/keys",
                data=json.dumps({"name": "x", "rate_limit": bad}).encode(),
                headers={"Content-Type": "application/json",
                         "X-Admin-Token": "adm"})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    code = r.status
            except urllib.error.HTTPError as e:
                code = e.code
            self.assertEqual(code, 400, bad)
        srv.shutdown()

    def test_github_token_header_only_for_github(self):
        seen = {}
        def opener(url, headers):
            seen[url] = headers
            return json.dumps({"full_name": "o/r", "license": None}).encode()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "test-token-xyz"}):
            call_tool("github_repo", {"owner": "o", "repo": "r"},
                      Client(opener=opener))
            Client(opener=opener).fetch("https://example.com/x")
        gh = next(h for u, h in seen.items() if "api.github.com" in u)
        other = seen["https://example.com/x"]
        self.assertEqual(gh["Authorization"], "Bearer test-token-xyz")
        self.assertNotIn("Authorization", other)

    def test_hosted_client_never_sends_github_token(self):
        seen = []
        c = Client(use_github_token=False,
                   opener=lambda url, headers: seen.append(headers) or b"{}")
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "test-token-xyz"}):
            call_tool("github_repo", {"owner": "o", "repo": "r"}, c)
        self.assertNotIn("Authorization", seen[0])

    def test_nat64_loopback_refused(self):
        with mock.patch("opendatamcp.core.socket.getaddrinfo",
                        return_value=[(10, 1, 6, "", ("64:ff9b::7f00:1", 0, 0, 0))]):
            with self.assertRaises(DataError):
                _assert_public_url("http://feed.example/x")

    def test_string_arguments_coerced_and_bad_args_400(self):
        call_tool("wikipedia_summary", {"title": 5},
                  Client(opener=lambda url, headers: b"{}"))
        with self.assertRaises(DataError):
            call_tool("hn_top", [1], Client())

    def test_non_xml_feed_502_not_dropped(self):
        store = KeyStore(":memory:")
        key = store.create("gwen", rate_limit=10)
        client = Client(opener=lambda url, headers: b"not xml at all")
        srv = ThreadingHTTPServer(("127.0.0.1", 0),
                                  make_handler(store, client, "adm"))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        req = urllib.request.Request(
            base + "/tools/call",
            data=json.dumps({"name": "rss_fetch",
                             "arguments": {"url": "https://example.com/feed"}}).encode(),
            headers={"Content-Type": "application/json", "X-API-Key": key})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        srv.shutdown()
        self.assertIn(code, (400, 502))

    def test_connected_address_is_checked(self):
        # Simulates rebinding: URL guard passed, but connected host is local.
        srv = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        self.addCleanup(srv.server_close)
        conn = _GuardedHTTPConnection("127.0.0.1", srv.server_port, timeout=5)
        with self.assertRaises(DataError):
            conn.connect()

    def test_invalid_xml_clean_error(self):
        with self.assertRaises(DataError) as cm:
            _parse_xml(b"not xml at all")
        self.assertIn("invalid XML", str(cm.exception))

    def test_mcp_server_survives_non_object_json(self):
        stdin = io.StringIO('[1]\n5\n{"id": 1, "method": "ping"}\n')
        with mock.patch("sys.stdin", stdin), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            server.main()
        self.assertEqual(json.loads(out.getvalue())["id"], 1)

    def test_readme_assets_exist(self):
        root = Path(__file__).resolve().parents[1]
        readme = (root / "README.md").read_text()
        self.assertNotIn("banner.png", readme)
        self.assertNotIn("architecture.png", readme)
        for asset in ("assets/banner-animated.svg", "assets/demo-animated.svg",
                      "assets/architecture.svg", "assets/banner.svg"):
            self.assertTrue((root / asset).exists(), asset)


if __name__ == "__main__":
    unittest.main()
