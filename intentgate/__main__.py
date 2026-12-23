"""Command line: try the layer on your own tools without writing code.

    intentgate --tools tools.json "what's the weather in Paris"
    intentgate --tools tools.json --context '{"music": "playing"}' "turn it down"
    echo "turn it down" | intentgate --tools tools.json          # one request per line, JSON out per line

tools.json: a list of tool definitions (OpenAI, Ollama, Anthropic or MCP format), or an MCP tools/list
result ({"tools": [...]}). Prints the decision as JSON: {"kind": "act"|"ask"|"chat", ...}.
"""
import argparse
import json
import sys

from . import ollama
from .layer import Layer


def main(argv=None):
    p = argparse.ArgumentParser(prog="intentgate", description="act / ask / chat decision for a tool call")
    p.add_argument("utterance", nargs="?", help="the user's request (omit to read one per line from stdin)")
    p.add_argument("--tools", required=True, help="JSON file with the tool definitions")
    p.add_argument("--model", default="qwen2.5:7b", help="Ollama chat model (default qwen2.5:7b)")
    p.add_argument("--context", default="{}", help='desktop state as JSON, e.g. {"music": "playing"}')
    p.add_argument("--fit-check", action="store_true", help="decline when the picked tool does another task")
    p.add_argument("--host", help="Ollama URL (default $OLLAMA_HOST or http://localhost:11434)")
    a = p.parse_args(argv)
    if a.host:
        ollama.HOST = a.host.rstrip("/")
    with open(a.tools) as f:
        tools = json.load(f)
    if isinstance(tools, dict):
        tools = tools.get("tools", [tools])
    ctx = json.loads(a.context)
    try:
        run(Layer.recommended(tools, fit_check=a.fit_check), a, ctx)
    except ollama.OllamaError as e:
        sys.exit(f"intentgate: {e}")


def run(layer, a, ctx):
    lines = [a.utterance] if a.utterance else (line.strip() for line in sys.stdin)
    for u in lines:
        if u:
            print(json.dumps(layer.decide(a.model, u, ctx), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
