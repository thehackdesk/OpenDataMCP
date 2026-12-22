"""Optional hosted mode: HTTP API guarded by host-issued free API keys.

  GET  /health                 -> {"ok": true}            (no key)
  POST /tools/call             -> {"name": ..., "arguments": {...}}
                                  header: X-API-Key: fpdm_...  (or Authorization: Bearer ...)
  POST /admin/keys             -> issue a free key; header X-Admin-Token must
                                  match env OPENDATAMCP_ADMIN_TOKEN.
                                  Body: {"name": "alice", "rate_limit": 60}
                                  The plaintext key is returned once only.

Bind defaults to 127.0.0.1; put it behind your own HTTPS reverse proxy
before exposing it publicly. Local MCP/CLI mode needs no key at all.
"""
from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .core import Client, DataError, call_tool
from .keys import KeyStore


MAX_BODY = 300_000  # room for 30k non-ASCII characters escaped in JSON


def make_handler(store: KeyStore, client: Client, admin_token: str | None,
                 allow_llm: bool = False):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep logs quiet; never log keys
            pass

        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 <= n <= MAX_BODY:
                    return {}
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return {}
            return body if isinstance(body, dict) else {}

        def do_GET(self):
            if self.path == "/health":
                self._send(200, {"ok": True})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path == "/admin/keys":
                token = self.headers.get("X-Admin-Token", "")
                if not admin_token or not hmac.compare_digest(token, admin_token):
                    return self._send(401, {"error": "admin token required"})
                body = self._body()
                name = str(body.get("name") or "").strip()
                if not name:
                    return self._send(400, {"error": "name is required"})
                rate = body.get("rate_limit", 60)
                if isinstance(rate, bool) or not isinstance(rate, int) or not 1 <= rate <= 10000:
                    return self._send(400, {"error": "rate_limit must be an integer 1-10000"})
                key = store.create(name, rate)
                return self._send(201, {"name": name, "api_key": key,
                                        "note": "Shown once. Store it safely; only a hash is kept."})
            if self.path == "/tools/call":
                key = self.headers.get("X-API-Key") or \
                    (self.headers.get("Authorization", "").removeprefix("Bearer ").strip() or None)
                row = store.authenticate(key)
                if row is None:
                    return self._send(401, {"error": "valid API key required (X-API-Key header)"})
                if not store.check_rate(row):
                    return self._send(429, {"error": f"rate limit exceeded ({row['rate_limit']}/min for this key)"})
                body = self._body()
                if body.get("name") == "llm_summarize" and not allow_llm:
                    # Hosted default OFF: it would spend the SERVER's BYOK key.
                    # Host opts in with OPENDATAMCP_HOSTED_LLM=1.
                    return self._send(403, {"error": "llm_summarize is disabled in hosted mode "
                                            "(host can opt in: OPENDATAMCP_HOSTED_LLM=1)"})
                try:
                    data = call_tool(str(body.get("name", "")), body.get("arguments") or {}, client)
                    return self._send(200, {"result": data})
                except (DataError, TypeError) as e:
                    return self._send(400, {"error": str(e)})
                except Exception as e:  # always answer, e.g. a feed that is not XML
                    return self._send(502, {"error": f"tool failed: {type(e).__name__}"})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8765, db_path: str = "opendatamcp-keys.db"):
    store = KeyStore(db_path)
    admin = os.environ.get("OPENDATAMCP_ADMIN_TOKEN")
    allow_llm = os.environ.get("OPENDATAMCP_HOSTED_LLM") == "1" or os.environ.get("OPENDATAMCP_ALLOW_LLM") == "1"
    server = ThreadingHTTPServer((host, port), make_handler(
        store, Client(use_github_token=False), admin, allow_llm))
    print(f"opendata hosted mode on http://{host}:{port} "
          f"(admin key issuing: {'on' if admin else 'off — set OPENDATAMCP_ADMIN_TOKEN'})")
    server.serve_forever()
