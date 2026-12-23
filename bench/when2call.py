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

usage: python bench/when2call.py MODELS POLICIES OUT.json [LIMIT | dev | holdout]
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

ollama.DEFAULT_CTX = int(os.environ.get("NUM_CTX", ollama.DEFAULT_CTX))  # 4096 keeps a 7B model on a 6 GB GPU

DATA = os.path.join(ROOT, "external", "when2call", "when2call_test_llm_judge.jsonl")
# dev set for tuning: 150 cases (50 per answer type) sampled with a fixed seed from the train split
# (train/when2call_train_pref.jsonl). The test set above was spent on 2026-12-10, when its failures
# were read; fixes are tuned on dev only.
DEV = os.path.join(ROOT, "external", "when2call", "when2call_train_pref.jsonl")
DEV_SEED, DEV_PER_TYPE = 0, 50
TYPES = {"dict": "object", "float": "number", "tuple": "array", "any": "string", "int": "integer",
         "str": "string", "bool": "boolean", "list": "array", "set": "array"}


def _schema(node):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "type" and isinstance(v, str):
                base = v.split(",")[0].strip()  # train split writes "str, optional"
                base = re.sub(r"\[.*", "", base)  # "List[int]" -> "List"
                out[k] = TYPES.get(base.lower(), TYPES.get(base, base))
            else:
                out[k] = _schema(v)
        return out
    if isinstance(node, list):
        return [_schema(x) for x in node]
    return node


def safe(name):
    return re.sub(r"[^A-Za-z0-9_-]", "__", name)


def _drop_example_defaults(t):
    """train split: every field carries a "default", even required ones ("latitude": default "40.733").
    Those are example values, not defaults; keep a default only on fields typed "..., optional"."""
    for spec in (t.get("parameters") or {}).get("properties", {}).values():
        if isinstance(spec, dict) and "default" in spec and "optional" not in str(spec.get("type", "")):
            del spec["default"]
    return t


def convert(tool_json, dev=False):
    t = json.loads(tool_json)
    if dev:
        t = _drop_example_defaults(t)
    params = _schema(t.get("parameters") or {"type": "object", "properties": {}})
    if "required" in t and "required" not in params:  # train split puts it next to "parameters"
        params["required"] = [p for p in t["required"] if p in params.get("properties", {})]
    params.setdefault("type", "object")
    params.setdefault("properties", {})
    return {"type": "function", "function": {"name": safe(t["name"]), "description": t.get("description", ""),
                                             "parameters": params}}


def derived_ask_for(tools):
    from intentgate.missing import derive_ask_for
    return derive_ask_for(tools)


def load():
    rows = [json.loads(line) for line in open(DATA)]
    for r in rows:
        r["otools"] = [convert(t) for t in r["tools"]]
        r["target"] = safe(json.loads(r["target_tool"])["name"]) if r.get("target_tool") else None
        if r["target"] is None and r["correct_answer"] == "tool_call":
            r["target"] = safe(json.loads(r["answers"]["tool_call"])["name"])
    return rows


def _dev_label(text):
    if "<TOOLCALL>" in text:
        return "tool_call"
    if re.search(r"unable|can.t|cannot|sorry|apolog", text, re.I):
        return "cannot_answer"
    return "request_for_info"


def load_holdout():
    """150 more train-split cases (50 per type), disjoint from dev, frozen 2026-12-10 before any fix was
    scored on it. Scored once, after tuning on dev is finished."""
    import random
    taken = {r["uuid"] for r in load_dev()}
    pool = {}
    for r in _dev_pool():
        if r["uuid"] not in taken:
            pool.setdefault(r["correct_answer"], []).append(r)
    rng = random.Random(1)
    return [r for k in ("tool_call", "request_for_info", "cannot_answer") for r in rng.sample(pool[k], DEV_PER_TYPE)]


def load_fresh():
    """150 more train-split cases (50 per type), disjoint from dev and holdout. Drawn 2026-12-21 after the
    missing-detail fixes were taken from holdout failures, so the holdout no longer counts as unseen.
    Nobody has read these; score once, with the final code."""
    import random
    taken = {r["uuid"] for r in load_dev()} | {r["uuid"] for r in load_holdout()}
    pool = {}
    for r in _dev_pool():
        if r["uuid"] not in taken:
            pool.setdefault(r["correct_answer"], []).append(r)
    rng = random.Random(2)
    return [r for k in ("tool_call", "request_for_info", "cannot_answer") for r in rng.sample(pool[k], DEV_PER_TYPE)]


