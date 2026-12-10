"""Diagnostic: re-run the When2Call test cases the layer lost (vs naive), recording which step decided.
usage: python bench/tools_diag/lost.py CODE_ROOT OUT.json   (CODE_ROOT = checkout whose layer to run)"""
import json, os, sys
root = os.path.abspath(sys.argv[1])
sys.path[:0] = [os.path.join(root, "bench"), root]
import when2call as w  # noqa: E402
HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
res = json.load(open(os.path.join(HERE, "results", "when2call.json")))
rows = {r["uuid"]: r for r in w.load()}
out = {}
for m in ["qwen2.5:7b", "llama3.1:8b"]:
    naive = {x["uuid"]: x for x in res[m + "|naive"]}
    lost = [x["uuid"] for x in res[m + "|layer"] if x["want"] == "tool_call" and not x["ok"] and naive[x["uuid"]]["ok"]]
    out[m] = []
    for u in lost:
        kind, tool, via = w.outcome(w.run_policy("layer", m, rows[u]))
        out[m].append(dict(uuid=u, q=rows[u]["question"][:120], kind=kind, tool=tool, via=via))
        print(m, kind, via, "|", rows[u]["question"][:70], flush=True)
json.dump(out, open(sys.argv[2], "w"), indent=1)
