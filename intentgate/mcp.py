"""Minimal MCP client over stdio (newline-delimited JSON-RPC 2.0). Standard library only.

Enough for an assistant: initialize, list tools, call a tool.
"""
import json
import os
import subprocess
import threading

PROTOCOL = "2025-06-18"


class MCPError(RuntimeError):
    pass


class Server:
    def __init__(self, command, args=(), env=None, timeout=30):
        full_env = dict(os.environ, **(env or {}))
        self.proc = subprocess.Popen([command, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=full_env, text=True, bufsize=1)
        self.timeout = timeout
        self._id = 0
        self._lock = threading.Lock()
        self.info = self._request("initialize", {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "intentgate", "version": "0.1"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg):
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def _read(self, want_id):
        result = {}

        def reader():
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    result["eof"] = True
                    return
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue  # stray log line on stdout
                if msg.get("id") == want_id and ("result" in msg or "error" in msg):
                    result["msg"] = msg
                    return

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        t.join(self.timeout)
        if "msg" not in result:
            raise MCPError("server closed" if result.get("eof") else "timed out")
        msg = result["msg"]
        if "error" in msg:
            raise MCPError(msg["error"].get("message", str(msg["error"])))
        return msg["result"]

    def _request(self, method, params=None):
        with self._lock:
            self._id += 1
            self._send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
            return self._read(self._id)

    def list_tools(self):
        tools, cursor = [], None
        while True:
            r = self._request("tools/list", {"cursor": cursor} if cursor else {})
            tools += r.get("tools", [])
            cursor = r.get("nextCursor")
            if not cursor:
                return tools

    def call(self, name, arguments):
        r = self._request("tools/call", {"name": name, "arguments": arguments})
        text = "\n".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        if r.get("isError"):
            raise MCPError(text or "tool error")
        return text

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.terminate()
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()


def to_ollama(tool, prefix):
    """MCP tool -> Ollama/OpenAI function schema, name prefixed by server (music_play_now)."""
    return {"type": "function", "function": {
        "name": f"{prefix}_{tool['name']}",
        "description": tool.get("description", ""),
        "parameters": tool.get("inputSchema") or {"type": "object", "properties": {}}}}
