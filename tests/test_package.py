"""Packaging-level checks that need no Ollama: tool formats are normalized, bad input is refused."""
import sys
sys.path.insert(0, ".")
from intentgate.tools import normalize, normalize_all

PARAMS = {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}
FORMS = [
    {"type": "function", "function": {"name": "weather", "description": "Get weather", "parameters": PARAMS}},
    {"name": "weather", "description": "Get weather", "parameters": PARAMS},
    {"name": "weather", "description": "Get weather", "input_schema": PARAMS},   # Anthropic
    {"name": "weather", "description": "Get weather", "inputSchema": PARAMS},    # MCP
]
for t in FORMS:
    n = normalize(t)
    assert n["type"] == "function" and n["function"]["name"] == "weather", n
    assert n["function"]["parameters"]["required"] == ["city"], n

bare = normalize({"name": "ping"})
assert bare["function"]["parameters"] == {"type": "object", "properties": {}} and bare["function"]["description"] == ""

for bad in ([{"description": "no name"}], [FORMS[0], FORMS[1]]):
    try:
        normalize_all(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"accepted {bad}")

print("OK")
