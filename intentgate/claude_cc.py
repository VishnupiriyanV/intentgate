"""Claude through Claude Code's headless mode (`claude -p`), shaped like an Ollama /api/chat reply.

Used for reference runs: pass a model name like "cc:haiku". There is no native tool calling here:
the tools are listed in the prompt and a JSON schema forces a choice of "call a tool" or "reply".
No temperature or seed control, so results are approximate. Claude Code's own tools, settings,
MCP servers and slash commands are all turned off.
"""
import json
import subprocess

SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["call_tool", "reply"]},
        "tool": {"type": "string", "description": "tool name when action is call_tool, else empty"},
        "arguments_json": {"type": "string", "description": "JSON object of tool arguments, else {}"},
        "reply": {"type": "string", "description": "text shown to the user when action is reply, else empty"},
    },
    "required": ["action", "tool", "arguments_json", "reply"],
    "additionalProperties": False,
}

HOW = ("\n\nYou are answering through a fixed JSON format. To call a tool, set action=call_tool, "
       "tool to its exact name, and arguments_json to its arguments. Otherwise set action=reply "
       "and put your message in reply.")


def chat(model, messages, tools=None, timeout=60, tries=3):
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    convo = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in messages if m["role"] != "system")
    if tools:
        system += "\n\nAvailable tools (JSON schema):\n" + json.dumps([t.get("function", t) for t in tools])
        system += HOW
    else:
        system += "\n\nTools are not available now: always set action=reply."
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
           "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
           "--json-schema", json.dumps(SCHEMA), "--system-prompt", system, convo]
    for i in range(tries):  # an occasional call hangs; a retry answers in seconds
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd="/tmp",
                               stdin=subprocess.DEVNULL)
            break
        except subprocess.TimeoutExpired:
            if i == tries - 1:
                raise
    d = json.loads(p.stdout)
    if d.get("is_error"):
        raise RuntimeError(f"claude -p error: {str(d.get('result'))[:150]}")
    o = d.get("structured_output") or json.loads(d["result"])
    msg = {"role": "assistant", "content": ""}
    if o["action"] == "call_tool" and o["tool"] and tools:
        try:
            args = json.loads(o["arguments_json"] or "{}")
        except ValueError:
            args = {}
        msg["tool_calls"] = [{"function": {"name": o["tool"], "arguments": args}}]
    else:
        msg["content"] = o["reply"]
    return {"message": msg, "cc_cost_usd": d.get("total_cost_usd", 0)}
