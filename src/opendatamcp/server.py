"""Minimal MCP server over stdio (JSON-RPC 2.0), stdlib only.

Implements initialize, ping, tools/list, tools/call.
"""
from __future__ import annotations

import json
import sys

from .core import TOOLS, Client, DataError, call_tool

PROTOCOL = "2024-11-05"


def tool_defs() -> list:
    out = []
    for name, (_fn, desc, params) in sorted(TOOLS.items()):
        required = [k for k in params if k not in ("limit", "lang", "instruction")]
        out.append({
            "name": name,
            "description": desc + " (free public source, no API key required)",
            "inputSchema": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in params.items()},
                "required": required,
            },
            "annotations": {"readOnlyHint": True, "destructiveHint": False,
                            "idempotentHint": True, "openWorldHint": True},
        })
    return out


def handle(msg: dict, client: Client) -> dict | None:
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notification
        return None
    try:
        if method == "initialize":
            result = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                      "serverInfo": {"name": "OpenDataMCP", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tool_defs()}
        elif method == "tools/call":
            p = msg.get("params") or {}
            try:
                data = call_tool(p.get("name", ""), p.get("arguments") or {}, client)
                result = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=2)}],
                          "isError": False}
            except (DataError, TypeError) as e:
                result = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        else:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32601, "message": f"Method not found: {method}"}}
    except Exception as e:  # never crash the transport
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    client = Client()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(msg, dict):
            continue
        resp = handle(msg, client)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
