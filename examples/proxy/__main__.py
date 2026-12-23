"""An Ollama-compatible proxy: point an app at it instead of Ollama and its tool calls go through intentgate.

    python3 -m examples.proxy                     # listens on http://127.0.0.1:11435, talks to $OLLAMA_HOST
    python3 -m examples.proxy --never-ask lang,page --fit-check

Then set the app's Ollama URL to http://127.0.0.1:11435 (or its OpenAI base URL to http://127.0.0.1:11435/v1).

Only a chat request that has tools and ends with a user message is decided here (/api/chat and
/v1/chat/completions). Everything else is passed to Ollama unchanged: other endpoints, chats without tools,
turns where the model reads a tool's result, images, forced output formats. If the layer fails, the original
request is passed on too, so the app never does worse than without the proxy.
Decided replies are complete, not word by word: a streaming app gets them as one piece.
"""
import argparse
import collections
import hashlib
import http.server
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from intentgate import Layer, egate, ollama

CANCEL = re.compile(r"^\W*(never ?mind|cancel|forget it|stop|no(pe)?|nothing)\b", re.I)
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def text_of(content):
    """message content as plain text; None if it holds something other than text (an image)"""
    if content is None or isinstance(content, str):
        return content or ""
    if all(isinstance(p, dict) and p.get("type") == "text" for p in content):
        return "\n".join(p.get("text", "") for p in content)
    return None


def to_ollama_message(m):
    """an OpenAI or Ollama message as an Ollama one (OpenAI sends tool arguments as a JSON string)"""
    out = {"role": "system" if m["role"] == "developer" else m["role"], "content": text_of(m.get("content"))}
    if m.get("tool_calls"):
        out["tool_calls"] = []
        for c in m["tool_calls"]:
            a = c["function"].get("arguments") or {}
            out["tool_calls"].append({"function": {"name": c["function"]["name"],
                                                   "arguments": json.loads(a) if isinstance(a, str) else a}})
    if m.get("tool_name"):
        out["tool_name"] = m["tool_name"]
    return out


class Decider:
    """Turns a chat request into a layer decision, or None to pass the request on to Ollama."""

    def __init__(self, fit_check=False, never_ask=()):
        self.options = {"fit_check": fit_check, "never_ask": set(never_ask)}
        self.layers = collections.OrderedDict()  # tools and system prompt -> Layer (building one embeds the tools)
        self.asked = collections.OrderedDict()   # our open questions, to recognise the user's answer
        self.lock = threading.Lock()             # one at a time: num_ctx is a module setting, and so is the GPU

    @staticmethod
    def _remember(store, key, value, limit):
        store[key] = value
        store.move_to_end(key)
        while len(store) > limit:
            store.popitem(last=False)

    def _layer(self, tools, system):
        key = hashlib.sha256(json.dumps([tools, system], sort_keys=True).encode()).hexdigest()
        if key not in self.layers:
            # the chat gate is applied in decide(), so that small talk is answered by the app's own request
            self._remember(self.layers, key, Layer.recommended(tools, system=system or None, use_gate=False, **self.options), 16)
        return key, self.layers[key]

    def decide(self, body):
        tools, messages = body.get("tools"), body.get("messages") or []
        if (not tools or not messages or messages[-1].get("role") != "user" or messages[-1].get("images")
                or body.get("format") or body.get("response_format")
                or body.get("tool_choice") not in (None, "auto")
                or any(text_of(m.get("content")) is None for m in messages)):
            return None
        messages = [to_ollama_message(m) for m in messages]
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = [m for m in messages if m["role"] != "system"]
        history, utterance = turns[:-1], turns[-1]["content"].strip()
        if not utterance:
            return None
        with self.lock:
            ollama.DEFAULT_CTX = (body.get("options") or {}).get("num_ctx")  # as the app's other requests, or the model reloads
            key, layer = self._layer(tools, system)
            if not history and egate.route(utterance, tools=layer.tools) == "chat":
                return {"kind": "small talk"}
            # A short reply to a question we asked fills in that detail. Anything else is a new request.
            question = self.asked.get((key, self._thread(history)))
            if question and len(utterance.split()) <= 5 and not CANCEL.match(utterance):
                d = layer.answer(body["model"], question, utterance)
            else:
                d = layer.decide(body["model"], utterance, history=history)
            if d["kind"] == "ask":
                after = turns + [{"role": "assistant", "content": d["text"]}]
                self._remember(self.asked, (key, self._thread(after)), d, 256)
            return d

    @staticmethod
    def _thread(turns):
        return hashlib.sha256(json.dumps([(m["role"], m["content"].strip()) for m in turns]).encode()).hexdigest()


def ollama_reply(model, d):
    message = {"role": "assistant", "content": d.get("text", "")}
    if d["kind"] == "act":
        message = {"role": "assistant", "content": "",
                   "tool_calls": [{"function": {"name": d["tool"], "arguments": d["args"]}}]}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return {"model": model, "created_at": now, "message": message, "done": True, "done_reason": "stop",
            "total_duration": 0, "load_duration": 0, "prompt_eval_count": 0, "prompt_eval_duration": 0,
            "eval_count": 0, "eval_duration": 0}


