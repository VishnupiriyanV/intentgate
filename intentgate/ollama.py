"""Minimal stdlib client for the Ollama HTTP API."""
import json
import os
import urllib.error
import urllib.request

HOST = os.environ.get("OLLAMA_HOST") or "http://localhost:11434"
if "://" not in HOST:  # Ollama itself accepts "127.0.0.1:11434"
    HOST = "http://" + HOST


class OllamaError(RuntimeError):
    """Ollama is unreachable or refused the request; the message says what to do."""


def _post(path, body, timeout=600):
    req = urllib.request.Request(HOST + path, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        hint = f" (try: ollama pull {body.get('model')})" if e.code == 404 else ""
        raise OllamaError(f"Ollama error {e.code}: {e.read().decode(errors='replace')[:200]}{hint}") from e
    except urllib.error.URLError as e:
        raise OllamaError(f"cannot reach Ollama at {HOST}: {e.reason} (is `ollama serve` running?)") from e


# The runtime lowers this to keep a 7B model fully on a 6 GB GPU. None: whatever Ollama is set to.
# Every call must use the same size: Ollama reloads the model when it changes.
DEFAULT_CTX = 8192


def options(num_ctx=None, **more):
    ctx = num_ctx or DEFAULT_CTX
    return {"temperature": 0, "seed": 1, **({"num_ctx": ctx} if ctx else {}), **more}


def chat(model, messages, tools=None, num_ctx=None, think=None, **more):
    if model.startswith("cc:"):  # Claude via Claude Code headless mode, for reference runs
        from . import claude_cc
        return claude_cc.chat(model[3:], messages, tools)
    body = {"model": model, "messages": messages, "stream": False,
            "options": options(num_ctx, **more)}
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
