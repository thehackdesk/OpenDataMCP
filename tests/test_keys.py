import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opendatamcp.core import Client
from opendatamcp.http_server import make_handler
from opendatamcp.keys import KeyStore


class KeysTest(unittest.TestCase):
    def test_create_auth_revoke_and_hash_at_rest(self):
        store = KeyStore(":memory:")
        key = store.create("alice", rate_limit=2)
        self.assertTrue(key.startswith("fpdm_"))
        row = store.authenticate(key)
        self.assertEqual(row["name"], "alice")
        self.assertIsNone(store.authenticate("fpdm_wrong"))
        self.assertIsNone(store.authenticate(None))
        # plaintext never stored
        stored = store.db.execute("SELECT key_hash,prefix FROM api_keys").fetchone()
        self.assertNotIn(key, stored[0] + stored[1])
        self.assertTrue(store.revoke(row["id"]))
        self.assertIsNone(store.authenticate(key))

    def test_rate_limit(self):
        store = KeyStore(":memory:")
        row = store.authenticate(store.create("bob", rate_limit=2))
        self.assertTrue(store.check_rate(row, now=120.0))
        self.assertTrue(store.check_rate(row, now=121.0))
        self.assertFalse(store.check_rate(row, now=122.0))   # 3rd in same minute
        self.assertTrue(store.check_rate(row, now=181.0))    # next window

    def test_http_hosted_mode(self):
        store = KeyStore(":memory:")
        key = store.create("carol", rate_limit=1)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, Client(), "admin-secret"))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def post(path, body, headers=None):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        self.assertEqual(post("/tools/call", {"name": "list_sources"})[0], 401)          # no key
        code, out = post("/tools/call", {"name": "list_sources"}, {"X-API-Key": key})
        self.assertEqual(code, 200)
        self.assertIn("result", out)
        self.assertEqual(post("/tools/call", {"name": "list_sources"}, {"X-API-Key": key})[0], 429)  # rate
        self.assertEqual(post("/admin/keys", {"name": "dave"})[0], 401)                  # no admin
        code, out = post("/admin/keys", {"name": "dave"}, {"X-Admin-Token": "admin-secret"})
        self.assertEqual(code, 201)
        self.assertTrue(out["api_key"].startswith("fpdm_"))
        srv.shutdown()


if __name__ == "__main__":
    unittest.main()
