"""The runtime: MCP servers + built-in desktop tools + real desktop context + the decision layer,
with follow-up turns ("start a timer" -> "For how long?" -> "five minutes").

Config (JSON, see DEFAULT_CONFIG). Tool names are prefixed by their server key (music_play_now),
built-ins keep their own names. scopes/requires/ask_for use the prefixed names.
"""
import json
import os
import re
import sys
import time

from intentgate import egate, missing, ollama, resolve
from intentgate.layer import ACT_SYSTEM, Layer

from . import builtin, desktop
from .mcp import MCPError, Server, to_ollama

CONFIG_PATH = os.path.expanduser("~/.config/intentgate/config.json")

MUSIC_REQUIRES = ["now_playing", "playback", "seek", "set_volume", "set_repeat", "set_shuffle", "like",
                  "queue_list", "queue_move", "queue_remove", "queue_clear", "start_radio"]

DEFAULT_CONFIG = {
    "model": "qwen2.5:7b",
    "num_ctx": 4096,
    "builtin": True,
    "confirm": ["music_queue_clear", "close_window", "lock_screen", "toggle_wifi"],
    "servers": {
        "music": {
            "command": os.path.expanduser("~/.local/opt/echo-music/echo-music"), "args": ["--mcp"],
            "source": "music",              # every tool of this server acts on the "music" source
            "status_tool": "now_playing",   # read to know if music is playing/paused
            "requires": MUSIC_REQUIRES,     # tools that need the music app running
            "ask_for": {"search": {"query": "Which song?"},
                        "queue_remove": {"index": "Which song in the queue?"},
                        "queue_move": {"index": "Which song should I move?", "to": "Where to?"}},
        },
        "recordings": {
            "command": os.path.expanduser("~/Projects/whensaid/.venv/bin/whensaid"), "args": ["serve"],
            "ask_for": {"search": {"query": "What should I look for in your recordings?"}},
        },
    },
}

CANCEL = re.compile(r"^(never ?mind|cancel|forget it|stop|no(pe)?|nothing)\b", re.I)
YES = re.compile(r"^(yes|yeah|yep|sure|ok(ay)?|do it|go ahead|confirm)\b", re.I)
SOURCE_WORDS = {"music": ["music", "song", "echo"], "browser_video": ["video", "browser", "youtube", "firefox"],
                "on_call": ["call"]}
PENDING_TTL = 60


def load_config(path=None):
    path = path or CONFIG_PATH
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return DEFAULT_CONFIG


