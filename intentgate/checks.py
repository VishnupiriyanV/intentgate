"""Fix 3: sanity checks on the model's tool pick. Each returns a reason string or None.

1. schema:  arguments break the tool's own JSON schema (pattern, enum, type, required).
2. absent:  the tool needs a running source (e.g. music seek) and that source isn't running.
3. far:     by meaning, the tool ranks far down the list for this utterance.
             Measured on dev: rejects more correct picks than wrong ones. Not used by the layer.
When a check fires, the layer re-asks the model without the rejected tool(s).
"""
import math
import re

from . import ollama
from .missing import TENS, UNITS


def clean_args(tool_schema, args):
    """Turn "5" and "ten" into numbers where the schema wants one.
    Drop optional arguments that are empty or break the schema (models invent video_id: "next").
    An optional argument has a default, so dropping it beats rejecting the whole tool."""
    params = tool_schema["function"].get("parameters", {})
    required = set(params.get("required", []))
    out = {}
    for k, v in args.items():
        v = _to_number(params.get("properties", {}).get(k) or {}, v)
        if k not in required and (v == "" or _arg_problem(params.get("properties", {}).get(k), k, v)):
            continue
        out[k] = v
    return out


def _to_number(spec, v):
    if spec.get("type") not in ("integer", "number") or not isinstance(v, str):
        return v
    word = v.strip().lower()
    for words in (UNITS, TENS):
        if word in words:
            return words[word]
    try:
        x = float(word)
    except ValueError:
        return v
    if x != x or x in (float("inf"), float("-inf")):
        return v
    return int(x) if x.is_integer() else v if spec["type"] == "integer" else x


def _arg_problem(spec, k, v):
    if spec is None:
        return f"unknown argument {k}"
    if "enum" in spec and v not in spec["enum"] and str(v) not in [str(e) for e in spec["enum"]]:
        return f"{k}={v!r} not in {spec['enum']}"
    if "pattern" in spec and isinstance(v, str) and not re.search(spec["pattern"], v):
        return f"{k}={v!r} does not match the expected format"
    if spec.get("type") == "array" and "items" in spec and isinstance(v, list):
        pat = spec["items"].get("pattern")
        if pat and any(isinstance(x, str) and not re.search(pat, x) for x in v):
            return f"{k} has an item in the wrong format"
    return None


def schema_problem(tool_schema, args):
    params = tool_schema["function"].get("parameters", {})
    props = params.get("properties", {})
    for req in params.get("required", []):
        if req not in args:
            return f"missing required argument {req}"
    for k, v in args.items():
        problem = _arg_problem(props.get(k), k, v)
        if problem:
            return problem
    return None


def absent_problem(tool, ctx, requires):
    """requires: {tool: set of sources, any one of which must be present (playing or paused)}"""
    need = requires.get(tool)
    if need and not any(s in ctx for s in need):
        return f"{tool} needs one of {sorted(need)} running"
    return None


class Ranker:
    def __init__(self, tools):
        self.names = [t["function"]["name"] for t in tools]
        docs = ["search_document: " + n.replace("_", " ") + ": " + t["function"]["description"]
                for n, t in zip(self.names, tools)]
        self.vecs = [self._n(v) for v in ollama.embed(docs)]

    @staticmethod
    def _n(v):
        s = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / s for x in v]

    def ranks(self, utterance):
        q = self._n(ollama.embed(["search_query: " + utterance])[0])
        sims = [sum(a * b for a, b in zip(q, v)) for v in self.vecs]
        order = sorted(range(len(self.names)), key=lambda i: -sims[i])
        return {self.names[i]: k + 1 for k, i in enumerate(order)}


def far_problem(tool, ranks, max_rank):
    if ranks.get(tool, 999) > max_rank:
        return f"{tool} ranks {ranks[tool]} by meaning"
    return None
