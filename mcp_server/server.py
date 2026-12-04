#!/usr/bin/env python3
"""Torq MCP server: Model Context Protocol (spec 2025-06-18) over stdio, JSON-RPC 2.0, one JSON message per line, stdlib only.

Tools: list_proposals, get_proposal, material_lookup, execution_trace, value_summary, connection_health, and request_scan, which only queues a
scan request. The server never approves, rejects, executes or posts. Logs go to stderr; stdout carries protocol messages only.

Configuration is the agent's own environment (the same variables as the console): LAB_RUNTIME, SAP_BASE_URL, SAP_USER, SAP_PASSWORD, MAXIMO_BASE_URL,
MAXIMO_APIKEY. MRO_MCP_READ_ONLY=1 removes request_scan.

Register it in an MCP client (see README.md, section "Connectors and MCP server"):
  {"mcpServers": {"mro-parts-agent": {"command": "python", "args": ["-I", "<repo>/mcp_server/server.py"], "env": {"LAB_RUNTIME": "<repo>/runtime"}}}}"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SUPPORTED_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "mro-parts-agent", "title": "Torq", "version": "1.0.0"}
INSTRUCTIONS = ("Read-only view of the MRO spare-parts agent (SAP S/4HANA and IBM Maximo): proposals, material lookups, execution traces, value and connector health. "
                "The one write, request_scan, only queues a scan request. This server never approves, rejects or executes anything; those decisions stay with a person in the console.")

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603


def log(*a):
    print(*a, file=sys.stderr, flush=True)


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


class McpServer:
    def __init__(self, toolbox):
        self.toolbox = toolbox
        self.client = "unknown"

    # ---------------------------------------------------------------- one message in, at most one message out
    def handle(self, msg):
        if isinstance(msg, list):  # JSON-RPC batching was removed from MCP in 2025-06-18
            return self._error(None, INVALID_REQUEST, "Batch requests are not supported")
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return self._error(msg.get("id") if isinstance(msg, dict) else None, INVALID_REQUEST, "Not a JSON-RPC 2.0 request")
        rid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
        is_notification = "id" not in msg
        try:
            result = self._dispatch(method, params)
        except RpcError as e:
            return None if is_notification else self._error(rid, e.code, e.message)
        except Exception as e:  # noqa: BLE001
            log(f"internal error in {method}: {type(e).__name__}: {e}")
            return None if is_notification else self._error(rid, INTERNAL_ERROR, "Internal error")
        return None if is_notification else {"jsonrpc": "2.0", "id": rid, "result": result}

    @staticmethod
    def _error(rid, code, message):
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}

    def _dispatch(self, method, params):
        if method == "initialize":
            info = params.get("clientInfo") or {}
            self.client = str(info.get("name") or "unknown")[:60]
            asked = params.get("protocolVersion")
            return {"protocolVersion": asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0], "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}
        if method == "ping":
            return {}
        if method.startswith("notifications/"):
            return None
        if method == "tools/list":
            return {"tools": self.toolbox.definitions()}
        if method == "tools/call":
            return self._call_tool(params)
        raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}")

    def _call_tool(self, params):
        from mcp_server.tools import ToolError
        name, args = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not self.toolbox.has(name):
            raise RpcError(INVALID_PARAMS, f"Unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise RpcError(INVALID_PARAMS, "arguments must be an object")
        try:
            data = self.toolbox.call(name, args, self.client)
        except ToolError as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(data, indent=1, default=str)}], "structuredContent": json.loads(json.dumps(data, default=str)), "isError": False}

    # ---------------------------------------------------------------- stdio loop
    def serve(self, stdin, stdout):
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                reply = self._error(None, PARSE_ERROR, "Parse error")
            else:
                reply = self.handle(msg)
            if reply is not None:
                stdout.write(json.dumps(reply, default=str) + "\n")
                stdout.flush()


def build_server(env=None):
    from agent.orchestrator import Orchestrator
    from connectors.registry import build
    from mcp_server.tools import ToolBox
    env = os.environ if env is None else env
    orch = Orchestrator(allow_real_execute=False)  # this server can never execute; the flag only matters to code it does not call
    return McpServer(ToolBox(orch, build(orch), read_only=str(env.get("MRO_MCP_READ_ONLY", "")).lower() in ("1", "true", "yes")))


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        server = build_server()
    except Exception as e:  # noqa: BLE001
        log(f"mro-parts-agent MCP server could not start: {type(e).__name__}: {e}")
        return 1
    log("mro-parts-agent MCP server ready on stdio")
    server.serve(sys.stdin, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
