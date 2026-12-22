"""CLI: opendata <tool> [key=value ...]
Hosted mode: opendata serve [--host H] [--port P] [--db PATH]
Free keys:   opendata keys create <name> [--rate N] [--db PATH]
             opendata keys list [--db PATH]
             opendata keys revoke <id> [--db PATH]
Local tool calls never need a key.
"""
from __future__ import annotations

import json
import sys

from .core import TOOLS, DataError, call_tool


def _opt(argv, name, default):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else default


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "serve":
        from .http_server import serve
        serve(_opt(argv, "--host", "127.0.0.1"), int(_opt(argv, "--port", "8765")),
              _opt(argv, "--db", "opendatamcp-keys.db"))
        return 0
    if argv and argv[0] == "keys":
        from .keys import KeyStore
        store = KeyStore(_opt(argv, "--db", "opendatamcp-keys.db"))
        if len(argv) > 2 and argv[1] == "create":
            key = store.create(argv[2], int(_opt(argv, "--rate", "60")))
            print(f"API key for {argv[2]!r} (shown once, store it safely):\n{key}")
            return 0
        if len(argv) > 1 and argv[1] == "list":
            print(json.dumps(store.list(), indent=2))
            return 0
        if len(argv) > 2 and argv[1] == "revoke":
            print("Revoked." if store.revoke(int(argv[2])) else "No active key with that id.")
            return 0
        print("Usage: keys create <name> [--rate N] | keys list | keys revoke <id>", file=sys.stderr)
        return 2
    if not argv or argv[0] in ("-h", "--help", "list"):
        print("Usage: opendata <tool> [key=value ...]\n"
              "       opendata serve | keys create/list/revoke\nTools:")
        for name, (_f, desc, params) in sorted(TOOLS.items()):
            print(f"  {name:<20} {desc}  params: {', '.join(params) or '-'}")
        return 0
    args = {}
    for a in argv[1:]:
        if "=" not in a:
            print(f"Bad argument {a!r}; use key=value", file=sys.stderr)
            return 2
        k, v = a.split("=", 1)
        # Coerce only where the tool schema says integer, so a numeric
        # string title (e.g. title=2026) stays a string.
        params = TOOLS.get(argv[0], (None, None, {}))[2]
        args[k] = int(v) if params.get(k) == "integer" and v.lstrip("-").isdigit() else v
    try:
        print(json.dumps(call_tool(argv[0], args), ensure_ascii=False, indent=2))
        return 0
    except (DataError, TypeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
