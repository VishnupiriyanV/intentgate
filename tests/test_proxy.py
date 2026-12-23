"""The proxy over real HTTP, with a fake Ollama behind it."""
import http.server
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from examples.proxy import __main__ as proxy  # noqa: E402
from intentgate import egate, ollama  # noqa: E402

TIMER = {"type": "function", "function": {"name": "set_timer", "description": "Start a timer.", "parameters": {
    "type": "object", "properties": {"minutes": {"type": "integer"}}, "required": ["minutes"]}}}


class FakeOllama(http.server.BaseHTTPRequestHandler):
    calls, picks = [], []  # picks: the tool arguments to answer with, one per chat that offers tools

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/embed":
            return self.reply({"embeddings": [[1.0, 0.0]] * len(body["input"])})
        self.calls.append((self.path, body))
        if body.get("tools") and self.picks:
            return self.reply({"message": {"content": "", "tool_calls": [
                {"function": {"name": "set_timer", "arguments": self.picks.pop(0)}}]}})
        self.reply({"message": {"content": "from ollama"}, "done": True})

    def do_GET(self):
        self.reply({"models": []})

    def reply(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class Proxy(unittest.TestCase):
    def setUp(self):
        self.saved = ollama.HOST, egate.route, ollama.DEFAULT_CTX
        egate.route = lambda u, **k: "chat" if u == "hello" else "command"
        self.back = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        ollama.HOST = f"http://127.0.0.1:{self.back.server_port}"
        self.front = proxy.serve(port=0)
        self.front.RequestHandlerClass.log_message = lambda *a: None
        for s in (self.back, self.front):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        FakeOllama.calls.clear()
        FakeOllama.picks.clear()

    def tearDown(self):
        for s in (self.front, self.back):
            s.shutdown()
            s.server_close()
        ollama.HOST, egate.route, ollama.DEFAULT_CTX = self.saved

    def post(self, path, body, raw=False, **headers):
        req = urllib.request.Request(f"http://127.0.0.1:{self.front.server_port}{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **headers})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read().decode()
        return data if raw else json.loads(data)

    def chat(self, *messages, picks=(), **body):
        FakeOllama.picks.extend(picks)
        roles = ("user", "assistant")
        msgs = [m if isinstance(m, dict) else {"role": roles[i % 2], "content": m} for i, m in enumerate(messages)]
        return self.post("/api/chat", {"model": "m", "messages": msgs, "tools": [TIMER], "stream": False, **body})

    def test_ask_then_answer(self):
        r = self.chat("start a timer", picks=[{"minutes": 5}])
        question = r["message"]["content"]
        self.assertEqual(question, "What minutes should I use?")
        self.assertNotIn("tool_calls", r["message"])
        r = self.chat("start a timer", question, "ten", picks=[{"minutes": 10}])
        self.assertEqual(r["message"]["tool_calls"], [{"function": {"name": "set_timer", "arguments": {"minutes": 10}}}])

    def test_never_mind_is_not_an_answer(self):
        question = self.chat("start a timer", picks=[{"minutes": 5}])["message"]["content"]
        r = self.chat("start a timer", question, "never mind")
        self.assertEqual(r["message"]["content"], "from ollama")

    def test_openai_format(self):
        body = {"model": "m", "messages": [{"role": "user", "content": [{"type": "text", "text": "timer for 5 minutes"}]}], "tools": [TIMER]}
        FakeOllama.picks.append({"minutes": 5})
        c = self.post("/v1/chat/completions", body)["choices"][0]
        self.assertEqual((c["finish_reason"], json.loads(c["message"]["tool_calls"][0]["function"]["arguments"])), ("tool_calls", {"minutes": 5}))
        FakeOllama.picks.append({"minutes": 5})
        lines = self.post("/v1/chat/completions", {**body, "stream": True}, raw=True).strip().split("\n\n")
        self.assertEqual(lines[-1], "data: [DONE]")
        self.assertEqual(json.loads(lines[0][6:])["choices"][0]["delta"]["tool_calls"][0]["index"], 0)

    def test_openai_history_is_converted(self):
        call = {"id": "c1", "type": "function", "function": {"name": "set_timer", "arguments": '{"minutes": 5}'}}
        self.chat("timer for 5 minutes", {"role": "assistant", "content": None, "tool_calls": [call]},
                  {"role": "tool", "content": "ok", "tool_call_id": "c1"}, {"role": "user", "content": "and one for 7"}, picks=[{"minutes": 7}])
        sent = FakeOllama.calls[0][1]["messages"]
        self.assertEqual(sent[2]["tool_calls"][0]["function"]["arguments"], {"minutes": 5})

    def test_app_system_prompt_and_context_size_are_kept(self):
        self.chat({"role": "system", "content": "You are Cook."}, {"role": "user", "content": "timer for 5 minutes"},
                  picks=[{"minutes": 5}], options={"num_ctx": 2048})
        sent = FakeOllama.calls[0][1]
        self.assertTrue(sent["messages"][0]["content"].startswith("You are Cook."))
        self.assertEqual(sent["options"]["num_ctx"], 2048)

    def test_passed_on_unchanged(self):
        tool_turn = ["timer for 5 minutes", {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "set_timer", "arguments": {}}}]},
                     {"role": "tool", "content": "ok"}]
        for msgs, extra in ((["hi"], {"tools": []}), (tool_turn, {}), (["x"], {"format": "json"}),
                            ([{"role": "user", "content": "what is this", "images": ["aGk="]}], {})):
            FakeOllama.calls.clear()
            self.assertEqual(self.chat(*msgs, **extra)["message"]["content"], "from ollama")
            self.assertEqual(len(FakeOllama.calls), 1)
            self.assertNotIn("temperature", FakeOllama.calls[0][1].get("options", {}))

    def test_small_talk_gets_no_tools(self):
        self.assertEqual(self.chat("hello")["message"]["content"], "from ollama")
        self.assertNotIn("tools", FakeOllama.calls[0][1])

    def test_layer_failure_passes_the_request_on(self):
        bad = {"type": "function", "function": {"description": "no name"}}
        self.assertEqual(self.chat("start a timer", tools=[bad])["message"]["content"], "from ollama")

    def test_other_endpoints_and_foreign_pages(self):
        url = f"http://127.0.0.1:{self.front.server_port}/api/tags"
        self.assertEqual(json.load(urllib.request.urlopen(url)), {"models": []})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(url, headers={"Host": "evil.example"}))
        self.assertEqual(e.exception.code, 403)
        e.exception.close()


if __name__ == "__main__":
    unittest.main()
