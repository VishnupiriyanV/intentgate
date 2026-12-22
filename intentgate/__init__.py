"""intentgate: a decision layer for small local tool-calling models (Ollama).

Before the model's tool call runs, decide: act, chat, or ask. It asks for details the user never said
instead of guessing them, and picks between look-alike tools using desktop context.

    from intentgate import Layer
    layer = Layer.recommended(tools)            # OpenAI, Ollama, Anthropic or MCP tool definitions
    d = layer.decide("qwen2.5:7b", "turn it down", {"music": "playing"})
    if d["kind"] == "act":   run(d["tool"], d["args"])
    else:                    say(d["text"])     # "ask": a question for the user; "chat": a reply

Needs Ollama with the chat model and nomic-embed-text (OLLAMA_HOST, INTENTGATE_EMBED_MODEL to change).
Standard library only.
"""
from .layer import Layer
from .tools import normalize

__all__ = ["Layer", "normalize"]
__version__ = "0.1.0"
