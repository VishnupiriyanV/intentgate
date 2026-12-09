"""Run a policy over the frozen cases and score it.

usage: python3 -I bench/run.py MODELS POLICIES SPLIT OUT.json
  MODELS   comma list, e.g. qwen2.5:7b,llama3.1:8b
  POLICIES comma list from POLICIES below
  SPLIT    dev | test | all
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

from cases import CASES, split_of  # noqa: E402
from tools import TOOLS  # noqa: E402
from intentgate import ollama  # noqa: E402
from intentgate.context import describe  # noqa: E402

BASE = ("You are a voice assistant running on the user's Linux desktop. "
        "If the request needs an action or live information, call exactly one tool. "
        "If it is conversation or something you already know, answer briefly in plain text without calling a tool.")


def naive(model, utt, ctx):
    r = ollama.chat(model, [{"role": "system", "content": BASE}, {"role": "user", "content": utt}], TOOLS)
    return r


def strong(model, utt, ctx):
    sys_prompt = (BASE + "\n\nCurrent desktop state: " + describe(ctx) +
                  "\nUse this state to work out what the user is referring to. "
                  "If the request is still ambiguous or is missing something you need, "
                  "do not call a tool: ask one short clarifying question instead.")
    return ollama.chat(model, [{"role": "system", "content": sys_prompt}, {"role": "user", "content": utt}], TOOLS)


_LAYERS = {}


def _layer_policy(**kw):
    def policy(model, utt, ctx):
        from intentgate.layer import Layer
        import tools as T
        key = tuple(sorted(kw.items()))
        if key not in _LAYERS:
            _LAYERS[key] = Layer(TOOLS, scopes=T.SCOPES, namespace=T.namespace, requires=T.REQUIRES,
                                 **{k: (T.ASK_FOR if v is True and k == "ask_for" else v) for k, v in kw.items()})
        return {"decision": _LAYERS[key].decide(model, utt, ctx)}
    return policy


POLICIES = {"naive": naive, "strong": strong,
            "gate": _layer_policy(use_resolve=False),
            "layer": _layer_policy(),
            "retry": _layer_policy(retry_text=True),
            "retryq": _layer_policy(retry_text=True, retry_questions=True),
            "checks": _layer_policy(use_checks=True),
            "missing": _layer_policy(use_checks=True, ask_for=True),
            "defaults": _layer_policy(use_checks=True, ask_for=True, defaults_retry=True),
            "sparc": lambda model, utt, ctx: __import__("sparc_policy").sparc(model, utt, ctx, TOOLS, BASE)}


def outcome(resp):
    """Normalise a response to (kind, tool, args, text). 'ask' = no tool call and a question."""
    if isinstance(resp, dict) and "decision" in resp:  # layer policies return a decision directly
        d = resp["decision"]
        return d["kind"], d.get("tool"), d.get("args", {}), d.get("text", "")
    name, args = ollama.first_tool_call(resp)
    text = resp.get("message", {}).get("content", "") or ""
    if name:
        return "act", name, args, text
    return ("ask" if "?" in text else "chat"), None, {}, text


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def check_arg(args, chk):
    key, (op, val) = chk
    if key not in args:
        return False
    v = args[key]
    if op == "eq":
        return str(v).lower() == str(val).lower()
    if op == "has":
        return val in str(v).lower()
    if op == "num":
        return _num(v) == val
    if op == "lt":
        return _num(v) is not None and _num(v) < val
    raise ValueError(op)


def score(expect, kind, tool, args):
    """Return (correct, error_label)."""
    ekind, tools, chk = expect
    if ekind == "act":
        if kind != "act":
            return False, "missed_act" if kind == "chat" else "over_ask"
        if tool not in tools:
            return False, "wrong_tool"
        if chk and not check_arg(args, chk):
            return False, "wrong_args"
        return True, ""
    if ekind == "chat":
        if kind == "act" and tool not in tools:
            return False, "false_act"
        return True, ""  # chat or a harmless question both fine
    # ask
    if kind == "ask":
        return True, ""
    return False, "guessed" if kind == "act" else "no_ask"


def main():
    models, policies, split, out = sys.argv[1].split(","), sys.argv[2].split(","), sys.argv[3], sys.argv[4]
    pool, label = CASES, split
    if split == "fresh":  # cases6: written after all tuning, run once
        from cases6 import CASES6
        cases = CASES6
    elif split == "every":  # every frozen case from all five sets (dev and test)
        from cases2 import CASES2
        from cases3 import CASES3
        from cases4 import CASES4
        from cases5 import CASES5
        cases = CASES + CASES2 + CASES3 + CASES4 + CASES5
    elif split.startswith("v5"):  # fix-4 cases: v5dev | v5test | v5all
        from cases5 import CASES5, SPLIT5
        sp = split[2:]
        cases = [c for c in CASES5 if sp == "all" or SPLIT5[c[0]] == sp]
    elif split.startswith("v4"):  # fix-2 cases: v4dev | v4test | v4all
        from cases4 import CASES4, SPLIT4
        sp = split[2:]
        cases = [c for c in CASES4 if sp == "all" or SPLIT4[c[0]] == sp]
    elif split.startswith("v3"):  # fix-3 cases: v3dev | v3test | v3all
        from cases3 import CASES3, SPLIT3
        sp = split[2:]
        cases = [c for c in CASES3 if sp == "all" or SPLIT3[c[0]] == sp]
    elif split.startswith("v2"):  # fix-1 cases: v2dev | v2test | v2all
        from cases2 import CASES2, SPLIT2
        split = split[2:]
        cases = [c for c in CASES2 if split == "all" or SPLIT2[c[0]] == split]
    else:
        cases = [c for c in pool if split == "all" or split_of(c[0]) == split]
    results = json.load(open(out)) if os.path.exists(out) else {}
    for m in models:
        for p in policies:
            rows = []
            for group, utt, ctx, expect in cases:
                t0 = time.time()
                resp = POLICIES[p](m, utt, ctx)
                lat = time.time() - t0
                kind, tool, args, text = outcome(resp)
                ok, err = score(expect, kind, tool, args)
                rows.append(dict(group=group, utt=utt, ctx=ctx, expect=expect[0], accepted=expect[1],
                                 kind=kind, tool=tool, args=args, text=text[:160], ok=ok, err=err, lat=lat))
                print(f"{m:12} {p:7} {'OK ' if ok else 'BAD'} {utt[:32]:32} {str(ctx)[:30]:30} "
                      f"want={expect[0]}:{','.join(expect[1])[:28]} got={kind}:{tool} {err}", flush=True)
            results[f"{m}|{p}|{label}"] = rows
            if p == "sparc":
                import sparc_policy
                print(f"{m} sparc stats: {sparc_policy.STATS}", flush=True)
                sparc_policy.STATS.update(checked=0, rejected=0, error=0)
            json.dump(results, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
