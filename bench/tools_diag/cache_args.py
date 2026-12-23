"""Save the model's first tool call (name + args) for chosen cases, so changes to the missing-detail rules can be
replayed offline in seconds. Resumable. usage: python bench/tools_diag/cache_args.py CASES.json OUT.json
CASES: [[split, model, uuid, ...], ...] with split one of dev, holdout, fresh, fresh2, fresh3."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, "bench"), ROOT]
import when2call as w  # noqa: E402
from intentgate import ollama  # noqa: E402
ollama.DEFAULT_CTX = int(os.environ.get("NUM_CTX", ollama.DEFAULT_CTX))  # smaller fits a 7B model on a 6 GB GPU
from intentgate.layer import ACT_SYSTEM  # noqa: E402

cases, out = json.load(open(sys.argv[1])), sys.argv[2]
cache = json.load(open(out)) if os.path.exists(out) else {}
rows = {s: {r["uuid"]: r for r in getattr(w, f"load_{s}")()} for s in {c[0] for c in cases}}
for split, model, uuid, *_ in sorted(cases, key=lambda c: c[1]):  # one model at a time: 6 GB GPU
    key = f"{model}|{uuid}"
    if key in cache:
        continue
    r = rows[split][uuid]
    try:
        name, args = ollama.first_tool_call(ollama.chat(model, [
            {"role": "system", "content": ACT_SYSTEM}, {"role": "user", "content": r["question"]}], r["otools"]))
    except Exception as e:  # noqa: BLE001 - reported, and retried on the next run
        print(key, "ERROR", e, flush=True)
        continue
    cache[key] = {"split": split, "want": r["correct_answer"], "tool": name, "args": args}
    json.dump(cache, open(out + ".tmp", "w"), indent=0, ensure_ascii=False)
    os.replace(out + ".tmp", out)
    print(len(cache), key, name, flush=True)