class Assistant:
    def __init__(self, config, log=print):
        self.config, self.log = config, log
        self.model = config.get("model", DEFAULT_CONFIG["model"])
        ollama.DEFAULT_CTX = config.get("num_ctx", 4096)  # 8192 spills a 7B model onto the CPU on a 6 GB GPU
        self.servers, self.route = {}, {}  # route: tool name -> ("builtin", name) | (server key, mcp name)
        tools, scopes, requires, ask_for = [], {}, {}, {}
        if config.get("builtin", True):
            tools += builtin.TOOLS
            self.route.update({t["function"]["name"]: ("builtin", t["function"]["name"]) for t in builtin.TOOLS})
            scopes.update(builtin.SCOPES)
            requires.update(builtin.REQUIRES)
            ask_for.update(builtin.ASK_FOR)
        for key, sc in config.get("servers", {}).items():
            try:
                srv = Server(sc["command"], sc.get("args", []), sc.get("env"), timeout=sc.get("timeout", 30))
                mtools = srv.list_tools()
            except (OSError, MCPError) as e:
                log(f"[intentgate] skipping server {key}: {e}")
                continue
            self.servers[key] = srv
            for t in mtools:
                ot = to_ollama(t, key)
                name = ot["function"]["name"]
                tools.append(ot)
                self.route[name] = (key, t["name"])
                if sc.get("source"):
                    scopes[name] = {sc["source"]}
                if t["name"] in sc.get("requires", []):
                    requires[name] = {sc["source"]} if sc.get("source") else set()
            for tname, fields in sc.get("ask_for", {}).items():
                ask_for[f"{key}_{tname}"] = fields
            log(f"[intentgate] {key}: {len(mtools)} tools")
        self.tools = tools
        self.by_name = {t["function"]["name"]: t for t in tools}
        self.layer = Layer(tools, scopes=scopes, namespace=self._namespace, requires=requires,
                           use_checks=True, ask_for=ask_for, defaults_retry=True)
        self.pending = None  # {"utterance", "decision", "at"}

    def _namespace(self, name):
        return self.route.get(name, ("builtin",))[0]

    # --- context ---------------------------------------------------------
    def context(self):
        status = None
        for key, sc in self.config.get("servers", {}).items():
            if sc.get("status_tool") and sc.get("source") == "music" and key in self.servers:
                srv, tool = self.servers[key], sc["status_tool"]
                status = lambda srv=srv, tool=tool: srv.call(tool, {})  # noqa: E731
        return desktop.snapshot(music_status=status)

    # --- one turn ----------------------------------------------------------
    def handle(self, utterance, execute=False, ctx=None):
        """Returns {"say": text, "decision": {...}, "ctx": {...}, "ran": bool}."""
        utterance = utterance.strip()
        ctx = self.context() if ctx is None else ctx
        p = self.pending if self.pending and time.time() - self.pending["at"] < PENDING_TTL else None
        self.pending = None
        if p:
            if CANCEL.match(utterance):
                return self._reply("Okay.", {"kind": "chat", "text": "Okay."}, ctx)
            d = self._follow_up(p, utterance, ctx)
            if d is not None:
                return self._finish(d, p["utterance"], ctx, execute)
        d = self.layer.decide(self.model, utterance, ctx)
        return self._finish(d, utterance, ctx, execute)

    def _follow_up(self, p, answer, ctx):
        """Return a decision built from the pending one, or None to treat the answer as a new request."""
        d = p["decision"]
        if d.get("kind") == "confirm":
            if YES.match(answer):
                return dict(d["act"], confirmed=True)
            if re.match(r"^(no|nope|don'?t)\b", answer, re.I) or len(answer.split()) > 5:
                return {"kind": "chat", "text": "Okay, I won't."}
            # neither yes nor no: a correction ("close it?" -> "the wifi"), so re-read the request with it
            pron = next((w for w in re.findall(r"[a-z]+", p["utterance"].lower()) if w in missing.PRONOUNS), None)
            d = {"pronoun": pron} if pron else {}
        if d.get("options"):  # "Do you mean the music or the video?"
            words = set(re.findall(r"[a-z]+", answer.lower()))
            for src, tool in d["options"].items():
                if words & set(SOURCE_WORDS.get(src, [src])):
                    args = resolve.refill_args(self.model, p["utterance"], self.by_name[tool], ACT_SYSTEM)
                    return {"kind": "act", "tool": tool, "args": args, "via": f"answer: {src}"}
        if len(answer.split()) <= 5:  # a short answer fills in the question; a long one is a new request
            if d.get("pronoun"):  # "shut it off" + "the wifi" -> "shut the wifi off"
                combined = re.sub(rf"\b{d['pronoun']}\b", answer.strip().rstrip(".?!"), p["utterance"], count=1)
            else:
                combined = f"{p['utterance']}, {answer}"
            d2 = self.layer.decide(self.model, combined, ctx)
            d2["utterance"] = combined
            return d2
        return None

    def _finish(self, d, utterance, ctx, execute):
        utterance = d.pop("utterance", utterance)
        if d["kind"] == "ask":
            self.pending = {"utterance": utterance, "decision": d, "at": time.time()}
            return self._reply(d["text"], d, ctx)
        if d["kind"] != "act":
            return self._reply(d.get("text", ""), d, ctx)
        if d["tool"] in self.config.get("confirm", []) and not d.get("confirmed"):
            q = {"kind": "confirm", "act": d, "text": f"Sure you want me to run {d['tool'].replace('_', ' ')}?"}
            self.pending = {"utterance": utterance, "decision": q, "at": time.time()}
            return self._reply(q["text"], q, ctx)
        if not execute:
            return self._reply(f"(dry run) {d['tool']} {json.dumps(d.get('args', {}))}", d, ctx)
        try:
            out = self.call(d["tool"], d.get("args", {}))
        except (builtin.ToolError, MCPError, OSError) as e:
            return self._reply(f"That didn't work: {e}", d, ctx)
        return self._reply(out or "Done.", d, ctx, ran=True)

    def call(self, tool, args):
        where, name = self.route[tool]
        if where == "builtin":
            return builtin.run(name, args)
        return self.servers[where].call(name, args)

    @staticmethod
    def _reply(say, d, ctx, ran=False):
        return {"say": say, "decision": d, "ctx": ctx, "ran": ran}

    def warm(self):
        """Load the embedding gate and the model so the first real turn is fast."""
        egate.route("hello")
        self.layer.decide(self.model, "what's the battery", {})

    def close(self):
        for s in self.servers.values():
            s.close()


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python3 -m examples.demo", description="Decision layer for a local voice assistant.")
    ap.add_argument("-c", "--command", help="handle one utterance and exit (otherwise read lines from stdin)")
    ap.add_argument("--config", help=f"config JSON (default {CONFIG_PATH}, or built-in defaults)")
    ap.add_argument("--model", help="Ollama model, e.g. qwen2.5:7b")
    ap.add_argument("--execute", action="store_true", help="really run tools (default: dry run, print the decision)")
    ap.add_argument("--no-servers", action="store_true", help="built-in desktop tools only")
    ap.add_argument("--json", action="store_true", help="print one JSON object per turn")
    ap.add_argument("--write-config", action="store_true", help=f"write the default config to {CONFIG_PATH}")
    a = ap.parse_args(argv)
    if a.write_config:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        if os.path.exists(CONFIG_PATH):
            sys.exit(f"{CONFIG_PATH} already exists")
        with open(CONFIG_PATH, "w") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        print(f"wrote {CONFIG_PATH}")
        return
    cfg = dict(load_config(a.config))
    if a.model:
        cfg["model"] = a.model
    if a.no_servers:
        cfg["servers"] = {}
    log = (lambda *x: print(*x, file=sys.stderr))
    bot = Assistant(cfg, log=log)
    try:
        lines = [a.command] if a.command else (l for l in sys.stdin)
        interactive = not a.command and sys.stdin.isatty()
        if interactive:
            log(f"[intentgate] {len(bot.tools)} tools, model {bot.model}, "
                f"{'EXECUTING tools' if a.execute else 'dry run'}. Ctrl-D to quit.")
        for line in lines:
            if not line.strip():
                continue
            t0 = time.time()
            r = bot.handle(line, execute=a.execute)
            if a.json:
                print(json.dumps({"say": r["say"], "decision": r["decision"], "ctx": r["ctx"],
                                  "ran": r["ran"], "seconds": round(time.time() - t0, 2)}), flush=True)
            else:
                print(f"{r['say']}   [{r['decision']['kind']}, {time.time() - t0:.1f}s]", flush=True)
    finally:
        bot.close()
