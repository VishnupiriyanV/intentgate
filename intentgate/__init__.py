"""intentgate: a decision layer for local voice assistants.

Before a small local model calls a tool, decide: act, chat, or ask; pick between look-alike tools
using desktop context; ask for details the user never said instead of guessing them.

    from intentgate import Layer
    layer = Layer(tools, scopes=..., requires=..., ask_for=..., use_checks=True)
    decision = layer.decide("qwen2.5:7b", "turn it down", {"music": "playing"})
    # {"kind": "act", "tool": "music_set_volume", "args": {...}}  |  {"kind": "ask", "text": ...}  |  {"kind": "chat", ...}

Talks to Ollama over HTTP. Standard library only.
"""
from .layer import Layer

__all__ = ["Layer"]
