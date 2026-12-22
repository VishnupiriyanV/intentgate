"""Minimal integration: the layer decides, your code runs the tool or speaks the text.

    pip install -e .   (from the repo root)
    ollama pull qwen2.5:7b && ollama pull nomic-embed-text
    python examples/quickstart/run.py
"""
import json
import pathlib

from intentgate import Layer

tools = json.loads((pathlib.Path(__file__).parent / "tools.json").read_text())
layer = Layer.recommended(tools)

TOOLS = {  # your real implementations go here
    "get_weather": lambda city: f"(weather for {city})",
    "set_timer": lambda minutes: f"(timer set for {minutes} min)",
    "music_set_volume": lambda level: f"(volume {level})",
}

for request in ("what's the weather in Paris", "start a timer", "what is the capital of France"):
    d = layer.decide("qwen2.5:7b", request, {})
    if d["kind"] == "act":
        print(request, "->", TOOLS[d["tool"]](**d["args"]))
    else:  # "ask": a question back to the user, "chat": a plain reply
        print(request, "->", d["kind"], ":", d["text"])