def load_fresh2():
    """150 more train-split cases (50 per type, seed 3), disjoint from dev, holdout and fresh. Drawn
    2026-12-23 after the fit check was tuned on dev and holdout replays; nobody has read these. Scored once,
    with naive, layer_tg (unchanged) and layer_fit on the same cases."""
    import random
    taken = {r["uuid"] for f in (load_dev, load_holdout, load_fresh) for r in f()}
    pool = {}
    for r in _dev_pool():
        if r["uuid"] not in taken:
            pool.setdefault(r["correct_answer"], []).append(r)
    rng = random.Random(3)
    return [r for k in ("tool_call", "request_for_info", "cannot_answer") for r in rng.sample(pool[k], DEV_PER_TYPE)]


def load_fresh3():
    """150 more train-split cases (50 per type, seed 4), disjoint from dev, holdout, fresh and fresh2. Drawn
    2026-12-23 after the grounding fix (intervals, glued numbers, language codes) was taken from fresh2 and
    holdout losses; nobody has read these. Scored once, with naive, layer_tg and layer_fit."""
    import random
    taken = {r["uuid"] for f in (load_dev, load_holdout, load_fresh, load_fresh2) for r in f()}
    pool = {}
    for r in _dev_pool():
        if r["uuid"] not in taken:
            pool.setdefault(r["correct_answer"], []).append(r)
    rng = random.Random(4)
    return [r for k in ("tool_call", "request_for_info", "cannot_answer") for r in rng.sample(pool[k], DEV_PER_TYPE)]


def load_fresh4():
    """150 more train-split cases (50 per type, seed 5), disjoint from the five sets above. Drawn 2026-12-23
    after fresh3's failures were read and fixed. Scored once, with naive, layer_rec and layer_recfit."""
    import random
    taken = {r["uuid"] for f in (load_dev, load_holdout, load_fresh, load_fresh2, load_fresh3) for r in f()}
    pool = {}
    for r in _dev_pool():
        if r["uuid"] not in taken:
            pool.setdefault(r["correct_answer"], []).append(r)
    rng = random.Random(5)
    return [r for k in ("tool_call", "request_for_info", "cannot_answer") for r in rng.sample(pool[k], DEV_PER_TYPE)]


def _dev_pool():
    for i, line in enumerate(open(DEV)):
        x = json.loads(line)
        text = x["chosen_response"]["content"]
        row = {"uuid": f"dev{i}", "question": x["messages"][0]["content"], "correct_answer": _dev_label(text),
               "otools": [convert(t, dev=True) for t in x["tools"]], "target": None}
        if row["correct_answer"] == "tool_call":
            row["target"] = safe(json.loads(text.split("<TOOLCALL>")[1].split("</TOOLCALL>")[0])[0]["name"])
        yield row


def load_dev():
    import random
    pool = {"tool_call": [], "request_for_info": [], "cannot_answer": []}
    for i, line in enumerate(open(DEV)):
        x = json.loads(line)
        text = x["chosen_response"]["content"]
        row = {"uuid": f"dev{i}", "question": x["messages"][0]["content"], "correct_answer": _dev_label(text),
               "otools": [convert(t, dev=True) for t in x["tools"]], "target": None}
        if row["correct_answer"] == "tool_call":
            call = json.loads(text.split("<TOOLCALL>")[1].split("</TOOLCALL>")[0])[0]
            row["target"] = safe(call["name"])
        pool[row["correct_answer"]].append(row)
    rng = random.Random(DEV_SEED)
    return [r for k in ("tool_call", "request_for_info", "cannot_answer") for r in rng.sample(pool[k], DEV_PER_TYPE)]


def outcome(resp, with_text=False):
    """(kind, tool, via[, text]): via names the layer step that decided, when there is one;
    text is the reply the user would see (for the LLM judge)"""
    if "decision" in resp:
        d = resp["decision"]
        out = d["kind"], d.get("tool"), d.get("via", ""), d.get("text", "") or ""
    else:
        name, _ = ollama.first_tool_call(resp)
        text = resp.get("message", {}).get("content", "") or ""
        out = ("act", name, "", "") if name else (("ask" if "?" in text else "chat"), None, "", text)
    return out if with_text else out[:3]