def openai_reply(model, d, stream):
    message, finish = {"role": "assistant", "content": d.get("text", "")}, "stop"
    stamp = f"{time.time_ns():x}"
    if d["kind"] == "act":
        call = {"id": f"call_{stamp}", "type": "function",
                "function": {"name": d["tool"], "arguments": json.dumps(d["args"], ensure_ascii=False)}}
        message, finish = {"role": "assistant", "content": None, "tool_calls": [{"index": 0, **call} if stream else call]}, "tool_calls"
    base = {"id": f"chatcmpl-{stamp}", "created": int(time.time()), "model": model}
    if not stream:
        return {**base, "object": "chat.completion", "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
    chunk = {**base, "object": "chat.completion.chunk"}
    return [{**chunk, "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
            {**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}]


class Handler(http.server.BaseHTTPRequestHandler):
    decider = None

    def do_POST(self):
        if not self._local_host():
            return
        try:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        except ValueError:
            return self._json(400, {"error": "bad Content-Length"})
        path = self.path.split("?")[0].rstrip("/")
        if path not in ("/api/chat", "/v1/chat/completions") or not self._local_origin():
            return self._forward(raw)
        try:
            body = json.loads(raw)
            t0, d = time.time(), self.decider.decide(body)
        except Exception as e:  # noqa: BLE001 - never do worse than plain Ollama
            self.log_message("layer failed, passing the request on: %s: %s", type(e).__name__, e)
            return self._forward(raw)
        if d is None:
            return self._forward(raw)
        if d["kind"] == "small talk":  # same request, but the model gets no tool to misuse
            body.pop("tools")
            body.pop("tool_choice", None)
            self.log_message("small talk, no tools offered")
            return self._forward(json.dumps(body).encode())
        self.log_message("%s %s %s (%.1fs)", d["kind"], d.get("tool", ""), d.get("via", ""), time.time() - t0)
        model = body.get("model", "")
        if path == "/api/chat":  # one line that is also the last one: valid with and without streaming
            data = json.dumps(ollama_reply(model, d), ensure_ascii=False) + "\n"
            return self._send(200, "application/x-ndjson" if body.get("stream", True) else "application/json", data.encode())
        reply = openai_reply(model, d, bool(body.get("stream")))
        if not body.get("stream"):
            return self._json(200, reply)
        data = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in reply) + "data: [DONE]\n\n"
        self._send(200, "text/event-stream", data.encode())

    def _other(self):
        if self._local_host():
            self._forward(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None)

    do_GET = do_HEAD = do_DELETE = do_PUT = do_OPTIONS = _other

    # Ollama refuses web pages from other sites by checking Host and Origin. Forwarding would hide the Host from
    # it, so that check is repeated here; the Origin is passed on for Ollama to judge.
    def _local_host(self):
        if self.server.server_address[0] not in LOOPBACK:
            return True  # opened to the network on purpose with --listen
        host = urllib.parse.urlsplit("//" + (self.headers.get("Host") or "localhost")).hostname
        if host in LOOPBACK:
            return True
        self._json(403, {"error": "unexpected Host header"})
        return False

    def _local_origin(self):
        origin = self.headers.get("Origin")
        return not origin or urllib.parse.urlsplit(origin).hostname in LOOPBACK

    def _forward(self, raw):
        skip = {"host", "content-length", "connection", "accept-encoding", "transfer-encoding"}
        headers = {k: v for k, v in self.headers.items() if k.lower() not in skip}
        req = urllib.request.Request(ollama.HOST.rstrip("/") + self.path, raw, headers, method=self.command)
        try:
            r = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            r = e  # an error reply is passed on like any other
        except OSError as e:
            return self._json(502, {"error": f"cannot reach Ollama at {ollama.HOST}: {e}"})
        with r:
            self.send_response(r.status)
            for k, v in r.headers.items():
                if k.lower() not in ("connection", "transfer-encoding", "date", "server"):
                    self.send_header(k, v)
            self.end_headers()
            while chunk := r.read1(65536):  # as it arrives, so streaming still streams
                self.wfile.write(chunk)
                self.wfile.flush()

    def _json(self, status, obj):
        self._send(status, "application/json", json.dumps(obj, ensure_ascii=False).encode())

    def _send(self, status, kind, data):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        if self.headers.get("Origin") and self._local_origin():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
        self.end_headers()
        self.wfile.write(data)

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            pass  # the app hung up (a stopped reply)


def serve(listen="127.0.0.1", port=11435, **options):
    decider = Decider(**options)
    handler = type("ProxyHandler", (Handler,), {"decider": decider})
    return http.server.ThreadingHTTPServer((listen, port), handler)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python3 -m examples.proxy", description="Ollama-compatible proxy with the intentgate layer")
    p.add_argument("--port", type=int, default=11435)
    p.add_argument("--listen", default="127.0.0.1", help="address to listen on (default: this computer only)")
    p.add_argument("--ollama", help="Ollama URL (default $OLLAMA_HOST or http://localhost:11434)")
    p.add_argument("--fit-check", action="store_true", help="decline when the picked tool does another task")
    p.add_argument("--never-ask", default="", help="comma-separated fields the user should not be asked about")
    a = p.parse_args(argv)
    if a.ollama:
        ollama.HOST = a.ollama.rstrip("/")
    server = serve(a.listen, a.port, fit_check=a.fit_check, never_ask=[f for f in a.never_ask.split(",") if f])
    print(f"intentgate proxy on http://{a.listen}:{server.server_port} -> {ollama.HOST}", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
