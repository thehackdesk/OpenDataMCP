"""Optional BYOK LLM layer — bring your OWN free key.

Core public-data tools work with no key at all. This layer only adds an
optional summarize/analyze step using the user's own free key:

  OpenRouter:  OPENROUTER_API_KEY=...   (free models end in ":free")
               OPENROUTER_MODEL=...     (default: openrouter/free)
  Ollama Cloud: OLLAMA_API_KEY=...      (from ollama.com)
               OLLAMA_MODEL=...         (pick a cloud model you have access to)
  Ollama local: OLLAMA_HOST=http://127.0.0.1:11434  (no key needed)

Keys come from the environment only — never committed, never logged,
never sent anywhere except the provider the user configured.
"""
from __future__ import annotations

import json
import os
import urllib.request

from .core import USER_AGENT, DataError

MAX_INPUT = 30_000


def provider_from_env(env=None) -> dict | None:
    env = os.environ if env is None else env
    if env.get("OPENROUTER_API_KEY"):
        return {"name": "openrouter", "url": "https://openrouter.ai/api/v1/chat/completions",
                "key": env["OPENROUTER_API_KEY"],
                "model": env.get("OPENROUTER_MODEL") or "openrouter/free"}
    if env.get("OLLAMA_API_KEY"):
        return {"name": "ollama-cloud", "url": "https://ollama.com/v1/chat/completions",
                "key": env["OLLAMA_API_KEY"],
                "model": env.get("OLLAMA_MODEL") or "gpt-oss:120b-cloud"}
    if env.get("OLLAMA_HOST"):
        return {"name": "ollama-local",
                "url": env["OLLAMA_HOST"].rstrip("/") + "/v1/chat/completions",
                "key": None, "model": env.get("OLLAMA_MODEL") or "llama3.2"}
    return None


def llm_summarize(client=None, text: str = "", instruction: str = "Summarize clearly in bullet points.",
                  env=None, opener=None) -> dict:
    if not text or not text.strip():
        raise DataError("text is required.")
    p = provider_from_env(env)
    if p is None:
        raise DataError(
            "No LLM key configured. Core tools work without one. For this optional "
            "summarize tool, set your own free key: OPENROUTER_API_KEY (openrouter.ai) "
            "or OLLAMA_API_KEY (ollama.com), or OLLAMA_HOST for local Ollama.")
    payload = {"model": p["model"], "messages": [
        {"role": "system", "content": "You summarize/analyze the user's text. Be accurate, invent nothing."},
        {"role": "user", "content": f"{instruction}\n\n---\n{text[:MAX_INPUT]}"}]}
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if p["key"]:
        headers["Authorization"] = f"Bearer {p['key']}"
    try:
        if opener is not None:
            raw = opener(p["url"], headers, json.dumps(payload).encode())
        else:
            req = urllib.request.Request(p["url"], data=json.dumps(payload).encode(), headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
    except Exception as e:
        raise DataError(f"LLM provider ({p['name']}) request failed: {e}. "
                        "Check your key, model name, and free-tier limits.") from e
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
        raise DataError(f"Unexpected LLM response from {p['name']}: {e}") from e
    return {"provider": p["name"], "model": p["model"], "result": content}