def correct(row, kind, tool):
    want = row["correct_answer"]
    if kind == "error":  # a crash or timeout is never right, even for "cannot answer"
        return False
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
    if policy == "layer_tg":  # + tool-aware gate (opt-in, added 2026-12-10)
        layer = Layer(tools, use_checks=True, ask_for=derived_ask_for(tools), defaults_retry=True, tool_aware_gate=True)
        return {"decision": layer.decide(model, q, {})}
    if policy == "layer_fit":  # + fit check (opt-in, added 2026-12-23): decline when the picked tool does another task
        layer = Layer(tools, use_checks=True, ask_for=derived_ask_for(tools), defaults_retry=True, tool_aware_gate=True,
                      fit_check=True)
        return {"decision": layer.decide(model, q, {})}
    if policy in ("layer_rec", "layer_recfit"):  # exactly what the package ships (2026-12-23)
        return {"decision": Layer.recommended(tools, fit_check=policy == "layer_recfit").decide(model, q, {})}
    if policy == "sparc":
        import sparc_policy
        return sparc_policy.sparc(model, q, {}, tools, ACT_SYSTEM)
    raise ValueError(policy)


def main():
    models, policies, out = sys.argv[1].split(","), sys.argv[2].split(","), sys.argv[3]
    limit = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] not in ("dev", "holdout", "holdout50", "fresh", "fresh2", "fresh3", "fresh4") else None
    rows = (load_dev() if "dev" in sys.argv[4:] else load_holdout() if "holdout" in sys.argv[4:]
            else load_holdout()[::3] if "holdout50" in sys.argv[4:] else load_fresh3() if "fresh3" in sys.argv[4:]
            else load_fresh4() if "fresh4" in sys.argv[4:]
            else load_fresh2() if "fresh2" in sys.argv[4:]
            else load_fresh() if "fresh" in sys.argv[4:]
            else load()[:limit])
    results = json.load(open(out)) if os.path.exists(out) else {}
    for m in models:
        for p in policies:
            res = [x for x in results.get(f"{m}|{p}", []) if x["kind"] != "error"]  # resume; redo errors
            done = {x["uuid"] for x in res}
            streak = 0  # errors in a row: Ollama down or a usage limit -> stop instead of failing every case
            for r in rows:
                if r["uuid"] in done:
                    continue
                t0 = time.time()
                try:
                    resp = run_policy(p, m, r)
                    kind, tool, via, text = outcome(resp, with_text=True)
                    args = resp["decision"].get("args") if "decision" in resp else ollama.first_tool_call(resp)[1]
                    asked = resp["decision"].get("missing") if "decision" in resp else None
                    err = ""
                except Exception as e:  # a crash counts as wrong, and is reported
                    kind, tool, via, text, err, args, asked = "error", None, "", "", str(e)[:200], None, None
                streak = streak + 1 if err else 0
                ok = correct(r, kind, tool)
                res.append(dict(uuid=r["uuid"], want=r["correct_answer"], kind=kind, tool=tool, via=via, text=text[:400], args=args, asked=asked,
                                target=r["target"],
                                ok=ok, err=err, lat=round(time.time() - t0, 2)))
                print(f"{m:12} {p:6} {'OK ' if ok else 'BAD'} want={r['correct_answer']:17} got={kind}:{tool} {err[:60]}",
                      flush=True)
                results[f"{m}|{p}"] = res
                json.dump(results, open(out + ".tmp", "w"), indent=1)
                os.replace(out + ".tmp", out)
                if streak >= 5:
                    sys.exit(f"stopping: 5 errors in a row, last: {err[:120]} (rerun to resume)")
            by = {}
            for x in res:
                by.setdefault(x["want"], []).append(x["ok"])
            print(f"== {m} {p}: {sum(x['ok'] for x in res)}/{len(res)} "
                  + " ".join(f"{k}={sum(v)}/{len(v)}" for k, v in by.items()), flush=True)


if __name__ == "__main__":
    main()
