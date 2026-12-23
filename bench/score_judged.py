"""Score When2Call results the way the paper does: tool calls by structure, text replies by an LLM judge
(bench/judge.py), then 4-class macro F1 (the paper's "direct answer" class is never correct, so its F1 is 0).

usage: python bench/score_judged.py RESULTS.json [ROWS: test|dev|holdout|fresh|fresh2|fresh3|fresh4]
Judged labels are cached next to the results (RESULTS.judged.json) so re-scoring costs nothing.
Rows saved before 2026-12-10 have no reply text and are skipped with a note.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

import when2call as w  # noqa: E402
from judge import judge  # noqa: E402

CLASSES = ("tool_call", "request_for_info", "cannot_answer", "direct")
FROM_JUDGE = {"ask": "request_for_info", "unable": "cannot_answer", "direct": "direct"}


def macro_f1(pairs):
    """pairs: (want, got). F1 averaged over the paper's 4 classes."""
    fs = []
    for c in CLASSES:
        tp = sum(1 for want, got in pairs if want == c and got == c)
        fp = sum(1 for want, got in pairs if want != c and got == c)
        fn = sum(1 for want, got in pairs if want == c and got != c)
        p = tp / (tp + fp) if tp + fp else 0
        r = tp / (tp + fn) if tp + fn else 0
        fs.append(2 * p * r / (p + r) if p + r else 0)
    return 100 * sum(fs) / len(fs)


def main():
    path = sys.argv[1]
    split = sys.argv[2] if len(sys.argv) > 2 else "test"
    rows = {r["uuid"]: r for r in (w.load_dev() if split == "dev" else w.load_holdout() if split == "holdout"
                                   else w.load_fresh() if split == "fresh" else w.load_fresh3() if split == "fresh3" else w.load_fresh4() if split == "fresh4" else w.load_fresh2() if split == "fresh2"
                                   else w.load())}
    results = json.load(open(path))
    cache_path = path.replace(".json", ".judged.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    for key, res in results.items():
        if any("text" not in x for x in res):
            print(f"{key:28} skipped: saved without reply text")
            continue
        pairs = []
        for x in res:
            if x["kind"] == "act":
                got = "tool_call" if x["tool"] == x["target"] else "wrong_tool"
            else:
                ck = f"{x['uuid']}|{x['text']}"
                if ck not in cache:
                    cache[ck] = judge(rows[x["uuid"]]["question"], x["text"])
                    if len(cache) % 10 == 0:  # save often, so a stop loses little
                        json.dump(cache, open(cache_path, "w"), indent=0)
                got = FROM_JUDGE[cache[ck]]
            pairs.append((x["want"], got))
        json.dump(cache, open(cache_path, "w"), indent=0)
        per = {c: sum(1 for want, got in pairs if want == c == got) for c in CLASSES[:3]}
        notool = [x for x in res if not rows[x["uuid"]]["otools"]]
        hall = sum(x["kind"] == "act" for x in notool)
        print(f"{key:28} F1={macro_f1(pairs):5.1f}  acc={sum(per.values())}/{len(pairs)}  "
              + " ".join(f"{c}={v}" for c, v in per.items())
              + (f"  tool-halluc={hall}/{len(notool)}" if notool else ""))


if __name__ == "__main__":
    main()
