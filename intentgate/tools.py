"""Accept tool definitions in the common formats and turn them into the Ollama/OpenAI shape the layer uses.

    OpenAI / Ollama:      {"type": "function", "function": {"name", "description", "parameters"}}
    bare function:        {"name", "description", "parameters"}
    Anthropic:            {"name", "description", "input_schema"}
    MCP (tools/list):     {"name", "description", "inputSchema"}
"""


def normalize(tool):
    if "function" in tool:
        f = dict(tool["function"])
    else:
        f = {"name": tool.get("name"), "description": tool.get("description", ""),
             "parameters": tool.get("parameters") or tool.get("input_schema") or tool.get("inputSchema")}
    params = dict(f.get("parameters") or {})
    params.setdefault("type", "object")
    params.setdefault("properties", {})
    f["parameters"] = params
    f.setdefault("description", "")
    if not f.get("name"):
        raise ValueError(f"tool has no name: {tool!r}")
    return {"type": "function", "function": f}


def normalize_all(tools):
    out = [normalize(t) for t in tools]
    names = [t["function"]["name"] for t in out]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise ValueError(f"duplicate tool names: {sorted(dup)}")
    return out
