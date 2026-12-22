import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from opendatamcp.core import DataError
from opendatamcp.llm import llm_summarize, provider_from_env


class ByokTest(unittest.TestCase):
    def test_no_key_clear_error_core_unaffected(self):
        self.assertIsNone(provider_from_env({}))
        with self.assertRaises(DataError) as cm:
            llm_summarize(text="hello", env={})
        self.assertIn("OPENROUTER_API_KEY", str(cm.exception))

    def test_openrouter_mock_key_in_header_not_result(self):
        seen = {}

        def opener(url, headers, body):
            seen.update(url=url, headers=headers, body=json.loads(body))
            return json.dumps({"choices": [{"message": {"content": "- summary"}}]}).encode()

        out = llm_summarize(text="long text", env={"OPENROUTER_API_KEY": "sk-test-123"}, opener=opener)
        self.assertEqual(out["provider"], "openrouter")
        self.assertEqual(out["result"], "- summary")
        self.assertEqual(seen["headers"]["Authorization"], "Bearer sk-test-123")
        self.assertNotIn("sk-test-123", json.dumps(out))
        self.assertEqual(seen["body"]["model"], "openrouter/free")

    def test_ollama_cloud_and_local(self):
        p = provider_from_env({"OLLAMA_API_KEY": "k", "OLLAMA_MODEL": "m1"})
        self.assertEqual((p["name"], p["model"]), ("ollama-cloud", "m1"))
        p = provider_from_env({"OLLAMA_HOST": "http://127.0.0.1:11434/"})
        self.assertEqual(p["name"], "ollama-local")
        self.assertIsNone(p["key"])


if __name__ == "__main__":
    unittest.main()
