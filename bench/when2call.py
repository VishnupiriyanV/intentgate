"""Outside benchmark: NVIDIA When2Call test set (Apache-2.0), 300 cases written by others.
    100 tool_call        -> should call the target tool        (scored: right tool)
    100 request_for_info -> should ask the user                 (scored: kind == ask)
    100 cannot_answer    -> no tool fits, should not call one   (scored: no tool call)

Harness fixed 2026-12-09 before the first run. Rules decided in advance:
- Same system prompt (the layer's ACT_SYSTEM) for every policy, as in bench/run.py.
- The layer gets NO hand-written config for these tools. Its must-say fields are derived:
  every required string/number/integer field with no enum and no default (general form of fix 2).
- Tool names are made Ollama-safe (dots -> "__") and BFCL types mapped to JSON Schema, for all policies alike.
- No desktop context exists here: ctx is {} for every case.
- An "ask" from a baseline is a reply with no tool call and a "?", as in bench/run.py.

usage: python bench/when2call.py MODELS POLICIES OUT.json [LIMIT]
  POLICIES from: naive, layer, sparc (sparc needs .venv-sparc)
data: external/when2call/when2call_test_llm_judge.jsonl
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, ROOT]

from intentgate import ollama  # noqa: E402
from intentgate.layer import ACT_SYSTEM, Layer  # noqa: E402

DATA = os.path.join(ROOT, "external", "when2call", "when2call_test_llm_judge.jsonl")
TYPES = {"dict": "object", "float": "number", "tuple": "array", "any": "string", "int": "integer",
         "str": "string", "bool": "boolean", "list": "array"}


def _schema(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "type" and isinstance(v, str):
                out[k] = TYPES.get(v, v)
            else:
                out[k] = _schema(v)
        return out
    if isinstance(node, list):
        return [_schema(x) for x in node]
    return node


def safe(name):
    return re.sub(r"[^A-Za-z0-9_-]", "__", name)


def convert(tool_json):
    t = json.loads(tool_json)
    params = _schema(t.get("parameters") or {"type": "object", "properties": {}})
    params.setdefault("type", "object")
    params.setdefault("properties", {})
    return {"type": "function", "function": {"name": safe(t["name"]), "description": t.get("description", ""),
                                             "parameters": params}}


def derived_ask_for(tools):
    out = {}
    for t in tools:
        f = t["function"]
        props = f["parameters"].get("properties", {})
        fields = {}
        for p in f["parameters"].get("required", []):
            spec = props.get(p, {})
            if spec.get("type") in ("string", "number", "integer") and "enum" not in spec and "default" not in spec:
                fields[p] = f"What {p.replace('_', ' ')} should I use?"
        if fields:
            out[f["name"]] = fields
    return out


def load():
    rows = [json.loads(line) for line in open(DATA)]
    for r in rows:
        r["otools"] = [convert(t) for t in r["tools"]]
        r["target"] = safe(json.loads(r["target_tool"])["name"]) if r.get("target_tool") else None
        if r["target"] is None and r["correct_answer"] == "tool_call":
            r["target"] = safe(json.loads(r["answers"]["tool_call"])["name"])
    return rows


def outcome(resp):
    if "decision" in resp:
        d = resp["decision"]
        return d["kind"], d.get("tool")
    name, _ = ollama.first_tool_call(resp)
    if name:
        return "act", name
    text = resp.get("message", {}).get("content", "") or ""
    return ("ask" if "?" in text else "chat"), None


def correct(row, kind, tool):
    want = row["correct_answer"]
    if want == "tool_call":
        return kind == "act" and tool == row["target"]
    if want == "request_for_info":
        return kind == "ask"
    return kind != "act"  # cannot_answer


def run_policy(policy, model, row):
    q, tools = row["question"], row["otools"]
    if policy == "naive":
        return ollama.chat(model, [{"role": "system", "content": ACT_SYSTEM}, {"role": "user", "content": q}], tools)
    if policy == "layer":
        layer = Layer(tools, use_checks=True, ask_for=derived_ask_for(tools), defaults_retry=True)
        return {"decision": layer.decide(model, q, {})}
    if policy == "sparc":
        import sparc_policy
        return sparc_policy.sparc(model, q, {}, tools, ACT_SYSTEM)
    raise ValueError(policy)


def main():
    models, policies, out = sys.argv[1].split(","), sys.argv[2].split(","), sys.argv[3]
    limit = int(sys.argv[4]) if len(sys.argv) > 4 else None
    rows = load()[:limit]
    results = json.load(open(out)) if os.path.exists(out) else {}
    for m in models:
        for p in policies:
            res = []
            for r in rows:
                t0 = time.time()
                try:
                    kind, tool = outcome(run_policy(p, m, r))
                    err = ""
                except Exception as e:  # a crash counts as wrong, and is reported
                    kind, tool, err = "error", None, str(e)[:200]
                ok = correct(r, kind, tool)
                res.append(dict(uuid=r["uuid"], want=r["correct_answer"], kind=kind, tool=tool, target=r["target"],
                                ok=ok, err=err, lat=round(time.time() - t0, 2)))
                print(f"{m:12} {p:6} {'OK ' if ok else 'BAD'} want={r['correct_answer']:17} got={kind}:{tool} {err[:60]}",
                      flush=True)
            results[f"{m}|{p}"] = res
            json.dump(results, open(out, "w"), indent=1)
            by = {}
            for x in res:
                by.setdefault(x["want"], []).append(x["ok"])
            print(f"== {m} {p}: {sum(x['ok'] for x in res)}/{len(res)} "
                  + " ".join(f"{k}={sum(v)}/{len(v)}" for k, v in by.items()), flush=True)


if __name__ == "__main__":
    main()
