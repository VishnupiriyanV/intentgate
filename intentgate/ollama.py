"""Minimal stdlib client for the Ollama HTTP API."""
import json
import os
import urllib.request

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")


def _post(path, body, timeout=600):
    req = urllib.request.Request(HOST + path, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


DEFAULT_CTX = 8192  # the runtime lowers this to keep a 7B model fully on a 6 GB GPU


def chat(model, messages, tools=None, num_ctx=None, think=None, **options):
    if model.startswith("cc:"):  # Claude via Claude Code headless mode, for reference runs
        from . import claude_cc
        return claude_cc.chat(model[3:], messages, tools)
    body = {"model": model, "messages": messages, "stream": False,
            "options": {"temperature": 0, "seed": 1, "num_ctx": num_ctx or DEFAULT_CTX, **options}}
    if think is not None:  # thinking models (gemma4, qwen3): False answers straight away
        body["think"] = think
    if tools:
        body["tools"] = tools
    return _post("/api/chat", body)


EMBED_MODEL = os.environ.get("INTENTGATE_EMBED_MODEL", "nomic-embed-text")


def embed(texts, model=None):
    return _post("/api/embed", {"model": model or EMBED_MODEL, "input": texts})["embeddings"]


def first_tool_call(resp):
    """Return (name, args) of the first tool call in a chat response, or (None, {})."""
    calls = resp.get("message", {}).get("tool_calls") or []
    if not calls:
        return None, {}
    fn = calls[0]["function"]
    args = fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    return fn["name"], args
